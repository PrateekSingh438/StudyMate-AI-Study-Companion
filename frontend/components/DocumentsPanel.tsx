"use client";
// Documents panel: drag-and-drop PDF upload with a notes/exam toggle, plus a list
// of documents with live status badges. Polls while anything is still processing
// so the user watches status flip processing -> ready.
import { useEffect, useState, useCallback, useRef, DragEvent } from "react";
import * as api from "@/lib/api";
import { StatusBadge, Spinner } from "./ui";
import { IconUpload, IconRefresh, IconX } from "./icons";
import { useToast } from "./Toast";

export function DocumentsPanel({
  token,
  kbId,
  onChange,
}: {
  token: string;
  kbId: number;
  onChange?: () => void;
}) {
  const [docs, setDocs] = useState<api.Doc[]>([]);
  const [docType, setDocType] = useState<"notes" | "exam">("notes");
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState<{ name: string; pct: number } | null>(null);
  const [busyDocId, setBusyDocId] = useState<number | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const { toast } = useToast();

  const refresh = useCallback(() =>
    api.listDocuments(token, kbId)
      .then(setDocs)
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load documents")),
  [token, kbId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  // Poll while any document is still being ingested.
  useEffect(() => {
    if (!docs.some((d) => d.status === "processing")) return;
    const t = setInterval(refresh, 2000);
    return () => clearInterval(t);
  }, [docs, refresh]);

  const upload = useCallback(
    async (files: FileList | null) => {
      if (!files || files.length === 0) return;
      setUploading(true);
      setError(null);
      try {
        for (const file of Array.from(files)) {
          // Reject oversized files before any bytes leave the browser.
          if (file.size > api.MAX_UPLOAD_MB * 1024 * 1024) {
            toast(`${file.name} is too large (max ${api.MAX_UPLOAD_MB} MB)`, "error");
            continue;
          }
          setProgress({ name: file.name, pct: 0 });
          await api.uploadDocument(token, kbId, file, docType, (pct) =>
            setProgress({ name: file.name, pct }),
          );
        }
        await refresh();
        onChange?.();
      } catch (e) {
        const msg = e instanceof Error ? e.message : "Upload failed";
        setError(msg);
        toast(msg, "error");
      } finally {
        setUploading(false);
        setProgress(null);
        if (inputRef.current) inputRef.current.value = "";
      }
    },
    [token, kbId, docType, refresh, onChange, toast],
  );

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragOver(false);
    upload(e.dataTransfer.files);
  }

  async function remove(docId: number) {
    if (busyDocId !== null) return;
    setBusyDocId(docId);
    try {
      await api.deleteDocument(token, kbId, docId);
      await refresh();
      onChange?.();
    } catch {
      toast("Couldn't delete the document", "error");
    } finally {
      setBusyDocId(null);
    }
  }

  async function retry(docId: number) {
    if (busyDocId !== null) return;
    setBusyDocId(docId);
    try {
      await api.retryDocument(token, kbId, docId);
      await refresh(); // status flips back to processing; poll takes over
    } catch (e) {
      setError(e instanceof Error ? e.message : "Retry failed");
    } finally {
      setBusyDocId(null);
    }
  }

  return (
    <div className="flex h-full flex-col">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="font-display text-sm font-semibold text-foreground ">Documents</h2>
        <div className="inline-flex rounded-xl border border-(--hairline) bg-white/50 p-0.5 text-xs backdrop-blur-sm  ">
          {(["notes", "exam"] as const).map((t) => (
            <button
              key={t}
              onClick={() => setDocType(t)}
              className={`cursor-pointer rounded-lg px-2.5 py-1 font-medium capitalize transition-all ${
                docType === t
                  ? "bg-[var(--btn)] text-[var(--on-btn)] shadow-sm shadow-black/15"
                  : "text-(--primary-3) hover:text-foreground  "
              }`}
            >
              {t}
            </button>
          ))}
        </div>
      </div>

      {/* drop zone */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={onDrop}
        onClick={() => inputRef.current?.click()}
        className={`mb-3 cursor-pointer rounded-xl border-2 border-dashed px-4 py-6 text-center text-sm transition-colors ${
          dragOver
            ? "border-[var(--hairline)] bg-[var(--soft)]"
            : "border-(--hairline) hover:border-[var(--hairline)] hover:bg-[var(--soft)] "
        }`}
      >
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf,image/jpeg,image/png,image/webp"
          multiple
          className="hidden"
          onChange={(e) => upload(e.target.files)}
        />
        {uploading ? (
          <span className="inline-flex w-full flex-col items-center gap-2 text-(--primary-3)">
            <span className="inline-flex items-center gap-2">
              <Spinner />
              <span className="max-w-48 truncate">
                Uploading {progress ? `${progress.name}…` : "…"}
              </span>
              {progress && <span className="tabular-nums">{progress.pct}%</span>}
            </span>
            {progress && (
              <span className="h-1.5 w-full max-w-60 overflow-hidden rounded-full bg-(--soft) ">
                <span
                  className="block h-full rounded-full bg-[var(--btn)] transition-[width]"
                  style={{ width: `${progress.pct}%` }}
                />
              </span>
            )}
          </span>
        ) : (
          <span className="inline-flex flex-col items-center gap-1.5 text-(--primary-3)">
            <IconUpload size={22} className="text-(--primary-3)" />
            <span>Drop a <span className="font-medium capitalize text-[var(--primary)]">{docType}</span> PDF or image here, or click to browse</span>
            <span className="text-xs text-(--primary-3)">PDF, JPG, PNG · max 25&nbsp;MB — scanned pages &amp; photos are OCR&apos;d automatically</span>
          </span>
        )}
      </div>

      {error && <p className="mb-2 rounded-lg bg-(--pen)/10 px-2 py-1 text-xs text-pen ring-1 ring-inset ring-(--pen)/25 ">{error}</p>}

      <div className="scroll-thin flex-1 space-y-2 overflow-y-auto">
        {docs.length === 0 ? (
          <p className="py-6 text-center text-xs text-(--primary-3)">No documents yet.</p>
        ) : (
          docs.map((d) => (
            <div
              key={d.id}
              className="flex items-center justify-between rounded-xl border border-(--hairline) bg-white/60 px-3 py-2 backdrop-blur-sm transition-colors hover:border-(--primary-3)  "
            >
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-foreground " title={d.filename}>
                  {d.filename}
                </p>
                <p className="text-xs text-(--primary-3)">
                  <span className="capitalize">{d.doc_type}</span>
                  {d.status === "ready" && ` · ${d.num_chunks} chunks`}
                  {d.skipped_pages > 0 && ` · OCR skipped on ${d.skipped_pages} pages`}
                </p>
                {d.status === "failed" && d.error && (
                  <p className="mt-0.5 truncate text-xs text-pen " title={d.error}>
                    {d.error}
                  </p>
                )}
              </div>
              <div className="ml-2 flex items-center gap-2">
                {d.status === "processing" ? (
                  <span className="inline-flex items-center gap-1 text-xs text-(--primary-2)">
                    <Spinner className="h-3 w-3" /> processing
                  </span>
                ) : (
                  <StatusBadge status={d.status} />
                )}
                {d.status === "failed" && (
                  <button
                    onClick={() => retry(d.id)}
                    disabled={busyDocId === d.id}
                    aria-label={`Retry ingestion for ${d.filename}`}
                    className="inline-flex cursor-pointer items-center gap-1 text-xs font-medium text-[var(--primary)] hover:text-[var(--primary)] disabled:cursor-not-allowed disabled:opacity-50 dark:text-[var(--primary)]"
                    title="Retry ingestion (re-extract & re-embed this PDF)"
                  >
                    <IconRefresh size={13} /> Retry
                  </button>
                )}
                {d.status === "ready" && (
                  <button
                    onClick={() => retry(d.id)}
                    disabled={busyDocId === d.id}
                    aria-label={`Re-process ${d.filename}`}
                    className="grid h-7 w-7 cursor-pointer place-items-center rounded-lg text-(--primary-3) transition-colors hover:bg-btn/5 hover:text-[var(--primary)] disabled:cursor-not-allowed disabled:opacity-50 dark:hover:bg-white/10"
                    title="Re-process (re-chunk & re-embed with current settings)"
                  >
                    <IconRefresh size={14} />
                  </button>
                )}
                <button
                  onClick={() => remove(d.id)}
                  disabled={busyDocId === d.id}
                  aria-label={`Delete ${d.filename}`}
                  className="grid h-7 w-7 cursor-pointer place-items-center rounded-lg text-(--primary-3) transition-colors hover:bg-(--pen)/10 hover:text-pen disabled:cursor-not-allowed disabled:opacity-50"
                  title="Delete document"
                >
                  <IconX size={15} />
                </button>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
