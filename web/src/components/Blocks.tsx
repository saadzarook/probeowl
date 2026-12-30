// Author: @SaadZarook
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import type { Entity, ParsedRule, Run } from "../api/client";
import { useCheckRule, useFormatRule, useParsedRules } from "../api/useRules";
import { MAX_TITLE, addItem, canTitle, moveItem, readRules, removeItem, replaceRule, setTitle, type RuleGroup, type RuleRef } from "../blocks/probeRules";
import { commonValues, seenValues } from "../blocks/seenValues";
import { partsOf, starters, type Part, type Tree } from "../blocks/shapes";
import { Button, Input, Select, cn } from "../ui";

// Blocks (#300): each expectation as a sentence of choices. A block keeps nothing of its own: it
// shows the rule's text in the YAML, read by the backend, and a change to it replaces that text
// and nothing else. A rule nobody touches stays exactly as it was written.

const INLINE = "h-9 w-auto max-w-full";
const AS_TEXT = "text";

/** Where a rule is: its step, and its place there; -1 for the step's condition. */
interface Place {
  group: number;
  index: number;
}

function ruleAt(groups: RuleGroup[] | undefined, place: Place): RuleRef | undefined {
  const group = groups?.[place.group];
  return place.index < 0 ? group?.when : group?.rules[place.index];
}

/** Where the values a field offers were read: the draft's test run, or the entity graph's lookup of the sample. */
export type SeenIn = "test run" | "sample's lookup";

/** The most values shown as buttons beside a field, the most common first; More shows the rest. */
const MOST_CHOSEN = 8;

/** A typed part of a sentence: it changes the rule when the person leaves it or presses Enter. */
function TextPart({ part, disabled, sample, seenIn }: { part: Extract<Part, { kind: "text" }> & { commit: (tree: Tree) => void }; disabled: boolean; sample: Run | undefined; seenIn: SeenIn }) {
  const id = useId();
  // What this field took in the draft's last test run: offered, never required (#301).
  const offered = part.seen ? seenValues(sample, part.seen.location, part.seen.field) : [];
  const [draft, setDraft] = useState(part.value);
  const [seen, setSeen] = useState(part.value);
  const [refused, setRefused] = useState(false);
  // The buttons beside the field: the values most rows held, and the rest behind More.
  const common = part.seen ? commonValues(sample, part.seen.location, part.seen.field) : [];
  const [all, setAll] = useState(false);
  // The rule changed elsewhere: the field follows it (adjusted while rendering, as React advises).
  if (seen !== part.value) {
    setSeen(part.value);
    setDraft(part.value);
    setRefused(false);
  }
  const commitValue = (value: string) => {
    if (value === part.value) return setRefused(false);
    const tree = part.set(value);
    setRefused(tree === undefined);
    if (tree !== undefined) part.commit(tree);
  };
  const commit = () => commitValue(draft);
  // A value seen is chosen by one press: it fills the field and changes the rule (#319).
  const choose = (value: string) => {
    setDraft(value);
    commitValue(value);
  };
  const listed = offered.length > 0 && part.seen?.many !== true;
  const beside = offered.length > 0 && part.seen?.many === true;
  return (
    <>
    <Input
      className={cn(INLINE, part.numeric ? "w-20" : "w-40")}
      aria-label={part.label}
      list={listed ? `${id}-seen` : undefined}
      aria-describedby={beside ? `${id}-seen` : undefined}
      aria-invalid={refused || undefined}
      title={refused ? "Not a value this takes: the rule is unchanged" : undefined}
      inputMode={part.numeric ? "numeric" : undefined}
      value={draft}
      disabled={disabled}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          commit();
        }
      }}
    />
    {listed && (
      <datalist id={`${id}-seen`}>
        {offered.map((value) => (
          <option key={value} value={value} />
        ))}
      </datalist>
    )}
    {listed && (
      <span role="group" aria-label={`Seen in the ${seenIn}`} className="inline-flex min-w-0 flex-wrap items-center gap-1 text-xs text-muted">
        In the {seenIn}:
        {(all ? common : common.slice(0, MOST_CHOSEN)).map((value) => (
          <button key={value} type="button" className="block-seen" disabled={disabled} aria-pressed={value === part.value} onClick={() => choose(value)}>
            {value}
          </button>
        ))}
        {common.length > MOST_CHOSEN && (
          <button type="button" className="block-seen block-seen-more" aria-expanded={all} onClick={() => setAll(!all)}>
            {all ? "Fewer" : "More…"}
          </button>
        )}
      </span>
    )}
    {beside && (
      <span id={`${id}-seen`} className="text-xs text-muted">
        In the {seenIn}: {offered.join(", ")}
      </span>
    )}
    </>
  );
}

