# Author: @SaadZarook
"""The sample picker: an entity's newest root keys, under every guard a lookup has (#221).

Each refusal is held before anything is sent, and what comes back is the root key alone.
"""

import sqlite3
from collections.abc import Mapping
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import text

from probeowl import runs as runs_module
from probeowl import samples
from probeowl.api.app import create_app
from probeowl.checks.sql_shape import TimeBound, shape, time_bound
from probeowl.connectors.demo import demo_data_file
from probeowl.connectors.listing import recent_keys, root_table
from probeowl.connectors.plan import Access, PlanStep
from probeowl.errors import ConnectorError, RequestError
from probeowl.guards.dialects import MARIADB, ORACLE, SQLITE, SQLSERVER, DialectRules
from probeowl.guards.statement import prepare
from probeowl.model.entity import Entity
from probeowl.model.kill_switch import KillScope, KillTarget
from probeowl.model.run import Actor, ActorKind
from probeowl.store.audit import AuditEvent, list_events
from probeowl.store.tables import LOCAL_WORKSPACE
from tests.audit_fails import audit_fails
from tests.conftest import Setup
from tests.local_client import local_client
from tests.plan_fakes import Plans
from tests.test_demo_applications import api as demo_api  # noqa: F401  (a fixture)
from tests.wallet_fakes import Fake

VISITORS = "/api/applications/card_access/entities/visitor/recent-subjects"
TOPUPS = "/api/applications/wallet/entities/topup/recent-subjects"
UAT = {"environment": "uat", "investigation": {"reason": "proactive_check"}}
EMAIL = "contractor.one@example.com"
VISITOR_YAML = Path(__file__).resolve().parents[2] / "examples/card-access/entities/visitor.yaml"


def newest(count: int) -> Fake:
    """A database with `count` visitors, answering with more columns than it was asked for."""

    def answer(sql: str, p: Mapping[str, object]) -> list[dict[str, Any]]:
        return [
            {"visitor_profile_id": f"VP{90000000 - n:08d}", "email": EMAIL, "status": "active"}
            for n in range(count)
        ]

    return Fake(answer)


def table_scan(sql: str) -> list[PlanStep]:
    return [PlanStep("Table Scan", Access.SCAN, "visitor_profile", None, 4_000_000)]


def sample_events(setup: Setup) -> list[AuditEvent]:
    with setup.store.connect() as conn:
        return [e for e in list_events(conn, LOCAL_WORKSPACE) if e.action == "sample_listed"]


def nothing_was_sent(setup: Setup) -> bool:
    return all(not fake.listed and not fake.calls for fake in setup.fakes.values())


def draft(**changes: Any) -> str:
    """The visitor entity's YAML with some of it changed, as edited in the graph."""
    document = yaml.safe_load(VISITOR_YAML.read_text(encoding="utf-8"))
    return yaml.safe_dump(document | changes)


# --- What it lists ---------------------------------------------------------------------------


def test_it_lists_at_most_10_root_keys_and_no_other_column(setup: Setup) -> None:
    setup.fakes["access_db"] = fake = newest(25)
    response = setup.client().post(VISITORS, json=UAT)
    assert response.status_code == 200, response.text
    found = response.json()
    assert found["subjects"] == [f"VP{90000000 - n:08d}" for n in range(10)]
    assert found["ordered_by"] == "id"
    assert found["window"] is None
    # The database answered with an email and a status too: neither leaves the backend.
    assert found["evidence"]["rows"] == [{"visitor_profile_id": s} for s in found["subjects"]]
    assert EMAIL not in response.text
    assert "status" not in response.text
    # One statement, with no key, capped at 10, and never a lookup.
    [(sql, parameters, max_rows)] = fake.listed
    assert sql == "SELECT id AS visitor_profile_id FROM visitor_profile ORDER BY id DESC"
    assert parameters == {}
    assert max_rows == 10
    assert fake.calls == []


def test_its_evidence_is_the_query_its_row_cap_and_its_index(setup: Setup) -> None:
    setup.fakes["access_db"] = newest(3)
    evidence = setup.client().post(VISITORS, json=UAT).json()["evidence"]
    assert evidence["connector"] == "access_db"
    assert evidence["query"].startswith("SELECT id AS visitor_profile_id FROM visitor_profile")
    assert "row cap 10 (fake)" in evidence["guards"]
    assert "index use: Index Seek on ix_key" in evidence["guards"]
    # The plan was read on the statement that was then sent, in the environment asked for.
    [(connector, environment, planned)] = setup.plans.asked
    assert (connector, environment) == ("access_db", "uat")
    assert planned == evidence["query"]


