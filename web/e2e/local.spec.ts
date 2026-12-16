import { test, expect } from "@playwright/test";
import { resolve } from "node:path";
test("local audit, evidence, usage, report, benchmark and settings", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await expect(page.getByRole("heading", { name: "GPT-6 Luna" })).toBeVisible();
  await button("New audit").click();
  await page
    .getByRole("dialog")
    .getByRole("combobox", { name: "Repository", exact: true })
    .selectOption("sample");
  await expect(
    page.getByRole("button", { name: "Start audit" }),
  ).toBeDisabled();
  await button("Quick").click();
  await button("Start audit").click();
  await expect(page.getByText("Report ready")).toBeVisible();
  await button("Findings (4)").click();
  await page.getByText("Mutable default argument").click();
  await expect(page.getByText(/fresh object/)).toBeVisible();
  const finding = page.locator("details.issue[open]");
  await expect(finding.locator("h4")).toHaveText([
    "Evidence",
    "Impact",
    "Recommendation",
    "Explanation",
  ]);
  await expect(finding.locator(".explanation")).toContainText(
    "Python creates the default once",
  );
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await finding
      .locator(".explanation")
      .evaluate(
        (el) => el.scrollHeight / parseFloat(getComputedStyle(el).lineHeight),
      ),
  ).toBeLessThanOrEqual(2.05);
  await page.setViewportSize({ width: 1280, height: 720 });
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export report" }).click();
  expect((await download).suggestedFilename()).toBe("cybershell-audit.md");
  await button("Benchmarks").click();
  await expect(page.getByText("Luna alone")).toBeVisible();
  await button("Agents").click();
  await page.getByRole("button", { name: /QA Checks/ }).click();
  await page.getByRole("textbox").fill("Check rounding behavior");
  await button("Save agent").click();
  await expect(
    page.getByText("Settings saved for future audits"),
  ).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: /QA Checks/ }).click();
  await expect(page.getByRole("textbox")).toHaveValue(
    "Check rounding behavior",
  );
  await page.keyboard.press("Escape");
  await button("Usage").click();
  await expect(page.getByText("Audit consumption")).toBeVisible();
  expect(errors).toEqual([]);
});
test("repository change clears consent", async ({ page }) => {
  await page.goto("/#Repositories");
  await page
    .getByRole("button", { name: "Import repository", exact: true })
    .click();
  await page.getByPlaceholder(/Projects/).fill(resolve("../tests"));
  await page.getByLabel(/I have permission/).check();
  await page.getByRole("button", { name: "Import and configure" }).click();
  const box = page.getByLabel(/I authorize/);
  await box.check();
  await page.getByRole("combobox").selectOption("sample");
  await expect(box).not.toBeChecked();
  await expect(
    page.getByRole("button", { name: "Start audit" }),
  ).toBeDisabled();
});
test("mobile navigation has no viewport overflow", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Toggle sidebar" }).click();
  await page.getByRole("button", { name: "Agents", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Verification" }),
  ).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
});
