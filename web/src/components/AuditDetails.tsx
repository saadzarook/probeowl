// Author: @SaadZarook
import type { AuditEvent } from "../api/client";

type Details = NonNullable<AuditEvent["details"]>;
type Value = Details[string];

/** "tried_as" as "Tried as": the detail's name as people read it. */
function label(key: string): string {
  const words = key.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);
const isSimple = (value: unknown): value is string | number | boolean => ["string", "number", "boolean"].includes(typeof value);
const simple = (value: string | number | boolean): string => (typeof value === "boolean" ? (value ? "yes" : "no") : String(value));

/**
 * One detail's value in words: text as it is, yes or no, a list joined, a small record as
 * "name: value" pairs. Anything deeper is left as compact JSON, so nothing is ever dropped.
 * Values are shown as owl serve sent them: masked there, never here.
 */
function shown(value: Value): string {
  if (isSimple(value)) return simple(value);
  if (Array.isArray(value) && value.every(isSimple)) return value.map(simple).join(", ");
  if (isRecord(value) && Object.values(value).every(isSimple)) {
    return Object.entries(value)
      .map(([name, each]) => `${name}: ${simple(each as string | number | boolean)}`)
      .join(", ");
  }
  return JSON.stringify(value);
}

const isEmpty = (value: Value): boolean =>
  value === null || value === undefined || value === "" || (Array.isArray(value) && value.length === 0) || (isRecord(value) && Object.keys(value).length === 0);

/** An event's details as labelled fields, in the order owl serve recorded them; empty ones left out. */
export function AuditDetails({ details }: { details: AuditEvent["details"] }) {
  const fields = Object.entries(details ?? {}).filter(([, value]) => !isEmpty(value));
  if (fields.length === 0) return <>—</>;
  return (
    <dl className="m-0 flex flex-col gap-1 text-sm">
      {fields.map(([key, value]) => (
        <div key={key} className="flex flex-wrap gap-x-2">
          <dt className="shrink-0 text-muted">{label(key)}</dt>
          <dd className="m-0 min-w-0 wrap-anywhere">{shown(value)}</dd>
        </div>
      ))}
    </dl>
  );
}
