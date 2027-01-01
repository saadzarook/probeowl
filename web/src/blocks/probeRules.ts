// Author: @SaadZarook
import { isMap, isScalar, isSeq, parseDocument, stringify, type Node, type Scalar, type YAMLMap, type YAMLSeq } from "yaml";

// A probe's expectations and conditions, found in its YAML with where each one's text is (#30).
// A block is a view of that text: changing a block replaces those characters and no others, so a
// rule nobody touched keeps its spacing, its quotes and its comments, and a save's diff shows
// only what a person changed.

/** One rule in the YAML: an expectation, or a step's condition. */
export interface RuleRef {
  /** The rule's text, as YAML reads it: a folded scalar's lines joined. */
  text: string;
  /** Its title, when it is written with one. */
  title?: string;
  /** Where the rule's own text is in the file: only this is replaced when its block changes. */
  range: [number, number];
  /** Inside [a, b]: there a rule is always written in double quotes. */
  flow: boolean;
  /** Where its title's text is, when it has one: replaced when the title changes. */
  titleRange?: [number, number];
  /**
   * For a rule written with no title, the column a "rule:" and a "title:" would start at if it
   * were given one. Undefined where that can't be written without touching other lines: inside
   * [a, b], a rule folded over several lines, a condition.
   */
  titleColumn?: number;
  /** A lone `expect: rule`, whose rule and title go on lines of their own beneath it. */
  lone?: boolean;
}

/** A step's expectations, with its condition if it has one. */
export interface RuleGroup {
  /** "Step 2", or undefined for a probe written with a top-level expect. */
  step?: number;
  when?: RuleRef;
  rules: RuleRef[];
  /**
   * Each expectation's own lines, [start, end), when they are a block list ("- rule" under one
   * another): what moving, removing and adding work on. Undefined for a single expectation or a
   * list written [a, b], which are changed in the YAML itself.
   */
  items?: [number, number][];
  /** The indentation a new item of the list is written with. */
  indent?: string;
}

const lineStart = (text: string, at: number) => text.lastIndexOf("\n", at - 1) + 1;

function scalarRef(node: Node | null | undefined, flow: boolean): RuleRef | undefined {
  if (!isScalar(node) || typeof node.value !== "string" || !node.range) return undefined;
  return { text: node.value, range: [node.range[0], node.range[1]], flow };
}

/**
 * One expectation: a rule alone, or a rule with its title. keyColumn: for a lone `expect: rule`,
 * the column of that key, so a rule and a title can be written beneath it.
 */
function itemRef(text: string, node: unknown, flow: boolean, keyColumn?: number): RuleRef | undefined {
  if (isScalar(node)) {
    const ref = scalarRef(node, flow);
    if (!ref || flow) return ref;
    // One line of its own, written plainly or in quotes: the only kind a title is added beside.
    const written = text.slice(ref.range[0], ref.range[1]);
    if (written.includes("\n") || /^[>|]/.test(written)) return ref;
    if (keyColumn !== undefined) return { ...ref, titleColumn: keyColumn + 2, lone: true };
    return { ...ref, titleColumn: ref.range[0] - lineStart(text, ref.range[0]) };
  }
  if (!isMap(node)) return undefined;
  const inFlow = flow || node.flow === true;
  const ref = scalarRef(node.get("rule", true) as Scalar | undefined, inFlow);
  const title = node.get("title", true);
  if (!ref || !isScalar(title) || typeof title.value !== "string" || !title.range) return ref;
  return { ...ref, title: title.value, titleRange: [title.range[0], title.range[1]] };
}

function groupOf(text: string, expect: unknown, when: unknown, step: number | undefined, keyColumn?: number): RuleGroup | undefined {
  const base = { ...(step === undefined ? {} : { step }), ...(when === undefined ? {} : { when: scalarRef(when as Scalar, false) }) };
  if (!isSeq(expect)) {
    const only = itemRef(text, expect, false, keyColumn);
    return only ? { ...base, rules: [only] } : undefined;
  }
  const seq: YAMLSeq = expect;
  const rules = seq.items.map((item) => itemRef(text, item, seq.flow === true));
  if (rules.some((rule) => rule === undefined)) return undefined;
  const found = rules as RuleRef[];
  if (seq.flow === true || found.length === 0 || !seq.range) return { ...base, rules: found };
  // Each item's lines run from its dash's line to the next item's, and the last to the list's end.
  const starts = seq.items.map((item) => lineStart(text, (item as Node).range?.[0] ?? 0));
  const dashes = starts.every((start, i) => /^[ \t]*- /.test(text.slice(start)) && (i === 0 || start > (starts[i - 1] ?? 0)));
  if (!dashes) return { ...base, rules: found };
  const end = Math.max(seq.range[1], starts[starts.length - 1] ?? 0);
  const last = text.indexOf("\n", end - 1);
  const listEnd = text.slice(end - 1, end) === "\n" ? end : last === -1 ? text.length : last + 1;
  const items = starts.map((start, i): [number, number] => [start, starts[i + 1] ?? listEnd]);
  const indent = /^[ \t]*/.exec(text.slice(starts[0]))?.[0] ?? "";
  return { ...base, rules: found, items, indent };
}

