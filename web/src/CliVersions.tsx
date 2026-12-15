import { useEffect, useState } from "react";
import { RefreshCw, Terminal } from "lucide-react";
import { api } from "./api";

const names = { codex: "Codex", claude: "Claude Code" };
type Tool = keyof typeof names;
type Choice = { id: string; version: string; path: string; source: string };
type Inventory = Record<
  Tool,
  { choices: Choice[]; selected: Choice | null; pin: string; locked: boolean }
>;

export function CliVersions({ refresh }: { refresh: () => void }) {
  const [info, setInfo] = useState<Inventory>();
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    let ignore = false;
    api<Inventory>("installations")
      .then((v) => {
        if (!ignore) setInfo(v);
      })
      .catch((e) => {
        if (!ignore) setError(e.message);
      })
      .finally(() => {
        if (!ignore) setBusy(false);
      });
    return () => {
      ignore = true;
    };
  }, []);
  async function update(tool?: Tool, pin = "") {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const reply = await api<Inventory>(
        tool ? "installations" : "installations?refresh=true",
        tool ? { tool, pin } : undefined,
      );
      setInfo(reply);
      setNotice(
        tool
          ? names[tool] + (pin ? " version saved." : " set to automatic.")
          : "Installations refreshed.",
      );
      refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="card pad stack cli-versions">
      <div className="row wrap">
        <div>
          <h3>CLI versions</h3>
          <small>
            Automatic uses the newest detected version. Changes save immediately
            for both reviewers.
          </small>
        </div>
        <button disabled={busy} onClick={() => update()}>
          <RefreshCw /> {busy ? "Scanning…" : "Rescan"}
        </button>
      </div>
      <div className="cli-grid">
        {info &&
          (Object.keys(names) as Tool[]).map((tool) => {
            const { choices, selected, pin, locked } = info[tool];
            const name = names[tool];
            const variable = "CYBERSHELL_" + tool.toUpperCase() + "_CLI";
            return (
              <div key={tool} className="cli-item">
                <div className="row wrap">
                  <strong className="inline">
                    <Terminal />
                    {name}
                  </strong>
                  <span className={"tag" + (selected ? " connection-ok" : "")}>
                    {selected
                      ? "v" + selected.version
                      : pin || locked
                        ? "Unavailable"
                        : "Not detected"}
                  </span>
                </div>
                <select
                  aria-label={name + " version"}
                  disabled={busy || locked || (!choices.length && !pin)}
                  value={pin}
                  onChange={(e) => update(tool, e.target.value)}
                >
                  <option value="">
                    {locked
                      ? "Environment override"
                      : "Automatic · Newest installed"}
                  </option>
                  {pin && !selected && (
                    <option value={pin} disabled>
                      Saved version unavailable
                    </option>
                  )}
                  {choices.map((c) => (
                    <option key={c.id} value={c.id} title={c.path}>
                      v{c.version} · {c.source}
                      {choices.filter(
                        (other) =>
                          other.version === c.version &&
                          other.source === c.source,
                      ).length > 1
                        ? " · " + c.path
                        : ""}
                    </option>
                  ))}
                </select>
                {locked && <small>Controlled by {variable}</small>}
                {selected ? (
                  <details>
                    <summary>
                      {selected.source} · {choices.length}{" "}
                      {choices.length === 1 ? "installation" : "installations"}
                    </summary>
                    {choices.map((c) => (
                      <div key={c.id}>
                        <small>
                          v{c.version}
                          {c.id === selected.id ? " · Active" : ""}
                        </small>
                        <code>{c.path}</code>
                      </div>
                    ))}
                  </details>
                ) : pin || locked ? (
                  <small className="warning">
                    {locked
                      ? "Check the executable path and rescan."
                      : "Choose another version or switch to Automatic."}
                  </small>
                ) : (
                  <small>
                    {tool === "claude"
                      ? "Optional for Claude. The direct API works without it."
                      : "Required for ChatGPT, Ollama and LM Studio."}
                  </small>
                )}
              </div>
            );
          })}
      </div>
      {error && (
        <small role="alert" className="warning">
          {error}
        </small>
      )}
      {notice && (
        <small role="status" className="connection-ok">
          {notice}
        </small>
      )}
    </section>
  );
}
