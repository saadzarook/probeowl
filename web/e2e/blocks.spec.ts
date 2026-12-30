// Author: @SaadZarook
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import type { Run } from "../src/api/client";
import { commonValues, seenValues } from "../src/blocks/seenValues";
import { expectNoOverflow } from "./overflow";

// Blocks (#300): an expectation as a sentence of choices. A block is a view of the rule's text in
// the YAML: a change to it replaces that text and nothing else, and a rule nobody touched stays
// exactly as it was written.

// The example probes' own files: the mocks answer for their rules from the backend's own output.
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("mock-example-probes", "1"));
});

async function openProbe(page: Page, application: "Card access" | "Wallet", probe: string) {
  await page.goto("/probes");
  if (application === "Card access") {
    await page.getByRole("button", { name: "Application" }).click();
    await page.getByRole("button", { name: /Card access/ }).last().click();
  }
  await expect(page.getByText("Pick a probe or start a new one")).toBeVisible();
  await page.getByLabel("Open probe").selectOption(probe);
  await expect(page.getByRole("heading", { name: probe })).toBeVisible();
}

/** The YAML as the editor holds it, line by line. */
async function yamlOf(page: Page): Promise<string[]> {
  await page.getByRole("tab", { name: "YAML", exact: true }).click();
  const lines = await page.getByLabel("Probe YAML").locator(".cm-line").allInnerTexts();
  await page.getByRole("tab", { name: "Blocks" }).click();
  return lines.map((line) => line.replace(/\n$/, ""));
}

async function addLine(page: Page, line: string) {
  await page.getByRole("tab", { name: "YAML", exact: true }).click();
  await page.getByLabel("Probe YAML").click();
  await page.keyboard.press("Control+End");
  // From the first column: the editor indents a new line like the one above.
  await page.keyboard.press("Enter");
  await page.keyboard.press("Shift+Home");
  await page.keyboard.type(line);
  await page.getByRole("tab", { name: "Blocks" }).click();
}

const block = (page: Page, sentence: string | RegExp) => page.getByRole("group", { name: sentence });
const FIRST = "At most 1 card is active";
const TITLE = "Title, which a result leads with";

test("a probe's expectations are blocks, each named by its sentence, with its title and its rule", async ({ page }) => {
  await openProbe(page, "Card access", "visitor_cards");
  await page.getByRole("tab", { name: "Blocks" }).click();
  const first = block(page, FIRST);
  await expect(first.getByLabel("How many", { exact: true })).toHaveValue("<=");
  await expect(first.getByLabel("Number")).toHaveValue("1");
  await expect(first.getByLabel("Location")).toHaveValue("cards");
  await expect(first.getByLabel("Value of the rows")).toHaveValue("active");
  // The example's title is a person's own: shown, and said to be kept.
  await expect(first.getByLabel(TITLE)).toHaveValue("At most one active card");
  await expect(first).toContainText("Written by a person: kept as it is.");
  await expect(first.locator("code")).toHaveText("count(cards where status == 'active') <= 1");
  await expect(block(page, "Every active card has valid_to after now").getByLabel("Before or after")).toHaveValue(">");
  await expect(block(page, "Every card has the same status on the door controller").getByLabel("Looked up per row")).toHaveValue("controller");
  await expect(page.locator(".block-card")).toHaveCount(3);
});

test("changing a block rewrites that rule's text in the YAML, and no other line", async ({ page }) => {
  await openProbe(page, "Card access", "visitor_cards");
  await page.getByRole("tab", { name: "Blocks" }).click();
  await expect(block(page, FIRST)).toBeVisible();
  const before = await yamlOf(page);
  const at = before.findIndex((line) => line.includes("count(cards where status == 'active') <= 1"));
  expect(at).toBeGreaterThan(0);

  // A number is typed; everything else is chosen.
  const number = block(page, FIRST).getByLabel("Number");
  await number.fill("2");
  await number.press("Enter");
  const two = block(page, "At most 2 cards are active");
  await expect(two.locator("code")).toHaveText("count(cards where status == 'active') <= 2");
  await two.getByLabel("How many", { exact: true }).selectOption({ label: "Exactly" });
  await expect(block(page, "Exactly 2 cards are active")).toBeVisible();

  const after = await yamlOf(page);
  expect(after[at]).toBe("  - rule: count(cards where status == 'active') == 2");
  expect(after.filter((_, i) => i !== at)).toEqual(before.filter((_, i) => i !== at));
});

