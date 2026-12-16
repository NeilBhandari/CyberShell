import { useEffect, useState } from "react";
import {
  Activity,
  ArrowRight,
  ChevronRight,
  Clock3,
  GitPullRequest,
  PauseCircle,
  Workflow,
  Radio,
} from "lucide-react";
import { alive, pretty, providerNames, type Run } from "./api";
import { Badge, Icon, roles } from "./components";
import { AgentFlow } from "./AgentFlow";
import "./monitor.css";

type Task = Run["tasks"][number];
export type StreamStatus = "Connecting" | "Live" | "Reconnecting";

export function pending(run: Run) {
  return run.state === "Completed"
    ? run.patches.filter((p) => p.state === "Pending").length
    : 0;
}

export function secondsText(seconds: number) {
  if (seconds < 1) return Math.round(seconds * 1000) + " ms";
  if (seconds < 60) return seconds.toFixed(1) + "s";
  return Math.floor(seconds / 60) + "m " + Math.floor(seconds % 60) + "s";
}

// Run duration already includes completed sessions. Only add time since the last checkpoint.
export function useClock(run: Run | undefined, status: StreamStatus) {
  const live = !!run && alive(run) && status === "Live";
  const [now, tick] = useState(() => Date.now() / 1000);
  useEffect(() => {
    if (!live) return;
    tick(Date.now() / 1000);
    const timer = window.setInterval(() => tick(Date.now() / 1000), 1000);
    return () => window.clearInterval(timer);
  }, [live, run?.id]);
  const at = run?.events.at(-1)?.at;
  return (
    (run?.duration || 0) +
    (run && alive(run) && at && status !== "Connecting"
      ? Math.max(0, now - at)
      : 0)
  );
}

export function Attention({
  runs,
  status,
}: {
  runs: Run[];
  status: StreamStatus;
}) {
  const current = runs.find(alive);
  const elapsed = useClock(current, status);
  const [expanded, toggle] = useState(false);
  const reviews = runs.filter((r) => pending(r) || r.state === "Paused");
  if (!current && !reviews.length) return null;
  const agents = current?.tasks.filter((t) => t.state === "Running") || [];
  return (
    <section className="card attention" aria-label="Audit queue">
      {current && (
        <a className="attention-live" href={"#" + current.id}>
          <Icon icon={Radio} color="violet" />
          <div className="attention-text">
            <strong>{current.name}</strong>
            <span className="live-label">
              {status === "Live" ? current.state : status}
            </span>
            <small>
              {agents.map((t) => t.name).join(" · ") ||
                current.events.at(-1)?.message ||
                current.mode}
            </small>
          </div>
          <span className="meter-caption">{secondsText(elapsed)}</span>
          <ArrowRight />
        </a>
      )}
      {reviews.length > 0 && (
        <>
          <div className="row wrap queue-heading">
            <h3>Needs your attention</h3>
            {reviews.length > 3 && (
              <button className="link" onClick={() => toggle(!expanded)}>
                {expanded ? "Show fewer" : "View all (" + reviews.length + ")"}
              </button>
            )}
          </div>
          {(expanded ? reviews : reviews.slice(0, 3)).map((r) => {
            const count = pending(r);
            return (
              <a
                key={r.id}
                href={"#" + r.id + (count ? "/patches" : "")}
                className="queue-link"
              >
                {count ? <GitPullRequest /> : <PauseCircle />}
                <div className="attention-text">
                  <strong>{r.name}</strong>
                  <small>
                    {r.fix?.title || r.mode + " audit"} ·{" "}
                    {new Date(r.started * 1000).toLocaleDateString()}
                  </small>
                </div>
                <span>
                  {count
                    ? count + " pending " + (count === 1 ? "patch" : "patches")
                    : "Paused"}
                </span>
                <ChevronRight />
              </a>
            );
          })}
        </>
      )}
    </section>
  );
}

