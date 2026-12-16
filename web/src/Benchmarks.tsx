import { useState, useEffect } from "react";
import {
  ArrowUpRight,
  Bot,
  Check,
  ChevronRight,
  FileDown,
  GitFork,
  Minus,
  ScanLine,
} from "lucide-react";
import { api, date, download, pct, tokens, type Run } from "./api";
import { Icon, Badge } from "./components";
import { secondsText } from "./Monitor";
import "./benchmarks.css";
import { Accuracy, ReviewerImpact } from "./BenchmarkDetails";

const approaches = [
  { mode: "Quick", name: "Local checks", icon: ScanLine, color: "mint" },
  { mode: "Solo", name: "Luna alone", icon: Bot, color: "blue" },
  { mode: "Standard", name: "Multi-agent", icon: GitFork, color: "violet" },
];
type Score = Run["metrics"] & {
  verifiedRate: number | null;
  seconds: number;
  calls: number;
  tokens: number | null;
  measured: number;
  resumes: number;
  filteredCalls: number;
};
type Trial = {
  project: string;
  mode: string;
  state: string;
  totals?: Score;
  usage: Run["usage"];
  metrics: { matched: [string, number][]; offLabel: [string, number][] };
  findings: { path: string; line: number; title: string; status: string }[];
};
type Project = {
  name: string;
  labels: [string, number, string][];
  fingerprint: string;
};
type Results = {
  started: string;
  projects: Record<string, Project>;
  trials: Trial[];
  overall: Record<string, Score>;
  controls: {
    boundaries: { check: string; passed: boolean }[];
    successRate: number;
    regressionRate: number;
    testPassRate: number;
    baseline: { passed: number; cases: Record<string, unknown> };
    edits: {
      name: string;
      passed: number;
      regressions: string[];
      comparison: string;
    }[];
  };
};

