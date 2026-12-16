"use client";
// Logged-out landing. Product-led instead of slogan-led: show the StudyMate
// workflow, measured RAG pipeline, and current stack without repeating oversized
// hero copy in every section.
import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { motion, useScroll, useTransform, useReducedMotion, useMotionValue, useSpring, type Variants } from "framer-motion";
import { useAuth } from "@/lib/auth";
import { useTheme } from "@/lib/theme";
import { Spinner } from "@/components/ui";
import { CountUp } from "@/components/motion";
import { StudyMateLogo, StudyMateMark } from "@/components/StudyMateLogo";
import {
  IconSun, IconMoon, IconMenu, IconX, IconUpload, IconCamera, IconFile,
  IconSparkles, IconTarget, IconShieldCheck, IconClipboard, IconCalendar,
  IconCpu, IconChart, IconBook, IconCheck,
} from "@/components/icons";
import * as api from "@/lib/api";

const EASE: [number, number, number, number] = [0.16, 1, 0.3, 1];

/* Editorial eyebrow label (uppercase, tracked) — used above every section title. */
const EYEBROW = "text-[12px] font-semibold uppercase tracking-[0.2em] text-[var(--lp-eyebrow)]";

/* Fade + rise into view on scroll. SSR-safe: the server HTML renders fully
   visible (no opacity-0 blank while JS loads); after hydration, only sections
   still below the fold get hidden and animate in when scrolled to. */
