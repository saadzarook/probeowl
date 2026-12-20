# Author: @SaadZarook
"""The store goes down, or refuses the login, under a running owl serve (#233)."""

import logging
import time
from typing import Any

import pytest
from sqlalchemy.exc import OperationalError, ProgrammingError
from typer.testing import CliRunner

import probeowl.runs as runs_module
from probeowl.api.app import create_app
from probeowl.cli import main as cli
from probeowl.cli import server
from probeowl.runs import STORE_LOST
from probeowl.store.audit import list_events
from probeowl.store.tables import LOCAL_WORKSPACE
from tests.conftest import Setup, local_client
from tests.test_runs import finished, start

# What a driver says, with everything the answer and the log must never hold.
HOST, LOGIN = "store.internal.example", "probeowl_store"
REFUSED = f'connection to server at "{HOST}" (10.0.0.5), port 5432 failed: Connection refused'
DENIED = f'connection failed: FATAL:  password authentication failed for user "{LOGIN}"'
DOWN = (
    "the store could not be reached: the connection was refused or timed out; "
    "check its database is up, and the host and port in $PROBEOWL_STORE_URL or --url"
)
NO_LOGIN = (
    "the store refused the login; check the login and password in $PROBEOWL_STORE_URL or --url"
)


def lost(text: str) -> OperationalError:
    return OperationalError("SELECT runs.id FROM runs", {}, Exception(text))


def fails_with(monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    def gone(*args: Any, **kwargs: Any) -> Any:
        raise error

    monkeypatch.setattr(runs_module, "get_run", gone)


@pytest.mark.parametrize(("said", "line"), [(REFUSED, DOWN), (DENIED, NO_LOGIN)])
def test_a_request_gets_a_503_with_one_fixed_line_and_the_log_the_same(
    said: str,
    line: str,
    setup: Setup,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = setup.client()
    run_id = start(client, value="tp_91f2b9")
    finished(client, run_id)
    fails_with(monkeypatch, lost(said))
    with caplog.at_level(logging.INFO):
        response = client.get(f"/api/runs/{run_id}")
    assert response.status_code == 503, response.text
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["detail"] == line
    # Never the driver's text, in the answer or in the log: it names the host and the login.
    assert f"GET /api/runs/{run_id} could not be answered: {line}" in caplog.text
    for never in (HOST, "10.0.0.5", LOGIN, "Traceback", "OperationalError"):
        assert never not in response.text and never not in caplog.text


def test_any_other_store_error_is_still_a_fault_to_see(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = setup.client()
    run_id = start(client, value="tp_91f2b9")
    finished(client, run_id)
    fails_with(monkeypatch, ProgrammingError("SELECT", {}, Exception("no such column: runs.x")))
    response = client.get(f"/api/runs/{run_id}")
    assert response.status_code == 500
    assert response.json()["detail"] == "An unexpected error occurred; see the ProbeOwl log."


def test_the_cli_prints_the_line_and_exits_2(setup: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    client = setup.client()
    monkeypatch.setattr(server, "client", lambda url: client)
    fails_with(monkeypatch, lost(REFUSED))
    args = ["validate", "topup", "tp_91f2b9", "--env", "prod"]
    result = CliRunner().invoke(cli.app, [*args, "--reason", "incident", "--reference", "W-1"])
    assert result.exit_code == 2, result.output
    assert DOWN in result.output
    assert HOST not in result.output and "Traceback" not in result.output


def test_a_run_in_flight_is_never_left_running(
    setup: Setup, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    service = setup.service()
    client = local_client(create_app(service, plans=setup.plans))
    real_save, saves, away = runs_module.save_run, [0], [True]

    def save(*args: Any, **kwargs: Any) -> None:
        saves[0] += 1
        # The run's first save, as it starts, gets through; then the store goes away.
        if away[0] and saves[0] > 1:
            raise lost(REFUSED)
        real_save(*args, **kwargs)

    monkeypatch.setattr(runs_module, "save_run", save)
    with caplog.at_level(logging.INFO):
        run_id = start(client, value="tp_91f2b9")
        for _ in range(200):  # the run stops, cannot be stored, and is kept
            if run_id in service._unsaved:
                break
            time.sleep(0.05)
        assert run_id in service._unsaved
        assert client.get(f"/api/runs/{run_id}").json()["status"] == "running"  # as last stored
        away[0] = False  # the store is back: the next read stores what was kept
        run = client.get(f"/api/runs/{run_id}").json()
    assert (run["status"], run["stop_reason"]) == ("not_checked", STORE_LOST)
    assert service._unsaved == {}
    with setup.store.connect() as conn:
        actions = [e.action for e in list_events(conn, LOCAL_WORKSPACE, run_id)]
    assert actions == ["run_started", "run_finished"]
    assert f"run {run_id} stopped: {DOWN}" in caplog.text
    assert f"run {run_id} is stored now that the store answers" in caplog.text
    for never in (HOST, "10.0.0.5", "Traceback"):
        assert never not in caplog.text
