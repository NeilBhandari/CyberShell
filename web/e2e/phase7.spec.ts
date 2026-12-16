import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";

test("the guide opens actual source, a finding and a report without starting work", async ({
  page,
}) => {
  const writes: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST") writes.push(request.url());
  });
  await page.goto("/#Overview");
  const help = page.locator('button[title="Help"]');
  await help.click();
  const guide = page.getByRole("dialog");
  await guide.getByRole("button", { name: /Browse the sample code/ }).click();
  await expect(page.getByLabel("File contents")).toBeVisible();
  await help.click();
  const download = page.waitForEvent("download");
  await guide.getByRole("link", { name: /Download the report/ }).click();
  const report = readFileSync(await (await download).path(), "utf8");
  expect(report).toContain("orbit-api");
  expect(report).toContain("0 model attempts");
  const inspect = guide.getByRole("button", { name: /Inspect a finding/ });
  const issue = await inspect.locator("small").innerText();
  await inspect.click();
  await expect(page).toHaveURL(/\/finding\//);
  await expect(page.locator("details[open]").first()).toContainText(issue);
  await expect(
    page.locator("details[open] .explanation").first(),
  ).toBeVisible();
  await page.setViewportSize({ width: 375, height: 812 });
  await page.getByLabel("Toggle sidebar").click();
  await help.click();
  expect(await guide.evaluate((el) => el.scrollWidth - el.clientWidth)).toBe(0);
  await guide.getByRole("button", { name: /Run Quick again/ }).click();
  await expect(
    guide.getByRole("combobox", { name: "Repository", exact: true }),
  ).toHaveValue("sample");
  await expect(guide.locator(".modes .selected")).toHaveText("Quick");
  await expect(
    guide.getByRole("button", { name: "Start audit" }),
  ).toBeEnabled();
  expect(writes).toEqual([]);
});

test("the guide can inspect an older Quick run when the overview only loads counts", async ({
  page,
}) => {
  await page.route(
    "**/api/state*",
    async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const quick = data.runs.find(
        (r: any) =>
          r.project === "sample" &&
          r.mode === "Quick" &&
          !r.fix &&
          !r.benchmark &&
          r.state === "Completed",
      );
      quick.openCount = quick.findings.length || quick.openCount;
      quick.findings = [];
      await route.fulfill({ json: data });
    },
    { times: 1 },
  );
  await page.goto("/#Overview");
  await page.locator('button[title="Help"]').click();
  await page.getByRole("button", { name: /Inspect a finding/ }).click();
  await expect(page).toHaveURL(/\/first-finding$/);
  await expect(
    page.locator("details[open] .explanation").first(),
  ).toBeVisible();
});

test("a stalled state request times out and allows a fresh read", async ({
  page,
}) => {
  await page.addInitScript(() => {
    const timeout = AbortSignal.timeout.bind(AbortSignal);
    let first = true;
    AbortSignal.timeout = (ms) => {
      if (ms === 15000 && first) {
        first = false;
        return timeout(100);
      }
      return timeout(ms);
    };
  });
  await page.route(
    "**/api/state*",
    async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 400));
      await route.abort().catch(() => {});
    },
    { times: 1 },
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Retry connection" }).click();
  await expect(
    page.getByRole("heading", { name: "Overview", exact: true }),
  ).toBeVisible();
});

test("first connection failure can be retried", async ({ page }) => {
  await page.route("**/api/state*", (route) => route.abort(), { times: 1 });
  await page.goto("/");
  await page.getByRole("button", { name: "Retry connection" }).click();
  await expect(
    page.getByRole("heading", { name: "Overview", exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("server status reflects disconnects and reconnects with reads only", async ({
  page,
}) => {
  let down = true;
  const writes: string[] = [];
  page.on("request", (req) => {
    if (req.method() === "POST") writes.push(req.url());
  });
  await page.route("**/api/health", (route) =>
    down ? route.abort() : route.continue(),
  );
  await page.goto("/#Overview");
  await expect(page.locator(".account")).toContainText("Server online");
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page.locator(".account")).toContainText("Server offline");
  await expect(page.getByRole("alert")).toContainText("last saved view");
  down = false;
  const read = page.waitForResponse((response) =>
    response.url().includes("/api/state?"),
  );
  await page.getByRole("button", { name: "Retry connection" }).click();
  expect((await read).ok()).toBeTruthy();
  await expect(page.locator(".account")).toContainText("Server online");
  await expect(page.getByRole("alert")).toHaveCount(0);
  expect(writes).toEqual([]);
});