function Rise({ children, y = 60, delay = 0, className = "", amount = 0.4 }: {
  children: ReactNode; y?: number; delay?: number; className?: string; amount?: number;
}) {
  const reduce = useReducedMotion();
  const ref = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<"ssr" | "hidden" | "in">("ssr");
  useEffect(() => {
    const el = ref.current;
    if (!el || reduce) {
      setState("in");
      return;
    }
    const r = el.getBoundingClientRect();
    // Already on screen at hydration: leave it visible, skip the entrance.
    if (r.top < window.innerHeight && r.bottom > 0) {
      setState("in");
      return;
    }
    setState("hidden");
    const io = new IntersectionObserver(
      (es) => {
        if (es[0]?.isIntersecting) {
          setState("in");
          io.disconnect();
        }
      },
      { threshold: Math.min(amount, 0.35) },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [reduce, amount]);
  return (
    <div
      ref={ref}
      className={className}
      style={
        state === "ssr"
          ? undefined
          : {
              opacity: state === "hidden" ? 0 : 1,
              transform: state === "hidden" ? `translateY(${y}px)` : "none",
              transition: `opacity 0.9s cubic-bezier(0.16,1,0.3,1) ${delay}s, transform 0.9s cubic-bezier(0.16,1,0.3,1) ${delay}s`,
            }
      }
    >
      {children}
    </div>
  );
}

/* Thin top scroll-progress bar (Apple-style). */
function ScrollProgress() {
  const { scrollYProgress } = useScroll();
  const scaleX = useSpring(scrollYProgress, { stiffness: 120, damping: 30, restDelta: 0.001 });
  return <motion.div aria-hidden className="fixed inset-x-0 top-0 z-[60] h-[3px] origin-left bg-[var(--lp-fg)]" style={{ scaleX }} />;
}

/* Subtle magnetic + scale pull toward the cursor (off for reduced motion). */
function Magnetic({ children, className = "" }: { children: ReactNode; className?: string }) {
  const reduce = useReducedMotion();
  const ref = useRef<HTMLDivElement>(null);
  const mx = useMotionValue(0);
  const my = useMotionValue(0);
  const x = useSpring(mx, { stiffness: 200, damping: 15, mass: 0.3 });
  const y = useSpring(my, { stiffness: 200, damping: 15, mass: 0.3 });
  return (
    <motion.div
      ref={ref}
      className={className}
      style={reduce ? undefined : { x, y }}
      onMouseMove={(e) => {
        if (reduce || !ref.current) return;
        const r = ref.current.getBoundingClientRect();
        mx.set((e.clientX - (r.left + r.width / 2)) * 0.35);
        my.set((e.clientY - (r.top + r.height / 2)) * 0.35);
      }}
      onMouseLeave={() => { mx.set(0); my.set(0); }}
    >
      {children}
    </motion.div>
  );
}

/* ── Mockups ─────────────────────────────────────────────────────────────── */

function GlassFrame({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="overflow-hidden rounded-[20px] border border-[var(--lp-hair)] bg-[var(--lp-card)] shadow-[0_30px_90px_-30px_rgba(0,0,0,0.5)]">
      <div className="flex items-center gap-1.5 px-4 py-3">
        <span className="h-2.5 w-2.5 rounded-full bg-[var(--lp-hair)]" />
        <span className="h-2.5 w-2.5 rounded-full bg-[var(--lp-hair)]" />
        <span className="h-2.5 w-2.5 rounded-full bg-[var(--lp-hair)]" />
        <span className="ml-2 text-xs font-medium text-[var(--lp-muted)]">{label}</span>
      </div>
      <div className="border-t border-[var(--lp-hair)] bg-[var(--lp-card-2)] p-5">{children}</div>
    </div>
  );
}

function AnswerMockup() {
  return (
    <GlassFrame label="StudyMate · Operating Systems">
      <div className="space-y-4">
        <div className="flex justify-end">
          <div className="max-w-[78%] rounded-2xl rounded-br-md bg-[var(--lp-bubble)] px-4 py-2.5 text-[15px] text-[var(--lp-bubble-fg)] shadow-lg">
            What causes a deadlock, and how do I prevent one?
          </div>
        </div>
        <div className="max-w-[90%] space-y-3">
          <div className="rounded-2xl rounded-bl-md border border-[var(--lp-hair)] bg-[var(--lp-soft)] px-4 py-3 text-[15px] leading-relaxed text-[var(--lp-fg)]">
            A deadlock needs four conditions to hold at once — mutual exclusion, hold-and-wait, no
            preemption, and circular wait <span className="mx-0.5 rounded-[0.25em] bg-[var(--mark)] px-1 font-mono text-[12px] font-semibold text-[var(--mark-ink)]">[S1]</span>. Break any one to
            prevent it: request all resources up front to kill hold-and-wait <span className="mx-0.5 rounded-[0.25em] bg-[var(--mark)] px-1 font-mono text-[12px] font-semibold text-[var(--mark-ink)]">[S2]</span>.
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-[0.3em] bg-[var(--mark)] px-2.5 py-1 text-xs font-medium text-[var(--mark-ink)]">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"><path d="M20 6 9 17l-5-5" /></svg>
              Verified against your sources
            </span>
            <span className="rounded-full bg-[var(--lp-soft)] px-2.5 py-1 text-xs text-[var(--lp-muted)] ring-1 ring-inset ring-[var(--lp-hair)]"><span className="font-semibold text-[var(--lp-fg)]">S1</span> os-notes.pdf · p12</span>
            <span className="rounded-full bg-[var(--lp-soft)] px-2.5 py-1 text-xs text-[var(--lp-muted)] ring-1 ring-inset ring-[var(--lp-hair)]"><span className="font-semibold text-[var(--lp-fg)]">S2</span> 2023-endsem.pdf · p3</span>
          </div>
        </div>
      </div>
    </GlassFrame>
  );
}

function ScanMockup() {
  const reduce = useReducedMotion();
  return (
    <GlassFrame label="Scanned paper · OCR">
      <div className="flex items-center gap-5">
        <div className="relative h-40 w-32 shrink-0 overflow-hidden rounded-lg bg-[var(--lp-card-2)] ring-1 ring-[var(--lp-hair)]">
          <div className="space-y-2 p-3 opacity-50 blur-[1px]">
            {[90, 70, 80, 60, 75, 50].map((w, i) => <div key={i} className="h-1.5 rounded-full bg-[var(--lp-muted)]" style={{ width: `${w}%` }} />)}
          </div>
          <motion.div
            className="absolute inset-x-0 top-0 h-10"
            style={{ background: "linear-gradient(to bottom, transparent, var(--lp-scan), transparent)" }}
            animate={reduce ? undefined : { top: ["-10%", "100%"] }}
            transition={reduce ? undefined : { duration: 2.4, repeat: Infinity, ease: "easeInOut" }}
          />
        </div>
        <div className="space-y-2">
          {["“circular wait”", "“mutual exclusion”", "“no preemption”"].map((t) => (
            <div key={t} className="flex items-center gap-2 text-[15px] text-[var(--lp-fg)]">
              <span className="grid h-5 w-5 place-items-center rounded-full bg-[var(--lp-fg)] text-[11px] font-bold text-[var(--lp-bg)]">✓</span>
              {t} <span className="text-[var(--lp-muted)]">now searchable</span>
            </div>
          ))}
        </div>
      </div>
    </GlassFrame>
  );
}

function PlanMockup() {
  const days = [
    { d: "Mon", t: "Processes & threads", done: true },
    { d: "Tue", t: "Scheduling algorithms", done: true },
    { d: "Wed", t: "Deadlocks — practice quiz", done: false },
    { d: "Thu", t: "Memory & paging", done: false },
  ];
  return (
    <GlassFrame label="Your 7-day plan · OS endsem">
      <div className="space-y-2.5">
        {days.map((x) => (
          <div key={x.d} className="flex items-center gap-3 rounded-xl border border-[var(--lp-hair)] bg-[var(--lp-soft)] px-3 py-2.5">
            <span className="w-9 text-xs font-semibold text-[var(--lp-muted)]">{x.d}</span>
            <span className="flex-1 text-[15px] text-[var(--lp-fg)]">{x.t}</span>
            <span className="h-4 w-4 rounded-full ring-1 ring-inset ring-[var(--lp-hair)]" style={x.done ? { background: "var(--lp-fg)" } : undefined} />
          </div>
        ))}
      </div>
    </GlassFrame>
  );
}

/* ── Sections ────────────────────────────────────────────────────────────── */

function Nav() {
  const reduce = useReducedMotion();
  const { theme, toggle } = useTheme();
  const [open, setOpen] = useState(false);
  const links: [string, string][] = [
    ["#current-build", "Build"],
    ["#toolkit", "Toolkit"],
    ["#how", "How it works"],
    ["#specs", "Results"],
  ];
  return (
    <motion.header
      className="fixed inset-x-0 top-0 z-50 border-b border-[var(--lp-hair)] bg-[var(--lp-nav)] backdrop-blur-xl backdrop-saturate-150"
      initial={false}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.6, ease: EASE }}
    >
      <nav className="mx-auto flex h-12 max-w-[1024px] items-center justify-between px-5 text-[var(--lp-fg)]">
        <StudyMateLogo size={22} className="transition-opacity hover:opacity-70" />
        <div className="hidden items-center gap-8 text-[13px] text-[var(--lp-muted)] sm:flex">
          {links.map(([h, l]) => (
            <a key={h} href={h} className="transition-opacity hover:opacity-60">{l}</a>
          ))}
        </div>
        <div className="flex items-center gap-3 text-[13px] sm:gap-4">
          <button
            onClick={toggle}
            aria-label="Toggle light/dark mode"
            className="grid h-8 w-8 cursor-pointer place-items-center rounded-full text-[var(--lp-muted)] transition-colors hover:text-[var(--lp-fg)]"
          >
            {theme === "dark" ? <IconSun size={16} /> : <IconMoon size={16} />}
          </button>
          <Link href="/login" className="hidden text-[var(--lp-muted)] transition-opacity hover:opacity-60 sm:inline">Sign in</Link>
          <Link href="/register" className="rounded-full bg-[var(--lp-btn)] px-3.5 py-1 font-medium text-[var(--lp-btn-fg)] transition-transform hover:scale-[1.03]">Get started</Link>
          <button
            onClick={() => setOpen((o) => !o)}
            aria-label="Menu"
            aria-expanded={open}
            className="grid h-8 w-8 cursor-pointer place-items-center rounded-full text-[var(--lp-fg)] sm:hidden"
          >
            {open ? <IconX size={18} /> : <IconMenu size={18} />}
          </button>
        </div>
      </nav>
      {open && (
        <div className="border-t border-[var(--lp-hair)] px-5 py-2 sm:hidden">
          <div className="flex flex-col">
            {links.map(([h, l]) => (
              <a key={h} href={h} onClick={() => setOpen(false)} className="rounded-lg px-2 py-2.5 text-[15px] text-[var(--lp-fg)] transition-colors hover:bg-[var(--lp-soft)]">{l}</a>
            ))}
            <Link href="/login" onClick={() => setOpen(false)} className="rounded-lg px-2 py-2.5 text-[15px] text-[var(--lp-fg)] transition-colors hover:bg-[var(--lp-soft)]">Sign in</Link>
          </div>
        </div>
      )}
    </motion.header>
  );
}

