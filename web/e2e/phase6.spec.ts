import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";

test("benchmark dashboard filters paired runs, exports evidence, and scores fresh local audits", async ({
  page,
}) => {
  await page.goto("/#Benchmarks");
  const result = await (await page.request.get("/api/evaluation")).json();
  await expect(page.locator(".bench-meter")).toHaveCount(3);
  await expect(page.locator(".bench-meter").first()).toContainText(
    result.overall.Quick.hits + " / " + result.overall.Quick.targets + " hits",
  );
  const ledger = page.getByRole("button", { name: "ledger", exact: true });
  await ledger.click();
  await expect(page.locator(".case-list")).toHaveCount(1);
  await page.locator(".case-list summary").click();
  await expect(page.locator(".case-list tbody tr")).toHaveCount(5);
  await expect(page.locator(".case-list")).toContainText("Invoice.java:7");
  await expect(page.locator(".bench-controls")).toContainText(
    "Regression in Settled entry",
  );
  const report = page.waitForEvent("download");
  await page.getByRole("link", { name: "Report", exact: true }).click();
  expect(readFileSync(await (await report).path(), "utf8")).toContain(
    "Independent controls",
  );
  const json = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export JSON" }).click();
  expect(JSON.parse(readFileSync(await (await json).path(), "utf8"))).toEqual(
    result,
  );
  const before = await page.locator("button[title=Findings] b").textContent();
  await page.getByRole("button", { name: "Run benchmark" }).click();
  const modal = page.getByRole("dialog");
  await expect(modal.getByLabel("Benchmark repository")).toHaveValue(
    "sample-ledger",
  );
  await expect(modal.getByRole("button", { name: /Authorize/ })).toHaveCount(2);
  await modal.getByRole("button", { name: /Quick.*Local only/ }).click();
  await expect(page.getByText("Report ready")).toBeVisible();
  await expect(page.getByText(/of 5 labeled lines matched/)).toBeVisible();
  await expect(page.locator("button[title=Findings] b")).toHaveText(before!);
  await page.getByRole("link", { name: "Compare approaches" }).click();
  await expect(page.locator(".bench-mine")).toContainText("ledger · Quick");
  await page.setViewportSize({ width: 375, height: 812 });
  await page.getByRole("button", { name: "ticket-desk", exact: true }).click();
  await page.locator(".case-list summary").click();
  await expect(page.locator(".case-list")).toContainText("Off label");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth - innerWidth,
    ),
  ).toBe(0);
});

test("history page zero and the sidebar always return to their own scope", async ({
  page,
}) => {
  const ids = Array.from({ length: 16 }, (_, i) =>
    i.toString(16).padStart(12, "0"),
  );
  await page.route("**/api/state*", async (route) => {
    const body = await (await route.fetch()).json();
    const sample = body.runs.find(
      (r: any) => r.project === "sample" && r.findings.length,
    );
    body.runs = ids.map((id, i) => ({
      ...sample,
      id,
      name: "Project revision " + i,
      project: "sample",
      benchmark: false,
      fix: null,
      state: "Completed",
      findings: [
        {
          ...sample.findings[0],
          status: "Verified",
          triage: { state: "Open" },
        },
      ],
    }));
    await route.fulfill({ json: body });
  });
  await page.goto("/#Findings");
  await expect(page.locator("details.issue")).toHaveCount(1);
  await page.getByRole("button", { name: "Full history" }).click();
  await expect(page.locator("details.issue")).toHaveCount(15);
  await page.getByRole("button", { name: "Older", exact: true }).click();
  await expect(page.locator("details.issue")).toHaveCount(1);
  await expect(page.locator("details.issue")).toContainText(
    "Project revision 15",
  );
  await page.getByRole("button", { name: "Newer", exact: true }).click();
  await expect(page).toHaveURL(/#History\/0$/);
  await expect(page.locator("details.issue")).toHaveCount(15);
  await page.getByRole("button", { name: "Show latest findings" }).click();
  await expect(page.locator("details.issue")).toHaveCount(1);
  await expect(page.locator("details.issue")).toContainText(
    "Project revision 0",
  );
  await page.unrouteAll({ behavior: "wait" });
});
