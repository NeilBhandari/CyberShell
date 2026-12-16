import { useState } from "react";
import {
  ArrowUpRight,
  ArrowRight,
  Plus,
  Orbit,
  type LucideIcon,
} from "lucide-react";
import { Art } from "./Art";
import { type Settings, pretty, paid, providerNames } from "./api";
import { Icon } from "./components";
import "./overview.css";

export type Stat = [string, number, LucideIcon, string, string];

interface Props {
  stats: Stat[];
  enabled: number;
  settings: Settings;
  offline: boolean;
  description: string;
  start: () => void;
  importProject: () => void;
  go: (page: string) => void;
}

export function Overview({
  stats,
  enabled,
  settings,
  offline,
  description,
  start,
  importProject,
  go,
}: Props) {
  const [subject, select] = useState(0);
  const { provider, effort, model } = settings;
  return (
    <>
      <section className="panorama" aria-label="Workspace overview">
        <Art subject={subject} />
        <div className="workspace-status">
          <i className={offline ? "dot disconnected" : "dot"} />
          <strong>Local workspace</strong>
          <span>{offline ? "Server offline" : "Server online"}</span>
        </div>
        <div className="cover-title">
          <svg
            className="terrace"
            viewBox="0 0 460 212"
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            <path d="M0 0 Q0 17 17 17 H306 Q325 17 325 36 V74 Q325 92 343 92 H376 Q394 92 394 110 V128 Q394 146 412 146 H424 Q442 146 442 164 V194 Q442 212 460 212 H0Z" />
          </svg>
          <h1>Overview</h1>
          <p>{description}</p>
          <div className="cover-actions">
            <button className="primary" onClick={start}>
              <Plus />
              New audit
            </button>
            <button onClick={importProject}>
              Import repository <ArrowUpRight />
            </button>
          </div>
        </div>
        <div className="engine-glass">
          <div className="runtime-kicker">
            <Orbit />
            Agent runtime
          </div>
          <h2>{pretty(model)}</h2>
          <div className="runtime-meta">
            <span>
              {provider === "chatgpt"
                ? "Codex CLI"
                : provider === "claude_cli"
                  ? providerNames[provider]
                  : providerNames[provider] +
                    (paid(provider) ? " API" : " via Codex CLI")}
            </span>
            {(provider === "chatgpt" ||
              (paid(provider) && effort !== "default")) && (
              <span>{effort + " effort"}</span>
            )}
            <span>{enabled} agents</span>
          </div>
          <button className="link" onClick={() => go("Agents")}>
            Configure agents <ArrowRight />
          </button>
        </div>
      </section>
      <div className="stats" onPointerLeave={() => select(0)}>
        {stats.map(([label, num, I, color, target], index) => (
          <button
            key={label}
            className="card stat"
            onPointerEnter={(e) => {
              if (e.pointerType === "mouse") select((index + 1) % 4);
            }}
            onFocus={() => select((index + 1) % 4)}
            onBlur={() => select(0)}
            onClick={() =>
              go(label === "Verified" ? "Findings/Verified" : target)
            }
          >
            <Icon icon={I} color={color} />
            <div>
              <span>{label}</span>
              <b>{num}</b>
            </div>
            <ArrowUpRight className="stat-arrow" />
          </button>
        ))}
      </div>
    </>
  );
}
