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
from probeowl.model.probe import TitledExpectation
from probeowl.model.rule import ParsedRule, from_engine

REPO = Path(__file__).resolve().parents[2]
MOCKS_PATH = REPO / "web" / "mocks" / "fixtures" / "rules.json"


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
                node = parse(rule)
                answer = ParsedRule(
                    rule=format_rule(node),
                    tree=from_engine(node),
                    sentence=sentence(node, entity, condition),
                    error=None,
                )
                answers.append({"condition": condition, **answer.model_dump(mode="json")})
    return json.dumps(found, indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    MOCKS_PATH.write_text(rule_mocks(), encoding="utf-8", newline="\n")
    print(MOCKS_PATH)
