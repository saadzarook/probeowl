# Author: @SaadZarook
"""Where owl finds its store and config folder when not told, shared by its commands."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

import typer
import yaml

from probeowl.errors import ConfigError
from probeowl.store import migrate
from probeowl.store.engine import StoreUrl, create_store_engine

STORE_URL_VARIABLE = "PROBEOWL_STORE_URL"
CONFIG_VARIABLE = "PROBEOWL_CONFIG"
DEFAULT_CONFIG_FOLDER = "probeowl"


def default_store_path() -> Path:
    """The SQLite file a store is kept in when no URL is given: ~/.probeowl/store.db."""
    return Path.home() / ".probeowl" / "store.db"


# A store URL given on the command line ends up in shell history and, for owl mcp, in an
# assistant's plain-text config: its password belongs in the environment instead.
INLINE_PASSWORD_REFUSED = (
    "the store URL contains a password; keep it in PROBEOWL_STORE_URL, not in the assistant's "
    "config"
)
INLINE_PASSWORD_WARNING = (
    "the store URL contains a password; keep it in PROBEOWL_STORE_URL, not on the command line"
)


# For a --url that cannot be read, so cannot be checked for a password, but has a login part.
TYPED_PASSWORD_NOTE = (
    "If it held a password, that password is now in your shell history: change it, and keep "
    "the URL in PROBEOWL_STORE_URL, not on the command line."
)
CONFIGURED_PASSWORD_NOTE = (
    "If it held a password, that password is in the assistant's config in plain text: change "
    "it, and keep the URL in PROBEOWL_STORE_URL."
)


def typed_store_url(text: str) -> StoreUrl:
    """A store URL given as --url on the command line."""
    return StoreUrl(text, if_it_held_a_login=TYPED_PASSWORD_NOTE)


def configured_store_url(text: str) -> StoreUrl:
    """A store URL given as --url to owl mcp, which an assistant's config file holds."""
    return StoreUrl(text, if_it_held_a_login=CONFIGURED_PASSWORD_NOTE)


def warn_inline_password(url: StoreUrl | None) -> None:
    """Warn, never echoing the URL, when --url holds a password. It still runs (v0.3: #72)."""
    if url is not None and url.has_password:
        typer.echo(f"warning: {INLINE_PASSWORD_WARNING}", err=True)


def default_store_url() -> StoreUrl:
    """The store URL from PROBEOWL_STORE_URL, or a SQLite file in ~/.probeowl."""
    # Read into its type in one step: the variable's text is kept in no name here.
    return StoreUrl(os.environ.get(STORE_URL_VARIABLE) or f"sqlite:///{default_store_path()}")


@dataclass(frozen=True)
class ConfigChoice:
    """The config folder, and whether owl chose it because none was given."""

    folder: Path
    by_default: bool
    not_here: str | None = None  # why not ./probeowl in the folder owl was started in
    not_loaded: str | None = None  # why the folder owl was started in was not loaded itself


# Folders a config folder never goes in, whoever runs owl there, as an administrator may.
_POSIX_SYSTEM = ("/usr", "/etc", "/bin", "/sbin", "/lib", "/lib64", "/boot", "/dev", "/proc",
                 "/sys", "/System", "/Library", "/Applications")  # fmt: skip
# Far more than any application.yaml ProbeOwl writes: a larger file is someone else's.
_LARGEST_APPLICATION_FILE = 256 * 1024
_WINDOWS_SYSTEM = {
    "SystemRoot": r"C:\Windows",
    "ProgramFiles": r"C:\Program Files",
    "ProgramFiles(x86)": r"C:\Program Files (x86)",
    "ProgramData": r"C:\ProgramData",
}


def config_path(config: Path | None) -> Path:
    """The config folder: see choose_config_folder."""
    return choose_config_folder(config).folder


