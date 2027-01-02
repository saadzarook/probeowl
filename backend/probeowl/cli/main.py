# Author: @SaadZarook
"""The `owl` command."""

import getpass
import os
from collections.abc import Callable, Sequence
from datetime import timedelta
from functools import partial
from importlib.metadata import version
from pathlib import Path
from typing import Annotated

import typer
import uvicorn
from sqlalchemy import Connection, Engine
from sqlalchemy.exc import ArgumentError, DBAPIError

from probeowl import demo as demo_data
from probeowl.api.app import DEFAULT_PORT, create_app
from probeowl.api.guide_site import find_guide
from probeowl.api.web_app import find_web_app
from probeowl.catalog.service import CatalogService
from probeowl.checks.rules import (
    folder_failures,
    pii_key_warnings,
    unbound_warnings,
    unexposed_warnings,
)
from probeowl.checks.saving import ProbeWrites
from probeowl.checks.time_offsets import unchecked_without_imports
from probeowl.cli import demo as demo_setup
from probeowl.cli import init as init_wizard
from probeowl.cli.audit import audit
from probeowl.cli.catalog import catalog_app
from probeowl.cli.connector import connector_app
from probeowl.cli.console import colour_supported, plain_unless_coloured
from probeowl.cli.defaults import (
    CONFIG_VARIABLE,
    STORE_URL_VARIABLE,
    beside_message,
    choose_config_folder,
    create_store,
    default_store_url,
    ensure_default_store,
    ready_config_folder,
    setups_beside,
    typed_store_url,
    warn_inline_password,
)
from probeowl.cli.inspect import inspect
from probeowl.cli.kill import kill_app
from probeowl.cli.mcp import mcp
from probeowl.cli.reload import reload as reload_config
from probeowl.cli.runbook import runbook_app
from probeowl.cli.server import counted
from probeowl.cli.validate import validate
from probeowl.config_folder import ConfigFolder
from probeowl.connector_status import ConnectorStatuses, unreadable_plans
from probeowl.connectors.failures import show_raw_driver_errors
from probeowl.errors import ConfigError, ProbeOwlError
from probeowl.guards.breaker import CircuitBreaker
from probeowl.guards.kill_switch import KillSwitches
from probeowl.model.check import LoadedApplication, check_folder, load_applications
from probeowl.model.run import Actor, ActorKind
from probeowl.plugins.registry import (
    LoadedPlugin,
    default_settings_file,
    load_plugins,
    plugins_off,
    unknown_plugins_message,
)
from probeowl.reload import ConfigReloader
from probeowl.runs import RunService
from probeowl.secret_writes import SecretWrites
from probeowl.server_log import configure_server_log, default_log_file
from probeowl.setup_writes import SetupWrites
from probeowl.store import migrate
from probeowl.store.audit import AuditEvent, append_event
from probeowl.store.engine import (
    UNREADABLE_STORE_URL,
    StoreUrl,
    create_store_engine,
    store_failure,
)
from probeowl.store.tables import LOCAL_WORKSPACE
from probeowl.stored_masking import (
    mask_stored_runs,
    mask_stored_runs_alongside,
    recent_activity,
)

HOST = "127.0.0.1"  # never anything else by default; see AGENTS.md
WEB_ORIGINS_VARIABLE = "PROBEOWL_WEB_ORIGINS"

app = typer.Typer(
    # A fault's traceback never lists local variables: one of them can be the store URL, with
    # its password (#327). Typer's default, said here so that it cannot change unnoticed.
    pretty_exceptions_show_locals=False,
    help=(
        "ProbeOwl: validate production data across databases and APIs, safely.\n\n"
        "New here? Run owl demo: invented data bundled with ProbeOwl, so it needs no database, "
        "password or setup. Then owl serve, and open the browser: it walks you through setup "
        "for your own systems. owl init does the same in the terminal, for scripts.\n\n"
        "owl serve loads the config folder and runs every probe. validate, inspect, catalog, "
        "kill, reload and audit are its clients: they take no --config, so start "
        "owl serve --config <folder> first. "
        "They reach it at $PROBEOWL_SERVER, else http://127.0.0.1:7878 (--server to change). "
        "check, store and connector add read the folder and the store themselves."
    ),
)
store_app = typer.Typer(help="Create and inspect ProbeOwl's own store.")
app.add_typer(store_app, name="store")
app.add_typer(catalog_app, name="catalog")
app.add_typer(connector_app, name="connector")
app.add_typer(kill_app, name="kill")
app.add_typer(runbook_app, name="runbook")
app.command("reload")(reload_config)
app.command()(validate)
app.command()(inspect)
app.command()(audit)
app.command()(mcp)


