"use client";
// Logged-out landing. One idea per section: what it does, how the agent loop
// works (including when it withholds an answer), and what has been measured.
// The hero demo replays the real chat rail on a loop.
import { useEffect, useState, useSyncExternalStore, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { useAuth } from "@/lib/auth";
import { useTheme } from "@/lib/theme";
import { Progress, Step } from "@/lib/api";
import { Spinner } from "@/components/ui";
import { Reveal } from "@/components/motion";
import { AgentTrace } from "@/components/AgentTrace";
import { EASE } from "@/components/Dialog";
import { StudyMateLogo, StudyMateMark } from "@/components/StudyMateLogo";
import qasper from "./benchmark/qasper-v1.json";
import {
  IconSun, IconMoon, IconCamera, IconShieldCheck, IconClipboard, IconSearch,
  IconFile, IconPencil, IconCheck, IconArrowRight,
} from "@/components/icons";
import { AuthorCredit } from "@/components/AuthorCredit";
import { REPO, REPO_PUBLIC } from "@/lib/site";

const EYEBROW = "font-mono text-[11px] font-medium uppercase tracking-[0.14em] text-(--primary-3)";
const H2 = "font-display text-[clamp(1.75rem,4vw,2.5rem)] font-semibold leading-[1.1] tracking-[-0.02em] text-foreground";

/* ── Hero demo ──────────────────────────────────────────────────────────── */

const ANSWER = [
  "A deadlock needs four conditions at once: mutual exclusion, hold and wait, no preemption and circular wait",
  "[S1]",
  ". Breaking any one prevents it, for example by requesting every resource up front",
  "[S2]",
  ".",
];
const WORDS = ANSWER.flatMap((part) => (part.startsWith("[") ? [part] : part.split(/(?<= )/)));
const PHASES: { step: Step | "done"; label: string; ms: number }[] = [
  { step: "search", label: "Searching your notes", ms: 1300 },
  { step: "sources", label: "Found 4 sources", ms: 1000 },
  { step: "write", label: "Writing the answer", ms: 2600 },
  { step: "check", label: "Checking sources", ms: 1500 },
  { step: "done", label: "", ms: 4200 },
];

const noSubscription = () => () => {};

// false on the server and during hydration, true after. The first client render
// must match the server's HTML, so read the motion preference only after that.
function useHydrated() {
  return useSyncExternalStore(noSubscription, () => true, () => false);
}

function useDemo() {
  const prefersReduced = useReducedMotion();
  const reduced = useHydrated() && prefersReduced;
  const [phase, setPhase] = useState(0);
  const [shown, setShown] = useState(0);
  useEffect(() => {
    if (reduced) return;
    const timer = setTimeout(() => {
      const next = (phase + 1) % PHASES.length;
      if (next === 0) setShown(0);
      setPhase(next);
    }, PHASES[phase].ms);
    return () => clearTimeout(timer);
  }, [phase, reduced]);
  useEffect(() => {
    if (reduced || PHASES[phase].step !== "write") return;
    const tick = setInterval(() => setShown((n) => Math.min(WORDS.length, n + 1)), 2200 / WORDS.length);
    return () => clearInterval(tick);
  }, [phase, reduced]);
  return reduced ? { phase: PHASES.length - 1, shown: WORDS.length } : { phase, shown };
}

function Demo() {
  const { phase, shown } = useDemo();
  const current = PHASES[phase];
  const done = current.step === "done";
  const progress: Progress = {
    run: "demo", step: current.step === "done" ? "check" : current.step, label: current.label, revisions: 0,
    drafting: current.step === "write" || current.step === "check",
  };
  const words = done ? WORDS : WORDS.slice(0, shown);

  return (
    <div aria-hidden className="rounded-xl border border-(--hairline) bg-surface p-5 shadow-(--shadow-md) sm:p-6">
      <div className="mb-4 flex items-center justify-between border-b border-(--hairline) pb-3">
        <span className="font-mono text-[11px] uppercase tracking-[0.12em] text-(--primary-3)">Operating Systems · chat</span>
        <span className="h-2 w-2 rounded-full bg-(--hairline)" />
      </div>
      <div className="flex justify-end">
        <p className="max-w-[80%] rounded-lg rounded-br-sm bg-btn px-3.5 py-2 text-sm text-on-btn">
          What causes a deadlock, and how do I prevent one?
        </p>
      </div>
      <div className="mt-4 min-h-64 space-y-3 sm:min-h-56">
        <AnimatePresence initial={false}>
          {!done && (
            <motion.div key="trace" className="overflow-hidden pl-4"
              initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }}
              exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.28, ease: EASE }}>
              <AgentTrace progress={progress} id="landing" />
            </motion.div>
          )}
        </AnimatePresence>
        {words.length > 0 && (
          <div className={`rule-entry pl-4 ${done ? "" : "streaming"}`}>
            {!done && (
              <p className="mb-1 font-mono text-[10.5px] uppercase tracking-[0.08em] text-(--primary-3)">Draft · not yet checked</p>
            )}
            <p className={`md transition-colors duration-500 ${done ? "text-foreground" : "text-(--primary-2)"}`}>
              {words.map((w, i) =>
                w.startsWith("[") ? (
                  done ? <span key={i} className="cite-chip">{w}</span> : <span key={i}>{w}</span>
                ) : (
                  <span key={i}>{w}</span>
                ),
              )}
            </p>
          </div>
        )}
        {done && (
          <motion.div className="flex flex-wrap items-center gap-1.5 pl-4"
            initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.3 }}>
            <span className="mark-swipe inline-flex items-center gap-1 px-2 py-1 text-xs font-medium">
              <IconShieldCheck size={13} /> Verified against your sources
            </span>
            {[["S1", "os-notes.pdf · p12"], ["S2", "endsem-2023.pdf · p3"]].map(([tag, where], i) => (
              <span key={tag} style={{ animationDelay: `${120 + i * 60}ms` }}
                className="msg-in inline-flex items-center gap-1.5 rounded-md border border-(--hairline) px-2 py-1 text-xs text-(--primary-2)">
                <span className="font-mono font-semibold text-foreground">{tag}</span> {where}
              </span>
            ))}
          </motion.div>
        )}
      </div>
    </div>
  );
}

