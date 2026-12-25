# Author: @SaadZarook
"""What owl demo carries: invented data in one file, and the two fake APIs (docs/owl-demo.md)."""

from pathlib import Path

from probeowl.connectors.demo import demo_connector
from probeowl.model.application import Application
from probeowl.model.connector import SqlConnector

BANNER = "Demo: invented data bundled with ProbeOwl. Nothing here is your system."
# Beside owl serve's 7878, so both run at once. The fakes' ports are in the demo's REST
# connector files, so they are fixed.
PORT = 7879
FAKES = ("payments.py", "door_controller.py")
FAKE_PORTS = {"payments.py": 7881, "door_controller.py": 7882}
# The demo applications' SQL connectors, which no file can define: all read the bundled file.
SQL_CONNECTORS = {
    "demo_wallet": ("wallet_db", "ledger_db"),
    "demo_card_access": ("access_db",),
}
NOT_IN_THE_DEMO = (
    "the demo reads only the data bundled with ProbeOwl, so nothing can be added to it; for "
    "your own systems, stop owl demo and run: owl serve"
)


def demo_home() -> Path:
    """The demo's own folder, ~/.probeowl/demo: its config folder, store and log."""
    return Path.home() / ".probeowl" / "demo"


def fakes_folder() -> Path:
    """The fake APIs: in the wheel as package data, or in a checkout under dev/fakes."""
    bundled = Path(__file__).resolve().parent / "fakes"
    if bundled.is_dir():
        return bundled
    return Path(__file__).resolve().parents[3] / "dev" / "fakes"


def bundled_config() -> Path:
    """The demo's applications, copied into the demo's folder: in the wheel, or in a checkout.

    A checkout keeps them under dev/demo, not here: owl serve started in backend/ with no
    --config reads ./probeowl, and would take them for a person's applications.
    """
    bundled = Path(__file__).resolve().parent / "config"
    if bundled.is_dir():
        return bundled
    return Path(__file__).resolve().parents[3] / "dev" / "demo" / "config"


def connectors(application: Application) -> list[SqlConnector]:
    """A demo application's SQL connectors, bound to the bundled file in every environment."""
    names = SQL_CONNECTORS.get(application.application, ())
    return [demo_connector(name, application.environments) for name in names]
