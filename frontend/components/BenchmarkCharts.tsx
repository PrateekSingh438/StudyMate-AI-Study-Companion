"use client";
// Two small charts for the benchmark page, drawn in plain HTML. Colours come
// from the validated .viz tokens in globals.css. Every value shown on hover or
// focus is also printed beside the mark or in the table next to the chart.
import { useEffect, useRef, useState } from "react";

const pct = (v: number, digits = 1) => `${(100 * v).toFixed(digits)}%`;

/* ── Ranked bars with 95 % intervals ────────────────────────────────────── */

export type BarRow = {
  key: string;
  label: string;
  value: number;          // 0..1
  ci?: [number, number];  // 0..1
  emphasis?: boolean;
  detail?: string;        // one line for the tooltip
};

const TICKS = [0, 0.25, 0.5, 0.75, 1];

export function RankedBars({ rows, caption, measure }: { rows: BarRow[]; caption: string; measure: string }) {
  const [active, setActive] = useState<string | null>(null);
  return (
    <figure className="viz">
      <figcaption className="sr-only">{caption}</figcaption>
      <ul className="space-y-1" onPointerLeave={() => setActive(null)}>
        {rows.map((row) => {
          const on = active === row.key;
          const name = `${row.label}: ${measure} ${pct(row.value)}` +
            (row.ci ? `, 95% interval ${pct(row.ci[0])} to ${pct(row.ci[1])}` : "");
          return (
            <li key={row.key} tabIndex={0} aria-label={name}
              onPointerEnter={() => setActive(row.key)} onFocus={() => setActive(row.key)} onBlur={() => setActive(null)}
              className="group relative grid grid-cols-[minmax(0,1fr)_3.5rem] items-center gap-x-3 rounded-md py-1.5 outline-none focus-visible:ring-2 focus-visible:ring-(--primary-3) sm:grid-cols-[13rem_minmax(0,1fr)_3.5rem]">
              <span className={`col-span-2 text-sm sm:col-span-1 ${row.emphasis ? "font-semibold text-foreground" : "text-(--primary-2)"}`}>
                {row.label}
              </span>
              <span className="relative block h-6">
                {TICKS.map((t) => (
                  <span key={t} aria-hidden className="absolute inset-y-0 w-px bg-(--hairline)" style={{ left: `${t * 100}%` }} />
                ))}
                <span aria-hidden
                  className={`absolute left-0 top-1/2 h-5 -translate-y-1/2 rounded-r-[4px] transition-[filter,opacity] duration-150 ${on ? "brightness-110" : ""} ${active && !on ? "opacity-70" : ""}`}
                  style={{ width: `${row.value * 100}%`, background: row.emphasis ? "var(--viz-emphasis)" : "var(--viz-context)" }} />
                {row.ci && (
                  <span aria-hidden className="absolute top-1/2 h-[2px] -translate-y-1/2 bg-(--primary-2)"
                    style={{ left: `${row.ci[0] * 100}%`, width: `${(row.ci[1] - row.ci[0]) * 100}%`, boxShadow: "0 0 0 2px var(--surface)" }}>
                    <span className="absolute -top-[4px] left-0 h-[10px] w-[2px] bg-(--primary-2)" />
                    <span className="absolute -top-[4px] right-0 h-[10px] w-[2px] bg-(--primary-2)" />
                  </span>
                )}
                {on && (
                  <span role="tooltip"
                    className="pointer-events-none absolute bottom-full z-10 mb-2 w-max max-w-[16rem] -translate-x-1/2 rounded-md border border-(--hairline) bg-surface px-3 py-2 text-left shadow-(--shadow-md)"
                    style={{ left: `${Math.min(85, Math.max(15, row.value * 100))}%` }}>
                    <span className="block font-semibold text-foreground">{pct(row.value)}</span>
                    <span className="block text-xs text-(--primary-2)">{row.label}</span>
                    {row.ci && <span className="block text-xs text-(--primary-3)">95% interval {pct(row.ci[0])}–{pct(row.ci[1])}</span>}
                    {row.detail && <span className="block text-xs text-(--primary-3)">{row.detail}</span>}
                  </span>
                )}
              </span>
              <span className={`text-right text-sm tabular-nums ${row.emphasis ? "font-semibold text-foreground" : "text-(--primary-2)"}`}>
                {pct(row.value)}
              </span>
            </li>
          );
        })}
      </ul>
      <div aria-hidden className="mt-1 grid grid-cols-[minmax(0,1fr)_3.5rem] gap-x-3 sm:grid-cols-[13rem_minmax(0,1fr)_3.5rem]">
        <span className="hidden sm:block" />
        <span className="relative h-4 text-[11px] tabular-nums text-(--primary-3)">
          {TICKS.map((t) => (
            <span key={t} className="absolute -translate-x-1/2" style={{ left: `${t * 100}%` }}>{t * 100}%</span>
          ))}
        </span>
      </div>
    </figure>
  );
}

