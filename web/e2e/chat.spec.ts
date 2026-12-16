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
        action: "answer",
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
        references: ["F1"],
      },
    ],
  });
  await panel.locator(".chat-jump").last().click();
  await expect(page).toHaveURL("/#Findings/" + audit.id + "/" + id);
  await expect(
    page.getByRole("heading", { name: "Findings", exact: true }),
  ).toBeVisible();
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

test("local chat shows the original fields and opens the precise Findings record on reload", async ({
  page,
}) => {
  const state = await (await page.request.get("/api/state")).json();
  const { targets } = await (
    await page.request.get("/api/chat/context")
  ).json();
  const { audit, id } = targets[0];
  const run = state.runs.find((r: { id: string }) => r.id === audit);
  const finding = run.findings.find((f: { id: string }) => f.id === id);
  let calls = 0;
  await page.route("**/api/chat", async (route) => {
    calls++;
    await route.abort();
  });
  await page.goto("/#Overview");
  const chat = await openChat(page);
  await chat.getByRole("button", { name: "Browse findings" }).click();
  await chat.getByRole("searchbox").fill(id);
  await expect(chat.locator(".chat-result")).toHaveCount(1);
  await chat.locator("summary").click();
  const notes = chat.locator(".finding-notes");
  const fields = [
    finding.evidence,
    finding.impact,
    finding.fix,
    finding.explanation,
  ];
  await expect(notes.locator("h4")).toHaveText([
    "Evidence",
    "Impact",
    "Recommendation",
    "Explanation",
  ]);
  await expect(notes.locator("p")).toHaveText(fields);
  await chat.locator(".chat-jump").click();
  await expect(page).toHaveURL("/#Findings/" + audit + "/" + id);
  await page.reload();
  await expect(page.locator("main .issue[open] .finding-notes p")).toHaveText(
    fields,
  );
  await expect(page.locator("main .issue")).toHaveCount(1);
  await page.getByRole("button", { name: "Show latest findings" }).click();
  await expect(page).toHaveURL("/#Findings");
  expect(calls).toBe(0);
});

test("chat repairs use the same caution, approval, notes, test choices and self-review endpoint", async ({
  page,
}) => {
  const { targets } = await (
    await page.request.get("/api/chat/context")
  ).json();
  const { audit, id } = targets[0];
  const state = await (await page.request.get("/api/state")).json();
  let questions = 0;
  const starts: { url: string; body: unknown }[] = [];
  await page.route("**/api/chat", async (route) => {
    questions++;
    await route.abort();
  });
  await page.route("**/api/audits/*/fix/*", async (route) => {
    starts.push({
      url: new URL(route.request().url()).pathname,
      body: route.request().postDataJSON(),
    });
    await route.fulfill({ json: { id: "acbdef123456" } });
  });
  await page.goto("/#Usage");
  const chat = await openChat(page);
  const input = chat.getByRole("textbox");
  await input.fill("Fix F1");
  await expect(chat.getByText("No model call", { exact: true })).toBeVisible();
  await input.press("Enter");
  await expect(chat.locator("details[open]")).toContainText("Large fix");
  const fix = chat.getByRole("button", { name: "Fix it now" });
  await fix.click();
  const dialog = page.getByRole("dialog", { name: "Fix it now" });
  await expect(dialog).toContainText("Repair and self-review");
  const confirm = dialog.getByRole("button", { name: "Start fix and review" });
  await expect(confirm).toBeDisabled();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(chat).toBeVisible();
  await fix.click();
  await dialog.getByLabel(/I understand/).check();
  await dialog.getByLabel(/Engineer notes/).fill("Keep the newer value.");
  await expect(confirm).toBeEnabled();
  expect(starts).toHaveLength(0);
  await confirm.click();
  await expect(page).toHaveURL("/#acbdef123456");
  await expect(chat).toBeHidden();
  expect(questions).toBe(0);
  expect(starts).toEqual([
    {
      url: "/api/audits/" + audit + "/fix/" + id,
      body: {
        consent: true,
        acknowledged: true,
        notes: "Keep the newer value.",
        tests: false,
        settingsVersion: state.settingsVersion,
      },
    },
  ]);
});