function LabelList({ project, runs }: { project: Project; runs: Trial[] }) {
  const byMode = approaches.map((a) =>
    runs.find((r) => r.mode === a.mode && r.state === "Completed"),
  );
  return (
    <details className="case-list">
      <summary>
        <ChevronRight />
        <strong>{project.name}</strong>
        <small>{project.labels.length} labeled lines</small>
      </summary>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Expected location</th>
              {approaches.map((a) => (
                <th key={a.mode}>{a.mode}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {project.labels.map(([path, line, label]) => (
              <tr key={path + ":" + line}>
                <td>
                  {label}
                  <small>
                    {path}:{line}
                  </small>
                </td>
                {byMode.map((r, i) => {
                  const hit = r?.metrics.matched.some(
                    ([p, n]) => p === path && line === n,
                  );
                  return (
                    <td key={i}>
                      {!r ? (
                        "—"
                      ) : hit ? (
                        <span className="mint">
                          <Check size={15} /> Hit
                        </span>
                      ) : (
                        <span className="miss">
                          <Minus size={14} /> Miss
                        </span>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {byMode.map(
        (r) =>
          r &&
          r.metrics.offLabel.map(([path, line]) => (
            <div className="unmatched" key={r.mode + path + line}>
              <small>
                {r.mode} · Off label · {path}:{line}
              </small>
              {r.findings
                .filter(
                  (f) =>
                    f.path === path &&
                    f.line === line &&
                    f.status !== "Rejected",
                )
                .map((f) => f.title)
                .join(" / ")}
            </div>
          )),
      )}
      <small className="fingerprint">
        Input fingerprint · {project.fingerprint}
      </small>
    </details>
  );
}

function Controls({ data: c }: { data: Results["controls"] }) {
  const size = Object.keys(c.baseline.cases).length;
  return (
    <div className="split bench-controls">
      <section className="card pad">
        <h3>Regression checks</h3>
        <p>
          Two hand-written SQL edits, tested separately from the agents. The
          original query passed {c.baseline.passed} of {size} tests.
        </p>
        <div className="control-rates">
          {[
            ["Successful", c.successRate],
            ["Regressed", c.regressionRate],
            ["Tests passed", c.testPassRate],
          ].map(([name, n]) => (
            <div key={name}>
              <strong>{pct(Number(n))}</strong>
              <small>{name}</small>
            </div>
          ))}
        </div>
        {c.edits.map((edit) => (
          <div className="row wrap control-result" key={edit.name}>
            <div>
              {edit.name}
              <small>
                {edit.passed}/{size} passed{" "}
                {edit.regressions.length > 0 &&
                  "· Regression in " + edit.regressions.join(", ")}
              </small>
            </div>
            <Badge>{edit.comparison}</Badge>
          </div>
        ))}
      </section>
      <section className="card pad">
        <h3>Policy checks</h3>
        <p>
          Controlled inputs sent through CyberShell’s file access and content
          filters. No external files are opened.
        </p>
        {c.boundaries.map((b) => (
          <div className="row wrap control-result" key={b.check}>
            {b.check}
            <Badge>{b.passed ? "Passed" : "Failed"}</Badge>
          </div>
        ))}
      </section>
    </div>
  );
}

export function Benchmarks(props: {
  tab?: string;
  runs: Run[];
  onSelect: (key: string) => void;
}) {
  const views = ["Model comparison", "Detection accuracy", "Reviewer impact"];
  const tabs = ["", "accuracy", "reviewers"];
  const view = views[tabs.indexOf(props.tab ?? "")] ?? views[0];
  return (
    <div className="stack bench">
      <div
        role="group"
        aria-label="Benchmark view"
        className="tabs bench-tabs depth-tabs"
      >
        {views.map((name, i) => (
          <button
            key={name}
            aria-pressed={name === view}
            className={name === view ? "selected" : ""}
            onClick={() => {
              location.hash = "Benchmarks" + (tabs[i] ? "/" + tabs[i] : "");
            }}
          >
            {name}
          </button>
        ))}
      </div>
      {view === "Detection accuracy" ? (
        <Accuracy />
      ) : view === "Reviewer impact" ? (
        <ReviewerImpact runs={props.runs} />
      ) : (
        <ModelComparison {...props} />
      )}
    </div>
  );
}

function ModelComparison({
  runs,
  onSelect,
}: {
  runs: Run[];
  onSelect: (key: string) => void;
}) {
  const [data, setData] = useState<Results>();
  const [failure, setFailure] = useState("");
  const [project, select] = useState("");
  const [all, showAll] = useState(false);
  useEffect(() => {
    let live = true;
    api<Results>("evaluation")
      .then((v) => {
        if (live) setData(v);
      })
      .catch((e) => {
        if (live) setFailure(e.message);
      });
    return () => {
      live = false;
    };
  }, []);
  if (!data)
    return <p role="status">{failure || "Loading benchmark results…"}</p>;
  const fixtures = Object.entries(data.projects);
  const selected = fixtures.filter(([k]) => !project || k === project);
  const trials = data.trials.filter((t) => !project || t.project === project);
  const methods = approaches.map((a) => ({
    ...a,
    score: project
      ? trials.find((t) => t.mode === a.mode)?.totals
      : data.overall[a.mode],
  }));
  const responses = trials.flatMap((t) => t.usage);
  const identified = responses.filter((u) => u.reportedModel).length;
  const mine = runs.filter(
    (r) => r.benchmark && (!project || r.project === project),
  );
  return (
    <div className="stack bench">
      <div className="row wrap">
        <div>
          <h2 className="section-title">Original model comparison</h2>
          <small>
            {new Date(data.started).toLocaleDateString(undefined, {
              month: "short",
              year: "numeric",
              day: "numeric",
            })}{" "}
            · {selected.reduce((n, [, p]) => n + p.labels.length, 0)} labeled
            lines · Rules v4.1 · One trial per approach and repository
          </small>
        </div>
        <div className="inline wrap">
          <a className="btn" href="/api/evaluation/report.md" download>
            <FileDown size={16} /> Report
          </a>
          <button
            onClick={() =>
              download(
                JSON.stringify(data, null, 2),
                "cybershell-evaluation.json",
              )
            }
          >
            Export JSON
          </button>
        </div>
      </div>
      <div
        role="group"
        aria-label="Recorded repositories"
        className="tabs bench-tabs"
      >
        {[
          ["", "All repositories"],
          ...fixtures.map(([k, p]) => [k, p.name]),
        ].map(([k, name]) => (
          <button
            key={k}
            className={project === k ? "selected" : ""}
            aria-pressed={project === k}
            onClick={() => {
              select(k);
              onSelect(k || "sample");
              showAll(false);
            }}
          >
            {name}
          </button>
        ))}
      </div>
      <div className="bench-meters">
        {methods.map(({ name, score: m, icon, color }) => (
          <section key={name} className="card bench-meter">
            <div className="inline">
              <Icon icon={icon} color={color} />
              <strong>{name}</strong>
            </div>
            {m ? (
              <>
                <div className="row">
                  <h2>
                    {pct(m.recall)} <span>recall</span>
                  </h2>
                  <small>
                    {m.hits} / {m.targets} hits
                  </small>
                </div>
                <div className={"bench-track " + color}>
                  <i style={{ width: 100 * m.recall + "%" }} />
                </div>
                <div className="row">
                  <small>{pct(m.precision)} precision</small>
                  <small>{m.false} off label</small>
                </div>
              </>
            ) : (
              <p>Incomplete trial</p>
            )}
          </section>
        ))}
      </div>
      <section className="card table">
        <div className="row wrap">
          <h3>Accuracy and usage</h3>
          <small>
            GPT-6 Luna requested · Low effort
            {responses.length > 0 &&
              identified < responses.length &&
              (identified === 0
                ? " · Identity unverified"
                : " · Partial model identity")}
          </small>
        </div>
        <div className="scroll">
          <table aria-label="Benchmark measurements">
            <thead>
              <tr>
                {[
                  "Mode",
                  "FP rate",
                  "Verified",
                  "Time",
                  "Calls",
                  "Tokens",
                  "Resumes",
                  "Filtered",
                ].map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {methods.map(
                ({ mode, score: m }) =>
                  m && (
                    <tr key={mode}>
                      <td>{mode}</td>
                      <td>{pct(m.falsePositive)}</td>
                      <td>{pct(m.verifiedRate)}</td>
                      <td>{secondsText(m.seconds)}</td>
                      <td>{m.calls}</td>
                      <td>
                        {m.tokens == null
                          ? "—"
                          : m.tokens.toLocaleString() +
                            (m.measured < m.calls ? " (partial)" : "")}
                      </td>
                      <td>{m.resumes}</td>
                      <td>{m.filteredCalls}</td>
                    </tr>
                  ),
              )}
            </tbody>
          </table>
        </div>
        <details className="bench-help">
          <summary>
            <ChevronRight />
            How scoring works
          </summary>
          <p>
            Each non-rejected, located file and line counts once. A nearby line
            is off label even if the explanation is right. Recall measures the
            share of labels found. Precision measures the share of predictions
            that matched. FP rate uses all unlabeled lines, including blank
            ones.
          </p>
          <p>
            Verified is the share of reported locations verified by local rules.
            A dash means no denominator or measurement. Tokens include reported
            input and output. Resumes count human restarts. Filtered counts
            model requests where text was withheld. Check the JSON for model
            identity and version details.
          </p>
        </details>
      </section>
      {mine.length > 0 && (
        <section className="card pad bench-mine">
          <div className="row wrap">
            <h3>Your benchmark runs</h3>
            {mine.length > 3 && (
              <button className="link" onClick={() => showAll(!all)}>
                {all ? "Show fewer" : "Show all"}
              </button>
            )}
          </div>
          {(all ? mine : mine.slice(0, 3)).map((r) => (
            <a href={"#" + r.id} key={r.id}>
              <div className="grow">
                <strong>
                  {r.name} · {r.mode}
                </strong>
                <small>
                  {date(r.started)} · {secondsText(r.duration)} · {r.calls}{" "}
                  calls · {tokens(r)} tokens
                </small>
              </div>
              {r.metrics?.targets > 0 && (
                <small>
                  {r.metrics.hits}/{r.metrics.targets} hits ·{" "}
                  {pct(r.metrics.recall)} recall · {pct(r.metrics.precision)}{" "}
                  precision · {pct(r.metrics.falsePositive)} FP rate
                </small>
              )}
              <Badge>{r.state}</Badge>
              <ArrowUpRight size={15} />
            </a>
          ))}
        </section>
      )}
      <section className="card pad labels-grid">
        <h3>Ground truth</h3>
        <p>
          Expand a repository to compare exact matches and inspect off-label
          findings. These small examples measure line accuracy. Results can
          change between runs.
        </p>
        {selected.map(([k, p]) => (
          <LabelList
            key={k}
            project={p}
            runs={trials.filter((t) => t.project === k)}
          />
        ))}
      </section>
      <Controls data={data.controls} />
    </div>
  );
}
