import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";

test("paired examples, a fresh offline score, and blind reviewer costs", async ({
  page,
}) => {
  await page.goto("/#Benchmarks");
  await page.getByRole("button", { name: "Detection accuracy" }).click();
  await expect(page.locator(".depth-facts")).toContainText("107 / 120");
  await expect(page).toHaveURL(/#Benchmarks\/accuracy$/);
  await page.reload();
  await expect(page.locator(".depth-bar")).toHaveCount(10);
  await expect(page.getByText("13 matching cases")).toBeVisible();
  await page.getByLabel("Example language").selectOption("Python");
  await page.getByLabel("Example outcome").selectOption("Gains");
  await page.locator(".depth-cases summary").first().click();
  await expect(page.locator(".depth-code").first()).toContainText(
    "Corrected control",
  );
  await expect(page.locator(".depth-code .target").first()).toBeVisible();
  await page.getByRole("button", { name: "Run locally" }).click();
  await expect(page.getByText(/Local result ·/)).toBeVisible({
    timeout: 20000,
  });
  const save = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export JSON" }).click();
  const data = JSON.parse(readFileSync(await (await save).path(), "utf8"));
  expect(data.current.calls).toBe(0);
  expect(data.current.summary.hits).toBe(107);
  await page.setViewportSize({ width: 375, height: 812 });
  const fits = () =>
    page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
  expect(await fits()).toBe(true);
  await page.getByRole("button", { name: "Reviewer impact" }).click();
  await expect(page.locator(".depth-facts")).toContainText("1 / 15");
  await expect(page.locator(".depth-votes")).toContainText("orbit-api");
  await expect(page.locator(".depth-votes")).toContainText("test_basket.py:1");
  expect(await fits()).toBe(true);
  await page.getByLabel("Input price").fill("1");
  await page.getByLabel("Cached price").fill("0");
  await page.getByLabel("Output price").fill("2");
  await expect(page.getByRole("row", { name: /Team total/ })).toContainText(
    "$0.1788",
  );
  await page.getByLabel("Reviewer recording").selectOption("old");
  await expect(page.locator(".depth-facts")).toContainText("Unmeasured");
  await expect(page.locator(".depth-votes")).toHaveCount(0);
});
