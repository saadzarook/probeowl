# Author: @SaadZarook
"""Plan checks: each lookup uses an index, read with EXPLAIN in one environment.

A lookup whose plan reads a whole large table fails; so does an identifier whose lookup
would (the identifier-index rule). A whole small table only warns. A plan that cannot be read
(a missing privilege, no binding there) warns with the reason, so saving is never blocked by
the plan reader itself.
"""

from collections.abc import Callable, Iterable, Mapping
from typing import Protocol

import sqlglot
from sqlglot import exp

from probeowl.checks.rules import Placeholders, Statement, refusal
from probeowl.checks.sql_shape import shape
from probeowl.connectors.factory import open_sql
from probeowl.connectors.plan import Access, PlanStep
from probeowl.connectors.sql import SqlLimits
from probeowl.errors import ProbeOwlError
from probeowl.model.catalog import CatalogTable, TableLabel
from probeowl.model.check import LoadedApplication
from probeowl.model.connector import SqlConnector
from probeowl.model.save_check import CheckStatus, SaveCheck

# A table this small may be read whole; past it, a lookup needs an index.
SMALL_TABLE_ROWS = 1000
# A scan under a row-cap stop reads no more rows than the cap. Only for a cap this small: the
# sample picker's 10 and the one extra row. Fixed here, not a setting.
STOPPED_SCAN_ROWS = 11
# Plans answer quickly, but Oracle's EXPLAIN PLAN takes longer than a keyed lookup.
PLAN_LIMITS = SqlLimits(statement_timeout_s=10)
IDENTIFIER_INDEX = "Identifier index"
# sqlite is owl demo's bundled file: its plan checks read SQLite's query plan.
_DIALECTS = {
    "sqlserver": "SQL Server",
    "oracle": "Oracle",
    "mariadb": "MariaDB",
    "sqlite": "Demo data",
}
# SQL Server reads a plan with fixed literals (sqlserver.plan_sql); MariaDB's EXPLAIN gets
# the placeholders' values from the check, not a subject's.
PLACEHOLDER_NOTE = "planned with placeholder values; the real plan can differ for unusual values"


class PlanSource(Protocol):
    """What a plan check needs from a SQL connector."""

    def explain(
        self,
        sql: str,
        parameters: Mapping[str, object],
        parameter_types: Mapping[str, str] | None = None,
        max_rows: int = 1,
    ) -> list[PlanStep]:
        """The plan, without running the lookup, planned with a row cap of max_rows."""
        ...

    def close(self) -> None:
        """Release the connection."""
        ...


PlanOpener = Callable[[SqlConnector, str], PlanSource | None]


def open_for_plans(connector: SqlConnector, environment: str) -> PlanSource | None:
    """The connector's adapter in environment, with the plan time limit."""
    return open_sql(connector, environment, limits=PLAN_LIMITS)


def plan_checks(
    app: LoadedApplication,
    statements: Iterable[Statement],
    environment: str | None,
    opener: PlanOpener = open_for_plans,
    parameters: Mapping[str, object] | None = None,
) -> list[SaveCheck]:
    """One check per SQL lookup: its plan in the environment, index or scan.

    parameters: the values the statements will run with, when they are known; None: placeholders.
    """
    sql = [s for s in statements if s.rules is not None and refusal(s) is None]
    if not sql:
        return []
    if environment is None:
        return [
            _check(
                CheckStatus.WARN,
                "Index use",
                "not checked: choose an environment to read plans in",
                plan_not_run=True,
            )
        ]
    catalog = {
        (t.connector, t.table.lower()): t for t in (app.catalog.tables if app.catalog else [])
    }
    sources: dict[str, PlanSource | None] = {}
    found = []
    try:
        for statement in sql:
            found.append(
                _plan_check(app, statement, environment, catalog, sources, opener, parameters)
            )
    finally:
        for source in sources.values():
            if source is not None:
                source.close()
    return found


def _plan_check(
    app: LoadedApplication,
    statement: Statement,
    environment: str,
    catalog: dict[tuple[str, str], CatalogTable],
    sources: dict[str, PlanSource | None],
    opener: PlanOpener,
    parameters: Mapping[str, object] | None = None,
) -> SaveCheck:
    connector = app.connectors[statement.connector]
    assert isinstance(connector, SqlConnector)  # only SQL statements have rules
    name = (
        IDENTIFIER_INDEX
        if statement.identifier
        else f"{statement.connector} plan · {_DIALECTS[connector.type]}"
    )

    def check(status: CheckStatus, message: str, not_run: bool = False) -> SaveCheck:
        return _check(status, name, message, statement.location, environment, not_run)

    try:
        if statement.connector not in sources:
            sources[statement.connector] = opener(connector, environment)
        source = sources[statement.connector]
        if source is None:
            return check(
                CheckStatus.WARN,
                f"index use not checked: {statement.connector} has no binding in {environment}",
                not_run=True,
            )
        values = Placeholders() if parameters is None else parameters
        # A capped listing is planned with the cap it is sent with: its plan is the stop.
        cap = _capped_listing(statement)
        steps = (
            source.explain(statement.sql, values)
            if cap is None
            else source.explain(statement.sql, values, None, cap)
        )
    except ProbeOwlError as err:
        return check(CheckStatus.WARN, f"index use not checked: {err}", not_run=True)
    assert statement.rules is not None  # filtered above
    aliases = shape(statement.sql, statement.rules.sqlglot_dialect).tables
    status, message = _verdict(statement, steps, aliases, catalog)
    # MariaDB plans with the values it is given: the note holds only when those are placeholders.
    if connector.type == "sqlserver" or (connector.type == "mariadb" and parameters is None):
        message = f"{message} ({PLACEHOLDER_NOTE})"
    return check(status, message)


