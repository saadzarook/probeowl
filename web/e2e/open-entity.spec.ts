// Author: @SaadZarook
import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { parse } from "yaml";
import { schemaSnapshots } from "../mocks/fixtures/catalog";
import { importedTables } from "../src/followKeys";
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
  expect(saved.locations["badges"]?.["lookup"]).toBe("SELECT card_id, visitor_profile_id FROM badges WHERE visitor_profile_id = :visitor_profile_id");
  expect(saved.identifiers["access_group"]).toEqual({ via: "cards.access_group", unique: false });
  expect(editedYaml(VISITOR, before, after)).toContain("  access_group: { via: cards.access_group, unique: false }");
  expect(editedYaml(VISITOR, before, after)).toContain("    exposes: [card_id, visitor_profile_id]");
  expect(editedYaml(VISITOR, before, after)).toContain("# Other active visitors of the same type, newest first.");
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
