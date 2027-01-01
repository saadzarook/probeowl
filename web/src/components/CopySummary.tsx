// Author: @SaadZarook
import { useState } from "react";
import type { Run } from "../api/client";
import { runSummary } from "../runSummary";
import { useSelection } from "../selection";
import { Button, CodeBlock, copyText } from "../ui";

/** Copies a finished run as plain text for a ticket: the result as shown, masked values still masked. */
export function CopySummary({ run }: { run: Run }) {
  const { applications } = useSelection();
  const [copied, setCopied] = useState<boolean>();
  if (run.status === "running") return null;
  const application = applications.find((a) => a.name === run.application);
  const environment = application?.environments.find((e) => e.name === run.environment);
  const text = runSummary(run, { application: application?.title ?? run.application, environment: environment?.title ?? run.environment });
  return (
    <div className="copy-summary">
      <Button variant="outline" size="sm" type="button" onClick={() => void copyText(text).then(setCopied)}>
        Copy summary
      </Button>
      {copied === true && <span className="hint" role="status">Copied: the result, for a ticket.</span>}
      {copied === false && (
        // The browser refused the clipboard: the same text, shown to select by hand.
        <div role="alert">
          <p className="hint">The browser would not copy it. Select the summary here instead:</p>
          <CodeBlock code={text} />
        </div>
      )}
    </div>
  );
}