/** The probe's rules, step by step; undefined while the YAML can't be read or has none. */
export function readRules(text: string): RuleGroup[] | undefined {
  const doc = parseDocument(text);
  if (doc.errors.length > 0 || !isMap(doc.contents)) return undefined;
  const root: YAMLMap = doc.contents;
  const steps = root.get("steps");
  const groups: (RuleGroup | undefined)[] = isSeq(steps)
    ? steps.items.map((step, i) => (isMap(step) ? groupOf(text, step.get("expect", true), step.get("when", true), i + 1, keyColumnOf(text, step)) : undefined))
    : [groupOf(text, root.get("expect", true), undefined, undefined, keyColumnOf(text, root))];
  if (groups.length === 0 || groups.some((group) => group === undefined)) return undefined;
  return groups as RuleGroup[];
}

/** The column a map's `expect` key starts at. */
function keyColumnOf(text: string, map: YAMLMap): number | undefined {
  const pair = map.items.find((item) => isScalar(item.key) && item.key.value === "expect");
  const start = pair && isScalar(pair.key) ? pair.key.range?.[0] : undefined;
  return start === undefined ? undefined : start - lineStart(text, start);
}

/** A rule as YAML writes it on one line, quoted only where YAML needs it. */
function written(rule: string, flow: boolean): string {
  if (flow) return JSON.stringify(rule);
  const plain = stringify(rule, { lineWidth: 0 }).trimEnd();
  return plain.includes("\n") ? JSON.stringify(rule) : plain;
}

/** The longest title an expectation takes, as the contract has it. */
export const MAX_TITLE = 120;

/** Whether this rule's title can be written or changed from its block. */
export function canTitle(ref: RuleRef): boolean {
  return ref.titleRange !== undefined || ref.titleColumn !== undefined;
}

/**
 * A rule written alone, given a title: "rule:" before its text and the title on a line of its
 * own after that line, so a comment at the end of the rule's line stays beside the rule.
 */
function titled(text: string, ref: RuleRef, rule: string, title: string): string {
  const pad = " ".repeat(ref.titleColumn ?? 0);
  const end = ref.range[1];
  let start = ref.range[0];
  const lineEnd = text.indexOf("\n", end) === -1 ? text.length : text.indexOf("\n", end);
  // A lone `expect: rule` moves beneath its key: the space after the colon goes with it.
  while (ref.lone && text[start - 1] === " ") start -= 1;
  const before = ref.lone ? `\n${pad}rule: ` : "rule: ";
  return text.slice(0, start) + before + rule + text.slice(end, lineEnd) + `\n${pad}title: ${written(title, false)}` + text.slice(lineEnd);
}

/**
 * The YAML with one rule's text replaced, and nothing else touched. With a title: that too, in
 * the same change. A rule written alone becomes a rule with its title, on two lines of its own.
 */
export function replaceRule(text: string, ref: RuleRef, rule: string, title?: string): string {
  const [start, end] = ref.range;
  // A folded scalar's range takes its last line break with it: that stays in the file.
  const kept = text.slice(start, end).endsWith("\n") ? "\n" : "";
  if (title !== undefined && ref.titleRange === undefined && ref.titleColumn !== undefined) return titled(text, ref, written(rule, false), title);
  const edits: { range: [number, number]; text: string }[] = [{ range: ref.range, text: written(rule, ref.flow) + kept }];
  if (title !== undefined && ref.titleRange) edits.push({ range: ref.titleRange, text: written(title, ref.flow) });
  // From the end of the file back, so each range is still where it was read.
  return edits.sort((a, b) => b.range[0] - a.range[0]).reduce((now, edit) => now.slice(0, edit.range[0]) + edit.text + now.slice(edit.range[1]), text);
}

/** The YAML with one rule's title set, its rule left exactly as it is written. */
export function setTitle(text: string, ref: RuleRef, title: string): string {
  if (ref.titleRange) return text.slice(0, ref.titleRange[0]) + written(title, ref.flow) + text.slice(ref.titleRange[1]);
  if (ref.titleColumn === undefined) return text;
  return titled(text, ref, text.slice(ref.range[0], ref.range[1]), title);
}

/** The YAML with a list's item moved one place up (-1) or down (1). */
export function moveItem(text: string, group: RuleGroup, index: number, by: -1 | 1): string {
  const a = group.items?.[Math.min(index, index + by)];
  const b = group.items?.[Math.max(index, index + by)];
  if (!a || !b) return text;
  let [first, second] = [text.slice(a[0], a[1]), text.slice(b[0], b[1])];
  // The file's last line may have no line break: the item that moves up from there gets one.
  if (!second.endsWith("\n")) [first, second] = [first.replace(/\n$/, ""), `${second}\n`];
  return text.slice(0, a[0]) + second + first + text.slice(b[1]);
}

/** The YAML with a list's item removed; unchanged when it is the only one, which a step needs. */
export function removeItem(text: string, group: RuleGroup, index: number): string {
  const item = group.items?.[index];
  if (!item || (group.items?.length ?? 0) < 2) return text;
  return text.slice(0, item[0]) + text.slice(item[1]);
}

/** The YAML with a rule added at the end of a list, with its title when it is given one. */
export function addItem(text: string, group: RuleGroup, rule: string, title?: string): string {
  const last = group.items?.[group.items.length - 1];
  if (!last) return text;
  const indent = group.indent ?? "";
  const line = title === undefined ? `${indent}- ${written(rule, false)}\n` : `${indent}- rule: ${written(rule, false)}\n${indent}  title: ${written(title, false)}\n`;
  const before = text.slice(0, last[1]);
  return before + (before.endsWith("\n") ? "" : "\n") + line + text.slice(last[1]);
}
