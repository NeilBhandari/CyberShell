import { test, expect, type Page } from "@playwright/test";

test.afterEach(async ({ page }) => {
  await page.unrouteAll({ behavior: "wait" });
});

const graph = "/#Repositories/sample?view=graph";
async function fits(page: Page) {
  for (const width of [320, 390, 810, 1024, 1360]) {
    await page.setViewportSize({ width, height: 820 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth - innerWidth,
      ),
    ).toBeLessThanOrEqual(1);
    await expect
      .poll(() =>
        page
          .locator(".viz-details")
          .evaluate((el) => el.scrollWidth - el.clientWidth),
      )
      .toBeLessThanOrEqual(1);
  }
}

test("graph connects the sample, import line and exact finding", async ({
  page,
}) => {
  await page.goto("/#Repositories");
  await page
    .locator("section.card")
    .filter({ hasText: "orbit-api" })
    .getByRole("link", { name: "Graph", exact: true })
    .click();
  const details = page.getByRole("region", { name: "File details" });
  await expect(details).toContainText("basket.py");
  await expect(page.locator(".viz-dot")).toHaveCount(4);
  await expect(page.locator(".wire:not(.glint)")).toHaveCount(1);
  await fits(page);
  await page.getByRole("button", { name: "Trace impact" }).click();
  await expect(page.locator(".viz-dot")).toHaveCount(2);
  await expect(page.locator(".viz-tools")).toContainText("1 other file");
  await page.getByRole("button", { name: "Exit trace" }).click();
  await page.getByLabel("Graph language").selectOption("Python");
  await expect(page.locator(".viz-dot")).toHaveCount(3);
  await page.getByLabel("Finding severity").selectOption("High");
  await expect(page.locator(".viz-dot")).toHaveCount(1);
  await page.getByLabel("Search graph files").fill("missing");
  await expect(page.getByText(/No matching files/)).toBeVisible();
  await page.getByRole("button", { name: "Show all", exact: true }).click();
  await details.getByRole("link", { name: "L1" }).click();
  await expect(page.locator(".source-line.cited")).toContainText("basket");
  await page.getByRole("link", { name: "Dependency graph" }).click();
  await expect(details.locator("h3")).toHaveText("test_basket.py");
  await page
    .locator(".viz-dot")
    .filter({ hasText: /^basket\.py/ })
    .press("Enter");
  await details.getByRole("link", { name: /Duplicate dictionary key/ }).click();
  await expect(page).toHaveURL(/#Findings\/[a-f0-9]+\/[a-f0-9]+$/);
  await expect(page.locator("main .issue[open]").first()).toContainText(
    "Duplicate dictionary key",
  );
});

test("workflow replays the sample locally, pauses and seeks without new calls", async ({
  page,
}) => {
  await page.goto(graph);
  await page.getByRole("link", { name: "Latest audit" }).click();
  const box = page.locator(".agent-flow");
  await expect(box.locator(".viz-dot")).toHaveCount(3);
  await fits(page);
  const posts: string[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST") posts.push(r.url());
  });
  await box.getByRole("button", { name: "Replay" }).click();
  await expect(box.locator(".viz-event")).toContainText("Audit started");
  await expect(box.locator(".viz-issue")).toHaveCount(0);
  await expect(box.locator(".energized")).toContainText("Inventory");
  await box.getByRole("button", { name: "Pause" }).click();
  await expect(box.getByRole("button", { name: "Play" })).toBeVisible();
  const range = box.getByRole("slider");
  await range.press("Home");
  await range.press("ArrowRight");
  await expect(range).toHaveValue("1");
  await expect(box.locator(".viz-event")).toContainText("Indexing");
  await box.getByRole("button", { name: "Jump to end" }).click();
  await expect(box.locator(".viz-issue")).toHaveCount(4);
  await box.getByRole("link", { name: "Dependency graph" }).click();
  await expect(page.locator(".repo-graph")).toContainText("4 active findings");
  expect(posts).toEqual([]);
});

