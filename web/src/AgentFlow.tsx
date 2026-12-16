import { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  ClipboardCheck,
  FileSearch,
  FlaskConical,
  Network,
  Pause,
  Play,
  Radio,
  RotateCcw,
  SkipForward,
  Workflow,
} from "lucide-react";
import { alive, pretty, providerNames, type Run } from "./api";
import { Badge, Icon, roles } from "./components";
import { GraphStage } from "./GraphStage";
import { GraphFindings } from "./GraphFindings";

type Task = Run["tasks"][number];
type Steps = NonNullable<Run["timeline"]>[number]["changes"];
type Format = (s: number) => string;

function duration(t: Task, elapsed: number) {
  return (
    t.seconds +
    (t.state === "Running" && t.startedOffset != null
      ? Math.max(0, elapsed - t.startedOffset)
      : 0)
  );
}

function appearance(t: Task) {
  const role = t.role && roles[t.role];
  const icon = role
    ? role[0]
    : t.name === "Report"
      ? ClipboardCheck
      : t.name.startsWith("Regression") || t.name === "Baseline"
        ? FlaskConical
        : FileSearch;
  const color =
    t.state === "Running"
      ? "blue"
      : t.state === "Paused" || t.state === "Inconclusive"
        ? "orange"
        : t.state === "Failed"
          ? "danger"
          : t.state === "Completed" || t.state === "Passed"
            ? "green"
            : "muted";
  return { icon, color };
}

function sourceUrl(run: Run, path: string, line: number) {
  return (
    "#Repositories/" +
    run.project +
    "?" +
    new URLSearchParams({ audit: run.id, file: path, line: String(line) })
  );
}

function sourceTask(r: Run, f: Run["findings"][number]) {
  if (f.carriedFrom) return;
  const direct = r.findingTasks?.[f.id];
  if (direct) return direct;
  // Older audits have no explicit attribution. Only use named local origins.
  if (f.origin === "Local checks") return "Local checks";
  if (["TypeScript compiler", "Java compiler"].includes(f.origin))
    return "Baseline";
}

function Inspector({
  task: t,
  run: r,
  elapsed,
  format,
  usage,
  final,
  choose,
}: {
  task: Task;
  run: Run;
  elapsed: number;
  format: Format;
  usage: Run["usage"];
  final: boolean;
  choose: (id: string) => void;
}) {
  const stats = usage.filter((u) => u.name === t.name);
  const tokens = (key: "input_tokens" | "output_tokens") =>
    stats.length && stats.every((s) => s[key] != null)
      ? stats.reduce((n, s) => n + s[key]!, 0).toLocaleString()
      : "—";
  const secs = duration(t, elapsed);
  const viewed = !["Waiting", "Queued", "Skipped"].includes(t.state);
  const ranges = viewed ? Object.entries(t.ranges || {}) : [];
  const role = t.role && roles[t.role];
  const test = final && r.tests.find((test) => test.name === t.name);
  const review = final && r.fix?.reviews?.find((rv) => rv.name === t.name);
  const findings = final
    ? r.findings.filter((f) => sourceTask(r, f) === t.name)
    : [];
  const reported = stats.at(-1)?.reportedModel;
  return (
    <div className="viz-details" role="region" aria-label="Task details">
      <div className="viz-kicker">{t.role || "Local task"} · Inspector</div>
      <div className="row wrap">
        <h3>{t.name}</h3>
        <Badge>{t.state}</Badge>
      </div>
      {role && <small>{role[2]}</small>}
      <dl className="viz-facts">
        <div>
          <dt>Duration</dt>
          <dd>{secs > 0 || t.state === "Running" ? format(secs) : "—"}</dd>
        </div>
        {t.role && (
          <>
            {viewed && (
              <div>
                <dt>Attempts</dt>
                <dd>{t.attempts ?? "—"}</dd>
              </div>
            )}
            <div>
              <dt>Model</dt>
              <dd>
                {[
                  t.provider && providerNames[t.provider],
                  t.model && pretty(t.model),
                  t.effort && t.effort + " effort",
                ]
                  .filter(Boolean)
                  .join(" · ") || "—"}
              </dd>
            </div>
            {reported && reported !== t.model && (
              <div>
                <dt>Reported</dt>
                <dd>{reported}</dd>
              </div>
            )}
            {viewed && (
              <div>
                <dt>Tokens in / out</dt>
                <dd>
                  {tokens("input_tokens")} / {tokens("output_tokens")}
                </dd>
              </div>
            )}
          </>
        )}
      </dl>
      {final && t.name === "Orchestrator" && r.strategy && <p>{r.strategy}</p>}
      {test && <p>{test.summary}</p>}
      {review && <p>{review.summary}</p>}
      {final && t.name === "Report" && (
        <p>
          {r.findings.length} findings · {r.tests.length} test suites ·{" "}
          {r.patches.length} patches
        </p>
      )}
      {final && t.name === "Inventory" && r.architecture?.inScope != null && (
        <p>
          {r.architecture.inScope} of {r.architecture.files} files in scope
        </p>
      )}
      {final && t.name === "Verification" && r.reviewStats && (
        <p>
          {r.reviewStats.reviewed} reviewed · {r.reviewStats.disagreements}{" "}
          disagreements
        </p>
      )}
      {!!t.parents.length && (
        <div className="viz-block">
          <h4>Depends on</h4>
          <div className="inline wrap">
            {t.parents.map((p) => (
              <button className="viz-parent" key={p} onClick={() => choose(p)}>
                {p}
              </button>
            ))}
          </div>
        </div>
      )}
      <GraphFindings
        findings={findings}
        audit={r.id}
        title="Findings reported"
      />
      {!!ranges.length && (
        <div className="viz-block">
          <h4>Source excerpts · {ranges.length}</h4>
          {ranges.map(([file, range]) => (
            <a
              className="viz-link"
              key={file}
              href={sourceUrl(r, file, range.firstLine)}
            >
              <span>
                {file} · L{range.firstLine}–{range.lastLine}
              </span>
              <ArrowUpRight />
            </a>
          ))}
        </div>
      )}
    </div>
  );
}

