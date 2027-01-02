# Author: @SaadZarook
"""Create the store engine with the store's own safety rules attached."""

import re
from pathlib import Path
from typing import Any, NoReturn
from urllib.parse import quote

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


# Something between :// and @: a login, and perhaps its password.
_LOGIN = re.compile(r"://[^@]+@")
# Query parameters some drivers take a password in; sslpassword is a TLS key's passphrase.
_PASSWORD_PARAMETERS = {"password", "pwd", "passwd", "sslpassword"}
HIDDEN = "***"


class StoreUrl:
    """The store's URL, which nothing can print with its password (#327).

    It is read into this type where it enters: from PROBEOWL_STORE_URL or --url. Its str, repr
    and any format of it show *** for a password, in the login or as a query parameter, so a
    traceback that shows a local, a log line and an error message never show it. Only
    create_store_engine is handed the URL itself.
    """

    __slots__ = ("__url",)
    __hash__ = None  # type: ignore[assignment]

    def __init__(self, text: str, *, if_it_held_a_login: str = "") -> None:
        """Read text. if_it_held_a_login is added to the refusal of a text that cannot be read
        and has something between :// and @: what to do about a password given that way."""
        url: URL | None
        try:
            url = make_url(text)
        except (ArgumentError, ValueError):  # ValueError: a port that is not a number
            url = None
        held_a_login = url is None and _LOGIN.search(text) is not None
        # Raised from here, not in the handler, and with the text gone from this frame: never
        # SQLAlchemy's own words or its error as the cause, which can quote the URL.
        del text
        if url is None:
            note = f" {if_it_held_a_login}" if held_a_login and if_it_held_a_login else ""
            raise ConfigError(UNREADABLE_STORE_URL + note)
        self.__url = url

    @classmethod
    def of_sqlite_file(cls, path: Path) -> "StoreUrl":
        """The URL of a SQLite store in a file."""
        return cls(f"sqlite:///{path}")

    @property
    def backend(self) -> str:
        """The database it names: sqlite, postgresql, mssql, mysql, mariadb or oracle."""
        return self.__url.get_backend_name()

    @property
    def sqlite_file(self) -> Path | None:
        """The file of a SQLite store; None for a server store or one in memory."""
        if self.backend != "sqlite" or not self.__url.database:
            return None
        return Path(self.__url.database)

    @property
    def has_password(self) -> bool:
        """Whether it carries a password, as user:password@ or as a query parameter."""
        if self.__url.password:
            return True
        return any(key.lower() in _PASSWORD_PARAMETERS for key in self.__url.query)

    def _engine_url(self) -> URL:
        """The URL itself, for create_store_engine alone."""
        return self.__url

    def __str__(self) -> str:
        url: URL | None = getattr(self, "_StoreUrl__url", None)
        if url is None:
            return "a store URL that could not be read"  # as a traceback shows a refused one
        shown = url.update_query_dict(
            {key: HIDDEN for key in url.query if key.lower() in _PASSWORD_PARAMETERS}
        )
        # The query's *** comes back percent-encoded.
        return shown.render_as_string(hide_password=True).replace(quote(HIDDEN), HIDDEN)

    def __repr__(self) -> str:
        return str(self)

    def __format__(self, spec: str) -> str:
        return str(self)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, StoreUrl):
            return NotImplemented
        return self.__url == other.__url

    def __reduce__(self) -> NoReturn:
        raise TypeError("a store URL is never pickled or copied to another process")


def create_store_engine(url: StoreUrl) -> Engine:
    """Create an engine for ProbeOwl's store at url."""
    try:
        engine = create_engine(url._engine_url())
    except ModuleNotFoundError as err:
        raise ConfigError(_missing_driver(url.backend, err)) from err
    except ArgumentError:  # a database or a driver SQLAlchemy does not know
        raise ConfigError(UNREADABLE_STORE_URL) from None
    if engine.dialect.name == "sqlite":
        event.listen(engine, "connect", _sqlite_foreign_keys)
    event.listen(engine, "before_execute", _refuse_append_only_changes)
    return engine


# The store databases whose driver is an extra of the package, not part of it.
_EXTRAS = {"postgresql": "postgresql"}


def _missing_driver(database: str, err: ModuleNotFoundError) -> str:
    extra = _EXTRAS.get(database)
    if extra is None:
        return f"the store's {database} driver is not installed ({err.name})"
    return (
        f"a {database} store needs a driver that is not installed ({err.name}); "
        f'install it with: uv tool install "probeowl[{extra}]"'
    )


_WHERE = "$PROBEOWL_STORE_URL or --url"
# SQLite's word for a store file in a folder that is not there, or that cannot be written.
_NO_FILE = re.compile(r"unable to open database file", re.IGNORECASE)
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
    the password. Only these are recognised, so a fault in ProbeOwl's own SQL still shows.
    """
    text = str(err.orig)
    if _NO_FILE.search(text):
        return (
            "the store's file could not be opened; check its folder exists and can be written "
            f"to, in {_WHERE}, or create it with: owl store init"
        )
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
