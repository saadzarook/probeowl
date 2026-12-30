// Author: @SaadZarook
import { Button, buttonClass, Field, Input, Select } from "../ui";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { Entity, SaveCheck } from "../api/client";
import { useEntities, useEntity, useEntityYaml } from "../api/useEntities";
import { fetchProbeYaml } from "../api/client";
import { useApplicationProbes } from "../api/useProbes";
import { useRun } from "../api/useRun";
import { lastLookup } from "../blocks/lastLookup";
import { useSaveChecks } from "../api/useSaveChecks";
import { Blocks } from "../components/Blocks";
import { ByExample } from "../components/ByExample";
import { EmptyState, GuideLink } from "../components/EmptyState";
import { NewProbeForm, type NewProbe } from "../components/NewProbeForm";
import { SaveProbeDialog } from "../components/SaveProbeDialog";
import { ValidateOnSample } from "../components/ValidateOnSample";
import { SaveChecksPanel } from "../components/SaveChecksPanel";
import { TestRunBox } from "../components/TestRunBox";
import { YamlEditor } from "../components/YamlEditor";
import { keyGraph, probeName, probeTemplate, readFields, sameText, setField, type ProbeKindChoice } from "../draftYaml";
import type { NavItem } from "../routes";
import { useSelection } from "../selection";

type Tab = "yaml" | "blocks" | "example" | "entity" | "graph";
const TABS: { id: Tab; label: string }[] = [
  { id: "blocks", label: "Blocks" },
  { id: "yaml", label: "YAML" },
  { id: "example", label: "By example" },
  { id: "entity", label: "Entity YAML" },
  { id: "graph", label: "Key graph" },
];

function ErrorBlock({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="error-state" role="alert">
      <p>{message}</p>
      <Button onClick={onRetry}>
        Retry
      </Button>
    </div>
  );
}

/** The connector a location uses: a top-level one, or a fan-out lookup named <parent>.<child>. */
function connectorOf(entity: Entity | undefined, location: string): string | undefined {
  const [parent = "", child] = location.split(".");
  const found = entity?.locations[parent];
  return child === undefined ? found?.using : found?.each?.[child]?.using;
}

/**
 * The connectors not bound in each environment, from the Environments checks' structured
 * fields: each names its environment and location, and the entity says which connector that
 * location uses. Never read from the message (#108).
 */
function unboundBy(
  checks: Pick<SaveCheck, "check" | "status" | "location" | "environment">[],
  entity: Entity | undefined,
  statuses: SaveCheck["status"][] = ["fail", "warn"],
): Map<string, string> {
  const unbound = new Map<string, Set<string>>();
  for (const c of checks) {
    // A failure in Production; a warning elsewhere, where the location is Not configured (#25).
    if (c.check !== "Environments" || !statuses.includes(c.status) || !c.environment) continue;
    const using = c.location ? connectorOf(entity, c.location) : undefined;
    unbound.set(c.environment, (unbound.get(c.environment) ?? new Set()).add(using ?? "a connector"));
  }
  return new Map([...unbound].map(([environment, connectors]) => [environment, [...connectors].join(", ")]));
}

const firstLocation = (entity: Entity | undefined) => Object.keys(entity?.locations ?? {})[0] ?? "record";

/** An entity's locations and their fields, as expectations write them: ledger, ledger.amount. */
function locationNames(entity: Entity | undefined): string[] {
  return Object.entries(entity?.locations ?? {}).flatMap(([name, l]) => [name, ...(l.exposes ?? []).map((f) => `${name}.${f}`)]);
}

/** A new probe being named, in the application it was asked in. */
interface Naming {
  scope: string | undefined;
  entity: string;
  kind: ProbeKindChoice;
}

/** The new probe a ?new=<kind>&entity=<name> link asks to name, once the entities are loaded. */
function askedProbe(params: URLSearchParams, entities: Entity[] | undefined): { entity: string; kind: ProbeKindChoice } | undefined {
  const kind = params.get("new");
  if (kind !== "inspect" && kind !== "validate") return undefined;
  const chosen = entities?.find((e) => e.entity === params.get("entity")) ?? entities?.[0];
  return chosen && { entity: chosen.entity, kind };
}

