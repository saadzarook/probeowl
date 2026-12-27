// Author: @SaadZarook
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { expectNoOverflow } from "./overflow";

// Global search, the command palette (#38): Ctrl+K anywhere, / outside a text field, keyboard
// first, each result on its own screen in its own application, and never a silent environment
// change. Masked subjects show as [masked] and match nothing.
//
// Its UX pass (#285): nothing is selected before typing and no row that creates something is
// ever selected by itself; the empty state says what is here; scope is a two-option switch; every
// row says what it is; a pasted ID is offered to Inspect and Validate first. SHOTS=<folder> saves
// the palette in the demo at 1440 and 390, light and dark, for the PR.

const SHOTS = process.env["SHOTS"];

const palette = (page: Page) => page.getByRole("dialog");
const box = (page: Page) => palette(page).getByRole("combobox", { name: "Search" });

async function openWithKeys(page: Page) {
  // Once the app is up, so its shortcut listener is.
  await expect(page.getByRole("button", { name: /^Search/ })).toBeVisible();
  await page.keyboard.press("Control+k");
  await expect(box(page)).toBeFocused();
}

async function search(page: Page, text: string) {
  await box(page).fill(text);
  // The palette searches a moment after typing stops: the list is busy until it shows that search.
  await expect(palette(page).getByRole("listbox", { name: "Results" })).toHaveAttribute("aria-busy", "false");
}

test("Ctrl+K opens it, the arrows and Enter open a result, all from the keyboard", async ({ page }) => {
  await page.goto("/inspect");
  await openWithKeys(page);
  await search(page, "topup_comp");
  const listbox = palette(page).getByRole("listbox", { name: "Results" });
  await expect(listbox.getByRole("group", { name: "Probes" })).toBeVisible();
  const first = listbox.getByRole("option").first();
  await expect(first).toHaveAttribute("aria-selected", "true");
  await expect(box(page)).toHaveAttribute("aria-activedescendant", (await first.getAttribute("id")) ?? "");
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.keyboard.press("Enter");
  await expect(palette(page)).toHaveCount(0);
  await expect(page).toHaveURL(/\/probes\?probe=topup_completed$/);
  await expect(page.getByRole("heading", { name: "topup_completed" })).toBeVisible();
});

test("the arrows move through every group, and Escape closes it where it was opened", async ({ page }) => {
  await page.goto("/inspect");
  await page.getByRole("button", { name: /^Search/ }).click();
  await search(page, "top");
  const options = palette(page).getByRole("option");
  const count = await options.count();
  expect(count).toBeGreaterThan(2);
  await page.keyboard.press("ArrowDown");
  await expect(options.nth(1)).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("ArrowUp");
  await expect(options.nth(count - 1)).toHaveAttribute("aria-selected", "true"); // wraps around
  await page.keyboard.press("Escape");
  await expect(palette(page)).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Search/ })).toBeFocused();
});

test("/ opens it outside a text field, and is just a character inside one", async ({ page }) => {
  await page.goto("/inspect");
  await page.getByRole("button", { name: "Application" }).click();
  await page.getByRole("button", { name: /Card access/ }).last().click();
  const field = page.getByLabel("Identifier");
  await field.fill("C2045");
  await field.press("/");
  await expect(field).toHaveValue("C2045/");
  await expect(palette(page)).toHaveCount(0);
  await page.getByRole("heading", { name: "Inspect a subject" }).click();
  await page.keyboard.press("/");
  await expect(box(page)).toBeFocused();
});

test("a masked subject shows as [masked] and searching for it finds no run", async ({ page }) => {
  await page.goto("/runs");
  await openWithKeys(page);
  await search(page, "run_email");
  const runs = palette(page).getByRole("group", { name: "Runs" });
  await expect(runs.getByRole("option")).toHaveCount(1);
  await expect(runs.getByRole("option")).toContainText("[masked]");
  await search(page, "[masked]");
  await expect(palette(page).getByRole("group", { name: "Runs" })).toHaveCount(0);
});

