// Author: @SaadZarook
import type { CatalogReview, CatalogTable } from "./api/client";
import { buildRows, LABELS, labelTitle, sameName, suggestedEntry } from "./catalog";
import { isRest, type DraftLocation } from "./entityDraft";
import { tableOf, type ImportedTable } from "./followKeys";
import { linkFix, type Failure } from "./locationChecks";

// Fixes on the box (#166): what the catalog lacks for one location, shown on its box in the graph.
// A fix's panel says what it writes, then writes through the catalog's own preview (PUT
// …/catalog/tables/{connector}/{table}), as the Tables screen does. Nothing is written on a click alone.

/** One fix a box offers: the catalog entry it writes, and how the box and its panel describe it. */
export interface BoxFix {
  kind: "link" | "label";
  /** The line on the box, which is also the button: "Confirm label: Transaction". */
  title: string;
  /** What is wrong, in a sentence. */
  problem: string;
  /** What it writes to catalog.yaml, in short: "ledger_db.ledger_entries label transaction, posted_at time". */
  writes: string;
  entry: CatalogTable;
}

/**
 * The fix a location's box offers, if any. A missing link comes first: the save checks refuse the
 * location without it. A missing label is only suggested: the table is read either way, but without
 * a label none of the catalog's rules hold it.
 */
export function boxFix(location: DraftLocation, failures: Failure[], catalog: CatalogTable[], review: CatalogReview | undefined, tables: ImportedTable[], owner: string): BoxFix | undefined {
  const link = linkFix(location, failures, catalog, tables);
  if (link) {
    const { entry, column, to } = link;
    return {
      kind: "link",
      title: `Mark ${column} as a link`,
      problem: `The catalog does not call ${entry.table}.${column} a key, so a ${labelTitle(entry.label)} table may not be read by it. The entity graph followed it as a link to ${to.table}.${to.column}.`,
      writes: `${entry.connector}.${entry.table} ${column} link to ${to.connector}.${to.table}.${to.column}`,
      entry,
    };
  }
  return labelFix(location, catalog, review, tables, owner);
}

function labelFix(location: DraftLocation, catalog: CatalogTable[], review: CatalogReview | undefined, tables: ImportedTable[], owner: string): BoxFix | undefined {
  if (isRest(location)) return undefined;
  const table = tableOf(location, tables);
  if (table === undefined) return undefined;
  const same = (t: { connector: string; table: string }) => t.connector === location.connector && sameName(t.table, table.table);
  if (catalog.some(same)) return undefined;
  const row = buildRows(catalog, review).find(same);
  const suggestion = row?.suggestion;
  const entry = row && suggestedEntry(row, owner);
  if (!suggestion || !entry) return undefined;
  const title = labelTitle(suggestion.label);
  const why = suggestion.reasons.length > 0 ? ` (${suggestion.reasons.join("; ")})` : "";
  const rule = LABELS.find((l) => l.label === suggestion.label)?.sets ?? "";
  const columns = Object.entries(entry.columns).map(([name, c]) => `${name} ${c.roles.join(" ")}`);
  return {
    kind: "label",
    title: `Confirm label: ${title}`,
    problem: `${entry.table} has no confirmed label. Suggested: ${title}${why}. ${rule}`,
    writes: [`${entry.connector}.${entry.table} label ${entry.label}`, ...columns].join(", "),
    entry,
  };
}