/** The Probe editor: YAML with its save checks and a test run of the draft. */
export function ProbeEditorPage({ item }: { item: NavItem }) {
  const { application, environment } = useSelection();
  const name = application?.name;
  const entities = useEntities(name);
  const probes = useApplicationProbes(name);
  const queryClient = useQueryClient();

  const [draft, setDraft] = useState<{ scope: string | undefined; yaml: string }>();
  // A new probe is named before its draft starts. ?new=validate&entity=topup, from an empty probe list
  // elsewhere, asks for that one until a draft is started or opened.
  const [params] = useSearchParams();
  // undefined: nothing asked yet, so a ?new= link may ask; "done": started, opened or cancelled.
  const [naming, setNaming] = useState<Naming | "done">();
  const asked = askedProbe(params, entities.data);
  let pending: Naming | undefined = naming === "done" ? undefined : naming;
  if (naming === undefined && draft === undefined && asked) pending = { scope: name, ...asked };
  const namingNow = pending?.scope === name ? pending : undefined;
  const probeYaml = draft !== undefined && draft.scope === name ? draft.yaml : undefined;
  const setProbeYaml = (yaml: string) => setDraft({ scope: name, yaml });
  const [entityEdit, setEntityEdit] = useState<{ entity: string; text: string }>();
  // Blocks first (#316): a check is read and built as a sentence, with the YAML one tab away.
  // undefined: no tab chosen yet, so it is Blocks.
  const [chosenTab, setTab] = useState<Tab>();
  const [saving, setSaving] = useState(false);
  // The file the draft came from, which is what saving replaces. New drafts have none.
  const [opened, setOpened] = useState<{ application: string; name: string; text: string }>();
  const [openError, setOpenError] = useState<{ probe: string; message: string }>();

  // The draft's settings, read from its YAML. While the YAML can't be read, the settings stay as
  // they last were, read-only, so a slip in the editor never looks like a lost probe (#213).
  const readable = probeYaml === undefined ? undefined : readFields(probeYaml);
  // A probe whose YAML can't be read opens on the YAML, where the fault is, and stays there: mending
  // it mid-line must not move the person to another tab.
  if (chosenTab === undefined && probeYaml !== undefined && readable === undefined) setTab("yaml");
  const tab: Tab = chosenTab ?? "blocks";
  const [lastReadable, setLastReadable] = useState<{ scope: string; text: string }>();
  const keptHere = lastReadable !== undefined && lastReadable.scope === name ? lastReadable : undefined;
  if (probeYaml !== undefined && readable !== undefined && keptHere?.text !== probeYaml) {
    setLastReadable({ scope: name ?? "", text: probeYaml });
  }
  const kept = probeYaml !== undefined && keptHere !== undefined ? readFields(keptHere.text) : undefined;
  const fields = readable ?? kept;
  const entityName = fields?.entity || undefined;
  const entity = useEntity(name, entityName);
  const entityFile = useEntityYaml(name, entityName);
  const loadedYaml = entityFile.data?.text;
  const edited = entityEdit !== undefined && entityEdit.entity === entityName ? entityEdit : undefined;
  const entityText = edited ? edited.text : loadedYaml;
  const entityChanged = edited !== undefined && loadedYaml !== undefined && !sameText(edited.text, loadedYaml);

  // The draft's last test run, for its entity in this application: its rows offer values to blocks (#301).
  const [tested, setTested] = useState<{ scope: string; id: string }>();
  const sample = useRun(tested !== undefined && tested.scope === `${name ?? ""}/${entityName ?? ""}` ? tested.id : undefined);
  // Until the draft has a test run, the entity graph's last lookup of the sample stands in (#319).
  const lookedUp = useRun(sample.data === undefined && tested === undefined ? lastLookup(name, entityName, environment?.name) : undefined);

  const checks = useSaveChecks(name ?? "", probeYaml ?? "", entityChanged ? entityText : undefined, environment?.name);
  // A new draft is enabled where all its entity's connectors are bound: once its first checks say
  // which are not, "Enabled in" is written from them (#95). An opened probe keeps its own.
  const [choosingEnvironments, setChoosingEnvironments] = useState(false);
  // Adjusted while rendering, once, as React advises for state that follows a query's answer.
  if (choosingEnvironments && application && probeYaml !== undefined && checks.data && !checks.isPlaceholderData && !checks.isFetching) {
    setChoosingEnvironments(false);
    const unbound = unboundBy(checks.data.checks, entity.data);
    const bound = application.environments.map((e) => e.name).filter((e) => !unbound.has(e));
    // The person chose already, or none is bound: then the checks say what is missing where.
    if (readFields(probeYaml)?.environments === undefined && unbound.size > 0 && bound.length > 0) {
      setDraft({ scope: application.name, yaml: setField(probeYaml, "environments", bound) });
    }
  }
  const enabled = name !== undefined && probeYaml !== undefined;
  const savedName = probeYaml === undefined ? "" : probeName(probeYaml);
  const isOpened = opened !== undefined && opened.application === name && opened.name === savedName;
  const existing = probes.data?.some((p) => p.name === savedName) === true;
  let saveBlocked: string | undefined;
  if (existing && !isOpened) saveBlocked = `A probe named ${savedName} already exists: open it to edit it.`;
  else if (isOpened && probeYaml !== undefined && sameText(probeYaml, opened.text) && !entityChanged) saveBlocked = "Nothing to save";
  else if (!isOpened && readable !== undefined && readable.title.trim() === "") saveBlocked = "Give the probe a title to save it";
  else if (checks.data?.can_save !== true) saveBlocked = "Fix the failed checks to save";
  const canSave = enabled && environment !== undefined && savedName !== "" && saveBlocked === undefined;

  /** Open the probe's real file: anything rebuilt from its summary would lose its steps on saving. */
  async function openProbe(probe: string) {
    if (name === undefined || probe === "") return;
    setOpenError(undefined);
    try {
      const file = await fetchProbeYaml(name, probe);
      setProbeYaml(file.text);
      setChoosingEnvironments(false);
      setNaming("done");
      setOpened({ application: name, name: probe, text: file.text });
      setEntityEdit(undefined);
    } catch (e) {
      setOpenError({ probe, message: e instanceof Error ? e.message : "The probe's file could not be opened." });
    }
  }

  // ?probe= from search opens that probe, and ?entity= its entity's first: once per link.
  const linked =
    params.get("probe") ?? (params.get("new") ? undefined : probes.data?.find((p) => p.entity === params.get("entity"))?.name);
  const followed = useRef<string>();
  useEffect(() => {
    const key = `${name ?? ""}/${linked ?? ""}`;
    if (linked === undefined || followed.current === key || !probes.data?.some((p) => p.name === linked)) return;
    followed.current = key;
    void openProbe(linked);
  });

  /** Ask for the new probe's id and title; its draft starts once they are given. */
  function newProbe() {
    const first = entities.data?.[0];
    if (!first) return;
    setNaming({ scope: name, entity: entityName ?? first.entity, kind: "inspect" });
    setOpenError(undefined);
  }

  function startDraft(chosen: NewProbe) {
    if (!application) return;
    const entity = entities.data?.find((e) => e.entity === chosen.entity);
    setProbeYaml(probeTemplate(chosen.entity, chosen.kind, application.owner, chosen.probe, firstLocation(entity), chosen.title));
    setChoosingEnvironments(true);
    setNaming("done");
    setOpened(undefined);
    setEntityEdit(undefined);
  }

  let body;
  if (application === undefined) {
    body = <EmptyState title="Choose an application" message="Probes belong to one application." />;
  } else if (entities.isPending || probes.isPending) {
    body = <p aria-busy="true">Loading probes…</p>;
  } else if (entities.isError || probes.isError) {
    body = (
      <ErrorBlock
        message={(entities.error ?? probes.error)?.message ?? "Probes could not be loaded."}
        onRetry={() => void queryClient.refetchQueries({ predicate: (q) => q.state.status === "error" })}
      />
    );
  } else if (entities.data.length === 0) {
    body = (
      <EmptyState
        title={`${application.title} has no entities yet`}
        message={
          <>
            A probe checks one entity: what a subject is and where its data lives. Create one from the imported tables, or add{" "}
            <code>{application.name}/entities/&lt;name&gt;.yaml</code> yourself.
          </>
        }
      >
        <Link className={buttonClass()} to="/probes/new-entity">
          New entity
        </Link>
        <GuideLink page="concepts/">Concepts</GuideLink>
      </EmptyState>
    );
  } else if (namingNow) {
    body = (
      <NewProbeForm
        entities={entities.data}
        taken={probes.data.map((p) => p.name)}
        initial={namingNow}
        onStart={startDraft}
        onCancel={() => setNaming("done")}
      />
    );
  } else if (!enabled) {
    body = <EmptyState title="Pick a probe or start a new one" message="Open a probe above to edit it, or start a new draft." />;
  } else {
    const unbound = unboundBy(checks.data?.checks ?? [], entity.data);
    // Refused (Production): never enabled. Warned (elsewhere): left out by default, but it can be ticked (#25).
    const refused = unboundBy(checks.data?.checks ?? [], entity.data, ["fail"]);
    const warned = unboundBy(checks.data?.checks ?? [], entity.data, ["warn"]);
    const checked = (env: string) => (fields?.environments ? fields.environments.includes(env) : !unbound.has(env));
    const toggle = (env: string) => {
      const current = application.environments.map((e) => e.name).filter((e) => checked(e));
      setProbeYaml(setField(probeYaml, "environments", current.includes(env) ? current.filter((e) => e !== env) : [...current, env]));
    };
    const graph = keyGraph(entityText, entity.data);
    body = (
      <div className="editor-grid">
        <section className="card editor-fields" aria-label="Probe settings">
          <Field id="probe-title" label="Title">
            <Input value={fields?.title ?? ""} placeholder="What people read in Runs" onChange={(e) => setProbeYaml(setField(probeYaml, "title", e.target.value))} disabled={!readable} />
          </Field>
          <Field id="probe-entity" label="Entity">
            <Select value={fields?.entity ?? ""} onChange={(e) => setProbeYaml(setField(probeYaml, "entity", e.target.value))} disabled={!readable}>
              {entities.data.map((e) => (
                <option key={e.entity} value={e.entity}>
                  {e.entity}
                </option>
              ))}
            </Select>
          </Field>
          <Field id="probe-kind" label="Kind">
            <Select value={fields?.kind ?? ""} onChange={(e) => setProbeYaml(setField(probeYaml, "kind", e.target.value))} disabled={!readable}>
              <option value="inspect">Inspect · current state</option>
              <option value="validate">Validate · one flow</option>
            </Select>
          </Field>
          <Field id="probe-owner" label="Owner">
            <Input value={fields?.owner ?? ""} onChange={(e) => setProbeYaml(setField(probeYaml, "owner", e.target.value))} disabled={!readable} />
          </Field>
          {/* A label like every other field's, not a legend of its own size (audit 14). */}
          <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
            <legend className="mb-1 p-0 text-sm font-medium text-foreground">Enabled in</legend>
            {application.environments.map((env) => (
              <label key={env.name} className="flex items-center gap-2 text-sm text-foreground">
                <input type="checkbox" checked={checked(env.name) && !refused.has(env.name)} disabled={!fields || refused.has(env.name)} onChange={() => toggle(env.name)} />
                {env.title}
                {refused.has(env.name) && <span className="text-muted"> · {refused.get(env.name)} not bound</span>}
                {warned.has(env.name) && <span className="text-muted"> · {warned.get(env.name)} not bound: Not configured there</span>}
              </label>
            ))}
          </fieldset>
        </section>

        <section className="card editor-centre" aria-label="Editor panel">
          <div className="editor-tabs">
            <div role="tablist" aria-label="Editor">
              {TABS.map((t) => (
                <button key={t.id} role="tab" type="button" aria-selected={tab === t.id} onClick={() => setTab(t.id)}>
                  {t.label}
                </button>
              ))}
            </div>
            <span className="hint">
              {entityName ? `Uses entity ${entityName} · ${graph.length} ${graph.length === 1 ? "location" : "locations"}` : "No entity"}
              {/* An entity on disk opens in the graph; one only drafted here has no file to open yet. */}
              {entityName && loadedYaml !== undefined && (
                <>
                  {" · "}
                  <Link className="text-sidebar-foreground underline" to={`/probes/entities/${encodeURIComponent(entityName)}`}>
                    Open {entityName} in the entity graph
                  </Link>
                </>
              )}
            </span>
          </div>
          {/* On a phone the YAML reads and scrolls; writing it is designed for a wider screen, and says so. */}
          {(tab === "yaml" || tab === "entity") && (
            <p className="m-0 px-3 pb-2 text-sm text-sidebar-muted sm:hidden" role="note">
              Editing is designed for a wider screen. Here you can read the YAML and scroll it sideways.
            </p>
          )}
          {/* Both editors stay mounted while you switch tabs, so their undo history does too. */}
          <div hidden={tab !== "yaml"}>
            <YamlEditor
              label="Probe YAML"
              value={probeYaml}
              onChange={setProbeYaml}
              completions={locationNames(entity.data)}
              saved={opened !== undefined && isOpened ? opened.text : undefined}
            />
          </div>
          {/* The same YAML as blocks: every change there is a change to this text (#300). */}
          {tab === "blocks" && (
            <div className="blocks-panel">
              <Blocks application={name ?? ""} entity={entity.data} yaml={probeYaml} onChange={setProbeYaml} sample={sample.data ?? lookedUp.data} seenIn={sample.data === undefined && lookedUp.data !== undefined ? "sample's lookup" : "test run"} />
            </div>
          )}
          {/* Checks proposed from healthy records (#307). Kept mounted, so the examples read stay while a person looks at the blocks. */}
          <div className="blocks-panel" hidden={tab !== "example"}>
            <ByExample application={name ?? ""} entity={entity.data} yaml={probeYaml} onChange={setProbeYaml} onShowBlocks={() => setTab("blocks")} active={tab === "example"} />
          </div>
          <div hidden={tab !== "entity"}>
            {entityFile.isPending && entityName ? (
              <p aria-busy="true">Loading entity…</p>
            ) : entityFile.isError ? (
              <ErrorBlock message={entityFile.error.message} onRetry={() => void entityFile.refetch()} />
            ) : (
              <YamlEditor label="Entity YAML" value={entityText ?? ""} onChange={(text) => entityName && setEntityEdit({ entity: entityName, text })} saved={loadedYaml} />
            )}
          </div>
          {tab === "graph" && (
            <ul className="key-graph" aria-label="Key graph">
              {graph.length === 0 && <li className="hint">No locations.</li>}
              {graph.map((g) => (
                <li key={g.location}>
                  <code>{g.location}</code> <span className="hint">{g.using}</span>
                  {g.keyFrom ? <span> ← <code>{g.keyFrom}</code></span> : <span className="hint"> · root key</span>}
                </li>
              ))}
            </ul>
          )}
        </section>

        <div className="editor-side">
          <SaveChecksPanel
            report={checks.data}
            loading={checks.isFetching}
            error={checks.isError ? checks.error.message : undefined}
            onCheck={() => void checks.refetch()}
          />
          <TestRunBox probe={probeYaml} entity={entityChanged ? entityText : undefined} rootKey={entity.data?.root_key} onStarted={(id) => setTested({ scope: `${name ?? ""}/${entityName ?? ""}`, id })} />
        </div>
      </div>
    );
  }

  return (
    <>
      <div className="page-header editor-header">
        <div>
          <p className="hint">{application?.title ?? ""} / {item.label}</p>
          {/* Plex Sans, with the probe's id inside it in Plex Mono (rule 4). */}
          <h1>
            {probeYaml !== undefined && (probeName(probeYaml) || fields?.probe) ? (
              <>
                Probe <code className="font-mono">{probeName(probeYaml) || fields?.probe}</code>
              </>
            ) : (
              item.label
            )}
          </h1>
        </div>
        <div className="editor-actions">
          <Link className={buttonClass({ variant: "outline" })} to="/probes/new-entity">
            New entity…
          </Link>
          <label className="flex items-center gap-2 text-sm font-medium text-foreground">
            Open probe
            <Select className="w-48" value="" onChange={(e) => void openProbe(e.target.value)} disabled={!probes.data?.length}>
              <option value="">Select a probe</option>
              {(probes.data ?? []).map((p) => (
                <option key={p.name} value={p.name}>
                  {p.name}
                </option>
              ))}
            </Select>
          </label>
          <Button variant="outline" onClick={() => newProbe()} disabled={!entities.data?.length} disabledReason="No entity to write a probe for">
            New probe
          </Button>
          <Button disabled={!canSave} onClick={() => setSaving(true)}>
            Save
          </Button>
        </div>
      </div>
      {enabled && saveBlocked && <p className="hint" role="status">{saveBlocked}</p>}
      {openError && <ErrorBlock message={openError.message} onRetry={() => void openProbe(openError.probe)} />}
      {body}
      {saving && name !== undefined && probeYaml !== undefined && environment !== undefined && (
        <SaveProbeDialog
          application={name}
          probeName={savedName}
          probe={probeYaml}
          entity={entityChanged ? entityText : undefined}
          environment={environment.name}
          production={environment.production}
          next={fields?.kind === "validate" && entityName ? <ValidateOnSample application={name} entity={entityName} probe={savedName} environment={environment.name} /> : undefined}
          onSaved={() => {
            setOpened({ application: name, name: savedName, text: probeYaml });
            setEntityEdit(undefined);
          }}
          onClose={() => setSaving(false)}
        />
      )}
    </>
  );
}
