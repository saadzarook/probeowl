# Author: @SaadZarook
"""The SQL Server tests' own cleanup of a login they made (#332), with no server.

KILL returns before a session has gone, so DROP LOGIN can find the login still signed in. The
cleanup then failed the test, blamed a grant that was not missing, and left the login behind.
"""

from typing import Any

import mssql_python
import pytest

from tests.test_adapter_mssql import _drop_login

LOGIN = "probeowl_test_noplan_1a2b3c4d"
STILL = f"Could not drop login '{LOGIN}' as the user is currently logged in."


class Cursor:
    """A server whose session for LOGIN is gone after a number of drops were refused."""

    def __init__(self, refused: int, may_end_sessions: bool = True, kill_fails: str = "") -> None:
        self.refused = refused
        self.may_end_sessions = may_end_sessions
        self.kill_fails = kill_fails
        self.sent: list[str] = []
        self.dropped = False

    def execute(self, sql: str, parameters: list[Any] | None = None) -> None:
        self.sent.append(sql)
        if "KILL" in sql and self.kill_fails:
            raise mssql_python.ProgrammingError(self.kill_fails, self.kill_fails)
        if sql.startswith("DROP LOGIN"):
            if self.refused > 0:
                self.refused -= 1
                raise mssql_python.ProgrammingError(STILL, STILL)
            self.dropped = True

    def fetchone(self) -> tuple[int]:
        return (1 if self.may_end_sessions else 0,)

    @property
    def drops(self) -> int:
        return sum(sql.startswith("DROP LOGIN") for sql in self.sent)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def drop(cursor: Cursor, clock: Clock) -> None:
    _drop_login(cursor, LOGIN, wait_s=2.0, sleep=clock.sleep, clock=clock)


def test_a_login_whose_session_has_gone_is_dropped_at_once() -> None:
    cursor, clock = Cursor(refused=0), Clock()
    drop(cursor, clock)
    assert cursor.dropped and cursor.drops == 1 and clock.now == 0.0


def test_a_session_that_takes_a_moment_to_end_is_waited_for() -> None:
    cursor, clock = Cursor(refused=3), Clock()
    drop(cursor, clock)
    assert cursor.dropped and cursor.drops == 4
    assert 0 < clock.now < 2.0


def test_a_session_that_never_ends_says_so_and_not_that_a_grant_is_missing() -> None:
    cursor, clock = Cursor(refused=10**6), Clock()
    with pytest.raises(pytest.fail.Exception) as failed:
        drop(cursor, clock)
    said = str(failed.value)
    assert "still signed in 2 s after its session was ended" in said
    assert "create_test_users.sh mssql" in said
    assert "ALTER ANY CONNECTION" not in said
    assert clock.now >= 2.0


def test_a_missing_grant_is_named_when_that_is_the_cause() -> None:
    kill = "User does not have permission to use the KILL statement."
    cursor, clock = Cursor(refused=10**6, may_end_sessions=False, kill_fails=kill), Clock()
    with pytest.raises(pytest.fail.Exception) as failed:
        drop(cursor, clock)
    assert "needs ALTER ANY CONNECTION to end its session" in str(failed.value)


def test_a_session_that_went_before_it_was_ended_is_no_error() -> None:
    cursor, clock = (
        Cursor(refused=1, kill_fails="Process ID 61 is not an active process ID."),
        Clock(),
    )
    drop(cursor, clock)
    assert cursor.dropped


def test_any_other_refusal_of_the_drop_is_raised_as_it_is() -> None:
    class Refuses(Cursor):
        def execute(self, sql: str, parameters: list[Any] | None = None) -> None:
            if sql.startswith("DROP LOGIN"):
                raise mssql_python.ProgrammingError("no such login", "no such login")

    with pytest.raises(mssql_python.ProgrammingError, match="no such login"):
        drop(Refuses(refused=0), Clock())
