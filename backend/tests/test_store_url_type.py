# Author: @SaadZarook
"""The store's URL is a type that nothing can print with its password (#327).

It is read into StoreUrl where it enters, from PROBEOWL_STORE_URL or --url. A password in it, in
the login or as a query parameter, shows as *** however the URL is formatted, and a URL that
cannot be read is refused in one fixed line that repeats none of it.
"""

import ast
import pickle
import sys
import traceback
from collections.abc import Iterator
from pathlib import Path
from types import FrameType
from typing import Any

import pytest
from typer.testing import CliRunner

from probeowl.cli import main as cli
from probeowl.cli.defaults import (
    CONFIGURED_PASSWORD_NOTE,
    INLINE_PASSWORD_REFUSED,
    TYPED_PASSWORD_NOTE,
    default_store_url,
)
from probeowl.drafting import server as mcp_server
from probeowl.errors import ConfigError
from probeowl.store.engine import UNREADABLE_STORE_URL, StoreUrl

# Shaped as a real one is, so a stray copy of it anywhere is unmistakable.
VALUE = "Pt2a6c8e0b4d9f1357ce2a8b6d0f4c9e1ax1"
PIECES = (VALUE, VALUE[:12], VALUE[-12:])
IN_LOGIN = f"postgresql+psycopg://probeowl:{VALUE}@db7.internal.test:5432/probeowl"
IN_QUERY = f"mariadb+pymysql://probeowl@db7.internal.test/probeowl?password={VALUE}&charset=utf8mb4"
# A port that is no number: it cannot be read, so it cannot be checked for a password.
# The passphrase of a TLS client key, which psycopg takes as a query parameter.
IN_TLS_KEY = f"postgresql+psycopg://probeowl@db7.internal.test/probeowl?sslkey=client.key&sslpassword={VALUE}"
UNREADABLE = f"postgresql+psycopg://probeowl:{VALUE}@db7.internal.test:port/probeowl"
# In parts, so that no frame holds the whole text but the one that puts it together.
UNREADABLE_PARTS = ("postgresql+psycopg://probeowl:", VALUE, "@db7.internal.test:port/probeowl")
BACKEND = Path(__file__).resolve().parents[1]


def clean(text: str) -> str:
    for piece in PIECES:
        assert piece not in text
    return text


@pytest.mark.parametrize(
    "text", [IN_LOGIN, IN_QUERY, IN_TLS_KEY], ids=["login", "query", "sslpassword"]
)
def test_no_form_of_a_store_url_shows_its_password(text: str) -> None:
    url = StoreUrl(text)
    assert url.has_password
    shown = [
        str(url),
        repr(url),
        f"{url}",
        f"{url!r:>80}",
        "%s" % url,  # noqa: UP031 - this form too
        f"{[url]}",
        f"{ {'u': url} }",
    ]
    for form in shown:
        clean(form)
        assert "***" in form
        assert "db7.internal.test" in form  # it still says which store
    with pytest.raises(TypeError, match="never pickled"):
        pickle.dumps(url)
    with pytest.raises(TypeError):
        hash(url)
    assert url == StoreUrl(text)
    assert url != text  # never equal to text: nothing compares one with a typed string


def test_a_traceback_with_locals_shows_no_password_of_a_store_url() -> None:
    def fails() -> None:
        url = StoreUrl(IN_LOGIN)
        raise RuntimeError(f"the store at {url} did not answer")

    with pytest.raises(RuntimeError) as raised:
        fails()
    formatted = "".join(
        traceback.TracebackException.from_exception(raised.value, capture_locals=True).format()
    )
    assert "url = postgresql+psycopg://probeowl:***@db7.internal.test:5432/probeowl" in clean(
        formatted
    )


def test_a_url_that_cannot_be_read_is_refused_without_any_of_it() -> None:
    with pytest.raises(ConfigError) as raised:
        StoreUrl(UNREADABLE)
    assert str(raised.value) == UNREADABLE_STORE_URL
    assert raised.value.__cause__ is None and raised.value.__context__ is None
    # Its text is gone from the frame that read it, so a traceback with locals has none of it.
    step = raised.value.__traceback__
    while step is not None:
        if step.tb_frame.f_code.co_qualname == "StoreUrl.__init__":
            assert "text" not in step.tb_frame.f_locals
            clean(repr(step.tb_frame.f_locals))
        step = step.tb_next


