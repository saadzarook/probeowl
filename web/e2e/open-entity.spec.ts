// Author: @SaadZarook
import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { parse } from "yaml";
import { schemaSnapshots } from "../mocks/fixtures/catalog";
import { importedTables } from "../src/followKeys";
import type { DraftLocation, EntityDraft } from "../src/entityDraft";
import { editedYaml, openEntity } from "../src/openEntity";

// Open an existing entity in the graph (#167), with no page: what the graph can edit of the
// examples' entities, and that saving writes only what changed, into the file as it was.

const example = (path: string) => readFileSync(new URL(`../../examples/${path}`, import.meta.url), "utf-8");
const TOPUP = example("wallet/entities/topup.yaml");
const VISITOR = example("card-access/entities/visitor.yaml");
const wallet = importedTables(schemaSnapshots.filter((s) => s.application === "wallet" && s.environment === "prod"));
const access = importedTables(schemaSnapshots.filter((s) => s.application === "card_access" && s.environment === "prod"));

test("the wallet's top-up opens with every location editable, its REST one by path", () => {
  const draft = openEntity(TOPUP, wallet, ["checkout_api"]);
  expect([draft.entity, draft.title, draft.owner, draft.rootKey]).toEqual(["topup", "Top-up", "payments-team", "topup_id"]);
  expect(draft.locations.map((l) => [l.name, l.kept ?? "editable"])).toEqual([
    ["record", "editable"],
    ["payment", "editable"],
    ["webhook", "editable"],
    ["ledger", "editable"],
  ]);
  const record = draft.locations[0];
  expect(record?.table).toBe("topups");
  expect(record?.keyColumn).toBe("id");
  expect(record?.columns.find((c) => c.column === "id")).toEqual({ column: "id", field: "topup_id", selected: true, pii: false });
  expect(record?.columns.find((c) => c.column === "customer_email")?.pii).toBe(true);
  const payment = draft.locations[1];
  expect([payment?.path, payment?.keyFrom]).toEqual(["/payments", { location: "record", field: "provider_payment_id" }]);
  expect(draft.identifiers.find((i) => i.name === "ledger_txn_id")).toEqual({ name: "ledger_txn_id", via: { location: "record", field: "ledger_txn_id" }, unique: true, pii: false, pattern: "^lt_[0-9a-z]{6}$" });
});

test("the visitor opens with its door controller as a fan-out of cards", () => {
  const draft = openEntity(VISITOR, access, ["door_controller_api"]);
  const controller = draft.locations.find((l) => l.name === "controller");
  expect(controller).toMatchObject({ path: "/cards", maxFanout: 10, keyFrom: { location: "cards", field: "card_id" } });
  expect(draft.identifiers.find((i) => i.name === "email")?.pii).toBe(true);
});

test("saved unchanged, the file is exactly as it was", () => {
  for (const [text, tables, rest] of [
    [TOPUP, wallet, ["checkout_api"]],
    [VISITOR, access, ["door_controller_api"]],
  ] as const) {
    const draft = openEntity(text, tables, rest);
    expect(editedYaml(text, draft, draft)).toBe(text);
  }
});

test("a changed location changes only the keys the graph writes: comments, compare and mask stay", () => {
  const before = openEntity(TOPUP, wallet, ["checkout_api"]);
  const after = { ...before, locations: before.locations.map((l) => (l.name === "payment" ? { ...l, title: "Payment at the provider" } : l)) };
  const saved = editedYaml(TOPUP, before, after);
  expect(saved).toContain("title: Payment at the provider");
  expect(saved).toContain("# A provider's payment may carry the customer's details; they never leave the runner.");
  const payment = (parse(saved) as { locations: Record<string, Record<string, unknown>> }).locations["payment"];
  expect(payment?.["compare"]).toEqual(["status", "amount", "currency"]);
  expect(payment?.["mask"]).toEqual(["customer.email", "customer.phone"]);
  expect(payment?.["fallback"]).toBe("GET /payments?reference={{topup_id}}");
  // Everything else is as it was, healthy_sample included.
  expect(saved.split("# Recent top-ups")[1]).toBe(TOPUP.split("# Recent top-ups")[1]);
  expect(saved.split("  payment:")[0]).toBe(TOPUP.split("  payment:")[0]);
});

