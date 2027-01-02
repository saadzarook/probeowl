// Author: @SaadZarook
import { stringify } from "yaml";
import { sampleRun } from "./fixtures/sampleRun";
import { parse } from "yaml";
import { delay, http, HttpResponse } from "msw";
import type { ApplicationSummary, CatalogChange, CatalogReview, CatalogTable, TableReview, DraftConnection, KillSwitch, KillTarget, ProbeChange, SaveApplication, SaveConnector, SaveEntity, SaveSecret, SaveProbe, SetKillSwitch, StartRun } from "../src/api/client";
import type { CompareRequest } from "../../plugins/compare_files/web/types";
import { compareFilesManifest, compareFilesResult } from "./fixtures/compareFiles";
import { auditEvents } from "./fixtures/audit";
import type { ListRecentSubjects, RecentSubjects } from "../src/api/client";
import type { FieldError, FormatRule, HealthyAttempt, HealthyComparison, ParsedRule, ParseRules, ProbeSummary, Proposals, ProposeChecks, Run, RunbookView, SaveCheck, StepInRun } from "../src/api/client";
import draftRunTimeFilter from "./fixtures/backend/draft-run-time-filter.json";
import proposalAnswers from "./fixtures/proposals.json";
import ruleAnswers from "./fixtures/rules.json";
import topupCompletedYaml from "../../examples/wallet/probes/topup_completed.yaml?raw";
import visitorCardsYaml from "../../examples/card-access/probes/visitor_cards.yaml?raw";
import entitySavePlanScan from "./fixtures/backend/entity-save-plan-scan.json";
import entitySaveTimeFilter from "./fixtures/backend/entity-save-time-filter.json";
import stepPlanNotRun from "./fixtures/backend/step-plan-not-run.json";
import stepPlanScan from "./fixtures/backend/step-plan-scan.json";
import { CONFIGURATION_HEADER } from "../src/api/configuration";
import { mockSearch, type Searchable } from "./search";
import { detectIdentifier } from "../src/identifiers";
import {
  ambiguousEmailRun,
  applications,
  cardAccessConnectors,
  payoutsConnectors,
  walletConnectors,
  cardAccessCatalog,
  cardAccessReview,
  draftRun,
  passingReport,
  unboundReport,
  unboundUatReport,
  piiReport,
  timeFilterReport,
  unreadableReport,
  cardAccessProbes,
  failedValidateRun,
  inProduction,
  inactiveVisitorRun,
  notConfiguredCardRun,
  plantedCardRun,
  manyStatusesRun,
  withTitles,
  runningCardRun,
  runningValidateRun,
  skippedCardRun,
  stoppedCardRun,
  lateValidateRun,
  stoppedValidateRun,
  partialValidateRun,
  unreadableValidateRun,
  lockedDraftRun,
  skippedValidateRun,
  schemaSnapshots,
  truncatedAccessSnapshot,
  UNIMPORTED,
  topUpEntity,
  unknownVisitorRun,
  visitorEntity,
  walletCatalog,
  walletProbes,
  walletReviewTables,
  addedConnectorSnapshot,
  topUpDifferences,
  afterARestart,
  allSame,
  allNotCompared,
  someNotCompared,
  flaggedRunbook,
  outboxResult,
  stepsInRun,
  topUpNotCredited,
  walletRunPages,
  currentUser,
} from "./fixtures";

/** A started run reports `running` for this many polls, then a finished run. */
export const POLLS_BEFORE_FINISHED = 2;

/** Snapshots imported since the page loaded, keyed by application/connector/environment. */
const imported = new Map<string, unknown>();
const importKey = (application: string, connector: string, environment: string) => `${application}/${connector}/${environment}`;
/** How long the mocked import takes, so the progress state can be seen. */
export const IMPORT_DELAY_MS = 600;

/** Tables written to catalog.yaml since the page loaded, by application. */
const written = new Map<string, CatalogTable[]>();
/** How many times catalog.yaml changed since the page loaded, by application; a preview's base names the version it saw. */
const versions = new Map<string, number>();
const baseOf = (application: string) => `sha256:mock-${versions.get(application) ?? 0}`;
/** A confirm of this table finds catalog.yaml edited by someone else after its preview, once. */
// A sample whose first lookup hits the run limit, so the graph's Retry can be seen (#163).
const RUN_LIMIT_ONCE = new Set(["VP00000429"]);
const CONFLICTS_ONCE = new Set(["user_provider_ids", "topup_conflict"]);
const FAILS_ONCE = new Set(["visitor_cards"]);
const killSwitches: KillSwitch[] = [];
let killSwitchUnknown = false;

function sameKillTarget(a: KillTarget, b: KillTarget): boolean {
  return a.scope === b.scope && (a.application ?? null) === (b.application ?? null) && (a.connector ?? null) === (b.connector ?? null);
}

function stoppedBy(application: string, connector: string): string | undefined {
  const found = killSwitches.find(
    (s) => s.scope === "global" || (s.application === application && (s.scope === "application" || s.connector === connector)),
  );
  return found && `stopped by the kill switch: ${found.reason}`;
}
const KEPT_COMMENT = "# A comment only the real file has.";

// mock-no-catalog: Wallet as owl init leaves it, its schema imported but no catalog.yaml yet.
const noCatalog = (application: string) => application === "wallet" && localStorage.getItem("mock-no-catalog") !== null;
// mock-uat-only-imports: Card access imported in UAT only, so Production has no tables (#94).
const notImportedHere = (application: string, environment: string) =>
  application === "card_access" && environment === "prod" && localStorage.getItem("mock-uat-only-imports") !== null;

const catalogOf = (application: string): CatalogTable[] | undefined => {
  const added = written.get(application) ?? [];
  const base = noCatalog(application) ? (added.length > 0 ? [] : undefined) : { wallet: walletCatalog, card_access: cardAccessCatalog }[application]?.tables;
  if (!base) return undefined;
  return [...base.filter((t) => !added.some((a) => a.connector === t.connector && a.table === t.table)), ...added];
};

const KEY_ROLES = ["primary_key", "link", "external_key"];

/**
 * A new entity's refusal, as the backend gives it for the two cases the wizard's specs build: cards
 * looked up by status, which the plan check finds would read the whole table, and topups (a
 * Transaction table) read by a column the catalog doesn't call a key. Both answers are the backend's
 * own (backend/tests/test_mock_answers.py, #108); anything else passes.
 */
function entityRefusal(application: string, text: string): Problem | undefined {
  const entity = parse(text) as { locations?: Record<string, { using?: string; lookup?: string }> };
  for (const location of Object.values(entity.locations ?? {})) {
    const read = /FROM (?:\w+\.)?(\w+) WHERE (\w+) = :/.exec(location.lookup ?? "");
    if (!read) continue;
    const [, table = "", column = ""] = read;
    if (table === "cards" && column === "status") return entitySavePlanScan as Problem;
    if (table !== "topups") continue;
    const entry = catalogOf(application)?.find((t) => t.connector === location.using && t.table === table);
    if (entry && !entry.columns[column]?.roles.some((role) => KEY_ROLES.includes(role))) return entitySaveTimeFilter as Problem;
  }
  return undefined;
}

function reviewOf(application: string): CatalogReview | undefined {
  const found = baseReviewOf(application);
  const base =
    found && notImportedHere(application, "prod")
      ? { ...found, tables: found.tables.map((t) => ({ ...t, imported_in: t.imported_in.filter((e) => e !== "prod") })) }
      : found;
  const added = addedImports.get(application) ?? [];
  if (!base || added.length === 0) return base;
  // A connector added through Add connection: its tables suggested, until each is confirmed.
  const confirmed = catalogOf(application) ?? [];
  const labelOf = (connector: string, table: string) => confirmed.find((c) => c.connector === connector && c.table === table)?.label ?? null;
  const tables = added.flatMap(({ connector, environment }): TableReview[] => [
    {
      connector,
      schema: null,
      table: "visitor_profile",
      imported_in: [environment],
      label: labelOf(connector, "visitor_profile"),
      suggestion: { label: "master", reasons: ["one row per visitor, keyed by id"], columns: { id: ["primary_key"], email: ["pii"] } },
    },
    {
      connector,
      schema: null,
      table: "cards",
      imported_in: [environment],
      label: labelOf(connector, "cards"),
      suggestion: { label: "transaction", reasons: ["many rows per visitor", "valid_to looks like its time column"], columns: { card_id: ["primary_key"], valid_to: ["time"] } },
    },
  ]);
  return { ...base, tables: [...base.tables, ...tables], unconfirmed: base.unconfirmed + tables.filter((t) => t.label === null).length };
}

function baseReviewOf(application: string): CatalogReview | undefined {
  if (application === "card_access") return cardAccessReview;
  // As owl serve answers: an application with nothing imported or confirmed has an empty review.
  if (application !== "wallet") return applications.some((a) => a.name === application) ? { application, tables: [], unconfirmed: 0, drifted: 0 } : undefined;
  const confirmed = catalogOf(application) ?? [];
  const tables = walletReviewTables().map((t) => ({ ...t, label: confirmed.find((c) => c.table === t.table)?.label ?? null }));
  return {
    application,
    tables,
    unconfirmed: tables.filter((t) => t.label === null && t.suggestion !== null).length,
    drifted: tables.filter((t) => (t.drift ?? []).length > 0).length,
  };
}

const yamlLines = (t: CatalogTable): string[] => [
  `  - connector: ${t.connector}`,
  `    table: ${t.table}`,
  `    label: ${t.label}`,
  `    owner: ${t.owner}`,
  ...(t.description ? [`    description: ${t.description}`] : []),
  "    columns:",
  ...Object.entries(t.columns).flatMap(([name, c]) => [
    `      ${name}:`,
    `        roles: [${c.roles.join(", ")}]`,
    ...(c.indexed ? ["        indexed: true"] : []),
    ...((c.values ?? []).length > 0 ? [`        values: [${(c.values ?? []).join(", ")}]`] : []),
    ...(c.links_to ? [`        links_to: {${Object.entries(c.links_to).map(([k, v]) => `${k}: ${String(v)}`).join(", ")}}`] : []),
  ]),
];

