import { test, expect } from "@playwright/test";

test("review a local diff, apply explicitly and roll back after reopening", async ({
  page,
}) => {
  const repo = {
    id: "checkout",
    name: "order-service",
    path: "C:\\Projects\\order-service",
    sample: false,
  };
  const patch =
    "--- a/orders.py\n+++ b/orders.py\n@@ -1,2 +1,4 @@\n-def collect(order, items=[]):\n+def collect(order, items=None):\n+    if items is None:\n+        items = []\n     items.append(order)\n";
  let applied = false,
    rolledBack = false,
    posts = 0;
  await page.route("**/api/state*", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    data.projects = [
      {
        ...repo,
        head: applied || rolledBack ? undefined : "v1",
        backup: applied ? "v1" : undefined,
      },
    ];
    await route.fulfill({ json: data });
  });
  const path = "**/api/projects/checkout/local";
  await page.route(path, (route) =>
    route.fulfill({
      json: { head: "v1", review: "reviewed", patch, paths: ["orders.py"] },
    }),
  );
  await page.route(path + "/apply", (route) => {
    expect(route.request().postDataJSON()).toEqual({
      head: "v1",
      review: "reviewed",
      confirm: true,
    });
    posts++;
    applied = true;
    return route.fulfill({
      json: {
        count: 1,
        outcome: "Applied to the original local repository.",
        backup: "v1",
      },
    });
  });
  await page.route(path + "/rollback", (route) => {
    expect(route.request().postDataJSON()).toEqual({
      backup: "v1",
      confirm: true,
    });
    posts++;
    rolledBack = true;
    applied = false;
    return route.fulfill({
      json: { count: 1, outcome: "Rolled back the local changes." },
    });
  });
  await page.goto("/#Repositories");
  const open = page
    .getByRole("button", { name: "Apply to original repository" })
    .first();
  await open.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText(repo.path)).toBeVisible();
  await expect(dialog.getByLabel("Full local diff")).toContainText(
    "+def collect(order, items=None)",
  );
  await dialog.getByRole("button", { name: "Cancel" }).click();
  expect(posts).toBe(0);
  await open.click();
  await page.setViewportSize({ width: 390, height: 840 });
  await expect(dialog.getByText("Automatic backup")).toBeVisible();
  expect(
    await dialog.evaluate((e) => e.scrollWidth <= e.clientWidth),
  ).toBeTruthy();
  await dialog
    .getByRole("button", { name: "Apply to original repository" })
    .click();
  await expect(dialog.getByRole("button", { name: "Roll back" })).toBeVisible();
  expect(posts).toBe(1);
  await page.reload();
  await page.getByRole("button", { name: "Roll back last apply" }).click();
  await expect(
    dialog.getByText("Rolled back the local changes."),
  ).toBeVisible();
  await dialog.getByRole("button", { name: "Done" }).click();
  expect(posts).toBe(2);
  await expect(
    page.getByRole("button", { name: "Roll back last apply" }),
  ).toHaveCount(0);
});
