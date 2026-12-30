// Author: @SaadZarook
import type { Run } from "../api/client";

// The values a field took in a run, for a block's value field (#301). Read from the run as owl
// serve returned it: its rows are masked already, and a masked value is never one to choose.

const MASKED = "[masked]";
/** More than this is not a short list to choose from. */
const MOST = 20;
/** Longer than this, a value is text, not something compared with. */
const LONGEST = 64;

/**
 * The distinct values of location.field in the run's rows, in the order first seen: strings and
 * numbers only, never a masked one. A lookup made per row (a fan-out) is read under its own name.
 */
export function seenValues(run: Run | undefined, location: string, field: string): string[] {
  return [...counted(run, location, field).keys()].slice(0, MOST);
}

/**
 * The same values with the ones most rows held first, for the buttons beside a field (#319): a
 * few are shown, so the common ones lead. Values held by as many rows keep the order first seen.
 */
export function commonValues(run: Run | undefined, location: string, field: string): string[] {
  const held = counted(run, location, field);
  const order = [...held.keys()];
  return order.sort((a, b) => (held.get(b) ?? 0) - (held.get(a) ?? 0) || order.indexOf(a) - order.indexOf(b)).slice(0, MOST);
}

/** How many rows held each value, in the order first seen. */
function counted(run: Run | undefined, location: string, field: string): Map<string, number> {
  const name = field.toLowerCase();
  const found = new Map<string, number>();
  for (const result of run?.locations ?? []) {
    if (result.location !== location) continue;
    for (const row of result.evidence?.rows ?? []) {
      // An Oracle column comes back upper case: a field is matched without case, as masking does.
      const key = Object.keys(row).find((k) => k.toLowerCase() === name);
      const value = key === undefined ? undefined : row[key];
      if (typeof value !== "string" && typeof value !== "number") continue;
      const text = String(value);
      if (text === "" || text === MASKED || text.length > LONGEST) continue;
      found.set(text, (found.get(text) ?? 0) + 1);
    }
  }
  return found;
}
