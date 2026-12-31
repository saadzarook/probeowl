# Author: @SaadZarook
"""An index read in order under a row-cap stop passes the plan check (#310).

The sample picker lists `SELECT key FROM table ORDER BY key DESC` under a cap of 11 rows. Its
plan is a scan, which the plan check refused on any table it could not show to be small, although
the stop ends the read after 11 rows. The plans here are the ones the real servers gave for that
statement; each adapter's database tests ask the server itself.
"""

import pytest

from probeowl.checks.plans import STOPPED_SCAN_ROWS, _capped_listing, _verdict
from probeowl.checks.rules import Statement
from probeowl.connectors import demo
from probeowl.connectors.oracle import plan_table_steps
from probeowl.connectors.plan import Access, PlanStep
from probeowl.connectors.sqlserver import showplan_steps
from probeowl.guards.dialects import MARIADB, ORACLE, SQLITE, SQLSERVER, DialectRules
from probeowl.model.save_check import CheckStatus
from tests.conftest import Setup
from tests.plan_fakes import Plans
from tests.test_sample_picker import UAT, VISITORS, newest, nothing_was_sent

LISTING = "SELECT id AS visitor_profile_id FROM visitor_profile ORDER BY id DESC"


def listing(sql: str = LISTING, max_rows: int = 10, rules: DialectRules = SQLSERVER) -> Statement:
    return Statement("listing", "access_db", sql, rules, [], set(), max_rows=max_rows)


# --- The statement: a plain capped listing ------------------------------------------------------


@pytest.mark.parametrize("rules", [SQLSERVER, ORACLE, MARIADB, SQLITE])
def test_one_table_in_an_order_under_a_small_cap_is_a_capped_listing(rules: DialectRules) -> None:
    # The rows a lookup sends for: one more than it returns, to tell if there are more.
    assert _capped_listing(listing(rules=rules)) == 11 == STOPPED_SCAN_ROWS


@pytest.mark.parametrize(
    "sql",
    [
        # A filter under a stop can read the whole table looking for its rows.
        "SELECT id FROM visitor_profile WHERE status = 'active' ORDER BY id DESC",
        "SELECT id FROM visitor_profile",  # no order: nothing says an index is read in one
        "SELECT v.id FROM visitor_profile v JOIN cards c ON c.visitor_id = v.id ORDER BY v.id",
        "SELECT id FROM visitor_profile, cards ORDER BY id",
        "SELECT DISTINCT status FROM visitor_profile ORDER BY status",
        "SELECT status FROM visitor_profile GROUP BY status ORDER BY status",
        "SELECT status FROM visitor_profile GROUP BY status HAVING count(*) > 1 ORDER BY status",
        "SELECT max(id) FROM visitor_profile ORDER BY 1",
        "SELECT id, row_number() OVER (ORDER BY id) FROM visitor_profile ORDER BY id",
        "SELECT id FROM (SELECT id FROM visitor_profile) v ORDER BY id",
        "SELECT id, (SELECT count(*) FROM cards) FROM visitor_profile ORDER BY id",
        "WITH v AS (SELECT id FROM visitor_profile) SELECT id FROM v ORDER BY id",
        "SELECT id FROM visitor_profile UNION SELECT id FROM cards ORDER BY id",
        "SELECT id FROM visitor_profile ORDER BY id LIMIT 5",  # a cap of its own: not the guard's
    ],
)
def test_anything_more_than_a_listing_is_not_one(sql: str) -> None:
    assert _capped_listing(listing(sql, rules=MARIADB)) is None


def test_a_cap_above_eleven_rows_is_not_one() -> None:
    assert _capped_listing(listing(max_rows=10)) == 11
    assert _capped_listing(listing(max_rows=11)) is None  # 12 rows read
    assert _capped_listing(listing(max_rows=100)) is None


# --- SQL Server: a Top over one ordered index scan ----------------------------------------------

