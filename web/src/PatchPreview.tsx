import { useState } from "react";
import type { Run } from "./api";
import "./patch.css";

type Patch = Run["patches"][number];

export function description(run: Run, p: Patch) {
  const title =
    run.fix?.title ||
    run.findings.find((f) => f.id === p.id)?.title ||
    "Proposed change";
  return [
    "## " + title,
    "",
    p.rationale,
    "",
    "- File: " + p.path,
    "- CyberShell audit: " + run.id,
    "- Finding: " +
      (run.fix?.issue || p.id) +
      (run.fix ? " from audit " + run.fix.audit : ""),
    "",
    "## Verification",
    "",
    "- Baseline: " + (run.tests[0]?.state || "Not run"),
    "- After changes: " + (p.test?.state || "Not run"),
    ...(p.comparison ? ["- Comparison: " + p.comparison] : []),
    "",
  ].join("\n");
}

export function PatchPreview({ patch: p }: { patch: Patch }) {
  const [unified, choose] = useState(false);
  const lines = p.diff.split("\n");
  if (lines.at(-1) === "") lines.pop();
  const kind = (line: string, i: number) =>
    i < 2 || line.startsWith("@@")
      ? "hunk"
      : line.startsWith("+")
        ? "plus"
        : line.startsWith("-")
          ? "minus"
          : "same";
  const additions = lines.filter((l, i) => kind(l, i) === "plus").length;
  const deletions = lines.filter((l, i) => kind(l, i) === "minus").length;
  return (
    <>
      <div className="row wrap patch-controls">
        <div className="inline" aria-label="Patch layout" role="group">
          <button aria-pressed={!unified} onClick={() => choose(false)}>
            Before / after
          </button>
          <button aria-pressed={unified} onClick={() => choose(true)}>
            Unified diff
          </button>
        </div>
        <div className="inline">
          <span className="plus">+{additions}</span>
          <span className="minus">−{deletions}</span>
        </div>
      </div>
      {unified ? (
        <pre className="unified" tabIndex={0} aria-label="Unified patch">
          {lines.map((line, i) => (
            <span key={i} className={kind(line, i)}>
              {line + "\n"}
            </span>
          ))}
        </pre>
      ) : (
        <div className="split diff">
          <div>
            Before<pre>{p.before}</pre>
          </div>
          <div>
            After<pre>{p.after}</pre>
          </div>
        </div>
      )}
    </>
  );
}
