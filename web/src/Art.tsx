import { useEffect, useRef, useState } from "react";
import { Pause, Play } from "lucide-react";
import { renderer } from "./particles";

function stillMode() {
  try {
    return localStorage.getItem("cybershell.still") === "true";
  } catch {
    return false;
  }
}
export function Art({ subject }: { subject: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const choice = useRef(subject);
  const [paused, pause] = useState(stillMode);
  const [reduced, reduce] = useState(
    () => matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  const [fallback, setFallback] = useState(false);
  const [generation, reset] = useState(0);

  useEffect(() => {
    choice.current = subject;
  }, [subject]);
  useEffect(() => {
    const query = matchMedia("(prefers-reduced-motion: reduce)");
    const refresh = () => reduce(query.matches);
    query.addEventListener("change", refresh);
    return () => query.removeEventListener("change", refresh);
  }, []);
  useEffect(() => {
    try {
      localStorage.setItem("cybershell.still", String(paused));
    } catch {
      /* optional preference */
    }
  }, [paused]);

  useEffect(() => {
    const element = canvas.current!,
      parent = element.parentElement!;
    if (reduced || paused) return;
    const view = renderer(element);
    setFallback(!view);
    if (!view) return;
    let visible = true,
      frame = 0,
      last = 0,
      alpha = 0,
      beta = 0,
      x = 0,
      y = 0;
    function paint(now: number) {
      if (document.hidden || !visible) return;
      frame = requestAnimationFrame(paint);
      // Cap at 30 frames per second even on high-refresh displays.
      if (now - last < 32) return;
      const dt = last ? Math.min((now - last) / 1000, 0.06) : 0;
      last = now;
      alpha += (x - alpha) * 0.12;
      beta += (y - beta) * 0.12;
      view!.paint(dt, choice.current, false, alpha, beta);
    }
    function update() {
      cancelAnimationFrame(frame);
      last = 0;
      if (!visible || document.hidden) return;
      frame = requestAnimationFrame(paint);
    }
    function resize() {
      if (element.clientWidth && element.clientHeight) {
        view!.resize();
        update();
      }
    }
    function onMove(e: PointerEvent) {
      if (e.pointerType !== "mouse") return;
      const r = element.getBoundingClientRect();
      x = ((e.clientX - r.left) / r.width - 0.5) * 0.45;
      y = ((e.clientY - r.top) / r.height - 0.5) * 0.27;
    }
    function center() {
      x = y = 0;
    }
    function lost(e: Event) {
      e.preventDefault();
      visible = false;
      cancelAnimationFrame(frame);
      setFallback(true);
    }
    function restore() {
      reset((n) => n + 1);
    }
    const size = new ResizeObserver(resize);
    const observer = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      update();
    });
    observer.observe(element);
    size.observe(element);
    document.addEventListener("visibilitychange", update);
    element.addEventListener("webglcontextlost", lost);
    element.addEventListener("webglcontextrestored", restore);
    parent.addEventListener("pointermove", onMove);
    parent.addEventListener("pointerleave", center);
    resize();
    return () => {
      cancelAnimationFrame(frame);
      size.disconnect();
      observer.disconnect();
      document.removeEventListener("visibilitychange", update);
      element.removeEventListener("webglcontextlost", lost);
      element.removeEventListener("webglcontextrestored", restore);
      parent.removeEventListener("pointermove", onMove);
      parent.removeEventListener("pointerleave", center);
      view.dispose();
    };
  }, [generation, reduced, paused]);

  return (
    <div className="art-stage">
      <canvas
        aria-hidden="true"
        hidden={fallback || paused || reduced}
        ref={canvas}
      />
      {(fallback || paused || reduced) && (
        <img className="still-shield" alt="" src="/shield.webp" />
      )}
      {!fallback && !reduced && (
        <button
          className="motion bare"
          title={paused ? "Play animation" : "Pause animation"}
          aria-label={paused ? "Play animation" : "Pause animation"}
          onClick={() => pause((v) => !v)}
        >
          {paused ? <Play /> : <Pause />}
        </button>
      )}
    </div>
  );
}
