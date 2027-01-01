# Author: @SaadZarook
"""The demo's connector: SQLite, reading owl demo's own copy of its data (docs/owl-demo.md).

It opens that one file, read-only, at a fixed path, and no other: there is no host, database or
path to give it, and nothing a person configures says where it is. owl demo's setup makes the
copy from the file bundled with ProbeOwl at each start (probeowl/demo/data.py); this connector
never opens the bundled file and never writes. The statement
guard checks every lookup as for any database. SQLite has no server to hold a session to its
limits, so the connection holds them itself:

- the file is opened read-only (mode=ro), and the session is query_only;
- an authorizer allows reading and nothing else, whatever the statement;
- no value may be longer than MAX_LENGTH, so no function can fill memory;
- a statement is stopped at the statement timeout, as a server would stop it.
"""

import math
import sqlite3
import time
from collections.abc import Generator, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime
from datetime import time as clock_time
from decimal import Decimal
from pathlib import Path
from typing import Any

from probeowl.connectors.failures import Failure
from probeowl.connectors.plan import Access, PlanStep
from probeowl.connectors.schema import ColumnRow, IndexColumnRow, TableKey, assemble
from probeowl.connectors.sql import LagUnknown, SqlAdapter, SqlLimits
from probeowl.errors import ConnectorError
from probeowl.guards.dialects import SQLITE
from probeowl.guards.statement import GuardedQuery
from probeowl.model.connector import ConnectorGuards, SqlBinding, SqlConnector
from probeowl.model.schema import TableSchema
from probeowl.secrets import Secret


def demo_data_file() -> Path:
    """The one file the demo's connector opens: owl demo's copy, in the demo's own folder.

    A fixed path under the person's home folder, ~/.probeowl/demo/data.db: not a setting.
    """
    return Path.home() / ".probeowl" / "demo" / "data.db"


MAX_LENGTH = 1_000_000  # bytes in one value or one statement
# How many of SQLite's steps pass between two looks at the clock.
_STEPS_BETWEEN_CHECKS = 1_000

# What a read needs: the statement itself, its columns, its functions and a recursive CTE.
_READS = frozenset(
    {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
)
# The table-valued PRAGMAs the schema import reads. None of them changes a setting.
_SCHEMA_PRAGMAS = frozenset({"table_info", "index_list", "index_info"})

_TABLES = "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
_COLUMNS = 'SELECT name, type, "notnull", pk FROM pragma_table_info(?) ORDER BY cid'
_INDEXES = 'SELECT name, "unique", origin FROM pragma_index_list(?)'
_INDEX_COLUMNS = "SELECT name FROM pragma_index_info(?) ORDER BY seqno"

# A binding only so that the shared adapter code has one; nothing connects with it.
_NO_BINDING = SqlBinding(host="bundled-demo-file", user="none", secret="env:PROBEOWL_DEMO_UNUSED")


def _authorize(action: int, first: str | None, second: str | None, *_: object) -> int:
    """Allow a read, and nothing else, whatever statement asks."""
    if action == sqlite3.SQLITE_FUNCTION:
        forbidden = (second or "").upper() in SQLITE.forbidden_functions
        return sqlite3.SQLITE_DENY if forbidden else sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_PRAGMA:
        return sqlite3.SQLITE_OK if first in _SCHEMA_PRAGMAS else sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK if action in _READS else sqlite3.SQLITE_DENY


class DemoAdapter(SqlAdapter):
    """A read-only connection to owl demo's copy of its data."""

    rules = SQLITE
    replica_role = "Bundled file"
    lag_privilege = "nothing: a file has no replica"
    lag_denied = ()
    plan_privilege = "nothing: a file has no logins"
    plan_denied = ()
    needs_secret = False

    @classmethod
    def for_binding(cls, binding: SqlBinding, password: Secret, limits: SqlLimits) -> "DemoAdapter":
        """The demo's copy, whatever the binding says: a binding cannot point this elsewhere."""
        return cls(limits)

    def __init__(self, limits: SqlLimits | None = None):
        super().__init__(_NO_BINDING, Secret(""), limits)
        self._deadline = math.inf

    def _connect(self) -> Any:
        # A URI, so that mode=ro can be said: SQLite then refuses every write to the file, and
        # does not create it if it is missing.
        connection = sqlite3.connect(
            f"file:{demo_data_file().as_posix()}?mode=ro",
            uri=True,
            isolation_level=None,
            check_same_thread=False,  # a run may use the connection from a worker thread
        )
        connection.execute("PRAGMA query_only = 1")
        connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_LENGTH)
        connection.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, MAX_LENGTH)
        connection.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        connection.set_progress_handler(self._out_of_time, _STEPS_BETWEEN_CHECKS)
        # Last: from here on the connection can only read.
        connection.set_authorizer(_authorize)
        return connection

    def _out_of_time(self) -> int:
        """Non-zero stops the statement that is running: SQLite then reports "interrupted"."""
        return int(time.monotonic() > self._deadline)

    def _execute(self, sql: str, parameters: Any = ()) -> sqlite3.Cursor:
        self._deadline = time.monotonic() + self._limits.statement_timeout_s
        cursor: sqlite3.Cursor = self._connection.execute(sql, parameters)
        return cursor

    def _run(
        self, query: GuardedQuery, parameter_types: Mapping[str, str]
    ) -> Generator[dict[str, Any]]:
        cursor = self._execute(query.sql, _bound(query))
        try:
            columns = [column[0] for column in cursor.description]
            while batch := cursor.fetchmany(100):
                for row in batch:
                    yield dict(zip(columns, row, strict=True))
        finally:
            cursor.close()

    def _sql_sent(self, query: GuardedQuery) -> str:
        return query.sql

    def _session_guards(self) -> list[str]:
        return [
            "file opened read-only (mode=ro), query_only",
            "authorizer: reads only",
            f"statement stopped after {self._limits.statement_timeout_s} s",
            f"no value longer than {MAX_LENGTH:,} bytes",
        ]

    @classmethod
    def transport_of(cls, binding: SqlBinding) -> str:
        return "a file on this machine: no network"

    def _explain(self, query: GuardedQuery, parameter_types: Mapping[str, str]) -> list[PlanStep]:
        # EXPLAIN QUERY PLAN reads the plan only: the SELECT is not run.
        cursor = self._execute("EXPLAIN QUERY PLAN " + query.sql, _bound(query))
        try:
            return explain_steps([str(row[3]) for row in cursor.fetchall()])
        finally:
            cursor.close()

    def _read_schema(self) -> tuple[list[TableSchema], str | None]:
        columns: list[ColumnRow] = []
        index_columns: list[IndexColumnRow] = []
        rows: dict[TableKey, int | None] = {}
        for (table,) in self._query(_TABLES):
            key: TableKey = (None, table)
            for name, type_, not_null, _pk in self._query(_COLUMNS, (table,)):
                columns.append(ColumnRow(key, name, type_, not not_null))
            for index, unique, origin in self._query(_INDEXES, (table,)):
                for (column,) in self._query(_INDEX_COLUMNS, (index,)):
                    index_columns.append(
                        IndexColumnRow(key, index, bool(unique), origin == "pk", column)
                    )
            # An INTEGER PRIMARY KEY is the row id itself and has no index to list.
            primary = [name for name, _t, _n, pk in self._query(_COLUMNS, (table,)) if pk]
            if primary and not any(c.primary for c in index_columns if c.table == key):
                index_columns += [
                    IndexColumnRow(key, "PRIMARY", True, True, name) for name in primary
                ]
            rows[key] = None  # SQLite keeps no estimate, and a count would read the data
        return assemble(columns, index_columns, rows)

    def _query(self, sql: str, parameters: Any = ()) -> list[tuple[Any, ...]]:
        cursor = self._execute(sql, parameters)
        try:
            return [tuple(row) for row in cursor.fetchall()]
        finally:
            cursor.close()

    def _read_lag(self) -> float:
        raise LagUnknown("the demo reads a file bundled with ProbeOwl, not a replica")

    def _driver_error(self) -> type[Exception]:
        return sqlite3.Error

    def _classify(self, err: Exception) -> Failure:
        text = str(err)
        if "interrupted" in text:
            return Failure.TIMED_OUT
        if "unable to open" in text:
            return Failure.CONNECTION
        return Failure.REFUSED if isinstance(err, sqlite3.DatabaseError) else Failure.UNKNOWN


