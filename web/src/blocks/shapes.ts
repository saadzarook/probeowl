// Author: @SaadZarook
import type { Entity, RuleNode } from "../api/client";

// What a block shows for a rule's tree (#300): words, and the choices between them. Each choice
// gives back a whole new tree, which the backend writes as the rule's text. Nothing here reads or
// writes a rule's text: the one parser and the one formatter are the backend's (#298).

export type Tree = RuleNode;
type Of<K extends Tree["node"]> = Extract<Tree, { node: K }>;
type Binary = Of<"binary">;
type Call = Of<"call">;
type Rows = NonNullable<Call["rows"]>;

export interface Option {
  value: string;
  label: string;
}

/** One part of a block's sentence: a word, or a choice that gives the rule's new tree. */
export type Part =
  | { kind: "word"; text: string }
  | { kind: "select"; label: string; value: string; options: Option[]; set: (value: string) => Tree }
  | { kind: "text"; label: string; value: string; numeric?: boolean; set: (value: string) => Tree | undefined; seen?: Seen };

/** The field a typed value is compared with: its values in a test run are offered for it (#301). */
export interface Seen {
  location: string;
  field: string;
  /** A list of values, separated by commas: the values are shown beside it, not chosen as one. */
  many?: boolean;
}

const word = (text: string): Part => ({ kind: "word", text });
const ref = (...parts: string[]): Of<"ref"> => ({ node: "ref", parts });
const text = (value: string): Of<"string"> => ({ node: "string", value });
const NUMBER = /^\d+(\.\d+)?$/;

const COUNTS: Option[] = [
  { value: "<=", label: "At most" },
  { value: ">=", label: "At least" },
  { value: "==", label: "Exactly" },
  { value: "<", label: "Fewer than" },
  { value: ">", label: "More than" },
];
const COMPARES: Option[] = [
  { value: "==", label: "equals" },
  { value: "!=", label: "differs from" },
  { value: "<", label: "is less than" },
  { value: "<=", label: "is at most" },
  { value: ">", label: "is greater than" },
  { value: ">=", label: "is at least" },
];
const VALUES: Option[] = [
  { value: "==", label: "is" },
  { value: "!=", label: "is not" },
  { value: "<", label: "is less than" },
  { value: "<=", label: "is at most" },
  { value: ">", label: "is greater than" },
  { value: ">=", label: "is at least" },
  { value: "empty", label: "is empty" },
  { value: "filled", label: "is not empty" },
];
const MOMENTS: Option[] = [
  { value: ">", label: "after" },
  { value: "<", label: "before" },
  { value: ">=", label: "at or after" },
  { value: "<=", label: "at or before" },
];
const EACH: Option[] = [
  { value: "all", label: "Every" },
  { value: "any", label: "At least one" },
  { value: "none", label: "No" },
];
type Comparison = "==" | "!=" | "<" | "<=" | ">" | ">=";
const isComparison = (op: string): op is Comparison => COMPARES.some((o) => o.value === op);

/** The entity's locations to choose from, by title; a location not in the entity keeps its name. */
function locations(entity: Entity, current: string): Option[] {
  const known = Object.entries(entity.locations).map(([value, location]) => ({ value, label: location.title || value }));
  return known.some((o) => o.value === current) ? known : [...known, { value: current, label: current }];
}

function fieldsOf(entity: Entity, location: string): string[] {
  const top = entity.locations[location];
  if (top) return top.exposes ?? [];
  for (const parent of Object.values(entity.locations)) {
    const child = parent.each?.[location];
    if (child) return child.exposes ?? [];
  }
  return [];
}

function locationPart(entity: Entity, current: string, set: (location: string) => Tree, label = "Location"): Part {
  return { kind: "select", label, value: current, options: locations(entity, current), set };
}

