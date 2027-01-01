# Author: @SaadZarook
"""The demo's connector: only owl demo's copy of its data, and only to read it."""

import inspect
import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import pytest

from probeowl.connectors import demo
from probeowl.connectors.demo import (
    MAX_LENGTH,
    DemoAdapter,
    demo_connector,
    demo_data_file,
    explain_step,
)
from probeowl.connectors.factory import configured_guards, open_connector
from probeowl.connectors.plan import Access
from probeowl.connectors.sql import SqlLimits
from probeowl.demo import demo_home
from probeowl.demo.data import ANCHOR, BUNDLED, fresh_copy
from probeowl.errors import ConnectorError, GuardViolation
from probeowl.secrets import Secret

ENDLESS = "WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM c) SELECT max(n) FROM c"
WRITE = "INSERT INTO currencies (code, name, minor_units) VALUES ('XXX', 'none', 0)"


@pytest.fixture(autouse=True)
def copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """owl demo's copy in a home of the test's own, its dates as the bundled file has them."""
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    return fresh_copy(now=ANCHOR)


@pytest.fixture
def adapter() -> Iterator[DemoAdapter]:
    opened = DemoAdapter(SqlLimits(statement_timeout_s=1))
    yield opened
    opened.close()


@pytest.fixture
def raw(adapter: DemoAdapter) -> sqlite3.Connection:
    """The adapter's own connection, as if a statement had got past the statement guard."""
    connection: sqlite3.Connection = adapter._connect()
    adapter._connection = connection  # closed with the adapter
    return connection


# --- What it reads ----------------------------------------------------------------------------


def test_a_lookup_reads_the_bundled_file_with_its_guards_in_evidence(adapter: DemoAdapter) -> None:
    result = adapter.lookup("SELECT id, status FROM topups WHERE id = :id", {"id": "tp_91f2c7"}, 5)
    assert result.rows == [{"id": "tp_91f2c7", "status": "succeeded"}]
    assert result.query == "SELECT id, status FROM topups WHERE id = :id LIMIT 6"
    assert result.guards == [
        "single SELECT",
        "row cap 5 (one extra row is read to tell if there are more)",
        "1 parameters bound, none interpolated",
        "runs as written: only its parameters and row cap are filled in",
        "file opened read-only (mode=ro), query_only",
        "authorizer: reads only",
        "statement stopped after 1 s",
        f"no value longer than {MAX_LENGTH:,} bytes",
        "a file on this machine: no network",
    ]


def test_more_rows_than_the_cap_are_cut_and_counted(adapter: DemoAdapter) -> None:
    result = adapter.lookup("SELECT id FROM topups ORDER BY id", {}, 2)
    assert len(result.rows) == 2 and result.truncated is not None
    assert result.rows_total == 6


def test_a_decimal_is_kept_and_bound_as_exact_text(adapter: DemoAdapter) -> None:
    # SQLite has no decimal type: a float would read 500.0 and round what it sums.
    found = adapter.lookup("SELECT amount FROM topups WHERE id = :id", {"id": "tp_91f2c7"}, 5)
    assert found.rows == [{"amount": "500.00"}]
    result = adapter.lookup(
        "SELECT id FROM topups WHERE amount = :amount", {"amount": Decimal("500.00")}, 5
    )
    assert result.rows == [{"id": "tp_91f2c7"}]
    # A whole number column takes one as a number.
    rule = adapter.lookup(
        "SELECT TXN_TYPE FROM FEE_RULES WHERE RULE_ID = :id", {"id": Decimal("1")}, 5
    )
    assert rule.rows == [{"TXN_TYPE": "topup_card"}]


# --- Only the bundled file --------------------------------------------------------------------


def test_the_adapter_takes_no_path_host_or_database() -> None:
    # Nothing a person or a config file can set says which file is opened.
    assert list(inspect.signature(DemoAdapter).parameters) == ["limits"]
    # A fixed place in the demo's own folder, read from no setting and no environment variable.
    assert inspect.signature(demo_data_file).parameters == {}
    assert demo_data_file() == Path.home() / ".probeowl" / "demo" / "data.db"
    assert demo_data_file().parent == demo_home()


def test_it_never_opens_the_bundled_file(copy: Path, adapter: DemoAdapter) -> None:
    # What it reads is the copy: a row that only the copy holds is what comes back.
    with closing(sqlite3.connect(copy)) as changed:
        changed.execute("UPDATE currencies SET name = 'only in the copy' WHERE code = 'USD'")
        changed.commit()
    found = adapter.lookup("SELECT name FROM currencies WHERE code = :code", {"code": "USD"}, 5)
    assert found.rows == [{"name": "only in the copy"}]
    assert copy != BUNDLED and copy.parent != BUNDLED.parent


