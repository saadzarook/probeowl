// Author: @SaadZarook
import { useMutation, useQueries, useQueryClient } from "@tanstack/react-query";
import { formatRule, parseRules, type ParsedRule, type RuleNode } from "./client";

const key = (application: string, entity: string, rule: string, condition: boolean) => ["rule", application, entity, condition, rule];

/**
 * Each rule read by the backend: its tree and its sentence. One answer per rule's text, kept for
 * as long as the page is open, so a block that did not change is not asked for again.
 */
export function useParsedRules(application: string, entity: string, rules: { text: string; condition: boolean }[]) {
  return useQueries({
    queries: rules.map(({ text, condition }) => ({
      queryKey: key(application, entity, text, condition),
      queryFn: async (): Promise<ParsedRule> => {
        const [parsed] = await parseRules(application, { entity, rules: [text], condition });
        if (parsed === undefined) throw new Error("The rule could not be read.");
        return parsed;
      },
      enabled: application !== "" && entity !== "" && text !== "",
      staleTime: Infinity,
      retry: false,
    })),
  });
}

/** Write a tree as its rule's text. The answer is also what parsing that text gives, and is kept as such. */
export function useFormatRule(application: string, entity: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ tree, condition }: { tree: RuleNode; condition: boolean }) => formatRule(application, { entity, tree, condition }),
    onSuccess: (parsed, { condition }) => client.setQueryData(key(application, entity, parsed.rule, condition), parsed),
  });
}

/** Read one rule a person typed, to refuse it before it reaches the YAML. */
export function useCheckRule(application: string, entity: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ rule, condition }: { rule: string; condition: boolean }): Promise<ParsedRule> => {
      const [parsed] = await parseRules(application, { entity, rules: [rule], condition });
      if (parsed === undefined) throw new Error("The rule could not be read.");
      return parsed;
    },
    onSuccess: (parsed, { rule, condition }) => client.setQueryData(key(application, entity, rule, condition), parsed),
  });
}
