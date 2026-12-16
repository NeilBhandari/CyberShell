import { ModelFields, listed, useProviderModels } from "./ModelFields";
import { useId, useState, useEffect, type ReactNode } from "react";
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
  const claudeCli = provider === "claude_cli";
  const service = claudeCli ? "anthropic" : provider;
  const connection = providers.find((p) => p.id === service)!;
  const key = JSON.stringify({ provider, model, effort });
  useEffect(() => {
    if (!health) setResult(undefined);
  }, [health]);
  const known = health?.provider === provider ? health : undefined;
  const available = listed(health, draft);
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
      effort: current ? saved.effort : id === "chatgpt" ? "low" : "default",
      profiles,
    });
  }
  async function test() {
    setTesting(true);
    setResult(undefined);
    try {
      const reply = await api<{
        seconds: number;
        model: string;
        usage?: { reportedModel?: string };
      }>("runtime/test", { provider, model, effort });
      setResult({
        ok: true,
        key,
        text:
          reply.model +
          " returned a valid structured reply in " +
          reply.seconds +
          "s. " +
          (reply.usage?.reportedModel
            ? reply.usage.reportedModel === reply.model
              ? "Reported model matched."
              : "Catalog alias · " + reply.usage.reportedModel
            : "Model identity unverified. The runtime did not report an ID."),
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
          <h2 className="section-title">
            {second ? "Reviewer connection" : "Model connection"}
          </h2>
          <small>
            {second
              ? "Gets the same evidence in a separate call. Disagreements require review."
              : "Choose a provider for all seven roles. You can assign individual models in Agents."}
          </small>
        </div>
        <button
          disabled={testing}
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
            aria-pressed={id === service}
            onClick={() => id !== service && pick(id)}
          >
            <Icon />
            <span>
              {providerNames[id]}
              <small>{caption}</small>
            </span>
            {id === service && <Check />}
          </button>
        ))}
      </div>
      {service === "anthropic" && (
        <div className="stack">
          <label>
            Claude connection
            <select
              value={provider}
              onChange={(e) => pick(e.target.value as Provider)}
              disabled={testing}
            >
              <option value="anthropic">Anthropic API · Direct</option>
              <option value="claude_cli">
                Claude Code CLI · Anthropic API key
              </option>
            </select>
          </label>
          {claudeCli && (
            <small className="warning">
              Claude Code uses your Anthropic API key for model calls. Verify
              the selected executable under CLI versions before using it. API
              charges apply.
            </small>
          )}
        </div>
      )}
      {paid(provider) && (
        <KeyInput
          key={service}
          provider={service}
          refresh={refresh}
          health={known}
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
              ? known.cliSource === "Invalid override"
                ? "Check the environment override under CLI versions."
                : known.cliSource === "Missing selection"
                  ? "Saved version unavailable. Choose another under CLI versions."
                  : claudeCli
                    ? "Claude Code CLI is required for this connection."
                    : "Codex CLI is required for this connection."
              : known.reachable
                ? size +
                  " available model" +
                  (size !== 1 ? "s" : "") +
                  " · " +
                  known.version +
                  (known.cliSource && (!paid(provider) || claudeCli)
                    ? " · " + known.cliSource
                    : "")
                : known.authenticated
                  ? "Catalog unavailable. You can still test a model ID."
                  : connection.setup}
        </span>
      </div>
      {known && (!known.installed || !known.reachable || !size) && (
        <small>
          {!known.installed
            ? "Check the installation and rescan under CLI versions."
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
  health,
}: {
  provider: Provider;
  refresh: () => void;
  health?: Health;
}) {
  const [key, setKey] = useState(""),
    [persist, remember] = useState(false),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [notice, tell] = useState("");
  const inputId = useId();
  const store = health?.credential;
  async function update(value: string | null, forget = false) {
    setBusy(true);
    setError("");
    tell("");
    try {
      await api("keys/" + provider, {
        key: value,
        persist: !!value && persist,
        forget,
      });
      setKey("");
      remember(false);
      tell(
        forget
          ? "Saved key removed."
          : !value
            ? "Disconnected until restart."
            : persist
              ? "Saved securely for future sessions."
              : "Using this key for this session.",
      );
      refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="key-input">
      <div className="row wrap">
        <label htmlFor={"key-" + provider + inputId}>
          {providerNames[provider]} API key
        </label>
        {store?.source && (
          <span className="tag">
            {store.source === "Saved"
              ? "Saved on this device"
              : store.source + " key"}
          </span>
        )}
      </div>
      <div className="inline wrap">
        <input
          id={"key-" + provider + inputId}
          type="password"
          spellCheck={false}
          autoComplete="off"
          maxLength={512}
          disabled={busy}
          value={key}
          placeholder={
            health?.authenticated
              ? "Key configured · Enter to replace"
              : "Paste API key"
          }
          onChange={(e) => {
            setKey(e.target.value);
            tell("");
          }}
        />
        <button
          type="button"
          disabled={busy || !key.trim() || (persist && !store?.storage)}
          onClick={() => update(key.trim())}
        >
          {persist
            ? store?.saved
              ? "Replace saved key"
              : "Save securely"
            : "Use key"}
        </button>
        {health?.authenticated && store?.source !== "Saved" && (
          <button type="button" disabled={busy} onClick={() => update(null)}>
            Disconnect
          </button>
        )}
        {store?.saved && (
          <button
            type="button"
            disabled={busy}
            onClick={() => update(null, true)}
          >
            Forget saved key
          </button>
        )}
      </div>
      <label className="check">
        <input
          type="checkbox"
          disabled={busy || !store?.storage}
          checked={persist}
          onChange={(e) => remember(e.target.checked)}
        />
        Remember on this device{store?.storage && " · " + store.storage}
      </label>
      <small>
        {store?.storageError ||
          (health && !store?.storage
            ? "Secure storage unavailable. Use a session key."
            : persist
              ? "Both reviewers can use the saved key after restart."
              : store?.saved
                ? "A session key temporarily overrides the saved key."
                : "By default, keys stay in memory until restart.")}{" "}
        Selected code goes to {providerNames[provider]}
        {provider === "openrouter" ? " and its model host" : ""} when you
        authorize a run. API charges may apply.
      </small>
      {notice && (
        <small role="status" className="connection-ok">
          {notice}
        </small>
      )}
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
  const health = useProviderModels(c?.provider, recheck);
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
          <ModelFields
            key={c.provider}
            {...c}
            refresh={refresh}
            health={health}
            second
            onChange={(model, effort) => change({ ...c, model, effort })}
          />
        </ConnectionPanel>
      )}
    </div>
  );
}
