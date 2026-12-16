import { test, expect, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

// A feed reconnect or route change can trigger one more state request.
test.afterEach(async ({ page }) => {
  await page.unrouteAll({ behavior: "wait" });
});
const id = "fabc1234de50";
function audit(changes: Record<string, unknown> = {}) {
  const started = Date.now() / 1000;
  return {
    id,
    project: "sample",
    name: "Dashboard sample",
    mode: "Deep",
    state: "Completed",
    started,
    calls: 2,
    duration: 3,
    settings: { provider: "chatgpt", calls: 7 },
    tasks: [],
    findings: [],
    tests: [],
    usage: [],
    patches: [],
    architecture: {},
    events: [{ at: started, message: "Audit started" }],
    ...changes,
  };
}

async function state(page: Page, runs: ReturnType<typeof audit>[]) {
  await page.route("**/api/state*", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    await route.fulfill({ json: { ...data, runs } });
  });
}

test("narrow recent audits show every column without horizontal scrolling", async ({
  page,
}) => {
  await state(page, [
    audit({
      name: "a-very-long-sample-project-name-without-spaces-for-layout-testing",
    }),
  ]);
  await page.goto("/#Overview");
  const list = page.locator(".audit-list");
  const row = list.locator("tbody tr").first();
  await expect(row).toContainText("Completed");
  for (const width of [320, 390, 640, 850, 1440]) {
    await page.setViewportSize({ width, height: 780 });
    expect(
      await list.evaluate((el) => el.scrollWidth - el.clientWidth),
    ).toBeLessThanOrEqual(1);
    await expect(row.locator("td")).toHaveCount(7);
    for (const td of await row.locator("td").all())
      await expect(td).toBeVisible();
  }
  await row.press("Enter");
  await expect(page).toHaveURL(new RegExp("#" + id + "$"));
});

test("live tasks keep time, retain their dependencies and flag a disconnected feed", async ({
  page,
}) => {
  const run = audit({
    state: "Running",
    tasks: [
      { name: "Inventory", state: "Completed", seconds: 0.1, parents: [] },
      {
        name: "QA",
        role: "QA",
        model: "local-test",
        effort: "low",
        attempts: 2,
        state: "Running",
        parents: ["Inventory"],
        startedOffset: 1,
        seconds: 0,
        ranges: { "basket.py": { firstLine: 2, lastLine: 6, totalLines: 10 } },
      },
      {
        name: "Dependency",
        role: "Dependency",
        model: "local-test",
        state: "Waiting",
        parents: ["Inventory"],
        seconds: 0,
      },
    ],
  });
  await state(page, [run]);
  // Keep one EventSource snapshot open with no further events while the clock ticks.
  await page.addInitScript((snapshot) => {
    class Feed {
      static CLOSED = 2;
      readyState = 1;
      onmessage?: (e: { data: string }) => void;
      onerror?: () => void;
      constructor() {
        queueMicrotask(() =>
          this.onmessage?.({ data: JSON.stringify(snapshot) }),
        );
        window.addEventListener("pause-feed", () => {
          this.readyState = 0;
          this.onerror?.();
        });
        window.addEventListener("restore-feed", () => {
          this.readyState = 1;
          this.onmessage?.({ data: JSON.stringify(snapshot) });
        });
      }
      close() {
        this.readyState = 2;
      }
    }
    Object.assign(window, { EventSource: Feed });
  }, run);
  await page.goto("/");
  await page.locator(".attention-live").click();
  await expect(page.locator(".feed-status")).toHaveText("Live");
  const clock = page.locator(".facts h2").last();
  const start = await clock.innerText();
  await expect(clock).not.toHaveText(start);
  const graph = page.locator(".agent-flow");
  await expect(graph.locator(".viz-dot.energized")).toContainText("QA");
  await expect(graph.locator(".viz-wires g.live")).toHaveCount(1);
  await graph.locator(".viz-dot").filter({ hasText: "Inventory" }).click();
  await expect(graph.locator(".viz-details h3")).toHaveText("Inventory");
  await graph.getByRole("button", { name: "Follow live" }).click();
  await expect(graph.locator(".viz-details")).toContainText("basket.py · L2–6");
  const active = page.locator(".node.in-progress");
  await expect(active).toContainText("Attempt 2");
  await active.locator("summary").click();
  await expect(active.locator(".node-info")).toContainText(
    "Depends on Inventory",
  );
  await expect(active.locator(".node-info")).toContainText("basket.py2–6");
  await expect(page.locator(".flow-stage").last().locator(".node")).toHaveCount(
    2,
  );
  await page.getByLabel("Filter events").fill("not in log");
  await expect(page.getByText("No matching events.")).toBeVisible();
  await page.evaluate(() => window.dispatchEvent(new Event("pause-feed")));
  await expect(page.locator(".feed-status")).toHaveText("Reconnecting");
  await expect(graph.locator(".energized")).toHaveCount(0);
  await page.evaluate(() => window.dispatchEvent(new Event("restore-feed")));
  await expect(graph.locator(".energized")).toHaveCount(1);
  await expect(page.locator(".feed-status")).toHaveText("Live");
  await page.setViewportSize({ width: 375, height: 800 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth - innerWidth,
    ),
  ).toBe(0);
});

