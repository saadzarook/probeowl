# Author: @SaadZarook
"""A password or token is a Secret: nothing that formats one can show it (#327).

A traceback that shows a fixture or a local, a log line and an error message all show ***.
The value is reached only by reveal(), where it is handed to a driver, a request or the keychain.
"""

import ast
import copy
import json
import logging
import pickle
import re
import traceback
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest

from probeowl.connectors.sqlserver import SqlServerAdapter, connection_string
from probeowl.errors import ConnectorError
from probeowl.model.connector import SqlBinding
from probeowl.secrets import HIDDEN, Secret
from tests import hidden as net
from tests.conftest import redact_report

# Shaped as a real one is, so a stray copy of it anywhere is unmistakable.
VALUE = "Pt3f9a1c0be2d44c7a9e5b6d1f2a3c4e5fx1"
BACKEND = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Server:
    """As the database tests' fixtures are: a login and its password, side by side."""

    user: str
    password: Secret


def shown(text: str) -> str:
    """text, once it is sure the value is nowhere in it."""
    assert VALUE not in text
    assert VALUE[:12] not in text and VALUE[-12:] not in text
    return text


# --- Every way of turning it into text -----------------------------------------------------------


def test_str_repr_and_every_format_are_three_stars() -> None:
    secret = Secret(VALUE)
    assert HIDDEN == "***"
    for text in (
        str(secret),
        repr(secret),
        f"{secret}",
        f"{secret!r}",
        f"{secret!s:>40}",
        f"{secret:>40}",
        format(secret, "x"),
        "%s and %r" % (secret, secret),  # noqa: UP031 - the old form is one of the ways
        "{} {!r}".format(secret, secret),  # noqa: UP032
    ):
        # Three stars, perhaps padded or twice, and nothing of the value.
        assert "***" in shown(text)
        assert text.replace("***", "").replace("and", "").strip() == ""
    assert (
        shown(repr([secret, {"password": secret}, (secret,)])) == "[***, {'password': ***}, (***,)]"
    )
    assert (
        shown(repr(Server("probeowl_test", secret))) == "Server(user='probeowl_test', password=***)"
    )


def test_it_is_not_text_so_nothing_takes_it_for_some() -> None:
    secret = Secret(VALUE)
    assert not isinstance(secret, str)
    with pytest.raises(TypeError):
        json.dumps({"password": secret})
    with pytest.raises(TypeError):
        "password=" + secret  # type: ignore[operator]
    with pytest.raises(TypeError):
        len(secret)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="never pickled"):
        pickle.dumps(secret)
    with pytest.raises(TypeError, match="never pickled"):
        copy.deepcopy(secret)
    with pytest.raises(TypeError):
        hash(secret)
    assert not hasattr(secret, "__dict__")  # nothing for vars() or a debugger's listing to show


def test_reveal_is_the_one_way_to_the_value() -> None:
    secret = Secret(VALUE)
    assert secret.reveal() == VALUE
    assert secret == Secret(VALUE) and secret != Secret(VALUE + "x")
    assert secret != VALUE  # never equal to text: a comparison cannot stand in for reveal()
    assert bool(secret) and not bool(Secret(""))
    assert Secret(VALUE + "\r\n").without_line_break() == secret
    assert Secret(VALUE + "\n").ends_with_line_break() and not secret.ends_with_line_break()
    assert Secret(" " + VALUE + " ").without_line_break() == Secret(" " + VALUE + " ")


# --- An exception that carries one ---------------------------------------------------------------


def fails_with(server: Server) -> None:
    """A function that fails with the secret in its arguments, its locals and its message."""
    password = server.password
    attempt = {"user": server.user, "password": password}
    raise ConnectorError(f"login as {server.user} with {password} refused: {attempt}")


