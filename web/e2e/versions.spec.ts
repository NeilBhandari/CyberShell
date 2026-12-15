import { test, expect } from "@playwright/test";

test("pin and restore CLI versions independently and refresh the active model list", async ({
  page,
}) => {
  const choices = [
    {
      id: "a".repeat(64),
      path: "/usr/bin/tool",
      source: "System",
      version: "2.10.0",
    },
    {
      id: "b".repeat(64),
      path: "/custom/bin/tool",
      source: "PATH",
      version: "2.9.0",
    },
  ];
  const pins: Record<string, string> = { codex: "", claude: "" };
  const info = (tool: string) => ({
    choices,
    pin: pins[tool],
    locked: false,
    selected: pins[tool] ? choices[1] : choices[0],
  });
  let rescans = 0;
  await page.route("**/api/installations*", (route) => {
    if (route.request().method() === "POST") {
      const { tool, pin } = route.request().postDataJSON();
      pins[tool] = pin;
    }
    if (route.request().url().includes("refresh=true")) rescans++;
    return route.fulfill({
      json: { codex: info("codex"), claude: info("claude") },
    });
  });
  await page.route("**/api/runtime?provider=*", (route) => {
    const provider = new URL(route.request().url()).searchParams.get(
      "provider",
    );
    const tool = provider === "chatgpt" ? "codex" : "claude";
    const version = info(tool).selected.version;
    return route.fulfill({
      json: {
        provider,
        installed: true,
        authenticated: true,
        reachable: true,
        version,
        models: { ["test-" + version]: ["low"] },
      },
    });
  });
  await page.goto("/#Settings");
  const codex = page.getByLabel("Codex version");
  const claude = page.getByLabel("Claude Code version");
  await codex.selectOption(choices[1].id);
  await expect(page.getByLabel("Codex model").locator("option")).toContainText([
    /test-2.9.0/i,
  ]);
  await page.reload();
  await expect(codex).toHaveValue(choices[1].id);
  await expect(claude).toHaveValue("");
  await claude.selectOption(choices[1].id);
  await expect(page.getByText("Claude Code version saved.")).toBeVisible();
  await codex.selectOption("");
  await expect(page.getByLabel("Codex model").locator("option")).toContainText([
    /test-2.10.0/i,
  ]);
  await page.getByRole("button", { name: "Rescan" }).click();
  await expect(page.getByText("Installations refreshed.")).toBeVisible();
  expect(rescans).toBe(1);
  await page.getByRole("button", { name: /Claude/ }).click();
  await page.getByLabel("Claude connection").selectOption("claude_cli");
  await expect(page.getByLabel("API model").locator("option")).toContainText([
    /test-2.9.0/i,
  ]);
  await page.setViewportSize({ width: 390, height: 820 });
  await expect(claude).toHaveValue(choices[1].id);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
