import { useState, useEffect, type ReactNode } from "react";
import { Cloud, Cpu, Monitor, RefreshCw, Plug, Check } from "lucide-react";
import {
  api,
  paid,
  type Connection,
  providerNames,
  type Provider,
  type Health,
  type Settings,
} from "./api";
import { Badge } from "./components";
import "./connections.css";

const providers = [
  {
    id: "chatgpt",
    icon: Cloud,
    caption: "ChatGPT login",
    setup:
      "Install Codex CLI, run codex login in your terminal and sign in with ChatGPT. Then refresh the model list.",
  },
  {
    id: "ollama",
    icon: Cpu,
    caption: "Local · 11434",
    setup:
      "Start Ollama on this computer with ollama serve. Install a compatible local model, then refresh the list.",
  },
  {
    id: "lmstudio",
    icon: Monitor,
    caption: "Local · 1234",
    setup:
      "Open LM Studio, load a compatible model and start the local server on port 1234 in Developer. Then refresh the list.",
  },
  {
    id: "anthropic",
    icon: Cloud,
    caption: "Anthropic API",
    setup: "Add your Anthropic API key, then choose a Claude model.",
  },
  {
    id: "openrouter",
    icon: Cloud,
    caption: "Model gateway",
    setup: "Add your OpenRouter key to choose a model.",
  },
  {
    id: "xai",
    icon: Cloud,
    caption: "xAI API",
    setup: "Add your xAI key to choose a Grok model.",
  },
] as const;

type Props = {
  saved: Settings;
  draft: Settings;
  health?: Health;
  edit: (settings: Settings) => void;
  refresh: () => void;
  children: ReactNode;
  second?: boolean;
};

export function ConnectionPanel({
  saved,
  draft,
  health,
  edit,
  refresh,
  children,
  second,
}: Props) {
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<{
    key: string;
    ok: boolean;
    text: string;
  }>();
  const { provider, model, effort } = draft;
  const connection = providers.find((p) => p.id === provider)!;
  const key = JSON.stringify({ provider, model, effort });
  const known = health?.provider === provider ? health : undefined;
  const available =
    known?.reachable &&
    !!known.models[model] &&
    (provider !== "chatgpt" || known.models[model].includes(effort));
  const size = Object.keys(known?.models || {}).length;
  function pick(id: Provider) {
    if (id === provider) return;
    setResult(undefined);
    const current = id === saved.provider;
    const profiles = Object.fromEntries(
      Object.entries(draft.profiles).map(([role, p]) => [
        role,
        {
          ...p,
          model: current ? saved.profiles[role].model : "",
          effort: current ? saved.profiles[role].effort : "",
        },
      ]),
    );
    edit({
      ...draft,
      provider: id,
      model: current ? saved.model : id === "chatgpt" ? "gpt-6-luna" : "",
      effort: current ? saved.effort : "low",
      profiles,
    });
  }
  async function test() {
    setTesting(true);
    setResult(undefined);
    try {
      const reply = await api<{ seconds: number; model: string }>(
        "runtime/test",
        { provider, model, effort },
      );
      setResult({
        ok: true,
        key,
        text:
          reply.model +
          " returned a valid structured reply in " +
          reply.seconds +
          "s.",
      });
    } catch (error) {
      setResult({ ok: false, key, text: (error as Error).message });
    } finally {
      setTesting(false);
    }
  }
  return (
    <section className="card pad stack connections">
      <div className="row wrap">
        <div>
          <h3>{second ? "Reviewer connection" : "Model connection"}</h3>
          <small>
            {second
              ? "Gets the same evidence in a separate call. Disagreements require review."
              : "Choose a provider for all seven roles. You can assign individual models in Agents."}
          </small>
        </div>
        <button
          disabled={!known || testing}
          onClick={() => {
            setResult(undefined);
            refresh();
          }}
        >
          <RefreshCw />
          Refresh models
        </button>
      </div>
      <div className="providers">
        {providers.map(({ id, icon: Icon, caption }) => (
          <button
            key={id}
            disabled={testing}
            aria-pressed={id === provider}
            onClick={() => pick(id)}
          >
            <Icon />
            <span>
              {providerNames[id]}
              <small>{caption}</small>
            </span>
            {id === provider && <Check />}
          </button>
        ))}
      </div>
      {paid(provider) && (
        <KeyInput
          key={provider}
          provider={provider}
          refresh={refresh}
          connected={!!known?.authenticated}
        />
      )}
      <div className="connection-summary">
        <Badge>
          {!known
            ? "Checking"
            : known.reachable
              ? paid(provider)
                ? "Models listed"
                : "Connected"
              : "Offline"}
        </Badge>
        <span>
          {!known
            ? "Looking for models…"
            : !known.installed
              ? "Codex CLI is required for this connection."
              : known.reachable
                ? size +
                  " available model" +
                  (size !== 1 ? "s" : "") +
                  " · " +
                  known.version
                : connection.setup}
        </span>
      </div>
      {known && (!known.installed || !known.reachable || !size) && (
        <small>
          {!known.installed
            ? "Install the Codex CLI, restart CyberShell and refresh models."
            : known.reachable
              ? connection.setup
              : ""}{" "}
          {provider !== "chatgpt" && !paid(provider)
            ? "Choose a local model that supports structured output through the Responses API."
            : ""}
        </small>
      )}
      {children}
      {!second && provider !== saved.provider && (
        <p className="warning">
          Changing providers resets model and effort overrides. Role
          instructions and enabled roles stay the same. Save changes to use this
          provider.
        </p>
      )}
      <div className="test-model">
        <div>
          <strong>Check a structured reply</strong>
          <small>
            {provider === "chatgpt"
              ? "Uses one Codex invocation from your ChatGPT allowance."
              : paid(provider)
                ? "Verify your API key with one call. Provider charges may apply."
                : "Sends a small prompt to your selected local server."}{" "}
            No repository content is included.
          </small>
        </div>
        <button onClick={test} disabled={!available || testing}>
          <Plug />
          {testing ? "Testing…" : "Test model"}
        </button>
      </div>
      {result?.key === key && (
        <p role="status" className={result.ok ? "connection-ok" : "warning"}>
          {result.text}
        </p>
      )}
    </section>
  );
}