function Hero() {
  const reduce = useReducedMotion();
  const ref = useRef<HTMLDivElement>(null);
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start start", "end start"] });
  const y = useTransform(scrollYProgress, [0, 1], [0, reduce ? 0 : 120]);
  const fade = useTransform(scrollYProgress, [0, 0.8], [1, 0]);

  const stagger: Variants = { show: { transition: { staggerChildren: 0.16, delayChildren: 0.1 } } };
  const item: Variants = { hidden: { opacity: 0, y: 28 }, show: { opacity: 1, y: 0, transition: { duration: 0.9, ease: EASE } } };

  return (
    <section ref={ref} className="relative flex min-h-screen flex-col items-center justify-center px-5 pt-20 text-center">
      {/* initial={false}: the hero must be readable in the SSR HTML itself —
          no hidden-until-hydration stagger on the most important content. */}
      <motion.div variants={stagger} initial={false} animate="show" style={reduce ? undefined : { y, opacity: fade }} className="flex flex-col items-center">
        <motion.p variants={item} className={`mb-5 ${EYEBROW}`}>
          Plain-Python RAG study workspace
        </motion.p>
        <motion.h1 variants={item} className="text-[clamp(3.25rem,12vw,7.5rem)] font-semibold leading-[0.95] tracking-[-0.04em] text-[var(--lp-fg)]">
          StudyMate
        </motion.h1>
        <motion.p variants={item} className="mt-6 max-w-[640px] text-[clamp(1.3rem,3vw,1.9rem)] font-medium leading-snug text-[var(--lp-fg)]">
          Upload notes, scans, and past papers.<br className="hidden sm:block" /> Get answers with page-level citations.
        </motion.p>
        <motion.div variants={item} className="mt-8 flex flex-wrap items-center justify-center gap-3 text-[15px]">
          <Link
            href="/register"
            className="inline-flex items-center gap-2 rounded-full bg-[var(--lp-btn)] px-5 py-2.5 font-medium text-[var(--lp-btn-fg)] transition-transform hover:scale-[1.03]"
          >
            Start with your material <span aria-hidden>›</span>
          </Link>
          <Link
            href="/benchmark"
            className="inline-flex items-center gap-2 rounded-full border border-[var(--lp-hair)] bg-[var(--lp-soft)] px-5 py-2.5 font-medium text-[var(--lp-fg)] transition-colors hover:bg-[var(--lp-card)]"
          >
            View benchmark <span aria-hidden>›</span>
          </Link>
        </motion.div>
        <motion.div variants={item} className="mt-8">
          <Link
            href="/benchmark"
            className="group inline-flex flex-wrap items-center justify-center gap-x-2.5 gap-y-1 rounded-full border border-[var(--lp-hair)] bg-[var(--lp-soft)] px-4 py-1.5 text-[13px] text-[var(--lp-muted)] transition-colors hover:text-[var(--lp-fg)]"
          >
            <span className="font-semibold text-[var(--lp-fg)]">0.98 hit-rate@3</span>
            <span className="hidden h-3 w-px bg-[var(--lp-hair)] sm:inline-block" />
            <span className="font-semibold text-[var(--lp-fg)]">0.96 MRR</span>
            <span className="hidden sm:inline">· hybrid search + reranker on 86 eval questions</span>
            <span aria-hidden className="transition-transform group-hover:translate-x-0.5">›</span>
          </Link>
        </motion.div>
      </motion.div>

      {/* Hero mockup emerging from darkness */}
      <motion.div
        className="relative mt-16 w-full max-w-3xl"
        initial={false}
        animate={{ opacity: 1, scale: 1, filter: "blur(0px)" }}
        transition={{ duration: 1.1, ease: EASE, delay: 0.9 }}
      >
        <div className="pointer-events-none absolute -inset-x-16 -top-16 bottom-0 -z-10 blur-3xl" style={{ background: "radial-gradient(55% 45% at 50% 35%, var(--lp-glow), transparent 70%)" }} />
        <motion.div
          animate={reduce ? undefined : { y: [0, -10, 0] }}
          transition={reduce ? undefined : { repeat: Infinity, duration: 6, ease: "easeInOut" }}
        >
          <AnswerMockup />
        </motion.div>
        <div className="pointer-events-none absolute inset-x-0 -bottom-px h-28 bg-gradient-to-b from-transparent to-[var(--lp-bg)]" />
      </motion.div>
    </section>
  );
}

