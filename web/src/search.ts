// Author: @SaadZarook
import type { ApplicationSummary, EnvironmentSummary, SearchItem } from "./api/client";

// Global search's links, environment choice and recent items (#38). Every path is fixed here and
// built with encodeURIComponent, as docs/decisions.md asks until #34.

const at = (path: string, params: Record<string, string> = {}): string => {
  const query = Object.entries(params)
    .map(([key, value]) => `${key}=${encodeURIComponent(value)}`)
    .join("&");
  return query ? `${path}?${query}` : path;
};

/** The screen a result opens, in its own application. */
export function resultPath(item: Pick<SearchItem, "kind" | "id">): string {
  switch (item.kind) {
    case "application":
      return "/inspect";
    case "entity":
      return at("/probes", { entity: item.id });
    case "location":
      // entity.location: the entity's probes, where its locations are.
      return at("/probes", { entity: item.id.split(".")[0] ?? item.id });
    case "probe":
      return at("/probes", { probe: item.id });
    case "connector":
      return at("/connectors", { connector: item.id });
    case "runbook":
      return at("/knowledge-base", { runbook: item.id });
    case "table":
      return at("/tables", { table: item.id });
    case "column":
      // connector.table.column: its table.
      return at("/tables", { table: item.id.split(".").slice(0, 2).join(".") });
    case "run":
      return at("/runs", { run: item.id });
  }
}

/** Inspect or Validate with the value typed in the palette, filled in and not yet run. */
export const withValue = (screen: "/inspect" | "/validate", value: string): string => at(screen, { value });

/**
 * Handed to Inspect or Validate with a value to fill in. Their forms read the address once, as
 * they open; a new mark each time makes the form start again, also when that screen is already
 * the one showing.
 */
export const filling = (): { fill: string } => ({ fill: String(Date.now()) });

/** The mark filling() left on a navigation, if it left one: the form's key. */
export function fillMark(state: unknown): string | undefined {
  const mark = typeof state === "object" && state !== null ? (state as Record<string, unknown>)["fill"] : undefined;
  return typeof mark === "string" ? mark : undefined;
}

/**
 * Whether what was typed is shaped like an ID: one word with a digit or an @ in it, such as
 * tp_91f2c7, VP00012931 or an email address. A plain word is more likely a name to search for.
 */
export function looksLikeAnId(q: string): boolean {
  return q.length >= 3 && !/\s/.test(q) && /[0-9@]/.test(q);
}

export interface EnvironmentChoice {
  environment: EnvironmentSummary | undefined;
  /** What to tell the person when the environment shown changes; never silent. */
  notice: string | undefined;
}

/**
 * The environment to open another application in: the one shown now if it has it, else its first
 * that isn't Production. Only an application with nothing but Production opens there, and says so.
 */
export function environmentFor(target: ApplicationSummary, current: EnvironmentSummary | undefined): EnvironmentChoice {
  const same = target.environments.find((e) => e.name === current?.name);
  if (same) return { environment: same, notice: undefined };
  const safe = target.environments.find((e) => !e.production);
  const chosen = safe ?? target.environments[0];
  if (chosen === undefined) return { environment: undefined, notice: undefined };
  const had = current ? `${target.title} has no ${current.title}: ` : "";
  return { environment: chosen, notice: `${had}showing ${target.title} ${chosen.title}${chosen.production ? ", which is Production" : ""}.` };
}

// --- Recent items: kinds and ids only, per viewer, never a run's subject ----------------------

const RECENT_KEY = "probeowl-search-recent";
const RECENT_MAX = 8;

export interface RecentItem {
  kind: SearchItem["kind"];
  application: string | null;
  id: string;
  /** Shown in the list; a run's is "Run <id>", never its subject. */
  title: string;
}

export function readRecent(): RecentItem[] {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(RECENT_KEY) ?? "[]");
    return Array.isArray(parsed) ? (parsed as RecentItem[]).slice(0, RECENT_MAX) : [];
  } catch {
    return []; // storage blocked or unreadable: no recent items, nothing else changes
  }
}

