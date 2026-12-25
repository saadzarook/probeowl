# Author: @SaadZarook
"""Build the demo's two applications from examples/ (docs/owl-demo.md, Clearly a demo).

    cd backend && uv run python ../dev/demo/build_config.py [out]

Copies examples/wallet and examples/card-access into dev/demo/config, which is committed and
goes in the wheel as probeowl/demo/config, changing only what the demo must: each application's
name and title, Production's label, the fake APIs' ports, and the few lines of SQL that SQLite
spells another way. The SQL connector files are left out: the demo's are made in code, and no file can
define one. backend/tests/test_demo_config.py fails when the committed folder and the examples
disagree, so the two cannot drift.

A runbook's read query that the demo spells another way gets the hash of what the demo runs in
its reviewed block: without it the step would be copy only, "its SQL changed after it was
reviewed". Its reviewer becomes "demo (adapted from the example)": the example's reviewer never
read the SQLite form.

Every change below must find its text. An example that no longer holds it stops the build.
"""

import shutil
import sys
from pathlib import Path

import yaml

from probeowl.model.runbook import sql_sha256

REPO = Path(__file__).resolve().parents[2]
EXAMPLES = REPO / "examples"
OUT = REPO / "dev" / "demo" / "config"

_PRODUCTION = ("prod: { title: Production,", "prod: { title: Production (demo),")
# example folder -> (the demo's application, files left out, file -> its changes)
APPLICATIONS: dict[str, tuple[str, tuple[str, ...], dict[str, tuple[tuple[str, str], ...]]]] = {
    "wallet": (
        "demo_wallet",
        ("connectors/wallet_db.yaml", "connectors/ledger_db.yaml"),
        {
            "application.yaml": (
                ("application: wallet\n", "application: demo_wallet\n"),
                ("title: Wallet\n", 'title: "Demo: Wallet"\n'),
                _PRODUCTION,
            ),
            "catalog.yaml": (("catalog: wallet\n", "catalog: demo_wallet\n"),),
            "connectors/checkout_api.yaml": (("127.0.0.1:8081", "127.0.0.1:7881"),),
            "entities/topup.yaml": (
                ("DATEADD(day, -7, :created_at)", "datetime(:created_at, '-7 days')"),
            ),
            "runbooks/topup_not_credited.yaml": (
                ("application: wallet\n", "application: demo_wallet\n"),
                ("SELECT TOP (20) id,", "SELECT id,"),
            ),
        },
    ),
    "card-access": (
        "demo_card_access",
        ("connectors/access_db.yaml",),
        {
            "application.yaml": (
                ("application: card_access\n", "application: demo_card_access\n"),
                ("title: Card access\n", 'title: "Demo: Card access"\n'),
                _PRODUCTION,
            ),
            "catalog.yaml": (("catalog: card_access\n", "catalog: demo_card_access\n"),),
            "connectors/door_controller_api.yaml": (("127.0.0.1:8082", "127.0.0.1:7882"),),
        },
    ),
}


# Who the demo names as the reviewer of a query it changed. The example's reviewer read the
# example's SQL, not SQLite's form of it, so the demo does not credit them with it.
DEMO_REVIEWER = "demo (adapted from the example)"


def reviewed_as_changed(example: str, changed: str) -> str:
    """A runbook with each changed read query reviewed as the demo runs it, by DEMO_REVIEWER."""
    before = yaml.safe_load(example)["steps"]
    for was, now in zip(before, yaml.safe_load(changed)["steps"], strict=True):
        reviewed = was.get("reviewed")
        if reviewed is None or was["sql"] == now["sql"]:
            continue
        if reviewed["sql_sha256"] != sql_sha256(was["sql"]):
            raise SystemExit(f"the example's step {was['id']} is not reviewed as it stands")
        # The reviewer's line is the last "by:" above this step's hash.
        head, hash_, tail = changed.partition(reviewed["sql_sha256"])
        by = f"by: {reviewed['by']}\n"
        at = head.rfind(by)
        if not hash_ or at < 0:
            raise SystemExit(f"the example's step {was['id']} has no reviewer line to change")
        head = head[:at] + f"by: {DEMO_REVIEWER}\n" + head[at + len(by) :]
        changed = head + sql_sha256(now["sql"]) + tail
    return changed


def build(out: Path) -> None:
    """Write the demo's config folder to out, replacing what is there."""
    if out.exists():
        shutil.rmtree(out)
    for example, (application, left_out, changes) in APPLICATIONS.items():
        source = EXAMPLES / example
        files = {p.relative_to(source).as_posix() for p in source.rglob("*.yaml")}
        unknown = (set(left_out) | set(changes)) - files
        if unknown:
            raise SystemExit(f"examples/{example} has no {sorted(unknown)[0]}")
        for name in sorted(files - set(left_out)):
            original = text = (source / name).read_text(encoding="utf-8")
            for old, new in changes.get(name, ()):
                if old not in text:
                    raise SystemExit(f"examples/{example}/{name} no longer holds: {old.strip()}")
                text = text.replace(old, new)
            if name.startswith("runbooks/"):
                text = reviewed_as_changed(original, text)
            target = out / application / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    build(target)
    print(f"Built the demo's applications in {target}", file=sys.stderr)