function ProjectSnapshot() {
  const cards = [
    {
      icon: <IconUpload size={20} />,
      label: "Inputs",
      value: "PDFs and images",
      detail: "Text PDFs use pypdf; scans and photos fall back to RapidOCR.",
    },
    {
      icon: <IconCpu size={20} />,
      label: "Retrieval",
      value: "Hybrid RAG",
      detail: "bge-small embeddings, keyword search, RRF fusion, and cross-encoder reranking.",
    },
    {
      icon: <IconBook size={20} />,
      label: "Storage",
      value: "Postgres + pgvector",
      detail: "Vectors, metadata, conversations, and uploaded file bytes survive rebuilds.",
    },
    {
      icon: <IconChart size={20} />,
      label: "Measured",
      value: "0.98 hit-rate@3",
      detail: "Reranking lifts MRR to 0.96 on the current 86-question eval set.",
    },
  ];

  return (
    <section id="current-build" className="mx-auto max-w-[1024px] px-5 pb-[clamp(4rem,9vw,7rem)]">
      <Rise className="grid gap-8 lg:grid-cols-[0.9fr_1.4fr]">
        <div className="flex flex-col justify-between gap-6">
          <div>
            <p className={`mb-3 ${EYEBROW}`}>Current project info</p>
            <h2 className="text-[clamp(1.9rem,4vw,2.8rem)] font-semibold leading-[1.05] tracking-[-0.025em] text-[var(--lp-fg)]">
              A working study app, not a mock landing page.
            </h2>
            <p className="mt-4 text-[16px] leading-relaxed text-[var(--lp-muted)]">
              The frontend is Next.js 16 and React 19. The API is FastAPI, backed by SQLAlchemy,
              Postgres/pgvector, Groq models, JWT auth, Google OAuth, and streaming chat over SSE.
            </p>
          </div>
          <Link
            href="/benchmark"
            className="inline-flex w-fit items-center gap-2 rounded-full border border-[var(--lp-hair)] bg-[var(--lp-soft)] px-4 py-2 text-[14px] font-medium text-[var(--lp-fg)] transition-colors hover:bg-[var(--lp-bubble)] hover:text-[var(--lp-bubble-fg)]"
          >
            Read the benchmark <span aria-hidden>›</span>
          </Link>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          {cards.map((card) => (
            <div key={card.label} className="rounded-[18px] border border-[var(--lp-hair)] bg-[var(--lp-card-2)] p-4">
              <div className="mb-4 flex items-center justify-between gap-3">
                <span className="grid h-10 w-10 place-items-center rounded-2xl bg-[var(--lp-soft)] text-[var(--lp-fg)] ring-1 ring-inset ring-[var(--lp-hair)]">
                  {card.icon}
                </span>
                <span className="font-mono text-[11px] uppercase tracking-[0.16em] text-[var(--lp-muted)]">
                  {card.label}
                </span>
              </div>
              <h3 className="text-[18px] font-semibold text-[var(--lp-fg)]">{card.value}</h3>
              <p className="mt-2 text-[14px] leading-relaxed text-[var(--lp-muted)]">{card.detail}</p>
            </div>
          ))}
        </div>
      </Rise>
    </section>
  );
}

function Feature({ id, eyebrow, title, body, image, flip = false, children }: {
  id?: string; eyebrow?: string; title: ReactNode; body: string; image?: string; flip?: boolean; children: ReactNode;
}) {
  const reduce = useReducedMotion();
  const titleCls = "text-[clamp(1.9rem,4.5vw,3.25rem)] font-semibold leading-[1.06] tracking-[-0.025em] text-[var(--lp-fg)]";
  return (
    <section id={id} className="mx-auto grid max-w-[1024px] items-center gap-10 px-5 py-[clamp(5.5rem,13vw,11rem)] md:grid-cols-2 md:gap-14">
      <Rise y={40} className={flip ? "md:order-2" : ""}>
        <div>
          {eyebrow && <p className={`mb-3 ${EYEBROW}`}>{eyebrow}</p>}
          <h2 className={titleCls}>{title}</h2>
          <p className="mt-5 max-w-md text-[18px] leading-relaxed text-[var(--lp-muted)]">{body}</p>
        </div>
      </Rise>
      <motion.div
        className={flip ? "md:order-1" : ""}
        initial={reduce ? false : { opacity: 0, x: flip ? -50 : 50 }}
        whileInView={{ opacity: 1, x: 0 }}
        viewport={{ once: true, amount: 0.3 }}
        transition={{ duration: 0.9, ease: EASE }}
      >
        {image ? (
          <div
            className="relative overflow-hidden rounded-[28px] bg-cover bg-center shadow-[0_40px_120px_-30px_rgba(0,0,0,0.55)]"
            style={{ backgroundImage: `url(${image})` }}
          >
            <div className="bg-gradient-to-br from-black/45 to-black/25 p-6 sm:p-9">{children}</div>
          </div>
        ) : (
          children
        )}
      </motion.div>
    </section>
  );
}