test("a rule written by hand keeps its text until its own block is edited", async ({ page }) => {
  await openProbe(page, "Card access", "visitor_cards");
  await addLine(page, "  - count( cards ) >=1");
  // Read as it means, shown as it is written.
  const written = block(page, "There is at least 1 card");
  await expect(written.locator("code")).toHaveText("count( cards ) >=1");
  await expect(written.getByLabel(TITLE)).toHaveValue("");
  await expect(written).toContainText("None yet: a result leads with the rule.");

  // Another block changes: the hand-written line is not touched.
  const number = block(page, FIRST).getByLabel("Number");
  await number.fill("2");
  await number.press("Enter");
  await expect(block(page, "At most 2 cards are active")).toBeVisible();
  expect(await yamlOf(page)).toContain("  - count( cards ) >=1");

  // Its own block changes: now it is written the one way, and its sentence is its title (#303).
  await block(page, "There is at least 1 card").getByLabel("How many", { exact: true }).selectOption({ label: "At most" });
  await expect(block(page, "There is at most 1 card")).toBeVisible();
  const lines = await yamlOf(page);
  const at = lines.indexOf("  - rule: count(cards) <= 1");
  expect(at).toBeGreaterThan(0);
  expect(lines[at + 1]).toBe("    title: There is at most 1 card");
  expect(lines.join("\n")).not.toContain("count( cards )");
});

test("a rule no sentence covers stays text in the same list, and a rule that can't be read never reaches the YAML", async ({ page }) => {
  await openProbe(page, "Card access", "visitor_cards");
  const rule = "count(cards) - count(cards where status == 'revoked') >= 1";
  await addLine(page, `  - ${rule}`);
  await expect(page.locator(".block-card")).toHaveCount(4);
  const asText = page.locator(".block-card-text");
  const field = asText.getByLabel(/^No sentence for this rule: it stays as text/);
  await expect(field).toHaveValue(rule);
  const before = await yamlOf(page);

  await field.fill("count(cards) = 1");
  await field.press("Enter");
  await expect(asText.getByRole("alert")).toContainText("The YAML is unchanged.");
  expect(await yamlOf(page)).toEqual(before);
});

test("blocks move with Up and Down and with Alt and the arrows, and the focus goes with the block", async ({ page }) => {
  await openProbe(page, "Card access", "visitor_cards");
  await page.getByRole("tab", { name: "Blocks" }).click();
  await expect(block(page, FIRST)).toBeVisible();
  const before = await yamlOf(page);
  const order = () => page.locator(".block-card p.font-semibold").allInnerTexts();
  expect((await order())[0]).toBe(FIRST);
  await expect(page.getByRole("button", { name: `Move up: ${FIRST}` })).toBeDisabled();

  await page.getByRole("button", { name: `Move down: ${FIRST}` }).click();
  await expect.poll(order).toEqual(["Every active card has valid_to after now", FIRST, "Every card has the same status on the door controller"]);
  await expect(page.getByRole("button", { name: `Move down: ${FIRST}` })).toBeFocused();
  const moved = await yamlOf(page);
  // Its title moved with it: the item's lines move whole.
  expect(moved.indexOf("    title: At most one active card")).toBe(moved.indexOf("  - rule: count(cards where status == 'active') <= 1") + 1);

  await page.getByRole("button", { name: `Move down: ${FIRST}` }).focus();
  await page.keyboard.press("Alt+ArrowUp");
  await expect.poll(order).toEqual([FIRST, "Every active card has valid_to after now", "Every card has the same status on the door controller"]);
  expect(await yamlOf(page)).toEqual(before);
});

