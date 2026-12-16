import { test, expect, type Page } from "@playwright/test";

async function fixture(page: Page) {
  const data = await (await page.request.get("/api/state")).json();
  const sample = data.runs.find(
    (r: any) =>
      r.project === "sample" &&
      r.mode === "Quick" &&
      r.state === "Completed" &&
      !r.benchmark &&
      r.findings.length,
  );
  data.runs = [sample];
  data.projects = data.projects.filter((p: any) => p.id === "sample");
  data.projects[0].head = sample.head;
  data.projects[0].revision = sample.revision;
  data.settings.profiles.QA.model = "fixture/qa-reviewer";
  data.settings.profiles.QA.effort = "high";
  data.settings.profiles.Remediation.model = "fixture/repair";
  data.settings.secondary = {
    provider: "ollama",
    model: "fixture-secondary",
    effort: "default",
  };
  await page.route("**/api/state*", (route) => route.fulfill({ json: data }));
  await page.route("**/api/runtime?*", (route) =>
    route.fulfill({
      json: {
        provider: "chatgpt",
        models: {},
        installed: false,
        authenticated: false,
      },
    }),
  );
  return { data, sample };
}

test("two settings tabs preserve the lower budget and the unsaved draft", async ({
  page,
  context,
}) => {
  const initial = await (await page.request.get("/api/state")).json();
  const before = initial.settings;
  const limit = before.calls === 2 ? 3 : 2;
  const retries = before.retries === 1 ? 2 : 1;
  const other = await context.newPage();
  try {
    for (const tab of [page, other]) {
      await tab.goto("/#Settings");
      await expect(tab.getByLabel("Agent attempts per audit")).toHaveValue(
        String(before.calls),
      );
    }
    await page.getByLabel("Agent attempts per audit").fill(String(limit));
    const first = page.waitForResponse("**/api/settings");
    await page.getByRole("button", { name: "Save changes" }).click();
    expect((await first).status()).toBe(200);
    await other.getByLabel("Retries per task").fill(String(retries));
    const second = other.waitForResponse("**/api/settings");
    await other.getByRole("button", { name: "Save changes" }).click();
    expect((await second).status()).toBe(409);
    await expect(other.getByRole("alert")).toContainText("Settings changed");
    await expect(other.getByLabel("Retries per task")).toHaveValue(
      String(retries),
    );
    await expect(
      other.getByRole("button", { name: "Save changes" }),
    ).toBeDisabled();
    await other.getByRole("button", { name: "Reload saved settings" }).click();
    await expect(other.getByLabel("Agent attempts per audit")).toHaveValue(
      String(limit),
    );
    await expect(other.getByLabel("Retries per task")).toHaveValue(
      String(before.retries),
    );
  } finally {
    const current = await (await page.request.get("/api/state")).json();
    const restored = await page.request.post("/api/settings", {
      headers: { "X-CyberShell": "local" },
      data: { ...before, configVersion: current.configVersion },
    });
    expect(restored.ok()).toBeTruthy();
    await other.close();
  }
});

test("approval discloses actual role models, effort and the second reviewer", async ({
  page,
}) => {
  await fixture(page);
  await page.goto("/#Overview");
  await page
    .getByRole("button", { name: "New audit", exact: true })
    .first()
    .click();
  const dest = page.locator(".destinations");
  await expect(dest).toContainText("fixture/qa-reviewer");
  await expect(dest).toContainText("high effort");
  await expect(dest).toContainText("fixture-secondary");
  await expect(dest).not.toContainText("fixture/repair");
  await page.getByRole("button", { name: "Deep", exact: true }).click();
  await expect(dest).toContainText("fixture/repair");
  await page.setViewportSize({ width: 375, height: 812 });
  expect(
    await page
      .getByRole("dialog")
      .evaluate((el) => el.scrollWidth - el.clientWidth),
  ).toBe(0);
  await page.getByRole("button", { name: "Quick", exact: true }).click();
  await expect(dest).toHaveCount(0);
});