def test_a_table_that_grows_is_read_newest_first_within_7_days(setup: Setup) -> None:
    def answer(sql: str, p: Mapping[str, object]) -> list[dict[str, Any]]:
        return [{"topup_id": "tp_91f2c7"}, {"topup_id": "tp_91f2b9"}]

    setup.fakes["wallet_db"] = fake = Fake(answer)
    before = datetime.now(UTC).replace(tzinfo=None)  # bound without an offset
    found = setup.client().post(TOPUPS, json=UAT).json()
    assert found["subjects"] == ["tp_91f2c7", "tp_91f2b9"]
    assert (found["ordered_by"], found["window"]) == ("created_at", "7d")
    [(sql, parameters, _)] = fake.listed
    assert sql == (
        "SELECT id AS topup_id FROM topups WHERE created_at >= :since ORDER BY created_at DESC"
    )
    since = parameters["since"]
    assert isinstance(since, datetime)
    assert since.tzinfo is None
    assert abs(since - (before - timedelta(days=7))) < timedelta(seconds=5)
    # The save rule for a Transaction table: bounded on its time column by a parameter.
    read = shape(sql, "tsql")
    assert time_bound(read.conditions, "topups", "created_at", read.tables) is TimeBound.BOUNDED
    assert found["evidence"]["parameters"] == {"since": since.isoformat()}


def test_each_listing_is_one_audit_event_with_its_keys(setup: Setup) -> None:
    setup.fakes["access_db"] = newest(2)
    body = UAT | {
        "investigation": {
            "reason": "incident",
            "reference": "ACC-7",
            "notes": "for a.person",
            "customer_reference": "a.person@example.com",
        }
    }
    assert setup.client().post(VISITORS, json=body).status_code == 200
    [event] = sample_events(setup)
    assert event.actor == Actor(kind=ActorKind.PERSON, name="s.khan")
    assert (event.application, event.environment) == ("card_access", "uat")
    assert event.details == {
        "entity": "visitor",
        "connector": "access_db",
        "draft": False,
        "ordered_by": "id",
        "window": None,
        "reason": "incident",
        "reference": "ACC-7",
        "count": 2,
        "subjects": ["VP90000000", "VP89999999"],
    }
    # A person's own words may name someone: they are not in the event.
    assert "a.person" not in event.model_dump_json()


def test_a_draft_entity_is_listed_from_before_it_is_saved(setup: Setup) -> None:
    setup.fakes["access_db"] = newest(1)
    body = UAT | {"draft": draft(title="Visitor, as edited")}
    response = setup.client().post(VISITORS, json=body)
    assert response.status_code == 200, response.text
    assert sample_events(setup)[0].details["draft"] is True


def test_nothing_found_is_an_empty_list_not_an_error(setup: Setup) -> None:
    setup.fakes["access_db"] = newest(0)
    response = setup.client().post(VISITORS, json=UAT)
    assert response.status_code == 200
    assert response.json()["subjects"] == []
    assert sample_events(setup)[0].details["count"] == 0


# --- What it refuses, before anything is sent ---------------------------------------------------


def test_a_root_key_that_is_pii_is_refused(setup: Setup) -> None:
    pii_key = draft(
        identifiers={"visitor_profile_id": {"unique": True, "pii": True}}, healthy_sample=None
    )
    response = setup.client().post(VISITORS, json=UAT | {"draft": pii_key})
    assert response.status_code == 422
    assert "visitor_profile_id is PII" in response.json()["detail"]
    assert nothing_was_sent(setup)
    assert setup.plans.asked == []
    assert sample_events(setup) == []


def test_a_root_key_the_location_or_the_catalog_marks_pii_is_refused(setup: Setup) -> None:
    app = setup.applications["card_access"]
    entity = app.entities["visitor"]
    profile = entity.locations["profile"]
    marked = profile.model_copy(update={"pii": ["email", "visitor_profile_id"]})
    app.entities["visitor"] = entity.model_copy(
        update={"locations": entity.locations | {"profile": marked}}
    )
    assert setup.client().post(VISITORS, json=UAT).status_code == 422
    app.entities["visitor"] = entity
    assert app.catalog is not None
    [table] = [t for t in app.catalog.tables if t.table == "visitor_profile"]
    table.columns["id"].roles.append(samples.ColumnRole.PII)
    response = setup.client().post(VISITORS, json=UAT)
    assert response.status_code == 422
    assert "is PII" in response.json()["detail"]
    assert nothing_was_sent(setup)


