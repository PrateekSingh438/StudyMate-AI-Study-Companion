"use client";
// QASPER results. Every number comes from qasper-v1.json, which
// `python -m app.eval.qasper report` writes from the published run.

import Link from "next/link";
import type { ReactNode } from "react";
import { useAuth } from "@/lib/auth";
import { useTheme } from "@/lib/theme";
import { NavBar } from "@/components/NavBar";
import { Card } from "@/components/ui";
import { IconGradCap, IconSun, IconMoon, IconArrowLeft } from "@/components/icons";
import { AuthorCredit } from "@/components/AuthorCredit";
import { RankedBars, SegmentedBar, type BarRow, type Part } from "@/components/BenchmarkCharts";
import qasper from "./qasper-v1.json";
import synthetic from "./results-v1.json";
import { REPO, REPO_PUBLIC } from "@/lib/site";

const EYEBROW = "font-mono text-[11px] font-medium uppercase tracking-[0.14em] text-(--primary-3)";
const H2 = "font-display text-2xl font-semibold tracking-tight text-foreground";

const pct = (v: number, digits = 0) => `${(100 * v).toFixed(digits)}%`;
// Round half up on the stored decimal (0.6605 -> .661, as in the docs). toFixed alone
// rounds the binary value, which sits just below 0.6605, down to .660.
const dec = (v: number) => (Math.round((v + Number.EPSILON) * 1000) / 1000).toFixed(3).replace(/^0/, "");
const num = (v: number) => v.toLocaleString("en-US");
const range = ([lo, hi]: number[], f: (v: number) => string) => `${f(lo)}–${f(hi)}`;

const { retrieval, dataset, baseline, paired } = qasper;
const variants = retrieval.variants;
const big = qasper.answers["gpt-oss-120b"];
const small = qasper.answers["gpt-oss-20b"];
const floorGain = retrieval.hit5_gain_without_floor;
const released = /^[0-9a-f]{40}$/.test(qasper.commit);

const CONFIGS: { key: keyof typeof variants; label: string; detail: string }[] = [
  { key: "production", label: "Production", detail: "Hybrid search, cross-encoder rerank and score floor" },
  { key: "production_no_floor", label: "Production, no score floor", detail: "The same reranker, nothing dropped" },
  { key: "hybrid_no_rerank", label: "Hybrid search, no rerank", detail: "Vector and full-text results fused" },
  { key: "keyword", label: "Full-text search only", detail: "PostgreSQL full-text search" },
  { key: "dense", label: "Vector search only", detail: "pgvector cosine search" },
];

const BARS: BarRow[] = CONFIGS.map(({ key, label, detail }) => ({
  key, label, detail: `${detail} · Recall@5 ${pct(variants[key].recall5, 1)}`,
  value: variants[key].hit5, ci: variants[key].hit5_ci as [number, number], emphasis: key === "production",
})).sort((a, b) => b.value - a.value);

const OUTCOMES: Part[] = [
  { key: "right", label: "Correct answer", value: big.answered.correct, fill: "var(--viz-good-2)", ink: "var(--viz-good-2-ink)" },
  { key: "abstain", label: "Correctly refused", value: big.refused.correct, fill: "var(--viz-good-1)", ink: "var(--viz-good-1-ink)" },
  { key: "partial", label: "Partly correct", value: big.answered.partial, fill: "var(--viz-neutral)", ink: "var(--viz-neutral-ink)" },
  { key: "refused", label: "Refused, though experts answered it", value: big.refused.incorrect, fill: "var(--viz-bad-1)", ink: "var(--viz-bad-1-ink)" },
  { key: "wrong", label: "Wrong answer", value: big.answered.incorrect, fill: "var(--viz-bad-2)", ink: "var(--viz-bad-2-ink)" },
];

type Run = typeof big;
const refusedOf = (run: Run) => `${run.refused_answerable.refused} of ${run.refused_answerable.of}`;
const ANSWER_ROWS: [string, (run: Run) => string][] = [
  ["Questions scored", (run) => num(run.scored)],
  ["Graded correct / partly / wrong", (run) => `${run.grades.correct} / ${run.grades.partial} / ${run.grades.incorrect}`],
  ["Grade score (95% interval)", (run) => `${dec(run.score)} (${range(run.score_ci, dec)})`],
  ["Official answer F1 (95% interval)", (run) => `${dec(run.answer_f1)} (${range(run.answer_f1_ci, dec)})`],
  ["Official evidence F1 (text paragraphs only)", (run) => `${dec(run.evidence_f1)} (${dec(run.evidence_f1_text)})`],
  ["Answerable questions refused", refusedOf],
  ["Unanswerable questions refused", (run) =>
    run.refused_unanswerable.of ? `${run.refused_unanswerable.refused} of ${run.refused_unanswerable.of}` : "none asked"],
  ["Answers that passed the check", (run) => `${run.answered.passed_check} of ${run.answered.total}`],
  ["Evidence among the sources shown", (run) => pct(run.hit5_sample)],
  ["Median time to first token", (run) => `${run.latency_s.first_token_p50.toFixed(1)} s`],
  ["Time to the checked answer, median / 95th pct.", (run) =>
    `${run.latency_s.total_p50.toFixed(1)} s / ${run.latency_s.total_p95.toFixed(1)} s`],
  ["Model tokens per question, mean", (run) => num(run.tokens_mean)],
];

