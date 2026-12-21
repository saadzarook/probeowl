// Author: @SaadZarook
import { Button, Field, Input } from "../ui";
import type { DraftIdentifier } from "../entityDraft";
import { freeIdentifierName, type IdentifierCandidate as Candidate } from "../followKeys";
import { patternMatches, suggestPattern } from "../patterns";

interface EntityIdentifiersProps {
  rootKey: string;
  identifiers: DraftIdentifier[];
  candidates: Candidate[];
  /** The sample's value for a field, from its last lookup: the root key's when location is undefined. Masked if PII. */
  sampleOf: (location: string | undefined, field: string) => string | undefined;
  onChange: (identifiers: DraftIdentifier[]) => void;
}

/** The values that find a subject: the root key always, and any field of a location the person ticks. */
export function EntityIdentifiers({ rootKey, identifiers, candidates, sampleOf, onChange }: EntityIdentifiersProps) {
  const root = identifiers.find((i) => i.via === undefined) ?? { name: rootKey, unique: true, pii: false, pattern: "" };
  const others = identifiers.filter((i) => i.via !== undefined);
  const chosen = (c: Candidate) => others.find((i) => i.via?.location === c.location && i.via.field === c.field);
  const set = (next: DraftIdentifier[]) => onChange([root, ...next]);
  // Unique and id-like columns are what people paste; status, dates and the like go under More columns.
  const ordered = [...candidates].sort((a, b) => rank(a) - rank(b));
  const likely = ordered.filter((c) => rank(c) < 2 || chosen(c) !== undefined);
  const rest = ordered.filter((c) => !likely.includes(c));
  const edit = (c: Candidate, change: Partial<DraftIdentifier>) =>
    set(others.map((i) => (i.via?.location === c.location && i.via.field === c.field ? { ...i, ...change } : i)));

  return (
    <section className="card" aria-labelledby="identifiers">
      <h2 id="identifiers">Identifiers</h2>
      <p className="hint">
        Tick the fields a subject can be found by. Unique is ticked where the column has a unique index; PII where the catalog marks it. Unique columns that are not personal data are ticked for you; untick any you do not want. A pattern is
        optional, and suggested from the sample's value once it is looked up, never for PII. Only locations keyed by the root key are offered: a value found
        there leads to its subject.
      </p>
      <div className="wizard-row">
        <strong>{root.name}</strong> <span className="hint">the root key, always unique</span>
        <Field id="pattern-of-root-key" label={`Pattern for ${root.name}`}>
          <Input value={root.pattern} placeholder="such as ^VP\d{8}$" spellCheck={false} onChange={(e) => onChange([{ ...root, pattern: e.target.value }, ...others])} />
        </Field>
        <PatternSuggestion field={root.name} pattern={root.pattern} pii={root.pii} value={sampleOf(undefined, root.name)} onUse={(pattern) => onChange([{ ...root, pattern }, ...others])} />
      </div>
      <ul className="wizard-identifiers">{likely.map(row)}</ul>
      {rest.length > 0 && (
        <details className="more-columns" open={rest.some((c) => chosen(c) !== undefined)}>
          <summary>More columns ({rest.length})</summary>
          <ul className="wizard-identifiers">{rest.map(row)}</ul>
        </details>
      )}
    </section>
  );

  function row(c: Candidate) {
    const identifier = chosen(c);
    const label = `${c.location}.${c.field}`;
    return (
      <li key={label}>
        <label>
          <input
            type="checkbox"
            checked={identifier !== undefined}
            onChange={(e) =>
              set(
                e.target.checked
                  ? [...others, { name: freeIdentifierName(c, root.name, others), via: { location: c.location, field: c.field }, unique: c.unique, pii: c.pii, pattern: "" }]
                  : others.filter((i) => i !== identifier),
              )
            }
          />
          Find by {label}
        </label>
        {c.because && <span className="hint">unique: {c.because}</span>}
        {c.pii && !identifier && <span className="hint">personal data: masked if chosen</span>}
        {identifier && (
          <>
            <label>
              <input type="checkbox" checked={identifier.unique} onChange={(e) => edit(c, { unique: e.target.checked })} /> Unique
            </label>
            <label>
              <input type="checkbox" checked={identifier.pii} onChange={(e) => edit(c, { pii: e.target.checked })} /> PII
            </label>
            <Field id={`pattern-of-${c.location}-${c.field}`} label={`Pattern for ${c.field}`}>
              <Input value={identifier.pattern} spellCheck={false} onChange={(e) => edit(c, { pattern: e.target.value })} />
            </Field>
            <PatternSuggestion field={c.field} pattern={identifier.pattern} pii={identifier.pii || c.pii} value={sampleOf(c.location, c.field)} onUse={(pattern) => edit(c, { pattern })} />
          </>
        )}
      </li>
    );
  }
}

interface PatternSuggestionProps {
  field: string;
  pattern: string;
  pii: boolean;
  /** The sample's value, if a lookup found one. */
  value: string | undefined;
  onUse: (pattern: string) => void;
}

/** The pattern the sample's value suggests, used only when the person presses Use; or why there is none. */
function PatternSuggestion({ field, pattern, pii, value, onUse }: PatternSuggestionProps) {
  if (pii) return <p className="hint">PII: no pattern is suggested from its value, and it is masked in every result.</p>;
  if (value === undefined) return null;
  const suggested = suggestPattern(value);
  const typed = pattern.trim();
  if (typed !== "") {
    // A pattern the sample's own value fails would send that subject's lookups elsewhere.
    return patternMatches(typed, value) === false ? (
      <p className="form-error" role="alert">
        The sample's {field}, <code>{value}</code>, does not match this pattern.
      </p>
    ) : (
      <p className="hint">
        Matches the sample's <code>{value}</code>.
      </p>
    );
  }
  if (suggested === undefined) return <p className="hint">No pattern is suggested from the sample's {field}: it does not look like an ID.</p>;
  return (
    <p className="hint">
      Suggested from the sample's <code>{value}</code>: <code>{suggested}</code>{" "}
      <Button variant="outline" size="sm" type="button" aria-label={`Use ${suggested} as the pattern for ${field}`} onClick={() => onUse(suggested)}>
        Use
      </Button>
    </p>
  );
}

/** 0: unique; 1: named like an identifier (card_id, employee_no); 2: anything else. */
export function rank(c: { field: string; unique: boolean }): number {
  if (c.unique) return 0;
  return /(^|_)(id|no|number|code|ref|key)$/i.test(c.field) ? 1 : 2;
}
