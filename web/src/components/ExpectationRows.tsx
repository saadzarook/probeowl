// Author: @SaadZarook
import type { ExpectationEvaluation } from "../api/client";

type ExpectationRow = NonNullable<ExpectationEvaluation["rows"]>[number];

/** "C177031: active, revoked", or the row's name alone when the rule compares nothing per row. */
export function rowText(row: ExpectationRow): string {
  const name = row.label ?? `${row.location} row ${row.row + 1}`;
  return row.left == null || row.right == null ? name : `${name}: ${row.left}, ${row.right}`;
}

/** The expectation as people read it: its title when the probe gives one, else its rule. */
export const expectationName = (evaluation: ExpectationEvaluation): string => evaluation.title ?? evaluation.expectation;

/** The indexes, in a location's evidence rows, of the rows failed expectations are about. */
export function failingRows(expectations: ExpectationEvaluation[], location: string): ReadonlySet<number> {
  const rows = expectations.filter((e) => e.result === "fail").flatMap((e) => e.rows ?? []);
  return new Set(rows.filter((r) => r.location === location).map((r) => r.row));
}

/** The rows a failed expectation is about, as the server reported them: masked values stay masked. */
export function ExpectationRows({ evaluation }: { evaluation: ExpectationEvaluation }) {
  const rows = evaluation.rows ?? [];
  if (rows.length === 0) return null;
  const more = (evaluation.rows_total ?? rows.length) - rows.length;
  return (
    // Not a ul: the expectation list's own rules for li (a flex row with padding) would apply.
    <div role="list" className="m-0 flex flex-col gap-1 p-0 text-sm text-muted" aria-label={`Rows of ${expectationName(evaluation)}`}>
      {rows.map((row) => (
        <div role="listitem" key={`${row.location}:${row.row}`} className="font-mono break-words">
          {rowText(row)}
        </div>
      ))}
      {more > 0 && <div role="listitem">and {more} more</div>}
    </div>
  );
}
