// Author: @SaadZarook
import { Button, buttonClass, EntityGraph, EntityOutline, Field, FormGrid, Input, Select, useMediaQuery } from "../ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link as RouterLink, useParams } from "react-router-dom";
import { DraftRefusedError, saveEntity, SaveError, type EntityChange, type EnvironmentSummary, type Reason, type TableReview } from "../api/client";
import { notImported, useCatalog, useCatalogReview, useSchemas } from "../api/useCatalog";
import { useConnectors } from "../api/useConnectors";
import { useEntities, useEntityYaml } from "../api/useEntities";
import { useEntityCheck } from "../api/useEntityCheck";
import { useProbes } from "../api/useProbes";
import { useSampleRuns, type SampleRequest } from "../api/useSampleRuns";
import { PickRecent } from "../components/PickRecent";
import { boxFix, type BoxFix } from "../boxFixes";
import { BoxFixPanel } from "../components/BoxFixPanel";
import { BrokenProbes, brokenProbes } from "../components/BrokenProbes";
import { ChangePreview } from "../components/ChangePreview";
import { EmptyState } from "../components/EmptyState";
import { EntityIdentifiers } from "../components/EntityIdentifiers";
import { EntityLocations, FollowKeys } from "../components/EntityLocations";
import { SaveChecksPanel } from "../components/SaveChecksPanel";
import { checkedName, draftProblems, entityTitle, entityYaml, isRest, sourceText, withFanOuts, type DraftIdentifier, type DraftLocation, type EntityDraft } from "../entityDraft";
import { defaultRootKey, identifierCandidates, importedTables, pretickedIdentifiers, rootLocation, tableOf, tableReference } from "../followKeys";
import { failuresByLocation } from "../locationChecks";
import { editedYaml, openEntity } from "../openEntity";
import { sampleValue } from "../patterns";
import { REASON_LABELS, REFERENCE_PLACEHOLDER } from "../reasons";
import { restLookups, withFieldsSeen } from "../restLookup";
import { rememberLookup } from "../blocks/lastLookup";
import { boxOutcome, graphOf, lastCheck, sampleProbeYaml } from "../sampleRun";
import { rememberSample, sampleOf } from "../samples";
import { useSelection } from "../selection";

// New entity is one screen, the entity graph (#163): the root table, a sample (one real subject's
// ID), and a box per location showing its outcome on that sample as the entity is built. Outside
// Production the save checks run and the sample is looked up again after each change; in Production
// neither touches a database until Check sample or Create is pressed: the checks read query plans.

/** Fields the draft uses elsewhere, by location: the key graph's and the identifiers'. They stay selected. */
function fieldsInUse(draft: EntityDraft): Map<string, Set<string>> {
  const used = new Map<string, Set<string>>();
  const mark = (location: string, field: string) => used.set(location, (used.get(location) ?? new Set()).add(field));
  for (const l of draft.locations) if (l.keyFrom) mark(l.keyFrom.location, l.keyFrom.field);
  for (const i of draft.identifiers) if (i.via) mark(i.via.location, i.via.field);
  const root = draft.locations[0];
  if (root) mark(root.name, draft.rootKey);
  return used;
}

/** The application's other environments where some table was imported, in the application's order. */
function importedElsewhere(environments: EnvironmentSummary[], current: string, tables: TableReview[]): EnvironmentSummary[] {
  const imported = new Set(tables.flatMap((t) => t.imported_in));
  return environments.filter((e) => e.name !== current && imported.has(e.name));
}

/** An entity id from a table's name: its last part, lower case, as an id may be written. */
function idFromTable(table: string): string {
  const name = table.split(".").at(-1) ?? table;
  return name.toLowerCase().replace(/[^a-z0-9_]/g, "_");
}

/** Production's reason and reference, kept for the browser session so they are asked once. */
interface Investigation {
  reason: Reason | "";
  reference: string;
}

const investigationKey = (application: string) => `probeowl:graph-investigation:${application}`;

function storedInvestigation(application: string): Investigation {
  try {
    const raw = window.sessionStorage.getItem(investigationKey(application));
    const parsed = raw ? (JSON.parse(raw) as Partial<Investigation>) : {};
    return { reason: parsed.reason ?? "", reference: parsed.reference ?? "" };
  } catch {
    // Storage blocked or unreadable: ask again, which is the safe side.
    return { reason: "", reference: "" };
  }
}

