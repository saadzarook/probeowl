# Author: @SaadZarook
"""The sample picker: an entity's newest root keys, read under every guard a lookup has.

The statement is ProbeOwl's own (connectors/listing.py). Before it is sent, its plan is read by
the plan check a probe's save goes by, and a plan that cannot be read, or that reads a large
table in full, lists nothing and says why. It is refused for a root key that is PII, so what
comes back, and what the audit records, is never personal data (docs/v0.4.md, Safety).
"""

from datetime import UTC, datetime, timedelta

from pydantic import JsonValue

from probeowl.checks.plans import PlanOpener, plan_checks
from probeowl.checks.rules import Statement, entity_checks, parse_entity, refusal
from probeowl.checks.service import refuse_failures
from probeowl.connectors.listing import SINCE, RootTable, column_text, recent_keys, root_table
from probeowl.engine.identifiers import root_location
from probeowl.engine.masking import pii_fields, to_json
from probeowl.errors import (
    ConfigError,
    ConnectorError,
    GuardViolation,
    NotFoundError,
    RequestError,
)
from probeowl.guards.dialects import RULES_BY_CONNECTOR_TYPE, DialectRules
from probeowl.guards.statement import ParameterValue
from probeowl.healthy import field_values
from probeowl.model.catalog import CatalogTable, ColumnRole, TableLabel
from probeowl.model.check import LoadedApplication
from probeowl.model.connector import SqlConnector
from probeowl.model.entity import Entity
from probeowl.model.run import Evidence, InvestigationRecord
from probeowl.model.sample import MAX_RECENT, ListRecentSubjects, RecentSubjects
from probeowl.model.save_check import CheckStatus, SaveCheck, SaveCheckReport
from probeowl.runs import RunService, refuse_missing_passwords

SAMPLE_LISTED = "sample_listed"
# How far back a table that grows is read: as the examples' healthy_sample lookups do.
WINDOW_DAYS = 7
# The tables that must be read within a time window, by the label rule of the save checks.
_GROWING = {TableLabel.TRANSACTION, TableLabel.AUDIT, TableLabel.LOG}


def recent_subjects(
    runs: RunService,
    plans: PlanOpener,
    app: LoadedApplication,
    entity_name: str,
    request: ListRecentSubjects,
) -> RecentSubjects:
    """At most 10 of the entity's newest root keys in one environment, audited.

    Refused before anything is opened: an unknown environment, Production with no reference, a
    draft failing its save checks, a root key that is PII, a root location that is not one SQL
    table, and a kill switch. Refused after its plan is read: a plan that shows no index.
    """
    application = app.application.application
    environment = app.application.environments.get(request.environment)
    if environment is None:
        raise NotFoundError(f"{application} has no environment {request.environment}")
    if environment.production and not request.investigation.reference:
        raise RequestError(
            "a Production investigation needs a reason and a reference",
            {"investigation.reference": "required when the environment is Production"},
        )
    entity = _entity(app, entity_name, request.draft)
    location = entity.locations[root_location(entity)]
    connector = app.connectors.get(location.using)
    _refuse_pii(entity)
    if not isinstance(connector, SqlConnector):
        raise _refused(
            f"{entity.entity}'s root location reads {location.using}, which is not a database"
        )
    if request.environment not in connector.environments:
        raise _refused(f"{location.using} has no binding in {request.environment}")
    rules = RULES_BY_CONNECTOR_TYPE[connector.type]
    root = root_table(location.lookup, entity.root_key, rules)
    _refuse_pii_column(app, entity, location.using, root)
    table = _catalog_table(app, location.using, root.name)
    ordered_by = _time_column(table) or root.key_name
    windowed = table is not None and table.label in _GROWING and ordered_by != root.key_name
    order_text = root.key_column if ordered_by == root.key_name else column_text(ordered_by, rules)
    sql = recent_keys(root, entity.root_key, order_text, windowed)
    parameters: dict[str, ParameterValue] = {}
    if windowed:
        # Without an offset, as a time column is most often stored: a window some hours wider or
        # narrower lists the same newest rows.
        now = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
        parameters[SINCE] = now - timedelta(days=WINDOW_DAYS)
    # Before anything is opened, the plan included: a stopped connector stays alone.
    runs.kill.check(application, location.using)
    refuse_missing_passwords(app, [location.using], request.environment, environment.title)
    index = _index_used(runs, plans, app, connector, rules, sql, parameters, request.environment)
    details = _details(entity, location.using, request, ordered_by, windowed)
    try:
        read = runs.read_once(
            app, location.using, request.environment, sql, parameters, MAX_RECENT, listing=True
        )
    except ConnectorError as err:
        # The statement was sent: that is audited too, with why it listed nothing.
        runs.audit(
            SAMPLE_LISTED,
            {**details, "count": 0, "subjects": [], "error": str(err)},
            application,
            request.environment,
        )
        raise
    found = [str(v) for v in field_values(read.rows, entity.root_key) if v is not None]
    subjects = list(dict.fromkeys(found))[:MAX_RECENT]
    # The keys are not PII, or this was refused above: recorded so a ticket can be traced to them.
    runs.audit(
        SAMPLE_LISTED,
        {**details, "count": len(subjects), "subjects": [*subjects]},
        application,
        request.environment,
    )
    evidence = Evidence(
        connector=location.using,
        query=read.query,
        parameters={name: to_json(value) for name, value in read.parameters.items()},
        guards=[*read.guards, f"index use: {index}"],
        # The root key and nothing else, whatever the database answered with.
        rows=[{entity.root_key: subject} for subject in subjects],
        started_at=read.started_at,
        duration_ms=read.duration_ms,
    )
    return RecentSubjects(
        subjects=subjects,
        ordered_by=ordered_by,
        window=f"{WINDOW_DAYS}d" if windowed else None,
        evidence=evidence,
    )