/** A field: chosen from what the location exposes, or typed when the entity names none. */
function fieldPart(entity: Entity, location: string, current: string, set: (field: string) => Tree, label = "Field"): Part {
  const known = fieldsOf(entity, location);
  const names = known.includes(current) ? known : [...known, current];
  if (names.length < 2) return { kind: "text", label, value: current, set: (value) => (/^[A-Za-z_][A-Za-z0-9_]*$/.test(value) ? set(value) : undefined) };
  return { kind: "select", label, value: current, options: names.map((value) => ({ value, label: value })), set };
}

/** A filter that is one `field == 'value'`, the only kind a block words. */
function simpleWhere(where: Tree | null): { field: string; value: string } | undefined {
  if (where?.node !== "binary" || where.op !== "==" || where.left.node !== "ref" || where.left.parts.length !== 1 || where.right.node !== "string") return undefined;
  return { field: where.left.parts[0] ?? "", value: where.right.value };
}

const whereOf = (field: string, value: string): Binary => ({ node: "binary", op: "==", left: ref(field), right: text(value) });

/** "all rows", or "where <field> is <value>": the parts that choose a location's rows. */
function rowsParts(entity: Entity, rows: Rows, set: (rows: Rows) => Tree): Part[] | undefined {
  const filter = simpleWhere(rows.where);
  if (rows.where !== null && filter === undefined) return undefined;
  const first = fieldsOf(entity, rows.location)[0] ?? "status";
  const which: Part = {
    kind: "select",
    label: "Which rows",
    value: filter ? "where" : "all",
    options: [
      { value: "all", label: "(all of them)" },
      { value: "where", label: "where" },
    ],
    set: (value) => set({ ...rows, where: value === "where" ? whereOf(filter?.field ?? first, filter?.value ?? "") : null }),
  };
  const location = locationPart(entity, rows.location, (name) => set({ ...rows, location: name }));
  if (!filter) return [location, which];
  return [
    location,
    which,
    fieldPart(entity, rows.location, filter.field, (field) => set({ ...rows, where: whereOf(field, filter.value) }), "Field of the rows"),
    word("is"),
    { kind: "text", label: "Value of the rows", value: filter.value, seen: { location: rows.location, field: filter.field }, set: (value) => set({ ...rows, where: whereOf(filter.field, value) }) },
  ];
}

// --- Each shape ------------------------------------------------------------------------------

function countParts(tree: Tree, entity: Entity): Part[] | undefined {
  if (tree.node !== "binary" || tree.left.node !== "call" || tree.left.name !== "count" || tree.right.node !== "number") return undefined;
  const call = tree.left;
  const rows = call.rows;
  if (!rows || rows.field !== null || !COUNTS.some((o) => o.value === tree.op)) return undefined;
  const chosen = rowsParts(entity, rows, (next) => ({ ...tree, left: { ...call, rows: next } }));
  if (!chosen) return undefined;
  return [
    { kind: "select", label: "How many", value: tree.op, options: COUNTS, set: (op) => ({ ...tree, op: op as Comparison }) },
    { kind: "text", label: "Number", numeric: true, value: tree.right.text, set: (value) => (/^\d+$/.test(value) ? { ...tree, right: { node: "number", text: value } } : undefined) },
    word("of"),
    ...chosen,
  ];
}

function existsParts(tree: Tree, entity: Entity): Part[] | undefined {
  const negated = tree.node === "unary" && tree.op === "not";
  const call = negated ? tree.operand : tree;
  if (call.node !== "call" || call.name !== "exists" || !call.rows || call.rows.field !== null) return undefined;
  const wrap = (next: Call, no: boolean): Tree => (no ? { node: "unary", op: "not", operand: next } : next);
  const chosen = rowsParts(entity, call.rows, (rows) => wrap({ ...call, rows }, negated));
  if (!chosen) return undefined;
  return [
    {
      kind: "select",
      label: "There is or is not",
      value: negated ? "no" : "a",
      options: [
        { value: "a", label: "There is one of" },
        { value: "no", label: "There is none of" },
      ],
      set: (value) => wrap(call, value === "no"),
    },
    ...chosen,
  ];
}

