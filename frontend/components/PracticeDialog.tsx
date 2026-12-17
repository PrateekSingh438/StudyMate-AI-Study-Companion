"use client";
// Modal dialog to generate practice questions for a topic. Calls /practice and
// shows the grounded question/answer list returned by the model.
import { useState } from "react";
import { useEscapeKey } from "@/lib/hooks";
import * as api from "@/lib/api";
import { Button, Input, Spinner } from "./ui";
import { IconSparkles, IconX } from "./icons";

export function PracticeDialog({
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
  const [topic, setTopic] = useState("");
  const [n, setN] = useState(5);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEscapeKey(open, onClose);

  if (!open) return null;

  async function generate() {
    if (busy) return;
    if (!topic.trim()) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const r = await api.generatePractice(token, kbId, topic.trim(), n);
      if (!r.questions.trim()) throw new Error("No supported questions were found.");
      setResult(r.questions);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to generate");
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
        aria-label="Practice questions"
        className="dialog-in flex max-h-[85vh] w-full max-w-lg flex-col rounded-lg border border-(--hairline) bg-surface shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-(--hairline) px-5 py-4 ">
          <h2 className="flex items-center gap-2 font-display text-base font-semibold text-foreground ">
            <IconSparkles size={18} className="text-[var(--primary)]" /> Generate practice questions
          </h2>
          <button onClick={onClose} title="Close" className="grid h-8 w-8 place-items-center rounded text-(--primary-3) hover:bg-(--soft) hover:text-foreground ">
            <IconX size={16} />
          </button>
        </div>

        <div className="space-y-3 px-5 py-4">
          <div className="flex gap-3">
            <Input
              placeholder="Topic (e.g. binary search trees)"
              aria-label="Topic" disabled={busy} maxLength={500}
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && generate()}
            />
            <Input
              type="number"
              min={1}
              max={20}
              aria-label="Question count" disabled={busy}
              value={n}
              onChange={(e) => setN(Math.max(1, Math.min(20, Math.floor(Number(e.target.value)) || 1)))}
              className="w-20"
            />
            <Button onClick={generate} disabled={busy || !topic.trim()} className="w-32">
              {busy ? <Spinner className="border-white/40 border-t-white" /> : "Generate"}
            </Button>
          </div>
          {error && <p role="alert" className="rounded-lg bg-(--pen)/10 px-3 py-2 text-sm text-pen ring-1 ring-inset ring-(--pen)/25 ">{error}</p>}
        </div>

        {(busy || result) && (
          <div className="scroll-thin flex-1 overflow-y-auto border-t border-(--hairline) px-5 py-4 ">
            {busy ? (
              <p className="text-sm text-(--primary-3) ">Generating questions from your notes…</p>
            ) : (
              <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed text-foreground ">{result}</pre>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