SHOWPLAN = (
    '<ShowPlanXML xmlns="http://schemas.microsoft.com/sqlserver/2004/07/showplan">%s</ShowPlanXML>'
)
SCAN = (
    '<RelOp PhysicalOp="Clustered Index Scan" LogicalOp="Clustered Index Scan" EstimateRows="11" '
    'TableCardinality="2000"><IndexScan Ordered="%s" ScanDirection="BACKWARD">%s'
    '<Object Database="[probeowl_test]" Schema="[dbo]" Table="[topups]" Index="[PK_topups]" '
    'IndexKind="Clustered"/></IndexScan></RelOp>'
)


def top(rows: str, under: str) -> str:
    """As SQL Server 2025 writes TOP (n): the count is a constant under TopExpression."""
    return SHOWPLAN % (
        '<RelOp PhysicalOp="Top" LogicalOp="Top" EstimateRows="11"><Top RowCount="0" IsPercent="0">'
        f'<TopExpression><ScalarOperator ScalarString="{rows}"><Const ConstValue="{rows}"/>'
        f"</ScalarOperator></TopExpression>{under}</Top></RelOp>"
    )


def test_sql_server_a_top_over_an_ordered_scan_stops_at_the_tops_count() -> None:
    # The real plan of SELECT TOP (11) id FROM <2,000 rows> ORDER BY id DESC.
    [scan] = showplan_steps(top("(11)", SCAN % ("1", "")))
    assert (scan.operation, scan.access, scan.index) == (
        "Clustered Index Scan",
        Access.SCAN,
        "PK_topups",
    )
    assert scan.table_rows == 2000
    assert (scan.stops_at_cap, scan.cap_in_plan) == (True, 11)
    # The count is the plan's own, whatever was asked for.
    assert showplan_steps(top("(12)", SCAN % ("1", "")))[0].cap_in_plan == 12


def test_sql_server_a_compute_scalar_between_reads_nothing_of_its_own() -> None:
    between = (
        '<RelOp PhysicalOp="Compute Scalar" LogicalOp="Compute Scalar"><ComputeScalar>'
        + SCAN % ("1", "")
        + "</ComputeScalar></RelOp>"
    )
    [scan] = showplan_steps(top("(11)", between))
    assert (scan.stops_at_cap, scan.cap_in_plan) == (True, 11)


SORTED = SHOWPLAN % (
    '<RelOp PhysicalOp="Sort" LogicalOp="TopN Sort" EstimateRows="11">'
    '<TopSort Distinct="0" Rows="11">' + SCAN % ("0", "") + "</TopSort></RelOp>"
)
HEAP = (
    '<RelOp PhysicalOp="Table Scan" LogicalOp="Table Scan" TableCardinality="2000">'
    '<TableScan Ordered="0"><Object Table="[topups]"/></TableScan></RelOp>'
)
SECOND_TABLE = (
    '<RelOp PhysicalOp="Nested Loops" LogicalOp="Inner Join"><NestedLoops>'
    + SCAN % ("1", "")
    + '<RelOp PhysicalOp="Index Seek" LogicalOp="Index Seek"><IndexScan><Object Table="[cards]" '
    'Index="[IX_cards]"/></IndexScan></RelOp></NestedLoops></RelOp>'
)


@pytest.mark.parametrize(
    "plan",
    [
        SORTED,  # the real plan of ORDER BY a column with no index: every row is read, then sorted
        top("(11)", SCAN % ("0", "")),  # a scan in no order
        top("(11)", SCAN % ("1", "<Predicate><ScalarOperator/></Predicate>")),  # a filter under it
        top("(11)", HEAP),  # a heap has no order to be read in
        top("(11)", SECOND_TABLE),
        top("@rows", SCAN % ("1", "")),  # not a constant: the plan does not say how many
        SHOWPLAN % (SCAN % ("1", "")),  # no Top at all
    ],
)
def test_sql_server_any_other_plan_is_no_ordered_stop(plan: str) -> None:
    scans = [step for step in showplan_steps(plan) if step.access is Access.SCAN]
    assert scans and not any(step.stops_at_cap for step in scans)
    assert all(step.cap_in_plan is None for step in scans)


# --- Oracle: COUNT STOPKEY over one index read in order -----------------------------------------