/** "<location>'s <field>": the two choices that name one field of one location. */
function owned(entity: Entity, node: Of<"ref">, set: (node: Of<"ref">) => Tree, which: string): Part[] {
  const [location = "", field = ""] = node.parts;
  const firstOf = (name: string) => fieldsOf(entity, name)[0] ?? field;
  return [
    locationPart(entity, location, (name) => set(ref(name, fieldsOf(entity, name).includes(field) ? field : firstOf(name))), `${which} location`),
    fieldPart(entity, location, field, (name) => set(ref(location, name)), `${which} field`),
  ];
}

function compareParts(tree: Tree, entity: Entity): Part[] | undefined {
  if (tree.node !== "binary" || !isComparison(tree.op) || tree.left.node !== "ref" || tree.left.parts.length !== 2) return undefined;
  const left = owned(entity, tree.left, (node) => ({ ...tree, left: node }), "First");
  const right = tree.right;
  if (right.node === "ref" && right.parts.length === 2) {
    return [...left, { kind: "select", label: "Comparison", value: tree.op, options: COMPARES, set: (op) => ({ ...tree, op: op as Comparison }) }, ...owned(entity, right, (node) => ({ ...tree, right: node }), "Second")];
  }
  if (right.node !== "string" && right.node !== "number" && right.node !== "null") return undefined;
  const empty = right.node === "null";
  if (empty && tree.op !== "==" && tree.op !== "!=") return undefined;
  const value = right.node === "string" ? right.value : right.node === "number" ? right.text : "";
  // A value typed where a number was stays a number while it reads as one.
  const literal = (typed: string): Tree => (right.node === "number" && NUMBER.test(typed) ? { node: "number", text: typed } : text(typed));
  const comparison: Part = {
    kind: "select",
    label: "Comparison",
    value: empty ? (tree.op === "==" ? "empty" : "filled") : tree.op,
    options: VALUES,
    set: (op) => {
      if (op === "empty" || op === "filled") return { ...tree, op: op === "empty" ? "==" : "!=", right: { node: "null" } };
      return { ...tree, op: op as Comparison, right: empty ? text("") : right };
    },
  };
  if (empty) return [...left, comparison];
  const [location = "", field = ""] = tree.left.parts;
  return [...left, comparison, { kind: "text", label: "Value", value, seen: { location, field }, set: (typed) => ({ ...tree, right: literal(typed) }) }];
}

function inParts(tree: Tree, entity: Entity): Part[] | undefined {
  const negated = tree.node === "unary" && tree.op === "not";
  const inner = negated ? tree.operand : tree;
  if (inner.node !== "binary" || inner.op !== "in" || inner.left.node !== "ref" || inner.left.parts.length !== 2 || inner.right.node !== "list") return undefined;
  const items = inner.right.items;
  const values: string[] = [];
  for (const item of items) {
    if (item.node === "string" && !item.value.includes(",")) values.push(item.value);
    else if (item.node === "number") values.push(item.text);
    else return undefined;
  }
  const numbers = items.length > 0 && items.every((item) => item.node === "number");
  const wrap = (next: Binary, not: boolean): Tree => (not ? { node: "unary", op: "not", operand: next } : next);
  const listed = (typed: string): Tree | undefined => {
    const each = typed.split(",").map((v) => v.trim()).filter((v) => v !== "");
    if (each.length === 0) return undefined;
    const asNumbers = numbers && each.every((v) => NUMBER.test(v));
    return wrap({ ...inner, right: { node: "list", items: each.map((v): Tree => (asNumbers ? { node: "number", text: v } : text(v))) } }, negated);
  };
  return [
    ...owned(entity, inner.left, (node) => wrap({ ...inner, left: node }, negated), "First"),
    {
      kind: "select",
      label: "One of or none of",
      value: negated ? "not" : "in",
      options: [
        { value: "in", label: "is one of" },
        { value: "not", label: "is none of" },
      ],
      set: (value) => wrap(inner, value === "not"),
    },
    { kind: "text", label: "Values, separated by commas", value: values.join(", "), seen: { location: inner.left.parts[0] ?? "", field: inner.left.parts[1] ?? "", many: true }, set: listed },
  ];
}

