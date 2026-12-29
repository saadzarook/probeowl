// Author: @SaadZarook
import { useQueries, useQuery } from "@tanstack/react-query";
import { fetchRun, proposeChecks } from "./client";
import { RUN_POLL_MS } from "./useRun";

/** The examples' runs, each polled until it is no longer running. */
export function useExampleRuns(ids: string[]) {
  return useQueries({
    queries: ids.map((id) => ({
      queryKey: ["run", id],
      queryFn: () => fetchRun(id),
      refetchInterval: (query: { state: { data?: { status: string } | undefined } }) => (query.state.data?.status === "running" ? RUN_POLL_MS : false),
    })),
  });
}

/** The checks proposed from finished example runs. Asked once per set of runs: stored runs don't change. */
export function useProposals(application: string, entity: string, runs: string[], ready: boolean) {
  return useQuery({
    queryKey: ["proposals", application, entity, runs],
    queryFn: () => proposeChecks(application, { entity, runs }),
    enabled: ready && runs.length >= 2,
    staleTime: Infinity,
    retry: false,
  });
}
