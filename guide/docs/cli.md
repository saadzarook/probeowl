# CLI reference

`owl` is ProbeOwl's command line, installed with `uv tool install probeowl`. From a source
checkout, run it as `uv run owl ...` in `backend/`.

`owl serve` is ProbeOwl itself: it loads the config folder, holds the guards and runs every probe.
`owl validate`, `owl inspect`, `owl catalog import`, `owl kill` and `owl reload` are its clients,
like the web app, so a run from the command line is checked, limited and audited exactly like one from the
browser. Start `owl serve` first. They find it at `$PROBEOWL_SERVER`, else
`http://127.0.0.1:7878`, or wherever `--server` says. They take no `--config`.

`owl init`, `owl connector add`, `owl check`, `owl store` and `owl runbook hash` read the config
folder or the store themselves, and need nothing running.

| Command | What it does | Needs running |
| --- | --- | --- |
| `owl init` | Writes a config folder for a first application and connector, step by step: first-run setup from a terminal | Nothing |
| `owl connector add` | Adds a connector to an application, or bindings for the environments one lacks | Nothing |
| `owl serve` | Serves ProbeOwl on 127.0.0.1: the web app at `/`, this guide at `/guide/`, the API under `/api` | Nothing: it creates the default store the first time |
| `owl check <folder>` | Checks every YAML file, the references between them, and every lookup | Nothing |
| `owl validate <entity> <value>` | Runs an entity's validate probe on one subject | `owl serve` |
| `owl inspect <value>` | Runs an inspect probe on a subject | `owl serve` |
| `owl catalog import <connector>` | Imports a SQL connector's schema: tables, columns, keys, indexes, row estimates; never data | `owl serve` |
| `owl kill on`, `off`, `list` | Turns kill switches on and off, and lists those on | `owl serve` |
| `owl reload` | Makes `owl serve` load its config folder again, without a restart | `owl serve` |
| `owl audit` | Lists the audit, newest first: who did what, where; filters, and `--json` | `owl serve` |
| `owl store init`, `upgrade` | Creates or upgrades ProbeOwl's own store | Nothing |
| `owl store ddl --dialect <name>` | Prints the SQL that creates the store, for a DBA to run | Nothing |
| `owl runbook hash <file>` | Prints each read query's `sql_sha256`, for its reviewed block | Nothing |

## Common options

| Option | On | Meaning |
| --- | --- | --- |
| `--env <name>` | validate, inspect, catalog import | The environment, such as `prod` or `uat`. Required |
| `--reason <reason>` | validate, inspect | Why: `incident`, `customer_complaint`, `deploy_verification`, `audit_or_compliance` or `proactive_check`. Required |
| `--reference <text>` | validate, inspect, kill | A Jira key, support case or change ID. Required in Production for runs |
| `--notes <text>` | validate, inspect | Free text, kept with the run |
| `--application <name>` | validate, inspect, catalog import, kill | Which application, when it isn't clear (required for catalog import) |
| `--probe <name>` | validate, inspect | Which probe, when the entity has several |
| `--server <url>` | every client | Where `owl serve` is. Default: `$PROBEOWL_SERVER`, else `http://127.0.0.1:7878` |
| `--timeout <seconds>` | validate, inspect | How long to follow the run (default 120) |
| `--url <url>` | serve, store | The store's SQLAlchemy URL. Default: `$PROBEOWL_STORE_URL`, else `~/.probeowl/store.db`. Use the variable for a URL with a password |

## `owl init`

