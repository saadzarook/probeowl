// Author: @SaadZarook
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { expectNoOverflow } from "./overflow";

// owl demo (#267): a banner on every screen says the data is invented, above Production's banner
// and never in its red, and Add connection is off with the reason shown. SHOTS=<folder> saves the
// banner and the Connectors screen at 1440 and 390, light and dark, for the PR.

const SHOTS = process.env["SHOTS"];
const SCREENS = ["/inspect", "/validate", "/probes", "/knowledge-base", "/tables", "/connectors", "/runs", "/audit", "/tools/compare-files"];
const banner = (page: Page) => page.locator(".demo-banner");
const notShown = (page: Page) => banner(page).locator("details");
const tries = (page: Page) => banner(page).locator(".demo-tries");
const OFF = "The demo reads only the data bundled with ProbeOwl, so nothing can be added to it.";

async function asDemo(page: Page) {
  await page.addInitScript(() => localStorage.setItem("mock-demo", "1"));
}

test("outside owl demo there is no demo banner, and Add connection is a link", async ({ page }) => {
  await page.goto("/connectors");
  await expect(page.getByRole("link", { name: "Add connection" })).toBeVisible();
  await expect(banner(page)).toHaveCount(0);
});

test("the demo banner is on every screen, with what the demo can't show", async ({ page }) => {
  await asDemo(page);
  for (const screen of SCREENS) {
    await page.goto(screen);
    await expect(banner(page), screen).toContainText("Invented data bundled with ProbeOwl. Nothing here is your system.");
  }
  await page.goto("/validate");
  const more = banner(page).getByText("What the demo can’t show");
  await expect(notShown(page).getByRole("listitem")).toHaveCount(0);
  // By keyboard, as a person without a mouse opens it.
  await more.focus();
  await page.keyboard.press("Enter");
  await expect(notShown(page).getByRole("listitem")).toHaveCount(5);
  for (const word of ["read-only login", "replica", "Lock timeouts", "TLS", "statement timeout"]) {
    await expect(notShown(page).getByRole("list")).toContainText(word);
  }
});

test("the demo's address opens on Validate with the planted top-up filled in, and nothing has run (#268)", async ({ page }) => {
  await asDemo(page);
  // The mocks have no demo application to choose, so the test opens theirs in UAT, as the demo does its own.
  await page.addInitScript(() => localStorage.setItem("probeowl.selection", JSON.stringify({ application: "wallet", environment: "uat" })));
  await page.goto("/");
  await expect(page).toHaveURL(/\/validate\?entity=topup&probe=topup_completed&value=tp_91f2c7$/);
  await expect(page.getByLabel("Any ID")).toHaveValue("tp_91f2c7");
  await expect(page.getByLabel("Probe", { exact: true })).toHaveValue("topup_completed");
  // One press is the person's: the reason is filled in, and the page starts no run by itself.
  await expect(page.getByLabel("Reason")).toHaveValue("proactive_check");
  await expect(page.getByRole("button", { name: "Validate" })).toBeEnabled();
  await expect(page.getByText(/^(Failed|Passed)$/)).toHaveCount(0);

  // The same address typed or bookmarked carries no reason: only the demo's start does.
  await page.goto("/runs");
  await page.goto("/validate?entity=topup&probe=topup_completed&value=tp_91f2c7");
  await expect(page.getByLabel("Any ID")).toHaveValue("tp_91f2c7");
  await expect(page.getByLabel("Reason")).toHaveValue("");
});

test("in Production a try fills in no reason: the person gives it, and the reference", async ({ page }) => {
  await asDemo(page);
  // The mocks open in Production.
  await page.goto("/");
  await expect(page.getByLabel("Any ID")).toHaveValue("tp_91f2c7");
  await expect(page.locator(".prod-banner")).toBeVisible();
  await expect(page.getByLabel("Reason")).toHaveValue("");
  await expect(page.getByRole("button", { name: "Validate" })).toBeDisabled();
});

test("outside the demo, ProbeOwl's address opens on the kind the application has probes for", async ({ page }) => {
  await page.goto("/");
  // Wallet has a Validate probe and no Inspect probe (#219).
  await expect(page).toHaveURL(/\/validate$/);
  await expect(page.getByText("Three things to try")).toHaveCount(0);
});

