# Author: @SaadZarook
"""The demo's exit check (#269): owl demo, as installed from the wheel, to its first result.

A person installs ProbeOwl, runs owl demo, opens its address and presses Validate. This is that
path without the browser: the address serves the web app, the demo says what it is, and the three
things it offers to try read as the examples do on the real test databases. It needs only what
the wheel installs, so the wheel check runs it with the installed tool's own Python.

    python ci/demo_exit_check.py http://127.0.0.1:7879
"""

import sys
import time
from typing import Any

import httpx

REASON = {"reason": "proactive_check"}
FIRST = "The ledger has exactly one double entry"
# The demo's invented visitor, found by an email address: PII, so its run is stored masked.
EMAIL = "contractor.one@example.com"


def fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def finished(api: httpx.Client, application: str, probe: str, value: str, **more: Any) -> Any:
    """Start a run in UAT and wait for it."""
    body = {"application": application, "environment": "uat", "probe": probe, "value": value}
    started = api.post("/api/runs", json=body | {"investigation": REASON} | more)
    if started.status_code != 202:
        fail(f"{value} did not start: {started.status_code} {started.text}")
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        run = api.get(f"/api/runs/{started.json()['id']}").json()
        if run["status"] != "running":
            return run
        time.sleep(0.2)
    fail(f"the run on {value} did not finish within 60 s")
    return None


def outcomes(run: Any) -> dict[str, str]:
    return {loc["location"]: loc["outcome"] for loc in run["locations"]}


def failed(run: Any) -> list[str]:
    return [e["title"] for e in run["expectations"] if e["result"] == "fail"]


def rows(run: Any, location: str) -> list[dict[str, Any]]:
    [found] = [loc for loc in run["locations"] if loc["location"] == location]
    return list(found["evidence"]["rows"])


def search(api: httpx.Client, q: str) -> dict[str, list[dict[str, Any]]]:
    """What search finds for q in every application, by kind."""
    response = api.get("/api/search", params={"q": q})
    if response.status_code != 200:
        fail(f"search for {q!r}: {response.status_code} {response.text}")
    return {group["kind"]: group["items"] for group in response.json()["groups"]}


def searched(api: httpx.Client) -> None:
    """Search finds a name that is nearly right (#288), and never a masked value."""
    near = {
        "leger": ("location", "topup.ledger"),  # a letter missing
        "top up": ("entity", "topup"),  # a space where the title has a hyphen
        "wallet top": ("runbook", "topup_not_credited"),  # two words, out of order
    }
    for q, (kind, wanted) in near.items():
        ids = [item["id"] for item in search(api, q).get(kind, [])]
        if wanted not in ids:
            fail(f"search for {q!r} should find the {kind} {wanted}: {ids}")

    by_email = finished(api, "demo_card_access", "visitor_cards", EMAIL)
    if by_email["status"] == "error":
        fail(f"the visitor should be found by email: {by_email}")
    [shown] = search(api, by_email["id"]).get("run", [None])
    if shown is None or shown["title"] != "[masked]":
        fail(f"the run started by an email should be found by its id, masked: {shown}")
    for q in [
        EMAIL,
        "contractor.one@exmaple.com",  # two letters swapped
        "contractor.one@example.co",  # one missing
        "contractor one example com",  # respelled
        "example.com contractor.one",  # reordered
        "maksed",
    ]:
        found = search(api, q)
        if "run" in found or EMAIL in str(found):
            fail(f"search for {q!r} should find no run, and hold no email: {found}")


def picked(api: httpx.Client) -> None:
    """Pick a recent one lists the demo's records: recent top-ups, and visitors by their key."""

    def listed(application: str, entity: str) -> Any:
        url = f"/api/applications/{application}/entities/{entity}/recent-subjects"
        response = api.post(url, json={"environment": "uat", "investigation": REASON})
        if response.status_code != 200:
            fail(f"recent {entity}s should be listed: {response.status_code} {response.text}")
        return response.json()

    # The demo's copy dates its rows from the moment it started (#315), so the last 7 days hold
    # every top-up, the planted ones among them.
    topups = listed("demo_wallet", "topup")
    if topups["window"] != "7d" or not {"tp_91f2c7", "tp_93b001", "tp_91f2b9"} <= set(
        topups["subjects"]
    ):
        fail(f"the demo's top-ups should be recent: {topups['window']} {topups['subjects']}")
    # The visitors have no time column: listed by their key, its index read in order under the
    # row cap, which the plan check accepts (#310).
    visitors = listed("demo_card_access", "visitor")
    guards = visitors["evidence"]["guards"]
    if "VP00012931" not in visitors["subjects"] or not any(
        guard.endswith("read in order and stopped after 11 rows") for guard in guards
    ):
        fail(f"the demo's visitors should be listed by their key: {visitors['subjects']} {guards}")
    for found in (topups, visitors):
        if any(len(row) != 1 for row in found["evidence"]["rows"]):
            fail(f"a listing reads the ID and no other column: {found['evidence']['rows']}")
    actions = [e["action"] for e in api.get("/api/audit").json()["events"]]
    if actions.count("sample_listed") != 2:
        fail(f"each listing should be audited once: {actions}")


