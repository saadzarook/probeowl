# Author: @SaadZarook
"""Can a result be read alone? One row per failed expectation of each planted fault (#218).

    readable_result.py <owl serve address> <probeowl version>

For each planted fault of the examples it starts the run a person would, reads the run the
result screen draws, and answers two questions of every failed expectation:

- In words: does it carry a title, what the rule means, or only the rule?
- The record's values: does it name the rows it is about, with the values the rule compared?
  (A count that found no record has none to name: its numbers, such as 0 == 2, count.)

A location that is Blocked is a finding too: its reason is its words and names the empty field.

A fault is read alone when every failed expectation answers yes to both. Before 0.3.1 a run
carried neither, so every answer is no. It reads only what owl serve answers, masked as ever.
"""

import sys
import time
from typing import Any

import httpx

# The examples' planted faults (dev/seed), as the exit checks run them: Production, with a reason.
FAULTS = [
    ("wallet", "topup_completed", "tp_91f2c7", "captured, but no ledger entries"),
    ("wallet", "topup_completed", "tp_93b001", "succeeded, but ledger_txn_id is empty"),
    ("card_access", "visitor_cards", "C204518", "a visitor's three card issues"),
]
INVESTIGATION = {"reason": "customer_complaint", "reference": "SUP-20931"}


def run_of(api: httpx.Client, application: str, probe: str, value: str) -> dict[str, Any]:
    """Start a run as owl validate does, and return it once it has finished."""
    body = {"application": application, "environment": "prod", "probe": probe, "value": value}
    started = api.post("/api/runs", json=body | {"investigation": INVESTIGATION})
    if started.status_code != 202:
        sys.exit(f"{probe} on {value} was refused: HTTP {started.status_code} {started.text}")
    for _ in range(120):
        run: dict[str, Any] = api.get(f"/api/runs/{started.json()['id']}").json()
        if run.get("status") != "running":
            return run
        time.sleep(0.5)
    sys.exit(f"{probe} on {value} did not finish in a minute")


def failed(run: dict[str, Any]) -> list[dict[str, Any]]:
    """The run's failed expectations."""
    return [e for e in run.get("expectations") or [] if e.get("result") == "fail"]


def has_values(expectation: dict[str, Any]) -> bool:
    """Whether it names at least one row, by a label or by the values the rule compared.

    A count that found no record has none to name: there its detail, such as 0 == 2, is the
    value, and it counts.
    """
    rows = expectation.get("rows") or []
    counted_none = str(expectation.get("detail") or "").startswith("0 ")
    if str(expectation.get("expectation", "")).startswith("count(") and counted_none:
        return True
    return any(r.get("label") or r.get("left") or r.get("right") for r in rows)


def yes(value: bool) -> str:
    return "yes" if value else "no"


def main() -> int:
    """Print the table."""
    address, version = sys.argv[1], sys.argv[2]
    lines = [
        f"## Can a result be read alone? ProbeOwl {version}",
        "",
        "| Planted fault | What failed | In words | The record's values |",
        "| --- | --- | --- | --- |",
    ]
    alone = 0
    with httpx.Client(base_url=address, headers={"X-ProbeOwl-Request": "1"}) as api:
        for application, probe, value, what in FAULTS:
            run = run_of(api, application, probe, value)
            fault = f"`{value}`: {what}"
            # A fault can also show as a location that could not be read, such as Blocked by a
            # missing link: its reason is the words, and it names the field that is empty.
            stopped = [x for x in run.get("locations") or [] if x.get("outcome") == "blocked"]
            answers = [(bool(e.get("title")), has_values(e)) for e in failed(run)]
            answers += [(bool(x.get("reason")), bool(x.get("reason"))) for x in stopped]
            names = [e.get("title") or f"`{e.get('expectation')}`" for e in failed(run)]
            names += [f"{x.get('title') or x.get('location')}: Blocked" for x in stopped]
            if not answers:
                sys.exit(
                    f"{probe} on {value} ended {run.get('status')} with nothing failed or "
                    "Blocked: is the data seeded, and is every database awake?"
                )
            alone += all(words and values for words, values in answers)
            for name, (words, values) in zip(names, answers, strict=True):
                lines.append(f"| {fault} | {name} | {yes(words)} | {yes(values)} |")
    lines += ["", f"**Read alone: {alone} of {len(FAULTS)} planted faults.**"]
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