test("a check is added from a kind or as text, and removed again", async ({ page }) => {
  await openProbe(page, "Card access", "visitor_cards");
  await page.getByRole("tab", { name: "Blocks" }).click();
  await expect(block(page, FIRST)).toBeVisible();
  const before = await yamlOf(page);

  await page.getByLabel("Add a check").selectOption({ label: "How many rows there are" });
  await page.getByRole("button", { name: "Add", exact: true }).click();
  const added = block(page, "There is at least 1 visitor");
  await expect(added.locator("code")).toHaveText("count(profile) >= 1");
  expect(await yamlOf(page)).toEqual([...before.filter((line) => line !== ""), "  - rule: count(profile) >= 1", "    title: There is at least 1 visitor", ""]);

  await page.getByRole("button", { name: "Remove: There is at least 1 visitor" }).click();
  await expect(page.locator(".block-card")).toHaveCount(3);
  expect((await yamlOf(page)).filter((line) => line !== "")).toEqual(before.filter((line) => line !== ""));

  // As text: read by the parser first, then written as it was typed.
  await page.getByLabel("Add a check").selectOption({ label: "Written as text" });
  await page.getByLabel("The rule, as text").fill("count(cards) = 1");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByText("Nothing was added.")).toBeVisible();
  await expect(page.locator(".block-card")).toHaveCount(3);
  await page.getByLabel("The rule, as text").fill("exists(cards)");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(block(page, "There is a card")).toBeVisible();
  const lines = await yamlOf(page);
  expect(lines.slice(lines.indexOf("  - rule: exists(cards)"), lines.indexOf("  - rule: exists(cards)") + 2)).toEqual(["  - rule: exists(cards)", "    title: There is a card"]);
});

test("the sentence is the title until a person writes one, and a title a person wrote is kept (#303)", async ({ page }) => {
  await openProbe(page, "Card access", "visitor_cards");
  await page.getByRole("tab", { name: "Blocks" }).click();
  await expect(block(page, FIRST)).toBeVisible();
  const titleLine = async () => (await yamlOf(page)).filter((line) => line.startsWith("    title:")).at(-1);
  const setNumber = async (sentence: string, to: string) => {
    const number = block(page, sentence).getByLabel("Number");
    await number.fill(to);
    await number.press("Enter");
  };

  // Added with nothing typed: its sentence is its title.
  await page.getByRole("button", { name: "Add", exact: true }).click();
  const one = block(page, "There is at least 1 visitor");
  await expect(one.getByLabel(TITLE)).toHaveValue("There is at least 1 visitor");
  await expect(one).toContainText("From the sentence: it follows this block.");
  expect(await titleLine()).toBe("    title: There is at least 1 visitor");

  // While it is still the sentence, it follows the block.
  await setNumber("There is at least 1 visitor", "2");
  const two = block(page, "There are at least 2 visitors");
  await expect(two.getByLabel(TITLE)).toHaveValue("There are at least 2 visitors");
  expect(await titleLine()).toBe("    title: There are at least 2 visitors");

  // A person writes their own: it is kept, whatever the block changes to.
  const title = two.getByLabel(TITLE);
  await title.fill("Somebody is on file: twice");
  await title.press("Enter");
  await expect(two).toContainText("Written by a person: kept as it is.");
  expect(await titleLine()).toBe('    title: "Somebody is on file: twice"');
  await setNumber("There are at least 2 visitors", "3");
  const three = block(page, "There are at least 3 visitors");
  await expect(three.getByLabel(TITLE)).toHaveValue("Somebody is on file: twice");
  const kept = await yamlOf(page);
  expect(kept.slice(-3)).toEqual(["  - rule: count(profile) >= 3", '    title: "Somebody is on file: twice"', ""]);

  // Emptied, it goes back to what it was: a rule written with a title needs one.
  await three.getByLabel(TITLE).fill("");
  await three.getByLabel(TITLE).press("Enter");
  await expect(three.getByLabel(TITLE)).toHaveValue("Somebody is on file: twice");
  // And back to the sentence, on a click.
  await three.getByRole("button", { name: "Use the sentence" }).click();
  await expect(three.getByLabel(TITLE)).toHaveValue("There are at least 3 visitors");
  await expect(three.getByRole("button", { name: "Use the sentence" })).toHaveCount(0);
  expect(await titleLine()).toBe("    title: There are at least 3 visitors");
});

