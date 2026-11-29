// Author: @SaadZarook
import { parse } from "yaml";
import type { LocationResult, Run } from "../../src/api/client";
import { draftRun } from "./probeChecks";

// The entity graph's sample lookups (#163), answered from the draft entity that was sent, as the
// runner would read each location: a sample ending in zeros isn't there (the root is Missing and
// every other location Blocked); a webhook table has no row, the fault the graph exists to show
// before any probe is written; every other location is Found, one row or two.

interface DraftLocation {
  title?: string;
  using?: string;
  lookup?: string;
  key_from?: string;
  cardinality?: string;
  exposes?: string[];
  pii?: string[];
  each?: Record<string, DraftLocation & { max_fanout?: number }>;
}

const NOT_THERE = /0{5,}$/;

// What a REST API answers, whatever the path: as the runner returns it, a field the location doesn't
// expose is masked whole, under its name (#165).
const REST_ANSWER: Record<string, unknown> = { id: "pay_7hq2m9", status: "captured", amount: "500.00", currency: "USD", customer: { tier: "gold" } };

function restRow(location: DraftLocation): Record<string, unknown> {
  const shown = new Set(location.exposes ?? []);
  return Object.fromEntries(Object.entries(REST_ANSWER).map(([field, value]) => [field, shown.has(field) ? value : "[masked]"]));
}

// What a SQL location's columns hold for the sample, as the examples' data looks: the patterns the
// entity graph suggests come from these (#166). Any other column holds its name and the row's number.
const SQL_VALUES: Record<string, string[]> = {
  provider_payment_id: ["pay_7h2k9q"],
  ledger_txn_id: ["lt_4m8x2c"],
  user_id: ["u_88213"],
  card_id: ["C104577", "C104578"],
  status: ["succeeded"],
  amount: ["500.00"],
  email: ["v.okafor@example.com"],
};

/** The fields a SELECT returns: each column, or its alias. */
function selected(lookup: string): string[] {
  const list = /^SELECT (.+?) FROM /i.exec(lookup)?.[1] ?? "";
  return list.split(",").map((c) => c.trim().split(/ AS /i).at(-1) ?? c.trim()).filter(Boolean);
}

/** A SQL row as the runner returns it: the root key is the sample, and PII is masked. */
function sqlRow(location: DraftLocation, sample: Sample, row: number): Record<string, unknown> {
  const masked = new Set([...(location.pii ?? []), ...sample.pii]);
  return Object.fromEntries(
    selected(location.lookup ?? "").map((field) => {
      if (masked.has(field)) return [field, "[masked]"];
      if (field === sample.rootKey) return [field, sample.value];
      const values = SQL_VALUES[field];
      return [field, values ? (values[row] ?? values[0]) : `${field}-${row + 1}`];
    }),
  );
}

/** What a sample's rows are made from: its value, the root key it is, and the entity's PII fields. */
interface Sample {
  value: string;
  rootKey: string;
  pii: string[];
}

function evidence(location: DraftLocation, count: number, sample: Sample): NonNullable<LocationResult["evidence"]> {
  const rest = (location.lookup ?? "").startsWith("GET ");
  return {
    connector: location.using ?? "",
    query: location.lookup ?? "",
    rows: Array.from({ length: count }, (_, i) => (rest ? restRow(location) : sqlRow(location, sample, i))),
    rows_total: count,
    started_at: "2026-11-22T10:00:00Z",
    duration_ms: 12,
  };
}

/** A sample lookup of a draft entity: running at first, then each location's outcome. */
export function sampleRun(id: string, entityYaml: string, value: string, running: boolean): Run {
  const entity = parse(entityYaml) as { entity?: string; root_key?: string; identifiers?: Record<string, { pii?: boolean; via?: string }>; locations?: Record<string, DraftLocation> };
  const sample: Sample = {
    value,
    rootKey: entity.root_key ?? "",
    // As the runner masks a PII identifier: under its name, and as the field its via names.
    pii: Object.entries(entity.identifiers ?? {}).flatMap(([name, i]) => (i.pii ? [name, ...(i.via ? [i.via.split(".").at(-1) ?? ""] : [])] : [])),
  };
  const locations = Object.entries(entity.locations ?? {});
  const root = locations[0]?.[0];
  const missingRoot = NOT_THERE.test(value);
  const results: LocationResult[] = locations.flatMap(([name, location]): LocationResult[] => {
    const own = ownResult(name, location);
    if (own.outcome !== "found") return [own];
    // A fan-out, once for each of the two rows, up to max_fanout: the second has no row.
    const each = Object.entries(location.each ?? {}).flatMap(([child, spec]) =>
      Array.from({ length: Math.min(2, spec.max_fanout ?? 2) }, (_, row): LocationResult =>
        row === 0
          ? { location: child, title: spec.title ?? child, parent: name, row, outcome: "found", evidence: evidence(spec, 1, sample) }
          : { location: child, title: spec.title ?? child, parent: name, row, outcome: "missing", reason: "no row", evidence: evidence(spec, 0, sample) },
      ),
    );
    return [own, ...each];
  });
  function ownResult(name: string, location: DraftLocation): LocationResult {
    const title = location.title ?? name;
    if (missingRoot && name === root) return { location: name, title, outcome: "missing", reason: `no row for ${value}`, evidence: evidence(location, 0, sample) };
    if (missingRoot) return { location: name, title, outcome: "blocked", reason: `${root} is Missing` };
    if (/webhook/.test(location.lookup ?? "")) return { location: name, title, outcome: "missing", reason: "no row", evidence: evidence(location, 0, sample) };
    return { location: name, title, outcome: "found", evidence: evidence(location, location.cardinality === "many" ? 2 : 1, sample) };
  }
  const base = draftRun(id);
  return {
    ...base,
    probe: `${entity.entity ?? "entity"}_sample`,
    kind: "inspect",
    entity: entity.entity ?? "entity",
    subject: value,
    identifier_value: value,
    status: running ? "running" : missingRoot ? "failed" : "passed",
    locations: running ? [] : results,
    expectations: running ? [] : [{ step: 0, expectation: `count(${root}) >= 1`, result: missingRoot ? "fail" : "pass", detail: missingRoot ? "0" : "1", not_applicable: false }],
    not_applicable: [],
    caveat: null,
  };
}
