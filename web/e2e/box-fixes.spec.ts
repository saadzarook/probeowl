// Author: @SaadZarook
import { expect, test } from "@playwright/test";
import { schemaSnapshots, walletCatalog } from "../mocks/fixtures/catalog";
import { walletReviewTables } from "../mocks/fixtures/review";
import type { CatalogReview, Run } from "../src/api/client";
import { boxFix } from "../src/boxFixes";
import type { DraftLocation } from "../src/entityDraft";
import { importedTables, linkedLocation, rootLocation, type ImportedTable } from "../src/followKeys";
import { patternMatches, sampleValue, suggestPattern } from "../src/patterns";

// Fixes on the box and identifiers by ticking (#166), with no page: which fix a box offers and what
// it writes, and the pattern a sample's value suggests.

const wallet = importedTables(schemaSnapshots.filter((s) => s.application === "wallet" && s.environment === "prod"));
const review: CatalogReview = { application: "wallet", unconfirmed: 4, drifted: 1, tables: walletReviewTables() };
const table = (tables: ImportedTable[], name: string) => {
  const found = tables.find((t) => t.table === name);
  if (!found) throw new Error(`no table ${name} in the fixtures`);
  return found;
};

test("a table with no confirmed label offers its suggested label on its box, saying what it writes", () => {
  const history = rootLocation(table(wallet, "topup_status_history"), wallet, walletCatalog.tables, "topup_id");
  const fix = boxFix(history, [], walletCatalog.tables, review, wallet, "payments-team");
  expect(fix?.kind).toBe("label");
  expect(fix?.title).toBe("Confirm label: Audit");
  expect(fix?.problem).toContain("topup_status_history has no confirmed label. Suggested: Audit (name ends in _history; changed_at and status columns).");
  expect(fix?.writes).toBe("wallet_db.topup_status_history label audit, id primary_key, topup_id link, status status, changed_at time");
  // The suggestion as it is, its link with where it points, under the application's owner.
  expect(fix?.entry).toMatchObject({ connector: "wallet_db", table: "topup_status_history", label: "audit", owner: "payments-team" });
  expect(fix?.entry.columns["topup_id"]).toEqual({ roles: ["link"], links_to: { connector: "wallet_db", table: "topups", column: "id" } });
});

test("a confirmed table, a table with nothing suggested and a REST location offer no label fix", () => {
  const topups = rootLocation(table(wallet, "topups"), wallet, walletCatalog.tables, "topup_id");
  expect(boxFix(topups, [], walletCatalog.tables, review, wallet, "payments-team")).toBeUndefined();
  const history = rootLocation(table(wallet, "topup_status_history"), wallet, walletCatalog.tables, "topup_id");
  const nothing: CatalogReview = { ...review, tables: review.tables.map((t) => ({ ...t, suggestion: null })) };
  expect(boxFix(history, [], walletCatalog.tables, nothing, wallet, "payments-team")).toBeUndefined();
  expect(boxFix(history, [], walletCatalog.tables, undefined, wallet, "payments-team")).toBeUndefined();
  const rest: DraftLocation = { ...history, connector: "checkout_api", path: "/payments", table: "", columns: [] };
  expect(boxFix(rest, [], walletCatalog.tables, review, wallet, "payments-team")).toBeUndefined();
});

test("a missing link comes before a missing label: the save checks refuse the location without it", () => {
  const wallets = rootLocation(table(wallet, "wallets"), wallet, walletCatalog.tables, "wallet_id");
  // wallets itself has no confirmed label: Master is suggested.
  expect(boxFix(wallets, [], walletCatalog.tables, review, wallet, "payments-team")?.title).toBe("Confirm label: Master");
  const link = { from: { location: "wallets", column: "user_id" }, to: { connector: "wallet_db", table: "topups", column: "user_id" }, reason: "same name" as const };
  const topups = linkedLocation(link, wallets, "wallet_id", wallet, walletCatalog.tables, [wallets], 1000);
  if (!topups) throw new Error("topups was not added");
  const failures = [{ check: "Time filter", message: "topups is a Transaction table" }];
  const fix = boxFix(topups, failures, walletCatalog.tables, review, wallet, "payments-team");
  expect(fix?.kind).toBe("link");
  expect(fix?.title).toBe("Mark user_id as a link");
  expect(fix?.writes).toBe("wallet_db.topups user_id link to wallet_db.wallets.user_id");
  expect(fix?.problem).toContain("so a Transaction table may not be read by it");
  // Without the time filter's failure, a confirmed table has nothing to fix.
  expect(boxFix(topups, [], walletCatalog.tables, review, wallet, "payments-team")).toBeUndefined();
});

test("a pattern is suggested from an ID's shape: its letter prefix as it is, the rest by character class and length", () => {
  const cases: [string, string][] = [
    ["tp_91f2c7", "^tp_[0-9a-z]{6}$"],
    ["pay_7h2k9q", "^pay_[0-9a-z]{6}$"],
    ["lt_4m8x2c", "^lt_[0-9a-z]{6}$"],
    ["VP00012931", String.raw`^VP\d{8}$`],
    ["C104577", String.raw`^C\d{6}$`],
    ["u_88213", String.raw`^u_\d{5}$`],
    ["42", String.raw`^\d{2}$`],
    ["ORD-2026-AB12", String.raw`^ORD-\d{4}-[0-9A-Z]{4}$`],
    ["3f2a9c1e-8b4d-4e6f-a1b2-c3d4e5f6a7b8", "^[0-9a-z]{8}-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{12}$"],
    ["v1.2", String.raw`^[0-9a-z]{2}\.\d{1}$`],
  ];
  for (const [value, pattern] of cases) {
    expect(suggestPattern(value), value).toBe(pattern);
    // Every suggestion finds the value it came from.
    expect(new RegExp(pattern).test(value), value).toBe(true);
  }
});

test("no pattern is suggested from a masked value, or from one that isn't an ID", () => {
  for (const value of ["[masked]", "", "v.okafor@example.com", "two words", "x".repeat(65), "50%"]) expect(suggestPattern(value), value).toBeUndefined();
});

test("the sample's value is read from the run's rows: the first one there, its field matched without case", () => {
  const run = {
    locations: [
      { location: "topups", title: "Topups", outcome: "found", evidence: { connector: "wallet_db", query: "", rows: [{ TOPUP_ID: "tp_91f2c7" }] } },
      { location: "cards", title: "Cards", outcome: "found", evidence: { connector: "access_db", query: "", rows: [{ card_id: null }, { card_id: 104577 }] } },
      { location: "webhooks", title: "Webhooks", outcome: "missing", evidence: { connector: "wallet_db", query: "", rows: [] } },
    ],
  } as unknown as Run;
  expect(sampleValue(run, "topups", "topup_id")).toBe("tp_91f2c7");
  expect(sampleValue(run, "cards", "card_id")).toBe("104577");
  expect(sampleValue(run, "webhooks", "payment_id")).toBeUndefined();
  expect(sampleValue(run, "topups", "status")).toBeUndefined();
  expect(sampleValue(undefined, "topups", "topup_id")).toBeUndefined();
});

test("a pattern a person wrote is checked against the sample's value; one that can't be read is neither", () => {
  expect(patternMatches("^tp_[0-9a-z]{6}$", "tp_91f2c7")).toBe(true);
  expect(patternMatches(String.raw`^TP\d+$`, "tp_91f2c7")).toBe(false);
  expect(patternMatches("^(tp", "tp_91f2c7")).toBeUndefined();
});
