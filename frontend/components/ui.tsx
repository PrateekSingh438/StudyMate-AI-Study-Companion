"use client";
// Small set of reusable, styled primitives so the pages stay readable. Plain
// Tailwind + the Marker & Pen tokens from globals.css — no component library.
import { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode } from "react";

type Variant = "primary" | "accent" | "secondary" | "ghost" | "danger";

const VARIANTS: Record<Variant, string> = {
  // Solid ink button.
  primary: "bg-(--btn) text-(--on-btn) hover:opacity-90 disabled:opacity-50",
  // Marker accent — a highlighter field behind ink, never yellow text.
  accent: "bg-mark text-mark-ink hover:brightness-95 disabled:opacity-50",
  secondary:
    "border border-(--hairline) bg-surface text-(--primary-2) hover:border-(--primary-3) hover:text-foreground disabled:opacity-50",
  ghost: "text-(--primary-2) hover:bg-(--soft) hover:text-foreground disabled:opacity-50",
  danger: "text-pen hover:bg-(--pen)/10 disabled:opacity-50",
};

export function Button({
  variant = "primary",
  className = "",
  children,
  ...props
}: { variant?: Variant } & ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      className={`inline-flex cursor-pointer items-center justify-center gap-2 rounded-md px-4 py-2 text-sm font-medium transition-all duration-200 active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-mark focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:cursor-not-allowed disabled:active:scale-100 ${VARIANTS[variant]} ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}

export function Input({ className = "", ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={`w-full rounded-md border border-(--hairline) bg-surface px-3.5 py-2.5 text-sm text-foreground outline-none transition-colors placeholder:text-(--primary-3) focus:border-(--primary-2) focus:ring-2 focus:ring-(--mark)/60 ${className}`}
      {...props}
    />
  );
}

// Flat sheet: surface + hairline rule (`.glass` is the flat surface now).
export function Card({ className = "", children }: { className?: string; children: ReactNode }) {
  return <div className={`glass rounded-lg ${className}`}>{children}</div>;
}

export function Spinner({ className = "" }: { className?: string }) {
  return (
    <span
      className={`inline-block h-4 w-4 animate-spin rounded-full border-2 border-(--hairline) border-t-foreground ${className}`}
      aria-label="loading"
    />
  );
}

export function Badge({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${className}`}>
      {children}
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  // ready = evidence available (marker wash); failed = the pen; processing = quiet.
  const map: Record<string, string> = {
    ready: "bg-(--mark)/20 text-foreground ring-1 ring-inset ring-(--mark)/40",
    processing: "bg-(--soft) text-(--primary-2) ring-1 ring-inset ring-(--hairline)",
    failed: "bg-(--pen)/10 text-pen ring-1 ring-inset ring-(--pen)/25",
  };
  return (
    <Badge
      className={map[status] || "bg-(--soft) text-(--primary-3) ring-1 ring-inset ring-(--hairline)"}
    >
      {status}
    </Badge>
  );
}

/* Citation chip — a miniature highlighter swipe over a mono [S1] tag. */
export function CitationChip({ index }: { index: string | number }) {
  return <span className="cite-chip">[S{index}]</span>;
}

/* Verified badge — revealed by a marker pass after verification completes. */
export function VerifiedBadge({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <span className={`mark-swipe inline-flex items-center gap-1 px-2 py-1 text-xs font-medium ${className}`}>
      {children}
    </span>
  );
}

/* Warning badge — the examiner's red pen for claims without sources. */
export function WarningBadge({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <span
      className={`pen-note inline-flex items-center gap-1 rounded-r-md px-2 py-1 text-xs font-medium ${className}`}
    >
      {children}
    </span>
  );
}
