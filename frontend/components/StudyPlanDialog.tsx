"use client";
// Day-by-day revision plan from the course's notes and exam papers, with the
// highest-yield topics first.
import { useState } from "react";
import * as api from "@/lib/api";
import { StudyPlanDay } from "@/lib/api";
import { Dialog } from "./Dialog";
import { Button, Input, Spinner } from "./ui";
import { IconCalendar } from "./icons";

const clamp = (v: string, max: number) => Math.max(1, Math.min(max, Math.floor(Number(v)) || 1));

export function StudyPlanDialog({ token, kbId, open, onClose }: {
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

  async function generate() {
    if (busy) return;
    setBusy(true);
    setError(null);
    setPlan(null);
    try {
      const r = await api.generateStudyPlan(token, kbId, days, hours);
      if (!r.has_docs) throw new Error("Upload some notes or exam papers first, then generate a plan.");
      const good = r.days.filter((d) => d.focus.trim() && d.tasks.length);
      if (!good.length) throw new Error("I couldn't build a plan from your material.");
      setOverview(r.overview);
      setPlan(good);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't generate the plan");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onClose={onClose} title="Study plan" wide
      description="Highest-yield topics first, built from your notes and exams."
      icon={<IconCalendar size={17} className="text-(--primary-2)" />}>
      <div className="flex flex-wrap items-end gap-3 px-5 py-4">
        <label className="flex flex-col gap-1 text-xs font-medium text-(--primary-2)">
          Days
          <Input data-autofocus type="number" min={1} max={30} value={days} disabled={busy}
            onChange={(e) => setDays(clamp(e.target.value, 30))} className="w-24" />
        </label>
        <label className="flex flex-col gap-1 text-xs font-medium text-(--primary-2)">
          Hours / day
          <Input type="number" min={1} max={12} value={hours} disabled={busy}
            onChange={(e) => setHours(clamp(e.target.value, 12))} className="w-24" />
        </label>
        <Button onClick={generate} disabled={busy} className="w-36">
          {busy ? <Spinner /> : plan ? "Regenerate" : "Generate plan"}
        </Button>
      </div>
      {error && <p role="alert" className="pen-note mx-5 mb-4 rounded-r-md px-3 py-2 text-sm">{error}</p>}

      {(busy || plan) && (
        <div className="scroll-thin flex-1 overflow-y-auto border-t border-(--hairline) px-5 py-4" aria-busy={busy}>
          {busy ? (
            <div className="space-y-3">
              {[0, 1, 2].map((i) => <div key={i} className="skeleton h-16 w-full" />)}
            </div>
          ) : (
            <>
              {overview && <p className="mb-4 text-sm text-(--primary-2)">{overview}</p>}
              {plan!.length < days && (
                <p className="mb-3 text-xs text-(--primary-3)">Your material filled {plan!.length} of {days} days.</p>
              )}
              <ol className="space-y-3">
                {plan!.map((d, i) => (
                  <li key={d.day} className="msg-in rounded-lg border border-(--hairline) p-3"
                    style={{ animationDelay: `${Math.min(i, 6) * 50}ms` }}>
                    <div className="mb-1 flex items-baseline gap-2">
                      <span className="grid h-6 min-w-6 place-items-center rounded-full bg-(--btn) px-1.5 font-mono text-xs font-semibold text-(--on-btn)">
                        {d.day}
                      </span>
                      <span className="text-sm font-semibold text-foreground">{d.focus}</span>
                    </div>
                    {d.topics.length > 0 && (
                      <div className="mb-2 flex flex-wrap gap-1.5">
                        {d.topics.map((t, j) => (
                          <span key={j} className="rounded bg-(--soft) px-1.5 py-0.5 text-xs text-(--primary-2)">{t}</span>
                        ))}
                      </div>
                    )}
                    <ul className="ml-4 list-disc space-y-0.5 text-sm text-(--primary-2)">
                      {d.tasks.map((t, j) => <li key={j}>{t}</li>)}
                    </ul>
                  </li>
                ))}
              </ol>
            </>
          )}
        </div>
      )}
    </Dialog>
  );
}