function eachParts(tree: Tree, entity: Entity): Part[] | undefined {
  if (tree.node !== "call" || !EACH.some((o) => o.value === tree.name) || !tree.rows || tree.rows.field !== null) return undefined;
  const predicate = tree.predicate;
  if (predicate?.node !== "binary" || !isComparison(predicate.op)) return undefined;
  const rows = tree.rows;
  const chosen = rowsParts(entity, rows, (next) => ({ ...tree, rows: next }));
  if (!chosen) return undefined;
  const start: Part = { kind: "select", label: "How many of the rows", value: tree.name, options: EACH, set: (name) => ({ ...tree, name: name as "all" | "any" | "none" }) };
  const { left, right } = predicate;
  // controller.status == status: a lookup made per row agrees with the row.
  const children = Object.entries(entity.locations[rows.location]?.each ?? {});
  if (predicate.op === "==" && left.node === "ref" && left.parts.length === 2 && right.node === "ref" && right.parts.length === 1 && left.parts[1] === right.parts[0]) {
    const [child = "", field = ""] = left.parts;
    const same = (other: string, name: string): Tree => ({ ...tree, predicate: { ...predicate, left: ref(other, name), right: ref(name) } });
    const others = children.some(([name]) => name === child) ? children : [...children, [child, { title: child }] as const];
    return [
      start,
      ...chosen,
      word("has the same"),
      fieldPart(entity, rows.location, field, (name) => same(child, name)),
      word("on"),
      { kind: "select", label: "Looked up per row", value: child, options: others.map(([value, location]) => ({ value, label: location.title || value })), set: (name) => same(name, field) },
    ];
  }
  if (left.node !== "ref" || left.parts.length !== 1) return undefined;
  const field = left.parts[0] ?? "";
  const named = fieldPart(entity, rows.location, field, (name) => ({ ...tree, predicate: { ...predicate, left: ref(name) } }));
  if (right.node === "call" && right.name === "now" && MOMENTS.some((o) => o.value === predicate.op)) {
    return [start, ...chosen, word("has"), named, { kind: "select", label: "Before or after", value: predicate.op, options: MOMENTS, set: (op) => ({ ...tree, predicate: { ...predicate, op: op as Comparison } }) }, word("now")];
  }
  if (right.node !== "string" && right.node !== "number") return undefined;
  const literal = (typed: string): Tree => (right.node === "number" && NUMBER.test(typed) ? { node: "number", text: typed } : text(typed));
  return [
    start,
    ...chosen,
    word("has"),
    named,
    { kind: "select", label: "Comparison", value: predicate.op, options: VALUES.slice(0, 6), set: (op) => ({ ...tree, predicate: { ...predicate, op: op as Comparison } }) },
    { kind: "text", label: "Value", value: right.node === "string" ? right.value : right.text, seen: { location: rows.location, field }, set: (typed) => ({ ...tree, predicate: { ...predicate, right: literal(typed) } }) },
  ];
}

function uniqueParts(tree: Tree, entity: Entity): Part[] | undefined {
  if (tree.node !== "call" || tree.name !== "unique" || !tree.rows || tree.rows.field === null || tree.rows.where !== null) return undefined;
  const rows = tree.rows;
  const field = rows.field ?? "";
  return [
    word("No two of"),
    locationPart(entity, rows.location, (name) => ({ ...tree, rows: { ...rows, location: name, field: fieldsOf(entity, name).includes(field) ? field : (fieldsOf(entity, name)[0] ?? field) } })),
    word("share"),
    fieldPart(entity, rows.location, field, (name) => ({ ...tree, rows: { ...rows, field: name } })),
  ];
}

