// Author: @SaadZarook
import { expect, test } from "@playwright/test";

// Probe by example against owl serve and the seeded databases (#307): the examples are read by
// real draft test runs in UAT, and the backend proposes from the stored runs. tp_91f2b9 is the
// healthy top-up; tp_91f2c7 has no ledger rows, so the ledger is not Found in every example.

test("two top-ups read in UAT propose what held for both, and leave the ledger out", async ({ page }) => {
  test.setTimeout(120_000);
  await page.goto("/probes");
  await page.getByRole("button", { name: "Application" }).click();
  await page.getByRole("button", { name: /Wallet/ }).last().click();
  await expect(page.getByRole("button", { name: "Application" })).toContainText("Wallet");
  await page.getByLabel("Environment").selectOption("uat");
  await page.getByLabel("Open probe").selectOption("topup_completed");
  await expect(page.getByRole("heading", { name: "topup_completed" })).toBeVisible();
  await page.getByRole("tab", { name: "By example" }).click();
  await page.getByLabel(/^Example 1/).fill("tp_91f2b9");
  await page.getByLabel(/^Example 2/).fill("tp_91f2c7");
  await page.getByRole("button", { name: "Read the examples in UAT" }).click();

  const read = page.getByRole("region", { name: "Examples read" });
  await expect(read.getByRole("listitem")).toHaveText([/tp_91f2b9 · 4 of 4 Found/, /tp_91f2c7 · 3 of 4 Found/], { timeout: 60_000 });
  const proposed = page.getByRole("region", { name: "Proposed checks" });
  const amount = proposed.getByRole("listitem").filter({ hasText: "payment.amount == record.amount" });
  await expect(amount).toContainText("The provider payment's amount equals the top-up's amount");
  await expect(amount).toContainText("Held for 2 of 2");
  await expect(proposed).not.toContainText("ledger");
  const left = page.getByRole("region", { name: "Not proposed" });
  await expect(left).toContainText("Not Found in every example");
  await expect(left).toContainText("record.customer_email");
  // Nothing of a masked field's value reaches the screen.
  await expect(page.locator(".blocks-panel")).not.toContainText("[masked]");
  await expect(page.locator(".blocks-panel")).not.toContainText("@");
});