export function AgentFlow({
  run: r,
  groups,
  elapsed,
  status,
  format,
}: {
  run: Run;
  groups: string[][];
  elapsed: number;
  status: string;
  format: Format;
}) {
  const running = alive(r),
    live = running && status === "Live";
  const [pinned, pin] = useState(""),
    [cursor, seek] = useState<number>(),
    [playing, play] = useState(false);
  const timeline = r.timeline;
  const end = (timeline?.length || 0) - 1;
  const replayable = !running && end > 0;
  const index = replayable ? Math.min(cursor ?? end, end) : end;
  const frame = timeline?.[index];
  const past = !!frame && index < end;
  useEffect(() => {
    if (!playing) return;
    if (!past) {
      play(false);
      return;
    }
    const timer = window.setTimeout(() => seek(index + 1), 1050);
    return () => window.clearTimeout(timer);
  }, [playing, past, index]);
  // Rebuild the recorded states without using completed durations or attempts
  // for steps which had not yet started at this checkpoint.
  const tasks = useMemo(() => {
    if (!past || !timeline) return r.tasks;
    const steps: Steps = {};
    for (let n = 0; n <= index; n++) Object.assign(steps, timeline[n].changes);
    return r.tasks.map((t) => ({
      ...t,
      startedOffset: undefined,
      attempts: undefined,
      ...(steps[t.name] ?? { seconds: 0, state: "Waiting" }),
    }));
  }, [past, index, timeline, r.tasks]);
  const clock = past ? frame.elapsed : elapsed;
  const usage = past ? r.usage.slice(0, frame.usage) : r.usage;
  const counts = new Map<string, number>();
  if (!past)
    for (const f of r.findings) {
      const name = sourceTask(r, f);
      if (name) counts.set(name, (counts.get(name) || 0) + 1);
    }
  const focus =
    tasks.find((t) => t.name === pinned) ??
    tasks.find((t) => t.state === "Running") ??
    (past
      ? ([...tasks].reverse().find((t) => frame.changes[t.name]) ?? tasks[0])
      : tasks.find((t) => counts.has(t.name))) ??
    tasks.at(-1)!;
  const dots = tasks.map((t) => {
    const seconds = duration(t, clock);
    return {
      id: t.name,
      title: t.name,
      caption: t.state + (seconds > 0 ? " · " + format(seconds) : ""),
      count: counts.get(t.name),
      ...appearance(t),
      live: t.state === "Running" && (live || playing),
      faint: ["Queued", "Waiting", "Skipped"].includes(t.state),
    };
  });
  const links = tasks.flatMap((t) =>
    t.parents.map((p) => ({ source: p, target: t.name })),
  );
  const inspect = (name: string) => {
    play(false);
    pin(name);
  };
  const toggle = () => {
    if (!playing) {
      if (!past) seek(0);
      pin("");
    }
    play(!playing);
  };
  const jump = (n: number) => {
    play(false);
    seek(n);
    pin("");
  };
  return (
    <section className="card viz-card agent-flow" aria-label="Agent workflow">
      <div className="viz-head">
        <div className="viz-heading">
          <Icon icon={Workflow} color="blue" />
          <div>
            <h3>Agent workflow</h3>
            <small>
              {running ? status : past ? "Replay" : r.state} · {tasks.length}{" "}
              tasks · {past ? frame.findings : r.findings.length} findings
            </small>
          </div>
        </div>
        <div className="inline wrap">
          {running && pinned && (
            <button onClick={() => pin("")}>
              <Radio />
              Follow live
            </button>
          )}
          <a
            className="btn"
            href={"#Repositories/" + r.project + "?view=graph&audit=" + r.id}
          >
            <Network />
            Dependency graph
          </a>
        </div>
      </div>
      <div className="viz-main">
        <GraphStage
          groups={groups}
          label="Workflow tasks"
          dots={dots}
          links={links}
          selected={focus.name}
          choose={inspect}
        />
        <Inspector
          key={focus.name}
          task={focus}
          run={r}
          elapsed={clock}
          format={format}
          usage={usage}
          final={!past}
          choose={inspect}
        />
      </div>
      {replayable && frame ? (
        <div className="viz-player">
          <div className="viz-track">
            <button onClick={toggle}>
              {playing ? <Pause /> : past ? <Play /> : <RotateCcw />}
              {playing ? "Pause" : past ? "Play" : "Replay"}
            </button>
            <input
              aria-label="Workflow checkpoint"
              type="range"
              min={0}
              max={end}
              value={index}
              onChange={(e) => jump(Number(e.target.value))}
            />
            <span>
              {index + 1} / {end + 1}
            </span>
            <button
              aria-label="Jump to end"
              title="Jump to end"
              disabled={!past}
              onClick={() => jump(end)}
            >
              <SkipForward />
            </button>
          </div>
          <div className="viz-event">
            <strong>{format(frame.elapsed)}</strong>
            <span>
              {past
                ? r.events[frame.event]?.message
                : "Replay saved checkpoints without running the audit again."}
            </span>
          </div>
        </div>
      ) : (
        <div className="viz-legend">
          <span>
            <i />
            Prerequisite <ArrowRight /> next task
          </span>
          <small>
            {running
              ? "Select a task to inspect its activity."
              : "Replay is available for new audits with recorded checkpoints."}
          </small>
        </div>
      )}
    </section>
  );
}
