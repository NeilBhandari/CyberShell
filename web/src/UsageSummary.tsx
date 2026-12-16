import { useState } from "react";
import { ScanLine, Gauge, ArrowDownLeft, ArrowUpRight } from "lucide-react";
import { date, duration, providerNames, tokens, type Run } from "./api";
import { Badge } from "./components";
import "./usage.css";

type RecordOfUse = Run["usage"][number];
const count = (n: number) => n.toLocaleString();
const limit = (run: Run) => (run.mode === "Quick" ? 0 : run.settings.calls);

function measured(rows: RecordOfUse[]) {
  let input = 0,
    output = 0,
    complete = 0;
  for (const row of rows) {
    if (row.input_tokens == null || row.output_tokens == null) continue;
    input += row.input_tokens;
    output += row.output_tokens;
    complete++;
  }
  return { input, output, complete };
}

function identity(row: RecordOfUse) {
  if (!row.reportedModel) return row.model + " · unverified";
  return row.model === row.reportedModel
    ? row.model + " · matched"
    : row.model + " → " + row.reportedModel + " (catalog alias)";
}

export function UsageSummary({ runs }: { runs: Run[] }) {
  const [project, choose] = useState("");
  const [days, period] = useState(0);
  const projects = new Map(runs.map((r) => [r.project, r.name]));
  const cutoff = Date.now() / 1000 - days * 86400;
  const shown = runs.filter(
    (r) =>
      (!project || r.project === project) && (!days || r.started >= cutoff),
  );
  const calls = shown.reduce((n, r) => n + r.calls, 0);
  const cap = shown.reduce((n, r) => n + limit(r), 0);
  const entries = shown.flatMap((r) => r.usage);
  const { input, output, complete } = measured(entries);
  const groups = new Map<string, RecordOfUse[]>();
  for (const item of entries) {
    const label =
      (item.provider ? providerNames[item.provider] : "Unknown provider") +
      " · " +
      item.model;
    const rows = groups.get(label) || [];
    rows.push(item);
    groups.set(label, rows);
  }
  return (
    <section className="card table consumption">
      <div className="row wrap">
        <h3>Audit consumption</h3>
        <div className="inline wrap">
          <select
            aria-label="Usage repository"
            value={project}
            onChange={(e) => choose(e.target.value)}
          >
            <option value="">All repositories</option>
            {Array.from(projects, ([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
          <select
            aria-label="Usage period"
            value={days}
            onChange={(e) => period(Number(e.target.value))}
          >
            <option value={0}>All start dates</option>
            <option value={7}>Started in last 7 days</option>
            <option value={30}>Started in last 30 days</option>
          </select>
        </div>
      </div>
      {shown.length ? (
        <>
          <div className="usage-totals">
            <div>
              <small>
                <ScanLine className="blue" aria-hidden="true" />
                Audits
              </small>
              <strong>{count(shown.length)}</strong>
            </div>
            <div>
              <small>
                <Gauge className="violet" aria-hidden="true" />
                Calls / combined budget
              </small>
              <strong>
                {count(calls)} <span>/ {count(cap)}</span>
              </strong>
            </div>
            <div>
              <small>
                <ArrowDownLeft className="mint" aria-hidden="true" />
                Reported input
              </small>
              <strong>{complete ? count(input) : "—"}</strong>
            </div>
            <div>
              <small>
                <ArrowUpRight className="orange" aria-hidden="true" />
                Reported output
              </small>
              <strong>{complete ? count(output) : "—"}</strong>
            </div>
          </div>
          <div className="usage-breakdown">
            {groups.size > 0 && (
              <>
                <h4>Responses by requested model</h4>
                {[...groups]
                  .sort((a, b) => b[1].length - a[1].length)
                  .map(([label, rows]) => {
                    const m = measured(rows);
                    return (
                      <div className="model-meter" key={label}>
                        <span>{label}</span>
                        <div aria-hidden="true">
                          <i
                            style={{
                              width: (100 * rows.length) / entries.length + "%",
                            }}
                          />
                        </div>
                        <small>
                          {count(rows.length)}{" "}
                          {rows.length === 1 ? "response" : "responses"} ·{" "}
                          {m.complete
                            ? count(m.input + m.output) +
                              " tokens" +
                              (m.complete < rows.length ? " (partial)" : "")
                            : "tokens unavailable"}
                        </small>
                      </div>
                    );
                  })}
              </>
            )}
            <small>
              {calls
                ? complete +
                  " of " +
                  calls +
                  " calls reported both input and output tokens. Totals only include these calls. Calls include retries."
                : "No model calls in this selection."}{" "}
              No billing estimate is inferred.
            </small>
          </div>
          <div className="scroll">
            <table aria-label="Selected audits">
              <thead>
                <tr>
                  {[
                    "Repository",
                    "Mode",
                    "Status",
                    "Attempts",
                    "Model",
                    "Tokens",
                    "Time",
                  ].map((h) => (
                    <th key={h}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {shown.map((r) => (
                  <tr key={r.id} onClick={() => (location.hash = r.id)}>
                    <td>
                      <a href={"#" + r.id}>{r.name}</a>
                      <small>{date(r.started)}</small>
                    </td>
                    <td>{r.mode}</td>
                    <td>
                      <Badge>{r.state}</Badge>
                    </td>
                    <td>
                      {r.calls} / {limit(r)}
                    </td>
                    <td className="usage-model">
                      {[...new Set(r.usage.map(identity))].join(", ") || "—"}
                    </td>
                    <td>{tokens(r)}</td>
                    <td>{duration(r)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <p className="empty">No audits match this selection.</p>
      )}
    </section>
  );
}
