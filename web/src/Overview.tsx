import { useState } from "react";
import {
  ArrowUpRight,
  FolderInput,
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
        <div className="cover-title">
          <div className="workspace-status">
            <i className={offline ? "dot disconnected" : "dot"} />
            <strong>Local workspace</strong>
            <span>{offline ? "Server offline" : "Server online"}</span>
          </div>
          <h1>Overview</h1>
          <p>{description}</p>
          <div className="cover-actions">
            <button className="primary" onClick={start}>
              <Plus />
              New audit
            </button>
            <button onClick={importProject}>
              <FolderInput /> Import repository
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
      <div className="stats metric-strip" onPointerLeave={() => select(0)}>
        {stats.map(([label, num, I, color, target], index) => (
          <button
            key={label}
            className="stat"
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
