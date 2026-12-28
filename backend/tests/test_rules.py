# Author: @SaadZarook
"""A rule's text, its tree and its sentence stay the same thing (#298, docs/v0.4.md).

One grammar: the tree the API carries is the parser's own, format writes what the parser reads,
and a sentence is worded only for the shapes it is sure of.
"""

from pathlib import Path

import pytest
from pydantic import TypeAdapter

from probeowl.engine.expressions import Node, parse
from probeowl.engine.rule_text import format_rule
from probeowl.engine.sentences import sentence
from probeowl.errors import ConfigError
from probeowl.model.check import load_applications
from probeowl.model.entity import Entity
from probeowl.model.probe import TitledExpectation
from probeowl.model.rule import RuleNode, from_engine, to_engine
from tests.conftest import Setup
from tests.rule_mocks import MOCKS_PATH, rule_mocks

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
APPLICATIONS = load_applications(EXAMPLES)
VISITOR = APPLICATIONS["card_access"].entities["visitor"]
TOPUP = APPLICATIONS["wallet"].entities["topup"]
TREE = TypeAdapter(RuleNode)


def example_rules() -> list[tuple[str, str, bool]]:
    """Every expectation and condition of every example probe: (entity, rule, is a condition)."""
    found = []
    for app in APPLICATIONS.values():
        for probe in app.probes.values():
            for step in probe.steps:
                if step.when is not None:
                    found.append((probe.entity, step.when, True))
                for expectation in step.expect:
                    rule = (
                        expectation.rule
                        if isinstance(expectation, TitledExpectation)
                        else expectation
                    )
                    found.append((probe.entity, rule, False))
    return found


EXAMPLE_RULES = example_rules()
# Every form the language has, also the ones no example uses, written the one way format writes.
CANONICAL = [
    "count(cards where status == 'active') <= 1",
    "sum(ledger.amount where direction == 'credit') == "
    "sum(ledger.amount where direction == 'debit')",
    "all(cards where status == 'active', valid_to > now())",
    "any(cards, controller.status != status)",
    "none(cards, valid_to < now() and status == 'active')",
    "unique(cards.card_id)",
    "min(ledger.amount) >= 0 and max(ledger.amount) <= 500.00",
    "record.status in ['succeeded', 'failed', 'pending']",
    "record.status not in ['x', 1, 2.50, true, false, null]",
    "not exists(ledger)",
    "not not record.flag",
    "not record.a == record.b or record.c and (record.d or record.e)",
    "record.a - (record.b - record.c) * 2 == -record.d / 4",
    "-(record.a * record.b) + --record.c > 0",
    "(record.a == record.b) == true",
    "record.name == 'it''s' and record.note != ''",
    "record.a or (record.b or record.c)",
    "record.a + record.b + record.c == record.d - record.e - record.f",
]


def test_the_examples_have_rules_of_both_kinds() -> None:
    assert len(EXAMPLE_RULES) >= 10
    assert any(condition for _, _, condition in EXAMPLE_RULES)


@pytest.mark.parametrize("rule", [rule for _, rule, _ in EXAMPLE_RULES] + CANONICAL)
def test_a_rule_and_its_tree_give_each_other_back(rule: str) -> None:
    tree = parse(rule)
    text = format_rule(tree)
    # parse(format(tree)) == tree, and the text format writes is written the same way again.
    assert parse(text) == tree
    assert format_rule(parse(text)) == text
    # Through the API's tree and back, in JSON as it travels.
    carried = TREE.validate_json(TREE.dump_json(from_engine(tree)))
    assert to_engine(carried) == tree
    assert format_rule(to_engine(carried)) == text


@pytest.mark.parametrize("rule", [rule for _, rule, _ in EXAMPLE_RULES] + CANONICAL)
def test_the_examples_are_written_the_one_way_so_saving_changes_nothing(rule: str) -> None:
    assert format_rule(parse(rule)) == rule


