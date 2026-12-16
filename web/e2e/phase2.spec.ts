import { test, expect } from "@playwright/test";
test("assign, dismiss and reopen a finding through the local database", async ({
  page,
}) => {
  await page.goto("/#Findings/Latest");
  const item = page
    .locator("details.issue")
    .filter({ hasText: "orbit-api" })
    .filter({ hasText: "Mutable default argument" })
    .first();
  await item.locator("summary").click();
  const dialog = page.getByRole("dialog");
  const open = () =>
    item.getByRole("button", { name: /Review finding/ }).click();
  const save = async () => {
    await dialog.getByRole("button", { name: "Save decision" }).click();
    await expect(dialog).toHaveCount(0);
  };
  await open();
  await dialog
    .getByRole("combobox", { name: "Decision", exact: true })
    .selectOption("Assign");
  await dialog.getByLabel(/Assignee/).fill("Team Blue");
  await save();
  await expect(item.locator("summary")).toContainText("Team Blue");
  await open();
  await dialog
    .getByRole("combobox", { name: "Decision", exact: true })
    .selectOption("Dismiss");
  await expect(dialog.getByText("Save decision")).toBeDisabled();
  await dialog.getByLabel("Reason").fill("Handled by the calling layer");
  await dialog.getByLabel("Reopen after").selectOption("7");
  await save();
  await page.reload();
  await expect(
    page.getByRole("button", { name: "Full history" }),
  ).toBeVisible();
  await expect(item).toHaveCount(0);
  await page.getByLabel("Review status").selectOption("Dismissed");
  await expect(item.locator("summary")).toContainText("Dismissed");
  await item.locator("summary").click();
  await expect(item.getByRole("button", { name: "Fix it now" })).toHaveCount(0);
  await open();
  await expect(dialog.locator(".decision-history")).toContainText(
    "Handled by the calling layer",
  );
  await expect(
    dialog.getByRole("combobox", { name: "Decision", exact: true }),
  ).toHaveValue("Reopen");
  await dialog.getByLabel("Reason").fill("Caller changed");
  await save();
  await expect(item).toHaveCount(0);
  await page.getByLabel("Review status").selectOption("Open");
  await expect(item).toHaveCount(1);
});
test("storage cleanup requires a preview and explicit confirmation", async ({
  page,
}) => {
  await page.goto("/#Settings");
  await page.getByText("Manage storage").click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Cleanup action").selectOption("cache");
  await dialog.getByRole("button", { name: "Preview cleanup" }).click();
  const remove = dialog.getByRole("button", {
    name: "Delete selected records",
  });
  await expect(remove).toBeDisabled();
  await dialog.getByLabel(/Type CLEAR CACHE/).fill("CLEAR CACHE");
  await remove.click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByText(/SQLite can reuse/)).toBeVisible();
  await page.reload();
  await expect(page.locator(".storage-items")).not.toContainText(
    "Analysis cache",
  );
  await expect(page.locator(".storage-items")).toContainText("Audits");
});
