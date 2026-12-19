"use client";
// Generate practice questions for a topic from the course's own notes.
import { useState } from "react";
import * as api from "@/lib/api";
import { Dialog } from "./Dialog";
import { Button, Input, Spinner } from "./ui";
import { IconSparkles } from "./icons";

export function PracticeDialog({ token, kbId, open, onClose }: {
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

  async function generate() {
    if (busy || !topic.trim()) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const r = await api.generatePractice(token, kbId, topic.trim(), n);
      if (!r.questions.trim()) throw new Error("No supported questions were found.");
      setResult(r.questions);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't generate questions");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onClose={onClose} title="Practice questions"
      description="Written only from this course's notes."
      icon={<IconSparkles size={17} className="text-(--primary-2)" />}>
      <div className="space-y-3 px-5 py-4">
        <div className="flex flex-wrap gap-2 sm:flex-nowrap">
          <Input data-autofocus placeholder="Topic, e.g. binary search trees" aria-label="Topic" disabled={busy}
            maxLength={500} value={topic} onChange={(e) => setTopic(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && generate()} />
          <Input type="number" min={1} max={20} aria-label="Question count" disabled={busy} value={n}
            onChange={(e) => setN(Math.max(1, Math.min(20, Math.floor(Number(e.target.value)) || 1)))}
            className="w-20" />
          <Button onClick={generate} disabled={busy || !topic.trim()} className="w-28">
            {busy ? <Spinner /> : "Generate"}
          </Button>
        </div>
        {error && <p role="alert" className="pen-note rounded-r-md px-3 py-2 text-sm">{error}</p>}
      </div>
      {(busy || result) && (
        <div className="scroll-thin flex-1 overflow-y-auto border-t border-(--hairline) px-5 py-4" aria-busy={busy}>
          {busy ? (
            <div className="space-y-2">
              <div className="skeleton h-4 w-4/5" />
              <div className="skeleton h-4 w-3/5" />
              <div className="skeleton h-4 w-2/3" />
            </div>
          ) : (
            <pre className="msg-in whitespace-pre-wrap font-sans text-sm leading-relaxed text-foreground">{result}</pre>
          )}
        </div>
      )}
    </Dialog>
  );
}
