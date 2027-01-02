# Author: @SaadZarook
"""A secret is revealed only at the call that hands it over, and a failure there shows none of it.

reveal() appears only inline, as an argument of the driver's connect, the HTTP client's headers
or the keychain's write: never in a variable of ProbeOwl's, nor in a string it builds (#327). So
when the driver fails, nothing ProbeOwl raises, logs or leaves in a frame holds the value: not the
error's text, not a traceback with every frame's locals, not the log.
"""

import ast
import errno
import logging
import re
import socket
import ssl
import traceback
from collections.abc import Callable, Iterator
from pathlib import Path
from types import TracebackType
from typing import Any
from urllib.parse import quote

import httpx
import mssql_python
import oracledb
import pymysql
import pytest

from probeowl.connectors.failures import Failure, scrub
from probeowl.connectors.mariadb import MariaDbAdapter
from probeowl.connectors.oracle import OracleAdapter
from probeowl.connectors.rest import RestAdapter, RestLimits
from probeowl.connectors.sql import SqlAdapter, SqlLimits
from probeowl.connectors.sqlserver import SqlServerAdapter
from probeowl.errors import ConnectorError
from probeowl.model.connector import RestBinding, SqlBinding
from probeowl.secrets import Secret

# Shaped as a real one is, so a stray copy of it anywhere is unmistakable.
VALUE = "Pt7c2e9a4b1d6f8035ac4e2b9d7f1a6c3ex1"
PIECES = (VALUE, VALUE[:12], VALUE[-12:])
BACKEND = Path(__file__).resolve().parents[1]
LOOKUP = "SELECT id FROM topups WHERE id = :id"


def clean(text: str) -> str:
    """text, once it is sure nothing of the value is in it."""
    for piece in PIECES:
        assert piece not in text
    return text


def frames_of(error: BaseException) -> Iterator[tuple[str, dict[str, Any]]]:
    """Every frame of an error and of each error before it, suppressed or not, with its locals."""
    seen: set[int] = set()
    pending: list[BaseException | None] = [error]
    while pending:
        current = pending.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        pending += [current.__cause__, current.__context__]
        step: TracebackType | None = current.__traceback__
        while step is not None:
            yield step.tb_frame.f_code.co_qualname, dict(step.tb_frame.f_locals)
            step = step.tb_next


def no_trace(error: BaseException, caplog: pytest.LogCaptureFixture) -> str:
    """Nothing of the value in the error, its traceback with every frame's locals, or the log."""
    clean(str(error))
    clean(repr(error))
    # As the interpreter, pytest and a logger print it, with every frame's locals.
    formatted = "".join(
        traceback.TracebackException.from_exception(error, capture_locals=True).format()
    )
    clean(formatted)
    # And frame by frame, through every error in its chain, whether or not it would be printed.
    frames = list(frames_of(error))
    assert frames, "the error should carry the frames it passed through"
    for name, local in frames:
        for variable, value in local.items():
            clean(f"{name}: {variable} = {value!r}")
    clean(caplog.text)
    for record in caplog.records:
        clean(record.getMessage())
    return formatted


# --- The three SQL adapters: the driver's connect refuses --------------------------------------


def refusing(make_error: Callable[[str], Exception], said: str) -> Callable[..., Any]:
    """A driver's connect that fails as a real one can: holding what it was handed in its own
    frame, and echoing the password in its error's text, after what the driver said."""

    def connect(*args: Any, **kwargs: Any) -> Any:
        handed = {"args": args, "kwargs": kwargs}  # what a driver's own locals hold
        password = kwargs.get("password") or kwargs.get("PWD")
        assert password == VALUE, handed  # the driver did get it: the hand-over is real
        raise make_error(f"{said} (for probe_ro, using password: {password})")

    return connect


def mssql_error(text: str) -> Exception:
    return mssql_python.OperationalError(driver_error=text, ddbc_error=f"[SQL Server] {text}")


def mariadb_error(text: str) -> Exception:
    code, _, said = text.partition(" ")
    return pymysql.err.OperationalError(int(code), said)


