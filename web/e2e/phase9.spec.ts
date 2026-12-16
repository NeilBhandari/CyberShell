import { test, expect } from "@playwright/test";

test("ZIP preview and download use the reviewed GitHub access mode", async ({
  page,
}) => {
  const state = await (await page.request.get("/api/state")).json();
  const revision = "c".repeat(40);
  state.projects = [
    {
      id: "auth",
      name: "sample/demo",
      path: "https://github.com/sample/demo",
      github: true,
      sample: false,
      authenticated: true,
      revision,
    },
  ];
  await page.route("**/api/state*", (route) => route.fulfill({ json: state }));
  await page.route("**/api/projects/auth/delivery", (route) =>
    route.fulfill({ json: { head: "", patch: "", branch: "demo" } }),
  );
  const seen: URL[] = [];
  await page.route("**/api/projects/auth/export?*", (route) => {
    const url = new URL(route.request().url());
    seen.push(url);
    if (url.searchParams.has("preview"))
      return route.fulfill({
        json: { paths: ["cart.py"], excluded: 1, scope: "accepted" },
      });
    return route.fulfill({
      status: 409,
      json: { detail: "The source changed. Reopen Export." },
    });
  });
  await page.goto("/#Repositories");
  await page.getByRole("button", { name: "Export", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("active GitHub CLI login");
  await dialog.getByText("Preview ZIP contents").click();
  await expect(dialog.getByText("cart.py")).toBeVisible();
  await dialog.getByText("Download ZIP").click();
  await expect(dialog).toContainText("Reopen Export");
  expect(seen).toHaveLength(2);
  expect(seen[1].searchParams.get("scope")).toEqual("accepted");
  for (const url of seen) {
    expect(url.searchParams.get("authenticated")).toEqual("true");
    expect(url.searchParams.get("revision")).toEqual(revision);
  }
});

test("GitHub CLI access is opt-in and changing access clears consent", async ({
  page,
}) => {
  const submissions: unknown[] = [];
  await page.route("**/api/projects/github", (route) => {
    submissions.push(route.request().postDataJSON());
    return route.fulfill({
      status: 400,
      json: { detail: "Check gh auth status" },
    });
  });
  await page.setViewportSize({ width: 390, height: 820 });
  await page.goto("/#Repositories");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await button("Import repository").click();
  await button("GitHub URL").click();
  const dialog = page.getByRole("dialog");
  const access = dialog.getByRole("checkbox", { name: /GitHub CLI/ });
  const consent = dialog.getByLabel(/I have permission/);
  const url = "https://github.com/owner/project";
  await expect(access).not.toBeChecked();
  await dialog.getByLabel("Public repository URL").fill(url);
  await consent.check();
  await access.check();
  await expect(consent).not.toBeChecked();
  await expect(button("Import and configure")).toBeDisabled();
  await expect(dialog).toContainText("gh auth login");
  await expect(dialog.getByLabel("Repository URL")).toHaveValue(url);
  await consent.check();
  await button("Import and configure").click();
  await expect(dialog).toContainText("Check gh auth status");
  expect(submissions).toEqual([{ url, authenticated: true, authorized: true }]);
  await button("Local folder").click();
  await button("GitHub URL").click();
  await expect(access).not.toBeChecked();
  await expect(consent).not.toBeChecked();
  expect(await dialog.evaluate((el) => el.scrollWidth - el.clientWidth)).toBe(
    0,
  );
});

test("saved PR threshold survives reload and a one-time exception leaves it intact", async ({
  page,
}) => {
  const prior = await (await page.request.get("/api/state")).json();
  const chooser = page.getByRole("combobox", {
    name: "Block on new findings at or above",
  });
  const buttons = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const selected: string[] = [];
  const snapshot = {
    revision: "a".repeat(40),
    files: [{ path: "cost.java", check: "Java" }],
    findings: [],
    skipped: 0,
  };
  await page.route("**/api/pulls", (route) => {
    selected.push(route.request().postDataJSON().blockAt);
    return route.fulfill({
      json: {
        state: "Passed",
        blockAt: "High",
        warnings: 1,
        blocking: 0,
        repo: "org/app",
        number: "7",
        reviewId: "preview",
        comment: "Summary",
        base: snapshot,
        head: {
          ...snapshot,
          revision: "b".repeat(40),
          findings: [
            {
              id: "n",
              rule: "Integer division",
              path: "cost.java",
              line: 3,
              severity: "Medium",
              status: "Needs review",
            },
          ],
        },
        groups: { new: ["n"], persistent: [], resolved: [], unconfirmed: [] },
      },
    });
  });
  try {
    await page.goto("/#Settings");
    await chooser.selectOption("Medium");
    const save = page.waitForResponse("**/api/settings");
    await buttons("Save changes").click();
    expect((await save).status()).toBe(200);
    await page.reload();
    await expect(chooser).toHaveValue("Medium");
    await page.goto("/#Repositories");
    await buttons("Review a PR").click();
    await expect(chooser).toHaveValue("Medium");
    await chooser.selectOption("High");
    await page
      .getByLabel("Public GitHub pull request")
      .fill("https://github.com/org/app/pull/7");
    await buttons("Compare revisions").click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toContainText("Passed with warnings");
    await expect(dialog).toContainText("1 below threshold");
    await expect(dialog).toContainText("cost.java:3");
    expect(selected).toEqual(["High"]);
    expect(
      (await (await page.request.get("/api/state")).json()).settings.blockAt,
    ).toBe("Medium");
  } finally {
    const current = await (await page.request.get("/api/state")).json();
    const res = await page.request.post("/api/settings", {
      headers: { "X-CyberShell": "local" },
      data: { ...prior.settings, configVersion: current.configVersion },
    });
    expect(res.ok()).toBeTruthy();
  }
});

test("model confirmation calls out the authenticated snapshot", async ({
  page,
}) => {
  const state = await (await page.request.get("/api/state")).json();
  const sample = state.projects.find((p: any) => p.id === "sample");
  state.projects = [
    { ...sample, authenticated: true, github: true, sample: false },
  ];
  await page.route("**/api/state*", (route) => route.fulfill({ json: state }));
  await page.goto("/#Overview");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true }).first();
  await button("New audit").click();
  await button("Standard").click();
  const warning = page.getByText(/Confirm you can share code/);
  await expect(warning).toBeVisible();
  await button("Quick").click();
  await expect(warning).toHaveCount(0);
});
