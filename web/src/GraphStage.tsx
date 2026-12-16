import { useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Maximize,
  Minus,
  Plus,
  type LucideIcon,
} from "lucide-react";
import "./graphs.css";

export type Dot = {
  id: string;
  title: string;
  caption: string;
  icon: LucideIcon;
  color: string;
  count?: number;
  urgent?: boolean;
  live?: boolean;
  faint?: boolean;
};
export type Wire = { source: string; target: string };
type Point = { x: number; y: number };
const W = 184,
  H = 68,
  X = 252,
  Y = 110,
  P = 36;

// Files and task dependencies share the same pan, zoom and keyboard behavior.
// The layout uses real buttons, so every node can be reached without a mouse.
function layout(groups: string[][], singles: string[], vertical: boolean) {
  const positions = new Map<string, Point>();
  const breadth = Math.max(1, ...groups.map((g) => g.length));
  const across = vertical ? breadth : groups.length,
    down = vertical ? groups.length : breadth;
  const cols = Math.max(across, Math.min(singles.length, vertical ? 1 : 3), 1);
  const width = W + X * (cols - 1) + 2 * P;
  const mainHeight = groups.length ? (down - 1) * Y + H : 0;
  const perRow = Math.min(cols, vertical ? 1 : 4);
  const height =
    mainHeight +
    2 * P +
    (singles.length
      ? (mainHeight ? Y - H : 0) +
        (Math.ceil(singles.length / perRow) - 1) * Y +
        H
      : 0);
  groups.forEach((g, i) =>
    g.forEach((id, j) => {
      const offset = j - (g.length - 1) / 2;
      positions.set(id, {
        x: width / 2 + (vertical ? offset : i - (groups.length - 1) / 2) * X,
        y: P + H / 2 + (vertical ? i : offset + (breadth - 1) / 2) * Y,
      });
    }),
  );
  singles.forEach((id, i) => {
    const row = Math.floor(i / perRow),
      n = Math.min(perRow, singles.length - row * perRow);
    positions.set(id, {
      x: width / 2 + ((i % perRow) - (n - 1) / 2) * X,
      y: P + H / 2 + (mainHeight ? mainHeight + Y - H : 0) + row * Y,
    });
  });
  return { positions, width, height };
}