def _show_version(show: bool) -> None:
    if show:
        typer.echo(f"owl {version('probeowl')}")
        raise typer.Exit()


@app.callback()
def _options(
    show_version: Annotated[
        bool,
        typer.Option(
            "--version", is_eager=True, callback=_show_version, help="Show the version and exit."
        ),
    ] = False,
) -> None:
    """ProbeOwl: validate production data across databases and APIs, safely."""


# Read into its type as the option is parsed: no command holds the URL as text (#327).
StoreUrlOption = Annotated[
    StoreUrl | None,
    typer.Option(
        "--url",
        parser=typed_store_url,
        metavar="TEXT",
        help=(
            f"SQLAlchemy URL of the store. Default: ${STORE_URL_VARIABLE}, else "
            "~/.probeowl/store.db. Use the variable for a URL with a password."
        ),
        show_default=False,
    ),
]


@app.command()
def serve(
    port: Annotated[int, typer.Option(min=1, max=65535, help="Port on 127.0.0.1.")] = DEFAULT_PORT,
    config: Annotated[
        Path | None,
        typer.Option(
            help=(
                f"Folder of application YAML. Default: ${CONFIG_VARIABLE}, else this folder if it "
                "holds applications, else ./probeowl"
            ),
            show_default=False,
        ),
    ] = None,
    url: StoreUrlOption = None,
    web_origin: Annotated[
        list[str] | None,
        typer.Option(
            help=(
                "Where else the web app is served from, such as http://127.0.0.1:5180. "
                "Vite on 5173 and 4173 is always accepted. Loopback only; repeat for several. "
                f"Default: ${WEB_ORIGINS_VARIABLE}, comma-separated."
            ),
            show_default=False,
        ),
    ] = None,
    log_file: Annotated[
        Path | None,
        typer.Option(
            help="The log file, readable only by you. Default: ~/.probeowl/owl-serve.log."
        ),
    ] = None,
    debug_driver_errors: Annotated[
        bool,
        typer.Option(
            "--debug-driver-errors",
            help="Log drivers' raw error text, which can hold values from statements and PII.",
        ),
    ] = False,
) -> None:
    """Serve ProbeOwl on 127.0.0.1: the web app at /, its API under /api.

    New here? Open the address it prints in the browser; it walks you through setup.
    """
    configure_server_log(log_file or default_log_file())
    show_raw_driver_errors(debug_driver_errors)
    if debug_driver_errors:
        typer.echo(
            "warning: --debug-driver-errors is on: the log gets drivers' raw error text, "
            "which can hold values from statements, PII included",
            err=True,
        )
    # Before anything starts: a settings file it cannot read refuses here, with what is wrong.
    disabled = plugins_off(default_settings_file())
    plugins = load_plugins(disabled)
    unknown = unknown_plugins_message(disabled)
    if unknown is not None:
        typer.echo(f"warning: {unknown}", err=True)
    choice = choose_config_folder(config)
    folder = choice.folder
    if demo_setup.inside_demo(folder):
        raise ConfigError(
            f"{folder} is owl demo's folder, which owl serve never loads; run: owl demo"
        )
    # A team's folder beside where an empty one would be made: named, and nothing is created.
    if choice.by_default and choice.not_here is None and not folder.exists():
        beside = setups_beside(folder.parent)
        if beside:
            raise ConfigError(beside_message(folder.parent, beside))
    # First run: the setup screen writes the first application in the default folder.
    created = ready_config_folder(choice)
    if choice.by_default:
        typer.echo(f"Config folder: {folder.resolve()}{' (new, empty)' if created else ''}")
        if choice.not_loaded is not None:
            typer.echo(f"  Not this folder: {choice.not_loaded}.")
        if choice.not_here is not None:
            typer.echo(f"  Not ./probeowl here: {choice.not_here}.")
        typer.echo(f"  Choose another with --config <folder> or {CONFIG_VARIABLE}.")
    origins = web_origin or os.environ.get(WEB_ORIGINS_VARIABLE, "").split(",")
    applications = load_applications(folder)
    # So every write from the browser is audited from the first one.
    warn_inline_password(url)
    store_created = ensure_default_store(url)
    store_url = url or default_store_url()
    _serve(
        port, folder, applications, load_applications, store_url, store_created, origins, plugins
    )


