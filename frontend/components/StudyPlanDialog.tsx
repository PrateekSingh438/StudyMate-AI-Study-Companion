"use client";
// Study plan: generate a day-by-day revision schedule from the KB's notes + exams,
// front-loading the highest-yield topics. Shows the plan as a list of day cards.
import { useState } from "react";
import { useEscapeKey } from "@/lib/hooks";
import * as api from "@/lib/api";
import { StudyPlanDay } from "@/lib/api";
import { Button, Input, Spinner } from "./ui";
import { IconCalendar, IconX } from "./icons";

export function StudyPlanDialog({
  token,
  kbId,
  open,
  onClose,
}: {
  token: string;
  kbId: number;
  open: boolean;
  onClose: () => void;
}) {
  const [days, setDays] = useState(7);
  const [hours, setHours] = useState(2);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [overview, setOverview] = useState("");
  const [plan, setPlan] = useState<StudyPlanDay[] | null>(null);

  useEscapeKey(open, onClose);

  if (!open) return null;

  async function generate() {
    if (busy) return;
    setBusy(true);
    setError(null);
    setPlan(null);
    try {
      const r = await api.generateStudyPlan(token, kbId, days, hours);
      if (!r.has_docs) {
        setError("Upload some notes and exam papers first, then generate a plan.");
      } else {
        if (r.days.length !== days || r.days.some((d, i) => d.day !== i + 1 || !d.focus.trim()
          || !d.tasks.length || !d.topics.length)) throw new Error("Incomplete study plan.");
        setOverview(r.overview);
        setPlan(r.days);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to generate plan");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fade-in fixed inset-0 z-40 grid place-items-center bg-black/50 p-4 backdrop-blur-sm" onClick={onClose}>
      <div
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label="Study plan"
        className="dialog-in flex max-h-[88vh] w-full max-w-2xl flex-col rounded-lg border border-(--hairline) bg-surface shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-(--hairline) px-5 py-4 ">
          <h2 className="flex items-center gap-2 font-display text-base font-semibold text-foreground ">
            <IconCalendar size={18} className="text-[var(--primary)]" /> Study plan
          </h2>
          <button onClick={onClose} title="Close" className="grid h-8 w-8 place-items-center rounded text-(--primary-3) hover:bg-(--soft) hover:text-foreground ">
            <IconX size={16} />
          </button>
        </div>

        <div className="flex flex-wrap items-end gap-3 px-5 py-4">
          <label className="flex flex-col gap-1 text-xs font-medium text-(--primary-2) ">
            Days
            <Input
              type="number"
              min={1}
              max={30}
              value={days}
              onChange={(e) => setDays(Math.max(1, Math.min(30, Math.floor(Number(e.target.value)) || 1)))}
              className="w-24"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs font-medium text-(--primary-2) ">
            Hours / day
            <Input
              type="number"
              min={1}
              max={12}
              value={hours}
              onChange={(e) => setHours(Math.max(1, Math.min(12, Math.floor(Number(e.target.value)) || 1)))}
              className="w-24"
            />
          </label>
          <Button onClick={generate} disabled={busy} className="w-36">
            {busy ? <Spinner className="border-white/40 border-t-white" /> : plan ? "Regenerate" : "Generate plan"}
          </Button>
        </div>

        {error && <p role="alert" className="mx-5 mb-3 rounded-lg bg-(--pen)/10 px-3 py-2 text-sm text-pen ring-1 ring-inset ring-(--pen)/25 ">{error}</p>}

        {(busy || plan) && (
          <div className="scroll-thin flex-1 overflow-y-auto border-t border-(--hairline) px-5 py-4 ">
            {busy ? (
              <p className="text-sm text-(--primary-3) ">Building your plan from your material…</p>
            ) : (
              <>
                {overview && <p className="mb-4 text-sm text-(--primary-2) ">{overview}</p>}
                <ol className="space-y-3">
                  {plan!.map((d) => (
                    <li key={d.day} className="rounded-lg border border-(--hairline) p-3 ">
                      <div className="mb-1 flex items-baseline gap-2">
                        <span className="grid h-6 min-w-6 place-items-center rounded-full bg-[var(--btn)] px-1.5 text-xs font-bold text-[var(--on-btn)]">
                          {d.day}
                        </span>
                        <span className="text-sm font-semibold text-foreground ">{d.focus}</span>
                      </div>
                      {d.topics.length > 0 && (
                        <div className="mb-2 flex flex-wrap gap-1.5">
                          {d.topics.map((t, i) => (
                            <span key={i} className="rounded bg-[var(--soft)] px-1.5 py-0.5 text-xs text-[var(--primary)] dark:bg-[var(--soft)] dark:text-[var(--primary)]">
                              {t}
                            </span>
                          ))}
                        </div>
                      )}
                      <ul className="ml-4 list-disc space-y-0.5 text-sm text-(--primary-2) ">
                        {d.tasks.map((t, i) => (
                          <li key={i}>{t}</li>
                        ))}
                      </ul>
                    </li>
                  ))}
                </ol>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
