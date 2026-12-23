// Author: @SaadZarook
import { GitHint } from "./GitHint";
import { Button, buttonClass } from "../ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link as RouterLink } from "react-router-dom";
import { confirmTable, type ApplicationSummary, type EnvironmentSummary } from "../api/client";
import { useCatalog, useCatalogReview, useImportSchema } from "../api/useCatalog";
import { buildRows, labelTitle, suggestedEntry } from "../catalog";

interface ConfirmSuggestedProps {
  application: ApplicationSummary;
  connector: string;
  environment: EnvironmentSummary;
}

/** After a connection is added: import its schema, then confirm every suggested label at once, or one by one on Tables. */
export function ConfirmSuggested({ application, connector, environment }: ConfirmSuggestedProps) {
  const client = useQueryClient();
  const run = useImportSchema(application.name, environment.name);
  const catalog = useCatalog(application.name);
  const review = useCatalogReview(application.name);
  const rows = buildRows(catalog.data?.tables ?? [], review.data).filter((r) => r.connector === connector);
  const suggested = rows.filter((r) => r.confirmed === undefined && r.suggestion);

  // Each table as every confirmation is: a preview, then exactly that, one after another. One
  // table refused doesn't stop the rest: it is named with its reason, to finish on Tables (#208).
  const confirmAll = useMutation({
    mutationFn: async () => {
      const done: string[] = [];
      const left: { table: string; reason: string }[] = [];
      for (const row of suggested) {
        const entry = suggestedEntry(row, application.owner);
        if (!entry) continue;
        try {
          const preview = await confirmTable(application.name, entry);
          await confirmTable(application.name, entry, preview.base);
          done.push(row.table);
        } catch (error) {
          left.push({ table: row.table, reason: error instanceof Error ? error.message : "it could not be confirmed" });
        }
      }
      return { done, left };
    },
    onSettled: () => {
      void client.invalidateQueries({ queryKey: ["catalog", application.name] });
      void client.invalidateQueries({ queryKey: ["catalog-review", application.name] });
    },
  });

  return (
    <section className="confirm-suggested" aria-labelledby="import-step">
      <h3 id="import-step">Its tables</h3>
      <p className="hint">The import reads {connector}'s tables, columns and indexes in {environment.title}, never data, and suggests a label for each.</p>
      {!run.data && (
        <Button type="button" disabled={run.isPending} onClick={() => run.mutate(connector)}>
          {run.isPending ? "Importing…" : `Import ${connector}'s tables`}
        </Button>
      )}
      {run.isError && (
        <div role="alert" className="error-state">
          <p>{run.error.message}</p>
          <Button type="button" onClick={() => run.mutate(connector)}>Retry</Button>
        </div>
      )}
      {run.data && (
        <>
          <p role="status">
            Imported {run.data.tables.length} {run.data.tables.length === 1 ? "table" : "tables"}.
          </p>
          {confirmAll.data ? null : review.isPending || catalog.isPending ? (
            <p aria-busy="true">Reading the suggestions…</p>
          ) : suggested.length === 0 ? (
            // Only when there was nothing to confirm: never beside what was just confirmed (#100).
            <p className="hint">Nothing to confirm here: label its tables on Tables.</p>
          ) : (
            <>
              <ul className="suggested-list">
                {suggested.map((row) => (
                  <li key={row.table}>
                    <code>{row.table}</code> · {row.suggestion ? labelTitle(row.suggestion.label) : ""}
                    {row.suggestion && row.suggestion.reasons.length > 0 && <span className="hint block">{row.suggestion.reasons.join("; ")}</span>}
                  </li>
                ))}
              </ul>
              {!confirmAll.data && (
                <div className="wizard-nav">
                  <Button type="button" disabled={confirmAll.isPending} onClick={() => confirmAll.mutate()}>
                    {confirmAll.isPending ? "Confirming…" : `Confirm all ${suggested.length} as suggested`}
                  </Button>
                  <RouterLink className={buttonClass({ variant: "outline" })} to="/tables">Review them on Tables</RouterLink>
                </div>
              )}
            </>
          )}
          {confirmAll.data && (
            <>
              {confirmAll.data.done.length > 0 && (
                <p role="status" className="written">
                  Confirmed {confirmAll.data.done.length} {confirmAll.data.done.length === 1 ? "table's label" : "tables' labels"} in <code>{application.name}/catalog.yaml</code>.<GitHint />
                </p>
              )}
              {confirmAll.data.left.length > 0 && (
                <div role="alert" className="error-state">
                  <p>
                    {confirmAll.data.left.length === 1 ? "1 table was" : `${confirmAll.data.left.length} tables were`} not confirmed. Nothing was written for {confirmAll.data.left.length === 1 ? "it" : "them"}:
                  </p>
                  <ul className="suggested-list">
                    {confirmAll.data.left.map((t) => (
                      <li key={t.table}>
                        <code>{t.table}</code>: {t.reason}
                      </li>
                    ))}
                  </ul>
                  <RouterLink to="/tables">Finish on Tables</RouterLink>
                </div>
              )}
              <RouterLink className={buttonClass()} to="/probes/new-entity">
                Next: create an entity
              </RouterLink>
            </>
          )}
          {confirmAll.isError && (
            <div role="alert" className="error-state">
              <p>{confirmAll.error.message}</p>
              <RouterLink to="/tables">Finish on Tables</RouterLink>
            </div>
          )}
        </>
      )}
    </section>
  );
}
