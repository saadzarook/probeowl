// Author: @SaadZarook
import type { LocationResult } from "../api/client";
import { type Column, ListOrTable } from "../ui";
import { showValue } from "./AmbiguousMatches";

type Row = Record<string, unknown>;

function show(value: unknown): string {
  return typeof value === "string" ? value : JSON.stringify(value);
}

/**
 * The rows a lookup returned, exactly as the API gives them: already masked by the runner, so
 * nothing here can show what a run did not store. A table in its own scrolling frame from 768 px,
 * cards below it (#210).
 */
function EvidenceRows({ title, rows, total, failing }: { title: string; rows: Row[]; total: number; failing: ReadonlySet<number> }) {
  if (rows.length === 0) return null;
  const names = [...new Set(rows.flatMap((row) => Object.keys(row)))];
  const marked = rows.some((_, index) => failing.has(index));
  const columns: Column<{ row: Row; index: number }>[] = [
    // In words as well as shade: which rows a failed expectation is about (#211).
    ...(marked ? [{ header: "Check", cell: ({ index }: { index: number }) => (failing.has(index) ? "Fails" : "") }] : []),
    ...names.map((name) => ({ header: name, cell: ({ row }: { row: Row }) => showValue(row[name]) })),
  ];
  return (
    <div className="evidence-rows">
      <div className="table-scroll" tabIndex={0} role="group" aria-label={`Rows of ${title}`}>
        <ListOrTable
          label={`Rows of ${title}`}
          rows={rows.map((row, index) => ({ row, index }))}
          rowKey={(r) => r.index}
          columns={columns}
          empty="No rows."
          highlight={(r) => (failing.has(r.index) ? "missing" : undefined)}
        />
      </div>
      {marked && <p className="hint">Fails: a row a failed expectation is about.</p>}
      {total > rows.length && (
        <p className="hint">
          Showing {rows.length} of {total}
        </p>
      )}
    </div>
  );
}

const NONE: ReadonlySet<number> = new Set();

interface EvidencePanelProps {
  title: string;
  location: Pick<LocationResult, "evidence" | "reason">;
  /** Draw the rows too. Off where the screen already shows them beside the panel. */
  rows?: boolean;
  /** The indexes of the rows a failed expectation is about, to mark them. */
  failing?: ReadonlySet<number> | undefined;
}

/** The exact query, parameters, guards and result behind one location's outcome. */
export function EvidencePanel({ title, location, rows = true, failing = NONE }: EvidencePanelProps) {
  const evidence = location.evidence;
  return (
    <section className="evidence" aria-label={`Evidence: ${title}`}>
      <h3>Evidence · {title}</h3>
      {!evidence ? (
        <p className="hint">No lookup ran{location.reason ? `: ${location.reason}` : "."}</p>
      ) : (
        <>
          <p className="hint">{evidence.connector}</p>
          <pre className="query">{evidence.query}</pre>
          {evidence.parameters && Object.keys(evidence.parameters).length > 0 && (
            <p className="hint">
              {Object.entries(evidence.parameters)
                .map(([name, v]) => `:${name} = ${show(v)}`)
                .join(" · ")}
            </p>
          )}
          {evidence.guards && evidence.guards.length > 0 && (
            <ul className="guards">
              {evidence.guards.map((g) => (
                <li key={g}>{g}</li>
              ))}
            </ul>
          )}
          <p>
            Result: <strong>{evidence.rows_total ?? evidence.rows?.length ?? 0} rows</strong> in {evidence.duration_ms} ms
          </p>
          {rows && <EvidenceRows title={title} rows={evidence.rows ?? []} total={evidence.rows_total ?? evidence.rows?.length ?? 0} failing={failing} />}
        </>
      )}
    </section>
  );
}
