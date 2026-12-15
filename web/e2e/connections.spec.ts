import { test, expect } from "@playwright/test";

test("choose local providers without changing the saved runtime", async ({
  page,
}) => {
  await page.route("**/api/runtime?provider=*", async (route) => {
    const provider = new URL(route.request().url()).searchParams.get(
      "provider",
    );
    await route.fulfill({
      json: {
        provider,
        installed: true,
        version: "Test CLI",
        reachable: provider !== "lmstudio",
        models: provider === "ollama" ? { "demo:local": [] } : {},
      },
    });
  });
  await page.goto("/#Settings");
  const button = (name: RegExp) => page.getByRole("button", { name });
  await button(/Ollama/).click();
  await page.getByLabel("Local model").selectOption("demo:local");
  await expect(button(/Test model/)).toBeEnabled();
  await button(/LM Studio/).click();
  await expect(page.getByText(/Open LM Studio/)).toBeVisible();
  await expect(button(/Save changes/)).toBeDisabled();
  await page.reload();
  await expect(button(/ChatGPT/)).toHaveAttribute("aria-pressed", "true");
});
test("GitHub tab requires independent consent and validates URLs", async ({
  page,
}) => {
  await page.goto("/#Repositories");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await button("Import repository").click();
  await page.getByLabel(/I have permission/).check();
  await button("GitHub URL").click();
  await expect(page.getByLabel(/I have permission/)).not.toBeChecked();
  await page
    .getByLabel("Public repository URL")
    .fill("https://example.org/org/repo");
  await page.getByLabel(/I have permission/).check();
  await button("Import and configure").click();
  await expect(page.getByText(/Use a public HTTPS link/)).toBeVisible();
});
