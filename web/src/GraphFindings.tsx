import { ArrowUpRight } from "lucide-react";
import { type Finding } from "./api";
import { findingPath } from "./ChatFindings";

export function GraphFindings({
  findings,
  audit,
  title,
}: {
  findings: Finding[];
  audit: string;
  title: string;
}) {
  if (!findings.length) return null;
  return (
    <div className="viz-block">
      <h4>
        {title} · {findings.length}
      </h4>
      {findings.map((f) => (
        <a
          key={f.id}
          className="viz-link"
          href={"#" + findingPath({ audit, id: f.id })}
        >
          <span className="viz-issue">
            <small data-level={f.severity}>
              {f.severity} · {f.status}
            </small>
            {f.title}
          </span>
          <ArrowUpRight />
        </a>
      ))}
    </div>
  );
}
