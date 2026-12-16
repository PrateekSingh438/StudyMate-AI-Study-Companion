"use client";
// "Key topics" — cross-document study insights. Ranks the highest-yield topics
// across all of a KB's notes + exam papers: how important each is, how often it's
// tested in the exams, and whether it's covered in the notes.
import { useEffect, useState } from "react";
import { useEscapeKey } from "@/lib/hooks";
import * as api from "@/lib/api";
import { StudyTopic } from "@/lib/api";
import { Spinner } from "./ui";
import { IconTarget, IconX } from "./icons";

const IMP_STYLE: Record<string, string> = {
  high: "bg-(--pen)/10 text-pen  ",
  medium: "bg-(--soft) text-(--primary-2) ",
  low: "bg-(--soft) text-(--primary-2)  ",
};

type DialogProps = { token: string; kbId: number; open: boolean; onClose: () => void };

export function StudyInsightsDialog(props: DialogProps) {
  return props.open ? <DialogContent key={props.kbId} {...props} /> : null;
}

function DialogContent({ token, kbId, onClose }: DialogProps) {
  const [loading, setLoading] = useState(true);
  const [hasDocs, setHasDocs] = useState(true);
  const [topics, setTopics] = useState<StudyTopic[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getStudyInsights(token, kbId)
      .then((r) => {
        setHasDocs(r.has_docs);
        setTopics(r.topics);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to analyze"))
      .finally(() => setLoading(false));
  }, [token, kbId]);

  useEscapeKey(true, onClose);

  return (
    <div className="fade-in fixed inset-0 z-40 grid place-items-center bg-black/50 p-4 backdrop-blur-sm" onClick={onClose}>
      <div
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label="Key topics"
        className="dialog-in flex max-h-[85vh] w-full max-w-lg flex-col rounded-lg border border-(--hairline) bg-surface shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-(--hairline) px-5 py-4 ">
          <div>
            <h2 className="flex items-center gap-2 font-display text-base font-semibold text-foreground ">
              <IconTarget size={18} className="text-[var(--primary)]" /> Key topics
            </h2>
            <p className="text-xs text-(--primary-3) ">
              Highest-yield topics across your notes &amp; exams — what to study first
            </p>
          </div>
          <button onClick={onClose} title="Close" className="grid h-8 w-8 place-items-center rounded text-(--primary-3) hover:bg-(--soft) ">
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
          ) : !hasDocs ? (
            <p className="py-8 text-center text-sm text-(--primary-3) ">
              Upload some notes and exam papers first, then come back to see your key topics.
            </p>
          ) : topics.length === 0 ? (
            <p className="py-8 text-center text-sm text-(--primary-3) ">
              Couldn&apos;t extract topics from your material.
            </p>
          ) : (
            <ol className="space-y-3">
              {topics.map((t, i) => (
                <li key={i} className="rounded-lg border border-(--hairline) p-3 ">
                  <div className="mb-1 flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium text-foreground ">{t.topic}</span>
                    <span className={`rounded-full px-2 py-0.5 text-xs font-semibold capitalize ${IMP_STYLE[t.importance]}`}>
                      {t.importance} yield
                    </span>
                    {t.exam_frequency > 0 && (
                      <span className="rounded-full bg-(--soft) px-2 py-0.5 text-xs font-semibold text-(--primary-2) ">
                        tested {t.exam_frequency}×
                      </span>
                    )}
                    <span className="text-xs text-(--primary-3)">
                      {t.in_notes ? "• in notes" : "• not in notes"}
                    </span>
                  </div>
                  {t.example && <p className="text-xs italic text-(--primary-3) ">{t.example}</p>}
                </li>
              ))}
            </ol>
          )}
        </div>
      </div>
    </div>
  );
}