/* "How it works" — the RAG pipeline, animating in step by step. */
function Pipeline() {
  const reduce = useReducedMotion();
  const steps = [
    { icon: <IconUpload size={22} />, t: "Upload", d: "Notes & past papers" },
    { icon: <IconCamera size={22} />, t: "OCR", d: "Read scanned pages" },
    { icon: <IconFile size={22} />, t: "Chunk", d: "Whole-sentence passages" },
    { icon: <IconSparkles size={22} />, t: "Search", d: "Meaning + keywords, fused" },
    { icon: <IconTarget size={22} />, t: "Rerank", d: "Surface the best sources" },
    { icon: <IconShieldCheck size={22} />, t: "Answer", d: "Cited & self-checked" },
  ];
  const container: Variants = { hidden: {}, show: { transition: { staggerChildren: reduce ? 0 : 0.12 } } };
  const node: Variants = { hidden: { opacity: reduce ? 1 : 0, y: reduce ? 0 : 18 }, show: { opacity: 1, y: 0, transition: { duration: 0.55, ease: EASE } } };
  return (
    <section id="how" className="mx-auto max-w-[1024px] px-5 py-[clamp(6rem,14vw,12rem)]">
      <Rise className="mb-14 text-center">
        <p className={`mb-3 ${EYEBROW}`}>How it works</p>
        <h2 className="text-[clamp(2.2rem,5.5vw,3.75rem)] font-semibold tracking-[-0.03em] text-[var(--lp-fg)]">From PDF to cited answer.</h2>
        <p className="mx-auto mt-4 max-w-xl text-[19px] leading-relaxed text-[var(--lp-muted)]">A real retrieval pipeline — every step runs over your own material, end to end.</p>
      </Rise>
      <motion.ol
        variants={container}
        initial={reduce ? false : "hidden"}
        whileInView="show"
        viewport={{ once: true, amount: 0.3 }}
        className="flex flex-col gap-3 md:flex-row md:items-start md:gap-0"
      >
        {steps.map((s, i) => (
          <Fragment key={s.t}>
            <motion.li variants={node} className="flex items-center gap-4 md:flex-1 md:flex-col md:gap-3 md:text-center">
              <span className="grid h-14 w-14 shrink-0 place-items-center rounded-2xl border border-[var(--lp-hair)] bg-[var(--lp-soft)] text-[var(--lp-fg)]">
                {s.icon}
              </span>
              <div>
                <p className="text-[15px] font-semibold text-[var(--lp-fg)]">{s.t}</p>
                <p className="text-[13px] text-[var(--lp-muted)]">{s.d}</p>
              </div>
            </motion.li>
            {i < steps.length - 1 && (
              <motion.div variants={node} aria-hidden className="flex items-center text-[var(--lp-muted)] md:h-14 md:justify-center">
                <span className="ml-[27px] md:hidden">↓</span>
                <span className="hidden md:inline">→</span>
              </motion.div>
            )}
          </Fragment>
        ))}
      </motion.ol>
    </section>
  );
}

/* Reliability details. This replaces the old full-screen slogan scrub with
   concrete product behavior users can trust. */
function StickyShowcase() {
  const checks = [
    {
      icon: <IconTarget size={21} />,
      k: "Retrieval trace",
      s: "Each query logs timings, candidate counts, rerank scores, and what the relevance floor removed.",
    },
    {
      icon: <IconShieldCheck size={21} />,
      k: "Verifier pass",
      s: "Answers are checked against the retrieved sources; unsupported drafts get one bounded revision.",
    },
    {
      icon: <IconCheck size={21} />,
      k: "Honest fallback",
      s: "If hybrid search and one query rewrite still find nothing, StudyMate returns a deterministic not-found answer.",
    },
  ];

  return (
    <section id="showcase" className="border-y border-[var(--lp-hair)] bg-[var(--lp-bg-alt)]">
      <div className="mx-auto grid max-w-[1024px] gap-10 px-5 py-[clamp(5rem,12vw,9rem)] lg:grid-cols-[0.85fr_1.4fr]">
        <Rise>
          <p className={`mb-3 ${EYEBROW}`}>Trust model</p>
          <h2 className="text-[clamp(1.9rem,4.5vw,3.1rem)] font-semibold leading-[1.06] tracking-[-0.025em] text-[var(--lp-fg)]">
            The app shows its work.
          </h2>
          <p className="mt-4 text-[17px] leading-relaxed text-[var(--lp-muted)]">
            The retrieval stack is observable and bounded. It tries to recover from weak queries,
            then refuses cleanly when your material does not contain an answer.
          </p>
        </Rise>
        <div className="grid gap-3">
          {checks.map((check, i) => (
            <Rise key={check.k} delay={i * 0.08}>
              <div className="flex gap-4 rounded-[18px] border border-[var(--lp-hair)] bg-[var(--lp-card)] p-4">
                <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-[var(--lp-soft)] text-[var(--lp-fg)] ring-1 ring-inset ring-[var(--lp-hair)]">
                  {check.icon}
                </span>
                <div>
                  <h3 className="text-[17px] font-semibold text-[var(--lp-fg)]">{check.k}</h3>
                  <p className="mt-1.5 text-[14px] leading-relaxed text-[var(--lp-muted)]">{check.s}</p>
                </div>
              </div>
            </Rise>
          ))}
        </div>
      </div>
    </section>
  );
}

