// Author: @SaadZarook
import { Button } from "../ui";
import { useQuery } from "@tanstack/react-query";
import { fetchProbeYaml, type FieldError } from "../api/client";
import { YamlEditor } from "./YamlEditor";

/** A save check's failure about one of the entity's probes, as the backend names it: "probe <name>: …". */
const PROBE_FAILURE = /^probe ([a-z][a-z0-9_]*): (.*)$/s;

/** The probes a change to an entity breaks, each with what fails in it, from the save checks' failures. */
export function brokenProbes(failures: readonly FieldError[]): Map<string, string[]> {
  const broken = new Map<string, string[]>();
  for (const failure of failures) {
    const found = PROBE_FAILURE.exec(failure.message);
    if (found?.[1] && found[2]) broken.set(found[1], [...(broken.get(found[1]) ?? []), found[2]]);
  }
  return broken;
}

interface BrokenProbesProps {
  application: string;
  entity: string;
  /** Each probe the change breaks, with what fails in it. */
  broken: ReadonlyMap<string, string[]>;
  /** The probes edited here so far, by name: their YAML as it will be saved with the entity. */
  edits: Readonly<Record<string, string>>;
  onEdit: (probe: string, text: string | undefined) => void;
}

/**
 * The probes this change to the entity breaks, each editable here, so that they are fixed in the
 * same change and saved with the entity: one preview, one confirmation, every file or none (#174).
 */
export function BrokenProbes({ application, entity, broken, edits, onEdit }: BrokenProbesProps) {
  const names = [...new Set([...broken.keys(), ...Object.keys(edits)])].sort();
  if (names.length === 0) return null;
  return (
    <section className="card" aria-labelledby="broken-probes">
      <h2 id="broken-probes">Probes this change breaks</h2>
      <p className="hint">
        {entity} can't be saved while one of its probes fails with it. Fix each one here: it is checked with the entity as you edit, and saved with it,
        every file or none.
      </p>
      {names.map((name) => (
        <BrokenProbe key={name} application={application} probe={name} failures={broken.get(name) ?? []} text={edits[name]} onEdit={(text) => onEdit(name, text)} />
      ))}
    </section>
  );
}

function BrokenProbe({ application, probe, failures, text, onEdit }: { application: string; probe: string; failures: string[]; text: string | undefined; onEdit: (text: string | undefined) => void }) {
  const file = useQuery({ queryKey: ["probe-yaml", application, probe], queryFn: () => fetchProbeYaml(application, probe), retry: false });
  return (
    <section aria-label={`Probe ${probe}`} className="mt-4">
      <h3>{probe}</h3>
      {failures.length > 0 ? (
        <ul className="form-error" aria-label={`What fails in ${probe}`}>
          {failures.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      ) : (
        <p role="status" className="hint">
          Passes with the entity as it is now.
        </p>
      )}
      {file.isPending && <p aria-busy="true">Reading {probe}…</p>}
      {file.isError && (
        <div className="error-state" role="alert">
          <p>{file.error.message}</p>
          <Button type="button" onClick={() => void file.refetch()}>
            Retry
          </Button>
        </div>
      )}
      {file.data && (
        <>
          <YamlEditor label={`${probe}.yaml`} value={text ?? file.data.text} saved={file.data.text} onChange={(changed) => onEdit(changed === file.data.text ? undefined : changed)} />
          {text !== undefined && (
            <Button variant="outline" type="button" onClick={() => onEdit(undefined)}>
              Undo the changes to {probe}
            </Button>
          )}
        </>
      )}
    </section>
  );
}
