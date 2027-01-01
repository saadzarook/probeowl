# Author: @SaadZarook
"""owl demo (#267): its own folder, store and port; a banner; nothing added; --reset.

These tests give the demo a small application of their own; test_demo_applications.py runs the
two it ships with.
"""

import socket
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from probeowl import demo
from probeowl.api.local_only import HEADER
from probeowl.cli import defaults
from probeowl.cli import demo as demo_setup
from probeowl.cli import main as cli
from probeowl.cli.defaults import CONFIG_VARIABLE, STORE_URL_VARIABLE
from probeowl.connectors.demo import demo_data_file
from probeowl.demo import data
from probeowl.errors import ConfigError
from probeowl.model.check import check_folder, load_applications
from probeowl.secrets import check_keychain
from probeowl.server_log import configure_server_log

APPLICATION = """\
application: demo_wallet
title: "Demo: Wallet"
owner: payments-team
environments:
  prod: { title: Production (demo), production: true }
  uat: { title: UAT }
"""
ENTITY = """\
entity: topup
title: Top-up
root_key: topup_id
owner: payments-team
identifiers:
  topup_id: { pattern: '^tp_[0-9a-z]{6}$', unique: true }
locations:
  record:
    title: Top-up record
    using: wallet_db
    lookup: >
      SELECT id AS topup_id, status, ledger_txn_id, customer_email
      FROM topups WHERE id = :topup_id
    exposes: [topup_id, status, ledger_txn_id]
    pii: [customer_email]
  ledger:
    title: Ledger entries
    using: ledger_db
    key_from: record.ledger_txn_id
    lookup: >
      SELECT account, direction, amount FROM ledger_entries WHERE txn_id = :ledger_txn_id
    cardinality: many
    max_rows: 20
"""
PROBE = """\
probe: topup_completed
title: Top-up completed
kind: validate
entity: topup
owner: payments-team
description: A top-up was posted to the ledger once.
steps:
  - expect:
      rule: count(ledger) == 2
      title: The ledger has exactly one double entry
"""
PROBE_URL = "/api/applications/demo_wallet/probes/topup_completed"


