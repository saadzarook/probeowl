# Author: @SaadZarook
"""The release check for what PyPI shows (#340): dev/release/pypi_page.py.

It passes on the metadata this project builds, and names each thing a bare page lacks.
"""

import importlib.util
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "pypi_page", REPO / "dev" / "release" / "pypi_page.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


page = _load()
PROJECT = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def metadata(description: str | None = None, **changed: str | None) -> str:
    """METADATA as the build writes it from pyproject.toml, with some of it changed."""
    fields: list[tuple[str, str]] = [
        ("Metadata-Version", "2.4"),
        ("Name", "probeowl"),
        ("Version", PROJECT["version"]),
        *[("Project-URL", f"{label}, {url}") for label, url in PROJECT["urls"].items()],
        ("Author", PROJECT["authors"][0]["name"]),
        ("Requires-Python", PROJECT["requires-python"]),
        ("License-Expression", PROJECT["license"]),
        ("Keywords", ",".join(PROJECT["keywords"])),
        *[("Classifier", classifier) for classifier in PROJECT["classifiers"]],
        ("Description-Content-Type", PROJECT["readme"]["content-type"]),
    ]
    for name, value in changed.items():
        field = name.replace("_", "-")
        fields = [(key, text) for key, text in fields if key != field]
        if value is not None:
            fields.append((field, value))
    if description is None:
        description = (BACKEND / PROJECT["readme"]["file"]).read_text(encoding="utf-8")
    return "\n".join(f"{key}: {text}" for key, text in fields) + "\n\n" + description


def test_the_page_this_project_builds_is_as_meant() -> None:
    assert page.problems(metadata()) == []


def test_the_description_is_written_for_someone_installing_it() -> None:
    description = (BACKEND / PROJECT["readme"]["file"]).read_text(encoding="utf-8")
    assert "uv tool install probeowl" in description
    assert "owl demo" in description
    # Nothing that only works from a checkout.
    for contributors in ("git clone", "uv sync", "npm ", "CONTRIBUTING"):
        assert contributors not in description


LONG = "ProbeOwl validates production data across databases and APIs, safely. " * 20


@pytest.mark.parametrize(
    ("changed", "description", "problem"),
    [
        ({"Description_Content_Type": None}, None, "not declared as Markdown"),
        ({"Description_Content_Type": "text/x-rst"}, None, "not declared as Markdown"),
        ({}, "", "no description"),
        ({}, "# ProbeOwl\n\nShort.", "no description"),
        ({"Keywords": None}, None, "no keywords"),
        ({"Requires_Python": None}, None, "Requires-Python names no lowest Python version"),
        (
            {"Requires_Python": ">=3.11"},
            None,
            "the lowest Python classifier is 3.12, but Requires-Python starts at 3.11",
        ),
        (
            {"Requires_Python": ">=3.13"},
            None,
            "the lowest Python classifier is 3.12, but Requires-Python starts at 3.13",
        ),
        ({"License_Expression": None}, None, "the licence is not"),
        ({"Author_email": "Someone <someone@example.org>"}, None, "Author-email is set"),
        ({"Author": "Someone <someone@example.org>"}, None, "an email address"),
        ({}, LONG + "Write to someone@example.org.", "an email address"),
        ({}, LONG + "[Design](docs/design.md)", "not an absolute https address: docs/design.md"),
        ({}, LONG + "![A screen](images/a.png)", "not an absolute https address: images/a.png"),
        ({}, LONG + '<img src="http://example.org/a.png">', "not an absolute https address"),
        (
            {},
            LONG + "![A screen](https://example.org/a.png)",
            "an image that is not from the site",
        ),
        (
            {},
            LONG + "[Changes](https://github.com/saadzarook/probeowl/blob/main/CHANGELOG.md)",
            "a GitHub link at main, not at this release's tag",
        ),
        (
            {},
            LONG + "[Changes](https://github.com/saadzarook/probeowl/blob/v0.0.1/CHANGELOG.md)",
            "a GitHub link at v0.0.1, not at this release's tag",
        ),
    ],
)
def test_each_thing_a_page_lacks_is_named(
    changed: dict[str, str | None], description: str | None, problem: str
) -> None:
    found = page.problems(metadata(description, **changed))
    assert any(problem in line for line in found), found


@pytest.mark.parametrize("label", page.URL_LABELS)
def test_each_link_is_needed(label: str) -> None:
    text = metadata()
    kept = [line for line in text.splitlines() if not line.startswith(f"Project-URL: {label},")]
    assert page.problems("\n".join(kept)) == [f"no https Project-URL for {label}"]


@pytest.mark.parametrize("classifier", page.CLASSIFIERS)
def test_each_classifier_is_needed(classifier: str) -> None:
    text = metadata()
    kept = [line for line in text.splitlines() if line != f"Classifier: {classifier}"]
    # Without 3.12 the lowest one listed is also no longer where Requires-Python starts.
    assert f"no classifier: {classifier}" in page.problems("\n".join(kept))


def test_a_newer_python_may_be_listed_above_the_lowest() -> None:
    text = metadata().replace(
        "Classifier: Programming Language :: Python :: 3.12",
        "Classifier: Programming Language :: Python :: 3.12\n"
        "Classifier: Programming Language :: Python :: 3.16",
    )
    assert page.problems(text) == []


def test_the_project_installs_on_3_12_and_later_with_no_upper_limit() -> None:
    assert PROJECT["requires-python"] == ">=3.12"


def test_the_metadata_names_no_email_address() -> None:
    assert "email" not in str(PROJECT["authors"]).lower()
    assert "maintainers" not in PROJECT
