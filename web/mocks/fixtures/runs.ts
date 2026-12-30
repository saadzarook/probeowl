// Author: @SaadZarook
import type { Run } from "../../src/api/client";
import type { components } from "../../src/api/schema";

const base: Omit<Run, "id" | "status" | "locations" | "finished_at"> = {
  application: "wallet",
  environment: "uat",
  probe: "topup_completed",
  probe_title: "Top-up completed",
  kind: "validate",
  probe_version: "3",
  entity: "topup",
  identifier: "topup_id",
  identifier_value: "tp_91f2c7",
  actor: { kind: "person", name: "s.khan" },
  started_at: "2026-01-01T10:00:00Z",
};

/** Rows as the contract types them: any JSON value per column. */
const rowsOf = (rows: Record<string, unknown>[]) => rows as Record<string, never>[];

const ledgerQuery = `SELECT account, direction, amount
FROM ledger_entries
WHERE txn_id = :ledger_txn_id
FETCH FIRST 100 ROWS ONLY`;

/** topup_completed on tp_91f2c7, partway: the record and payment are found, the rest still to come. */
export function runningValidateRun(id: string): Run {
  return {
    ...base,
    id,
    status: "running",
    finished_at: null,
    locations: [
      { location: "record", title: "Top-up record", outcome: "found" },
      { location: "payment", title: "Provider payment", outcome: "found" },
    ],
  };
}

/** topup_completed on tp_91f2c7, finished: Ledger is Missing, with its evidence. */
export function failedValidateRun(id: string): Run {
  return {
    ...base,
    id,
    status: "failed",
    finished_at: "2026-01-01T10:00:02Z",
    locations: [
      {
        location: "record", title: "Top-up record",
        outcome: "found",
        // As the runner stores it: the PII column masked before anything is kept.
        evidence: {
          connector: "wallet_db",
          query: "SELECT TOP (2) id AS topup_id, amount, currency, status, provider_payment_id, ledger_txn_id, customer_email, created_at\nFROM topups WHERE id = ?",
          parameters: { topup_id: "tp_91f2c7" },
          guards: ["single SELECT", "row cap 1 (one extra row is read to tell if there are more)"],
          rows: rowsOf([{ topup_id: "tp_91f2c7", amount: "500.00", currency: "USD", status: "succeeded", provider_payment_id: "pay_7hq2m9", ledger_txn_id: "lt_55e1a0", customer_email: "[masked]", created_at: "2026-01-01T09:58:41" }]),
          rows_total: 1,
          started_at: "2026-01-01T10:00:00Z",
          duration_ms: 12,
        },
      },
      { location: "payment", title: "Provider payment", outcome: "found" },
      {
        location: "webhook", title: "Webhook deliveries",
        outcome: "found",
        evidence: {
          connector: "wallet_db",
          query: "SELECT TOP (101) id, payment_id, event, received_at\nFROM provider_webhooks WHERE payment_id = ?",
          parameters: { provider_payment_id: "pay_7hq2m9" },
          guards: ["single SELECT", "row cap 100 (one extra row is read to tell if there are more)"],
          rows: rowsOf([
            { id: 8801, payment_id: "pay_7hq2m9", event: "payment.captured", received_at: "2026-01-01T09:58:44" },
            { id: 8802, payment_id: "pay_7hq2m9", event: "payment.captured", received_at: "2026-01-01T09:58:49" },
          ]),
          rows_total: 2,
          started_at: "2026-01-01T10:00:01Z",
          duration_ms: 9,
        },
      },
      {
        location: "ledger", title: "Ledger entries",
        outcome: "missing",
        reason: "0 rows, expected exactly 2",
        evidence: {
          connector: "ledger_db",
          query: ledgerQuery,
          parameters: { ledger_txn_id: "lt_55e1a0" },
          guards: ["Replica lag 0.4 s", "Timeout 2 s", "Rows ≤ 100"],
          rows: [],
          rows_total: 0,
          started_at: "2026-01-01T10:00:01Z",
          duration_ms: 61,
        },
      },
    ],
    expectations: [
      { step: 0, expectation: "record.status in ['succeeded', 'failed', 'pending']", result: "pass", detail: "succeeded", not_applicable: false },
      { step: 1, expectation: "payment.amount == record.amount", result: "pass", detail: "500.00 = 500.00", not_applicable: false },
      { step: 2, expectation: "count(webhook) >= 1", result: "pass", detail: "2", not_applicable: false },
      { step: 3, expectation: "count(ledger) == 2", result: "fail", detail: "got 0", not_applicable: false },
      { step: 3, expectation: "sum(ledger.amount where direction == 'credit') == sum(ledger.amount where direction == 'debit')", result: "skip", detail: "no ledger rows to compare", not_applicable: false },
    ],
  };
}

