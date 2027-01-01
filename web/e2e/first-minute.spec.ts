// Author: @SaadZarook
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { expectNoOverflow } from "./overflow";

// Someone who runs a teammate's probes and writes none (#219): the app opens where the probes
// are, search offers only what can run the ID, and a result can be pasted into a ticket.

const palette = (page: Page) => page.getByRole("dialog");

async function searchFor(page: Page, typed: string) {
  // Once the app is up, so its shortcut listener is.
  await expect(page.getByRole("button", { name: /^Search/ })).toBeVisible();
  await page.keyboard.press("Control+k");
  await palette(page).getByRole("combobox", { name: "Search" }).fill(typed);
  await expect(palette(page).getByRole("listbox", { name: "Results" })).toHaveAttribute("aria-busy", "false");
  await expect(palette(page).getByRole("option").first()).toBeVisible();
}

async function chooseCardAccess(page: Page) {
  await page.getByRole("button", { name: "Application" }).click();
  await page.getByRole("button", { name: /Card access/ }).last().click();
}

test("with one Validate probe and no Inspect probe, the app opens on Validate, and search fills an ID in there", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/validate$/);
  await expect(page.getByLabel("Probe")).toHaveValue("topup_completed");

  // The right shape for a top-up, and no stored run is about it: the offer comes first.
  await searchFor(page, "tp_zz9999");
  const offered = palette(page).getByRole("group", { name: "This ID" }).getByRole("option");
  // Inspect has no probe in Wallet: it is not offered, first or at all.
  await expect(offered).toHaveCount(1);
  await expect(offered.first()).toContainText("Validate this ID");
  await expect(palette(page).getByRole("option", { name: /Inspect/ })).toHaveCount(0);
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/validate/);
  await expect(page.getByLabel("Any ID")).toHaveValue("tp_zz9999");
});

test("with only an Inspect probe, the app opens on Inspect, and search offers Inspect alone", async ({ page }) => {
  await page.goto("/validate");
  await chooseCardAccess(page);
  await page.goto("/");
  await expect(page).toHaveURL(/\/inspect$/);
  await expect(page.getByLabel("Probe")).toHaveValue("visitor_cards");

  await searchFor(page, "C204518");
  const offered = palette(page).getByRole("group", { name: "This ID" }).getByRole("option");
  await expect(offered).toHaveCount(1);
  await expect(offered.first()).toContainText("Inspect this ID");
  await expect(palette(page).getByRole("option", { name: /Validate/ })).toHaveCount(0);
});

test.describe("an application with a probe of each kind", () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem("mock-wallet-inspect-probe", "1"));
  });

  test("opens on Inspect until one is run, then on the kind last run", async ({ page }) => {
    await page.goto("/");
    await expect(page).toHaveURL(/\/inspect$/);

    await page.goto("/validate");
    await page.getByRole("main").getByLabel("Environment").selectOption("uat");
    await page.getByLabel("Any ID").fill("tp_91f2c7");
    await page.getByLabel("Reason").selectOption("incident");
    await page.getByRole("button", { name: "Validate" }).click();
    await expect(page.getByRole("region", { name: "Run result" })).toBeVisible();

    await page.goto("/");
    await expect(page).toHaveURL(/\/validate$/);
  });

  test("a kind last run that has no probe any more is not where it opens", async ({ page }) => {
    await page.addInitScript(() => {
      localStorage.removeItem("mock-wallet-inspect-probe");
      localStorage.setItem("probeowl-last-kind", JSON.stringify({ wallet: "inspect" }));
    });
    await page.goto("/");
    await expect(page).toHaveURL(/\/validate$/);
  });

  test("search offers both for an ID either takes, Inspect first", async ({ page }) => {
    await page.goto("/validate");
    await searchFor(page, "tp_zz9999");
    const offered = palette(page).getByRole("group", { name: "This ID" }).getByRole("option");
    await expect(offered).toHaveCount(2);
    await expect(offered.nth(0)).toContainText("Inspect this ID");
    await expect(offered.nth(1)).toContainText("Validate this ID");
  });
});

test("an ID no probe's pattern takes is still offered where there is a probe, never where there is none", async ({ page }) => {
  await page.goto("/validate");
  await searchFor(page, "tp_00000001");
  const offered = palette(page).getByRole("group", { name: "This ID" }).getByRole("option");
  await expect(offered).toHaveCount(1);
  await expect(offered.first()).toContainText("Validate this ID");
  // With what an ID there looks like, said in words and never as the pattern.
  await expect(offered.first()).toContainText("tp_00000001 · topup_id looks like tp_ then 6 lowercase letters or digits");
  await expect(offered.first()).not.toContainText("[0-9a-z]");
});

test("an ID that fits a pattern is offered with no hint", async ({ page }) => {
  await page.goto("/validate");
  await searchFor(page, "tp_zz9999");
  const offered = palette(page).getByRole("group", { name: "This ID" }).getByRole("option");
  await expect(offered.first()).toContainText("Validate this ID");
  await expect(offered.first()).not.toContainText("looks like");
});

