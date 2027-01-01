// Author: @SaadZarook
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Request } from "@playwright/test";
import { expectNoOverflow } from "./overflow";

// The sample picker (#221): Pick a recent one lists an entity's newest root keys, beside Sample in
// the entity graph and beside the examples in probe by example. Nothing is read until it is
// pressed; in Production it needs a reason and a reference; it is never offered for a root key that
// is PII; and it shows the query that found them. The mocks answer as owl serve does.

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("mock-example-probes", "1"));
});

/** The listings the page asks for. */
function listings(page: Page): Request[] {
  const seen: Request[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().endsWith("/recent-subjects")) seen.push(request);
  });
  return seen;
}

async function openGraph(page: Page, application: RegExp, environment: string) {
  await page.goto("/probes/new-entity");
  await page.getByRole("button", { name: "Application" }).click();
  await page.getByRole("button", { name: application }).last().click();
  await page.getByRole("banner").getByLabel("Environment").selectOption(environment);
}

async function openByExample(page: Page, environment: "uat" | "prod" = "uat") {
  // A selection that was kept never reopens Production, so UAT is asked for and Production is chosen.
  await page.addInitScript(() => localStorage.setItem("probeowl.selection", JSON.stringify({ application: "wallet", environment: "uat" })));
  await page.goto("/probes");
  if (environment === "prod") await page.getByLabel("Environment").selectOption("prod");
  await page.getByLabel("Open probe").selectOption("topup_completed");
  await expect(page.getByRole("heading", { name: "topup_completed" })).toBeVisible();
  await page.getByRole("tab", { name: "By example" }).click();
}

const recent = (page: Page, title: string) => page.getByRole("region", { name: `Recent ${title} records` });

test("in the entity graph a recent visitor is picked as the sample, and nothing is read before the press", async ({ page }) => {
  const sent = listings(page);
  await openGraph(page, /Card access/, "uat");
  // No root table yet: there is nothing to list from, so the picker is not there.
  await expect(page.getByRole("button", { name: /^Pick a recent one/ })).toHaveCount(0);
  await page.getByRole("combobox", { name: "Root table" }).selectOption({ label: "access_db · visitor_profile" });
  const pick = page.getByRole("button", { name: "Pick a recent one in UAT" });
  await expect(pick).toBeEnabled();
  expect(sent).toHaveLength(0);

  await pick.click();
  const list = recent(page, "visitor_profile");
  await expect(list.getByRole("listitem").getByRole("button")).toHaveCount(8);
  await expect(list).toContainText("The 8 most recent by id. Recent, not checked: nothing here says a record is healthy.");
  expect(sent).toHaveLength(1);
  const body = sent[0]?.postDataJSON() as { environment: string; draft: string; investigation: { reason: string; reference?: string } };
  expect(sent[0]?.url()).toContain("/api/applications/card_access/entities/visitor_profile/recent-subjects");
  expect([body.environment, body.investigation.reason, body.investigation.reference]).toEqual(["uat", "proactive_check", undefined]);
  // The entity is not saved: the listing is asked for with the draft.
  expect(body.draft).toContain("entity: visitor_profile");

  await list.getByRole("button", { name: "VP00012931" }).click();
  await expect(page.getByLabel("Sample", { exact: true })).toHaveValue("VP00012931");
  await expect(page.getByRole("group", { name: /^Entity graph of / }).getByRole("button", { name: "Visitor profile Found" })).toBeVisible();
  await expect(list.getByRole("button", { name: /VP00012931/ })).toBeDisabled();
  expect(sent).toHaveLength(1);
});

test("the listing shows the query sent, its row cap and its index", async ({ page }) => {
  await openGraph(page, /Card access/, "uat");
  await page.getByRole("combobox", { name: "Root table" }).selectOption({ label: "access_db · visitor_profile" });
  await page.getByRole("button", { name: "Pick a recent one in UAT" }).click();
  const list = recent(page, "visitor_profile");
  await list.getByText("How these were found").click();
  await expect(list.getByLabel("The query sent")).toHaveText("SELECT id AS visitor_profile_id FROM visitor_profile ORDER BY id DESC LIMIT 11");
  await expect(list).toContainText("row cap 10 (one extra row is read to tell if there are more)");
  await expect(list).toContainText("index use: Index Seek on PRIMARY");
  await expect(list).toContainText("It reads the key and no other column.");
});

