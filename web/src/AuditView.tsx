import { Evidence, KeepTest } from "./ReviewTools";
import { Decisions } from "./Decisions";
import { FixAction, ExportButton, Workspace } from "./Actions";
import { useState, useContext } from "react";
import {
  ChevronDown,
  Code2,
  FileDown,
  Play,
  Search,
  Workflow,
} from "lucide-react";
import {
  active,
  alive,
  date,
  download,
  duration,
  pretty,
  type Run,
  providerNames,
} from "./api";

import { roles, Badge, Icon, levels } from "./components";
export function Findings({ runs, focus }: { runs: Run[]; focus?: string }) {
  const [q, setQ] = useState(focus || ""),
    [level, setLevel] = useState(""),
    [disposition, filter] = useState("");
  const rows = runs
    .flatMap((r) => r.findings.map((f) => ({ r, f })))
    .filter(
      ({ r, f }) =>
        (!level || f.severity === level) &&
        (!disposition || f.triage?.state === disposition) &&
        [
          f.title,
          f.path,
          f.role,
          f.status,
          r.name,
          f.afterFix?.title,
          f.afterFix?.issue,
          f.afterFix ? "Fix it now" : "",
          f.id,
          f.issueKey,
          f.triage?.assignee,
          f.triage?.reason,
          f.triage?.state,
        ]
          .join(" ")
          .toLowerCase()
          .includes(q.toLowerCase()),
    );
  return (
    <div className="stack">
      <div className="row filters">
        <label className="input">
          <Search />
          <input
            value={q}
            placeholder="Filter by title, file, agent, or status"
            onChange={(e) => setQ(e.target.value)}
          />
        </label>
        <select
          aria-label="Severity"
          value={level}
          onChange={(e) => setLevel(e.target.value)}
        >
          <option value="">All severities</option>
          {levels.map((l) => (
            <option key={l}>{l}</option>
          ))}
        </select>
        <select
          aria-label="Review status"
          value={disposition}
          onChange={(e) => filter(e.target.value)}
        >
          <option value="">All decisions</option>
          {[
            "Open",
            "Acknowledged",
            "Dismissed",
            "Risk accepted",
            "Fixed",
            "Rejected",
          ].map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
      </div>
      {!rows.length && <p className="empty">No matching findings.</p>}
      {rows.map(({ r, f }) => (
        <details
          className="card issue"
          key={r.id + f.id}
          open={f.id === focus || undefined}
        >
          <summary>
            <Badge>{f.severity}</Badge>
            <span className="grow">
              <strong>{f.title}</strong>
              <small>
                {r.name} / {f.path}
                {!f.unlocated && ":" + f.line} &nbsp;·&nbsp; {f.role}{" "}
                &nbsp;·&nbsp; {f.origin}
                {f.carriedFrom && " · Carried forward"}
                {f.unreviewed && " · Incomplete review"}
                {f.unlocated && " · Line unconfirmed"}
                {f.triage?.assignee && " · " + f.triage.assignee}
                {f.triage &&
                  f.triage.state !== "Open" &&
                  f.triage.state !== f.status &&
                  " · " + f.triage.state}
              </small>
            </span>
            <span className={"size-label " + f.fixSize.toLowerCase()}>
              {f.afterFix
                ? "After fix"
                : f.fixSize === "Manual"
                  ? "Manual"
                  : f.fixSize + " fix"}
            </span>
            <Badge>{f.status}</Badge>
            <ChevronDown />
          </summary>
          <div className="pad">
            <h4>Evidence</h4>
            <p>{f.evidence}</p>
            <h4>Impact</h4>
            <p>{f.impact}</p>
            <h4>Recommendation</h4>
            <p>{f.fix}</p>
            <h4>Explanation</h4>
            <p className="explanation" title={f.explanation}>
              {f.explanation}
            </p>
            <FixAction r={r} f={f} />
            <Decisions f={f} run={r} />
            {f.secondReview && (
              <>
                <h4>Second opinion</h4>
                <p>{f.secondReview}</p>
              </>
            )}
            {f.review && (
              <>
                <h4>Independent review</h4>
                <p>{f.review}</p>
              </>
            )}
            <small>
              {date(r.started)} · {r.id}
            </small>
            <a
              className="link source-back"
              href={
                "#Repositories/" +
                r.project +
                "?" +
                new URLSearchParams({
                  file: f.path,
                  line: String(f.line),
                  audit: r.id,
                })
              }
            >
              <Code2 />
              {f.unlocated ? "View file" : "View code at line " + f.line}
            </a>
          </div>
        </details>
      ))}
      <small>
        Verified means a local rule matched. Supported means an agent agrees
        with the evidence. Neither guarantees production impact.
      </small>
    </div>
  );
}
export function AuditView({
  run: r,
  focus,
  action,
}: {
  run: Run;
  focus?: string;
  action: (path: string, data: unknown) => void;
}) {
  const [tab, setTab] = useState(
    focus
      ? "Findings"
      : r.fix && r.state === "Completed" && r.patches.length
        ? "Patches"
        : "Workflow",
  );
  const { data } = useContext(Workspace);
  const project = data.projects.find((p) => p.id === r.project);
  const base = "audits/" + r.id + "/";
  const a = r.architecture;
  const reviewed = new Set(
    r.tasks
      .filter((t) => t.state === "Completed")
      .flatMap((t) => Object.keys(t.ranges || {})),
  );
  const d = r.delta;
  return (
    <div className="stack">
      <section className="card pad stack">
        <div className="row wrap">
          <div className="inline">
            <Badge>{r.state}</Badge>
            {r.mode}
            {!r.fix && " audit"} · {date(r.started)}
            {r.mode !== "Quick" &&
              " · " + providerNames[r.settings.provider ?? "chatgpt"]}
          </div>
          <div className="inline wrap">
            {r.state === "Paused" && (
              <button
                className="primary"
                onClick={() =>
                  action(base + "resume", {
                    extra:
                      r.calls >= r.settings.calls &&
                      !r.benchmark &&
                      r.settings.calls < 24
                        ? 1
                        : 0,
                  })
                }
              >
                <Play />
                {r.calls >= r.settings.calls &&
                !r.benchmark &&
                r.settings.calls < 24
                  ? "Resume (+1 call)"
                  : "Resume"}
              </button>
            )}
            {(alive(r) || r.state === "Paused") && (
              <button onClick={() => action(base + "cancel", {})}>
                Cancel audit
              </button>
            )}
            <a
              className="btn"
              href={
                "#Repositories/" +
                r.project +
                (r.revision || r.fix ? "?audit=" + r.id : "")
              }
            >
              <Code2 />
              View code
            </a>
            <a className="btn" href={"/api/" + base + "report"} download>
              <FileDown />
              Export report
            </a>
            <Evidence run={r} />
          </div>
        </div>
        {r.fix && (
          <div className="review-summary">
            <div className="row wrap">
              <h3>{r.fix.title}</h3>
              <a
                className="link"
                href={"#" + r.fix.audit + "/finding/" + r.fix.issue}
              >
                Original finding · #{r.fix.issue}
              </a>
            </div>
            <small>
              {r.fix.size} fix {r.fix.notes && " · " + r.fix.notes}
            </small>
            {r.fix.reviews.map((v) => (
              <p key={v.name}>
                <strong>
                  {v.name} · {v.resolved ? "Resolved" : "Needs work"}
                </strong>
                <br />
                {v.summary}
              </p>
            ))}
            <div className="row wrap">
              <strong>{r.fix.outcome}</strong>
              {r.state === "Completed" &&
                r.patches.length > 0 &&
                tab !== "Patches" && (
                  <button onClick={() => setTab("Patches")}>
                    Review changes
                  </button>
                )}
              {r.findings.length > 0 && (
                <button onClick={() => setTab("Findings")}>
                  New findings ({r.findings.length})
                </button>
              )}
              {project &&
                (project.head === r.id ||
                  (!project.head && project.backup === r.id)) && (
                  <ExportButton project={project} />
                )}
            </div>
          </div>
        )}
        {r.error && <p className="warning">{r.error}</p>}
        {!!r.limitations?.length && (
          <div className="warning">
            {r.limitations.map((reason) => (
              <div key={reason}>{reason}</div>
            ))}
          </div>
        )}
        <div className="facts">
          {[
            ["Files in scope", (a.inScope ?? "—") + " / " + (a.files ?? "—")],
            ["Findings", active(r).length],
            [
              "Model calls",
              r.calls + " / " + (r.mode === "Quick" ? 0 : r.settings.calls),
            ],
            ["Elapsed", duration(r)],
          ].map(([k, v]) => (
            <div key={k}>
              <small>{k}</small>
              <h2>{v}</h2>
            </div>
          ))}
        </div>
        {d &&
          (r.incremental ||
            !!d.persistent ||
            !!d.resolved ||
            !!d.outOfScope ||
            !!d.unconfirmed) && (
            <div className="row wrap">
              <strong>
                {d.added} new · {d.persistent} repeated · {d.carried} carried
                forward
              </strong>
              <small>
                {d.resolved} local checks cleared · {d.unconfirmed} unconfirmed
                · {d.outOfScope} out of scope
              </small>
            </div>
          )}
        {r.coverage && (
          <details className="scope-panel">
            <summary>
              File coverage · {Object.keys(r.coverage).length} indexed ·{" "}
              {reviewed.size} with model excerpts
            </summary>
            <p>
              Ranges show the source lines sent in completed model calls. Masked
              text stays hidden. A submitted excerpt does not guarantee every
              line was checked.
            </p>
            <div className="scope-list">
              {Object.entries(r.coverage).map(([path, check]) => (
                <div key={path}>
                  <code>{path}</code>
                  <small>
                    {check}
                    {r.tasks.map((t) => {
                      const span = t.ranges?.[path];
                      return (
                        span && (
                          <span key={t.name}>
                            {" "}
                            · {t.name} {span.firstLine}–{span.lastLine} of{" "}
                            {span.totalLines}
                            {t.state !== "Completed"
                              ? " (" + t.state + ")"
                              : ""}
                          </span>
                        )
                      );
                    })}
                  </small>
                </div>
              ))}
            </div>
          </details>
        )}
        {r.strategy && <p>{r.strategy}</p>}
        <small>
          {Object.entries(a.languages || {})
            .map(([k, v]) => v + " " + k)
            .join(" · ")}{" "}
          {a.skipped ? " · " + a.skipped + " skipped files" : ""}{" "}
          {r.incremental ? " · Incremental scope" : ""}
        </small>
      </section>
      <div className="tabs">
        {["Workflow", "Findings", "Tests", "Patches", "Usage"].map((t) => (
          <button
            key={t}
            className={tab === t ? "selected" : ""}
            onClick={() => setTab(t)}
          >
            {t}
            {t === "Findings"
              ? " (" + r.findings.length + ")"
              : t === "Patches"
                ? " (" + r.patches.length + ")"
                : ""}
          </button>
        ))}
      </div>
      {tab === "Workflow" && (
        <div className="split">
          <section className="card pad">
            <h3>Task dependencies</h3>
            {r.tasks.map((t) => (
              <div key={t.name} className="task">
                <Icon
                  icon={t.role ? roles[t.role][0] : Workflow}
                  color={t.role ? roles[t.role][1] : "blue"}
                />
                <span className="grow">
                  {t.name}
                  <small>
                    {t.parents.length
                      ? "After " + t.parents.join(" + ")
                      : "Root task"}{" "}
                    {t.provider && " · " + providerNames[t.provider]}
                    {t.model && " · " + pretty(t.model)}
                  </small>
                </span>
                <Badge>{t.state}</Badge>
              </div>
            ))}
          </section>
          <section className="card pad">
            <h3>Activity log</h3>
            {r.events
              .slice()
              .reverse()
              .map((e, i) => (
                <div className="event" key={i}>
                  <code>{new Date(e.at * 1000).toLocaleTimeString()}</code>
                  <span>{e.message}</span>
                </div>
              ))}
          </section>
        </div>
      )}
      {tab === "Findings" && <Findings focus={focus} runs={[r]} />}
      {tab === "Tests" && (
        <>
          <section className="card pad">
            <h3>
              {r.javaCheck || (r.webCheck && r.webCheck !== "off")
                ? "Isolated project checks"
                : "Isolated pytest"}
            </h3>
            {r.retained?.map((t) => (
              <p key={t.id}>
                Saved test · {t.input} → {t.expected} · {t.id.slice(0, 8)}
              </p>
            ))}
            {r.tests.map((t) => (
              <div key={t.name}>
                <h4>
                  {t.name} · {t.state}
                </h4>
                <pre>{t.summary}</pre>
                {t.cases && (
                  <div className="scope-list">
                    {Object.entries(t.cases).map(([id, c]) => (
                      <code key={id}>
                        {c.outcome} · {c.name} · {id.slice(0, 8)}
                      </code>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {!r.tests.length && (
              <p>
                No isolated test run recorded. Enable pytest, Java, JavaScript,
                TypeScript or Node checks in New audit with the matching Docker
                image.
              </p>
            )}
          </section>
          {r.generated && (
            <section className="card pad">
              <div className="row">
                <h3>Generated tests</h3>
                <button
                  onClick={() => download(r.generated, "test_cybershell.py")}
                >
                  <FileDown />
                  Save Python
                </button>
              </div>
              {r.generatedTests !== undefined && (
                <small>
                  {r.generatedTests
                    ? "Execution authorized for this audit and its fix checks."
                    : "Review only · CyberShell withheld these tests from Docker."}
                </small>
              )}
              <pre>{r.generated}</pre>
              <KeepTest run={r} />
            </section>
          )}
        </>
      )}
      {tab === "Patches" && (
        <>
          {!r.patches.length && (
            <p className="empty">
              No proposals. Deep audits can propose patches for verified QA
              findings.
            </p>
          )}
          {r.patches.map((p) => (
            <section className="card pad" key={p.id}>
              <div className="row">
                <h3>{p.path}</h3>
                <Badge>{p.state}</Badge>
              </div>
              <p>{p.rationale}</p>
              <div className="split diff">
                <div>
                  Before<pre>{p.before}</pre>
                </div>
                <div>
                  After<pre>{p.after}</pre>
                </div>
              </div>
              <p>
                Baseline · {r.tests[0]?.state || "Untested"} &nbsp; / &nbsp;
                After · {p.test?.state || "Untested"}
                {p.comparison && " · Comparison " + p.comparison}
              </p>
              <small>
                {r.fix
                  ? project && !project.github && !project.sample
                    ? "Approval updates the CyberShell working copy. Choose Apply to original repository separately to write local files."
                    : "Approval updates the CyberShell working copy for future audits and exports. The original stays unchanged."
                  : "Approval enables patch export only. The original stays unchanged."}
              </small>
              <div className="actions">
                {p.state === "Pending" &&
                  r.state === "Completed" &&
                  ["Rejected", "Approved"].map((v) => (
                    <button
                      key={v}
                      className={v === "Approved" ? "primary" : ""}
                      onClick={() =>
                        action(base + "patch/" + p.id, { state: v })
                      }
                    >
                      {v === "Approved"
                        ? r.fix
                          ? "Apply to working copy"
                          : "Approve export"
                        : "Reject"}
                    </button>
                  ))}
                {p.state === "Approved" && (
                  <>
                    <button
                      onClick={() =>
                        download(
                          p.rationale +
                            "\n\nTests: " +
                            (p.test?.state || "Not run"),
                          "pr-description.md",
                        )
                      }
                    >
                      Save PR description
                    </button>
                    <button
                      className="primary"
                      onClick={() => download(p.diff, p.id + ".patch")}
                    >
                      Save patch
                    </button>
                  </>
                )}
              </div>
            </section>
          ))}
        </>
      )}
      {tab === "Usage" && (
        <section className="card pad">
          <h3>Model usage</h3>
          {!r.usage.length && <p>No token measurements reported.</p>}
          {r.usage.map((u) => (
            <div className="task" key={u.name}>
              <span className="grow">
                {u.name}
                <small>
                  {u.provider && providerNames[u.provider] + " · "}
                  {u.model}
                  {u.effort && " · " + u.effort} ·{" "}
                  {u.reportedModel
                    ? "Reported " + u.reportedModel
                    : "Model identity unverified"}
                  {u.cliVersion &&
                    " · CLI " + u.cliVersion + " · " + u.cliSource}
                </small>
              </span>
              {u.input_tokens ?? "—"} input · {u.output_tokens ?? "—"} output ·{" "}
              {u.cached_input_tokens ?? "—"} cached
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
