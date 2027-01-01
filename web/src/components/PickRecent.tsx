// Author: @SaadZarook
import { useMutation } from "@tanstack/react-query";
import { useId } from "react";
import { listRecentSubjects, PasswordMissingError, type ListRecentSubjects, type Reason } from "../api/client";
import { Button } from "../ui";
import { RunNeedsPassword } from "./RunNeedsPassword";

interface PickRecentProps {
  application: string;
  /** The entity's id; with `draft`, the id its unsaved YAML gives it. */
  entity: string;
  /** What one subject is called, such as Top-up; the entity's id when it has no title yet. */
  title: string;
  environment: { name: string; title: string; production: boolean } | undefined;
  /** The entity's YAML as edited in the graph, when it is not saved. */
  draft?: string;
  /** Why it is read: asked of the person in Production, a proactive check elsewhere. */
  reason: Reason | "";
  reference: string;
  /** Why it cannot be asked for yet, such as a root table not chosen. */
  notYet?: string;
  /** The IDs already chosen, shown as such. */
  chosen: string[];
  onPick: (subject: string) => void;
}

/**
 * The sample picker (docs/v0.4.md): the entity's newest root keys, to choose a sample or an example
 * from. Nothing is read until the button is pressed, in any environment; the backend refuses a root
 * key that is PII, and returns no other column. It finds recent records, never healthy ones.
 */
export function PickRecent({ application, entity, title, environment, draft, reason, reference, notYet, chosen, onPick }: PickRecentProps) {
  const listId = useId();
  const list = useMutation({
    mutationFn: (asked: { application: string; entity: string; body: ListRecentSubjects }) => listRecentSubjects(asked.application, asked.entity, asked.body),
  });
  const production = environment?.production === true;
  const missing = notYet ?? (environment === undefined ? "Choose an environment first." : reason === "" ? "A reason first." : production && reference.trim() === "" ? "In Production, a reason and a reference first." : undefined);
  // Only the listing asked for with what is on the screen now: another entity's is never shown.
  const asked = list.variables;
  const current = asked !== undefined && asked.application === application && asked.entity === entity && asked.body.environment === environment?.name;
  const found = current ? list.data : undefined;
  const error = current && !(list.error instanceof PasswordMissingError) ? list.error : null;

  function ask() {
    if (missing !== undefined || environment === undefined || reason === "") return;
    list.mutate({
      application,
      entity,
      body: {
        environment: environment.name,
        investigation: { reason, ...(reference.trim() ? { reference: reference.trim() } : {}) },
        ...(draft !== undefined ? { draft } : {}),
      },
    });
  }

  return (
    <div className="pick-recent min-w-0">
      <Button type="button" variant="outline" disabled={missing !== undefined || list.isPending} disabledReason={list.isPending ? undefined : missing} aria-controls={listId} onClick={ask}>
        {list.isPending ? "Listing…" : `Pick a recent one${environment ? ` in ${environment.title}` : ""}`}
      </Button>
      <div id={listId} className="min-w-0">
        {found && found.subjects.length === 0 && (
          <p className="hint" role="status">
            No {title} found{found.window ? ` in the last ${days(found.window)}` : ""}. Type or paste an ID instead.
          </p>
        )}
        {found && found.subjects.length > 0 && (
          <section aria-label={`Recent ${title} records`} className="mt-2 min-w-0">
            <p className="hint m-0" role="status">
              The {found.subjects.length} most recent by <code className="font-mono">{found.ordered_by}</code>
              {found.window ? `, from the last ${days(found.window)}` : ""}. Recent, not checked: nothing here says a record is healthy.
            </p>
            <ul className="m-0 mt-2 flex min-w-0 list-none flex-wrap gap-2 p-0">
              {found.subjects.map((subject) => {
                const taken = chosen.includes(subject);
                return (
                  <li key={subject} className="min-w-0">
                    <Button type="button" variant="outline" className="max-w-full break-all font-mono" disabled={taken} disabledReason="Already chosen" onClick={() => onPick(subject)}>
                      {subject}
                      {taken && <span className="sr-only"> (already chosen)</span>}
                    </Button>
                  </li>
                );
              })}
            </ul>
            <details className="mt-2 min-w-0 text-sm">
              <summary>How these were found</summary>
              <p className="m-0 mt-2 text-muted">One query on {found.evidence.connector}, written by ProbeOwl, audited with your name. It reads the key and no other column.</p>
              <pre className="mt-2 max-w-full overflow-x-auto whitespace-pre-wrap break-words font-mono text-xs" tabIndex={0} aria-label="The query sent">
                {found.evidence.query}
              </pre>
              {Object.keys(found.evidence.parameters ?? {}).length > 0 && (
                <p className="m-0 font-mono text-xs text-muted">
                  {Object.entries(found.evidence.parameters ?? {})
                    .map(([name, value]) => `:${name} = ${String(value)}`)
                    .join(", ")}
                </p>
              )}
              <ul className="m-0 mt-2 list-disc pl-6 text-xs text-muted">
                {(found.evidence.guards ?? []).map((guard) => (
                  <li key={guard} className="break-words">
                    {guard}
                  </li>
                ))}
              </ul>
            </details>
          </section>
        )}
        {error && (
          <div role="alert" className="form-error mt-2">
            <p>{error.message}</p>
            <Button type="button" variant="outline" onClick={ask} disabled={missing !== undefined}>
              Retry
            </Button>
          </div>
        )}
      </div>
      {current && <RunNeedsPassword error={list.error} request={{ application, environment: asked.body.environment }} onRerun={ask} />}
    </div>
  );
}

/** A window such as 7d, in words. */
function days(window: string): string {
  const count = Number.parseInt(window, 10);
  return window.endsWith("d") && Number.isFinite(count) ? `${count} days` : window;
}
