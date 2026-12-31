# Author: @SaadZarook
"""Build the demo's data file from the seed of the test databases (docs/owl-demo.md, The data).

    cd backend && uv run python ../dev/demo/build_data.py [out]

Reads dev/seed's three files, the same ones the SQL Server, Oracle and MariaDB test databases are
made from, and writes one SQLite file with their tables and rows: backend/probeowl/demo/demo.db,
which is committed and goes in the wheel. backend/tests/test_demo_data.py fails when the
committed file and the seed disagree.

The seeds date their rows from the moment of seeding ("three hours ago"). A file in a wheel
cannot: it would age, and the same commit would build another wheel each day (#155). So times
count from ANCHOR instead, and what the seed puts in the future goes ten years on, so that the
card that is valid in the seed stays valid in the demo.

SQLite has no decimal type: a decimal(12,2) column would keep 500.00 as the float 500.0. So a
column with decimal places is kept as text with exactly those places ('500.00'), which reads as
a real system's amount does and compares exactly; one with none is an integer.
"""

import hashlib
import logging
import re
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import sqlglot
from sqlglot import exp

REPO = Path(__file__).resolve().parents[2]
SEED = REPO / "dev" / "seed"
OUT = REPO / "backend" / "probeowl" / "demo" / "demo.db"
# The moment its times count from. owl demo moves them to now from the same moment (#315).
ANCHOR = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)
STAYS_AHEAD = timedelta(days=3653)  # ten years

# The one index the seeds do not have. SQL Server's plan for the runbook's outbox query passes
# the plan check on its estimate; SQLite's is a scan of the table, which the check refuses.
DEMO_INDEXES = ("CREATE INDEX ix_outbox_events_aggregate ON outbox_events (aggregate_id)",)

_UNITS = {"MINUTE": "minutes", "HOUR": "hours", "DAY": "days"}
# The three ways the seeds say "from now": T-SQL, Oracle, MariaDB.
_FROM_NOW = (
    (re.compile(r"DATEADD\((\w+),\s*(-?\d+),\s*SYSUTCDATETIME\(\)\)", re.I), "tsql"),
    (re.compile(r"SYSTIMESTAMP\s*([+-])\s*INTERVAL\s*'(\d+)'\s*(\w+)", re.I), "oracle"),
    (re.compile(r"CURDATE\(\)\s*([+-])\s*INTERVAL\s*(\d+)\s*(\w+)", re.I), "mariadb"),
)
_NOW = re.compile(r"SYSUTCDATETIME|SYSTIMESTAMP|SYSDATE|GETDATE|CURDATE|NOW\(\)|CURRENT_", re.I)
# Lines for sqlcmd and SQL*Plus, not for a database.
_CLIENT_LINE = re.compile(
    r"^\s*(GO|USE\b.*|IF DB_ID.*|WHENEVER\b.*|ALTER SESSION\b.*|COMMIT;|EXIT)\s*$", re.I
)


def moment(unit: str, amount: int, *, date_only: bool) -> str:
    """The seed's "amount units from now" as a fixed time, written as SQLite keeps it."""
    at = ANCHOR + timedelta(**{_UNITS[unit.upper()]: amount})
    if amount > 0:
        at += STAYS_AHEAD
    return f"'{at:%Y-%m-%d}'" if date_only else f"'{at:%Y-%m-%d %H:%M:%S}'"


def fixed_times(sql: str) -> str:
    """The seed with every "from now" made a fixed time; an unknown form stops the build."""

    def replace(match: re.Match[str], form: str) -> str:
        if form == "tsql":
            return moment(match[1], int(match[2]), date_only=False)
        amount = int(match[2]) * (1 if match[1] == "+" else -1)
        return moment(match[3], amount, date_only=form == "mariadb")

    for pattern, form in _FROM_NOW:
        sql = pattern.sub(lambda m, form=form: replace(m, form), sql)  # type: ignore[misc]
    left = _NOW.search(sql)
    if left is not None:
        raise SystemExit(f"the seed reads the clock in a way this build does not know: {left[0]}")
    return sql