const FIGURES: { value: string; label: string; note: string }[] = [
  { value: pct(variants.production.hit5), label: "Questions with the evidence in the top five sources",
    note: `${pct(variants.production_no_floor.hit5)} without the score floor` },
  { value: `${big.answered.correct} of ${big.answered.total}`, label: "Answers graded correct",
    note: `${big.answered.partial} more partly correct` },
  { value: pct(big.refused_answerable.refused / big.refused_answerable.of), label: "Answerable questions refused",
    note: `${refusedOf(big)} questions` },
  { value: `${big.latency_s.total_p50.toFixed(1)} s`, label: "Median time to a checked answer",
    note: `${big.latency_s.total_p95.toFixed(1)} s at the 95th percentile` },
];

function Section({ id, eyebrow, title, children }: { id: string; eyebrow: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="mt-14">
      <p className={EYEBROW}>{eyebrow}</p>
      <h2 id={id} className={`mt-2 ${H2}`}>{title}</h2>
      {children}
    </section>
  );
}

function Finding({ title, children }: { title: string; children: ReactNode }) {
  return (
    <li className="border-l-2 border-(--hairline) pl-4">
      <p className="font-semibold text-foreground">{title}</p>
      <p className="mt-1 text-sm leading-relaxed text-(--primary-2)">{children}</p>
    </li>
  );
}

function Header() {
  const { theme, toggle } = useTheme();
  return (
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
  );
}

