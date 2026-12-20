# Author: @SaadZarook
"""Expectation titles, and failures that name their rows and values (#211)."""

from typing import Any

import pytest
from pydantic import ValidationError

from probeowl.cli.server import print_expectations
from probeowl.engine.runner import ProbeResult, run_probe
from probeowl.model import Entity, Probe, Run
from probeowl.model.run import ExpectationEvaluation, ExpectationResult
from probeowl.stored_masking import masked_run
from tests.card_fakes import CARD_REST, VISITOR, card_connectors
from tests.test_store import run_data

ONE_ACTIVE = "count(cards where status == 'active') <= 1"
AGREES = "all(cards, controller.status == status)"


def probe(*expect: Any) -> Probe:
    return Probe.model_validate(
        {
            "probe": "visitor_cards",
            "kind": "inspect",
            "entity": "visitor",
            "owner": "access-team",
            "expect": list(expect),
        }
    )


def run(probe_: Probe, entity: Entity = VISITOR) -> ProbeResult:
    return run_probe(probe_, entity, "VP00012931", card_connectors(), rest_connectors=CARD_REST)


def named(result: ProbeResult, rule: str) -> ExpectationEvaluation:
    [found] = [e for e in result.expectations if e.expectation == rule]
    return found


def rows_of(evaluation: ExpectationEvaluation) -> list[tuple[Any, ...]]:
    return [(r.location, r.row, r.label, r.left, r.right) for r in evaluation.rows]


# --- The probe file --------------------------------------------------------------------------


def test_an_expectation_is_a_rule_or_a_rule_with_a_title() -> None:
    titled = {"rule": ONE_ACTIVE, "title": "At most one active card"}
    steps = probe(AGREES, titled).steps
    assert [type(e).__name__ for e in steps[0].expect] == ["str", "TitledExpectation"]
    # One titled expectation alone, as one rule alone, is a list of one.
    one = Probe.model_validate(
        {"probe": "p", "kind": "inspect", "entity": "visitor", "owner": "t", "expect": titled}
    )
    assert one.steps[0].expect == [steps[0].expect[1]]


@pytest.mark.parametrize(
    "titled",
    [
        {"rule": ONE_ACTIVE, "title": ""},
        {"rule": ONE_ACTIVE, "title": "x" * 121},
        {"rule": ONE_ACTIVE},
        {"title": "At most one active card"},
        {"rule": ONE_ACTIVE, "title": "ok", "message": "no such key"},
    ],
)
def test_a_title_is_1_to_120_characters_and_nothing_else_is_accepted(titled: Any) -> None:
    with pytest.raises(ValidationError):
        probe(titled)


# --- The run ---------------------------------------------------------------------------------


def test_a_title_is_carried_to_the_result_pass_or_fail_and_none_without_one() -> None:
    result = run(
        probe(
            {"rule": ONE_ACTIVE, "title": "At most one active card"},
            {"rule": "count(profile) == 1", "title": "The visitor exists"},
            AGREES,
        )
    )
    assert named(result, ONE_ACTIVE).title == "At most one active card"
    passed = named(result, "count(profile) == 1")
    assert (passed.result, passed.title) == (ExpectationResult.PASS, "The visitor exists")
    assert named(result, AGREES).title is None


def test_a_failed_count_names_the_rows_it_counted() -> None:
    failed = named(run(probe(ONE_ACTIVE)), ONE_ACTIVE)
    assert failed.detail == "2 <= 1"
    assert rows_of(failed) == [
        ("cards", 0, "C204518", None, None),
        ("cards", 1, "C198220", None, None),
    ]
    assert failed.rows_total == 2


def test_a_failed_all_gives_each_row_its_two_values() -> None:
    failed = named(run(probe(AGREES)), AGREES)
    # C177031 is the third card: the controller says active, the database revoked.
    assert rows_of(failed) == [("cards", 2, "C177031", "active", "revoked")]
    assert failed.rows_total == 1


def test_a_failed_none_names_the_rows_it_found() -> None:
    rule = "none(cards, status == 'active')"
    assert [r.label for r in named(run(probe(rule)), rule).rows] == ["C204518", "C198220"]


def test_a_passed_or_rowless_expectation_names_no_rows() -> None:
    result = run(probe("count(profile) == 1", "count(cards where status == 'lost') == 1"))
    for evaluation in result.expectations:
        assert (evaluation.rows, evaluation.rows_total) == ([], None)