test("a result in another application opens there, and says so when its environment differs", async ({ page }) => {
  await page.goto("/inspect");
  await page.getByRole("button", { name: "Application" }).click();
  await page.getByRole("button", { name: /Onboarding/ }).last().click();
  await page.getByRole("banner").getByLabel("Environment").selectOption("staging");
  await openWithKeys(page);
  await palette(page).getByRole("radio", { name: "All" }).check();
  await search(page, "Wallet");
  await palette(page).getByRole("group", { name: "Applications" }).getByRole("option", { name: /^Wallet/ }).click();
  // Wallet has no Staging: it opens in UAT, its first environment that isn't Production, and says so.
  await expect(page.getByRole("button", { name: "Application" })).toContainText("Wallet");
  await expect(page.getByRole("banner").getByLabel("Environment")).toHaveValue("uat");
  await expect(page.getByRole("status").filter({ hasText: "Wallet has no Staging: showing Wallet UAT." })).toBeVisible();
});

test("an application with nothing but Production opens there, and says it is Production", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("mock-prod-only-app", "1"));
  await page.goto("/inspect");
  await page.getByRole("banner").getByLabel("Environment").selectOption("uat");
  await openWithKeys(page);
  await palette(page).getByRole("radio", { name: "All" }).check();
  await search(page, "Settlements");
  await palette(page).getByRole("option", { name: /^Settlements/ }).click();
  await expect(page.getByRole("banner").getByLabel("Environment")).toHaveValue("prod");
  await expect(
    page.getByRole("status").filter({ hasText: "Settlements has no UAT: showing Settlements Production, which is Production." }),
  ).toBeVisible();
});

test("a result in the same environment opens with no notice, and the view stays in UAT", async ({ page }) => {
  await page.goto("/inspect");
  await page.getByRole("banner").getByLabel("Environment").selectOption("uat");
  await openWithKeys(page);
  await palette(page).getByRole("radio", { name: "All" }).check();
  await search(page, "access_db");
  await palette(page).getByRole("option", { name: /^access_db/ }).click();
  await expect(page).toHaveURL(/\/connectors\?connector=access_db$/);
  await expect(page.getByRole("button", { name: "Application" })).toContainText("Card access");
  await expect(page.getByRole("banner").getByLabel("Environment")).toHaveValue("uat");
  await expect(page.getByRole("region", { name: "Connector access_db" })).toBeVisible();
  await expect(page.locator(".switch-notice")).toHaveCount(0);
});

test("Inspect and Validate with the typed value fill the field, and nothing runs", async ({ page }) => {
  const runs: string[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && new URL(r.url()).pathname === "/api/runs") runs.push(r.url());
  });
  await page.goto("/inspect");
  await openWithKeys(page);
  await search(page, "tp_91f2c7");
  await palette(page).getByRole("option", { name: /^Validate this ID/ }).click();
  await expect(page).toHaveURL(/\/validate\?value=tp_91f2c7$/);
  await expect(page.getByLabel("Any ID")).toHaveValue("tp_91f2c7");
  expect(runs).toEqual([]);
});

test("recent items keep only what they are, never a run's subject", async ({ page }) => {
  await page.goto("/runs");
  await openWithKeys(page);
  await search(page, "run_draft");
  await palette(page).getByRole("group", { name: "Runs" }).getByRole("option").first().click();
  await expect(page).toHaveURL(/\/runs\?run=run_draft$/);
  await openWithKeys(page);
  const recent = palette(page).getByRole("group", { name: "Recent" });
  await expect(recent.getByRole("option").first()).toContainText("Run run_draf");
  const stored = await page.evaluate(() => localStorage.getItem("probeowl-search-recent") ?? "");
  expect(stored).toContain('"kind":"run"');
  expect(stored).not.toContain("tp_91f2b9"); // that run's subject
});

test("the guide's pages are searched too", async ({ page }) => {
  await page.goto("/inspect");
  await openWithKeys(page);
  await search(page, "slow to start");
  await expect(palette(page).getByRole("group", { name: "Guide" }).getByRole("option")).toContainText("owl serve is slow to start");
});

test("a typo doesn't list the guide pages that only mention the word", async ({ page }) => {
  await page.goto("/inspect");
  await openWithKeys(page);
  const pages = palette(page).getByRole("group", { name: "Guide" }).getByRole("option");
  // Typed right, the page that mentions the ledger in its text is found.
  await search(page, "ledger");
  await expect(pages).toHaveCount(1);
  await expect(pages.first()).toContainText("Reading a result");
  // One letter out, that page is not listed. (That the ledger itself is found is the backend's,
  // tested there and in the demo's exit check: these mocks match plainly.)
  await search(page, "leger");
  await expect(pages).toHaveCount(0);
  // A typo of a title's own word still finds its page.
  await search(page, "readng");
  await expect(pages).toHaveCount(1);
  await expect(pages.first()).toContainText("Reading a result");
});