@app.command()
def demo(
    port: Annotated[
        int, typer.Option(min=1, max=65535, help="Port on 127.0.0.1.")
    ] = demo_data.PORT,
    reset: Annotated[
        bool,
        typer.Option(
            "--reset", help="Delete the demo's folder first: your edits to it, and its runs."
        ),
    ] = False,
) -> None:
    """Try ProbeOwl on invented data bundled with it: no database, no password, no setup.

    It keeps its own folder (~/.probeowl/demo), store and port, so it runs beside owl serve
    and never reads or changes what owl serve uses. Open the address it prints.
    """
    home = demo_setup.ready(reset)
    configure_server_log(home.log_file)
    demo_setup.need_free(port, "the web app")
    with demo_setup.fakes():
        typer.echo(demo_data.BANNER)
        typer.echo(f"Its folder: {home.root} (owl demo --reset starts it again)")
        load = partial(load_applications, built_in=demo_data.connectors)
        # Every plugin, as shipped: the person's own settings are owl serve's.
        plugins = load_plugins(set())
        _serve(port, home.config, load(home.config), load, home.store_url, False, [], plugins, True)


def _serve(
    port: int,
    folder: Path,
    applications: dict[str, LoadedApplication],
    load: Callable[[Path], dict[str, LoadedApplication]],
    store_url: StoreUrl,
    store_created: bool,
    origins: list[str],
    plugins: Sequence[LoadedPlugin],
    demo: bool = False,
) -> None:
    """Serve the applications loaded from folder, with the store.

    load: how the folder is read again on a reload. demo: as owl demo, on its bundled data.
    """
    store = create_store_engine(store_url)
    migrate.check_current(store)
    # One breaker: the Connectors screen shows the pauses runs caused.
    breaker = CircuitBreaker()
    runs = RunService(applications, store, breaker=breaker)
    interrupted = runs.recover_interrupted()
    if interrupted:
        typer.echo(
            f"{len(interrupted)} runs were left running and are now not checked: interrupted"
        )
    _say_runs_to_mask(store, applications, folder)
    # One folder object: its lock covers the catalog's writes and the probes' together.
    config_folder = ConfigFolder(folder)
    build = find_web_app()
    # The version first: the guide's install check is this line, not a separate owl --version.
    address = f"http://{HOST}:{port}"
    opened = "open this address in your browser" if build is not None else "the API only"
    name = "ProbeOwl demo" if demo else "ProbeOwl"
    typer.echo(f"{name} {version('probeowl')} on {address} ({opened})")
    typer.echo("API docs at /docs, contract at /openapi.json")
    if build is None:
        typer.echo("The web app is not built here: cd web && npm run build, or npm run dev")
    guide = find_guide()
    if guide is None:
        typer.echo("The guide is not built here: cd backend && uv run python guide_build.py")
    connectors = ConnectorStatuses(applications, breaker, runs.kill.reason)
    reloader = ConfigReloader(folder, config_folder, runs, load)
    try:
        uvicorn.run(
            create_app(
                runs,
                CatalogService(applications, store, folder=config_folder),
                port=port,
                web_origins=origins,
                probes=ProbeWrites(
                    applications,
                    store,
                    config_folder,
                    built_in=demo_data.connectors if demo else None,
                ),
                connectors=connectors,
                plugins=plugins,
                web_app=True,
                web_build=build,
                guide_build=guide,
                reloader=reloader,
                setup=SetupWrites(
                    applications,
                    store,
                    config_folder,
                    reloader,
                    connectors,
                    store_created,
                    demo=demo,
                ),
                # The demo saves no password: nothing in it has one.
                secrets=None if demo else SecretWrites(applications, store),
            ),
            host=HOST,
            port=port,
            # Its log in colour only where the console shows colour, by owl's own rule.
            use_colors=colour_supported(),
        )
    finally:
        runs.shutdown()
        store.dispose()


