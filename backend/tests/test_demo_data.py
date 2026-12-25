# Author: @SaadZarook
"""The demo's bundled data file: what the seed of the test databases says, and nothing else."""

import importlib.util
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from types import ModuleType

import pytest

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
