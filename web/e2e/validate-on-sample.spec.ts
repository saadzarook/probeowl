// Author: @SaadZarook
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// Validate on the sample (#168), against the mocks: the sample an entity was built against in the
// graph is kept for the session, and a Validate probe saved for that entity offers to run on it.
// Validate opens filled in; nothing runs until a reason is given and Validate is pressed.

/** As the graph keeps it when topup is written with the sample tp_91f2c7 in this environment. */
function withSample(page: Page, environment: string) {
  return page.addInitScript((env) => sessionStorage.setItem("probeowl:entity-sample:wallet:topup", JSON.stringify({ value: "tp_91f2c7", environment: env })), environment);
}

/** Open topup_completed, a Validate probe of topup, in this environment, change it and save it. */
async function saveProbe(page: Page, environment: string) {
  await page.goto("/probes");
  await page.getByRole("banner").getByLabel("Environment").selectOption(environment);
  await page.getByLabel("Open probe").selectOption("topup_completed");
  await expect(page.getByRole("heading", { name: "topup_completed" })).toBeVisible();
  await page.getByLabel("Owner").fill("wallet-team");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByLabel("Diff of wallet/probes/topup_completed.yaml")).toBeVisible();
  // In Production a plan check that could not run asks for the tick first.
  if (environment === "prod") await dialog.getByRole("checkbox", { name: "Save without plan check" }).check();
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(dialog.getByRole("status")).toContainText("Saved wallet/probes/topup_completed.yaml");
  return dialog;
}

test("a saved Validate probe runs on its entity's sample: Validate opens filled in, and runs only when asked", async ({ page }) => {
  await withSample(page, "uat");
  const runs: unknown[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().endsWith("/api/runs")) runs.push(r.postDataJSON());
  });
  const dialog = await saveProbe(page, "uat");
  const link = dialog.getByRole("link", { name: "Validate on the sample" });
  await expect(dialog).toContainText("tp_91f2c7, the subject topup was built against");
  expect((await new AxeBuilder({ page }).include("dialog").analyze()).violations).toEqual([]);
  await link.click();

  await expect(page).toHaveURL(/\/validate\?entity=topup&probe=topup_completed$/);
  // The sample travels in the page's state, never in the URL.
  expect(page.url()).not.toContain("tp_91f2c7");
  const form = page.getByRole("form", { name: "Validate" });
  await expect(form.getByLabel("Any ID")).toHaveValue("tp_91f2c7");
  await expect(form.getByLabel("Entity")).toHaveValue("topup");
  await expect(form.getByLabel("Probe")).toHaveValue("topup_completed");
  await expect(form.getByRole("button", { name: "Validate" })).toBeDisabled();
  expect(runs).toHaveLength(0);

  await form.getByLabel("Reason").selectOption("incident");
  await form.getByRole("button", { name: "Validate" }).click();
  await expect(page.getByRole("region", { name: "Run result" })).toBeVisible();
  expect(runs).toHaveLength(1);
  expect(runs[0]).toMatchObject({ application: "wallet", environment: "uat", probe: "topup_completed", value: "tp_91f2c7", investigation: { reason: "incident" } });
});

test("in Production, Validate on the sample still asks for a reference before it runs", async ({ page }) => {
  await withSample(page, "prod");
  const dialog = await saveProbe(page, "prod");
  await dialog.getByRole("link", { name: "Validate on the sample" }).click();
  const form = page.getByRole("form", { name: "Validate" });
  await expect(form.getByLabel("Any ID")).toHaveValue("tp_91f2c7");
  await form.getByLabel("Reason").selectOption("incident");
  await expect(form.getByRole("button", { name: "Validate" })).toBeDisabled();
  await expect(form.getByRole("button", { name: "Validate" })).toHaveAccessibleDescription("To validate: a reference.");
});

test("a sample looked up in another environment says where, and offers no link", async ({ page }) => {
  await withSample(page, "uat");
  const dialog = await saveProbe(page, "prod");
  await expect(dialog).toContainText("Its sample was looked up in UAT: choose UAT in the top bar to validate on it.");
  await expect(dialog.getByRole("link", { name: "Validate on the sample" })).toHaveCount(0);
});

test("with no sample in this session, saving offers nothing more", async ({ page }) => {
  const dialog = await saveProbe(page, "uat");
  await expect(dialog.getByRole("link", { name: "Validate on the sample" })).toHaveCount(0);
  await expect(dialog).not.toContainText("sample");
});

test("an entity written in the graph keeps its sample for the session", async ({ page }) => {
  await page.goto("/probes/new-entity");
  await page.getByRole("button", { name: "Application" }).click();
  await page.getByRole("button", { name: /Card access/ }).last().click();
  await page.getByRole("banner").getByLabel("Environment").selectOption("uat");
  await page.getByRole("combobox", { name: "Root table" }).selectOption({ label: "access_db · visitor_profile" });
  await page.getByLabel("Sample", { exact: true }).fill("VP00012931");
  await page.getByRole("region", { name: "Follow a key" }).getByRole("button", { name: "Add cards" }).click();
  await expect(page.getByText("Every location passes its save checks.")).toBeVisible();
  await page.getByRole("button", { name: "Create visitor_profile" }).click();
  await page.getByRole("button", { name: "Write card-access/entities/visitor_profile.yaml" }).click();
  await expect(page.getByRole("status", { name: "Entity created" })).toBeVisible();
  expect(await page.evaluate(() => sessionStorage.getItem("probeowl:entity-sample:card_access:visitor_profile"))).toBe(JSON.stringify({ value: "VP00012931", environment: "uat" }));
});

const SHOTS = process.env["SHOTS"];
for (const theme of ["light", "dark"] as const) {
  for (const width of [1440, 390]) {
    test(`Validate on the sample at ${width}, ${theme}: axe clean, nothing scrolls sideways`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: theme });
      await page.setViewportSize({ width, height: 900 });
      await withSample(page, "uat");
      const dialog = await saveProbe(page, "uat");
      await expect(dialog.getByRole("link", { name: "Validate on the sample" })).toBeVisible();
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/saved-${theme}-${width}.png` });
      await dialog.getByRole("link", { name: "Validate on the sample" }).click();
      await expect(page.getByRole("form", { name: "Validate" }).getByLabel("Any ID")).toHaveValue("tp_91f2c7");
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
      expect((await new AxeBuilder({ page }).include("main").analyze()).violations).toEqual([]);
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/validate-${theme}-${width}.png`, fullPage: true });
    });
  }
}