def test_an_exception_carrying_one_never_shows_it_however_it_is_formatted() -> None:
    server = Server("probeowl_test", Secret(VALUE))
    with pytest.raises(ConnectorError) as raised:
        fails_with(server)
    error = raised.value
    assert shown(str(error)) == (
        "login as probeowl_test with *** refused: {'user': 'probeowl_test', 'password': ***}"
    )
    assert "***" in shown(repr(error))
    # As the interpreter prints it.
    plain = "".join(traceback.format_exception(error))
    assert "ConnectorError" in shown(plain)
    # As pytest --showlocals and a debugger print it: every frame's locals, by their repr.
    with_locals = "".join(
        traceback.TracebackException.from_exception(error, capture_locals=True).format()
    )
    assert "password = ***" in shown(with_locals)
    assert "server = Server(user='probeowl_test', password=***)" in with_locals
    # As pytest prints a failing test: the exception's own long representation.
    assert "***" in shown(str(raised.getrepr(showlocals=True, style="long")))


def test_a_log_record_never_shows_one(caplog: pytest.LogCaptureFixture) -> None:
    server = Server("probeowl_test", Secret(VALUE))
    log = logging.getLogger("probeowl.test_secret_type")
    with caplog.at_level(logging.DEBUG, logger=log.name):
        log.warning("connecting as %s with %s", server.user, server.password)
        log.info("the fixture is %r", server)
        log.debug("by name: %(password)s", {"password": server.password})
        try:
            fails_with(server)
        except ConnectorError:
            log.exception("it failed, with its traceback")
    assert len(caplog.records) == 4
    shown(caplog.text)
    assert "connecting as probeowl_test with ***" in caplog.text
    for record in caplog.records:
        shown(record.getMessage())
        shown(logging.Formatter("%(message)s %(args)s").format(record))


def test_a_connector_holds_it_as_one_and_reveals_it_only_to_the_driver() -> None:
    binding = SqlBinding(host="127.0.0.1", database="wallet_test", user="ro", secret="env:PW")
    adapter = SqlServerAdapter(binding, Secret(VALUE))
    # The adapter itself, its fields and a dump of them.
    shown(repr(adapter))
    shown(repr(vars(adapter)))
    assert adapter._password == Secret(VALUE)
    # No string ProbeOwl builds for the driver holds it: the driver gets it as its own argument.
    assert "PWD" not in shown(connection_string(binding))


# --- No password field is plain text -------------------------------------------------------------

PASSWORD = re.compile(r"(^|_)(passwords?|passwd|pwd)$")
# Text is right for these: what each holds is not a password's value.
NOT_A_VALUE: dict[str, str] = {}


def plain_text(annotation: ast.expr) -> bool:
    """Whether a type is text, or holds text: str, str | None, dict[str, str], list[str]."""
    names = {node.id for node in ast.walk(annotation) if isinstance(node, ast.Name)}
    return "str" in names and not names & {"Secret", "SecretStr", "SecretReader"}


