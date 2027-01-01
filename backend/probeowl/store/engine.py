# Author: @SaadZarook
"""Create the store engine with the store's own safety rules attached."""

import re
from typing import Any

from sqlalchemy import Delete, Engine, Update, create_engine, event
from sqlalchemy.engine import URL, Connection, make_url
from sqlalchemy.exc import ArgumentError, DBAPIError
from sqlalchemy.sql.elements import TextClause

from probeowl.errors import ConfigError, GuardViolation
from probeowl.store.tables import APPEND_ONLY_TABLES

_TEXT_CHANGE = re.compile(
    r"\b(update|delete\s+from|truncate\s+table|drop\s+table)\s+[\"`\[]?(\w+)", re.IGNORECASE
)


UNREADABLE_STORE_URL = (
    "the store URL cannot be read; check $PROBEOWL_STORE_URL or --url. It has the form "
    "<database>+<driver>://<login>@<host>:<port>/<name>, such as "
    "postgresql+psycopg://probeowl@store.example:5432/probeowl"
)


def store_url(url: str) -> URL:
    """The store's URL, parsed; ConfigError with one fixed line when it cannot be read.

    Never SQLAlchemy's own words for it, nor as the cause of this error: they can quote the
    URL, and the URL can hold the store's password (#327).
    """
    try:
        return make_url(url)
    except (ArgumentError, ValueError):  # ValueError: a port that is not a number
        raise ConfigError(UNREADABLE_STORE_URL) from None


def create_store_engine(url: str) -> Engine:
    """Create an engine for ProbeOwl's store at url."""
    parsed = store_url(url)
    try:
        engine = create_engine(parsed)
    except ModuleNotFoundError as err:
        raise ConfigError(_missing_driver(url, err)) from err
    except ArgumentError:  # a database or a driver SQLAlchemy does not know
        raise ConfigError(UNREADABLE_STORE_URL) from None
    if engine.dialect.name == "sqlite":
        event.listen(engine, "connect", _sqlite_foreign_keys)
    event.listen(engine, "before_execute", _refuse_append_only_changes)
    return engine


# The store databases whose driver is an extra of the package, not part of it.
_EXTRAS = {"postgresql": "postgresql"}


def _missing_driver(url: str, err: ModuleNotFoundError) -> str:
    # Never the URL itself: it can hold the store's password.
    database = store_url(url).get_backend_name()
    extra = _EXTRAS.get(database)
    if extra is None:
        return f"the store's {database} driver is not installed ({err.name})"
    return (
        f"a {database} store needs a driver that is not installed ({err.name}); "
        f'install it with: uv tool install "probeowl[{extra}]"'
    )


_WHERE = "$PROBEOWL_STORE_URL or --url"
_LOGIN_REFUSED = re.compile(
    r"authentication failed|access denied|login failed|logon denied|ORA-01017", re.IGNORECASE
)
_NOT_REACHED = re.compile(
    r"refused|can't connect|cannot connect|could not connect|connection to server|timed out|"
    r"timeout expired|login timeout|no listener|could not translate host|getaddrinfo|"
    # SQL Server's driver on Linux names no reason, only a socket error code.
    r"unable to establish connection|"
    r"name or service not known|DPY-6005|ORA-12541|ORA-12170",
    re.IGNORECASE,
)


def store_failure(err: DBAPIError) -> str | None:
    """The one line for a store that is down or refuses the login; None for any other error.

    A fixed line, never the driver's text or the URL: they can name the host, the login and
    the password. Only these two are recognised, so a fault in ProbeOwl's own SQL still shows.
    """
    text = str(err.orig)
    if _LOGIN_REFUSED.search(text):
        return f"the store refused the login; check the login and password in {_WHERE}"
    if _NOT_REACHED.search(text):
        return (
            "the store could not be reached: the connection was refused or timed out; "
            f"check its database is up, and the host and port in {_WHERE}"
        )
    return None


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