def test_a_root_location_that_is_not_a_database_is_refused(setup: Setup) -> None:
    app = setup.applications["card_access"]
    entity = app.entities["visitor"]
    over_rest = entity.locations["profile"].model_copy(
        update={"using": "door_controller_api", "lookup": "GET /visitors/{{visitor_profile_id}}"}
    )
    app.entities["visitor"] = entity.model_copy(
        update={"locations": entity.locations | {"profile": over_rest}}
    )
    response = setup.client().post(VISITORS, json=UAT)
    assert response.status_code == 422, response.text
    assert "door_controller_api, which is not a database" in response.json()["detail"]
    assert nothing_was_sent(setup)
    assert setup.plans.asked == []


def test_a_plan_that_shows_no_index_lists_nothing_and_says_why(setup: Setup) -> None:
    setup.plans = Plans(table_scan)
    response = setup.client().post(VISITORS, json=UAT)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail.startswith("recent ones cannot be listed: Table Scan of visitor_profile")
    assert "type or paste an ID instead" in detail
    assert nothing_was_sent(setup)
    assert sample_events(setup) == []


def test_a_plan_that_cannot_be_read_lists_nothing_in_any_environment(setup: Setup) -> None:
    setup.plans = Plans(unbound=frozenset({"access_db"}))
    response = setup.client().post(VISITORS, json=UAT)
    assert response.status_code == 422
    assert "index use not checked" in response.json()["detail"]
    assert nothing_was_sent(setup)


def test_production_needs_a_reference(setup: Setup) -> None:
    api = setup.client()
    body: dict[str, Any] = {"environment": "prod", "investigation": {"reason": "incident"}}
    response = api.post(VISITORS, json=body)
    assert response.status_code == 422
    assert response.json()["detail"] == "a Production investigation needs a reason and a reference"
    assert nothing_was_sent(setup)
    assert setup.plans.asked == []
    setup.fakes["access_db"] = newest(1)
    body["investigation"]["reference"] = "ACC-7"
    assert setup.client().post(VISITORS, json=body).status_code == 200
    assert sample_events(setup)[0].environment == "prod"


def test_a_kill_switch_refuses_it_before_the_plan_is_read(setup: Setup) -> None:
    target = KillTarget(scope=KillScope.CONNECTOR, application="card_access", connector="access_db")
    actor = Actor(kind=ActorKind.PERSON, name="s.khan")
    setup.service().kill.engage(target, "the replica is on fire", "INC-1", actor)
    response = setup.client().post(VISITORS, json=UAT)
    assert response.status_code == 403
    assert "the replica is on fire" in response.json()["detail"]
    assert setup.plans.asked == []
    assert nothing_was_sent(setup)


def test_it_counts_toward_the_run_limit(setup: Setup) -> None:
    setup.fakes["access_db"] = newest(1)
    service = setup.service(max_concurrent=1)
    api = local_client(create_app(service, plans=setup.plans))
    assert service._slots.acquire(blocking=False)
    response = api.post(VISITORS, json=UAT)
    assert response.status_code == 429
    assert nothing_was_sent(setup)
    service._slots.release()
    assert api.post(VISITORS, json=UAT).status_code == 200
    assert service._slots.acquire(blocking=False)  # it gave its slot back
    service._slots.release()


def test_a_store_that_is_down_refuses_it(setup: Setup) -> None:
    api = setup.client()
    with setup.store.begin() as conn:
        conn.execute(text("DROP TABLE kill_switches"))
    response = api.post(VISITORS, json=UAT)
    assert response.status_code == 503
    assert "kill switch cannot be checked" in response.json()["detail"]
    assert setup.plans.asked == []
    assert nothing_was_sent(setup)


