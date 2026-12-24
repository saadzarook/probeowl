# Author: @SaadZarook
"""The guide's offline build, as the wheel and GitHub Pages carry it: guide_build.py, hooks.py."""

import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

BACKEND = Path(__file__).resolve().parents[1]


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


guide_build = load("guide_build", BACKEND / "guide_build.py")


@pytest.fixture
def hooks(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.setenv("PROBEOWL_GUIDE_BUNDLED", "1")
    return load("guide_hooks", BACKEND.parent / "guide" / "hooks.py")


def test_the_build_runs_the_pinned_mkdocs_bundled_with_the_uv_that_runs_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ran: list[dict[str, Any]] = []
    monkeypatch.setenv("UV", "C:/tools/uv.exe")
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1797873620")
    monkeypatch.setattr(
        guide_build.subprocess,
        "run",
        lambda command, **options: ran.append(options | {"c": command}),
    )
    guide_build.build_guide(tmp_path / "out")
    [call] = ran
    assert call["c"][0] == "C:/tools/uv.exe"
    assert str(guide_build.GUIDE / "requirements.txt") in call["c"]
    assert call["c"][-5:] == ["build", "--strict", "--clean", "--site-dir", str(tmp_path / "out")]
    assert call["env"]["PROBEOWL_GUIDE_BUNDLED"] == "1"
    # What MkDocs dates the sitemap with: without it, each day's build is a different wheel (#155).
    assert call["env"]["SOURCE_DATE_EPOCH"] == "1797873620"
    assert (call["cwd"], call["check"]) == (guide_build.GUIDE, True)


def git_answers(monkeypatch: pytest.MonkeyPatch, answer: Any) -> list[dict[str, Any]]:
    """Stand in for git: answer is its output, or the error running it raises."""
    asked: list[dict[str, Any]] = []

    def run(command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        asked.append(options | {"c": command})
        if isinstance(answer, Exception):
            raise answer
        return subprocess.CompletedProcess(command, 0, stdout=answer)

    monkeypatch.setattr(guide_build.subprocess, "run", run)
    return asked


def test_the_guide_is_dated_with_the_last_commit_that_changed_it_not_the_day_it_is_built(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    asked = git_answers(monkeypatch, "1797873620\n")
    assert guide_build.build_epoch() == "1797873620"
    [call] = asked
    # guide/ only: the merges to develop and to main hold the same guide at different times.
    assert call["c"] == ["git", "log", "-1", "--format=%ct", "--", "."]
    assert call["cwd"] == guide_build.GUIDE


def test_a_date_given_to_the_build_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    asked = git_answers(monkeypatch, "1797873620\n")
    assert guide_build.build_epoch() == "1700000000"
    assert asked == []


@pytest.mark.parametrize(
    "answer",
    [
        FileNotFoundError("git"),
        subprocess.CalledProcessError(128, "git", stderr="fatal: not a git repository"),
        "",  # a repository that does not hold guide/, such as one a source tree is unpacked in
    ],
    ids=["no git", "not a repository", "no commit for the guide"],
)
def test_without_a_commit_the_guide_gets_the_wheels_own_fixed_date(
    monkeypatch: pytest.MonkeyPatch, answer: Any
) -> None:
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    git_answers(monkeypatch, answer)
    assert guide_build.build_epoch() == "1580601600"  # 2020-02-02, as hatchling dates the files


def test_without_uv_the_build_says_how_to_run_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("UV", raising=False)
    monkeypatch.setattr(guide_build.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="needs uv: run this with uv run, or uv build"):
        guide_build.find_uv()


def config(site: Path) -> dict[str, Any]:
    return {
        "site_url": None,
        "theme": {"font": {"text": "IBM Plex Sans"}},
        "repo_url": "https://github.com/saadzarook/probeowl",
        "repo_name": "GitHub",
        "edit_uri": "edit/develop/guide/docs/",
        "extra_css": ["assets/probeowl.css"],
        "site_dir": str(site),
    }


def fontsource(root: Path) -> Path:
    for package, styles in (
        ("ibm-plex-sans", ("400-normal", "400-italic", "700-normal", "700-italic")),
        ("ibm-plex-mono", ("400-normal",)),
    ):
        files = root / package / "files"
        files.mkdir(parents=True)
        for style in styles:
            (files / f"{package}-latin-{style}.woff2").write_bytes(b"wOF2")
    return root


def test_the_bundled_config_loads_nothing_from_another_site(
    hooks: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(hooks, "FONTSOURCE", fontsource(tmp_path / "fontsource"))
    bundled = hooks.on_config(config(tmp_path / "site"))
    assert bundled["site_url"] == "http://127.0.0.1:7878/guide/"
    assert bundled["theme"]["font"] is False  # no Google Fonts
    assert (bundled["repo_url"], bundled["repo_name"], bundled["edit_uri"]) == (None, None, None)
    assert bundled["extra_css"] == ["assets/probeowl.css", "assets/plex.css"]


def test_the_bundled_config_needs_the_web_apps_fonts(
    hooks: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(hooks, "FONTSOURCE", tmp_path / "empty")
    with pytest.raises(SystemExit, match="run npm ci in web/ first"):
        hooks.on_config(config(tmp_path / "site"))


class Licence:
    name = "LICENSE"

    def read_text(self, encoding: str) -> str:
        return "Copyright (c) 2016-2025 Martin Donath"


def test_after_the_build_the_fonts_and_licence_are_in_and_the_unused_files_out(
    hooks: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(hooks, "FONTSOURCE", fontsource(tmp_path / "fontsource"))
    material = type("Material", (), {"version": "9.8.1", "files": [Licence()]})()
    monkeypatch.setattr(hooks, "distribution", lambda name: material)
    site = tmp_path / "site"
    (site / "assets" / "javascripts" / "lunr").mkdir(parents=True)
    (site / "assets" / "javascripts" / "lunr" / "wordcut.js").write_text("x", encoding="utf-8")
    (site / "assets" / "javascripts" / "bundle.js.map").write_text("{}", encoding="utf-8")
    hooks.on_post_build(config(site))
    css = (site / "assets" / "plex.css").read_text(encoding="utf-8")
    assert 'url("fonts/ibm-plex-sans-latin-700-italic.woff2")' in css
    assert '--md-text-font: "IBM Plex Sans"' in css
    assert (site / "assets" / "fonts" / "ibm-plex-mono-latin-400-normal.woff2").is_file()
    assert not (site / "assets" / "javascripts" / "lunr").exists()
    assert not list(site.rglob("*.map"))
    licence = (site / "licenses" / "MKDOCS_MATERIAL_LICENSE.txt").read_text(encoding="utf-8")
    assert licence.startswith("Material for MkDocs 9.8.1") and "Martin Donath" in licence


def test_the_pages_build_is_the_same_offline_build_at_the_pages_address(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("PROBEOWL_GUIDE_BUNDLED", raising=False)
    pages = load("guide_hooks_pages", BACKEND.parent / "guide" / "hooks.py")
    monkeypatch.setattr(pages, "FONTSOURCE", fontsource(tmp_path / "fontsource"))
    built = pages.on_config(config(tmp_path / "site"))
    assert built["site_url"] == "https://saadzarook.github.io/probeowl/guide/"
    # The rest is exactly the bundled build's: no Google Fonts, no GitHub API.
    assert built["theme"]["font"] is False
    assert (built["repo_url"], built["repo_name"], built["edit_uri"]) == (None, None, None)
    assert built["extra_css"] == ["assets/probeowl.css", "assets/plex.css"]
    material = type("Material", (), {"version": "9.8.1", "files": [Licence()]})()
    monkeypatch.setattr(pages, "distribution", lambda name: material)
    pages.on_post_build(config(tmp_path / "site"))
    fonts = tmp_path / "site" / "assets" / "fonts"
    assert (fonts / "ibm-plex-sans-latin-400-normal.woff2").is_file()
