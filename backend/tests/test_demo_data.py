# Author: @SaadZarook
"""The demo's bundled data file: what the seed of the test databases says, and nothing else."""

import hashlib
import importlib.util
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType

import pytest

from probeowl.connectors.demo import DemoAdapter, demo_data_file
from probeowl.connectors.sql import SqlLimits
from probeowl.demo import data
from probeowl.errors import ConfigError, GuardViolation

BACKEND = Path(__file__).resolve().parents[1]
BUNDLED = BACKEND / "probeowl" / "demo" / "demo.db"


def load_builder() -> ModuleType:
    path = BACKEND.parent / "dev" / "demo" / "build_data.py"
    spec = importlib.util.spec_from_file_location("build_demo_data", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


builder = load_builder()


def contents(path: Path) -> list[str]:
    """The file as the statements that would make it: its tables, indexes and rows."""
    with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as file:
        return list(file.iterdump())


@pytest.fixture
def bundled() -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(f"file:{BUNDLED.as_posix()}?mode=ro", uri=True)) as file:
        yield file


def test_the_bundled_file_is_what_the_seed_builds(tmp_path: Path) -> None:
    builder.build(tmp_path / "fresh.db")
    assert contents(BUNDLED) == contents(tmp_path / "fresh.db"), (
        "backend/probeowl/demo/demo.db and dev/seed disagree; run: "
        "cd backend && uv run python ../dev/demo/build_data.py"
    )


def test_it_holds_the_planted_cases(bundled: sqlite3.Connection) -> None:
    # dev/seed/PLANTED.md: the top-up with no ledger entries, the one with no ledger link, and
    # the visitor whose three cards give three issues.
    [(link,)] = bundled.execute("SELECT ledger_txn_id FROM topups WHERE id = 'tp_91f2c7'")
    assert link == "lt_55e1a0"
    assert bundled.execute("SELECT * FROM LEDGER_ENTRIES WHERE TXN_ID = ?", [link]).fetchall() == []
    assert bundled.execute(
        "SELECT ledger_txn_id FROM topups WHERE id = 'tp_93b001'"
    ).fetchall() == [(None,)]
    cards = bundled.execute(
        "SELECT card_id, status FROM cards WHERE visitor_profile_id = 'VP00012931' ORDER BY 1"
    ).fetchall()
    assert cards == [("C177031", "revoked"), ("C198220", "active"), ("C204518", "active")]


def test_what_is_valid_in_the_seed_stays_valid_whenever_the_demo_runs(
    bundled: sqlite3.Connection,
) -> None:
    # The seed dates rows from the moment of seeding; a file in a wheel cannot. The expired card
    # is already expired, and the valid ones stay valid for years.
    dates = dict(bundled.execute("SELECT card_id, valid_to FROM cards"))
    assert dates["C198220"] < "2026-12-01"
    assert dates["C204518"] > "2036-01-01" and dates["C177031"] > "2036-01-01"


def test_a_seed_that_reads_the_clock_another_way_stops_the_build() -> None:
    with pytest.raises(SystemExit, match="reads the clock in a way this build does not know"):
        builder.fixed_times("INSERT INTO t VALUES (GETDATE())")


def test_every_email_is_invented(bundled: sqlite3.Connection) -> None:
    emails = [e for (e,) in bundled.execute("SELECT customer_email FROM topups")]
    emails += [e for (e,) in bundled.execute("SELECT email FROM visitor_profile")]
    assert emails and all(email.endswith("@example.com") for email in emails)


def test_the_fake_apis_are_found_and_the_wheel_carries_the_same_two() -> None:
    from probeowl.demo import FAKES, fakes_folder

    assert all((fakes_folder() / name).is_file() for name in FAKES)
    carried = (BACKEND / "pyproject.toml").read_text(encoding="utf-8")
    for name in FAKES:
        assert f'"../dev/fakes/{name}" = "probeowl/demo/fakes/{name}"' in carried


# --- owl demo's copy, its dates moved to now (#315) --------------------------------------------

NOW = datetime(2027, 3, 9, 15, 30, 0, tzinfo=UTC)


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    return tmp_path


def test_the_checksum_in_the_code_is_the_committed_files() -> None:
    assert data.BUNDLED == BUNDLED
    assert hashlib.sha256(BUNDLED.read_bytes()).hexdigest() == data.BUNDLED_SHA256, (
        "backend/probeowl/demo/demo.db changed: put the checksum build_data.py prints in "
        "probeowl/demo/data.py"
    )
    assert data.ANCHOR == builder.ANCHOR


def test_the_copy_is_one_file_at_a_fixed_path_and_the_bundled_file_never_changes(
    home: Path,
) -> None:
    before = (BUNDLED.read_bytes(), BUNDLED.stat().st_mtime_ns)
    written = data.fresh_copy(now=NOW)
    assert written == demo_data_file() == home / ".probeowl" / "demo" / "data.db"
    # One file: nothing else is left in the demo's folder, and nothing beside the bundled file.
    assert [path.name for path in written.parent.iterdir()] == ["data.db"]
    assert (BUNDLED.read_bytes(), BUNDLED.stat().st_mtime_ns) == before
    # Each start replaces it: yesterday's copy is not kept.
    again = data.fresh_copy(now=NOW + timedelta(days=1))
    assert again == written and [path.name for path in written.parent.iterdir()] == ["data.db"]