/* Deployment snapshot. A compact factual band instead of another oversized hero. */
function ImageBand() {
  const items = [
    { k: "Frontend", v: "Next.js 16 on Vercel", d: "App Router, React 19, Tailwind CSS v4, SSE client." },
    { k: "Backend", v: "FastAPI on Hugging Face Spaces", d: "Model warmup, rate limits, document recovery, streaming chat." },
    { k: "Database", v: "Neon Postgres + pgvector", d: "Knowledge bases, chunks, vectors, messages, and source files." },
  ];

  return (
    <section id="deployment" className="bg-[var(--lp-fg)] text-[var(--lp-bg)]">
      <div className="mx-auto grid max-w-[1024px] gap-10 px-5 py-[clamp(5rem,12vw,9rem)] lg:grid-cols-[0.85fr_1.4fr]">
        <Rise>
          <p className="mb-3 text-[12px] font-semibold uppercase tracking-[0.2em] text-[var(--lp-bg)]/60">Current deployment</p>
          <h2 className="text-[clamp(1.9rem,4.5vw,3.1rem)] font-semibold leading-[1.06] tracking-[-0.025em]">
            Built around the live demo stack.
          </h2>
          <p className="mt-4 text-[17px] leading-relaxed text-[var(--lp-bg)]/72">
            The product page now reflects the actual implementation: durable vectors, OCR ingestion,
            streamed answers, model selection, and benchmarked retrieval.
          </p>
        </Rise>
        <div className="divide-y divide-[var(--lp-bg)]/20">
          {items.map((item) => (
            <Rise key={item.k}>
              <div className="grid gap-2 py-5 sm:grid-cols-[9rem_1fr]">
                <span className="font-mono text-[12px] uppercase tracking-[0.18em] text-[var(--lp-bg)]/50">{item.k}</span>
                <div>
                  <h3 className="text-[18px] font-semibold">{item.v}</h3>
                  <p className="mt-1 text-[14px] leading-relaxed text-[var(--lp-bg)]/68">{item.d}</p>
                </div>
              </div>
            </Rise>
          ))}
        </div>
      </div>
    </section>
  );
}

function Stats({ site }: { site: api.SiteStats | null }) {
  const numeric: { value: number; suffix: string; label: string }[] = site
    ? [
        { value: site.total_users, suffix: "+", label: "learners" },
        { value: site.total_questions, suffix: "+", label: "questions answered" },
      ]
    : [];
  const text: { value: string; label: string }[] = [
    { value: "100%", label: "grounded in your material" },
    { value: "[S1]", label: "every claim cited to a page" },
    ...(site ? [] : [{ value: "OCR", label: "reads scanned PDFs" }, { value: "24/7", label: "always on, on the free tier" }]),
  ];

  return (
    <section id="specs" className="mx-auto max-w-[1024px] px-5 py-[clamp(6rem,14vw,12rem)]">
      <Rise className="mb-16 text-center">
        <h2 className="text-[clamp(2rem,5vw,3.35rem)] font-semibold tracking-[-0.025em] text-[var(--lp-fg)]">Measured, not guessed.</h2>
        <p className="mx-auto mt-4 max-w-lg text-[18px] leading-relaxed text-[var(--lp-muted)]">
          Retrieval quality, citations, OCR, and site activity are visible instead of hidden behind vague AI claims.
        </p>
      </Rise>
      <div className="grid grid-cols-2 gap-x-6 gap-y-14 text-center md:grid-cols-4">
        {numeric.map((s, i) => (
          <Rise key={s.label} delay={i * 0.12}>
            <div className="text-[clamp(2.5rem,6vw,3.75rem)] font-semibold tracking-[-0.03em] text-[var(--lp-fg)]">
              <CountUp value={s.value} />{s.suffix}
            </div>
            <p className="mt-2 text-[15px] text-[var(--lp-muted)]">{s.label}</p>
          </Rise>
        ))}
        {text.map((s, i) => (
          <Rise key={s.label} delay={(numeric.length + i) * 0.12}>
            <div className="text-[clamp(2.5rem,6vw,3.75rem)] font-semibold tracking-[-0.03em] text-[var(--lp-fg)]">{s.value}</div>
            <p className="mt-2 text-[15px] text-[var(--lp-muted)]">{s.label}</p>
          </Rise>
        ))}
      </div>
    </section>
  );
}

function CTA() {
  return (
    <section className="relative w-full overflow-hidden">
      <div aria-hidden className="absolute inset-0 bg-cover bg-center" style={{ backgroundImage: "url(https://images.unsplash.com/photo-1513258496099-48168024aec0?auto=format&fit=crop&w=1600&q=70)" }} />
      <div aria-hidden className="absolute inset-0 bg-black/72" />
      <div className="relative z-10 mx-auto max-w-[1024px] px-5 py-[clamp(7rem,16vw,13rem)] text-center">
        <Rise>
          <h2 className="text-[clamp(2.4rem,7vw,4.8rem)] font-semibold leading-[1.04] tracking-[-0.035em] text-white">
            Bring your syllabus.
          </h2>
          <p className="mx-auto mt-4 max-w-xl text-[clamp(1.1rem,2.8vw,1.6rem)] font-medium leading-relaxed text-white/75">
            Create an account, try the sample course, or upload your own notes and papers.
          </p>
          <div className="mt-9 flex flex-wrap justify-center gap-3">
            <Magnetic className="inline-block">
              <Link
                href="/register"
                className="inline-flex items-center gap-2 rounded-full bg-white px-7 py-3.5 text-[17px] font-medium text-black transition-all hover:scale-[1.04] hover:shadow-[0_0_40px_-4px_rgba(255,255,255,0.4)]"
              >
                Get started free <span aria-hidden>›</span>
              </Link>
            </Magnetic>
            <Link
              href="/benchmark"
              className="inline-flex items-center gap-2 rounded-full border border-white/25 bg-white/10 px-7 py-3.5 text-[17px] font-medium text-white backdrop-blur-sm transition-colors hover:bg-white/18"
            >
              Check retrieval results <span aria-hidden>›</span>
            </Link>
          </div>
        </Rise>
      </div>
    </section>
  );
}

