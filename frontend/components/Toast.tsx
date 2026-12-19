"use client";
// Tiny toast system: a provider holds a queue, useToast() pushes messages, and
// each auto-dismisses. Used for transient feedback (copied to clipboard, an
// upload/chat error, the server waking up) instead of swallowing it silently.
import { createContext, useCallback, useContext, useState, ReactNode } from "react";
import { AnimatePresence, MotionConfig, motion } from "framer-motion";
import { IconCheck, IconX } from "./icons";

type ToastKind = "success" | "error" | "info";
interface Toast {
  id: number;
  message: string;
  kind: ToastKind;
}
interface ToastCtx {
  toast: (message: string, kind?: ToastKind) => void;
}

const Ctx = createContext<ToastCtx | null>(null);

const STYLES: Record<ToastKind, string> = {
  success: "bg-mark text-mark-ink",
  error: "bg-pen text-background",
  info: "bg-btn text-on-btn",
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);

  const remove = useCallback((id: number) => {
    setToasts((t) => t.filter((x) => x.id !== id));
  }, []);

  const toast = useCallback(
    (message: string, kind: ToastKind = "info") => {
      const id = Date.now() + Math.random();
      setToasts((t) => [...t, { id, message, kind }]);
      setTimeout(() => remove(id), 3500);
    },
    [remove],
  );

  return (
    <Ctx.Provider value={{ toast }}>
      {/* One switch for the whole app: framer-motion honours prefers-reduced-motion. */}
      <MotionConfig reducedMotion="user">
      {children}
      <div className="pointer-events-none fixed inset-x-0 bottom-4 z-50 flex flex-col items-center gap-2 px-4">
        <AnimatePresence initial={false}>
        {toasts.map((t) => (
          <motion.div
            key={t.id}
            layout
            role={t.kind === "error" ? "alert" : "status"}
            initial={{ opacity: 0, y: 12, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 6, scale: 0.97, transition: { duration: 0.15 } }}
            transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
            className={`pointer-events-auto flex max-w-md items-center gap-2 rounded-lg px-3.5 py-2.5 text-sm font-medium shadow-(--shadow-md) ${STYLES[t.kind]}`}
          >
            {t.kind === "success" && <IconCheck size={16} />}
            <span>{t.message}</span>
            <button
              onClick={() => remove(t.id)}
              aria-label="Dismiss"
              className="ml-1 cursor-pointer opacity-70 hover:opacity-100"
            >
              <IconX size={14} />
            </button>
          </motion.div>
        ))}
        </AnimatePresence>
      </div>
      </MotionConfig>
    </Ctx.Provider>
  );
}

// Falls back to a no-op if used outside the provider, so components never crash.
export function useToast(): ToastCtx {
  return useContext(Ctx) ?? { toast: () => {} };
}
