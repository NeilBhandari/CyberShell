import { test, expect } from "@playwright/test";
test("large fixes require acknowledgment and preserve notes", async ({
  page,
}) => {
  await page.goto("/#Findings");
  const item = page
    .locator("details.issue")
    .filter({ hasText: "Duplicate dictionary key" })
    .first();
  await item.locator("summary").click();
  await expect(item).toContainText("Large fix");
  await item.getByRole("button", { name: "Fix it now" }).click();
  const dialog = page.getByRole("dialog");
  const start = dialog.getByText("Start fix and review");
  await expect(start).toBeDisabled();
  await dialog.getByLabel(/I understand/).check();
  await dialog.getByLabel(/Engineer notes/).fill("Keep the newer value.");
  await expect(start).toBeEnabled();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
});
test("export sample ZIP", async ({ page }) => {
  await page.goto("/#Repositories");
  await page
    .getByRole("button", { name: "Export", exact: true })
    .first()
    .click();
  await page.getByText("Preview ZIP contents").click();
  await expect(page.locator(".scope-list")).toContainText("basket.py");
  await expect(page.locator(".scope-list")).not.toContainText("settings.py");
  const result = page.waitForEvent("download");
  await page.getByText("Download ZIP").click();
  expect((await result).suggestedFilename()).toBe("orbit-api.zip");
});
test("configure a separate reviewer with a masked session key", async ({
  page,
}) => {
  let saved = false;
  await page.route("**/api/keys/anthropic", async (route) => {
    saved = route.request().postDataJSON().key === "example-key";
    await route.fulfill({ json: { configured: saved } });
  });
  await page.route("**/api/runtime?provider=anthropic", (route) =>
    route.fulfill({
      json: {
        installed: true,
        authenticated: saved,
        provider: "anthropic",
        reachable: saved,
        models: saved ? { "test-claude": [] } : {},
      },
    }),
  );
  await page.goto("/#Settings");
  await page.getByLabel("Enable secondary reviewer").check();
  const panel = page.locator(".connections").last();
  await panel.getByRole("button", { name: /Claude/ }).click();
  const input = panel.locator("input[type=password]");
  await input.fill("example-key");
  await panel.getByText("Use key").click();
  await expect(input).toHaveValue("");
  await panel.getByLabel("Reviewer model").selectOption("test-claude");
  await expect(
    page
      .locator(".connections")
      .first()
      .getByRole("button", { name: /ChatGPT/ }),
  ).toHaveAttribute("aria-pressed", "true");
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
