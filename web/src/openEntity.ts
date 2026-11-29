// Author: @SaadZarook
import { Document, isMap, isScalar, isSeq, Pair, parseDocument, Scalar, stringify, visit, YAMLMap, type YAMLSeq } from "yaml";
import { entityTitle, identifierDocument, locationDocument, type DraftColumn, type DraftIdentifier, type DraftLocation, type EntityDraft } from "./entityDraft";
import { tableOf, type ImportedTable } from "./followKeys";

// Open an existing entity in the graph (#167). Its YAML is read into the graph's draft, and saving
// writes back only what changed in the graph, into the file as it was: comments, keys the graph
// doesn't manage (compare, mask, fallback, healthy_sample...) and every untouched location stay as
// written. A location whose lookup the graph can't edit is kept, drawn and looked up as written.

/** The keys of a location the graph writes; any other key of one it changes is left as it was. */
const LOCATION_KEYS = ["title", "using", "key_from", "lookup", "cardinality", "max_rows", "max_fanout", "exposes", "pii"] as const;
/** The same for an identifier. */
const IDENTIFIER_KEYS = ["pattern", "via", "unique", "pii"] as const;

type Node = Record<string, unknown>;

const text = (value: unknown): string | undefined => (typeof value === "string" ? value : undefined);
const texts = (value: unknown): string[] => (Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : []);
const record = (value: unknown): Node => (value !== null && typeof value === "object" && !Array.isArray(value) ? (value as Node) : {});

/** A lookup the graph writes: SELECT columns FROM table WHERE column = :parameter, on one line or several. */
const SQL = /^SELECT\s+(.+?)\s+FROM\s+([A-Za-z_][\w.]*)\s+WHERE\s+([A-Za-z_]\w*)\s*=\s*:([a-z][a-z0-9_]*)$/is;
const COLUMN = /^([A-Za-z_]\w*)(?:\s+AS\s+([A-Za-z_]\w*))?$/i;
const REST = /^GET\s+(\/[^\s{}]*?)\/\{\{([a-z][a-z0-9_]*)\}\}$/;

/** The entity's YAML as the graph's draft. Throws if the text is not an entity, which its file always is once loaded. */
export function openEntity(yamlText: string, tables: ImportedTable[], restConnectors: readonly string[]): EntityDraft {
  const doc = record(parseDocument(yamlText).toJS());
  const entity = text(doc["entity"]);
  const rootKey = text(doc["root_key"]);
  if (entity === undefined || rootKey === undefined) throw new Error("This file is not an entity: it has no entity or root_key.");
  const locations: DraftLocation[] = [];
  for (const [name, value] of Object.entries(record(doc["locations"]))) {
    const node = record(value);
    locations.push(readLocation(name, node, undefined, rootKey, tables, restConnectors));
    for (const [child, fanOut] of Object.entries(record(node["each"]))) {
      locations.push(readLocation(child, record(fanOut), name, rootKey, tables, restConnectors));
    }
  }
  const identifiers = Object.entries(record(doc["identifiers"])).map(([name, value]): DraftIdentifier => {
    const node = record(value);
    const via = text(node["via"])?.split(".");
    return {
      name,
      ...(via?.length === 2 && via[0] && via[1] ? { via: { location: via[0], field: via[1] } } : {}),
      unique: node["unique"] === true,
      pii: node["pii"] === true,
      pattern: text(node["pattern"]) ?? "",
    };
  });
  return { entity, title: text(doc["title"]) ?? "", owner: text(doc["owner"]) ?? "", rootKey, locations, identifiers };
}

