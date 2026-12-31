# Upgrading

How to move to a new release, and what each release asks of you. The newest is first.

## Every upgrade

```sh
uv tool upgrade probeowl
owl store upgrade          # when the release has a store migration; it says if there is nothing to do
owl check probeowl         # names any file the new release reads differently
```

- **Stop `owl serve` first**, and start it again after.
- **The store.** `owl serve` never upgrades a store by itself, not even the SQLite file at
  `~/.probeowl/store.db`. Started on a store from an older release, it stops with one line:

    ```text
    error: the store schema is at 0010, this release needs 0012; run: owl store upgrade
    ```

    `owl store upgrade` says what it did: `Upgraded its schema from 0010 to 0012`. Runs stored
    before are kept. There is no way back to the older schema, so copy a SQLite store's file
    first if you may want to return to the older release. A server store named by
    `$PROBEOWL_STORE_URL` is upgraded the same way; where only a DBA may change tables,
    `owl store ddl --dialect <name>` prints the whole schema for them to compare.
- **A team** upgrades together: one person runs `owl store upgrade` on the shared store, and
  everyone installs the same release. An older `owl serve` refuses a newer store with the same
  kind of line.

## 0.4.0, from 0.3.3

- **Nothing to run.** This release has no store migration and no change to a config file.
- **`owl serve` beside a team's folder stops, and says what to run.** Started one level up from
  a folder that holds applications, it no longer makes an empty `./probeowl`: it exits with one
  line naming the `--config` to use. See [Join a team's setup](join-a-team.md).
- **The probe editor opens on Blocks.** Your probes' YAML is unchanged, and is one tab away. A
  rule keeps its text exactly as written until its own block is edited.
- **`owl demo`** writes a fresh copy of its data into `~/.probeowl/demo` at each start, so its
  records are recent. `owl demo --reset` still deletes that folder.

## 0.3.3, from 0.3.2

- **Nothing to run.** This release has no store migration, and no config file or CLI output
  changes.
- **Search finds more.** It now ignores spacing, takes words in any order and forgives one wrong
  letter in a longer word, for names, titles and labels. The guide's pages are found the same way
  by their titles, and by their text when its words are typed as they are. A run is found as
  before: by its id, or by its subject as typed.

## 0.3.2, from 0.3.1

- **Nothing to run.** This release has no store migration.
- **A query that writes a parameter as `$name` is refused** when its probe or runbook is saved
  or run, with "use named parameters (:name), not $name". Write it as `:name`. A name with `$`
  inside it, such as Oracle's `v$session`, is read as before.
- **New: `owl demo`** shows ProbeOwl on invented data it carries. It keeps its own folder, store
  and port, and never touches what `owl serve` uses: see [Try the demo](demo.md).

## 0.3.1, from 0.3.0

- **Run `owl store upgrade`.** This release has two store migrations (0011 and 0012): each
  expectation's result keeps its title and the rows a failed one is about, and audit events
  keep the order they were written in.
- **Scripts that read `owl validate` or `owl inspect` output.** A failed expectation over rows
  now prints the rows it is about on the lines beneath it. An expectation with a
  [title](writing-probes.md#titles-say-what-a-rule-means) prints its title on the result's line
  and its rule on the next. The first line of an expectation without a title is unchanged, and
  so are the exit codes.
- **A PostgreSQL store** needs the driver as an extra: `uv tool install "probeowl[postgresql]"`.

## 0.3.0, from 0.2

- **Run `owl store upgrade`** (migration 0010).
- **REST locations show only the fields they expose.** Every other field of an API's answer is
  masked, for existing entities too. `owl check` warns about each compare field and each
  probe's read that is now masked: add the field to `exposes` to show it, or to `mask` to say
  it's meant to be masked.
- **Runs stored before** are masked as they are read. To mask them in the store itself, run
  `owl store mask-pii <config folder>`, read its list, then run it again with `--apply`.
- **A location with no binding** in an environment outside Production is Not configured: the
  run passes with a note. `--strict` makes `owl validate` and `owl inspect` exit 2 for it.

## 0.2.1 and later, from 0.2.0

- **Exit codes of `owl validate` and `owl inspect`:** 0 passed, 1 a finding, 2 no finding but
  not fully checked. Skipped used to exit 1 and Ambiguous 3; both are 2 now. Update scripts that
  check them. See the [CLI reference](cli.md#owl-validate-and-owl-inspect).
- **0.2.3 and 0.2.4 are security releases.** After them, run `owl check`, then
  `owl store mask-pii <config folder>` and, when you have read its list, again with `--apply`.