def statements(path: Path, dialect: str) -> list[exp.Expression]:
    """One seed file's CREATE and INSERT statements, with its client's own lines left out."""
    text = path.read_text(encoding="utf-8").replace("&1..", "")
    kept = "\n".join(line for line in text.splitlines() if not _CLIENT_LINE.match(line))
    parsed = sqlglot.parse(fixed_times(kept), read=dialect)
    # Tables, indexes and rows only: a file has no logins, users or grants.
    return [s for s in parsed if isinstance(s, exp.Insert) or _makes_a_table_or_index(s)]


def _makes_a_table_or_index(statement: exp.Expression | None) -> bool:
    return isinstance(statement, exp.Create) and statement.kind in ("TABLE", "INDEX")


# table -> column -> decimal places, for each column the seeds give a decimal type.
Places = dict[str, dict[str, int]]


def exact_decimals(statement: exp.Expression, places: Places) -> None:
    """Make a table's decimal columns text or integer, and write its rows' amounts to match."""
    if isinstance(statement, exp.Create) and isinstance(statement.this, exp.Schema):
        columns = places.setdefault(statement.this.this.name.lower(), {})
        for column in statement.this.find_all(exp.ColumnDef):
            kind = column.kind
            if kind is None or kind.this != exp.DataType.Type.DECIMAL:
                continue
            sizes = [int(size.name) for size in kind.expressions]
            scale = sizes[1] if len(sizes) > 1 else 0
            columns[column.name.lower()] = scale
            column.set("kind", exp.DataType.build("TEXT" if scale else "INTEGER"))
    elif isinstance(statement, exp.Insert) and isinstance(statement.this, exp.Schema):
        columns = places.get(statement.this.this.name.lower(), {})
        names = [column.name.lower() for column in statement.this.expressions]
        for row in statement.expression.expressions:
            for name, value in zip(names, row.expressions, strict=True):
                scale = columns.get(name)
                if scale and isinstance(value, exp.Literal) and value.is_number:
                    exact = Decimal(value.name).quantize(Decimal(1).scaleb(-scale))
                    value.replace(exp.Literal.string(str(exact)))
    elif isinstance(statement, exp.Insert):
        raise SystemExit(f"a seed's INSERT names no columns: {statement.sql()[:60]}")


def for_sqlite(statement: exp.Expression, places: Places) -> str:
    """The statement as SQLite runs it: one database, so no schema name before a table."""
    exact_decimals(statement, places)
    for table in statement.find_all(exp.Table):
        table.set("db", None)
        table.set("catalog", None)
    # sqlglot spells out each dialect's order of NULLs in an index; SQLite refuses it there.
    for ordered in list(statement.find_all(exp.Ordered)):
        ordered.replace(ordered.this)  # the seeds' keys and indexes are all ascending
    return statement.sql("sqlite")


def build(out: Path) -> None:
    """Write the demo's data file to out, replacing what is there."""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    places: Places = {}
    with sqlite3.connect(out) as file:
        for path, dialect in (
            (SEED / "sqlserver" / "wallet.sql", "tsql"),
            (SEED / "oracle" / "ledger.sql", "oracle"),
            (SEED / "mariadb" / "access.sql", "mysql"),
        ):
            for statement in statements(path, dialect):
                file.execute(for_sqlite(statement, places))
        for index in DEMO_INDEXES:
            file.execute(index)
        file.commit()
        file.execute("VACUUM")
    file.close()


if __name__ == "__main__":
    logging.getLogger("sqlglot").setLevel(logging.ERROR)  # it warns of each grant it cannot read
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    build(target)
    print(f"Built the demo's data in {target}", file=sys.stderr)
    # owl demo copies the file only when it has this checksum (probeowl/demo/data.py).
    print(f'BUNDLED_SHA256 = "{hashlib.sha256(target.read_bytes()).hexdigest()}"', file=sys.stderr)
