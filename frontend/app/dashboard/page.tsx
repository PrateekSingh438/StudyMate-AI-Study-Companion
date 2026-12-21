"use client";
// Home: a greeting, a small progress strip, recent activity and weak topics,
// then the list of courses with create and a one-click sample course.
import { useEffect, useState, useCallback } from "react";
import Link from "next/link";
import { AnimatePresence, motion, MotionConfig } from "framer-motion";
import { useRequireAuth } from "@/lib/auth";
import * as api from "@/lib/api";
import { NavBar } from "@/components/NavBar";
import { Button, Input, Card, Spinner } from "@/components/ui";
import { CountUp } from "@/components/motion";
import { useToast } from "@/components/Toast";
import { EASE } from "@/components/Dialog";
import { IconClipboard, IconMessage, IconSparkles, IconArrowRight, IconTarget, IconTrash, IconPlus } from "@/components/icons";

export default function DashboardPage() {
  const { token, user, loading } = useRequireAuth();
  const { toast } = useToast();
  const [kbs, setKbs] = useState<api.KB[]>([]);
  const [stats, setStats] = useState<api.Stats | null>(null);
  const [statsFailed, setStatsFailed] = useState(false);
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);
  const [seeding, setSeeding] = useState(false);
  const [fetching, setFetching] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [confirmId, setConfirmId] = useState<number | null>(null);
  const [deleting, setDeleting] = useState<number | null>(null);

  const refresh = useCallback(() => {
    if (!token) return;
    api.getStats(token)
      .then((s) => { setStats(s); setStatsFailed(false); })
      .catch(() => setStatsFailed(true));
    return api.listKBs(token)
      .then((list) => { setKbs(list); setError(null); })
      .catch((e) => setError(e instanceof Error ? e.message : "Couldn't load your courses"))
      .finally(() => setFetching(false));
  }, [token]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    if (confirmId == null) return;
    const timer = setTimeout(() => setConfirmId(null), 3500);
    return () => clearTimeout(timer);
  }, [confirmId]);

  async function createKb() {
    if (!token || !name.trim() || creating) return;
    setCreating(true);
    try {
      await api.createKB(token, name.trim());
      setName("");
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't create the course");
    } finally {
      setCreating(false);
    }
  }

  async function addDemo() {
    if (!token || seeding) return;
    setSeeding(true);
    try {
      await api.createDemoKB(token);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't create the sample course");
    } finally {
      setSeeding(false);
    }
  }

  async function removeKb(id: number) {
    if (!token || deleting !== null) return;
    if (confirmId !== id) {
      setConfirmId(id);
      return;
    }
    setConfirmId(null);
    setDeleting(id);
    try {
      await api.deleteKB(token, id);
      setKbs((list) => list.filter((k) => k.id !== id));
      void refresh();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Couldn't delete the course", "error");
    } finally {
      setDeleting(null);
    }
  }

  if (loading || !token) {
    return (
      <div className="grid flex-1 place-items-center">
        <Spinner />
      </div>
    );
  }

  const firstName = (user?.name || user?.email || "").split(/[@ ]/)[0];
  const strip = [
    { label: "Day streak", value: stats?.current_streak ?? 0 },
    { label: "Questions asked", value: stats?.questions_asked ?? 0 },
    { label: "Quizzes taken", value: stats?.quizzes_taken ?? 0 },
    { label: "Documents", value: stats?.documents_uploaded ?? 0 },
  ];

  return (
    <MotionConfig reducedMotion="user">
      <NavBar />
      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-8">
        <div className="mb-6">
          <h1 className="font-display text-3xl font-bold tracking-tight text-foreground">
            Welcome back{firstName ? <>, <span className="text-gradient">{firstName}</span></> : ""}
          </h1>
          <p className="mt-1.5 text-sm text-(--primary-3)">Pick up where you left off, or start a new course.</p>
        </div>

        <dl className="mb-6 grid grid-cols-2 overflow-hidden rounded-lg border border-(--hairline) bg-surface sm:grid-cols-4">
          {strip.map((s, i) => (
            <div key={s.label} className={`px-4 py-3.5 ${i ? "border-l border-(--hairline)" : ""} ${i === 2 ? "max-sm:border-l-0 max-sm:border-t" : ""} ${i === 3 ? "max-sm:border-t" : ""}`}>
              <dd className="font-mono text-2xl font-semibold text-foreground">
                {/* An unavailable count is not a zero. */}
                {stats ? <CountUp value={s.value} /> : statsFailed ? "–" : <CountUp value={0} />}
              </dd>
              <dt className="text-xs text-(--primary-3)">{s.label}</dt>
            </div>
          ))}
        </dl>
        {!stats && statsFailed && (
          <p className="-mt-4 mb-6 text-xs text-(--primary-3)">
            Couldn&apos;t load your progress.{" "}
            <button type="button" className="underline underline-offset-2 hover:text-foreground" onClick={() => void refresh()}>
              Try again
            </button>
          </p>
        )}

        {stats && (stats.recent.length > 0 || stats.weak_topics.length > 0) && (
          <div className="mb-8 grid grid-cols-1 gap-4 lg:grid-cols-2">
            {stats.recent.length > 0 && (
              <Card className="p-5">
                <h2 className="mb-3 text-sm font-semibold text-foreground">Jump back in</h2>
                <ul className="space-y-0.5">
                  {stats.recent.slice(0, 5).map((r, i) => {
                    const Icon = r.kind === "quiz" ? IconClipboard : IconMessage;
                    const inner = (
                      <span className="flex items-center gap-2.5 text-sm text-(--primary-2)">
                        <Icon size={15} className="shrink-0 text-(--primary-3)" />
                        <span className="truncate">{r.title}</span>
                      </span>
                    );
                    return (
                      <li key={i}>
                        {r.kb_id ? (
                          <Link href={`/kb/${r.kb_id}`} className="block rounded-md px-2 py-1.5 transition-colors hover:bg-(--soft)">{inner}</Link>
                        ) : (
                          <div className="px-2 py-1.5">{inner}</div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </Card>
            )}
            {stats.weak_topics.length > 0 && (
              <Card className="p-5">
                <h2 className="mb-1 flex items-center gap-2 text-sm font-semibold text-foreground">
                  <IconTarget size={15} /> Focus areas
                </h2>
                <p className="mb-3 text-xs text-(--primary-3)">Topics with your lowest quiz scores</p>
                <ul className="space-y-2">
                  {stats.weak_topics.map((w, i) => (
                    <li key={i} className="flex items-center justify-between text-sm">
                      <span className="truncate text-(--primary-2)">{w.topic}</span>
                      <span className={`ml-2 shrink-0 font-mono text-xs font-semibold ${w.avg_pct < 50 ? "text-pen" : "text-(--primary-2)"}`}>
                        {w.avg_pct}%
                      </span>
                    </li>
                  ))}
                </ul>
              </Card>
            )}
          </div>
        )}

        <h2 className="mb-3 font-display text-xl font-semibold text-foreground">Your courses</h2>
        <div className="mb-6 flex flex-col gap-2 sm:flex-row sm:items-center">
          <Input
            placeholder="New course name, e.g. Data Structures"
            aria-label="New course name"
            maxLength={200}
            value={name}
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && createKb()}
          />
          <Button onClick={createKb} disabled={creating || !name.trim()} className="sm:w-32">
            {creating ? <Spinner /> : <><IconPlus size={16} /> Create</>}
          </Button>
          <Button variant="secondary" onClick={addDemo} disabled={seeding} className="sm:w-48">
            {seeding ? <Spinner /> : <><IconSparkles size={16} /> Try a sample course</>}
          </Button>
        </div>

        {error && <p role="alert" className="pen-note mb-4 rounded-r-md px-3 py-2 text-sm">{error}</p>}

        {fetching ? (
          <Card className="overflow-hidden p-0" aria-hidden>
            <div className="divide-y divide-(--hairline)">
              {[0, 1, 2].map((i) => (
                <div key={i} className="space-y-2 px-5 py-4">
                  <div className="skeleton h-4 w-40" />
                  <div className="skeleton h-3 w-24" />
                </div>
              ))}
            </div>
          </Card>
        ) : kbs.length === 0 ? (
          <div className="rounded-lg border border-dashed border-(--primary-3)/50 px-6 py-14 text-center">
            <p className="font-display text-lg font-semibold text-foreground">Start your first course</p>
            <p className="mx-auto mt-2 max-w-md text-sm text-(--primary-2)">
              Name a course above, upload your notes and past papers, then ask questions. Answers cite the page they came from.
            </p>
            <Button variant="accent" onClick={addDemo} disabled={seeding} className="mt-5">
              {seeding ? <Spinner /> : <><IconSparkles size={16} /> Try a sample course</>}
            </Button>
          </div>
        ) : (
          <Card className="overflow-hidden p-0">
            <ul className="divide-y divide-(--hairline)">
              <AnimatePresence initial={false}>
                {kbs.map((kb, i) => (
                  <motion.li key={kb.id} layout
                    initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, height: 0 }}
                    transition={{ duration: 0.3, ease: EASE, delay: Math.min(i, 6) * 0.04 }}
                    className="group flex items-center gap-4 px-4 py-3.5 transition-colors hover:bg-(--soft) sm:px-5">
                    <Link href={`/kb/${kb.id}`} className="min-w-0 flex-1 rounded-sm">
                      <h3 className="truncate font-display text-[15px] font-semibold text-foreground">{kb.name}</h3>
                      <p className="mt-0.5 truncate font-mono text-xs text-(--primary-3)">
                        created {new Date(kb.created_at).toLocaleDateString()}
                      </p>
                    </Link>
                    <Link href={`/kb/${kb.id}`} tabIndex={-1} aria-hidden
                      className="hidden items-center gap-1 text-sm font-medium text-(--primary-2) transition-all group-hover:gap-1.5 group-hover:text-foreground sm:inline-flex">
                      Open <IconArrowRight size={15} />
                    </Link>
                    <button
                      onClick={() => removeKb(kb.id)}
                      onBlur={() => confirmId === kb.id && setConfirmId(null)}
                      disabled={deleting !== null}
                      aria-label={confirmId === kb.id ? `Confirm delete ${kb.name}` : `Delete ${kb.name}`}
                      title={confirmId === kb.id ? "Deletes its documents and chats. Click again to confirm." : "Delete course"}
                      className={confirmId === kb.id
                        ? "h-8 shrink-0 cursor-pointer rounded-md bg-(--pen)/10 px-2.5 text-xs font-medium text-pen"
                        : "touch-reveal grid h-8 w-8 shrink-0 cursor-pointer place-items-center rounded-md text-(--primary-3) opacity-0 transition-opacity hover:bg-(--pen)/10 hover:text-pen focus-visible:opacity-100 group-hover:opacity-100 disabled:cursor-not-allowed"}
                    >
                      {deleting === kb.id ? <Spinner className="h-3.5 w-3.5" /> : confirmId === kb.id ? "Delete course?" : <IconTrash size={16} />}
                    </button>
                  </motion.li>
                ))}
              </AnimatePresence>
            </ul>
          </Card>
        )}
      </main>
    </MotionConfig>
  );
}