/** A unified diff of the entry replacing the table's confirmed one, or appended to the file. */
function diffFor(application: string, entry: CatalogTable): string {
  const old = catalogOf(application)?.find((t) => t.connector === entry.connector && t.table === entry.table);
  const path = `${application.replace(/_/g, "-")}/catalog.yaml`;
  const removed = old ? yamlLines(old).map((l) => `-${l}`) : [];
  const added = yamlLines(entry).map((l) => `+${l}`);
  return [`--- a/${path}`, `+++ b/${path}`, `@@ tables @@`, ...removed, ...added].join("\n");
}

// sample: the entity graph's draft entity, for a sample lookup (#163).
const polls = new Map<string, { seen: number; request: StartRun; fromRun?: string; sample?: string }>();
const comparisons = new Map<string, { attempt: HealthyAttempt; healthy?: string; seen: number }>();
const failedOnce = new Set<string>();
let nextRun = 1;

/**
 * As owl serve answers: with how many times it reloaded its configuration. localStorage "mock-configuration"
 * stands for an owl reload run in a terminal while the page is open.
 */
/** As owl serve does after a setup write: it reloads, so its answers carry the next configuration. */
function reloadedByAWrite(): void {
  localStorage.setItem("mock-configuration", String(Number(localStorage.getItem("mock-configuration") ?? "0") + 1));
}

function json(body: Parameters<typeof HttpResponse.json>[0], init?: ResponseInit) {
  const headers = new Headers(init?.headers);
  headers.set(CONFIGURATION_HEADER, localStorage.getItem("mock-configuration") ?? "0");
  return HttpResponse.json(body, { ...init, headers });
}

function problem(status: number, title: string, detail: string, errors?: { field: string; message: string }[]) {
  return json({ type: "about:blank", title, status, detail, errors }, {
    status,
    headers: { "Content-Type": "application/problem+json" },
  });
}

interface Problem {
  type: string;
  title: string;
  status: number;
  detail: string;
  instance?: string;
  errors?: FieldError[];
}

/** One of the backend's own answers (web/mocks/fixtures/backend), as it is. */
function answer(found: Problem) {
  return json(found, { status: found.status, headers: { "Content-Type": "application/problem+json" } });
}

/** A draft refused for its failed save checks, shaped as the backend's refuse_failures shapes it. */
/**
 * As the backend checks an existing entity with each of its probes (#161, #174), simplified: a probe
 * reads every location its entity has on disk, so one the change removes breaks it, unless the probe
 * is sent fixed with the entity, its YAML no longer counting that location.
 */
function brokenBy(application: string, entity: string, text: string, probes: Record<string, string>): SaveCheck[] {
  const stored = entitiesOf(application).find((e) => e.entity === entity);
  if (!stored) return [];
  const now = Object.keys((parse(text) as { locations?: Record<string, unknown> }).locations ?? {});
  const gone = Object.keys(stored.locations).filter((l) => !now.includes(l));
  const known = (application === "wallet" ? walletProbes : application === "card_access" ? cardAccessProbes : []).filter((p) => p.entity === entity);
  return known.flatMap((probe) =>
    gone
      .filter((location) => probes[probe.name] === undefined || probes[probe.name]?.includes(`count(${location})`))
      .map((location): SaveCheck => ({ check: "Expectations", status: "fail", message: `probe ${probe.name}: an expectation reads location ${location}, which ${entity} no longer has`, plan_not_run: false })),
  );
}

function refused(instance: string, failed: SaveCheck[]) {
  const errors = failed.map((c) => ({ field: c.location ? `${c.check}: ${c.location}` : c.check, message: c.message, check: c.check, ...(c.location ? { location: c.location } : {}) }));
  return answer({ type: "about:blank", title: "Unprocessable Content", status: 422, detail: `the draft does not pass its save checks: ${failed[0]?.message ?? ""}`, instance, errors });
}

/** A draft test run is polled under this probe name. */
const DRAFT_PREFIX = "draft:";

interface DraftBody {
  probe: string;
  entity?: string | null;
  environment?: string | null;
}

// mock-prod-unbound: Card access's access_db has no Production binding, so a probe enabled there fails (#95).
const prodUnbound = (application: string) => application === "card_access" && localStorage.getItem("mock-prod-unbound") !== null;
const uatUnbound = (application: string) => application === "card_access" && localStorage.getItem("mock-uat-unbound") !== null;

/** The probe editor's draft entity that reads topups, a Transaction table, by status (backend case draft-run-time-filter). */
const TIME_FILTER_DRAFT = /FROM topups WHERE status = :status/;

/** The save checks the mocks report for a draft: unreadable YAML, a time filter missing on topups, or an unmasked email. */
function checksOf(body: DraftBody, application = "") {
  let name: string | null;
  let environments: string[] | undefined;
  try {
    const parsed: unknown = parse(body.probe);
    if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("it is not a mapping");
    const probe = (parsed as { probe?: unknown }).probe;
    name = typeof probe === "string" ? probe : null;
    const listed = (parsed as { environments?: unknown }).environments;
    environments = Array.isArray(listed) ? listed.map(String) : undefined;
  } catch (e) {
    return unreadableReport(e instanceof Error ? e.message.split("\n")[0] ?? "" : "");
  }
  // Enabled in Production (named, or by having no list): the backend's answer; otherwise it passes.
  if (prodUnbound(application) && (environments ?? ["prod"]).includes("prod")) return unboundReport(name);
  // Enabled in UAT (named, or by having no list): the backend's warning (#25).
  if (uatUnbound(application) && (environments ?? ["uat"]).includes("uat")) return unboundUatReport(name);
  const entity = body.entity ?? "";
  if (TIME_FILTER_DRAFT.test(entity)) return timeFilterReport(name);
  if (/SELECT customer_email/.test(entity)) return piiReport(name);
  return passingReport(name);
}

const knownEnvironment = (application: string, environment: string | null | undefined) =>
  environment === undefined || environment === null || applications.find((a) => a.name === application)?.environments.some((e) => e.name === environment) === true;

const EXAMPLE_PROBES: Record<string, string | undefined> = { topup_completed: topupCompletedYaml, visitor_cards: visitorCardsYaml };

type KnownRule = ParsedRule & { condition: boolean; written: string };

/** The example rules of an application's entity as the backend answers them; undefined for an entity the mocks don't have. */
function knownRules(application: string, entity: string): KnownRule[] | undefined {
  const answers: Record<string, Record<string, unknown[]> | undefined> = ruleAnswers;
  // JSON gives "node" as a string, not as the tree's own union: the file is the backend's output.
  return answers[application]?.[entity] as KnownRule[] | undefined;
}

function entitiesOf(application: string) {
  if (application === "wallet") return [topUpEntity];
  return application === "card_access" ? [visitorEntity] : [];
}

/** The planted card-access cases, by what was searched; anything else is an unknown visitor. */
function cardRun(id: string, request: StartRun, running: boolean): Run {
  const identifier = request.identifier ?? detectIdentifier(visitorEntity, request.value) ?? "visitor_profile_id";
  const value = request.value;
  if (identifier === "email") return ambiguousEmailRun(id, identifier);
  if (value === "VP00008807") return inactiveVisitorRun(id, identifier, value);
  if (value === "VP00031207") return notConfiguredCardRun(id, identifier, value);
  if (value === "VP00000042") return skippedCardRun(id, identifier, value);
  if (value === "VP00000043") return stoppedCardRun(id, identifier, value);
  if (["VP00012931", "C204518", "C198220", "C177031"].includes(value)) {
    if (running) return runningCardRun(id, identifier, value);
    return request.environment === "prod" ? inProduction(plantedCardRun(id, identifier, value)) : plantedCardRun(id, identifier, value);
  }
  return unknownVisitorRun(id, identifier, value);
}

function runFor(id: string, request: StartRun, running: boolean): Run {
  // A draft of Card access's probe on a planted visitor answers with that visitor's rows, so a
  // block's value field has values to offer (#301). Any other draft run is the wallet's.
  if (request.probe.startsWith(DRAFT_PREFIX) && request.application === "card_access" && request.value === "VP00090000" && !running) return manyStatusesRun(id, "visitor_profile_id", request.value);
  const cards = request.application === "card_access" && ["VP00012931", "C204518"].includes(request.value);
  if (request.probe.startsWith(DRAFT_PREFIX) && cards && !running) return cardRun(id, request, false);
  if (request.probe.startsWith(DRAFT_PREFIX) && request.value === "tp_busy" && !running) return lockedDraftRun(id);
  if (request.probe.startsWith(DRAFT_PREFIX)) return running ? runningValidateRun(id) : draftRun(id);
  if (request.probe === "visitor_cards") return cardRun(id, request, running);
  if (request.value === "tp_paused") return skippedValidateRun(id);
  if (request.value === "tp_halted") return stoppedValidateRun(id);
  if (request.value === "tp_nohook") return partialValidateRun(id);
  if (request.value === "tp_noread") return unreadableValidateRun(id);
  if (request.value === "tp_lagunk" && !running) return lateValidateRun(id);
  return running ? runningValidateRun(id) : failedValidateRun(id);
}

/** How a comparison ends: tp_93b001 has no candidates, the closer match finds none that pass, and a pasted tp_93b001 does not pass. */
function outcomeOf(value: string, body: { narrow?: string | null; subject?: string | null }): { status: HealthyAttempt["status"]; healthy?: string; message?: string } {
  if (body.subject === "tp_999999") return { status: "could_not_run", message: "stopped by the kill switch on connector ledger_db: on fire" };
  if (body.subject) return { status: "compared", healthy: body.subject };
  if (value === "tp_93b001") return { status: "no_candidates", message: "the sample found no candidates; paste a known-good ID" };
  if (body.narrow) return { status: "none_passed", message: "none of the 3 candidates passed; paste a known-good ID" };
  return { status: "compared", healthy: "tp_91f2b9" };
}

function differencesOf(value: string, healthy: string | undefined) {
  if (healthy === "tp_allsam") return allSame;
  if (healthy === "tp_allnot") return allNotCompared;
  if (healthy === "tp_mixedd") return someNotCompared;
  if (value === "tp_restrt") return [...topUpDifferences.filter((d) => d.field !== "customer_email"), ...afterARestart];
  return topUpDifferences;
}

