import { useContext, useState } from "react";
import { History, UserRound } from "lucide-react";
import { api, alive, date, type Finding, type Run, type Triage } from "./api";
import { Workspace, useDialog } from "./Actions";
import { Modal, Badge } from "./components";

type RecordEntry = {
  at: number;
  action: string;
  reason: string;
  assignee: string;
  expires?: number;
  audit: string;
  finding: string;
  via?: string;
};
type RecordSet = Triage & { history: RecordEntry[] };
export function Decisions({ run, f }: { run: Run; f: Finding }) {
  const { data, refresh } = useContext(Workspace);
  const dialog = useDialog();
  const [doc, setDoc] = useState<RecordSet>(),
    [action, choose] = useState("Acknowledge"),
    [reason, write] = useState(""),
    [owner, assign] = useState(""),
    [days, keep] = useState(30);
  const t = f.triage;
  if (!f.issueKey || !t || run.benchmark || run.fix) return null;
  const base = "audits/" + run.id + "/findings/" + f.id + "/";
  const last = data.runs.find(
    (r) =>
      r.project === run.project &&
      !r.fix &&
      !r.benchmark &&
      ["Completed", "Partial", "Inconclusive"].includes(r.state),
  );
  const allowed =
    last?.id === run.id &&
    !["Rejected", "Fixed"].includes(f.status) &&
    !data.runs.some(alive);
  const expiring = action === "Dismiss" || action === "Accept risk";
  const muted = ["Dismissed", "Risk accepted"].includes(t.state);
  function open() {
    setDoc(undefined);
    write("");
    choose(muted ? "Reopen" : "Acknowledge");
    assign(t!.assignee);
    keep(30);
    dialog.show(true);
    dialog.act(async () => {
      const next = await api<RecordSet>(base + "history");
      setDoc(next);
      assign(next.assignee);
    });
  }
  function save() {
    dialog.act(async () => {
      await api(base + "decision", {
        action,
        version: doc?.version,
        reason: reason.trim(),
        assignee: action === "Assign" ? owner.trim() : "",
        days: expiring ? days : null,
      });
      await refresh();
      dialog.show(false);
    });
  }
  return (
    <div className="triage">
      <div className="row wrap">
        <div className="inline wrap">
          <Badge>{t.state}</Badge>
          <code title={f.issueKey}>#{f.issueKey.slice(0, 10)}</code>
          {t.assignee && (
            <span className="inline">
              <UserRound size={14} />
              {t.assignee}
            </span>
          )}
        </div>
        <button onClick={open}>
          <History />
          {allowed ? "Review finding" : "Decision history"}
          {t.version > 0 ? " (" + t.version + ")" : ""}
        </button>
      </div>
      {!!t.reason && (
        <small>
          {t.reason}
          {t.expires &&
            " · " +
              (t.expired ? "Expired " : "Expires ") +
              new Date(t.expires * 1000).toLocaleString()}
        </small>
      )}
      {dialog.open && (
        <Modal
          title={allowed ? "Review finding" : "Decision history"}
          close={dialog.close}
        >
          <div>
            <h3>{f.title}</h3>
            <small>
              {f.path} · #{f.issueKey}
            </small>
          </div>
          {doc && allowed && (
            <>
              <label>
                Decision
                <select value={action} onChange={(e) => choose(e.target.value)}>
                  {[
                    "Acknowledge",
                    "Assign",
                    "Dismiss",
                    "Accept risk",
                    "Reopen",
                  ].map((a) => (
                    <option key={a}>{a}</option>
                  ))}
                </select>
              </label>
              {action === "Assign" && (
                <label>
                  Assignee
                  <input
                    value={owner}
                    placeholder="Name or team"
                    maxLength={80}
                    onChange={(e) => assign(e.target.value)}
                  />
                  <small>Local label only. Leave blank to unassign.</small>
                </label>
              )}
              <label>
                {action === "Assign" ? "Note · Optional" : "Reason"}
                <textarea
                  placeholder="Record the reasoning for future reviews"
                  rows={3}
                  maxLength={600}
                  value={reason}
                  onChange={(e) => write(e.target.value)}
                />
              </label>
              {expiring && (
                <>
                  <label>
                    Reopen after
                    <select
                      value={days}
                      onChange={(e) => keep(Number(e.target.value))}
                    >
                      {[1, 7, 14, 30, 60, 90, 180, 365].map((n) => (
                        <option value={n} key={n}>
                          {n} {n === 1 ? "day" : "days"}
                        </option>
                      ))}
                    </select>
                  </label>
                  <small>
                    Hidden from open counts until expiry. You can reopen this
                    finding earlier from the Findings page.
                  </small>
                </>
              )}
              <button
                className="primary"
                disabled={
                  dialog.busy || (action !== "Assign" && !reason.trim())
                }
                onClick={save}
              >
                Save decision
              </button>
            </>
          )}
          {!allowed && (
            <small>
              Only open findings on the most recent finished audit can be edited
              while idle.
            </small>
          )}
          {dialog.error && (
            <p role="alert" className="warning">
              {dialog.error}
            </p>
          )}
          {doc && (
            <section className="decision-history">
              <strong>Decision history</strong>
              {!doc.history.length && <small>No decisions yet.</small>}
              {[...doc.history].reverse().map((h, i) => (
                <div key={i}>
                  <div className="row wrap">
                    <strong>
                      {h.action}
                      {h.action === "Assign" &&
                        " · " + (h.assignee || "Unassigned")}
                    </strong>
                    <small>{date(h.at)}</small>
                  </div>
                  <small>
                    {h.reason} {h.expires && " · Expires " + date(h.expires)} ·
                    audit {h.audit}
                  </small>
                </div>
              ))}
            </section>
          )}
        </Modal>
      )}
    </div>
  );
}