test("model-selected actions need confirmation and manual issues stay manual on mobile", async ({
  page,
}) => {
  const { targets, context } = await (
    await page.request.get("/api/chat/context")
  ).json();
  const manual =
    targets[
      context.findings.findIndex((f: { title: string }) =>
        f.title.includes("Sensitive-looking"),
      )
    ];
  const seen: string[] = [];
  await page.route("**/api/**", async (route) => {
    const req = route.request();
    if (req.method() === "GET") return route.continue();
    if (new URL(req.url()).pathname === "/api/chat") {
      const review = req.postDataJSON().question.startsWith("Could");
      return route.fulfill({
        json: {
          answer: "Review this.",
          references: [manual],
          action: review ? "audit" : "fix",
        },
      });
    }
    seen.push(req.url());
    await route.abort();
  });
  await page.setViewportSize({ width: 320, height: 600 });
  await page.goto("/#Findings");
  const chat = await openChat(page);
  const input = chat.getByRole("textbox");
  await input.fill("Can you fix the redacted item?");
  await input.press("Enter");
  await expect(chat.locator(".issue[open]")).toContainText("Manual review");
  await expect(chat.getByRole("button", { name: "Fix it now" })).toHaveCount(0);
  expect(
    await chat
      .locator(".chat-scroll")
      .evaluate((el) => el.scrollWidth - el.clientWidth),
  ).toBe(0);
  await input.fill("Could you recheck the project?");
  await input.press("Enter");
  const setup = chat.getByRole("button", { name: "Set up audit" });
  await expect(setup).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await setup.click();
  const dialog = page.getByRole("dialog", { name: "New audit" });
  await expect(dialog).toBeVisible();
  await expect(
    dialog.getByRole("button", { name: "Start audit" }),
  ).toBeDisabled();
  await page.keyboard.press("Escape");
  expect(seen).toEqual([]);
});

test("a selected historical audit loads its full finding and never routes by title alone", async ({
  page,
}) => {
  const full = await (await page.request.get("/api/state")).json();
  const first = full.runs[0];
  const prior = {
    ...first,
    id: "bac123456789",
    started: first.started - 500,
    findings: [
      { ...first.findings[0], evidence: "Original historical evidence" },
    ],
  };
  const target = { audit: prior.id, id: prior.findings[0].id, ref: "F1" };
  await page.route("**/api/state*", async (route) => {
    const focused =
      new URL(route.request().url()).searchParams.get("focus") === prior.id;
    await route.fulfill({
      json: {
        ...full,
        runs: [
          first,
          focused ? prior : { ...prior, brief: true, findings: [] },
        ],
      },
    });
  });
  await page.route("**/api/chat/context?scope=" + prior.id, async (route) => {
    await route.fulfill({
      json: {
        contextVersion: "historical",
        targets: [target],
        context: {
          active: 1,
          auditCount: 1,
          reports: [],
          findings: [],
          severity: {},
        },
      },
    });
  });
  await page.route("**/api/chat", (route) => route.abort());
  await page.goto("/#Overview");
  const chat = await openChat(page);
  await chat.getByRole("combobox").selectOption(prior.id);
  await chat.getByRole("textbox").fill("Show F1");
  await chat.getByRole("button", { name: "Send message" }).click();
  await expect(chat.locator(".issue[open]")).toContainText(
    "Original historical evidence",
  );
  await chat.getByRole("textbox").fill("Open F1");
  await chat.getByRole("textbox").press("Enter");
  await expect(page).toHaveURL("/#Findings/" + prior.id + "/" + target.id);
  await expect(page.locator("main .issue[open]")).toContainText(
    "Original historical evidence",
  );
});

test("a free-form repair offers editable user instructions and source links without sending evidence back", async ({
  page,
}) => {
  const { targets } = await (
    await page.request.get("/api/chat/context")
  ).json();
  const state = await (await page.request.get("/api/state")).json();
  const target = targets[0];
  const run = state.runs.find((r: { id: string }) => r.id === target.audit);
  const original = run.findings.find((f: { id: string }) => f.id === target.id);
  const question = "Can you fix the duplicate and keep the newest value?";
  const requests: Record<string, unknown>[] = [];
  await page.route("**/api/chat", async (route) => {
    requests.push(route.request().postDataJSON());
    await route.fulfill({
      json: {
        answer: "Review the proposed next step.",
        action: "fix",
        references: [target],
      },
    });
  });
  await page.goto("/#Overview");
  const panel = await openChat(page);
  const input = panel.getByRole("textbox");
  await input.fill(question);
  await input.press("Enter");
  const fix = panel.getByRole("button", { name: "Fix it now" });
  await expect(fix).toBeInViewport();
  await fix.click();
  const notes = page.getByRole("dialog").getByLabel(/Engineer notes/);
  await expect(notes).toHaveValue(question);
  await notes.fill("Keep the newest value and ordering.");
  await page.keyboard.press("Escape");
  await input.fill("What is the priority?");
  await input.press("Enter");
  await expect(panel.locator(".chat-answer")).toHaveCount(2);
  expect(JSON.stringify(requests)).not.toContain(original.evidence);
  await panel.locator(".source-back").last().click();
  await expect(panel).toBeHidden();
  await expect(page).toHaveURL(
    new RegExp("#Repositories/" + run.project + "\\?"),
  );
  const query = new URLSearchParams(new URL(page.url()).hash.split("?")[1]);
  expect(query.get("file")).toBe(original.path);
  expect(query.get("audit")).toBe(target.audit);
  expect(query.get("line")).toBe(String(original.line));
});