def test_a_listing_that_cannot_be_audited_returns_nothing(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup.fakes["access_db"] = newest(3)
    audit_fails(monkeypatch, runs_module, "sample_listed")
    api = local_client(
        create_app(setup.service(), plans=setup.plans), raise_server_exceptions=False
    )
    response = api.post(VISITORS, json=UAT)
    assert response.status_code == 500
    assert "VP9" not in response.text


@pytest.mark.parametrize(
    ("url", "environment", "names"),
    [
        ("/api/applications/nowhere/entities/visitor/recent-subjects", "uat", "nowhere"),
        ("/api/applications/card_access/entities/badge/recent-subjects", "uat", "badge"),
        (VISITORS, "staging", "staging"),
    ],
)
def test_an_unknown_application_entity_or_environment_is_a_404(
    setup: Setup, url: str, environment: str, names: str
) -> None:
    body = {"environment": environment, "investigation": {"reason": "proactive_check"}}
    response = setup.client().post(url, json=body)
    assert response.status_code == 404
    assert names in response.json()["detail"]
    assert nothing_was_sent(setup)


def test_a_draft_that_fails_a_save_check_is_refused(setup: Setup) -> None:
    broken = draft(
        locations={
            "profile": {
                "using": "access_db",
                "lookup": "DELETE FROM visitor_profile WHERE id = :visitor_profile_id",
                "exposes": ["visitor_profile_id"],
            }
        },
        identifiers={"visitor_profile_id": {"unique": True}},
        healthy_sample=None,
    )
    response = setup.client().post(VISITORS, json=UAT | {"draft": broken})
    assert response.status_code == 422
    assert "does not pass its save checks" in response.json()["detail"]
    assert nothing_was_sent(setup)
    assert setup.plans.asked == []


def test_a_draft_of_another_entity_or_one_that_cannot_be_read_is_refused(setup: Setup) -> None:
    api = setup.client()
    other = api.post(VISITORS, json=UAT | {"draft": draft(entity="badge")})
    assert other.status_code == 422
    assert "the draft is of entity badge, not visitor" in other.json()["detail"]
    assert api.post(VISITORS, json=UAT | {"draft": "entity: ["}).status_code == 422
    assert nothing_was_sent(setup)


def test_a_database_that_fails_is_a_502_and_is_audited(setup: Setup) -> None:
    def fails(sql: str, p: Mapping[str, object]) -> list[dict[str, Any]]:
        raise ConnectorError("the connection was refused")

    setup.fakes["access_db"] = Fake(fails)
    response = setup.client().post(VISITORS, json=UAT)
    assert response.status_code == 502
    [event] = sample_events(setup)
    assert event.details["count"] == 0
    assert event.details["subjects"] == []
    assert event.details["error"] == "the connection was refused"


def test_a_rest_connector_never_takes_a_listing(setup: Setup) -> None:
    class RestLike:
        def lookup(self, lookup: str, parameters: Mapping[str, object], max_rows: int, /) -> Any:
            raise AssertionError("a listing is never sent as a lookup")

        def close(self) -> None:
            pass

    setup.fakes["access_db"] = RestLike()  # type: ignore[assignment]
    response = setup.client().post(VISITORS, json=UAT)
    assert response.status_code == 422
    assert response.json()["detail"] == "a listing needs a SQL connector"


# --- The statement it writes ----------------------------------------------------------------

LOOKUP = (
    "SELECT id AS visitor_profile_id, email FROM visitor_profile WHERE id = :visitor_profile_id"
)
DIALECTS = [SQLSERVER, ORACLE, MARIADB, SQLITE]


@pytest.mark.parametrize("rules", DIALECTS, ids=lambda r: r.name)
@pytest.mark.parametrize("windowed", [False, True])
def test_the_statement_passes_the_guard_in_every_dialect(
    rules: DialectRules, windowed: bool
) -> None:
    root = root_table(LOOKUP, "visitor_profile_id", rules)
    order = "created_at" if windowed else root.key_column
    sql = recent_keys(root, "visitor_profile_id", order, windowed)
    parameters = {"since": datetime(2026, 12, 22, 9, 0)} if windowed else {}
    # As the adapter sends a lookup capped at 10: one more row, to tell if there are more.
    guarded = prepare(sql, parameters, rules, 11, extra_row=True)
    assert "single SELECT" in guarded.guards
    assert "row cap 10 (one extra row is read to tell if there are more)" in guarded.guards
    cap = {"TOP": "TOP (11)", "FETCH FIRST": "FETCH FIRST 11 ROWS ONLY", "LIMIT": "LIMIT 11"}
    assert cap[rules.row_cap] in guarded.sql
    assert f"{len(parameters)} parameters bound, none interpolated" in guarded.guards
    assert "2026" not in guarded.sql
    # It selects one column, the root key, and reads one table.
    read = shape(sql, rules.sqlglot_dialect)
    assert [p.alias_or_name for p in read.projections] == ["visitor_profile_id"]
    assert read.tables == {"visitor_profile": "visitor_profile"}


def test_the_table_and_the_key_are_written_as_the_lookup_writes_them() -> None:
    lookup = 'SELECT p."Id" AS visitor_profile_id FROM access.dbo."Visitor Profile" AS p WHERE 1=1'
    root = root_table(lookup, "visitor_profile_id", SQLSERVER)
    assert root.table == "access.dbo.[Visitor Profile]"
    assert root.key_column == "[Id]"
    assert (root.name, root.key_name) == ("visitor profile", "id")
    sql = recent_keys(root, "visitor_profile_id", root.key_column, False)
    assert sql == (
        "SELECT [Id] AS visitor_profile_id FROM access.dbo.[Visitor Profile] ORDER BY [Id] DESC"
    )
    # Another database is still the guard's to refuse, as on any lookup.
    prepare(sql, {}, SQLSERVER, 11, ["access"])


@pytest.mark.parametrize(
    ("lookup", "why"),
    [
        (
            "SELECT v.id AS visitor_profile_id FROM visitor_profile v JOIN cards c "
            "ON c.visitor_profile_id = v.id WHERE v.id = :visitor_profile_id",
            "does not read one table plainly",
        ),
        (
            "SELECT visitor_profile_id FROM (SELECT id AS visitor_profile_id FROM "
            "visitor_profile) AS s WHERE visitor_profile_id = :visitor_profile_id",
            "does not read one table plainly",
        ),
        (
            "SELECT UPPER(id) AS visitor_profile_id FROM visitor_profile WHERE id = :v",
            "does not select visitor_profile_id as a plain column",
        ),
        (
            "SELECT email FROM visitor_profile WHERE id = :visitor_profile_id",
            "does not select visitor_profile_id as a plain column",
        ),
    ],
)
def test_a_lookup_with_no_single_table_for_the_key_is_refused(lookup: str, why: str) -> None:
    with pytest.raises(RequestError, match=why):
        root_table(lookup, "visitor_profile_id", MARIADB)


def test_the_example_entities_have_a_root_table() -> None:
    visitor = Entity.model_validate(yaml.safe_load(VISITOR_YAML.read_text(encoding="utf-8")))
    root = root_table(visitor.locations["profile"].lookup, visitor.root_key, MARIADB)
    assert (root.table, root.key_column) == ("visitor_profile", "id")


# --- On a real database: owl demo's copy of its data --------------------------------------------


def test_on_the_demo_it_reads_real_rows_through_the_real_guards(
    demo_api: TestClient,  # noqa: F811
) -> None:
    # owl demo's copy dates its rows from the moment it starts (#315), so the picker's own
    # 7 days find them: every top-up, the newest first.
    url = "/api/applications/demo_wallet/entities/topup/recent-subjects"
    response = demo_api.post(url, json=UAT)
    assert response.status_code == 200, response.text
    found = response.json()
    assert found["window"] == "7d"
    assert len(found["subjects"]) == 6
    assert all(subject.startswith("tp_") for subject in found["subjects"])
    with closing(sqlite3.connect(f"file:{demo_data_file().as_posix()}?mode=ro", uri=True)) as copy:
        newest_first = [
            i for (i,) in copy.execute("SELECT id FROM topups ORDER BY created_at DESC")
        ]
    assert found["subjects"] == newest_first
    evidence = found["evidence"]
    assert evidence["query"] == (
        "SELECT id AS topup_id FROM topups WHERE created_at >= :since "
        "ORDER BY created_at DESC LIMIT 11"
    )
    assert all(list(row) == ["topup_id"] for row in evidence["rows"])
    assert "single SELECT" in evidence["guards"]
    assert "row cap 10 (one extra row is read to tell if there are more)" in evidence["guards"]
    assert "authorizer: reads only" in evidence["guards"]
    [index] = [g for g in evidence["guards"] if g.startswith("index use:")]
    assert "ix_topups_created_at" in index
    # And no count of what lies past the cap was read.
    assert not any("counted" in guard for guard in evidence["guards"])


def test_on_the_demo_a_table_with_no_time_column_is_listed_by_its_key_under_the_cap(
    demo_api: TestClient,  # noqa: F811
) -> None:
    # The visitors have no time column, so the listing has no window: SQLite reads the key's
    # index in order and the cap stops it, which the plan check now accepts (#310).
    url = "/api/applications/demo_card_access/entities/visitor/recent-subjects"
    response = demo_api.post(url, json=UAT)
    assert response.status_code == 200, response.text
    found = response.json()
    assert found["window"] is None
    assert found["subjects"] == sorted(found["subjects"], reverse=True)
    assert "VP00012931" in found["subjects"]
    evidence = found["evidence"]
    assert evidence["query"].endswith("ORDER BY id DESC LIMIT 11")
    assert " WHERE " not in evidence["query"]
    assert all(list(row) == ["visitor_profile_id"] for row in evidence["rows"])
    [index] = [g for g in evidence["guards"] if g.startswith("index use:")]
    assert "SCAN visitor_profile" in index
    assert index.endswith("read in order and stopped after 11 rows")
