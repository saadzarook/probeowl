# Author: @SaadZarook
"""A store whose driver is not installed: one line naming the install command (#209)."""

import sys

import pytest

from probeowl.cli import main as cli
from probeowl.errors import ConfigError
from probeowl.store.engine import StoreUrl, create_store_engine

URL = "postgresql+psycopg://probeowl:not-a-real-password@127.0.0.1:1/probeowl"
LINE = (
    "a postgresql store needs a driver that is not installed (psycopg); "
    'install it with: uv tool install "probeowl[postgresql]"'
)


@pytest.fixture
def no_psycopg(monkeypatch: pytest.MonkeyPatch) -> None:
    # As in the wheel, which has no PostgreSQL driver: the dev environment has one.
    monkeypatch.setitem(sys.modules, "psycopg", None)


def test_a_missing_driver_names_the_extra_and_never_the_url(no_psycopg: None) -> None:
    with pytest.raises(ConfigError) as refused:
        create_store_engine(StoreUrl(URL))
    assert str(refused.value) == LINE
    assert "not-a-real-password" not in str(refused.value)


@pytest.mark.parametrize("command", [["serve"], ["store", "init"], ["store", "upgrade"]])
def test_owl_says_it_in_one_line_and_exits_1(
    command: list[str],
    no_psycopg: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path_factory.mktemp("empty"))
    monkeypatch.setenv("PROBEOWL_STORE_URL", URL)
    monkeypatch.delenv("PROBEOWL_CONFIG", raising=False)
    monkeypatch.setattr(sys, "argv", ["owl", *command])
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    assert stopped.value.code == 1
    err = capsys.readouterr().err
    assert err.strip().splitlines()[-1] == f"error: {LINE}"
    assert "Traceback" not in err and "not-a-real-password" not in err
