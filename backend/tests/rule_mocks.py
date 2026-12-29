# Author: @SaadZarook
"""What the web mocks answer for a rule: written from the real parser, never by hand.

The web app has no parser of its own (docs/v0.4.md), and neither have its mocks. They answer
POST …/rules/parse and …/rules/format from web/mocks/fixtures/rules.json, which holds what the
backend says for every rule of the example probes. tests/test_rules.py fails when the file is
out of date; to write it again: uv run python -m tests.rule_mocks
"""

import json
from pathlib import Path

from probeowl.engine.expressions import parse
from probeowl.engine.rule_text import format_rule
from probeowl.engine.sentences import sentence
from probeowl.model.check import load_applications
from probeowl.model.entity import Entity
from probeowl.model.probe import TitledExpectation
from probeowl.model.rule import ParsedRule, from_engine

REPO = Path(__file__).resolve().parents[2]
MOCKS_PATH = REPO / "web" / "mocks" / "fixtures" / "rules.json"

# Rules the browser tests of blocks reach by editing (web/e2e/blocks.spec.ts), beyond the example
# probes' own: (application, entity, the rule as written, is a condition). One written another
# way than format writes it is answered under the text as written.
EXTRA = [
    ("card_access", "visitor", "count(cards where status == 'active') <= 2", False),
    ("card_access", "visitor", "count(cards where status == 'active') == 2", False),
    ("card_access", "visitor", "count( cards ) >=1", False),
    ("card_access", "visitor", "count(cards) >= 1", False),
    ("card_access", "visitor", "count(cards) <= 1", False),
    ("card_access", "visitor", "count(cards) - count(cards where status == 'revoked') >= 1", False),
    ("card_access", "visitor", "count(cards where status == 'revoked') <= 1", False),
    ("card_access", "visitor", "count(profile) >= 1", False),
    ("card_access", "visitor", "count(profile) >= 2", False),
    ("card_access", "visitor", "count(profile) >= 3", False),
    ("card_access", "visitor", "exists(cards)", False),
    ("wallet", "topup", "record.status == 'pending'", True),
    # What probe by example proposes for the healthy top-ups (web/e2e/by-example.spec.ts), so the
    # blocks they become can be read.
    ("wallet", "topup", "count(ledger where direction == 'credit') == 1", False),
    ("wallet", "topup", "count(ledger where direction == 'debit') == 1", False),
    ("wallet", "topup", "record.status in ['succeeded']", False),
    ("wallet", "topup", "payment.status in ['captured']", False),
]


def rule_mocks() -> str:
    """The file's text: per application and entity, each example rule as the routes answer it."""
    found: dict[str, dict[str, list[dict[str, object]]]] = {}
    for name, app in sorted(load_applications(REPO / "examples").items()):
        for probe in app.probes.values():
            entity = app.entities[probe.entity]
            answers = found.setdefault(name, {}).setdefault(probe.entity, [])
            rules = [(step.when, True) for step in probe.steps if step.when is not None]
            for step in probe.steps:
                for item in step.expect:
                    rule = item.rule if isinstance(item, TitledExpectation) else item
                    rules.append((rule, False))
            for rule, condition in rules:
                answers.append(_answer(rule, entity, condition))
        for application, entity_name, rule, condition in EXTRA:
            if application == name:
                answers = found.setdefault(name, {}).setdefault(entity_name, [])
                answers.append(_answer(rule, app.entities[entity_name], condition))
    return json.dumps(found, indent=2, ensure_ascii=False) + "\n"


def _answer(rule: str, entity: Entity, condition: bool) -> dict[str, object]:
    node = parse(rule)
    answer = ParsedRule(
        rule=format_rule(node),
        tree=from_engine(node),
        sentence=sentence(node, entity, condition),
        error=None,
    )
    return {"condition": condition, "written": rule, **answer.model_dump(mode="json")}


if __name__ == "__main__":
    MOCKS_PATH.write_text(rule_mocks(), encoding="utf-8", newline="\n")
    print(MOCKS_PATH)
