import { ChevronDown, Code2 } from "lucide-react";
import { date, type Finding, type Run } from "./api";
import { Badge } from "./components";
import { FixAction } from "./Actions";
import { Decisions } from "./Decisions";

export function FindingCard({
  r,
  f,
  expanded,
  chatRef,
  onFixStarted,
  navigate,
  repairNotes,
}: {
  r: Run;
  f: Finding;
  expanded?: boolean;
  chatRef?: string;
  onFixStarted?: () => void;
  navigate?: (path: string) => void;
  repairNotes?: string;
}) {
  const source =
    "Repositories/" +
    r.project +
    "?" +
    new URLSearchParams({
      file: f.path,
      line: String(f.line),
      audit: r.id,
    });
  const sourceLabel = (
    <>
      <Code2 />
      {f.unlocated ? "View file" : "View code at line " + f.line}
    </>
  );
  return (
    <details className="card issue" open={expanded || undefined}>
      <summary>
        <Badge>{f.severity}</Badge>
        <span className="grow">
          <strong role="heading" aria-level={3}>
            {chatRef && <span className="chat-ref">{chatRef}</span>}
            {f.title}
          </strong>
          <small>
            {r.name} / {f.path}
            {!f.unlocated && ":" + f.line} &nbsp;·&nbsp; {f.role} &nbsp;·&nbsp;{" "}
            {f.origin}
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
        <div className="finding-notes">
          <section>
            <h4>Evidence</h4>
            <p>{f.evidence}</p>
          </section>
          <section>
            <h4>Impact</h4>
            <p>{f.impact}</p>
          </section>
          <section>
            <h4>Recommendation</h4>
            <p>{f.fix}</p>
          </section>
          <section>
            <h4>Explanation</h4>
            <p className="explanation" title={f.explanation}>
              {f.explanation}
            </p>
          </section>
        </div>
        <FixAction
          r={r}
          f={f}
          onStarted={onFixStarted}
          initialNotes={repairNotes}
        />
        {!chatRef && <Decisions f={f} run={r} />}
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
          {date(r.started)} · {r.id} · #{f.id}
        </small>
        {navigate ? (
          <button className="link source-back" onClick={() => navigate(source)}>
            {sourceLabel}
          </button>
        ) : (
          <a className="link source-back" href={"#" + source}>
            {sourceLabel}
          </a>
        )}
      </div>
    </details>
  );
}