for (const theme of ["light", "dark"] as const) {
  for (const width of [1440, 390]) {
    test(`the hint fits its row, ${theme} at ${width}: no sideways scroll, axe clean`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: theme });
      await page.setViewportSize({ width, height: 900 });
      await page.goto("/validate");
      await searchFor(page, "tp_00000001");
      const row = palette(page).getByRole("group", { name: "This ID" }).getByRole("option").first();
      await expect(row).toContainText("looks like");
      // The row stays inside the palette, and the palette inside the screen.
      const [rowBox, paletteBox] = [await row.boundingBox(), await palette(page).boundingBox()];
      expect((rowBox?.x ?? 0) + (rowBox?.width ?? 0)).toBeLessThanOrEqual((paletteBox?.x ?? 0) + (paletteBox?.width ?? 0) + 1);
      expect((paletteBox?.x ?? 0) + (paletteBox?.width ?? 0)).toBeLessThanOrEqual(width);
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      if (process.env["SHOTS"]) await page.screenshot({ path: `${process.env["SHOTS"]}/hint-${theme}-${width}.png` });
    });
  }
}

test.describe("Copy summary", () => {
  test.use({ permissions: ["clipboard-read", "clipboard-write"] });

  test("copies a failed Validate as text for a ticket: the result, the failed check and each location", async ({ page }) => {
    await page.goto("/validate");
    await page.getByRole("main").getByLabel("Environment").selectOption("uat");
    await page.getByLabel("Any ID").fill("tp_91f2c7");
    await page.getByLabel("Reason").selectOption("incident");
    await page.getByLabel(/^Reference/).fill("WALLET-482");
    await page.getByRole("button", { name: "Validate" }).click();
    const result = page.getByRole("region", { name: "Run result" });
    // Not while it is running: there is no result to copy yet.
    await expect(result.getByText("Failed", { exact: true })).toBeVisible();
    await result.getByRole("button", { name: "Copy summary" }).click();
    await expect(result.getByText("Copied: the result, for a ticket.")).toBeVisible();

    // Windows' clipboard gives the line ends back as CRLF.
    const copied = (await page.evaluate(() => navigator.clipboard.readText())).replaceAll("\r\n", "\n");
    const lines = copied.split("\n");
    expect(lines[0]).toBe("Top-up completed on tp_91f2c7: Failed");
    // The environment, the time and the run's ID: a ticket can point back to the audited run.
    expect(lines[1]).toMatch(/^Wallet · UAT · \d{4}-\d\d-\d\d \d\d:\d\d:\d\d UTC · run \S+$/);
    expect(lines[2]).toBe("Reason: Incident · Reference: WALLET-482");
    expect(copied).toMatch(/^Checks: 1 failed, \d+ passed, \d+ skipped$/m);
    expect(copied).toContain("- Failed: The ledger has exactly one double entry");
    expect(copied).toMatch(/^- Ledger[^\n]*: Missing/m);
    expect(copied).toMatch(/^- Top-up record: Found/m);
    // The result only: no query, no parameter of one, and no command.
    expect(copied).not.toMatch(/SELECT|GET \/|owl validate|lt_55e1a0/);
  });

  test("a masked subject is masked in the summary too", async ({ page }) => {
    await page.goto("/runs?run=run_card");
    const result = page.getByRole("region", { name: "Inspect result" });
    await expect(result.getByRole("heading", { name: /Visitor cards on/ })).toBeVisible();
    const shown = await result.innerText();
    await result.getByRole("button", { name: "Copy summary" }).click();
    // Windows' clipboard gives the line ends back as CRLF.
    const copied = (await page.evaluate(() => navigator.clipboard.readText())).replaceAll("\r\n", "\n");
    expect(copied.split("\n")[0]).toMatch(/^Visitor cards on /);
    // Nothing is in the summary that the result on screen does not show, and no address.
    expect(copied).not.toMatch(/@/);
    for (const word of copied.match(/\[masked\]/g) ?? []) expect(shown).toContain(word);
  });

  test("when the browser refuses the clipboard, the summary is shown to select", async ({ page, context }) => {
    await context.clearPermissions();
    await page.addInitScript(() => {
      Object.defineProperty(navigator, "clipboard", { value: { writeText: () => Promise.reject(new Error("denied")) }, configurable: true });
    });
    await page.goto("/runs?run=run_card");
    const result = page.getByRole("region", { name: "Inspect result" });
    await result.getByRole("button", { name: "Copy summary" }).click();
    await expect(result.getByRole("alert").filter({ hasText: "would not copy" })).toContainText("Visitor cards on");
  });

  for (const theme of ["light", "dark"] as const) {
    for (const width of [1440, 390]) {
      test(`the button fits the result, ${theme} at ${width}: no sideways scroll, axe clean`, async ({ page }) => {
        await page.emulateMedia({ colorScheme: theme });
        await page.setViewportSize({ width, height: 900 });
        await page.goto("/runs?run=run_card");
        const result = page.getByRole("region", { name: "Inspect result" });
        await result.getByRole("button", { name: "Copy summary" }).click();
        await expect(result.getByText("Copied: the result, for a ticket.")).toBeVisible();
        await expectNoOverflow(page, `the result at ${width}`);
        expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
        if (process.env["SHOTS"]) await page.screenshot({ path: `${process.env["SHOTS"]}/summary-${theme}-${width}.png` });
      });
    }
  }
});
