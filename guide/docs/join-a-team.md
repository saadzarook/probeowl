# Join a team's setup

A teammate has already set ProbeOwl up: the applications, their connectors and their probes are
YAML files in a folder, usually a git repository. You don't set anything up again. You get the
folder, start `owl serve` in it, and give this machine the passwords it needs.

## 1. Install ProbeOwl

As in [Getting started](getting-started.md#install), and the same release as your team:

```sh
uv tool install probeowl
uv tool update-shell
```

## 2. Get the folder

Clone the repository your team keeps its setup in, or copy the folder. It holds one folder per
application, each with an `application.yaml`:

```text
team-probes/
  card_access/
    application.yaml
    connectors/
    entities/
    probes/
```

The folder holds no passwords. A connector's file says where its password is kept, never the
password itself.

## 3. Start owl serve in it

```sh
cd team-probes
owl serve
```

Open the address it prints. `owl serve` loads the folder it was started in when that folder holds
applications, and says so on its `Config folder:` line.

Started one level up, beside the team's folder, `owl serve` doesn't start an empty setup of its
own. It names the folder and stops, with nothing created:

```text
error: team-probes in this folder holds ProbeOwl applications; run: owl serve --config team-probes (nothing was created; for a new setup here instead, create the folder <this folder>/probeowl first)
```

Run the command it names, or `cd` into the folder first.

## 4. Give this machine the passwords

The first run on a connector whose password this machine's keychain doesn't have asks for it, on
the screen where you are: see
[A password missing on this machine](web-app/connectors.md#a-password-missing-on-this-machine).
**Save password** puts it straight into the keychain of this machine. It's never written to the
folder, so nothing you commit holds it.

Ask your team for a read-only login of your own where they give one out, not a teammate's.

## 5. Use the team's store, if there is one

Runs and the audit are kept in the store. By default that's a file of your own,
`~/.probeowl/store.db`, and your runs are only on this machine.

If your team keeps one store for everyone, set its URL before starting `owl serve`, with its
password in the variable and never in `--url`:

```sh
export PROBEOWL_STORE_URL="postgresql+psycopg://<login>@<host>:5432/<database>"
```

A PostgreSQL store needs its driver, `uv tool install "probeowl[postgresql]"`. The store has to be
at your release's schema already: if `owl serve` says it needs `owl store upgrade`, your team
upgrades together ([Upgrading](upgrading.md)). More in [`owl store`](cli.md#owl-store).

## 6. Run a probe

The web app opens on Inspect or Validate, whichever the application has probes for. Paste an ID,
give the reason, and run it. To find something by name, press Ctrl+K.

Changes you make to probes are changes to the folder's files: review and share them as your team
does, with a pull request.