test("a title is written beside a rule that had none, with the rule left exactly as it is written", async ({ page }) => {
  await openProbe(page, "Card access", "visitor_cards");
  await addLine(page, "  - count( cards ) >=1  # mine");
  const written = block(page, "There is at least 1 card");
  await written.getByRole("button", { name: "Use the sentence" }).click();
  await expect(written.getByLabel(TITLE)).toHaveValue("There is at least 1 card");
  const lines = await yamlOf(page);
  expect(lines.slice(-2)).toEqual(["  - rule: count( cards ) >=1  # mine", "    title: There is at least 1 card"]);
});

test("a step's condition is a block worded Only when, and a step written without a list says so", async ({ page }) => {
  await openProbe(page, "Wallet", "topup_completed");
  await page.getByRole("tab", { name: "Blocks" }).click();
  const fourth = page.getByRole("region", { name: "Step 4" });
  const condition = fourth.getByRole("group", { name: "Only when the top-up's status is succeeded" });
  await expect(condition.getByLabel("First field")).toHaveValue("status");
  // A rule folded over two lines in the YAML is one block.
  await expect(fourth.getByRole("group", { name: "The ledger entries' credit amounts add up to their debit amounts" }).getByLabel("First value")).toHaveValue("credit");
  // The first step's one expectation is not a list: its place is changed in the YAML.
  const first = page.getByRole("region", { name: "Step 1" });
  await expect(first).toContainText("aren't written as a list");
  await expect(first.getByLabel("Add a check")).toHaveCount(0);

  const value = condition.getByLabel("Value", { exact: true });
  await value.fill("pending");
  await value.press("Enter");
  await expect(fourth.getByRole("group", { name: "Only when the top-up's status is pending" })).toBeVisible();
  expect(await yamlOf(page)).toContain("  - when: record.status == 'pending'");
});

test("YAML that can't be read shows no blocks, and says where to correct it", async ({ page }) => {
  await openProbe(page, "Card access", "visitor_cards");
  await page.getByRole("tab", { name: "YAML", exact: true }).click();
  await page.getByLabel("Probe YAML").fill("probe: [");
  await page.getByRole("tab", { name: "Blocks" }).click();
  await expect(page.getByText("The YAML can't be read as a probe's expectations yet.")).toBeVisible();
  await expect(page.locator(".block-card")).toHaveCount(0);
});

test("a block's parts are reached and changed with the keyboard alone", async ({ page }) => {
  await openProbe(page, "Card access", "visitor_cards");
  await page.getByRole("tab", { name: "Blocks" }).click();
  const first = block(page, FIRST);
  await first.getByLabel("How many", { exact: true }).focus();
  await page.keyboard.press("Tab");
  await expect(first.getByLabel("Number")).toBeFocused();
  await page.keyboard.press("Control+a");
  await page.keyboard.type("2");
  await page.keyboard.press("Enter");
  await expect(block(page, "At most 2 cards are active")).toBeVisible();
});