# The real PLAN_TABLE rows of ... ORDER BY txn_id DESC FETCH FIRST 11 ROWS ONLY on Oracle 23.
STOPPED = [
    ("SELECT STATEMENT", None, None, None),
    ("COUNT", "STOPKEY", None, "ROWNUM<=11"),
    ("VIEW", None, None, None),
    ("INDEX", "FULL SCAN DESCENDING", "PK_LEDGER", None),
]
# And of ORDER BY account, which has no index: read in full, then sorted.
SORT = [
    ("SELECT STATEMENT", None, None, None),
    ("COUNT", "STOPKEY", None, "ROWNUM<=11"),
    ("VIEW", None, None, None),
    ("SORT", "ORDER BY STOPKEY", None, "ROWNUM<=11"),
    ("TABLE ACCESS", "FULL", "LEDGER_ENTRIES", None),
]


def with_row(
    index: int, row: tuple[str, str | None, str | None, str | None]
) -> list[tuple[str, str | None, str | None, str | None]]:
    return [*STOPPED[:index], row, *STOPPED[index + 1 :]]


def test_oracle_a_stop_key_over_an_index_read_in_order_stops_at_its_rownum() -> None:
    steps = plan_table_steps(STOPPED)
    [scan] = [step for step in steps if step.access is Access.SCAN]
    assert (scan.operation, scan.index) == ("INDEX FULL SCAN DESCENDING", "pk_ledger")
    assert (scan.stops_at_cap, scan.cap_in_plan) == (True, 11)
    forwards = plan_table_steps(with_row(3, ("INDEX", "FULL SCAN", "PK_LEDGER", None)))
    assert forwards[3].stops_at_cap
    # By the rows of the table, through the index: still in order, still stopped.
    by_rowid = [
        *STOPPED[:3],
        ("TABLE ACCESS", "BY INDEX ROWID", "LEDGER_ENTRIES", None),
        STOPPED[3],
    ]
    assert plan_table_steps(by_rowid)[4].stops_at_cap
    assert (
        plan_table_steps(with_row(1, ("COUNT", "STOPKEY", None, "ROWNUM<=12")))[3].cap_in_plan == 12
    )


@pytest.mark.parametrize(
    "rows",
    [
        SORT,
        with_row(3, ("INDEX", "FAST FULL SCAN", "PK_LEDGER", None)),  # every entry, in no order
        with_row(3, ("TABLE ACCESS", "FULL", "LEDGER_ENTRIES", None)),
        with_row(1, ("COUNT", "STOPKEY", None, "ROWNUM<=:B1")),  # the plan does not say how many
        with_row(1, ("COUNT", "STOPKEY", None, None)),
        with_row(1, ("COUNT", None, None, None)),  # a count with no stop
        [*STOPPED, ("INDEX", "RANGE SCAN", "IX_OTHER", None)],  # a second table's index
        # As Oracle 19 writes FETCH FIRST: not seen on a real server here, so not accepted.
        with_row(1, ("WINDOW", "NOSORT STOPKEY", None, "ROW_NUMBER() OVER (ORDER BY 1)<=11")),
    ],
)
def test_oracle_any_other_plan_is_no_ordered_stop(
    rows: list[tuple[str, str | None, str | None, str | None]],
) -> None:
    steps = plan_table_steps(rows)
    assert not any(step.stops_at_cap for step in steps)
    assert all(step.cap_in_plan is None for step in steps)


# --- SQLite, the demo's: one line that is a SCAN ------------------------------------------------


def test_sqlite_one_scan_and_nothing_else_is_read_in_its_own_order() -> None:
    [scan] = demo.explain_steps(
        ["SCAN visitor_profile USING COVERING INDEX sqlite_autoindex_visitor_profile_1"]
    )
    assert (scan.access, scan.stops_at_cap, scan.cap_in_plan) == (Access.SCAN, True, None)
    assert demo.explain_steps(["SCAN visitor_profile"])[0].stops_at_cap


