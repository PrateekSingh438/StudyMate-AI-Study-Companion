"use client";
// Course workspace: documents on the left, chat on the right (one at a time on
// phones). Owns the citation drawer and the study dialogs so they overlay both.
import { useEffect, useState } from "react";
import Link from "next/link";
import { MotionConfig, motion } from "framer-motion";
import { useParams } from "next/navigation";
import { useRequireAuth } from "@/lib/auth";
import * as api from "@/lib/api";
import { Citation } from "@/lib/api";
import { NavBar } from "@/components/NavBar";
import { DocumentsPanel } from "@/components/DocumentsPanel";
import { ChatPanel } from "@/components/ChatPanel";
import { CitationDrawer } from "@/components/CitationDrawer";
import { PracticeDialog } from "@/components/PracticeDialog";
import { QuizDialog } from "@/components/QuizDialog";
import { ExamInsightsDialog } from "@/components/ExamInsightsDialog";
import { StudyInsightsDialog } from "@/components/StudyInsightsDialog";
import { StudyPlanDialog } from "@/components/StudyPlanDialog";
import { Button, Card, Spinner } from "@/components/ui";
import { IconArrowLeft } from "@/components/icons";

export default function KBWorkspacePage() {
  const { token, loading } = useRequireAuth();
  const params = useParams<{ id: string }>();
  const kbId = Number(params.id);

  const [kb, setKb] = useState<api.KB | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [citation, setCitation] = useState<Citation | null>(null);
  const [practiceOpen, setPracticeOpen] = useState(false);
  const [quizOpen, setQuizOpen] = useState(false);
  const [examInsightsOpen, setExamInsightsOpen] = useState(false);
  const [studyInsightsOpen, setStudyInsightsOpen] = useState(false);
  const [studyPlanOpen, setStudyPlanOpen] = useState(false);
  // On small screens the two panels don't fit side by side, so toggle between them.
  const [mobileTab, setMobileTab] = useState<"docs" | "chat">("chat");

  // A missing course (404) and a server that is briefly unavailable need different screens.
  const [unavailable, setUnavailable] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!token) return;
    let live = true;
    api
      .getKB(token, kbId)
      .then((value) => { if (live) { setKb(value); setUnavailable(false); } })
      .catch((e) => {
        if (!live) return;
        if (e instanceof api.ApiError && (e.status === 404 || e.status === 403)) setNotFound(true);
        else setUnavailable(true);
      });
    return () => { live = false; };
  }, [token, kbId, attempt]);

  if (loading || !token) {
    return (
      <div className="grid flex-1 place-items-center">
        <Spinner />
      </div>
    );
  }

  return (
    <MotionConfig reducedMotion="user">
      <NavBar />
      <main className="mx-auto flex w-full max-w-7xl flex-1 flex-col px-4 py-4">
        <div className="mb-3 flex items-center gap-2 text-sm">
          <Link href="/dashboard" className="inline-flex items-center gap-1 text-(--primary-3) transition-colors hover:text-foreground">
            <IconArrowLeft size={15} /> Dashboard
          </Link>
          <span className="text-(--primary-3)">/</span>
          <h1 className="font-display font-semibold text-foreground">
            {notFound ? "Not found" : unavailable && !kb ? "Unavailable" : kb?.name || "…"}
          </h1>
        </div>

        {notFound ? (
          <Card className="grid place-items-center py-20 text-muted-foreground">
            This course does not exist, or it belongs to another account.
          </Card>
        ) : unavailable && !kb ? (
          <Card className="grid place-items-center gap-3 py-20 text-center text-muted-foreground">
            <p>StudyMate couldn&apos;t load this course right now. Your notes are safe.</p>
            <div className="flex gap-2">
              <Button onClick={() => { setUnavailable(false); setAttempt((n) => n + 1); }}>Try again</Button>
              <Link href="/dashboard" className="inline-flex items-center rounded-md px-3 text-sm text-(--primary-3) hover:text-foreground">
                Back to dashboard
              </Link>
            </div>
          </Card>
        ) : (
          <>
            {/* mobile-only switch between the two panels */}
            <div role="group" aria-label="Panel" className="glass mb-3 inline-flex self-start rounded-lg p-0.5 text-sm lg:hidden">
              {(["chat", "docs"] as const).map((t) => (
                <button
                  key={t}
                  aria-pressed={mobileTab === t}
                  onClick={() => setMobileTab(t)}
                  className={`relative cursor-pointer rounded-md px-4 py-1.5 font-medium transition-colors ${
                    mobileTab === t ? "text-(--on-btn)" : "text-(--primary-2) hover:text-foreground"
                  }`}
                >
                  {mobileTab === t && (
                    <motion.span layoutId="workspace-tab" className="absolute inset-0 rounded-md bg-(--btn)"
                      transition={{ type: "spring", stiffness: 500, damping: 38 }} />
                  )}
                  <span className="relative">{t === "docs" ? "Documents" : "Chat"}</span>
                </button>
              ))}
            </div>

            <div className="grid flex-1 grid-cols-1 gap-4 lg:grid-cols-[340px_1fr]">
              <Card
                className={`h-[calc(100dvh-12rem)] flex-col p-4 lg:flex lg:h-[calc(100dvh-9rem)] ${
                  mobileTab === "docs" ? "flex" : "hidden"
                }`}
              >
                <DocumentsPanel token={token} kbId={kbId} />
              </Card>
              <Card
                className={`h-[calc(100dvh-12rem)] overflow-hidden p-0 lg:block lg:h-[calc(100dvh-9rem)] ${
                  mobileTab === "chat" ? "block" : "hidden"
                }`}
              >
                <ChatPanel key={kbId}
                  token={token}
                  kbId={kbId}
                  onCitation={setCitation}
                  onOpenPractice={() => setPracticeOpen(true)}
                  onOpenQuiz={() => setQuizOpen(true)}
                  onOpenExamInsights={() => setExamInsightsOpen(true)}
                  onOpenStudyInsights={() => setStudyInsightsOpen(true)}
                  onOpenStudyPlan={() => setStudyPlanOpen(true)}
                />
              </Card>
            </div>
          </>
        )}
      </main>

      <CitationDrawer citation={citation} kbId={kbId} token={token} onClose={() => setCitation(null)} />
      <PracticeDialog key={"practice"+kbId} token={token} kbId={kbId} open={practiceOpen} onClose={() => setPracticeOpen(false)} />
      <QuizDialog key={"quiz"+kbId} token={token} kbId={kbId} open={quizOpen} onClose={() => setQuizOpen(false)} />
      <ExamInsightsDialog
        token={token}
        kbId={kbId}
        open={examInsightsOpen}
        onClose={() => setExamInsightsOpen(false)}
      />
      <StudyInsightsDialog
        token={token}
        kbId={kbId}
        open={studyInsightsOpen}
        onClose={() => setStudyInsightsOpen(false)}
      />
      <StudyPlanDialog key={"plan"+kbId}
        token={token}
        kbId={kbId}
        open={studyPlanOpen}
        onClose={() => setStudyPlanOpen(false)}
      />
    </MotionConfig>
  );
}
