import { useState, type ReactNode } from "react";
import { Cloud, Cpu, Monitor, RefreshCw, Plug, Check } from "lucide-react";
import {
  api,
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
] as const;

type Props = {
  saved: Settings;
  draft: Settings;
  health?: Health;
  edit: (settings: Settings) => void;
  refresh: () => void;
  children: ReactNode;
};

export function ConnectionPanel({
  saved,
  draft,
  health,
  edit,
  refresh,
  children,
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
          <h3>Model connection</h3>
          <small>
            Choose a provider for all seven roles. You can assign individual
            models in Agents.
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
      <div className="connection-summary">
        <Badge>
          {!known ? "Checking" : known.reachable ? "Connected" : "Offline"}
        </Badge>
        <span>
          {!known
            ? "Looking for models…"
            : !known.installed
              ? "Codex CLI is required for all connections."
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
          {provider !== "chatgpt"
            ? "Choose a local model that supports structured output through the Responses API."
            : ""}
        </small>
      )}
      {children}
      {provider !== saved.provider && (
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
