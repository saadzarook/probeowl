# Author: @SaadZarook
"""Nothing owl prints or logs about the store shows the password in its URL (#327).

A server store's password is part of $PROBEOWL_STORE_URL until it is a type of its own. Every
way a command can fail on that URL is one fixed line: a store that cannot be reached, a login
it refuses, a driver that is not installed, and a URL that cannot be read at all.
"""

import logging
import sys

import pytest

from probeowl.cli import main as cli

# Shaped as a real one is, so a stray copy of it anywhere is unmistakable.
VALUE = "Pt5d8e1f0a3b7c9264de1f3a8c6b0e4d2fx1"
REACHED = "the store could not be reached: the connection was refused or timed out"
UNREADABLE = "the store URL cannot be read; check $PROBEOWL_STORE_URL or --url."

# Nothing listens on port 1: each of these fails to connect, in its driver's own words.
URLS = {
    "postgresql, unreachable": (
        f"postgresql+psycopg://probeowl:{VALUE}@127.0.0.1:1/probeowl",
        REACHED,
    ),
    "sql server, unreachable": (
        f"mssql+mssqlpython://probeowl:{VALUE}@127.0.0.1:1/probeowl?TrustServerCertificate=yes",
        REACHED,
    ),
    "mariadb, unreachable": (f"mariadb+pymysql://probeowl:{VALUE}@127.0.0.1:1/probeowl", REACHED),
    "oracle, unreachable": (
        f"oracle+oracledb://probeowl:{VALUE}@127.0.0.1:1/?service_name=X",
        REACHED,
    ),
    "a password in the query": (
        f"postgresql+psycopg://probeowl@127.0.0.1:1/probeowl?password={VALUE}",
        REACHED,
    ),
    "a port that is no number": (
        f"postgresql+psycopg://probeowl:{VALUE}@127.0.0.1:notaport/probeowl",
        UNREADABLE,
    ),
    "a database it does not know": (f"nosuchdb://probeowl:{VALUE}@127.0.0.1/probeowl", UNREADABLE),
    "a driver it does not know": (
        f"postgresql+nodriver://probeowl:{VALUE}@127.0.0.1/probeowl",
        UNREADABLE,
    ),
    "not a URL": (f"probeowl:{VALUE}@somewhere", UNREADABLE),
}
COMMANDS = {
    "serve": ["serve", "--port", "7899"],
    "store init": ["store", "init"],
    "store upgrade": ["store", "upgrade"],
    "store mask-pii": ["store", "mask-pii", "."],
    "mcp": ["mcp"],
}


@pytest.mark.parametrize("url", URLS, ids=list(URLS))
@pytest.mark.parametrize("command", COMMANDS, ids=list(COMMANDS))
def test_a_store_that_fails_is_one_line_without_its_password(
    command: str,
    url: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    store_url, line = URLS[url]
    monkeypatch.chdir(tmp_path_factory.mktemp("empty"))
    monkeypatch.setenv("PROBEOWL_STORE_URL", store_url)
    monkeypatch.delenv("PROBEOWL_CONFIG", raising=False)
    monkeypatch.setattr(sys, "argv", ["owl", *COMMANDS[command]])
    with caplog.at_level(logging.DEBUG), pytest.raises(SystemExit) as stopped:
        cli.main()
    assert stopped.value.code == 1
    printed = capsys.readouterr()
    everything = printed.out + printed.err + caplog.text
    for piece in (VALUE, VALUE[:12], VALUE[-12:]):
        assert piece not in everything
    assert "Traceback" not in everything
    errors = [text for text in printed.err.strip().splitlines() if text.startswith("error: ")]
    assert len(errors) == 1 and errors[0].startswith(f"error: {line}")
    # Nor does the error that ends the command keep the URL: it has no cause to print.
    assert stopped.value.__cause__ is None or VALUE not in str(stopped.value.__cause__)


@pytest.mark.parametrize("command", ["serve", "store init"])
def test_a_password_given_on_the_command_line_is_warned_of_and_not_shown(
    command: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store_url, _ = URLS["postgresql, unreachable"]
    monkeypatch.chdir(tmp_path_factory.mktemp("empty"))
    monkeypatch.delenv("PROBEOWL_STORE_URL", raising=False)
    monkeypatch.delenv("PROBEOWL_CONFIG", raising=False)
    monkeypatch.setattr(sys, "argv", ["owl", *COMMANDS[command], "--url", store_url])
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    assert stopped.value.code == 1
    printed = capsys.readouterr()
    assert VALUE not in printed.out + printed.err
    assert "warning: the store URL contains a password" in printed.err
    assert "Traceback" not in printed.err


def test_a_faults_traceback_never_lists_local_variables() -> None:
    # One of them can be the store URL. Typer shows none unless it is told to.
    assert cli.app.pretty_exceptions_show_locals is False
