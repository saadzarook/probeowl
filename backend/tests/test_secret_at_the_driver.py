# Author: @SaadZarook
"""A secret is revealed only at the call that hands it over, and a failure there shows none of it.

reveal() appears only inline, as an argument of the driver's connect, the HTTP client's headers
or the keychain's write: never in a variable of ProbeOwl's, nor in a string it builds (#327). So
when the driver fails, nothing ProbeOwl raises, logs or leaves in a frame holds the value: not the
error's text, not a traceback with every frame's locals, not the log.
"""

import ast
import logging
import traceback
from collections.abc import Callable, Iterator
from pathlib import Path
from types import TracebackType
from typing import Any

import httpx
import mssql_python
import oracledb
import pymysql
import pytest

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


def refusing(make_error: Callable[[str], Exception]) -> Callable[..., Any]:
    """A driver's connect that fails as a real one can: holding what it was handed in its own
    frame, and echoing the password in its error's text."""

    def connect(*args: Any, **kwargs: Any) -> Any:
        handed = {"args": args, "kwargs": kwargs}  # what a driver's own locals hold
        password = kwargs.get("password") or kwargs.get("PWD")
        assert password == VALUE, handed  # the driver did get it: the hand-over is real
        raise make_error(f"login failed for probe_ro (using password: {password})")

    return connect


def mssql_error(text: str) -> Exception:
    return mssql_python.OperationalError(driver_error=text, ddbc_error=f"[SQL Server] {text}")


SQL_BINDING = SqlBinding(
    host="db.test.invalid", database="wallet", user="probe_ro", secret="env:PW"
)
ADAPTERS: list[tuple[type[SqlAdapter], Any, str, Callable[[str], Exception]]] = [
    (SqlServerAdapter, mssql_python, "connect", mssql_error),
    (MariaDbAdapter, pymysql, "connect", lambda text: pymysql.err.OperationalError(1045, text)),
    (OracleAdapter, oracledb, "connect", lambda text: oracledb.DatabaseError(f"ORA-01017: {text}")),
]


@pytest.mark.parametrize(
    ("adapter_class", "driver", "name", "make_error"),
    ADAPTERS,
    ids=["sqlserver", "mariadb", "oracle"],
)
def test_a_refused_connection_leaves_no_trace_of_the_password(
    adapter_class: type[SqlAdapter],
    driver: Any,
    name: str,
    make_error: Callable[[str], Exception],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(driver, name, refusing(make_error))
    adapter = adapter_class(SQL_BINDING, Secret(VALUE), SqlLimits(statement_timeout_s=2))
    with caplog.at_level(logging.DEBUG), pytest.raises(ConnectorError) as raised:
        adapter.lookup(LOOKUP, {"id": "tp_91f2c7"}, 1)
    formatted = no_trace(raised.value, caplog)
    # The error is the fixed reason for its kind, and the driver's frames are not in it.
    assert "refusing.<locals>.connect" not in formatted
    assert not any(
        name.endswith("connect") and "refusing" in name for name, _ in frames_of(raised.value)
    )
    # The driver's text reached the log with the password taken out, not dropped whole.
    assert "[redacted]" in caplog.text or "login failed" not in caplog.text
    # The adapter still holds its password, as a Secret, for the next attempt.
    assert adapter._password == Secret(VALUE)
    clean(repr(vars(adapter)))

    # The same through the two calls that answer instead of raising.
    caplog.clear()
    with caplog.at_level(logging.DEBUG):
        unreachable = adapter.unreachable()
        access = adapter.plan_access()
    assert unreachable is not None
    clean(repr(unreachable))
    clean(repr(access))
    clean(caplog.text)


# --- REST: the request fails, or the API echoes the token ---------------------------------------


def rest_adapter(handler: Callable[[httpx.Request], httpx.Response]) -> RestAdapter:
    return RestAdapter(
        RestBinding(base_url="https://payments.test.invalid/v1"),
        Secret(VALUE),
        RestLimits(retries=0),
        transport=httpx.MockTransport(handler),
        sleep=lambda seconds: None,
    )


def refuses(request: httpx.Request) -> httpx.Response:
    sent = request.headers["Authorization"]  # what a transport's own locals hold
    assert sent == f"Bearer {VALUE}"  # the API did get it: the hand-over is real
    raise httpx.ConnectError(f"could not connect, sending {sent}", request=request)


def echoes(request: httpx.Request) -> httpx.Response:
    sent = request.headers["Authorization"]
    return httpx.Response(401, json={"error": f"bad credentials: {sent}", "token": VALUE})


def errors(request: httpx.Request) -> httpx.Response:
    return httpx.Response(500, text=f"upstream rejected {request.headers['Authorization']}")


@pytest.mark.parametrize("handler", [refuses, echoes, errors], ids=["refused", "401", "500"])
def test_a_failed_request_leaves_no_trace_of_the_token(
    handler: Callable[[httpx.Request], httpx.Response], caplog: pytest.LogCaptureFixture
) -> None:
    adapter = rest_adapter(handler)
    with caplog.at_level(logging.DEBUG), pytest.raises(ConnectorError) as raised:
        adapter.lookup("GET /payments/{id}", {"id": "pay_7hq2m9"}, 1)
    no_trace(raised.value, caplog)
    clean(repr(vars(adapter)))
    caplog.clear()
    with caplog.at_level(logging.DEBUG):
        clean(repr(adapter.unreachable()))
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