def test_a_binding_cannot_point_it_at_another_file(tmp_path: Path) -> None:
    # Whatever a binding is made to say, the factory opens the bundled file, and asks no secret.
    other = tmp_path / "other.db"
    sqlite3.connect(other).close()
    connector = demo_connector("wallet_db", ["uat", "prod"])
    pointed = connector.environments["uat"].model_copy(
        update={"host": str(other), "database": str(other)}
    )
    connector.environments["uat"] = pointed

    def no_secret(reference: str) -> Secret:
        raise AssertionError("the demo's connector has no secret to read")

    opened = open_connector(connector, "uat", no_secret)
    assert isinstance(opened, DemoAdapter)
    try:
        assert opened.lookup("SELECT code FROM currencies", {}, 5).rows == [{"code": "USD"}]
    finally:
        opened.close()
    assert open_connector(connector, "dev", no_secret) is None  # no binding: Not configured
    assert "authorizer: reads only" in configured_guards(connector, "prod")


def test_a_missing_file_is_a_connector_error_and_no_file_is_created(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, adapter: DemoAdapter
) -> None:
    missing = tmp_path / "gone" / "data.db"
    missing.parent.mkdir()
    monkeypatch.setattr(demo, "demo_data_file", lambda: missing)
    with pytest.raises(ConnectorError, match="could not be made"):
        adapter.lookup("SELECT id FROM topups", {}, 5)
    assert not missing.exists()  # mode=ro never creates


def test_another_file_cannot_be_attached(adapter: DemoAdapter, raw: sqlite3.Connection) -> None:
    with pytest.raises(GuardViolation, match="only a SELECT may run"):
        adapter.lookup("ATTACH DATABASE 'other.db' AS other", {}, 5)
    # And past the guard: the authorizer refuses it, and the connection allows none attached.
    with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
        raw.execute("ATTACH DATABASE ':memory:' AS other")
    assert raw.getlimit(sqlite3.SQLITE_LIMIT_ATTACHED) == 0


# --- A write is refused, at each line of defence ----------------------------------------------


def test_a_write_is_refused_by_the_statement_guard(adapter: DemoAdapter) -> None:
    with pytest.raises(GuardViolation, match="only a SELECT may run; found INSERT"):
        adapter.lookup(WRITE, {}, 5)


@pytest.mark.parametrize(
    "statement",
    [
        WRITE,
        "UPDATE topups SET status = 'failed'",
        "DELETE FROM topups",
        "DROP TABLE topups",
        "CREATE TABLE x (a)",
        "CREATE TEMP TABLE x (a)",
        "PRAGMA query_only = 0",
        "PRAGMA writable_schema = 1",
        "VACUUM",
        "BEGIN IMMEDIATE",
    ],
)
def test_past_the_guard_the_authorizer_refuses_whatever_is_not_a_read(
    raw: sqlite3.Connection, statement: str
) -> None:
    with pytest.raises(sqlite3.DatabaseError, match=r"not authorized|authorization denied"):
        raw.execute(statement)


def test_past_the_authorizer_the_session_is_query_only(raw: sqlite3.Connection) -> None:
    raw.set_authorizer(None)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        raw.execute(WRITE)


def test_past_query_only_the_file_itself_is_opened_read_only(raw: sqlite3.Connection) -> None:
    raw.set_authorizer(None)
    raw.execute("PRAGMA query_only = 0")
    with pytest.raises(sqlite3.OperationalError, match="readonly database"):
        raw.execute(WRITE)
    assert raw.execute("SELECT count(*) FROM currencies").fetchone() == (1,)


