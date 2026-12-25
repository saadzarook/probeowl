// Author: @SaadZarook
import { useSetup } from "../api/useSetup";

/** What a bundled file has no way to show, said where the demo starts (docs/owl-demo.md). */
const NOT_SHOWN = [
  "A read-only login: the file is opened read-only, but there is no database account.",
  "A replica's role, and a result marked Stale by replica lag.",
  "Lock timeouts: nothing writes to the file, so no read ever waits.",
  "TLS and certificate trust: nothing crosses a network.",
  "A statement timeout held by a database server: here ProbeOwl stops the statement itself.",
];

/** Whether this is owl demo: invented data bundled with ProbeOwl, where nothing can be added. */
export function useDemo(): boolean {
  return useSetup().data?.demo === true;
}

/** Shown on every screen under owl demo, above Production's banner and never in its red. */
export function DemoBanner() {
  if (!useDemo()) return null;
  return (
    <div className="demo-banner" role="status">
      <span className="demo-pill">Demo</span>
      <div>
        <p>Invented data bundled with ProbeOwl. Nothing here is your system.</p>
        <details>
          <summary>What the demo can’t show</summary>
          <ul>
            {NOT_SHOWN.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <p>
            Everything else is as on your own systems: the same guards, masking and audit. For those, stop the demo and run <code>owl serve</code>.
          </p>
        </details>
      </div>
    </div>
  );
}

/** Why something is off in the demo, in the API's words for the same refusal. */
export const NOT_IN_THE_DEMO = "The demo reads only the data bundled with ProbeOwl, so nothing can be added to it. For your own systems, stop owl demo and run owl serve.";
