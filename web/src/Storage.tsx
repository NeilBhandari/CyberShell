import { useContext, useState, useEffect } from "react";
import { Database, Trash2 } from "lucide-react";
import { api, alive } from "./api";
import { Workspace, useDialog } from "./Actions";
import { Modal } from "./components";
import "./workflow.css";
type Inventory = {
  totals: { kind: string; count: number; bytes: number }[];
  bytes: number;
  reusable: number;
};
type Plan = {
  counts: Record<string, number>;
  kept: number;
  loseChanges: boolean;
  label: string;
  previewId: string;
  bytes: number;
};
const kinds: Record<string, string> = {
  run: "Audits",
  copy: "Working copies",
  archive: "GitHub snapshots",
  cache: "Analysis cache",
  local_backup: "Rollback backups",
  issue: "Decision records",
  suites: "Saved regression tests",
  project: "Repositories",
  config: "Settings",
  manual_models: "Tested models",
  manual_scope: "Model connections",
};
function size(n: number) {
  return n >= 1048576
    ? (n / 1048576).toFixed(1) + " MB"
    : n >= 1024
      ? (n / 1024).toFixed(1) + " KB"
      : n + " B";
}
export function Storage() {
  const { data, refresh } = useContext(Workspace);
  const [inventory, update] = useState<Inventory>(),
    [action, select] = useState("prune"),
    [project, choose] = useState(data.projects[0]?.id || ""),
    [days, setDays] = useState(90),
    [preview, review] = useState<Plan>(),
    [text, type] = useState(""),
    [agree, accept] = useState(false),
    [message, tell] = useState("");
  const { open, show, close, error, act, busy } = useDialog();
  const current =
    data.projects.find((p) => p.id === project) ?? data.projects[0];
  const options = {
    action,
    project: action === "cache" ? "" : current?.id,
    days,
  };
  const titles: Record<string, string> = {
    prune: "Prune audit history",
    cache: "Clear analysis cache",
    forget: "Remove repository",
  };
  function load() {
    return api<Inventory>("storage").then(update);
  }
  useEffect(() => {
    load().catch((e) => tell(e.message));
  }, []);
  function reset() {
    review(undefined);
    type("");
    accept(false);
  }
  function inspect() {
    reset();
    act(async () => review(await api<Plan>("storage/preview", options)));
  }
  function apply() {
    if (!preview) return;
    act(async () => {
      await api("storage/clear", {
        ...options,
        previewId: preview.previewId,
        confirm: text,
        loseChanges: agree,
      });
      reset();
      show(false);
      tell(
        "Removed " +
          size(preview.bytes) +
          " of local records. SQLite can reuse freed space.",
      );
      await load();
      await refresh();
    });
  }
  return (
    <section className="card pad stack storage">
      <div className="row wrap">
        <div className="inline">
          <Database />
          <h3>Local storage</h3>
        </div>
        <button
          onClick={() => {
            reset();
            select("prune");
            show(true);
            act(load);
          }}
        >
          Manage storage
        </button>
      </div>
      {inventory && (
        <>
          <div>
            <strong>{size(inventory.bytes)} database</strong>
            <small> · {size(inventory.reusable)} reusable</small>
          </div>
          <div className="storage-items">
            {inventory.totals
              .filter((t) => kinds[t.kind] && t.kind !== "config")
              .map((t) => (
                <div key={t.kind}>
                  <small>
                    {kinds[t.kind]} · {t.count}
                  </small>
                  <strong>{size(t.bytes)}</strong>
                </div>
              ))}
          </div>
        </>
      )}
      <small>
        Record sizes exclude database overhead. Cleanup runs only when you
        confirm it. Your source files, remote repositories and API keys stay
        untouched.
      </small>
      {message && <p role="status">{message}</p>}
      {open && (
        <Modal title="Manage storage" close={close}>
          <label>
            Cleanup action
            <select
              value={action}
              disabled={busy}
              onChange={(e) => {
                select(e.target.value);
                reset();
              }}
            >
              {Object.entries(titles).map(([v, title]) => (
                <option key={v} value={v}>
                  {title}
                </option>
              ))}
            </select>
          </label>
          {action !== "cache" && (
            <label>
              Repository
              <select
                value={current?.id}
                disabled={busy}
                onChange={(e) => {
                  choose(e.target.value);
                  reset();
                }}
              >
                {data.projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
              <small>{current?.path}</small>
            </label>
          )}
          {action === "prune" && (
            <>
              <label>
                Keep at least
                <select
                  value={days}
                  disabled={busy}
                  onChange={(e) => {
                    setDays(Number(e.target.value));
                    reset();
                  }}
                >
                  {[7, 30, 60, 90, 180, 365].map((n) => (
                    <option key={n} value={n}>
                      {n} days
                    </option>
                  ))}
                </select>
              </label>
              <small>
                Retains the latest audit, decisions, unfinished reviews, active
                copies, backups and the audits they depend on.
              </small>
            </>
          )}
          {action === "cache" && (
            <small>
              Removes cached analysis across all projects. Local checks will run
              again as needed.
            </small>
          )}
          {action === "forget" && (
            <p className="warning">
              {current?.sample
                ? "The built-in sample can only be pruned."
                : "Deletes this project's local audit history, decisions, copies, backups and snapshots. Also clears the shared analysis cache. Original files and GitHub stay untouched."}
            </p>
          )}
          {data.runs.some(alive) && (
            <small>Wait for the current audit to finish before cleanup.</small>
          )}
          <button
            disabled={
              busy ||
              data.runs.some(alive) ||
              (action === "forget" && current?.sample)
            }
            onClick={inspect}
          >
            Preview cleanup
          </button>
          {error && (
            <p role="alert" className="warning">
              {error}
            </p>
          )}
          {preview && (
            <div className="scope-panel stack">
              <strong>
                {preview.bytes
                  ? "Selected for deletion · " + size(preview.bytes)
                  : "No matching records"}
              </strong>
              {Object.entries(preview.counts).map(([k, v]) => (
                <div key={k} className="row">
                  <span>{kinds[k] || k}</span>
                  <strong>{v}</strong>
                </div>
              ))}
              {action === "prune" && (
                <small>{preview.kept} audits protected</small>
              )}
              {preview.loseChanges && (
                <label className="check warning">
                  <input
                    type="checkbox"
                    checked={agree}
                    onChange={(e) => accept(e.target.checked)}
                  />
                  I understand that pending changes and backups will be lost.
                  Local rollback will no longer be available.
                </label>
              )}
              {!!preview.bytes && (
                <>
                  <label>
                    Type {preview.label} to confirm
                    <input
                      value={text}
                      onChange={(e) => type(e.target.value)}
                      autoComplete="off"
                    />
                  </label>
                  <button
                    className="erase"
                    disabled={
                      busy ||
                      text !== preview.label ||
                      (preview.loseChanges && !agree)
                    }
                    onClick={apply}
                  >
                    <Trash2 />
                    Delete selected records
                  </button>
                </>
              )}
            </div>
          )}
        </Modal>
      )}
    </section>
  );
}
