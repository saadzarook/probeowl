# Author: @SaadZarook
"""owl store mask-pii beside sessions using the store, and what owl serve says at start (#214)."""

import threading
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Connection, Engine, update
from typer.testing import CliRunner

from probeowl.cli import main as cli
from probeowl.store.audit import list_events
from probeowl.store.runs import get_run
from probeowl.store.tables import LOCAL_WORKSPACE, runs
from probeowl.stored_masking import mask_stored_runs, mask_stored_runs_alongside
from tests.conftest import Setup
from tests.test_pii_subject import TOPUP, a_run, everything_stored, key_is_pii, pii_key_folder
from tests.test_store import engine, store_url  # noqa: F401  (the stores' fixtures)


def owl_mask(setup: Setup, folder: Path, *more: str) -> Any:
    url = setup.store.url.render_as_string(hide_password=False)
    return CliRunner().invoke(cli.app, ["store", "mask-pii", str(folder), "--url", url, *more])


def masked_events(setup: Setup) -> list[Any]:
    with setup.store.connect() as conn:
        return [e for e in list_events(conn, LOCAL_WORKSPACE) if e.action == "store_pii_masked"]


def test_each_run_is_masked_and_audited_in_its_own_transaction(
    setup: Setup, tmp_path: Path
) -> None:
    first, second = a_run(setup.client())["id"], a_run(setup.client())["id"]
    applied = owl_mask(setup, pii_key_folder(tmp_path), "--apply")
    assert applied.exit_code == 0, applied.output
    assert "Masked 2 runs." in applied.output
    # One event per run, each naming its run: never one event for the whole pass.
    events = masked_events(setup)
    assert sorted(e.run_id for e in events) == sorted([first, second])
    assert all(e.details == {"runs": [e.run_id]} for e in events)
    assert TOPUP not in everything_stored(setup, but_the_audit=True)


def test_stopped_half_way_what_is_done_stays_done_and_a_second_run_finishes(
    setup: Setup,
) -> None:
    ids = [a_run(setup.client())["id"] for _ in range(3)]
    key_is_pii(setup)
    seen: list[str] = []

    def stops_at_the_second(conn: Connection, run_id: str) -> None:
        seen.append(run_id)
        if len(seen) == 2:
            raise KeyboardInterrupt  # the person pressed Ctrl-C

    with pytest.raises(KeyboardInterrupt):
        mask_stored_runs_alongside(
            setup.store, LOCAL_WORKSPACE, setup.applications, stops_at_the_second
        )
    with setup.store.connect() as conn:
        subjects = [get_run(conn, LOCAL_WORKSPACE, run_id).subject for run_id in ids]
    # The first is masked; the second's transaction was rolled back whole; the third untouched.
    assert subjects == ["[masked]", TOPUP, TOPUP]

    changed, skipped, running = mask_stored_runs_alongside(
        setup.store, LOCAL_WORKSPACE, setup.applications, lambda conn, run_id: None
    )
    assert [c.run_id for c in changed] == ids[1:] and (skipped, running) == (0, 0)
    # And once more: nothing is left, so nothing is written.
    again = mask_stored_runs_alongside(
        setup.store, LOCAL_WORKSPACE, setup.applications, lambda conn, run_id: None
    )
    assert again == ([], 0, 0)


def test_a_run_still_running_is_left_for_its_own_session(setup: Setup, tmp_path: Path) -> None:
    run_id = a_run(setup.client())["id"]
    with setup.store.begin() as conn:
        conn.execute(
            update(runs).where(runs.c.id == run_id).values(status="running", finished_at=None)
        )
    applied = owl_mask(setup, pii_key_folder(tmp_path), "--apply")
    assert "1 run still running left as they are: run this again when they have finished" in (
        applied.output
    )
    assert "Nothing to mask." in applied.output
    assert masked_events(setup) == []
    with setup.store.connect() as conn:
        assert get_run(conn, LOCAL_WORKSPACE, run_id).subject == TOPUP


WARNING = (
    "warning: other sessions are using this store; masking is safe; their pages show the "
    "change after a reload"
)


def test_a_store_in_use_gets_a_warning_and_is_masked_all_the_same(
    setup: Setup, tmp_path: Path
) -> None:
    a_run(setup.client())  # just now: the audit shows the store is in use
    folder = pii_key_folder(tmp_path)
    assert WARNING not in owl_mask(setup, folder).output  # a dry run writes nothing
    applied = owl_mask(setup, folder, "--apply")
    assert applied.output.splitlines()[0] == WARNING
    assert "Masked 1 run." in applied.output


def test_a_quiet_store_gets_no_warning(
    setup: Setup, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a_run(setup.client())
    monkeypatch.setattr(cli, "_RECENT", timedelta(seconds=-1))  # nothing is that recent
    applied = owl_mask(setup, pii_key_folder(tmp_path), "--apply")
    assert WARNING not in applied.output and "Masked 1 run." in applied.output


def test_masking_while_another_session_reads_and_writes_the_same_store(
    setup: Setup,
    engine: Engine,  # noqa: F811  (the fixture imported above)
    tmp_path: Path,
) -> None:
    # On every store database: a team's store is a server, where sessions really are separate
    # connections. `engine` is SQLite here, and each server database in its CI job.
    setup = replace(setup, store=engine)
    api = setup.client()
    ids = [a_run(api)["id"] for _ in range(6)]
    folder = pii_key_folder(tmp_path)
    stop = threading.Event()
    answers: list[tuple[int, str]] = []

    def another_session() -> None:
        # As a page open on owl serve: the list, each run, and a new run now and then.
        turn = 0
        while not stop.is_set():
            for path in (
                "/api/runs?application=wallet&environment=prod",
                f"/api/runs/{ids[turn % 6]}",
            ):
                response = api.get(path)
                answers.append((response.status_code, response.text))
            if turn % 5 == 0:
                a_run(api)
            turn += 1

    reader = threading.Thread(target=another_session)
    reader.start()
    try:
        applied = owl_mask(setup, folder, "--apply")
    finally:
        stop.set()
        reader.join(timeout=30)
    assert applied.exit_code == 0, applied.output
    assert answers and {status for status, _ in answers} == {200}
    # Every one of the six is masked in the store; a run started meanwhile is caught next time.
    with setup.store.connect() as conn:
        assert {get_run(conn, LOCAL_WORKSPACE, run_id).subject for run_id in ids} == {"[masked]"}
    owl_mask(setup, folder, "--apply")
    assert "Nothing to mask." in owl_mask(setup, folder, "--apply").output


# --- owl serve, as it starts ------------------------------------------------------------------


def test_owl_serve_says_in_one_line_when_stored_runs_need_masking(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    a_run(setup.client())
    cli._say_runs_to_mask(setup.store, setup.applications, Path("probeowl"))
    assert capsys.readouterr().out == ""  # nothing to mask: it says nothing
    key_is_pii(setup)
    cli._say_runs_to_mask(setup.store, setup.applications, Path("probeowl"))
    assert capsys.readouterr().out.splitlines() == [
        "1 stored run, among the newest 200, holds values this configuration masks: they are "
        "masked as they are read; to mask them in the store, run: "
        "owl store mask-pii probeowl --apply"
    ]


def test_owl_serve_looks_only_at_the_newest_runs(setup: Setup) -> None:
    for _ in range(3):
        a_run(setup.client())
    key_is_pii(setup)
    with setup.store.connect() as conn:
        changed, _ = mask_stored_runs(conn, LOCAL_WORKSPACE, setup.applications, False, newest=2)
    assert len(changed) == 2
