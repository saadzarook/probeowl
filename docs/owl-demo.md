# owl demo: a first result in five minutes

This note records phase 0 of `owl demo` (#222), which was design only, with the decisions taken on
23 Dec 2026, which are also in [decisions.md](decisions.md). `owl demo` ships as **0.3.2**, before
0.4's blocks, whose own note is [v0.4.md](v0.4.md). What ProbeOwl does and why is in
[design.md](design.md).

## Why

Trying ProbeOwl today takes a database, a read-only login and a real ID. The guide's examples need
a source checkout, Node.js, bash, and Docker or databases installed by hand. The review of 0.3.0
measured it: on the wheel from PyPI, "install to a first result with no database of one's own" is
not possible at all, because the wheel carries no example and no data
([dev/measure/results/v0.3.1.md](../dev/measure/results/v0.3.1.md)).

**The goal:** someone who has run `uv tool install probeowl` sees a real result in five minutes,
with no clone, no Docker and no test databases. **The measure:** at most 10 actions from install to
the first result, counted as `dev/measure` counts.

## What a person does

```
uv tool install probeowl
owl demo
```

`owl demo` prints its address and what it is, as `owl serve` does. That address opens on Validate
in UAT, with the demo's top-up probe chosen and the planted ID `tp_91f2c7` filled in. One press of
**Validate** gives a Failed result that explains itself: "The ledger has exactly one double
entry", the rows, the evidence.

| Step | Actions |
| --- | ---: |
| `uv tool install probeowl` | 1 |
| `uv tool update-shell`, on a machine that needs it | 1 |
| `owl demo` | 1 |
| Open the address it prints | 1 |
| Validate | 1 |
| **Total** | **5** |

From there the demo is the whole product on the two examples: Inspect on the visitor's cards, the
healthy comparison, Runs, the Audit, the entity graph, and from 0.4 blocks and probe by example.
A short list on the first screen names three things to try, each a planted fault.

## The data

ProbeOwl reads SQL Server, Oracle and MariaDB, and REST APIs. None of the three database servers
can be carried in a wheel.

| Option | For | Against |
| --- | --- | --- |
| **A. A demo-only connector on SQLite,** which Python already carries, reading one bundled file opened read-only | Real queries, really run: the statement guard, row caps, masking, the plan check and the audit all work on them. About 50 KB of data | A fourth dialect for the guards, used by nothing else; the two examples' queries kept in a third form |
| B. Canned results: a connector that returns stored rows for known queries | No new dialect | Nothing is really read, so the demo shows a recording, and a probe the person edits returns nothing |
| C. Docker or a hosted demo | Real servers | Not "no Docker"; a hosted demo is a service to run and secure, and ProbeOwl runs on your machine |

**Decided: A, a demo-only SQLite connector.** B fails the moment a person changes a check, which
is what 0.4 invites them to do. Its rules:

- **It opens only the demo's own copy of the bundled data, read-only** (`mode=ro`), at a fixed
  path, and never another file (#315). Only `owl demo`'s own setup writes, and only that one
  file: at each start it makes a fresh copy of the bundled demo data in the demo's own folder,
  from the bundled file after checking its checksum, with every date moved by the same amount so
  that the newest record is minutes old. Nothing a person configures can point the connector
  elsewhere: it has no host, database or file field. The bundled file never changes.
- **The same guards, masking and audit** as every connector, as the next section lists.
- **Never offered in Add connection, and never accepted in a person's config.** It is not a
  `type` in the connector schema, so a connector file that names it is refused like any unknown
  type, and no contract changes.

The file and what stands beside it:

- **The file** holds the two examples' tables with their planted cases: the top-up with no ledger
  entries, the one whose ledger link is empty, and the visitor with three card issues. Every value
  is invented. It has columns marked as PII, such as `customer_email`, so masking shows.
- **Built from the same seed** as the test databases, by a script in `dev/`, at wheel build. A
  test fails if the bundled file and the seed disagree.
- **Read-only twice:** the file is opened read-only, and every statement still goes through the
  statement guard.
- **The two REST APIs** of the examples, the payment provider and the door controller, are the
  fakes in `dev/fakes`, carried in the wheel and started by `owl demo` on `127.0.0.1` on ports of
  their own and stopped with it.

## The same guards

The demo must show what Production would, so nothing is switched off for it.

| Guard | In the demo |
| --- | --- |
| Statement guard: a single `SELECT`, parameters bound, the row cap | The same code, with SQLite's dialect rules |
| Row ceiling, fan-out caps, run limits | The same |
| Masking in the runner | The same, on the invented PII columns |
| Save checks, the plan check | The same; the plan check reads SQLite's query plan |
| Audit, the investigation record | The same, in the demo's own store |
| Kill switches, the circuit breaker | The same; the demo's list of things to try includes a kill switch |
| REST guards: the base URL, the rate budget, exposed fields only | The same, against the fakes |

**What a bundled file cannot show,** said plainly on the demo's first screen and in the guide:

- a read-only **login**: the file is read-only, but there is no database account;
- the **role** of a replica, and a result marked Stale by replica lag;
- **lock** timeouts and never waiting on a writer: nothing writes to the file;
- **TLS** and certificate trust;
- a statement **timeout** enforced by the server.

SQLite's dialect rules would be a change in `backend/probeowl/guards/`, so they need a
maintainer's approval, with guard tests by attack as the other three dialects have.

## Clearly a demo

Nothing in the demo can be taken for a probed system, and nothing real can point at it.

- **A banner on every screen:** "Demo: invented data bundled with ProbeOwl. Nothing here is your
  system." It is a banner of its own, not Production's red.
- **Its own folder:** `~/.probeowl/demo/`, with its own config and its own SQLite store. `owl demo`
  never reads or writes the default folder or a `--config` folder, and `owl serve` never loads the
  demo's.
- **Its own port,** so it runs beside a real `owl serve`.
- **No password and no keychain entry.**
- **The demo connector exists only inside `owl demo`,** as decided above: no connector file can
  name it. Add connection is switched off in the demo, with the reason shown.
- **Applications named for what they are:** "Demo: Wallet" and "Demo: Card access".
- **Reset:** `owl demo --reset` deletes the demo folder and starts again. A person's edits to the
  demo's probes are kept until then.

**Decided: UAT and Production, the Production one labelled "Production (demo)".** Both read the
bundled file. In it the reason and the reference are asked, the red banner shows and lookups in
the entity graph wait for Check sample, as in any Production: those rules are what a team lead or
a security reviewer comes to see. The demo banner stands above Production's on every screen, and
the demo opens in UAT, so the first result needs no reason.

## The way in

- **`owl demo`,** as above. It is in `owl --help`'s first lines and on the guide's first page.
- **On first-run setup,** beside "Create your application": "Or try the demo first", which says to
  run `owl demo` and why it is a separate command (its own folder, port and store).
- **The landing page's** Get started gains the two commands above the three it has.

## Cost

- **Wheel size:** about 50 KB of data and the two fakes, on a wheel of 2.5 MB.
- **What each release must keep working:**
  - a fourth exit check: `owl demo` to the first result, and the three planted faults read as the
    examples' do;
  - the wheel check runs `owl demo` on the installed wheel;
  - the demo's dialect in the guard tests;
  - the bundled file against the seed.
- **A third form of the examples:** the queries in `examples/` are written for SQL Server, Oracle
  and MariaDB. The demo's are the same probes with SQLite's forms of `TOP` and date arithmetic. A
  test holds the two sets to the same locations, expectations and titles.

## The measure

`dev/measure` gains `owl_demo.sh`: on the release wheel, cold, the actions and machine seconds
from `uv tool install` to the first result on screen, and whether that result reads alone, as
`readable_result.sh` judges it. The target is at most 10 actions; the path above is 5. The
baseline is recorded: not possible on 0.3.0 or 0.3.1.

## Plan

**0.3.2, before 0.4's phase (c).** One issue and one PR each, all on develop:

| PR | What | Days |
| --- | --- | ---: |
| 1 | #155: the wheel is the same file on any day, with its CI check (workflow; needs approval) | 1 |
| 2 | SQLite's dialect rules and their guard tests (guards; needs approval) | 2 |
| 3 | The demo connector: the bundled file only, read-only; the file from the seed; the fakes started with it | 3 |
| 4 | `owl demo`: its folder, port, store, banner, `--reset`; Add connection off | 2.5 |
| 5 | The demo's two applications, with UAT and "Production (demo)", held to `examples/` by a test | 1.5 |
| 6 | The exit check (workflow; needs approval), the wheel check, `dev/measure/owl_demo.sh`, the guide and landing page | 2 |
| | **Total** | **12** |

## Decisions

Taken by the maintainer on 23 Dec 2026, and recorded in [decisions.md](decisions.md):

1. **The data is a demo-only SQLite connector.** It opens only the demo's own copy of the
   bundled data, read-only, at a fixed path (as decided again on 31 Dec 2026, #315: before, the
   bundled file itself); the same guards, masking and audit; never offered in Add connection or
   accepted in a person's config.
2. **UAT and Production,** the Production one labelled "Production (demo)", with the reason,
   reference and banner as usual.
3. **`owl demo` ships first, as 0.3.2,** before 0.4's blocks.
4. **Demo** joins the glossary in `AGENTS.md`.
