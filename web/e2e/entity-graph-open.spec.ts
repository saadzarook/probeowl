// Author: @SaadZarook
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// An existing entity opened in the entity graph (#167), against the mocks: drawn from its file,
// changed, and saved into that file with the probes the change breaks, as one change (#174).

async function open(page: Page, environment = "uat") {
  await page.goto("/probes/entities/topup");
  await page.getByRole("button", { name: "Application" }).click();
  await page.getByRole("button", { name: /Wallet/ }).last().click();
  await page.getByRole("banner").getByLabel("Environment").selectOption(environment);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("topup in the entity graph");
}

const graph = (page: Page) => page.getByRole("group", { name: /^Entity graph of / });

/** The entity saves the page sends: a preview has no base, a write has one. */
function saves(page: Page): { base?: string; entity: string; probes?: Record<string, string> }[] {
  const seen: { base?: string; entity: string; probes?: Record<string, string> }[] = [];
  page.on("request", (request) => {
    if (request.method() === "PUT" && request.url().endsWith("/entities/topup")) seen.push(request.postDataJSON() as { base?: string; entity: string });
  });
  return seen;
}

test("an existing entity opens as boxes from its file, its id and root fixed, with nothing to save yet", async ({ page }) => {
  await open(page);
  for (const box of ["Top-up record", "Provider payment", "Webhook deliveries", "Ledger entries"]) {
    await expect(graph(page).getByRole("button", { name: new RegExp(`^${box} `) })).toBeVisible();
  }
  await expect(page.getByRole("combobox", { name: "Root table" })).toBeDisabled();
  await expect(page.getByRole("combobox", { name: "Root table" })).toHaveValue("wallet_db.topups");
  await expect(page.getByLabel("Entity id")).toBeDisabled();
  await expect(page.getByLabel(/Root key/)).toBeDisabled();
  await expect(page.getByRole("button", { name: "Save topup" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Save topup" })).toHaveAccessibleDescription("Nothing has changed since it was opened");
  // The file as it is: its own comment kept, nothing written by the graph's header.
  await expect(page.getByLabel("topup.yaml", { exact: true })).toContainText("# A comment only the real file has.");
  await expect(page.getByLabel("topup.yaml", { exact: true })).not.toContainText("Written by the entity graph");
  expect((await new AxeBuilder({ page }).include("main").analyze()).violations).toEqual([]);
});

test("a changed title is saved into the file, changing only that line, after its preview", async ({ page }) => {
  const sent = saves(page);
  await open(page);
  await page.getByLabel("Title").fill("Wallet top-up");
  const file = page.getByLabel("topup.yaml", { exact: true });
  await expect(file).toContainText("title: Wallet top-up");
  await expect(file).toContainText("# A comment only the real file has.");
  await page.getByRole("button", { name: "Save topup" }).click();
  await expect(page.getByLabel("Diff of wallet/entities/topup.yaml")).toBeVisible();
  await page.getByRole("button", { name: "Write wallet/entities/topup.yaml" }).click();
  await expect(page.getByRole("status", { name: "Entity saved" })).toContainText("topup was saved");
  const written = sent.filter((s) => s.base !== undefined);
  expect(written).toHaveLength(1);
  expect(written[0]?.entity).toContain("# A comment only the real file has.");
  expect(written[0]?.probes).toBeUndefined();
});

test("a location removed breaks the probe that reads it: fixed here, both are saved as one change", async ({ page }) => {
  const sent = saves(page);
  await open(page);
  await page.getByRole("listitem", { name: "Location webhook" }).getByRole("button", { name: "Remove webhook" }).click();
  const broken = page.getByRole("region", { name: "Probes this change breaks" });
  const probe = broken.getByRole("region", { name: "Probe topup_completed" });
  await expect(probe.getByRole("list", { name: "What fails in topup_completed" })).toContainText("an expectation reads location webhook, which topup no longer has");
  await expect(page.getByRole("button", { name: "Save topup" })).toBeDisabled();
  expect((await new AxeBuilder({ page }).include("main").analyze()).violations).toEqual([]);
  // The probe's own file, edited where it is listed.
  await probe.getByLabel("topup_completed.yaml").click();
  await page.keyboard.press("Control+End");
  await page.keyboard.type("# without the webhook");
  await expect(probe.getByRole("status")).toHaveText("Passes with the entity as it is now.");
  await page.getByRole("button", { name: "Save topup" }).click();
  await expect(page.getByLabel("Diff of wallet/entities/topup.yaml")).toBeVisible();
  await expect(page.getByLabel("Diff of wallet/probes/topup_completed.yaml")).toContainText("# without the webhook");
  await page.getByRole("button", { name: "Write 2 files" }).click();
  await expect(page.getByRole("status", { name: "Entity saved" })).toContainText("wallet/probes/topup_completed.yaml");
  const [write] = sent.filter((s) => s.base !== undefined);
  expect(write?.entity).not.toContain("webhook:");
  expect(write?.probes?.["topup_completed"]).toContain("# without the webhook");
});

test("undoing a probe's edit sends it no more", async ({ page }) => {
  const sent = saves(page);
  await open(page);
  await page.getByRole("listitem", { name: "Location webhook" }).getByRole("button", { name: "Remove webhook" }).click();
  const probe = page.getByRole("region", { name: "Probe topup_completed" });
  await probe.getByLabel("topup_completed.yaml").click();
  await page.keyboard.press("Control+End");
  await page.keyboard.type("# edited");
  await probe.getByRole("button", { name: "Undo the changes to topup_completed" }).click();
  await expect(probe.getByRole("list", { name: "What fails in topup_completed" })).toBeVisible();
  await expect.poll(() => sent.at(-1)?.probes).toBeUndefined();
});

test("a lookup the graph can't edit is drawn, looked up and kept as written", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("mock-entity-joined-ledger", "1"));
  await open(page);
  const ledger = graph(page).getByRole("button", { name: /^Ledger entries / });
  await ledger.click();
  await expect(page.getByRole("region", { name: "Ledger entries: details" })).toContainText("Kept as written: its lookup is more than one table filtered by one key");
  const location = page.getByRole("listitem", { name: "Location ledger" });
  await expect(location).toContainText("Kept as written");
  await expect(location.getByRole("combobox", { name: "Records per subject" })).toHaveCount(0);
  await page.getByLabel("Sample", { exact: true }).fill("tp_91f2c7");
  await expect(ledger).toHaveAccessibleName(/^Ledger entries Found/);
});

test("an entity whose file can't be read says so, with Retry", async ({ page }) => {
  await page.goto("/probes/entities/nonexistent");
  await page.getByRole("button", { name: "Application" }).click();
  await page.getByRole("button", { name: /Wallet/ }).last().click();
  await expect(page.getByRole("alert")).toContainText("No such entity");
  await expect(page.getByRole("button", { name: "Retry" })).toBeVisible();
});

test("the Probe editor and New entity's taken id open an entity in the graph", async ({ page }) => {
  await page.goto("/probes?probe=topup_completed");
  await page.getByRole("button", { name: "Application" }).click();
  await page.getByRole("button", { name: /Wallet/ }).last().click();
  await page.getByRole("link", { name: "Open topup in the entity graph" }).click();
  await expect(page).toHaveURL(/\/probes\/entities\/topup$/);
  await page.goto("/probes/new-entity");
  await page.getByRole("button", { name: "Application" }).click();
  await page.getByRole("button", { name: /Wallet/ }).last().click();
  await page.getByRole("banner").getByLabel("Environment").selectOption("uat");
  await page.getByRole("combobox", { name: "Root table" }).selectOption({ label: "wallet_db · topups" });
  await page.getByLabel("Entity id").fill("topup");
  await expect(page.getByRole("link", { name: "Open topup in the entity graph" })).toHaveAttribute("href", "/probes/entities/topup");
});

const SHOTS = process.env["SHOTS"];
for (const theme of ["light", "dark"] as const) {
  for (const width of [1440, 390]) {
    test(`an opened entity with a probe it breaks at ${width}, ${theme}: axe clean, nothing scrolls sideways`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: theme });
      await page.setViewportSize({ width, height: 900 });
      await open(page);
      await page.getByLabel("Sample", { exact: true }).fill("tp_91f2c7");
      await page.getByRole("listitem", { name: "Location webhook" }).getByRole("button", { name: "Remove webhook" }).click();
      await expect(page.getByRole("region", { name: "Probe topup_completed" }).getByRole("list", { name: "What fails in topup_completed" })).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
      expect((await new AxeBuilder({ page }).include("main").analyze()).violations).toEqual([]);
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/open-${theme}-${width}.png`, fullPage: true });
    });
  }
}

test("an entity reopened in the same tab starts from the sample it was looked up with (#217)", async ({ page }) => {
  await open(page);
  await page.getByLabel("Sample", { exact: true }).fill("tp_91f2c7");
  await expect(graph(page).getByRole("button", { name: /^Top-up record Found/ })).toBeVisible();
  // Away, without a reload, and back: as from the Probes screen.
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Runs" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Runs" })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("topup in the entity graph");
  await expect(page.getByLabel("Sample", { exact: true })).toHaveValue("tp_91f2c7");
  await expect(graph(page).getByRole("button", { name: /^Top-up record Found/ })).toBeVisible();
  // Another environment's sample is not carried over.
  await page.getByRole("banner").getByLabel("Environment").selectOption("prod");
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("topup in the entity graph");
  await expect(page.getByLabel("Sample", { exact: true })).toHaveValue("");
});

test("after saving an entity that has probes, its probes are the way on (#217)", async ({ page }) => {
  await open(page);
  await page.getByLabel("Title").fill("Wallet top-up");
  await page.getByRole("button", { name: "Save topup" }).click();
  await page.getByRole("button", { name: "Write wallet/entities/topup.yaml" }).click();
  const saved = page.getByRole("status", { name: "Entity saved" });
  await expect(saved.getByRole("link", { name: "Open topup_completed" })).toHaveAttribute("href", "/probes?probe=topup_completed");
  await expect(saved.getByRole("link", { name: "Write a probe for topup" })).toBeVisible();
  expect((await new AxeBuilder({ page }).include("main").analyze()).violations).toEqual([]);
});
