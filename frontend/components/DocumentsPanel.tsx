"use client";
// Documents: a drop zone (mouse or keyboard) with a Notes / Exam switch, and the
// course's files with live status. Polls while anything is still being indexed.
import { useEffect, useState, useCallback, useRef, DragEvent, KeyboardEvent } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import * as api from "@/lib/api";
import { EASE } from "./Dialog";
import { StatusBadge, Spinner } from "./ui";
import { IconUpload, IconRefresh, IconX } from "./icons";
import { useToast } from "./Toast";

const iconButton = "grid h-7 w-7 cursor-pointer place-items-center rounded-md text-(--primary-3) transition-colors disabled:cursor-not-allowed disabled:opacity-40";

export function DocumentsPanel({
  token,
  kbId,
  onChange,
}: {
  token: string;
  kbId: number;
  onChange?: () => void;
}) {
  const reduced = useReducedMotion();
  const [docs, setDocs] = useState<api.Doc[]>([]);
  const [docType, setDocType] = useState<"notes" | "exam">("notes");
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState<{ name: string; pct: number } | null>(null);
  const [busyDoc, setBusyDoc] = useState<{ id: number; action: "retry" | "delete" } | null>(null);
  const [confirmId, setConfirmId] = useState<number | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const busy = useRef(false); // a second drop while one batch uploads is ignored
  const { toast } = useToast();

  const refresh = useCallback(() =>
    api.listDocuments(token, kbId)
      .then((list) => {
        setDocs(list);
        setError(null);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Couldn't load documents")),
  [token, kbId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    if (!docs.some((d) => d.status === "processing")) return;
    const t = setInterval(refresh, 2000);
    return () => clearInterval(t);
  }, [docs, refresh]);

  useEffect(() => {
    if (confirmId == null) return;
    const timer = setTimeout(() => setConfirmId(null), 3500);
    return () => clearTimeout(timer);
  }, [confirmId]);

  const upload = useCallback(
    async (files: FileList | null) => {
      if (!files || files.length === 0 || busy.current) return;
      busy.current = true;
      setUploading(true);
      setError(null);
      let sent = 0;
      try {
        for (const file of Array.from(files)) {
          if (file.size > api.MAX_UPLOAD_MB * 1024 * 1024) {
            toast(`${file.name} is too large (max ${api.MAX_UPLOAD_MB} MB)`, "error");
            continue;
          }
          setProgress({ name: file.name, pct: 0 });
          await api.uploadDocument(token, kbId, file, docType, (pct) => setProgress({ name: file.name, pct }));
          sent++;
        }
      } catch (e) {
        const msg = e instanceof Error ? e.message : "Upload failed";
        setError(msg);
        toast(msg, "error");
      } finally {
        busy.current = false;
        setUploading(false);
        setProgress(null);
        if (inputRef.current) inputRef.current.value = "";
        // Earlier files in a batch may have landed before one failed.
        await refresh();
        if (sent) onChange?.();
      }
    },
    [token, kbId, docType, refresh, onChange, toast],
  );

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragOver(false);
    upload(e.dataTransfer.files);
  }

  function onZoneKey(e: KeyboardEvent) {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      if (!busy.current) inputRef.current?.click();
    }
  }

  async function remove(docId: number) {
    if (busyDoc) return;
    if (confirmId !== docId) {
      setConfirmId(docId);
      return;
    }
    setConfirmId(null);
    setBusyDoc({ id: docId, action: "delete" });
    try {
      await api.deleteDocument(token, kbId, docId);
      await refresh();
      onChange?.();
    } catch {
      toast("Couldn't delete the document", "error");
    } finally {
      setBusyDoc(null);
    }
  }

  async function retry(docId: number) {
    if (busyDoc) return;
    setBusyDoc({ id: docId, action: "retry" });
    try {
      await api.retryDocument(token, kbId, docId);
      await refresh(); // status flips back to processing; polling takes over
    } catch (e) {
      setError(e instanceof Error ? e.message : "Retry failed");
    } finally {
      setBusyDoc(null);
    }
  }

  return (
    <div className="flex h-full flex-col">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="font-display text-sm font-semibold text-foreground">Documents</h2>
        <div role="group" aria-label="Upload as" className="inline-flex rounded-lg border border-(--hairline) p-0.5 text-xs">
          {(["notes", "exam"] as const).map((t) => (
            <button key={t} aria-pressed={docType === t} onClick={() => setDocType(t)}
              className={`relative cursor-pointer rounded-md px-2.5 py-1 font-medium capitalize transition-colors ${
                docType === t ? "text-(--on-btn)" : "text-(--primary-3) hover:text-foreground"}`}>
              {docType === t && (
                <motion.span layoutId={`doctype-${kbId}`} className="absolute inset-0 rounded-md bg-(--btn)"
                  transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 500, damping: 38 }} />
              )}
              <span className="relative">{t}</span>
            </button>
          ))}
        </div>
      </div>

      <div
        role="button"
        tabIndex={0}
        aria-disabled={uploading}
        aria-label={`Upload ${docType === "exam" ? "exam papers" : "notes"}: PDF or image, up to ${api.MAX_UPLOAD_MB} MB`}
        onKeyDown={onZoneKey}
        onDragOver={(e) => {
          e.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={onDrop}
        onClick={() => !busy.current && inputRef.current?.click()}
        className={`mb-3 rounded-lg border border-dashed px-4 py-5 text-center text-sm outline-none transition-colors focus-visible:border-foreground focus-visible:ring-2 focus-visible:ring-(--mark)/60 ${
          uploading ? "cursor-progress" : "cursor-pointer"} ${
          dragOver ? "border-foreground bg-(--mark)/10" : "border-(--primary-3)/50 hover:border-(--primary-3) hover:bg-(--soft)"}`}
      >
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf,image/jpeg,image/png,image/webp"
          multiple
          tabIndex={-1}
          className="hidden"
          onChange={(e) => upload(e.target.files)}
        />
        {uploading ? (
          <span className="inline-flex w-full flex-col items-center gap-2 text-(--primary-2)" aria-live="polite">
            <span className="inline-flex items-center gap-2">
              <Spinner />
              <span className="max-w-48 truncate">Uploading {progress ? progress.name : "…"}</span>
              {progress && <span className="font-mono text-xs tabular-nums">{progress.pct}%</span>}
            </span>
            {progress && (
              <span className="h-1 w-full max-w-60 overflow-hidden rounded-full bg-(--soft)">
                <span className="block h-full rounded-full bg-foreground transition-[width] duration-300"
                  style={{ width: `${progress.pct}%` }} />
              </span>
            )}
          </span>
        ) : (
          <span className="inline-flex flex-col items-center gap-1.5 text-(--primary-3)">
            <IconUpload size={20} className={`transition-transform duration-300 ${dragOver ? "-translate-y-0.5 text-foreground" : ""}`} />
            <span>
              Drop <span className="font-medium text-foreground">{docType === "exam" ? "exam papers" : "notes"}</span> here or click to browse
            </span>
            <span className="text-xs">PDF, JPG or PNG · up to {api.MAX_UPLOAD_MB} MB · scans are OCR&apos;d</span>
          </span>
        )}
      </div>

      {error && <p role="alert" className="pen-note mb-2 rounded-r-md px-2 py-1 text-xs">{error}</p>}

      <div className="scroll-thin flex-1 overflow-y-auto">
        {docs.length === 0 ? (
          <p className="py-6 text-center text-xs text-(--primary-3)">No documents yet.</p>
        ) : (
          <ul className="space-y-1.5">
            <AnimatePresence initial={false}>
              {docs.map((d) => (
                <motion.li
                  key={d.id}
                  layout={!reduced}
                  initial={reduced ? false : { opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={reduced ? { opacity: 0 } : { opacity: 0, x: -12 }}
                  transition={{ duration: 0.22, ease: EASE }}
                  className="flex items-center justify-between rounded-lg border border-(--hairline) bg-surface px-3 py-2 transition-colors hover:border-(--primary-3)"
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-foreground" title={d.filename}>{d.filename}</p>
                    <p className="text-xs text-(--primary-3)">
                      <span className="capitalize">{d.doc_type}</span>
                      {d.status === "ready" && ` · ${d.num_chunks} chunks`}
                      {d.skipped_pages > 0 && ` · OCR skipped ${d.skipped_pages} pages`}
                    </p>
                    {d.status === "failed" && d.error && (
                      <p className="mt-0.5 truncate text-xs text-pen" title={d.error}>{d.error}</p>
                    )}
                  </div>
                  <div className="ml-2 flex items-center gap-1.5">
                    {d.status === "processing" ? (
                      <span className="inline-flex items-center gap-1.5 text-xs text-(--primary-2)">
                        <Spinner className="h-3 w-3" /> indexing
                      </span>
                    ) : (
                      <StatusBadge status={d.status} />
                    )}
                    {d.status !== "processing" && (
                      <button
                        onClick={() => retry(d.id)}
                        disabled={busyDoc !== null}
                        aria-label={d.status === "failed" ? `Retry ${d.filename}` : `Re-index ${d.filename}`}
                        title={d.status === "failed" ? "Try indexing again" : "Re-index with the current settings"}
                        className={`${iconButton} hover:bg-(--soft) hover:text-foreground`}
                      >
                        {busyDoc?.id === d.id && busyDoc.action === "retry" ? <Spinner className="h-3 w-3" /> : <IconRefresh size={14} />}
                      </button>
                    )}
                    <button
                      onClick={() => remove(d.id)}
                      onBlur={() => confirmId === d.id && setConfirmId(null)}
                      disabled={busyDoc !== null}
                      aria-label={confirmId === d.id ? `Confirm delete ${d.filename}` : `Delete ${d.filename}`}
                      title={confirmId === d.id ? "Click again to delete" : "Delete document"}
                      className={confirmId === d.id
                        ? "grid h-7 cursor-pointer place-items-center rounded-md bg-(--pen)/10 px-2 text-[11px] font-medium text-pen"
                        : `${iconButton} hover:bg-(--pen)/10 hover:text-pen`}
                    >
                      {confirmId === d.id ? "Delete?" : <IconX size={15} />}
                    </button>
                  </div>
                </motion.li>
              ))}
            </AnimatePresence>
          </ul>
        )}
      </div>
    </div>
  );
}
