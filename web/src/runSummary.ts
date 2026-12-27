// Author: @SaadZarook
import type { Run } from "./api/client";
import { expectationName, rowText } from "./components/ExpectationRows";
import { OUTCOMES } from "./components/OutcomeChip";
import { REASON_LABELS } from "./reasons";
import { formatTime, locationName, titleCase, withCaveat } from "./runFormat";

function statusLine(run: Run): string {
  // Inspect reports what it noticed, as its screen does; Validate, whether the flow passed.
  if (run.kind === "inspect") {
    const issues = (run.expectations ?? []).filter((e) => e.result === "fail").length;
    if (issues > 0) return `${issues} ${issues === 1 ? "issue" : "issues"}`;
    if (run.status === "passed") return "No issues";
  }
  return titleCase(run.status);
}

/**
 * A finished run as a few lines of plain text, to paste into a ticket: what ran on what, the
 * result, each failed expectation with the rows it names, and each location's outcome. Built from
 * the run as owl serve returned it, so a masked value is "[masked]" here too; no query, parameter
 * or evidence row is in it.
 */
export function runSummary(run: Run, names: { application: string; environment: string }): string {
  const expectations = run.expectations ?? [];
  const count = (result: "pass" | "fail" | "skip") => expectations.filter((e) => e.result === result && e.not_applicable !== true).length;
  const record = run.investigation;
  const lines = [
    `${run.probe_title} on ${run.subject ?? run.identifier_value}: ${withCaveat(statusLine(run), run.caveat)}`,
    `${names.application} · ${names.environment} · ${formatTime(run.started_at)} · run ${run.id}`,
  ];
  if (record) lines.push(`Reason: ${REASON_LABELS[record.reason]}${record.reference ? ` · Reference: ${record.reference}` : ""}`);
  if (run.stop_reason) lines.push(`Stopped: ${run.stop_reason}`);
  if (run.skip_reason) lines.push(`Skipped: ${run.skip_reason}`);
  if (expectations.length > 0) {
    lines.push("", `Checks: ${count("fail")} failed, ${count("pass")} passed, ${count("skip")} skipped`);
    for (const failed of expectations.filter((e) => e.result === "fail")) {
      const title = failed.title ? `${failed.title} (${failed.expectation})` : expectationName(failed);
      lines.push(`- Failed: ${withCaveat(`${title}${failed.detail ? `: ${failed.detail}` : ""}`, failed.caveat)}`);
      const rows = failed.rows ?? [];
      for (const row of rows) lines.push(`  - ${rowText(row)}`);
      const more = (failed.rows_total ?? rows.length) - rows.length;
      if (more > 0) lines.push(`  - and ${more} more`);
    }
  }
  const locations = run.locations ?? [];
  if (locations.length > 0) {
    lines.push("", "Where it looked:");
    for (const location of locations) {
      const outcome = withCaveat(OUTCOMES[location.outcome].label, location.caveat);
      lines.push(`- ${locationName(location)}: ${outcome}${location.reason ? `, ${location.reason}` : ""}`);
    }
  }
  return lines.join("\n");
}
