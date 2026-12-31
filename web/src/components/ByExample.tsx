// Author: @SaadZarook
import { useMutation } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";
import { DraftRefusedError, PasswordMissingError, startDraftRun, type Entity, type Proposal, type Proposals, type Reason, type Run } from "../api/client";
import { useExampleRuns, useProposals } from "../api/useProposals";
import { addProposals, exampleProbeYaml, hasRule, leftOut, MAX_EXAMPLES, MIN_EXAMPLES } from "../blocks/byExample";
import { REASON_LABELS, REFERENCE_PLACEHOLDER } from "../reasons";
import { useSelection } from "../selection";
import { Button, Field, Input, Select } from "../ui";
import { PickRecent } from "./PickRecent";
import { RunNeedsPassword } from "./RunNeedsPassword";

interface ByExampleProps {
  application: string;
  entity: Entity | undefined;
  /** The probe's YAML: a ticked proposal becomes a check in it, and so a block. */
  yaml: string;
  onChange: (yaml: string) => void;
  /** Show the checks just added, as blocks. */
  onShowBlocks: () => void;
  /** Its tab is shown. Hidden, it renders nothing but keeps the examples read and what is ticked. */
  active: boolean;
}

interface Started {
  application: string;
  entity: string;
  runs: string[];
  /** The ID each run was asked for, in the runs' order: what names an example that has no subject. */
  values: string[];
}

interface Unread {
  run: string;
  subject: string;
  location: string;
  reason: string;
}

/**
 * The lookup that failed in an example's run, if one did (#318). Such a run read nothing it can
 * vouch for: a failed root lookup leaves every other location Blocked, which is not "0 Found".
 */
function failedLookup(run: Run): { location: string; reason: string } | undefined {
  const failed = (run.locations ?? []).find((result) => (result.parent === undefined || result.parent === null) && result.outcome === "error");
  if (failed === undefined) return undefined;
  return { location: failed.title || failed.location, reason: failed.reason || "the lookup failed" };
}

const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;

/**
 * Probe by example (docs/v0.4.md): 2 or 3 records known to be healthy, each read by a draft test
 * run with every guard, and the checks the backend proposes from them. It proposes; a person
 * ticks, and nothing is saved until Save.
 */
