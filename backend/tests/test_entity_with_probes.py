# Author: @SaadZarook
"""An entity saved with every probe it breaks, as one previewed change (#174)."""

import hashlib
from pathlib import Path
from typing import Any

import pytest

import probeowl.checks.saving
from probeowl.model.check import check_folder, load_applications
from probeowl.store.audit import list_events
from probeowl.store.tables import LOCAL_WORKSPACE
from tests.audit_fails import audit_fails
from tests.test_entity_change import URL, Existing
from tests.test_entity_save import _without_location

FIXED = ("count(webhook) >= 1", "count(record) == 1")


class Broken(Existing):
    """topup without its webhook location, which topup_completed and topup_webhooked expect."""

    def __init__(self, tmp_path: Path):
        super().__init__(tmp_path)
        self.second = self.root / "wallet" / "probes" / "topup_webhooked.yaml"
        self.second.write_text(
            self.text.replace("probe: topup_completed", "probe: topup_webhooked"), encoding="utf-8"
        )
        self.second_text = self.second.read_text(encoding="utf-8")
        self.applications.clear()
        self.applications.update(load_applications(self.root))
        self.entity = _without_location(self.entity_text, "webhook")

    def fixed(self, probe: str) -> str:
        text = self.text if probe == "topup_completed" else self.second_text
        return text.replace(*FIXED)

    def save_with(
        self, probes: dict[str, str], base: str | None = None, entity: str | None = None
    ) -> Any:
        body = {"entity": entity or self.entity, "probes": probes, "environment": "uat"}
        return self.api.put(URL, json=body | ({"base": base} if base else {}))

    def both(self) -> dict[str, str]:
        return {name: self.fixed(name) for name in ("topup_completed", "topup_webhooked")}

    def change_events(self) -> list[Any]:
        with self.store.connect() as conn:
            return [
                e
                for e in list_events(conn, LOCAL_WORKSPACE)
                if e.action in {"entity_saved", "entity_created", "probe_saved"}
            ]

    def untouched(self) -> bool:
        return (
            self.unchanged()
            and self.path.read_text(encoding="utf-8") == self.text
            and self.second.read_text(encoding="utf-8") == self.second_text
        )


@pytest.fixture
def broken(tmp_path: Path) -> Broken:
    return Broken(tmp_path)


def test_one_preview_shows_every_files_change_and_writes_nothing(broken: Broken) -> None:
    response = broken.save_with(broken.both())
    assert response.status_code == 200, response.text
    change = response.json()
    assert change["path"] == "wallet/entities/topup.yaml"
    assert "-  webhook:" in change["diff"]
    assert [c["path"] for c in change["probe_changes"]] == [
        "wallet/probes/topup_completed.yaml",
        "wallet/probes/topup_webhooked.yaml",
    ]
    for probe in change["probe_changes"]:
        assert "-  - expect: count(webhook) >= 1" in probe["diff"]
        assert "+  - expect: count(record) == 1" in probe["diff"]
        assert probe["written"] is False
    assert change["report"]["can_save"] is True
    assert broken.untouched()
    assert broken.change_events() == []


def test_confirmed_every_file_is_written_served_and_the_folder_still_loads(broken: Broken) -> None:
    preview = broken.save_with(broken.both()).json()
    written = broken.save_with(broken.both(), preview["base"])
    assert written.status_code == 200, written.text
    assert written.json()["written"] is True
    assert all(c["written"] for c in written.json()["probe_changes"])
    assert "webhook:" not in broken.entity_path.read_text(encoding="utf-8")
    assert "count(record) == 1" in broken.path.read_text(encoding="utf-8")
    assert "count(record) == 1" in broken.second.read_text(encoding="utf-8")
    assert check_folder(broken.root).findings == []
    # owl serve has them at once.
    entity = broken.api.get("/api/applications/wallet/entities/topup").json()
    assert "webhook" not in entity["locations"]
    probe = broken.applications["wallet"].probes["topup_webhooked"]
    assert "count(record) == 1" in probe.model_dump_json()


def test_each_file_is_audited_once_all_linked_by_one_change_id(broken: Broken) -> None:
    preview = broken.save_with(broken.both()).json()
    broken.save_with(broken.both(), preview["base"])
    # Written in one transaction, at one time: in the order of their paths here.
    events = sorted(broken.change_events(), key=lambda e: str(e.details["path"]))
    assert [(e.action, e.details["path"]) for e in events] == [
        ("entity_saved", "wallet/entities/topup.yaml"),
        ("probe_saved", "wallet/probes/topup_completed.yaml"),
        ("probe_saved", "wallet/probes/topup_webhooked.yaml"),
    ]
    assert len({e.details["change_id"] for e in events}) == 1
    assert {(e.actor.name, e.application, e.environment) for e in events} == {
        ("s.khan", "wallet", "uat")
    }
    for event, path in zip(events, (broken.entity_path, broken.path, broken.second), strict=True):
        assert event.details["after"] == hashlib.sha256(path.read_bytes()).hexdigest()
        assert event.details["created"] is False
    # Hashes, never the YAML: no lookup, no expectation, no diff.
    for event in events:
        recorded = event.model_dump_json()
        for text in ("SELECT", "count(record)", "@@"):
            assert text not in recorded