test("resuming after a connection change requires a new explicit approval", async ({
  page,
}) => {
  const { data, sample } = await fixture(page);
  Object.assign(sample, {
    mode: "Standard",
    state: "Paused",
    resumeExtra: 1,
    resumeConsent: "new-generation",
    settings: data.settings,
  });
  let body: unknown;
  await page.route("**/api/audits/*/resume", (route) => {
    body = route.request().postDataJSON();
    return route.fulfill({ json: { id: sample.id } });
  });
  await page.goto("/#" + sample.id);
  const retry = page.getByRole("button", { name: /Resume \(\+1 call\)/ });
  await expect(retry).toBeDisabled();
  await expect(page.locator(".destinations")).toContainText(
    "fixture/qa-reviewer",
  );
  await page.getByLabel("I authorize resuming").check();
  await retry.click();
  await expect
    .poll(() => body)
    .toEqual({ extra: 1, connectionConsent: "new-generation" });
});

test("the finding links to its existing proposal instead of starting a duplicate", async ({
  page,
}) => {
  const { data, sample } = await fixture(page);
  const item =
    sample.findings.find((i: any) => i.title === "Mutable default argument") ??
    sample.findings[0];
  item.status = "Verified";
  delete item.fixedBy;
  delete item.carriedFrom;
  item.triage = { state: "Open" };
  data.runs.unshift({
    ...sample,
    id: "eeeeeeeecccc",
    mode: "Fix it now",
    fix: { audit: sample.id, issue: item.id, title: item.title },
    patches: [{ state: "Pending" }],
    findings: [],
  });
  await page.goto("/#" + sample.id + "/finding/" + item.id);
  const detail = page.locator("details[open]").first();
  await expect(
    detail.getByRole("link", { name: "Open existing fix" }),
  ).toHaveAttribute("href", "#eeeeeeeecccc/patches");
  await expect(detail.getByRole("button", { name: "Fix it now" })).toHaveCount(
    0,
  );
  data.runs[0].scopeDigest = "changed";
  await page.reload();
  await expect(
    detail.getByRole("button", { name: "Fix it now" }),
  ).toBeVisible();
  await expect(
    detail.getByRole("link", { name: "Open existing fix" }),
  ).toHaveCount(0);
});

test("rollback invalidates a clean audit even when neither copy has a head", async ({
  page,
}) => {
  const { data, sample } = await fixture(page);
  sample.findings = [];
  sample.localVersion = "applied";
  data.projects[0].localVersion = "rolled-back";
  await page.goto("/#Findings");
  await expect(
    page.getByRole("button", { name: "Review Quick audit" }),
  ).toBeVisible();
});

test("an open restore confirmation cannot follow a newer working copy", async ({
  page,
}) => {
  const { data } = await fixture(page);
  data.projects[0].head = "aaaaaaaaaaaa";
  await page.route("**/api/projects/sample/delivery", (route) =>
    route.fulfill({ status: 409, json: { detail: "Preview unavailable" } }),
  );
  const submitted: string[] = [];
  await page.route("**/api/projects/sample/restore", (route) => {
    submitted.push(route.request().postDataJSON().head);
    return route.fulfill({
      status: 409,
      json: { detail: "The approved working copy changed." },
    });
  });
  await page.goto("/#Repositories");
  await page.getByRole("button", { name: "Export", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByText("Restore original source").click();
  await dialog.getByRole("checkbox").check();
  await expect(
    dialog.getByRole("button", { name: "Restore original" }),
  ).toBeEnabled();
  data.projects[0].head = "bbbbbbbbbbbb";
  await dialog.getByRole("button", { name: "Restore original" }).click();
  await expect(dialog).toContainText("Close and reopen Export");
  expect(submitted).toEqual(["aaaaaaaaaaaa"]);
  await expect(
    dialog.getByRole("button", { name: "Restore original" }),
  ).toHaveCount(0);
});

test("after restore, mark earlier findings and offer Quick without launching it", async ({
  page,
}) => {
  const { sample } = await fixture(page);
  sample.head = "aaaaaaaaaaaa";
  const posts: string[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST") posts.push(r.url());
  });
  await page.goto("/#Findings");
  await expect(page.locator(".reconnect")).toContainText(
    "older source version",
  );
  await page.getByRole("button", { name: "Review Quick audit" }).click();
  const dialog = page.getByRole("dialog");
  await expect(
    dialog.getByRole("combobox", { name: "Repository" }),
  ).toHaveValue("sample");
  await expect(dialog.locator(".modes .selected")).toHaveText("Quick");
  expect(posts).toEqual([]);
});
