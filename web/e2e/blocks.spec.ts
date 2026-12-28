// Author: @SaadZarook
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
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

test("a probe's expectations are blocks, each named by its sentence, with its title and its rule", async ({ page }) => {
  await openProbe(page, "Card access", "visitor_cards");
  await page.getByRole("tab", { name: "Blocks" }).click();
  const first = block(page, FIRST);
  await expect(first.getByLabel("How many", { exact: true })).toHaveValue("<=");
  await expect(first.getByLabel("Number")).toHaveValue("1");
  await expect(first.getByLabel("Location")).toHaveValue("cards");
  await expect(first.getByLabel("Value of the rows")).toHaveValue("active");
  await expect(first).toContainText("Title: At most one active card");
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

  // Another block changes: the hand-written line is not touched.
  const number = block(page, FIRST).getByLabel("Number");
  await number.fill("2");
  await number.press("Enter");
  await expect(block(page, "At most 2 cards are active")).toBeVisible();
  expect(await yamlOf(page)).toContain("  - count( cards ) >=1");

  // Its own block changes: now it is written the one way.
  await block(page, "There is at least 1 card").getByLabel("How many", { exact: true }).selectOption({ label: "At most" });
  await expect(block(page, "There is at most 1 card")).toBeVisible();
  const lines = await yamlOf(page);
  expect(lines).toContain("  - count(cards) <= 1");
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
  expect(await yamlOf(page)).toEqual([...before.filter((line) => line !== ""), "  - count(profile) >= 1", ""]);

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
  expect(await yamlOf(page)).toContain("  - exists(cards)");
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