test("cyclic impact, stale findings, keyboard and touch-sized navigation", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.addInitScript(() =>
    localStorage.setItem("cybershell.theme", "light"),
  );
  await page.setViewportSize({ width: 320, height: 800 });
  await page.route("**/api/projects/sample/graph*", (route) =>
    route.fulfill({
      json: {
        files: Array.from({ length: 24 }, (_, i) => ({
          path: "folder/" + i + ".ts",
          language: "TypeScript",
        })),
        links: [
          [0, 1],
          [1, 2],
          [2, 0],
          [3, 2],
          [4, 3],
          [5, 4],
        ].map(([s, t]) => ({
          source: "folder/" + s + ".ts",
          target: "folder/" + t + ".ts",
          line: 1,
        })),
        scope: "newer",
        truncated: false,
      },
    }),
  );
  await page.goto(graph + "&file=folder%2F0.ts&impact=1");
  await expect(page.locator(".repo-graph")).toContainText(
    "Findings are hidden",
  );
  await expect(page.locator(".viz-tools")).toContainText("5 other files");
  await expect(page.locator(".viz-dot")).toHaveCount(6);
  await expect(page.locator(".viz-count")).toHaveCount(0);
  await expect(page.locator(".glint").first()).toBeHidden();
  const stage = page.locator(".viz-surface");
  const before = await stage.getAttribute("style");
  await page.getByRole("button", { name: "Zoom in" }).click();
  await expect(stage).not.toHaveAttribute("style", before!);
  await page.getByRole("button", { name: "Previous node" }).click();
  await expect(page.locator(".viz-details h3")).not.toHaveText("folder/0.ts");
  await page.getByRole("button", { name: "Fit graph" }).click();
  await expect(page.locator(".viz-viewport")).toBeVisible();
  await page.getByRole("button", { name: "Exit trace" }).click();
  await page.getByRole("button", { name: "Next files" }).click();
  await expect(page.locator(".viz-dot")).toHaveCount(6);
  await page.getByLabel("Search graph files").fill("folder/23.ts");
  await expect(page.locator(".viz-details h3")).toHaveText("folder/23.ts");
  await fits(page);
});

test("task metadata respects the checkpoint and supports older audits", async ({
  page,
}) => {
  const state = await (await page.request.get("/api/state")).json();
  const base = state.runs.find(
    (r: { project: string }) => r.project === "sample",
  );
  const step = { state: "Running", seconds: 0, attempts: 1, startedOffset: 0 };
  const done = { state: "Completed", seconds: 2, attempts: 1 };
  const run = {
    ...base,
    id: "aaaaaaaaaaab",
    mode: "Standard",
    calls: 1,
    tasks: [
      {
        ...done,
        name: "QA",
        role: "QA",
        provider: "ollama",
        model: "local-test",
        parents: [],
        ranges: { "basket.py": { firstLine: 1, lastLine: 4, totalLines: 10 } },
      },
    ],
    usage: [
      { name: "QA", model: "local-test", input_tokens: 231, output_tokens: 17 },
    ],
    events: [
      { message: "QA started", at: base.started },
      { message: "QA finished", at: base.started + 2 },
    ],
    timeline: [
      { changes: { QA: step }, event: 0, elapsed: 0, usage: 0, findings: 0 },
      { changes: { QA: done }, event: 1, elapsed: 2, usage: 1, findings: 0 },
    ],
    findings: [],
  };
  await page.route("**/api/state*", (route) =>
    route.fulfill({ json: { ...state, runs: [run] } }),
  );
  await page.goto("/#" + run.id);
  const details = page.getByRole("region", { name: "Task details" });
  await expect(details).toContainText("Ollama · local-test");
  await expect(details).toContainText("231 / 17");
  await expect(details.getByRole("link")).toHaveAttribute(
    "href",
    /basket.py.*line=1/,
  );
  await page.getByRole("slider", { name: "Workflow checkpoint" }).press("Home");
  await expect(details).toContainText("Running");
  await expect(details).not.toContainText("231");
  run.timeline = [];
  await page.reload();
  await expect(details).toContainText("231 / 17");
  await expect(page.locator(".viz-legend")).toContainText("new audits");
  await expect(
    page.getByRole("slider", { name: "Workflow checkpoint" }),
  ).toHaveCount(0);
});

test("phone and tablet chat leave the replay and zoom targets clickable while scrolling", async ({
  page,
}) => {
  await page.goto(graph);
  await page.getByRole("link", { name: "Latest audit" }).click();
  const flow = page.locator(".agent-flow");
  const slider = flow.getByRole("slider");
  const launcher = page.getByRole("button", {
    name: "Ask CyberShell",
    exact: true,
  });
  const jump = flow.getByRole("button", { name: "Jump to end" });
  await slider.waitFor();
  for (const [width, height] of [
    [320, 568],
    [390, 844],
    [740, 360],
    [810, 1080],
    [1024, 768],
  ]) {
    await page.setViewportSize({ width, height });
    await slider.press("Home");
    for (const button of [
      flow.getByRole("button", { name: "Zoom in" }),
      jump,
    ]) {
      // Match the original collision at the lower-right edge. Hit-test before
      // any auto-scroll from a locator click can move the control out of the way.
      await button.evaluate((el) => {
        const r = el.getBoundingClientRect();
        window.scrollBy(0, r.top + r.height / 2 - (innerHeight - 35));
      });
      const hit = await button.evaluate((el) => {
        const r = el.getBoundingClientRect(),
          x = r.x + r.width / 2,
          y = r.y + r.height / 2;
        return { x, y, target: el.contains(document.elementFromPoint(x, y)) };
      });
      expect(hit.target).toBe(true);
      await expect(launcher).toBeInViewport({ ratio: 1 });
      if (button === jump) await page.mouse.click(hit.x, hit.y);
    }
    await expect(slider).toHaveValue((await slider.getAttribute("max"))!);
    await launcher.click();
    await page.getByRole("button", { name: "Minimize chat" }).click();
    await expect(launcher).toBeFocused();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth - innerWidth,
      ),
    ).toBe(0);
  }
});