/** The knowledge base opens these by URL, so they must be there after a reload. */
const SEEDED_RUNS = ["run_demo", "run_scan", "run_noplan", "run_masked", "run_badsteps"];
function seedRuns() {
  for (const id of SEEDED_RUNS) {
    polls.set(id, {
      seen: POLLS_BEFORE_FINISHED,
      request: { application: "wallet", environment: "uat", probe: "topup_completed", value: "tp_91f2c7", investigation: { reason: "incident", reference: "WALLET-482" } },
    });
  }
}
/**
 * tp_91f2c7 as a probe that also expects exactly one webhook delivery returns it: a failed count
 * that names the two rows it counted. No example has that rule: a mock only (#211).
 */
function webhookTwice(run: Run): Run {
  const counted = {
    step: 2, expectation: "count(webhook) == 1", title: "Exactly one webhook delivery", result: "fail" as const, detail: "2 == 1", not_applicable: false,
    rows: [{ location: "webhook", row: 0, label: "8801" }, { location: "webhook", row: 1, label: "8802" }], rows_total: 2,
  };
  return { ...run, expectations: [counted, ...(run.expectations ?? [])] };
}

function seedCardRun(id = "run_card") {
  if (polls.has(id)) return;
  polls.set(id, {
    seen: POLLS_BEFORE_FINISHED,
    request: { application: "card_access", environment: "uat", probe: "visitor_cards", value: "VP00012931", identifier: "visitor_profile_id", investigation: { reason: "incident", reference: "SUP-1" } },
  });
}
const ticks = new Map<string, Set<string>>();
const stepResults = new Map<string, Map<string, StepInRun["result"]>>();
const failedStepsOnce = new Set<string>();
let runbooksFailedOnce = false;

function matchingRunbooks(url: URL): RunbookView[] {
  const q = url.searchParams.get("q")?.toLowerCase();
  const entity = url.searchParams.get("entity");
  const table = url.searchParams.get("table");
  const identifier = url.searchParams.get("identifier");
  return [topUpNotCredited, flaggedRunbook].filter((runbook) => {
    if (q && !runbook.title.toLowerCase().includes(q)) return false;
    if (entity && runbook.applies_to.entity !== entity) return false;
    if (table && !(runbook.tables ?? []).some((t) => t.endsWith(`.${table}`))) return false;
    if (identifier && !JSON.stringify(runbook.steps).includes(`:${identifier}`)) return false;
    return true;
  });
}

/** Typed-password connection tests per binding, for the 5-a-minute limit. */
const draftAttempts = new Map<string, number[]>();

// "mock-prod-only-app": an application whose only environment is Production, for search's notice.
function prodOnly(): ApplicationSummary[] {
  if (localStorage.getItem("mock-prod-only-app") !== "1") return [];
  return [{ name: "settlements", title: "Settlements", owner: "payments-team", environments: [{ name: "prod", title: "Production", production: true }] }];
}

// "mock-recent": what the sample picker meets (#221). "pii": every entity's root key is PII, so it
// is not offered and the listing is refused. "refused": the plan shows no index. "empty": nothing
// in the window.
const pickerCase = () => localStorage.getItem("mock-recent");
function withPickerCase<T extends { root_key: string; identifiers?: Record<string, { pii?: boolean; unique: boolean }> }>(entity: T): T {
  if (pickerCase() !== "pii") return entity;
  const root = entity.identifiers?.[entity.root_key] ?? { unique: true };
  return { ...entity, identifiers: { ...entity.identifiers, [entity.root_key]: { ...root, pii: true } } };
}

// "mock-pii-key": the entity's key is PII (#66): subjects and matches show [masked], and what needs
// the real value later asks for it to be pasted.
const PII_KEY_REASON = "topup's key is PII and stored masked: paste its topup_id";
function piiKey(): boolean {
  return localStorage.getItem("mock-pii-key") === "1";
}
function masked<T extends { subject?: string | null }>(item: T): T {
  return piiKey() && item.subject ? { ...item, subject: "[masked]" } : item;
}

function comparisonOf(id: string, value: string): HealthyComparison {
  const choices = [{ name: "same_payment_method", title: "Same payment method" }];
  const base = { run: id, has_sample: value !== "tp_nosamp", choices: value === "tp_nosamp" ? [] : choices, failing_subject: piiKey() ? "[masked]" : value };
  const entry = comparisons.get(id);
  if (entry === undefined) return { ...base, attempt: null, differences: [] };
  if (entry.seen < 1) return { ...base, attempt: entry.attempt, differences: [] };
  const { attempt } = entry;
  const ended = outcomeOf(value, { narrow: attempt.narrow ?? null, subject: attempt.pasted ? (entry.healthy ?? "tp_999999") : null });
  if (ended.status !== "compared") return { ...base, attempt: { ...attempt, status: ended.status, message: ended.message ?? null }, differences: [] };
  return {
    ...base,
    attempt: { ...attempt, status: "compared", healthy_run: "run_healthy", runs: ["run_healthy"] },
    healthy_subject: entry.healthy ?? null,
    warning: entry.healthy === "tp_93b001" ? "tp_93b001 did not pass (failed), so its differences may not point at the cause" : null,
    differences: differencesOf(value, entry.healthy),
  };
}

/** A file's change as a save previews or writes it: written only when the preview's base is sent. */
function fileChange(path: string, text: string, base: string | null | undefined): CatalogChange {
  return {
    path,
    diff: `--- /dev/null\n+++ b/${path}\n@@ -0,0 +1 @@\n${text.split("\n").map((l) => `+${l}`).join("\n")}`,
    base: "absent",
    after: "sha256:mock-after",
    written: base !== undefined && base !== null,
  };
}

// A binding whose password this machine lacks, as a teammate's would: opt in with localStorage
// "mock-password-missing" = "<application>/<connector>/<environment>"; saving it fills it.
const savedPasswords = new Set<string>();
function passwordMissing(application: string, connector: string, environment: string): boolean {
  const key = `${application}/${connector}/${environment}`;
  return localStorage.getItem("mock-password-missing") === key && !savedPasswords.has(key);
}
function missingFor(application: string, environment: string): { connector: string; environment: string } | undefined {
  const [app, connector, env] = (localStorage.getItem("mock-password-missing") ?? "").split("/");
  if (app !== application || env !== environment || !connector) return undefined;
  return passwordMissing(application, connector, environment) ? { connector, environment } : undefined;
}
function passwordMissingProblem(connector: string, environment: string) {
  return HttpResponse.json(
    {
      type: "urn:probeowl:problem:password-missing",
      title: "Unprocessable Content",
      status: 422,
      detail: `${connector} needs your password for ${environment === "prod" ? "Production" : environment.toUpperCase()}: save it on this machine first`,
      connector,
      environment,
    },
    { status: 422, headers: { "Content-Type": "application/problem+json" } },
  );
}

// Connectors written through Add connection, and their imports, in this page's life.
const addedConnectors = new Set<string>();
const addedImports = new Map<string, { connector: string; environment: string }[]>();

// Applications created through first run in this page's life, listed after the examples.
const createdApplications: ApplicationSummary[] = [];