function sumsParts(tree: Tree, entity: Entity): Part[] | undefined {
  if (tree.node !== "binary" || tree.op !== "==" || tree.left.node !== "call" || tree.right.node !== "call" || tree.left.name !== "sum" || tree.right.name !== "sum") return undefined;
  const [a, b] = [tree.left, tree.right];
  const [first, second] = [a.rows, b.rows];
  if (!first || !second || first.field === null || first.location !== second.location || first.field !== second.field) return undefined;
  const [one, two] = [simpleWhere(first.where), simpleWhere(second.where)];
  if (!one || !two || one.field !== two.field) return undefined;
  const amount = first.field ?? "";
  // Both sums are of the same field of the same rows: one choice changes both.
  const both = (location: string, field: string, by: string, left: string, right: string): Tree => ({
    ...tree,
    left: { ...a, rows: { location, field, where: whereOf(by, left) } },
    right: { ...b, rows: { location, field, where: whereOf(by, right) } },
  });
  return [
    word("In"),
    locationPart(entity, first.location, (name) => both(name, amount, one.field, one.value, two.value)),
    word("the"),
    fieldPart(entity, first.location, amount, (name) => both(first.location, name, one.field, one.value, two.value), "Field added up"),
    word("of rows where"),
    fieldPart(entity, first.location, one.field, (name) => both(first.location, amount, name, one.value, two.value), "Field of the rows"),
    word("is"),
    { kind: "text", label: "First value", value: one.value, seen: { location: first.location, field: one.field }, set: (value) => both(first.location, amount, one.field, value, two.value) },
    word("adds up to that of rows where it is"),
    { kind: "text", label: "Second value", value: two.value, seen: { location: first.location, field: one.field }, set: (value) => both(first.location, amount, one.field, one.value, value) },
  ];
}

const SHAPES = [countParts, existsParts, inParts, compareParts, eachParts, uniqueParts, sumsParts];

/** The parts of a rule's block, or undefined for a rule only its text can show. */
export function partsOf(tree: Tree, entity: Entity): Part[] | undefined {
  for (const shape of SHAPES) {
    const parts = shape(tree, entity);
    if (parts) return parts;
  }
  return undefined;
}

// --- New blocks ------------------------------------------------------------------------------

/** A kind of check to add, with the tree it starts as; only kinds the entity can fill are offered. */
export interface Starter {
  id: string;
  label: string;
  tree: Tree;
}

/** The checks a person can add to this entity's probe, each starting from its first location. */
export function starters(entity: Entity): Starter[] {
  const names = Object.keys(entity.locations);
  const first = names[0];
  if (first === undefined) return [];
  const rows = (location: string, field: string | null = null): Rows => ({ location, field, where: null });
  const count: Tree = { node: "binary", op: ">=", left: { node: "call", name: "count", rows: rows(first), predicate: null }, right: { node: "number", text: "1" } };
  const found: Starter[] = [
    { id: "count", label: "How many rows there are", tree: count },
    { id: "exists", label: "There is a row, or none", tree: { node: "call", name: "exists", rows: rows(first), predicate: null } },
  ];
  const withFields = names.filter((name) => fieldsOf(entity, name).length > 0);
  const [one, other] = [withFields[0], withFields[1] ?? withFields[0]];
  if (one !== undefined && other !== undefined) {
    const [a, b] = [fieldsOf(entity, one)[0] ?? "", fieldsOf(entity, other)[0] ?? ""];
    found.push(
      { id: "compare", label: "Two fields compared", tree: { node: "binary", op: "==", left: ref(one, a), right: ref(other, b) } },
      { id: "value", label: "A field compared with a value", tree: { node: "binary", op: "==", left: ref(one, a), right: text("") } },
      { id: "in", label: "A field is one of a few values", tree: { node: "binary", op: "in", left: ref(one, a), right: { node: "list", items: [text("")] } } },
      { id: "unique", label: "No two rows share a value", tree: { node: "call", name: "unique", rows: rows(one, a), predicate: null } },
    );
  }
  return found;
}
