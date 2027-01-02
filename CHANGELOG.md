# Changelog

All notable changes to ProbeOwl are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html). Before 1.0, minor versions follow the
roadmap milestones; patch versions may add features that don't break existing configs, APIs or
scripts.

## [Unreleased]

### Added

- **The PyPI page says what ProbeOwl is** (#340). The package's page had no description and
  almost no details. It now carries a description written for someone deciding whether to
  install it (`backend/PYPI.md`), links to the site, the guide, the source, the changelog, the
  issues and the security policy, and its classifiers and keywords. The release's wheel check
  runs `twine check --strict` and checks the page has each of them, with no email address.
- **Python 3.13, 3.14 and 3.15** (#341). ProbeOwl installs on 3.12 and later; the checks ran
  on 3.12 only. The backend suite and the release's wheel check, with the demo's exit check,
  now run on each of the three newer versions too, and the PyPI page lists a version only while
  its checks pass.

### Changed

- **The same answers on every Python** (#341). Python 3.13 renamed four HTTP statuses, so an
  error's `title` followed the interpreter: 422 was "Unprocessable Entity" on 3.12 and
  "Unprocessable Content" on 3.13 and later, which the contract did not say. The title and the
  contract now carry RFC 9110's names on every version: "Unprocessable Content" for 422 and
  "Content Too Large" for 413. A script that matches an error by its `title` should match its
  `status`. The descriptions of five `owl mcp` tools also lose the stray spaces Python 3.12
  left after each line break.
- **A password or token is a type that nothing can print** (#327). Inside ProbeOwl a connector's
  secret is held as a `Secret` from the moment it is read from the keychain or the environment
  until it is handed to a database driver, a request's header or the keychain. Its text in any
  form is `***`, so a traceback, a log line and an error message show `***` and never the
  value. It is revealed only inline, as an argument of the driver's connect, the request's
  headers or the keychain's write: never into a variable, nor into a string ProbeOwl builds.
  When a driver refuses a connection, what ProbeOwl raises carries none of the driver's frames,
  and the driver's own error has the password taken out if it echoed it. The API, the config
  files and the keychain entries are as they were.
- **The store's URL is a type that never prints its password** (#327). `PROBEOWL_STORE_URL` and
  `--url` are read into it where they enter, and a password in it, in the login or as a query
  parameter, shows as `***` however the URL is formatted. A `--url` that cannot be read and has
  a login in it now also says that a password given that way is in your shell history and
  should be changed, without repeating any of it; `owl mcp` says the same of an assistant's
  config, and never starts. A SQLite store whose folder does not exist is one line, not a
  traceback.
- **A socket error is "the connection was refused or could not be made" on every database**
  (#327). SQL Server and MariaDB raised the system's own error, which can name the host; they
  now give the fixed line Oracle already gave, and log only the error's type.
- **A REST API's rejected certificate and unknown host say so** (#327). Both read "the API did
  not answer", as a refused connection does. A rejected certificate now reads "the API's TLS
  certificate could not be verified", with what to do, and a host name that does not resolve
  reads "the API's host name could not be found; check the binding's URL". Verifying stays
  always on for a REST binding.
- **A store URL that cannot be read is one line** (#327). A `$PROBEOWL_STORE_URL` or `--url`
  that is not a URL, has a port that is no number, or names a database or driver ProbeOwl does
  not know used to end in a traceback. It now stops with one fixed line saying the form a store
  URL has. No error or log line about the store shows the password in its URL, and a fault's
  traceback never lists local variables.

## [0.4.0] - 2027-01-01

Build a check without writing one. The probe editor opens on **Blocks**: a check is a sentence
of choices, such as "At most 1 card is active", and its sentence is the title its result leads
with. **By example** reads two or three records you know are healthy and proposes the checks
that hold for all of them. **Pick a recent one** finds a real ID to start from. In the measured
newcomer path, the first check went from 52 typed characters to none.

This is phase (c) of No YAML required. The YAML is still there, one tab away, and a block is
only ever a view of the rule written in it.

### Upgrading from 0.3.3

- **Nothing to run.** This release has no store migration and no change to a config file.
- **`owl serve` started beside a team's folder now stops.** Run one level up from a folder that
  holds applications, it used to make an empty `./probeowl` and open first-run setup. It now
  exits with one line naming the `--config` to use, and creates nothing. A script that starts
  `owl serve` that way needs the `--config`.
- **The web app opens differently.** Its address opens Inspect or Validate, whichever the
  application has probes for, and the probe editor opens on Blocks; the YAML tab is beside it.
- **`owl demo` writes one more file,** `~/.probeowl/demo/data.db`: a fresh copy of its bundled
  data at each start, with the dates moved to now.
- **The API** gains four read-only routes (rules as trees and sentences, proposals, recent
  subjects) and removes nothing.

### Known issues

- **A lookup can be refused on a lock on a database seeded a moment before** (#318). SQL Server
  refuses at once any lookup that meets a lock, and two runs started together can meet one on a
  table's first read. By example names the example that couldn't be read and offers to read the
  examples again.
- **A run that stopped finishing** (#320): one run in 135 test attempts stopped finishing; since
  0.4 such a run always ends as Not checked, never left running.
- **Probe by example proposes nothing about a fan-out location** (#308), such as the door
  controller read once per card.
- **`within` and `before` are not blocks yet.** A rule that uses them shows as text in the
  Blocks tab, checked by the parser, and is edited there or in the YAML.

### Changed

- **A new probe's id and title are suggested** (#316) from its entity and kind, such as
  `topup_validate` and "Top-up checks", or `topup_inspect` and "Top-up overview". Type over them, or start with them.
- **The probe editor opens on Blocks** (#316). A probe's checks are read and built as sentences
  first; the YAML is the same text, one tab away, and Blocks is now the first tab. A probe whose
  YAML can't be read opens on YAML, where the fault is.
- **The web app opens where the probes are** (#219). ProbeOwl's address opens Inspect or Validate:
  the kind last run in the application, or the kind it has probes for. It no longer opens Inspect
  on an application with only Validate probes.
- **Search offers an ID only to a kind that has a probe** (#219), the one whose pattern it fits
  first. "Inspect this ID" is not offered where there is no Inspect probe.
- **Search says what an ID looks like** (#295). An ID that fits no probe's pattern is still offered
  to the kinds that have a probe, now with a line such as "topup_id looks like tp_ then 6
  lowercase letters or digits".
- **`owl serve` beside a team's folder names it, and creates nothing** (#220). Started one level
  up from a folder that holds applications, it no longer makes an empty `./probeowl` and opens
  first-run setup: it stops with the `--config` to use. A `probeowl` folder made by hand still
  starts a new setup there.

### Added

- **Pick a recent one** (#221). Beside Sample in the entity graph and beside the examples on By
  example, it lists up to 10 of an entity's newest IDs to choose from, so a sample no longer has
  to come from someone with a SQL client. It reads the ID and no other column, with one query
  ProbeOwl writes itself, through every guard a lookup has; its plan is read first, and a plan
  that shows no index lists nothing and says why. Nothing is read until it is pressed, in
  Production only with a reason and a reference, and each listing is a `sample_listed` audit
  event. It is not offered when the ID is PII. New route:
  `POST /api/applications/{application}/entities/{entity}/recent-subjects`.
- **The plan check accepts an index read in order under a row cap of at most 11** (#310). A
  listing of one table with no filter, in an order, is planned with its own cap; when the plan
  is that table's index read in order straight into the stop (SQL Server's Top, Oracle's COUNT
  STOPKEY, SQLite's LIMIT), it passes whatever the table's size, since the stop ends the read.
  On SQL Server and Oracle the cap is read from the plan itself. A sort, a filter, a second
  table or a larger cap is refused as before. So Pick a recent one now lists a table with no
  time column on every database.
- **Probe by example** (#307). The probe editor's By example tab reads 2 or 3 records you know are
  healthy, each by a test run with every guard, and proposes the checks that hold for them: the
  same value in two systems, how many records there are, and a status that takes one of a few
  values. A ticked proposal becomes a check titled with its sentence, and so a block. A masked
  field is never read and makes no proposal; it is listed by name only. New read-only route
  `POST /api/applications/{application}/proposals`, which starts no run and asks no connector
  anything.
  An example whose lookup failed is shown as "couldn't be read", with the location and the reason,
  never as "0 of 4 Found", and nothing is proposed from it (#318). The route says so itself
  (#323): such an example comes back with `not_read` set, the checks are proposed from the
  others, and the answer is 422 only when fewer than two could be read.
- **Blocks in the probe editor** (#300). The Blocks tab shows each expectation as a sentence of
  choices, such as "At most 1 card is active": how many, which location, which field and which
  comparison are chosen, and only a number or a value is typed. A block is a view of the rule in
  the YAML: changing one rewrites that rule's text and nothing else, so a rule written by hand
  keeps its text until its own block is edited. A rule no sentence covers stays text in the same
  list. Blocks move with Up and Down or Alt and the arrows, and are added and removed.
- **A block's sentence is its expectation's title, until edited** (#303). A check added or
  changed in Blocks gets its sentence as its title in the YAML, so a result leads with it with
  nothing typed. The title follows the block while it is still the sentence; a title a person
  wrote is kept. A rule nobody touches is not given one.
- **A block's value field offers the values a test run returned** (#301). After Run draft, the
  field for "status is …" offers the statuses that subject's rows held, from the run's masked
  rows. Typing another value stays possible, and a masked value is never offered.
- **A value seen is chosen by one press, and is offered before any test run** (#319). The values
  a field held are shown beside it as buttons: the 8 most common, and the rest behind More. A probe with no test run yet offers what the entity
  graph's last lookup of the sample read, for the same entity and environment; nothing new is
  looked up, and the lookup is kept only until the page is reloaded.
- **A rule's tree and its sentence, from the backend** (#298), for blocks in 0.4. Two read-only
  API routes: `POST /api/applications/{application}/rules/parse` reads rules' text as trees and
  sentences ("At most 1 card is active"), and `…/rules/format` writes a tree back as the rule's
  text. There is one grammar: the tree is the parser's own, and the web app has no parser.
  Neither route looks anything up.
- **Copy summary on a result** (#219): the result as plain text for a ticket, with each failed
  check, the rows it names and each location's outcome. It is built from the masked result, and
  holds no query or parameter.
- **A guide page, Join a team's setup** (#220): get the folder, start `owl serve` in it, the
  password prompt and the shared store.

<!-- v0.2 to v0.6 carry the four phases of No YAML required, one phase a release: v0.2 phase (a)
first-run setup and Add connection, v0.3 phase (b) the entity graph builder, v0.4 phase (c) blocks
and probe by example, v0.6 phase (d) New runbook. v0.5 carries no phase: setup in fewer steps
(#263). Templates are on the Backlog (#223).
See docs/implementation-plan.md, Releases. -->

### Fixed

- **The demo's records are recent** (#315). At each start `owl demo` writes a fresh copy of its
  bundled data into its own folder, with every date moved by the same amount so the newest
  record is minutes old, and its connector reads only that copy, read-only. Pick a recent one
  now lists the demo's top-ups, and its visitors by their key (#310). The bundled file is
  checked against its checksum first and never changes.
- **A run is never left running by a fault outside its lookups** (#320). A fault while closing a
  connection or storing the result was dropped without a word, and the run stayed "running". It
  is now stored as Not checked, "stopped by an unexpected error" with the exception's type, and
  one line is logged with that type: never the exception's own text, which can be a driver's.

## [0.3.3] - 2026-12-27

Search that finds it. Ctrl+K reads clearly, says what is here before you type, and finds a name
that is nearly right: `top up`, `wallet top` and `leger` each find what they mean. A run is still
matched only by what was typed, and a masked value matches nothing.

### Upgrading from 0.3.2

- **Nothing to run.** This release has no store migration, no change to a config file and no
  change to the CLI's output.

### Changed

- **Search (Ctrl+K) reads more clearly** (#285). The page behind it is dimmed and blurred, and the
  palette sits below the top bar. Before you type, nothing is selected and it lists recent items,
  this application's probes and entities, and under `owl demo` its three things to try. Scope is a
  switch, "This application · All". Every row says what it is, and the keys are shown. A row that
  creates or changes something is never selected by itself: Enter opens it only after an arrow key.
- **A pasted ID is offered first** (#285). Something shaped like an ID or an email address, with
  nothing stored under it, leads with "Inspect this ID" and "Validate this ID": filled in, never
  run. When nothing matches, search says where it looked, and offers every application and the
  guide.
- **Search finds a name that is nearly right** (#286). Spaces, hyphens and underscores no longer
  matter (`top up` finds Top-up), the words can come in any order (`wallet top` finds "Top-up
  captured but wallet not credited"), and a word of five or more letters can be one letter out
  (`leger` finds the ledger). A table is found by its label and a column by its role. The guide's
  pages are matched by their text as well as their titles, with the same rules for spacing and
  word order; a letter out is allowed in a page's title only, so `leger` doesn't list every page
  that mentions the ledger. A near match comes after every exact one. Runs are matched as before, by what was typed: a run's subject is never matched
  loosely, and a masked value still matches nothing.
- **The web app's packages are up to date** within their major versions (#289): CodeMirror, Radix,
  TanStack Query, the fonts, and the build and test tools.
- **The demo's exit check searches** (#290): on `owl demo` as the wheel installs it, a near match
  is found, and an email address a run was started by finds no run, however it is spelled.

### Fixed

- **"Inspect" and "Validate" from search fill the field on the screen you are already on** (#285).
  Chosen on Inspect itself, or Validate on Validate, the value was left out.
- **A guide page's title in search is shown as words.** A title written with code in it, such as
  the CLI page's "owl validate and owl inspect", showed its `<code>` markup.

## [0.3.2] - 2026-12-26

owl demo: try ProbeOwl in minutes, with no setup. `uv tool install probeowl`, then `owl demo`,
shows ProbeOwl on invented data it carries: no database, no password, no clone and no Docker.
From install to a first result is 5 actions, where before it could not be done without test
databases of your own (`dev/measure/results/v0.3.2.md`).

### Upgrading from 0.3.1

- **Nothing to run.** This release has no store migration, and `owl check` reads every file as
  0.3.1 did.
- **A query that writes a parameter as `$name` is now refused** when its probe or runbook is
  saved or run. Write it as `:name`.

### Added

- **`owl demo`.** It serves two applications, "Demo: Wallet" and "Demo: Card access", on
  <http://127.0.0.1:7879>. They are the two examples' entities, probes, runbook and planted
  faults, built from `examples/` so the two cannot drift, each with UAT and "Production (demo)".
  The address opens on Validate in UAT with the planted top-up `tp_91f2c7` and a reason filled
  in, so the first result is one press away, and Validate and Inspect list three things to try
  (#267, #268).
- **The demo is clearly a demo.** Every screen says "Demo: invented data bundled with ProbeOwl.
  Nothing here is your system", above Production's banner, with what a bundled file can't show.
  It keeps its own folder (`~/.probeowl/demo`), store, log and port, so it runs beside
  `owl serve` and never reads or changes the config folder, store or keychain that `owl serve`
  uses. Nothing can be added to it: Add connection is off on the screen, and the API refuses a
  new or changed connector, a new application and a saved password with one fixed reason. Its
  probes can still be edited; `owl demo --reset` deletes the folder and starts again.
  `owl serve` refuses the demo's folder (#267).
- **The demo's connector and its data.** The wheel carries one SQLite file of invented data,
  built from the seed of the test databases, and the two fake APIs of the examples. The
  connector opens that file and no other, read-only, and no connector file can name it. Amounts
  are exact decimals (`500.00`), as a real system's read (#266, #268).
- **SQLite's guard rules,** for the demo's connector alone. The statement guard is the one every
  connector has: one `SELECT`, a row cap, no other database (`main.`, `temp.`, an attached one),
  and no `ATTACH`, `PRAGMA`, `load_extension()`, `readfile()`, `writefile()`, `zeroblob()` or
  `randomblob()`. Under it, the connector stops a statement after its time limit, refuses a
  value longer than 1,000,000 bytes, and allows reads only (#265, #266).
- **The demo is where a newcomer starts.** `owl --help` names `owl demo` in its first lines, the
  guide has a page for it, and first-run setup offers "Or try the demo first". The wheel check
  runs `owl demo` on the installed wheel to its first result, and `dev/measure/owl_demo.sh`
  measures the path (#269).

### Changed

- **A query that writes a parameter as `$name` is refused,** with "use named parameters (:name),
  not $name". Before, the guard took `$name` for a column and bound nothing. A name with `$` inside
  it, such as Oracle's `v$session`, is read as before. On SQL Server, write `$identity` and
  `$rowguid` as the column's own name (#265).
- **The web app is on React Router 7** (7.18.8, from 6.30.6, the last release of 6). Nothing
  changes on screen. A very long address made of slashes no longer holds the page for seconds
  while its route is matched (#275).

### Fixed

- **The release wheel is the same file on whatever day it is built.** The guide's sitemap was
  dated with the day of the build, so the same commit built a day later gave a wheel with another
  sha256. It now carries the date of the last commit that changed the guide (#155).

## [0.3.1] - 2026-12-22

Read the result: a patch release on 0.3.0, before 0.4. A failed result now says what failed in
words and shows the record's own values. Of the examples' three planted faults, a result alone
explains 3, where 0.3.0's explained 1 (`dev/measure/results/v0.3.1.md`).

### Upgrading from 0.3.0

- **Run `owl store upgrade`.** This release has two store migrations (0011 and 0012): each
  expectation's result keeps its title and the rows a failed one is about, and audit events
  keep the order they were written in. `owl serve` never upgrades a store
  by itself. On a store left at 0.3.0 it stops with one line, `the store schema is at 0010, this
  release needs 0012; run: owl store upgrade`, and so does every other `owl` command that opens
  the store. Runs stored before are kept. There is no way back to the older schema: copy a
  SQLite store's file first if you may return to 0.3.0.
- **If your scripts read `owl validate` or `owl inspect` output, check them.** A failed
  expectation over rows now prints the rows it is about on the lines beneath it. An expectation
  with a title prints its title on the result's line and its rule on the next. The first line
  of an expectation without a title is unchanged, and so are the exit codes.
- **A PostgreSQL store** needs its driver as an extra: `uv tool install "probeowl[postgresql]"`.

### Added

- **Evidence shows the rows a location returned,** on Validate and Runs: a table in its own
  scrolling frame, cards below 768 px. They are the rows `GET /api/runs/{id}` returns, masked by
  the runner, so nothing new is fetched or shown (#210).
- **Expectation titles.** An expectation may be `{rule, title}`: a title of up to 120 characters
  that says what the rule means. Results, Runs and the CLI lead with it and keep the rule beside
  it (#211).
- **Failures name their rows and values.** A failed `count` names the rows it counted; a failed
  `all` or `none` names the rows it fails for, each with the two values compared, such as
  `C177031: active, revoked`. At most 5, with the total. They are marked in the Evidence table
  and in Inspect's records. Every value is masked as everywhere else, and stored runs are masked
  again as they are read. The run result gains `title`, `rows` and `rows_total` on each
  expectation (additive) (#211).
- **A `postgresql` extra** for a store on PostgreSQL: `uv tool install "probeowl[postgresql]"`
  (#209).
- The guide has an **Upgrading** page.

### Changed

- `owl store upgrade` says what it did: the schema it upgraded from and to, and what to run
  next. A second run says there is nothing to upgrade (#214).
- The New probe form, an identifier's pattern and the missing-password prompt use the same
  fields as every other form; the prompt is drawn as a question, not as an error. On Tables, long
  connector and table names stay inside the detail panel (#217).
- `owl store mask-pii` names, for each run, what it masks and the rule behind it, one to a line.
  `--apply` is safe while `owl serve` and other people use the store: one short transaction per
  run, each with its own `store_pii_masked` audit event naming that run, where there was one
  event for the whole pass. It leaves a run that is still running, and warns when the store was
  used in the last few minutes. **If a script reads its output, check it** (#214).
- `owl serve` says in one line, as it starts, when stored runs hold values the configuration
  masks now, with the command to mask them (#214).
- In the entity graph (#217): an entity reopened in the same tab starts from the sample it was
  last looked up with, in the same environment; a graph larger than its frame says the frame
  scrolls; and after saving an entity that has probes, its probes are offered first, before
  "Write a probe".
- **Confirm all** confirms every table it can, then names each one it could not, with the
  reason, instead of stopping at the first (#208).
- Evidence names the row cap a person set: `row cap 100 (one extra row is read to tell if there
  are more)`, where it said `row cap 101 (LIMIT)`. The query shown is still the exact one sent,
  `LIMIT 101` included. **If a script reads a run's `guards`, this line changed** (#217).
- **Five messages say the control, the line and the fix** (#213). **If a script matches their
  text, check it.**
  - A certificate that can't be verified names the **TLS** choice, "Trust this server's
    certificate", beside the file's `trust_server_certificate`; a server without TLS names
    "No TLS".
  - A refused login says "check the login and password", the form's own two fields.
  - A probe's YAML that can't be read names the line and column it breaks on, shows that line,
    and says to check its indentation. The Probe editor keeps the probe's settings as they
    last were, read-only, until the YAML reads again.
  - A single `=` in an expectation says "use == to compare".
  - A refused catalog entry says what to do, without "Value error", and the web app says it
    once.
- `owl serve` says what to do with its address: `ProbeOwl 0.3.1 on http://127.0.0.1:7878 (open
  this address in your browser)`, with the API docs on the next line. **A script that reads the
  first line still finds the version and the address where they were** (#217).
- A plan check that passes with no index to name says "the plan reads no table in full", not
  "reads no table" (#217).
- Small things from the review of 0.3.0, across the web app (#217):
  - "owl serve reloaded its configuration" is no longer shown after your own save or your own
    Reload configuration, only when the configuration changed elsewhere; and it goes when you
    move to another screen. Setup no longer sends its preview again after Create.
  - "Review and commit it with git" is said after the first write, not after every one.
  - The first tab stop is **Skip to content**.
  - An address no screen answers to says so, instead of showing Inspect.
- The import no longer suggests the External key role for a column that looks like another
  system's key: the catalog needs to know which system, and an import can't say. The label and
  its reason still name the column (#208).
  Tables asks instead, beside the column: "Looks like a key of a REST API: choose which", with
  the application's REST connectors. Choosing one marks it External key of that connector;
  nothing is ticked until then. Follow a key in the entity graph offers the same column as the
  key of a REST lookup, with no connector chosen for you (#228).

### Fixed

- Confirming a suggested label failed on a table with such a column, such as the wallet
  example's `topups`, in Confirm all and in the entity graph's Fix (#208).
- A PostgreSQL store ended `owl serve` in a traceback, because the package has no PostgreSQL
  driver. A store whose driver is not installed now stops with one line naming the install
  command (#209).
- A store that is down, or refuses the login, ended `owl store init` and `owl serve` in a
  traceback. It is one fixed line now, never the URL or the driver's text (#226).
- A store that goes down, or starts refusing the login, while `owl serve` is running: each
  request is answered with a 503 and the same fixed line, and the log has that line and no
  traceback, where the driver's text could reach the log. A run in flight is no longer left
  running: it is stored as Not checked once the store answers again (#233).
- The Probe editor no longer makes the browser report a refused style. Typing over a selected
  line of YAML made Chrome write the old text's colour onto the line as a style attribute, which
  the page's policy refuses; nothing showed, but the console and the policy's report did. The
  editor now makes that change itself (#217).
- `owl connector add` words a store left at an older release as `owl serve` does (#214).
- Two audit events written in the same instant are always listed in the order they were
  written, whichever session wrote them: the store database numbers them itself. They were
  ordered by time and then by a random id, so a run could be listed as finished before it
  started (#241).

## [0.3.0] - 2026-12-06

The entity graph: phase (b) of No YAML required. New entity is one screen, built against a sample,
one real subject's ID, so every location shows whether it finds that subject before a probe is
written. A newcomer now goes from first-run setup to a first Validate in 42 actions, down from 50 in
0.2.2 and 61 in 0.1.0.

### Added

- **New entity is the entity graph,** in place of the wizard's five steps. Pick the root table and
  give a sample. Each location is a box with its outcome on the sample, Found, Missing or Blocked
  with the reason, and each key an arrow. **Last check** sums them up. Below 1024 px, and for
  keyboards and screen readers at any width, the same graph is an **Outline**: nested lists in key
  order.
- **Looked up as you edit, outside Production.** After each change the save checks run, and once
  they pass the sample is looked up again. Each lookup is a draft test run: every guard, masking,
  stored and audited. In Production nothing is read until **Check sample**, with a reason and a
  reference asked once per browser session.
- **Follow a key** offers the tables that share a key with the selected box, on any connector and
  in both directions, each saying why: a catalog link, the same distinctive column name, or a
  column named for a table's key. **Link by columns…** links on any column. A key taken from a
  `many` location becomes a fan-out. A REST location is added with a path under its connector's
  base URL; its first request goes only when **Check sample** is pressed.
- **Fixes on the box:** a missing link or a missing label shows on its box as **Fix**. Its panel
  says what it writes to `catalog.yaml`, previews it, and writes it on **Confirm in catalog.yaml**.
- **Identifiers by ticking,** with a pattern suggested from the sample's value, such as
  `^tp_[0-9a-z]{6}$` for `tp_91f2c7`. Never for PII: its value is masked.
- **Open an existing entity in the graph** (`/probes/entities/<entity>`), from the Probe editor or
  from New entity when the id is taken. Saving writes only what changed into its file: comments,
  keys the graph doesn't set and untouched lookups stay as written. A lookup the graph can't edit,
  such as a join, is drawn, looked up and kept as written.
- **Save an entity with the probes it breaks,** as one change. `PUT
  /api/applications/{application}/entities/{entity}` saves an existing entity, with `base`, and takes
  `probes`, each probe's YAML by name. The preview shows every file's diff and one report; one
  `base` covers every file, and every file is written or none is. The graph lists the probes a
  change breaks, to fix there.
- **Validate on the sample:** once a Validate probe for a new entity is saved, Validate opens with
  the entity, the probe and the entity's sample filled in. It runs only when a reason, and in
  Production a reference, is given and Validate is pressed. The sample is kept for the browser
  session only.
- **Runs hides drafts' test runs** unless **Show draft runs** is ticked. `GET /api/runs` takes
  `drafts`, default `false`, filtered in the store's query.
- **Not configured, outside Production:** a location whose connector has no binding in the
  environment is Not configured. It isn't looked up, the locations keyed from it are Blocked, and
  the expectations that read it are not applicable, so a run with nothing else wrong passes, with a
  note. `--strict` makes `owl validate` and `owl inspect` exit 2 for it. In Production it stays a
  failed save check and a refused run.

### Changed

- Saving several files as one change records one audit event per file, `entity_saved` or
  `entity_created` and `probe_saved`, each with its own path and hashes and all with the same
  `change_id`. A probe saved with its entity was one `probe_saved` event carrying both files'
  hashes (`entity_path`, `entity_base`, `entity_after`, `entity_created`); those fields are gone.
  Every save event now has a `change_id`.
- A REST location shows only the fields it exposes. Every other field of an API's answer is now
  masked, for existing entities too, where before only the fields in `mask` were. An API answers with
  whatever it has, such as a customer's details, and nobody knows its fields before the first lookup.
  - A compare field that isn't exposed is compared by fingerprint: same or different, never its value.
  - An expectation still reads the real value; when one fails, its detail shows `[masked]` for such a
    field.
  - `owl check` warns about each compare field and each probe's read that are now masked. Add the
    field to `exposes` to show it, or to `mask` to say it's meant to be masked.
  - Runs stored before are masked as they are read. `owl store mask-pii --apply` masks them in the
    store.
- `owl check` warns, instead of refusing, about a location with no binding outside Production.
- The newcomer path, measured from first-run setup to a first Validate on the card example: **42
  actions and 249 characters**, from 50 and 264 in 0.2.2, and 61 and 366 in 0.1.0.

### Fixed

- The top bar's signed-in user is named to screen readers at every width. Below 1280 px, where the
  name beside the avatar is hidden, it was a label on an element with no role (#200).

## [0.2.4] - 2026-11-26

A security release on 0.2.3, with nothing else in it. Update if an identifier or a masked field is the
key of a REST lookup, then run `owl store mask-pii <folder>` and, when you have read its list, again
with `--apply`.

### Security

- A masked key no longer shows in a lookup's evidence. A REST lookup masked the key in its parameters
  but kept it in the request line, such as `GET /payments/<key>`, in the API and in the store. A key
  that is a PII identifier and one masked at its source location were both affected, in every earlier
  release. It is now masked in the request line, and wherever else it shows: in rows under another
  name, an error, and a failed expectation's detail, for SQL lookups too.
- Runs stored before are masked as they are read. They still hold the key in the store until
  `owl store mask-pii --apply` is run, which now cleans stored requests. The audit never held it.
- `owl serve` keeps the URLs of the REST requests it makes, and the query strings of requests made to
  it, out of its logs. A search held what was typed.

### Changed

- The evidence of a lookup with a masked key shows `[masked]` in its request line, and in any field
  holding that key. A stored request that none of its location's lookups could have sent is masked
  whole.

## [0.2.3] - 2026-11-25

A security release on 0.2.2, with nothing else in it. Update if any of your entities use a REST
connector.

### Security

- A REST lookup's path can no longer leave its connector's base URL. A path written with `..`, such
  as `GET /../admin/{{id}}`, was sent outside the base URL's path, on the same host, with the
  connector's token. Every earlier release is affected. Found by the maintainers; the advisory has
  the details.

### Changed

- **Some REST lookups that were accepted are now refused,** by `owl check`, by the save checks and
  before any request is sent. A path may not hold:
    - `.` or `..` as a segment, with or without `;` parameters, also when a value completes it;
    - `//`, an empty segment;
    - `#` or `\`;
    - an encoded dot, slash or backslash (`%2e`, `%2f`, `%5c`).

  An empty value for a key in the path is refused when the lookup runs. Every other key still goes in
  as one encoded path segment. Run `owl check` after updating: it names each lookup to change.

## [0.2.2] - 2026-11-22

A patch release on phase (a): a new look on every screen, layouts for narrow screens, dark mode,
and a stricter style policy in `owl serve`. Configs, the API and the CLI are unchanged.

### Added

- A new look across every screen, built on one set of components: one field height, one button,
  one status chip in every table and card, IBM Plex Sans for the interface and Plex Mono only for
  code, IDs and commands.
- Layouts for narrow screens. Below 1024 px the sidebar becomes a **Menu** button that opens it as
  a sheet, and the top bar takes at most two rows. Below 768 px tables show their rows as cards.
  No screen scrolls sideways at 320 px or wider; the YAML editor scrolls sideways inside itself,
  and on a phone it says editing is designed for a wider screen.
- Dark mode, following the system setting. Production stays red in both themes, and every text,
  chip and status colour meets WCAG AA contrast in both.

### Changed

- **A stricter style policy.** `owl serve` sends `style-src 'self' 'nonce-…'` with a nonce made
  fresh for each page (128 bits, from `secrets`), and no longer allows `'unsafe-inline'` styles.
  Pages that carry a nonce are never cached (`no-store`); the web app's bundles keep their long
  caching. The guide's pages are served with `style-src 'self'`.
- The newcomer path, measured on the new UI: 50 actions and 264 characters, the same as 0.2.1
  (docs/v0.2.md, "Measured for 0.2.2").

### Fixed

- Buttons, and Production's environment select, keep their semibold weight. A reset in the old
  stylesheet had overridden it.
- Narrow screens: Audit's table, run start times, Save's "To save: …" reason and long application
  names in Setup no longer run past the edge of the screen; they wrap, or show as cards.
- Production's environment stays in view, red, in the folded top bar at 390 and 320 px.
- Validate's **Find by** is a field of its own, so the form's row is one field high, and Inspect's
  Reference and Inspect button no longer share a row.
- On Validate and Inspect, a disabled run button's reason lists the reference only in Production,
  where it's mandatory, and names a missing probe when the entity has none.

## [0.2.1] - 2026-11-15

A patch release on phase (a). A run whose data couldn't be read is now **Not checked**, not
Failed, and `owl validate` and `owl inspect` exit 0, 1 or 2 (see Changed: **if your scripts check
owl's exit codes, update them**). The audit can be read, and the fixes from v0.2.0's first use are
in.

### Added

- Read the audit: the **Audit** screen and `owl audit`, newest first, filtered by actor, action,
  application and environment, with `--json` for scripts. Both are read-only. Details are masked
  by today's PII rules, including values stored before an identifier became PII, and never show a
  host, login or password. They read through a new `GET /api/audit`.
- A save check's field error in the API carries `check` and `location`, so a client can tell which
  check failed, and where, without reading the message. The web app reads only these fields.
- The macOS Keychain is tested for real: a CI job on macOS saves, reads, resolves and deletes a
  password in the runner's keychain, and checks that a failed write and a locked keychain write
  nothing anywhere else (#93). On macOS, a save to a locked keychain waits for the system's unlock
  prompt (#128).

### Changed

- **Exit codes of `owl validate` and `owl inspect`.** 0: passed. 1: a finding (Failed). 2: no
  finding, but not fully checked: Not checked, Skipped (which used to exit 1) and Ambiguous (which
  used to exit 3), as well as a run that couldn't start. A 2 always prints why on the run's last
  line. **If your scripts check owl's exit codes, update them.**
- A new run status, **Not checked**, for a run whose data couldn't be read. Before, it showed
  Failed and exited 1, as if a check had found something. The rule, in order:
  - **Failed:** an expectation was evaluated and didn't hold, or the subject or a record was read
    and is absent (Missing, an empty link).
  - **Not checked:** nothing failed, and at least one expectation couldn't be evaluated because
    data couldn't be read (an Error, Stale data, a row not looked up, or a chain starting at one of
    those). A run that stopped before checking is Not checked too: a kill switch after its first
    read, an identifier lookup that errors, or a restart of `owl serve`.
  - **Passed:** everything evaluated held.

  They exit 1, 2 and 0 (see the exit codes above). A Not checked run names the locations it
  couldn't read, and isn't compared with a healthy record. Runs stored before keep their status.
- An `owl mcp` call's audit event records the environment asked for. A call that didn't succeed
  has a fixed reason: `production_refused`, `not_found`, `invalid`, `credential_found`,
  `too_large`, `save_checks_failed` or `failed`. It still never records the draft or a value from
  it.
- A connection test the audit records as not reached now gives its fixed reason, such as
  `authentication failed`, `connection refused`, `timed out` or `server error`. That tells a
  wrong password from a server that's down. It's in `connection_tested` events, for saved bindings
  and drafts, and never includes the password, host or login.
- A REST API that doesn't answer says "the API did not answer", or "the API did not answer within
  5 s" on a timeout, instead of an exception's class name such as `ConnectError`. The class goes
  to the `owl serve` log only.
- Add connection's Save shows the preview in a confirm dialog, and writes only on **Write
  <connector>**.
- Validate's result leads with the first failed expectation. Locations that couldn't be read are
  listed apart, as not part of that failure, and a fan-out row shows its key.

### Fixed

- A password that ends in a line break, as one exported from a file or pasted with its newline
  carries, has it removed. The database used to refuse it with "refused by the database" and no
  reason. This applies to `env:` and keychain secrets, Change password and `owl connector add`.
  `owl serve` logs a fixed warning naming the connector and environment, never the value. Only
  line breaks at the end are removed: a space or tab is kept.
- `--config` (and `PROBEOWL_CONFIG`) naming a folder that doesn't exist now stops with "config
  folder … does not exist: create it, or leave out --config and PROBEOWL_CONFIG to use the
  default". It no longer creates an empty folder, so a typo can't look like missing configuration.
  Only the default folder is created on first run. A path the system can't use is a fixed error,
  never a traceback. This covers `owl serve` and `owl mcp`.
- The top bar keeps its environment across reloads, except Production, which is never restored
  from the browser: a stored Production opens the application's first other environment, with a
  notice to choose Production in the top bar if you meant it.
- The entity wizard offers the environments that have imports, and runs the save checks on
  reaching Preview instead of showing "Checking" before they run.
- After **Confirm all**, the catalog says what was confirmed and links to creating an entity.
- "Write a probe for <entity>" opens a Validate probe, as the guide does.
- The YAML editor keeps a list item's indent on Enter, so the next item is a sibling.
- Add connection: a pasted connection string stays visible without its password, and the fields it
  filled are highlighted, with an outline as well as colour. A typed one fills the form on Enter or
  when the field loses focus, not only on paste.
- Setup's environment cards wrap at narrow widths, with no horizontal scroll.
- The Reference field's example names no application: "Jira key or case ID, such as PROJ-123", on
  Validate, Inspect and the probe editor's test run.
- The live first-run tests confirm Add connection's Save dialog, so the release's full native run
  passes again (#123).

## [0.2.0] - 2026-11-14

Phase (a) of No YAML required: set up in the browser. The newcomer path, from install to a first
Validate on the card example, goes from **61 actions and 366 characters typed to 49 and 264**
(docs/v0.2.md, "Measured after phase (a)").
- **Setup in the browser:** first-run setup and Add connection replace `owl init`'s questions.
- **Search:** global search, with <kbd>Ctrl</kbd>+<kbd>K</kbd>.
- **Drafting with an AI assistant:** `owl mcp`.
- **A security fix for v0.1, PII root keys:** if you used v0.1 with an entity whose key is PII,
  run `owl store mask-pii` (see Security).

Still a pre-release: a security review comes before 1.0.

### Added

- First-run setup in the browser. `owl serve` started with no applications opens a setup screen:
  - the application's name, its owning team and its environments, with `application.yaml` shown
    as a diff as you choose;
  - then its first connection.

  `owl serve` creates its default SQLite store the first time, so that setup is audited, and uses
  `./probeowl` (or `~/probeowl`) when no folder is named. `owl init` stays, for scripts.
- Add connection, for a new connector or a binding in an environment not bound yet:
  - paste a connection string to fill the form, read in the browser and never sent or stored;
  - Test connection before saving;
  - a preview of the connector's file;
  - the password straight to this machine's keychain, through a write-only route.

  Then it imports the tables and offers to **Confirm all** their suggested labels.
- `owl mcp`: ProbeOwl's drafting tools for an AI assistant (Claude Desktop, VS Code with Copilot,
  Claude Code), over the Model Context Protocol on stdio. The tools are `drafting_guide`,
  `template`, `examples`, `check_draft`, `list_config` and `schema`. The assistant drafts and
  checks; you paste and reload.
  - It writes nothing, runs nothing and never returns a credential, host, URL, login, row or run
    subject.
  - `check_draft` flags a secret in a draft by kind and line, and never repeats it.
  - Every call is audited as you, via MCP.
  - See the guide's *Draft with an AI assistant*.
- Search everything from the keyboard: <kbd>Ctrl</kbd>+<kbd>K</kbd>, or <kbd>/</kbd> outside a text
  field. It searches applications, entities, locations, probes, connectors, runbooks, imported
  tables and columns, runs by ID or subject, and the guide. Actions include New entity, New probe,
  Add connection, Reload configuration, and Inspect or Validate with the typed value filled in.
  - A result opens on its own screen in its own application. When that application doesn't have
    the environment you're in, it opens in its first environment that isn't Production, and says
    so. It opens in Production only when that's all the application has, and says that too.
  - A masked subject shows as `[masked]` and matches nothing.
- A connection whose password isn't on this machine, as when its file came from a teammate, asks
  for it: on Connectors, and wherever Inspect, Validate or a test run needs it. The password goes
  straight to this machine's keychain and is never stored by the page.
- Change password on Connectors tests the new password on the saved binding first, and replaces the
  saved one only if it connects. If it doesn't, the old one stays, with the reason, and Save anyway
  is there for a database that is down.
- A run started again after its missing password is saved goes where the first was sent. If the top
  bar's environment changed meanwhile, nothing runs: it asks instead.

### Changed

- First-run setup shows `application.yaml` as a diff on the environments step as you choose, with no
  Preview button. Create is still the one write, of exactly the diff shown.
- `owl serve` prints `Starting ProbeOwl…` at once, before anything slow, then its version and
  address once it's up. The guide no longer has a separate `owl --version` check, and its
  troubleshooting page says the first start after installing can take about 20 seconds on Windows.

### Security

- Passwords are kept only in the operating system's keychain: Windows Credential Manager, the
  macOS Keychain, or Secret Service or KWallet on Linux. ProbeOwl now picks that keychain itself
  instead of taking keyring's default. That default can be a chain that falls back to a file or the
  Windows registry when the keychain fails, or a backend named by `PYTHON_KEYRING_BACKEND` or a
  `keyringrc.cfg`. On a machine with none of those keychains, saving a password is refused ("there
  is no system keychain on this machine"), and a `keyring:` secret is never read from anywhere
  else. Use an `env:` secret there. This covers Add connection, Change password, the
  missing-password prompt, `owl init`, `owl connector add` and every run.
- **Fixed in v0.1:** `PROBEOWL_ALLOW_INSECURE_KEYRING=1`, meant for CI only, let `owl` read and
  write passwords in a file or registry keyring. It is removed. It only mattered if you set it, with
  keyrings.alt installed next to ProbeOwl, which `uv tool install probeowl` doesn't do.
- **If you set `PROBEOWL_ALLOW_INSECURE_KEYRING` with v0.1:**
  1. Unset it.
  2. Enter each connection's password again (Connectors, **Change password**), so it goes to the
     keychain.
  3. Delete what keyrings.alt wrote: the `[probeowl]` section, or the whole file if nothing else
     uses it. It is in:
     - `keyring_pass.cfg` (plaintext) or `crypted_pass.cfg` (encrypted), in
       `%LOCALAPPDATA%\Python Keyring\` on Windows, or in `~/.local/share/python_keyring/`
       (`$XDG_DATA_HOME/python_keyring/`) on Linux and macOS;
     - on Windows, the registry key `HKEY_CURRENT_USER\Software\probeowl\Keyring`.
- A store URL with an inline password is refused by `owl mcp`: "the store URL contains a password;
  keep it in PROBEOWL_STORE_URL, not in the assistant's config". `owl serve` and `owl store` warn
  about one. None of them shows the URL.
- Testing a connection with a typed password is limited to 5 attempts per connector and
  environment in any minute. This covers Add connection and Change password, so repeated wrong
  passwords can't lock the database account; Oracle's default profile locks one after 10 failed
  logins. The sixth answers "too many attempts, wait a minute", with `Retry-After`, tries
  nothing, and is recorded in the audit. Testing with the saved password isn't limited.
- **Fixed in v0.1:** an entity whose key is PII (`pii: true` on its root key, such as a national
  ID, phone number or email) had its runs' subject stored and shown unmasked. Now it shows as
  `[masked]` in the store, the runs list, the API, the audit and the CLI.
- A PII identifier is now masked wherever it shows, whatever each location's own `pii` list says:
  in rows, in lookup parameters and in runbook step results.
- Where a run needs the real value later, it asks for it to be pasted for that one action: a
  runbook step, the healthy comparison, or an Ambiguous run's matches, which are then picked by
  number. `owl check` warns about such entities, and doesn't refuse them.
- **If you used v0.1 with an entity whose key or identifiers are PII,** mask the runs it already
  stored. With owl serve stopped, run `owl store mask-pii <config folder>` to see what would
  change, then add `--apply`. It never prints a value. It names how many audit events still hold
  one: the audit is append-only, so those are kept.

### Fixed

- The guide no longer asks GitHub for the latest release, which answered 404 while every release
  is a pre-release. Its repository link is a plain footer link.
- First-run setup's "Add its first connection", clicked as soon as it appears, opens Add connection.
  It showed before the new application was loaded, and a quick click went back to setup.
- `owl serve` started without `--config` or `PROBEOWL_CONFIG` no longer tries to load the folder it
  was started in when that folder's YAML isn't ProbeOwl's, such as `C:\Windows\System32` or a
  project with its own `application.yaml`: it uses `./probeowl` (or `~/probeowl`) instead and says
  why. A folder named with `--config` or `PROBEOWL_CONFIG` is loaded as before, with its errors.
- `owl serve`'s log and owl's own output use colour only where the console shows it: `NO_COLOR`
  unset, a terminal, and on Windows the console's virtual terminal processing on. An
  administrator PowerShell without it no longer shows codes such as `←[32mINFO←[0m`.

## [0.1.0] - 2026-11-12

The first pre-release: phase 1, milestones M0 to M4, verified on test databases only.

### Added

- **Getting started.** `owl init` asks for a first application and its connector, creates the
  store, then writes the config folder and keeps passwords in the system keychain, never in a file;
  with the store, the setup is recorded in the audit. It offers a connection test and a schema
  import. `owl connector add` adds a connector, or bindings to one. `owl reload` loads a changed
  config folder into a running `owl serve`, refused while a run is running; open screens see it.
- **Entity wizard.** A new entity in the browser: locations from the table catalog, links
  suggested from the imported schema, and identifiers with unique and id-like columns first,
  checked on real plans before the file is written.
- **Probes.** Inspect and Validate probes in YAML: entities, identifiers and the root key,
  locations and the key graph (`key_from`, fallbacks), cardinality `one`, `optional` and `many`,
  fan-out with caps, expectations with conditions and set functions. A value no identifier pattern
  places is tried as each identifier, root key first, and the run says which one matched.
- **Connectors.** SQL Server (`mssql-python`), Oracle (`python-oracledb`, thin mode) and MariaDB
  (PyMySQL) adapters, and a REST connector, each with bindings per environment and a role.
- **Outcomes and evidence.** Found, Missing, Waiting, Blocked, Ambiguous, Error, Stale and Not
  configured, each with the exact query, parameters, guards and masked result behind it. A Missing on
  a Production replica whose lag is unknown carries a caveat.
- **Guards.** One read-only `SELECT`, run exactly as written; comments a database would run refused;
  a row ceiling per connector; statement, lock and call timeouts; parallel query off on Oracle,
  `MAXDOP 1` on SQL Server; times with an offset compared only when the SQL converts them; Oracle
  sessions on the binding's time zone or the database's own; replica lag and the circuit breaker;
  kill switches globally, per application and per connector.
- **Masking and audit.** PII masked in results, evidence and the store; every run, investigation
  record (reason, and a reference in Production) and copied write query audited. A change and its
  audit event commit together; a change whose event cannot be written is refused, and a file it
  wrote is put back.
- **Table catalog.** Schema import per dialect, suggested table labels, drift between the catalog
  and each environment, column roles.
- **Probe editor.** YAML editing with save checks (read-only SQL, label rules, PII masking, plans per
  dialect, time offsets), Undo, Redo and Revert to saved, and test runs of a draft.
- **Compare with a healthy record.** A known-good subject found by a sample lookup and proved by
  running the probe, compared field by field, with fields expected to vary shown but never
  highlighted.
- **Knowledge base.** Runbooks with steps: reviewed read queries that run with their plan checked,
  write queries that are only ever copied, external queries, manual steps and probe steps; runbooks
  suggested from a run's failing locations.
- **Plugins.** A first-party plugin system with declared capabilities, and the Compare files plugin.
- **Web app.** Validate, Inspect, Runs, Tables, Probe editor, Connectors and Knowledge base
  screens, served by `owl serve` from the wheel. The top bar names the person running it.
- **Guide.** From getting started and a first application to writing probes and runbooks, each
  web screen, safety, the CLI and troubleshooting; in the wheel and served by `owl serve` at
  `/guide/`, with no call outside the machine.
- **Store.** ProbeOwl's own data on SQLite, PostgreSQL, SQL Server, Oracle or MariaDB, with migrations.
- **CLI.** `owl serve` (the API, the web app and the guide), `owl init`, `owl connector add`,
  `owl reload`, `owl validate`, `owl inspect`, `owl check`, `owl store init`, `owl store upgrade`,
  `owl store ddl`, `owl catalog import`, `owl kill on`, `owl kill off`, `owl kill list`,
  `owl runbook hash`.

[Unreleased]: https://github.com/saadzarook/probeowl/compare/v0.2.1...HEAD
[0.2.1]: https://github.com/saadzarook/probeowl/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/saadzarook/probeowl/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/saadzarook/probeowl/releases/tag/v0.1.0