def test_a_bundled_file_with_another_checksum_is_not_copied(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = tmp_path / "other.db"
    other.write_bytes(BUNDLED.read_bytes() + b"\0")
    monkeypatch.setattr(data, "BUNDLED", other)
    with pytest.raises(ConfigError, match="is not the file ProbeOwl was built with"):
        data.fresh_copy(now=NOW)
    assert not demo_data_file().exists()


def test_at_the_anchor_the_copy_holds_what_the_bundled_file_holds(home: Path) -> None:
    assert contents(data.fresh_copy(now=data.ANCHOR)) == contents(BUNDLED)


def test_every_date_moves_by_one_amount_so_the_newest_record_is_minutes_old(home: Path) -> None:
    moved = NOW - data.ANCHOR
    with (
        closing(sqlite3.connect(data.fresh_copy(now=NOW))) as copy,
        closing(sqlite3.connect(f"file:{BUNDLED.as_posix()}?mode=ro", uri=True)) as bundled,
    ):
        for table, column in [
            ("topups", "created_at"),
            ("topup_status_history", "changed_at"),
            ("provider_webhooks", "received_at"),
            ("outbox_events", "created_at"),
            ("LEDGER_ENTRIES", "POSTED_AT"),
            ("visitor_profile", "created_at"),
        ]:
            query = f"SELECT {column} FROM {table} ORDER BY rowid"
            was = [datetime.fromisoformat(v) for (v,) in bundled.execute(query)]
            now = [datetime.fromisoformat(v) for (v,) in copy.execute(query)]
            assert now == [value + moved for value in was], (table, column)
        # A date moves by the same number of whole days.
        for column in ("valid_from", "valid_to"):
            query = f"SELECT {column} FROM cards ORDER BY rowid"
            was_dates = [datetime.fromisoformat(v).date() for (v,) in bundled.execute(query)]
            now_dates = [datetime.fromisoformat(v).date() for (v,) in copy.execute(query)]
            assert now_dates == [d + timedelta(days=moved.days) for d in was_dates]
        # The newest top-up was made minutes before now, and nothing that was past is ahead.
        [(newest,)] = copy.execute("SELECT max(created_at) FROM topups")
        age = NOW.replace(tzinfo=None) - datetime.fromisoformat(newest)
        assert timedelta(0) < age < timedelta(minutes=30)
        # Nothing but dates changed: every other value is the bundled file's.
        ids = "SELECT id, amount, currency, status, customer_email FROM topups ORDER BY id"
        assert copy.execute(ids).fetchall() == bundled.execute(ids).fetchall()


def test_the_planted_cases_keep_their_order_and_their_meaning(home: Path) -> None:
    with (
        closing(sqlite3.connect(data.fresh_copy(now=NOW))) as copy,
        closing(sqlite3.connect(f"file:{BUNDLED.as_posix()}?mode=ro", uri=True)) as bundled,
    ):
        order = "SELECT id FROM topups ORDER BY created_at, id"
        assert copy.execute(order).fetchall() == bundled.execute(order).fetchall()
        # The top-up with no ledger entries, and the one with no ledger link.
        [(link,)] = copy.execute("SELECT ledger_txn_id FROM topups WHERE id = 'tp_91f2c7'")
        assert (
            copy.execute("SELECT * FROM LEDGER_ENTRIES WHERE TXN_ID = ?", [link]).fetchall() == []
        )
        assert copy.execute(
            "SELECT ledger_txn_id FROM topups WHERE id = 'tp_93b001'"
        ).fetchall() == [(None,)]
        # The expired card is still expired today, and the valid ones valid for years.
        today = f"{NOW:%Y-%m-%d}"
        dates = dict(copy.execute("SELECT card_id, valid_to FROM cards"))
        assert dates["C198220"] < today
        assert dates["C204518"] > today and dates["C177031"] > today


def test_the_connector_reads_the_copy_and_refuses_to_write_it(home: Path) -> None:
    data.fresh_copy(now=NOW)
    adapter = DemoAdapter(SqlLimits(statement_timeout_s=1))
    try:
        newest = adapter.lookup("SELECT max(created_at) AS newest FROM topups", {}, 1).rows
        assert str(newest[0]["newest"]).startswith("2027-03-09 15:")
        with pytest.raises(GuardViolation):
            adapter.lookup("UPDATE topups SET status = 'x'", {}, 1)
        # Past the statement guard, the file itself refuses: it is opened read-only.
        connection = adapter._connect()
        try:
            with pytest.raises(sqlite3.Error):
                connection.execute("UPDATE topups SET status = 'x'")
        finally:
            connection.close()
    finally:
        adapter.close()