Asks for the application, its environments and a first connector with a binding per environment,
then writes the folder and saves each password in your keychain. Then it offers to test the
connections, create the store and import the schema. The web app's first-run setup does the same
in the browser. See [Your first application](first-application.md#for-scripts-owl-init).

## `owl connector add`

```sh
owl connector add --config probeowl --application wallet
```

Adds a connector to an application, or, given an existing connector's id, bindings for the
environments it isn't bound in yet. It asks the same questions as `owl init`, with the connector's
existing binding as the defaults, and you choose which environments to bind. Each password goes to
your keychain, never to a file.

It writes one file: the new connector's, or the existing one with the new bindings added and its
comments kept. If the folder wouldn't load with that file, the change is undone and nothing is
saved, and the change is recorded in the audit. With no store at `~/.probeowl/store.db` it creates one first; a store named by `$PROBEOWL_STORE_URL` must already be at this release (`owl store init`). Then it offers to test the new bindings
and, for a SQL connector, to import its schema.

| Option | Default | Meaning |
| --- | --- | --- |
| `--config <folder>` | `$PROBEOWL_CONFIG`, else the current folder if it holds applications, else `./probeowl` | The config folder: the one `owl serve` was started with |
| `--application <name>` | Asked, when the folder holds several | The application to add to |

It works on a folder `owl serve` refuses because a probe needs a binding that isn't there, which
is how you add that binding. If others are still missing afterwards, it lists them. Then
`owl reload` loads the change into `owl serve`.

## `owl serve`

```sh
owl serve --config probeowl
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--config <folder>` | `$PROBEOWL_CONFIG`, else the current folder if it holds ProbeOwl applications (an `application.yaml` with `application:` and `environments:`), else `./probeowl`, or `~/probeowl` when the current folder is a system or program folder or can't be written to; created if missing, and printed with how to choose another | The applications to load |
| `--port <n>` | 7878 | The port on 127.0.0.1 |
| `--url <url>` | `$PROBEOWL_STORE_URL`, else `~/.probeowl/store.db`, created on a first run | The store |
| `--web-origin <url>` | `$PROBEOWL_WEB_ORIGINS` | Where else the web app is served from, on loopback only. Vite on 5173 and 4173 is always accepted. Repeat for several |
| `--log-file <path>` | `~/.probeowl/owl-serve.log` | The log, readable only by you |
| `--debug-driver-errors` | off | Log the drivers' raw error text, which can hold values from statements and personal data |

It refuses to start if the folder has errors (run `owl check` to see them all) or the store isn't
at this release (run `owl store upgrade`).

## `owl demo`

```sh
owl demo
owl demo --reset
```

Shows ProbeOwl on invented data it carries: two applications, with problems planted in them. It
needs no database, password or setup, and takes no `--config`. It serves on
<http://127.0.0.1:7879> (`--port` to change), beside `owl serve`, and keeps its own folder and
store in `~/.probeowl/demo`. It never reads `PROBEOWL_CONFIG`, `PROBEOWL_STORE_URL` or the
keychain. `--reset` deletes that folder and starts the demo again. See
[Try the demo](demo.md).

## `owl check`

```sh
owl check probeowl
owl check probeowl --no-connect
```

Checks the YAML against its schema, the references between files, and every lookup against the
save checks that need no database. For Production SQL bindings, it also asks whether the login can
read plans, and warns with the grant if not. `--no-connect` skips that. Exit code 1 when anything
is wrong.

## `owl validate` and `owl inspect`

```sh
owl validate topup tp_91f2c7 --env uat --reason incident
owl validate topup pay_7hq2m9 --env prod --reason customer_complaint --reference SUP-20931
owl inspect C204518 --env prod --reason customer_complaint --reference SUP-20931
```

Any identifier of the subject works: ProbeOwl recognises it by its pattern, or use `--identifier`
on `owl inspect`. The CLI prints each location as it's read, then each expectation, then the run's
status. Exit codes:

| Code | Meaning |
| --- | --- |
| 0 | Passed: everything evaluated held |
| 1 | A finding, Failed: an expectation didn't hold, or the subject or a record is absent |
| 2 | No finding, but not fully checked. **Not checked:** data couldn't be read (an Error, Stale data, a run that stopped). **Skipped:** a paused connector or a kill switch before any lookup. **Ambiguous:** the value matched several subjects, and nothing else ran. Or the run couldn't start: refused, or `owl serve` couldn't be reached or followed |

A 2 always prints why, on the run's last line: `Run …: skipped (ledger_db is paused: …)`,
`Run …: ambiguous (the value matches 2 subjects; nothing else ran)`, or
`Run …: not_checked (could not read ledger: error, timed out)`. A script can treat 1 as "look
at this flow" and 2 as "look at the reason, then run it again".

The run header names the probe by its title, then its id:
`Run 9305b99c-...: Top-up completed (wallet/topup_completed) on tp_91f2c7 in uat`.

An expectation with a [title](writing-probes.md#titles-say-what-a-rule-means) prints its title,
then its rule, then the rows a failed one is about:

```text
  fail At most one active card
       count(cards where status == 'active') <= 1  (2 <= 1)
       C204518
       C198220
  fail all(cards, controller.status == status)  (fails for C177031)
       C177031: active, revoked
```

A script that reads these lines: the rule of a titled expectation is on the line after its
result, and row lines are new in this release.

## `owl catalog import`

```sh
owl catalog import wallet_db --application wallet --env uat
```

Reads the schema, never data, and stores it. The Tables screen then suggests a label for each
table.

## `owl kill`

```sh
owl kill on --all --reason "replica on fire"
owl kill on --application wallet --reason "wallet incident"
owl kill on --application wallet --connector ledger_db --reason "ledger failover"
owl kill list
owl kill off --all --reason "resolved" --reference INC-1042
```

`--all` is the global switch, asked for by name. A connector switch covers that connector in every
environment. Turning one off leaves broader switches that are on in place. See
[Safety](safety.md#kill-switch).

## `owl reload`

```sh
owl reload
```

Makes `owl serve` read its config folder again and load it, as it does at start, so added or
changed connectors, bindings, entities and probes are loaded without a restart. It prints what it
loaded and which applications and connectors changed, and is recorded in the audit. The
**Reload configuration** button on the Connectors screen does the same. Screens already open in
the browser read again within about 15 seconds, or at their next request, and say so; a draft in
the Probe editor is kept and checked again against what was loaded.

If `owl serve` would refuse the folder at start, nothing changes and the first error is shown
(`owl check <folder>` lists them all). It's refused while a run is running. Kill switches stay as
they are. Plugins, the port, the store and the log file change only with a restart.

## `owl audit`

```sh
owl audit                                    # the 50 newest events
owl audit --actor s.khan --limit 200         # yours, and what an assistant did for you
owl audit --action run_started --application wallet --env prod
owl audit --action secret_saved --json       # one JSON array, for scripts
```

Lists the audit, newest first: when, who, the action, the application and environment, the run,
and the details. Each filter narrows the list by exact name. `--actor` finds what someone did,
and what an assistant did for them through `owl mcp` (`s.khan via MCP`). Details are masked by
today's PII rules, including values stored before an identifier became PII, and never show a host,
login or password. It changes nothing, and reading it isn't itself recorded. The **Audit** screen
shows the same.

## `owl mcp`

```sh
owl mcp --config probeowl                # for an AI assistant's app to start, on stdio
owl mcp --config probeowl --plan-checks  # check_draft also reads lookups' plans
```

ProbeOwl's drafting tools for an AI assistant: it drafts, you paste and reload. It runs on stdio
only, with no port, and writes nothing. See [Draft with an AI assistant](drafting-with-an-assistant.md).

## `owl store`

```sh
owl store init                                  # create, or upgrade to this release
owl store upgrade
owl store ddl --dialect postgresql > store.sql  # for a DBA: sqlite, postgresql, mssql, oracle, mariadb
owl store mask-pii probeowl                     # what it would mask in stored runs, and why
owl store mask-pii probeowl --apply             # mask them
```

`owl store mask-pii` masks, in runs already stored, what the folder's configuration masks today:
values stored before a key or an identifier was marked PII, before a release began masking them
(a masked key in a REST request, a REST field that isn't exposed), or before you marked a column.
Stored runs are masked as they are read either way; this masks them in the store itself.

Without `--apply` it only lists each run with what it would mask and the rule behind it, names
only and never a value:

```text
0f967610-c357-406d-bbff-28bfca8754ba:
  payment evidence: customer, id (REST fields not exposed, or listed in mask)
  expectations (a detail or a failing row shows a value masked now)
1 run to mask. Nothing written: run with --apply.
```

With `--apply` it writes them. **It is safe while `owl serve` and other people use the store:**
each run is masked in its own short transaction, with its audit event, so nothing is locked for
long, and stopping it half way leaves every run either masked or untouched. Running it again masks
only what is left. A run still running is left for its own session; run it again later. If the
store was used in the last few minutes it says so first: "other sessions are using this store;
masking is safe; their pages show the change after a reload".

`owl serve` says in one line, as it starts, when stored runs hold values the folder masks now,
with this command. It looks at the newest 200 runs, so a large store never slows it.

**The audit is never edited.** Every run, write and conclusion is recorded once and kept as it
was, so the record of who did what can be trusted. Nothing in ProbeOwl changes or deletes an audit
event, and `owl store mask-pii` is no exception. Audit events that hold a value it now
masks stay as they are, and it says how many there are. To remove them, delete the store outside
ProbeOwl: the SQLite file at `~/.probeowl/store.db`, or the tables in a server store, by its DBA.
Runs, kill switches and schema imports go with it, and `owl serve` starts a new one.

The store holds runs, the audit, schema imports and kill switches. It's never a probed database.
`owl serve` and `owl connector add` create the default SQLite store themselves the first time; a
store named by `--url` or `$PROBEOWL_STORE_URL` is never created for you, as a server database may
need a DBA.
SQLite on a network share loses writes when several people use it, so `owl store init` refuses
one: use a server database for a team store.

A store on SQL Server, Oracle or MariaDB needs nothing more. A store on PostgreSQL needs its
driver, which is an extra of the package:

```sh
uv tool install "probeowl[postgresql]"
export PROBEOWL_STORE_URL="postgresql+psycopg://<login>@<host>:5432/<database>"   # with its password
owl store init
```

Without it, `owl` stops with one line that names this command.

Keep a server store's password in `$PROBEOWL_STORE_URL`, never in `--url`, where it would sit in
your shell's history. `owl serve` and `owl store` warn about one there, without showing it, and
`owl mcp` refuses one, as it would end up in your assistant's config file.
