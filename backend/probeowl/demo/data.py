# Author: @SaadZarook
"""The demo's data: a fresh copy of the bundled file, its dates moved to now (docs/owl-demo.md).

The one place ProbeOwl writes data it then reads, and the rule is narrow on purpose:

- only owl demo's own setup calls this, before it serves; no connector, run or request does;
- it writes one file, at a fixed path in the demo's own folder, and replaces it at each start;
- the copy is made from the bundled file only after that file's checksum is checked;
- every date moves by one amount, so the planted cases keep their order and the newest record
  is minutes old, as the seed of the test databases dates its rows "from now";
- the bundled file is opened read-only and never changes.

The demo connector then opens that copy read-only, and no other file.
"""

import hashlib
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from probeowl.connectors.demo import demo_data_file
from probeowl.errors import ConfigError

BUNDLED = Path(__file__).resolve().parent / "demo.db"
# Of the committed file: dev/demo/build_data.py prints it, and a test holds the two in step.
BUNDLED_SHA256 = "c76f331c29b779701b23d006f95214eb1c2d3d14a682c7d49db634237855391e"
# The moment the bundled file's times count from: its "now".
ANCHOR = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)

_TIME = "%Y-%m-%d %H:%M:%S"
_IS_TIME = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9] [0-9][0-9]:[0-9][0-9]:[0-9][0-9]"
_IS_DATE = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]"


def fresh_copy(now: datetime | None = None) -> Path:
    """Write the demo's copy into its folder, replacing the last one, with its dates moved to now.

    ConfigError when the bundled file is not the one ProbeOwl was built with, or when the copy
    cannot be replaced because a running owl demo holds it.
    """
    now = datetime.now(UTC) if now is None else now.astimezone(UTC)
    bundled = BUNDLED.read_bytes()
    if hashlib.sha256(bundled).hexdigest() != BUNDLED_SHA256:
        raise ConfigError(
            "the demo's bundled data is not the file ProbeOwl was built with; install ProbeOwl "
            "again"
        )
    target = demo_data_file()
    draft = target.with_name(f"{target.name}.new")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        draft.write_bytes(bundled)
        _move_dates(draft, now)
        os.replace(draft, target)
    except OSError:
        draft.unlink(missing_ok=True)
        raise ConfigError(
            f"{target} could not be replaced: stop the owl demo that is running, then start "
            "it again"
        ) from None
    return target


def _move_dates(copy: Path, now: datetime) -> None:
    """Move every time by now - ANCHOR, and every date by the same number of whole days."""
    seconds = round((now - ANCHOR).total_seconds())
    days = (now.date() - ANCHOR.date()).days
    connection = sqlite3.connect(copy, isolation_level=None)
    try:
        connection.execute("BEGIN")
        tables = [row[0] for row in connection.execute(_TABLES)]
        for table in tables:
            for column in [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')]:
                # Names come from the copy's own schema, never from a person. A value is moved
                # only when the whole of it is a time or a date, as the build writes them.
                connection.execute(
                    f'UPDATE "{table}" SET "{column}" = strftime(?, "{column}", ?) '
                    f'WHERE typeof("{column}") = \'text\' AND "{column}" GLOB ?',
                    (_TIME, f"{seconds:+d} seconds", _IS_TIME),
                )
                connection.execute(
                    f'UPDATE "{table}" SET "{column}" = date("{column}", ?) '
                    f'WHERE typeof("{column}") = \'text\' AND "{column}" GLOB ?',
                    (f"{days:+d} days", _IS_DATE),
                )
        connection.execute("COMMIT")
    finally:
        connection.close()


_TABLES = "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
