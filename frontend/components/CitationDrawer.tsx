"use client";
// Slide-in drawer for a clicked citation. When the source PDF is available it
// renders the actual page with the cited snippet highlighted (fetched authed as an
// image); otherwise it falls back to showing the snippet text.
import { useEffect, useState } from "react";
import * as api from "@/lib/api";
import { Citation } from "@/lib/api";
import { useEscapeKey } from "@/lib/hooks";
import { Badge, Spinner } from "./ui";
import { IconX } from "./icons";

export function CitationDrawer({
  citation,
  kbId,
  token,
  onClose,
}: {
  citation: Citation | null;
  kbId: number;
  token: string;
  onClose: () => void;
}) {
  const open = !!citation;
  const [preview, setPreview] = useState<{ source: Citation; url: string | null } | null>(null);
  const img = preview?.source === citation ? preview.url : null;
  const loadingImg = citation?.available && citation.doc_id != null && citation.page != null && preview?.source !== citation;
  useEscapeKey(open, onClose);

  useEffect(() => {
    if (!citation?.available || citation.doc_id == null || citation.page == null) return;
    const request = new AbortController();
    let active = true;
    let url: string | null = null;
    api.fetchDocumentPageImage(token, kbId, citation.doc_id, citation.page, citation.snippet,
                               citation.source_version, request.signal)
      .then((result) => {
        if (!active) return URL.revokeObjectURL(result);
        url = result;
        setPreview({ source: citation, url });
      })
      .catch(() => {
        if (active) setPreview({ source: citation, url: null });
      });
    return () => {
      active = false;
      request.abort();
      if (url) {
        URL.revokeObjectURL(url);
        setPreview((current) => current?.url === url ? null : current);
      }
    };
  }, [citation, kbId, token]);

  return (
    <>
      <div
        onClick={onClose}
        className={`fixed inset-0 z-30 bg-primary/30 backdrop-blur-sm transition-opacity ${
          open ? "opacity-100" : "pointer-events-none opacity-0"
        }`}
      />
      <aside
        inert={!open}
        aria-label="Source detail"
        aria-busy={!!loadingImg}
        className={`drawer-slide motion-reduce:transition-none fixed right-0 top-0 z-40 flex h-full w-full max-w-md flex-col border-l border-(--hairline) bg-surface shadow-2xl ${
          open ? "translate-x-0" : "translate-x-full"
        }`}
      >
        {citation && (
          <>
            <div className="flex items-center justify-between border-b border-(--glass-border) px-5 py-4">
              <div className="flex items-center gap-2">
                <span className="cite-chip text-base">{citation.tag}</span>
                <h2 className="font-display text-sm font-semibold text-foreground">Source detail</h2>
              </div>
              <button onClick={onClose} aria-label="Close source" title="Close" className="grid h-11 w-11 cursor-pointer place-items-center rounded-lg text-primary-3 transition-colors hover:bg-(--soft) hover:text-primary">
                <IconX size={16} />
              </button>
            </div>

            <div className="flex flex-col gap-4 overflow-y-auto p-5">
              <div className="flex flex-col gap-2 text-sm">
                <div className="flex justify-between">
                  <span className="text-primary-3">File</span>
                  <span className="break-all pl-2 font-medium text-foreground">{citation.source_file}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-primary-3">Page</span>
                  <span className="font-medium text-foreground">{citation.page ?? "—"}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-primary-3">Type</span>
                  <Badge className={citation.doc_type === "exam" ? "bg-(--pen)/10 text-pen" : "bg-(--mark)/20 text-foreground"}>
                    {citation.doc_type ?? "notes"}
                  </Badge>
                </div>
              </div>

              {/* PDF page preview with highlight, when available */}
              {!citation.available && <p>Source version unavailable. Showing the saved excerpt.</p>}
              {loadingImg && (
                <div className="grid h-40 place-items-center rounded-lg border border-(--glass-border)">
                  <Spinner />
                </div>
              )}
              {img && (
                <div>
                  <p className="mb-2 font-mono text-xs font-medium uppercase tracking-wide text-primary-3">Source page</p>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={img} alt="cited page" className="w-full rounded-lg border border-(--glass-border)" />
                </div>
              )}

              <div>
                <p className="mb-2 font-mono text-xs font-medium uppercase tracking-wide text-primary-3">Cited snippet</p>
                <blockquote className="rounded-r-md border-l-2 border-(--mark) bg-(--mark)/10 p-3 text-sm leading-relaxed text-foreground">
                  {citation.snippet}
                </blockquote>
              </div>
            </div>
          </>
        )}
      </aside>
    </>
  );
}