def demo_connector(name: str, environments: Iterable[str]) -> SqlConnector:
    """A demo connector, bound in each environment to the one bundled file.

    Made in code, by owl demo only. `sqlite` is no type a connector file can name, so this goes
    around the model's validation on purpose, and nowhere else does.
    """
    return SqlConnector.model_construct(
        connector=name,
        type="sqlite",  # type: ignore[arg-type]
        owner=None,
        guards=ConnectorGuards(),
        environments=dict.fromkeys(environments, _NO_BINDING),
    )


def explain_steps(details: Sequence[str]) -> list[PlanStep]:
    """EXPLAIN QUERY PLAN's lines as plan steps.

    One line that is a SCAN is a table or an index read in its own order: SQLite says a sort
    in a line of its own (USE TEMP B-TREE FOR ORDER BY), and any second table in another. So
    under the statement's LIMIT, which the plan never shows, that scan ends at the cap (#310).
    """
    steps = [explain_step(detail) for detail in details]
    if len(steps) == 1 and steps[0].access is Access.SCAN:
        return [replace(steps[0], stops_at_cap=True)]
    return steps


def explain_step(detail: str) -> PlanStep:
    """One line of EXPLAIN QUERY PLAN, such as 'SEARCH topups USING INDEX ix (id=?)'."""
    words = detail.split()
    kind = words[0] if words else ""
    table = words[1].lower() if len(words) > 1 and kind in ("SEARCH", "SCAN") else None
    index = None
    if "INDEX" in words and words.index("INDEX") + 1 < len(words):
        index = words[words.index("INDEX") + 1]
    if kind == "SEARCH":
        # By an index, or by the row id of an INTEGER PRIMARY KEY.
        return PlanStep(detail, Access.INDEX, table, index or "PRIMARY")
    if kind == "SCAN":
        # Every row of the table, or every entry of an index.
        return PlanStep(detail, Access.SCAN, table, index)
    return PlanStep(detail, Access.OTHER, None)


def _bound(query: GuardedQuery) -> dict[str, Any]:
    """The parameters as sqlite3 takes them: it has no type for a decimal or a time."""
    if not isinstance(query.parameters, dict):
        raise ConnectorError("the demo's lookups bind their parameters by name")
    return {name: _plain(value) for name, value in query.parameters.items()}


def _plain(value: object) -> object:
    if isinstance(value, Decimal):
        # The file keeps a decimal as exact text ('500.00'), so a float would never equal it.
        return str(value)
    if isinstance(value, datetime):
        # The file keeps times as UTC text, 'YYYY-MM-DD HH:MM:SS'.
        if value.tzinfo is not None:
            value = value.astimezone(UTC).replace(tzinfo=None)
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, date | clock_time):
        return value.isoformat()
    return value
