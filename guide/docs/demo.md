# Try the demo

The quickest way to see ProbeOwl is the demo it carries. It needs no database, no password and no
setup:

```sh
uv tool install probeowl
uv tool update-shell
owl demo
```

`uv tool update-shell` adds uv's tool folder to your PATH, once per machine; open a new terminal
after it. `owl demo` prints its address, <http://127.0.0.1:7879>. Open it.

It opens on **Validate**, with a top-up's ID already filled in. Press **Validate**. The result is
Failed, and it says why: "The ledger has exactly one double entry". The top-up was charged, but
its entries never reached the ledger. Each location shows what was found there, and Evidence
shows the exact query behind it.

## What's in it

Two applications, with problems planted in their data on purpose:

- **Demo: Wallet**: top-ups, read from two databases and a payments API.
- **Demo: Card access**: visitors and their cards, read from a database and a door controller
  API.

Validate and Inspect list three things to try:

| Try | What it shows |
| --- | --- |
| Validate top-up `tp_91f2c7` | It was charged, but the ledger has no entries for it. |
| Validate top-up `tp_93b001` | It has no link to the ledger, so the ledger is Blocked. |
| Inspect visitor `VP00012931` | Three cards, and a different problem with each. |

From there it is the whole product on those two applications: the healthy comparison, Runs, the
Audit, the Knowledge base's runbook, the entity graph and the Probe editor. You can edit the
demo's probes and run them again. Each application has a UAT and a **Production (demo)**. In
Production (demo) ProbeOwl asks for a reason and a reference and shows its red banner, as it does
in any Production.

## It is clearly a demo

- Every screen says so: "Invented data bundled with ProbeOwl. Nothing here is your system."
- The data is one file inside ProbeOwl. Every name and email in it is invented. At each start
  `owl demo` writes a fresh copy of it into its own folder, with every date moved by the same
  amount so that the newest record is minutes old, and reads only that copy, opened read-only.
  The file inside ProbeOwl never changes.
- It keeps its own folder, `~/.probeowl/demo`, with its own store. It never reads or changes the
  config folder, store or keychain that `owl serve` uses, and it runs on its own port, so both can
  run at once.
- Nothing can be added to it. Add connection is off, and the API refuses a new connector or a
  password. Nothing real can point at the demo's data either: no connector file can name it.
- `owl demo --reset` deletes the demo's folder and starts it again, edits included.

The guards are the ones you get on your own systems: one `SELECT`, a row cap, a time limit,
masked personal data, and an audit of every run.

## What the demo can't show

A file on your machine is not a database server, so five things are missing:

- **A read-only login.** The file is opened read-only, but there is no database account.
- **A replica's role**, and a result marked Stale by replica lag.
- **Lock timeouts.** Nothing writes to the file, so no read ever waits.
- **TLS and certificate trust.** Nothing crosses a network.
- **A statement timeout held by a database server.** In the demo ProbeOwl stops the statement
  itself.

[Safety](safety.md) covers each of these on a real connection.

## Next: your own systems

Stop the demo with Ctrl-C and run `owl serve`. [Your first application](first-application.md)
sets it up in the browser: your application, its first connection, then an entity and a probe.
