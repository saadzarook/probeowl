# Author: @SaadZarook
"""The one statement ProbeOwl writes by itself: an entity's newest root keys, for the sample picker.

It is a listing, not a lookup, so it has no key to be read by. What keeps it small is decided
here and proved elsewhere: it selects one column, orders by an indexed one, and is windowed on a
table that grows. The statement guard caps and checks it like any lookup, and the plan check
reads its plan before it runs (docs/v0.4.md, Safety).

The table and the columns are taken from the root location's own lookup, which a person wrote
and the save checks passed: nothing here comes from a request.
"""

from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from probeowl.errors import RequestError
from probeowl.guards.dialects import DialectRules

# What the window's parameter is named in the statement and in its evidence.
SINCE = "since"


@dataclass(frozen=True)
class RootTable:
    """Where an entity's root key is stored, as the root location's lookup reads it."""

    table: str  # as the lookup writes it, schema included, for the statement
    name: str  # the bare table name, lower case, for the catalog
    key_column: str  # as written, for the statement
    key_name: str  # the bare column name, lower case, for the catalog


def root_table(lookup: str, root_key: str, rules: DialectRules) -> RootTable:
    """The one table and column the root key comes from; RequestError when there is not one.

    A lookup that joins, reads a subquery or computes its key has no single place to list from.
    """
    dialect = rules.sqlglot_dialect
    cannot = "the root location's lookup"
    try:
        tree = sqlglot.parse_one(lookup, read=dialect)
    except ParseError:
        raise _not_listable(f"{cannot} could not be read as {rules.name} SQL") from None
    tables = list(tree.find_all(exp.Table))
    # One table named in FROM: no join, subquery, CTE or union to carry the key through.
    nested = any(tree.find_all(exp.Subquery, exp.CTE, exp.Join, exp.SetOperation))
    plain = isinstance(tree, exp.Select) and not nested
    if not plain or len(tables) != 1 or not isinstance(tables[0].this, exp.Identifier):
        raise _not_listable(f"{cannot} does not read one table plainly")
    for projection in tree.expressions:
        source = projection.unalias()
        if projection.alias_or_name.lower() != root_key.lower():
            continue
        if not isinstance(source, exp.Column) or not isinstance(source.this, exp.Identifier):
            break
        table = tables[0].copy()
        table.set("alias", None)
        return RootTable(
            table=table.sql(dialect=dialect),
            name=table.name.lower(),
            key_column=source.this.sql(dialect=dialect),
            key_name=source.name.lower(),
        )
    raise _not_listable(f"{cannot} does not select {root_key} as a plain column")


def column_text(name: str, rules: DialectRules) -> str:
    """A catalog column's name as this dialect writes it, quoted when it needs to be."""
    return exp.to_identifier(name).sql(dialect=rules.sqlglot_dialect)


def recent_keys(root: RootTable, root_key: str, order_by: str, windowed: bool) -> str:
    """The listing: the root key only, newest first, from :since on when windowed.

    It carries no row cap of its own: the guard adds the connector's, as on every lookup. The
    same words in every dialect, so what one database was shown to do is what the others get.
    order_by: the column's text as the dialect writes it (column_text, or the key's own).
    """
    where = f" WHERE {order_by} >= :{SINCE}" if windowed else ""
    return (
        f"SELECT {root.key_column} AS {root_key} FROM {root.table}{where} ORDER BY {order_by} DESC"
    )


def _not_listable(why: str) -> RequestError:
    message = f"recent ones cannot be listed: {why}; type or paste an ID instead"
    return RequestError(message, {"entity": message})
