# Author: @SaadZarook
"""Shared fixtures: the API over a real SQLite store, the examples and fake connectors."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from probeowl import secrets
from probeowl.api.app import create_app
from probeowl.guards.breaker import CircuitBreaker
from probeowl.model.check import LoadedApplication, load_applications
from probeowl.model.connector import RestConnector, SqlConnector
from probeowl.runs import RunLimits, RunService
from probeowl.secrets import Secret
from probeowl.store.engine import StoreUrl, create_store_engine
from probeowl.store.migrate import upgrade
from tests.card_fakes import card_connectors
from tests.hidden import hidden, hide_the_environments, shows_one
from tests.local_client import local_client
from tests.plan_fakes import Plans
from tests.wallet_fakes import Fake, ledger, payment, record, webhook

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


hide_the_environments()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Iterator[None]:
    """Take the test logins' passwords out of a report before it is printed (#327).

    A failing assertion prints its values, and a traceback its fixtures: a database test's are
    real logins. The Secret type keeps ProbeOwl's own from being printed; this is the net for a
    value a test still holds as text.
    """
    outcome = yield
    redact_report(outcome.get_result())  # type: ignore[attr-defined]


def redact_report(report: pytest.TestReport) -> None:
    """Replace any registered password in a report's failure text and captured output."""
    if isinstance(report.longrepr, tuple):
        # A skipped test's: its file, line and reason, which pytest needs kept as three.
        report.longrepr = tuple(  # type: ignore[assignment]
            hidden(part) if isinstance(part, str) else part for part in report.longrepr
        )
    elif report.longrepr is not None and shows_one(str(report.longrepr)):
        # As text: the structured form keeps the value in places this cannot reach.
        report.longrepr = hidden(str(report.longrepr))
    report.sections = [(name, hidden(content)) for name, content in report.sections]


class MemoryKeychain:
    """Stands in for this machine's keychain: an entry exists until a test says otherwise.

    It holds the values as text, as a keychain does, so a test can say what was saved; what it
    hands back is a Secret, as the real functions' is.
    """

    def __init__(self) -> None:
        self.entries: dict[tuple[str, str], str] = {}
        self.absent: set[tuple[str, str]] = set()  # entries a test removed or never had
        self.every_entry_saved = True  # unless a test sets up the keychain it wants

    def read(self, service: str, username: str) -> Secret | None:
        value = self.entries.get((service, username))
        return None if value is None else Secret(value)

    def saved(self, ref: str) -> bool:
        entry = secrets.keychain_entry(ref)
        if entry is None or entry in self.entries:
            return True
        return self.every_entry_saved and entry not in self.absent

    def save(self, service: str, username: str, value: Secret) -> None:
        self.entries[(service, username)] = value.reveal()
        self.absent.discard((service, username))

    def delete(self, service: str, username: str) -> None:
        self.entries.pop((service, username), None)
        self.absent.add((service, username))


@pytest.fixture(autouse=True)
def machine_keychain(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> MemoryKeychain:
    """No test reads or writes this machine's keychain; test_secrets tests the real functions,
    and test_keychain_macos the real macOS Keychain (#93), which only its own job lets it write."""
    memory = MemoryKeychain()
    if request.module.__name__.endswith(("test_secrets", "test_keychain_macos")):
        return memory
    monkeypatch.setattr(secrets, "secret_saved", memory.saved)
    monkeypatch.setattr(secrets, "read_keychain", memory.read)
    monkeypatch.setattr(secrets, "save_secret", memory.save)
    monkeypatch.setattr(secrets, "delete_keychain", memory.delete)
    return memory


@dataclass
class Setup:
    """The API, its store and the fake connectors a test can change before starting runs."""

    store: Engine
    applications: dict[str, LoadedApplication]
    fakes: dict[str, Fake]
    unbound: set[str]
    breaker: CircuitBreaker | None = None  # shared across services when a test sets one
    plans: Plans = field(default_factory=Plans)  # the plans EXPLAIN would return

    def service(self, **limits: Any) -> RunService:
        def opener(connector: SqlConnector | RestConnector, environment: str) -> Fake | None:
            if connector.connector in self.unbound or environment not in connector.environments:
                return None
            return self.fakes[connector.connector]

        return RunService(
            self.applications,
            self.store,
            RunLimits(**limits),
            opener,
            actor_name="s.khan",
            breaker=self.breaker,
        )

    def client(self, **limits: Any) -> TestClient:
        return local_client(create_app(self.service(**limits), plans=self.plans))


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    store = create_store_engine(StoreUrl(f"sqlite:///{tmp_path / 'store.db'}"))
    upgrade(store)

    def wallet_db(lookup: str, p: Mapping[str, object]) -> list[dict[str, Any]]:
        return webhook(lookup, p) if "provider_webhooks" in lookup else record(lookup, p)

    fakes = {
        "wallet_db": Fake(wallet_db),
        "checkout_api": Fake(payment),
        "ledger_db": Fake(ledger),
        **card_connectors(),
    }
    yield Setup(store, load_applications(EXAMPLES), fakes, set())
    store.dispose()
