import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  ArrowUp,
  ArrowUpRight,
  ChevronDown,
  ScanLine,
  ShieldAlert,
  Eye,
  FileText,
  Layers,
  ListChecks,
  MessageCircleMore,
  Minus,
  Settings2,
  Sparkles,
  Square,
  SquarePen,
  X,
} from "lucide-react";
import {
  api,
  ApiError,
  date,
  destination,
  paid,
  pretty,
  providerNames,
  type State,
  type Run,
} from "./api";
import {
  ChatResults,
  indexFindings,
  shortcut,
  findingPath,
  type Target,
  type Message,
  type Reply,
} from "./ChatFindings";
import "./chat.css";
import "./chat-findings.css";

function sourceNote(changed: boolean | null) {
  if (changed === null) return " · Current files unverified";
  return changed ? " · Source changed" : "";
}

type Finding = {
  ref: string;
  title: string;
  path: string;
  line: number | null;
  severity: string;
  status: string;
  repository: string;
  sourceChanged: boolean | null;
  explanation: string;
  impact: string;
  recommendation: string;
};
type Context = {
  scope: string;
  active: number;
  auditCount: number;
  severity: Record<string, number>;
  reports: {
    repository: string;
    mode: string;
    state: string;
    active: number;
    started: string;
    sourceChanged: boolean | null;
    tests: Record<string, number>;
    patches: Record<string, number>;
  }[];
  findings: Finding[];
};
type Preview = {
  contextVersion: string;
  sourceStatus?: { changed: number; unknown: number; project: string | null };
  context: Context | null;
  targets: Target[];
  report?: Run;
};
type Props = {
  data: State;
  go: (route: string) => void;
  refresh: () => Promise<void>;
  offline: boolean;
  newAudit: (project?: string, mode?: "Quick" | "Standard") => void;
};

const counts = (fields: Record<string, number>) =>
  Object.entries(fields)
    .map(([key, n]) => n + " " + key)
    .join(" · ") || "None";

function PreviewDetails({
  context,
  history,
}: {
  context: Context | null;
  history: Message[];
}) {
  return (
    <div className="chat-details">
      <strong>What gets sent</strong>
      <p>
        Your question
        {history.length > 0
          ? " and the last " +
            history.length +
            (history.length === 1 ? " exchange" : " exchanges")
          : ""}
        {context
          ? ", plus the audit summaries below. Source files, evidence and patch contents stay out of the attachment."
          : ". No audit data is attached."}
      </p>
      {context && (
        <>
          <b>
            {context.active} active · {context.scope}
          </b>
          <p>{counts(context.severity)}</p>
          {context.reports.map((r, i) => (
            <details key={i}>
              <summary>
                {r.repository} · {r.mode} · {r.active} active
              </summary>
              <p>
                {r.state} · {new Date(r.started).toLocaleString()}
                {sourceNote(r.sourceChanged)}
              </p>
              <p>
                Tests · {counts(r.tests)}
                <br />
                Patches · {counts(r.patches)}
              </p>
            </details>
          ))}
          {context.findings.map((f) => (
            <details key={f.ref}>
              <summary>
                {f.ref} · {f.severity} · {f.title}
              </summary>
              <p>
                {f.repository} · {f.path}
                {f.line ? ":" + f.line : " · Line unconfirmed"} · {f.status}
                {sourceNote(f.sourceChanged)}
              </p>
              {f.explanation && <p>{f.explanation}</p>}
              <p>{f.impact}</p>
              <p>{f.recommendation}</p>
            </details>
          ))}
        </>
      )}
      <p>
        Only this tab keeps your chat. Your model provider may retain requests.
        Keep secrets out of your messages.
      </p>
    </div>
  );
}