def every_frame_of(error: BaseException) -> Iterator[FrameType]:
    """Each frame reachable from an error: its own traceback's, and its causes' and contexts'."""
    seen: set[int] = set()
    waiting: list[BaseException] = [error]
    while waiting:
        current = waiting.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        step = current.__traceback__
        while step is not None:
            yield step.tb_frame
            step = step.tb_next
        waiting += [e for e in (current.__cause__, current.__context__) if e is not None]


@pytest.mark.parametrize(
    "command",
    [["serve", "--port", "7899"], ["store", "init"], ["store", "upgrade"], ["init"], ["mcp"]],
)
def test_an_unreadable_url_typed_as_an_option_is_in_no_frame_of_what_owl_raises(
    command: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # The real path: owl's entry point, Typer's parsing of --url, typed_store_url, StoreUrl.
    # While it is parsed, click's own frames hold the text as typed. What owl raises in the end
    # carries none of them: not in its traceback, and not as a cause or a context.
    monkeypatch.setattr(sys, "argv", ["owl", *command, "--url", "".join(UNREADABLE_PARTS)])
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    assert stopped.value.code == 1
    assert stopped.value.__cause__ is None and stopped.value.__context__ is None
    frames = list(every_frame_of(stopped.value))
    assert any(frame.f_code.co_name == "main" for frame in frames)
    for frame in frames:
        if frame.f_code is sys._getframe().f_code:
            continue  # this test's own frame, which typed it
        clean(repr(frame.f_locals))
        assert "db7.internal.test" not in repr(frame.f_locals)
    said = capsys.readouterr().err
    assert UNREADABLE_STORE_URL in said
    clean(said)
    assert "Traceback" not in said


def test_the_variable_is_read_straight_into_the_type(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROBEOWL_STORE_URL", IN_LOGIN)
    url = default_store_url()
    assert isinstance(url, StoreUrl)
    clean(repr(url))
    # One that cannot be read says so, with no note about a command line it was never on.
    monkeypatch.setenv("PROBEOWL_STORE_URL", UNREADABLE)
    with pytest.raises(ConfigError) as raised:
        default_store_url()
    assert str(raised.value) == UNREADABLE_STORE_URL


@pytest.mark.parametrize("command", [["serve"], ["store", "init"], ["store", "upgrade"], ["init"]])
def test_an_unreadable_url_with_a_login_says_to_change_the_password(command: list[str]) -> None:
    result = CliRunner().invoke(cli.app, [*command, "--url", UNREADABLE])
    assert result.exit_code != 0
    out = result.output + str(result.exception or "")
    assert f"{UNREADABLE_STORE_URL} {TYPED_PASSWORD_NOTE}" in out
    assert "shell history" in out
    clean(out)
    assert "db7.internal.test" not in out and "probeowl:" not in out


@pytest.mark.parametrize(
    "text", ["not a url", "postgresql+psycopg://db7.internal.test:port/probeowl"]
)
def test_an_unreadable_url_with_no_login_has_no_note_about_a_password(text: str) -> None:
    result = CliRunner().invoke(cli.app, ["store", "init", "--url", text])
    assert result.exit_code != 0
    out = result.output + str(result.exception or "")
    assert UNREADABLE_STORE_URL in out
    assert "shell history" not in out


@pytest.mark.parametrize(
    ("url", "said"),
    [
        (IN_LOGIN, INLINE_PASSWORD_REFUSED),
        (IN_QUERY, INLINE_PASSWORD_REFUSED),
        (UNREADABLE, f"{UNREADABLE_STORE_URL} {CONFIGURED_PASSWORD_NOTE}"),
        ("not a url", UNREADABLE_STORE_URL),
    ],
    ids=["a password in the login", "a password in the query", "unreadable, with a login",
         "unreadable"],
)  # fmt: skip
def test_owl_mcp_never_starts_with_a_password_or_an_unreadable_url(
    url: str, said: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def never(self: Any) -> None:
        raise AssertionError("owl mcp started")

    monkeypatch.setattr(mcp_server.MCPServer, "run_stdio_async", never)
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    result = CliRunner().invoke(cli.app, ["mcp", "--config", str(tmp_path), "--url", url])
    assert result.exit_code != 0
    out = result.output + str(result.exception or "")
    assert said in out
    assert "shell history" not in out  # its URL is in an assistant's config, not a shell's
    clean(out)
    assert "db7.internal.test" not in out
    assert not (tmp_path / ".probeowl").exists()  # nothing was created on the way


@pytest.mark.parametrize(
    "command", [["serve", "--port", "7899"], ["store", "mask-pii", "."], ["mcp"]]
)
def test_a_sqlite_store_in_a_folder_that_is_not_there_is_one_line(
    command: list[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PROBEOWL_STORE_URL", f"sqlite:///{tmp_path / 'no' / 'such' / 'store.db'}")
    monkeypatch.delenv("PROBEOWL_CONFIG", raising=False)
    monkeypatch.setattr(sys, "argv", ["owl", *command])
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    assert stopped.value.code == 1
    printed = capsys.readouterr()
    assert "Traceback" not in printed.out + printed.err
    errors = [text for text in printed.err.strip().splitlines() if text.startswith("error: ")]
    assert errors == [
        "error: the store's file could not be opened; check its folder exists and can be "
        "written to, in $PROBEOWL_STORE_URL or --url, or create it with: owl store init"
    ]
    assert not (tmp_path / "no").exists()  # reading a store never creates its folder


def plain_text_store_urls(folder: Path) -> list[str]:
    """Each parameter named for a store URL that is annotated as text."""
    found: list[str] = []
    for path in sorted(folder.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            for arg in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]:
                named = arg.arg in {"store_url", "store", "url"} and "store" in (
                    arg.arg + node.name + path.stem
                )
                if named and arg.annotation is not None and "str" in ast.unparse(arg.annotation):
                    found.append(f"{path.relative_to(folder)}:{node.lineno} {node.name}({arg.arg})")
    return found


def test_nothing_in_probeowl_takes_a_store_url_as_text(tmp_path: Path) -> None:
    assert plain_text_store_urls(BACKEND / "probeowl" / "cli") == []
    assert plain_text_store_urls(BACKEND / "probeowl" / "store") == []
    # The check itself finds one.
    (tmp_path / "store_tools.py").write_text("def open_store(url: str) -> None: ...\n")
    assert plain_text_store_urls(tmp_path) == ["store_tools.py:1 open_store(url)"]


def takers_of_the_url_itself(folder: Path) -> list[str]:
    """Each function that calls _engine_url(), which hands over the URL with its password."""
    found: list[str] = []
    for path in sorted(folder.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for function in ast.walk(tree):
            if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            for node in ast.walk(function):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "_engine_url"
                ):
                    found.append(f"{path.relative_to(folder).as_posix()} {function.name}")
        # Anywhere else it is named, such as handed on uncalled or read with getattr.
        source = path.read_text(encoding="utf-8")
        calls = sum(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "_engine_url"
            for node in ast.walk(tree)
        )
        definitions = source.count("def _engine_url(")
        if source.count("_engine_url") != calls + definitions:
            found.append(f"{path.relative_to(folder).as_posix()} names it without calling it")
    return found


def test_only_create_store_engine_is_handed_the_url_itself(tmp_path: Path) -> None:
    assert takers_of_the_url_itself(BACKEND / "probeowl") == ["store/engine.py create_store_engine"]
    assert takers_of_the_url_itself(BACKEND / "ci") == []
    # The check itself finds another caller, and a name handed on uncalled.
    (tmp_path / "a.py").write_text("def show(url):\n    print(url._engine_url())\n")
    (tmp_path / "b.py").write_text("def show(url):\n    return getattr(url, '_engine_url')\n")
    assert takers_of_the_url_itself(tmp_path) == ["a.py show", "b.py names it without calling it"]


def test_the_release_scripts_read_their_store_url_into_the_type() -> None:
    # Nothing type-checks backend/ci, and the exit checks are its only run: a script there that
    # hands create_store_engine text fails only in a native run.
    handed_text: list[str] = []
    for path in sorted((BACKEND / "ci").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and ast.unparse(node.func) == "create_store_engine"):
                continue
            if not ast.unparse(node.args[0]).startswith("StoreUrl"):
                handed_text.append(f"{path.name}:{node.lineno}")
    assert handed_text == []