def main(base: str) -> None:
    api = httpx.Client(base_url=base, headers={"X-ProbeOwl-Request": "1"}, timeout=60)

    print("== its address serves the web app, and it says it is the demo")
    page = api.get("/")
    if page.status_code != 200 or "<title>ProbeOwl" not in page.text:
        fail(f"the first page: {page.status_code}")
    setup = api.get("/api/setup").json()
    if setup.get("demo") is not True or setup["store"]["dialect"] != "sqlite":
        fail(f"owl demo should say it is the demo, on its own SQLite store: {setup}")
    titles = {a["name"]: a["title"] for a in api.get("/api/applications").json()}
    if titles != {"demo_card_access": "Demo: Card access", "demo_wallet": "Demo: Wallet"}:
        fail(f"the demo's two applications: {titles}")

    print("== the first result: the top-up the address opens on fails on the ledger")
    first = finished(api, "demo_wallet", "topup_completed", "tp_91f2c7")
    if first["status"] != "failed" or failed(first) != [FIRST]:
        fail(f"tp_91f2c7 should fail on '{FIRST}' alone: {first['status']} {failed(first)}")
    if outcomes(first)["ledger"] != "missing":
        fail(f"its ledger should be Missing: {outcomes(first)}")
    record = rows(first, "record")[0]
    if record["amount"] != "500.00" or record["customer_email"] != "[masked]":
        fail(f"its amount should read 500.00 and its email be masked: {record}")

    print("== the second thing to try: no link to the ledger, so the ledger is Blocked")
    second = finished(api, "demo_wallet", "topup_completed", "tp_93b001")
    if second["status"] != "failed" or outcomes(second)["ledger"] != "blocked":
        fail(f"tp_93b001's ledger should be Blocked: {second['status']} {outcomes(second)}")

    print("== the third: the visitor's three cards, a different problem with each")
    third = finished(api, "demo_card_access", "visitor_cards", "VP00012931")
    if len(failed(third)) != 3 or set(outcomes(third).values()) != {"found"}:
        fail(f"VP00012931 should give three issues: {failed(third)} {outcomes(third)}")

    print("== the healthy top-up passes")
    healthy = finished(api, "demo_wallet", "topup_completed", "tp_91f2b9")
    if healthy["status"] != "passed":
        fail(f"tp_91f2b9 should pass: {healthy['status']} {failed(healthy)}")

    print("== search finds a name that is nearly right, and never a masked value")
    searched(api)

    print("== Pick a recent one lists recent top-ups, and visitors by their key")
    picked(api)

    print("== Production in the demo asks for a reference")
    refused = api.post(
        "/api/runs",
        json={
            "application": "demo_wallet",
            "environment": "prod",
            "probe": "topup_completed",
            "value": "tp_91f2c7",
            "investigation": REASON,
        },
    )
    if refused.status_code != 422:
        fail(f"Production with no reference should be refused: {refused.status_code}")

    print("== nothing can be added to it")
    binding = {"host": "db.example", "port": 1433, "database": "wallet", "user": "ro"}
    connector = {"type": "sqlserver", "environment": "uat", "binding": binding}
    added = api.put("/api/applications/demo_wallet/connectors/mine_db", json=connector)
    if added.status_code != 409 or "the demo reads only the data bundled" not in added.text:
        fail(f"a new connector should be refused with the demo's reason: {added.text}")

    print("== the runs are in the demo's audit")
    actions = {e["action"] for e in api.get("/api/audit").json()["events"]}
    if not {"run_started", "run_finished"} <= actions:
        fail(f"the audit should hold the runs: {sorted(actions)}")
    print("The demo's exit check passed")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:7879")
