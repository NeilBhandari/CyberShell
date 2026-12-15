import { useState, useEffect } from "react";
import { ArrowRight, RefreshCw } from "lucide-react";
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
    !health?.reachable ||
    health.provider !== c.provider ||
    !Object.hasOwn(health.models, c.model)
  )
    return false;
  const values = levels(health, c.model);
  return (
    (!values.length &&
      (c.effort === "default" ||
        (c.provider !== "chatgpt" && c.effort === "low"))) ||
    values.includes(c.effort) ||
    (c.provider !== "chatgpt" && c.effort === "default")
  );
}
function display(health: Health | undefined, id: string) {
  const name = health?.names?.[id];
  return name ? name.replace(/^(GPT-[\d.]+)-/, "$1 ") : pretty(id);
}

type Props = {
  provider: Provider;
  model: string;
  effort: string;
  health?: Health;
  inherited?: Connection;
  second?: boolean;
  onChange: (model: string, effort: string) => void;
};
export function ModelFields({
  provider,
  model,
  effort,
  health,
  inherited,
  second,
  onChange,
}: Props) {
  const h = health?.provider === provider ? health : undefined;
  const all = Object.keys(h?.models || {});
  const chosen = model || inherited?.model || "";
  const missing = h?.reachable && model && !all.includes(model);
  const choices = levels(h, chosen);
  const configurable = provider === "chatgpt";
  const label = second
    ? "Reviewer model"
    : configurable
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
    const next = !supported.length
      ? "default"
      : inherited &&
          (supported.includes(inherited.effort) ||
            (!configurable && inherited.effort === "default"))
        ? ""
        : configurable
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
                    {level}
                  </option>
                ))}
              </>
            )}
          </select>
        </label>
      </div>
      {chosen && (
        <small className="model-id">
          {chosen}{" "}
          {choices.length > 0
            ? " · " + choices.length + " effort levels"
            : h?.reachable && !missing
              ? " · No adjustable effort reported"
              : ""}
        </small>
      )}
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
            ? "The saved model is no longer listed. Choose another model."
            : "Select an effort supported by this model."}{" "}
          CyberShell won’t switch automatically.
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
    <section className="card pad stack">
      <div className="row wrap">
        <div>
          <h3>Available models</h3>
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
          <button onClick={settings}>
            Model settings <ArrowRight />
          </button>
        </div>
      </div>
      {!!ids.length && (
        <details>
          <summary>Browse models and reasoning effort</summary>
          <div className="model-list">
            {ids.map((id) => (
              <div key={id} className="row wrap">
                <div>
                  {display(h, id)}{" "}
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