test("markup in a guide page's title or text is shown as text, never made into elements", async ({ page }) => {
  await page.goto("/inspect");
  await openWithKeys(page);
  const pages = palette(page).getByRole("group", { name: "Guide" }).getByRole("option");
  // Found by its title, then by its text: both hold markup, written and escaped.
  for (const typed of ["shown as text", "never as a page"]) {
    await search(page, typed);
    await expect(pages, typed).toHaveCount(1);
    // The escaped tag is read back and shown as the characters it stands for.
    await expect(pages.first().locator(".palette-what"), typed).toHaveText('Shown as text <img src=x onerror="window.__markup=1">');
    // Nothing of the page became an element, and nothing in it ran.
    await expect(palette(page).locator("img, script, b"), typed).toHaveCount(0);
    expect(await page.evaluate(() => "__markup" in window), typed).toBe(false);
  }
});

test("the guide is matched loosely, by its titles and its text", async ({ page }) => {
  await page.goto("/inspect");
  await openWithKeys(page);
  const pages = palette(page).getByRole("group", { name: "Guide" }).getByRole("option");
  const cases: [string, string[]][] = [
    ["start slow", ["owl serve is slow to start the first time"]], // two words, out of order
    ["getting-started", ["Getting started"]], // a hyphen for the space
    ["gettingstarted", ["Getting started"]],
    ["troubleshoting", ["Troubleshooting"]], // a letter missing
    ["trouble shooting", ["Troubleshooting"]],
    ["expectation rule", ["Writing probes"]], // two words of its text
    ["probes", ["Writing probes", "Getting started"]], // the title before the text
  ];
  for (const [typed, titles] of cases) {
    await search(page, typed);
    await expect(pages, typed).toHaveCount(titles.length);
    for (const [at, title] of titles.entries()) await expect(pages.nth(at), typed).toContainText(title);
  }
  // A title is shown as its words, not as the markup MkDocs indexes it with.
  await search(page, "inspect owl validate");
  await expect(pages).toHaveCount(1);
  await expect(pages.first().locator(".palette-what")).toHaveText("owl validate and owl inspect");
  await search(page, "exit status & output");
  await expect(pages).toHaveCount(1);
  // Markup is not the page's words, a short word is never taken for another, and a typo is
  // allowed in a title only: a word of the text has to be typed as it is.
  for (const typed of ["code", "amp", "prob rulx", "ruel", "expectaton", "expectaton rule"]) {
    await search(page, typed);
    await expect(pages, typed).toHaveCount(0);
  }
});

test("nothing found, and a search that fails, each say so", async ({ page }) => {
  await page.goto("/inspect");
  await openWithKeys(page);
  await search(page, "zzzz-nothing");
  const nothing = palette(page).locator(".palette-nothing");
  await expect(nothing).toContainText(/No probe, entity, table or run in Wallet matches "zzzz-nothing"\./);
  // Two ways on: the guide, and every application.
  await expect(nothing.getByRole("link", { name: "Look in the guide" })).toHaveAttribute("href", "/guide/");
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await nothing.getByRole("button", { name: "Search all applications" }).click();
  await expect(palette(page).getByRole("radio", { name: "All" })).toBeChecked();
  await expect(nothing).toContainText('in any application matches "zzzz-nothing".');
  await expect(nothing.getByRole("button", { name: "Search all applications" })).toHaveCount(0);
  await search(page, "fail-search");
  const failed = palette(page).getByRole("alert");
  await expect(failed).toContainText("Search could not be run.");
  await expect(failed.getByRole("button", { name: "Retry" })).toBeVisible();
});

const selected = (page: Page) => palette(page).locator('[role="option"][aria-selected="true"]');

test("nothing is selected before typing, and Enter on an empty box does nothing", async ({ page }) => {
  await page.goto("/inspect");
  await openWithKeys(page);
  await expect(palette(page).getByRole("option").first()).toBeVisible();
  await expect(selected(page)).toHaveCount(0);
  await expect(box(page)).not.toHaveAttribute("aria-activedescendant");
  await page.keyboard.press("Enter");
  await expect(palette(page)).toBeVisible();
  await expect(page).toHaveURL(/\/inspect$/);
  // The arrows still reach every row.
  await page.keyboard.press("ArrowDown");
  await expect(palette(page).getByRole("option").first()).toHaveAttribute("aria-selected", "true");
});