function TaskDetails({ task: t, elapsed }: { task: Task; elapsed: number }) {
  const icon = t.role && roles[t.role];
  const seconds =
    t.state === "Running" && t.startedOffset != null
      ? t.seconds + Math.max(0, elapsed - t.startedOffset)
      : t.seconds;
  const context = Object.entries(t.ranges || {});
  const description = [
    t.role && t.role !== t.name ? t.role : "",
    t.provider && providerNames[t.provider],
    t.model && pretty(t.model),
    t.effort && t.effort + " effort",
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <details className={"node" + (t.state === "Running" ? " in-progress" : "")}>
      <summary>
        <Icon
          icon={icon ? icon[0] : Workflow}
          color={icon ? icon[1] : "blue"}
        />
        <div className="node-copy">
          <strong>{t.name}</strong>
          <small>
            {description ||
              (t.parents.length
                ? "After " + t.parents.join(" + ")
                : "Start of audit")}
          </small>
          {!!t.attempts && t.attempts > 1 && (
            <span className="attempt-count">Attempt {t.attempts}</span>
          )}
        </div>
        <div className="node-end">
          <Badge>{t.state}</Badge>
          {seconds > 0 && <small>{secondsText(seconds)}</small>}
        </div>
        <ChevronRight className="twist" />
      </summary>
      <div className="node-info">
        <small>
          {t.parents.length
            ? "Depends on " + t.parents.join(", ")
            : "No prerequisites"}
        </small>
        {t.role && (
          <small>
            {t.attempts != null
              ? t.attempts +
                " model " +
                (t.attempts === 1 ? "attempt" : "attempts") +
                " · "
              : ""}
            {context.length} source{" "}
            {context.length === 1 ? "excerpt" : "excerpts"}
          </small>
        )}
        {context.map(([file, range]) => (
          <div key={file}>
            <code>{file}</code>
            <small>
              {range.firstLine}–{range.lastLine}
            </small>
          </div>
        ))}
      </div>
    </details>
  );
}

// The engine records each parent before its dependents.
function layers(tasks: Task[]) {
  const depth = new Map<string, number>();
  const groups: Task[][] = [];
  for (const task of tasks) {
    const level = task.parents.reduce(
      (n, p) => Math.max(n, (depth.get(p) ?? -1) + 1),
      0,
    );
    depth.set(task.name, level);
    (groups[level] ??= []).push(task);
  }
  return groups;
}

export function WorkflowPanel({
  run: r,
  status,
  elapsed,
}: {
  run: Run;
  status: StreamStatus;
  elapsed: number;
}) {
  const active = r.tasks.filter((t) => t.state === "Running");
  const finished = r.tasks.filter(
    (t) => !["Running", "Waiting", "Paused", "Queued"].includes(t.state),
  ).length;
  const [q, search] = useState("");
  const events = r.events
    .filter((e) => e.message.toLowerCase().includes(q.trim().toLowerCase()))
    .reverse();
  return (
    <>
      {r.tasks.length > 0 && (
        <AgentFlow
          key={r.id}
          run={r}
          status={status}
          elapsed={elapsed}
          format={secondsText}
          groups={layers(r.tasks).map((group) =>
            group.map((task) => task.name),
          )}
        />
      )}
      <div className="workflow-monitor">
        <section className="card flow-map">
          <div className="row wrap">
            <h3>Task dependencies</h3>
            <small>
              {finished} of {r.tasks.length} recorded tasks finished
            </small>
          </div>
          <div className="task-meter" aria-hidden="true">
            {r.tasks.map((task) => (
              <i key={task.name} data-state={task.state} />
            ))}
          </div>
          {active.length > 0 && (
            <div className="active-now">
              <Activity size={16} />
              <strong>{status === "Live" ? "Running" : "Last seen"}</strong>
              <span>{active.map((t) => t.name).join(", ")}</span>
            </div>
          )}
          {!r.tasks.length && (
            <p className="empty">Waiting for the first task.</p>
          )}
          <div className="flow-stages">
            {layers(r.tasks).map((group, i) => (
              <div key={i} className="flow-stage">
                <span aria-hidden="true" className="stage-number">
                  {String(i + 1).padStart(2, "0")}
                </span>
                <div className="siblings">
                  {group.map((t) => (
                    <TaskDetails key={t.name} task={t} elapsed={elapsed} />
                  ))}
                </div>
              </div>
            ))}
          </div>
        </section>
        <section className="card event-feed">
          <div className="row wrap">
            <h3>Activity log</h3>
            {alive(r) ? (
              <span role="status" className={"feed-status " + status}>
                <Radio size={14} />
                {status}
              </span>
            ) : (
              <small>{r.events.length} events</small>
            )}
          </div>
          <input
            value={q}
            onChange={(e) => search(e.target.value)}
            type="search"
            placeholder="Filter events…"
            aria-label="Filter events"
          />
          <div className="events-list" tabIndex={0} aria-label="Audit events">
            {events.map((e, i) => (
              <div className="feed-item" key={r.events.length - i}>
                <time dateTime={new Date(e.at * 1000).toISOString()}>
                  <Clock3 size={12} />
                  {new Date(e.at * 1000).toLocaleTimeString()}
                </time>
                <span>{e.message}</span>
              </div>
            ))}
            {!events.length && (
              <p className="empty">
                {q ? "No matching events." : "Waiting for the first event."}
              </p>
            )}
          </div>
        </section>
      </div>
    </>
  );
}
