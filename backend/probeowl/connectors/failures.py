# Author: @SaadZarook
"""What a SQL connector's failure may say: a category with a fixed message.

A driver's own text can name the server, the login and values from the statement, so it never
reaches the API or the store. The local server log gets it with quoted values masked and never
a parameter's value, unless owl serve was started with --debug-driver-errors.
"""

import re
from collections.abc import Iterable
from enum import StrEnum
from types import GetSetDescriptorType, MemberDescriptorType
from typing import NamedTuple

from probeowl.secrets import Secret

MASKED = "[masked]"
# To the end of the text when a quote is never closed: masking too much beats too little.
_QUOTED = re.compile(r"""'[^']*(?:'|$)|"[^"]*(?:"|$)|`[^`]*(?:`|$)""")
_raw_driver_errors = False


class Failure(StrEnum):
    """Why a connector failed: a fixed category, which the audit records as it is."""

    AUTHENTICATION = "authentication failed"
    CONNECTION = "connection refused"
    TLS_NOT_TRUSTED = "TLS certificate not trusted"
    TLS_NOT_OFFERED = "TLS not offered"
    TIMED_OUT = "timed out"
    LOCK_NOT_GRANTED = "lock not granted"
    REFUSED = "refused by the database"
    UNKNOWN = "failed"
    # REST: the API answered, but with a server error.
    SERVER_ERROR = "server error"
    # Not the system's answer: the secret could not be read, or the breaker paused it.
    NO_SECRET = "secret not available"
    PAUSED = "paused"


class Unreachable(NamedTuple):
    """Why a connector cannot be reached: its category, and the fixed message a person reads."""

    failure: Failure
    message: str


_MESSAGES = {
    Failure.AUTHENTICATION: "authentication failed; check the login and password",
    Failure.CONNECTION: (
        "the connection was refused or could not be made; "
        "check the database is up and the binding is right"
    ),
    Failure.TLS_NOT_TRUSTED: (
        "the server's TLS certificate could not be verified; for a test server, choose Trust "
        "this server's certificate under TLS and say why (trust_server_certificate in its "
        "file); otherwise install a certificate signed by a trusted authority"
    ),
    Failure.TLS_NOT_OFFERED: (
        "the connection could not be made over TLS; check the server offers it, or choose No "
        "TLS and say why (encrypt: false in its file)"
    ),
    Failure.LOCK_NOT_GRANTED: "a lock was not granted in time: another session holds it",
    Failure.REFUSED: "refused by the database; the owl serve log says why",
    Failure.UNKNOWN: "the connector failed; the owl serve log says why",
}


def failure_message(failure: Failure, statement_timeout_s: int) -> str:
    """The fixed message for a failure, the one thing about it a response may carry."""
    if failure is Failure.TIMED_OUT:
        return f"the statement timed out after {statement_timeout_s} s"
    return _MESSAGES[failure]


def show_raw_driver_errors(on: bool) -> None:
    """Whether the log gets drivers' raw text: owl serve --debug-driver-errors."""
    global _raw_driver_errors
    _raw_driver_errors = on


REDACTED = "[redacted]"


def scrub(err: Exception, secret: Secret) -> None:
    """Take a secret out of a driver error's own text, in place, wherever the error keeps it.

    A driver may echo what it was handed in the error it raises: in its args, in an attribute,
    or in an error object of its own inside either. ProbeOwl never repeats that text, but the
    error itself stays reachable from the one raised in its place, so it is cleaned too (#327).
    """
    if not secret:
        return
    err.args = tuple(_scrubbed(arg, secret) for arg in err.args)
    _scrub_attributes(err, secret)


def _scrub_attributes(holder: object, secret: Secret) -> None:
    for name in _attribute_names(holder):
        try:
            value = getattr(holder, name)
            cleaned = _scrubbed(value, secret)
            if cleaned is not value:
                setattr(holder, name, cleaned)
        except (AttributeError, TypeError):
            continue  # unset or read-only: text the driver built from what was cleaned above


def _attribute_names(holder: object) -> set[str]:
    """The names a value keeps its own data under: its __dict__, and its classes' slots.

    A built-in error keeps text in slots, outside __dict__ and outside args: an OSError's
    strerror and filename are what str() of it prints.
    """
    names = set(getattr(holder, "__dict__", {}))
    for cls in type(holder).__mro__:
        names |= {
            name
            for name, member in vars(cls).items()
            if isinstance(member, MemberDescriptorType | GetSetDescriptorType)
            and not name.startswith("__")
        }
    return names - {"args"}


def _scrubbed(value: object, secret: Secret) -> object:
    if isinstance(value, str):
        return secret.taken_out_of(value, REDACTED)
    if isinstance(value, bytes):
        # As text and back, byte for byte: a driver's bytes are not always valid UTF-8.
        text = value.decode("utf-8", "surrogateescape")
        return secret.taken_out_of(text, REDACTED).encode("utf-8", "surrogateescape")
    if isinstance(value, tuple):
        return tuple(_scrubbed(item, secret) for item in value)
    if isinstance(value, list):
        return [_scrubbed(item, secret) for item in value]
    if not isinstance(value, int | float | bool | type(None)):
        _scrub_attributes(value, secret)  # a driver's own error object, such as oracledb's
    return value


def driver_log_text(
    text: str, raw: str, password: Secret, parameters: Iterable[object] = ()
) -> str:
    """What the log may hold of a driver's error. A password never, even with the debug flag."""
    if _raw_driver_errors:
        return password.taken_out_of(raw, REDACTED)
    text = password.taken_out_of(text, REDACTED)
    text = _QUOTED.sub(MASKED, text)
    for value in parameters:
        if value is not None and str(value):
            text = re.sub(rf"(?<![\w-]){re.escape(str(value))}(?![\w-])", MASKED, text)
    return text
