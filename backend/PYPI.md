<!-- Author: @SaadZarook -->
# ProbeOwl

Validate production data across databases and APIs, safely.

When a payment is captured but never reaches the ledger, or a visitor's card is active in one
system and revoked in another, someone opens a SQL client, a provider dashboard and a log search
to find out. ProbeOwl turns that into a check you run by ID: it looks the record up in every
system it touches, checks each one is in the state you expect, and shows the evidence behind
every answer.

```text
$ owl validate topup tp_91f2c7 --env prod --reason incident --reference INC-1042
Run d0331681-…: wallet/topup_completed on tp_91f2c7 in prod
  record           Found
  webhook          Found
  ledger           Missing - replica lag unknown, the record may not have arrived yet
  payment          Found
  pass The provider charged the top-up's amount
       payment.amount == record.amount
  fail The ledger has exactly one double entry
       count(ledger) == 2  (0 == 2)  - reads a Missing record that may not have arrived yet: replica lag unknown
  …
Run d0331681-…: failed - replica lag unknown: 1 Missing result may not have arrived yet
```

> **Status: pre-release (v0.x).** ProbeOwl works end to end on test databases. It is not yet
> verified for production use; see the
> [roadmap](https://saadzarook.github.io/probeowl/#roadmap).

## Try it in five minutes

You need [uv](https://docs.astral.sh/uv/). Nothing else: no clone, no Docker, no database.

```sh
uv tool install probeowl
uv tool update-shell    # once: puts owl on your PATH; then open a new terminal
owl demo                # ProbeOwl on invented data; open the address it prints
```

`owl demo` serves the whole product on `http://127.0.0.1:7879`, on data that is invented and bundled with it, with problems
planted for you to find. It runs under the same guards, masking and audit as a real setup, in
its own folder and store, and it never reaches a system of yours.
[The demo, step by step](https://saadzarook.github.io/probeowl/guide/demo/).

## What it does

- **Inspect** a subject's current state, or **Validate** that a flow executed correctly, from
  the web app or the `owl` command, by any of the subject's IDs.
- Follows one record across **SQL Server, Oracle, MariaDB and REST APIs**: where it lives, how
  each location gets its key, one row or many.
- Shows the **evidence** for every outcome: the exact query, its parameters, the guards it ran
  under, and the result, with PII masked.
- **Build a check without writing one**: each check reads as a sentence of choices, and ProbeOwl
  proposes the checks that hold for the healthy records you give it.
- **Compares** a failing record with a known-good one, and suggests the **runbook** for what it
  found: reviewed read queries run, write queries are only ever copied for a change request.

<img src="https://saadzarook.github.io/probeowl/images/blocks-light.png" width="360"
     alt="ProbeOwl's probe editor: a check drawn as a sentence of choices, At most 1 of Cards where status is active, with its title and rule beneath.">

## Safe by construction

ProbeOwl holds read access to production, so it is built to be the most locked-down tool you
run:

- **Read only.** A probe is one `SELECT`, run exactly as written, with bound parameters.
  Anything else, including a comment the database would execute, is refused.
- **Bounded.** Row caps, statement and lock timeouts, no parallel query, a circuit breaker per
  connector, and kill switches globally, per application and per connector.
- **Masked.** PII is masked in every result, in evidence and in the store.
- **Audited.** Every run records who ran it, why (a reason, and a reference in Production) and
  what it returned.
- **Local.** It runs on your machine and listens only on `127.0.0.1`. Credentials stay in your
  system keychain, never in files.

## Set it up on your own systems

```sh
owl serve               # ProbeOwl and its web app on 127.0.0.1:7878
```

Run it in a new, empty folder. With no applications yet, it opens **Set up ProbeOwl**, which
walks you through an application, its environments and a first connection, then importing its
tables. Each password goes to your system keychain, never to a file.
[Getting started](https://saadzarook.github.io/probeowl/guide/getting-started/) goes through it
step by step, and the same guide is served offline by `owl serve`.

A team's store on PostgreSQL needs its driver: `uv tool install "probeowl[postgresql]"`.

## Links

- [Guide](https://saadzarook.github.io/probeowl/guide/), and
  [upgrading](https://saadzarook.github.io/probeowl/guide/upgrading/) from an earlier release
- [Changelog](https://github.com/saadzarook/probeowl/blob/v0.4.0/CHANGELOG.md)
- [Source and issues](https://github.com/saadzarook/probeowl)
- [Security policy](https://github.com/saadzarook/probeowl/blob/v0.4.0/SECURITY.md): how to
  report a vulnerability privately
- [Apache License 2.0](https://github.com/saadzarook/probeowl/blob/v0.4.0/LICENSE)
