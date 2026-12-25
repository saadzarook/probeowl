# Author: @SaadZarook
"""The demo's two applications: what examples/ holds, with only what the demo must change."""

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

from probeowl import demo
from probeowl.model.check import check_folder, load_applications
from probeowl.model.runbook import sql_sha256

BACKEND = Path(__file__).resolve().parents[1]
EXAMPLES = BACKEND.parent / "examples"
BUNDLED = BACKEND.parent / "dev" / "demo" / "config"
PAIRS = {"wallet": "demo_wallet", "card-access": "demo_card_access"}


def load_builder() -> ModuleType:
    path = BACKEND.parent / "dev" / "demo" / "build_config.py"
    spec = importlib.util.spec_from_file_location("build_demo_config", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


builder = load_builder()


def texts(folder: Path) -> dict[str, str]:
    """Every file under folder, with the line ends a Windows checkout gives made plain."""
    return {
        p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8").replace("\r\n", "\n")
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def without_sql(document: Any) -> Any:
    """A file's YAML with its queries left out: all the demo may spell another way."""
    if isinstance(document, dict):
        return {
            k: without_sql(v) for k, v in document.items() if k not in ("lookup", "query", "sql")
        }
    if isinstance(document, list):
        return [without_sql(item) for item in document]
    return document


def test_the_bundled_folder_is_what_the_examples_build(tmp_path: Path) -> None:
    # Fails when an example changes and the demo does not.
    builder.build(tmp_path / "fresh")
    assert texts(BUNDLED) == texts(tmp_path / "fresh"), (
        "dev/demo/config and examples/ disagree; run: "
        "cd backend && uv run python ../dev/demo/build_config.py"
    )
    assert demo.bundled_config() == BUNDLED


def test_an_example_that_lost_a_changed_line_stops_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    changes = dict(builder.APPLICATIONS)
    name, left_out, files = changes["wallet"]
    changes["wallet"] = (name, left_out, files | {"catalog.yaml": (("catalog: purse\n", "x"),)})
    monkeypatch.setattr(builder, "APPLICATIONS", changes)
    with pytest.raises(SystemExit, match="catalog\\.yaml no longer holds: catalog: purse"):
        builder.build(tmp_path / "fresh")


@pytest.mark.parametrize(("example", "application"), PAIRS.items())
def test_entities_and_probes_are_the_examples_but_for_their_sql(
    example: str, application: str
) -> None:
    compared = 0
    for kind in ("entities", "probes"):
        for theirs in sorted((EXAMPLES / example / kind).glob("*.yaml")):
            ours = BUNDLED / application / kind / theirs.name
            assert without_sql(yaml.safe_load(ours.read_text(encoding="utf-8"))) == without_sql(
                yaml.safe_load(theirs.read_text(encoding="utf-8"))
            ), theirs.name
            compared += 1
    assert compared >= 2
    # Probes hold no SQL at all, so they are the examples' to the letter.
    for theirs in (EXAMPLES / example / "probes").glob("*.yaml"):
        assert texts(BUNDLED / application / "probes")[theirs.name] == theirs.read_text(
            encoding="utf-8"
        ).replace("\r\n", "\n")


def test_the_bundled_folder_loads_only_with_the_demos_connectors() -> None:
    assert check_folder(BUNDLED, demo.connectors).findings == []
    loaded = load_applications(BUNDLED, built_in=demo.connectors)
    assert {name: app.application.title for name, app in loaded.items()} == {
        "demo_card_access": "Demo: Card access",
        "demo_wallet": "Demo: Wallet",
    }
    for app in loaded.values():
        environments = app.application.environments
        assert {name: e.title for name, e in environments.items()} == {
            "prod": "Production (demo)",
            "uat": "UAT",
        }
        assert environments["prod"].production and not environments["uat"].production
    # No SQL connector file: the demo's are made in code, and bound to the bundled file.
    files = sorted(p.name for p in BUNDLED.rglob("connectors/*.yaml"))
    assert files == ["checkout_api.yaml", "door_controller_api.yaml"]
    assert set(demo.SQL_CONNECTORS) == set(loaded)


def test_a_checkout_keeps_no_config_inside_the_package() -> None:
    # owl serve started in backend/ with no --config reads ./probeowl: nothing there is YAML.
    assert list((BACKEND / "probeowl").rglob("*.yaml")) == []


def test_a_query_the_demo_changed_is_not_credited_to_the_examples_reviewer() -> None:
    def steps(path: Path) -> dict[str, Any]:
        runbook = yaml.safe_load(path.read_text(encoding="utf-8"))
        return {step["id"]: step for step in runbook["steps"]}

    name = "runbooks/topup_not_credited.yaml"
    ours, theirs = steps(BUNDLED / "demo_wallet" / name), steps(EXAMPLES / "wallet" / name)
    changed = [s for s in ours if ours[s].get("sql") != theirs[s].get("sql")]
    assert changed == ["check-outbox"]
    review = ours["check-outbox"]["reviewed"]
    assert review["by"] == "demo (adapted from the example)"
    assert review["by"] != theirs["check-outbox"]["reviewed"]["by"]
    assert review["sql_sha256"] == sql_sha256(ours["check-outbox"]["sql"])
    assert review["date"] == theirs["check-outbox"]["reviewed"]["date"]