function readLocation(name: string, node: Node, parent: string | undefined, rootKey: string, tables: ImportedTable[], restConnectors: readonly string[]): DraftLocation {
  const connector = text(node["using"]) ?? "";
  const lookup = (text(node["lookup"]) ?? "").trim().replace(/\s+/g, " ");
  const exposes = texts(node["exposes"]);
  const pii = new Set(texts(node["pii"]));
  const keyFromText = text(node["key_from"])?.split(".");
  const keyFrom = keyFromText?.length === 2 && keyFromText[0] && keyFromText[1] ? { location: keyFromText[0], field: keyFromText[1] } : undefined;
  const cardinality = node["cardinality"] === "many" ? "many" : "one";
  const maxRows = typeof node["max_rows"] === "number" ? node["max_rows"] : undefined;
  const maxFanout = typeof node["max_fanout"] === "number" ? node["max_fanout"] : undefined;
  const base = {
    name,
    title: text(node["title"]) ?? "",
    connector,
    cardinality,
    ...(maxRows !== undefined && parent === undefined ? { maxRows } : {}),
    ...(parent !== undefined ? { maxFanout: maxFanout ?? 10 } : {}),
  } as const;
  const exposed = (fields: string[]): DraftColumn[] => fields.map((f) => ({ column: f, field: f, selected: true, pii: pii.has(f) }));
  const kept = (why: string, table = ""): DraftLocation => ({
    ...base,
    table,
    keyColumn: "",
    ...(keyFrom ? { keyFrom } : {}),
    columns: exposed(exposes),
    kept: why,
  });
  if (node["cardinality"] === "optional") return kept("its cardinality is optional, which the graph doesn't set");

  const rest = REST.exec(lookup);
  if (restConnectors.includes(connector)) {
    if (!rest?.[1] || !rest[2]) return kept("its REST lookup isn't a path with the key as its last segment");
    const key = parent ? { location: parent, field: rest[2] } : keyFrom;
    if (!parent && (keyFrom ? keyFrom.field : rootKey) !== rest[2]) return kept("its lookup takes a parameter other than its key");
    return { ...base, table: "", keyColumn: "", path: rest[1], ...(key ? { keyFrom: key } : {}), columns: exposed(exposes) };
  }

  const sql = SQL.exec(lookup);
  if (!sql?.[1] || !sql[2] || !sql[3] || !sql[4]) return kept("its lookup is more than one table filtered by one key, such as a join or a time window");
  const [, list, table, keyColumn, parameter] = sql;
  if (parent === undefined && (keyFrom ? keyFrom.field : rootKey) !== parameter) return kept("its lookup takes a parameter other than its key", table);
  const selected: DraftColumn[] = [];
  for (const item of list.split(",")) {
    const column = COLUMN.exec(item.trim());
    if (!column?.[1]) return kept("it selects an expression, not only columns", table);
    const field = column[2] ?? column[1];
    selected.push({ column: column[1], field, selected: true, pii: pii.has(field) });
  }
  // The graph writes exposes as the columns it selects, PII ones masked. No exposes, or one that
  // leaves out only PII fields, says the same; any other difference is kept as written.
  const fields = selected.map((c) => c.field);
  const hidden = fields.filter((f) => !exposes.includes(f));
  if (exposes.length > 0 && (exposes.some((f) => !fields.includes(f)) || hidden.some((f) => !pii.has(f)))) {
    return kept("it exposes other fields than it selects", table);
  }
  const draft: DraftLocation = { ...base, table, keyColumn, ...(parent ? { keyFrom: { location: parent, field: parameter } } : keyFrom ? { keyFrom } : {}), columns: [] };
  // The table's other columns, offered to select, when its schema is imported here.
  const others = (tableOf(draft, tables)?.columns ?? []).filter((c) => !selected.some((s) => s.column.toLowerCase() === c.toLowerCase()));
  return { ...draft, columns: [...selected, ...others.map((c) => ({ column: c, field: c, selected: false, pii: false }))] };
}

/** Where a location is in the file: under locations, or under its parent's each. */
function pathOf(location: DraftLocation): string[] {
  return location.maxFanout !== undefined && location.keyFrom ? ["locations", location.keyFrom.location, "each", location.name] : ["locations", location.name];
}

