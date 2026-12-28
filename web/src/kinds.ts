// Author: @SaadZarook
import type { Entity, ProbeSummary } from "./api/client";

/** The two kinds of probe a person runs on one subject, each with its own screen. */
export type RunKind = "inspect" | "validate";

export const KIND_PATHS = { inspect: "/inspect", validate: "/validate" } as const satisfies Record<RunKind, string>;

const LAST_KEY = "probeowl-last-kind";

function readLast(): Record<string, RunKind> {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(LAST_KEY) ?? "{}");
    if (typeof parsed !== "object" || parsed === null) return {};
    return Object.fromEntries(Object.entries(parsed).filter((entry): entry is [string, RunKind] => entry[1] === "inspect" || entry[1] === "validate"));
  } catch {
    // Unreadable or blocked storage: nothing was used last.
    return {};
  }
}

/** The kind last run in this application on this browser, if any. */
export function lastKind(application: string): RunKind | undefined {
  return readLast()[application];
}

/** Remember the kind a run was just started with: the application opens there next time. */
export function rememberKind(application: string, kind: RunKind): void {
  try {
    localStorage.setItem(LAST_KEY, JSON.stringify({ ...readLast(), [application]: kind }));
  } catch {
    // Storage is full or blocked: the application opens on the kind that has probes.
  }
}

/**
 * The screen an application opens on: the kind last run there while it still has a probe, else
 * the kind that has probes. Inspect when both have, or neither.
 */
export function startKind(probes: ProbeSummary[], last: RunKind | undefined): RunKind {
  const has = (kind: RunKind) => probes.some((p) => p.kind === kind);
  if (last !== undefined && has(last)) return last;
  return has("validate") && !has("inspect") ? "validate" : "inspect";
}

// 2: one of the entity's patterns matches the whole value, as owl serve detects an identifier.
// 1: an identifier takes any value, or its pattern can't be read here. 0: none takes it.
function fit(entity: Entity, value: string): 0 | 1 | 2 {
  let best: 0 | 1 = 0;
  for (const identifier of Object.values(entity.identifiers ?? {})) {
    if (identifier.pattern == null) {
      best = 1;
      continue;
    }
    try {
      if (new RegExp(`^(?:${identifier.pattern})$`).test(value)) return 2;
    } catch {
      // Written for Python's regular expressions, and not one JavaScript reads: it may match.
      best = 1;
    }
  }
  return best;
}

/**
 * The kinds to offer a typed value to, the likeliest first: those with a probe whose entity takes
 * it, a pattern the value matches before an identifier that takes anything. Inspect first when
 * they tie. When no probe's entity takes it, every kind that has a probe: its screen says what an
 * ID there looks like. Never a kind with no probe.
 */
export function kindsFor(probes: ProbeSummary[], entities: Entity[], value: string): RunKind[] {
  const best: Partial<Record<RunKind, number>> = {};
  for (const probe of probes) {
    if (probe.kind !== "inspect" && probe.kind !== "validate") continue;
    const entity = entities.find((e) => e.entity === probe.entity);
    best[probe.kind] = Math.max(best[probe.kind] ?? 0, entity ? fit(entity, value) : 0);
  }
  const all: RunKind[] = ["inspect", "validate"];
  const withProbes = all.filter((kind) => best[kind] !== undefined);
  const taking = withProbes.filter((kind) => (best[kind] ?? 0) > 0);
  return (taking.length > 0 ? taking : withProbes).sort((a, b) => (best[b] ?? 0) - (best[a] ?? 0));
}
