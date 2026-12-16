import {
  ArrowRight,
  ChevronRight,
  Download,
  FileCode2,
  ScanSearch,
  Workflow,
} from "lucide-react";
import { active, type Run } from "./api";
import "./guide.css";

export function QuickGuide({
  runs,
  go,
  configure,
}: {
  runs: Run[];
  go: (route: string) => void;
  configure: () => void;
}) {
  const sample = runs.find(
    (r) =>
      r.project === "sample" &&
      r.mode === "Quick" &&
      r.state === "Completed" &&
      !r.fix &&
      !r.benchmark,
  );
  const issue = sample && (active(sample)[0] ?? sample.findings[0]);
  // An older Quick audit may have only a count until its detail page loads.
  const hasFinding = !!issue || !!sample?.openCount;
  const target = issue
    ? "/finding/" + issue.id
    : hasFinding
      ? "/first-finding"
      : "";
  return (
    <>
      <div className="tour-lead">
        <span>
          <i className="dot" /> Local demo
        </span>
        <p>
          Explore orbit-api, a small Python project. Quick checks run on this
          computer without a model or Docker.
        </p>
      </div>
      <div className="tour-steps">
        <button onClick={() => go("Repositories/sample")}>
          <FileCode2 />
          <span>
            <strong>Browse the sample code</strong>
            <small>Open a file and inspect the source.</small>
          </span>
          <ChevronRight />
        </button>
        {sample && (
          <>
            <button onClick={() => go(sample.id + target)}>
              <ScanSearch />
              <span>
                <strong>
                  {hasFinding ? "Inspect a finding" : "View the Quick audit"}
                </strong>
                <small>
                  {issue?.title ??
                    (hasFinding
                      ? "Open the first unresolved issue from Quick."
                      : "See what the last Quick audit checked.")}
                </small>
              </span>
              <ChevronRight />
            </button>
            <a className="btn" href={"/api/audits/" + sample.id + "/report"}>
              <Download />
              <span>
                <strong>Download the report</strong>
                <small>Latest completed Quick audit · Markdown</small>
              </span>
              <ChevronRight />
            </a>
          </>
        )}
        <button onClick={configure}>
          <Workflow />
          <span>
            <strong>
              {sample ? "Run Quick again" : "Set up a Quick audit"}
            </strong>
            <small>Review the scope before starting.</small>
          </span>
          <ChevronRight />
        </button>
      </div>
      <p>
        For a code change, open a finding and choose <strong>Fix it now</strong>
        . Review the proposal in Patches. Applying it to a local folder takes a
        separate approval.
      </p>
      <div className="tour-links">
        <button className="link" onClick={() => go("Settings")}>
          Connect a model <ArrowRight />
        </button>
        <button className="link" onClick={() => go("Benchmarks")}>
          Compare results <ArrowRight />
        </button>
      </div>
    </>
  );
}
