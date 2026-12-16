import { test, expect } from "@playwright/test";

test("the dashboard retains its links, data and both color themes", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 870 });
  await page.goto("/#Overview");
  const menu = page.getByRole("navigation", { name: "Workspace", exact: true });
  await expect(menu.locator("button")).toHaveCount(7);
  await expect(page.locator(".stat")).toHaveCount(4);
  const findings = page.locator(".stat b").nth(2);
  await expect(page.locator(".chart b")).toHaveText(await findings.innerText());
  await expect(page.locator(".legend strong")).toHaveCount(4);
  await expect(
    page.getByRole("heading", { name: "Recent audits" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Use dark theme" }).click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "Use light theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  for (const name of ["Import repository", "New audit"]) {
    await page.getByRole("button", { name, exact: true }).click();
    await expect(page.getByRole("dialog")).toContainText(name);
    await page.keyboard.press("Escape");
  }
  await page.getByRole("button", { name: "Configure agents" }).click();
  await expect(page).toHaveURL(/#Agents$/);
  await page.locator("button[title=Overview]").click();
  await page.locator(".stat").first().click();
  await expect(page).toHaveURL(/#Repositories$/);
});

test("tablet collapse and mobile drawer survive breakpoint changes", async ({
  page,
}) => {
  await page.setViewportSize({ width: 920, height: 780 });
  await page.goto("/#Overview");
  const toggle = page.getByRole("button", { name: "Toggle sidebar" });
  await toggle.click();
  await expect(page.locator(".account .avatar")).toBeVisible();
  await page.setViewportSize({ width: 1280, height: 870 });
  await expect(page.locator(".sections button span")).toHaveCount(7);
  for (const title of await page.locator(".sections button span").all())
    await expect(title).toBeVisible();
  await toggle.click();
  await expect(page.locator("aside .bottom span").first()).toBeVisible();
  await toggle.click();
  await page.setViewportSize({ width: 375, height: 812 });
  await toggle.click();
  await expect(page.getByLabel("Close navigation")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(toggle).toBeFocused();
  await toggle.click();
  await page.setViewportSize({ width: 1280, height: 870 });
  await expect(page.locator(".veil")).toHaveCount(0);
  await expect(page.locator("main")).not.toHaveAttribute("inert", "");
  await page.locator('button[title="Findings"]').click();
  await expect(page).toHaveURL(/#Findings$/);
});

test("reduced motion and limited graphics retain the shield without an animation loop", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/#Overview");
  const still = page.locator(".still-shield");
  await expect(still).toBeVisible();
  await expect
    .poll(() => still.evaluate((img: HTMLImageElement) => img.naturalWidth))
    .toBeGreaterThan(0);
  await expect(page.locator(".art-stage canvas")).toBeHidden();
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
      value: function (name: string, options: unknown) {
        return name === "webgl"
          ? null
          : Reflect.apply(original, this, [name, options]);
      },
    });
  });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.reload();
  await expect(still).toBeVisible();
  await expect(page.getByLabel("Pause animation")).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "New audit", exact: true }),
  ).toBeEnabled();
});

test("motion pauses across page reloads on graphics-capable browsers", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/#Overview");
  await expect(page.locator(".panorama")).toBeVisible();
  const pause = page.getByLabel("Pause animation");
  if (
    !(await page.evaluate(
      () => !!document.createElement("canvas").getContext("webgl"),
    ))
  ) {
    await expect(page.locator(".still-shield")).toBeVisible();
    return;
  }
  await pause.click();
  await page.reload();
  await expect(page.locator(".still-shield")).toBeVisible();
  await page.getByLabel("Play animation").click();
  await expect(page.locator(".art-stage canvas")).toBeVisible();
  await expect(pause).toBeVisible();
});

test("dashboard content fits from small phones through desktop", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/#Overview");
  await expect(page.locator(".engine-glass")).toBeVisible();
  for (const width of [
    320, 375, 414, 600, 768, 801, 900, 1024, 1120, 1251, 1440,
  ]) {
    await page.setViewportSize({ width, height: 860 });
    const sizes = await page.evaluate(() => {
      const boxes = [
        ".panorama",
        ".cover-actions",
        ".engine-glass",
        ".workspace-bar",
        ".stat",
      ].flatMap((sel) => Array.from(document.querySelectorAll(sel)));
      return {
        page: document.documentElement.scrollWidth - innerWidth,
        content: Math.max(...boxes.map((e) => e.scrollWidth - e.clientWidth)),
      };
    });
    expect(sizes.page, String(width)).toBeLessThanOrEqual(1);
    expect(sizes.content, String(width)).toBeLessThanOrEqual(1);
  }
});
