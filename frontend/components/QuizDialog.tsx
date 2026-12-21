"use client";
// Multiple-choice quiz grounded in the course notes: generate, answer, submit,
// then see the score, the right answers and their explanations.
import { useState } from "react";
import * as api from "@/lib/api";
import { QuizQuestion } from "@/lib/api";
import { Dialog } from "./Dialog";
import { Button, Input, Spinner } from "./ui";
import { IconClipboard, IconLightbulb } from "./icons";

function usable(q: QuizQuestion) {
  return q.question.trim() && q.explanation.trim() && q.options.length === 4
    && new Set(q.options.map((o) => o.trim().toLowerCase())).size === 4
    && Number.isInteger(q.answer_index) && q.answer_index >= 0 && q.answer_index <= 3;
}

export function QuizDialog({ token, kbId, open, onClose }: {
  token: string;
  kbId: number;
  open: boolean;
  onClose: () => void;
}) {
  const [topic, setTopic] = useState("");
  const [n, setN] = useState(5);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [questions, setQuestions] = useState<QuizQuestion[] | null>(null);
  const [answers, setAnswers] = useState<Record<number, number>>({});
  const [submitted, setSubmitted] = useState(false);
  // The topic these questions were generated for. Editing the field afterwards
  // names the next quiz; it must not relabel this attempt in the progress stats.
  const [quizTopic, setQuizTopic] = useState("");
  const [saveState, setSaveState] = useState<"saving" | "saved" | "failed" | null>(null);

  async function generate() {
    if (busy || !topic.trim()) return;
    setBusy(true);
    setQuestions(null);
    setAnswers({});
    setSubmitted(false);
    setSaveState(null);
    setQuizTopic(topic.trim());
    setError(null);
    setNote(null);
    try {
      const r = await api.generateQuiz(token, kbId, topic.trim(), n);
      // Keep every well-formed question; a short set beats discarding the lot.
      const good = r.questions.filter(usable);
      if (!good.length) setError("I couldn't build a quiz from your notes on that topic.");
      else {
        setQuestions(good);
        if (good.length < n) setNote(`Your notes supported ${good.length} of ${n} questions.`);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't generate the quiz");
    } finally {
      setBusy(false);
    }
  }

  const allAnswered = questions ? questions.every((_, i) => answers[i] !== undefined) : false;
  const score = questions ? questions.filter((q, i) => answers[i] === q.answer_index).length : 0;

  function saveAttempt() {
    if (!questions) return;
    setSaveState("saving");
    api.recordQuizAttempt(token, kbId, quizTopic || "General", score, questions.length)
      .then(() => setSaveState("saved"))
      .catch(() => setSaveState("failed"));
  }

  function submitQuiz() {
    setSubmitted(true);
    saveAttempt();
  }

  function optionClass(qi: number, oi: number, q: QuizQuestion) {
    if (!submitted) {
      return answers[qi] === oi
        ? "border-foreground bg-(--soft) text-foreground"
        : "border-(--hairline) hover:border-(--primary-3)";
    }
    if (oi === q.answer_index) return "border-(--mark) bg-(--mark)/20 text-foreground";
    if (answers[qi] === oi) return "border-(--pen)/40 bg-(--pen)/10 text-pen";
    return "border-(--hairline) opacity-60";
  }

  return (
    <Dialog open={open} onClose={onClose} title="Quiz" wide
      icon={<IconClipboard size={17} className="text-(--primary-2)" />}
      footer={questions && (submitted ? (
        <>
          <div className="min-w-0">
            <p className="text-sm font-semibold text-foreground">Score: {score} / {questions.length}</p>
            <p role="status" className="text-xs text-(--primary-3)">
              {saveState === "saving" && "Saving to your progress…"}
              {saveState === "saved" && "Saved to your progress."}
              {saveState === "failed" && (
                <>
                  Couldn&apos;t save this score.{" "}
                  <button type="button" className="underline underline-offset-2 hover:text-foreground" onClick={saveAttempt}>
                    Save again
                  </button>
                </>
              )}
            </p>
          </div>
          <Button variant="secondary" onClick={() => { setSubmitted(false); setAnswers({}); setSaveState(null); }}>Retry</Button>
        </>
      ) : (
        <>
          <p className="text-xs text-(--primary-3)">{Object.keys(answers).length} / {questions.length} answered</p>
          <Button onClick={submitQuiz} disabled={!allAnswered}>Submit</Button>
        </>
      ))}>
      <div className="space-y-3 px-5 py-4">
        <div className="flex flex-wrap gap-2 sm:flex-nowrap">
          <Input data-autofocus placeholder="Topic, e.g. binary search trees" aria-label="Topic" disabled={busy}
            maxLength={500} value={topic} onChange={(e) => setTopic(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && generate()} />
          <Input type="number" min={1} max={15} aria-label="Question count" disabled={busy} value={n}
            onChange={(e) => setN(Math.max(1, Math.min(15, Math.floor(Number(e.target.value)) || 1)))}
            className="w-20" />
          <Button onClick={generate} disabled={busy || !topic.trim()} className="w-28">
            {busy ? <Spinner /> : questions ? "New quiz" : "Start"}
          </Button>
        </div>
        {error && <p role="alert" className="pen-note rounded-r-md px-3 py-2 text-sm">{error}</p>}
        {note && <p className="text-xs text-(--primary-3)">{note}</p>}
      </div>

      {questions && (
        <div className="scroll-thin flex-1 space-y-5 overflow-y-auto border-t border-(--hairline) px-5 py-4">
          {questions.map((q, qi) => (
            <fieldset key={qi} className="msg-in" style={{ animationDelay: `${Math.min(qi, 6) * 50}ms` }}>
              <legend className="mb-2 text-sm font-medium text-foreground">{qi + 1}. {q.question}</legend>
              <div className="space-y-1.5">
                {q.options.map((opt, oi) => (
                  <button key={oi} disabled={submitted} aria-pressed={answers[qi] === oi}
                    onClick={() => setAnswers((a) => ({ ...a, [qi]: oi }))}
                    className={`flex w-full cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 text-left text-sm transition-colors disabled:cursor-default ${optionClass(qi, oi, q)}`}>
                    <span className="grid h-5 w-5 shrink-0 place-items-center rounded-full border border-current font-mono text-[11px]">
                      {String.fromCharCode(65 + oi)}
                    </span>
                    {opt}
                  </button>
                ))}
              </div>
              {submitted && q.explanation && (
                <p className="msg-in mt-1.5 flex items-start gap-1.5 text-xs text-(--primary-3)">
                  <IconLightbulb size={14} className="mt-0.5 shrink-0" /> {q.explanation}
                </p>
              )}
            </fieldset>
          ))}
        </div>
      )}
    </Dialog>
  );
}
