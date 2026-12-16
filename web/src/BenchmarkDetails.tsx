import { useEffect, useState } from "react";
import { ChevronRight, Download, RotateCw } from "lucide-react";
import { api, download, pct, type Run } from "./api";
import "./benchmarkDetails.css";

type Point = { path: string; rule: string; line: number };
type Example = Point & {
  id: string;
  language: string;
  bad: string;
  good: string;
  support: Record<string, string>;
};
type Stats = {
  cases: number;
  hits: number;
  alarms: number;
  precision: number | null;
  recall: number;
  ms: number;
  misses: number;
  extra: number;
};
type Measurement = {
  summary: Stats;
  rules: string;
  languages: Record<string, Stats>;
  rows: { id: string; hit: boolean; bad: Point[]; clean: Point[] }[];
};
type Suite = { current: Measurement; baseline: Measurement; cases: Example[] };

function useReport<T>(path: string) {
  const [data, set] = useState<T>();
  const [error, fail] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    api<T>("evaluation/" + path, undefined, abort.signal)
      .then(set)
      .catch((e) => {
        if (!abort.signal.aborted) fail(e.message);
      });
    return () => abort.abort();
  }, [path]);
  return { data, error };
}
function Export({ data, name }: { data: unknown; name: string }) {
  return (
    <button
      onClick={() =>
        download(JSON.stringify(data, null, 2), "cybershell-" + name + ".json")
      }
    >
      <Download size={15} />
      Export JSON
    </button>
  );
}
function Facts({ items }: { items: [string, string, string][] }) {
  return (
    <div className="depth-facts">
      {items.map(([name, value, detail]) => (
        <section key={name} className="card">
          <small>{name}</small>
          <h2>{value}</h2>
          <small>{detail}</small>
        </section>
      ))}
    </div>
  );
}
function Code({
  title,
  source,
  line,
}: {
  title: string;
  source: string;
  line?: number;
}) {
  return (
    <div>
      <small>{title}</small>
      <pre>
        {source
          .trimEnd()
          .split("\n")
          .map((s, i) => (
            <span key={i} className={i + 1 === line ? "target" : ""}>
              {String(i + 1).padStart(2, " ")} {s}
              {"\n"}
            </span>
          ))}
      </pre>
    </div>
  );
}
const points = (items: Point[]) =>
  items.map((i) => i.rule + " · " + i.path + ":" + i.line).join(", ") ||
  "No findings";
