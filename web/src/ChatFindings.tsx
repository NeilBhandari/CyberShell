import { useState } from "react";
import { ArrowUpRight, ScanLine } from "lucide-react";
import { FindingCard } from "./FindingCard";
import type { Run, Finding } from "./api";

export type Target = { ref: string; audit: string; id: string };
export type Reply = {
  answer: string;
  action: "answer" | "findings" | "fix" | "audit";
  references: Target[];
  local?: boolean;
  browse?: boolean;
};
export type Message = Reply & { question: string };
type RecordEntry = { r: Run; f: Finding; target: Target };
export type Index = Map<string, RecordEntry>;

export const findingPath = ({ audit, id }: Pick<Target, "audit" | "id">) =>
  "Findings/" + audit + "/" + id;

export function indexFindings(runs: Run[], targets: Target[]): Index {
  const index: Index = new Map();
  const byRun = new Map<string, Map<string, Finding>>();
  const reports = new Map(runs.map((r) => [r.id, r]));
  for (const target of targets) {
    const r = reports.get(target.audit);
    if (!r) continue;
    if (!byRun.has(r.id))
      byRun.set(r.id, new Map(r.findings.map((f) => [f.id, f])));
    const f = byRun.get(r.id)?.get(target.id);
    if (f) index.set(target.ref, { r, f, target });
  }
  return index;
}

// Resolve explicit shortcuts locally. Free-form requests go to the saved model.
// A suggestion can surface a card or a setup button, never submit a workflow.
export function shortcut(
  question: string,
  index: Index,
  last?: Message,
): Reply | undefined {
  const command = question
    .trim()
    .toLowerCase()
    .replace(/[.?!]+$/, "")
    .replace(/^please\s+/, "");
  if (/^(?:run|start|launch) (?:a |an )?(?:new |another )?audit$/.test(command))
    return {
      local: true,
      action: "audit",
      answer: "Choose the repository and audit settings to continue.",
      references: [],
    };
  const list =
    /^(show|list|fix|repair) (?:me )?(?:the )?(?:all )?(?:latest )?(?:(critical|high|medium|low)(?:[ -]severity)? )?(?:findings|issues|errors)$/.exec(
      command,
    );
  if (list) {
    const references = [...index.values()]
      .filter(({ f }) => !list[2] || f.severity.toLowerCase() === list[2])
      .map((row) => row.target);
    const fix = ["fix", "repair"].includes(list[1]);
    return {
      local: true,
      browse: true,
      action: fix ? "fix" : "findings",
      references,
      answer: !references.length
        ? "No active findings match this request."
        : fix
          ? "Choose a finding to start a repair and self-review. Review each change separately."
          : "Select a finding to see its original report.",
    };
  }
  const match =
    /^(show|open|go to|pull up|fix|repair) (?:me )?(?:the )?(?:finding |issue )?#?(f\d+|[a-f0-9]{10}|it|this|this finding)(?: now)?$/.exec(
      command,
    );
  if (!match) return;
  const token = match[2];
  const rows = [...index.values()];
  const references = ["it", "this", "this finding"].includes(token)
    ? last?.references || []
    : rows
        .filter(
          ({ target, f }) =>
            target.ref.toLowerCase() === token ||
            target.id === token ||
            f.issueKey?.slice(0, 10) === token,
        )
        .map((row) => row.target);
  const fix = match[1] === "fix" || match[1] === "repair";
  const answer = !references.length
    ? "Choose an active finding in this scope first."
    : references.length > 1
      ? "Which finding do you mean?"
      : fix
        ? "Review the original finding and the repair options below."
        : "Here is the original finding.";
  return { local: true, action: fix ? "fix" : "findings", answer, references };
}

export function ChatResults({
  reply,
  index,
  navigate,
  close,
  audit,
}: {
  reply: Message;
  index: Index;
  navigate: (route: string) => void;
  close: () => void;
  audit: (project?: string) => void;
}) {
  const [filter, setFilter] = useState("");
  const [limit, setLimit] = useState(6);
  const { references, action, browse } = reply;
  const rows = references.flatMap((link) => {
    const entry = index.get(link.ref);
    return entry && entry.r.id === link.audit && entry.f.id === link.id
      ? [entry]
      : [];
  });
  const matches = rows.filter(({ target, r, f }) =>
    [target.ref, r.name, f.id, f.title, f.path, f.severity]
      .join(" ")
      .toLowerCase()
      .includes(filter.trim().toLowerCase()),
  );
  const projects = new Set(rows.map((row) => row.r.project));
  return (
    <>
      {action === "audit" && (
        <button
          className="chat-audit"
          onClick={() =>
            audit(projects.size === 1 ? rows[0].r.project : undefined)
          }
        >
          <ScanLine />
          Set up audit
        </button>
      )}
      {browse && !!rows.length && (
        <input
          type="search"
          className="chat-filter"
          value={filter}
          placeholder="Find by title, file, ID or severity"
          aria-label="Filter chat findings"
          onChange={(e) => {
            setFilter(e.target.value);
            setLimit(6);
          }}
        />
      )}
      {references.length > rows.length && (
        <p className="chat-missing">
          Some findings are no longer available. Refresh the workspace to check
          the latest results.
        </p>
      )}
      {filter && !matches.length && (
        <p className="chat-missing">No matching findings.</p>
      )}
      {matches.slice(0, limit).map(({ target, r, f }, i) => (
        <div
          className="chat-result finding-list"
          key={target.audit + ":" + target.id}
          onClick={(e) => {
            if ((e.target as Element).closest("a[href*='#']")) close();
          }}
        >
          <FindingCard
            r={r}
            f={f}
            chatRef={target.ref}
            expanded={
              i === 0 && !browse && (action === "fix" || action === "findings")
            }
            onFixStarted={close}
            navigate={navigate}
            repairNotes={
              action === "fix" &&
              !reply.local &&
              rows.length === 1 &&
              reply.question.length <= 1000
                ? reply.question
                : undefined
            }
          />
          <button
            className="chat-jump"
            aria-label={"Open in Findings · " + f.title}
            onClick={() => navigate(findingPath(target))}
          >
            Open in Findings <ArrowUpRight />
          </button>
        </div>
      ))}
      {matches.length > limit && (
        <button className="chat-more" onClick={() => setLimit((n) => n + 6)}>
          Show more · {matches.length - limit} remaining
        </button>
      )}
    </>
  );
}