/** topup_completed on tp_lagunk in Production: ledger_db's lag is unknown, so the Missing ledger may only be late. */
export function lateValidateRun(id: string): Run {
  const failed = failedValidateRun(id);
  const caveat = "replica lag unknown, the record may not have arrived yet";
  return {
    ...failed,
    environment: "prod",
    identifier_value: "tp_lagunk",
    investigation: { reason: "incident", reference: "WALLET-482" },
    warnings: ["Replica lag unknown for ledger_db (missing REPLICA MONITOR): Missing results can't be confirmed fresh"],
    caveat: "replica lag unknown: 1 Missing result may not have arrived yet",
    locations: (failed.locations ?? []).map((l) => (l.location === "ledger" ? { ...l, caveat } : l)),
    expectations: (failed.expectations ?? []).map((e) =>
      e.expectation === "count(ledger) == 2" ? { ...e, caveat: "reads a Missing record that may not have arrived yet: replica lag unknown" } : e,
    ),
  };
}

/** topup_completed on tp_halted: a kill switch stopped it after its first location, so nothing was checked. */
export function stoppedValidateRun(id: string): Run {
  const failed = failedValidateRun(id);
  return {
    ...failed,
    status: "not_checked",
    expectations: [],
    locations: (failed.locations ?? []).slice(0, 1),
    stop_reason: "stopped by the kill switch on connector wallet_db: replica on fire",
  };
}

/** topup_completed on tp_nohook: the ledger check fails, and the webhooks could not be read (#82). */
export function partialValidateRun(id: string): Run {
  const failed = failedValidateRun(id);
  const reason = "the API did not answer";
  return {
    ...failed,
    locations: (failed.locations ?? []).map((l) => (l.location === "webhook" ? { ...l, outcome: "error", reason } : l)),
    expectations: (failed.expectations ?? []).map((e) =>
      e.expectation === "count(webhook) >= 1" ? { ...e, result: "skip", detail: `needs webhook, which is Error (${reason})` } : e,
    ),
  };
}

/**
 * topup_completed on tp_noread: ledger_db could not be read. Nothing failed, but two expectations
 * need the ledger, so the run is Not checked (#81), not Failed.
 */
export function unreadableValidateRun(id: string): Run {
  const failed = failedValidateRun(id);
  const reason = "the connection was refused or could not be made; check the database is up and the binding is right";
  return {
    ...failed,
    status: "not_checked",
    locations: (failed.locations ?? []).map((l) => (l.location === "ledger" ? { ...l, outcome: "error", reason, caveat: null } : l)),
    expectations: (failed.expectations ?? []).map((e) =>
      e.expectation.includes("ledger") ? { ...e, result: "skip", detail: `needs ledger, which is Error (${reason})` } : e,
    ),
  };
}

/**
 * A draft run on tp_busy: the root lookup met a lock, so SQL Server refused it at once and every
 * other location is Blocked (#318). Nothing was read, which is not the same as nothing Found.
 */
export function lockedDraftRun(id: string): Run {
  const failed = failedValidateRun(id);
  const reason = "a lock was not granted in time: another session holds it";
  return {
    ...failed,
    status: "not_checked",
    subject: "tp_busy",
    locations: (failed.locations ?? []).map((l) =>
      l.location === "record" ? { location: l.location, title: l.title, outcome: "error", reason } : { location: l.location, title: l.title, outcome: "blocked", reason: "needs record, which is Error" },
    ),
    expectations: [],
  };
}

/** topup_completed on tp_paused: the circuit breaker for ledger_db is open, so the run is skipped. */
export function skippedValidateRun(id: string): Run {
  return {
    ...base,
    id,
    status: "skipped",
    skip_reason: "ledger_db is paused: replica lag 120 s (max 60 s); paused for another 42 s",
    finished_at: "2026-01-01T10:00:01Z",
    locations: [],
  };
}

type RunSummary = components["schemas"]["RunSummary"];

const summary = (id: string, minute: number, changes: Partial<RunSummary> = {}): RunSummary => ({
  id,
  application: "wallet",
  environment: "uat",
  probe: "topup_completed",
  probe_title: "Top-up completed",
  kind: "validate",
  draft: false,
  identifier: "topup_id",
  identifier_value: "tp_91f2c7",
  subject: "tp_91f2c7",
  status: "failed",
  actor: "s.khan",
  reason: "incident",
  reference: "WALLET-482",
  started_at: `2026-11-08T10:${String(minute).padStart(2, "0")}:00Z`,
  finished_at: `2026-11-08T10:${String(minute).padStart(2, "0")}:02Z`,
  ...changes,
});

/** Wallet's runs in UAT, newest first, in two pages: each kind of row the Runs list shows. */
export const walletRunPages: RunSummary[][] = [
  [
    summary("run_demo", 50),
    summary("run_draft", 45, { draft: true, status: "passed", subject: "tp_91f2b9", identifier_value: "tp_91f2b9", reason: "proactive_check", reference: null }),
    summary("run_stopped", 40, { status: "not_checked", stop_reason: "stopped by the global kill switch: replica on fire" }),
  ],
  [
    summary("run_late", 30, { caveat: "replica lag unknown: 1 Missing result may not have arrived yet" }),
    summary("run_email", 20, { identifier: "provider_payment_id", identifier_value: "[masked]", subject: null, status: "ambiguous", finished_at: "2026-11-08T10:20:01Z" }),
  ],
];