test("after a test run, a value field offers what its field held there, and typing stays possible (#301)", async ({ page }) => {
  await openProbe(page, "Card access", "visitor_cards");
  await page.getByRole("tab", { name: "Blocks" }).click();
  const value = block(page, FIRST).getByLabel("Value of the rows");
  // Before any run: nothing to offer, and the panel says how to get it.
  await expect(page.getByRole("note").filter({ hasText: "Run the draft in Test run" })).toBeVisible();
  await expect(value).not.toHaveAttribute("list");

  const run = page.getByRole("form", { name: "Test run" });
  await run.getByLabel("ID", { exact: true }).fill("C204518");
  await run.getByLabel("Reason").selectOption("incident");
  await run.getByLabel(/^Reference/).fill("SUP-20931");
  await run.getByRole("button", { name: "Run draft" }).click();
  await expect(page.getByRole("link", { name: "Open run" })).toBeVisible({ timeout: 15_000 });

  // The values status took in that run's rows, each once, in the order they came.
  await expect(page.getByRole("note").filter({ hasText: "Value fields offer what each field held in the test run on C204518." })).toBeVisible();
  const list = await value.getAttribute("list");
  expect(list).not.toBeNull();
  expect(await page.locator(`datalist[id="${list}"] option`).evaluateAll((options) => options.map((o) => (o as HTMLOptionElement).value))).toEqual(["active", "revoked"]);
  // The number is not a value compared with a field: it offers nothing.
  await expect(block(page, FIRST).getByLabel("Number")).not.toHaveAttribute("list");

  // One press chooses a value seen: it fills the field and changes the rule (#319).
  const seen = block(page, FIRST).getByRole("group", { name: "Seen in the test run" });
  await expect(seen.getByRole("button")).toHaveText(["active", "revoked"]);
  await expect(seen.getByRole("button", { name: "active" })).toHaveAttribute("aria-pressed", "true");
  await seen.getByRole("button", { name: "revoked" }).click();
  const revoked = block(page, "At most 1 card is revoked");
  await expect(revoked.locator("code")).toHaveText("count(cards where status == 'revoked') <= 1");
  await expect(revoked.getByLabel("Value of the rows")).toHaveValue("revoked");

  // And a value can still be typed.
  await revoked.getByLabel("Value of the rows").fill("active");
  await revoked.getByLabel("Value of the rows").press("Enter");
  await expect(block(page, FIRST).locator("code")).toHaveText("count(cards where status == 'active') <= 1");
});

test("with no test run yet, a value field offers what the entity graph's lookup of the sample read (#319)", async ({ page }) => {
  const runs: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().endsWith("/probes/test-runs")) runs.push(request.url());
  });
  // The entity graph looks the sample up, in UAT.
  await page.goto("/probes/entities/topup");
  await page.getByRole("banner").getByLabel("Environment").selectOption("uat");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("topup in the entity graph");
  await page.getByLabel("Sample", { exact: true }).fill("tp_91f2c7");
  await expect(page.getByText(/^Last check: 4 locations/)).toBeVisible({ timeout: 15_000 });
  expect(runs).toHaveLength(1);

  // On to the probe without a reload: the lookup is kept only while the page is.
  await page.getByRole("navigation").getByRole("link", { name: "Probes" }).click();
  await page.getByLabel("Open probe").selectOption("topup_completed");
  await expect(page.getByRole("heading", { name: "topup_completed" })).toBeVisible();
  await expect(page.getByRole("note").filter({ hasText: "Value fields offer what each field held in the sample's lookup on tp_91f2c7. A masked value is never offered." })).toBeVisible();
  // The ledger entries' direction, as the mocks' lookup of the sample read it in its two rows.
  const seen = block(page, "The ledger entries' credit amounts add up to their debit amounts").getByRole("group", { name: "Seen in the sample's lookup" }).first();
  await expect(seen.getByRole("button")).toHaveText(["direction-1", "direction-2"]);
  await expect(page.getByRole("group", { name: "Seen in the sample's lookup" }).filter({ hasText: "[masked]" })).toHaveCount(0);
  // Nothing was looked up to fill the list.
  expect(runs).toHaveLength(1);

  // Another environment's blocks are offered nothing from it.
  await page.getByRole("banner").getByLabel("Environment").selectOption("prod");
  await expect(page.getByRole("note").filter({ hasText: "Run the draft in Test run" })).toBeVisible();
  await expect(page.getByRole("group", { name: "Seen in the sample's lookup" })).toHaveCount(0);
  await page.getByRole("banner").getByLabel("Environment").selectOption("uat");
  await expect(seen.getByRole("button")).toHaveText(["direction-1", "direction-2"]);

  // A test run of the draft, once made, takes its place.
  const run = page.getByRole("form", { name: "Test run" });
  await run.getByLabel("ID", { exact: true }).fill("tp_91f2c7");
  await run.getByLabel("Reason").selectOption("incident");
  await run.getByRole("button", { name: "Run draft" }).click();
  await expect(page.getByRole("note").filter({ hasText: "held in the test run on" })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("group", { name: "Seen in the sample's lookup" })).toHaveCount(0);
});