function Footer() {
  const reduce = useReducedMotion();
  const cols = [
    { h: "Product", links: ["Documents", "Chat", "Study tools", "Benchmark"] },
    { h: "Stack", links: ["Next.js 16", "FastAPI", "Postgres + pgvector", "Groq"] },
    { h: "Account", links: ["Sign in", "Create account", "Dashboard"] },
    { h: "Trust", links: ["Citations", "OCR", "Self-check", "Not found"] },
  ];
  return (
    <footer className="relative overflow-hidden border-t border-[var(--lp-hair)] bg-[var(--lp-bg)] px-5 pt-16">
      <div className="mx-auto grid max-w-[1024px] grid-cols-2 gap-10 md:grid-cols-4">
        {cols.map((c) => (
          <div key={c.h}>
            <h3 className="mb-3 text-[13px] font-semibold text-[var(--lp-fg)]">{c.h}</h3>
            <ul className="space-y-2.5">
              {c.links.map((l) => <li key={l}><span className="text-[13px] text-[var(--lp-muted)]">{l}</span></li>)}
            </ul>
          </div>
        ))}
      </div>
      <div className="mx-auto mt-12 flex max-w-[1024px] items-center gap-2 border-t border-[var(--lp-hair)] pt-6 text-[12px] text-[var(--lp-muted)]">
        <StudyMateMark size={15} />
        StudyMate - grounded RAG over your own notes, scans, and past papers.
      </div>
      {/* Unique oversized brand wordmark — wipes up into view, bleeds off the bottom. */}
      <div className="pointer-events-none mt-6 select-none overflow-hidden text-center">
        <motion.span
          aria-hidden
          className="block translate-y-[14%] bg-gradient-to-b from-[var(--lp-fg)] to-transparent bg-clip-text text-[clamp(4rem,24vw,17rem)] font-bold leading-[0.78] tracking-[-0.04em] text-transparent opacity-[0.07]"
          initial={reduce ? false : { y: "70%" }}
          whileInView={reduce ? undefined : { y: "14%" }}
          viewport={{ once: true, amount: 0.3 }}
          transition={{ duration: 1.1, ease: EASE }}
        >
          StudyMate
        </motion.span>
      </div>
    </footer>
  );
}

/* Bento grid (Samsung/Apple-style): the whole toolkit as variable-size tiles —
   one image-first hero tile, icon cards, and a wide benchmark bar. Monochrome,
   with a subtle lift + image-zoom on hover. */
function BentoTile({ icon, title, body, className = "" }: {
  icon: ReactNode; title: string; body: string; className?: string;
}) {
  return (
    <div
      className={`group relative flex flex-col overflow-hidden rounded-[24px] border border-[var(--lp-hair)] bg-[var(--lp-card)] p-6 transition-all duration-300 hover:-translate-y-1 hover:border-[var(--lp-fg)]/20 hover:shadow-[0_28px_70px_-32px_rgba(0,0,0,0.55)] ${className}`}
      onMouseMove={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        e.currentTarget.style.setProperty("--mx", `${e.clientX - r.left}px`);
        e.currentTarget.style.setProperty("--my", `${e.clientY - r.top}px`);
      }}
    >
      {/* Cursor-follow spotlight (about.google-style) — a soft glow that tracks the pointer. */}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 opacity-0 transition-opacity duration-300 group-hover:opacity-100"
        style={{ background: "radial-gradient(260px circle at var(--mx, 50%) var(--my, 50%), var(--lp-glow), transparent 70%)" }}
      />
      <span className="relative z-10 grid h-11 w-11 place-items-center rounded-2xl border border-[var(--lp-hair)] bg-[var(--lp-soft)] text-[var(--lp-fg)] transition-transform duration-300 group-hover:scale-110">
        {icon}
      </span>
      <h3 className="relative z-10 mt-5 text-[19px] font-semibold tracking-[-0.01em] text-[var(--lp-fg)]">{title}</h3>
      <p className="relative z-10 mt-2 text-[15px] leading-relaxed text-[var(--lp-muted)]">{body}</p>
    </div>
  );
}

