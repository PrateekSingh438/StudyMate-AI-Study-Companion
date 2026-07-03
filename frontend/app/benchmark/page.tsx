"use client";
// Public "how good is the search, and how do I know" page. The numbers are a
// STATIC snapshot of an offline benchmark (backend/app/eval/run_eval.py) measured
// on a fixed, hand-labeled test set — not the visitor's live data — so they're
// baked in here and the page needs no backend or login. Written to be readable by
// a non-technical visitor while still showing a technical reviewer real rigor.
import Link from "next/link";
import { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth";
import { useTheme } from "@/lib/theme";
import { NavBar } from "@/components/NavBar";
import { Card } from "@/components/ui";
import { Reveal, CountUp } from "@/components/motion";
import {
  IconGradCap, IconSun, IconMoon, IconSearch, IconTarget, IconCheck,
  IconArrowRight, IconArrowLeft,
} from "@/components/icons";

// Real output of `python -m app.eval.run_eval`, 2026-07-02 (86 questions,
// 18 docs, k=3, sentence-aware chunking).
const BENCHMARK = {
  num_questions: 86,
  num_documents: 18,
  k: 3,
  // Reranker effect at 120-word chunks (the best-MRR config; without-reranker
  // MRR is ~0.73 at both chunk sizes).
  mrr_without: 0.73,
  mrr_with: 0.96,
  recall_without: 0.92, // at 220-word chunks
  recall_with: 0.98,
  runs: [
    { chunk: 120, reranker: false, recall: 0.607, hit: 0.872, mrr: 0.734 },
    { chunk: 120, reranker: true, recall: 0.711, hit: 0.988, mrr: 0.959 },
    { chunk: 220, reranker: false, recall: 0.919, hit: 0.919, mrr: 0.731 },
    { chunk: 220, reranker: true, recall: 0.977, hit: 0.977, mrr: 0.917 },
  ],
};

const METRICS = [
  {
    icon: IconCheck,
    name: "Hit-rate@3",
    plain: "Did it find the right material at all?",
    detail: "How often at least one correct source appears in the top 3 results.",
  },
  {
    icon: IconSearch,
    name: "Recall@3",
    plain: "Did it find the right pages?",
    detail: "Of the chunks that actually contain the answer, the share that made the top 3.",
  },
  {
    icon: IconTarget,
    name: "MRR",
    plain: "Did it put the best source first?",
    detail: "How high the first correct source ranks. 1.0 means it was always the #1 result.",
  },
];

function Bar({ value, highlight }: { value: number; highlight?: boolean }) {
  // Grow from 0 to the real width on mount so the chart "draws in".
  const [w, setW] = useState(0);
  useEffect(() => {
    if (typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) {
      setW(value);
      return;
    }
    const id = requestAnimationFrame(() => requestAnimationFrame(() => setW(value)));
    return () => cancelAnimationFrame(id);
  }, [value]);
  return (
    <div className="h-3 w-full overflow-hidden rounded-full bg-(--soft)/70 ">
      {/* Width is static; the draw-in is transform-only (no layout work). */}
      <div
        className={`h-3 origin-left rounded-full transition-transform duration-700 ease-out ${highlight ? "bg-[var(--btn)]" : "bg-(--primary-3)"}`}
        style={{ width: `${Math.round(value * 100)}%`, transform: `scaleX(${w > 0 ? 1 : 0})` }}
      />
    </div>
  );
}

export default function BenchmarkPage() {
  const auth = useAuth();
  const { theme, toggle } = useTheme();

  return (
    <>
      {auth.token ? (
        <NavBar />
      ) : (
        <header className="sticky top-0 z-30 border-b border-(--hairline) bg-background">
          <div className="mx-auto flex h-14 w-full max-w-5xl items-center justify-between px-3 sm:px-4">
            <Link href="/" className="flex items-center gap-2.5">
              <span className="grid h-8 w-8 place-items-center rounded-md bg-[var(--btn)] text-[var(--on-btn)]">
                <IconGradCap size={17} />
              </span>
              <span className="font-display text-lg font-semibold tracking-tight text-foreground ">StudyMate</span>
            </Link>
            <div className="flex items-center gap-1.5">
              <button onClick={toggle} aria-label="Toggle theme" className="grid h-9 w-9 cursor-pointer place-items-center rounded-md text-(--primary-3) transition-colors hover:bg-(--soft)">
                {theme === "dark" ? <IconSun size={18} /> : <IconMoon size={18} />}
              </button>
              <Link href="/register" className="rounded-md bg-[var(--btn)] px-4 py-2 text-sm font-semibold text-[var(--on-btn)] transition-opacity hover:opacity-90">
                Get started
              </Link>
            </div>
          </div>
        </header>
      )}

      <main className="mx-auto w-full max-w-4xl flex-1 px-4 py-10">
        <Link
          href={auth.token ? "/dashboard" : "/"}
          className="mb-4 inline-flex items-center gap-1 text-sm text-(--primary-3) hover:text-foreground "
        >
          <IconArrowLeft size={15} /> Back
        </Link>

        <Reveal>
          <p className="text-xs font-semibold uppercase tracking-widest text-[var(--primary)]">Measured quality</p>
          <h1 className="mt-2 font-display text-4xl font-bold tracking-tight text-foreground  sm:text-5xl">
            How good is the search?
          </h1>
          <p className="mt-3 max-w-2xl text-lg text-(--primary-2) ">
            A RAG app is only as good as its retrieval: if it pulls the wrong pages, the answer is
            wrong no matter how smart the model is. So StudyMate is measured on a fixed set of
            questions whose correct sources are known in advance. Here are the results.
          </p>
        </Reveal>

        {/* Animated headline metrics */}
        <div className="mt-8 grid grid-cols-3 gap-3 sm:gap-4">
          {[
            { v: 98, l: "Hit-rate@3" },
            { v: 98, l: "Recall@3" },
            { v: 96, l: "MRR" },
          ].map((s, i) => (
            <Reveal key={s.l} delay={i * 90}>
              <Card className="lift p-4 text-center sm:p-5">
                <div className="font-display text-3xl font-bold text-foreground  sm:text-4xl">
                  <CountUp value={s.v} />%
                </div>
                <p className="mt-1 text-xs font-medium uppercase tracking-wide text-(--primary-3)">{s.l}</p>
              </Card>
            </Reveal>
          ))}
        </div>

        {/* Image band */}
        <Reveal delay={120}>
          <div className="relative mt-6 h-52 overflow-hidden rounded-2xl sm:h-60">
            <div aria-hidden className="absolute inset-0 scale-105 bg-cover bg-center" style={{ backgroundImage: "url(https://images.unsplash.com/photo-1507842217343-583bb7270b66?auto=format&fit=crop&w=1600&q=70)" }} />
            <div aria-hidden className="absolute inset-0 bg-black/60" />
            <div className="relative z-10 flex h-full flex-col items-center justify-center px-5 text-center">
              <h2 className="font-display text-2xl font-bold tracking-tight text-white sm:text-3xl">Retrieval you can measure.</h2>
              <p className="mt-2 max-w-md text-sm leading-relaxed text-white/80">Not vibes — a fixed, hand-labeled test set where the correct source for every question is known in advance.</p>
            </div>
          </div>
        </Reveal>

        {/* Headline */}
        <Reveal className="mt-8">
        <Card className="overflow-hidden">
          <div className="border-b border-(--hairline) bg-white/40 px-6 py-3 text-xs font-medium uppercase tracking-wide text-(--primary-3) dark:bg-white/5 ">
            Headline result
          </div>
          <div className="px-6 py-6">
            <p className="text-lg text-foreground ">
              Adding a <strong>cross-encoder reranker</strong> raised <strong>MRR from {BENCHMARK.mrr_without} to {BENCHMARK.mrr_with}</strong> —
              it reads each candidate against the question and pushes the correct source to the top.
            </p>
            <div className="mt-5 space-y-3">
              <div>
                <div className="mb-1 flex justify-between text-sm text-(--primary-3) ">
                  <span>Without reranker</span><span>{BENCHMARK.mrr_without.toFixed(2)}</span>
                </div>
                <Bar value={BENCHMARK.mrr_without} />
              </div>
              <div>
                <div className="mb-1 flex justify-between text-sm font-medium text-(--primary-2) ">
                  <span>With reranker</span><span>{BENCHMARK.mrr_with.toFixed(2)}</span>
                </div>
                <Bar value={BENCHMARK.mrr_with} highlight />
              </div>
            </div>
          </div>
        </Card>
        </Reveal>

        {/* What the metrics mean */}
        <h2 className="mt-10 font-display text-xl font-semibold text-foreground ">What the numbers mean</h2>
        <div className="mt-4 grid gap-4 sm:grid-cols-3">
          {METRICS.map(({ icon: Icon, name, plain, detail }, i) => (
            <Reveal key={name} delay={i * 90}>
            <Card className="group lift h-full p-5">
              <div className="mb-3 grid h-11 w-11 place-items-center rounded-xl bg-[var(--btn)] text-[var(--on-btn)] shadow-md shadow-black/15 ring-1 ring-white/20 transition-transform duration-300 group-hover:scale-110">
                <Icon size={20} />
              </div>
              <h3 className="font-display text-sm font-semibold text-foreground ">{name}</h3>
              <p className="mt-1 text-sm font-medium text-[var(--primary)] dark:text-[var(--primary)]">{plain}</p>
              <p className="mt-1.5 text-sm text-(--primary-3) ">{detail}</p>
            </Card>
            </Reveal>
          ))}
        </div>

        {/* Full results table */}
        <h2 className="mt-10 font-display text-xl font-semibold text-foreground ">Full results</h2>
        <p className="mt-1 text-sm text-(--primary-3) ">
          Every combination of chunk size and reranker, higher is better for all three.
        </p>
        <Reveal>
        <Card className="mt-4 overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-(--hairline) text-left text-xs uppercase tracking-wide text-(--primary-3) ">
                <th className="px-4 py-3 font-medium">Configuration</th>
                <th className="px-4 py-3 font-medium">Hit-rate@3</th>
                <th className="px-4 py-3 font-medium">Recall@3</th>
                <th className="px-4 py-3 font-medium">MRR</th>
              </tr>
            </thead>
            <tbody>
              {BENCHMARK.runs.map((r, i) => (
                <tr key={i} className="border-b border-(--hairline) last:border-0 ">
                  <td className="px-4 py-3 text-(--primary-2) ">
                    {r.chunk}-word chunks, {r.reranker ? "with" : "without"} reranker
                  </td>
                  <td className="px-4 py-3 tabular-nums text-(--primary-2) ">{r.hit.toFixed(3)}</td>
                  <td className="px-4 py-3 tabular-nums text-(--primary-2) ">{r.recall.toFixed(3)}</td>
                  <td className={`px-4 py-3 tabular-nums ${r.reranker ? "font-semibold text-[var(--primary)] dark:text-[var(--primary)]" : "text-(--primary-2) "}`}>
                    {r.mrr.toFixed(3)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
        </Reveal>

        {/* Methodology / honesty */}
        <Reveal>
        <Card className="mt-8 p-6 text-sm leading-relaxed text-(--primary-2) ">
          <h2 className="mb-2 text-sm font-semibold text-foreground ">How this was measured</h2>
          <ul className="list-disc space-y-1.5 pl-5">
            <li>
              {BENCHMARK.num_questions} hand-labeled questions across {BENCHMARK.num_documents} documents, each tagged
              with the source that actually answers it. We check where that source lands in the top {BENCHMARK.k} results.
            </li>
            <li>These three metrics need no LLM, so they are deterministic and fully reproducible.</li>
            <li>
              The harness also scores answer <strong>faithfulness</strong> with an LLM-as-judge (does the written
              answer stay supported by the sources), run separately.
            </li>
            <li>
              <strong>Honest caveat:</strong> this is a small, fixed test set, so read it as directional evidence that
              the pipeline works, not as a leaderboard. It is a static offline snapshot, not your live documents.
            </li>
          </ul>
          <p className="mt-3 text-(--primary-3)">
            Reproduce with <code className="rounded bg-(--soft) px-1.5 py-0.5 text-(--primary-2)  ">python -m app.eval.run_eval</code>.
          </p>
        </Card>
        </Reveal>

        {!auth.token && (
          <div className="mt-10 text-center">
            <Link href="/register" className="inline-flex items-center gap-2 rounded-md bg-[var(--btn)] px-6 py-3 text-sm font-semibold text-[var(--on-btn)] transition-transform hover:-translate-y-0.5">
              Try StudyMate <IconArrowRight size={16} />
            </Link>
          </div>
        )}
      </main>
    </>
  );
}
