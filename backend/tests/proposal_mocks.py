# Author: @SaadZarook
"""What the web mocks answer for probe by example: written by the backend, never by hand.

web/mocks/fixtures/proposals.json holds what POST …/proposals says for three healthy top-ups
of the wallet example, read through the tests' fake connectors. The run ids are example-1 to
example-3: the mocks put the ids they were asked about in their place. tests/test_proposals.py
fails when the file is out of date; to write it again: uv run python -m tests.proposal_mocks
"""

import json
import tempfile
import time
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

from probeowl.api.models import StartRun
from probeowl.model.check import load_applications
from probeowl.proposals import propose
from probeowl.runs import RunLimits, RunService
from probeowl.store.engine import StoreUrl, create_store_engine
from probeowl.store.migrate import upgrade
from tests.wallet_fakes import TOPUPS, Fake, ledger, payment, record, webhook

REPO = Path(__file__).resolve().parents[2]
MOCKS_PATH = REPO / "web" / "mocks" / "fixtures" / "proposals.json"

# Two more healthy top-ups beside the planted tp_91f2b9, invented for the examples.
EXAMPLES: dict[str, dict[str, Any]] = {
    "tp_aa0001": {
        "amount": Decimal("75.50"),
        "pay": "pay_aa0001",
        "txn": "lt_aa0001",
        "webhooks": 2,
        "ledger": 2,
    },
    "tp_aa0002": {
        "amount": Decimal("1200.00"),
        "pay": "pay_aa0002",
        "txn": "lt_aa0002",
        "webhooks": 1,
        "ledger": 2,
    },
}


def proposal_mocks() -> str:
    """The file's text: the proposals for the three healthy top-ups, with steady run ids."""
    applications = load_applications(REPO / "examples")

    def wallet_db(lookup: str, p: Mapping[str, object]) -> list[dict[str, Any]]:
        return webhook(lookup, p) if "provider_webhooks" in lookup else record(lookup, p)

    fakes = {"wallet_db": Fake(wallet_db), "checkout_api": Fake(payment), "ledger_db": Fake(ledger)}
    before = dict(TOPUPS)
    TOPUPS.update(EXAMPLES)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        store = create_store_engine(StoreUrl(f"sqlite:///{Path(folder) / 'store.db'}"))
        try:
            upgrade(store)
            service = RunService(
                applications,
                store,
                RunLimits(),
                lambda connector, environment: fakes.get(connector.connector),
                actor_name="s.khan",
            )
            runs = []
            for value in ("tp_91f2b9", *EXAMPLES):
                run_id = service.start(
                    StartRun.model_validate(
                        {
                            "application": "wallet",
                            "environment": "uat",
                            "probe": "topup_completed",
                            "value": value,
                            "investigation": {"reason": "proactive_check"},
                        }
                    )
                )
                while (run := service.get(run_id)).status == "running":
                    time.sleep(0.02)
                runs.append(run)
            app = applications["wallet"]
            found = propose(app, app.entities["topup"], runs).model_dump_json()
        finally:
            store.dispose()
            TOPUPS.clear()
            TOPUPS.update(before)
    for index, run in enumerate(runs, start=1):
        found = found.replace(run.id, f"example-{index}")
    return json.dumps(json.loads(found), indent=2) + "\n"


if __name__ == "__main__":
    MOCKS_PATH.write_text(proposal_mocks(), encoding="utf-8", newline="\n")
    print(MOCKS_PATH)