def ready_config_folder(choice: ConfigChoice, create: bool = True) -> bool:
    """Check the chosen config folder can be used; True when it was just created.

    Only the default folder is created, on first run: a folder named with --config or
    PROBEOWL_CONFIG that does not exist is refused, so a typo never starts on an empty folder
    (#85). A path the system cannot use is a fixed error, never a traceback.
    """
    folder = choice.folder
    try:
        if folder.exists():
            if not folder.is_dir():
                raise ConfigError(f"config folder {folder} is a file, not a folder")
            return False
    except (OSError, ValueError) as err:
        raise ConfigError(f"config folder {folder} cannot be used: {_why(err)}") from None
    if not choice.by_default:
        raise ConfigError(
            f"config folder {folder} does not exist: create it, or leave out --config and "
            f"{CONFIG_VARIABLE} to use the default"
        )
    if not create:
        return False
    try:
        folder.mkdir(parents=True)
    except (OSError, ValueError) as err:
        raise ConfigError(
            f"config folder {folder} could not be created: {_why(err)}; choose another with "
            f"--config or {CONFIG_VARIABLE}"
        ) from None
    return True


def _why(err: OSError | ValueError) -> str:
    # The system's own words for the path, never a traceback.
    if isinstance(err, OSError) and err.strerror:
        return err.strerror.rstrip(".").lower()
    return "not a valid path"


def choose_config_folder(
    config: Path | None,
    here: Path | None = None,
    home: Path | None = None,
    windows: bool = os.name == "nt",
    environ: Mapping[str, str] = os.environ,
) -> ConfigChoice:
    """The folder given, else PROBEOWL_CONFIG, else this folder if it holds applications, else
    ./probeowl, unless this folder is a system or program folder or can't be written to: then
    ~/probeowl.

    So a first run from a home folder writes into ./probeowl, not beside everything else there,
    and one started in C:\\Windows\\System32 writes into the home folder. A folder that was not
    named is loaded only for ProbeOwl's own applications, never for a project's own
    application.yaml; one that was named is loaded, and its errors are reported. One level down
    only: never a walk of a whole home folder.
    """
    if config is not None:
        return ConfigChoice(config, by_default=False)
    named = environ.get(CONFIG_VARIABLE)
    if named:
        return ConfigChoice(Path(named), by_default=False)
    # Path.cwd() is absolute already; a folder given is judged as it is, as on another system.
    here = here if here is not None else Path.cwd()
    found = sorted(here.glob("*/application.yaml"))
    if any(_is_probeowl_application(path) for path in found):
        return ConfigChoice(here, by_default=True)
    not_loaded = (
        "its application.yaml files are not ProbeOwl's (none has application: and "
        f"environments:), such as {found[0].relative_to(here).as_posix()}"
        if found
        else None
    )
    reason = unsuitable_for_config(here, windows, environ)
    if reason is None:
        return ConfigChoice(here / DEFAULT_CONFIG_FOLDER, True, not_loaded=not_loaded)
    return ConfigChoice((home or Path.home()) / DEFAULT_CONFIG_FOLDER, True, reason, not_loaded)


# A home folder holds hundreds of folders: this many are looked into, each one level down.
_MOST_FOLDERS_LOOKED_INTO = 200


def setups_beside(here: Path) -> list[Path]:
    """The folders in here that hold ProbeOwl applications, such as a team's cloned setup.

    Asked before ./probeowl is created empty beside one (#220). Each folder is looked into one
    level down, for ProbeOwl's own application.yaml only; hidden folders are left alone, and a
    folder that can't be read holds nothing.
    """
    try:
        folders = sorted(
            path for path in here.iterdir() if path.is_dir() and not path.name.startswith(".")
        )
    except OSError:
        return []
    found = []
    for folder in folders[:_MOST_FOLDERS_LOOKED_INTO]:
        try:
            files = sorted(folder.glob("*/application.yaml"))
        except OSError:
            continue
        if any(_is_probeowl_application(path) for path in files):
            found.append(folder)
    return found


