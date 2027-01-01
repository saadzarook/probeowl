# Probe editor

The Probe editor is where probes are written, checked and tested.

![Probe editor: a probe's YAML, its settings and its save checks](../assets/screens/probes.png){ .screen }

- **Open probe** opens a saved probe; **New probe** starts a draft, with an id and a title
  suggested from its entity that you can type over; **New entity…** builds an
  entity from the imported tables (below). On the left are its entity,
  kind, owner and the environments it's enabled in. In the middle, the editor opens on **Blocks**:
  the probe's checks as sentences of choices (below). **YAML** is the same probe as text, one tab
  away; **By example** proposes checks from healthy records; **Entity YAML** is its entity, and
  **Key graph** shows how each location gets its key. A probe whose YAML can't be read opens on
  **YAML**, where the fault is.
- **Check** runs the save checks: expectations, environments, identifiers, read-only SQL, time
  filter and PII masking, and the index check against the database. Each says what passed, why
  something failed, and what would pass. See [Writing probes](../writing-probes.md#4-save-checks).
- **Test run** runs the draft on a real ID with every guard (**Run draft**). Its version starts
  with `draft:`.
- **Save** first shows the change to the file as a diff, and confirming writes it. If the file
  changed since your preview, saving is refused and you preview again.

An existing probe opens as its real file: an edit changes only the lines you change, and keeps its
comments.

## Blocks

The **Blocks** tab, where the editor opens, shows the probe as blocks: each expectation as a sentence of choices, such
as "At most 1 card is active", with its title and its rule beneath. A step's condition is a block
too, worded "Only when …".

- **Choose, don't type.** How many, which location, which field and which comparison are selects.
  Only a number or a value is typed.
- **Values from a test run.** After **Run draft**, a value field offers what its field held in
  that run: for "status is …", the statuses the subject's rows had. The 8 most common show as
  buttons, with the rest behind **More…**: press one to choose it, or type another. A masked value is never offered.
- **Values before any test run.** A probe written straight after its entity was built or opened
  in the entity graph offers what the graph's last lookup of the sample read, in the same
  environment, until the draft has a test run of its own. Nothing is looked up to fill the list,
  and it is kept only until the page is reloaded.
- **A block is the YAML.** Changing a block rewrites that rule's text in the YAML tab and nothing
  else. A rule you wrote by hand keeps its spacing and its comments until you change its own block.
- **The sentence is the title, until you write one.** A check added or changed in Blocks gets
  its sentence as its title, so a result leads with "At most 1 card is active" with nothing
  typed, and the title follows the block while it's still the sentence. A title you wrote is
  kept, whatever the block changes to; **Use the sentence** goes back. A rule you don't touch
  isn't given one.
- **A rule with no sentence stays text**, in the same list, with the same save checks. It's read
  before it's written: one that can't be read never reaches the YAML.
- **Up**, **Down** and **Remove** act on a block; <kbd>Alt</kbd>+<kbd>↑</kbd> and
  <kbd>Alt</kbd>+<kbd>↓</kbd> move it from the keyboard. **Add a check** starts one from a kind,
  or from a rule typed as text.
- A step whose expectations aren't written as a list in the YAML (`expect:` with one rule) is
  changed in its blocks, and added to, moved or removed in the YAML.

Blocks add no way to reach a database. The save checks and Test run are the same ones.

## Pick a recent one

No ID to hand? **Pick a recent one**, beside **Sample** in the entity graph and beside the examples
on **By example**, lists up to 10 of the entity's newest IDs. Press one to use it.

- **Nothing is read until you press it.** In Production it needs the reason and a reference first.
- **It reads the ID and no other column**, with one query ProbeOwl writes itself: newest first by
  the root table's time column when Tables marks one, else by the key, and from the last 7 days on
  a Transaction, Log or Audit table. **How these were found** shows the query, its row cap and
  the index it used.
- **It goes through every guard a lookup does**: the statement guard, the row cap, the kill
  switches, the circuit breaker and the run limit. Its plan is read first. If the plan shows no
  index, or cannot be read, it lists nothing and says why; type or paste an ID instead.
- **A table with no time column is listed by its key.** The plan is then the key's index read
  in order and stopped at the row cap, 11 rows at most whatever the table's size, and ProbeOwl
  accepts that plan when the database shows exactly it: no sort, no filter and no second table.
- **It is audited**: one `sample_listed` event per listing, with your name, the environment, the
  reason and reference, and the IDs returned.
- **It is not offered when the ID is PII**, such as an entity keyed by an email address.
- **Recent is not healthy.** The list is where to look, not a result: the sample's lookup, or the
  example's test run, is what checks a record.

A large table with no time column marked on Tables is usually refused: read newest first by its
key, its plan reads as a scan of the whole index. Mark its time column on Tables, or type an ID.

## By example

The **By example** tab proposes checks from records you know are healthy, so you don't have to
work the rules out by reading rows.

1. Give 2 or 3 IDs of healthy records and press **Read the examples**. Each is read once by a test
   run, with every guard, stored and audited like any run. In Production you choose the reason and
   give a reference first; elsewhere the reason starts as Proactive check.
2. ProbeOwl proposes the checks that hold for the examples, in this order: the same value in two
   systems ("The provider payment's amount equals the top-up's amount"), how many records there
   are ("There are exactly 2 ledger entries"), and a status that takes one of a few values. A
   status is a column marked **Status** on Tables, whatever it is called, or a field named status,
   state, type, kind or direction.
   Each says how many examples it held for and what it read in each.
3. Tick the ones that mean something and press **Add checks**. Each becomes a check in the draft,
   titled with its sentence, and so a block. Nothing is saved until you press **Save**.

What it never proposes, and lists under **Not proposed** with the reason:

- **A masked field.** It is never read, so nothing is proposed about its value: not that it is
  equal in two systems, not as a count's filter, not as one of a few values. Only its name shows.
  A count is still proposed for a location that has masked fields, since a count reads no value.
- **One record's own value**, such as an ID, an amount or a time.
- **A field expected to vary** between healthy records, unless a check compares it across systems.
- **A location not Found in every example.**

An example whose lookup failed, because a database was busy or could not be reached, is shown as
**couldn't be read**, with the location and the reason. It is never counted as not Found, and
nothing is proposed from it: the checks come from the other examples when 2 were read, and from
none otherwise. **Read the examples again** reads them all once more.

Only a proposal that held for every example starts ticked. One already in the probe is shown as
such and isn't added twice. A probe whose only checks sit under a condition has nowhere to add to:
add a check that always applies in the YAML first.

A check that holds for healthy records is not yet a check that catches a fault. **Try on a failing
record** takes you to **Test run**: run the draft on a record you know is wrong and see which
checks fail.

## New entity

A probe checks one entity, so the first probe of a new subject type starts with **New entity…**.
It opens the **entity graph**: the entity drawn as boxes (its locations) and arrows (the keys
between them), built from the tables imported in the environment chosen in the top bar, on any SQL
connector of the application. Import a connector's schema first, with **Import from replica** on
the [Tables](tables.md) screen. The graph opens in the application's first environment that isn't
Production.

1. **Root table**: the table one subject is a row of. The entity's id comes from its name, and its
   primary key becomes the root key; you can change either. A key named just `id` becomes
   `<entity>_id`.
2. **Sample**: one real subject's ID, usually its root key, though any identifier works. Every box
   shows its outcome on the sample, Found, Missing or Blocked with the reason, so a location that
   doesn't find the subject shows before any probe is written. **Last check** sums the boxes up.

    Outside Production the save checks run after each change, and once they pass the sample is
    looked up again, one lookup at a time. In Production nothing is read as you edit: the save checks,
    which read query plans, and the lookup run only when you press **Check sample**, with a reason
    and a reference, asked once per browser session. **Create** runs the save checks too. A draft
    failing a check is never looked up. Each lookup is a draft test run: it goes through
    every guard, kill switches and circuit breakers included, masks what it reads, and is stored and
    audited. The **Runs** screen hides draft runs unless **Show draft runs** is ticked.

3. **Locations**: the other places the subject's data lives. **Follow a key** offers the tables,
   on any connector, that share a key with a location you've added:
    - a column the catalog links to another table (`links_to`), in either direction;
    - a column with the same distinctive name, such as `provider_payment_id`;
    - a column named for a table's key, such as `cards.visitor_profile_id` for `visitor_profile.id`.

    Common names, such as `id`, `status`, `type`, `created_at` or `updated_at`, are offered only
    when the catalog links them. To link on one yourself, use **Link by columns…**: pick a column of
    a location and a column of any imported table. A location whose key column is unique holds
    one record; otherwise it's `many`, with `max_rows: 100`, or the connector's row ceiling if
    that's lower. You choose the columns each location selects.

    Outside Production every location runs the save checks as soon as it's added, and a failure shows on that
    location. A fix the catalog needs shows on the location's box, as **Fix**; select the box and
    its panel says what's wrong and what the fix writes to `catalog.yaml`. There are two:
    - **A missing link.** A Transaction, Log or Audit table may only be read by a key or within a
      time window, so `cards` read by `visitor_profile_id` fails until the catalog calls that column
      a link. **Mark visitor_profile_id as a link** fixes it.
    - **A missing label.** A table that isn't in `catalog.yaml` yet, but has a label suggested from
      its import, offers it, such as **Confirm label: Master**. The table is read either way, but
      none of the catalog's rules hold it until it has a label.

    The fix's button previews the change to `catalog.yaml`, and **Confirm in catalog.yaml** writes
    it, as the [Tables](tables.md) screen would. A failing location is never left out: fix it or
    remove it yourself.
4. **Identifiers**: what else can find a subject. Unique columns of a location keyed by the root
   key, such as `cards.card_id`, are ticked for you, with the reason. A unique column the catalog
   marks as PII, such as an email, is offered but not ticked; if you tick it, it's marked PII, so
   it stays masked. Only locations keyed by the root key are offered, since a value found there
   leads to its subject.

    A pattern is optional. Once the sample is looked up, each identifier suggests one from the
    sample's value: `tp_91f2c7` suggests `^tp_[0-9a-z]{6}$`, and `VP00012931` suggests `^VP\d{8}$`.
    **Use** sets it. A pattern you write is checked against the sample's value. A PII identifier
    never gets a suggestion: its value is masked in every result.
5. **Create**: runs every save check on the entity, the index check included, and shows the new
   file as a diff. **Write** writes it. **Write a probe for \<entity\>** then starts its first
   probe, a Validate one. Once that probe is saved, **Validate on the sample** opens Validate on
   the sample, filled in; it runs when you give a reason and press **Validate**. The sample is kept
   for this browser session only, never in a file or a link.

Below 1024 px, and for screen readers at any width, the graph is an outline: the same boxes as
nested lists in key order. In the graph, the arrow keys follow the keys between boxes.

### Change an entity in the graph

An entity that exists opens in the same graph: **Open \<entity\> in the entity graph** in the
Probe editor, or on New entity when the id you type is taken. Its root table, id and root key are
fixed; everything else changes as it would on a new one, looked up against a sample as you go.

- **Saving writes only what changed** into the entity's file. Comments, and keys the graph doesn't
  set, such as `compare`, `mask`, `fallback` or `healthy_sample`, stay as they are. A lookup whose
  text didn't change stays exactly as written, line breaks included; one that changed and is longer
  than a line is written as a block (`>`, or `|` if it was one), with `FROM` on its own line.
- **A location the graph can't edit is kept as written**, such as a lookup with a join or a time
  window, or one with `cardinality: optional`. Its box says why. It is looked up like the others
  and saved unchanged; change it in a probe's **Entity YAML**.
- **Probes the change breaks** are listed under **Probes this change breaks**, each with what fails
  and its YAML to fix there. **Save** previews every file, and **Write** writes them all or none,
  each recorded in the audit as part of one change.

To change the root key, or a location kept as written, open one of its probes and edit its
**Entity YAML**, so the probes are checked with it.
