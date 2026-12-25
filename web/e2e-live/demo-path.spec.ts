// Author: @SaadZarook
import { writeFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { Counter } from "./newcomer";

// owl demo, measured (#269): from the address it prints to the first result. The address opens on
// Validate in UAT with the planted top-up and a reason filled in, so the result is one press away.
// dev/measure/owl_demo.sh installs the wheel, starts owl demo and names the result file here.
// Counting rules: newcomer.ts.
const out = process.env["PROBEOWL_MEASURE_OUT"];

test.skip(out === undefined || process.env["PROBEOWL_MEASURE_PATH"] !== "demo", "measures owl demo's path: run dev/measure/owl_demo.sh");
test.use({ viewport: { width: 1440, height: 900 }, actionTimeout: 60_000 });

test("owl demo's address to its first result: the browser, counted and timed", async ({ page }) => {
  const count = new Counter(page);

  count.start("Open the address it prints");
  await count.open("/");
  await expect(page).toHaveURL(/\/validate\?.*value=tp_91f2c7$/);
  await expect(page.locator(".demo-banner")).toContainText("Invented data bundled with ProbeOwl. Nothing here is your system.");
  await expect(page.getByLabel("Any ID")).toHaveValue("tp_91f2c7");
  await expect(page.getByRole("button", { name: "Validate" })).toBeEnabled();
  count.end();

  count.start("First Validate");
  await count.click(page.getByRole("button", { name: "Validate" }));
  await expect(page.getByText("First failed expectation: The ledger has exactly one double entry")).toBeVisible();
  await expect(page.getByText("Failed", { exact: true }).first()).toBeVisible();
  count.end();

  writeFileSync(out ?? "", JSON.stringify(count.segments, null, 2));
});