def test_at_most_5_rows_are_named_and_the_total_says_how_many(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests import card_fakes

    more = [dict(card_fakes.CARDS[0], card_id=f"C90000{n}", status="active") for n in range(7)]
    monkeypatch.setattr(card_fakes, "CARDS", more)
    monkeypatch.setattr(card_fakes, "CONTROLLER", {c["card_id"]: "active" for c in more})
    failed = named(run(probe(ONE_ACTIVE)), ONE_ACTIVE)
    assert [r.label for r in failed.rows] == [f"C90000{n}" for n in range(5)]
    assert failed.rows_total == 7


# --- Masking ---------------------------------------------------------------------------------


def with_pii_on_cards(field: str) -> Entity:
    data = VISITOR.model_dump(by_alias=True, exclude_none=True)
    data["locations"]["cards"]["pii"] = [field]
    return Entity.model_validate(data)


def test_a_masked_field_is_masked_as_a_rows_value() -> None:
    rule = "all(cards, access_group == 'HQ-NOWHERE')"
    failed = named(run(probe(rule), with_pii_on_cards("access_group")), rule)
    assert {(r.left, r.right) for r in failed.rows} == {("[masked]", "HQ-NOWHERE")}
    assert "HQ-LOBBY" not in failed.model_dump_json()


def test_a_row_whose_naming_field_is_masked_is_named_by_the_next_one() -> None:
    failed = named(run(probe(ONE_ACTIVE), with_pii_on_cards("card_id")), ONE_ACTIVE)
    # card_id is masked, so the next exposed field names the row; the card's id never shows.
    assert [r.label for r in failed.rows] == ["VP00012931", "VP00012931"]
    assert "C204518" not in failed.model_dump_json()


def test_a_field_of_a_rest_answer_that_is_not_exposed_is_masked_as_a_rows_value() -> None:
    # The controller's location exposes status only: any other field of its answer is masked.
    rule = "all(cards, controller.card_id == 'nothing')"
    failed = named(run(probe(rule)), rule)
    assert {r.left for r in failed.rows} == {"[masked]"}


def test_a_stored_runs_rows_are_masked_as_they_are_read() -> None:
    # Stored before the controller's holder was masked: the value sits in the evidence and in
    # a failing row. Read today, it is masked in both.
    stored = Run.model_validate(
        run_data(
            application="card_access",
            probe="visitor_cards",
            entity="visitor",
            identifier="visitor_profile_id",
            identifier_value="VP00012931",
            subject="VP00012931",
            locations=[
                {
                    "location": "controller",
                    "parent": "cards",
                    "row": 2,
                    "outcome": "found",
                    "evidence": {
                        "connector": "door_controller_api",
                        "query": "GET /cards/C177031",
                        "parameters": {"card_id": "C177031"},
                        "guards": [],
                        "rows": [{"status": "active", "holder": "Jane Roe"}],
                        "started_at": "2026-10-31T09:00:00Z",
                        "duration_ms": 3,
                    },
                }
            ],
            expectations=[
                {
                    "step": 0,
                    "expectation": "all(cards, controller.holder == 'nobody')",
                    "result": "fail",
                    "detail": "fails for C177031",
                    "rows": [
                        {"location": "cards", "row": 2, "label": "C177031"}
                        | {"left": "Jane Roe", "right": "nobody"}
                    ],
                    "rows_total": 1,
                }
            ],
        )
    )
    read = masked_run(stored, VISITOR, CARD_REST)
    [row] = read.expectations[0].rows
    assert (row.label, row.left, row.right) == ("C177031", "[masked]", "nobody")
    assert "Jane Roe" not in read.model_dump_json()


# --- The command line ------------------------------------------------------------------------


def test_the_cli_prints_the_title_then_the_rule_then_the_failing_rows(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = run(probe({"rule": ONE_ACTIVE, "title": "At most one active card"}, AGREES))
    print_expectations(Run.model_validate(run_data(expectations=result.expectations)))
    assert capsys.readouterr().out.splitlines() == [
        "  fail At most one active card",
        "       count(cards where status == 'active') <= 1  (2 <= 1)",
        "       C204518",
        "       C198220",
        "  fail all(cards, controller.status == status)  (fails for C177031)",
        "       C177031: active, revoked",
    ]


def test_the_cli_says_how_many_more_rows_there_are(capsys: pytest.CaptureFixture[str]) -> None:
    evaluation = {
        "step": 0,
        "expectation": ONE_ACTIVE,
        "result": "fail",
        "detail": "7 <= 1",
        "rows": [{"location": "cards", "row": n, "label": f"C{n}"} for n in range(5)],
        "rows_total": 7,
    }
    print_expectations(Run.model_validate(run_data(expectations=[evaluation])))
    assert capsys.readouterr().out.splitlines()[-1] == "       and 2 more"
