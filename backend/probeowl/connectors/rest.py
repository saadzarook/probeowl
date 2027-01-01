# Author: @SaadZarook
"""A read-only REST client: GET only, values encoded, bounded in time, retries and rate.

A lookup is written in the entity as `GET /payments/{{provider_payment_id}}`. The template
is checked like probe SQL: only GET, only a path under the binding's base URL, and every
value URL-encoded in place, never pasted into the URL as text.
"""

import json
import logging
import re
import socket
import ssl
import threading
import time
import uuid
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qsl, quote, unquote, urlsplit

import httpx

from probeowl.connectors.failures import MASKED, Failure, Unreachable
from probeowl.connectors.lookup import LookupResult
from probeowl.errors import ConnectorError, GuardViolation
from probeowl.guards.result import cap_result
from probeowl.guards.statement import ParameterValue
from probeowl.model.connector import DEFAULT_ROW_CEILING, RestBinding
from probeowl.secrets import Secret

log = logging.getLogger(__name__)

_PLACEHOLDER = re.compile(r"\{\{\s*(\w+)\s*\}\}")
_RETRY_STATUSES = {429, 500, 502, 503, 504}
# A dot, slash or backslash written encoded: the API may decode it after the path was checked.
_ENCODED_SEPARATOR = re.compile(r"%(2e|2f|5c)", re.IGNORECASE)
REDACTED = "[redacted]"
HOST_NOT_FOUND = "the API's host name could not be found; check the binding's URL"
# A REST binding has no way to trust a certificate by name: verifying is always on.
UNTRUSTED_CERTIFICATE = (
    "the API's TLS certificate could not be verified; give the API a certificate signed by an "
    "authority this machine trusts, or add its authority to this machine's trusted ones"
)


@dataclass(frozen=True)
class RestLimits:
    """Runner limits for one REST connector."""

    timeout_s: float = 5.0
    retries: int = 2
    backoff_s: float = 0.5
    requests_per_minute: int = 100
    max_wait_s: float = 5.0  # longest wait for the rate budget or a Retry-After
    max_bytes: int = 1_000_000
    row_ceiling: int = DEFAULT_ROW_CEILING


@dataclass(frozen=True)
class Request:
    """A checked GET: the path and query parameters, values encoded."""

    path: str
    params: tuple[tuple[str, str], ...]
    used: dict[str, ParameterValue]