test("a masked value, an empty one and a long one are never offered; a number is, and a column's case doesn't matter", () => {
  const rows = (location: string, found: Record<string, unknown>[]) => ({ location, title: location, outcome: "found", evidence: { connector: "db", query: "", rows: found } });
  const run = {
    locations: [
      rows("profile", [{ NAME: "[masked]", type: "contractor", note: "x".repeat(65), level: 3, blank: "", nothing: null }]),
      rows("cards", [{ status: "active" }, { status: "active" }, { status: "revoked" }]),
      rows("controller", [{ status: "open" }]),
    ],
  } as unknown as Run;
  expect(seenValues(run, "profile", "name")).toEqual([]);
  expect(seenValues(run, "profile", "note")).toEqual([]);
  expect(seenValues(run, "profile", "blank")).toEqual([]);
  expect(seenValues(run, "profile", "nothing")).toEqual([]);
  expect(seenValues(run, "profile", "level")).toEqual(["3"]);
  expect(seenValues(run, "profile", "TYPE")).toEqual(["contractor"]);
  expect(seenValues(run, "cards", "status")).toEqual(["active", "revoked"]);
  // A lookup made per row is read under its own name, never mixed with its parent's rows.
  expect(seenValues(run, "controller", "status")).toEqual(["open"]);
  expect(seenValues(run, "nowhere", "status")).toEqual([]);
  expect(seenValues(undefined, "cards", "status")).toEqual([]);
  const many = { locations: [rows("cards", Array.from({ length: 30 }, (_, i) => ({ status: `s${i}` })))] } as unknown as Run;
  expect(seenValues(many, "cards", "status")).toHaveLength(20);
  // For the buttons: the values most rows held first, and the order first seen between equals.
  const mixed = { locations: [rows("cards", ["lost", "active", "revoked", "active", "revoked", "revoked", "[masked]"].map((status) => ({ status })))] } as unknown as Run;
  expect(seenValues(mixed, "cards", "status")).toEqual(["lost", "active", "revoked"]);
  expect(commonValues(mixed, "cards", "status")).toEqual(["revoked", "active", "lost"]);
  expect(commonValues(many, "cards", "status")).toHaveLength(20);
  expect(commonValues(undefined, "cards", "status")).toEqual([]);
});

test("a field with many values shows the 8 most common as buttons, and the rest behind More (#319)", async ({ page }) => {
  await openProbe(page, "Card access", "visitor_cards");
  const run = page.getByRole("form", { name: "Test run" });
  await run.getByLabel("ID", { exact: true }).fill("VP00090000");
  await run.getByLabel("Reason").selectOption("incident");
  await run.getByLabel(/^Reference/).fill("SUP-20931");
  await run.getByRole("button", { name: "Run draft" }).click();
  const seen = block(page, FIRST).getByRole("group", { name: "Seen in the test run" });
  const values = seen.locator("button[aria-pressed]");
  // Ten statuses on thirteen cards: revoked on three and active on two lead, then the order they came in.
  await expect(values).toHaveText(["revoked", "active", "lost", "expired", "pending", "suspended", "stolen", "damaged"], { timeout: 15_000 });
  const more = seen.getByRole("button", { name: "More…" });
  await expect(more).toHaveAttribute("aria-expanded", "false");
  await more.click();
  await expect(values).toHaveText(["revoked", "active", "lost", "expired", "pending", "suspended", "stolen", "damaged", "returned", "printing"]);
  await expect(seen.getByRole("button", { name: "Fewer" })).toHaveAttribute("aria-expanded", "true");
  await expectNoOverflow(page, "many values seen");
  await values.filter({ hasText: "revoked" }).click();
  await expect(block(page, "At most 1 card is revoked").locator("code")).toHaveText("count(cards where status == 'revoked') <= 1");
});

