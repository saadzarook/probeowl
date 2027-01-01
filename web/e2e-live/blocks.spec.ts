// Author: @SaadZarook
import { expect, test } from "@playwright/test";

// Blocks against the real parser (#300): the browser tests on mocks replay the backend's answers;
// here owl serve reads the example probe's rules itself and writes the changed one. Nothing is
// saved, and no lookup runs.

test("a block read and changed by the real parser rewrites its own rule in the YAML", async ({ page }) => {
  test.setTimeout(120_000);
  await page.goto("/probes");
  await page.getByRole("button", { name: "Application" }).click();
  await page.getByRole("button", { name: /Card access/ }).last().click();
  await expect(page.getByRole("button", { name: "Application" })).toContainText("Card access");
  await page.getByLabel("Open probe").selectOption("visitor_cards");
  await expect(page.getByRole("heading", { name: "visitor_cards" })).toBeVisible();

  await page.getByRole("tab", { name: "Blocks" }).click();
  const first = page.getByRole("group", { name: "At most 1 card is active" });
  await expect(first.locator("code")).toHaveText("count(cards where status == 'active') <= 1");
  await expect(page.getByRole("group", { name: "Every active card has valid_to after now" })).toBeVisible();
  await expect(page.getByRole("group", { name: "Every card has the same status on the door controller" })).toBeVisible();

  // A number no mock was written for: only the parser can word it.
  const number = first.getByLabel("Number");
  await number.fill("7");
  await number.press("Enter");
  const changed = page.getByRole("group", { name: "At most 7 cards are active" });
  await expect(changed.locator("code")).toHaveText("count(cards where status == 'active') <= 7");
  // The title a person wrote is kept, and the YAML holds the new rule on its own line.
  await expect(changed.getByLabel("Title, which a result leads with")).toHaveValue("At most one active card");
  await page.getByRole("tab", { name: "YAML", exact: true }).click();
  const yaml = page.getByLabel("Probe YAML");
  await expect(yaml).toContainText("- rule: count(cards where status == 'active') <= 7");
  await expect(yaml).toContainText("title: At most one active card");
  await expect(yaml).toContainText("- rule: all(cards where status == 'active', valid_to > now())");
});
