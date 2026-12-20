# Author: @SaadZarook
"""Create the store engine with the store's own safety rules attached."""

import re
from typing import Any

from sqlalchemy import Delete, Engine, Update, create_engine, event
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.sql.elements import TextClause

from probeowl.errors import ConfigError, GuardViolation
from probeowl.store.tables import APPEND_ONLY_TABLES

_TEXT_CHANGE = re.compile(
    r"\b(update|delete\s+from|truncate\s+table|drop\s+table)\s+[\"`\[]?(\w+)", re.IGNORECASE
)


def create_store_engine(url: str) -> Engine:
    """Create an engine for ProbeOwl's store at url."""
    try:
        engine = create_engine(url)
    except ModuleNotFoundError as err:
        raise ConfigError(_missing_driver(url, err)) from err
    if engine.dialect.name == "sqlite":
        event.listen(engine, "connect", _sqlite_foreign_keys)
    event.listen(engine, "before_execute", _refuse_append_only_changes)
    return engine


# The store databases whose driver is an extra of the package, not part of it.
_EXTRAS = {"postgresql": "postgresql"}


def _missing_driver(url: str, err: ModuleNotFoundError) -> str:
    # Never the URL itself: it can hold the store's password.
    database = make_url(url).get_backend_name()
    extra = _EXTRAS.get(database)
    if extra is None:
        return f"the store's {database} driver is not installed ({err.name})"
    return (
        f"a {database} store needs a driver that is not installed ({err.name}); "
        f'install it with: uv tool install "probeowl[{extra}]"'
    )


def _sqlite_foreign_keys(dbapi_connection: Any, connection_record: Any) -> None:
    # SQLite ignores foreign keys unless each connection turns them on.
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.close()


def _refuse_append_only_changes(
    conn: Connection, clauseelement: Any, multiparams: Any, params: Any, execution_options: Any
) -> None:
    # The audit is append-only. Database rights enforce this in team mode; this catches
    # ProbeOwl's own code first.
    tables: set[str] = set()
    if isinstance(clauseelement, Update | Delete):
        tables.add(clauseelement.table.name)  # type: ignore[union-attr]
    elif isinstance(clauseelement, TextClause):
        tables.update(m.group(2).lower() for m in _TEXT_CHANGE.finditer(clauseelement.text))
    refused = tables & APPEND_ONLY_TABLES
    if refused:
        raise GuardViolation(f"{', '.join(sorted(refused))} is append-only; rows cannot change")