/** A rule shown as its text, for one no sentence covers: checked by the parser before it is written. */
function RuleText({ rule, label, disabled, error, onCommit }: { rule: string; label: string; disabled: boolean; error?: string; onCommit: (typed: string) => void }) {
  const id = useId();
  const [draft, setDraft] = useState(rule);
  const [seen, setSeen] = useState(rule);
  if (seen !== rule) {
    setSeen(rule);
    setDraft(rule);
  }
  const commit = () => {
    if (draft.trim() !== "" && draft !== rule) onCommit(draft);
  };
  return (
    <div className="grid min-w-0 flex-1 gap-1">
      <label htmlFor={id} className="text-xs text-muted">
        {label}
      </label>
      <Input
        id={id}
        className="font-mono"
        value={draft}
        disabled={disabled}
        aria-invalid={error !== undefined || undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        spellCheck={false}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            commit();
          }
        }}
      />
      {error && (
        <p id={`${id}-error`} className="m-0 text-xs text-production-text" role="alert">
          {error} The YAML is unchanged.
        </p>
      )}
    </div>
  );
}

/**
 * An expectation's title: its sentence until a person writes their own (#303). It can be changed
 * here, never emptied: a rule written with a title needs one.
 */
function TitleField({ title, sentence, writable, disabled, onTitle }: { title: string | undefined; sentence: string | undefined; writable: boolean; disabled: boolean; onTitle: (title: string) => void }) {
  const id = useId();
  const [draft, setDraft] = useState(title ?? "");
  const [seen, setSeen] = useState(title);
  if (seen !== title) {
    setSeen(title);
    setDraft(title ?? "");
  }
  const commit = () => {
    const typed = draft.trim();
    if (typed === "" || typed === title) return setDraft(title ?? "");
    onTitle(typed);
  };
  const fits = sentence !== undefined && sentence.length <= MAX_TITLE;
  const how = title === undefined ? "None yet: a result leads with the rule." : title === sentence ? "From the sentence: it follows this block." : "Written by a person: kept as it is.";
  return (
    <div className="grid min-w-0 gap-1">
      <label htmlFor={id} className="text-xs text-muted">
        Title, which a result leads with
      </label>
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <Input
          id={id}
          className="h-9 min-w-0 flex-1 basis-56"
          value={draft}
          maxLength={MAX_TITLE}
          placeholder={fits ? sentence : undefined}
          disabled={disabled || !writable}
          aria-describedby={`${id}-how`}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={commit}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              commit();
            }
          }}
        />
        {writable && fits && title !== sentence && (
          <Button variant="outline" size="sm" disabled={disabled} onClick={() => onTitle(sentence)}>
            Use the sentence
          </Button>
        )}
      </div>
      <p id={`${id}-how`} className="m-0 text-xs text-muted">
        {writable ? how : "This rule's title is changed in the YAML."}
      </p>
    </div>
  );
}

interface BlockProps {
  entity: Entity;
  place: Place;
  rule: RuleRef;
  parsed: ParsedRule | undefined;
  loading: boolean;
  failed: string | undefined;
  condition: boolean;
  busy: boolean;
  error: string | undefined;
  /** The draft's last test run on this page, whose rows offer values. */
  sample: Run | undefined;
  seenIn: SeenIn;
  /** Undefined where the YAML doesn't write this step's expectations as a list. */
  moves?: { first: boolean; last: boolean; only: boolean };
  onTree: (place: Place, tree: Tree, condition: boolean) => void;
  onText: (place: Place, typed: string, condition: boolean) => void;
  onTitle: (place: Place, title: string) => void;
  onMove: (place: Place, by: -1 | 1) => void;
  onRemove: (place: Place) => void;
}