@pytest.mark.parametrize(
    ("written", "canonical"),
    [
        ('count( cards where status=="active" ) <=1', "count(cards where status == 'active') <= 1"),
        ("(record.a-record.b)-record.c==0", "record.a - record.b - record.c == 0"),
        ("not (record.status in ['a','b'])", "record.status not in ['a', 'b']"),
        ("((exists(ledger)))", "exists(ledger)"),
        ('record.note == "it\'s"', "record.note == 'it''s'"),
        ("payment.amount == 500.00", "payment.amount == 500.00"),
    ],
)
def test_a_rule_written_another_way_has_one_canonical_text(written: str, canonical: str) -> None:
    assert format_rule(parse(written)) == canonical
    assert parse(canonical) == parse(written)


def rows(location: str, field: str | None = None) -> dict[str, object]:
    return {"location": location, "field": field, "where": None}


@pytest.mark.parametrize(
    "tree",
    [
        {"node": "ref", "parts": ["not"]},  # a keyword is not a field
        {"node": "ref", "parts": ["record", "two words"]},
        {"node": "ref", "parts": ["bad name"]},
        {
            "node": "call",
            "name": "sum",
            "rows": rows("ledger"),
            "predicate": None,
        },  # sum takes a field
        {"node": "call", "name": "count", "rows": rows("ledger", "amount"), "predicate": None},
        {
            "node": "call",
            "name": "all",
            "rows": rows("cards"),
            "predicate": None,
        },  # all takes a predicate
        {"node": "call", "name": "now", "rows": rows("cards"), "predicate": None},
        {"node": "call", "name": "count", "rows": rows("cards); drop"), "predicate": None},
    ],
)
def test_a_tree_the_language_cannot_write_is_refused_never_written(tree: dict[str, object]) -> None:
    with pytest.raises(ConfigError, match="not a rule the expression language can write"):
        format_rule(to_engine(TREE.validate_python(tree)))


# --- Sentences ------------------------------------------------------------------------------


def said(rule: str, entity: Entity, condition: bool = False) -> str | None:
    return sentence(parse(rule), entity, condition)


@pytest.mark.parametrize(
    ("rule", "entity", "expected"),
    [
        # The sentences of docs/v0.4.md.
        ("count(cards where status == 'active') <= 1", VISITOR, "At most 1 card is active"),
        ("count(ledger) == 2", TOPUP, "There are exactly 2 ledger entries"),
        ("exists(webhook)", TOPUP, "There is a webhook delivery"),
        ("not exists(ledger)", TOPUP, "There is no ledger entry"),
        (
            "payment.amount == record.amount",
            TOPUP,
            "The provider payment's amount equals the top-up's amount",
        ),
        (
            "record.status in ['succeeded', 'failed']",
            TOPUP,
            "The top-up's status is succeeded or failed",
        ),
        (
            "all(cards where status == 'active', valid_to > now())",
            VISITOR,
            "Every active card has valid_to after now",
        ),
        (
            "all(cards, controller.status == status)",
            VISITOR,
            "Every card has the same status on the door controller",
        ),
        ("unique(cards.card_id)", VISITOR, "No two cards share a card_id"),
        (
            "sum(ledger.amount where direction == 'credit') == "
            "sum(ledger.amount where direction == 'debit')",
            TOPUP,
            "The ledger entries' credit amounts add up to their debit amounts",
        ),
        # Singular and plural, for 0, 1 and 2.
        ("count(cards where status == 'active') <= 0", VISITOR, "At most 0 cards are active"),
        ("count(cards where status == 'active') <= 2", VISITOR, "At most 2 cards are active"),
        ("count(cards where status == 'active') == 1", VISITOR, "Exactly 1 card is active"),
        ("count(cards where status == 'active') >= 2", VISITOR, "At least 2 cards are active"),
        ("count(cards where tier == 'gold') < 1", VISITOR, "Fewer than 1 card has tier gold"),
        ("count(cards where tier == 'gold') > 1", VISITOR, "More than 1 card has tier gold"),
        ("count(ledger) == 0", TOPUP, "There are exactly 0 ledger entries"),
        ("count(ledger) == 1", TOPUP, "There is exactly 1 ledger entry"),
        ("count(ledger) >= 2", TOPUP, "There are at least 2 ledger entries"),
        # Each cardinality: many (cards, ledger, webhook), one (payment), the root (record).
        ("count(webhook) >= 1", TOPUP, "There is at least 1 webhook delivery"),
        ("exists(payment)", TOPUP, "There is a provider payment"),
        ("count(payment) == 2", TOPUP, "There are exactly 2 provider payments"),
        ("exists(record)", TOPUP, "There is a top-up"),
        ("not exists(record)", TOPUP, "There is no top-up"),
        # Negation.
        ("not exists(cards where status == 'active')", VISITOR, "There is no active card"),
        ("exists(cards where status == 'active')", VISITOR, "There is an active card"),
        ("record.status not in ['failed']", TOPUP, "The top-up's status is not failed"),
        ("record.status != 'failed'", TOPUP, "The top-up's status is not failed"),
        (
            "payment.amount != record.amount",
            TOPUP,
            "The provider payment's amount differs from the top-up's amount",
        ),
        ("none(cards, valid_to < now())", VISITOR, "No card has valid_to before now"),
        ("any(cards, tier == 'gold')", VISITOR, "At least one card has tier gold"),
        ("payment.amount >= 5.00", TOPUP, "The provider payment's amount is at least 5.00"),
    ],
)
def test_a_rule_is_one_sentence(rule: str, entity: Entity, expected: str) -> None:
    assert said(rule, entity) == expected


