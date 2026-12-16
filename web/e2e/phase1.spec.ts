import { test, expect } from "@playwright/test";
test("unchanged audit preserves the four sample issues in overview and report", async ({
  page,
}) => {
  await page.goto("/");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  for (const incremental of [false, true]) {
    await button("New audit").click();
    await page.getByRole("dialog").getByRole("combobox").selectOption("sample");
    await button("Quick").click();
    if (incremental)
      await page
        .getByLabel(/changed files and affected Python callers/)
        .check();
    await button("Start audit").click();
    await expect(page.getByText("Report ready")).toBeVisible();
    await expect(button("Findings (4)")).toBeVisible();
    if (!incremental) await page.goto("/#Overview");
  }
  await expect(
    page.getByText(/0 new · 0 repeated · 4 carried forward/),
  ).toBeVisible();
  await page.getByText(/File coverage · 4 indexed/).click();
  await expect(page.locator(".scope-list")).toContainText("Unchanged");
  await button("Findings (4)").click();
  await expect(page.locator("details.issue")).toHaveCount(4);
  await page.locator("details.issue summary").first().click();
  await expect(
    page.getByText(/Run a full audit before fixing/).first(),
  ).toBeVisible();
  await page.goto("/#Overview");
  await page.getByRole("button", { name: /Latest findings/ }).click();
  await expect(
    page.locator("details.issue").filter({ hasText: "orbit-api" }),
  ).toHaveCount(4);
  await button("Full history").click();
  await expect(button("Show latest findings")).toBeVisible();
  await expect(page).toHaveURL(/#History\/0$/);
  expect(await page.locator("details.issue").count()).toBeGreaterThan(4);
  await page.locator("button[title=Findings]").click();
  await expect(page).toHaveURL(/#Findings$/);
  const badge = page.locator("button[title=Findings] b");
  const count = Number(await badge.innerText());
  await expect(page.locator("details.issue")).toHaveCount(count);
  await page.reload();
  await expect(page.locator("details.issue")).toHaveCount(count);
  await expect(
    page.locator("details.issue").filter({ hasText: "orbit-api" }),
  ).toHaveCount(4);
});

test("a partial report shows missing evidence and the lines actually supplied", async ({
  page,
}) => {
  await page.route("**/api/state*", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    const sample = data.runs.find(
      (r: any) => r.project === "sample" && !r.benchmark,
    );
    Object.assign(sample, {
      id: "fabc1234def0",
      brief: false,
      mode: "Standard",
      state: "Partial",
      limitations: ["Missing reviewer verdict."],
      coverage: { "basket.py": "Local parser + masking" },
      tasks: [
        {
          name: "QA",
          role: "QA",
          state: "Completed",
          parents: [],
          seconds: 1,
          ranges: {
            "basket.py": { firstLine: 5, lastLine: 15, totalLines: 42 },
          },
        },
      ],
      usage: [
        {
          name: "QA",
          model: "mock-model",
          provider: "openrouter",
          effort: "low",
        },
      ],
    });
    await route.fulfill({ json: data });
  });
  await page.goto("/#fabc1234def0");
  await expect(page.getByText("Missing reviewer verdict.")).toBeVisible();
  await page.getByText(/1 with model excerpts/).click();
  await expect(page.locator(".scope-list")).toContainText("QA 5–15 of 42");
  await page.locator(".tabs").getByText("Usage").click();
  await expect(page.getByText(/Model identity unverified/)).toBeVisible();
});