def _plans_may_be_read() -> bool:
    # No store yet means no switch can be on, but asking would create an empty file here.
    file = default_store_url().sqlite_file
    if file is not None and not file.exists():
        typer.echo("Plan access not checked: no store yet; run: owl store init", err=True)
        return False
    return True


@app.command()
def check(
    folder: Annotated[Path, typer.Argument(help="Folder of application YAML to check.")],
    no_connect: Annotated[
        bool,
        typer.Option(
            "--no-connect", help="Do not ask Production bindings whether they can read plans."
        ),
    ] = False,
) -> None:
    """Check every YAML file in a folder, the references between them, and every lookup.

    Lookups get each save check that needs no database: the guard, the key and time-filter
    rules, and PII masking. Plan checks need a database and stay at save time. Production SQL
    bindings whose login cannot read plans are warnings, naming the grant.
    """
    report = check_folder(folder)
    for finding in report.findings:
        typer.echo(f"error: {finding}", err=True)
    summary = f"{counted(report.files, 'file')} in {counted(report.applications, 'application')}"
    if report.findings:
        typer.echo(f"{counted(len(report.findings), 'error')} in {summary}", err=True)
        raise typer.Exit(1)
    applications = load_applications(folder)
    failures = [failure for app in applications.values() for failure in folder_failures(app)]
    for failure in failures:
        typer.echo(f"error: {failure}", err=True)
    if failures:
        typer.echo(f"{counted(len(failures), 'error')} in {summary}", err=True)
        raise typer.Exit(1)
    typer.echo(f"OK: {summary}")
    for loaded in applications.values():
        for warning in [
            *pii_key_warnings(loaded),
            *unbound_warnings(loaded),
            *unexposed_warnings(loaded),
        ]:
            typer.echo(f"warning: {warning}", err=True)
    for name, loaded in applications.items():
        # owl check reads no schema imports, so the time offset check is left to saving.
        for connector in unchecked_without_imports(loaded):
            typer.echo(
                f"warning: {name}: time-offset check not run: no schema import for {connector}",
                err=True,
            )
    if not no_connect and _plans_may_be_read():
        store = create_store_engine(default_store_url())
        statuses = ConnectorStatuses(applications, CircuitBreaker(), KillSwitches(store).reason)
        for name, loaded in applications.items():
            for warning in unreadable_plans(statuses, name, loaded):
                typer.echo(f"warning: {warning}", err=True)


@app.command()
def init(url: StoreUrlOption = None) -> None:
    """In the terminal, for scripts: a first application and connector, step by step.

    owl serve and the browser do the same setup.

    Passwords go to the system keychain, never to a file. It creates the store first, so the
    setup is audited; then it offers to test the connections and import the connector's schema.
    """
    init_wizard.run(url or default_store_url(), create_store)


@store_app.command("init")
def store_init(url: StoreUrlOption = None) -> None:
    """Create ProbeOwl's tables in the store, or upgrade them to this release."""
    warn_inline_password(url)
    create_store(url or default_store_url())


# How lately the audit must have been written to for a store to count as in use.
_RECENT = timedelta(minutes=10)
# owl serve looks only at the newest runs when it starts, so a large store never slows it.
_NEWEST_CHECKED = 200


def _say_runs_to_mask(
    store: Engine, applications: dict[str, LoadedApplication], folder: Path
) -> None:
    """One line when stored runs hold values the loaded configuration masks now (#214)."""
    with store.connect() as conn:
        changed, _ = mask_stored_runs(
            conn, LOCAL_WORKSPACE, applications, False, newest=_NEWEST_CHECKED
        )
    if changed:
        typer.echo(
            f"{counted(len(changed), 'stored run')}, among the newest {_NEWEST_CHECKED}, "
            f"{'holds' if len(changed) == 1 else 'hold'} values this configuration masks: they "
            f"are masked as they are read; to mask them in the store, run: "
            f"owl store mask-pii {folder} --apply"
        )


