import { test, expect } from "@playwright/test";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";

test("read the sample and switch files on mobile", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/#Repositories");
  const sample = page.locator("section.card").filter({ hasText: "orbit-api" });
  await sample.getByRole("link", { name: "View code" }).click();
  await expect(page.locator(".source-lines")).toContainText("def add_item");
  await page.getByRole("link", { name: "test_basket.py" }).click();
  await expect(page.locator(".source-lines")).toContainText("def test_total");
  await page.getByRole("link", { name: "settings.py" }).click();
  await expect(page.locator(".source-lines")).toContainText("[REDACTED]");
  await expect(page.locator(".source-lines")).not.toContainText(
    "dummy-example-only",
  );
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
});

test("connect a local Git repo and trace a Quick finding to current code", async ({
  page,
}) => {
  const root = mkdtempSync(join(tmpdir(), "CyberShell demo "));
  execFileSync("git", ["init", "--quiet", root]);
  mkdirSync(join(root, "src"));
  const path = join(root, "src", "orders.py");
  const original =
    "def collect(order, items=[]):\n    items.append(order)\n    return items\n";
  writeFileSync(path, original);
  execFileSync("git", ["-C", root, "add", "src/orders.py"]);
  writeFileSync(join(root, "untracked.py"), "draft = 1");
  writeFileSync(join(root, ".env"), "excluded");
  await page.goto("/#Repositories");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await button("Import repository").click();
  await page.getByPlaceholder(/Projects/).fill('"' + root + '"');
  await page.getByLabel(/I have permission/).check();
  await button("Import and configure").click();
  await expect(
    page.getByRole("combobox").locator("option:checked"),
  ).toContainText("CyberShell demo");
  await button("Quick").click();
  await page.getByText(/eligible files/).click();
  await expect(page.locator(".scope-list")).toContainText("src/orders.py");
  await expect(page.locator(".scope-list")).not.toContainText("untracked.py");
  await expect(page.locator(".scope-panel")).toContainText(
    "ignored or outside Git scope",
  );
  await button("Start audit").click();
  await expect(page.getByText("Report ready")).toBeVisible();
  await button("Findings (1)").click();
  await page.getByText("Mutable default argument").click();
  await page.getByRole("link", { name: "View code at line 1" }).click();
  await expect(page.locator(".source-line.cited")).toContainText("def collect");
  await expect(page.locator(".file-list a")).toHaveCount(1);
  expect(readFileSync(path, "utf8")).toBe(original);
  writeFileSync(path, "def collect(order, items=None):\n    return items\n");
  await button("Refresh").click();
  await expect(page.getByText(/changed since the audit/)).toBeVisible();
  await expect(page.locator(".source-line.cited")).toHaveCount(0);
  await page.reload();
  await expect(page.locator(".source-lines")).toContainText("items=None");
  await button("Ask CyberShell").click();
  const chat = page.getByRole("region", { name: "Workspace chat" });
  const saved = await (await page.request.get("/api/state")).json();
  const run = saved.runs.find(
    (r: { name: string }) => r.name === root.split(/[\\/]/).at(-1),
  );
  await chat.getByLabel("Chat context").selectOption(run.id);
  await expect(chat.locator(".chat-source-status")).toContainText(
    "Source changed",
  );
  writeFileSync(path, original);
  await chat.getByRole("button", { name: "Preview" }).click();
  await expect(chat.locator(".chat-source-status")).toHaveCount(0);
  writeFileSync(path, "def collect(order, items=None):\n    return items\n");
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await chat.getByRole("button", { name: "Set up Quick audit" }).click();
  const dialog = page.getByRole("dialog", { name: "New audit" });
  await expect(
    dialog.getByRole("combobox", { name: "Repository", exact: true }),
  ).toHaveValue(run.project);
  await expect(dialog.locator(".modes .selected")).toHaveText("Quick");
  await expect(
    dialog.getByText("Local checks only. No model calls."),
  ).toBeVisible();
  await page.keyboard.press("Escape");
});