def beside_message(here: Path, found: list[Path]) -> str:
    """What owl serve says in place of starting an empty setup beside a team's folder."""
    first = found[0].name
    others = f" (and {', '.join(path.name for path in found[1:])})" if len(found) > 1 else ""
    return (
        f"{first}{others} in this folder holds ProbeOwl applications; run: "
        f"owl serve --config {first} (nothing was created; for a new setup here instead, "
        f"create the folder {here / DEFAULT_CONFIG_FOLDER} first)"
    )


def _is_probeowl_application(path: Path) -> bool:
    """Whether a file is a ProbeOwl application.yaml: an application name and its environments."""
    try:
        if path.stat().st_size > _LARGEST_APPLICATION_FILE:
            return False
        document = next(yaml.safe_load_all(path.read_text(encoding="utf-8")), None)
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return False  # not readable as YAML: not ProbeOwl's to load uninvited
    return (
        isinstance(document, dict)
        and isinstance(document.get("application"), str)
        and isinstance(document.get("environments"), dict)
    )


def unsuitable_for_config(
    folder: Path, windows: bool, environ: Mapping[str, str] = os.environ
) -> str | None:
    """Why folder is no place for a new config folder, or None if it is fine."""
    if windows:
        path = PureWindowsPath(str(folder))
        if path == PureWindowsPath(path.anchor):
            return f"{path} is the root of a drive"
        for variable, default in _WINDOWS_SYSTEM.items():
            system = PureWindowsPath(environ.get(variable) or default)
            # Windows paths compare without case: C:\WINDOWS is C:\Windows.
            if str(path).casefold() == str(system).casefold() or any(
                str(parent).casefold() == str(system).casefold() for parent in path.parents
            ):
                return f"{path} is a system or program folder"
    else:
        path_posix = PurePosixPath(folder.as_posix())
        if str(path_posix) == "/":
            return "/ is the root of the file system"
        for system_folder in _POSIX_SYSTEM:
            root = PurePosixPath(system_folder)
            if path_posix == root or root in path_posix.parents:
                return f"{path_posix} is a system folder"
    if folder.exists() and not os.access(folder, os.W_OK):
        return f"{folder} can't be written to"
    return None


def ensure_default_store(url: StoreUrl | None) -> bool:
    """Create the default SQLite store if no URL was given and it does not exist yet.

    Whether it was created now. A store named by --url or PROBEOWL_STORE_URL is never
    created here: one without ProbeOwl's tables is refused where it is used, with
    `owl store init`, as a server database may need a DBA.
    """
    if url or os.environ.get(STORE_URL_VARIABLE):
        return False
    if default_store_path().exists():
        return False
    create_store(StoreUrl.of_sqlite_file(default_store_path()))
    return True


def create_store(url: StoreUrl) -> None:
    """Create ProbeOwl's tables in the store, or upgrade them to this release."""
    if url.sqlite_file is not None:
        _prepare_sqlite_file(url.sqlite_file)
    engine = create_store_engine(url)
    try:
        before, head = migrate.revisions(engine)
        migrate.upgrade(engine)
    finally:
        engine.dispose()
    # A SQLite store as its file, which a URL would show percent-encoded on Windows.
    typer.echo(f"Store ready: {url.sqlite_file or url}")
    if before is not None and before != head:
        # What an upgrade changed, and what it leaves for the person to do (#214).
        typer.echo(f"Upgraded its schema from {before} to {head}. Runs stored before are kept.")
        typer.echo(
            "Next: owl store mask-pii <config folder> lists stored runs holding values this "
            "release masks; with --apply it masks them. The changelog's Upgrading section "
            "has the rest."
        )
    elif before == head:
        typer.echo(f"Already at schema {head}: nothing to upgrade.")


def _prepare_sqlite_file(path: Path) -> None:
    # SQLite on a network share loses writes when several people use it; a team store
    # belongs in a server database.
    if str(path).startswith(("\\\\", "//")):
        raise ConfigError(
            f"{path} is on a network share; use a server database for a team store "
            f"(set {STORE_URL_VARIABLE})"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
