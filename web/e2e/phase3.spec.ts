import { test, expect } from "@playwright/test";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
test("Quick identifies a mixed-language repo and downloads the portable evidence", async ({
  page,
  request,
}) => {
  const root = mkdtempSync(join(tmpdir(), "cs-mixed-"));
  writeFileSync(
    join(root, "cart.ts"),
    "const costs = { standard: 8, standard: 5 };",
  );
  writeFileSync(join(root, "shipping.rs"), "fn shipping( {");
  writeFileSync(join(root, "page.go"), "package main\nfunc main() {}\n");
  const response = await request.post("/api/projects", {
    headers: { "X-CyberShell": "local" },
    data: { authorized: true, path: root },
  });
  const id = (await response.json()).id;
  await page.goto("/");
  await page.getByRole("button", { name: "New audit", exact: true }).click();
  const modal = page.getByRole("dialog");
  await modal
    .getByRole("combobox", { name: "Repository", exact: true })
    .selectOption(id);
  await modal.getByRole("button", { name: "Quick", exact: true }).click();
  await expect(
    modal.getByRole("combobox", { name: /JavaScript and TypeScript/ }),
  ).toBeVisible();
  await modal.getByText(/3 eligible files/).click();
  await expect(modal).toContainText("Rust syntax");
  await modal.getByText("Start audit").click();
  await expect(page.getByText("Report ready")).toBeVisible();
  await page.getByText("Findings (2)").click();
  await expect(
    page.getByText("Rust syntax error", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Duplicate object key", { exact: true }),
  ).toBeVisible();
  const file = page.waitForEvent("download");
  await page.getByRole("link", { name: "Evidence ZIP" }).click();
  expect((await file).suggestedFilename()).toBe("cybershell-evidence.zip");
});
test("PR comparison keeps posting separate from preview, including on mobile", async ({
  page,
}) => {
  let writes = 0;
  const part = {
    revision: "a".repeat(40),
    findings: [],
    files: [],
    skipped: 0,
  };
  await page.route("**/api/pulls", (r) =>
    r.fulfill({
      json: {
        state: "Blocked",
        repo: "example/demo",
        number: "7",
        reviewId: "preview",
        comment: "Only this summary",
        base: part,
        head: {
          ...part,
          revision: "b".repeat(40),
          findings: [
            {
              id: "x",
              path: "lib/demo.go",
              line: 4,
              rule: "Go syntax error",
              severity: "High",
              status: "Needs review",
            },
          ],
        },
        groups: { new: ["x"], persistent: [], resolved: [], unconfirmed: [] },
      },
    }),
  );
  await page.route("**/api/pulls/preview/publish", (r) => {
    writes++;
    return r.fulfill({ json: { posted: true } });
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/#Repositories");
  const button = page.getByRole("button", { name: "Review a PR" });
  await expect(button).toBeVisible();
  expect(
    await page.evaluate(() => document.body.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await button.click();
  const modal = page.getByRole("dialog");
  await modal
    .getByLabel(/Public GitHub pull request/)
    .fill("https://github.com/example/demo/pull/7");
  await modal.getByText("Compare revisions").click();
  await expect(modal.getByText("Blocked")).toBeVisible();
  await expect(modal.getByText("lib/demo.go:4")).toBeVisible();
  await modal.getByText("Preview public comment").click();
  const post = modal.getByRole("button", { name: "Post public comment" });
  await expect(post).toBeDisabled();
  await modal.getByLabel(/Type example/).fill("example/demo#7");
  expect(writes).toBe(0);
  await post.click();
  await expect(modal.getByRole("status")).toContainText("Posted");
  expect(writes).toBe(1);
});
test("a generated reproducer has independent approval and concrete expectations", async ({
  page,
}) => {
  await page.route("**/api/state*", async (route) => {
    const data = await (await route.fetch()).json();
    const sample = data.runs.find(
      (r: any) => r.project === "sample" && !r.benchmark,
    );
    Object.assign(sample, {
      id: "a1234567aaaa",
      mode: "Standard",
      state: "Completed",
      brief: false,
      generated: "def test_count(): assert count(4)==5",
    });
    await route.fulfill({ json: data });
  });
  let saved;
  await page.route("**/api/audits/a1234567aaaa/keep", async (r) => {
    saved = r.request().postDataJSON();
    await r.fulfill({ json: { observed: "Unverified" } });
  });
  await page.goto("/#a1234567aaaa");
  await page.locator(".tabs").getByText("Tests").click();
  await page.getByText("Keep regression test").click();
  const modal = page.getByRole("dialog");
  const approve = modal.getByText("Approve and save test");
  await expect(approve).toBeDisabled();
  await modal.getByLabel(/Input that/).fill("4");
  await modal.getByLabel("Expected result").fill("5");
  await approve.click();
  await expect(page.getByText(/Saved for future audits/)).toBeVisible();
  expect(saved).toEqual({ approved: true, input: "4", expected: "5" });
});