export function rememberRecent(item: Pick<SearchItem, "kind" | "application" | "id" | "title">): void {
  const kept: RecentItem = {
    kind: item.kind,
    application: item.application ?? null,
    id: item.id,
    title: item.kind === "run" ? `Run ${item.id.slice(0, 8)}` : item.title,
  };
  const others = readRecent().filter((r) => !(r.kind === kept.kind && r.id === kept.id && r.application === kept.application));
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify([kept, ...others].slice(0, RECENT_MAX)));
  } catch {
    // storage blocked: the palette still works, without recent items
  }
}

// --- The bundled guide's own search index --------------------------------------------------

export interface GuidePage {
  location: string;
  title: string;
  /** The page's or section's words. */
  text?: string;
}

const GUIDE_MAX = 5;
/** A word this long may be one letter out, as in the backend's search (#286). */
const MIN_TYPO = 5;
const WORD = /[\p{L}\p{N}]+/gu;

const ENTITIES: Record<string, string> = { "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'" };

/**
 * MkDocs indexes a title and its text as HTML. This is the words alone: its tags dropped and the
 * five entities it writes read back, so `<code>owl kill</code>` is shown and matched as owl kill.
 */
export function plainText(html: string): string {
  return html
    .replace(/<[^>]*>/g, " ")
    .replace(/&(?:amp|lt|gt|quot|#39);/g, (entity) => ENTITIES[entity] ?? entity)
    .replace(/\s+/g, " ")
    .trim();
}

const wordsOf = (text: string): string[] => text.toLowerCase().match(WORD) ?? [];

/** One letter wrong, missing or extra, or two next to each other swapped. */
function oneLetterOut(a: string, b: string): boolean {
  if (a.length === b.length) {
    const at = [...a].flatMap((letter, i) => (letter === b[i] ? [] : [i]));
    const [first, second] = at;
    if (at.length === 1) return true;
    return at.length === 2 && first !== undefined && second === first + 1 && a[first] === b[second] && a[second] === b[first];
  }
  const [short, long] = a.length < b.length ? [a, b] : [b, a];
  if (long.length - short.length !== 1) return false;
  return [...long].some((_, i) => long.slice(0, i) + long.slice(i + 1) === short);
}

/**
 * Guide pages and sections that match, at most five, from MkDocs' index. Spacing and punctuation
 * are ignored and the words may come in any order, in a title and in its text. A longer word may
 * be one letter out of a word of the title only: a page's text holds so many words that a typo
 * would find every page that mentions one. The title before the text, and a match that needed a
 * typo last and only when the others leave room.
 */
export function guideMatches(index: GuidePage[], q: string): GuidePage[] {
  const words = wordsOf(q);
  if (words.length === 0) return [];
  const squeezed = words.join("");
  const ranked: { page: GuidePage; rank: number }[] = [];
  const typos: GuidePage[] = [];
  for (const page of index) {
    const title = wordsOf(page.title);
    const titleRun = title.join("");
    const textRun = wordsOf(page.text ?? "").join("");
    if (titleRun.startsWith(squeezed)) ranked.push({ page, rank: 0 });
    else if (titleRun.includes(squeezed)) ranked.push({ page, rank: 1 });
    else if (words.every((word) => titleRun.includes(word))) ranked.push({ page, rank: 2 });
    else if (textRun.includes(squeezed)) ranked.push({ page, rank: 3 });
    else if (words.every((word) => titleRun.includes(word) || textRun.includes(word))) ranked.push({ page, rank: 4 });
    else {
      const missing = words.filter((word) => !titleRun.includes(word) && !textRun.includes(word));
      if (missing.every((word) => word.length >= MIN_TYPO && title.some((other) => oneLetterOut(word, other)))) typos.push(page);
    }
  }
  // Array.sort is stable: within a rank, the guide's own order.
  const best = ranked.sort((a, b) => a.rank - b.rank).map((r) => r.page);
  return [...best, ...typos].slice(0, GUIDE_MAX);
}
