"use client";
// Key topics across every note and exam paper in the course: how important each
// is, how often the exams test it, and whether the notes cover it.
import { useEffect, useState } from "react";
import * as api from "@/lib/api";
import { StudyTopic } from "@/lib/api";
import { Dialog } from "./Dialog";
import { IconTarget } from "./icons";

const YIELD: Record<string, string> = {
  high: "bg-(--mark)/25 text-foreground",
  medium: "bg-(--soft) text-(--primary-2)",
  low: "bg-(--soft) text-(--primary-3)",
};

type Props = { token: string; kbId: number; open: boolean; onClose: () => void };

export function StudyInsightsDialog({ open, onClose, ...rest }: Props) {
  return (
    <Dialog open={open} onClose={onClose} title="Key topics"
      description="What to study first, across your notes and exams."
      icon={<IconTarget size={17} className="text-(--primary-2)" />}>
      <Content key={rest.kbId} {...rest} />
    </Dialog>
  );
}

function Content({ token, kbId }: { token: string; kbId: number }) {
  const [loading, setLoading] = useState(true);
  const [hasDocs, setHasDocs] = useState(true);
  const [topics, setTopics] = useState<StudyTopic[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.getStudyInsights(token, kbId)
      .then((r) => { setHasDocs(r.has_docs); setTopics(r.topics); })
      .catch((e) => setError(e instanceof Error ? e.message : "Couldn't analyse your material"))
      .finally(() => setLoading(false));
  }, [token, kbId]);

  return (
    <div className="scroll-thin flex-1 overflow-y-auto px-5 py-4" aria-busy={loading}>
      {loading ? (
        <div className="space-y-3">
          {[0, 1, 2, 3].map((i) => <div key={i} className="skeleton h-14 w-full" />)}
        </div>
      ) : error ? (
        <p role="alert" className="pen-note rounded-r-md px-3 py-2 text-sm">{error}</p>
      ) : !hasDocs ? (
        <p className="py-8 text-center text-sm text-(--primary-3)">
          Upload some notes or exam papers first, then come back for your key topics.
        </p>
      ) : topics.length === 0 ? (
        <p className="py-8 text-center text-sm text-(--primary-3)">Couldn&apos;t find key topics in your material.</p>
      ) : (
        <ol className="space-y-2.5">
          {topics.map((t, i) => (
            <li key={i} className="msg-in rounded-lg border border-(--hairline) p-3"
              style={{ animationDelay: `${Math.min(i, 8) * 40}ms` }}>
              <div className="mb-1 flex flex-wrap items-center gap-2">
                <span className="text-sm font-medium text-foreground">{t.topic}</span>
                <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold capitalize ${YIELD[t.importance] ?? YIELD.low}`}>
                  {t.importance} yield
                </span>
                {t.exam_frequency > 0 && (
                  <span className="font-mono text-[11px] text-(--primary-2)">tested {t.exam_frequency}×</span>
                )}
                {!t.in_notes && <span className="text-[11px] text-pen">not in your notes</span>}
              </div>
              {t.example && <p className="text-xs italic text-(--primary-3)">{t.example}</p>}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
