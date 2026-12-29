// Author: @SaadZarook
import { stringify } from "yaml";
import type { Entity, NotProposed, Proposal } from "../api/client";
import { addItem, readRules } from "./probeRules";

/** Probe by example reads 2 or 3 healthy records: at most 3 runs per press (docs/v0.4.md). */
export const MIN_EXAMPLES = 2;
export const MAX_EXAMPLES = 3;

/**
 * The Inspect probe an example is read with: every location of the entity, and the one
 * expectation a probe needs. A draft test run of it is guarded, stored and audited like any run.
 */
export function exampleProbeYaml(entity: Entity, owner: string | undefined): string {
  const root = Object.keys(entity.locations)[0] ?? "record";
  return stringify(
    {
      probe: `${entity.entity}_examples`,
      title: `Examples of ${entity.title || entity.entity}`,
      kind: "inspect",
      entity: entity.entity,
      ...(owner ? { owner } : {}),
      expect: [`count(${root}) >= 1`],
    },
    { lineWidth: 0 },
  );
}

/** Whether the probe's YAML already holds this rule, as text. */
export function hasRule(yaml: string, rule: string): boolean {
  return (readRules(yaml) ?? []).some((group) => group.rules.some((r) => r.text === rule));
}

/**
 * The YAML with each proposal added as a check, titled with its sentence, after the last check
 * that always applies. undefined when the probe has no list of checks to add to: a step under a
 * condition, or one not written as a list, is added to in the YAML.
 */
export function addProposals(yaml: string, proposals: Proposal[]): string | undefined {
  let text = yaml;
  for (const proposal of proposals) {
    if (hasRule(text, proposal.rule)) continue;
    const groups = readRules(text) ?? [];
    const group = [...groups].reverse().find((g) => g.when === undefined && (g.items?.length ?? 0) > 0);
    if (group === undefined) return undefined;
    text = addItem(text, group, proposal.rule, proposal.sentence ?? undefined);
  }
  return text;
}

const WHY: Record<NotProposed["reason"], string> = {
  pii: "Masked: never read, so nothing is proposed about its value",
  expected_to_vary: "Expected to vary between healthy records",
  not_found_in_every_example: "Not Found in every example",
  one_record_only: "One record's own value, such as an ID, an amount or a time",
};

/** What was left out, grouped by why, each as location.field or the location alone. */
export function leftOut(items: NotProposed[]): { reason: string; names: string[] }[] {
  const groups = new Map<string, string[]>();
  for (const item of items) {
    const reason = WHY[item.reason];
    groups.set(reason, [...(groups.get(reason) ?? []), item.field ? `${item.location}.${item.field}` : item.location]);
  }
  return [...groups].map(([reason, names]) => ({ reason, names }));
}
