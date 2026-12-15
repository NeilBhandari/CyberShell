import { test, expect } from "@playwright/test";

test("Usage and Settings refresh signed-in models and accept new effort levels", async ({
  page,
}) => {
  let available = false;
  await page.route("**/api/runtime?provider=chatgpt", (route) =>
    route.fulfill({
      json: {
        provider: "chatgpt",
        version: "Mock CLI",
        authenticated: true,
        installed: true,
        reachable: true,
        models: available
          ? { "gpt-99.1-test": ["future", "custom"], plain: [] }
          : { "gpt-6-luna": ["low", "high"] },
        defaults: { "gpt-99.1-test": "future" },
      },
    }),
  );
  await page.goto("/#Settings");
  const model = page.getByLabel("Codex model");
  await expect(model).toHaveValue("gpt-6-luna");
  available = true;
  await page.getByRole("button", { name: "Usage", exact: true }).click();
  await page.getByText("Browse models and reasoning effort").click();
  await expect(page.getByText("future · custom")).toBeVisible();
  await page.getByText("Model settings").click();
  await expect(page.getByText(/saved model is no longer listed/)).toBeVisible();
  await model.selectOption("gpt-99.1-test");
  const effort = page.getByLabel("Reasoning effort").first();
  await expect(effort).toHaveValue("future");
  await effort.selectOption("custom");
  await page.getByLabel("Enable secondary reviewer").check();
  const second = page.getByLabel("Reviewer model");
  await second.selectOption("plain");
  await expect(page.getByLabel("Reviewer effort")).toBeDisabled();
  let saved = false;
  await page.route("**/api/settings", async (route) => {
    const config = route.request().postDataJSON();
    saved =
      config.model === "gpt-99.1-test" &&
      config.effort === "custom" &&
      config.secondary.effort === "default";
    await route.fulfill({ json: config });
  });
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect.poll(() => saved).toBeTruthy();
});

test("session-only default, opt-in secure storage and explicit removal", async ({
  page,
}) => {
  let saved = false;
  await page.route("**/api/runtime?provider=anthropic", (route) =>
    route.fulfill({
      json: {
        provider: "anthropic",
        installed: true,
        authenticated: saved,
        reachable: saved,
        version: "Test",
        credential: {
          storage: "Test vault",
          saved,
          source: saved ? "Saved" : "",
        },
        models: saved ? { example: ["low", "high"] } : {},
      },
    }),
  );
  await page.route("**/api/keys/anthropic", async (route) => {
    const value = route.request().postDataJSON();
    saved = value.key === "dummy-only" && value.persist === true;
    if (value.key === null) expect(value.forget).toBe(true);
    await route.fulfill({ json: { configured: saved } });
  });
  await page.goto("/#Settings");
  const choose = () => page.getByRole("button", { name: /Claude/ }).click();
  await choose();
  const box = page.getByLabel(/Remember on this device/);
  await expect(box).not.toBeChecked();
  await box.check();
  await page.getByLabel("Claude API key").fill("dummy-only");
  await page.getByRole("button", { name: "Save securely" }).click();
  await expect(page.getByText("Saved on this device")).toBeVisible();
  await page.reload();
  await choose();
  await expect(page.getByLabel("Claude API key")).toHaveValue("");
  await page.getByLabel("API model").selectOption("example");
  await page.getByLabel("Reasoning effort").selectOption("high");
  await page.getByRole("button", { name: "Forget saved key" }).click();
  await expect(page.getByText("Saved key removed.")).toBeVisible();
  await expect(page.getByText("Saved on this device")).toHaveCount(0);
});