SQL_BINDING = SqlBinding(
    host="db.test.invalid", database="wallet", user="probe_ro", secret="env:PW"
)
# The one line a person reads for each reason, as the real servers gave it with the scrubbing in.
WRONG_PASSWORD = "authentication failed; check the login and password"
NOT_REACHED = (
    "the connection was refused or could not be made; check the database is up and the binding "
    "is right"
)
TIMED_OUT = "the statement timed out after 2 s"
UNTRUSTED = (
    "the server's TLS certificate could not be verified; for a test server, choose Trust this "
    "server's certificate under TLS and say why (trust_server_certificate in its file); "
    "otherwise install a certificate signed by a trusted authority"
)
# What each driver says for each reason, in its own words: the text its failure is told by.
SAID: dict[str, tuple[type[SqlAdapter], Any, Callable[[str], Exception], dict[str, str]]] = {
    "sqlserver": (
        SqlServerAdapter,
        mssql_python,
        mssql_error,
        {
            WRONG_PASSWORD: "Login failed for user 'probe_ro'.",
            NOT_REACHED: "TCP Provider: No such host is known.",
            TIMED_OUT: "Query timeout expired",
            UNTRUSTED: "SSL Provider: certificate verify failed: self-signed certificate",
        },
    ),
    "mariadb": (
        MariaDbAdapter,
        pymysql,
        mariadb_error,
        {
            WRONG_PASSWORD: "1045 Access denied for user 'probe_ro'@'10.0.0.5'",
            NOT_REACHED: "2003 Can't connect to MySQL server on 'db.test.invalid'",
            TIMED_OUT: "1969 Query execution was interrupted (max_statement_time exceeded)",
            UNTRUSTED: "2003 [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed",
        },
    ),
    "oracle": (
        OracleAdapter,
        oracledb,
        oracledb.DatabaseError,
        {
            WRONG_PASSWORD: "ORA-01017: invalid credential or not authorized; logon denied",
            NOT_REACHED: "ORA-12545: Connect failed because target host or object does not exist",
            TIMED_OUT: "DPY-4024: call timeout of 2000 ms exceeded",
            UNTRUSTED: "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed",
        },
    ),
}
CASES = [
    pytest.param(name, line, id=f"{name}, {label}")
    for name in SAID
    for label, line in (
        ("wrong password", WRONG_PASSWORD),
        ("host not found", NOT_REACHED),
        ("timeout", TIMED_OUT),
        ("rejected certificate", UNTRUSTED),
    )
]