@store_app.command("mask-pii")
def store_mask_pii(
    folder: Annotated[
        Path, typer.Argument(help="The config folder that says which identifiers are PII.")
    ],
    url: StoreUrlOption = None,
    apply: Annotated[bool, typer.Option("--apply", help="Write the masked runs.")] = False,
) -> None:
    """Mask PII in stored runs: a PII key's subject, PII identifiers' values, and masked keys
    in REST requests, which runs stored before 0.2.4 kept.

    A dry run by default: it lists each run it would change, with the fields and the rule
    behind each, never a value. With --apply it writes them, one run at a time, each with its
    audit event, so it is safe while owl serve uses the store, and running it again masks only
    what is left. It uses the folder's current configuration; a run of an entity it doesn't
    load is skipped and counted.
    """
    applications = load_applications(folder)
    store = create_store_engine(url or default_store_url())
    migrate.check_current(store)
    running = 0
    if apply:
        with store.connect() as conn:
            if recent_activity(conn, LOCAL_WORKSPACE, _RECENT):
                typer.echo(
                    "warning: other sessions are using this store; masking is safe; their pages "
                    "show the change after a reload"
                )
        actor = Actor(kind=ActorKind.PERSON, name=getpass.getuser())

        def audited(conn: Connection, run_id: str) -> None:
            # With the run, in its transaction: masked and recorded, or neither.
            event = AuditEvent(
                action="store_pii_masked", actor=actor, run_id=run_id, details={"runs": [run_id]}
            )
            append_event(conn, LOCAL_WORKSPACE, event)

        changed, skipped, running = mask_stored_runs_alongside(
            store, LOCAL_WORKSPACE, applications, audited
        )
    else:
        with store.connect() as conn:
            changed, skipped = mask_stored_runs(conn, LOCAL_WORKSPACE, applications, False)
    for each in changed:
        # What it masks and the rule behind it, one to a line: names only, never a value.
        typer.echo(f"{each.run_id}:")
        for field in each.fields:
            typer.echo(f"  {field}")
    held = sum(each.audit_events for each in changed)
    if held:
        typer.echo(
            f"{counted(held, 'audit event')} of these runs still hold the value: the audit is "
            "append-only, so they are kept as they are"
        )
        typer.echo(
            "These audit events can't be changed. To remove them, delete the store outside "
            "ProbeOwl; see the guide."
        )
    if skipped:
        typer.echo(f"{counted(skipped, 'run')} skipped: their entities aren't in {folder}")
    if running:
        typer.echo(
            f"{counted(running, 'run')} still running left as they are: run this again when "
            "they have finished"
        )
    if not changed:
        typer.echo("Nothing to mask.")
    elif apply:
        typer.echo(f"Masked {counted(len(changed), 'run')}.")
    else:
        typer.echo(f"{counted(len(changed), 'run')} to mask. Nothing written: run with --apply.")


@store_app.command("upgrade")
def store_upgrade(url: StoreUrlOption = None) -> None:
    """Upgrade the store's tables to this release."""
    warn_inline_password(url)
    create_store(url or default_store_url())


@store_app.command("ddl")
def store_ddl(
    dialect: Annotated[
        str, typer.Option(help=f"One of: {', '.join(migrate.DIALECTS)}.", show_default=False)
    ],
) -> None:
    """Print the SQL that creates the store, for a DBA to run."""
    typer.echo(migrate.ddl(dialect), nl=False)


def main() -> None:
    """Run `owl`, turning ProbeOwl errors into a message and exit code 1."""
    plain_unless_coloured()  # before any output: Typer's help and errors honour NO_COLOR
    refused: str | None = None
    try:
        app()
    except ProbeOwlError as err:
        # Its message, and not the error itself: the frames it passed through on the way here
        # are click's, and they hold what was typed, such as a --url that could not be read
        # (#327). The exit below is raised outside this handler, so it carries none of them.
        refused = str(err)
    except ArgumentError:
        # SQLAlchemy is only the store's, and this is its word for a store URL it cannot read:
        # not a URL, a port that is no number, a database or a driver it does not know. One
        # fixed line: its own text can quote the URL, and the URL can hold a password (#327).
        refused = UNREADABLE_STORE_URL
    except DBAPIError as err:
        # SQLAlchemy is only the store's: a store that is down or refuses the login is one
        # line, never the driver's text. Anything else is a fault to show as it is (#226).
        refused = store_failure(err)
        if refused is None:
            raise
    if refused is not None:
        typer.echo(f"error: {refused}", err=True)
        raise SystemExit(1)
