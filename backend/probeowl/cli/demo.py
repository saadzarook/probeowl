# Author: @SaadZarook
"""What `owl demo` sets up before it serves: its own folder and store, and the two fake APIs.

Everything is under ~/.probeowl/demo. It never reads the config folder, the store or the
settings a person's owl serve uses, and saves no password (docs/owl-demo.md).
"""

import importlib.util
import shutil
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import typer
import uvicorn

from probeowl import demo
from probeowl.demo.data import fresh_copy
from probeowl.errors import ConfigError
from probeowl.store import migrate
from probeowl.store.engine import StoreUrl, create_store_engine

HOST = "127.0.0.1"  # never anything else; see AGENTS.md
_START_S = 10.0


@dataclass(frozen=True)
class DemoHome:
    """Where the demo keeps what it writes."""

    root: Path

    @property
    def config(self) -> Path:
        """Its config folder: the demo's applications, which a person may edit."""
        return self.root / "config"

    @property
    def store_url(self) -> StoreUrl:
        """Its own SQLite store."""
        return StoreUrl.of_sqlite_file(self.root / "store.db")

    @property
    def log_file(self) -> Path:
        """Its own log."""
        return self.root / "owl-demo.log"


def ready(reset: bool) -> DemoHome:
    """The demo's folder, made if it is not there: its applications and an empty store.

    reset: delete the folder first, with the person's edits and the demo's runs.
    """
    home = DemoHome(demo.demo_home())
    if reset and home.root.exists():
        try:
            shutil.rmtree(home.root)
        except OSError:
            # On Windows a running demo holds its store and log open.
            raise ConfigError(
                f"{home.root} could not be deleted: stop the owl demo that is running, then "
                "run owl demo --reset again"
            ) from None
        typer.echo(f"Deleted {home.root}: the demo starts again.")
    if not home.config.exists():
        bundled = demo.bundled_config()
        if bundled.is_dir():
            shutil.copytree(bundled, home.config)
        else:
            home.config.mkdir(parents=True)
    # A fresh copy of the bundled data at each start, its newest record minutes old (#315).
    fresh_copy()
    engine = create_store_engine(home.store_url)
    try:
        # Its own store is the demo's to upgrade: no one else's runs are in it.
        migrate.upgrade(engine)
    finally:
        engine.dispose()
    return home


def inside_demo(folder: Path) -> bool:
    """Whether a config folder is the demo's, or in it: owl serve never loads one."""
    home = demo.demo_home().resolve()
    resolved = folder.resolve()
    return resolved == home or home in resolved.parents


def need_free(port: int, what: str) -> None:
    """ConfigError unless the port on 127.0.0.1 is free: said before anything starts."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind((HOST, port))
        except OSError:
            raise ConfigError(
                f"port {port} on {HOST} is in use, and owl demo needs it for {what}; "
                "is another owl demo running?"
            ) from None


@contextmanager
def fakes() -> Iterator[None]:
    """The demo's two fake APIs on 127.0.0.1, started here and stopped on the way out."""
    servers = []
    for name in demo.FAKES:
        port = demo.FAKE_PORTS[name]
        need_free(port, f"its {Path(name).stem.replace('_', ' ')} API")
        config = uvicorn.Config(_app(name), host=HOST, port=port, log_level="warning")
        servers.append(uvicorn.Server(config))
    # In this process, as threads: they end with owl demo, however it ends.
    threads = [threading.Thread(target=server.run, daemon=True) for server in servers]
    for thread in threads:
        thread.start()
    try:
        deadline = time.monotonic() + _START_S
        while not all(server.started for server in servers):
            if time.monotonic() > deadline:
                raise ConfigError("the demo's APIs did not start; see the lines above")
            time.sleep(0.05)
        yield
    finally:
        for server in servers:
            server.should_exit = True
        for thread in threads:
            thread.join(timeout=_START_S)


def _app(name: str) -> Any:
    """The FastAPI app of one fake, loaded from its file."""
    path = demo.fakes_folder() / name
    spec = importlib.util.spec_from_file_location(f"probeowl_demo_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise ConfigError(f"the demo's API {name} is missing from this install")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.app