@pytest.mark.parametrize(("name", "line"), CASES)
def test_a_refused_connection_names_its_reason_and_leaves_no_trace_of_the_password(
    name: str,
    line: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    adapter_class, driver, make_error, said = SAID[name]
    monkeypatch.setattr(driver, "connect", refusing(make_error, said[line]))
    adapter = adapter_class(SQL_BINDING, Secret(VALUE), SqlLimits(statement_timeout_s=2))
    with caplog.at_level(logging.DEBUG), pytest.raises(ConnectorError) as raised:
        adapter.lookup(LOOKUP, {"id": "tp_91f2c7"}, 1)
    # The real reason, exactly, after the scrubbing: the password is gone and the reason is not.
    assert str(raised.value) == line
    formatted = no_trace(raised.value, caplog)
    # The driver's frames are not in what was raised, printed or not.
    assert "refusing.<locals>.connect" not in formatted
    assert not any("refusing" in frame for frame, _ in frames_of(raised.value))
    # The driver's words reached the log, for the person running owl serve, with the password
    # taken out of them or masked with the values around it.
    assert "[redacted]" in caplog.text or "[masked]" in caplog.text
    # The adapter still holds its password, as a Secret, for the next attempt.
    assert adapter._password == Secret(VALUE)
    clean(repr(vars(adapter)))

    # The same reason through the call that answers instead of raising.
    caplog.clear()
    with caplog.at_level(logging.DEBUG):
        unreachable = adapter.unreachable()
        access = adapter.plan_access()
    assert unreachable is not None and unreachable.message == line
    clean(repr(unreachable))
    clean(repr(access))
    clean(caplog.text)


def os_error(text: str) -> Exception:
    # Its text is kept in a slot (strerror), outside args and __dict__: str() prints that.
    # A reset connection has its own number on each system; the error is the same kind on all.
    return OSError(errno.ECONNRESET, text, f"C:/drivers/{text}")


def socket_timeout(text: str) -> Exception:
    return TimeoutError(errno.ETIMEDOUT, text, f"C:/drivers/{text}")


def certificate_not_verified(text: str) -> Exception:
    return ssl.SSLCertVerificationError(1, f"[SSL: CERTIFICATE_VERIFY_FAILED] {text}")


def no_tls(text: str) -> Exception:
    return ssl.SSLError(1, f"[SSL: WRONG_VERSION_NUMBER] {text}")


NOT_OFFERED = (
    "the connection could not be made over TLS; check the server offers it, or choose No TLS "
    "and say why (encrypt: false in its file)"
)
# A socket's error, the one line it becomes and what the log says of it: its category and type.
SOCKETS: dict[Callable[[str], Exception], tuple[str, str, Failure]] = {
    os_error: (NOT_REACHED, "connection refused: ConnectionResetError", Failure.CONNECTION),
    socket_timeout: (TIMED_OUT, "timed out: TimeoutError", Failure.TIMED_OUT),
    certificate_not_verified: (
        UNTRUSTED,
        "TLS certificate not trusted: SSLCertVerificationError",
        Failure.TLS_NOT_TRUSTED,
    ),
    no_tls: (NOT_OFFERED, "TLS not offered: SSLError", Failure.TLS_NOT_OFFERED),
}
NOT_THE_DRIVERS = [
    pytest.param(name, make, id=f"{name}, {label}")
    for name in SAID
    for label, make in (
        ("an OSError", os_error),
        ("a TimeoutError", socket_timeout),
        ("an ssl certificate error", certificate_not_verified),
        ("any other ssl.SSLError", no_tls),
        ("a RuntimeError", RuntimeError),
    )
]


@pytest.mark.parametrize(("name", "make_error"), NOT_THE_DRIVERS)
def test_an_error_that_is_not_the_drivers_own_leaves_no_trace_of_the_password(
    name: str,
    make_error: Callable[[str], Exception],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # A driver can fail with an error outside its own class while holding the password: the
    # socket's, or one of its own parsing. It is cleaned and stripped the same way.
    adapter_class, driver, _, _ = SAID[name]
    monkeypatch.setattr(driver, "connect", refusing(make_error, "connection reset by peer"))
    adapter = adapter_class(SQL_BINDING, Secret(VALUE), SqlLimits(statement_timeout_s=2))
    with caplog.at_level(logging.DEBUG), pytest.raises((RuntimeError, ConnectorError)) as raised:
        adapter.lookup(LOOKUP, {"id": "tp_91f2c7"}, 1)
    if make_error in SOCKETS:
        # The socket's error is the one line for what it is, the same on every database: a
        # timeout and a rejected certificate are told apart from a connection that can't be
        # made. Its category and type are all the log says of it.
        line, logged, failure = SOCKETS[make_error]
        assert isinstance(raised.value, ConnectorError)
        assert str(raised.value) == line
        assert logged in caplog.text
        unreachable = adapter.unreachable()
        assert unreachable is not None
        assert (unreachable.failure, unreachable.message) == (failure, line)
    else:
        # Raised as it was, with its reason still there and the password taken out of it.
        assert "connection reset by peer" in str(raised.value)
        assert "[redacted]" in str(raised.value)
    no_trace(raised.value, caplog)
    assert not any("refusing" in frame for frame, _ in frames_of(raised.value))


# With every character a driver escapes when it echoes a password: } in ODBC's PWD={...}, % in
# a URL, and ' and \ in a repr.
AWKWARD = "Pt7c2e}9a4b1d%6f8035'ac4e2b\\9d7f1a6c3ex1"
AWKWARD_PIECES = ("Pt7c2e", "9a4b1d", "6f8035", "ac4e2b", "9d7f1a6c3ex1")


def lower_hex(encoded: str) -> str:
    """A percent-encoded text with its escapes in lower case, as some clients write them."""
    return re.sub(r"%[0-9A-F]{2}", lambda match: match.group().lower(), encoded)


def test_a_password_echoed_in_an_escaped_form_is_taken_out_too(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def connect(*args: Any, **kwargs: Any) -> Any:
        password = kwargs["PWD"]
        assert password == AWKWARD
        braced = "{" + password.replace("}", "}}") + "}"
        echoes = (
            f"as sent: PWD={braced};",
            f"as a URL: mssql://probe_ro:{quote(password, safe='')}@db.test.invalid",
            f"as a URL, lower: {lower_hex(quote(password, safe=''))}",
            f"as a repr: {password!r}",
            f"with backslashes doubled: {password.replace(chr(92), chr(92) * 2)}",
            f"as it is: {password}",
        )
        raise mssql_python.OperationalError(
            driver_error="Login failed for user 'probe_ro'. " + " ".join(echoes),
            ddbc_error=" ".join(echoes).encode().decode(),
        )

    monkeypatch.setattr(mssql_python, "connect", connect)
    adapter = SqlServerAdapter(SQL_BINDING, Secret(AWKWARD), SqlLimits(statement_timeout_s=2))
    with caplog.at_level(logging.DEBUG), pytest.raises(ConnectorError) as raised:
        adapter.lookup(LOOKUP, {"id": "tp_91f2c7"}, 1)
    assert str(raised.value) == WRONG_PASSWORD
    shown = [
        "".join(
            traceback.TracebackException.from_exception(raised.value, capture_locals=True).format()
        ),
        caplog.text,
        *(f"{value!r}" for _, local in frames_of(raised.value) for value in local.values()),
    ]
    for text in shown:
        for piece in AWKWARD_PIECES:
            assert piece not in text

    # And on the driver's own error, each form by itself, in text and in bytes.
    secret = Secret(AWKWARD)
    for form in (
        AWKWARD,
        AWKWARD.replace("}", "}}"),
        quote(AWKWARD, safe=""),
        lower_hex(quote(AWKWARD, safe="")),
        repr(AWKWARD),
        AWKWARD.replace(chr(92), chr(92) * 2),
    ):
        error = OSError(f"refused ({form})", f"again: {form}".encode(), [form])
        scrub(error, secret)
        for piece in AWKWARD_PIECES:
            assert piece not in repr(error.args), form
        assert "[redacted]" in str(error.args[0])


# --- REST: the request fails, or the API echoes the token ---------------------------------------


def rest_adapter(handler: Callable[[httpx.Request], httpx.Response]) -> RestAdapter:
    return RestAdapter(
        RestBinding(base_url="https://payments.test.invalid/v1"),
        Secret(VALUE),
        RestLimits(retries=0, timeout_s=2),
        transport=httpx.MockTransport(handler),
        sleep=lambda seconds: None,
    )


def sent_by(request: httpx.Request) -> str:
    sent = request.headers["Authorization"]  # what a transport's own locals hold
    assert sent == f"Bearer {VALUE}"  # the API did get it: the hand-over is real
    return sent


def wrong_token(request: httpx.Request) -> httpx.Response:
    return httpx.Response(401, json={"error": f"bad credentials: {sent_by(request)}"})


def server_error(request: httpx.Request) -> httpx.Response:
    return httpx.Response(500, text=f"upstream rejected {sent_by(request)}")


def host_not_found(request: httpx.Request) -> httpx.Response:
    sent = sent_by(request)
    try:
        raise socket.gaierror(11001, "getaddrinfo failed")
    except socket.gaierror as unresolved:
        # As httpx does: its own error, with the resolver's behind it.
        raise httpx.ConnectError(f"{unresolved}, sending {sent}", request=request) from unresolved


def refused(request: httpx.Request) -> httpx.Response:
    sent = sent_by(request)
    try:
        raise ConnectionRefusedError(10061, "No connection could be made")
    except ConnectionRefusedError as closed:
        raise httpx.ConnectError(f"{closed}, sending {sent}", request=request) from closed


def timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout(f"timed out, sending {sent_by(request)}", request=request)


def rejected_certificate(request: httpx.Request) -> httpx.Response:
    sent = sent_by(request)
    try:
        raise ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] self-signed")
    except ssl.SSLCertVerificationError as tls:
        # As httpx does: its own error, with the TLS layer's behind it.
        raise httpx.ConnectError(f"{tls}, sending {sent}", request=request) from tls


REST_CASES = {
    "wrong token": (
        wrong_token,
        "the API refused the credentials (HTTP 401); check the binding's secret",
    ),
    "host not found": (
        host_not_found,
        "the API's host name could not be found; check the binding's URL",
    ),
    "connection refused": (refused, "the API did not answer"),
    "timeout": (timeout, "the API did not answer within 2 s"),
    "rejected certificate": (
        rejected_certificate,
        "the API's TLS certificate could not be verified; give the API a certificate signed by "
        "an authority this machine trusts, or add its authority to this machine's trusted ones",
    ),
    "server error": (server_error, "the API answered HTTP 500"),
}


@pytest.mark.parametrize("case", REST_CASES, ids=list(REST_CASES))
def test_a_failed_request_names_its_reason_and_leaves_no_trace_of_the_token(
    case: str, caplog: pytest.LogCaptureFixture
) -> None:
    handler, line = REST_CASES[case]
    adapter = rest_adapter(handler)
    with caplog.at_level(logging.DEBUG), pytest.raises(ConnectorError) as raised:
        adapter.lookup("GET /payments/{id}", {"id": "pay_7hq2m9"}, 1)
    assert str(raised.value) == line
    no_trace(raised.value, caplog)
    clean(repr(vars(adapter)))
    caplog.clear()
    with caplog.at_level(logging.DEBUG):
        unreachable = adapter.unreachable()
    assert unreachable is not None and unreachable.message == line
    clean(repr(unreachable))
    clean(caplog.text)
    adapter.close()


# --- reveal() is only ever an argument ------------------------------------------------------------


# What can keep a value: an assignment of any kind, and what goes back to a caller.
_HOLDS_A_VALUE = (
    ast.Assign,
    ast.AnnAssign,
    ast.AugAssign,
    ast.NamedExpr,
    ast.Return,
    ast.Yield,
    ast.YieldFrom,
)


def revealed_into_names(folder: str | Path) -> list[str]:
    """Where a revealed value is kept: assigned, returned or yielded, not handed over in a call.

    reveal() as an argument of a call, however it is wrapped there, is a hand-over. Anywhere else
    in what is assigned or returned, the value outlives the call: a local a traceback can show, a
    string ProbeOwl built, or a caller's variable.
    """
    found: list[tuple[str, int]] = []
    for path in sorted(Path(folder).rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, _HOLDS_A_VALUE):
                continue
            value = node.value
            if value is not None and _kept(value):
                found.append((path.name, node.lineno))
    return [f"{name}:{line}" for name, line in sorted(set(found))]


def _is_reveal(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "reveal"
    )


def _kept(value: ast.expr) -> bool:
    """Whether value holds a reveal() that is not inside the arguments of another call."""
    if _is_reveal(value):
        return True
    if isinstance(value, ast.Call):
        # Its arguments are a hand-over; only what it is called on could still keep one.
        return _kept(value.func)
    return any(_kept(child) for child in ast.iter_child_nodes(value) if isinstance(child, ast.expr))


def test_nothing_in_probeowl_keeps_a_revealed_secret() -> None:
    assert revealed_into_names(BACKEND / "probeowl") == []
    assert revealed_into_names(BACKEND.parent / "dev" / "native") == []


def test_the_check_itself_finds_a_revealed_secret_that_is_kept(tmp_path: Path) -> None:
    (tmp_path / "bad.py").write_text(
        "def connect(self, secret, driver, headers):\n"
        "    password = secret.reveal()\n"  # 2: a local
        "    text: str = f'PWD={secret.reveal()}'\n"  # 3: a built string
        "    headers['Authorization'] = 'Bearer ' + secret.reveal()\n"  # 4: a dict of ours
        "    parts = {'PWD': secret.reveal()}\n"  # 5
        "    if (value := secret.reveal()):\n"  # 6
        "        pass\n"
        "    driver.connect(password=secret.reveal())\n"  # fine: handed over
        "    driver.connect(f'PWD={secret.reveal()}')\n"  # fine: built inside the call
        "    cleaned = text.replace(secret.reveal(), '[redacted]')\n"  # fine: an argument
        "    return secret.reveal()\n",  # 11: to the caller's variable
        encoding="utf-8",
    )
    assert revealed_into_names(tmp_path) == [f"bad.py:{line}" for line in (2, 3, 4, 5, 6, 11)]