function BentoGrid() {
  return (
    <section id="toolkit" className="mx-auto max-w-[1024px] px-5 py-[clamp(5rem,12vw,10rem)]">
      <Rise className="mb-12 text-center">
        <p className={`mb-3 ${EYEBROW}`}>Everything in one place</p>
        <h2 className="text-[clamp(2.2rem,5.5vw,3.75rem)] font-semibold tracking-[-0.03em] text-[var(--lp-fg)]">
          One workspace for the whole exam.
        </h2>
        <p className="mx-auto mt-4 max-w-xl text-[19px] leading-relaxed text-[var(--lp-muted)]">
          From the first upload to the night before the paper — every tool reads only your material.
        </p>
      </Rise>

      <div className="grid grid-cols-1 gap-4 md:auto-rows-[208px] md:grid-cols-3">
        {/* Hero tile — image-first (Samsung/Google) */}
        <Link
          href="/register"
          className="group relative flex min-h-[360px] flex-col justify-end overflow-hidden rounded-[24px] border border-[var(--lp-hair)] bg-[var(--lp-card)] md:col-span-2 md:row-span-2 md:min-h-0"
        >
          <div
            aria-hidden
            className="absolute inset-0 bg-cover bg-center transition-transform duration-700 group-hover:scale-105"
            style={{ backgroundImage: "url(https://images.unsplash.com/photo-1499750310107-5fef28a66643?auto=format&fit=crop&w=1200&q=70)" }}
          />
          <div aria-hidden className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/45 to-black/10" />
          <div className="relative z-10 p-7">
            <div className="mb-4 inline-flex flex-wrap items-center gap-2 text-[12px]">
              <span className="rounded-full bg-white/15 px-2.5 py-1 font-medium text-white ring-1 ring-inset ring-white/25 backdrop-blur-sm">Grounded answer</span>
              <span className="rounded-full bg-white/15 px-2.5 py-1 text-white/90 ring-1 ring-inset ring-white/25 backdrop-blur-sm"><span className="font-semibold">S1</span> os-notes.pdf · p12</span>
            </div>
            <h3 className="text-[clamp(1.6rem,3.5vw,2.4rem)] font-semibold leading-[1.08] tracking-[-0.02em] text-white">
              Cited answers from your own notes.
            </h3>
            <p className="mt-3 max-w-md text-[16px] leading-relaxed text-white/75">
              Ask in plain English. Every claim links back to the exact page — and when a search
              comes up empty, StudyMate rephrases and retries before honestly saying &quot;not found&quot;.
            </p>
            <span className="mt-5 inline-flex items-center gap-1.5 text-[15px] font-medium text-white">
              Start free <span aria-hidden className="transition-transform group-hover:translate-x-1">›</span>
            </span>
          </div>
        </Link>

        <BentoTile icon={<IconCamera size={22} />} title="Reads scanned papers" body="Built-in OCR turns image-only PDFs into text you can search, quote and cite." />
        <BentoTile icon={<IconShieldCheck size={22} />} title="Self-checked" body="An agent verifies every claim against your sources, and revises before you see it." />
        <BentoTile icon={<IconTarget size={22} />} title="Exam insights" body="Mines your past papers for the highest-yield topics, so you study what's tested." />
        <BentoTile icon={<IconClipboard size={22} />} title="Scored quizzes" body="Generate practice questions from your notes and get graded instantly." />
        <BentoTile icon={<IconCalendar size={22} />} title="Day-by-day plans" body="A revision schedule built around your syllabus and exam date." />

        {/* Wide benchmark bar — dual-CTA pattern (Samsung) */}
        <Link
          href="/benchmark"
          className="group flex flex-col items-start justify-center gap-4 rounded-[24px] border border-[var(--lp-hair)] bg-[var(--lp-card)] p-7 transition-all duration-300 hover:-translate-y-1 hover:border-[var(--lp-fg)]/20 hover:shadow-[0_28px_70px_-32px_rgba(0,0,0,0.55)] sm:flex-row sm:items-center sm:justify-between md:col-span-3"
        >
          <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1">
            <span className="text-[clamp(2rem,5vw,3rem)] font-semibold tracking-[-0.03em] text-[var(--lp-fg)]">
              <CountUp value={98} />%<span className="ml-1.5 align-middle text-[15px] font-medium text-[var(--lp-muted)]">hit-rate@3</span>
            </span>
            <span className="text-[clamp(2rem,5vw,3rem)] font-semibold tracking-[-0.03em] text-[var(--lp-fg)]">
              0.96<span className="ml-1.5 align-middle text-[15px] font-medium text-[var(--lp-muted)]">MRR</span>
            </span>
            <span className="text-[15px] text-[var(--lp-muted)]">measured on an 86-question held-out set</span>
          </div>
          <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-[var(--lp-hair)] bg-[var(--lp-soft)] px-4 py-2 text-[14px] font-medium text-[var(--lp-fg)] transition-colors group-hover:bg-[var(--lp-bubble)] group-hover:text-[var(--lp-bubble-fg)]">
            See the benchmark <span aria-hidden className="transition-transform group-hover:translate-x-1">›</span>
          </span>
        </Link>
      </div>
    </section>
  );
}

export default function Landing() {
  const auth = useAuth();
  const router = useRouter();
  const [site, setSite] = useState<api.SiteStats | null>(null);

  useEffect(() => {
    if (!auth.loading && auth.token) router.replace("/dashboard");
  }, [auth.loading, auth.token, router]);

  useEffect(() => {
    api.recordVisit().then(setSite).catch(() => {});
  }, []);

  if (auth.loading || auth.token) {
    return (
      <div className="lp grid min-h-screen place-items-center bg-[var(--lp-bg)]">
        <Spinner />
      </div>
    );
  }

  return (
    <main className="lp relative min-h-screen bg-[var(--lp-bg)] text-[var(--lp-fg)]">
      {/* Mask the global layout aurora/coral background — this page is its own
          monochrome theme. Fixed so it covers the viewport at every scroll
          position; sits above the aurora (z -10) but behind all page content. */}
      <div aria-hidden className="pointer-events-none fixed inset-0 -z-[5] bg-[var(--lp-bg)]" />
      <ScrollProgress />
      <Nav />
      <Hero />
      <ProjectSnapshot />
      <Feature
        id="features"
        eyebrow="Grounded answers"
        title={<>Citations first.</>}
        body="Every answer is built from retrieved chunks in your knowledge base, then returned with clickable [S1] source tags and exact page previews."
        image="https://images.unsplash.com/photo-1488190211105-8b0e65b80b4e?auto=format&fit=crop&w=1200&q=70"
      >
        <AnswerMockup />
      </Feature>
      <Feature
        id="f2"
        eyebrow="Built-in OCR"
        title={<>Scans count too.</>}
        body="Text-layer PDFs are extracted directly. Image-only papers and photos are rendered and OCR'd so old exam material can still be searched."
        image="https://images.unsplash.com/photo-1497633762265-9d179a990aa6?auto=format&fit=crop&w=1200&q=70"
        flip
      >
        <ScanMockup />
      </Feature>
      <Feature
        id="f3"
        eyebrow="Plan & practise"
        title={<>Tools after retrieval.</>}
        body="Exam insights, scored quizzes, practice questions, and study plans all read from the same uploaded course material."
        image="https://images.unsplash.com/photo-1503676260728-1c00da094a0b?auto=format&fit=crop&w=1200&q=70"
      >
        <PlanMockup />
      </Feature>
      <BentoGrid />
      <Pipeline />
      <StickyShowcase />
      <ImageBand />
      <Stats site={site} />
      <CTA />
      <Footer />
    </main>
  );
}