def test_a_condition_is_worded_only_when() -> None:
    assert said("record.status == 'succeeded'", TOPUP, condition=True) == (
        "Only when the top-up's status is succeeded"
    )
    assert said("exists(webhook)", TOPUP, condition=True) == "Only when there is a webhook delivery"


@pytest.mark.parametrize(
    "rule",
    [
        "count(cards) + 1 == 2",  # arithmetic inside a comparison
        "count(cards where status == 'active' and tier == 'gold') <= 1",  # a filter of two parts
        "count(cards) != 1",
        "exists(webhook) and exists(ledger)",
        "count(nowhere) == 1",  # not a location of the entity
        "nowhere.amount == record.amount",
        "all(cards, valid_to > issued_at)",
        "min(ledger.amount) >= 0",
        "not record.flag",
        "record.amount",
    ],
)
def test_a_rule_no_sentence_covers_has_none_and_is_never_guessed_at(rule: str) -> None:
    assert said(rule, VISITOR) is None
    assert said(rule, TOPUP) is None


@pytest.mark.parametrize(("entity", "rule", "condition"), EXAMPLE_RULES)
def test_every_example_rule_has_a_sentence_or_none_and_never_fails(
    entity: str, rule: str, condition: bool
) -> None:
    found = next(app.entities[entity] for app in APPLICATIONS.values() if entity in app.entities)
    result = sentence(parse(rule), found, condition)
    assert result is None or (result[0].isupper() and "None" not in result)


# --- The routes -----------------------------------------------------------------------------


def test_parse_answers_for_each_rule_and_a_broken_one_does_not_hide_the_others(
    setup: Setup,
) -> None:
    rules = ['count( cards where status=="active" ) <=1', "count(cards) = 1", "cards.x + 1"]
    response = setup.client().post(
        "/api/applications/card_access/rules/parse", json={"entity": "visitor", "rules": rules}
    )
    assert response.status_code == 200, response.text
    first, broken, plain = response.json()
    assert first["rule"] == "count(cards where status == 'active') <= 1"
    assert first["sentence"] == "At most 1 card is active"
    assert first["error"] is None
    assert first["tree"]["node"] == "binary" and first["tree"]["op"] == "<="
    assert first["tree"]["left"]["rows"] == {
        "location": "cards",
        "field": None,
        "where": {
            "node": "binary",
            "op": "==",
            "left": {"node": "ref", "parts": ["status"]},
            "right": {"node": "string", "value": "active"},
        },
    }
    assert first["tree"]["right"] == {"node": "number", "text": "1"}
    # As the save checks say it, with no tree and its own text kept.
    assert broken == {
        "rule": "count(cards) = 1",
        "tree": None,
        "sentence": None,
        "error": "cannot read 'count(cards) = 1': a single = at '= 1': use == to compare",
    }
    assert plain["sentence"] is None and plain["tree"] is not None and plain["error"] is None


