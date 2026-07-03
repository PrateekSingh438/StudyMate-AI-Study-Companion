"use client";
// Home dashboard: a greeting, a progress stat strip (streak / questions / quizzes /
// documents), "jump back in" recent activity, "focus areas" (weak topics), and the
// list of knowledge bases with create + one-click demo onboarding. Icons are
// line-style SVGs (see icons.tsx) — no emoji.
import { useEffect, useState, useCallback, ComponentType } from "react";
import Link from "next/link";
import { useRequireAuth } from "@/lib/auth";
import * as api from "@/lib/api";
import { NavBar } from "@/components/NavBar";
import { Button, Input, Card, Spinner } from "@/components/ui";
import { Reveal, CountUp } from "@/components/motion";
import {
  IconFlame, IconMessage, IconClipboard, IconBook, IconSparkles,
  IconArrowRight, IconTarget, IconTrash, IconPlus,
} from "@/components/icons";

export default function DashboardPage() {
  const { token, user, loading } = useRequireAuth();
  const [kbs, setKbs] = useState<api.KB[]>([]);
  const [stats, setStats] = useState<api.Stats | null>(null);
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);
  const [seeding, setSeeding] = useState(false);
  const [fetching, setFetching] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!token) return;
    try {
      const [list] = await Promise.all([api.listKBs(token)]);
      setKbs(list);
      api.getStats(token).then(setStats).catch(() => {});
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    } finally {
      setFetching(false);
    }
  }, [token]);

  useEffect(() => {
    if (token) refresh();
  }, [token, refresh]);

  async function createKb() {
    if (!token || !name.trim()) return;
    setCreating(true);
    try {
      await api.createKB(token, name.trim());
      setName("");
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to create");
    } finally {
      setCreating(false);
    }
  }

  async function addDemo() {
    if (!token) return;
    setSeeding(true);
    try {
      await api.createDemoKB(token);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to create demo");
    } finally {
      setSeeding(false);
    }
  }

  async function removeKb(id: number) {
    if (!token) return;
    if (!confirm("Delete this knowledge base and all its documents and chats?")) return;
    await api.deleteKB(token, id);
    refresh();
  }

  if (loading || !token) {
    return (
      <div className="grid flex-1 place-items-center">
        <Spinner />
      </div>
    );
  }

  const firstName = (user?.name || user?.email || "").split(/[@ ]/)[0];

  return (
    <>
      <NavBar />
      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-8">
        <div className="mb-6">
          <h1 className="font-display text-3xl font-bold tracking-tight text-foreground ">
            Welcome back{firstName ? <>, <span className="text-gradient">{firstName}</span></> : ""}
          </h1>
          <p className="mt-1.5 text-sm text-(--primary-3) ">
            Your study companion — pick up where you left off, or start a new course.
          </p>
        </div>

        {/* Stats strip */}
        <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
          <StatCard icon={IconFlame} tint="orange" label="Day streak" value={stats?.current_streak ?? 0} />
          <StatCard icon={IconMessage} tint="blue" label="Questions asked" value={stats?.questions_asked ?? 0} />
          <StatCard icon={IconClipboard} tint="sky" label="Quizzes taken" value={stats?.quizzes_taken ?? 0} />
          <StatCard icon={IconBook} tint="emerald" label="Documents" value={stats?.documents_uploaded ?? 0} />
        </div>

        {/* Recent + weak topics */}
        {stats && (stats.recent.length > 0 || stats.weak_topics.length > 0) && (
          <div className="mb-8 grid grid-cols-1 gap-4 lg:grid-cols-2">
            {stats.recent.length > 0 && (
              <Card className="p-5">
                <h2 className="mb-3 text-sm font-semibold text-foreground ">Jump back in</h2>
                <ul className="space-y-1">
                  {stats.recent.slice(0, 5).map((r, i) => {
                    const Icon = r.kind === "quiz" ? IconClipboard : IconMessage;
                    const inner = (
                      <span className="flex items-center gap-2.5 text-sm text-(--primary-2) ">
                        <Icon size={16} className="shrink-0 text-(--primary-3)" />
                        <span className="truncate">{r.title}</span>
                      </span>
                    );
                    return (
                      <li key={i}>
                        {r.kb_id ? (
                          <Link href={`/kb/${r.kb_id}`} className="block rounded-md px-2 py-1.5 hover:bg-(--soft) ">
                            {inner}
                          </Link>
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
                <h2 className="mb-1 flex items-center gap-2 text-sm font-semibold text-foreground ">
                  <IconTarget size={16} className="text-[var(--primary)]" /> Focus areas
                </h2>
                <p className="mb-3 text-xs text-(--primary-3)">Topics with your lowest quiz scores</p>
                <ul className="space-y-2">
                  {stats.weak_topics.map((w, i) => (
                    <li key={i} className="flex items-center justify-between text-sm">
                      <span className="truncate text-(--primary-2) ">{w.topic}</span>
                      <span className={`ml-2 shrink-0 rounded-full px-2 py-0.5 text-xs font-semibold ${w.avg_pct < 50 ? "bg-(--pen)/10 text-pen" : "bg-(--soft) text-(--primary-2)"}`}>
                        {w.avg_pct}%
                      </span>
                    </li>
                  ))}
                </ul>
              </Card>
            )}
          </div>
        )}

        {/* Knowledge bases */}
        <h2 className="mb-3 font-display text-xl font-semibold text-foreground ">Your knowledge bases</h2>
        <Card className="mb-6 p-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <Input
              placeholder="New knowledge base name (e.g. Data Structures)"
              value={name}
              onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && createKb()}
            />
            <Button onClick={createKb} disabled={creating || !name.trim()} className="sm:w-36">
              {creating ? <Spinner className="border-white/40 border-t-white" /> : <><IconPlus size={16} /> Create</>}
            </Button>
            <Button variant="secondary" onClick={addDemo} disabled={seeding} className="sm:w-48">
              {seeding ? <Spinner /> : <><IconSparkles size={16} /> Try a sample course</>}
            </Button>
          </div>
        </Card>

        {error && <p className="mb-4 rounded-xl bg-(--pen)/10 px-3 py-2 text-sm text-pen ring-1 ring-inset ring-(--pen)/25 ">{error}</p>}

        {fetching ? (
          // Skeleton rows mirror the loaded ledger so content doesn't jump in.
          <Card className="overflow-hidden p-0" aria-hidden>
            <div className="divide-y divide-(--hairline)">
              {[0, 1, 2].map((i) => (
                <div key={i} className="flex items-center gap-4 px-5 py-3.5">
                  <div className="skeleton h-9 w-9" />
                  <div className="flex-1 space-y-2">
                    <div className="skeleton h-4 w-40" />
                    <div className="skeleton h-3 w-24" />
                  </div>
                </div>
              ))}
            </div>
          </Card>
        ) : kbs.length === 0 ? (
          // Empty state teaches the upload flow instead of apologizing.
          <div className="rounded-lg border border-dashed border-(--hairline) px-6 py-16 text-center">
            <p className="font-display text-lg font-semibold text-foreground">Start your first course</p>
            <p className="mx-auto mt-2 max-w-md text-sm text-(--primary-2)">
              Create a knowledge base above, upload your notes and past papers as PDFs, then ask
              questions — every answer cites the exact page it came from.
            </p>
            <Button variant="accent" onClick={addDemo} disabled={seeding} className="mt-5">
              {seeding ? <Spinner /> : <><IconSparkles size={16} /> Try a sample course</>}
            </Button>
          </div>
        ) : (
          // Filing ledger: one hairline-ruled row per knowledge base.
          <Card className="overflow-hidden p-0">
            <div className="divide-y divide-(--hairline)">
              {kbs.map((kb, i) => (
                <Reveal key={kb.id} delay={Math.min(i, 6) * 60}>
                  <div className="group flex items-center gap-4 px-4 py-3.5 transition-colors hover:bg-(--soft) sm:px-5">
                    <span className="grid h-9 w-9 shrink-0 place-items-center rounded-md bg-btn text-on-btn">
                      <IconBook size={17} />
                    </span>
                    <Link href={`/kb/${kb.id}`} className="min-w-0 flex-1">
                      <h3 className="truncate font-display text-[15px] font-semibold text-foreground">{kb.name}</h3>
                      <p className="mt-0.5 truncate font-mono text-xs text-(--primary-3)">
                        created {new Date(kb.created_at).toLocaleDateString()}
                      </p>
                    </Link>
                    <Link
                      href={`/kb/${kb.id}`}
                      className="hidden items-center gap-1 text-sm font-medium text-(--primary-2) transition-colors hover:text-foreground sm:inline-flex"
                    >
                      Open <IconArrowRight size={15} />
                    </Link>
                    <button
                      onClick={() => removeKb(kb.id)}
                      title="Delete"
                      className="touch-reveal grid h-8 w-8 shrink-0 cursor-pointer place-items-center rounded-md text-(--primary-3) opacity-0 transition-opacity hover:bg-(--pen)/10 hover:text-pen group-hover:opacity-100"
                    >
                      <IconTrash size={16} />
                    </button>
                  </div>
                </Reveal>
              ))}
            </div>
          </Card>
        )}
      </main>
    </>
  );
}

const TINTS: Record<string, string> = {
  orange: "bg-[var(--btn)] shadow-black/15",
  blue: "bg-[var(--btn)] shadow-black/15",
  sky: "bg-[var(--btn)] shadow-black/15",
  emerald: "bg-[var(--btn)] shadow-black/15",
};

function StatCard({ icon: Icon, tint, label, value }: { icon: ComponentType<{ size?: number }>; tint: string; label: string; value: number }) {
  return (
    <Card className="group lift flex items-center gap-3 p-4">
      <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-md text-[var(--on-btn)] ${TINTS[tint]}`}>
        <Icon size={19} />
      </span>
      <div className="min-w-0">
        <p className="font-mono text-xl font-semibold text-foreground ">
          <CountUp value={value} />
        </p>
        <p className="truncate text-xs text-(--primary-3) ">{label}</p>
      </div>
    </Card>
  );
}
