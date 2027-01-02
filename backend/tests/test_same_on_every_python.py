# Author: @SaadZarook
"""What ProbeOwl says does not depend on the Python it runs on (#341).

Python 3.13 renamed four HTTP statuses and began stripping a docstring's indentation. Both
reached users: a problem's title, the API contract and the MCP tools' descriptions differed
between 3.12 and later versions.
"""

import asyncio
from http import HTTPStatus
from pathlib import Path

import pytest

from probeowl.api.app import status_title
from probeowl.drafting.server import create_server
from probeowl.store.engine import StoreUrl, create_store_engine
from probeowl.store.migrate import upgrade


@pytest.mark.parametrize(
    ("status", "title"),
    [
        (413, "Content Too Large"),
        (414, "URI Too Long"),
        (416, "Range Not Satisfiable"),
        (422, "Unprocessable Content"),
    ],
)
def test_a_renamed_status_has_its_rfc_9110_name(status: int, title: str) -> None:
    assert status_title(status) == title


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 429, 500, 502, 503])
def test_any_other_status_keeps_its_name(status: int) -> None:
    assert status_title(status) == HTTPStatus(status).phrase


def test_no_tool_description_carries_its_docstrings_indentation(tmp_path: Path) -> None:
    store = create_store_engine(StoreUrl.of_sqlite_file(tmp_path / "store.db"))
    try:
        upgrade(store)
        tools = asyncio.run(create_server({}, store, "probeowl").list_tools())
    finally:
        store.dispose()
    assert tools
    for tool in tools:
        assert tool.description, tool.name
        lines = tool.description.split("\n")
        assert all(line == line.strip() for line in lines), (tool.name, tool.description)