class RateBudget:
    """A token bucket per connector: at most n requests a minute, with a short wait."""

    def __init__(
        self,
        per_minute: int,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._capacity = float(per_minute)
        self._tokens = float(per_minute)
        self._rate = per_minute / 60.0
        self._clock = clock
        self._sleep = sleep
        self._updated = clock()
        self._lock = threading.Lock()

    def take(self, max_wait_s: float) -> None:
        """Use one request, waiting up to max_wait_s; ConnectorError if the budget is spent."""
        with self._lock:
            now = self._clock()
            self._tokens = min(self._capacity, self._tokens + (now - self._updated) * self._rate)
            self._updated = now
            wait = (1 - self._tokens) / self._rate if self._tokens < 1 else 0.0
            if wait > max_wait_s:
                raise ConnectorError(
                    f"the rate budget of {int(self._capacity)} requests a minute is used up"
                )
            self._tokens -= 1
        if wait > 0:
            self._sleep(wait)


def build_request(lookup: str, parameters: Mapping[str, object]) -> Request:
    """Check a lookup template and fill it with encoded values."""
    method, _, target = lookup.strip().partition(" ")
    if method.upper() != "GET":
        raise GuardViolation(f"only GET is sent; this lookup uses {method or 'nothing'}")
    target = target.strip()
    split = urlsplit(target)
    if split.scheme or split.netloc or not target.startswith("/") or target.startswith("//"):
        raise GuardViolation(f"a REST lookup is a path under the base URL, not {target!r}")
    _refuse_leaving(target, split.path)
    used: dict[str, ParameterValue] = {}

    def fill(template: str, in_path: bool) -> str:
        def value(match: re.Match[str]) -> str:
            name = match.group(1)
            used[name] = _value(name, parameters)
            text = str(used[name])
            if in_path and text == "":
                # The path would name a different resource, usually the whole collection.
                raise GuardViolation(f"{{{{{name}}}}} is empty, so the path would lose a segment")
            if in_path and text in {".", ".."}:
                raise GuardViolation(f"{{{{{name}}}}} would move up the path: {text!r}")
            # safe="" encodes / too, so a value is always exactly one path segment.
            return quote(text, safe="") if in_path else text

        return _PLACEHOLDER.sub(value, template)

    path = fill(split.path, in_path=True)
    # Again once filled: a value can complete a dot the template wrote, or another value's.
    if any(_moves(unquote(segment)) for segment in path.split("/")):
        raise GuardViolation(f"a REST lookup cannot move up the path: {target!r}")
    params = tuple(
        (key, fill(val, in_path=False))
        for key, val in parse_qsl(split.query, keep_blank_values=True)
    )
    return Request(path=path, params=params, used=used)


def _refuse_leaving(target: str, path: str) -> None:
    """GuardViolation if the template, as written, could reach outside the base URL.

    The HTTP client resolves dot segments after joining the base URL, so "/../admin" would leave
    it with the connector's credentials.
    """
    if "\\" in target or "#" in target:
        raise GuardViolation(rf"a REST lookup has no \ or #: {target!r}")
    if "//" in path:
        raise GuardViolation(f"a REST lookup has no empty path segment (//): {target!r}")
    if _ENCODED_SEPARATOR.search(path):
        raise GuardViolation(rf"a REST lookup's path has no encoded . / or \: {target!r}")
    if any(_moves(segment) for segment in path.split("/")):
        raise GuardViolation(f"a REST lookup cannot move up the path: {target!r}")


def _moves(segment: str) -> bool:
    # Some servers drop a segment's ;parameters before they resolve it: "..;" is ".." to them.
    return segment.split(";")[0] in {".", ".."}


def _value(name: str, parameters: Mapping[str, object]) -> ParameterValue:
    if name not in parameters:
        raise GuardViolation(f"the lookup uses {{{{{name}}}}}, which has no value")
    value = parameters[name]
    if value is None or not isinstance(value, str | int | float | bool):
        raise GuardViolation(f"{{{{{name}}}}} must be a single value, not {type(value).__name__}")
    return value


class RestAdapter:
    """A read-only connection to one REST API."""

    def __init__(
        self,
        binding: RestBinding,
        token: Secret | None,
        limits: RestLimits | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._limits = limits or RestLimits()
        self._sleep = sleep
        self._budget = RateBudget(self._limits.requests_per_minute, sleep=sleep)
        # Every value that came from a secret, so it can be taken out of anything returned.
        self._secrets = [token] if token else []
        self._client = httpx.Client(
            base_url=str(binding.base_url),
            # The token is handed over here and nowhere else: no variable of ours holds it (#327).
            headers=httpx.Headers(
                [("Accept", "application/json")]
                + ([("Authorization", f"Bearer {token.reveal()}")] if token else [])
            ),
            timeout=self._limits.timeout_s,
            # Always verify the server's certificate; a binding has no way to turn it off.
            verify=True,
            # A redirect to another host would carry the token there.
            follow_redirects=False,
            transport=transport,
        )

    def lookup(self, lookup: str, parameters: Mapping[str, object], max_rows: int) -> LookupResult:
        """GET one resource; no rows when it does not exist (404)."""
        request = build_request(lookup, parameters)
        started_at = datetime.now(UTC)
        start = time.monotonic()
        try:
            rows = self._get(request)
        except ConnectorError as err:
            raise ConnectorError(self._redact(str(err))) from None
        # Whatever a location asks for, including one owl check would have refused.
        ceiling = min(max_rows, self._limits.row_ceiling)
        capped = cap_result(rows, ceiling, self._limits.max_bytes)
        return LookupResult(
            # The path as sent: where the API lives never leaves the backend.
            query=self._request_line(request),
            masked_query=lambda hidden: self._masked_line(lookup, parameters, hidden),
            parameters=self._redact(request.used),
            guards=self._guards(),
            # An API may echo the credential back; it is never stored.
            rows=self._redact(capped.rows),
            truncated=capped.truncated,
            started_at=started_at,
            duration_ms=round((time.monotonic() - start) * 1000),
        )

    def _request_line(self, request: Request) -> str:
        url = self._client.build_request("GET", request.path, params=request.params).url
        line: str = self._redact(f"GET {url.raw_path.decode('ascii')}")
        return line

    def _masked_line(
        self, lookup: str, parameters: Mapping[str, object], hidden: Collection[str]
    ) -> str:
        """The request line with each hidden parameter's value masked, wherever it was sent.

        Filled again with a stand-in, not searched for the value: a short value could also be
        part of the path, and an encoded one would not be found.
        """
        stand_ins = {name: uuid.uuid4().hex for name in hidden if name in parameters}
        line = self._request_line(build_request(lookup, {**parameters, **stand_ins}))
        for stand_in in stand_ins.values():
            line = line.replace(stand_in, MASKED)
        return line

    def unreachable(self) -> Unreachable | None:
        """Why the API cannot be reached, or None if it answers. One GET of its base URL, no retry.

        A connector names no health path, and its base URL may well answer 404: any answer means
        it was reached, except one refusing the credentials or a server error.
        """
        self._budget.take(self._limits.max_wait_s)
        try:
            with self._client.stream("GET", "") as response:
                status = response.status_code
        except httpx.TransportError as err:
            return self._no_answer(err)
        if status in {401, 403}:
            return Unreachable(Failure.AUTHENTICATION, _status_message(status))
        if status >= 500:
            return Unreachable(Failure.SERVER_ERROR, _status_message(status))
        return None

    def _no_answer(self, err: httpx.TransportError) -> Unreachable:
        """A transport failure as a fixed reason, never its class or its text (#83)."""
        # Its kind goes to the owl serve log only, to tell a timeout from a refusal there.
        log.info("REST transport failure: %s", type(err).__name__)
        if isinstance(err, httpx.TimeoutException):
            seconds = f"{self._limits.timeout_s:g}"
            return Unreachable(Failure.TIMED_OUT, f"the API did not answer within {seconds} s")
        behind = _behind(err)
        if any(
            isinstance(cause, ssl.SSLCertVerificationError)
            or "CERTIFICATE_VERIFY_FAILED" in str(cause)
            for cause in behind
        ):
            # Its own reason: "did not answer" sends a person to the network, not the certificate.
            return Unreachable(Failure.TLS_NOT_TRUSTED, UNTRUSTED_CERTIFICATE)
        if any(isinstance(cause, socket.gaierror) for cause in behind):
            # The name did not resolve: nothing was reached, so nothing could have answered.
            return Unreachable(Failure.CONNECTION, HOST_NOT_FOUND)
        return Unreachable(Failure.CONNECTION, "the API did not answer")

    def close(self) -> None:
        """Close the HTTP client."""
        self._client.close()

    def _get(self, request: Request) -> list[dict[str, Any]]:
        for attempt in range(self._limits.retries + 1):
            last = attempt == self._limits.retries
            self._budget.take(self._limits.max_wait_s)
            unanswered: Unreachable | None = None
            try:
                status, body, retry_after = self._send(request)
            except httpx.TransportError as err:
                # Only a fixed reason is kept: the error's text and frames could carry the
                # request, with its token, or the response.
                unanswered = self._no_answer(err)
            if unanswered is not None:
                if last:
                    # Raised outside the handler, so the transport's error is not chained to it.
                    raise ConnectorError(unanswered.message)
                self._sleep(self._limits.backoff_s * 2**attempt)
                continue
            if status == 404:
                return []
            if status in _RETRY_STATUSES and not last:
                self._sleep(self._retry_wait(attempt, retry_after))
                continue
            if status != 200:
                raise ConnectorError(_status_message(status))
            return _rows(body)
        raise AssertionError("unreachable: the last attempt returns or raises")

    def _send(self, request: Request) -> tuple[int, bytes, str | None]:
        with self._client.stream("GET", request.path, params=request.params) as response:
            body = bytearray()
            # Stop reading once the body is larger than allowed.
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > self._limits.max_bytes:
                    break
            chunk = b""
            if len(body) > self._limits.max_bytes:
                # Emptied first: an API can echo the token, and this frame is in the traceback.
                body.clear()
                raise ConnectorError(f"the response is larger than {self._limits.max_bytes} bytes")
            # What an API echoes of the token never leaves this call.
            return (
                response.status_code,
                self._without_secrets(bytes(body)),
                response.headers.get("Retry-After"),
            )

    def _without_secrets(self, body: bytes) -> bytes:
        for secret in self._secrets:
            body = body.replace(secret.reveal().encode(), REDACTED.encode())
        return body

    def _retry_wait(self, attempt: int, retry_after: str | None) -> float:
        wait = self._limits.backoff_s * 2**attempt
        if retry_after is not None and retry_after.isdigit():
            if float(retry_after) > self._limits.max_wait_s:
                raise ConnectorError(f"the API asked to retry after {retry_after} s")
            wait = float(retry_after)
        return wait

    def _redact(self, value: Any) -> Any:
        """value with every secret replaced, inside strings, lists and dicts."""
        if isinstance(value, str):
            for secret in self._secrets:
                value = value.replace(secret.reveal(), REDACTED)
            return value
        if isinstance(value, list):
            return [self._redact(item) for item in value]
        if isinstance(value, dict):
            return {key: self._redact(item) for key, item in value.items()}
        return value

    def _guards(self) -> list[str]:
        return rest_guards(self._limits)


def rest_guards(limits: RestLimits | None = None) -> list[str]:
    """The guards a REST lookup runs under."""
    limits = limits or RestLimits()
    return [
        "GET only",
        "values URL-encoded, never interpolated",
        "TLS certificate verified",
        "no redirects",
        "credentials redacted",
        f"timeout {limits.timeout_s:g} s",
        f"{limits.retries} retries on 429, 5xx and network errors",
        f"rate budget {limits.requests_per_minute} requests a minute",
        f"row ceiling {limits.row_ceiling}",
    ]


def _behind(err: BaseException) -> list[BaseException]:
    """A transport failure and the errors behind it, nearest first.

    httpx wraps the error of the layer that failed (the TLS layer's, the resolver's), so the
    reason is told by what is behind the one it raises, never by any of their texts.
    """
    found: list[BaseException] = []
    seen: BaseException | None = err
    while seen is not None and len(found) < 6:
        found.append(seen)
        seen = seen.__cause__ or seen.__context__
    return found


def _status_message(status: int) -> str:
    if status in {401, 403}:
        return f"the API refused the credentials (HTTP {status}); check the binding's secret"
    if 300 <= status < 400:
        return f"the API answered with a redirect (HTTP {status}), which ProbeOwl does not follow"
    return f"the API answered HTTP {status}"


def _rows(body: bytes) -> list[dict[str, Any]]:
    try:
        data = json.loads(body) if body else None
    except json.JSONDecodeError as err:
        raise ConnectorError("the API answered with something other than JSON") from err
    if data is None:
        return []
    items = data if isinstance(data, list) else [data]
    # A list of plain values becomes rows with one field each.
    return [item if isinstance(item, dict) else {"value": item} for item in items]
