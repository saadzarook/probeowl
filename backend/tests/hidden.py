# Author: @SaadZarook
"""What a test report must never show: the passwords of the databases the tests run against.

A failing test's report prints the values in its assertion and its fixtures. The test logins'
passwords are real ones on somebody's machine or CI's containers, so every one the tests come to
know is registered here, and conftest takes them out of each report before it is printed (#327).
This is a net under the Secret type, not a stand-in for it.
"""

import os
import re

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

SHOWN = "***"
# Shorter than this, a value is as likely a word of the report as a password.
_SHORTEST = 6
# Variables the native setup and CI export with a password as their whole value.
_HOLDS_A_PASSWORD = re.compile(
    r"^(?:(?:NATIVE_|SEED_|PROBEOWL_NATIVE_)\w*(?:PASSWORD|ADMIN)"
    r"|MSSQL_PW|SQLCMDPASSWORD|MYSQL_PWD|PGPASSWORD)$"
)
_HOLDS_A_URL = re.compile(r"^PROBEOWL_(TEST_\w+|STORE)_URL$")

_values: set[str] = set()


def hide(value: str | None) -> None:
    """Register a password: no report shows it from now on."""
    if value and len(value) >= _SHORTEST:
        _values.add(value)


def hide_url(url: str | None) -> None:
    """Register the password a database URL carries, in its login or as a query parameter."""
    if not url:
        return
    try:
        parsed = make_url(url)
    except (ArgumentError, ValueError):
        return
    hide(parsed.password)
    for key, value in parsed.query.items():
        if key.lower() in ("password", "pwd", "passwd") and isinstance(value, str):
            hide(value)


def hide_the_environments() -> None:
    """Register every password the environment hands the tests, by the names that carry one."""
    for name, value in os.environ.items():
        if _HOLDS_A_URL.match(name):
            hide_url(value)
        elif _HOLDS_A_PASSWORD.match(name):
            hide(value)


def hidden(text: str) -> str:
    """text with every registered password replaced, the longest first."""
    for value in sorted(_values, key=len, reverse=True):
        text = text.replace(value, SHOWN)
    return text


def shows_one(text: str) -> bool:
    """Whether text holds a registered password."""
    return any(value in text for value in _values)