def test_a_forbidden_function_is_refused_past_the_guard_too(raw: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
        raw.execute("SELECT zeroblob(10)")


# --- What the guard cannot stop, the connection does ------------------------------------------


def never_built(adapter: DemoAdapter, sql: str) -> bool:
    """Whether the connection kept sql's value from being built.

    SQLite either refuses the statement or, in some versions, gives NULL in place of a value
    over the limit. Either way the value never exists.
    """
    try:
        [row] = adapter.lookup(sql, {}, 5).rows
    except ConnectorError as refused:
        assert "refused by the database" in str(refused)
        return True
    return list(row.values()) == [None]


def test_a_value_that_would_fill_memory_is_never_built(adapter: DemoAdapter) -> None:
    # Each is a single SELECT, so the statement guard passes it: the connection's length limit
    # is what stops it.
    assert never_built(adapter, "SELECT printf('%1000000000d', 1) AS big")
    assert never_built(adapter, "SELECT length(printf('%2000000d', 1)) AS n")
    with pytest.raises(ConnectorError, match="refused by the database"):
        adapter.lookup(
            "SELECT replace(printf('%900000d', 1), ' ', 'xxxxxxxxxxxxxxxx') AS big", {}, 5
        )
    with pytest.raises(ConnectorError, match="refused by the database"):
        adapter.lookup("SELECT group_concat(printf('%900000d', 1)) AS big FROM topups", {}, 5)
    # And the connection is usable afterwards.
    assert adapter.lookup("SELECT code FROM currencies", {}, 5).rows == [{"code": "USD"}]


def test_without_the_length_limit_the_same_value_is_built() -> None:
    # The control: two million bytes, over the demo's limit and far under SQLite's own.
    with sqlite3.connect(":memory:") as unlimited:
        built = unlimited.execute("SELECT length(printf('%2000000d', 1)) AS n").fetchone()
    unlimited.close()
    assert built == (2_000_000,)


def test_an_endless_statement_is_stopped_at_the_statement_timeout(adapter: DemoAdapter) -> None:
    start = time.monotonic()
    with pytest.raises(ConnectorError, match="the statement timed out after 1 s"):
        adapter.lookup(ENDLESS, {}, 5)
    assert 0.9 < time.monotonic() - start < 4
    assert adapter.lookup("SELECT code FROM currencies", {}, 5).rows == [{"code": "USD"}]


def test_the_deadline_starts_again_for_each_statement(adapter: DemoAdapter) -> None:
    with pytest.raises(ConnectorError, match="timed out"):
        adapter.lookup(ENDLESS, {}, 5)
    time.sleep(1.1)  # longer than the timeout since the first statement began
    assert adapter.lookup("SELECT code FROM currencies", {}, 5).rows == [{"code": "USD"}]


# --- Plans, schema, lag -----------------------------------------------------------------------


def test_the_plan_says_index_or_scan(adapter: DemoAdapter) -> None:
    [by_key] = adapter.explain("SELECT status FROM topups WHERE id = :id", {"id": "tp_91f2c7"})
    assert (by_key.access, by_key.table) == (Access.INDEX, "topups")
    [scan] = adapter.explain("SELECT id FROM topups WHERE app_version = :v", {"v": "5.3.0"})
    assert (scan.access, scan.table) == (Access.SCAN, "topups")


@pytest.mark.parametrize(
    ("detail", "access", "index"),
    [
        (
            "SEARCH topups USING INDEX sqlite_autoindex_topups_1 (id=?)",
            Access.INDEX,
            "sqlite_autoindex_topups_1",
        ),
        ("SEARCH t USING INTEGER PRIMARY KEY (rowid=?)", Access.INDEX, "PRIMARY"),
        ("SEARCH t USING COVERING INDEX ix_a (a=?)", Access.INDEX, "ix_a"),
        ("SCAN topups", Access.SCAN, None),
        ("SCAN t USING COVERING INDEX ix_a", Access.SCAN, "ix_a"),
        ("USE TEMP B-TREE FOR ORDER BY", Access.OTHER, None),
    ],
)
def test_each_line_of_the_plan_is_read(detail: str, access: Access, index: str | None) -> None:
    step = explain_step(detail)
    assert (step.access, step.index) == (access, index)


def test_the_schema_import_reads_tables_keys_and_indexes_never_rows(adapter: DemoAdapter) -> None:
    tables, left_out = adapter.import_schema()
    assert left_out is None
    by_name = {table.table: table for table in tables}
    assert {"topups", "LEDGER_ENTRIES", "cards", "visitor_profile"} <= set(by_name)
    topups = by_name["topups"]
    assert topups.primary_key == ["id"] and topups.approx_rows is None
    assert "ix_topups_created_at" in [index.name for index in topups.indexes]
    assert by_name["LEDGER_ENTRIES"].primary_key == ["TXN_ID", "DIRECTION"]
    assert by_name["provider_webhooks"].primary_key == ["id"]  # an INTEGER PRIMARY KEY


def test_a_file_has_no_replica_lag_and_says_so(adapter: DemoAdapter) -> None:
    lag = adapter.replica_lag()
    assert lag.seconds is None and "not a replica" in lag.note