def test_the_entity_alone_is_refused_and_one_probe_fixed_is_not_enough(broken: Broken) -> None:
    assert broken.save_entity(broken.entity).status_code == 422
    response = broken.save_with({"topup_completed": broken.fixed("topup_completed")})
    assert response.status_code == 422
    messages = [e["message"] for e in response.json()["errors"]]
    # The probe not sent is checked as loaded, and named; the one sent passes as sent.
    assert any(m.startswith("probe topup_webhooked: ") for m in messages), messages
    assert not any(m.startswith("probe topup_completed: ") for m in messages), messages
    assert broken.untouched()
    assert broken.change_events() == []


def test_a_probe_sent_still_broken_is_refused_naming_it(broken: Broken) -> None:
    probes = broken.both() | {"topup_webhooked": broken.second_text}
    response = broken.save_with(probes)
    assert response.status_code == 422
    assert response.json()["detail"].startswith(
        "the draft does not pass its save checks: probe topup_webhooked:"
    )
    assert broken.untouched()


def test_a_probe_that_cannot_be_read_fails_its_check_naming_it(broken: Broken) -> None:
    response = broken.save_with(broken.both() | {"topup_webhooked": "probe: [unclosed"})
    assert response.status_code == 422
    assert "probe topup_webhooked:" in response.json()["detail"]
    assert broken.untouched()


def test_a_probe_cannot_be_renamed_created_or_moved_to_another_entity(broken: Broken) -> None:
    renamed = broken.both() | {"topup_webhooked": broken.fixed("topup_completed")}
    response = broken.save_with(renamed)
    assert response.status_code == 422
    assert "is for probe topup_completed" in response.json()["detail"]
    new = broken.fixed("topup_completed").replace("probe: topup_completed", "probe: topup_new")
    response = broken.save_with(broken.both() | {"topup_new": new})
    assert response.status_code == 422
    assert "has no probe topup_new" in response.json()["detail"]
    assert response.json()["errors"][0]["field"] == "probes.topup_new"
    assert broken.untouched()
    assert broken.change_events() == []


def test_a_probe_of_another_entity_is_refused(broken: Broken) -> None:
    # The checks see the probe as one of topup's; the save refuses it all the same.
    other = broken.fixed("topup_webhooked").replace("entity: topup", "entity: payout")
    response = broken.save_with(broken.both() | {"topup_webhooked": other})
    assert response.status_code == 422
    assert broken.untouched()


def test_any_file_changing_since_the_preview_is_a_conflict_naming_it(broken: Broken) -> None:
    preview = broken.save_with(broken.both()).json()
    broken.second.write_text(broken.second_text + "# edited elsewhere\n", encoding="utf-8")
    response = broken.save_with(broken.both(), preview["base"])
    assert response.status_code == 409
    assert "topup_webhooked.yaml" in response.json()["detail"]
    assert broken.unchanged()
    assert broken.path.read_text(encoding="utf-8") == broken.text
    assert broken.change_events() == []


def test_the_base_covers_every_change_not_only_the_files(broken: Broken) -> None:
    preview = broken.save_with(broken.both()).json()
    assert preview["base"] != hashlib.sha256(broken.entity_path.read_bytes()).hexdigest()
    # The same files, a different change to one probe: that preview's base doesn't confirm it.
    changed = broken.second_text.replace(FIXED[0], "count(record) >= 1")
    response = broken.save_with(broken.both() | {"topup_webhooked": changed}, preview["base"])
    assert response.status_code == 409
    assert broken.untouched()


def test_an_audit_that_cannot_be_written_puts_every_file_back(
    broken: Broken, monkeypatch: pytest.MonkeyPatch
) -> None:
    preview = broken.save_with(broken.both()).json()
    with monkeypatch.context() as patch:
        # The last of the three events: the first two are rolled back with it.
        audit_fails(patch, probeowl.checks.saving, "probe_saved")
        assert broken.save_with(broken.both(), preview["base"]).status_code == 500
    assert broken.untouched()
    assert broken.change_events() == []
    assert broken.save_with(broken.both(), preview["base"]).status_code == 200
    assert len(broken.change_events()) == 3


def test_without_probes_the_save_is_as_before(broken: Broken) -> None:
    edited = broken.entity_text.replace("title: Top-up\n", "title: Wallet top-up\n")
    preview = broken.save_entity(edited).json()
    assert preview["probe_changes"] == []
    assert preview["base"] == hashlib.sha256(broken.entity_path.read_bytes()).hexdigest()
    assert broken.save_entity(edited, preview["base"]).status_code == 200
    [event] = broken.change_events()
    assert event.action == "entity_saved"


def test_a_probe_saved_with_its_entity_is_now_one_event_per_file(broken: Broken) -> None:
    # PUT .../probes/{probe} with entity: the same shape in the audit as the entity's save.
    url = "/api/applications/wallet/probes/topup_completed"
    entity = broken.entity_text.replace("title: Top-up\n", "title: Wallet top-up\n")
    body = {"probe": broken.fixed("topup_completed"), "entity": entity, "environment": "uat"}
    preview = broken.api.put(url, json=body)
    assert broken.api.put(url, json=body | {"base": preview.json()["base"]}).status_code == 200
    events = sorted(broken.change_events(), key=lambda e: str(e.details["path"]))
    assert [(e.action, e.details["path"]) for e in events] == [
        ("entity_saved", "wallet/entities/topup.yaml"),
        ("probe_saved", "wallet/probes/topup_completed.yaml"),
    ]
    assert events[0].details["change_id"] == events[1].details["change_id"]
    assert "entity_path" not in events[1].details
