# Author: @SaadZarook
"""The sample picker's statement on a real server, for each adapter's database tests (#221)."""

from probeowl.connectors.listing import RootTable, recent_keys
from probeowl.connectors.plan import PlanStep
from probeowl.connectors.sql import SqlAdapter
from probeowl.healthy import field_values

CAP = 10


def list_newest(adapter: SqlAdapter, table: str, key: str) -> tuple[list[str], list[PlanStep]]:
    """The newest keys of a real table by the picker's own statement, and that statement's plan.

    Holds what every dialect must: at most the cap comes back, newest first, the key and no other
    column, one extra row is read and nothing past it is counted.
    """
    root = RootTable(table=table, name=table.lower(), key_column=key, key_name=key.lower())
    sql = recent_keys(root, "subject_id", key, windowed=False)
    result = adapter.listing(sql, {}, CAP)
    keys = [str(value) for value in field_values(result.rows, "subject_id")]
    assert 0 < len(keys) <= CAP
    assert keys == sorted(keys, reverse=True)
    assert all([name.lower() for name in row] == ["subject_id"] for row in result.rows)
    assert result.rows_total is None
    assert f"row cap {CAP} (one extra row is read to tell if there are more)" in result.guards
    assert not any("counted" in guard for guard in result.guards)
    return keys, adapter.explain(sql, {})