/* ── Sections ───────────────────────────────────────────────────────────── */

function Nav() {
  const { theme, toggle } = useTheme();
  return (
    <header className="sticky top-0 z-40 border-b border-(--hairline) bg-background/85 backdrop-blur">
      <nav aria-label="Main" className="mx-auto flex h-14 max-w-5xl items-center justify-between px-5">
        <Link href="/" aria-label="StudyMate home" className="rounded-md text-foreground"><StudyMateLogo size={22} /></Link>
        <div className="flex items-center gap-1 text-sm sm:gap-2">
          <a href="#how" className="hidden rounded-md px-2.5 py-1.5 text-(--primary-2) transition-colors hover:text-foreground sm:inline">How it works</a>
          <a href="#results" className="hidden rounded-md px-2.5 py-1.5 text-(--primary-2) transition-colors hover:text-foreground sm:inline">Results</a>
          <button onClick={toggle} aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            className="grid h-9 w-9 cursor-pointer place-items-center rounded-md text-(--primary-3) transition-colors hover:bg-(--soft) hover:text-foreground">
            {theme === "dark" ? <IconSun size={17} /> : <IconMoon size={17} />}
          </button>
          <Link href="/login" className="rounded-md px-2.5 py-1.5 text-(--primary-2) transition-colors hover:text-foreground">Sign in</Link>
          <Link href="/register" className="rounded-md bg-btn px-3.5 py-1.5 font-medium text-on-btn transition-opacity hover:opacity-90">Get started</Link>
        </div>
      </nav>
    </header>
  );
}

const NEWS: { title: string; body: string; href: string; cta: string }[] = [
  { title: "Your own API key",
    body: "Use your own Groq or Gemini key instead of the shared free tier, and pick a strong model for answers and a fast one for checks. Set it in Profile.",
    href: "/register", cta: "Try it" },
  { title: "Tested on research papers",
    body: `StudyMate was measured on QASPER: ${qasper.dataset.papers} papers and questions answered by experts.`,
    href: "/benchmark", cta: "See the results" },
];