test("a row that creates or changes something is never selected by itself", async ({ page }) => {
  await page.goto("/inspect");
  await openWithKeys(page);
  for (const typed of ["new", "reload"]) {
    await search(page, typed);
    await expect(palette(page).getByRole("group", { name: "Actions" }).getByRole("option").first()).toBeVisible();
    await expect(selected(page).filter({ has: page.locator(".palette-type", { hasText: "Action" }) })).toHaveCount(0);
  }
  // Only actions match: Enter opens nothing, and the arrows get there.
  await search(page, "new entity");
  await expect(selected(page)).toHaveCount(0);
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/inspect$/);
  await page.keyboard.press("ArrowDown");
  await expect(selected(page)).toContainText("New entity");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/probes\/new-entity$/);
});

test("before typing it lists this application's probes and entities, then the actions", async ({ page }) => {
  await page.goto("/inspect");
  await openWithKeys(page);
  const groups = palette(page).getByRole("listbox", { name: "Results" }).getByRole("group");
  await expect(groups).toHaveCount(3);
  await expect(groups.nth(0)).toHaveAccessibleName(/^Probes in Wallet/);
  await expect(groups.nth(1)).toHaveAccessibleName(/^Entities in Wallet/);
  await expect(groups.nth(2)).toHaveAccessibleName("Actions");
  await expect(groups.nth(0).getByRole("option").first()).toBeVisible();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await groups.nth(0).getByRole("option", { name: /^Top-up completed/ }).click();
  await expect(page).toHaveURL(/\/probes\?probe=topup_completed$/);
  // What was opened is first the next time.
  await openWithKeys(page);
  await expect(groups.nth(0)).toHaveAccessibleName("Recent");
});

test("in the demo its three things to try come before the probes, filled in and not run", async ({ page }) => {
  const runs: string[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && new URL(r.url()).pathname === "/api/runs") runs.push(r.url());
  });
  await page.addInitScript(() => localStorage.setItem("mock-demo", "1"));
  await page.goto("/probes");
  await openWithKeys(page);
  const groups = palette(page).getByRole("listbox", { name: "Results" }).getByRole("group");
  await expect(groups.nth(0)).toHaveAccessibleName("Try in the demo");
  await expect(groups.nth(0).getByRole("option")).toHaveCount(3);
  await expect(groups.nth(1)).toHaveAccessibleName(/^Probes in /);
  await groups.nth(0).getByRole("option", { name: /^Validate top-up tp_91f2c7/ }).click();
  await expect(page).toHaveURL(/\/validate\?entity=topup&probe=topup_completed&value=tp_91f2c7$/);
  await expect(page.getByLabel("Any ID")).toHaveValue("tp_91f2c7");
  expect(runs).toEqual([]);
});

test("scope is a switch of two, moved with the arrow keys", async ({ page }) => {
  await page.goto("/inspect");
  await openWithKeys(page);
  const here = palette(page).getByRole("radio", { name: "This application" });
  const all = palette(page).getByRole("radio", { name: "All" });
  await expect(palette(page).getByRole("group", { name: "Search in" }).getByRole("radio")).toHaveCount(2);
  await expect(here).toBeChecked();
  await here.focus();
  await page.keyboard.press("ArrowRight");
  await expect(all).toBeChecked();
  await search(page, "access_db");
  await expect(palette(page).getByRole("option", { name: /^access_db/ })).toBeVisible();
  await all.focus();
  await page.keyboard.press("ArrowLeft");
  await expect(here).toBeChecked();
  await expect(palette(page).getByRole("option", { name: /^access_db/ })).toHaveCount(0);
});

test("every row says what it is, and the keys are on screen", async ({ page }) => {
  await page.goto("/inspect");
  await openWithKeys(page);
  for (const typed of ["", "top", "slow to start"]) {
    if (typed !== "") await search(page, typed);
    // No row without a label, asked in one question: the list can still be filling in, and a
    // count of rows taken first would be compared with a count of labels taken later.
    await expect(palette(page).getByRole("option").first()).toBeVisible();
    await expect(palette(page).locator('[role="option"]:not(:has(.palette-type:not(:empty)))')).toHaveCount(0);
  }
  await search(page, "topup_comp");
  await expect(palette(page).getByRole("group", { name: "Probes" }).getByRole("option").first().locator(".palette-type")).toHaveText("Probe");
  await search(page, "slow to start");
  await expect(palette(page).getByRole("group", { name: "Guide" }).getByRole("option").first().locator(".palette-type")).toHaveText("Guide page");
  await expect(palette(page).locator(".palette-keys")).toHaveText("↑↓ move · Enter open · Esc close");
});

