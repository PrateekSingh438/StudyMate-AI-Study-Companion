"use client";
// One modal for every study tool and confirmation: labelled, focus moves in and
// stays in, Escape and the backdrop close it, focus returns to the opener, and
// it animates out as well as in (instantly under reduced motion).
import { ReactNode, useEffect, useId, useRef } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { IconX } from "./icons";

const FOCUSABLE =
  'a[href],button:not([disabled]),input:not([disabled]),textarea:not([disabled]),select:not([disabled]),[tabindex]:not([tabindex="-1"])';
export const EASE: [number, number, number, number] = [0.22, 1, 0.36, 1];

export function Dialog({
  open,
  onClose,
  title,
  description,
  icon,
  children,
  footer,
  wide = false,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  icon?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  const reduced = useReducedMotion();
  const panel = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  const titleId = useId();
  const descriptionId = useId();

  useEffect(() => {
    close.current = onClose;
  });

  useEffect(() => {
    if (!open) return;
    const opener = document.activeElement as HTMLElement | null;
    const items = () => [...(panel.current?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? [])];
    const first = panel.current?.querySelector<HTMLElement>("[data-autofocus]") ?? items()[1] ?? items()[0];
    (first ?? panel.current)?.focus();
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.stopPropagation();
        close.current();
      } else if (e.key === "Tab") {
        const list = items();
        if (!list.length) return e.preventDefault();
        const [head, tail] = [list[0], list[list.length - 1]];
        if (e.shiftKey && document.activeElement === head) {
          e.preventDefault();
          tail.focus();
        } else if (!e.shiftKey && document.activeElement === tail) {
          e.preventDefault();
          head.focus();
        }
      }
    }
    document.addEventListener("keydown", onKey, true);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey, true);
      document.body.style.overflow = overflow;
      opener?.focus?.();
    };
  }, [open]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          key="dialog"
          className="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4 backdrop-blur-[2px]"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: reduced ? 0 : 0.18 }}
          onMouseDown={(e) => e.target === e.currentTarget && onClose()}
        >
          <motion.div
            ref={panel}
            role="dialog"
            aria-modal="true"
            aria-labelledby={titleId}
            aria-describedby={description ? descriptionId : undefined}
            tabIndex={-1}
            initial={reduced ? false : { opacity: 0, y: 14, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={reduced ? { opacity: 0 } : { opacity: 0, y: 8, scale: 0.98 }}
            transition={{ duration: reduced ? 0 : 0.24, ease: EASE }}
            className={`flex max-h-[88dvh] w-full flex-col overflow-hidden rounded-xl border border-(--hairline) bg-surface shadow-(--shadow-md) outline-none ${
              wide ? "max-w-2xl" : "max-w-lg"
            }`}
          >
            <header className="flex items-start justify-between gap-3 border-b border-(--hairline) px-5 py-4">
              <div className="min-w-0">
                <h2 id={titleId} className="flex items-center gap-2 font-display text-base font-semibold text-foreground">
                  {icon}
                  {title}
                </h2>
                {description && (
                  <p id={descriptionId} className="mt-0.5 text-xs text-(--primary-3)">
                    {description}
                  </p>
                )}
              </div>
              <button
                onClick={onClose}
                title="Close"
                aria-label="Close"
                className="-mr-1.5 grid h-9 w-9 shrink-0 cursor-pointer place-items-center rounded-lg text-(--primary-3) transition-colors hover:bg-(--soft) hover:text-foreground"
              >
                <IconX size={16} />
              </button>
            </header>
            {children}
            {footer && (
              <footer className="flex items-center justify-between gap-3 border-t border-(--hairline) px-5 py-3">
                {footer}
              </footer>
            )}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
