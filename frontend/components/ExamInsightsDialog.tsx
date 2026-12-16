"use client";
// Exam insights: shows the highest-yield topics mined from the KB's uploaded exam
// papers, as a ranked list with relative-frequency bars and an example question.
import { useEffect, useState } from "react";
import { useEscapeKey } from "@/lib/hooks";
import * as api from "@/lib/api";
import { ExamTopic } from "@/lib/api";
import { Spinner } from "./ui";
import { IconChart, IconX } from "./icons";

type DialogProps = { token: string; kbId: number; open: boolean; onClose: () => void };

export function ExamInsightsDialog(props: DialogProps) {
  return props.open ? <DialogContent key={props.kbId} {...props} /> : null;
}

function DialogContent({ token, kbId, onClose }: DialogProps) {
  const [loading, setLoading] = useState(true);
  const [hasExams, setHasExams] = useState(true);
  const [topics, setTopics] = useState<ExamTopic[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getExamAnalysis(token, kbId)
      .then((r) => {
        setHasExams(r.has_exams);
        setTopics(r.topics);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to analyze"))
      .finally(() => setLoading(false));
  }, [token, kbId]);

  useEscapeKey(true, onClose);

  const maxCount = topics.reduce((m, t) => Math.max(m, t.count), 1);

  return (
    <div className="fade-in fixed inset-0 z-40 grid place-items-center bg-black/50 p-4 backdrop-blur-sm" onClick={onClose}>
      <div
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label="Exam insights"
        className="dialog-in flex max-h-[85vh] w-full max-w-lg flex-col rounded-lg border border-(--hairline) bg-surface shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-(--hairline) px-5 py-4 ">
          <div>
            <h2 className="flex items-center gap-2 font-display text-base font-semibold text-foreground ">
              <IconChart size={18} className="text-[var(--primary)]" /> Exam insights
            </h2>
            <p className="text-xs text-(--primary-3) ">Most frequently tested topics in your uploaded papers</p>
          </div>
          <button onClick={onClose} title="Close" className="grid h-8 w-8 place-items-center rounded text-(--primary-3) hover:bg-(--soft) hover:text-foreground ">
            <IconX size={16} />
          </button>
        </div>

        <div className="scroll-thin flex-1 overflow-y-auto px-5 py-4">
          {loading ? (
            <div className="grid place-items-center py-12">
              <Spinner />
            </div>
          ) : error ? (
            <p className="rounded-lg bg-(--pen)/10 px-3 py-2 text-sm text-pen ring-1 ring-inset ring-(--pen)/25 ">{error}</p>
          ) : !hasExams ? (
            <p className="py-8 text-center text-sm text-(--primary-3)">
              No exam papers yet. Upload PDFs with the <span className="font-medium">exam</span> type to see which
              topics come up most.
            </p>
          ) : topics.length === 0 ? (
            <p className="py-8 text-center text-sm text-(--primary-3)">Couldn&apos;t extract topics from your exams.</p>
          ) : (
            <ol className="space-y-3">
              {topics.map((t, i) => (
                <li key={i}>
                  <div className="mb-1 flex items-center justify-between">
                    <span className="text-sm font-medium text-foreground ">{t.topic}</span>
                    <span className="rounded-full bg-(--soft) px-2 py-0.5 text-xs font-semibold text-(--primary-2) ">
                      {t.count}×
                    </span>
                  </div>
                  <div className="h-2 w-full rounded-full bg-(--soft) ">
                    <div
                      className="h-2 rounded-full bg-(--soft)0"
                      style={{ width: `${Math.max(8, (t.count / maxCount) * 100)}%` }}
                    />
                  </div>
                  {t.example && <p className="mt-1 text-xs italic text-(--primary-3)">e.g. {t.example}</p>}
                </li>
              ))}
            </ol>
          )}
        </div>
      </div>
    </div>
  );
}
