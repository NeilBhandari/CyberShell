import { useState, useEffect, useRef } from "react";
import { ArrowRight, RefreshCw, Plus, Plug, ChevronRight } from "lucide-react";
import {
  api,
  paid,
  pretty,
  providerNames,
  type Connection,
  type Health,
  type Provider,
} from "./api";

function levels(health: Health | undefined, model: string) {
  if (!health || !Object.hasOwn(health.models, model)) return [];
  return health.models[model];
}
export function listed(health: Health | undefined, c: Connection) {
  if (
    !health ||
    (!health.reachable &&
      !(health.authenticated && health.manual?.includes(c.model))) ||
    health.provider !== c.provider ||
    !Object.hasOwn(health.models, c.model)
  )
    return false;
  const values = levels(health, c.model);
  if (health.manual?.includes(c.model)) return values.includes(c.effort);
  return (
    (!values.length &&
      (c.effort === "default" ||
        (c.provider !== "chatgpt" && c.effort === "low"))) ||
    values.includes(c.effort) ||
    (c.provider !== "chatgpt" && c.effort === "default")
  );
}
function display(health: Health | undefined, id: string) {
  const name =
    health?.names && Object.hasOwn(health.names, id)
      ? health.names[id]
      : undefined;
  return name ? name.replace(/^(GPT-[\d.]+)-/, "$1 ") : pretty(id);
}

type Props = {
  provider: Provider;
  model: string;
  effort: string;
  health?: Health;
  inherited?: Connection;
  second?: boolean;
  refresh: () => void;
  onChange: (model: string, effort: string) => void;
};
export function ModelFields({
  provider,
  model,
  effort,
  health,
  inherited,
  second,
  refresh,
  onChange,
}: Props) {
  const h = health?.provider === provider ? health : undefined;
  const all = Object.keys(h?.models || {});
  const chosen = model || inherited?.model || "";
  const missing = h?.reachable && model && !all.includes(model);
  const choices = levels(h, chosen);
  const configurable = provider === "chatgpt" || !!h?.manual?.includes(chosen);
  const label = second
    ? "Reviewer model"
    : provider === "chatgpt"
      ? "Codex model"
      : paid(provider)
        ? "API model"
        : "Local model";
  const compatible = (v: string) =>
    choices.includes(v) || (!configurable && v === "default");
  const current = effort || inherited?.effort || "default";
  const needsDefault =
    !!chosen &&
    h?.reachable &&
    !missing &&
    !choices.length &&
    current !== "default" &&
    (configurable || current !== "low");
  const invalid = h?.reachable && choices.length > 0 && !compatible(current);
  const [filter, search] = useState("");
  const matches = all.filter((id) =>
    [id, display(h, id)].join(" ").toLowerCase().includes(filter.toLowerCase()),
  );
  function choose(id: string) {
    if (!id && inherited) {
      onChange("", "");
      return;
    }
    const supported = levels(h, id);
    const fallback = h?.defaults?.[id] || supported[0] || "default";
    const exact = provider === "chatgpt" || h?.manual?.includes(id);
    const next = !supported.length
      ? "default"
      : inherited &&
          (supported.includes(inherited.effort) ||
            (!exact && inherited.effort === "default"))
        ? ""
        : exact
          ? supported.includes(current)
            ? current
            : fallback
          : "default";
    onChange(id, next);
  }
  return (
    <div className="model-fields">
      {all.length > 20 && (
        <input
          type="search"
          aria-label={"Search " + label.toLowerCase() + "s"}
          placeholder={"Filter " + all.length + " models by name or ID"}
          value={filter}
          onChange={(e) => search(e.target.value)}
        />
      )}
      <div className="pair">
        <label>
          {label}
          <select value={model} onChange={(e) => choose(e.target.value)}>
            {inherited ? (
              <option value="">Default · {display(h, inherited.model)}</option>
            ) : (
              !model && <option value="">Choose a model</option>
            )}
            {model && !matches.includes(model) && (
              <option value={model} disabled={!!missing}>
                {display(h, model)}
                {missing ? " · Unavailable" : ""}
              </option>
            )}
            {matches.map((id) => (
              <option key={id} value={id}>
                {display(h, id)}
                {h?.manual?.includes(id) ? " · Tested ID" : ""}
              </option>
            ))}
          </select>
        </label>
        <label>
          {second ? "Reviewer effort" : "Reasoning effort"}
          <select
            value={choices.length ? effort : "default"}
            disabled={!choices.length}
            onChange={(e) => onChange(model, e.target.value)}
          >
            {!choices.length ? (
              <option value="default">
                {!h
                  ? "Checking…"
                  : !chosen
                    ? "Choose a model"
                    : "Provider default"}
              </option>
            ) : (
              <>
                {inherited && (
                  <option value="" disabled={!compatible(inherited.effort)}>
                    Inherit · {inherited.effort}
                  </option>
                )}
                {!configurable && (
                  <option value="default">Provider default</option>
                )}
                {invalid && effort && (
                  <option disabled value={effort}>
                    {effort} · Unavailable
                  </option>
                )}
                {choices.map((level) => (
                  <option key={level} value={level}>
                    {level === "default" ? "Provider default" : level}
                  </option>
                ))}
              </>
            )}
          </select>
        </label>
      </div>
      <div className="row wrap model-meta">
        {chosen ? (
          <small className="model-id">
            {chosen}{" "}
            {h?.manual?.includes(chosen)
              ? " · Manually tested"
              : choices.length > 0
                ? " · " + choices.length + " effort levels"
                : h?.reachable && !missing
                  ? " · No adjustable effort reported"
                  : ""}
          </small>
        ) : (
          <span />
        )}
      </div>
      {needsDefault && (
        <button type="button" onClick={() => onChange(model, "default")}>
          Use provider default for this model
        </button>
      )}
      {provider === "openrouter" && choices.length > 0 && (
        <small>
          OpenRouter maps these effort levels to the underlying model. Use Test
          model to check compatibility.
        </small>
      )}
      {(missing || invalid) && (
        <small className="warning">
          {missing
            ? "The saved model is no longer listed. Test its ID or choose another model."
            : "Select an effort supported by this model."}{" "}
          CyberShell won’t switch automatically.
        </small>
      )}
      <ManualModel
        key={provider}
        provider={provider}
        health={h}
        seed={missing ? model : ""}
        choose={onChange}
        refresh={refresh}
      />
    </div>
  );
}

