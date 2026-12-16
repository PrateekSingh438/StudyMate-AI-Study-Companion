"use client";
// The backend runs on a free tier that sleeps when idle; the first request after
// a nap can take ~30–60s to wake (plus model load). This pings /health on load
// and, only if the server is slow to answer, shows a non-blocking banner so the
// app doesn't look broken while it boots. It keeps retrying until the server is up.
//
// While waiting, the banner narrates the cold start stage by stage — a captive
// audience gets the honest story of what's warming up, not a static apology.
import { useEffect, useState } from "react";
import { health } from "@/lib/api";

const STAGES = [
  "contacting the server",
  "cold start: booting the api container",
  "loading the embedding model",
  "warming the vector index",
  "almost there — the first token is the slowest",
];

export function ServerWaking() {
  const [waking, setWaking] = useState(false);
  const [stage, setStage] = useState(0);

  useEffect(() => {
    let cancelled = false;
    // Only reveal the banner if the first ping doesn't return promptly.
    const slowTimer = setTimeout(() => {
      if (!cancelled) setWaking(true);
    }, 2500);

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
      if (!cancelled) {
        setWaking(false);
        setStage(0);
      }
    })();

    return () => {
      cancelled = true;
      clearTimeout(slowTimer);
    };
  }, []);

  // Advance the narrative while waking; the last stage holds until health passes.
  useEffect(() => {
    if (!waking) return;
    const t = setInterval(() => setStage((s) => Math.min(s + 1, STAGES.length - 1)), 7000);
    return () => clearInterval(t);
  }, [waking]);

  if (!waking) return null;
  return (
    <div className="fixed inset-x-0 top-0 z-50 border-b border-(--hairline) bg-surface px-4 py-2">
      <div className="mx-auto flex max-w-3xl items-center gap-3">
        <span className="h-2 w-2 shrink-0 animate-pulse rounded-full bg-mark" aria-hidden="true" />
        <p className="min-w-0 truncate font-mono text-xs text-(--primary-2)">
          <span className="text-(--primary-3)">
            {stage + 1}/{STAGES.length}
          </span>{" "}
          · {STAGES[stage]}
          <span className="hidden text-(--primary-3) sm:inline"> — the free tier sleeps between sessions</span>
        </p>
      </div>
      {/* Marker progress: grows by transform only, no layout work. */}
      <div className="absolute inset-x-0 bottom-0 h-0.5 bg-(--soft)" aria-hidden="true">
        <div
          className="h-full origin-left bg-mark transition-transform duration-700 ease-out"
          style={{ transform: `scaleX(${(stage + 1) / STAGES.length})` }}
        />
      </div>
    </div>
  );
}
