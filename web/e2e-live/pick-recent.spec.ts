// Author: @SaadZarook
import { expect, test } from "@playwright/test";

// The sample picker against owl serve and the seeded databases (#221): the listing is one real
// query on SQL Server, through the real statement guard and plan check. Top-ups are a Transaction
// table, so it is read within 7 days by the index on its time column.

test("recent top-ups are listed from SQL Server in UAT, with the query, its cap and its index", async ({ page }) => {
  test.setTimeout(120_000);
  await page.goto("/probes");
  await page.getByRole("button", { name: "Application" }).click();
  await page.getByRole("button", { name: /Wallet/ }).last().click();
  await expect(page.getByRole("button", { name: "Application" })).toContainText("Wallet");
  await page.getByLabel("Environment").selectOption("uat");
  await page.getByLabel("Open probe").selectOption("topup_completed");
  await expect(page.getByRole("heading", { name: "topup_completed" })).toBeVisible();
  await page.getByRole("tab", { name: "By example" }).click();
  await page.getByRole("button", { name: "Pick a recent one in UAT" }).click();

  const list = page.getByRole("region", { name: "Recent Top-up records" });
  await expect(list).toContainText("most recent by created_at, from the last 7 days", { timeout: 60_000 });
  const ids = await list.getByRole("listitem").allInnerTexts();
  expect(ids.length).toBeGreaterThan(0);
  expect(ids.length).toBeLessThanOrEqual(10);
  for (const id of ids) expect(id).toMatch(/^tp_[0-9a-z]{6}$/);
  await list.getByText("How these were found").click();
  await expect(list.getByLabel("The query sent")).toHaveText("SELECT TOP (11) id AS topup_id FROM topups WHERE created_at >= ? ORDER BY created_at DESC OPTION (MAXDOP 1)");
  await expect(list).toContainText("row cap 10 (one extra row is read to tell if there are more)");
  await expect(list).toContainText(/index use: .*ix_topups_created_at/);
  // The key and nothing else: no customer's email reaches the screen.
  await expect(list).not.toContainText("@");

  await list.getByRole("button", { name: ids[0] ?? "" }).click();
  await expect(page.getByLabel(/^Example 1/)).toHaveValue(ids[0] ?? "");
});