/* ── Tall segmented bar: one whole, split into parts ─────────────────────── */

export type Part = { key: string; label: string; value: number; fill: string; ink: string };

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

export function SegmentedBar({ parts, caption, unit }: { parts: Part[]; caption: string; unit: string }) {
  const total = parts.reduce((sum, p) => sum + p.value, 0);
  const shown = parts.filter((p) => p.value > 0);
  const [ref, width] = useWidth<HTMLDivElement>();
  const [active, setActive] = useState<string | null>(null);
  const gaps = 2 * (shown.length - 1);
  const describe = (p: Part) => `${p.label}: ${p.value} ${unit} (${pct(p.value / total, 0)})`;

  return (
    <figure className="viz">
      <figcaption className="sr-only">{caption}</figcaption>
      <div ref={ref} role="list" className="relative flex h-7 gap-[2px]" onPointerLeave={() => setActive(null)}>
        {shown.map((p) => {
          const share = p.value / total;
          const px = share * Math.max(0, width - gaps);
          const label = String(p.value);
          const fits = width > 0 && px >= 10 + 8 * label.length;  // measured: text plus padding on both sides
          const on = active === p.key;
          return (
            <div key={p.key} role="listitem" tabIndex={0} aria-label={describe(p)}
              onPointerEnter={() => setActive(p.key)} onFocus={() => setActive(p.key)} onBlur={() => setActive(null)}
              className={`relative flex min-w-0 items-center rounded-[4px] px-1.5 outline-none transition-[filter,opacity] duration-150 focus-visible:ring-2 focus-visible:ring-(--primary-3) focus-visible:ring-offset-2 focus-visible:ring-offset-(--surface) ${on ? "brightness-110" : ""} ${active && !on ? "opacity-75" : ""}`}
              style={{ flex: `${p.value} 1 0`, background: p.fill }}>
              {fits && <span className="text-xs font-semibold tabular-nums" style={{ color: p.ink }}>{label}</span>}
              {on && (
                <span role="tooltip"
                  className="pointer-events-none absolute bottom-full left-1/2 z-10 mb-2 w-max max-w-[15rem] -translate-x-1/2 rounded-md border border-(--hairline) bg-surface px-3 py-2 text-left shadow-(--shadow-md)">
                  <span className="block font-semibold text-foreground">{p.value} {unit} · {pct(share, 0)}</span>
                  <span className="block text-xs text-(--primary-2)">{p.label}</span>
                </span>
              )}
            </div>
          );
        })}
      </div>
      <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1.5 text-xs text-(--primary-2)">
        {shown.map((p) => (
          <li key={p.key} className="inline-flex items-center gap-1.5">
            <span aria-hidden className="h-2.5 w-2.5 rounded-[2px]" style={{ background: p.fill }} />
            {p.label}
          </li>
        ))}
      </ul>
    </figure>
  );
}