def test_format_writes_a_tree_parse_gave_and_words_a_condition(setup: Setup) -> None:
    api = setup.client()
    [parsed] = api.post(
        "/api/applications/wallet/rules/parse",
        json={"entity": "topup", "rules": ["record.status=='succeeded'"], "condition": True},
    ).json()
    assert parsed["sentence"] == "Only when the top-up's status is succeeded"
    # A block changes the value: the tree goes back, and comes out as text the parser reads.
    tree = parsed["tree"]
    tree["right"]["value"] = "failed"
    response = api.post(
        "/api/applications/wallet/rules/format", json={"entity": "topup", "tree": tree}
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "rule": "record.status == 'failed'",
        "tree": tree,
        "sentence": "The top-up's status is failed",
        "error": None,
    }


def test_the_routes_refuse_what_they_cannot_read_as_a_problem(setup: Setup) -> None:
    api = setup.client()
    for path, body in [
        ("parse", {"entity": "nobody", "rules": ["exists(cards)"]}),
        ("format", {"entity": "nobody", "tree": {"node": "null"}}),
    ]:
        response = api.post(f"/api/applications/card_access/rules/{path}", json=body)
        assert response.status_code == 404
        assert response.json()["detail"] == "card_access has no entity named nobody"
    known = {"entity": "visitor", "rules": ["exists(cards)"]}
    assert api.post("/api/applications/nowhere/rules/parse", json=known).status_code == 404
    keyword = {"entity": "visitor", "tree": {"node": "ref", "parts": ["not"]}}
    response = api.post("/api/applications/card_access/rules/format", json=keyword)
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["detail"] == "this is not a rule the expression language can write"
    # The limits: no rules, too many, one too long, a number that is not one.
    for bad in (
        {"entity": "visitor", "rules": []},
        {"entity": "visitor", "rules": ["exists(cards)"] * 101},
        {"entity": "visitor", "rules": ["x" * 2001]},
    ):
        assert api.post("/api/applications/card_access/rules/parse", json=bad).status_code == 422
    not_a_number = {"entity": "visitor", "tree": {"node": "number", "text": "1e9"}}
    response = api.post("/api/applications/card_access/rules/format", json=not_a_number)
    assert response.status_code == 422


def test_neither_route_looks_anything_up_or_leaves_a_trace(setup: Setup) -> None:
    api = setup.client()
    for entity, application, rules in [
        ("visitor", "card_access", [rule for e, rule, _ in EXAMPLE_RULES if e == "visitor"]),
        ("topup", "wallet", [rule for e, rule, _ in EXAMPLE_RULES if e == "topup"]),
    ]:
        parsed = api.post(
            f"/api/applications/{application}/rules/parse", json={"entity": entity, "rules": rules}
        )
        assert parsed.status_code == 200, parsed.text
        for item in parsed.json():
            written = api.post(
                f"/api/applications/{application}/rules/format",
                json={"entity": entity, "tree": item["tree"]},
            )
            assert written.status_code == 200, written.text
            assert written.json()["rule"] == item["rule"]
    # No connector was asked anything, no plan was read, and nothing was run or audited.
    assert {name: fake.calls for name, fake in setup.fakes.items() if fake.calls} == {}
    assert setup.plans.opened == [] and setup.plans.asked == []
    for application in ("card_access", "wallet"):
        for environment in ("uat", "prod"):
            listed = api.get(
                "/api/runs", params={"application": application, "environment": environment}
            )
            assert listed.json()["runs"] == []
    assert api.get("/api/audit").json()["events"] == []


def test_a_tree_is_the_parsers_own_one_for_one() -> None:
    nodes: list[Node] = [parse(rule) for rule in CANONICAL]
    for node in nodes:
        assert to_engine(from_engine(node)) == node


def test_the_web_mocks_answer_as_the_parser_does() -> None:
    # The mocks have no parser: their answers are the backend's, for the example probes' rules.
    assert MOCKS_PATH.read_text(encoding="utf-8") == rule_mocks(), (
        f"{MOCKS_PATH} is out of date; run: uv run python -m tests.rule_mocks"
    )
