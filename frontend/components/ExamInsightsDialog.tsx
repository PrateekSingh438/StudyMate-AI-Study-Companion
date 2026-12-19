"use client";
// The most-tested topics mined from the course's exam papers, ranked, with a
// frequency bar and an example question for each.
import { useEffect, useState } from "react";
import { motion, useReducedMotion } from "framer-motion";
import * as api from "@/lib/api";
import { ExamTopic } from "@/lib/api";
import { Dialog, EASE } from "./Dialog";
import { IconChart } from "./icons";

type Props = { token: string; kbId: number; open: boolean; onClose: () => void };

export function ExamInsightsDialog({ open, onClose, ...rest }: Props) {
  return (
    <Dialog open={open} onClose={onClose} title="Exam insights"
      description="The topics your uploaded papers test most often."
      icon={<IconChart size={17} className="text-(--primary-2)" />}>
      <Content key={rest.kbId} {...rest} />
    </Dialog>
  );
}

function Content({ token, kbId }: { token: string; kbId: number }) {
  const reduced = useReducedMotion();
  const [loading, setLoading] = useState(true);
  const [hasExams, setHasExams] = useState(true);
  const [topics, setTopics] = useState<ExamTopic[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.getExamAnalysis(token, kbId)
      .then((r) => { setHasExams(r.has_exams); setTopics(r.topics); })
      .catch((e) => setError(e instanceof Error ? e.message : "Couldn't analyse the papers"))
      .finally(() => setLoading(false));
  }, [token, kbId]);

  const max = topics.reduce((m, t) => Math.max(m, t.count), 1);

  return (
    <div className="scroll-thin flex-1 overflow-y-auto px-5 py-4" aria-busy={loading}>
      {loading ? (
        <div className="space-y-4">
          {[0, 1, 2, 3].map((i) => <div key={i} className="skeleton h-9 w-full" />)}
        </div>
      ) : error ? (
        <p role="alert" className="pen-note rounded-r-md px-3 py-2 text-sm">{error}</p>
      ) : !hasExams ? (
        <p className="py-8 text-center text-sm text-(--primary-3)">
          No exam papers yet. Upload a PDF as <span className="font-medium text-foreground">Exam</span> to see which
          topics come up most.
        </p>
      ) : topics.length === 0 ? (
        <p className="py-8 text-center text-sm text-(--primary-3)">Couldn&apos;t find recurring topics in your papers.</p>
      ) : (
        <ol className="space-y-4">
          {topics.map((t, i) => (
            <li key={i}>
              <div className="mb-1.5 flex items-center justify-between gap-3">
                <span className="text-sm font-medium text-foreground">{t.topic}</span>
                <span className="shrink-0 font-mono text-xs text-(--primary-2)">{t.count}×</span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-(--soft)">
                <motion.div className="h-full rounded-full bg-mark"
                  initial={reduced ? false : { width: 0 }}
                  animate={{ width: `${Math.max(6, (t.count / max) * 100)}%` }}
                  transition={{ duration: 0.6, delay: Math.min(i, 8) * 0.05, ease: EASE }} />
              </div>
              {t.example && <p className="mt-1.5 text-xs italic text-(--primary-3)">e.g. {t.example}</p>}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