test("three things to try are listed on Validate and Inspect, and each opens filled in (#268)", async ({ page }) => {
  await asDemo(page);
  await page.goto("/validate");
  await expect(tries(page)).toContainText("Three things to try, each a fault planted in the data:");
  await expect(tries(page).getByRole("link")).toHaveText(["Validate top-up tp_91f2c7", "Validate top-up tp_93b001", "Inspect visitor VP00012931"]);

  // From Validate to Validate: the form takes the new ID, though the screen is the same.
  await tries(page).getByRole("link", { name: "Validate top-up tp_93b001" }).click();
  await expect(page).toHaveURL(/\/validate\?.*value=tp_93b001$/);
  await expect(page.getByLabel("Any ID")).toHaveValue("tp_93b001");

  // By keyboard.
  const cards = tries(page).getByRole("link", { name: "Inspect visitor VP00012931" });
  await cards.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/inspect\?value=VP00012931$/);
  await expect(tries(page).getByRole("listitem")).toHaveCount(3);

  // Not on the other screens: the banner there stays one line.
  await page.goto("/runs");
  await expect(banner(page)).toBeVisible();
  await expect(tries(page)).toHaveCount(0);
});

test("the demo banner stands above Production's, and is not red", async ({ page }) => {
  await asDemo(page);
  await page.goto("/validate");
  // The mocks open in Production.
  const production = page.locator(".prod-banner");
  await expect(production).toBeVisible();
  const [demoBox, productionBox] = [await banner(page).boundingBox(), await production.boundingBox()];
  expect(demoBox && productionBox && demoBox.y + demoBox.height <= productionBox.y).toBe(true);
  const colour = (selector: string) => page.locator(selector).evaluate((el) => getComputedStyle(el).backgroundColor);
  expect(await colour(".demo-banner")).not.toBe(await colour(".prod-banner"));
  expect(await colour(".demo-pill")).not.toBe(await colour(".prod-pill"));
});

test("Add connection is off in the demo, with the reason, on the screen, at its address and in search", async ({ page }) => {
  await asDemo(page);
  await page.goto("/connectors");
  const add = page.getByRole("button", { name: "Add connection" });
  await expect(add).toBeDisabled();
  await expect(add).toHaveAccessibleDescription(new RegExp(OFF.replace(/[.]/g, "\\.")));
  await expect(page.getByRole("link", { name: "Add connection" })).toHaveCount(0);

  // The address still opens, as from a bookmark: it says why, and shows no form.
  await page.goto("/connectors/new");
  await expect(page.getByRole("heading", { level: 1, name: "Add connection is off in the demo" })).toBeVisible();
  await expect(page.getByRole("main")).toContainText(OFF);
  await expect(page.getByRole("main").getByRole("textbox")).toHaveCount(0);
  await page.getByRole("link", { name: "Back to Connectors" }).click();
  await expect(page).toHaveURL(/\/connectors$/);

  await page.keyboard.press("Control+k");
  const palette = page.getByRole("dialog");
  await palette.getByRole("combobox", { name: "Search" }).fill("connection");
  await expect(palette.getByText("Searching…")).toHaveCount(0);
  await expect(palette.getByText("Add connection")).toHaveCount(0);
});

test("outside the demo, search still offers Add connection", async ({ page }) => {
  await page.goto("/connectors");
  await expect(page.getByRole("button", { name: /^Search/ })).toBeVisible();
  await page.keyboard.press("Control+k");
  const palette = page.getByRole("dialog");
  await palette.getByRole("combobox", { name: "Search" }).fill("connection");
  await expect(palette.getByText("Add connection")).toBeVisible();
});

for (const theme of ["light", "dark"] as const) {
  for (const width of [1440, 390]) {
    test(`the demo's banner and Connectors fit and pass axe, ${theme} ${width}`, async ({ page }) => {
      await asDemo(page);
      await page.emulateMedia({ colorScheme: theme });
      await page.setViewportSize({ width, height: 900 });
      await page.goto("/validate");
      await banner(page).getByText("What the demo can’t show").click();
      await expect(notShown(page).getByRole("listitem")).toHaveCount(5);
      await expect(tries(page).getByRole("listitem")).toHaveCount(3);
      await expectNoOverflow(page, `the demo banner, ${theme} ${width}`);
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/demo-banner-${theme}-${width}.png`, fullPage: true });

      await page.goto("/connectors");
      await expect(page.getByRole("button", { name: "Add connection" })).toBeDisabled();
      await expectNoOverflow(page, `Connectors in the demo, ${theme} ${width}`);
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/demo-connectors-${theme}-${width}.png`, fullPage: true });

      await page.goto("/connectors/new");
      await expect(page.getByRole("heading", { level: 1, name: "Add connection is off in the demo" })).toBeVisible();
      await expectNoOverflow(page, `Add connection in the demo, ${theme} ${width}`);
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/demo-add-connection-${theme}-${width}.png`, fullPage: true });
    });
  }
}