function KeyInput({
  provider,
  refresh,
  connected,
}: {
  provider: Provider;
  refresh: () => void;
  connected: boolean;
}) {
  const [key, setKey] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  async function update(value: string | null) {
    setBusy(true);
    setError("");
    try {
      await api("keys/" + provider, { key: value });
      setKey("");
      refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="key-input">
      <label>
        {providerNames[provider]} API key
        <div className="inline wrap">
          <input
            type="password"
            spellCheck={false}
            autoComplete="off"
            maxLength={512}
            value={key}
            placeholder={
              connected ? "Key configured · Enter to replace" : "Paste API key"
            }
            onChange={(e) => setKey(e.target.value)}
          />
          <button
            type="button"
            disabled={busy || !key.trim()}
            onClick={() => update(key.trim())}
          >
            Use key
          </button>
          {connected && (
            <button type="button" disabled={busy} onClick={() => update(null)}>
              Disconnect
            </button>
          )}
        </div>
      </label>
      <small>
        Shared by both roles on this server until restart. Disconnect disables
        this provider until you add a key or restart. Selected code goes to{" "}
        {providerNames[provider]}
        {provider === "openrouter" ? " and its model host" : ""} when you
        authorize a run. API charges may apply.
      </small>
      {error && <p className="warning">{error}</p>}
    </div>
  );
}

export function SecondReviewer({
  draft,
  saved,
  edit,
  recheck,
  refresh,
}: Pick<Props, "draft" | "saved" | "edit" | "refresh"> & { recheck: number }) {
  const c = draft.secondary;
  const [health, setHealth] = useState<Health>();
  useEffect(() => {
    let live = true;
    setHealth(undefined);
    if (c)
      api<Health>("runtime?provider=" + c.provider)
        .then((h) => {
          if (live) setHealth(h);
        })
        .catch(() => {
          if (live)
            setHealth({
              provider: c.provider,
              models: {},
              reachable: false,
              installed: true,
              version: "",
              docker: false,
              authenticated: false,
            });
        });
    return () => {
      live = false;
    };
  }, [c?.provider, recheck]);
  const change = (secondary: Connection | null) =>
    edit({ ...draft, secondary });
  return (
    <div className="stack">
      <section className="card pad row wrap">
        <div>
          <h3>Secondary reviewer</h3>
          <small>
            Optional second opinion on Standard and Deep findings and every Fix
            it now change.
          </small>
        </div>
        <label className="check">
          <input
            type="checkbox"
            checked={!!c}
            onChange={(e) =>
              change(
                e.target.checked
                  ? saved.secondary || {
                      provider: draft.provider,
                      model: draft.model,
                      effort: draft.effort,
                    }
                  : null,
              )
            }
          />
          Enable secondary reviewer
        </label>
      </section>
      {c && (
        <ConnectionPanel
          second
          saved={{ ...saved, ...(saved.secondary || saved) }}
          draft={{ ...draft, ...c }}
          health={health}
          edit={({ model, provider, effort }) =>
            change({ model, provider, effort })
          }
          refresh={refresh}
        >
          <div className={c.provider === "chatgpt" ? "pair" : ""}>
            <label>
              Reviewer model
              <select
                value={c.model}
                onChange={(e) =>
                  change({
                    ...c,
                    model: e.target.value,
                    effort: health?.models[e.target.value]?.[0] || "low",
                  })
                }
              >
                {!c.model && <option value="">Choose a model</option>}
                {[...new Set([c.model, ...Object.keys(health?.models || {})])]
                  .filter(Boolean)
                  .map((v) => (
                    <option key={v}>{v}</option>
                  ))}
              </select>
            </label>
            {c.provider === "chatgpt" && (
              <label>
                Reviewer effort
                <select
                  value={c.effort}
                  onChange={(e) => change({ ...c, effort: e.target.value })}
                >
                  {(health?.models[c.model] || [c.effort]).map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              </label>
            )}
          </div>
        </ConnectionPanel>
      )}
    </div>
  );
}
