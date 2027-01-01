// Author: @SaadZarook
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import type { Proposal } from "../src/api/client";
import { addProposals } from "../src/blocks/byExample";
import { expectNoOverflow } from "./overflow";

// Probe by example (#307): 2 or 3 healthy records, each read by a draft test run, and the checks
// the backend proposes from them. It proposes and a person ticks: a ticked proposal becomes a
// check in the YAML, and so a block. The mocks answer with what the backend proposes for three
// healthy top-ups (mocks/fixtures/proposals.json).

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("mock-example-probes", "1"));
});

const AMOUNT = "The provider payment's amount equals the top-up's amount";
const ENTRIES = "There are exactly 2 ledger entries";
const CREDIT = "Exactly 1 ledger entry is credit";

async function openByExample(page: Page, environment: "uat" | "prod" = "uat") {
  // A selection that was kept never reopens Production, so UAT is asked for and Production is chosen.
  await page.addInitScript(() => localStorage.setItem("probeowl.selection", JSON.stringify({ application: "wallet", environment: "uat" })));
  await page.goto("/probes");
  if (environment === "prod") await page.getByLabel("Environment").selectOption("prod");
  await expect(page.getByText("Pick a probe or start a new one")).toBeVisible();
  await page.getByLabel("Open probe").selectOption("topup_completed");
  await expect(page.getByRole("heading", { name: "topup_completed" })).toBeVisible();
  await page.getByRole("tab", { name: "By example" }).click();
}

async function readExamples(page: Page, ids: string[]) {
  for (const [index, id] of ids.entries()) await page.getByLabel(new RegExp(`^Example ${index + 1}`)).fill(id);
  await page.getByRole("button", { name: /^Read the examples/ }).click();
}

async function yamlOf(page: Page): Promise<string[]> {
  await page.getByRole("tab", { name: "YAML", exact: true }).click();
  const lines = await page.getByLabel("Probe YAML").locator(".cm-line").allInnerTexts();
  return lines.map((line) => line.replace(/\n$/, ""));
}

const examples = (page: Page) => page.getByRole("form", { name: "Examples" });
const proposed = (page: Page) => page.getByRole("region", { name: "Proposed checks" });

test("three healthy examples propose the checks that held for all of them, each with what it read", async ({ page }) => {
  await openByExample(page);
  const read = page.getByRole("button", { name: "Read the examples in UAT" });
  // Outside Production an example read is a proactive check: nothing more to choose.
  await expect(examples(page).getByLabel("Reason")).toHaveValue("proactive_check");
  await expect(read).toBeDisabled();
  await readExamples(page, ["tp_91f2b9", "tp_aa0001", "tp_aa0002"]);
  await expect(page.getByRole("region", { name: "Examples read" }).getByRole("listitem")).toHaveText([/tp_91f2b9 · 4 of 4 Found/, /tp_aa0001 · 4 of 4 Found/, /tp_aa0002 · 4 of 4 Found/]);
  // In order of preference: across systems first, then counts, then one of a few values.
  const rows = proposed(page).getByRole("listitem");
  await expect(rows).toHaveCount(8);
  await expect(rows.first()).toContainText(AMOUNT);
  await expect(rows.first()).toContainText("payment.amount == record.amount");
  await expect(rows.first()).toContainText("Held for 3 of 3 · read 200.00 in tp_91f2b9, 75.50 in tp_aa0001, 1200.00 in tp_aa0002");
  await expect(rows.nth(3)).toContainText(ENTRIES);
  await expect(rows.last()).toContainText("payment.status in ['captured']");
  // What held for every example is ticked: here, all of them.
  for (const box of await proposed(page).getByRole("checkbox").all()) await expect(box).toBeChecked();
  // What was left out is named with its reason, and a masked field by its name alone.
  const left = page.getByRole("region", { name: "Not proposed" });
  await expect(left).toContainText("Masked: never read, so nothing is proposed about its value");
  await expect(left).toContainText("record.customer_email, payment.customer, payment.id");
  await expect(left).toContainText("One record's own value, such as an ID, an amount or a time");
  await expect(page.getByRole("tabpanel").or(page.locator(".blocks-panel")).first()).not.toContainText("[masked]");
});

