import { useLayoutEffect, useRef, type ReactNode } from "react";
import {
  Activity,
  Boxes,
  Braces,
  CircleCheck,
  FileCode2,
  Network,
  ShieldCheck,
  X,
  type LucideIcon,
} from "lucide-react";
import { type Finding } from "./api";

export const roles: Record<string, [LucideIcon, string, string]> = {
  Orchestrator: [Network, "violet", "Plans the audit and selects specialists."],
  QA: [Braces, "blue", "Checks edge cases and generates Python tests."],
  Security: [
    ShieldCheck,
    "mint",
    "Reviews masked values and policy observations.",
  ],
  Dependency: [Boxes, "orange", "Examines manifests and imported advisories."],
  Performance: [
    Activity,
    "pink",
    "Looks for repeated work and proposes measurements.",
  ],
  Verification: [
    CircleCheck,
    "mint",
    "Independently reviews evidence and severity.",
  ],
  Remediation: [
    FileCode2,
    "violet",
    "Proposes reviewable changes in Deep audits.",
  ],
};
export const levels = ["Critical", "High", "Medium", "Low"];
const colors = [
  "var(--danger)",
  "var(--orange)",
  "var(--chart-medium)",
  "var(--blue)",
];
export function Badge({ children }: { children: string }) {
  return (
    <span className={"badge " + children.replaceAll(" ", "")}>
      <i />
      {children}
    </span>
  );
}
export function Icon({
  icon: Icon,
  color = "violet",
}: {
  icon: LucideIcon;
  color?: string;
}) {
  return (
    <span className={"icon " + color}>
      <Icon size={19} />
    </span>
  );
}
export function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const node = dialog.current!;
    node.showModal();
    node.querySelector<HTMLElement>("[data-initial-focus]")?.focus();
    return () => node.close();
  }, []);
  return (
    <dialog
      role="dialog"
      ref={dialog}
      className="overlay"
      aria-modal="true"
      aria-label={title}
      onCancel={(e) => {
        // Keep the dialog mounted if the caller is finishing a busy operation.
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <section className="dialog">
        <div className="row">
          <h2>{title}</h2>
          <button className="bare" aria-label="Close" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </section>
    </dialog>
  );
}
export function Severity({ items }: { items: Finding[] }) {
  let start = 0;
  return (
    <section className="card severity">
      <h3>Findings by severity</h3>
      <div className="distribution">
        <div className="chart">
          <svg viewBox="0 0 150 150" aria-label="Severity distribution">
            <circle
              cx="75"
              cy="75"
              r="64"
              fill="none"
              stroke="var(--border)"
              strokeWidth="11"
            />
            {levels.map((level, i) => {
              const size =
                  (100 * items.filter((f) => f.severity === level).length) /
                  (items.length || 1),
                offset = start;
              start += size;
              return (
                size > 0 && (
                  <circle
                    key={level}
                    cx="75"
                    cy="75"
                    r="64"
                    fill="none"
                    strokeWidth="11"
                    stroke={colors[i]}
                    pathLength="100"
                    strokeDasharray={
                      Math.max(0.1, size - (size === 100 ? 0 : 1.1)) + " 100"
                    }
                    strokeDashoffset={-offset}
                    transform="rotate(-90 75 75)"
                  />
                )
              );
            })}
          </svg>
          <div>
            <b>{items.length}</b>
            <small>Total</small>
          </div>
        </div>
        <div className="legend">
          {levels.map((l, i) => (
            <div key={l}>
              <i style={{ background: colors[i] }} />
              {l}
              <strong>{items.filter((f) => f.severity === l).length}</strong>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