function WhatsNew() {
  return (
    <aside aria-label="What's new" className="border-b border-(--hairline) bg-surface">
      <div className="mx-auto flex max-w-5xl flex-col gap-2.5 px-5 py-3 text-sm sm:flex-row sm:items-start sm:gap-5">
        <span className="mark-swipe shrink-0 self-start px-2 py-0.5 font-mono text-[11px] font-semibold uppercase tracking-[0.12em]">
          What&apos;s new
        </span>
        <ul className="grid flex-1 gap-2 sm:grid-cols-2 sm:gap-8">
          {NEWS.map((n) => (
            <li key={n.title} className="leading-snug text-(--primary-2)">
              <span className="font-semibold text-foreground">{n.title}.</span> {n.body}{" "}
              <Link href={n.href} className="group inline-flex items-center gap-0.5 whitespace-nowrap font-medium text-foreground underline-offset-4 hover:underline">
                {n.cta} <IconArrowRight size={13} className="transition-transform group-hover:translate-x-0.5" />
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </aside>
  );
}

function Hero() {
  return (
    <section className="mx-auto grid max-w-5xl items-center gap-12 px-5 pb-20 pt-16 sm:pt-24 lg:grid-cols-[1fr_1.05fr]">
      <div className="animate-rise">
        <p className={EYEBROW}>Study assistant for your own material</p>
        <h1 className="mt-4 font-display text-[clamp(2.4rem,6vw,3.75rem)] font-semibold leading-[1.02] tracking-[-0.03em] text-foreground">
          Answers from your notes, <span className="text-gradient">cited to the page.</span>
        </h1>
        <p className="mt-5 max-w-lg text-[17px] leading-relaxed text-(--primary-2)">
          Upload lecture notes, scans and past papers. StudyMate searches them, writes an answer with page
          citations, then checks it against those pages before it settles.
        </p>
        <div className="mt-8 flex flex-wrap gap-3">
          <Link href="/register" className="group inline-flex items-center gap-2 rounded-md bg-btn px-5 py-2.5 text-sm font-medium text-on-btn transition-opacity hover:opacity-90">
            Start with your notes <IconArrowRight size={15} className="transition-transform group-hover:translate-x-0.5" />
          </Link>
          <Link href="/benchmark" className="inline-flex items-center gap-2 rounded-md border border-(--hairline) px-5 py-2.5 text-sm font-medium text-(--primary-2) transition-colors hover:border-(--primary-3) hover:text-foreground">
            See the benchmark
          </Link>
        </div>
        <p className="mt-4 text-xs text-(--primary-3)">Free. Includes a sample course to try first.</p>
      </div>
      <div className="animate-rise" style={{ animationDelay: "120ms" }}>
        <Demo />
      </div>
    </section>
  );
}

const FEATURES: { icon: ReactNode; title: string; body: string }[] = [
  { icon: <IconFile size={18} />, title: "Cited answers",
    body: "Every answer links its statements to [S1]-style tags. Click one to see the page with the passage highlighted." },
  { icon: <IconCamera size={18} />, title: "Scans count too",
    body: "Text PDFs are read directly. Scanned papers and photos go through OCR, so old exam papers are searchable." },
  { icon: <IconClipboard size={18} />, title: "Study tools on the same notes",
    body: "Quizzes, practice questions, key topics, exam insights and a revision plan, all built from your uploads." },
];

function Features() {
  return (
    <section className="border-y border-(--hairline) bg-surface">
      <div className="mx-auto grid max-w-5xl gap-px bg-(--hairline) sm:grid-cols-3">
        {FEATURES.map((f, i) => (
          <Reveal key={f.title} delay={i * 80} className="bg-surface p-6 sm:p-8">
            <span className="grid h-9 w-9 place-items-center rounded-md bg-(--soft) text-foreground">{f.icon}</span>
            <h3 className="mt-4 font-display text-base font-semibold text-foreground">{f.title}</h3>
            <p className="mt-2 text-sm leading-relaxed text-(--primary-2)">{f.body}</p>
          </Reveal>
        ))}
      </div>
    </section>
  );
}

const LOOP: { icon: ReactNode; title: string; body: string }[] = [
  { icon: <IconSearch size={16} />, title: "Search",
    body: "Meaning and keyword search over your chunks, fused and reranked. A weak query gets one rewrite." },
  { icon: <IconFile size={16} />, title: "Sources",
    body: "Passages below a relevance floor are dropped. If nothing is left, it says so instead of guessing." },
  { icon: <IconPencil size={16} />, title: "Write",
    body: "The answer streams in as a draft, each statement tagged with the source it came from." },
  { icon: <IconShieldCheck size={16} />, title: "Check",
    body: "A second pass compares the draft with the cited passages. If something doesn't hold, it rewrites once and checks again." },
  { icon: <IconCheck size={16} />, title: "Settle",
    body: "A passing answer is marked verified. One that still fails is withheld, with the reason shown." },
];

function HowItWorks() {
  return (
    <section id="how" className="mx-auto max-w-5xl scroll-mt-16 px-5 py-24">
      <Reveal className="max-w-2xl">
        <p className={EYEBROW}>How it works</p>
        <h2 className={`mt-3 ${H2}`}>A small agent loop, shown live in the chat.</h2>
        <p className="mt-4 text-[16px] leading-relaxed text-(--primary-2)">
          Each step runs with a token and time budget, so a slow model or a rate limit ends a step early
          instead of hanging the answer.
        </p>
      </Reveal>
      <ol className="mt-12 grid gap-6 sm:grid-cols-2 lg:grid-cols-5 lg:gap-4">
        {LOOP.map((s, i) => (
          <li key={s.title}>
            <Reveal delay={i * 70}>
              <div className="flex items-center gap-3 lg:flex-col lg:items-start">
                <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full border border-(--hairline) bg-surface text-foreground">
                  {s.icon}
                </span>
                <span className="font-mono text-[11px] uppercase tracking-[0.12em] text-(--primary-3)">
                  {String(i + 1).padStart(2, "0")} · {s.title}
                </span>
              </div>
              <p className="mt-3 text-sm leading-relaxed text-(--primary-2)">{s.body}</p>
            </Reveal>
          </li>
        ))}
      </ol>
    </section>
  );
}

function Results() {
  const run = qasper.answers["gpt-oss-120b"];
  const refused = run.refused_answerable;
  const figures: [string, string][] = [
    [`${run.answered.correct} of ${run.answered.total}`, `answers graded correct, ${run.answered.partial} more partly`],
    [`${Math.round(100 * qasper.retrieval.variants.production.hit5)}%`, "questions with the evidence in the top five sources"],
    [`${run.latency_s.total_p50.toFixed(1)} s`, "median time to a checked answer"],
  ];
  return (
    <section id="results" className="scroll-mt-16 border-t border-(--hairline)">
      <div className="mx-auto grid max-w-5xl gap-10 px-5 py-24 lg:grid-cols-[1fr_1.2fr]">
        <Reveal>
          <p className={EYEBROW}>Results</p>
          <h2 className={`mt-3 ${H2}`}>Measured, with the caveats.</h2>
          <p className="mt-4 text-[16px] leading-relaxed text-(--primary-2)">
            Tested on QASPER, a public benchmark of questions about {qasper.dataset.papers} research papers with
            answers and evidence marked by experts. Each paper went through the real upload, indexing and chat
            pipeline. Answers were graded by a second model on {run.scored} random questions. The weak spots are
            caution, with {Math.round((100 * refused.refused) / refused.of)}% of answerable questions refused, and
            the reranker&apos;s score floor, which drops relevant passages from these papers.
          </p>
          <Link href="/benchmark" className="group mt-6 inline-flex items-center gap-1.5 text-sm font-medium text-foreground underline-offset-4 hover:underline">
            Full results and method <IconArrowRight size={15} className="transition-transform group-hover:translate-x-0.5" />
          </Link>
        </Reveal>
        <dl className="grid content-start gap-px overflow-hidden rounded-lg border border-(--hairline) bg-(--hairline) sm:grid-cols-3 lg:grid-cols-1">
          {figures.map(([value, label], i) => (
            <Reveal key={label} delay={i * 80} className="flex flex-col-reverse bg-surface px-6 py-5">
              <dt className="text-sm text-(--primary-3)">{label}</dt>
              <dd className="font-mono text-3xl font-semibold tracking-tight text-foreground">{value}</dd>
            </Reveal>
          ))}
        </dl>
      </div>
    </section>
  );
}

function CTA() {
  return (
    <section className="border-t border-(--hairline) bg-surface">
      <Reveal className="mx-auto max-w-5xl px-5 py-20 text-center">
        <h2 className={H2}>Bring your syllabus.</h2>
        <p className="mx-auto mt-3 max-w-md text-[16px] text-(--primary-2)">
          Create an account, open the sample course, or upload your own notes and papers.
        </p>
        <Link href="/register" className="group mt-7 inline-flex items-center gap-2 rounded-md bg-btn px-6 py-3 text-sm font-medium text-on-btn transition-opacity hover:opacity-90">
          Get started <IconArrowRight size={15} className="transition-transform group-hover:translate-x-0.5" />
        </Link>
      </Reveal>
    </section>
  );
}

function Footer() {
  return (
    <footer className="border-t border-(--hairline)">
      <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-x-6 gap-y-4 px-5 py-6 text-xs text-(--primary-3)">
        <span className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <span className="inline-flex items-center gap-2"><StudyMateMark size={14} /> StudyMate</span>
          <Link href="/benchmark" className="hover:text-foreground">Benchmark</Link>
          {REPO_PUBLIC && (
            <a href={REPO} className="hover:text-foreground" target="_blank" rel="noopener noreferrer">Source code</a>
          )}
        </span>
        <AuthorCredit />
      </div>
    </footer>
  );
}

export default function Landing() {
  const auth = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!auth.loading && auth.token) router.replace("/dashboard");
  }, [auth.loading, auth.token, router]);

  // Not while loading: visitors without a session (and the server render) get
  // the page at once. A restored session redirects as soon as it arrives.
  if (auth.token) {
    return (
      <div className="grid min-h-dvh place-items-center">
        <Spinner />
      </div>
    );
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <Nav />
      <WhatsNew />
      <main className="flex-1">
        <Hero />
        <Features />
        <HowItWorks />
        <Results />
        <CTA />
      </main>
      <Footer />
    </div>
  );
}