function connector(a: Point, b: Point, vertical: boolean) {
  const [x, y, u, v, w, h] = vertical
    ? [a.y, a.x, b.y, b.x, H, W]
    : [a.x, a.y, b.x, b.y, W, H];
  const p = (i: number, j: number) => (vertical ? j + "," + i : i + "," + j);
  const s = x + w / 2,
    e = u - w / 2;
  if (e > s && e - s < 100) {
    const m = (s + e) / 2;
    return "M" + p(s, y) + " C" + p(m, y) + " " + p(m, v) + " " + p(e - 5, v);
  }
  // Route long links and return edges through the spaces between rows.
  if (x === u) {
    const side = y < v ? 1 : -1;
    return (
      "M" +
      p(x + (side * w) / 2, y) +
      " C" +
      p(x + side * (w / 2 + 36), y) +
      " " +
      p(x + side * (w / 2 + 36), v) +
      " " +
      p(x + side * (w / 2 + 5), v)
    );
  }
  const direction = e > s ? 1 : -1,
    src = x + (direction * w) / 2,
    dst = u - direction * (w / 2 + 5);
  const lane = Math.min(y, v) - h / 2 - 15;
  return (
    "M" +
    p(src, y) +
    " Q" +
    p(src + direction * 18, y) +
    " " +
    p(src + direction * 18, y - 18) +
    " L" +
    p(src + direction * 18, lane + 10) +
    " Q" +
    p(src + direction * 18, lane) +
    " " +
    p(src + direction * 29, lane) +
    " L" +
    p(dst - direction * 26, lane) +
    " Q" +
    p(dst - direction * 15, lane) +
    " " +
    p(dst - direction * 15, lane + 10) +
    " L" +
    p(dst - direction * 15, v - 15) +
    " Q" +
    p(dst - direction * 15, v) +
    " " +
    p(dst, v)
  );
}
export function GraphStage({
  groups,
  singles = [],
  dots,
  links,
  selected,
  choose,
  label,
  trace = false,
}: {
  groups: string[][];
  singles?: string[];
  dots: Dot[];
  links: Wire[];
  selected: string;
  choose: (id: string) => void;
  label: string;
  trace?: boolean;
}) {
  const id = useId().replaceAll(":", ""),
    view = useRef<HTMLDivElement>(null);
  const [size, resize] = useState({ w: 760, h: 330 }),
    [zoom, setZoom] = useState<number | "fit">(),
    [hover, setHover] = useState("");
  const drag = useRef<{
    x: number;
    y: number;
    left: number;
    top: number;
  } | null>(null);
  const [still] = useState(() => {
    try {
      return localStorage.getItem("cybershell.still") === "true";
    } catch {
      return false;
    }
  });
  useLayoutEffect(() => {
    const area = view.current!;
    const measure = () => resize({ w: area.clientWidth, h: area.clientHeight });
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(area);
    return () => observer.disconnect();
  }, []);
  const vertical = size.w < 552;
  const key = JSON.stringify([groups, singles]);
  const { positions, width, height } = useMemo(
    () => layout(groups, singles, vertical),
    [key, vertical],
  );
  const fit = Math.min(1.06, size.w / width, size.h / height);
  const scale = zoom === "fit" ? fit : (zoom ?? Math.max(0.8, fit));
  const order = Array.from(positions.keys());
  const cursor = order.indexOf(selected);
  const overflow = width * scale > size.w + 1 || height * scale > size.h + 1;
  const padX = Math.max(0, (size.w - width * scale) / 2),
    padY = Math.max(0, (size.h - height * scale) / 2);
  const focus = hover || selected;
  const hot = new Set(dots.filter((d) => d.live).map((d) => d.id));
  useLayoutEffect(() => {
    const box = view.current,
      point = positions.get(selected);
    if (!box || !point) return;
    box.scrollTo({
      left: padX + point.x * scale - box.clientWidth / 2,
      top: padY + point.y * scale - box.clientHeight / 2,
    });
  }, [selected, positions, scale, padX, padY]);
  return (
    <div
      className={
        "viz-stage" +
        (still ? " viz-still" : "") +
        (dots.length > 4 || overflow ? " viz-wide" : "")
      }
    >
      <div
        className="viz-viewport"
        ref={view}
        role="group"
        aria-label={label}
        onPointerDown={(e) => {
          if (
            e.button !== 0 ||
            e.pointerType !== "mouse" ||
            (e.target as HTMLElement).closest("button")
          )
            return;
          const box = e.currentTarget;
          box.setPointerCapture(e.pointerId);
          drag.current = {
            x: e.clientX,
            y: e.clientY,
            left: box.scrollLeft,
            top: box.scrollTop,
          };
        }}
        onLostPointerCapture={() => (drag.current = null)}
        onPointerMove={(e) => {
          const d = drag.current;
          if (d)
            e.currentTarget.scrollTo(
              d.left + d.x - e.clientX,
              d.top + d.y - e.clientY,
            );
        }}
      >
        <div
          className="viz-space"
          style={{
            width: Math.ceil(width * scale + padX * 2),
            height: Math.ceil(height * scale + padY * 2),
          }}
        >
          <div
            className="viz-surface"
            style={{
              width,
              height,
              transform:
                "translate(" + padX + "px," + padY + "px) scale(" + scale + ")",
            }}
          >
            <svg
              className="viz-wires"
              width={width}
              height={height}
              aria-hidden="true"
            >
              <defs>
                {["soft", "in", "out", "live"].map((kind) => (
                  <marker
                    key={kind}
                    id={id + kind}
                    viewBox="0 0 10 10"
                    refX="8"
                    refY="5"
                    markerUnits="userSpaceOnUse"
                    markerWidth="8"
                    markerHeight="8"
                    orient="auto-start-reverse"
                  >
                    <path
                      d="M0 0 10 5 0 10 2.3 5Z"
                      className={"arrow " + kind}
                    />
                  </marker>
                ))}
              </defs>
              {links.map(({ source, target }) => {
                const a = positions.get(source),
                  b = positions.get(target);
                if (!a || !b) return null;
                const kind = hot.has(target)
                  ? "live"
                  : target === focus
                    ? "in"
                    : source === focus || trace
                      ? "out"
                      : "soft";
                const d = connector(a, b, vertical);
                return (
                  <g key={source + "|" + target} className={kind}>
                    <path
                      className="wire"
                      d={d}
                      markerEnd={"url(#" + id + kind + ")"}
                    />
                    {kind !== "soft" && <path className="wire glint" d={d} />}
                  </g>
                );
              })}
            </svg>
            {dots.map((d) => {
              const pos = positions.get(d.id);
              if (!pos) return null;
              const Glyph = d.icon;
              return (
                <button
                  type="button"
                  key={d.id}
                  className={
                    "viz-dot" +
                    (d.live ? " energized" : "") +
                    (d.faint ? " dimmed" : "")
                  }
                  title={d.id + " · " + d.caption}
                  aria-label={
                    d.id +
                    " · " +
                    d.caption +
                    (d.count ? " · " + d.count + " findings" : "")
                  }
                  aria-pressed={selected === d.id}
                  style={
                    {
                      left: pos.x - W / 2,
                      top: pos.y - H / 2,
                      width: W,
                      height: H,
                      "--node-color": "var(--" + d.color + ")",
                    } as React.CSSProperties
                  }
                  onClick={() => choose(d.id)}
                  onPointerEnter={(e) => {
                    if (e.pointerType === "mouse") setHover(d.id);
                  }}
                  onPointerLeave={() => setHover("")}
                  onFocus={(e) => {
                    if (e.target.matches(":focus-visible")) {
                      setHover(d.id);
                      e.target.scrollIntoView({
                        block: "nearest",
                        inline: "nearest",
                      });
                    }
                  }}
                  onBlur={() => setHover("")}
                >
                  <span className="viz-icon">
                    <Glyph />
                  </span>
                  <span className="viz-caption">
                    <strong>{d.title}</strong>
                    <small>{d.caption}</small>
                  </span>
                  {!!d.count && (
                    <span
                      className={"viz-count" + (d.urgent ? " urgent" : "")}
                      aria-hidden="true"
                    >
                      {d.count}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>
      </div>
      {overflow && (
        <div className="viz-zoom viz-nav">
          <button
            aria-label="Previous node"
            disabled={cursor <= 0}
            onClick={() => choose(order[cursor - 1])}
          >
            <ChevronLeft />
          </button>
          <span>
            {cursor + 1} / {order.length}
          </span>
          <button
            aria-label="Next node"
            disabled={cursor >= order.length - 1}
            onClick={() => choose(order[cursor + 1])}
          >
            <ChevronRight />
          </button>
        </div>
      )}
      <div className="viz-zoom">
        <button
          aria-label="Zoom out"
          title="Zoom out"
          disabled={scale <= 0.38}
          onClick={() => setZoom(Math.max(0.38, scale / 1.22))}
        >
          <Minus />
        </button>
        <button
          aria-label="Fit graph"
          title={zoom === "fit" ? "Restore zoom" : "Fit graph"}
          aria-pressed={zoom === "fit"}
          onClick={() => setZoom(zoom === "fit" ? undefined : "fit")}
        >
          <Maximize />
        </button>
        <button
          aria-label="Zoom in"
          title="Zoom in"
          disabled={scale >= 1.7}
          onClick={() => setZoom(Math.min(1.7, Math.max(0.48, scale * 1.22)))}
        >
          <Plus />
        </button>
      </div>
    </div>
  );
}
