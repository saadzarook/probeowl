// Author: @SaadZarook
import { useEffect } from "react";
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useApplicationProbes } from "../api/useProbes";
import { useSetup } from "../api/useSetup";
import { DEMO_ENVIRONMENT, DEMO_TRIES, FROM_A_TRY, tryAddress } from "../demoTries";
import { KIND_PATHS, lastKind, startKind } from "../kinds";
import { useSelection } from "../selection";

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

/**
 * Where ProbeOwl's own address opens. Under owl demo that is its first try, or the one ?try=
 * names. Otherwise the kind of probe last run in the application, or the kind it has (#219).
 */
export function StartPage() {
  const setup = useSetup();
  const { application, applications, loading, selectApplication } = useSelection();
  const probes = useApplicationProbes(application?.name);
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const demo = setup.data?.demo === true;
  const chosen = DEMO_TRIES.find((t) => t.id === params.get("try")) ?? DEMO_TRIES[0];
  // The application is chosen first, then its screen opens: the form reads its address once.
  const known = chosen !== undefined && applications.some((a) => a.name === chosen.application);
  useEffect(() => {
    if (!demo || loading || chosen === undefined) return;
    if (known) selectApplication(chosen.application, DEMO_ENVIRONMENT);
    navigate(chosen.to, { replace: true, state: FROM_A_TRY });
  }, [demo, loading, known, chosen, selectApplication, navigate]);
  if (setup.isPending) return <p role="status">Loading…</p>;
  if (demo) return <p role="status">Opening the demo…</p>;
  // Its probes say where to open; while they load, wait. With none to read, Inspect as before.
  if (loading || (application !== undefined && probes.isPending)) return <p role="status">Loading…</p>;
  const kind = startKind(probes.data ?? [], application ? lastKind(application.name) : undefined);
  return <Navigate to={KIND_PATHS[kind]} replace />;
}

/** The demo's planted cases, listed on the two screens that run them. */
function ThingsToTry() {
  const { pathname } = useLocation();
  if (pathname !== "/validate" && pathname !== "/inspect") return null;
  return (
    <div className="demo-tries">
      <p>Three things to try, each a fault planted in the data:</p>
      <ol>
        {DEMO_TRIES.map((t) => (
          <li key={t.id}>
            <Link to={tryAddress(t.id)}>{t.label}</Link>: {t.shows}.
          </li>
        ))}
      </ol>
    </div>
  );
}

/** Shown on every screen under owl demo, above Production's banner and never in its red. */
export function DemoBanner() {
  if (!useDemo()) return null;
  return (
    <div className="demo-banner" role="status">
      <span className="demo-pill">Demo</span>
      <div>
        <p>Invented data bundled with ProbeOwl. Nothing here is your system.</p>
        <ThingsToTry />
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
