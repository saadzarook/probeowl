# Author: @SaadZarook
"""A store that is down or refuses the login: one line with a fixed reason (#226)."""

import sys

import pytest
from sqlalchemy.exc import OperationalError

from probeowl.cli import main as cli
from probeowl.store.engine import store_failure

PASSWORD = "not-a-real-password"
# Port 1 on loopback is closed: the driver is refused at once, and nothing is reached.
URLS = [
    f"mariadb+pymysql://probeowl:{PASSWORD}@127.0.0.1:1/probeowl",
    f"postgresql+psycopg://probeowl:{PASSWORD}@127.0.0.1:1/probeowl",
]
DOWN = (
    "the store could not be reached: the connection was refused or timed out; "
    "check its database is up, and the host and port in $PROBEOWL_STORE_URL or --url"
)
LOGIN = "the store refused the login; check the login and password in $PROBEOWL_STORE_URL or --url"


@pytest.mark.parametrize("url", URLS, ids=["mariadb", "postgresql"])
@pytest.mark.parametrize("command", [["serve"], ["store", "init"], ["store", "upgrade"]])
def test_a_store_that_is_down_is_one_line_and_never_its_url(
    url: str,
    command: list[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path_factory.mktemp("empty"))
    monkeypatch.setenv("PROBEOWL_STORE_URL", url)
    monkeypatch.delenv("PROBEOWL_CONFIG", raising=False)
    monkeypatch.setattr(sys, "argv", ["owl", *command])
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    assert stopped.value.code == 1
    err = capsys.readouterr().err
    assert err.strip().splitlines()[-1] == f"error: {DOWN}"
    for never in ("Traceback", PASSWORD, "127.0.0.1", "probeowl:"):
        assert never not in err


def driver_error(text: str) -> OperationalError:
    return OperationalError("SELECT 1", {}, Exception(text))


@pytest.mark.parametrize(
    "text",
    [
        'connection failed: FATAL:  password authentication failed for user "probeowl"',
        "(1045, \"Access denied for user 'probeowl'@'localhost' (using password: YES)\")",
        "Login failed for user 'probeowl'.",
        "ORA-01017: invalid credential or not authorized; logon denied",
    ],
)
def test_a_refused_login_says_so_without_the_drivers_text(text: str) -> None:
    assert store_failure(driver_error(text)) == LOGIN


@pytest.mark.parametrize(
    "text",
    [
        "(2003, \"Can't connect to MySQL server on 'db.internal' ([WinError 10061])\")",
        "TCP Provider: No connection could be made because the target machine actively refused it",
        # As the driver says it on Linux, where the reason is only a socket error code.
        "Client unable to establish connection; DDBC Error: [Microsoft]TCP Provider: Error code "
        "0x2749",
        "DPY-6005: cannot connect to database (CONNECTION_ID=abc).",
        "connection timeout expired",
    ],
)
def test_a_connection_that_cannot_be_made_names_no_host(text: str) -> None:
    assert store_failure(driver_error(text)) == DOWN


def test_any_other_store_error_is_left_to_show_itself() -> None:
    # A fault in ProbeOwl's own SQL must not read as "the store is down".
    assert store_failure(driver_error("no such table: runs")) is None