/** A location as the graph writes it, without its fan-outs, which are written in their own place. */
function written(location: DraftLocation, draft: EntityDraft): Node {
  const document = locationDocument(location, draft.rootKey, draft.locations);
  delete document["each"];
  return document;
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** Set the keys the graph manages to these, leaving every other key of the node as it was. */
function setKeys(doc: Document, path: string[], node: Node, keys: readonly string[]): void {
  for (const key of keys) {
    const was = doc.getIn([...path, key], true);
    if (!(key in node)) doc.deleteIn([...path, key]);
    else if (!equivalent(toJS(was), node[key])) {
      const value = nodeFor(doc, node[key]);
      // A lookup written as a block stays one, in the same style, with its new text.
      if (isScalar(was) && isScalar(value) && (was.type === Scalar.BLOCK_LITERAL || was.type === Scalar.BLOCK_FOLDED)) value.type = was.type;
      doc.setIn([...path, key], value);
    }
  }
}

/** Equal, or the same text but for its line breaks and spaces: a lookup folded over several lines. */
function equivalent(a: unknown, b: unknown): boolean {
  if (typeof a === "string" && typeof b === "string") return a.replace(/\s+/g, " ").trim() === b.replace(/\s+/g, " ").trim();
  return same(a, b);
}

/** A value as the examples write it: lists in brackets, and an identifier's map on one line. */
function nodeFor(doc: Document, value: unknown, flowMap = false): unknown {
  const node = doc.createNode(value);
  visit(node, { Seq: (_, seq) => void (seq.flow = true) });
  if (flowMap && isMap(node)) node.flow = true;
  return node;
}

/**
 * The file with what changed between the draft as opened and as edited, and nothing else: the
 * locations and identifiers the graph changed, added or removed, its title and owner.
 */
export function editedYaml(original: string, before: EntityDraft, after: EntityDraft): string {
  const doc = parseDocument(original);
  if (before.title !== after.title) doc.set("title", entityTitle(after));
  if (before.owner !== after.owner) doc.set("owner", after.owner);

  for (const old of before.identifiers) {
    if (!after.identifiers.some((i) => i.name === old.name)) doc.deleteIn(["identifiers", old.name]);
  }
  for (const identifier of after.identifiers) {
    const old = before.identifiers.find((i) => i.name === identifier.name);
    const node = identifierDocument(identifier);
    if (old === undefined) doc.setIn(["identifiers", identifier.name], nodeFor(doc, node, true));
    else if (!same(identifierDocument(old), node)) setKeys(doc, ["identifiers", identifier.name], node, IDENTIFIER_KEYS);
  }

  // Gone, or moved (a location that became a fan-out, or stopped being one): out of its old place.
  for (const old of before.locations) {
    const now = after.locations.find((l) => l.name === old.name);
    if (now === undefined || !same(pathOf(now), pathOf(old))) doc.deleteIn(pathOf(old));
  }
  // Parents first, so that a new fan-out's parent is there to hold it.
  const ordered = [...after.locations].sort((a, b) => pathOf(a).length - pathOf(b).length);
  for (const location of ordered) {
    if (location.kept !== undefined) continue; // as written, always
    const old = before.locations.find((l) => l.name === location.name);
    const node = written(location, after);
    if (old === undefined || !same(pathOf(old), pathOf(location))) doc.setIn(pathOf(location), nodeFor(doc, node));
    else if (!same(written(old, before), node)) setKeys(doc, pathOf(location), node, LOCATION_KEYS);
  }
  // A location whose last fan-out went has no each left.
  for (const location of before.locations) {
    const each = doc.getIn(["locations", location.name, "each"]);
    if (isMap(each) && each.items.length === 0) doc.deleteIn(["locations", location.name, "each"]);
  }
  return spliced(original, doc);
}

/** A place in the text and what goes there, applied from the end so earlier places don't move. */
interface Splice {
  start: number;
  end: number;
  text: string;
}

/**
 * The original text with only the parts that differ in the edited document replaced: the title,
 * the owner, and each identifier or location that changed, came or went. A whole document written
 * back would reformat every line (flow lists, folded lookups); this leaves the rest byte for byte.
 */
function spliced(original: string, edited: Document): string {
  const doc = parseDocument(original);
  const splices: Splice[] = [];
  for (const key of ["title", "owner"]) {
    const was = doc.get(key, true);
    const now = edited.get(key);
    if (isScalar(was) && was.range && was.value !== now) {
      splices.push({ start: was.range[0], end: was.range[1], text: stringify(now, { lineWidth: 0 }).trimEnd() });
    }
  }
  for (const section of ["identifiers", "locations"]) {
    const was = doc.get(section, true);
    const now = edited.get(section, true);
    if (!isMap(was) || !isMap(now)) {
      // Not a map in the file as it was: nothing to splice into, so the section is written whole.
      if (!same(doc.toJS()[section], edited.toJS()[section])) return edited.toString({ lineWidth: 0 });
      continue;
    }
    splices.push(...mapSplices(original, was, now, section === "locations"));
  }
  const eol = original.includes("\r\n") ? "\r\n" : "\n";
  let text = original;
  for (const s of splices.sort((a, b) => b.start - a.start)) text = text.slice(0, s.start) + s.text.replace(/\r?\n/g, eol) + text.slice(s.end);
  return text;
}

const keyOf = (pair: Pair): string => String(isScalar(pair.key) ? pair.key.value : pair.key);

/**
 * The splices that turn one map into the other: an item gone is cut, a new one goes after the last,
 * and a changed one is replaced, or, when both are block maps, changed inside, key by key.
 */
function mapSplices(original: string, was: YAMLMap, now: YAMLMap, blankBetween: boolean): Splice[] {
  const splices: Splice[] = [];
  const before = new Map(was.items.map((p) => [keyOf(p), p] as const));
  for (const pair of was.items) {
    const name = keyOf(pair);
    const changed = now.items.find((p) => keyOf(p) === name);
    const range = pairRange(original, pair);
    if (range === undefined) continue;
    if (changed === undefined) {
      splices.push({ ...withLineBefore(original, range), text: "" });
    } else if (!same(toJS(pair.value), toJS(changed.value)) || pairText(changed, 0, original) !== pairText(pair, 0, original)) {
      if (isMap(pair.value) && isMap(changed.value) && !pair.value.flow) {
        splices.push(...mapSplices(original, pair.value, changed.value, false));
      } else {
        splices.push({ start: range.start, end: range.valueEnd, text: pairText(changed, range.indent, original) });
      }
    }
  }
  const last = was.items.at(-1);
  const end = last ? pairRange(original, last) : undefined;
  if (end !== undefined) {
    const added = now.items.filter((p) => !before.has(keyOf(p)));
    const text = added.map((p) => `\n${blankBetween ? "\n" : ""}${pairText(p, end.indent, original)}`).join("");
    if (text) splices.push({ start: end.valueEnd, end: end.valueEnd, text });
  }
  return splices;
}

const toJS = (node: unknown): unknown => (node !== null && typeof node === "object" && "toJSON" in node && typeof node.toJSON === "function" ? (node.toJSON as () => unknown)() : node);

/** Where a map's item is in the text: from the start of its key's line to the end of its value. */
function pairRange(original: string, pair: Pair): { start: number; valueEnd: number; indent: number } | undefined {
  const key = isScalar(pair.key) ? pair.key.range : undefined;
  const value = pair.value !== null && typeof pair.value === "object" && "range" in pair.value ? (pair.value.range as [number, number, number] | undefined) : undefined;
  if (!key || !value) return undefined;
  const start = original.lastIndexOf("\n", key[0] - 1) + 1;
  // The value's end, without the line break or blank lines that follow it.
  let valueEnd = value[1];
  while (valueEnd > key[0] && /\s/.test(original.charAt(valueEnd - 1))) valueEnd -= 1;
  return { start, valueEnd, indent: key[0] - start };
}

/** A removed item's lines, with the blank line before it, so that no two blank lines are left. */
function withLineBefore(original: string, range: { start: number; valueEnd: number }): { start: number; end: number } {
  const lineEnd = original.indexOf("\n", range.valueEnd);
  const end = lineEnd === -1 ? original.length : lineEnd + 1;
  const blankBefore = /\r?\n\r?\n$/.exec(original.slice(0, range.start));
  return { start: blankBefore ? range.start - blankBefore[0].length + blankBefore[0].indexOf("\n") + 1 : range.start, end };
}

/** The widest a line of a lookup the graph writes gets before it becomes a block. */
const LINE_WIDTH = 100;
/** The keys whose values are queries, written as a block when longer than a line. */
const QUERY_KEYS = new Set(["lookup", "fallback"]);
const PLACEHOLDER = (i: number) => `PROBEOWL_VALUE_${i}`;

/**
 * One item as its own text at this indent: its comments inside, never the ones before it. A value
 * read from the file is written as it was there, line breaks and block style included; a query the
 * graph wrote that doesn't fit on a line is written as a block, never collapsed onto one.
 */
function pairText(pair: Pair, indent: number, original: string): string {
  const piece = new Document(new YAMLMap());
  const copy = new Pair(isScalar(pair.key) ? new Scalar(pair.key.value) : pair.key, isNodeLike(pair.value) ? pair.value.clone() : pair.value);
  (piece.contents as YAMLMap).items.push(copy);
  // Values with their own text are swapped for placeholders, and their text put back after.
  const values: ((indent: number) => string)[] = [];
  visit(piece, {
    Pair: (_, item) => {
      const value = item.value;
      if (!isScalar(item.key) || !(isScalar(value) || ((isMap(value) || isSeq(value)) && value.flow))) return;
      const own = valueText(original, item, value);
      if (own === undefined) return;
      values.push(own);
      item.value = new Scalar(PLACEHOLDER(values.length - 1));
      return visit.SKIP;
    },
  });
  const pad = " ".repeat(indent);
  return piece
    .toString({ lineWidth: 0 })
    // As the examples write them: { a: 1 } for a map, but [a, b] for a list.
    .replace(/: \[ ([^[\]\n]*) \]$/gm, ": [$1]")
    .replace(/^( *)(.*: )PROBEOWL_VALUE_(\d+)$/gm, (_, lead: string, key: string, i: string) => `${lead}${key}${values[Number(i)]?.(lead.length) ?? ""}`)
    .trimEnd()
    .split("\n")
    .map((line, i) => (i === 0 || line === "" ? `${pad}${line}`.trimEnd() : `${pad}${line}`))
    .join("\n");
}

const isNodeLike = (value: unknown): value is Scalar | YAMLMap => isScalar(value) || isMap(value) || isSeq(value);

/**
 * A value's own text, given the indent of its key: as written in the file, when it was read from
 * it, or as a block, when it is a query the graph wrote that doesn't fit on one line. Otherwise
 * undefined, and the value is written as YAML writes it.
 */
function valueText(original: string, pair: Pair, value: Scalar | YAMLMap | YAMLSeq): ((indent: number) => string) | undefined {
  const key = isScalar(pair.key) ? pair.key : undefined;
  // A node keeps its place in the file when changed inside, such as an identifier's flow map: only
  // one that is still as it was there is written from there.
  if (value.range && key?.range && same(toJS(value), toJS(nodesOf(original).get(value.range[0])))) {
    // Read from the file: the same text, its lines moved to the new indent.
    let end = value.range[1];
    while (end > value.range[0] && /\s/.test(original.charAt(end - 1))) end -= 1;
    const source = original.slice(value.range[0], end).replace(/\r\n/g, "\n");
    const was = key.range[0] - (original.lastIndexOf("\n", key.range[0] - 1) + 1);
    return (indent) => source.split("\n").map((line, i) => (i === 0 || line.trim() === "" ? line : reindent(line, indent - was))).join("\n");
  }
  if (!isScalar(value) || typeof value.value !== "string" || !QUERY_KEYS.has(String(key?.value))) return undefined;
  const query = value.value.trim();
  const block = value.type === Scalar.BLOCK_LITERAL || value.type === Scalar.BLOCK_FOLDED;
  return (indent) => {
    if (!block && !query.includes("\n") && indent + String(key?.value).length + 2 + query.length <= LINE_WIDTH) return query;
    const inner = " ".repeat(indent + 2);
    const header = value.type === Scalar.BLOCK_LITERAL ? "|" : ">";
    return [header, ...queryLines(query, LINE_WIDTH - inner.length).map((line) => inner + line)].join("\n");
  };
}

/** The value nodes of a file, by where each starts: the last file's, kept, since a save asks often. */
let parsed: { text: string; nodes: Map<number, unknown> } | undefined;
function nodesOf(original: string): Map<number, unknown> {
  if (parsed?.text !== original) {
    const nodes = new Map<number, unknown>();
    visit(parseDocument(original), { Pair: (_, pair) => void (isNodeLike(pair.value) && pair.value.range && nodes.set(pair.value.range[0], pair.value)) });
    parsed = { text: original, nodes };
  }
  return parsed.nodes;
}

const reindent = (line: string, by: number) => (by >= 0 ? " ".repeat(by) + line : line.slice(Math.min(-by, line.length - line.trimStart().length)));

/**
 * A query as the examples write one in a block: FROM on its own line, each line wrapped between
 * words to fit. Folded (>), the lines read back as the query with single spaces, as it was.
 */
function queryLines(query: string, width: number): string[] {
  const lines: string[] = [];
  for (const clause of query.split(/\s+(?=FROM\s)/i)) {
    let line = "";
    for (const word of clause.split(/\s+/)) {
      if (line && line.length + 1 + word.length > width) {
        lines.push(line);
        line = word;
      } else line = line ? `${line} ${word}` : word;
    }
    if (line) lines.push(line);
  }
  return lines;
}
