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

const CLASSES: Record<string, string> = {
  "\\d": "digits",
  "[0-9]": "digits",
  "[a-z]": "lowercase letters",
  "[A-Z]": "capital letters",
  "[0-9a-z]": "lowercase letters or digits",
  "[0-9A-Z]": "capital letters or digits",
  "[0-9A-Za-z]": "letters or digits",
};

/**
 * A pattern as a person would say it: ^tp_[0-9a-z]{6}$ is "tp_ then 6 lowercase letters or
 * digits". Only for a pattern made of fixed text and counted character classes, as the entity
 * graph suggests them; any other is undefined, and never guessed at.
 */
export function shapeOf(pattern: string): string | undefined {
  const body = /^\^?(.*?)\$?$/.exec(pattern)?.[1] ?? "";
  const parts: string[] = [];
  let rest = body;
  while (rest !== "") {
    const counted = /^(\\d|\[[0-9A-Za-z-]+\])\{(\d+)\}/.exec(rest);
    const fixed = /^(?:[A-Za-z0-9_:@-]|\\[.-])+?(?=\\d|\[|$)/.exec(rest);
    if (counted) {
      const [whole, kind = "", count = ""] = counted;
      const named = CLASSES[kind];
      if (named === undefined) return undefined;
      parts.push(`${count} ${count === "1" ? named.replace(/s\b/g, "") : named}`);
      rest = rest.slice(whole.length);
    } else if (fixed) {
      parts.push(fixed[0].replaceAll("\\", ""));
      rest = rest.slice(fixed[0].length);
    } else {
      return undefined;
    }
  }
  return parts.length > 0 ? parts.join(" then ") : undefined;
}

// "topup_id looks like tp_ then 6 lowercase letters or digits": the entity's root key if it has
// a pattern, else its first identifier that has one. A pattern that can't be said is not shown.
function looksLike(entity: Entity): string | undefined {
  const identifiers = Object.entries(entity.identifiers ?? {});
  const [name, identifier] = identifiers.find(([n, i]) => n === entity.root_key && i.pattern != null) ?? identifiers.find(([, i]) => i.pattern != null) ?? [];
  if (name === undefined || identifier?.pattern == null) return undefined;
  const shape = shapeOf(identifier.pattern);
  return shape ? `${name} looks like ${shape}` : `not the pattern for ${name}`;
}

/** A kind to offer a typed value to, and, when the value fits no pattern there, what an ID looks like. */
export interface KindOffer {
  kind: RunKind;
  hint?: string;
}

/**
 * The kinds to offer a typed value to, the likeliest first: those with a probe whose entity takes
 * it, a pattern the value matches before an identifier that takes anything. Inspect first when
 * they tie. When no probe's entity takes it, every kind that has a probe, each with a hint of
 * what an ID there looks like. Never a kind with no probe.
 */
export function kindsFor(probes: ProbeSummary[], entities: Entity[], value: string): KindOffer[] {
  const best: Partial<Record<RunKind, number>> = {};
  const hints: Partial<Record<RunKind, string>> = {};
  for (const probe of probes) {
    if (probe.kind !== "inspect" && probe.kind !== "validate") continue;
    const entity = entities.find((e) => e.entity === probe.entity);
    best[probe.kind] = Math.max(best[probe.kind] ?? 0, entity ? fit(entity, value) : 0);
    hints[probe.kind] ??= entity ? looksLike(entity) : undefined;
  }
  const all: RunKind[] = ["inspect", "validate"];
  const withProbes = all.filter((kind) => best[kind] !== undefined);
  const taking = withProbes.filter((kind) => (best[kind] ?? 0) > 0);
  if (taking.length > 0) return taking.sort((a, b) => (best[b] ?? 0) - (best[a] ?? 0)).map((kind) => ({ kind }));
  return withProbes.map((kind) => (hints[kind] === undefined ? { kind } : { kind, hint: hints[kind] }));
}
