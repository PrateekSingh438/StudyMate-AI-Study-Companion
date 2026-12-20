"use client";
// The API on Azure scales to zero when nobody has used it for a few minutes, so the
// first request after a quiet spell waits while a container starts: about 10 s
// measured, up to a minute. This pings /health on load and, only if the server is
// slow to answer, shows a non-blocking banner so the app doesn't look broken. It
// keeps retrying until the server is up.
//
// The banner says only what the browser knows: the server hasn't answered yet, and
// for how long. Nothing can report progress before the server is up, so there are
// no stages and no progress bar, just a marker line sweeping to show it's still trying.
import { useEffect, useState } from "react";
import { health } from "@/lib/api";

const SHOW_AFTER_MS = 2500;
const SLOW_AFTER_S = 90;

export function ServerWaking() {
  // Seconds since the first ping, once the banner shows; null while hidden.
  const [elapsed, setElapsed] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    let ticker: ReturnType<typeof setInterval> | undefined;
    const start = Date.now();
    const tick = () => setElapsed(Math.round((Date.now() - start) / 1000));
    // Only reveal the banner if the first ping doesn't return promptly.
    const slowTimer = setTimeout(() => {
      if (cancelled) return;
      tick();
      ticker = setInterval(tick, 1000);
    }, SHOW_AFTER_MS);

    (async () => {
      while (!cancelled) {
        try {
          if (await health()) break;
        } catch {
          /* network/abort — server still waking */
        }
        await new Promise((r) => setTimeout(r, 2000));
      }
      clearTimeout(slowTimer);
      clearInterval(ticker);
      if (!cancelled) setElapsed(null);
    })();

    return () => {
      cancelled = true;
      clearTimeout(slowTimer);
      clearInterval(ticker);
    };
  }, []);

  if (elapsed === null) return null;
  const slow = elapsed >= SLOW_AFTER_S;
  return (
    <div role="status" className="fixed inset-x-0 top-0 z-50 border-b border-(--hairline) bg-surface px-4 py-2">
      <div className="mx-auto flex max-w-3xl items-center gap-3">
        <span className="h-2 w-2 shrink-0 rounded-full bg-mark motion-safe:animate-pulse" aria-hidden="true" />
        <p className="min-w-0 truncate font-mono text-xs text-(--primary-2)">
          {slow ? "Still waking the server" : "Waking the server"}
          <span className="hidden text-(--primary-3) sm:inline">
            {slow ? " — slower than usual. StudyMate keeps trying." : " — it sleeps when nobody’s using it. Usually 10–60 s"}
          </span>
          <span className="text-(--primary-3)" aria-hidden="true">{` · ${elapsed} s`}</span>
        </p>
      </div>
      {/* Shows that it's still trying, not how far along: transform only. */}
      <div className="absolute inset-x-0 bottom-0 h-0.5 overflow-hidden bg-(--soft)" aria-hidden="true">
        <div className="waking-line h-full bg-mark" />
      </div>
    </div>
  );
}