export const handlers = [
  // A config folder with no applications, as owl init has not been run yet.
  // "mock-slow-applications": the list is slow to come back once one is created, as on a busy machine.
  http.get("/api/applications", async () => {
    if (createdApplications.length > 0 && localStorage.getItem("mock-slow-applications")) await delay(1500);
    return json([...(localStorage.getItem("mock-no-applications") ? [] : applications), ...createdApplications, ...prodOnly()]);
  }),

  http.get("/api/applications/:application", ({ params }) => {
    const found = applications.find((a) => a.name === params["application"]);
    return found ? json(found) : problem(404, "Not Found", "No such application.");
  }),

  http.get("/api/applications/:application/environments", ({ params }) => {
    const found = applications.find((a) => a.name === params["application"]);
    return found ? json(found.environments) : problem(404, "Not Found", "No such application.");
  }),

  http.get("/api/applications/:application/entities", ({ params }) =>
    json(entitiesOf(String(params["application"])).map(withPickerCase)),
  ),

  http.get("/api/applications/:application/entities/:entity", ({ params }) => {
    const found = entitiesOf(String(params["application"])).find((e) => e.entity === params["entity"]);
    return found ? json(withPickerCase(found)) : problem(404, "Not Found", "No such entity.");
  }),

  http.get("/api/applications/:application/entities/:entity/yaml", ({ params }) => {
    const application = String(params["application"]);
    const stored = entitiesOf(application).find((e) => e.entity === params["entity"]);
    if (!stored) return problem(404, "Not Found", "No such entity.");
    // mock-entity-joined-ledger: a lookup the entity graph can't edit, which it keeps as written (#167).
    const ledger = stored.locations["ledger"];
    const found =
      localStorage.getItem("mock-entity-joined-ledger") !== null && ledger
        ? { ...stored, locations: { ...stored.locations, ledger: { ...ledger, lookup: "SELECT e.account, e.amount FROM ledger_entries e JOIN accounts a ON a.id = e.account WHERE e.txn_id = :ledger_txn_id" } } }
        : stored;
    const text = `${KEPT_COMMENT}\n${stringify(found, { lineWidth: 0 })}`;
    return json({ path: `${application}/entities/${found.entity}.yaml`, text });
  }),

  http.get("/api/applications/:application/probes/:probe/yaml", ({ params }) => {
    const application = String(params["application"]);
    const probes = application === "wallet" ? walletProbes : application === "card_access" ? cardAccessProbes : [];
    const found = probes.find((p) => p.name === params["probe"]);
    if (!found) return problem(404, "Not Found", "No such probe.");
    // "mock-broken-probe": a file a person left unreadable, which the editor opens on its YAML (#316).
    if (localStorage.getItem("mock-broken-probe")) return json({ path: `${application.replace(/_/g, "-")}/probes/${found.name}.yaml`, text: `probe: ${found.name}\nkind: [\n` });
    // The example probes' own files, for blocks (#300): their rules are the ones rules.json answers.
    const example = localStorage.getItem("mock-example-probes") ? EXAMPLE_PROBES[found.name] : undefined;
    if (example !== undefined) return json({ path: `${application.replace(/_/g, "-")}/probes/${found.name}.yaml`, text: example });
    if (found.name === "visitor_cards" && FAILS_ONCE.delete(found.name)) return problem(500, "Internal Server Error", "The file could not be read.");
    const location = Object.keys(entitiesOf(application).find((e) => e.entity === found.entity)?.locations ?? {})[0] ?? "record";
    const body = found.kind === "validate" ? `steps:\n  - expect: count(${location}) >= 1\n` : `expect:\n  - count(${location}) >= 1\n`;
    const text = `${KEPT_COMMENT}\nprobe: ${found.name}\nkind: ${found.kind}\nentity: ${found.entity}\nowner: ${found.owner}\n${body}`;
    return json({ path: `${application.replace(/_/g, "-")}/probes/${found.name}.yaml`, text });
  }),

  http.post("/api/applications/:application/probes/checks", async ({ params, request }) => {
    const application = String(params["application"]);
    const body = (await request.json()) as DraftBody;
    if (!applications.some((a) => a.name === application)) return problem(404, "Not Found", "No such application.");
    if (!knownEnvironment(application, body.environment)) return problem(404, "Not Found", "No such environment.");
    const missing = missingFor(application, body.environment ?? "");
    if (missing) return passwordMissingProblem(missing.connector, missing.environment);
    return json(checksOf(body, application));
  }),

  // A rule's tree and its sentence, for blocks. The mocks have no parser, as the web app has
  // none: they answer what the backend answers for the example probes' rules (rules.json, which
  // backend/tests/test_rules.py keeps in step), and say so for any other rule.
  http.post("/api/applications/:application/rules/parse", async ({ params, request }) => {
    const body = (await request.json()) as ParseRules;
    const known = knownRules(String(params["application"]), body.entity);
    if (known === undefined) return problem(404, "Not Found", `${String(params["application"])} has no entity named ${body.entity}`);
    const wanted = body.condition === true;
    return json(
      body.rules.map((rule): ParsedRule => {
        // By the text as it was sent: a rule written another way than format writes it is still read.
        const found = known.find((k) => k.written === rule && k.condition === wanted) ?? known.find((k) => k.written === rule) ?? known.find((k) => k.rule === rule);
        if (found === undefined) return { rule, tree: null, sentence: null, error: `the mocks read only the example probes' rules, not ${rule}` };
        // Worded as a condition only where the backend worded it so.
        return { rule: found.rule, tree: found.tree, sentence: found.condition === wanted ? found.sentence : null, error: null };
      }),
    );
  }),

  http.post("/api/applications/:application/rules/format", async ({ params, request }) => {
    const body = (await request.json()) as FormatRule;
    const known = knownRules(String(params["application"]), body.entity);
    if (known === undefined) return problem(404, "Not Found", `${String(params["application"])} has no entity named ${body.entity}`);
    const tree = JSON.stringify(body.tree);
    const wanted = body.condition === true;
    const found = known.find((k) => JSON.stringify(k.tree) === tree && k.condition === wanted) ?? known.find((k) => JSON.stringify(k.tree) === tree);
    if (found === undefined) return problem(422, "Unprocessable Content", "the mocks write only the example probes' rules");
    return json({ rule: found.rule, tree: found.tree, sentence: found.condition === wanted ? found.sentence : null, error: null } satisfies ParsedRule);
  }),

  // Probe by example (#307). The mocks propose nothing themselves: they answer what the backend
  // proposes for three healthy top-ups (proposals.json, which backend/tests/test_proposals.py keeps
  // in step), under the run ids and the IDs they were asked about. tp_notdone stands for a run
  // that cannot be an example.
  http.post("/api/applications/:application/proposals", async ({ params, request }) => {
    const application = String(params["application"]);
    const body = (await request.json()) as ProposeChecks;
    if (!applications.some((a) => a.name === application)) return problem(404, "Not Found", "No such application.");
    const asked = body.runs.map((id) => ({ id, poll: polls.get(id) }));
    const unknown = asked.find((run) => run.poll === undefined);
    if (unknown) return problem(404, "Not Found", `No run ${unknown.id}`);
    const unusable = asked.find((run) => run.poll?.request.value === "tp_notdone");
    if (unusable) return problem(422, "Unprocessable Content", `run ${unusable.id} is skipped: an example is a run that finished`);
    // As the backend (#323): an example whose lookup failed is named and never proposed from, and
    // fewer than two read is refused. tp_busy's root lookup meets a lock.
    const notRead = { location: "record", title: "Top-up record", reason: "a lock was not granted in time: another session holds it" };
    const unreadRun = (run: (typeof asked)[number]) => run.poll?.request.value === "tp_busy";
    const all = asked;
    const read = all.filter((run) => !unreadRun(run));
    if (read.length < 2) {
      const message = `2 examples must be read, and ${read.length === 0 ? "none was" : "only 1 was"}: ${all.filter(unreadRun).map((run) => `${run.poll?.request.value ?? run.id} couldn't be read (${notRead.title}: ${notRead.reason})`).join("; ")}`;
      return problem(422, "Unprocessable Content", message, [{ field: "examples", message }]);
    }
    const answer = proposalAnswers as Proposals;
    const ids = new Map(answer.examples.map((example, index) => [example.run, read[index]?.id]));
    const kept = <T extends { run: string }>(items: T[]) => items.flatMap((item) => (ids.get(item.run) ? [{ ...item, run: ids.get(item.run) ?? item.run }] : []));
    const readExamples = kept(answer.examples).map((example, index) => ({ ...example, subject: read[index]?.poll?.request.value ?? example.subject }));
    return json({
      examples: all.flatMap((run) => (unreadRun(run) ? [{ run: run.id, subject: "tp_busy", found: 0, locations: 4, not_read: notRead }] : readExamples.filter((example) => example.run === run.id))),
      proposals: answer.proposals.map((proposal) => {
        const held = proposal.held_for.flatMap((run) => ids.get(run) ?? []);
        return { ...proposal, held_for: held, holds_for_all: held.length === read.length, values: kept(proposal.values) };
      }),
      not_proposed: answer.not_proposed,
    } satisfies Proposals);
  }),

  // The sample picker (#221). The mocks send no query: they answer as owl serve does for the two
  // example entities and for a draft in the entity graph, with the statement it would have sent.
  // A root key marked PII is refused, as is a listing in Production with no reference.
  http.post("/api/applications/:application/entities/:entity/recent-subjects", async ({ params, request }) => {
    const application = String(params["application"]);
    const entity = String(params["entity"]);
    const body = (await request.json()) as ListRecentSubjects;
    if (!applications.some((a) => a.name === application)) return problem(404, "Not Found", "No such application.");
    if (!knownEnvironment(application, body.environment)) return problem(404, "Not Found", "No such environment.");
    const production = applications.find((a) => a.name === application)?.environments.find((e) => e.name === body.environment)?.production;
    if (production && !body.investigation.reference) return problem(422, "Unprocessable Content", "a Production investigation needs a reason and a reference");
    const drafted = body.draft ? (parse(body.draft) as { root_key?: string; identifiers?: Record<string, { pii?: boolean }>; locations?: Record<string, { using?: string; lookup?: string }> }) : undefined;
    const rootKey = drafted?.root_key ?? (application === "wallet" ? "topup_id" : "visitor_profile_id");
    if (drafted?.identifiers?.[rootKey]?.pii || pickerCase() === "pii") {
      return problem(422, "Unprocessable Content", `recent ones cannot be listed: ${rootKey} is PII, and a listing would show it; type or paste an ID instead`);
    }
    const root = Object.values(drafted?.locations ?? {})[0];
    const connector = root?.using ?? (application === "wallet" ? "wallet_db" : "access_db");
    const stopped = stoppedBy(application, connector);
    if (stopped) return problem(403, "Forbidden", stopped);
    const missing = missingFor(application, body.environment);
    if (missing) return passwordMissingProblem(missing.connector, missing.environment);
    if (pickerCase() === "refused") {
      const why = "recent ones cannot be listed: Table Scan of topups: the lookup would read all of topups. Index the column it filters on, or look rows up by a key; type or paste an ID instead";
      return problem(422, "Unprocessable Content", why);
    }
    const from = / FROM\s+(\S+)/i.exec(root?.lookup ?? "")?.[1];
    const growing = (from ?? (application === "wallet" ? "topups" : "visitor_profile")) === "topups";
    const table = from ?? (growing ? "topups" : "visitor_profile");
    // Newest first. The first three top-ups are the healthy ones probe by example is answered for.
    const subjects = pickerCase() === "empty"
      ? []
      : growing
      ? ["tp_91f2b9", "tp_aa0001", "tp_aa0002", "tp_91f2c7", "tp_91f2d1", "tp_91f2a4", "tp_91f29e", "tp_91f28b", "tp_91f277", "tp_91f260"]
      : entity === "nobody"
        ? []
        : ["VP00012931", "VP00012904", "VP00012877", "VP00012850", "VP00012811", "VP00012790", "VP00012764", "VP00012733"];
    const order = growing ? "created_at" : "id";
    const cap = connector === "wallet_db" ? { top: " TOP (11)", end: " OPTION (MAXDOP 1)" } : { top: "", end: " LIMIT 11" };
    return json({
      subjects,
      ordered_by: order,
      window: growing ? "7d" : null,
      evidence: {
        connector,
        query: `SELECT${cap.top} id AS ${rootKey} FROM ${table}${growing ? " WHERE created_at >= ?" : ""} ORDER BY ${order} DESC${cap.end}`,
        parameters: growing ? { since: "2026-12-22T09:00:00" } : {},
        guards: ["single SELECT", "row cap 10 (one extra row is read to tell if there are more)", `${growing ? 1 : 0} parameters bound, none interpolated`, `index use: Index Seek on ${growing ? "ix_topups_created_at" : "PRIMARY"}`],
        rows: subjects.map((subject) => ({ [rootKey]: subject })),
        started_at: "2026-12-29T09:00:00Z",
        duration_ms: 12,
      },
    } satisfies RecentSubjects);
  }),

  http.post("/api/applications/:application/probes/test-runs", async ({ params, request }) => {
    const application = String(params["application"]);
    const body = (await request.json()) as DraftBody & Pick<StartRun, "value" | "identifier" | "investigation"> & { environment: string };
    if (!applications.some((a) => a.name === application)) return problem(404, "Not Found", "No such application.");
    if (!knownEnvironment(application, body.environment)) return problem(404, "Not Found", "No such environment.");
    const missing = missingFor(application, body.environment);
    if (missing) return passwordMissingProblem(missing.connector, missing.environment);
    const failed = checksOf(body, application).checks.filter((c) => c.status === "fail");
    if (failed.length > 0) {
      if (application === "wallet" && TIME_FILTER_DRAFT.test(body.entity ?? "")) return answer(draftRunTimeFilter as Problem);
      return refused(`/api/applications/${application}/probes/test-runs`, failed);
    }
    const production = applications.find((a) => a.name === application)?.environments.find((e) => e.name === body.environment)?.production;
    if (production && !body.investigation.reference) return problem(422, "Unprocessable Content", "A reference is required in Production.");
    const id = `run_${nextRun++}`;
    // The entity graph's lookup: its generated Inspect probe, answered from the draft entity sent.
    const sample = /^kind: inspect$/m.test(body.probe) && /^probe: \S+_sample$/m.test(body.probe) && body.entity ? body.entity : undefined;
    if (sample && RUN_LIMIT_ONCE.delete(body.value)) return problem(429, "Too Many Requests", "Too many runs at once: at most 4 in flight. Try again when one finishes.");
    polls.set(id, { seen: 0, request: { application, environment: body.environment, probe: `${DRAFT_PREFIX}draft`, value: body.value, investigation: body.investigation }, ...(sample ? { sample } : {}) });
    return json({ id, status: "running" }, { status: 202, headers: { Location: `/api/runs/${id}` } });
  }),

  // A new entity from the wizard. A lookup by a column with no index (here: status) fails the index
  // check, as the backend's plan check would; an entity that exists is refused.
  http.put("/api/applications/:application/entities/:entity", async ({ params, request }) => {
    const application = String(params["application"]);
    const entity = String(params["entity"]);
    const body = (await request.json()) as SaveEntity;
    if (!applications.some((a) => a.name === application)) return problem(404, "Not Found", "No such application.");
    const refusal = entityRefusal(application, body.entity);
    if (refusal) return answer(refusal);
    const broken = brokenBy(application, entity, body.entity, body.probes ?? {});
    if (broken.length > 0) return refused(`/api/applications/${application}/entities/${entity}`, broken);
    const path = `${application.replace(/_/g, "-")}/entities/${entity}.yaml`;
    const report = { ...passingReport(null), entity };
    // As the backend: an entity that exists is previewed against its file's hash (#161).
    const exists = entitiesOf(application).some((e) => e.entity === entity);
    const written = body.base !== undefined && body.base !== null;
    // Probes fixed in the same change (#174): each must exist and be this entity's.
    const sent = Object.entries(body.probes ?? {}).sort(([a], [b]) => a.localeCompare(b));
    const known = application === "wallet" ? walletProbes : application === "card_access" ? cardAccessProbes : [];
    const unknown = sent.find(([name]) => !known.some((p) => p.name === name && p.entity === entity));
    if (unknown) return problem(422, "Unprocessable Content", `${application} has no probe ${unknown[0]} to save with entity ${entity}`);
    const diffOf = (file: string, text: string) => `--- a/${file}\n+++ b/${file}\n@@ -0,0 +1 @@\n${text.split("\n").map((l) => `+${l}`).join("\n")}`;
    const probeChanges = sent.map(([name, text]) => {
      const file = `${application.replace(/_/g, "-")}/probes/${name}.yaml`;
      return { path: file, diff: diffOf(file, text), base: `sha256:mock-probe-${name}`, after: `sha256:mock-probe-${name}-after`, written };
    });
    return json({
      path,
      diff: diffOf(path, body.entity),
      // With probes, one base covers every file, as the backend's does.
      base: sent.length > 0 ? `sha256:mock-change-${entity}` : exists ? `sha256:mock-entity-${entity}` : "absent",
      after: "sha256:mock-entity-after",
      written,
      report,
      probe_changes: probeChanges,
    });
  }),

  http.put("/api/applications/:application/probes/:probe", async ({ params, request }) => {
    const application = String(params["application"]);
    const probe = String(params["probe"]);
    const body = (await request.json()) as SaveProbe;
    if (!applications.some((a) => a.name === application)) return problem(404, "Not Found", "No such application.");
    if (!knownEnvironment(application, body.environment)) return problem(404, "Not Found", "No such environment.");
    const report = checksOf(body, application);
    const failed = report.checks.filter((c) => c.status === "fail");
    if (failed.length > 0) return refused(`/api/applications/${application}/probes/${probe}`, failed);
    const production = applications.find((a) => a.name === application)?.environments.find((e) => e.name === body.environment)?.production === true;
    // As the backend does: a plan that cannot be read only warns in the preview.
    const planNotRun = {
      check: "ledger_db plan · Oracle",
      status: "warn" as const,
      message: "index use not checked: ledger_db has no binding in prod",
      location: "ledger",
      environment: body.environment,
      plan_not_run: true,
    };
    const shown = production ? { ...report, checks: [...report.checks, planNotRun], warnings: report.warnings + 1, plans_not_run: 1 } : report;
    const dir = application.replace(/_/g, "-");
    const diffOf = (path: string, text: string) => `--- a/${path}\n+++ b/${path}\n@@ -0,0 +1 @@\n${text.split("\n").map((l) => `+${l}`).join("\n")}`;
    const base = `sha256:mock-probe-${probe}`;
    const change = (isWritten: boolean): ProbeChange => {
      const entityChange =
        body.entity === undefined || body.entity === null
          ? null
          : { path: `${dir}/entities/${probe}.yaml`, diff: diffOf(`${dir}/entities/${probe}.yaml`, body.entity), base, after: "sha256:mock-entity-after", written: isWritten };
      return {
        path: `${dir}/probes/${probe}.yaml`,
        diff: diffOf(`${dir}/probes/${probe}.yaml`, body.probe),
        base,
        after: "sha256:mock-probe-after",
        written: isWritten,
        entity_change: entityChange,
        report: shown,
      };
    };
    if (body.base === undefined || body.base === null) return json(change(false));
    if (probe === "topup_conflict" && CONFLICTS_ONCE.delete(probe)) {
      return problem(409, "Conflict", `${dir}/probes/${probe}.yaml changed since its preview; preview the change again.`);
    }
    if (body.base !== base) return problem(409, "Conflict", "A file changed since its preview; preview the change again.");
    if (production && body.save_without_plan_check !== true) {
      return problem(422, "Unprocessable Content", "plan checks could not run in prod; to save without plan check, confirm it: that is recorded in the audit", [
        { field: "save_without_plan_check", message: "plan checks could not run in prod" },
      ]);
    }
    if (probe === "topup_broken") {
      const broken = `saving would break the folder: ${dir}/connectors/broken.yaml: not valid YAML`;
      return problem(422, "Unprocessable Content", broken, [{ field: `${dir}/connectors/broken.yaml`, message: "not valid YAML" }]);
    }
    if (probe === "topup_unchanged") return json(change(false));
    return json(change(true));
  }),

  http.get("/api/applications/:application/probes", ({ params, request }) => {
    const entity = new URL(request.url).searchParams.get("entity");
    const known = params["application"] === "wallet" ? walletProbes : params["application"] === "card_access" ? cardAccessProbes : [];
    // Wallet with a probe of each kind, for where an application opens (#219).
    const also: ProbeSummary[] = params["application"] === "wallet" && localStorage.getItem("mock-wallet-inspect-probe")
      ? [{ name: "topup_state", title: "Top-up state", kind: "inspect", entity: "topup", owner: "payments-team", description: null }]
      : [];
    const probes = [...known, ...also];
    return json(probes.filter((p) => entity === null || p.entity === entity));
  }),

  // The person running owl serve: s.khan in the designs.
  http.get("/api/me", () => json({ kind: "person", name: currentUser.name, on_behalf_of: null })),

  http.get("/api/plugins", () => json(localStorage.getItem("mock-plugins-off") ? [] : [compareFilesManifest])),

  http.post("/api/plugins/compare_files/compare", async ({ request }) => {
    const body = (await request.json()) as CompareRequest;
    if (body.left.text.startsWith("invalid")) return problem(422, "Unprocessable Content", "a is not valid YAML (line 2)");
    return json(compareFilesResult(body));
  }),

  // mock-reload: "running" stands for a run in progress, "broken" for a folder owl serve would refuse,
  // "changed" for a connector edited since owl serve loaded the folder.
  http.post("/api/config/reload", () => {
    const state = localStorage.getItem("mock-reload");
    if (state === "running") return problem(409, "Conflict", "1 run is running; reload when they have finished");
    if (state === "broken") {
      return problem(422, "Unprocessable Content", "config has 1 errors, the first: wallet/connectors/ledger_db.yaml: environments.uat.host: Field required; run: owl check config");
    }
    return json({
      applications: 2,
      connectors: 5,
      probes: 2,
      applications_added: [],
      applications_removed: [],
      connectors_added: [],
      connectors_removed: [],
      connectors_changed: state === "changed" ? ["wallet/ledger_db"] : [],
      note: "Plugins, the port, the store and the log file change only when owl serve is restarted.",
    });
  }),

  http.get("/api/kill-switches", () => {
    if (killSwitchUnknown) return problem(503, "Service Unavailable", "the store cannot be read, so the kill switch cannot be checked");
    return json(killSwitches);
  }),

  http.post("/api/kill-switches", async ({ request }) => {
    const body = (await request.json()) as SetKillSwitch;
    const existing = killSwitches.find((s) => sameKillTarget(s, body));
    if (existing) return json(existing);
    const engaged: KillSwitch = { ...body, actor: { kind: "person", name: "s.khan" }, engaged_at: "2026-01-01T10:00:00Z" };
    killSwitches.push(engaged);
    return json(engaged);
  }),

  http.post("/api/kill-switches/release", async ({ request }) => {
    const body = (await request.json()) as SetKillSwitch;
    const index = killSwitches.findIndex((s) => sameKillTarget(s, body));
    if (index < 0) return problem(404, "Not Found", "No kill switch is on for that.");
    const [released] = killSwitches.splice(index, 1);
    return json(released);
  }),

  http.get("/api/applications/:application/connectors", ({ params, request }) => {
    // Orders stands for a store that cannot be read, so that state can be seen.
    killSwitchUnknown = params["application"] === "orders";
    const application = applications.find((a) => a.name === params["application"]);
    const name = new URL(request.url).searchParams.get("environment") ?? "";
    const environment = application?.environments.find((e) => e.name === name);
    // Onboarding's Dev environment stands for one the backend does not know, so the 404 can be seen.
    if (application === undefined || environment === undefined || (application.name === "onboarding" && environment.name === "dev")) {
      return problem(404, "Not Found", `There is no application and environment "${String(params["application"])}" / "${name}".`);
    }
    const list = { wallet: walletConnectors, card_access: cardAccessConnectors, payouts: payoutsConnectors }[application.name];
    const statuses = list?.(environment.name, environment.production) ?? [];
    return json(
      statuses.map((status) => {
        const reason = stoppedBy(application.name, status.connector);
        if (reason) return { ...status, health: "stopped" as const, reason };
        if (passwordMissing(application.name, status.connector, environment.name)) {
          return { ...status, secret: "missing" as const, health: "not_configured" as const, reason: `no password saved on this machine for ${environment.name}` };
        }
        return { ...status, secret: status.type === "rest" ? ("not_needed" as const) : ("saved" as const) };
      }),
    );
  }),

  http.post("/api/applications/:application/connectors/:connector/test", ({ params, request }) => {
    const application = String(params["application"]);
    const connector = String(params["connector"]);
    const environment = new URL(request.url).searchParams.get("environment") ?? "";
    const stopped = stoppedBy(application, connector);
    if (stopped) return problem(403, "Forbidden", stopped);
    // ledger_replica stands for a switch turned on elsewhere since the screen loaded, so the refusal can be seen.
    if (connector === "ledger_replica") return problem(403, "Forbidden", "stopped by the global kill switch: on fire");
    // payout_db stands for a database that cannot be reached, so that answer can be seen.
    const reason = connector === "payout_db" ? "the connection was refused or could not be made; check the database is up and the binding is right" : null;
    return json({ connector, environment, reachable: reason === null, reason, duration_ms: 42 });
  }),

  // First run: no applications until one is created; the store is new; the keychain works.
  http.get("/api/setup", () => {
    const none = localStorage.getItem("mock-no-applications") !== null;
    return json({
      applications: (none ? 0 : applications.length) + createdApplications.length,
      config_folder: "C:/Users/you/probeowl",
      store: { dialect: "sqlite", created_now: none },
      keychain: { available: true, reason: null },
      // owl demo's answer: opt in with localStorage "mock-demo".
      demo: localStorage.getItem("mock-demo") !== null,
    });
  }),

  http.put("/api/applications/:application", async ({ params, request }) => {
    const application = String(params["application"]);
    const body = (await request.json()) as SaveApplication;
    if (applications.some((a) => a.name === application) && localStorage.getItem("mock-no-applications") === null) {
      return problem(409, "Conflict", `an application named ${application} is already loaded`);
    }
    const environments = body.environments.map((e) => `  ${e.name}:\n    title: ${e.title}\n    production: ${String(e.production ?? false)}`);
    const text = `application: ${application}\ntitle: ${body.title}\nowner: ${body.owner}\nenvironments:\n${environments.join("\n")}`;
    const change = fileChange(`${application}/application.yaml`, text, body.base);
    if (change.written) {
      reloadedByAWrite();
      createdApplications.push({
        name: application,
        title: body.title,
        owner: body.owner,
        environments: body.environments.map((e) => ({ name: e.name, title: e.title, production: e.production ?? false })),
      });
    }
    return json(change);
  }),

  http.put("/api/applications/:application/connectors/:connector", async ({ params, request }) => {
    const application = String(params["application"]);
    const connector = String(params["connector"]);
    const body = (await request.json()) as SaveConnector;
    const binding = "host" in body.binding
      ? `    host: ${body.binding.host}\n    port: ${body.binding.port}\n    database: ${body.binding.database}\n    user: ${body.binding.user}\n    secret: keyring:probeowl/${connector}.${body.environment}`
      : `    base_url: ${body.binding.base_url}`;
    const text = `connector: ${connector}\ntype: ${body.type}\nenvironments:\n  ${body.environment}:\n${binding}`;
    const change = fileChange(`${application}/connectors/${connector}.yaml`, text, body.base);
    if (change.written) {
      reloadedByAWrite();
      addedConnectors.add(`${application}/${connector}`);
    }
    return json(change);
  }),

  // A password is saved with no body. wallet_db in Production has one already, so the question
  // before overwriting can be seen.
  http.put("/api/applications/:application/connectors/:connector/environments/:environment/secret", async ({ params, request }) => {
    const connector = String(params["connector"]);
    const environment = String(params["environment"]);
    const body = (await request.json()) as SaveSecret;
    if (connector === "wallet_db" && environment === "prod" && !body.replace) {
      return HttpResponse.json(
        {
          type: "urn:probeowl:problem:secret-exists",
          title: "Conflict",
          status: 409,
          detail: `a password is already saved as probeowl/${connector}.${environment}, perhaps for another application's connector named ${connector}; overwrite it only if it is this one's`,
          connector,
          environment,
        },
        { status: 409, headers: { "Content-Type": "application/problem+json" } },
      );
    }
    savedPasswords.add(`${String(params["application"])}/${connector}/${environment}`);
    return new HttpResponse(null, { status: 204 });
  }),

  // A draft connects unless its password is "wrong", so a failed test and its fixed reason can be seen.
  http.post("/api/applications/:application/connectors/test-draft", async ({ params, request }) => {
    const body = (await request.json()) as DraftConnection;
    // As the backend (#61): 5 tests with a typed password per binding in any minute, then a 429.
    if (body.password) {
      const key = `${String(params["application"])}/${body.connector}/${body.environment}`;
      const now = Date.now();
      const recent = (draftAttempts.get(key) ?? []).filter((at) => now - at < 60_000);
      if (recent.length >= 5) {
        const wait = Math.max(1, Math.ceil((60_000 - (now - (recent[0] ?? now))) / 1000));
        return HttpResponse.json(
          { type: "urn:probeowl:problem:too-many-attempts", title: "Too Many Requests", status: 429, detail: "too many attempts, wait a minute" },
          { status: 429, headers: { "Content-Type": "application/problem+json", "Retry-After": String(wait) } },
        );
      }
      draftAttempts.set(key, [...recent, now]);
    }
    // No binding: a saved one, tested with a new password before Change password saves it.
    if (!body.binding && !body.password) {
      return problem(422, "Unprocessable Content", "give the new password to test", [{ field: "password", message: "required when no binding is given" }]);
    }
    const sql = !body.binding || "host" in body.binding;
    if (sql && !body.password && !body.use_saved_password) {
      return problem(422, "Unprocessable Content", "give the password, or use the one saved on this machine", [
        { field: "password", message: "required unless use_saved_password is true" },
      ]);
    }
    const reason = body.password === "wrong" ? "authentication failed; check the login and password" : null;
    return json({ connector: body.connector, environment: body.environment, reachable: reason === null, reason, duration_ms: 31 });
  }),

  http.get("/api/applications/:application/catalog", ({ params }) => {
    const application = String(params["application"]);
    const tables = catalogOf(application);
    return tables ? json({ catalog: application, tables }) : problem(404, "Not Found", "This application has no catalog.yaml.");
  }),

  http.get("/api/applications/:application/catalog/review", ({ params }) => {
    const review = reviewOf(String(params["application"]));
    return review ? json(review) : problem(404, "Not Found", "This application has no catalog.yaml.");
  }),

  http.put("/api/applications/:application/catalog/tables/:connector/:table", async ({ params, request }) => {
    const application = String(params["application"]);
    const { entry, base } = (await request.json()) as { entry: CatalogTable; base?: string | null };
    // As the backend's own validation answers: a link or an external key with no target, by its field (#213).
    const untargeted = Object.entries(entry.columns).find(([, c]) => (c.roles.includes("link") || c.roles.includes("external_key")) && !c.links_to);
    if (untargeted) {
      const field = `entry.columns.${untargeted[0]}`;
      const message = "a link or external key column needs where it points (links_to), and no other column takes one: choose its target, or untick the role";
      return problem(422, "Unprocessable Content", `${field}: ${message}`, [{ field, message }]);
    }
    if (entry.label === "transaction" && !Object.values(entry.columns).some((c) => c.roles.includes("time"))) {
      return problem(422, "Unprocessable Content", "a transaction table needs a time column");
    }
    const path = `${application.replace(/_/g, "-")}/catalog.yaml`;
    const change = (isWritten: boolean): CatalogChange => ({
      path,
      diff: diffFor(application, entry),
      // As owl serve says of a file that does not exist yet.
      base: catalogOf(application) === undefined ? "absent" : baseOf(application),
      after: `sha256:mock-${(versions.get(application) ?? 0) + 1}`,
      written: isWritten,
    });
    if (base === undefined || base === null) return json(change(false));
    if (CONFLICTS_ONCE.delete(entry.table)) versions.set(application, (versions.get(application) ?? 0) + 1);
    // A connector named orders_busy: catalog.yaml changes under its cards table, every time, as when
    // someone else is editing the file. Confirm all then leaves cards and confirms the rest (#208).
    if (entry.connector === "orders_busy" && entry.table === "cards") {
      return problem(409, "Conflict", `${path} changed since its preview; preview the change again.`);
    }
    if (base !== (catalogOf(application) === undefined ? "absent" : baseOf(application))) {
      return problem(409, "Conflict", `${path} changed since its preview; preview the change again.`);
    }
    const result = change(true);
    written.set(application, [...(written.get(application) ?? []).filter((t) => t.table !== entry.table), entry]);
    versions.set(application, (versions.get(application) ?? 0) + 1);
    return json(result);
  }),

  http.get("/api/applications/:application/catalog/schema", ({ params, request }) => {
    const query = new URL(request.url).searchParams;
    const application = String(params["application"]);
    const connector = query.get("connector") ?? "";
    const environment = query.get("environment") ?? "";
    const neverImported =
      notImportedHere(application, environment) ||
      (localStorage.getItem("mock-wallet-uat-unimported") !== null &&
        application === UNIMPORTED.application &&
        connector === UNIMPORTED.connector &&
        environment === UNIMPORTED.environment);
    const found =
      imported.get(importKey(application, connector, environment)) ??
      (neverImported
        ? undefined
        : schemaSnapshots.find((s) => s.application === application && s.connector === connector && s.environment === environment));
    return found
      ? json(found)
      : problem(404, "Not Found", `${connector} has not been imported in ${environment}. Use Import from replica on the Tables screen.`);
  }),

  http.post("/api/applications/:application/catalog/imports", async ({ params, request }) => {
    const application = String(params["application"]);
    const { connector, environment } = (await request.json()) as { connector: string; environment: string };
    await delay(IMPORT_DELAY_MS);
    if (connector === "ledger_db" && environment === "uat") {
      return problem(502, "Bad Gateway", "ledger_db could not be read: the database did not answer within 30 s.");
    }
    if (connector === "checkout_api") {
      return problem(422, "Unprocessable Content", "checkout_api is a REST connector; only SQL connectors can be imported.");
    }
    if (addedConnectors.has(`${application}/${connector}`)) {
      const added = addedConnectorSnapshot(application, connector, environment);
      imported.set(importKey(application, connector, environment), added);
      addedImports.set(application, [...(addedImports.get(application) ?? []), { connector, environment }]);
      return json(added, { status: 201 });
    }
    const found =
      connector === "access_db" && application === "card_access"
        ? truncatedAccessSnapshot(environment)
        : schemaSnapshots.find((s) => s.application === application && s.connector === connector && s.environment === environment) ??
          schemaSnapshots.find((s) => s.application === application && s.connector === connector);
    if (!found) return problem(404, "Not Found", `No connector ${connector} in this application.`);
    const created = { ...found, environment, imported_at: new Date().toISOString() };
    imported.set(importKey(application, connector, environment), created);
    return json(created, { status: 201 });
  }),

  http.post("/api/runs", async ({ request }) => {
    const body = (await request.json()) as StartRun;
    if (!applications.some((a) => a.name === body.application)) {
      return problem(404, "Not Found", "No such application.");
    }
    const missing = missingFor(body.application, body.environment);
    if (missing) return passwordMissingProblem(missing.connector, missing.environment);
    // As the server does when the value is a time typed with an offset and its column stores none.
    const offset = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?\s*(Z|[+-]\d{2}(?::?\d{2})?)$/i.exec(body.value)?.[1];
    if (offset !== undefined) {
      return problem(422, "Unprocessable Content", "topups.created_at is datetime2: this column stores time without an offset", [
        { field: "value", message: `this column stores time without an offset; enter it without ${offset}, in the column's own time` },
      ]);
    }
    const matches =
      body.application === "card_access"
        ? detectIdentifier(visitorEntity, body.value) !== undefined || body.identifier === "visitor_profile_id"
        : /^(tp|pay|lt)_[0-9a-z]{6}$/.test(body.value);
    if (!matches) {
      return problem(422, "Unprocessable Content", `No identifier of the entity matches "${body.value}".`, [
        { field: "identifier", message: "Pick which identifier this value is." },
      ]);
    }
    const id = `run_${nextRun++}`;
    const environment = applications.find((a) => a.name === body.application)?.environments.find((e) => e.name === body.environment);
    // In Production a probe never runs with a location unbound (#25), as the backend refuses it.
    if (environment?.production && body.value === "VP00031207") {
      return problem(422, "Unprocessable Entity", "the probe cannot run in Production: cards.controller (door_controller_api) has no binding here; in Production every location must be bound");
    }
    if (environment?.production && !body.investigation.reference) {
      return problem(422, "Unprocessable Content", "A reference is required in Production.");
    }
    polls.set(id, { seen: 0, request: body });
    return json({ id, status: "running" }, { status: 202, headers: { Location: `/api/runs/${id}` } });
  }),

  // Wallet in UAT has two pages of runs; every other application and environment has none.
  // The bundled guide's own search index, as MkDocs writes it: pages and their sections.
  http.get("/guide/search/search_index.json", () =>
    json({
      docs: [
        { location: "getting-started/", title: "Getting started", text: "<p>Install ProbeOwl, then write your first probes.</p>" },
        { location: "troubleshooting/", title: "Troubleshooting", text: "" },
        { location: "cli/#owl-validate-and-owl-inspect", title: "<code>owl validate</code> and <code>owl inspect</code>", text: "<p>Exit status &amp; output.</p>" },
        { location: "troubleshooting/#owl-serve-is-slow-to-start-the-first-time", title: "owl serve is slow to start the first time" },
        { location: "writing-probes/", title: "Writing probes", text: "<p>An <code>expectation</code> is one rule in a probe.</p>" },
        { location: "reading-a-result/", title: "Reading a result", text: "<p>Evidence shows each row the ledger gave.</p>" },
        // Markup as a page could carry it, written and escaped: only ever shown as text.
        {
          location: "safety/#shown-as-text",
          title: 'Shown as <b>text</b> &lt;img src=x onerror=&quot;window.__markup=1&quot;&gt;',
          text: "<p>Never <script>window.__markup=1</script> or &lt;img src=x onerror=&quot;window.__markup=1&quot;&gt; as a page.</p>",
        },
      ],
    }),
  ),

  // Global search over the mocks' configuration and runs, by the backend's rules.
  http.get("/api/search", ({ request }) => {
    const query = new URL(request.url).searchParams;
    const q = (query.get("q") ?? "").trim();
    // A query that fails, for the palette's error state and its retry.
    if (q === "fail-search") return problem(500, "Internal Server Error", "Search could not be run.");
    const limit = Number(query.get("limit") ?? "8");
    const application = query.get("application");
    if (q.length < 1 || q.length > 128) return problem(422, "Unprocessable Content", "give 1 to 128 characters to search for", [{ field: "q", message: "1 to 128 characters" }]);
    if (!Number.isInteger(limit) || limit < 1 || limit > 20) return problem(422, "Unprocessable Content", "limit is 1 to 20", [{ field: "limit", message: "1 to 20" }]);
    const shown = [...applications, ...createdApplications, ...prodOnly()];
    if (application !== null && !shown.some((a) => a.name === application)) return problem(404, "Not Found", `no application named ${application}`);
    const scope = shown.filter((a) => application === null || a.name === application);
    const items: Searchable[] = scope.flatMap((app): Searchable[] => {
      const probes = app.name === "wallet" ? walletProbes : app.name === "card_access" ? cardAccessProbes : [];
      const connectors = app.name === "wallet" ? walletConnectors("uat", false) : app.name === "card_access" ? cardAccessConnectors("uat", false) : [];
      const environments = app.environments.map((e) => e.name).join(", ");
      return [
        { kind: "application", application: null, id: app.name, title: app.title, detail: app.owner },
        ...entitiesOf(app.name).flatMap((entity): Searchable[] => [
          { kind: "entity", application: app.name, id: entity.entity, title: entity.title || entity.entity, detail: entity.root_key },
          ...Object.entries(entity.locations).map(([name, location]): Searchable => ({
            kind: "location", application: app.name, id: `${entity.entity}.${name}`, title: location.title || name, detail: `${entity.entity} · ${location.using}`,
          })),
        ]),
        ...probes.map((probe): Searchable => ({
          kind: "probe", application: app.name, id: probe.name, title: probe.title || probe.name, detail: `${probe.kind === "inspect" ? "Inspect" : "Validate"} · ${probe.entity}`,
        })),
        ...connectors.map((c): Searchable => ({ kind: "connector", application: app.name, id: c.connector, title: c.connector, detail: `${c.type} · ${environments}` })),
        ...(app.name === "wallet"
          ? [{ kind: "runbook" as const, application: app.name, id: topUpNotCredited.runbook, title: topUpNotCredited.title, detail: topUpNotCredited.applies_to.entity, also: ["ledger missing"] }]
          : []),
      ];
    });
    const runs = walletRunPages.flat().filter((run) => scope.some((a) => a.name === run.application));
    return json(mockSearch(q, limit, items, runs));
  }),

  // The audit (#79): filters by exact name, 50 per page, as owl serve answers.
  http.get("/api/audit", ({ request }) => {
    const query = new URL(request.url).searchParams;
    if (localStorage.getItem("mock-audit-error")) return problem(500, "Internal Server Error", "The store could not be read.");
    const actor = query.get("actor");
    const matching = auditEvents.filter(
      (e) =>
        (!actor || e.actor.name === actor || e.actor.on_behalf_of === actor) &&
        (!query.get("action") || e.action === query.get("action")) &&
        (!query.get("application") || e.application === query.get("application")) &&
        (!query.get("environment") || e.environment === query.get("environment")),
    );
    const start = Number(query.get("before") ?? "0");
    const events = matching.slice(start, start + 50);
    return json({ events, next: start + 50 < matching.length ? String(start + 50) : null });
  }),

  http.get("/api/runs", ({ request }) => {
    const query = new URL(request.url).searchParams;
    const wallet = query.get("application") === "wallet" && query.get("environment") === "uat";
    const page = query.get("before") === "page-2" ? 1 : 0;
    // As the server: drafts' test runs only when asked for (#164).
    const drafts = query.get("drafts") === "true";
    const runs = (wallet ? (walletRunPages[page] ?? []) : []).filter((run) => drafts || !run.draft);
    return json({ runs, next: wallet && page === 0 ? "page-2" : null });
  }),

  http.get("/api/runs/:run_id", ({ params }) => {
    const id = String(params["run_id"]);
    if (SEEDED_RUNS.includes(id) && !polls.has(id)) seedRuns();
    if (id === "run_card") seedCardRun();
    if (id === "run_webhook_twice" && !polls.has(id)) {
      polls.set(id, { seen: POLLS_BEFORE_FINISHED, request: { application: "wallet", environment: "uat", probe: "topup_completed", value: "tp_91f2c7", investigation: { reason: "incident", reference: "WALLET-482" } } });
    }
    const poll = polls.get(id);
    if (poll === undefined) return problem(404, "Not Found", "No such run.");
    polls.set(id, { ...poll, seen: poll.seen + 1 });
    const running = poll.seen < POLLS_BEFORE_FINISHED;
    const { request } = poll;
    const found = poll.sample ? sampleRun(id, poll.sample, request.value, running) : runFor(id, request, running);
    const run = withTitles(id === "run_webhook_twice" ? webhookTwice(found) : found);
    const matches = piiKey() ? [...(run.matches ?? [])].sort((a, b) => a.subject.localeCompare(b.subject)).map(masked) : run.matches;
    return json(masked({
      ...run,
      matches,
      environment: request.environment,
      identifier_value: run.status === "ambiguous" ? run.identifier_value : request.value,
      investigation: request.investigation,
      from_run: poll.fromRun ?? null,
      subject: run.subject ?? (run.status === "passed" || run.status === "failed" ? request.value : null),
    }));
  }),

  http.get("/api/applications/:application/runbooks", ({ params, request }) => {
    const application = String(params["application"]);
    // Orders stands for a list that cannot be read the first time, so the retry can be seen.
    if (application === "orders" && !runbooksFailedOnce) {
      runbooksFailedOnce = true;
      return problem(500, "Internal Server Error", "The runbooks could not be read.");
    }
    return json(application === "wallet" ? matchingRunbooks(new URL(request.url)) : []);
  }),

  http.post("/api/applications/:application/runbooks/:runbook/steps/:step/copy", ({ params }) => {
    const runbook = [topUpNotCredited, flaggedRunbook].find((r) => r.runbook === params["runbook"]);
    const step = runbook?.steps.find((s) => s.id === params["step"]);
    if (step?.kind !== "write_query") return problem(422, "Unprocessable Content", "only a write query's copy is recorded here");
    return json({ text: `-- WRITE · no run · needs ${step.requires}\n${step.sql}`, unfilled: [] });
  }),

  http.get("/api/runs/:run_id/runbooks", ({ params }) => {
    const poll = polls.get(String(params["run_id"]));
    if (poll === undefined) return problem(404, "Not Found", "No such run.");
    // tp_nosugg finds nothing, and tp_500sug cannot be read the first time, so the retry can be seen.
    if (poll.request.value === "tp_500sug" && !failedStepsOnce.has(String(params["run_id"]))) {
      failedStepsOnce.add(String(params["run_id"]));
      return problem(500, "Internal Server Error", "The suggested runbooks could not be read.");
    }
    if (poll.request.application !== "wallet" || poll.request.value === "tp_nosugg") return json([]);
    return json([
      { runbook: topUpNotCredited, matched: ["ledger.missing"] },
      { runbook: flaggedRunbook, matched: ["webhook.ambiguous"] },
    ]);
  }),

  http.get("/api/runs/:run_id/runbooks/:runbook/steps", ({ params }) => {
    const id = String(params["run_id"]);
    if (!polls.has(id)) seedRuns();
    const poll = polls.get(id);
    if (poll === undefined) return problem(404, "Not Found", "No such run.");
    if (id === "run_badsteps" && !failedStepsOnce.has(id)) {
      failedStepsOnce.add(id);
      return problem(422, "Unprocessable Content", "topup_not_credited is for visitor; this run is on topup");
    }
    const steps = stepsInRun(poll.request.value, ticks.get(id) ?? new Set(), stepResults.get(id) ?? new Map<string, StepInRun["result"]>());
    if (id !== "run_masked") return json(steps);
    return json(
      steps.map((step) =>
        step.id === "check-locks" ? { ...step, unfilled: [{ parameter: "customer_email", why: "masked in this run, so it is never filled in" }] } : step,
      ),
    );
  }),

  http.post("/api/runs/:run_id/runbooks/:runbook/steps/:step/run", async ({ params, request }) => {
    const id = String(params["run_id"]);
    const step = String(params["step"]);
    const body = (await request.json()) as { run_without_plan_check?: boolean; subject?: string };
    const poll = polls.get(id);
    if (poll === undefined) return problem(404, "Not Found", "No such run.");
    if (piiKey() && (step === "revalidate" || step === "check-outbox") && !body.subject) {
      return problem(422, "Unprocessable Content", PII_KEY_REASON, [{ field: "subject", message: PII_KEY_REASON }]);
    }
    if (step === "revalidate") {
      const again = `run_${nextRun++}`;
      polls.set(again, { seen: 0, request: poll.request });
      return json({ id: step, run: again, result: null });
    }
    if (step !== "check-outbox") return problem(422, "Unprocessable Content", "this step is copy only: not reviewed yet");
    if (id === "run_scan") return answer(stepPlanScan as Problem);
    let warnings: string[] = [];
    if (id === "run_noplan") {
      // The backend's refusal: the field run_without_plan_check is what the web acts on (#108).
      if (!body.run_without_plan_check) return answer(stepPlanNotRun as Problem);
      warnings = ["index use not checked: wallet_db has no binding in prod"];
    }
    const plain = outboxResult(warnings);
    // As the backend: a PII key, pasted for this step, is masked in what is kept and returned.
    const result = piiKey() && plain?.evidence ? { ...plain, evidence: { ...plain.evidence, parameters: { topup_id: "[masked]" } } } : plain;
    const results = stepResults.get(id) ?? new Map<string, StepInRun["result"]>();
    results.set(step, result);
    stepResults.set(id, results);
    return json({ id: step, result, run: null });
  }),

  http.post("/api/runs/:run_id/runbooks/:runbook/steps/:step/tick", async ({ params, request }) => {
    const id = String(params["run_id"]);
    const { done } = (await request.json()) as { done: boolean };
    const ticked = ticks.get(id) ?? new Set<string>();
    if (done) ticked.add(String(params["step"]));
    else ticked.delete(String(params["step"]));
    ticks.set(id, ticked);
    return new HttpResponse(null, { status: 204 });
  }),

  http.post("/api/runs/:run_id/runbooks/:runbook/steps/:step/copy", ({ params }) => {
    const id = String(params["run_id"]);
    const poll = polls.get(id);
    if (poll === undefined) return problem(404, "Not Found", "No such run.");
    const step = topUpNotCredited.steps.find((s) => s.id === params["step"]);
    if (step?.kind !== "write_query") return problem(422, "Unprocessable Content", "only a write query's copy is recorded here");
    const filled = step.sql.replaceAll(":topup_id", `'${poll.request.value}'`);
    return json({ text: `-- WRITE · UAT · run ${id} · needs ${step.requires}\n${filled}`, unfilled: [] });
  }),

  http.get("/api/runs/:run_id/healthy-comparison", ({ params }) => {
    const id = String(params["run_id"]);
    const poll = polls.get(id);
    if (poll === undefined) return problem(404, "Not Found", "No such run.");
    // tp_500err stands for a comparison that cannot be read the first time, so the retry can be seen.
    if (poll.request.value === "tp_500err" && !failedOnce.has(id)) {
      failedOnce.add(id);
      return problem(500, "Internal Server Error", "The comparison could not be read.");
    }
    const entry = comparisons.get(id);
    if (entry) entry.seen += 1;
    return json(comparisonOf(id, poll.request.value));
  }),

  http.post("/api/runs/:run_id/healthy-comparison", async ({ params, request }) => {
    const id = String(params["run_id"]);
    const poll = polls.get(id);
    if (poll === undefined) return problem(404, "Not Found", "No such run.");
    const body = (await request.json()) as { narrow?: string | null; subject?: string | null; failing_subject?: string | null };
    if (piiKey() && !body.subject && !body.failing_subject) {
      return problem(422, "Unprocessable Content", PII_KEY_REASON, [{ field: "failing_subject", message: PII_KEY_REASON }]);
    }
    const stopped = body.subject ? undefined : stoppedBy(poll.request.application, "wallet_db");
    if (stopped) return problem(403, "Forbidden", stopped);
    if (body.subject === poll.request.value) return problem(422, "Unprocessable Content", "that is the subject of this run");
    if (body.subject && !/^tp_[0-9a-z]{6}$/.test(body.subject)) {
      return problem(422, "Unprocessable Content", `No identifier of the entity matches "${body.subject}".`);
    }
    const earlier = comparisons.get(id);
    comparisons.set(id, {
      seen: 0,
      healthy: outcomeOf(poll.request.value, body).healthy,
      attempt: {
        status: "running",
        narrow: body.narrow ?? null,
        pasted: Boolean(body.subject),
        replaced: earlier !== undefined,
        replaced_subject: earlier?.healthy ?? null,
        runs: [],
      },
    });
    return json(comparisonOf(id, poll.request.value), { status: 202 });
  }),

  http.post("/api/runs/:run_id/matches", async ({ params, request }) => {
    const id = String(params["run_id"]);
    const from = polls.get(id);
    if (from === undefined) return problem(404, "Not Found", "No such run.");
    const body = (await request.json()) as { subjects?: string[]; value?: string; picks?: number[] };
    const run = withTitles(runFor(id, from.request, false));
    const known = (run.matches ?? []).map((m) => m.subject).sort();
    let subjects = body.subjects ?? [];
    if (piiKey()) {
      // Picked by number: the same lookup again, which here only the original value finds.
      if (body.value !== from.request.value) return problem(422, "Unprocessable Content", "the matches have changed since this run: start again");
      const picks = body.picks ?? [];
      if (picks.length === 0 || new Set(picks).size !== picks.length || picks.some((n) => n < 1 || n > known.length)) {
        return problem(422, "Unprocessable Content", `pick each number once, from 1 to ${known.length}`);
      }
      subjects = picks.map((n) => known[n - 1] ?? "");
    }
    if (run.status !== "ambiguous" || subjects.length === 0 || subjects.some((s) => !known.includes(s))) {
      return problem(422, "Unprocessable Content", "Pick subjects from the matches of an Ambiguous run.");
    }
    const runs = subjects.map((subject) => {
      const picked = `run_${nextRun++}`;
      polls.set(picked, { seen: 0, request: { ...from.request, identifier: visitorEntity.root_key, value: subject }, fromRun: id });
      return { id: picked, status: "running" };
    });
    return json({ runs }, { status: 202 });
  }),
];
