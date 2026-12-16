import { test, expect } from "@playwright/test";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

test("activity and roles show saved permissions and source-free local outcomes", async ({
  page,
  request,
}) => {
  const denied = await request.post("/api/audits", {
    headers: { "X-CyberShell": "local" },
    data: { project: "sample", mode: "Standard", consent: false },
  });
  expect(denied.status()).toBe(400);
  await page.goto("/#Settings");
  const panel = page.getByRole("region", { name: "Security and activity" });
  await panel.getByRole("button", { name: "Agent permissions" }).click();
  await expect(panel.locator(".permission-line")).toHaveCount(7);
  await expect(panel.getByText("Masked locations only")).toBeVisible();
  await panel.getByRole("button", { name: "Activity log" }).click();
  const last = panel.locator(".activity-line").first();
  await expect(last).toContainText("Audit request");
  await expect(last).toContainText("Denied");
  const file = page.waitForEvent("download");
  await panel.getByRole("button", { name: "Export JSON" }).click();
  const log = JSON.parse(readFileSync(await (await file).path(), "utf8"));
  expect(log[0].outcome).toBe("Denied");
  expect(Object.keys(log[0]).sort()).toEqual([
    "action",
    "at",
    "outcome",
    "provider",
    "role",
    "run",
    "seq",
  ]);
  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: 830 });
    expect(
      await panel.evaluate((el) => el.scrollWidth - el.clientWidth),
    ).toBeLessThanOrEqual(1);
  }
});

test("running generated tests is separate, defaults off and resets with scope", async ({
  page,
  request,
}) => {
  const root = mkdtempSync(join(tmpdir(), "cs-review-"));
  writeFileSync(join(root, "example.py"), "def answer(): return 42");
  const project = await request.post("/api/projects", {
    headers: { "X-CyberShell": "local" },
    data: { authorized: true, path: root },
  });
  const { id } = await project.json();
  await page.route("**/api/runtime?*", async (route) => {
    const response = await route.fetch();
    return route.fulfill({
      response,
      json: { ...(await response.json()), docker: true, dockerConnected: true },
    });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "New audit", exact: true }).click();
  const modal = page.getByRole("dialog");
  const repo = modal.getByRole("combobox", { name: "Repository", exact: true });
  await repo.selectOption(id);
  await expect(modal.getByText(/1 eligible files/)).toBeVisible();
  const python = modal.getByLabel(/Run pytest in Docker/);
  const generated = modal.getByLabel(/Also run newly generated tests/);
  await python.check();
  await expect(generated).not.toBeChecked();
  await generated.check();
  await modal.getByRole("button", { name: "Deep", exact: true }).click();
  await expect(generated).not.toBeChecked();
  await generated.check();
  await python.uncheck();
  await expect(generated).toHaveCount(0);
  await python.check();
  await expect(generated).not.toBeChecked();
  await repo.selectOption("sample");
  await expect(modal.getByText(/contains masked lines/)).toBeVisible();
  await expect(python).toBeDisabled();
});
test("compact findings disclose the approved suite when fixing", async ({
  page,
  request,
}) => {
  const root = mkdtempSync(join(tmpdir(), "cs-approved-"));
  writeFileSync(
    join(root, "suite_example.py"),
    "def total(items=[]):\n    return sum(items)\n",
  );
  const headers = { "X-CyberShell": "local" };
  const project = await request.post("/api/projects", {
    headers,
    data: { authorized: true, path: root },
  });
  const { id } = await project.json();
  const started = await request.post("/api/audits", {
    headers,
    data: { project: id, mode: "Quick" },
  });
  const job = await started.json();
  await request.get("/api/audits/" + job.id + "/events");
  await page.route("**/api/state?*", async (route) => {
    const response = await route.fetch();
    const state = await response.json();
    for (const run of state.runs) {
      if (run.project === id) {
        run.generatedTests = true;
        run.generated = "";
        run.tests = [{ state: "Passed" }];
        run.executePython = true;
      }
    }
    await route.fulfill({ response, json: state });
  });
  await page.goto("/#Findings/Latest");
  const item = page
    .locator("details.issue")
    .filter({ hasText: "suite_example.py" })
    .filter({ hasText: "Mutable default argument" })
    .first();
  await item.locator("summary").click();
  await item.getByRole("button", { name: "Fix it now" }).click();
  await expect(page.getByRole("dialog")).toContainText(
    "Includes any generated tests approved for this audit",
  );
});