test("a location removed or added, and an identifier added, change the file there only", () => {
  const before = openEntity(VISITOR, access, ["door_controller_api"]);
  const cards = before.locations.find((l) => l.name === "cards");
  if (!cards) throw new Error("no cards");
  const badges = { ...cards, name: "badges", title: "Badges", table: "badges", keyFrom: undefined, columns: cards.columns.slice(0, 2) };
  const after = {
    ...before,
    locations: [...before.locations.filter((l) => l.name !== "controller"), badges],
    identifiers: [...before.identifiers, { name: "access_group", via: { location: "cards", field: "access_group" }, unique: false, pii: false, pattern: "" }],
  };
  const saved = parse(editedYaml(VISITOR, before, after)) as { identifiers: Record<string, unknown>; locations: Record<string, Record<string, unknown>> };
  expect(Object.keys(saved.locations)).toEqual(["profile", "cards", "badges"]);
  expect(saved.locations["cards"]?.["each"]).toBeUndefined();
  // Longer than a line: a folded block, which reads back as the one-line query.
  expect(saved.locations["badges"]?.["lookup"]).toBe("SELECT card_id, visitor_profile_id FROM badges WHERE visitor_profile_id = :visitor_profile_id\n");
  expect(editedYaml(VISITOR, before, after).replace(/\r\n/g, "\n")).toContain("    lookup: >\n      SELECT card_id, visitor_profile_id\n      FROM badges WHERE visitor_profile_id = :visitor_profile_id\n");
  expect(saved.identifiers["access_group"]).toEqual({ via: "cards.access_group", unique: false });
  expect(editedYaml(VISITOR, before, after)).toContain("  access_group: { via: cards.access_group, unique: false }");
  expect(editedYaml(VISITOR, before, after)).toContain("    exposes: [card_id, visitor_profile_id]");
  expect(editedYaml(VISITOR, before, after)).toContain("# Other active visitors of the same type, newest first.");
});

// A lookup written by hand over several lines, as a literal block, with its own line breaks.
const HAND_WRITTEN = String.raw`    lookup: |
      SELECT account,
             direction, amount, posted_at
        FROM ledger_entries
       WHERE txn_id = :ledger_txn_id`;
const handWritten = (text: string) => text.replace(/ {4}lookup: >\r?\n {6}SELECT account, direction, amount, posted_at\r?\n {6}FROM ledger_entries WHERE txn_id = :ledger_txn_id/, HAND_WRITTEN.replace(/\n/g, text.includes("\r\n") ? "\r\n" : "\n"));
const lookupOf = (saved: string, location: string) => (parse(saved) as { locations: Record<string, Record<string, unknown>> }).locations[location]?.["lookup"];
const withLocation = (draft: EntityDraft, name: string, change: (l: DraftLocation) => DraftLocation): EntityDraft => ({ ...draft, locations: draft.locations.map((l) => (l.name === name ? change(l) : l)) });

test("a location changed but not its lookup keeps the lookup byte for byte, line breaks and block style", () => {
  const text = handWritten(TOPUP);
  expect(text).toContain("       WHERE txn_id = :ledger_txn_id");
  const before = openEntity(text, wallet, ["checkout_api"]);
  expect(before.locations.find((l) => l.name === "ledger")?.kept).toBeUndefined();
  for (const after of [withLocation(before, "ledger", (l) => ({ ...l, title: "Ledger lines" })), withLocation(before, "ledger", (l) => ({ ...l, maxRows: 50 }))]) {
    const saved = editedYaml(text, before, after);
    expect(saved).not.toBe(text);
    expect(saved.replace(/\r\n/g, "\n")).toContain(HAND_WRITTEN);
  }
});

