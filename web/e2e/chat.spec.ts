import { expect, test, type Page } from "@playwright/test";

const openChat = async (page: Page) => {
  await page.getByRole("button", { name: "Ask CyberShell" }).click();
  await expect(page.locator(".chat-preview")).toBeEnabled();
  return page.getByRole("region", { name: "Workspace chat" });
};

test("ask, follow up across pages, and jump directly to a cited finding", async ({
  page,
}) => {
  const requests: Record<string, unknown>[] = [];
  const state = await (await page.request.get("/api/state")).json();
  const preview = await (await page.request.get("/api/chat/context")).json();
  const finding = preview.context.findings[0];
  const audit = state.runs.find(
    (r: { name: string }) => r.name === finding.repository,
  );
  const id = audit.findings.find(
    (f: { title: string }) => f.title === finding.title,
  ).id;
  await page.route("**/api/chat", async (route) => {
    requests.push(route.request().postDataJSON());
    await route.fulfill({
      json: {
        answer: "Consider F1. <b>Plain text</b>",
        references: [{ audit: audit.id, id, ref: "F1" }],
      },
    });
  });
  await page.goto("/#Overview");
  const panel = await openChat(page);
  await expect(panel.getByRole("combobox")).toContainText(
    "Latest findings · " + preview.context.active,
  );
  await panel.getByRole("button", { name: "Preview" }).click();
  await expect(panel.getByText(finding.title, { exact: false })).toBeVisible();
  await panel.getByRole("button", { name: "Back" }).click();
  await panel.getByText("What should I fix first?").click();
  const input = panel.getByRole("textbox");
  await expect(input).toHaveValue("What should I fix first?");
  expect(requests).toHaveLength(0);
  await input.press("Enter");
  await expect(panel.locator(".chat-answer")).toContainText(
    "<b>Plain text</b>",
  );
  expect(requests[0]).toMatchObject({
    question: "What should I fix first?",
    scope: "latest",
    history: [],
    consent: true,
    contextVersion: preview.contextVersion,
    settingsVersion: state.settingsVersion,
  });
  await panel.getByRole("button", { name: "Minimize chat" }).click();
  await page.goto("/#Findings");
  await openChat(page);
  await input.fill("Explain");
  await input.press("Shift+Enter");
  await input.pressSequentially("that.");
  await panel.getByRole("button", { name: "Send message" }).click();
  await expect(panel.locator(".chat-answer")).toHaveCount(2);
  expect(requests[1]).toMatchObject({
    question: "Explain\nthat.",
    history: [
      {
        question: "What should I fix first?",
        answer: "Consider F1. <b>Plain text</b>",
      },
    ],
  });
  await panel.locator(".chat-links button").last().click();
  await expect(page).toHaveURL("/#" + audit.id + "/finding/" + id);
  await expect(
    page.locator(".finding-list details[open]").first(),
  ).toContainText(finding.title);
  await expect(panel).toBeHidden();
  await openChat(page);
  await panel.getByRole("button", { name: "New chat" }).click();
  await expect(panel.getByRole("log")).toHaveCount(0);
});

test("audit picker and general questions isolate context, retry deliberately, limit history", async ({
  page,
}) => {
  const requests: { scope: string; history: unknown[] }[] = [];
  await page.route("**/api/chat", async (route) => {
    requests.push(route.request().postDataJSON());
    if (requests.length === 1)
      return route.fulfill({
        status: 409,
        json: { detail: "Context changed." },
      });
    await route.fulfill({
      json: { answer: "Reply " + requests.length, references: [] },
    });
  });
  await page.goto("/#Audits");
  const panel = await openChat(page);
  const picker = panel.getByRole("combobox"),
    input = panel.getByRole("textbox"),
    send = panel.getByRole("button", { name: "Send message" });
  const id = await picker
    .locator("optgroup option")
    .first()
    .getAttribute("value");
  await picker.selectOption(id!);
  await input.fill("What happened?");
  await send.click();
  await expect(panel.getByRole("alert")).toContainText("Context changed.");
  await expect(input).toHaveValue("What happened?");
  expect(requests).toHaveLength(1);
  await send.click();
  await expect(panel.getByText("Reply 2", { exact: false })).toBeVisible();
  expect(requests[1].scope).toBe(id);
  await picker.selectOption("none");
  await expect(panel.locator(".chat-answer")).toHaveCount(0);
  await panel.getByRole("button", { name: "Preview" }).click();
  await expect(panel.getByText(/No audit data is attached/)).toBeVisible();
  await panel.getByRole("button", { name: "Back" }).click();
  for (let i = 0; i < 6; i++) {
    await input.fill("General question " + i);
    await send.click();
    await expect(panel.locator(".chat-answer")).toHaveCount(i + 1);
  }
  expect(requests[2]).toMatchObject({ scope: "none", history: [] });
  expect(requests[7].history).toHaveLength(4);
  expect(requests[7].history[0]).toMatchObject({
    question: "General question 1",
  });
  await page.reload();
  await openChat(page);
  await expect(panel.getByRole("log")).toHaveCount(0);
});

test("minimizing keeps a pending question, stopping restores it without a replay", async ({
  page,
}) => {
  let done!: () => void;
  const wait = new Promise<void>((resolve) => (done = resolve));
  let calls = 0;
  await page.route("**/api/chat", async (route) => {
    calls++;
    await wait;
    await route
      .fulfill({ json: { answer: "Late response", references: [] } })
      .catch(() => {});
  });
  try {
    await page.goto("/#Settings");
    const panel = await openChat(page);
    await panel.getByRole("textbox").fill("Long question");
    await panel.getByRole("button", { name: "Send message" }).click();
    await expect.poll(() => calls).toBe(1);
    await page.getByRole("button", { name: "Close chat" }).click();
    await expect(page.locator(".chat-dot")).toBeVisible();
    await page.getByRole("button", { name: "Ask CyberShell" }).click();
    await panel.getByRole("button", { name: "Stop reply" }).click();
    await expect(panel.getByRole("textbox")).toHaveValue("Long question");
    await expect(panel.getByText(/Stopped/)).toBeVisible();
    done();
    await expect(
      panel.getByRole("button", { name: "Send message" }),
    ).toBeEnabled();
    await expect(panel.getByText("Late response")).toHaveCount(0);
    expect(calls).toBe(1);
  } finally {
    done();
  }
});

test("launcher follows navigation, respects dialogs and fits both themes on small screens", async ({
  page,
}) => {
  await page.goto("/#Overview");
  const launcher = page.locator(".chat-launch");
  await openChat(page);
  await page.keyboard.press("Escape");
  await expect(launcher).toBeFocused();
  await page.getByRole("button", { name: "Search workspace" }).click();
  await expect(launcher).toBeHidden();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Use light theme" }).click();
  for (const route of [
    "Overview",
    "Repositories",
    "Audits",
    "Findings",
    "Agents",
    "Benchmarks",
    "Usage",
    "Settings",
  ]) {
    await page.goto("/#" + route);
    await expect(launcher).toBeVisible();
  }
  for (const [width, height] of [
    [320, 568],
    [390, 844],
    [740, 360],
    [1024, 768],
  ]) {
    await page.setViewportSize({ width, height });
    const panel = await openChat(page);
    await expect(panel).toBeInViewport({ ratio: 0.99 });
    await expect(panel.getByRole("textbox")).toBeInViewport();
    expect(await panel.evaluate((el) => el.scrollWidth - el.clientWidth)).toBe(
      0,
    );
    await panel.getByRole("button", { name: "Minimize chat" }).click();
    await expect(launcher).toBeVisible();
  }
});