def plain_passwords(folder: str, *, parameters: bool) -> list[str]:
    found = []
    for path in sorted((BACKEND / folder).resolve().rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                found += [
                    f"{path.name}:{item.lineno} {node.name}.{item.target.id}"
                    for item in node.body
                    if isinstance(item, ast.AnnAssign)
                    and isinstance(item.target, ast.Name)
                    and PASSWORD.search(item.target.id)
                    and plain_text(item.annotation)
                ]
            if parameters and isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                found += [
                    f"{path.name}:{arg.lineno} {node.name}({arg.arg})"
                    for arg in [*node.args.args, *node.args.kwonlyargs]
                    if arg.annotation is not None
                    and PASSWORD.search(arg.arg)
                    and plain_text(arg.annotation)
                ]
    return [entry for entry in found if entry.split(" ", 1)[1] not in NOT_A_VALUE]


def test_no_password_in_the_backend_is_plain_text() -> None:
    # Every class field and every parameter named for a password, in ProbeOwl and dev/native.
    assert plain_passwords("probeowl", parameters=True) == []
    assert plain_passwords("../dev/native", parameters=True) == []


def test_no_password_in_a_test_fixture_is_plain_text() -> None:
    # A fixture's fields are what a failing test's traceback prints.
    assert plain_passwords("tests", parameters=False) == []


def test_the_check_itself_finds_a_plain_password(tmp_path: Path) -> None:
    (tmp_path / "bad.py").write_text(
        "from dataclasses import dataclass\n"
        "@dataclass\n"
        "class Server:\n"
        "    user: str\n"
        "    admin_password: str\n"
        "    other: dict[str, str]\n"
        "def connect(host: str, password: str | None = None, *, pwd: str = '') -> None: ...\n"
        "def fine(password: 'Secret', passwords: 'dict[str, Secret]') -> None: ...\n",
        encoding="utf-8",
    )
    found = plain_passwords(str(tmp_path), parameters=True)
    assert found == [
        "bad.py:5 Server.admin_password",
        "bad.py:7 connect(password)",
        "bad.py:7 connect(pwd)",
    ]


# --- The net under it: a test report never shows a test login's password ------------------------


def test_a_failing_tests_report_has_the_test_logins_passwords_taken_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # As it happened: a fixture that held a database test login's password as text, printed by
    # the failing assertion and by the fixture's own value in the traceback.
    monkeypatch.setattr(net, "_values", set())
    login = "Pt9b3d7e1a5c2f8046be7d1a9c3e5f2b4dx1"
    net.hide_url(f"mariadb+pymysql://probeowl_test:{login}@127.0.0.1:3306/probeowl_test")
    report = SimpleNamespace(
        longrepr=(
            f"mariadb = ('127.0.0.1', 3306, 'probeowl_test', 'probeowl_test', '{login}')\n"
            f"E       AssertionError: assert *** == '{login}'"
        ),
        sections=[("Captured stdout call", f"connecting with {login}"), ("Captured log", "fine")],
    )
    redact_report(report)  # type: ignore[arg-type]
    assert login not in str(report.longrepr) + str(report.sections)
    assert "assert *** == '***'" in report.longrepr
    assert report.sections == [
        ("Captured stdout call", "connecting with ***"),
        ("Captured log", "fine"),
    ]
    # A report with none in it is left as it is, in its structured form.
    untouched = SimpleNamespace(longrepr=("file.py", 3, "assert 1 == 2"), sections=[])
    redact_report(untouched)  # type: ignore[arg-type]
    assert untouched.longrepr == ("file.py", 3, "assert 1 == 2")
    # A skipped test's report stays the three parts pytest needs, with the value taken out of
    # each: a CI login's password can be a word that is also in the checkout's path.
    skipped = SimpleNamespace(longrepr=(f"/work/{login}/tests/a.py", 7, f"Skipped: {login}"))
    skipped.sections = []
    redact_report(skipped)  # type: ignore[arg-type]
    assert skipped.longrepr == ("/work/***/tests/a.py", 7, "Skipped: ***")


def test_every_password_the_environment_hands_the_tests_is_registered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(net, "_values", set())
    given = {
        "PROBEOWL_TEST_MSSQL_ADMIN_URL": "mssql+mssqlpython://admin:Pt-admin-url-x1@127.0.0.1/t",
        "PROBEOWL_TEST_POSTGRESQL_URL": "postgresql+psycopg://t@127.0.0.1/t?password=Pt-query-x1",
        "PROBEOWL_STORE_URL": "postgresql+psycopg://s:Pt-store-x1@127.0.0.1/s",
        "NATIVE_TEST_ORACLE_ADMIN_PASSWORD": "Pt-native-test-x1",
        "NATIVE_MSSQL_ADMIN": "Pt-server-admin-x1",
        "SEED_RO_PASSWORD": "Pt-seed-x1",
        "PROBEOWL_NATIVE_RO_PASSWORD": "Pt-native-ro-x1",
        "MSSQL_PW": "Pt-mssql-pw-x1",
        "PROBEOWL_CONFIG": "C:/not/a/password",
        "PROBEOWL_SERVER": "http://127.0.0.1:7878",
    }
    for name, value in given.items():
        monkeypatch.setenv(name, value)
    net.hide_the_environments()
    text = " ".join(given.values())
    assert net.hidden(text).count("***") == 8
    assert "C:/not/a/password" in net.hidden(text) and "http://127.0.0.1:7878" in net.hidden(text)
    assert not any(
        value.startswith("Pt-") and value in net.hidden(text) for value in given.values()
    )
