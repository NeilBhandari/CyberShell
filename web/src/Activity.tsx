import { useEffect, useState } from "react";
import { FileDown, RefreshCw, ShieldCheck } from "lucide-react";
import { api, download, providerNames, type Provider } from "./api";
import "./activity.css";

type Entry = {
  seq: number;
  at: number;
  outcome: string;
  action: string;
  role: string;
  run: string;
  provider: Provider | "";
};
type Log = {
  entries: Entry[];
  more: boolean;
  capacity: number;
  roles: { role: string; enabled: boolean; reads: string; output: string }[];
};

export function Activity({ version }: { version: string }) {
  const [view, setView] = useState<"" | "log" | "roles">("");
  const [data, setData] = useState<Log>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [refresh, reload] = useState(0);

  useEffect(() => {
    if (!view) return;
    let live = true;
    setBusy(true);
    setError("");
    setData(undefined);
    api<Log>("activity")
      .then((result) => {
        if (live) setData(result);
      })
      .catch((e) => {
        if (live) setError(e.message);
      })
      .finally(() => {
        if (live) setBusy(false);
      });
    return () => {
      live = false;
    };
  }, [view, refresh, version]);

  async function more(save: boolean) {
    if (!data || busy) return;
    setBusy(true);
    setError("");
    try {
      if (save) {
        const result = await api<Log>("activity?limit=" + data.capacity);
        download(
          JSON.stringify(result.entries, null, 2),
          "cybershell-activity.json",
        );
      } else {
        const result = await api<Log>(
          "activity?before=" + data.entries.at(-1)?.seq,
        );
        setData({ ...result, entries: [...data.entries, ...result.entries] });
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section
      className="card pad stack activity"
      aria-label="Security and activity"
    >
      <div className="row wrap">
        <h3>
          <ShieldCheck />
          Security and activity
        </h3>
        <div className="row wrap">
          <button
            aria-expanded={view === "roles"}
            disabled={busy}
            onClick={() => setView(view === "roles" ? "" : "roles")}
          >
            Agent permissions
          </button>
          <button
            aria-expanded={view === "log"}
            disabled={busy}
            onClick={() => setView(view === "log" ? "" : "log")}
          >
            Activity log
          </button>
        </div>
      </div>
      <small>
        Agents can propose changes. You decide what runs in Docker, what gets
        applied and what goes to GitHub.
      </small>
      {error && (
        <p className="warning" role="alert">
          {error}
        </p>
      )}
      {busy && !data && <small role="status">Loading…</small>}
      {data && view === "roles" && (
        <>
          <small>
            Saved settings · Change roles in Agents. No role has direct access
            to the shell, filesystem or network.
          </small>
          <div className="activity-list">
            {data.roles.map((r) => (
              <div key={r.role} className="permission-line">
                <strong>
                  {r.role}
                  {!r.enabled && <span className="tag">Off</span>}
                </strong>
                <small>{r.reads}</small>
                <span>{r.output}</span>
              </div>
            ))}
          </div>
        </>
      )}
      {view === "log" && (
        <div className="row wrap">
          <small>
            Last {data?.capacity.toLocaleString() ?? "5,000"} local events · No
            code, paths or keys
          </small>
          <div className="row wrap">
            <button disabled={busy} onClick={() => reload((n) => n + 1)}>
              <RefreshCw />
              Refresh log
            </button>
            <button
              disabled={busy || !data?.entries.length}
              onClick={() => more(true)}
            >
              <FileDown />
              Export JSON
            </button>
          </div>
        </div>
      )}
      {view === "log" && data && (
        <>
          {!data.entries.length && <small>No recorded activity yet.</small>}
          <div className="activity-list" aria-live="polite">
            {data.entries.map((e) => (
              <div key={e.seq} className="activity-line">
                <div>
                  <strong>{e.action}</strong>
                  <small>
                    {[
                      e.role,
                      e.provider && providerNames[e.provider],
                      e.run && "Run " + e.run,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </small>
                </div>
                <time dateTime={new Date(e.at * 1000).toISOString()}>
                  {new Date(e.at * 1000).toLocaleString()}
                </time>
                <span className={"badge " + e.outcome}>{e.outcome}</span>
              </div>
            ))}
          </div>
          {data.more && (
            <button disabled={busy} onClick={() => more(false)}>
              Load older events
            </button>
          )}
        </>
      )}
    </section>
  );
}