export function ByExample({ application, entity, yaml, onChange, onShowBlocks, active }: ByExampleProps) {
  const { environment } = useSelection();
  const production = environment?.production === true;
  const [ids, setIds] = useState<string[]>(["", "", ""]);
  // Outside Production an example read is a proactive check; in Production a person says why.
  const [reason, setReason] = useState<Reason | "">("");
  const [reference, setReference] = useState("");
  const chosenReason: Reason | "" = reason !== "" ? reason : production ? "" : "proactive_check";
  const [started, setStarted] = useState<Started>();
  const here = started !== undefined && started.application === application && started.entity === entity?.entity ? started : undefined;

  const values = ids.map((id) => id.trim()).filter((id) => id !== "");
  const repeated = new Set(values).size !== values.length;
  const ready = entity !== undefined && environment !== undefined && values.length >= MIN_EXAMPLES && !repeated && chosenReason !== "" && (!production || reference.trim() !== "");

  // One run after another: each counts toward the run limit, and a refusal stops the rest.
  const read = useMutation({
    mutationFn: async (asked: { application: string; environment: string; entity: Entity; values: string[]; reason: Reason; reference: string }) => {
      const runs: string[] = [];
      for (const value of asked.values) {
        runs.push(
          await startDraftRun(asked.application, {
            probe: exampleProbeYaml(asked.entity, asked.entity.owner ?? undefined),
            environment: asked.environment,
            value,
            investigation: { reason: asked.reason, reference: asked.reference || undefined },
          }),
        );
      }
      return { application: asked.application, entity: asked.entity.entity, runs, values: asked.values };
    },
    onSuccess: setStarted,
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!ready) return;
    setStarted(undefined);
    read.mutate({ application, environment: environment.name, entity, values, reason: chosenReason, reference: reference.trim() });
  }

  /** The same IDs once more: what was read is cleared first, as a new read does. */
  function readAgain() {
    if (read.variables === undefined) return;
    setStarted(undefined);
    read.mutate(read.variables);
  }

  const runs = useExampleRuns(here?.runs ?? []);
  const finished = here !== undefined && runs.length > 0 && runs.every((run) => run.data !== undefined && run.data.status !== "running");
  const runError = runs.find((run) => run.isError)?.error;
  // An example whose lookup failed is never proposed from: it is named, with where and why.
  const unread: Unread[] = !finished
    ? []
    : runs.flatMap((run, index) => {
        const failed = run.data === undefined ? undefined : failedLookup(run.data);
        const id = here?.runs[index];
        if (failed === undefined || id === undefined) return [];
        return [{ run: id, subject: run.data?.subject ?? here?.values[index] ?? id, ...failed }];
      });
  const readRuns = (here?.runs ?? []).filter((id) => !unread.some((example) => example.run === id));
  const enough = readRuns.length >= MIN_EXAMPLES;
  const proposals = useProposals(application, entity?.entity ?? "", readRuns, finished && enough);
  const refused = read.error instanceof DraftRefusedError ? read.error : undefined;
  const missing = [values.length < MIN_EXAMPLES && `${MIN_EXAMPLES} or ${MAX_EXAMPLES} IDs`, repeated && "each ID once", chosenReason === "" && "a reason", production && reference.trim() === "" && "a reference"].filter(
    (part): part is string => typeof part === "string",
  );

  // One tree either way, so the proposals below keep their place and their ticks while hidden.
  return (
    <div className="blocks" hidden={!active}>
      {active && (
      <form className="block-card flex flex-col gap-3" onSubmit={submit} aria-label="Examples">
        <div>
          <h2 className="m-0 text-base font-semibold text-foreground">Healthy examples</h2>
          <p className="blocks-note">
            Give {MIN_EXAMPLES} or {MAX_EXAMPLES} {entity?.title ? `${entity.title} records` : "records"} you know are healthy. Each is read once, as a test run with every guard, stored and audited. ProbeOwl then proposes the checks
            that hold for all of them.
          </p>
        </div>
        <div className="flex min-w-0 flex-wrap gap-3">
          {ids.map((id, index) => (
            <Field key={index} id={`example-${index}`} label={`Example ${index + 1}${index >= MIN_EXAMPLES ? " (optional)" : ""}`}>
              <Input className="font-mono" value={id} spellCheck={false} placeholder={entity ? `a ${entity.root_key}` : ""} onChange={(e) => setIds(ids.map((old, i) => (i === index ? e.target.value : old)))} />
            </Field>
          ))}
        </div>
        <div className="flex min-w-0 flex-wrap gap-3">
          <Field id="example-reason" label="Reason">
            <Select value={chosenReason} onChange={(e) => setReason(e.target.value as Reason | "")}>
              {production && <option value="">Select a reason</option>}
              {Object.entries(REASON_LABELS).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <Field id="example-reference" label={`Reference${production ? "" : " (optional)"}`}>
            <Input value={reference} onChange={(e) => setReference(e.target.value)} placeholder={REFERENCE_PLACEHOLDER} />
          </Field>
        </div>
        {entity !== undefined && entity.identifiers?.[entity.root_key]?.pii !== true && (
          // Not offered for a root key that is PII: a listing would show it, and the backend refuses it.
          <PickRecent
            application={application}
            entity={entity.entity}
            title={entity.title || entity.entity}
            environment={environment}
            reason={chosenReason}
            reference={reference}
            notYet={ids.every((id) => id.trim() !== "") ? "Every example is filled in: clear one to pick another." : undefined}
            chosen={values}
            onPick={(subject) => {
              const empty = ids.findIndex((id) => id.trim() === "");
              if (empty >= 0) setIds(ids.map((old, i) => (i === empty ? subject : old)));
            }}
          />
        )}
        <div>
          <Button type="submit" disabled={!ready || read.isPending} disabledReason={read.isPending || missing.length === 0 ? undefined : `To read the examples: ${missing.join(", ")}.`}>
            {read.isPending ? "Starting…" : `Read the examples${environment ? ` in ${environment.title}` : ""}`}
          </Button>
        </div>
        {refused && (
          <div role="alert" className="form-error">
            <p>{refused.message}</p>
            <ul>
              {refused.failures.map((f) => (
                <li key={f.field}>
                  {f.field}: {f.message}
                </li>
              ))}
            </ul>
          </div>
        )}
        {read.isError && !refused && !(read.error instanceof PasswordMissingError) && (
          <p role="alert" className="form-error">
            {read.error.message} No check was proposed.
          </p>
        )}
      </form>
      )}
      {active && (
      <RunNeedsPassword
        error={read.error}
        request={read.variables && { application: read.variables.application, environment: read.variables.environment }}
        onRerun={() => read.variables && read.mutate(read.variables)}
      />
      )}

      {active && here !== undefined && !finished && runError === undefined && <p aria-busy="true">Reading {plural(here.runs.length, "example")}…</p>}
      {active && runError && (
        <div className="error-state" role="alert">
          <p>{runError.message}</p>
          <Button type="button" onClick={() => runs.forEach((run) => run.isError && void run.refetch())}>
            Retry
          </Button>
        </div>
      )}
      {active && unread.length > 0 && (
        <section className="block-card" role="alert" aria-label="Examples not read">
          <h2 className="m-0 text-base font-semibold text-foreground">{unread.length === 1 ? "An example couldn't be read" : `${unread.length} examples couldn't be read`}</h2>
          <ul className="m-0 mt-2 grid list-none gap-1 p-0 text-sm text-foreground">
            {unread.map((example) => (
              <li key={example.run}>
                <code className="font-mono">{example.subject}</code> couldn&apos;t be read · {example.location}: {example.reason}
              </li>
            ))}
          </ul>
          <p className="blocks-note mt-2">
            {enough
              ? `The checks below are proposed from the other ${plural(readRuns.length, "example")} only.`
              : `No check was proposed: ${MIN_EXAMPLES} examples must be read, and ${readRuns.length === 0 ? "none was" : "only 1 was"}.`}{" "}
            A lookup that failed says nothing about the record, so it is not counted as not Found.
          </p>
          <div className="mt-2">
            <Button type="button" disabled={read.isPending} onClick={readAgain}>
              Read the examples again
            </Button>
          </div>
        </section>
      )}
      {active && finished && enough && proposals.isPending && <p aria-busy="true">Working out what holds for every example…</p>}
      {active && proposals.isError && (
        <div className="error-state" role="alert">
          <p>{proposals.error.message}</p>
          <Button type="button" onClick={() => void proposals.refetch()}>
            Retry
          </Button>
        </div>
      )}
      {enough && proposals.data && <Proposed key={readRuns.join()} active={active} found={proposals.data} yaml={yaml} onChange={onChange} onShowBlocks={onShowBlocks} />}
    </div>
  );
}

function Proposed({ active, found, yaml, onChange, onShowBlocks }: { active: boolean; found: Proposals; yaml: string; onChange: (yaml: string) => void; onShowBlocks: () => void }) {
  const total = found.examples.length;
  // Only what held for every example starts ticked: the rest is for a person to judge.
  const [ticked, setTicked] = useState<ReadonlySet<string>>(() => new Set(found.proposals.filter((p) => p.holds_for_all).map((p) => p.rule)));
  const [added, setAdded] = useState<number>();
  const [failed, setFailed] = useState(false);
  const chosen = found.proposals.filter((p) => ticked.has(p.rule) && !hasRule(yaml, p.rule));

  function add() {
    const next = addProposals(yaml, chosen);
    setFailed(next === undefined);
    if (next === undefined) return;
    setAdded(chosen.length);
    onChange(next);
  }

  if (!active) return null;
  return (
    <>
      <section className="block-card" aria-label="Examples read">
        <h2 className="m-0 text-base font-semibold text-foreground">Examples read</h2>
        <ul className="m-0 mt-2 flex list-none flex-wrap gap-x-6 gap-y-1 p-0 text-sm text-foreground">
          {found.examples.map((example) => (
            <li key={example.run}>
              <code className="font-mono">{example.subject ?? "not resolved"}</code>{" "}
              <span className="text-muted">
                · {example.found} of {example.locations} Found
              </span>
            </li>
          ))}
        </ul>
      </section>

      <section className="block-card" aria-label="Proposed checks">
        <h2 className="m-0 text-base font-semibold text-foreground">Proposed checks</h2>
        {found.proposals.length === 0 ? (
          <p className="blocks-note mt-2">Nothing held for these examples that ProbeOwl would propose. Add checks in Blocks, or try other examples.</p>
        ) : (
          <>
            <p className="blocks-note mt-1">Tick the ones that mean something. A ticked check is added to the draft as a block; nothing is saved until you press Save.</p>
            <ul className="m-0 mt-3 grid list-none gap-3 p-0">
              {found.proposals.map((proposal) => (
                <ProposalRow
                  key={proposal.rule}
                  proposal={proposal}
                  total={total}
                  subjects={new Map(found.examples.map((e) => [e.run, e.subject ?? e.run]))}
                  present={hasRule(yaml, proposal.rule)}
                  ticked={ticked.has(proposal.rule)}
                  onTick={(on) => {
                    const next = new Set(ticked);
                    if (on) next.add(proposal.rule);
                    else next.delete(proposal.rule);
                    setTicked(next);
                  }}
                />
              ))}
            </ul>
            <div className="mt-4 flex min-w-0 flex-wrap items-center gap-3">
              <Button type="button" onClick={add} disabled={chosen.length === 0} disabledReason="Tick a check that is not in the probe yet.">
                {chosen.length === 0 ? "Add checks" : `Add ${plural(chosen.length, "check")}`}
              </Button>
              {added !== undefined && !failed && (
                <p className="m-0 text-sm text-foreground" role="status">
                  {plural(added, "check")} added to the draft.{" "}
                  <button type="button" className="underline" onClick={onShowBlocks}>
                    See them as blocks
                  </button>
                </p>
              )}
              {failed && (
                <p className="m-0 text-sm text-production-text" role="alert">
                  This probe has no list of checks that always apply to add to. Nothing was added: add one in the YAML first.
                </p>
              )}
            </div>
          </>
        )}
      </section>

      {found.not_proposed.length > 0 && (
        <section className="block-card" aria-label="Not proposed">
          <h2 className="m-0 text-base font-semibold text-foreground">Not proposed</h2>
          <dl className="m-0 mt-2 grid gap-2 text-sm">
            {leftOut(found.not_proposed).map((group) => (
              <div key={group.reason}>
                <dt className="text-foreground">{group.reason}</dt>
                <dd className="m-0 break-words font-mono text-muted">{group.names.join(", ")}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}

      <section className="block-card" aria-label="Try on a failing record">
        <p className="m-0 text-sm text-foreground">A check that holds for healthy records is not yet a check that catches a fault. Run the draft on a record you know is wrong and see which checks fail.</p>
        <div className="mt-3">
          <Button type="button" variant="outline" onClick={() => document.getElementById("test-run-value")?.focus()}>
            Try on a failing record
          </Button>
        </div>
      </section>
    </>
  );
}

function ProposalRow({ proposal, total, subjects, present, ticked, onTick }: { proposal: Proposal; total: number; subjects: Map<string, string>; present: boolean; ticked: boolean; onTick: (on: boolean) => void }) {
  const id = useId();
  return (
    <li className="min-w-0 rounded-md border border-border p-3">
      <div className="flex min-w-0 items-start gap-3">
        <input id={id} type="checkbox" className="mt-1" checked={present || ticked} disabled={present} onChange={(e) => onTick(e.target.checked)} />
        <div className="min-w-0">
          <label htmlFor={id} className="text-sm font-medium text-foreground">
            {proposal.sentence ?? proposal.rule}
          </label>
          <p className="m-0 break-words font-mono text-xs text-muted">{proposal.rule}</p>
          <p className="m-0 mt-1 text-xs text-muted">
            {present ? "Already in the probe · " : ""}
            Held for {proposal.held_for.length} of {total}
            {proposal.values.length > 0 && (
              <>
                {" · read "}
                {proposal.values.map((v, index) => (
                  <span key={v.run}>
                    {index > 0 && ", "}
                    <span className="font-mono">{v.value}</span>
                    <span className="sr-only"> in {subjects.get(v.run) ?? v.run}</span>
                  </span>
                ))}
              </>
            )}
          </p>
        </div>
      </div>
    </li>
  );
}