test("in Production it lists only on a press, with a reason and a reference", async ({ page }) => {
  const sent = listings(page);
  await openGraph(page, /Card access/, "prod");
  await page.getByRole("combobox", { name: "Root table" }).selectOption({ label: "access_db · visitor_profile" });
  const pick = page.getByRole("button", { name: "Pick a recent one in Production" });
  await expect(pick).toBeDisabled();
  await expect(pick).toHaveAccessibleDescription(/reason/);
  const lookups = page.getByRole("group", { name: "Production lookups" });
  await lookups.getByLabel("Reason").selectOption("incident");
  await expect(pick).toBeDisabled();
  await expect(pick).toHaveAccessibleDescription("In Production, a reason and a reference first.");
  await lookups.getByLabel("Reference").fill("ACCESS-311");
  await expect(pick).toBeEnabled();
  expect(sent).toHaveLength(0);
  await pick.click();
  await expect(recent(page, "visitor_profile").getByRole("listitem")).toHaveCount(8);
  const body = sent[0]?.postDataJSON() as { environment: string; investigation: { reason: string; reference: string } };
  expect([body.environment, body.investigation.reason, body.investigation.reference]).toEqual(["prod", "incident", "ACCESS-311"]);
});

test("it is not offered for a root key that is PII", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("mock-recent", "pii"));
  await openByExample(page);
  await expect(page.getByLabel(/^Example 1/)).toBeVisible();
  await expect(page.getByRole("button", { name: /^Pick a recent one/ })).toHaveCount(0);
});

test("in probe by example recent top-ups fill the examples, one press each", async ({ page }) => {
  const sent = listings(page);
  await openByExample(page);
  await page.getByRole("button", { name: "Pick a recent one in UAT" }).click();
  const list = recent(page, "Top-up");
  await expect(list).toContainText("The 10 most recent by created_at, from the last 7 days. Recent, not checked");
  for (const id of ["tp_91f2b9", "tp_aa0001", "tp_aa0002"]) await list.getByRole("button", { name: id }).click();
  await expect(page.getByLabel(/^Example 1/)).toHaveValue("tp_91f2b9");
  await expect(page.getByLabel(/^Example 2/)).toHaveValue("tp_aa0001");
  await expect(page.getByLabel(/^Example 3/)).toHaveValue("tp_aa0002");
  // Every example is filled: no further listing can be asked for until one is cleared.
  await expect(page.getByRole("button", { name: /^Pick a recent one/ })).toBeDisabled();
  expect(sent).toHaveLength(1);
  // A saved entity is listed from as it is: no draft is sent.
  expect((sent[0]?.postDataJSON() as { draft?: string }).draft).toBeUndefined();
  await page.getByRole("button", { name: "Read the examples in UAT" }).click();
  await expect(page.getByRole("region", { name: "Examples read" }).getByRole("listitem")).toHaveCount(3);
});

test("a refusal says why and what to do, and a listing with nothing says so", async ({ page }) => {
  await openByExample(page);
  await page.evaluate(() => localStorage.setItem("mock-recent", "refused"));
  await page.getByRole("button", { name: "Pick a recent one in UAT" }).click();
  const alert = page.getByRole("form", { name: "Examples" }).getByRole("alert");
  await expect(alert).toContainText("the lookup would read all of topups");
  await expect(alert).toContainText("type or paste an ID instead");
  await page.evaluate(() => localStorage.setItem("mock-recent", "empty"));
  await alert.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByText("No Top-up found in the last 7 days. Type or paste an ID instead.")).toBeVisible();
  await expect(page.getByRole("form", { name: "Examples" }).getByRole("alert")).toHaveCount(0);
});

test("the picker is used with the keyboard alone", async ({ page }) => {
  await openByExample(page);
  await page.getByRole("button", { name: "Pick a recent one in UAT" }).focus();
  await page.keyboard.press("Enter");
  const list = recent(page, "Top-up");
  await expect(list.getByRole("listitem")).toHaveCount(10);
  await list.getByRole("button", { name: "tp_91f2b9" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByLabel(/^Example 1/)).toHaveValue("tp_91f2b9");
});

for (const theme of ["light", "dark"] as const) {
  for (const width of [1440, 390]) {
    test(`the picker is axe clean and does not scroll sideways at ${width} px, ${theme}`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: theme });
      await page.setViewportSize({ width, height: 900 });
      await openByExample(page);
      await page.getByRole("button", { name: "Pick a recent one in UAT" }).click();
      const list = recent(page, "Top-up");
      await list.getByText("How these were found").click();
      await expect(list.getByLabel("The query sent")).toBeVisible();
      await expectNoOverflow(page, `the picker at ${width} px, ${theme}`);
      const results = await new AxeBuilder({ page }).analyze();
      expect(results.violations).toEqual([]);
    });
  }
}
