// Author: @SaadZarook
import type { Run } from "./api/client";

// Identifiers by ticking (#166): a pattern is suggested from the sample's value. The browser makes it
// from the masked values the run returned, so a PII field, masked, never gets one, and no route is needed.

const MASKED = "[masked]";
// Longer than this, or with a space, a value is text, not something a person pastes to find a subject.
const LONGEST_ID = 64;

/** The characters a run of a value's characters is made of, as a class. */
function characterClass(text: string): string | undefined {
  if (/^\d+$/.test(text)) return "\\d";
  if (/^[a-z]+$/.test(text)) return "[a-z]";
  if (/^[A-Z]+$/.test(text)) return "[A-Z]";
  if (/^[0-9a-z]+$/.test(text)) return "[0-9a-z]";
  if (/^[0-9A-Z]+$/.test(text)) return "[0-9A-Z]";
  if (/^[0-9A-Za-z]+$/.test(text)) return "[0-9A-Za-z]";
  return undefined;
}

/**
 * A pattern for values like this one: its letter prefix kept as it is, the rest as character classes
 * of the same length. tp_91f2c7 gives ^tp_[0-9a-z]{6}$, VP00012931 gives ^VP\d{8}$. Undefined for a
 * masked value, or one that doesn't look like an identifier.
 */
export function suggestPattern(value: string): string | undefined {
  if (value === "" || value === MASKED || value.length > LONGEST_ID || /\s/.test(value)) return undefined;
  // A prefix: letters and a separator (tp_, pay-), or letters before digits alone (VP before 00012931).
  const prefix = /^[A-Za-z]+[_:-]/.exec(value)?.[0] ?? /^[A-Za-z]+(?=\d+$)/.exec(value)?.[0] ?? "";
  const parts = value.slice(prefix.length).split(/([_.:-])/);
  let body = "";
  for (const part of parts) {
    if (part === "") continue;
    if (/^[_.:-]$/.test(part)) {
      body += part === "." ? "\\." : part;
      continue;
    }
    const kind = characterClass(part);
    if (kind === undefined) return undefined;
    body += `${kind}{${part.length}}`;
  }
  if (body === "") return undefined;
  return `^${prefix}${body}$`;
}

/** The first value the sample's run found for a location's field, as text; undefined if none or not found. */
export function sampleValue(run: Run | undefined, location: string, field: string): string | undefined {
  const name = field.toLowerCase();
  for (const result of run?.locations ?? []) {
    if (result.location !== location) continue;
    for (const row of result.evidence?.rows ?? []) {
      // An Oracle column comes back upper case: a field is matched without case, as masking does.
      const key = Object.keys(row).find((k) => k.toLowerCase() === name);
      const value = key === undefined ? undefined : row[key];
      if (typeof value === "string" || typeof value === "number") return String(value);
    }
  }
  return undefined;
}

/** Whether a pattern a person wrote finds the sample's value; undefined when it can't be read as one. */
export function patternMatches(pattern: string, value: string): boolean | undefined {
  try {
    return new RegExp(pattern).test(value);
  } catch {
    return undefined; // not a valid pattern: the save checks say so
  }
}
