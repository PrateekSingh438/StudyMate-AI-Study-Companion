"use client";

import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { useTheme } from "@/lib/theme";
import { NavBar } from "@/components/NavBar";
import { Card } from "@/components/ui";
import { IconGradCap, IconSun, IconMoon, IconArrowLeft } from "@/components/icons";
import results from "./results-v1.json";

const { historical, hybrid } = results;
const sql = hybrid.runs[0];
const percent = (value: number) => (100 * value).toFixed(1) + "%";
const repository = "https://github.com/PrateekSingh438/StudyMate-AI-Study-Companion";

export default function BenchmarkPage() {
  const auth = useAuth();
  const { theme, toggle } = useTheme();

  return (
    <>
      {auth.token ? (
        <NavBar />
      ) : (
        <header className="sticky top-0 z-30 border-b border-(--hairline) bg-background/90 backdrop-blur">
          <div className="mx-auto flex h-14 w-full max-w-5xl items-center justify-between px-3 sm:px-4">
            <Link href="/" className="flex items-center gap-2.5">
              <span className="grid h-8 w-8 place-items-center rounded-md bg-btn text-on-btn">
                <IconGradCap size={17} />
              </span>
              <span className="font-display text-lg font-semibold tracking-tight text-foreground">StudyMate</span>
            </Link>
            <div className="flex items-center gap-1.5">
              <button onClick={toggle} aria-label="Toggle theme" className="grid h-9 w-9 cursor-pointer place-items-center rounded-md text-(--primary-3) transition-colors hover:bg-(--soft)">
                {theme === "dark" ? <IconSun size={18} /> : <IconMoon size={18} />}
              </button>
              <Link href="/register" className="rounded-md bg-btn px-4 py-2 text-sm font-semibold text-on-btn transition-opacity hover:opacity-90">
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

        <p className="text-xs font-semibold uppercase tracking-widest text-primary">Offline benchmark · v{hybrid.version}</p>
        <h1 className="mt-2 font-display text-4xl font-bold tracking-tight sm:text-5xl">
          How often does search find the right file?
        </h1>
        <p className="mt-4 max-w-2xl text-primary-2">
          We tested {hybrid.num_questions} questions against {hybrid.documents} documents in one
          sample course. Each question has one expected file. A hit means it appeared in the first
          three results. Answer quality and citation support are unmeasured.
        </p>
        <p className="pen-note mt-4 max-w-2xl rounded-r-md px-3 py-2 text-sm">
          This set is too easy to rank search methods. Each document is under 220 words, so it is a
          single chunk, and a plain word-overlap ranker with no embeddings puts the right file in the top
          three for all {hybrid.num_questions} questions (first for 80). Use it to catch regressions only.
        </p>
        <section className="my-8" aria-labelledby="current">
          <Card className="p-5 sm:p-7">
            <h2 id="current" className="font-display text-xl font-semibold">Hybrid search · PostgreSQL</h2>
            <dl className="my-6 grid gap-5 sm:grid-cols-3">
              {[
                ["Hit rate at 3", percent(sql.hit_rate_at_k)],
                ["Mean reciprocal rank at 3", sql.mrr.toFixed(3)],
                ["Candidate recall at 40", percent(sql.candidate_recall)],
              ].map(([label, value]) => (
                <div key={label} className="flex flex-col-reverse gap-1">
                  <dt className="text-sm text-primary-2">{label}</dt>
                  <dd className="font-display text-4xl font-bold text-primary">{value}</dd>
                </div>
              ))}
            </dl>
            <p className="text-sm leading-6">
              The 95% Wilson interval for hit rate is {sql.hit_ci95.map(percent).join(" to ")}.
              All {sql.chunks} chunks fit in the candidate pool. This sample cannot establish recall
              on larger courses. The search combines exact vectors and full-text matches, then
              reranks passages from {sql.config.chunk_size}-word chunks.
            </p>
            <p className="mt-3 text-sm text-primary-2">
              Warm retrieval took {sql.warm_seconds[0].toFixed(2)} s at the median and {sql.warm_seconds[1].toFixed(2)} s
              at the 95th percentile across {hybrid.num_questions - 1} queries on a local CPU.
              Empty results {sql.empty.length} · Failures {sql.failed.length}
            </p>
          </Card>
        </section>
        <section aria-labelledby="historical">
          <h2 id="historical" className="font-display text-xl font-semibold">Historical dense search</h2>
          <p className="my-3 text-sm text-primary-2">
            Exact in-memory search on the same labels. Mean reciprocal rank gives one point for
            first place, half for second, a third for third and zero for a miss.
          </p>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm tabular-nums">
              <thead><tr>{["Words", "Rerank", "Hit at 3", "MRR at 3"].map(label =>
                <th key={label} className="p-2">{label}</th>)}</tr></thead>
              <tbody>{historical.runs.map(row => (
                <tr key={JSON.stringify(row.config)} className="border-t border-(--hairline)">
                  <td className="p-2">{row.config.chunk_size}</td>
                  <td className="p-2">{row.config.use_reranker ? "On" : "Off"}</td>
                  <td className="p-2">{percent(row.hit_rate_at_k)}</td>
                  <td className="p-2">{row.mrr.toFixed(3)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        </section>
        <footer className="mt-8 space-y-2 text-sm text-primary-2">
          <p>{hybrid.embed} · {hybrid.rerank} · {hybrid.platform} · {hybrid.threads} threads</p>
          {[historical, hybrid].map(run => (
            <p key={run.suite}>{run.suite} · {run.generated_at.slice(0, 10)} ·{" "}
              <a className="underline" href={repository + "/commit/" + run.commit}>{run.commit.slice(0, 8)}</a>
            </p>
          ))}
          <a className="inline-block underline" href={repository + "/blob/main/docs/evaluation.md"}>
            Methodology and limitations
          </a>
        </footer>
      </main>
    </>
  );
}
