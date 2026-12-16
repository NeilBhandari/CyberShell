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
  const doc = page.locator("html");
  await expect(doc).toHaveAttribute("data-theme", "dark");
  await expect
    .poll(() => page.evaluate(() => localStorage.getItem("cybershell.theme")))
    .toBeNull();
  for (const mode of ["light", "dark"]) {
    await page.getByRole("button", { name: "Use " + mode + " theme" }).click();
    await expect(doc).toHaveAttribute("data-theme", mode);
    await page.reload();
    await expect(page.locator(".panorama")).toBeVisible();
    await expect(doc).toHaveAttribute("data-theme", mode);
  }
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

test("the first visit shows a starting point, with a working theme switch even without storage", async ({
  page,
}) => {
  await page.addInitScript(() =>
    Object.defineProperty(window, "localStorage", {
      get() {
        throw new DOMException("Blocked", "SecurityError");
      },
    }),
  );
  await page.route("**/api/state*", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ json: { ...(await response.json()), runs: [] } });
  });
  await page.goto("/#Overview");
  await expect(page.getByText("No audits yet")).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "Use light theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.getByRole("button", { name: "Browse repositories" }).click();
  await expect(page).toHaveURL(/#Repositories$/);
});

test("section art follows the theme and leaves the same audit controls usable", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/#Usage");
  const heading = page.getByRole("heading", { level: 1 });
  await expect(heading).toHaveText("Usage");
  const action = page
    .locator("main")
    .getByRole("button", { name: "New audit", exact: true });
  const ribbon = () =>
    page.locator(".app").evaluate((el) => {
      const layer = getComputedStyle(el, "::before");
      return {
        mask: layer.maskImage,
        paint: layer.backgroundImage,
        pointer: layer.pointerEvents,
        display: layer.display,
      };
    });
  const dark = await ribbon();
  expect(dark.mask).not.toBe("none");
  expect(dark.pointer).toBe("none");
  await page.evaluate(() => document.fonts.ready);
  const bounds = await action.boundingBox();
  await page.getByRole("button", { name: "Use light theme" }).click();
  const light = await ribbon();
  expect(light.mask).toBe(dark.mask);
  expect(light.paint).not.toBe(dark.paint);
  expect(await action.boundingBox()).toEqual(bounds);
  await page.locator('button[title="Audits"]').click();
  await expect(heading).toHaveText("Audits");
  expect((await ribbon()).paint).not.toBe(light.paint);
  await action.click();
  await expect(page.getByRole("dialog")).toHaveAccessibleName("New audit");
  await page.keyboard.press("Escape");
  await expect(action).toBeFocused();
  await page.emulateMedia({ forcedColors: "active" });
  await expect.poll(async () => (await ribbon()).display).toBe("none");
});

test("both Findings filters have readable labels on a phone", async ({
  page,
}) => {
  await page.goto("/#Findings");
  for (const width of [320, 375, 414, 540]) {
    await page.setViewportSize({ width, height: 780 });
    const filters = page.locator(".finding-list .filters select");
    await expect(filters).toHaveCount(2);
    for (const filter of await filters.all())
      expect(await filter.evaluate((el) => el.clientWidth)).toBeGreaterThan(
        128,
      );
  }
});
test("dialogs isolate the active task and return focus to the launcher", async ({
  page,
}) => {
  await page.goto("/#Overview");
  const dialog = page.getByRole("dialog");
  const launch = page.getByRole("button", { name: "New audit", exact: true });
  await launch.click();
  await expect(dialog).toHaveAccessibleName("New audit");
  await expect(dialog.locator(":focus")).toHaveCount(1);
  await page.keyboard.press("Tab");
  await expect(dialog.locator(":focus")).toHaveCount(1);
  await page.keyboard.press("Control+k");
  await expect(dialog).toHaveAccessibleName("New audit");
  await dialog.getByRole("button", { name: "Import repository" }).click();
  await expect(dialog.getByRole("textbox")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(launch).toBeFocused();
  await page.keyboard.press("Control+k");
  await expect(dialog).toHaveAccessibleName("Search");
  await expect(dialog.getByRole("textbox")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(launch).toBeFocused();
  await page.goto("/#Repositories");
  const exportButton = page
    .getByRole("button", { name: "Export", exact: true })
    .first();
  await exportButton.click();
  await expect(
    dialog.getByRole("button", { name: "Download ZIP" }),
  ).toBeEnabled();
  await page.keyboard.press("Meta+k");
  await expect(dialog).toHaveCount(1);
  await expect(dialog).toHaveAccessibleName("Export repository");
  await page.keyboard.press("Escape");
  await expect(exportButton).toBeFocused();
});
test("opening Help from the mobile menu keeps keyboard focus inside the guide", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 720 });
  await page.goto("/#Overview");
  const toggle = page.getByRole("button", { name: "Toggle sidebar" });
  await toggle.click();
  await page.getByRole("button", { name: "Help & guide" }).click();
  const guide = page.getByRole("dialog", { name: "Quick guide" });
  await expect(guide).toBeVisible();
  await expect(guide.locator(":focus")).toHaveCount(1);
  await page.keyboard.press("Escape");
  await expect(toggle).toBeFocused();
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