export default function BenchmarkPage() {
  const auth = useAuth();
  const sql = synthetic.hybrid.runs[0];
  const allWrongPassed = big.answered.wrong_passed_check === big.answered.incorrect;
  const complete = big.reached === big.sample && big.gaps === 0;

  return (
    <>
      {auth.token ? <NavBar /> : <Header />}

      <main className="mx-auto w-full max-w-4xl flex-1 px-4 pb-16 pt-10">
        <Link href={auth.token ? "/dashboard" : "/"}
          className="mb-6 inline-flex items-center gap-1 text-sm text-(--primary-3) hover:text-foreground">
          <IconArrowLeft size={15} /> Back
        </Link>

        <p className={EYEBROW}>QASPER benchmark · v{qasper.version} · {qasper.generated_at.slice(0, 10)}</p>
        <h1 className="mt-3 font-display text-[clamp(2rem,5vw,3rem)] font-semibold leading-[1.08] tracking-[-0.02em] text-foreground">
          How StudyMate does on real research papers
        </h1>
        <p className="mt-4 max-w-2xl leading-relaxed text-(--primary-2)">
          <a className="underline underline-offset-2 hover:text-foreground" href={baseline.source}>QASPER</a> has{" "}
          {num(dataset.questions)} test questions about {dataset.papers} NLP papers. People who had read only a paper’s
          title and abstract asked them; other experts answered from the full text and marked the evidence paragraphs.
          Each paper went through StudyMate’s real upload, PDF parsing, chunking and indexing as its own course, and
          the questions went through the live chat with production settings.
        </p>

        <dl className="mt-8 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-(--hairline) bg-(--hairline) lg:grid-cols-4">
          {FIGURES.map((f) => (
            <div key={f.label} className="flex flex-col gap-1 bg-surface px-5 py-4">
              <dt className="order-2 text-sm text-(--primary-2)">{f.label}</dt>
              <dd className="order-1 font-display text-3xl font-semibold tracking-tight text-foreground">{f.value}</dd>
              <dd className="order-3 text-xs text-(--primary-3)">{f.note}</dd>
            </div>
          ))}
        </dl>

        <Section id="retrieval" eyebrow={`Part 1 · ${num(retrieval.questions)} questions`} title="Does search find the evidence?">
          <p className="mt-3 max-w-2xl text-sm leading-relaxed text-(--primary-2)">
            Every test question with evidence in the paper’s text, run through the search the chat agent uses:
            {" "}{retrieval.candidates} candidates, a cross-encoder rerank, a score floor of {String(retrieval.floor).replace("-", "−")} and five results.
            A hit means one of the five sources holds an expert’s evidence paragraph. Lines show 95% intervals.
          </p>
          <Card className="mt-5 p-5 sm:p-6">
            <h3 className="mb-4 text-sm font-semibold text-foreground">Evidence in the top five sources (Hit@5)</h3>
            <RankedBars rows={BARS} measure="Hit@5"
              caption={`Hit@5 by search configuration over ${num(retrieval.questions)} QASPER test questions; production is highlighted.`} />
          </Card>
          <p className="pen-note mt-5 rounded-r-md px-4 py-3 text-sm leading-relaxed">
            The score floor is the weak spot. It cuts the five sources short for {num(retrieval.cut_short_by_floor)} of{" "}
            {num(retrieval.questions)} questions and leaves none for {pct(variants.production.empty, 1)}. With only the
            floor turned off, Hit@5 rises by {(100 * floorGain.mean).toFixed(1)} points (95% interval{" "}
            {range(floorGain.ci, (v) => (100 * v).toFixed(1))}), level with hybrid search alone. The fix will be chosen on
            QASPER’s development split, not on these test questions.
          </p>
          <div className="mt-6 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <caption className="sr-only">Retrieval scores by configuration</caption>
              <thead className="text-(--primary-3)">
                <tr>{["Configuration", "Hit@1", "Hit@5", "Recall@5", "MRR@5"].map((h, i) =>
                  <th key={h} scope="col" className={`px-2 py-2 font-medium ${i ? "text-right" : ""}`}>{h}</th>)}</tr>
              </thead>
              <tbody>
                {CONFIGS.map(({ key, label }) => (
                  <tr key={key} className={`border-t border-(--hairline) ${key === "production" ? "font-semibold text-foreground" : "text-(--primary-2)"}`}>
                    <th scope="row" className="px-2 py-2 font-[inherit]">{label}</th>
                    {(["hit1", "hit5", "recall5", "mrr"] as const).map((m) =>
                      <td key={m} className="px-2 py-2 text-right tabular-nums">{dec(variants[key][m])}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-3 text-xs leading-relaxed text-(--primary-3)">
            Recall@5 is the share of an expert’s evidence paragraphs covered; MRR@5 is 1/rank of the first source
            with evidence. {num(retrieval.skipped)} questions have evidence only in tables, figures or headings, or none, and
            are left out. The {num(retrieval.chunks)} chunks came from the {dataset.papers} papers.
          </p>
        </Section>

        <Section id="answers" eyebrow={`Part 2 · ${big.scored} questions`} title="Are the answers right?">
          <p className="mt-3 max-w-2xl text-sm leading-relaxed text-(--primary-2)">
            {complete
              ? `One random question from each of the ${big.sample} test papers`
              : `One random question from each of ${big.reached} random papers`}, each asked of GPT-OSS 120B in a fresh
            chat on Groq’s free tier{big.gaps > 0 && ` (${big.gaps} failed with an error and ${big.gaps === 1 ? "is" : "are"} left out until a later run answers ${big.gaps === 1 ? "it" : "them"})`}.
            {!complete && ` The papers come in a fixed random order, so the sample grows a few dozen questions at a time toward one question from each of the ${big.sample} papers.`}
            {" "}A different model family, Qwen 3.8 27B, graded each answer against all the expert
            answers. A refusal counts as correct only when an expert found the question unanswerable.
          </p>
          <Card className="mt-5 p-5 sm:p-6">
            <h3 className="mb-4 text-sm font-semibold text-foreground">
              What happened to {big.scored} questions · GPT-OSS 120B
            </h3>
            <SegmentedBar parts={OUTCOMES} unit="questions"
              caption={`Outcomes of ${big.scored} QASPER questions answered by GPT-OSS 120B`} />
            <details className="mt-4 text-sm">
              <summary className="cursor-pointer text-(--primary-3) hover:text-foreground">Show as a table</summary>
              <table className="mt-2 w-full max-w-sm text-left">
                <tbody>
                  {OUTCOMES.map((p) => (
                    <tr key={p.key} className="border-t border-(--hairline) text-(--primary-2)">
                      <th scope="row" className="py-1.5 pr-4 font-normal">{p.label}</th>
                      <td className="py-1.5 text-right tabular-nums">{p.value}</td>
                      <td className="py-1.5 pl-3 text-right tabular-nums text-(--primary-3)">{pct(p.value / big.scored)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
          </Card>

          <ul className="mt-8 grid gap-6 sm:grid-cols-2">
            <Finding title="When it answers, it is mostly right.">
              {big.answered.correct} of {big.answered.total} answers are correct, {big.answered.partial} partly correct and{" "}
              {big.answered.incorrect} wrong.
            </Finding>
            <Finding title="Refusals are the main loss.">
              {refusedOf(big)} answerable questions got “I couldn’t find this in your uploaded documents.” For{" "}
              {big.refused_answerable.evidence_shown} of them the evidence was among the sources shown, so the model, not
              search, declined.
            </Finding>
            <Finding title="The check confirms support, not correctness.">
              {big.answered.passed_check === big.answered.total
                ? `It passed all ${big.answered.total} answers, including the ${big.answered.incorrect} wrong ones`
                : `It passed ${big.answered.passed_check} of ${big.answered.total} answers, including ${allWrongPassed ? "all" : big.answered.wrong_passed_check + " of the"} ${big.answered.incorrect} wrong ones`}
              : they matched the cited text but missed the question.
            </Finding>
            <Finding title="Word-overlap F1 understates sentence answers.">
              StudyMate answers in full sentences, so a right yes/no answer scores low (F1 {dec(big.answer_f1_by_type.boolean)} on
              yes/no questions). The fine-tuned {baseline.model.split(" (")[0].replace("official ", "")} reports{" "}
              {dec(baseline.answer_f1 / 100)} answer F1; it was trained to output short spans, so it is context, not a rival.
            </Finding>
          </ul>

          <h3 className="mt-10 text-sm font-semibold text-foreground">Both production models</h3>
          <p className="mt-1 max-w-2xl text-sm text-(--primary-2)">
            GPT-OSS 20B, the default, ran the same questions until its free daily quota ran out.
            {paired && ` On the ${paired.questions} questions both models were scored on, 120B scored ${dec(paired["gpt-oss-120b"])} and 20B ${dec(paired["gpt-oss-20b"])}: far too few to rank them.`}
          </p>
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <caption className="sr-only">Answer results for both models</caption>
              <thead className="text-(--primary-3)">
                <tr>
                  <th scope="col" className="px-2 py-2 font-medium">Measure</th>
                  <th scope="col" className="px-2 py-2 text-right font-medium">GPT-OSS 120B</th>
                  <th scope="col" className="px-2 py-2 text-right font-medium">GPT-OSS 20B</th>
                </tr>
              </thead>
              <tbody className="text-(--primary-2)">
                {ANSWER_ROWS.map(([label, value]) => (
                  <tr key={label} className="border-t border-(--hairline)">
                    <th scope="row" className="px-2 py-2 font-normal">{label}</th>
                    <td className="px-2 py-2 text-right tabular-nums text-foreground">{value(big)}</td>
                    <td className="px-2 py-2 text-right tabular-nums">{value(small)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>

        <Section id="limits" eyebrow="Read with care" title="Limits of this evidence">
          <ul className="mt-4 list-disc space-y-2 pl-5 text-sm leading-relaxed text-(--primary-2)">
            <li>{big.scored} and {small.scored} scored questions ({big.answered.total} and {small.answered.total} answered, the
              rest refused) give wide intervals, and only {big.refused_unanswerable.of} of
              the {big.scored} are unanswerable by every expert.</li>
            <li>The PDFs are printed from clean text. Real papers have two columns, equations and tables that make parsing harder.</li>
            <li>Each course holds one paper, so no other document competes for retrieval.</li>
            <li>One automated grader, not yet checked against people.</li>
            <li>Times come from one laptop CPU with Groq’s free tier serving the models.</li>
          </ul>
        </Section>

        <Section id="synthetic" eyebrow="Regression check" title="The synthetic benchmark">
          <p className="mt-3 max-w-2xl text-sm leading-relaxed text-(--primary-2)">
            {synthetic.hybrid.num_questions} questions over {synthetic.hybrid.documents} short documents in the sample course
            still run offline on every change: hit rate at 3 is {pct(sql.hit_rate_at_k, 1)} and MRR@3 is {dec(sql.mrr)}. Each
            document is a single chunk, and plain word overlap scores as well, so this set catches regressions but cannot
            rank search methods.
          </p>
        </Section>

        <footer className="mt-14 space-y-2 border-t border-(--hairline) pt-6 text-sm text-(--primary-3)">
          <p>
            Dataset: QASPER {dataset.version}, {dataset.split} split (Dasigi et al., NAACL 2021), {dataset.license}.
            {released && <> Results from commit{" "}
              {REPO_PUBLIC
                ? <a className="underline" href={`${REPO}/commit/${qasper.commit}`}>{qasper.commit.slice(0, 8)}</a>
                : qasper.commit.slice(0, 8)}.</>}
          </p>
          {REPO_PUBLIC && (
            <p className="flex flex-wrap gap-x-4 gap-y-1">
              <a className="underline hover:text-foreground" href={`${REPO}/blob/main/docs/evaluation.md#qasper-benchmark`}>Method and limits</a>
              <a className="underline hover:text-foreground" href={`${REPO}/blob/main/backend/app/eval/qasper-v1.json`}>Per-question results</a>
              <a className="underline hover:text-foreground" href={`${REPO}/blob/main/backend/app/eval/qasper.py`}>Benchmark code</a>
            </p>
          )}
          <AuthorCredit className="pt-2" />
        </footer>
      </main>
    </>
  );
}