function storeInvestigation(application: string, investigation: Investigation): void {
  try {
    window.sessionStorage.setItem(investigationKey(application), JSON.stringify(investigation));
  } catch {
    // Not kept: it is asked again next time, nothing else changes.
  }
}

/**
 * New entity: the entity graph, built against a sample. Each application has its own: switching
 * starts a new draft, so one application's tables, Production reason and reference never reach another's.
 */
export function NewEntityPage() {
  const { application } = useSelection();
  return <EntityGraphScreen key={application?.name ?? ""} />;
}

/** An existing entity opened in the entity graph, to change and save (#167). */
export function EntityGraphPage() {
  const { application } = useSelection();
  const { entity = "" } = useParams();
  return <EntityGraphScreen key={`${application?.name ?? ""} ${entity}`} opening={entity} />;
}

/** The entity as it was opened: its file's text, and that text as the graph's draft. */
interface Opened {
  text: string;
  draft: EntityDraft;
}

/** opening: an existing entity's id, opened from its file; without it, a new entity. */
function EntityGraphScreen({ opening }: { opening?: string }) {
  const { application, environment, selectEnvironment } = useSelection();
  const connectors = useConnectors(application?.name, environment?.name);
  // An entity that exists is opened from its probes, so its id is refused here, as it is typed.
  const existing = useEntities(application?.name);
  const catalog = useCatalog(application?.name);
  const review = useCatalogReview(application?.name);
  const sql = (connectors.data ?? []).filter((c) => c.type !== "rest").map((c) => c.connector);
  const restConnectors = (connectors.data ?? []).filter((c) => c.type === "rest").map((c) => c.connector);
  const schemas = useSchemas(application?.name, sql, environment?.name, new Set(sql));
  const snapshots = [...schemas.values()].flatMap((r) => (r.snapshot ? [r.snapshot] : []));
  const notices = sql.filter((c) => schemas.get(c)?.notice !== undefined).map((c) => notImported(application?.name ?? "", c, environment?.name ?? ""));
  const tables = importedTables(snapshots);
  const catalogTables = catalog.data?.tables ?? [];
  const rowCeilings = new Map((connectors.data ?? []).flatMap((c) => (c.row_ceiling ? [[c.connector, c.row_ceiling] as const] : [])));
  const wide = useMediaQuery("(min-width: 1024px)");

  const [draft, setDraft] = useState<EntityDraft>({ entity: "", title: "", owner: "", rootKey: "", locations: [], identifiers: [] });
  const [root, setRoot] = useState("");
  // An entity reopened in this tab starts from the sample it was last looked up with here (#217).
  const [sample, setSample] = useState(() => {
    const kept = application && opening ? sampleOf(application.name, opening) : undefined;
    return kept && kept.environment === environment?.name ? kept.value : "";
  });
  const [selected, setSelected] = useState("");
  const [acknowledged, setAcknowledged] = useState(false);
  const [preview, setPreview] = useState<{ change: EntityChange; yaml: string }>();
  const [investigation, setInvestigation] = useState<Investigation>(() => storedInvestigation(application?.name ?? ""));
  // REST paths whose first request has gone, by Check sample: only those are looked up live.
  const [sent, setSent] = useState<ReadonlySet<string>>(new Set());
  const client = useQueryClient();
  // An existing entity: its file as opened, and the probes fixed with it, by name.
  const file = useEntityYaml(opening === undefined ? undefined : application?.name, opening);
  const [fromFile, setFromFile] = useState<Opened>();
  const [openError, setOpenError] = useState<string>();
  const [probeEdits, setProbeEdits] = useState<Readonly<Record<string, string>>>({});
  const ready = opening !== undefined && file.data !== undefined && connectors.data !== undefined && !catalog.isPending && tables.length > 0;
  const fileText = file.data?.text;
  const restNames = restConnectors.join(" ");
  useEffect(() => {
    if (!ready || fromFile !== undefined || fileText === undefined) return;
    // From a timer, not the effect itself: the draft is state the person then edits.
    const timer = setTimeout(() => {
      try {
        const loaded = openEntity(fileText, tables, restNames.split(" ").filter(Boolean));
        const root = loaded.locations[0];
        const table = root ? tableOf(root, tables) : undefined;
        setFromFile({ text: fileText, draft: loaded });
        setDraft(loaded);
        setRoot(table ? `${table.connector}.${table.table}` : "");
        setSelected(root?.name ?? "");
        // Its REST paths have been looked up before: they are live from the start.
        setSent(new Set(restLookups(loaded.locations)));
      } catch (error) {
        setOpenError(error instanceof Error ? error.message : String(error));
      }
    });
    return () => clearTimeout(timer);
  }, [ready, fromFile, fileText, tables, restNames]);

  // The graph opens in the application's first environment outside Production, once.
  const opened = useRef(false);
  useEffect(() => {
    if (opened.current || application === undefined || environment === undefined) return;
    opened.current = true;
    if (!environment.production) return;
    const outside = application.environments.find((e) => !e.production);
    if (outside) selectEnvironment(outside.name);
  }, [application, environment, selectEnvironment]);

  const owner = draft.owner || (application?.owner ?? "");
  const current: EntityDraft = { ...draft, owner };
  // An existing entity is written back into its file, changed only where the graph changed it.
  const yaml = fromFile ? editedYaml(fromFile.text, fromFile.draft, current) : entityYaml(current);
  const problems = draftProblems(current);
  const taken = opening === undefined && (existing.data ?? []).some((e) => e.entity === current.entity);
  const probes = opening !== undefined && Object.keys(probeEdits).length > 0 ? probeEdits : undefined;
  const unchanged = fromFile !== undefined && yaml === fromFile.text && probes === undefined;
  const production = environment?.production === true;

  // Every change is checked as it would be saved, so a failing location shows where it is. The
  // catalog counts by its content: its query refetches whenever the tab is returned to.
  const draftNow = { entity: current.entity, yaml, environment: environment?.name ?? "", catalogVersion: JSON.stringify(catalog.data ?? null), ...(probes ? { probes } : {}) };
  const [created, setCreated] = useState(false);
  // Read once it is written: what the entity's own probes are, to lead back to them.
  const itsProbes = useProbes(application?.name, created ? (opening ?? undefined) : undefined);
  useEffect(() => {
    // Kept for this tab only, as after a write (#168): reopening the entity starts from it.
    if (application && environment && opening && sample.trim() !== "") rememberSample(application.name, opening, { value: sample.trim(), environment: environment.name });
  }, [application, environment, opening, sample]);
  const checkable = !created && current.locations.length > 0 && problems.length === 0;
  const check = useEntityCheck(application?.name ?? "", draftNow, application !== undefined && environment !== undefined && checkable, !production);

  const save = useMutation({
    mutationFn: (base: string | undefined) =>
      saveEntity(application?.name ?? "", current.entity, {
        entity: yaml,
        environment: environment?.name ?? "",
        save_without_plan_check: base !== undefined && acknowledged,
        ...(base ? { base } : {}),
        ...(probes ? { probes: { ...probes } } : {}),
      }),
    onSuccess: (change) => {
      if (change.written) {
        setCreated(true);
        // So that its first Validate probe can run on the same subject (#168).
        if (application && environment && sample.trim() !== "") rememberSample(application.name, current.entity, { value: sample.trim(), environment: environment.name });
        void client.invalidateQueries({ queryKey: ["entities", application?.name] });
        void client.invalidateQueries({ queryKey: ["entity-yaml", application?.name] });
        void client.invalidateQueries({ queryKey: ["probe-yaml", application?.name] });
      } else {
        setPreview({ change, yaml });
        if (production) check.record({ report: change.report, failures: [] });
      }
    },
    onError: (error, base) => {
      if (production && base === undefined && error instanceof SaveError && error.status === 422) check.record({ failures: error.errors });
    },
  });

  // The sample's lookup: a draft test run of the generated Inspect probe. Outside Production its
  // reason is a proactive check, noted as the graph's; in Production the person gives both.
  const investigated = production ? investigation.reason !== "" && investigation.reference.trim() !== "" : true;
  const probe = sampleProbeYaml(current);
  // No lookup before this exact draft has passed its save checks here, the index check included: the
  // draft run's own checks read no plan, and a lookup must not scan a table because it was just linked.
  // In Production Check sample runs them first.
  const checked =
    check.data !== undefined && check.data.of.yaml === yaml && check.data.of.environment === environment?.name && check.data.of.catalogVersion === draftNow.catalogVersion;
  const passed = checked && check.data?.failures.length === 0;
  const request = ((): SampleRequest | undefined => {
    if (!checkable || (!production && !passed) || taken || sample.trim() === "" || environment === undefined || !investigated) return undefined;
    const reason: Reason = production && investigation.reason !== "" ? investigation.reason : "proactive_check";
    const reference = production ? investigation.reference.trim() : undefined;
    return {
      // The catalog too: a lookup refused for a missing catalog link runs again once it is confirmed.
      key: JSON.stringify([yaml, probe, sample.trim(), environment.name, draftNow.catalogVersion]),
      body: {
        probe,
        entity: yaml,
        environment: environment.name,
        value: sample.trim(),
        investigation: { reason, ...(reference ? { reference } : {}), notes: "Entity graph: looking up the sample" },
      },
    };
  })();
  // A REST path is sent the first time only when the person presses Check sample; then it is live.
  const unsent = restLookups(current.locations).filter((l) => !sent.has(l));
  const lookups = useSampleRuns(application?.name ?? "", request, !production && unsent.length === 0);
  // A finished lookup is what a new probe's blocks offer values from, until it has a test run (#319).
  const lookedUp = lookups.state.kind === "done" ? lookups.state.run : undefined;
  useEffect(() => {
    if (lookedUp !== undefined) rememberLookup(lookedUp.application, lookedUp.entity, lookedUp.environment, lookedUp.id);
  }, [lookedUp]);
  const sendFirst = () => {
    setSent(new Set([...sent, ...unsent]));
    lookups.check();
  };

  // A REST answer's fields, masked unless exposed, are offered to expose once a lookup shows them.
  const finished = lookups.state.kind === "done" ? lookups.state.run : undefined;
  useEffect(() => {
    if (finished === undefined) return;
    // From a timer, not the effect itself, as useSampleRuns starts a lookup.
    const timer = setTimeout(() =>
      setDraft((before) => {
        const locations = withFieldsSeen(before.locations, finished);
        return locations === before.locations ? before : { ...before, locations };
      }),
    );
    return () => clearTimeout(timer);
  }, [finished]);

  // Production's Check sample: the save checks, then the lookup if they pass and nothing has changed
  // (the draft, the environment, or the screen left) since the click.
  const asked = request?.key;
  const latest = useRef<string>(undefined);
  useEffect(() => {
    latest.current = asked;
    return () => {
      latest.current = undefined;
    };
  }, [asked]);
  const checkSample = () => {
    if (asked === undefined) return;
    setSent(new Set([...sent, ...unsent]));
    check.run().then(
      (answer) => {
        if (answer.failures.length === 0 && latest.current === asked) lookups.check();
      },
      () => undefined, // shown with the locations, as the query's error, with Retry
    );
  };
  const lookAgain = production ? checkSample : lookups.check;

  if (application === undefined || environment === undefined) {
    return <EmptyState level={1} title="Choose an application" message="An entity belongs to one application." />;
  }

  const update = (change: Partial<EntityDraft>) => {
    setDraft({ ...current, ...change });
    setPreview(undefined);
  };
  const chooseRoot = (key: string) => {
    setRoot(key);
    const table = tables.find((t) => `${t.connector}.${t.table}` === key);
    if (!table) return update({ locations: [], identifiers: [] });
    // The id comes from the table, unless one was typed.
    const entity = current.entity || idFromTable(table.table);
    const rootKey = defaultRootKey(entity, table);
    const location = rootLocation(table, tables, catalogTables, rootKey);
    setSelected(location.name);
    update({ entity, rootKey, locations: [location], identifiers: [{ name: rootKey, unique: true, pii: false, pattern: "" }] });
  };
  const renameRootKey = (rootKey: string) => {
    // Every location keyed by the root key exposes its key column under the root key's name.
    const locations = current.locations.map((l) =>
      l.keyFrom ? l : { ...l, columns: l.columns.map((c) => (c.column === l.keyColumn ? { ...c, field: rootKey } : c)) },
    );
    const identifiers = current.identifiers.map((i) => (i.via === undefined ? { ...i, name: rootKey } : i));
    update({ rootKey, locations, identifiers });
  };
  const setLocations = (changed: DraftLocation[]) => {
    const locations = withFanOuts(changed);
    // An identifier on a location that is gone, or on a column no longer selected, goes too.
    const chosen = (i: DraftIdentifier) => locations.some((l) => l.name === i.via?.location && l.columns.some((c) => c.selected && c.field === i.via?.field));
    const kept = current.identifiers.filter((i) => i.via === undefined || chosen(i));
    // A location just added brings its unique, non-PII columns as identifiers, ticked, and is selected.
    const added = locations.filter((l) => !current.locations.some((c) => c.name === l.name));
    if (added[0]) setSelected(added[0].name);
    else if (!locations.some((l) => l.name === selected)) setSelected(locations[0]?.name ?? "");
    update({ locations, identifiers: [...kept, ...pretickedIdentifiers(added, tables, current.rootKey, kept)] });
  };
  const investigate = (change: Partial<Investigation>) => {
    const next = { ...investigation, ...change };
    setInvestigation(next);
    storeInvestigation(application.name, next);
  };

  const stale = preview !== undefined && preview.yaml !== yaml;
  const saveError = save.error instanceof SaveError ? save.error : undefined;
  const failures = failuresByLocation(
    check.data?.failures ?? [],
    current.locations.map((l) => l.name),
    (checked) => current.locations.find((l) => checkedName(l) === checked)?.name ?? checked,
  );
  const checks = {
    checking: checkable && (check.isFetching || (!production && check.data === undefined)),
    byLocation: failures.byLocation,
    general: failures.general,
    ...(production && !checked ? { waiting: "In Production the save checks, which read query plans, run only when you press Check sample or Create." } : {}),
    ...(check.isError ? { error: check.error.message } : {}),
    onRetry: () => void check.run().catch(() => undefined),
  };
  const failing = checked ? [...failures.byLocation.keys()] : [];
  // A link fix needs the save checks' verdict on this draft; a label fix only the catalog.
  const fixes = new Map(
    current.locations.flatMap((l): [string, BoxFix][] => {
      const fix = boxFix(l, checked ? (failures.byLocation.get(l.name) ?? []) : [], catalogTables, review.data ?? undefined, tables, owner);
      return fix ? [[l.name, fix]] : [];
    }),
  );
  const lastCheckText =
    sample.trim() === ""
      ? "no sample yet."
      : checked && !passed
        ? "not looked up: a save check fails. Fix it below first."
        : production && check.isFetching
          ? "running the save checks first…"
          : lastCheck(current, lookups.state);
  const graph = graphOf(current, lookups.state, new Map([...fixes].map(([name, fix]) => [name, fix.title])));
  const focus = current.locations.find((l) => l.name === selected) ?? current.locations[0];
  const focusOutcome = focus ? boxOutcome(focus.name, lookups.state) : undefined;
  const focusFix = focus ? fixes.get(focus.name) : undefined;
  const showFix = (name: string) => {
    setSelected(name);
    document.getElementById("box-details")?.scrollIntoView({ block: "nearest" });
  };
  const refusal = lookups.error instanceof DraftRefusedError ? lookups.error : undefined;

  let body;
  if (opening !== undefined && file.isError) {
    body = (
      <div className="error-state" role="alert">
        <p>{file.error.message}</p>
        <Button type="button" onClick={() => void file.refetch()}>
          Retry
        </Button>
      </div>
    );
  } else if (openError !== undefined) {
    body = (
      <p className="form-error" role="alert">
        {opening}'s file could not be opened in the graph: {openError} Edit it in a probe's Entity YAML instead.
      </p>
    );
  } else if (connectors.isPending || catalog.isPending || (opening !== undefined && file.isPending)) {
    body = <p aria-busy="true">{opening === undefined ? "Loading the imported tables…" : `Opening ${opening}…`}</p>;
  } else if (connectors.isError) {
    body = (
      <div className="error-state" role="alert">
        <p>{connectors.error.message}</p>
        <Button type="button" onClick={() => void connectors.refetch()}>
          Retry
        </Button>
      </div>
    );
  } else if (created && save.data) {
    body = (
      <section className="card" role="status" aria-label={opening === undefined ? "Entity created" : "Entity saved"}>
        <h2>
          {current.entity} was {opening === undefined ? "created" : "saved"}
        </h2>
        <p>
          Written to <code>{save.data.path}</code>
          {(save.data.probe_changes ?? []).map((c) => (
            <span key={c.path}>
              {", "}
              <code>{c.path}</code>
            </span>
          ))}
          . {opening === undefined ? "Now write its first probe." : "Review and commit the files with git."}
        </p>
        {/* Validate, as the guide's first application goes on to (#101); the kind can be changed there. */}
        {/* An entity that has probes leads back to them; writing another comes after (#217). */}
        <div className="flex flex-wrap gap-2">
          {(itsProbes.data ?? []).map((p, index) => (
            <RouterLink key={p.name} className={buttonClass({ variant: index === 0 ? "primary" : "outline" })} to={`/probes?probe=${encodeURIComponent(p.name)}`}>
              Open {p.name}
            </RouterLink>
          ))}
          <RouterLink
            className={buttonClass({ variant: (itsProbes.data ?? []).length > 0 ? "outline" : "primary" })}
            to={`/probes?new=validate&entity=${encodeURIComponent(current.entity)}`}
          >
            Write a probe for {current.entity}
          </RouterLink>
        </div>
      </section>
    );
  } else if (tables.length === 0) {
    const elsewhere = importedElsewhere(application.environments, environment.name, review.data?.tables ?? []);
    body = (
      <EmptyState title={`No tables imported in ${environment.title}`} message="The entity graph starts from an imported schema. Import a SQL connector's schema first.">
        {elsewhere.length > 0 ? (
          <div className="actions" role="group" aria-label="Imported elsewhere">
            <p className="hint">Imported in {elsewhere.map((e) => e.title).join(", ")}. Build the entity there:</p>
            {elsewhere.map((e) => (
              <Button key={e.name} onClick={() => selectEnvironment(e.name)}>
                Use {e.title}
              </Button>
            ))}
          </div>
        ) : (
          notices.map((n) => (
            <p key={n} className="hint">
              {n}
            </p>
          ))
        )}
        <RouterLink to="/tables">Tables: Import from replica</RouterLink>
      </EmptyState>
    );
  } else if (opening !== undefined && fromFile === undefined) {
    body = <p aria-busy="true">Opening {opening}…</p>;
  } else {
    const rootTable = current.locations[0];
    body = (
      <>
        <section className="card" aria-labelledby="start-title">
          <h2 id="start-title">Root table and sample</h2>
          <FormGrid>
            <Field id="root-table" label="Root table" help="The table one subject is a row of. Lookups start from its key.">
              <Select value={root} disabled={opening !== undefined} onChange={(e) => chooseRoot(e.target.value)}>
                <option value="">Choose…</option>
                {tables.map((t) => (
                  <option key={`${t.connector}.${t.table}`} value={`${t.connector}.${t.table}`}>
                    {t.connector} · {tableReference(t, tables)}
                  </option>
                ))}
              </Select>
            </Field>
            <Field id="entity-id" label="Entity id" error={taken ? `${current.entity} already exists` : undefined}>
              <Input value={current.entity} placeholder="from the root table" disabled={opening !== undefined} onChange={(e) => update({ entity: e.target.value.trim() })} />
            </Field>
            <Field
              id="sample"
              label="Sample"
              help={rootTable ? `One real subject's ${current.rootKey}, or any identifier. Every box shows its outcome on it.` : "One real subject's ID, once the root table is chosen."}
            >
              <Input value={sample} placeholder={rootTable ? `a ${current.rootKey}` : ""} disabled={!rootTable} onChange={(e) => setSample(e.target.value)} />
            </Field>
            {rootTable && (
              <Field id="root-key" label={`Root key, the name ${rootTable.keyColumn} goes by`}>
                {/* An existing entity's probes and runs read its root key: renamed in its YAML, with them. */}
                <Input value={current.rootKey} disabled={opening !== undefined} onChange={(e) => renameRootKey(e.target.value.trim())} />
              </Field>
            )}
          </FormGrid>
          {rootTable && !current.identifiers.some((i) => i.name === current.rootKey && i.pii) && (
            // Not offered for a root key that is PII: a listing would show it, and the backend refuses it.
            <PickRecent
              application={application?.name ?? ""}
              entity={current.entity}
              title={current.title || current.entity || "record"}
              environment={environment}
              draft={unchanged ? undefined : yaml}
              reason={production ? investigation.reason : "proactive_check"}
              reference={production ? investigation.reference : ""}
              notYet={current.entity === "" ? "An entity id first." : taken ? `${current.entity} already exists.` : undefined}
              chosen={sample.trim() === "" ? [] : [sample.trim()]}
              onPick={setSample}
            />
          )}
          {taken && (
            // The field says so as an alert; this says what to do about it.
            <p className="hint" id="entity-taken">
              <RouterLink to={`/probes/entities/${encodeURIComponent(current.entity)}`}>Open {current.entity} in the entity graph</RouterLink>, or choose another name.
            </p>
          )}
          {production && (
            <div role="group" aria-label="Production lookups">
              <p className="hint">In Production nothing is read until you press Check sample, with a reason and a reference, asked once this session.</p>
              <FormGrid>
                <Field id="graph-reason" label="Reason">
                  <Select value={investigation.reason} onChange={(e) => investigate({ reason: e.target.value as Reason | "" })}>
                    <option value="">Choose…</option>
                    {(Object.keys(REASON_LABELS) as Reason[]).map((r) => (
                      <option key={r} value={r}>
                        {REASON_LABELS[r]}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field id="graph-reference" label="Reference">
                  <Input value={investigation.reference} placeholder={REFERENCE_PLACEHOLDER} onChange={(e) => investigate({ reference: e.target.value })} />
                </Field>
              </FormGrid>
              <Button
                type="button"
                disabled={request === undefined || lookups.busy || check.isFetching}
                disabledReason={request === undefined ? "A root table, a sample, a reason and a reference first" : undefined}
                onClick={checkSample}
              >
                Check sample
              </Button>
            </div>
          )}
          {notices.map((n) => (
            <p key={n} className="hint">
              {n}
            </p>
          ))}
        </section>

        {rootTable && (
          // From 1440 px, what adds to the graph is beside it; below that it follows.
          <div className="wide:grid wide:grid-cols-10 wide:items-start wide:gap-4">
            <div className="min-w-0 wide:col-span-7">
              <section className="card" aria-labelledby="graph-title">
                <h2 id="graph-title">Entity graph</h2>
                <p role="status" aria-live="polite" aria-label="Last check" className="hint">
                  Last check: {lastCheckText}
                </p>
                {!production && unsent.length > 0 && (
                  <div role="group" aria-label="First REST request">
                    <p className="hint">
                      Nothing is sent to {[...new Set(current.locations.filter((l) => isRest(l) && unsent.includes(`${l.connector} ${l.path ?? ""}`)).map((l) => l.connector))].join(", ")} until you
                      press Check sample. After its first lookup, its path is looked up as you edit, like the rest.
                    </p>
                    <Button type="button" disabled={request === undefined || lookups.busy} disabledReason={request === undefined ? "A sample, and every save check passing, first" : undefined} onClick={sendFirst}>
                      Check sample
                    </Button>
                  </div>
                )}
                {lookups.error && !refusal && (
                  <div className="error-state" role="alert">
                    <p>{lookups.error.message}</p>
                    <Button type="button" variant="outline" onClick={lookAgain}>
                      Retry
                    </Button>
                  </div>
                )}
                {refusal && (
                  <p className="form-error" role="alert">
                    The sample was not looked up: {refusal.message}
                  </p>
                )}
                {wide ? (
                  <EntityGraph label={`Entity graph of ${current.entity || "the new entity"}`} locations={graph.locations} keys={graph.keys} selected={focus?.name ?? ""} onSelect={setSelected} />
                ) : (
                  <EntityOutline label={`Outline of ${current.entity || "the new entity"}`} locations={graph.locations} keys={graph.keys} selected={focus?.name ?? ""} onSelect={setSelected} />
                )}
                {focus && focusOutcome && (
                  <section id="box-details" aria-label={`${focus.title || focus.name}: details`} className="mt-4">
                    <h3>{focus.title || focus.name}</h3>
                    <p>
                      {focusOutcome.label}
                      {focusOutcome.detail ? `: ${focusOutcome.detail}` : ""}
                    </p>
                    <p className="hint">
                      <code>{focus.connector}</code> · {isRest(focus) ? <code>{sourceText(focus, current.rootKey)}</code> : <><code>{focus.table}</code> · by <code>{focus.keyColumn}</code></>}
                      {focus.keyFrom ? (
                        <>
                          {" "}
                          from <code>{`${focus.keyFrom.location}.${focus.keyFrom.field}`}</code>
                        </>
                      ) : (
                        ", the root key"
                      )}
                    </p>
                    {focus.kept !== undefined && (
                      <p className="hint">
                        Kept as written: {focus.kept}. The graph draws it and looks it up, and saves it unchanged; edit it in a probe's Entity YAML.
                      </p>
                    )}
                    {/* Keyed by the box and the entry, so a preview never outlives the fix it was made for. */}
                    {focusFix && <BoxFixPanel key={`${focus.name} ${JSON.stringify(focusFix.entry)}`} application={application.name} box={focus.title || focus.name} fix={focusFix} />}
                  </section>
                )}
              </section>
              <EntityLocations
                checks={checks}
                fixes={fixes}
                onShowFix={showFix}
                locations={current.locations}
                rootKey={current.rootKey}
                tables={tables}
                catalog={catalogTables}
                rowCeilings={rowCeilings}
                inUse={fieldsInUse(current)}
                onChange={setLocations}
              />
            </div>
            <div className="min-w-0 wide:col-span-3">
              <FollowKeys
                locations={current.locations}
                selected={focus ?? rootTable}
                rootKey={current.rootKey}
                tables={tables}
                catalog={catalogTables}
                rowCeilings={rowCeilings}
                restConnectors={restConnectors}
                review={review.data?.tables ?? []}
                onChange={setLocations}
              />
              <EntityIdentifiers
                rootKey={current.rootKey}
                identifiers={current.identifiers}
                candidates={identifierCandidates(current.locations, tables, current.rootKey)}
                sampleOf={(location, field) => sampleValue(finished, location ?? rootTable.name, field)}
                onChange={(identifiers) => update({ identifiers })}
              />
            </div>
          </div>
        )}

        {opening !== undefined && (
          <BrokenProbes
            application={application.name}
            entity={current.entity}
            broken={brokenProbes([...(check.data?.failures ?? []), ...(saveError?.errors ?? [])])}
            edits={probeEdits}
            onEdit={(probe, text) => {
              const rest = Object.fromEntries(Object.entries(probeEdits).filter(([name]) => name !== probe));
              setProbeEdits(text === undefined ? rest : { ...rest, [probe]: text });
              setPreview(undefined);
            }}
          />
        )}

        {rootTable && (
          <section className="card" aria-labelledby="create-title">
            <h2 id="create-title">{opening === undefined ? "Create" : "Save"}</h2>
            <FormGrid>
              <Field id="entity-title" label="Title">
                <Input value={current.title} placeholder={entityTitle({ entity: current.entity, title: "" }) || "such as Visitor"} onChange={(e) => update({ title: e.target.value })} />
              </Field>
              <Field id="entity-owner" label="Owning team">
                <Input value={current.owner} onChange={(e) => update({ owner: e.target.value })} />
              </Field>
            </FormGrid>
            <pre className="yaml-preview" tabIndex={0} aria-label={`${current.entity}.yaml`}>
              {yaml}
            </pre>
            {failing.length > 0 && (
              <p className="form-error" role="alert">
                {failing.join(", ")} {failing.length === 1 ? "fails" : "fail"} a save check. Fix or remove {failing.length === 1 ? "it" : "them"} under Locations:
                nothing is left out of the entity without you.
              </p>
            )}
            {problems.length > 0 ? (
              <ul className="form-error" aria-label="Before it can be created">
                {problems.map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ul>
            ) : (
              <>
                {preview === undefined || stale ? (
                  // Outside Production a failing check is already known; in Production this press runs them.
                  <Button
                    type="button"
                    disabled={taken || unchanged || save.isPending || (!production && checked && !passed)}
                    disabledReason={unchanged ? "Nothing has changed since it was opened" : undefined}
                    onClick={() => save.mutate(undefined)}
                  >
                    {opening === undefined ? `Create ${current.entity}` : `Save ${current.entity}`}
                  </Button>
                ) : (
                  <>
                    <SaveChecksPanel report={preview.change.report} loading={save.isPending} error={save.error?.message} onCheck={() => save.mutate(undefined)} />
                    <ChangePreview change={preview.change} stale={stale} />
                    {(preview.change.probe_changes ?? []).map((c) => (
                      <ChangePreview key={c.path} change={c} stale={stale} />
                    ))}
                    {saveError?.needsAcknowledgement && (
                      <label>
                        <input type="checkbox" checked={acknowledged} onChange={(e) => setAcknowledged(e.target.checked)} /> Save without the plan check, recorded in
                        the audit with my name
                      </label>
                    )}
                    <Button type="button" disabled={!preview.change.report.can_save || save.isPending} onClick={() => save.mutate(preview.change.base)}>
                      {(preview.change.probe_changes ?? []).length > 0 ? `Write ${1 + (preview.change.probe_changes ?? []).length} files` : `Write ${preview.change.path}`}
                    </Button>
                  </>
                )}
                {saveError && saveError.errors.length > 0 && !saveError.needsAcknowledgement && (
                  <ul className="form-error" aria-label="Failed save checks">
                    {saveError.errors.map((e) => (
                      <li key={`${e.field}: ${e.message}`}>
                        {e.field}: {e.message}
                      </li>
                    ))}
                  </ul>
                )}
                {save.isError && !saveError && (
                  <p className="form-error" role="alert">
                    {save.error.message}
                  </p>
                )}
              </>
            )}
          </section>
        )}
      </>
    );
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1>{opening === undefined ? "New entity" : `${opening} in the entity graph`}</h1>
          <p className="hint">
            {application.title} · tables imported in {environment.title}
          </p>
        </div>
      </div>
      {body}
    </>
  );
}