export function WorkspaceChat({ data, go, refresh, offline, newAudit }: Props) {
  const [open, setOpen] = useState(false);
  const [unread, setUnread] = useState(false);
  const [scope, setScope] = useState("latest");
  const [preview, setPreview] = useState<Preview>();
  const [details, setDetails] = useState(false);
  const [reload, setReload] = useState(0);
  const [contextError, setContextError] = useState("");
  const [error, setError] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState("");
  const [notice, setNotice] = useState("");
  const widget = useRef<HTMLDivElement>(null);
  const launcher = useRef<HTMLButtonElement>(null);
  const stopButton = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const request = useRef<AbortController | null>(null);
  const version = useRef("");
  const { settings, runs } = data;
  const audits = runs.filter(
    (r) =>
      !r.benchmark &&
      !r.fix &&
      ["Completed", "Partial", "Inconclusive"].includes(r.state),
  );
  const context = preview?.context;
  const status = preview?.sourceStatus;
  const affected = data.projects.find((p) => p.id === status?.project);
  const history = messages.slice(-4);
  const index = useMemo(
    () =>
      indexFindings(
        preview?.report ? [...runs, preview.report] : runs,
        preview?.targets ?? [],
      ),
    [preview, runs],
  );
  const local =
    scope === "none" ? undefined : shortcut(draft, index, messages.at(-1));
  const model = pretty(settings.model);
  const general = scope === "none";
  const canSend = !!(
    draft.trim() &&
    preview &&
    !pending &&
    !offline &&
    !contextError
  );
  const prompts = general
    ? [
        "How do I prioritize a code review?",
        "What makes a test reliable?",
        "Explain regression testing",
      ]
    : context?.active === 0
      ? [
          "Summarize the audit coverage",
          "How should I interpret these results?",
          "What should I check next?",
        ]
      : [
          scope === "latest"
            ? "Summarize the latest findings"
            : "Summarize this audit",
          "What should I fix first?",
          "Which files are affected?",
        ];

  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (!open || general || pending || offline) return;
    const recheck = () => setReload((n) => n + 1);
    window.addEventListener("focus", recheck);
    return () => window.removeEventListener("focus", recheck);
  }, [open, general, pending, offline]);
  useEffect(() => {
    if (!open || pending || offline) return;
    const controller = new AbortController();
    setContextError("");
    api<Preview>(
      "chat/context?scope=" + encodeURIComponent(scope),
      undefined,
      controller.signal,
    )
      .then(async (next) => {
        // Compact history may omit findings and the source digest for an older run.
        if (data.runs.some((r) => r.id === scope && r.brief)) {
          const focused = await api<State>(
            "state?compact=true&focus=" + encodeURIComponent(scope),
            undefined,
            controller.signal,
          );
          next.report = focused.runs.find((r) => r.id === scope);
        }
        if (controller.signal.aborted) return;
        if (version.current && version.current !== next.contextVersion) {
          setMessages([]);
          setNotice("Audit data changed. Starting a new conversation.");
        }
        version.current = next.contextVersion;
        setPreview(next);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setContextError(e.message);
      });
    return () => controller.abort();
  }, [scope, open, reload, pending, offline, data.runs]);

  useLayoutEffect(() => {
    if (!open) return;
    if (pending) stopButton.current?.focus({ preventScroll: true });
    else if (!details && !window.matchMedia("(pointer: coarse)").matches)
      input.current?.focus({ preventScroll: true });
    setUnread(false);
  }, [open, details, pending, scope]);
  useLayoutEffect(() => {
    const el = input.current;
    if (!el || !open) return;
    el.style.height = "auto";
    el.style.height = el.scrollHeight + "px";
  }, [draft, open, details, pending]);
  useLayoutEffect(() => {
    if (!open || !log.current) return;
    const el = log.current;
    el.scrollTop = details ? 0 : el.scrollHeight;
    if (!details && !pending && messages.length) {
      const latest = el.querySelector<HTMLElement>(".chat-turn:last-child");
      if (
        latest &&
        latest.getBoundingClientRect().top < el.getBoundingClientRect().top
      ) {
        const start =
          (messages.at(-1)?.action === "fix" &&
            latest.querySelector<HTMLElement>("details[open] .fix-row")) ||
          latest.querySelector<HTMLElement>(".chat-answer") ||
          latest;
        el.scrollTop +=
          start.getBoundingClientRect().top -
          el.getBoundingClientRect().top -
          (start.classList.contains("fix-row")
            ? Math.max(8, (el.clientHeight - start.offsetHeight) / 2)
            : 10);
      }
    }
  }, [open, details, pending, messages]);

  // Keep the composer above a phone's on-screen keyboard.
  useLayoutEffect(() => {
    const viewport = window.visualViewport;
    const el = widget.current;
    if (!open || !viewport || !el) return;
    const resize = () => {
      if (viewport.scale !== 1) return;
      el.style.setProperty("--chat-height", viewport.height + "px");
      el.style.setProperty(
        "--chat-lift",
        Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop) +
          "px",
      );
    };
    resize();
    viewport.addEventListener("resize", resize);
    viewport.addEventListener("scroll", resize);
    return () => {
      viewport.removeEventListener("resize", resize);
      viewport.removeEventListener("scroll", resize);
      el.style.removeProperty("--chat-height");
      el.style.removeProperty("--chat-lift");
    };
  }, [open]);

  function close() {
    setOpen(false);
    requestAnimationFrame(() =>
      launcher.current?.focus({ preventScroll: true }),
    );
  }
  function navigate(path: string) {
    close();
    go(path);
  }
  function audit(project?: string) {
    const current = audits.find((r) => r.id === scope);
    close();
    newAudit(project ?? current?.project);
  }
  function showLocal(question: string, reply: Reply) {
    setMessages((prev) => [...prev, { question, ...reply }]);
    setDetails(false);
    setError("");
    setNotice("");
    if (
      reply.references.length === 1 &&
      /^(please )?(open|go to) /i.test(question)
    )
      navigate(findingPath(reply.references[0]));
  }
  function reset(next = scope) {
    setMessages([]);
    setDraft("");
    setError("");
    setNotice("");
    setDetails(false);
    if (next !== scope) {
      version.current = "";
      setPreview(undefined);
      setScope(next);
    }
    input.current?.focus();
  }
  async function send() {
    if (!canSend || !preview || request.current) return;
    const question = draft.trim();
    if (local) {
      setDraft("");
      showLocal(question, local);
      return;
    }
    const controller = new AbortController();
    request.current = controller;
    setPending(question);
    setError("");
    setNotice("");
    setDraft("");
    setDetails(false);
    try {
      const response = await api<Reply>(
        "chat",
        {
          scope,
          question,
          history: history.map(({ question, answer, references }) => ({
            question,
            answer,
            ...(references.length
              ? { references: references.slice(0, 24).map((t) => t.ref) }
              : {}),
          })),
          contextVersion: preview.contextVersion,
          settingsVersion: data.settingsVersion,
          consent: true,
        },
        controller.signal,
      );
      if (!controller.signal.aborted)
        setMessages((prev) => [...prev, { question, ...response }]);
    } catch (e) {
      setDraft(question);
      if (controller.signal.aborted)
        setNotice("Stopped. Your question is ready to edit.");
      else {
        setError(
          e instanceof ApiError
            ? e.message
            : "Connection lost. Check the local server before sending again.",
        );
        if (e instanceof ApiError && [404, 409].includes(e.status)) {
          setPreview(undefined);
          await refresh();
        }
      }
    } finally {
      request.current = null;
      setPending("");
      setUnread(true);
    }
  }
  const toggleLabel = open ? "Close chat" : "Ask CyberShell";
  return (
    <div
      ref={widget}
      className="chat-widget"
      onKeyDown={(e) => {
        if (
          open &&
          e.key === "Escape" &&
          !(e.target as Element).closest("dialog")
        ) {
          e.stopPropagation();
          if (details) setDetails(false);
          else close();
        }
      }}
    >
      <button
        ref={launcher}
        className="chat-launch"
        aria-label={toggleLabel}
        title={toggleLabel}
        aria-expanded={open}
        aria-controls={open ? "workspace-chat" : undefined}
        onClick={() => (open ? close() : setOpen(true))}
      >
        {open ? <X /> : <MessageCircleMore />}
        {!open && (pending || unread) && (
          <span
            className="chat-dot"
            aria-label={pending ? "Waiting for reply" : "New chat update"}
          />
        )}
      </button>
      {open && (
        <div
          className="chat-panel"
          role="region"
          aria-label="Workspace chat"
          id="workspace-chat"
        >
          <div className="chat-head">
            <span className="chat-symbol">
              <Sparkles />
            </span>
            <div className="chat-identity">
              <strong>Ask CyberShell</strong>
              <div title={destination(settings)}>
                {providerNames[settings.provider]} · {model}
                {settings.effort !== "default" && " · " + settings.effort}
              </div>
            </div>
            <button
              className="chat-tool"
              aria-label="Chat model settings"
              title="Chat model settings"
              onClick={() => navigate("Settings")}
            >
              <Settings2 />
            </button>
            <button
              className="chat-tool"
              aria-label="New chat"
              title="New chat"
              disabled={!!pending}
              onClick={() => reset()}
            >
              <SquarePen />
            </button>
            <button
              className="chat-tool"
              aria-label="Minimize chat"
              title="Minimize chat"
              onClick={close}
            >
              <Minus />
            </button>
          </div>
          <div className="chat-source">
            <div className="chat-scope">
              <Layers />
              <select
                aria-label="Chat context"
                value={scope}
                disabled={!!pending}
                onChange={(e) => reset(e.target.value)}
              >
                <option value="latest">
                  Latest findings
                  {scope === "latest" && context ? " · " + context.active : ""}
                </option>
                <option value="none">No audit data</option>
                <optgroup label="Individual audits">
                  {audits.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name} · {r.mode} · {date(r.started)}
                    </option>
                  ))}
                </optgroup>
                {!general &&
                  scope !== "latest" &&
                  !audits.some((r) => r.id === scope) && (
                    <option value={scope}>Audit unavailable</option>
                  )}
              </select>
              <ChevronDown />
            </div>
            <button
              className="chat-tool chat-preview"
              disabled={!preview || !!pending}
              onClick={() => {
                if (!details) setReload((n) => n + 1);
                setDetails(!details);
              }}
              aria-pressed={details}
              title="Preview what gets sent"
            >
              <Eye />
              {details ? "Back" : "Preview"}
            </button>
          </div>
          {status && (status.changed > 0 || status.unknown > 0) && (
            <div role="status" className="chat-hint chat-source-status">
              <span>
                {status.changed > 0
                  ? "Source changed"
                  : "Current files unverified"}
                {affected ? " · " + affected.name : ""}
                {status.changed + status.unknown > 1
                  ? " and " + (status.changed + status.unknown - 1) + " more"
                  : ""}
                . Showing saved results.
              </span>
              {affected && (
                <button
                  className="link"
                  disabled={offline || !!pending}
                  onClick={() => {
                    close();
                    newAudit(affected.id, "Quick");
                  }}
                >
                  Set up Quick audit
                </button>
              )}
            </div>
          )}
          {context &&
            (context.active > context.findings.length ||
              context.auditCount > context.reports.length) && (
              <div className="chat-hint">
                Details for {context.findings.length} of {context.active}{" "}
                findings by severity · {context.reports.length} of{" "}
                {context.auditCount} reports
              </div>
            )}
          <div className="chat-scroll" ref={log}>
            {details && preview ? (
              <PreviewDetails context={preview.context} history={history} />
            ) : !messages.length && !pending ? (
              <div className="chat-welcome">
                <strong>How can I help?</strong>
                <p>
                  {general
                    ? "Ask a general question without attaching audit data."
                    : context?.auditCount === 0
                      ? "No finished audits yet. You can still ask a general question."
                      : "Ask about findings or plan a fix. Try “show F1” or “fix F2” for a local shortcut."}
                </p>
                {prompts.map((text, i) => {
                  const Glyph = [FileText, ListChecks, Layers][i];
                  return (
                    <button
                      className="chat-prompt"
                      key={text}
                      onClick={() => {
                        setDraft(text);
                        input.current?.focus();
                      }}
                    >
                      <Glyph />
                      <span>{text}</span>
                      <ArrowUpRight />
                    </button>
                  );
                })}
              </div>
            ) : (
              <div role="log" aria-label="Conversation">
                {messages.map((message, i) => (
                  <div className="chat-turn" key={i}>
                    <div className="chat-question">{message.question}</div>
                    <div className="chat-answer">
                      <div className="chat-author">
                        <Sparkles />
                        {message.local ? "CyberShell · Local" : model}
                      </div>
                      {message.answer}
                    </div>
                    <ChatResults
                      reply={message}
                      index={index}
                      navigate={navigate}
                      close={close}
                      audit={audit}
                    />
                  </div>
                ))}
                {pending && (
                  <div className="chat-turn">
                    <div className="chat-question">{pending}</div>
                    <div className="chat-author" role="status">
                      <Sparkles />
                      Waiting for {model}…
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
          {notice && (
            <div role="status" className="chat-hint">
              {notice}
            </div>
          )}
          {(error || contextError || offline) && (
            <div className="chat-error" role="alert">
              {offline
                ? "Reconnect to the local server to send a message."
                : contextError || error}{" "}
              {!offline &&
                (contextError ? (
                  <button
                    className="link"
                    onClick={() => setReload((n) => n + 1)}
                  >
                    Retry
                  </button>
                ) : (
                  <button className="link" onClick={() => navigate("Settings")}>
                    Model settings
                  </button>
                ))}
            </div>
          )}
          <div className="chat-foot">
            {!general && !details && !pending && (
              <div className="chat-tools">
                <button
                  disabled={!preview || offline || !!contextError}
                  onClick={() =>
                    showLocal(
                      "Show findings",
                      shortcut("Show findings", index)!,
                    )
                  }
                >
                  <ShieldAlert />
                  Browse findings
                </button>
                <button disabled={offline} onClick={() => audit()}>
                  <ScanLine />
                  New audit
                </button>
              </div>
            )}
            <div className="chat-compose">
              <textarea
                rows={1}
                maxLength={2000}
                value={draft}
                disabled={!!pending}
                ref={input}
                placeholder={
                  pending ? "Waiting for a reply…" : "Ask a question…"
                }
                aria-label="Ask a question"
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (
                    e.key === "Enter" &&
                    !e.shiftKey &&
                    !e.nativeEvent.isComposing
                  ) {
                    e.preventDefault();
                    void send();
                  }
                }}
              />
              {pending ? (
                <button
                  className="chat-send"
                  ref={stopButton}
                  title="Stop reply"
                  aria-label="Stop reply"
                  onClick={() => request.current?.abort()}
                >
                  <Square fill="currentColor" />
                </button>
              ) : (
                <button
                  className="chat-send"
                  disabled={!canSend}
                  title="Send message"
                  aria-label="Send message"
                  onClick={() => void send()}
                >
                  <ArrowUp />
                </button>
              )}
            </div>
            <div className="chat-meta">
              <span>
                {local
                  ? "Local shortcut"
                  : paid(settings.provider)
                    ? "API charges may apply"
                    : settings.provider === "chatgpt"
                      ? "Uses ChatGPT allowance"
                      : "Local model"}
              </span>
              <span>
                {draft.length > 1700
                  ? draft.length + "/2000"
                  : local
                    ? "No model call"
                    : "One call per question"}
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