@pytest.mark.parametrize(
    "lines",
    [
        ["SCAN visitor_profile", "USE TEMP B-TREE FOR ORDER BY"],  # every row, then sorted
        ["SCAN visitor_profile", "SEARCH cards USING INDEX ix_cards (visitor_profile_id=?)"],
        ["SEARCH visitor_profile USING INDEX ix (id=?)"],  # not a scan: it passes as an index
    ],
)
def test_sqlite_a_second_line_is_a_sort_or_another_table(lines: list[str]) -> None:
    assert not any(step.stops_at_cap for step in demo.explain_steps(lines))


# --- The verdict ---------------------------------------------------------------------------------

BIG = PlanStep("Clustered Index Scan", Access.SCAN, "visitor_profile", "PK_visitor", 4_000_000)


def stopped(cap: int | None = 11) -> PlanStep:
    return PlanStep(BIG.operation, BIG.access, BIG.table, BIG.index, BIG.table_rows, True, cap)


def test_a_stopped_scan_of_a_capped_listing_passes_whatever_the_tables_size() -> None:
    verdict = _verdict(listing(), [stopped()], {}, {})
    assert verdict == (
        CheckStatus.PASS,
        "Clustered Index Scan of visitor_profile: read in order and stopped after 11 rows",
    )
    # SQLite's plan states no count: the statement's own cap is the one there is.
    assert _verdict(listing(rules=SQLITE), [stopped(None)], {}, {})[0] is CheckStatus.PASS


def test_the_plans_own_count_must_be_at_most_eleven() -> None:
    status, message = _verdict(listing(), [stopped(12)], {}, {})
    assert status is CheckStatus.FAIL and "would read all of visitor_profile" in message


def test_the_same_scan_is_refused_as_before_when_either_half_is_missing() -> None:
    refused = (CheckStatus.FAIL, _verdict(listing(), [BIG], {}, {})[1])
    assert "would read all of visitor_profile" in refused[1]
    # The plan is no ordered stop.
    assert _verdict(listing(), [BIG], {}, {}) == refused
    # The plan is, but the statement filters, or reads 12 rows.
    filtered = listing("SELECT id FROM visitor_profile WHERE status = 'active' ORDER BY id DESC")
    assert _verdict(filtered, [stopped()], {}, {}) == refused
    assert _verdict(listing(max_rows=11), [stopped()], {}, {}) == refused
    # One scan stopped and another not: the other still reads its table.
    other = PlanStep("Table Scan", Access.SCAN, "cards", None, 4_000_000)
    assert _verdict(listing(), [stopped(), other], {}, {})[0] is CheckStatus.FAIL


# --- Through the sample picker --------------------------------------------------------------------


def test_the_picker_lists_a_large_table_when_its_plan_is_an_ordered_stop(setup: Setup) -> None:
    setup.fakes["access_db"] = newest(3)
    setup.plans = Plans(lambda sql: [stopped()])
    response = setup.client().post(VISITORS, json=UAT)
    assert response.status_code == 200, response.text
    found = response.json()
    assert len(found["subjects"]) == 3
    [index] = [g for g in found["evidence"]["guards"] if g.startswith("index use:")]
    assert "read in order and stopped after 11 rows" in index
    # The plan was asked for with the cap the listing is sent with, not the usual 1.
    assert setup.plans.caps == [11]


def test_the_picker_still_lists_nothing_when_the_plans_count_is_twelve(setup: Setup) -> None:
    setup.plans = Plans(lambda sql: [stopped(12)])
    response = setup.client().post(VISITORS, json=UAT)
    assert response.status_code == 422
    assert "would read all of visitor_profile" in response.json()["detail"]
    assert nothing_was_sent(setup)


def test_a_keyed_lookup_is_planned_with_a_cap_of_one_as_before(setup: Setup) -> None:
    from probeowl.checks.service import check_draft
    from tests.test_plan_checks import plan_rows  # the save checks' own way in
    from tests.test_save_checks import PROBE, wallet

    setup.plans = Plans()
    report = check_draft(wallet(setup), PROBE, None, "uat", setup.plans)
    assert plan_rows(report) and set(setup.plans.caps) == {1}
