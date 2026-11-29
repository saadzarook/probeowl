// Author: @SaadZarook
import { Button } from "../ui";
import { useState } from "react";
import type { CatalogChange } from "../api/client";
import { useConfirmTable } from "../api/useCatalog";
import type { BoxFix } from "../boxFixes";
import { ChangePreview } from "./ChangePreview";

/** A box's fix: what is wrong, what it writes, then the catalog's preview and its confirmation, as on the Tables screen. */
export function BoxFixPanel({ application, box, fix }: { application: string; box: string; fix: BoxFix }) {
  const confirm = useConfirmTable(application);
  const [preview, setPreview] = useState<CatalogChange>();
  const { entry } = fix;

  if (confirm.data?.written) {
    return (
      <p role="status" className="hint">
        Written to <code>{confirm.data.path}</code>. Checking again…
      </p>
    );
  }
  return (
    <section aria-label={`Fix for ${box}`} className="mt-3 rounded-md border border-border bg-waiting-bg p-3 text-sm text-waiting-fg">
      <p>{fix.problem}</p>
      <p className="mt-2">
        Writes <code>catalog.yaml</code>: <code className="wrap-anywhere">{fix.writes}</code>
      </p>
      {preview === undefined ? (
        <div className="mt-2">
          <Button type="button" disabled={confirm.isPending} onClick={() => confirm.mutate({ entry }, { onSuccess: (change) => setPreview(change) })}>
            {fix.title}
          </Button>
        </div>
      ) : (
        <>
          <ChangePreview change={preview} stale={false} />
          <div className="mt-2 flex flex-wrap gap-2">
            <Button type="button" disabled={confirm.isPending} onClick={() => confirm.mutate({ entry, base: preview.base })}>
              Confirm in catalog.yaml
            </Button>
            <Button variant="outline" type="button" onClick={() => setPreview(undefined)}>
              Cancel
            </Button>
          </div>
        </>
      )}
      {confirm.error && (
        <p role="alert" className="form-error">
          {confirm.error.message}
        </p>
      )}
    </section>
  );
}