function Block({ entity, place, rule, parsed, loading, failed, condition, busy, error, sample, seenIn, moves, onTree, onText, onTitle, onMove, onRemove }: BlockProps) {
  const parts = parsed?.tree ? partsOf(parsed.tree, entity) : undefined;
  const sentence = parsed?.sentence ?? undefined;
  const name = sentence ?? rule.text;
  const onKey = (event: KeyboardEvent<HTMLElement>) => {
    if (!event.altKey || !moves || condition) return;
    if (event.key === "ArrowUp" && !moves.first) {
      event.preventDefault();
      onMove(place, -1);
    } else if (event.key === "ArrowDown" && !moves.last) {
      event.preventDefault();
      onMove(place, 1);
    }
  };
  const Tag = condition ? "div" : "li";
  return (
    <Tag className={cn("block-card", parts === undefined && !loading && "block-card-text")} data-block={`${place.group}:${place.index}`}>
      {/* A group named by its sentence: a screen reader hears the check, then its parts. */}
      <div className="grid min-w-0 gap-3" role="group" aria-label={name} aria-busy={busy || loading} onKeyDown={onKey}>
        {loading && <p className="m-0 text-sm text-muted">Reading the rule…</p>}
        {failed !== undefined && (
          <p className="m-0 text-sm text-production-text" role="alert">
            {failed}
          </p>
        )}
        {parts !== undefined && (
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            {condition && <span className="text-sm text-foreground">Only when</span>}
            {parts.map((part, at) =>
              part.kind === "word" ? (
                <span key={at} className="text-sm text-foreground">
                  {part.text}
                </span>
              ) : part.kind === "select" ? (
                <Select key={at} className={INLINE} aria-label={part.label} value={part.value} disabled={busy} onChange={(e) => onTree(place, part.set(e.target.value), condition)}>
                  {part.options.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </Select>
              ) : (
                <TextPart key={at} part={{ ...part, commit: (tree) => onTree(place, tree, condition) }} disabled={busy} sample={sample} seenIn={seenIn} />
              ),
            )}
          </div>
        )}
        {parts === undefined && !loading && failed === undefined && (
          <RuleText
            rule={rule.text}
            label={parsed?.error ? "This rule can't be read: correct it here or in the YAML." : `No sentence for this ${condition ? "condition" : "rule"}: it stays as text, with the same save checks.`}
            disabled={busy}
            error={error ?? parsed?.error ?? undefined}
            onCommit={(typed) => onText(place, typed, condition)}
          />
        )}
        {parts !== undefined && error !== undefined && (
          <p className="m-0 text-xs text-production-text" role="alert">
            {error} The YAML is unchanged.
          </p>
        )}
        <div className="grid min-w-0 gap-1">
          {sentence !== undefined && <p className="m-0 text-sm font-semibold text-foreground">{sentence}</p>}
          {parts !== undefined && <code className="font-mono text-xs text-muted wrap-anywhere">{rule.text}</code>}
        </div>
        {!condition && !loading && <TitleField title={rule.title} sentence={sentence} writable={canTitle(rule)} disabled={busy} onTitle={(title) => onTitle(place, title)} />}
        {!condition && (
          <div className="flex flex-wrap items-center justify-end gap-2">
            {moves ? (
              <>
                <Button variant="outline" size="sm" data-action="up" disabled={busy || moves.first} aria-label={`Move up: ${name}`} onClick={() => onMove(place, -1)}>
                  Up
                </Button>
                <Button variant="outline" size="sm" data-action="down" disabled={busy || moves.last} aria-label={`Move down: ${name}`} onClick={() => onMove(place, 1)}>
                  Down
                </Button>
                <Button variant="outline" size="sm" disabled={busy || moves.only} disabledReason="A step needs at least one expectation" aria-label={`Remove: ${name}`} onClick={() => onRemove(place)}>
                  Remove
                </Button>
              </>
            ) : (
              <p className="m-0 text-xs text-muted">This step's expectations aren't written as a list: add, move or remove them in the YAML.</p>
            )}
          </div>
        )}
      </div>
    </Tag>
  );
}

/** Add a check to a step: a kind to start from, or a rule typed as text. */
function AddBlock({ entity, group, busy, error, onAdd, onAddText }: { entity: Entity; group: number; busy: boolean; error: string | undefined; onAdd: (group: number, tree: Tree) => void; onAddText: (group: number, typed: string) => void }) {
  const id = useId();
  const kinds = starters(entity);
  const [kind, setKind] = useState(kinds[0]?.id ?? AS_TEXT);
  const [typed, setTyped] = useState("");
  const add = () => {
    if (kind === AS_TEXT) {
      if (typed.trim() !== "") onAddText(group, typed.trim());
      return;
    }
    const chosen = kinds.find((k) => k.id === kind);
    if (chosen) onAdd(group, chosen.tree);
  };
  return (
    <form
      className="flex min-w-0 flex-wrap items-center gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        add();
      }}
    >
      <label htmlFor={id} className="text-sm text-foreground">
        Add a check
      </label>
      <Select id={id} className={INLINE} value={kind} onChange={(e) => setKind(e.target.value)} disabled={busy}>
        {kinds.map((k) => (
          <option key={k.id} value={k.id}>
            {k.label}
          </option>
        ))}
        <option value={AS_TEXT}>Written as text</option>
      </Select>
      {kind === AS_TEXT && <Input className={cn(INLINE, "w-72 font-mono")} aria-label="The rule, as text" value={typed} spellCheck={false} onChange={(e) => setTyped(e.target.value)} disabled={busy} />}
      <Button type="submit" variant="outline" size="sm" disabled={busy || (kind === AS_TEXT && typed.trim() === "")}>
        Add
      </Button>
      {error !== undefined && (
        <p className="m-0 basis-full text-xs text-production-text" role="alert">
          {error} Nothing was added.
        </p>
      )}
    </form>
  );
}

