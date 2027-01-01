# Author: @SaadZarook
"""The demo's two applications under owl demo: each planted case reads as its example does."""

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from probeowl.cli import defaults
from probeowl.cli import demo as demo_setup
from tests.test_owl_demo import client, finished, no_fakes, start

REAL_FAKES = demo_setup.fakes


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """owl demo as shipped, in a home of the test's own, with its two APIs up."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(defaults, "default_store_path", lambda: home / ".probeowl" / "store.db")
    monkeypatch.chdir(tmp_path)
    # Serving ends at once in a test, which would stop the APIs: they are started here instead.
    monkeypatch.setattr(demo_setup, "fakes", no_fakes)
    # owl demo sends ProbeOwl's log to its own file and the terminal: put back where it went, so a
    # later test's log lines are not written by this one's handlers.
    logger = logging.getLogger("probeowl")
    before = (list(logger.handlers), logger.level)
    app, kwargs, _ = start(monkeypatch)
    try:
        with REAL_FAKES():
            yield client(app, kwargs)
    finally:
        for handler in list(logger.handlers):
            if handler not in before[0]:
                logger.removeHandler(handler)
                handler.close()
        for handler in before[0]:
            logger.addHandler(handler)
        logger.setLevel(before[1])


def run(api: TestClient, application: str, probe: str, value: str, **more: Any) -> Any:
    body = {
        "application": application,
        "environment": "uat",
        "probe": probe,
        "value": value,
        "investigation": {"reason": "proactive_check"},
    }
    return finished(api, body | more)


def outcomes(result: Any) -> dict[str, str]:
    return {loc["location"]: loc["outcome"] for loc in result["locations"]}


def results(result: Any) -> dict[str, str]:
    return {e["title"]: e["result"] for e in result["expectations"]}


def rows(result: Any, location: str) -> list[dict[str, Any]]:
    [found] = [loc for loc in result["locations"] if loc["location"] == location]
    return list(found["evidence"]["rows"])


# dev/seed/PLANTED.md, as examples/ reports each case on the real test databases.


def test_the_top_up_with_no_ledger_entries_fails_on_the_ledger(api: TestClient) -> None:
    result = run(api, "demo_wallet", "topup_completed", "tp_91f2c7")
    assert result["status"] == "failed"
    assert outcomes(result) == {
        "record": "found",
        "payment": "found",
        "webhook": "found",
        "ledger": "missing",
    }
    assert results(result) == {
        "The top-up has a status we know": "pass",
        "The provider charged the top-up's amount": "pass",
        "The provider charged in the top-up's currency": "pass",
        "The provider's webhook arrived": "pass",
        "The ledger has exactly one double entry": "fail",
        "The ledger's credits equal its debits": "skip",
        "No ledger entry was linked to a failed top-up": "skip",
        "The provider did not capture a failed top-up": "skip",
    }
    assert len(rows(result, "webhook")) == 2


def test_the_healthy_top_up_passes_and_its_amounts_are_exact(api: TestClient) -> None:
    result = run(api, "demo_wallet", "topup_completed", "tp_91f2b9")
    assert result["status"] == "passed"
    assert set(outcomes(result).values()) == {"found"}
    # As a real system's decimal reads, and the same text in the database, the API and the ledger.
    assert rows(result, "record")[0]["amount"] == "200.00"
    assert rows(result, "payment")[0]["amount"] == "200.00"
    # The ledger's columns are named as Oracle names them.
    assert sorted((r["DIRECTION"], r["AMOUNT"]) for r in rows(result, "ledger")) == [
        ("credit", "200.00"),
        ("debit", "200.00"),
    ]
    assert rows(result, "record")[0]["customer_email"] == "[masked]"


def test_the_top_up_with_no_ledger_link_shows_the_ledger_blocked(api: TestClient) -> None:
    result = run(api, "demo_wallet", "topup_completed", "tp_93b001")
    assert outcomes(result)["ledger"] == "blocked"
    assert result["status"] == "failed"


def test_the_visitor_with_three_cards_gives_three_issues(api: TestClient) -> None:
    result = run(api, "demo_card_access", "visitor_cards", "VP00012931")
    assert outcomes(result) == {"profile": "found", "cards": "found", "controller": "found"}
    failed = {
        e["title"]: [row["label"] for row in e["rows"]]
        for e in result["expectations"]
        if e["result"] == "fail"
    }
    assert failed == {
        "At most one active card": ["C204518", "C198220"],
        "No active card is past its end date": ["C198220"],
        "The door controller agrees with the database": ["C177031"],
    }


def test_production_in_the_demo_is_production(api: TestClient) -> None:
    body = {
        "application": "demo_wallet",
        "environment": "prod",
        "probe": "topup_completed",
        "value": "tp_91f2c7",
        "investigation": {"reason": "proactive_check"},
    }
    assert api.post("/api/runs", json=body).status_code == 422
    body["investigation"] = {"reason": "incident", "reference": "DEMO-1"}
    assert finished(api, body)["status"] == "failed"


def test_the_runbooks_reviewed_read_query_runs_on_the_bundled_file(api: TestClient) -> None:
    result = run(api, "demo_wallet", "topup_completed", "tp_91f2c7")
    steps = f"/api/runs/{result['id']}/runbooks/topup_not_credited/steps"
    ran = api.post(f"{steps}/check-outbox/run", json={})
    assert ran.status_code == 200, ran.text
    found = ran.json()["result"]
    assert found["outcome"] == "found"
    assert [event["status"] for event in found["evidence"]["rows"]] == ["failed"]
    # As in the example: a query nobody reviewed is copy only, and it is Oracle's besides.
    unreviewed = api.post(f"{steps}/check-locks/run", json={})
    assert unreviewed.status_code == 422
    assert unreviewed.json()["detail"] == "this step is copy only: not reviewed yet"
