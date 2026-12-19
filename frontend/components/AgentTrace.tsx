"use client";
// Live view of the agent loop while an answer is produced. The marker slides to
// the step the run is on, rules fill in behind it, and a failed check sends it
// back from Check to Write. The label underneath is the live region.
import { motion, useReducedMotion } from "framer-motion";
import { Progress, Step } from "@/lib/api";
import { EASE } from "./Dialog";

const STEPS: { id: Step; label: string }[] = [
  { id: "search", label: "Search" },
  { id: "sources", label: "Sources" },
  { id: "write", label: "Write" },
  { id: "check", label: "Check" },
];

export function AgentTrace({ progress, id }: { progress: Progress; id: string }) {
  const reduced = useReducedMotion();
  const at = STEPS.findIndex((s) => s.id === progress.step);
  const slide = reduced ? { duration: 0 } : { type: "spring" as const, stiffness: 420, damping: 34 };

  return (
    <div className="space-y-2">
      <ol className="flex items-center font-mono text-[10.5px] font-medium uppercase tracking-[0.08em]" aria-hidden>
        {STEPS.map((s, i) => {
          const passed = i < at, active = i === at;
          return (
            <li key={s.id} className="flex items-center">
              {i > 0 && (
                <span className="relative mx-1 h-px w-3 overflow-hidden bg-(--hairline) sm:w-6">
                  <motion.span className="absolute inset-0 origin-left bg-foreground/50"
                    initial={false} animate={{ scaleX: i <= at ? 1 : 0 }}
                    transition={reduced ? { duration: 0 } : { duration: 0.35, ease: EASE }} />
                </span>
              )}
              <span className={`relative rounded px-1.5 py-0.5 transition-colors duration-300 ${
                active ? "text-mark-ink" : passed ? "text-foreground" : "text-(--primary-3)"}`}>
                {active && (
                  <motion.span layoutId={`trace-${id}`} transition={slide}
                    className="absolute inset-0 rounded bg-mark" />
                )}
                <span className="relative">{s.label}</span>
              </span>
              {s.id === "check" && progress.revisions > 0 && (
                <motion.span initial={reduced ? false : { opacity: 0, x: -4 }} animate={{ opacity: 1, x: 0 }}
                  className="ml-1.5 text-pen" title="The check sent the answer back to be rewritten">
                  ↺{progress.revisions > 1 ? progress.revisions : ""}
                </motion.span>
              )}
            </li>
          );
        })}
      </ol>
      <p role="status" aria-live="polite" className="flex items-center gap-2 text-xs text-(--primary-2)">
        <span className="relative grid h-2 w-2 place-items-center">
          <span className="absolute h-2 w-2 rounded-full bg-mark motion-safe:animate-ping" />
          <span className="relative h-1.5 w-1.5 rounded-full bg-foreground/70" />
        </span>
        <span>{progress.label}</span>
      </p>
    </div>
  );
}