test("ticked proposals become checks in the YAML with their sentence as title, and so blocks", async ({ page }) => {
  await openByExample(page);
  await readExamples(page, ["tp_91f2b9", "tp_aa0001", "tp_aa0002"]);
  // The probe has four of them already: they are shown as such, and are not added twice.
  const amount = proposed(page).getByRole("listitem").filter({ hasText: AMOUNT });
  await expect(amount).toContainText("Already in the probe");
  await expect(amount.getByRole("checkbox")).toBeDisabled();
  // Keep one: untick every other proposal that could be added.
  for (const sentence of ["Exactly 1 ledger entry is debit", "The top-up's status is succeeded", "The provider payment's status is captured"]) {
    await proposed(page).getByLabel(sentence, { exact: true }).uncheck();
  }
  await page.getByRole("button", { name: "Add 1 check" }).click();
  await expect(page.getByRole("status").filter({ hasText: "1 check added to the draft." })).toBeVisible();
  // After the last check that always applies, as a rule with its sentence as title.
  const lines = (await yamlOf(page)).map((line) => line.trim());
  const at = lines.indexOf("- rule: count(ledger where direction == 'credit') == 1");
  expect(lines.slice(at - 1, at + 2)).toEqual(["title: The provider charged in the top-up's currency", lines[at], `title: ${CREDIT}`]);
  // Nothing is saved yet, and the check is a block like any other.
  await page.getByRole("tab", { name: "By example" }).click();
  await page.getByRole("button", { name: "See them as blocks" }).click();
  await expect(page.getByRole("tab", { name: "Blocks" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("group", { name: CREDIT })).toBeVisible();
  // Coming back, the examples are still there, and what was added is now in the probe.
  await page.getByRole("tab", { name: "By example" }).click();
  await expect(proposed(page).getByRole("listitem").filter({ hasText: CREDIT })).toContainText("Already in the probe");
  await expect(page.getByRole("button", { name: "Add checks" })).toBeDisabled();
});

test("adding proposals changes no line of the YAML that was there, and adds none twice", () => {
  const yaml = "probe: p\nsteps:\n  - expect:\n      - count( cards ) >=1  # mine\n  - when: exists(cards)\n    expect:\n      - count(cards) <= 9\n";
  const proposal = (rule: string, sentence: string | null) => ({ rule, sentence }) as Proposal;
  const next = addProposals(yaml, [proposal("count(cards) == 2", "There are exactly 2 cards"), proposal("count(cards) <= 9", null), proposal("unique(cards.card_id)", null)]);
  // Added to the step that always applies, never under a condition; one in the probe is left alone.
  expect(next).toBe(
    "probe: p\nsteps:\n  - expect:\n      - count( cards ) >=1  # mine\n      - rule: count(cards) == 2\n        title: There are exactly 2 cards\n      - unique(cards.card_id)\n  - when: exists(cards)\n    expect:\n      - count(cards) <= 9\n",
  );
  expect(addProposals(next ?? "", [proposal("count(cards) == 2", "x")])).toBe(next);
  // A probe whose only checks are under a condition has nowhere to add to: nothing is changed.
  expect(addProposals("probe: p\nsteps:\n  - when: exists(cards)\n    expect:\n      - count(cards) <= 9\n", [proposal("exists(cards)", null)])).toBeUndefined();
});

test("two examples are enough, and the same ID twice is not two examples", async ({ page }) => {
  await openByExample(page);
  await page.getByLabel(/^Example 1/).fill("tp_91f2b9");
  await page.getByLabel(/^Example 2/).fill("tp_91f2b9");
  await expect(page.getByRole("button", { name: /^Read the examples/ })).toBeDisabled();
  await readExamples(page, ["tp_91f2b9", "tp_aa0001"]);
  await expect(page.getByRole("region", { name: "Examples read" }).getByRole("listitem")).toHaveCount(2);
  await expect(proposed(page).getByRole("listitem").first()).toContainText("Held for 2 of 2 · read 200.00 in tp_91f2b9, 75.50 in tp_aa0001");
});

test("in Production the examples are read only on a click, with a reason and a reference", async ({ page }) => {
  await openByExample(page, "prod");
  await page.getByLabel(/^Example 1/).fill("tp_91f2b9");
  await page.getByLabel(/^Example 2/).fill("tp_aa0001");
  const read = page.getByRole("button", { name: "Read the examples in Production" });
  await expect(examples(page).getByLabel("Reason")).toHaveValue("");
  await expect(read).toBeDisabled();
  await examples(page).getByLabel("Reason").selectOption("proactive_check");
  await expect(read).toBeDisabled();
  await examples(page).getByLabel("Reference", { exact: true }).fill("WALLET-482");
  await read.click();
  await expect(proposed(page).getByRole("listitem").first()).toContainText(AMOUNT);
});

test("a run that can't be an example says why, and proposes nothing", async ({ page }) => {
  await openByExample(page);
  await readExamples(page, ["tp_91f2b9", "tp_notdone"]);
  await expect(page.getByRole("alert").filter({ hasText: "is skipped: an example is a run that finished" })).toBeVisible();
  await expect(proposed(page)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Retry" })).toBeVisible();
});

// #318: a lookup that failed read nothing. tp_busy's root lookup meets a lock in the mocks, which
// leaves its other locations Blocked: once shown as "0 of 4 Found" and proposed from.
test("an example whose lookup failed is named as not read, with where and why, and is not proposed from", async ({ page }) => {
  await openByExample(page);
  const asked: string[][] = [];
  page.on("request", (request) => {
    if (request.url().endsWith("/proposals")) asked.push((request.postDataJSON() as { runs: string[] }).runs);
  });
  await readExamples(page, ["tp_91f2b9", "tp_busy", "tp_aa0001"]);
  const unread = page.getByRole("alert", { name: "Examples not read" });
  await expect(unread.getByRole("listitem")).toHaveText(["tp_busy couldn't be read · Top-up record: a lock was not granted in time: another session holds it"]);
  await expect(unread).toContainText("The checks below are proposed from the other 2 examples only.");
  const read = page.getByRole("region", { name: "Examples read" });
  await expect(read.getByRole("listitem")).toHaveCount(2);
  await expect(read).not.toContainText("tp_busy");
  await expect(page.locator(".blocks")).not.toContainText("0 of 4 Found");
  await expect(proposed(page).getByRole("listitem").first()).toContainText("Held for 2 of 2");
  await expect(proposed(page)).not.toContainText("tp_busy");
  // Every run is sent: the backend says which was not read, and proposes from the rest (#323).
  expect(asked).toHaveLength(1);
  expect(asked[0]).toHaveLength(3);
});

test("with too few examples read, nothing is proposed, and they can be read again", async ({ page }) => {
  await openByExample(page);
  let proposals = 0;
  let runs = 0;
  page.on("request", (request) => {
    if (request.url().endsWith("/proposals")) proposals += 1;
    if (request.url().endsWith("/probes/test-runs")) runs += 1;
  });
  await readExamples(page, ["tp_91f2b9", "tp_busy"]);
  const unread = page.getByRole("alert", { name: "Examples not read" });
  await expect(unread).toContainText("No check was proposed: 2 examples must be read, and only 1 was: tp_busy couldn't be read (Top-up record: a lock was not granted in time: another session holds it).");
  await expect(page.getByRole("button", { name: "Retry" })).toHaveCount(0);
  await expect(proposed(page)).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Examples read" })).toHaveCount(0);
  expect(proposals).toBe(1);
  expect(runs).toBe(2);
  await unread.getByRole("button", { name: "Read the examples again" }).click();
  await expect.poll(() => runs).toBe(4);
  await expect(page.getByRole("alert", { name: "Examples not read" })).toContainText("tp_busy couldn't be read");
  expect(proposals).toBe(2);
});

for (const theme of ["light", "dark"] as const) {
  for (const width of [1440, 390]) {
    test(`an example not read is axe clean and has no sideways scroll at ${width} (${theme})`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.emulateMedia({ colorScheme: theme });
      await openByExample(page);
      await readExamples(page, ["tp_91f2b9", "tp_busy", "tp_aa0001"]);
      await expect(page.getByRole("alert", { name: "Examples not read" })).toBeVisible();
      await expect(proposed(page)).toBeVisible();
      await expectNoOverflow(page, `an example not read at ${width}`);
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      if (process.env["SHOTS"]) await page.screenshot({ path: `${process.env["SHOTS"]}/not-read-${theme}-${width}.png`, fullPage: true });
    });
  }
}

test("the whole path works with the keyboard alone, and ends at the test run's ID", async ({ page }) => {
  await openByExample(page);
  await page.getByLabel(/^Example 1/).focus();
  await page.keyboard.type("tp_91f2b9");
  await page.keyboard.press("Tab");
  await page.keyboard.type("tp_aa0001");
  await page.keyboard.press("Enter");
  const first = proposed(page).getByLabel(CREDIT, { exact: true });
  await expect(first).toBeChecked();
  await first.focus();
  await page.keyboard.press("Space");
  await expect(first).not.toBeChecked();
  await page.getByRole("button", { name: "Try on a failing record" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("form", { name: "Test run" }).getByLabel("ID")).toBeFocused();
});

for (const theme of ["light", "dark"] as const) {
  for (const width of [1440, 390]) {
    test(`probe by example, ${theme} at ${width}: no sideways scroll, axe clean`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: theme });
      await page.setViewportSize({ width, height: 900 });
      await openByExample(page);
      await expectNoOverflow(page, `by example, empty, at ${width}`);
      await readExamples(page, ["tp_91f2b9", "tp_aa0001", "tp_aa0002"]);
      await expect(proposed(page).getByRole("listitem")).toHaveCount(8);
      await expectNoOverflow(page, `by example at ${width}`);
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      if (process.env["SHOTS"]) await page.screenshot({ path: `${process.env["SHOTS"]}/by-example-${theme}-${width}.png`, fullPage: true });
    });
  }
}
