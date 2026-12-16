import { test, expect } from "@playwright/test";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

test("previewing SQL rules leaves Java and JS in scope and shows the large fix warning", async ({
  page,
  request,
}) => {
  const root = mkdtempSync(join(tmpdir(), "cs-polyglot-"));
  writeFileSync(
    join(root, "Totals.java"),
    'class Totals { boolean ok(String x){return x=="ok";} }',
  );
  writeFileSync(
    join(root, "orders.mjs"),
    "const zipCodes = ids.map(parseInt);",
  );
  writeFileSync(
    join(root, "cleanup.tsql.sql"),
    "SELECT TOP 2 * FROM [Orders];\nGO\nDELETE FROM [Orders];",
  );
  const response = await request.post("/api/projects", {
    headers: { "X-CyberShell": "local" },
    data: { authorized: true, path: root },
  });
  const { id } = await response.json();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "New audit", exact: true }).click();
  const modal = page.getByRole("dialog");
  await modal
    .getByRole("combobox", { name: "Repository", exact: true })
    .selectOption(id);
  await modal.getByRole("button", { name: "Quick", exact: true }).click();
  await expect(modal.getByLabel(/Compile Java in Docker/)).toBeVisible();
  await modal.getByText(/3 eligible files/).click();
  const preview = modal.getByRole("combobox", { name: /Preview by language/ });
  await preview.selectOption("Java");
  await expect(modal.locator(".language-rules")).toContainText(
    "Java string compared by reference",
  );
  await preview.selectOption("JavaScript");
  await expect(modal.locator(".language-rules")).toContainText(
    "Async callback in forEach",
  );
  await preview.selectOption("SQL");
  await expect(modal.locator(".scope-list code")).toHaveText([
    "cleanup.tsql.sql",
  ]);
  await expect(modal.locator(".scope-list")).toContainText("SQL Server syntax");
  await expect(modal.locator(".language-rules")).toContainText(
    "DELETE without a row filter",
  );
  expect(
    await modal.evaluate((el) => el.scrollWidth - el.clientWidth),
  ).toBeLessThanOrEqual(1);
  await modal.getByRole("button", { name: "Start audit" }).click();
  await expect(page.getByText("Report ready")).toBeVisible();
  await page.getByText("Findings (3)").click();
  await expect(
    page.getByText("Java string compared by reference", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("parseInt passed directly to map", { exact: true }),
  ).toBeVisible();
  const item = page
    .locator("details.issue")
    .filter({ hasText: "DELETE without a row filter" });
  await item.locator("summary").click();
  await expect(item.locator(".explanation")).toContainText(
    "deletion may cover the whole table",
  );
  await expect(item).toContainText("Large fix");
  await expect(
    item.getByRole("link", { name: "View code at line 3" }),
  ).toBeVisible();
  await item.getByRole("button", { name: "Fix it now" }).click();
  await expect(page.getByText("Start fix and review")).toBeDisabled();
});

test("Docker settings show the selected environment and image availability", async ({
  page,
}) => {
  await page.route("**/api/runtime?*", async (route) => {
    const res = await route.fetch();
    return route.fulfill({
      response: res,
      json: {
        ...(await res.json()),
        dockerTarget: "WSL · Ubuntu",
        dockerStatus: "Linux engine connected",
        dockerConnected: true,
        docker: false,
        webDocker: false,
        javaDocker: true,
      },
    });
  });
  await page.goto("/#Settings");
  const runners = page
    .locator("section")
    .filter({ has: page.getByRole("heading", { name: "Docker runners" }) })
    .last();
  await expect(runners).toContainText("WSL · Ubuntu");
  await expect(runners).toContainText("Linux engine connected");
  await expect(runners).toContainText("Java · Ready");
  await expect(runners).toContainText("JS, TS and Node · Missing image");
});
