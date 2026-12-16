import { useEffect, useRef, useState } from "react";

// Reconnect with read-only requests. A lost response to an action might
// mean it already completed, so never replay a POST.
export function useServer(refresh: () => Promise<void>, loaded: boolean) {
  const [offline, setOffline] = useState(false);
  const retry = useRef<() => void>(() => {});
  const update = useRef(refresh);
  update.current = refresh;
  useEffect(() => {
    if (!loaded) return;
    let disposed = false,
      disconnected = false,
      checking = false;
    const check = async () => {
      if (checking || document.hidden || disposed) return;
      checking = true;
      try {
        const response = await fetch("/api/health", {
          cache: "no-store",
          signal: AbortSignal.timeout(4500),
        });
        const body = await response.json();
        if (
          !response.ok ||
          body.service !== "CyberShell" ||
          body.status !== "ready"
        )
          throw new Error();
        if (disposed) return;
        if (disconnected) await update.current();
        disconnected = false;
      } catch {
        disconnected = true;
      } finally {
        checking = false;
        if (!disposed) setOffline(disconnected);
      }
    };
    retry.current = check;
    const timer = window.setInterval(check, 15000);
    window.addEventListener("focus", check);
    document.addEventListener("visibilitychange", check);
    return () => {
      disposed = true;
      window.clearInterval(timer);
      window.removeEventListener("focus", check);
      document.removeEventListener("visibilitychange", check);
    };
  }, [loaded]);
  return { offline, retry: () => retry.current() };
}