function ManualModel({
  provider,
  health,
  seed,
  choose,
  refresh,
}: {
  provider: Provider;
  health?: Health;
  seed: string;
  choose: Props["onChange"];
  refresh: () => void;
}) {
  const [open, setOpen] = useState(false),
    [raw, setRaw] = useState(""),
    [strength, select] = useState(provider === "chatgpt" ? "low" : "default"),
    [busy, wait] = useState(false),
    [error, fail] = useState(""),
    [success, report] = useState("");
  const id = raw.trim(),
    local = provider === "ollama" || provider === "lmstudio";
  const detected =
    !!health &&
    Object.hasOwn(health.models, id) &&
    !health.manual?.includes(id);
  const supported = detected ? levels(health, id) : [];
  const available =
    provider === "chatgpt"
      ? [
          ...new Set([
            "default",
            "low",
            ...Object.values(health?.models || {}).flat(),
          ]),
        ]
      : ["default"];
  const options = detected
    ? provider === "chatgpt" && supported.length
      ? supported
      : ["default", ...supported]
    : available;
  const effort = options.includes(strength) ? strength : options[0];
  const valid = /^[a-zA-Z0-9][a-zA-Z0-9._:/@+-]{0,159}$/.test(id);
  const current = useRef(choose);
  current.current = choose;
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  async function test() {
    if (!valid || busy) return;
    wait(true);
    fail("");
    report("");
    try {
      const reply = await api<{
        seconds: number;
        usage?: { reportedModel?: string };
        model: string;
        effort: string;
      }>("runtime/test", { provider, model: id, effort, manual: true });
      if (!mounted.current) return;
      current.current(id, effort);
      refresh();
      report(
        id +
          " · " +
          effort +
          " passed in " +
          reply.seconds +
          "s. Save to apply this selection. " +
          (reply.usage?.reportedModel
            ? reply.usage.reportedModel === reply.model
              ? "Reported model matched."
              : "Catalog alias · " + reply.usage.reportedModel
            : "Model identity unverified."),
      );
      setOpen(false);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  return (
    <div className={"manual-model" + (open ? " expanded" : "")}>
      <button
        type="button"
        className="bare manual-toggle"
        aria-expanded={open}
        disabled={busy}
        onClick={() => {
          if (!open) {
            setRaw(seed);
            select(provider === "chatgpt" ? "low" : "default");
            fail("");
            report("");
          }
          setOpen(!open);
        }}
      >
        {open ? (
          "Cancel"
        ) : (
          <>
            <Plus />
            Enter model ID
          </>
        )}
      </button>
      {open && (
        <>
          <div className="pair">
            <label>
              Model ID
              <input
                type="text"
                value={raw}
                maxLength={160}
                spellCheck={false}
                autoComplete="off"
                disabled={busy}
                placeholder={
                  provider === "chatgpt"
                    ? "e.g. gpt-6.3-astra"
                    : "Exact model ID"
                }
                onChange={(e) => {
                  setRaw(e.target.value);
                  fail("");
                }}
              />
            </label>
            <label>
              Test effort
              <select
                disabled={busy || options.length === 1}
                value={effort}
                onChange={(e) => {
                  select(e.target.value);
                  fail("");
                }}
              >
                {options.map((v) => (
                  <option key={v} value={v}>
                    {v === "default" ? "Provider default" : v}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <small>
            {local
              ? "Load the model on the local server first. Only locally listed models can run."
              : provider === "chatgpt"
                ? "Uses one ChatGPT request. An unlisted ID may be rejected."
                : providerNames[provider] + " API charges may apply."}{" "}
            No repository code is sent. A successful test adds the ID to the
            picker.
          </small>
          <div className="row wrap">
            <button
              type="button"
              disabled={
                busy ||
                !valid ||
                !health ||
                (local ? !detected : !health.authenticated)
              }
              onClick={test}
            >
              <Plug />
              {busy ? "Testing…" : "Test & select"}
            </button>
            {id && !valid ? (
              <small>Use the exact ID without spaces.</small>
            ) : health && !local && !health.authenticated ? (
              <small>Connect {providerNames[provider]} first.</small>
            ) : null}
          </div>
          {error && (
            <small className="warning" role="alert">
              {error}
            </small>
          )}
        </>
      )}
      {success && (
        <small role="status" className="connection-ok">
          {success}
        </small>
      )}
    </div>
  );
}

export function useProviderModels(
  provider: Provider | undefined,
  recheck: number,
) {
  const [health, setHealth] = useState<Health>();
  useEffect(() => {
    let live = true;
    setHealth(undefined);
    if (provider)
      api<Health>("runtime?provider=" + provider)
        .then((h) => {
          if (live) setHealth(h);
        })
        .catch(() => {
          if (live)
            setHealth({
              provider,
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
  }, [provider, recheck]);
  return health?.provider === provider ? health : undefined;
}

export function UsageModels({
  health,
  connection,
  secondary,
  recheck,
  refresh,
  settings,
}: {
  health?: Health;
  connection: Connection;
  secondary?: Connection | null;
  recheck: number;
  refresh: () => void;
  settings: () => void;
}) {
  const [reviewer, showReviewer] = useState(false);
  const alternate = useProviderModels(
    secondary?.provider !== connection.provider
      ? secondary?.provider
      : undefined,
    recheck,
  );
  const target = reviewer && secondary ? secondary : connection;
  const h =
    target.provider === health?.provider
      ? health
      : alternate?.provider === target.provider
        ? alternate
        : undefined;
  const ids = Object.keys(h?.models || {});
  return (
    <section className="card pad stack model-browser">
      <div className="row wrap">
        <div>
          <h2 className="section-title">Available models</h2>
          <small>
            {providerNames[target.provider]} ·{" "}
            {!h
              ? "Refreshing…"
              : !h.reachable
                ? "Connection unavailable"
                : ids.length + " models listed"}
          </small>
        </div>
        <div className="inline wrap">
          {secondary && (
            <select
              aria-label="Browse connection"
              value={reviewer ? "review" : "main"}
              onChange={(e) => showReviewer(e.target.value === "review")}
            >
              <option value="main">Primary</option>
              <option value="review">Secondary reviewer</option>
            </select>
          )}
          <button onClick={refresh}>
            <RefreshCw />
            Refresh models
          </button>
          <button className="auxiliary" onClick={settings}>
            Model settings <ArrowRight />
          </button>
        </div>
      </div>
      {!!ids.length && (
        <details>
          <summary>
            <ChevronRight aria-hidden="true" />
            Browse models and reasoning effort
          </summary>
          <div className="model-list">
            {ids.map((id) => (
              <div key={id} className="row wrap">
                <div>
                  {display(h, id)}{" "}
                  {h?.manual?.includes(id) && (
                    <span className="tag">Tested ID</span>
                  )}
                  {id === target.model && (
                    <span className="tag">
                      Selected
                      {levels(h, id).length ? " · " + target.effort : ""}
                    </span>
                  )}
                  <small>{id}</small>
                </div>
                <small>{levels(h, id).join(" · ") || "Provider default"}</small>
              </div>
            ))}
          </div>
        </details>
      )}
    </section>
  );
}
