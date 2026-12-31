# Author: @SaadZarook
"""Probe by example: checks proposed from healthy records (#307, docs/v0.4.md).

A masked field makes no proposal of any kind and is never read; the route reads stored runs
only, so it starts no run and asks no connector anything.
"""

import json
from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from probeowl.errors import ConnectorError, RequestError
from probeowl.model.catalog import Column, ColumnRole
from probeowl.model.entity import Entity
from probeowl.model.run import Run, RunStatus
from probeowl.proposals import propose
from tests.conftest import Setup
from tests.proposal_mocks import EXAMPLES, MOCKS_PATH, proposal_mocks
from tests.test_runs import finished
from tests.wallet_fakes import TOPUPS

URL = "/api/applications/wallet/proposals"
# Values no proposal may hold: the customer's email, and the marker a masked value is stored as.
EMAIL = "c.customer@example.com"


@pytest.fixture
def healthy(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Three healthy top-ups: the planted one, and two more with other amounts."""
    for topup_id, topup in EXAMPLES.items():
        monkeypatch.setitem(TOPUPS, topup_id, topup)
    return ["tp_91f2b9", *EXAMPLES]


def run_of(api: TestClient, value: str, environment: str = "uat", **more: Any) -> str:
    body = {
        "application": "wallet",
        "environment": environment,
        "probe": "topup_completed",
        "value": value,
        "investigation": {"reason": "proactive_check", "reference": "WALLET-482"},
    }
    response = api.post("/api/runs", json=body | more)
    assert response.status_code == 202, response.text
    run_id = str(response.json()["id"])
    finished(api, run_id)
    return run_id


def proposed(api: TestClient, runs: list[str]) -> dict[str, Any]:
    response = api.post(URL, json={"entity": "topup", "runs": runs})
    assert response.status_code == 200, response.text
    found: dict[str, Any] = response.json()
    return found


def rules(found: dict[str, Any]) -> list[str]:
    return [proposal["rule"] for proposal in found["proposals"]]


def left_out(found: dict[str, Any], reason: str) -> set[tuple[str, str | None]]:
    return {(n["location"], n["field"]) for n in found["not_proposed"] if n["reason"] == reason}


def with_topup(setup: Setup, **locations: dict[str, Any]) -> Entity:
    """The top-up entity with some locations changed, as an edit to its file would."""
    app = setup.applications["wallet"]
    entity = app.entities["topup"]
    changed = entity.model_copy(
        update={
            "locations": {
                name: location.model_copy(update=locations.get(name, {}))
                for name, location in entity.locations.items()
            }
        }
    )
    app.entities["topup"] = changed
    return changed


# --- What is proposed -------------------------------------------------------------------------


def test_three_healthy_top_ups_propose_what_holds_for_all_of_them(
    setup: Setup, healthy: list[str]
) -> None:
    api = setup.client()
    runs = [run_of(api, value) for value in healthy]
    found = proposed(api, runs)
    assert found["examples"] == [
        {"run": run, "subject": value, "found": 4, "locations": 4, "not_read": None}
        for run, value in zip(runs, healthy, strict=True)
    ]
    by_rule = {proposal["rule"]: proposal for proposal in found["proposals"]}
    # The issue's acceptance test: both are proposed, held for 3 of 3, and so pre-ticked.
    amount = by_rule["payment.amount == record.amount"]
    assert amount["sentence"] == "The provider payment's amount equals the top-up's amount"
    assert amount["kind"] == "same_across_systems"
    assert amount["held_for"] == runs and amount["holds_for_all"] is True
    assert [v["value"] for v in amount["values"]] == ["200.00", "75.50", "1200.00"]
    entries = by_rule["count(ledger) == 2"]
    assert entries["sentence"] == "There are exactly 2 ledger entries"
    assert entries["kind"] == "count" and entries["held_for"] == runs
    assert [v["value"] for v in entries["values"]] == ["2", "2", "2"]
    assert entries["tree"]["left"]["rows"] == {"location": "ledger", "field": None, "where": None}
    # In order of preference, and a count that differs is a range, never one example's number.
    assert rules(found) == [
        "payment.amount == record.amount",
        "payment.currency == record.currency",
        "count(webhook) >= 1",
        "count(ledger) == 2",
        "count(ledger where direction == 'credit') == 1",
        "count(ledger where direction == 'debit') == 1",
        "record.status in ['succeeded']",
        "payment.status in ['captured']",
    ]
    # Never an exact value of one record: no rule names an amount, an ID or a time.
    for rule in rules(found):
        assert not any(text in rule for text in ("200", "75.5", "1200", "tp_", "pay_", "lt_"))
    assert left_out(found, "one_record_only") == {
        ("record", "topup_id"),
        ("record", "provider_payment_id"),
        ("record", "ledger_txn_id"),
        ("record", "created_at"),
    }
    # The amount is expected to vary, but it is read by "equal across systems": not left out.
    assert left_out(found, "expected_to_vary") == set()
    assert left_out(found, "not_found_in_every_example") == set()


def test_what_held_for_most_is_proposed_unticked_and_a_location_not_found_is_left_out(
    setup: Setup, healthy: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # One example's provider answered in another currency, and it never reached the ledger.
    odd = TOPUPS[healthy[2]] | {"currency": "EUR", "txn": None, "ledger": 0}
    monkeypatch.setitem(TOPUPS, healthy[2], odd)
    payment = setup.fakes["checkout_api"].answer
    setup.fakes["checkout_api"].answer = lambda lookup, p: [
        row | ({"currency": "EUR"} if row["id"] == odd["pay"] else {}) for row in payment(lookup, p)
    ]
    api = setup.client()
    runs = [run_of(api, value) for value in healthy]
    found = proposed(api, runs)
    [currency] = [
        p for p in found["proposals"] if p["rule"] == "payment.currency == record.currency"
    ]
    assert currency["held_for"] == runs[:2] and currency["holds_for_all"] is False
    assert [v["value"] for v in currency["values"]] == ["USD", "USD", "EUR"]
    assert left_out(found, "not_found_in_every_example") == {("ledger", None)}
    assert not any("ledger" in rule for rule in rules(found))
    assert found["examples"][2]["found"] == 3


def test_a_field_expected_to_vary_is_named_and_gets_no_value_proposal(
    setup: Setup, healthy: list[str]
) -> None:
    with_topup(setup, payment={"expected_to_vary": ["amount", "status"]})
    api = setup.client()
    found = proposed(api, [run_of(api, value) for value in healthy])
    assert ("payment", "status") in left_out(found, "expected_to_vary")
    assert not any(rule.startswith("payment.status") for rule in rules(found))


def test_a_status_column_is_known_by_its_role_in_the_catalog_whatever_its_name(
    setup: Setup, healthy: list[str]
) -> None:
    # Without the marks, neither field is proposed about: the first test's list holds that.
    app = setup.applications["wallet"]
    assert app.catalog is not None
    marks = {"topups": "payment_method", "ledger_entries": "account"}
    tables = [
        table.model_copy(
            update={
                "columns": table.columns
                | {marks[table.table]: Column(roles=[ColumnRole.STATUS], values=[])}
            }
        )
        if table.table in marks
        else table
        for table in app.catalog.tables
    ]
    assert {t.table for t in tables} >= set(marks)
    setup.applications["wallet"] = replace(
        app, catalog=app.catalog.model_copy(update={"tables": tables})
    )
    api = setup.client()
    found = proposed(api, [run_of(api, value) for value in healthy])
    assert "record.payment_method in ['apple_pay']" in rules(found)
    assert "count(ledger where account == 'wallet:u_1') == 2" in rules(found)
    # A column nobody marked still goes by its name.
    assert "record.status in ['succeeded']" in rules(found)
    assert not any("app_version" in rule or "user_id" in rule for rule in rules(found))


# --- Masked fields ----------------------------------------------------------------------------


def test_a_masked_field_makes_no_proposal_of_any_kind_and_is_only_named(
    setup: Setup, healthy: list[str]
) -> None:
    # Each kind of proposal has a field it would use, and each is masked here: the currency
    # (same across systems), the direction (a count's filter) and the status (one of).
    with_topup(
        setup,
        record={"pii": ["customer_email", "currency", "status"]},
        payment={"mask": ["customer.email", "customer.phone", "status"]},
        ledger={"pii": ["direction"]},
    )
    api = setup.client()
    found = proposed(api, [run_of(api, value) for value in healthy])
    # A count reads no value, so it is still proposed for a location that has masked fields.
    assert rules(found) == [
        "payment.amount == record.amount",
        "count(webhook) >= 1",
        "count(ledger) == 2",
    ]
    assert left_out(found, "pii") == {
        ("record", "customer_email"),
        ("record", "currency"),
        ("record", "status"),
        ("payment", "customer"),
        ("payment", "id"),
        ("payment", "status"),
        ("ledger", "direction"),
    }
    # By name only: nothing of a masked field's value, and not the marker it is stored as.
    text = json.dumps(found)
    assert "[masked]" not in text and EMAIL not in text
    named = {(n["location"], n["field"]) for n in found["not_proposed"]}
    for proposal in found["proposals"]:
        used = json.dumps(proposal["tree"]) + proposal["rule"] + (proposal["sentence"] or "")
        for location, field in left_out(found, "pii"):
            assert f"{location}.{field}" not in used
            assert (location, field) in named


def test_a_masked_field_is_never_read_even_when_a_run_holds_its_value(
    setup: Setup, healthy: list[str]
) -> None:
    # Runs in hand with real values in fields the entity now masks, as nothing stored could be:
    # were a masked field read at all, these values would make proposals of every kind.
    api = setup.client()
    service = setup.service()
    runs: list[Run] = [service.get(run_of(api, value)) for value in healthy]
    entity = with_topup(
        setup,
        record={"pii": ["customer_email", "currency", "status", "amount"]},
        ledger={"pii": ["direction"]},
    )
    found = propose(setup.applications["wallet"], entity, runs)
    assert [proposal.rule for proposal in found.proposals] == [
        "count(webhook) >= 1",
        "count(ledger) == 2",
        "payment.status in ['captured']",
    ]
    text = found.model_dump_json()
    for value in ("succeeded", "credit", "debit", "USD", "200.00", "75.50", "1200.00"):
        assert value not in text
    masked = {(n.location, n.field) for n in found.not_proposed if n.reason == "pii"}
    assert {("record", "status"), ("record", "amount"), ("ledger", "direction")} <= masked


def test_a_value_stored_masked_stays_out_when_the_entity_no_longer_masks_it(
    setup: Setup, healthy: list[str]
) -> None:
    with_topup(setup, record={"pii": ["customer_email", "status"]})
    api = setup.client()
    runs = [run_of(api, value) for value in healthy]
    with_topup(setup, record={"pii": ["customer_email"]})
    found = proposed(api, runs)
    assert ("record", "status") in left_out(found, "pii")
    assert not any(rule.startswith("record.status") for rule in rules(found))
    assert "[masked]" not in json.dumps(found)


def test_a_pii_identifier_is_never_proposed_about(setup: Setup) -> None:
    # Card access: the email finds a visitor and is PII, so it is masked wherever it shows.
    api = setup.client()
    body = {
        "application": "card_access",
        "environment": "uat",
        "probe": "visitor_cards",
        "investigation": {"reason": "proactive_check"},
    }
    runs = []
    for _ in range(2):
        response = api.post("/api/runs", json=body | {"value": "VP00012931"})
        assert response.status_code == 202, response.text
        runs.append(str(response.json()["id"]))
        finished(api, runs[-1])
    response = api.post(
        "/api/applications/card_access/proposals", json={"entity": "visitor", "runs": runs}
    )
    assert response.status_code == 200, response.text
    found = response.json()
    assert ("profile", "email") in left_out(found, "pii")
    text = json.dumps(found)
    assert "contractor.one@example.com" not in text and "[masked]" not in text
    assert "count(cards where status == 'active') == 2" in rules(found)


# --- The route --------------------------------------------------------------------------------


def test_the_route_starts_no_run_and_asks_no_connector_anything(
    setup: Setup, healthy: list[str]
) -> None:
    api = setup.client()
    runs = [run_of(api, value) for value in healthy]
    asked = {name: len(fake.calls) for name, fake in setup.fakes.items()}
    listed = api.get("/api/runs", params={"application": "wallet", "environment": "uat"}).json()
    audited = api.get("/api/audit").json()["events"]
    with setup.store.connect() as conn:
        stored = conn.exec_driver_sql("SELECT id FROM runs").fetchall()

    for _ in range(3):
        proposed(api, runs)

    # No connector was asked anything more, no plan was read, and nothing was run or audited.
    assert {name: len(fake.calls) for name, fake in setup.fakes.items()} == asked
    assert setup.plans.opened == [] and setup.plans.asked == []
    again = api.get("/api/runs", params={"application": "wallet", "environment": "uat"}).json()
    assert again == listed and len(again["runs"]) == 3
    assert api.get("/api/audit").json()["events"] == audited
    with setup.store.connect() as conn:
        assert conn.exec_driver_sql("SELECT id FROM runs").fetchall() == stored


def test_the_route_refuses_runs_it_cannot_use_together(setup: Setup, healthy: list[str]) -> None:
    api = setup.client()
    first, second = (run_of(api, value) for value in healthy[:2])
    in_prod = run_of(api, healthy[2], environment="prod")

    def refused(runs: list[str], entity: str = "topup", url: str = URL) -> tuple[int, str]:
        response = api.post(url, json={"entity": entity, "runs": runs})
        assert response.headers["content-type"].startswith("application/problem+json")
        return response.status_code, response.json()["detail"]

    assert refused([first, second, in_prod]) == (
        422,
        f"run {in_prod} ran in prod, and run {first} in uat",
    )
    assert refused([first, first]) == (422, "each example is a different run")
    assert refused([first, "no-such-run"])[0] == 404
    assert refused([first, second], entity="nobody") == (404, "wallet has no entity named nobody")
    assert refused([first, second], url="/api/applications/nowhere/proposals")[0] == 404
    # A run of another application is not this one's to read.
    assert refused(
        [first, second], entity="visitor", url="/api/applications/card_access/proposals"
    ) == (404, f"card_access has no run {first}")
    # 2 or 3 examples: fewer says nothing, and more is more runs than one press may start.
    assert refused([first])[0] == 422
    assert refused([first, second, in_prod, "another"])[0] == 422


def test_a_run_of_another_entity_or_one_not_finished_is_refused(
    setup: Setup, healthy: list[str]
) -> None:
    api = setup.client()
    service = setup.service()
    runs = [service.get(run_of(api, value)) for value in healthy[:2]]
    app = setup.applications["wallet"]
    other = app.entities["topup"].model_copy(update={"entity": "refund"})
    with pytest.raises(RequestError, match="is a run of topup, not of refund"):
        propose(app, other, runs)
    unfinished = runs[1].model_copy(
        update={"status": RunStatus.SKIPPED, "skip_reason": "kill switch", "locations": []}
    )
    with pytest.raises(RequestError, match="is skipped: an example is a run that finished"):
        propose(app, app.entities["topup"], [runs[0], unfinished])


# --- An example that couldn't be read (#323) --------------------------------------------------

LOCK = "a lock was not granted in time: another session holds it"


def unread_run(setup: Setup, api: TestClient, value: str) -> str:
    """A run of value whose root lookup is refused on a lock, as SQL Server does with no wait."""
    answer = setup.fakes["wallet_db"].answer

    def locked(lookup: str, p: Mapping[str, object]) -> list[dict[str, Any]]:
        if "provider_webhooks" not in lookup and value in p.values():
            raise ConnectorError(LOCK)
        return answer(lookup, p)

    setup.fakes["wallet_db"].answer = locked
    try:
        return run_of(api, value)
    finally:
        setup.fakes["wallet_db"].answer = answer


def test_an_example_whose_lookup_failed_is_named_and_the_rest_are_proposed_from(
    setup: Setup, healthy: list[str]
) -> None:
    api = setup.client()
    read = [run_of(api, value) for value in healthy[:2]]
    unread = unread_run(setup, api, healthy[2])
    stored = api.get(f"/api/runs/{unread}").json()
    assert [r["outcome"] for r in stored["locations"]] == ["error", "blocked", "blocked", "blocked"]

    found = proposed(api, [read[0], unread, read[1]])

    # Every example comes back, in the order asked; only the unread one says why.
    assert [e["run"] for e in found["examples"]] == [read[0], unread, read[1]]
    assert [e["not_read"] for e in found["examples"]] == [
        None,
        {"location": "record", "title": "Top-up record", "reason": LOCK},
        None,
    ]
    # Nothing counts it: what is proposed is what the two-example answer proposes.
    alone = proposed(api, read)
    assert found["proposals"] == alone["proposals"]
    assert found["not_proposed"] == alone["not_proposed"]
    for proposal in found["proposals"]:
        assert unread not in proposal["held_for"]
        assert unread not in [value["run"] for value in proposal["values"]]
    assert any(proposal["holds_for_all"] for proposal in found["proposals"])


def test_fewer_than_two_examples_read_is_refused_and_names_each(
    setup: Setup, healthy: list[str]
) -> None:
    api = setup.client()
    read = run_of(api, healthy[0])
    unread = unread_run(setup, api, healthy[1])
    response = api.post(URL, json={"entity": "topup", "runs": [read, unread]})
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["detail"] == (
        f"2 examples must be read, and only 1 was: {healthy[1]} couldn't be read "
        f"(Top-up record: {LOCK})"
    )
    assert [e["field"] for e in response.json()["errors"]] == ["examples"]


def test_a_missing_record_is_an_answer_not_an_example_unread(
    setup: Setup, healthy: list[str]
) -> None:
    api = setup.client()
    runs = [run_of(api, healthy[0]), run_of(api, healthy[1]), run_of(api, "tp_000000")]
    found = proposed(api, runs)
    assert [e["not_read"] for e in found["examples"]] == [None, None, None]
    assert found["examples"][2]["found"] == 0


# --- The web mocks ----------------------------------------------------------------------------


def test_the_web_mocks_answer_as_the_backend_does() -> None:
    written = MOCKS_PATH.read_text(encoding="utf-8")
    assert written == proposal_mocks(), "run: uv run python -m tests.proposal_mocks"
    answer = json.loads(written)
    assert Decimal(answer["proposals"][0]["values"][0]["value"]) == Decimal("200.00")