test("a lookup whose text changes is written as a block in its own style, never onto one line", () => {
  const text = handWritten(TOPUP);
  const before = openEntity(text, wallet, ["checkout_api"]);
  // One column fewer: the literal block stays literal, its new text over several lines.
  const fewer = withLocation(before, "ledger", (l) => ({ ...l, columns: l.columns.map((c) => (c.column === "direction" ? { ...c, selected: false } : c)) }));
  const saved = editedYaml(text, before, fewer).replace(/\r\n/g, "\n");
  expect(saved).toContain("    lookup: |\n      SELECT account, amount, posted_at\n      FROM ledger_entries WHERE txn_id = :ledger_txn_id\n    cardinality: many");
  expect(openEntity(saved, wallet, ["checkout_api"]).locations.find((l) => l.name === "ledger")?.columns.filter((c) => c.selected).map((c) => c.column)).toEqual(["account", "amount", "posted_at"]);
  // The record's folded lookup, still longer than a line with a column fewer: folded, wrapped,
  // and reading back as the one-line query.
  const more = withLocation(before, "record", (l) => ({ ...l, columns: l.columns.map((c) => (c.column === "app_version" ? { ...c, selected: false } : c)) }));
  const wider = editedYaml(text, before, more).replace(/\r\n/g, "\n");
  const block = /\n {4}lookup: >\n((?: {6}.+\n)+)/.exec(wider)?.[1] ?? "";
  expect(block.split("\n").filter(Boolean).length).toBeGreaterThan(1);
  for (const line of block.split("\n")) expect(line.length).toBeLessThanOrEqual(100);
  expect(String(lookupOf(wider, "record")).trim()).not.toContain("\n");
  expect(String(lookupOf(wider, "record")).trim()).toMatch(/^SELECT id AS topup_id, .+ FROM topups WHERE id = :topup_id$/);
  // A short lookup on one line stays on one.
  const short = TOPUP.replace(/ {4}lookup: >\r?\n {6}SELECT id, payment_id, event_type, received_at\r?\n {6}FROM provider_webhooks/, "    lookup: SELECT id, payment_id, event_type, received_at FROM provider_webhooks");
  const opened = openEntity(short, wallet, ["checkout_api"]);
  const oneLess = withLocation(opened, "webhook", (l) => ({ ...l, columns: l.columns.map((c) => (["event_type", "payment_id"].includes(c.column) ? { ...c, selected: false } : c)) }));
  expect(editedYaml(short, opened, oneLess)).toContain("    lookup: SELECT id, received_at FROM provider_webhooks WHERE payment_id = :provider_payment_id\n".replace("\n", short.includes("\r\n") ? "\r\n" : "\n"));
});

test("an identifier changed inside its one-line map is written with its change, not as it was", () => {
  const before = openEntity(TOPUP, wallet, ["checkout_api"]);
  const after = { ...before, identifiers: before.identifiers.map((i) => (i.name === "ledger_txn_id" ? { ...i, pattern: "^lt_[0-9a-z]{8}$" } : i)) };
  const saved = editedYaml(TOPUP, before, after);
  expect((parse(saved) as { identifiers: Record<string, { pattern?: string }> }).identifiers["ledger_txn_id"]?.pattern).toBe("^lt_[0-9a-z]{8}$");
  expect(saved.split("ledger_txn_id:")[0]).toBe(TOPUP.split("ledger_txn_id:")[0]);
});

test("a lookup the graph can't edit is kept, with why, and saved as written", () => {
  const joined = TOPUP.replace("FROM ledger_entries WHERE txn_id = :ledger_txn_id", "FROM ledger_entries e JOIN accounts a ON a.id = e.account WHERE e.txn_id = :ledger_txn_id");
  const draft = openEntity(joined, wallet, ["checkout_api"]);
  const ledger = draft.locations.find((l) => l.name === "ledger");
  expect(ledger?.kept).toBe("its lookup is more than one table filtered by one key, such as a join or a time window");
  expect(ledger?.keyFrom).toEqual({ location: "record", field: "ledger_txn_id" });
  const after = { ...draft, locations: draft.locations.map((l) => (l.name === "ledger" ? { ...l, title: "Changed" } : l)) };
  expect(editedYaml(joined, draft, after)).toBe(joined);
  for (const [lookup, why] of [
    ["SELECT COUNT(*) AS n FROM ledger_entries WHERE txn_id = :ledger_txn_id", "it selects an expression, not only columns"],
    ["SELECT account FROM ledger_entries WHERE txn_id = :topup_id", "its lookup takes a parameter other than its key"],
  ] as const) {
    const changed = TOPUP.replace(/SELECT account, direction, amount, posted_at\s+FROM ledger_entries WHERE txn_id = :ledger_txn_id/, lookup);
    expect(openEntity(changed, wallet, ["checkout_api"]).locations.find((l) => l.name === "ledger")?.kept, lookup).toBe(why);
  }
  const optional = TOPUP.replace(/ {4}cardinality: many(\r?\n) {4}max_rows: 20\r?\n(\r?\n) {2}ledger:/, "    cardinality: optional$1$2  ledger:");
  expect(openEntity(optional, wallet, ["checkout_api"]).locations.find((l) => l.name === "webhook")?.kept).toContain("optional");
});

test("a file that is not an entity says so", () => {
  expect(() => openEntity("probe: x\n", wallet, [])).toThrow("This file is not an entity");
});