export function Accuracy() {
  const { data, error } = useReport<Suite>("accuracy");
  const [local, set] = useState<Measurement>();
  const [running, busy] = useState(false);
  const [warning, fail] = useState("");
  const [lang, language] = useState("");
  const [scope, filter] = useState("Misses");
  const [limit, more] = useState(12);
  if (!data) return <p role="status">{error || "Loading examples…"}</p>;
  const { baseline, cases } = data;
  const current = local ?? data.current;
  const before = baseline.summary,
    now = current.summary;
  const languages = Object.keys(current.languages);
  const list = cases
    .map((c, i) => ({ c, old: baseline.rows[i], row: current.rows[i] }))
    .filter(
      ({ c, row, old }) =>
        (!lang || c.language === lang) &&
        (scope === "Misses"
          ? !row.hit
          : scope === "Gains"
            ? row.hit && !old.hit
            : scope === "Control alarms"
              ? row.clean.length > 0
              : scope === "Regressions"
                ? old.hit && !row.hit
                : true),
    );
  async function run() {
    busy(true);
    fail("");
    try {
      set(await api<Measurement>("evaluation/accuracy", {}));
    } catch (e) {
      fail((e as Error).message);
    } finally {
      busy(false);
    }
  }
  return (
    <div className="stack depth">
      <div className="row wrap">
        <div>
          <h2 className="section-title">Paired detection suite</h2>
          <small role="status">
            {local ? "Local result" : "Recorded result"} · {languages.length}{" "}
            languages · {now.cases * 2} scans · No model calls
          </small>
        </div>
        <div className="inline wrap">
          <Export name="accuracy" data={{ ...data, current }} />
          <button className="primary" onClick={run} disabled={running}>
            <RotateCw size={15} />
            {running ? "Checking…" : "Run locally"}
          </button>
        </div>
      </div>
      {warning && <p role="alert">{warning}</p>}
      <Facts
        items={[
          [
            "Defects caught",
            now.hits + " / " + now.cases,
            before.hits + " in v0.1.0-beta",
          ],
          ["Recall", pct(now.recall), pct(before.recall) + " in v0.1.0-beta"],
          [
            "Control alarms",
            now.alarms + " / " + now.cases,
            pct(now.precision) + " precision",
          ],
          [
            "Scan time",
            (now.ms / 1000).toFixed(2) + " s",
            local ? "On this machine" : "Recorded on one machine",
          ],
        ]}
      />
      <section className="card pad stack">
        <div className="row wrap">
          <h3>Detected by language</h3>
          <div className="inline depth-legend">
            <small>Baseline {baseline.rules}</small>
            <small>{current.rules}</small>
          </div>
        </div>
        <div className="depth-bars">
          {languages.map((name) => {
            const b = baseline.languages[name],
              c = current.languages[name];
            return (
              <div className="depth-bar" key={name}>
                <strong>{name}</strong>
                <div aria-hidden>
                  <i style={{ width: pct(b.recall) }} />
                  <i style={{ width: pct(c.recall) }} />
                </div>
                <span>
                  <small>{b.hits} → </small>
                  {c.hits} / {c.cases}
                </span>
              </div>
            );
          })}
        </div>
        <small>
          Each defect has a corrected control. A hit requires the expected rule,
          file and line. These examples helped guide development, so results
          measure regression coverage on this suite.
        </small>
      </section>
      <section className="card pad depth-cases">
        <div className="row wrap">
          <div>
            <h3>Inspect examples</h3>
            <small>{list.length} matching cases</small>
          </div>
          <div className="inline wrap">
            <select
              aria-label="Example language"
              value={lang}
              onChange={(e) => {
                language(e.target.value);
                more(12);
              }}
            >
              <option value="">All languages</option>
              {languages.map((l) => (
                <option key={l}>{l}</option>
              ))}
            </select>
            <select
              aria-label="Example outcome"
              value={scope}
              onChange={(e) => {
                filter(e.target.value);
                more(12);
              }}
            >
              {[
                "All outcomes",
                "Misses",
                "Gains",
                "Regressions",
                "Control alarms",
              ].map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </div>
        </div>
        {list.slice(0, limit).map(({ c, row, old }) => (
          <details key={c.id} className="case-list">
            <summary className="inline wrap">
              <ChevronRight />
              <strong>{c.rule}</strong>
              <small>
                {c.language} · {c.path}:{c.line} ·{" "}
                {row.hit ? (old.hit ? "Hit" : "Gained") : "Missed"}
              </small>
            </summary>
            <div className="depth-code">
              <Code title="Defect" source={c.bad} line={c.line} />
              <Code title="Corrected control" source={c.good} />
              {Object.entries(c.support).map(([p, s]) => (
                <Code key={p} title={p} source={s} />
              ))}
            </div>
            <p>v0.1.0-beta · {points(old.bad)}</p>
            <p>Current · {points(row.bad)}</p>
            <p>Control · {points(row.clean)}</p>
          </details>
        ))}
        {list.length === 0 && <p>No cases match these filters.</p>}
        {list.length > limit && (
          <button onClick={() => more(limit + 12)}>Show more examples</button>
        )}
      </section>
    </div>
  );
}

type Score = {
  hits: number;
  targets: number;
  offLabel: number;
  precision: number | null;
  recall: number | null;
  f1: number | null;
};
type Usage = {
  calls: number;
  input: number | null;
  cached: number | null;
  output: number | null;
  tokens: number | null;
  identified: number;
  seconds?: number | null;
};
type Impact = {
  before: Score;
  primary: Score;
  consensus: Score | null;
  paired: number;
  disagreements: number;
  disagreementRate: number | null;
  matrix: Record<string, number>;
  primaryImpact: { lost: number; removed: number };
  secondImpact: { rescued: number; restoredOffLabel: number } | null;
  calls: Usage;
  verification: Usage;
  second: Usage | null;
  solo: {
    usage: Usage;
    score: Score;
    common: number;
    onlySolo: number;
    onlyTeam: number;
    netHits: number;
  } | null;
  projects: {
    name: string;
    paired: number;
    disagree: number;
    splitVotes: {
      path: string;
      line: number;
      primary: string;
      secondary: string;
    }[];
  }[];
};
type Trial = { rules: string; source: string; result: Impact };
function Costs({ result }: { result: Impact }) {
  const [rates, change] = useState(["", "", ""]);
  const priced = rates.every(
    (v) => v.trim() !== "" && isFinite(+v) && +v >= 0 && +v <= 1e6,
  );
  function cost({ input, cached, output }: Usage) {
    if (
      !priced ||
      input === null ||
      cached === null ||
      output === null ||
      cached > input
    )
      return "—";
    const [i, c, o] = rates.map(Number);
    return (
      "$" + (((input - cached) * i + cached * c + output * o) / 1e6).toFixed(4)
    );
  }
  const rows: [string, Usage | null][] = [
    ["Solo", result.solo?.usage ?? null],
    ["Team total", result.calls],
    ["↳ First review", result.verification],
    ["↳ Second review", result.second],
  ];
  return (
    <section className="card table">
      <div className="row wrap">
        <h3>Usage and estimated cost</h3>
        <small>Review calls are included in the team total</small>
      </div>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {[
                "Stage",
                "Calls",
                "Time",
                "Input",
                "Cached",
                "Output",
                "Estimate",
              ].map((k) => (
                <th key={k}>{k}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(
              ([k, u]) =>
                u && (
                  <tr key={k}>
                    <td>{k}</td>
                    <td>{u.calls}</td>
                    <td>
                      {u.seconds != null ? u.seconds.toFixed(1) + " s" : "—"}
                    </td>
                    {[u.input, u.cached, u.output].map((v, i) => (
                      <td key={i}>{v?.toLocaleString() ?? "—"}</td>
                    ))}
                    <td>{cost(u)}</td>
                  </tr>
                ),
            )}
          </tbody>
        </table>
      </div>
      <div className="depth-rates">
        <small>
          Optional USD per million tokens. Cached tokens count once. Estimates
          use your prices and do not reflect subscription charges.
        </small>
        {["Input", "Cached", "Output"].map((k, i) => (
          <label key={k}>
            {k}
            <input
              aria-label={k + " price"}
              type="number"
              min="0"
              max="1000000"
              step="any"
              placeholder="USD"
              value={rates[i]}
              onChange={(e) =>
                change(rates.map((x, j) => (i === j ? e.target.value : x)))
              }
            />
          </label>
        ))}
      </div>
    </section>
  );
}
export function ReviewerImpact({ runs }: { runs: Run[] }) {
  const { data, error } = useReport<{ latest: Trial; historical: Trial }>(
    "reviewers",
  );
  const [archive, toggle] = useState(false);
  if (!data)
    return <p role="status">{error || "Loading reviewer decisions…"}</p>;
  const trial = archive ? data.historical : data.latest;
  const r = trial.result;
  const scores: [string, Score | null][] = [
    ["Solo", r.solo?.score ?? null],
    ["Before verification", r.before],
    ["First reviewer", r.primary],
    ["Both reviewers", r.consensus],
  ];
  const mine = runs.filter(
    (x) => !x.benchmark && x.state === "Completed" && x.reviewStats?.paired,
  );
  const count = (field: "disagreements" | "paired") =>
    mine.reduce((a, x) => a + (x.reviewStats?.[field] ?? 0), 0);
  return (
    <div className="stack depth">
      <div className="row wrap">
        <div>
          <h2 className="section-title">Reviewer impact</h2>
          <small>
            {trial.rules} · GPT-6 Luna requested · Low effort ·{" "}
            {r.calls.identified === r.calls.calls
              ? "Reported by CLI"
              : "Identity unverified"}
          </small>
        </div>
        <div className="inline wrap">
          <select
            aria-label="Reviewer recording"
            value={archive ? "old" : "new"}
            onChange={(e) => toggle(e.target.value === "old")}
          >
            <option value="new">Paired review</option>
            <option value="old">Original single review</option>
          </select>
          <Export name="reviewers" data={trial} />
        </div>
      </div>
      <Facts
        items={[
          [
            "Labeled hits",
            r.before.hits + " → " + (r.consensus ?? r.primary).hits,
            r.before.targets + " labeled lines",
          ],
          [
            "First review",
            r.primaryImpact.lost + " lost",
            r.primaryImpact.removed + " off-label removed",
          ],
          [
            "Second review",
            r.secondImpact ? r.secondImpact.rescued + " recovered" : "—",
            r.secondImpact
              ? r.secondImpact.restoredOffLabel + " off-label restored"
              : "No paired decisions",
          ],
          [
            "Disagreements",
            r.paired ? r.disagreements + " / " + r.paired : "—",
            r.paired
              ? pct(r.disagreementRate) + " of paired votes"
              : "Unmeasured",
          ],
        ]}
      />
      <section className="card table">
        <div className="row wrap">
          <h3>Effect on accuracy</h3>
          <small>Three repositories · One trial each</small>
        </div>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {[
                  "Stage",
                  "Hits",
                  "Off label",
                  "Precision",
                  "Recall",
                  "F1",
                ].map((k) => (
                  <th key={k}>{k}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {scores.map(
                ([name, s]) =>
                  s && (
                    <tr key={name}>
                      <td>{name}</td>
                      <td>
                        {s.hits} / {s.targets}
                      </td>
                      <td>{s.offLabel}</td>
                      <td>{pct(s.precision)}</td>
                      <td>{pct(s.recall)}</td>
                      <td>{pct(s.f1)}</td>
                    </tr>
                  ),
              )}
            </tbody>
          </table>
        </div>
        <div className="bench-help">
          <p>
            Review stages use the same candidates before follow-ups.{" "}
            {r.paired
              ? "Each reviewer independently saw the same evidence. Only two rejections remove a finding. Disagreements stay open."
              : "This recording only preserves the first review’s rejections."}{" "}
            Solo ran separately. Off-label lines may still identify real issues.
          </p>
        </div>
      </section>
      {r.paired > 0 && (
        <section className="card pad depth-votes">
          <div>
            <h3>Independent decisions</h3>
            <small>First vote / second vote</small>
            {Object.entries(r.matrix).map(([k, n]) => (
              <div className="row" key={k}>
                <span>{k}</span>
                <strong>{n}</strong>
              </div>
            ))}
          </div>
          <div>
            <h3>Disagreements</h3>
            <small>Per repository</small>
            {r.projects.map((p) => (
              <div key={p.name}>
                <div className="row">
                  <span>{p.name}</span>
                  <strong>
                    {p.disagree} / {p.paired}
                  </strong>
                </div>
                {p.splitVotes.map((v, i) => (
                  <small key={i}>
                    {v.path}:{v.line} · {v.primary} / {v.secondary}
                  </small>
                ))}
              </div>
            ))}
          </div>
        </section>
      )}
      <Costs result={r} />
      {mine.length > 0 && (
        <p>
          Workspace only · {count("disagreements")} disagreements in{" "}
          {count("paired")} paired decisions across {mine.length} completed
          audits. No labels are available for these runs.
        </p>
      )}
    </div>
  );
}