for (const theme of ["light", "dark"] as const) {
  for (const width of [1440, 390]) {
    test(`blocks, ${theme} at ${width}: no sideways scroll, axe clean`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: theme });
      await page.setViewportSize({ width, height: 900 });
      await openProbe(page, "Card access", "visitor_cards");
      await addLine(page, "  - count(cards) - count(cards where status == 'revoked') >= 1");
      await expect(page.locator(".block-card")).toHaveCount(4);
      await expectNoOverflow(page, `blocks at ${width}`);
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      if (process.env["SHOTS"]) await page.screenshot({ path: `${process.env["SHOTS"]}/blocks-${theme}-${width}.png`, fullPage: true });
    });
  }
}

for (const theme of ["light", "dark"] as const) {
  for (const width of [1440, 390]) {
    test(`values seen beside a field, ${theme} at ${width}: no sideways scroll, axe clean (#319)`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: theme });
      await page.setViewportSize({ width, height: 900 });
      await openProbe(page, "Card access", "visitor_cards");
      const run = page.getByRole("form", { name: "Test run" });
      await run.getByLabel("ID", { exact: true }).fill("C204518");
      await run.getByLabel("Reason").selectOption("incident");
      await run.getByLabel(/^Reference/).fill("SUP-20931");
      await run.getByRole("button", { name: "Run draft" }).click();
      await expect(block(page, FIRST).getByRole("group", { name: "Seen in the test run" }).getByRole("button")).toHaveText(["active", "revoked"], { timeout: 15_000 });
      await expectNoOverflow(page, `values seen at ${width}`);
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      if (process.env["SHOTS"]) await page.screenshot({ path: `${process.env["SHOTS"]}/seen-${theme}-${width}.png`, fullPage: true });
    });
  }
}

test("the editor opens on Blocks, for a probe opened and for a new draft; the YAML is one tab away (#316)", async ({ page }) => {
  await openProbe(page, "Card access", "visitor_cards");
  await expect(page.getByRole("tab", { name: "Blocks" })).toHaveAttribute("aria-selected", "true");
  await expect(block(page, FIRST)).toBeVisible();
  // Blocks is the first tab, and the YAML keeps the same text.
  await expect(page.getByRole("tablist", { name: "Editor" }).getByRole("tab")).toHaveText(["Blocks", "YAML", "By example", "Entity YAML", "Key graph"]);
  await page.getByRole("tab", { name: "YAML", exact: true }).click();
  await expect(page.getByLabel("Probe YAML")).toContainText("count(cards where status == 'active') <= 1");

  await page.goto("/probes?new=validate&entity=visitor");
  const form = page.getByRole("form", { name: "New probe" });
  await form.getByLabel("Probe id").fill("visitor_first");
  await form.getByLabel("Title").fill("First");
  await form.getByRole("button", { name: "Start the draft" }).click();
  await expect(page.getByRole("tab", { name: "Blocks" })).toHaveAttribute("aria-selected", "true");
  await expect(page.locator(".block-card")).toHaveCount(1);
});

test("a probe whose YAML can't be read opens on the YAML, where the fault is, and stays there once mended (#316)", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("mock-broken-probe", "1"));
  // The file has no name the editor can read, so it is opened without waiting for its heading.
  await page.goto("/probes");
  await page.getByLabel("Open probe").selectOption("topup_completed");
  await expect(page.getByRole("tab", { name: "YAML", exact: true })).toHaveAttribute("aria-selected", "true");
  const yaml = page.getByLabel("Probe YAML");
  await yaml.fill("probe: topup_completed\nkind: validate\nentity: topup\nsteps:\n  - expect:\n      - count(record) >= 1\n");
  await expect(page.getByRole("heading", { name: "topup_completed" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "YAML", exact: true })).toHaveAttribute("aria-selected", "true");
});