test("dashboard routes pending changes to patch review and preserves approval gates", async ({
  page,
}) => {
  const patch = {
    id: "a1",
    path: "basket.py",
    before: "total = 0",
    after: "total = 1",
    state: "Pending",
    diff: "--- a/basket.py\n+++ b/basket.py\n@@ -1 +1 @@\n-total = 0\n+total = 1\n",
    rationale: "Include the item.",
  };
  const run = audit({ patches: [patch] });
  await state(page, [
    run,
    audit({ id: "fabc1234de51", state: "Paused", name: "Interrupted sample" }),
  ]);
  await page.goto("/");
  await expect(page.locator(".queue-link")).toHaveCount(2);
  await page.getByRole("link", { name: /1 pending patch/ }).click();
  await expect(page).toHaveURL(new RegExp(id + "/patches$"));
  await expect(page.getByRole("button", { name: "Save patch" })).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Approve export" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Unified diff" }).click();
  await expect(page.locator(".unified .plus")).toHaveText("+total = 1");
  await expect(page.locator(".unified .minus")).toHaveText("-total = 0");
  await page.route("**/api/projects/sample/graph?audit=*", (route) =>
    route.fulfill({
      json: {
        files: [
          { path: "basket.py", language: "Python" },
          { path: "tests.py", language: "Python" },
        ],
        links: [{ source: "tests.py", target: "basket.py", line: 1 }],
        matchesAudit: true,
        truncated: false,
        scope: "pinned",
      },
    }),
  );
  await page.getByRole("link", { name: "Trace impact" }).click();
  await expect(page.locator(".viz-tools")).toContainText("1 other file");
  await page.getByRole("link", { name: /Review proposed patch/ }).click();
  await expect(page).toHaveURL(new RegExp(id + "/patches$"));
  await expect(
    page.getByRole("button", { name: "Approve export" }),
  ).toBeVisible();
  patch.state = "Approved";
  await page.reload();
  const downloading = page.waitForEvent("download");
  await page.getByRole("button", { name: "Save PR description" }).click();
  const md = readFileSync(await (await downloading).path(), "utf8");
  expect(md).toContain("basket.py");
  expect(md).toContain(id);
  expect(md).toContain("After changes: Not run");
  await page.goto("/#Overview");
  await expect(page.locator(".queue-link")).toHaveCount(1);
});

test("resume shows the reserved call cost and never raises the budget silently", async ({
  page,
}) => {
  const run = audit({
    state: "Paused",
    settings: { provider: "chatgpt", calls: 3 },
    resumeExtra: 1,
  });
  await state(page, [run]);
  const requests: unknown[] = [];
  await page.route("**/api/audits/" + id + "/resume", async (route) => {
    requests.push(route.request().postDataJSON());
    Object.assign(run, { state: "Paused", resumeExtra: null });
    await route.fulfill({ json: { id } });
  });
  await page.goto("/");
  await page.locator(".queue-link").click();
  const retry = page.getByRole("button", {
    name: "Resume (+1 call)",
    exact: true,
  });
  await expect(retry).toBeVisible();
  expect(requests).toEqual([]);
  await retry.click();
  await expect(page.getByText(/remaining budget cannot cover/)).toBeVisible();
  await expect(page.getByRole("button", { name: /Resume/ })).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Cancel audit" }),
  ).toBeVisible();
  expect(requests).toEqual([{ extra: 1 }]);
});

test("usage separates providers, counts retries and only sums paired measurements", async ({
  page,
}) => {
  await state(page, [
    audit({
      calls: 3,
      usage: [
        {
          name: "QA",
          provider: "chatgpt",
          model: "shared",
          input_tokens: 100,
          output_tokens: 5,
          cached_input_tokens: 80,
        },
        {
          name: "Verification",
          provider: "ollama",
          model: "shared",
          input_tokens: 7,
        },
      ],
    }),
    audit({
      id: "fabc1234de52",
      project: "older",
      name: "Old project",
      started: Date.now() / 1000 - 14 * 86400,
      calls: 1,
      usage: [
        {
          name: "QA",
          provider: "chatgpt",
          model: "shared",
          input_tokens: 40,
          output_tokens: 0,
        },
      ],
    }),
  ]);
  await page.goto("/#Usage");
  await expect(page.locator(".model-meter")).toHaveCount(2);
  await expect(page.locator(".usage-totals strong").nth(2)).toHaveText("140");
  await expect(page.locator(".usage-breakdown")).toContainText("2 of 4 calls");
  await page.getByLabel("Usage period").selectOption("7");
  await expect(page.locator(".usage-breakdown")).toContainText("1 of 3 calls");
  await expect(page.locator(".usage-model").first()).toContainText(
    "unverified",
  );
  await expect(page.locator(".consumption tbody")).toContainText(
    "105 (partial)",
  );
  await page.getByLabel("Usage repository").selectOption("older");
  await expect(page.getByText("No audits match this selection.")).toBeVisible();
  await page.getByLabel("Usage period").selectOption("30");
  await expect(page.locator(".usage-totals strong").last()).toHaveText("0");
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth - innerWidth,
    ),
  ).toBe(0);
  await page.getByRole("link", { name: "Old project" }).click();
  await expect(page).toHaveURL(/#fabc1234de52$/);
  await expect(
    page.getByRole("heading", { name: "Old project", exact: true }),
  ).toBeVisible();
  await page.unrouteAll({ behavior: "wait" });
});
