import { test, expect } from "@playwright/test";

test("manual test sends just the requested ID and effort, then stages it", async ({
  page,
}) => {
  let good = false;
  const requests: unknown[] = [];
  await page.route("**/api/runtime?provider=chatgpt", (route) =>
    route.fulfill({
      json: {
        provider: "chatgpt",
        version: "codex-test",
        cliSource: "Desktop app",
        installed: true,
        authenticated: true,
        reachable: true,
        models: {
          "gpt-6-luna": ["low", "high"],
          ...(good ? { "other-model": ["high"] } : {}),
        },
        manual: good ? ["other-model"] : [],
      },
    }),
  );
  await page.route("**/api/runtime/test", (route) => {
    const data = route.request().postDataJSON();
    requests.push(data);
    good = data.model === "other-model";
    return route.fulfill(
      good
        ? { json: { seconds: 0.5, model: data.model, effort: data.effort } }
        : { status: 400, json: { detail: "Model unavailable" } },
    );
  });
  await page.goto("/#Settings");
  await page.getByRole("button", { name: "Enter model ID" }).click();
  const id = page.getByLabel("Model ID", { exact: true });
  const button = page.getByRole("button", { name: "Test & select" });
  await id.fill("--invalid");
  await expect(button).toBeDisabled();
  await id.fill("not-available");
  await button.click();
  await expect(page.getByRole("alert")).toHaveText("Model unavailable");
  await expect(page.getByLabel("Codex model")).toHaveValue("gpt-6-luna");
  await id.fill("other-model");
  await page.getByLabel("Test effort").selectOption("high");
  await button.click();
  await expect(page.getByText(/passed in 0.5s/)).toBeVisible();
  await expect(page.getByText(/identity unverified/)).toBeVisible();
  await expect(page.getByLabel("Codex model")).toHaveValue("other-model");
  await expect(page.getByLabel("Reasoning effort")).toHaveValue("high");
  expect(requests).toEqual([
    {
      provider: "chatgpt",
      model: "not-available",
      effort: "low",
      manual: true,
    },
    { provider: "chatgpt", model: "other-model", effort: "high", manual: true },
  ]);
  await page.reload();
  await expect(page.getByLabel("Codex model")).toHaveValue("gpt-6-luna");
  await page.getByLabel("Enable secondary reviewer").check();
  const panel = page.locator(".connections").last();
  await panel.getByRole("button", { name: "Enter model ID" }).click();
  await expect(panel.getByLabel("Model ID", { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
