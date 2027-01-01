# Author: @SaadZarook
"""What owl store upgrade says, and one wording for a store left at an older release (#214)."""

import shutil
from pathlib import Path

import pytest
from alembic import command
from typer.testing import CliRunner

from probeowl.cli import main as cli
from probeowl.cli.defaults import STORE_URL_VARIABLE
from probeowl.store import migrate
from probeowl.store.engine import StoreUrl, create_store_engine

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
runner = CliRunner()


def store_at(revision: str, path: Path) -> str:
    """A SQLite store as an older release left it."""
    url = f"sqlite:///{path}"
    engine = create_store_engine(StoreUrl(url))
    config = migrate._config(url)  # as an older release did
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, revision)
    engine.dispose()
    return url


def test_an_upgrade_says_from_and_to_and_what_to_run_next(tmp_path: Path) -> None:
    url = store_at("0010", tmp_path / "store.db")
    result = runner.invoke(cli.app, ["store", "upgrade", "--url", url])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0] == f"Store ready: {tmp_path / 'store.db'}"
    assert lines[1] == "Upgraded its schema from 0010 to 0012. Runs stored before are kept."
    assert lines[2].startswith("Next: owl store mask-pii <config folder> lists stored runs")


def test_a_second_upgrade_says_there_is_nothing_to_do(tmp_path: Path) -> None:
    url = store_at("head", tmp_path / "store.db")
    result = runner.invoke(cli.app, ["store", "upgrade", "--url", url])
    assert result.output.splitlines()[1:] == ["Already at schema 0012: nothing to upgrade."]


def test_a_new_store_is_only_ready(tmp_path: Path) -> None:
    result = runner.invoke(cli.app, ["store", "init", "--url", f"sqlite:///{tmp_path / 'new.db'}"])
    assert result.output.splitlines() == [f"Store ready: {tmp_path / 'new.db'}"]


def test_connector_add_gives_owl_serves_line_for_a_store_left_at_an_older_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "config"
    shutil.copytree(EXAMPLES, folder)
    monkeypatch.setenv(STORE_URL_VARIABLE, store_at("0010", tmp_path / "old.db"))
    monkeypatch.setattr("probeowl.cli.connector.check_keychain", lambda: None)
    args = ["connector", "add", "--config", str(folder), "--application", "wallet"]
    result = runner.invoke(cli.app, args, input="reports_db\n")
    assert result.exit_code != 0
    assert str(result.exception) == (
        "the change could not be audited: the store schema is at 0010, this release needs "
        "0012; run: owl store upgrade"
    )
    assert "Connector id" not in result.output