def _entity(app: LoadedApplication, name: str, draft: str | None) -> Entity:
    application = app.application.application
    if draft is None:
        entity = app.entities.get(name)
        if entity is None:
            raise NotFoundError(f"{application} has no entity named {name}")
        return entity
    try:
        entity = parse_entity(draft)
    except ConfigError as err:
        raise RequestError(str(err), {"draft": str(err)}) from None
    if entity.entity != name:
        message = f"the draft is of entity {entity.entity}, not {name}"
        raise RequestError(message, {"draft": message})
    # Every check that needs no database, as a save runs them: nothing unchecked is listed from.
    checks = entity_checks(app, entity)
    refuse_failures(_report(entity, checks))
    return entity


def _report(entity: Entity, checks: list[SaveCheck]) -> SaveCheckReport:
    failed = sum(c.status is CheckStatus.FAIL for c in checks)
    return SaveCheckReport(
        probe=None,
        entity=entity.entity,
        checks=checks,
        passed=sum(c.status is CheckStatus.PASS for c in checks),
        warnings=sum(c.status is CheckStatus.WARN for c in checks),
        failed=failed,
        can_save=failed == 0,
        plans_not_run=0,
    )


def _refused(why: str) -> RequestError:
    message = f"recent ones cannot be listed: {why}; type or paste an ID instead"
    return RequestError(message, {"entity": message})


def _refuse_pii(entity: Entity) -> None:
    root = entity.locations[root_location(entity)]
    hidden = pii_fields(entity) | {name.lower() for name in root.pii}
    if entity.root_key.lower() in hidden:
        raise _refused(f"{entity.root_key} is PII, and a listing would show it")


def _refuse_pii_column(
    app: LoadedApplication, entity: Entity, connector: str, root: RootTable
) -> None:
    # The catalog marks the column itself, whatever name the lookup selects it under.
    table = _catalog_table(app, connector, root.name)
    for name, column in (table.columns if table else {}).items():
        if name.lower() == root.key_name and ColumnRole.PII in column.roles:
            raise _refused(f"{entity.root_key} is PII, and a listing would show it")


def _catalog_table(app: LoadedApplication, connector: str, table: str) -> CatalogTable | None:
    for entry in app.catalog.tables if app.catalog else []:
        if entry.connector == connector and entry.table.lower() == table:
            return entry
    return None


def _time_column(table: CatalogTable | None) -> str | None:
    for name, column in (table.columns if table else {}).items():
        if ColumnRole.TIME in column.roles:
            return name
    return None


def _index_used(
    runs: RunService,
    plans: PlanOpener,
    app: LoadedApplication,
    connector: SqlConnector,
    rules: DialectRules,
    sql: str,
    parameters: dict[str, ParameterValue],
    environment: str,
) -> str:
    """What the plan check says of the listing, when it passes; RequestError when it does not.

    The check a probe's save goes by, on the statement exactly as it will be sent. A plan that
    could not be read refuses the listing in every environment: nothing unproved is run.
    """
    application = app.application.application
    statement = Statement(
        "recent subjects",
        connector.connector,
        sql,
        rules,
        [],
        {db for binding in connector.environments.values() for db in binding.databases_allowed()},
        max_rows=MAX_RECENT,
        row_ceiling=connector.guards.row_ceiling,
    )
    guarded = runs.kill.guarded(application, plans)
    checks = plan_checks(app, [statement], environment, guarded, parameters)
    if not checks:
        # Never expected of a statement written here: the guard refuses it, so nothing is sent.
        raise GuardViolation(refusal(statement) or "the listing was refused by the statement guard")
    [check] = checks
    if check.status is CheckStatus.FAIL or check.plan_not_run:
        raise _refused(check.message)
    return check.message


def _details(
    entity: Entity,
    connector: str,
    request: ListRecentSubjects,
    ordered_by: str,
    windowed: bool,
) -> dict[str, JsonValue]:
    investigation: InvestigationRecord = request.investigation
    return {
        "entity": entity.entity,
        "connector": connector,
        "draft": request.draft is not None,
        "ordered_by": ordered_by,
        "window": f"{WINDOW_DAYS}d" if windowed else None,
        # Its reason and reference. Notes and a customer reference are a person's own words
        # and may name someone: they are not recorded here.
        "reason": investigation.reason.value,
        "reference": investigation.reference,
    }