for (const pasted of ["tp_00000001", "nobody@example.com"]) {
  test(`a pasted ID is offered first, to the kind that has a probe: ${pasted}`, async ({ page }) => {
    await page.goto("/inspect");
    await openWithKeys(page);
    await search(page, pasted);
    const groups = palette(page).getByRole("listbox", { name: "Results" }).getByRole("group");
    await expect(groups.first()).toHaveAccessibleName("This ID");
    const rows = groups.first().getByRole("option");
    // Wallet has a Validate probe and no Inspect probe: Inspect is not offered (#219).
    await expect(rows).toHaveCount(1);
    await expect(rows.nth(0)).toContainText("Validate this ID");
    await expect(rows.nth(0)).toContainText(pasted);
    // Selected, since it only fills a field in: Enter opens Validate, and nothing runs.
    await expect(rows.nth(0)).toHaveAttribute("aria-selected", "true");
    await page.keyboard.press("Enter");
    await expect(page.getByLabel("Any ID")).toHaveValue(pasted);
  });
}

test("Validate this ID fills the field on Validate itself, and nothing runs", async ({ page }) => {
  const runs: string[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && new URL(r.url()).pathname === "/api/runs") runs.push(r.url());
  });
  await page.goto("/validate");
  await page.getByLabel("Any ID").fill("typed-before");
  await openWithKeys(page);
  await search(page, "tp_00000001");
  await palette(page).getByRole("option", { name: /^Validate this ID/ }).click();
  await expect(page.getByLabel("Any ID")).toHaveValue("tp_00000001");
  expect(runs).toEqual([]);
});

test("a plain word is searched for, and offered as an ID only last", async ({ page }) => {
  await page.goto("/inspect");
  await openWithKeys(page);
  await search(page, "topup");
  await expect(palette(page).getByRole("group", { name: "This ID" })).toHaveCount(0);
  await expect(palette(page).getByRole("option").last()).toContainText('Validate "topup"');
});

for (const theme of ["light", "dark"] as const) {
  for (const width of [1440, 390]) {
    test(`the palette in the demo, ${theme} at ${width}: a backdrop, no sideways scroll, axe clean`, async ({ page }) => {
      await page.addInitScript(() => localStorage.setItem("mock-demo", "1"));
      await page.emulateMedia({ colorScheme: theme });
      await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
      await page.goto("/validate");
      await expect(page.locator(".demo-banner")).toBeVisible();
      await page.getByRole("button", { name: /^Search/ }).click();
      await expect(box(page)).toBeFocused();
      await expect(palette(page).getByRole("group", { name: "Try in the demo" })).toBeVisible();
      // The page behind is dimmed well past a dialog's backdrop, and blurred.
      const backdrop = await page.locator(".palette-overlay").evaluate((el) => {
        const style = getComputedStyle(el);
        return { alpha: Number(/[\d.]+\)$/.exec(style.backgroundColor)?.[0].slice(0, -1) ?? "1"), blur: style.backdropFilter };
      });
      expect(backdrop.alpha).toBeGreaterThanOrEqual(0.7);
      expect(backdrop.blur).toContain("blur");
      if (width === 1440) {
        // Clear of the demo's banner, and no wider than 560.
        const top = await palette(page).evaluate((el) => el.getBoundingClientRect().top);
        const bannerEnd = await page.locator(".demo-banner").evaluate((el) => el.getBoundingClientRect().bottom);
        expect(top).toBeGreaterThanOrEqual(bannerEnd);
        expect(await palette(page).evaluate((el) => el.getBoundingClientRect().width)).toBeLessThanOrEqual(560);
      }
      const states: [string, string][] = [["1-empty", ""], ["2-ledger", "ledger"], ["3-typo", "leger"], ["4-id", "tp_91f2c7"], ["5-nothing", "top up"]];
      for (const [name, typed] of states) {
        if (typed !== "") await search(page, typed);
        await expectNoOverflow(page, `the palette, ${name}, ${theme} ${width}`);
        expect((await new AxeBuilder({ page }).analyze()).violations, name).toEqual([]);
        if (SHOTS) await page.screenshot({ path: `${SHOTS}/after-${name}-${width}-${theme}.png` });
      }
    });
  }
}