def _verdict(
    statement: Statement,
    steps: list[PlanStep],
    aliases: dict[str, str],
    catalog: dict[tuple[str, str], CatalogTable],
) -> tuple[CheckStatus, str]:
    """What a plan that could be read says about the lookup."""
    scans = [s for s in steps if s.access is Access.SCAN]
    cap = _capped_listing(statement)
    # Read in index order under a row-cap stop, the scan ends after the cap's rows, whatever
    # the table's size. Where the plan states the cap, it is the plan's number that counts.
    stopped = (
        cap is not None
        and bool(scans)
        and all(
            s.stops_at_cap and (s.cap_in_plan is None or s.cap_in_plan <= STOPPED_SCAN_ROWS)
            for s in scans
        )
    )
    if stopped:
        return (
            CheckStatus.PASS,
            f"{scans[0].describe()}: read in order and stopped after {cap} rows",
        )
    large = [s for s in scans if not _small(s, aliases, statement.connector, catalog)]
    if large:
        return CheckStatus.FAIL, _scan_message(statement, large[0], aliases)
    if scans:
        step = scans[0]
        rows = _rows(step.table_rows)
        return CheckStatus.WARN, (
            f"{step.describe()} ({rows}): fine while {_table(step, aliases)} is small; "
            "index it before it grows"
        )
    used = [s.describe() for s in steps if s.access is Access.INDEX]
    # A plan with no scan and no index step named, such as a lookup the database answers from
    # a constant: say what was checked, not "reads no table", which a person reads as a fault.
    return CheckStatus.PASS, "; ".join(used) if used else "the plan reads no table in full"


def _capped_listing(statement: Statement) -> int | None:
    """The rows a plain capped listing reads, or None when the statement is not one (#310).

    One table read with no filter, join, grouping or subquery, in an order, and at most
    STOPPED_SCAN_ROWS rows of it. A filter under a stop could read the whole table looking for
    its rows, so any WHERE rules it out. The count is what a lookup sends: one more than it
    returns, to tell if there are more.
    """
    assert statement.rules is not None  # only SQL statements have plans
    cap = statement.max_rows + 1
    if cap > STOPPED_SCAN_ROWS:
        return None
    try:
        tree = sqlglot.parse_one(statement.sql, read=statement.rules.sqlglot_dialect)
    except sqlglot.errors.SqlglotError:
        return None  # the classifier reports it; here it is just not a listing
    if not isinstance(tree, exp.Select) or not tree.args.get("order"):
        return None
    if any(tree.args.get(part) for part in _NOT_A_LISTING):
        return None
    source = tree.args.get("from") or tree.args.get("from_")
    if source is None or not isinstance(source.this, exp.Table) or source.this.args.get("joins"):
        return None
    if len(list(tree.find_all(exp.Table))) != 1 or len(list(tree.find_all(exp.Select))) != 1:
        return None
    if any(True for _ in tree.find_all(exp.AggFunc, exp.Window)):
        return None
    return cap


# What makes a SELECT more than a listing: each needs rows the stop would not have read.
_NOT_A_LISTING = ("where", "joins", "group", "having", "distinct", "limit", "with", "with_")


def _rows(count: int | None) -> str:
    if count is None:
        return "small"
    return "about 1 row" if count == 1 else f"about {count} rows"


def _small(
    step: PlanStep,
    aliases: dict[str, str],
    connector: str,
    catalog: dict[tuple[str, str], CatalogTable],
) -> bool:
    entry = catalog.get((connector, _table(step, aliases)))
    if entry is not None and entry.label is TableLabel.REFERENCE:
        return True
    return step.table_rows is not None and step.table_rows <= SMALL_TABLE_ROWS


def _table(step: PlanStep, aliases: dict[str, str]) -> str:
    named = step.table or step.index or "a table"
    return aliases.get(named, named)


def _scan_message(statement: Statement, step: PlanStep, aliases: dict[str, str]) -> str:
    table = _table(step, aliases)
    if statement.identifier is not None:
        name, via = statement.identifier
        field = via.split(".")[1]
        return (
            f"identifier {name}: {step.describe()}. Looking a subject up by {name} would read "
            f"all of {table}: index the column behind {via} ({field})"
        )
    return (
        f"{step.describe()}: the lookup would read all of {table}. Index the column it filters "
        "on, or look rows up by a key"
    )


def _check(
    status: CheckStatus,
    name: str,
    message: str,
    location: str | None = None,
    environment: str | None = None,
    plan_not_run: bool = False,
) -> SaveCheck:
    return SaveCheck(
        check=name,
        status=status,
        message=message,
        location=location,
        environment=environment,
        plan_not_run=plan_not_run,
    )