def free_port() -> int:
    """A port nothing listens on now."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@contextmanager
def no_fakes() -> Iterator[None]:
    yield


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A home folder of the test's own, with a small demo application to copy into it."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(defaults, "default_store_path", lambda: home / ".probeowl" / "store.db")
    bundled = tmp_path / "bundled" / "demo_wallet"
    (bundled / "entities").mkdir(parents=True)
    (bundled / "probes").mkdir()
    (bundled / "application.yaml").write_text(APPLICATION, encoding="utf-8")
    (bundled / "entities" / "topup.yaml").write_text(ENTITY, encoding="utf-8")
    (bundled / "probes" / "topup_completed.yaml").write_text(PROBE, encoding="utf-8")
    monkeypatch.setattr(demo, "bundled_config", lambda: bundled.parent)
    # Most tests start no API of the demo's: the one that does says so.
    monkeypatch.setattr(demo_setup, "fakes", no_fakes)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    return home


def start(monkeypatch: pytest.MonkeyPatch, *args: str) -> tuple[Any, dict[str, Any], str]:
    """Run owl demo up to the point it would serve: the app, how it is served, what it printed."""
    served: list[tuple[Any, dict[str, Any]]] = []
    monkeypatch.setattr(cli.uvicorn, "run", lambda app, **kwargs: served.append((app, kwargs)))
    # Serving ends at once here, and the tests go on using the app: its runs stay open.
    monkeypatch.setattr("probeowl.runs.RunService.shutdown", lambda self: None)
    port = str(free_port())
    result = CliRunner().invoke(cli.app, ["demo", "--port", port, *args])
    assert result.exit_code == 0, f"{result.output}\n{result.exception!r}"
    [(app, kwargs)] = served
    return app, kwargs, result.output


def client(app: Any, kwargs: dict[str, Any]) -> TestClient:
    return TestClient(
        app,
        base_url=f"http://127.0.0.1:{kwargs['port']}",
        headers={HEADER: "1"},
        raise_server_exceptions=False,
    )


RUN = {
    "application": "demo_wallet",
    "environment": "uat",
    "probe": "topup_completed",
    "value": "tp_91f2c7",
    "investigation": {"reason": "proactive_check"},
}


def finished(api: TestClient, body: dict[str, Any]) -> Any:
    """Start a run and wait for it to finish."""
    started = api.post("/api/runs", json=body)
    assert started.status_code == 202, started.text
    run = api.get(f"/api/runs/{started.json()['id']}").json()
    for _ in range(100):
        if run["status"] != "running":
            break
        run = api.get(f"/api/runs/{run['id']}").json()
    return run


def files(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*.yaml"))
    }


# --- Its own folder, store and port -----------------------------------------------------------


def test_owl_demo_makes_its_own_folder_and_store_and_says_what_it_is(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, kwargs, output = start(monkeypatch)
    root = home / ".probeowl" / "demo"
    assert (root / "config" / "demo_wallet" / "application.yaml").is_file()
    assert (root / "store.db").is_file() and (root / "owl-demo.log").is_file()
    lines = output.splitlines()
    assert lines[0] == "Demo: invented data bundled with ProbeOwl. Nothing here is your system."
    assert lines[1] == f"Its folder: {root} (owl demo --reset starts it again)"
    assert lines[2].startswith("ProbeOwl demo ")
    assert f"on http://127.0.0.1:{kwargs['port']}" in lines[2]
    assert kwargs["host"] == "127.0.0.1"
    state = app.state.setup.state()
    assert state.demo is True and state.applications == 1
    assert Path(state.config_folder) == (root / "config").resolve()


def test_its_port_is_not_owl_serves() -> None:
    assert demo.PORT != cli.DEFAULT_PORT
    assert len({demo.PORT, cli.DEFAULT_PORT, *demo.FAKE_PORTS.values()}) == 4
    assert set(demo.FAKE_PORTS) == set(demo.FAKES)


def test_owl_demo_never_touches_what_owl_serve_uses(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A person's own config folder, store and plugin settings, each of which would stop owl
    # serve: the demo reads none of them.
    theirs = tmp_path / "theirs"
    theirs.mkdir()
    (theirs / "broken.yaml").write_text("application: [", encoding="utf-8")
    monkeypatch.setenv(CONFIG_VARIABLE, str(theirs))
    monkeypatch.setenv(STORE_URL_VARIABLE, "postgresql+psycopg://nobody@127.0.0.1:1/none")
    (home / ".probeowl").mkdir()
    (home / ".probeowl" / "plugins.yaml").write_text("off: [", encoding="utf-8")
    before = files(theirs)
    app, _, _ = start(monkeypatch)
    assert app.state.setup.state().store.dialect == "sqlite"
    assert files(theirs) == before
    assert sorted(p.name for p in (home / ".probeowl").iterdir()) == ["demo", "plugins.yaml"]
    assert not (Path.cwd() / "probeowl").exists()


def test_a_demo_run_and_its_audit_reach_the_demos_store_and_no_other(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A person's two stores: the one PROBEOWL_STORE_URL names, and the default file.
    named = tmp_path / "theirs.db"
    monkeypatch.setenv(STORE_URL_VARIABLE, f"sqlite:///{named.as_posix()}")
    (home / ".probeowl").mkdir()
    default = home / ".probeowl" / "store.db"
    default.write_bytes(b"theirs")
    app, kwargs, _ = start(monkeypatch)
    own = home / ".probeowl" / "demo" / "store.db"
    assert Path(app.state.runs.store.url.database or "") == own
    api = client(app, kwargs)
    run = finished(api, RUN)
    assert run["status"] == "failed"
    with closing(sqlite3.connect(own)) as store:
        assert store.execute("SELECT id FROM runs").fetchall() == [(run["id"],)]
        actions = {a for (a,) in store.execute("SELECT action FROM audit_events")}
    assert {"run_started", "run_finished"} <= actions
    assert not named.exists()
    assert default.read_bytes() == b"theirs"


def test_owl_demo_saves_no_password_and_asks_the_keychain_nothing(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(*_: object, **__: object) -> None:
        raise AssertionError("the demo touched the keychain")

    for name in ("secret_saved", "read_keychain", "save_secret", "delete_keychain"):
        monkeypatch.setattr(f"probeowl.secrets.{name}", never)
    monkeypatch.setattr("probeowl.setup_writes.check_keychain", never)
    app, kwargs, _ = start(monkeypatch)
    assert check_keychain is not never
    api = client(app, kwargs)
    setup = api.get("/api/setup").json()
    assert setup["demo"] is True
    assert setup["keychain"] == {"available": False, "reason": "the demo saves no password"}
    statuses = api.get("/api/applications/demo_wallet/connectors?environment=uat").json()
    assert {s["connector"]: s["secret"] for s in statuses} == {
        "wallet_db": "not_needed",
        "ledger_db": "not_needed",
    }
    assert {s["transport"] for s in statuses} == {"a file on this machine: no network"}
    assert {s["health"] for s in statuses} == {"healthy"}
    url = "/api/applications/demo_wallet/connectors/wallet_db/environments/uat/secret"
    refused = api.put(url, json={"password": "x"})
    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"] == demo.NOT_IN_THE_DEMO


def test_owl_serve_says_it_is_no_demo(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    served: list[Any] = []
    monkeypatch.setattr(cli.uvicorn, "run", lambda app, **kwargs: served.append(app))
    monkeypatch.setattr(cli, "default_log_file", lambda: home / "owl-serve.log")
    monkeypatch.setattr(cli, "default_settings_file", lambda: home / "plugins.yaml")
    result = CliRunner().invoke(cli.app, ["serve"])
    assert result.exit_code == 0, result.output
    assert served[0].state.setup.state().demo is False
    assert "demo" not in result.output.lower()


# --- It reads the bundled data, through the same run ------------------------------------------


def test_a_run_in_the_demo_reads_the_bundled_file_and_masks_as_anywhere(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, kwargs, _ = start(monkeypatch)
    api = client(app, kwargs)
    run = finished(api, RUN)
    # The planted fault: the top-up has no ledger entries.
    assert run["status"] == "failed"
    assert {loc["location"]: loc["outcome"] for loc in run["locations"]} == {
        "record": "found",
        "ledger": "missing",
    }
    [expectation] = run["expectations"]
    assert expectation["title"] == "The ledger has exactly one double entry"
    record = next(loc for loc in run["locations"] if loc["location"] == "record")
    assert "customer_email" not in str(record.get("fields"))
    assert "a file on this machine: no network" in record["evidence"]["guards"]
    events = api.get("/api/audit").json()
    assert "run_started" in {e["action"] for e in events["events"]}


def test_production_in_the_demo_asks_for_a_reference_as_any_production(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, kwargs, _ = start(monkeypatch)
    body = {
        "application": "demo_wallet",
        "environment": "prod",
        "probe": "topup_completed",
        "value": "tp_91f2c7",
        "investigation": {"reason": "incident"},
    }
    refused = client(app, kwargs).post("/api/runs", json=body)
    assert refused.status_code == 422
    assert "reference" in refused.text.lower()


# --- Nothing is added to it -------------------------------------------------------------------


def test_nothing_can_be_added_to_the_demo(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, kwargs, _ = start(monkeypatch)
    api = client(app, kwargs)
    config = home / ".probeowl" / "demo" / "config"
    before = files(config)
    binding = {"host": "db.example", "port": 1433, "database": "wallet", "user": "ro"}
    connector = {"type": "sqlserver", "environment": "uat", "binding": binding}
    new_application = {
        "title": "Mine",
        "owner": "me",
        "environments": [{"name": "uat", "title": "UAT"}],
    }
    draft = {"connector": "mine_db", "password": "x", **connector}
    for response, status in (
        (api.put("/api/applications/demo_wallet/connectors/mine_db", json=connector), 409),
        (api.put("/api/applications/mine", json=new_application), 409),
        (api.post("/api/applications/demo_wallet/connectors/test-draft", json=draft), 403),
    ):
        assert response.status_code == status, response.text
        assert response.json()["detail"] == demo.NOT_IN_THE_DEMO
    assert files(config) == before


def test_the_server_refuses_every_change_to_a_connector_or_a_password(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Not the web app's doing: these are the requests themselves, on the demo's own connector.
    app, kwargs, _ = start(monkeypatch)
    api = client(app, kwargs)
    config = home / ".probeowl" / "demo" / "config"
    before = files(config)
    own = "/api/applications/demo_wallet/connectors/wallet_db"
    binding = {"host": "db.example", "port": 1433, "database": "wallet", "user": "ro"}
    connector = {"type": "sqlserver", "environment": "uat", "binding": binding}
    retyped = {"connector": "wallet_db", "password": "x", **connector}
    new_password = {"connector": "wallet_db", "type": "sqlserver", "environment": "uat"} | {
        "password": "x"
    }
    drafts = "/api/applications/demo_wallet/connectors/test-draft"
    for response, status in (
        (api.put(own, json=connector), 409),
        (api.put(own, json={**connector, "base": "0" * 64}), 409),
        (api.put(f"{own}/environments/uat/secret", json={"password": "x"}), 409),
        (api.put(f"{own}/environments/prod/secret", json={"password": "x"}), 409),
        (api.post(drafts, json=retyped), 403),
        (api.post(drafts, json=new_password), 403),
    ):
        assert response.status_code == status, response.text
        assert response.json()["detail"] == demo.NOT_IN_THE_DEMO
    # The demo's own type is no type a request can name.
    for response in (
        api.put(own, json={**connector, "type": "sqlite"}),
        api.post(drafts, json={**retyped, "type": "sqlite"}),
    ):
        assert response.status_code == 422, response.text
    assert files(config) == before
    assert app.state.secrets is None


def test_what_the_demo_does_save_is_written_inside_its_own_folder(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    theirs = tmp_path / "theirs"
    (theirs / "wallet").mkdir(parents=True)
    (theirs / "wallet" / "application.yaml").write_text(APPLICATION, encoding="utf-8")
    monkeypatch.setenv(CONFIG_VARIABLE, str(theirs))
    before = files(theirs)
    app, kwargs, _ = start(monkeypatch)
    api = client(app, kwargs)
    root = home / ".probeowl" / "demo"
    assert Path(api.get("/api/setup").json()["config_folder"]) == root / "config"
    edited = PROBE.replace("count(ledger) == 2", "count(ledger) >= 1")
    preview = api.put(PROBE_URL, json={"probe": edited, "environment": "uat"})
    body = {"probe": edited, "environment": "uat", "base": preview.json()["base"]}
    assert api.put(PROBE_URL, json=body).status_code == 200
    # A name that would climb out of the folder is no probe's name.
    for name in ("..%2F..%2F..%2Fmine", "%2E%2E", "..%5C..%5Cmine"):
        climbed = api.put(f"/api/applications/demo_wallet/probes/{name}", json=body)
        assert climbed.status_code in (404, 405, 422), climbed.text
    everything = {p for p in tmp_path.rglob("*") if p.is_file() and "bundled" not in p.parts}
    outside = {p for p in everything if root not in p.parents}
    assert outside == {theirs / "wallet" / "application.yaml"}
    assert files(theirs) == before


def test_each_start_writes_a_fresh_copy_of_the_data_in_the_demos_folder_and_nowhere_else(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundled = (data.BUNDLED.read_bytes(), data.BUNDLED.stat().st_mtime_ns)
    start(monkeypatch)
    copy = home / ".probeowl" / "demo" / "data.db"
    assert copy == demo_data_file() and copy.is_file()
    with closing(sqlite3.connect(f"file:{copy.as_posix()}?mode=ro", uri=True)) as file:
        [(newest,)] = file.execute("SELECT max(created_at) FROM topups")
    age = datetime.now(UTC).replace(tzinfo=None) - datetime.fromisoformat(newest)
    assert timedelta(0) < age < timedelta(minutes=30)
    # A copy left by an earlier start, whatever it holds, is replaced by the next one.
    copy.write_bytes(b"not the demo's data")
    start(monkeypatch)
    with closing(sqlite3.connect(f"file:{copy.as_posix()}?mode=ro", uri=True)) as file:
        assert file.execute("SELECT count(*) FROM topups").fetchone() == (6,)
    assert (data.BUNDLED.read_bytes(), data.BUNDLED.stat().st_mtime_ns) == bundled
    # Nothing was written outside the demo's folder.
    assert sorted(path.name for path in (home / ".probeowl").iterdir()) == ["demo"]


def test_no_file_in_the_demos_folder_can_name_its_connector_or_its_type(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    start(monkeypatch)
    config = home / ".probeowl" / "demo" / "config"
    connectors = config / "demo_wallet" / "connectors"
    connectors.mkdir()
    file = connectors / "wallet_db.yaml"
    file.write_text(
        "connector: wallet_db\ntype: sqlite\nenvironments:\n  uat: { host: x, user: y }\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="type"):
        load_applications(config, built_in=demo.connectors)
    binding = "{ host: h, database: d, user: u, secret: 'env:X' }"
    file.write_text(
        f"connector: wallet_db\ntype: mariadb\nenvironments:\n  uat: {binding}\n", encoding="utf-8"
    )
    with pytest.raises(ConfigError, match="wallet_db is defined twice in this application"):
        load_applications(config, built_in=demo.connectors)


def test_the_demos_connectors_exist_only_under_owl_demo(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    start(monkeypatch)
    config = home / ".probeowl" / "demo" / "config"
    # As owl check and owl serve read a folder: its entities name connectors no file defines.
    assert "uses connector wallet_db, which is not defined" in str(check_folder(config).findings)
    assert check_folder(config, demo.connectors).findings == []
    loaded = load_applications(config, built_in=demo.connectors)
    connectors = loaded["demo_wallet"].connectors
    assert {name: c.type for name, c in connectors.items()} == {
        "wallet_db": "sqlite",
        "ledger_db": "sqlite",
    }
    assert set(connectors["wallet_db"].environments) == {"prod", "uat"}
    # An application that is not the demo's gets none.
    other = loaded["demo_wallet"].application.model_copy(update={"application": "wallet"})
    assert demo.connectors(other) == []


@pytest.mark.parametrize("how", ["--config", "variable", "inside"])
def test_owl_serve_never_loads_the_demos_folder(
    home: Path, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    start(monkeypatch)
    root = home / ".probeowl" / "demo"
    served: list[Any] = []
    monkeypatch.setattr(cli.uvicorn, "run", lambda app, **kwargs: served.append(app))
    monkeypatch.setattr(cli, "default_log_file", lambda: home / "owl-serve.log")
    folder = root / "config" / "demo_wallet" if how == "inside" else root / "config"
    args = ["serve"]
    if how == "variable":
        monkeypatch.setenv(CONFIG_VARIABLE, str(folder))
    else:
        args += ["--config", str(folder)]
    result = CliRunner().invoke(cli.app, args)
    assert result.exit_code != 0 and served == []
    assert isinstance(result.exception, ConfigError)
    assert str(result.exception) == (
        f"{folder} is owl demo's folder, which owl serve never loads; run: owl demo"
    )
    assert not (home / ".probeowl" / "store.db").exists()


# --- Edits are kept, a reload keeps its connectors, and --reset starts again -------------------


def test_a_probe_can_be_edited_in_the_demo_and_a_reload_keeps_its_connectors(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, kwargs, _ = start(monkeypatch)
    api = client(app, kwargs)
    edited = PROBE.replace("count(ledger) == 2", "count(ledger) >= 1")
    preview = api.put(PROBE_URL, json={"probe": edited, "environment": "uat"})
    assert preview.status_code == 200, preview.text
    saved = api.put(
        PROBE_URL, json={"probe": edited, "environment": "uat", "base": preview.json()["base"]}
    )
    assert saved.status_code == 200, saved.text
    file = (
        home / ".probeowl" / "demo" / "config" / "demo_wallet" / "probes" / "topup_completed.yaml"
    )
    assert "count(ledger) >= 1" in file.read_text(encoding="utf-8")
    reloaded = api.post("/api/config/reload")
    assert reloaded.status_code == 200, reloaded.text
    assert reloaded.json()["connectors"] == 2 and reloaded.json()["connectors_removed"] == []


def test_edits_are_kept_until_reset_which_deletes_the_folder(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    start(monkeypatch)
    root = home / ".probeowl" / "demo"
    probe = root / "config" / "demo_wallet" / "probes" / "topup_completed.yaml"
    probe.write_text(PROBE.replace("Top-up completed", "Mine now"), encoding="utf-8")
    (root / "left-behind.txt").write_text("x", encoding="utf-8")
    _, _, again = start(monkeypatch)
    assert "Mine now" in probe.read_text(encoding="utf-8")
    assert "Deleted" not in again
    # The demo above ran in this process and still holds its log open, as a running one would.
    configure_server_log(home / "elsewhere.log")
    _, _, output = start(monkeypatch, "--reset")
    assert output.splitlines()[0] == f"Deleted {root}: the demo starts again."
    assert probe.read_text(encoding="utf-8") == PROBE
    assert not (root / "left-behind.txt").exists()
    assert (root / "store.db").is_file()


def test_reset_says_to_stop_a_running_demo_when_its_folder_cannot_be_deleted(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    start(monkeypatch)

    def held(*_: object, **__: object) -> None:
        raise PermissionError(13, "The process cannot access the file")

    monkeypatch.setattr(demo_setup.shutil, "rmtree", held)
    result = CliRunner().invoke(cli.app, ["demo", "--reset", "--port", str(free_port())])
    assert result.exit_code != 0
    assert str(result.exception) == (
        f"{home / '.probeowl' / 'demo'} could not be deleted: stop the owl demo that is "
        "running, then run owl demo --reset again"
    )


# --- The two fake APIs ------------------------------------------------------------------------


REAL_FAKES = demo_setup.fakes  # before the home fixture stands in for it


def test_the_demos_apis_start_on_127_0_0_1_and_stop_with_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ports = {name: free_port() for name in demo.FAKES}
    monkeypatch.setattr(demo, "FAKE_PORTS", ports)
    with REAL_FAKES():
        payment = httpx.get(f"http://127.0.0.1:{ports['payments.py']}/payments/none", timeout=5)
        door = httpx.get(f"http://127.0.0.1:{ports['door_controller.py']}/openapi.json", timeout=5)
        assert payment.status_code == 404 and door.status_code == 200
    for port in ports.values():
        demo_setup.need_free(port, "a test")  # stopped: the port is free again


def test_a_port_in_use_is_one_line_before_anything_starts(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    served: list[Any] = []
    monkeypatch.setattr(cli.uvicorn, "run", lambda app, **kwargs: served.append(app))
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        result = CliRunner().invoke(cli.app, ["demo", "--port", str(port)])
        assert result.exit_code != 0 and served == []
        assert str(result.exception) == (
            f"port {port} on 127.0.0.1 is in use, and owl demo needs it for the web app; "
            "is another owl demo running?"
        )
        monkeypatch.setattr(demo, "FAKE_PORTS", {**demo.FAKE_PORTS, "payments.py": port})
        with pytest.raises(ConfigError, match=f"port {port} .* for its payments API"), REAL_FAKES():
            pass


def test_owl_help_names_the_demo() -> None:
    result = CliRunner().invoke(cli.app, ["--help"])
    assert "demo" in result.output
    assert "Try ProbeOwl on invented data bundled with it" in result.output
