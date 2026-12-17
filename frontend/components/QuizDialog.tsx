"use client";
// Interactive quiz: enter a topic, generate grounded multiple-choice questions,
// answer them, then submit to see the score, correct answers, and explanations.
import { useState } from "react";
import { useEscapeKey } from "@/lib/hooks";
import * as api from "@/lib/api";
import { QuizQuestion } from "@/lib/api";
import { Button, Input, Spinner } from "./ui";
import { IconClipboard, IconX, IconLightbulb } from "./icons";

export function QuizDialog({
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
  const [error, setError] = useState<string | null>(null);
  const [questions, setQuestions] = useState<QuizQuestion[] | null>(null);
  const [answers, setAnswers] = useState<Record<number, number>>({});
  const [submitted, setSubmitted] = useState(false);

  useEscapeKey(open, onClose);

  if (!open) return null;

  function reset() {
    setQuestions(null);
    setAnswers({});
    setSubmitted(false);
    setError(null);
  }

  async function generate() {
    if (busy) return;
    if (!topic.trim()) return;
    setBusy(true);
    reset();
    try {
      const r = await api.generateQuiz(token, kbId, topic.trim(), n);
      if (r.questions.length !== n || r.questions.some(q => !q.question.trim() || !q.explanation.trim()
        || new Set(q.options.map(o => o.trim().toLowerCase())).size !== 4 || q.options.length !== 4
        || !Number.isInteger(q.answer_index) || q.answer_index < 0 || q.answer_index > 3)) setError("I couldn't build a quiz from your notes on that topic.");
      else setQuestions(r.questions);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to generate quiz");
    } finally {
      setBusy(false);
    }
  }

  const allAnswered = questions ? questions.every((_, i) => answers[i] !== undefined) : false;
  const score = questions ? questions.filter((q, i) => answers[i] === q.answer_index).length : 0;

  function submitQuiz() {
    setSubmitted(true);
    if (questions) {
      // record the attempt for progress stats (best-effort)
      api.recordQuizAttempt(token, kbId, topic.trim() || "General", score, questions.length).catch(() => {});
    }
  }

  function optionClass(qi: number, oi: number, q: QuizQuestion) {
    if (!submitted) {
      return answers[qi] === oi
        ? "border-[var(--hairline)] bg-[var(--soft)] text-[var(--primary)] dark:bg-[var(--soft)] dark:text-[var(--primary)]"
        : "border-(--hairline) hover:border-[var(--hairline)]  ";
    }
    if (oi === q.answer_index) return "border-(--mark)/40 bg-(--mark)/15  ";
    if (answers[qi] === oi) return "border-(--pen)/30 bg-(--pen)/10 text-pen  ";
    return "border-(--hairline) opacity-70  ";
  }

  return (
    <div className="fade-in fixed inset-0 z-40 grid place-items-center bg-black/50 p-4 backdrop-blur-sm" onClick={onClose}>
      <div
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label="Quiz"
        className="dialog-in flex max-h-[88vh] w-full max-w-2xl flex-col rounded-lg border border-(--hairline) bg-surface shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-(--hairline) px-5 py-4 ">
          <h2 className="flex items-center gap-2 font-display text-base font-semibold text-foreground ">
            <IconClipboard size={18} className="text-[var(--primary)]" /> Quiz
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
              max={15}
              aria-label="Question count" disabled={busy}
              value={n}
              onChange={(e) => setN(Math.max(1, Math.min(15, Math.floor(Number(e.target.value)) || 1)))}
              className="w-20"
            />
            <Button onClick={generate} disabled={busy || !topic.trim()} className="w-32">
              {busy ? <Spinner className="border-white/40 border-t-white" /> : questions ? "Regenerate" : "Start"}
            </Button>
          </div>
          {error && <p role="alert" className="rounded-lg bg-(--pen)/10 px-3 py-2 text-sm text-pen ring-1 ring-inset ring-(--pen)/25 ">{error}</p>}
        </div>

        {questions && (
          <div className="scroll-thin flex-1 space-y-5 overflow-y-auto border-t border-(--hairline) px-5 py-4 ">
            {questions.map((q, qi) => (
              <div key={qi}>
                <p className="mb-2 text-sm font-medium text-foreground ">
                  {qi + 1}. {q.question}
                </p>
                <div className="space-y-1.5">
                  {q.options.map((opt, oi) => (
                    <button
                      key={oi}
                      disabled={submitted}
                      onClick={() => setAnswers((a) => ({ ...a, [qi]: oi }))}
                      className={`flex w-full items-center gap-2 rounded-lg border px-3 py-2 text-left text-sm transition-colors ${optionClass(qi, oi, q)}`}
                    >
                      <span className="grid h-5 w-5 shrink-0 place-items-center rounded-full border border-current text-xs">
                        {String.fromCharCode(65 + oi)}
                      </span>
                      {opt}
                    </button>
                  ))}
                </div>
                {submitted && q.explanation && (
                  <p className="mt-1.5 flex items-start gap-1.5 text-xs text-(--primary-3) ">
                    <IconLightbulb size={14} className="mt-0.5 shrink-0 text-(--primary-2)" /> {q.explanation}
                  </p>
                )}
              </div>
            ))}
          </div>
        )}

        {questions && (
          <div className="flex items-center justify-between border-t border-(--hairline) px-5 py-3 ">
            {submitted ? (
              <>
                <p className="text-sm font-semibold text-foreground ">
                  Score: {score} / {questions.length}
                </p>
                <Button variant="secondary" onClick={() => { setSubmitted(false); setAnswers({}); }}>
                  Retry
                </Button>
              </>
            ) : (
              <>
                <p className="text-xs text-(--primary-3)">
                  {Object.keys(answers).length} / {questions.length} answered
                </p>
                <Button onClick={submitQuiz} disabled={!allAnswered}>
                  Submit
                </Button>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