interface BlocksProps {
  application: string;
  entity: Entity | undefined;
  yaml: string;
  onChange: (yaml: string) => void;
  /** The draft's last test run on this page: a block's value field offers what its field took there. */
  sample?: Run | undefined;
  /** Where that run came from. Default: the test run. */
  seenIn?: SeenIn;
}

/** A probe's expectations as blocks, step by step. Every change is a change to the YAML's text. */
export function Blocks({ application, entity, yaml, onChange, sample, seenIn = "test run" }: BlocksProps) {
  const groups = readRules(yaml);
  const flat = (groups ?? []).flatMap((group, g) => [
    ...(group.when ? [{ place: { group: g, index: -1 }, rule: group.when, condition: true }] : []),
    ...group.rules.map((rule, index) => ({ place: { group: g, index }, rule, condition: false })),
  ]);
  const answers = useParsedRules(application, entity?.entity ?? "", flat.map(({ rule, condition }) => ({ text: rule.text, condition })));
  const format = useFormatRule(application, entity?.entity ?? "");
  const check = useCheckRule(application, entity?.entity ?? "");
  // The YAML as it is when an answer comes back: a rule is replaced only if it is still the one asked about.
  const latest = useRef(yaml);
  useEffect(() => {
    latest.current = yaml;
  }, [yaml]);
  const [problem, setProblem] = useState<{ at: string; message: string }>();
  const focus = useRef<{ block: string; action: string }>();
  const list = useRef<HTMLDivElement>(null);
  // A block that moved keeps the focus on its own button, wherever it now is.
  useEffect(() => {
    const wanted = focus.current;
    if (!wanted) return;
    focus.current = undefined;
    const moved = list.current?.querySelector<HTMLElement>(`[data-block="${wanted.block}"] [data-action="${wanted.action}"]:not(:disabled)`);
    (moved ?? list.current?.querySelector<HTMLElement>(`[data-block="${wanted.block}"] [data-action]:not(:disabled)`))?.focus();
  }, [yaml]);

  if (!entity) return <p className="blocks-note">Choose the probe's entity to see its expectations as blocks.</p>;
  if (!groups) {
    return (
      <p className="blocks-note" role="status">
        The YAML can't be read as a probe's expectations yet. Correct it in the YAML tab, and its blocks appear here.
      </p>
    );
  }
  const busy = format.isPending || check.isPending;
  const at = (place: Place) => `${place.group}:${place.index}`;

  /** A sentence as a title, when it fits one. */
  const asTitle = (sentence: string | null | undefined) => (sentence != null && sentence.length <= MAX_TITLE ? sentence : undefined);
  /** Replace the rule at a place, and its title if one is given, if it is still the text the change was made to. */
  const write = (place: Place, was: string, rule: string, title?: string) => {
    const now = ruleAt(readRules(latest.current), place);
    if (now && now.text === was) onChange(replaceRule(latest.current, now, rule, title));
  };
  const onTree = (place: Place, tree: Tree, condition: boolean) => {
    const ref = ruleAt(groups, place);
    if (ref === undefined) return;
    // The title follows the block while it is still the sentence, or there is none; a title a
    // person wrote is kept, whatever the block changes to (#303).
    const sentenceWas = answers[flat.findIndex((f) => at(f.place) === at(place))]?.data?.sentence;
    const follows = !condition && canTitle(ref) && (ref.title === undefined || ref.title === sentenceWas);
    setProblem(undefined);
    format.mutate(
      { tree, condition },
      { onSuccess: (parsed) => write(place, ref.text, parsed.rule, follows ? asTitle(parsed.sentence) : undefined), onError: (error) => setProblem({ at: at(place), message: error.message }) },
    );
  };
  const onTitle = (place: Place, title: string) => {
    const now = ruleAt(readRules(latest.current), place);
    if (now) onChange(setTitle(latest.current, now, title));
  };
  const onText = (place: Place, typed: string, condition: boolean) => {
    const was = ruleAt(groups, place)?.text;
    if (was === undefined) return;
    setProblem(undefined);
    check.mutate(
      { rule: typed, condition },
      {
        // As the person typed it: their spacing is theirs, once the parser has read it.
        onSuccess: (parsed) => (parsed.error ? setProblem({ at: at(place), message: parsed.error }) : write(place, was, typed)),
        onError: (error) => setProblem({ at: at(place), message: error.message }),
      },
    );
  };
  const onMove = (place: Place, by: -1 | 1) => {
    const group = groups[place.group];
    if (!group) return;
    focus.current = { block: at({ group: place.group, index: place.index + by }), action: by < 0 ? "up" : "down" };
    onChange(moveItem(yaml, group, place.index, by));
  };
  const onRemove = (place: Place) => {
    const group = groups[place.group];
    if (group) onChange(removeItem(yaml, group, place.index));
  };
  const added = (group: number, rule: string, title: string | undefined) => {
    const now = readRules(latest.current)?.[group];
    if (now) onChange(addItem(latest.current, now, rule, title));
  };
  const onAdd = (group: number, tree: Tree) => {
    setProblem(undefined);
    format.mutate({ tree, condition: false }, { onSuccess: (parsed) => added(group, parsed.rule, asTitle(parsed.sentence)), onError: (error) => setProblem({ at: `add:${group}`, message: error.message }) });
  };
  const onAddText = (group: number, typed: string) => {
    setProblem(undefined);
    check.mutate(
      { rule: typed, condition: false },
      {
        onSuccess: (parsed) => (parsed.error ? setProblem({ at: `add:${group}`, message: parsed.error }) : added(group, typed, asTitle(parsed.sentence))),
        onError: (error) => setProblem({ at: `add:${group}`, message: error.message }),
      },
    );
  };

  let next = 0;
  return (
    <div className="blocks" ref={list}>
      <p className="blocks-note" role="note">
        {sample && sample.status !== "running"
          ? `Value fields offer what each field held in the ${seenIn} on ${sample.identifier_value}. A masked value is never offered.`
          : "Run the draft in Test run, and a value field offers what its field held there. You can always type a value."}
      </p>
      {groups.map((group, g) => {
        const count = group.rules.length;
        const block = (place: Place, rule: RuleRef, condition: boolean) => {
          const answer = answers[next++];
          return (
            <Block
              key={at(place)}
              entity={entity}
              place={place}
              rule={rule}
              parsed={answer?.data}
              loading={answer?.isPending === true}
              failed={answer?.isError ? answer.error.message : undefined}
              condition={condition}
              busy={busy}
              error={problem?.at === at(place) ? problem.message : undefined}
              sample={sample}
              seenIn={seenIn}
              {...(group.items && !condition ? { moves: { first: place.index === 0, last: place.index === count - 1, only: count === 1 } } : {})}
              onTree={onTree}
              onText={onText}
              onTitle={onTitle}
              onMove={onMove}
              onRemove={onRemove}
            />
          );
        };
        const heading = group.step === undefined ? "Expectations" : `Step ${group.step}`;
        return (
          <section key={g} className="grid min-w-0 gap-3" aria-label={heading}>
            <h2 className="m-0 text-sm font-semibold text-foreground">{heading}</h2>
            {group.when && block({ group: g, index: -1 }, group.when, true)}
            <ul className="m-0 grid min-w-0 list-none gap-3 p-0">{group.rules.map((rule, index) => block({ group: g, index }, rule, false))}</ul>
            {group.items && <AddBlock entity={entity} group={g} busy={busy} error={problem?.at === `add:${g}` ? problem.message : undefined} onAdd={onAdd} onAddText={onAddText} />}
          </section>
        );
      })}
    </div>
  );
}
