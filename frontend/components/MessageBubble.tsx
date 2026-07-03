"use client";
// Renders one chat message. Assistant messages parse inline [S1]/[S2] tags into
// clickable citation chips, and show an "Appeared in your exams" section built
// from the exam_links returned with the answer. Sources the answer actually cited
// render prominently; ones that were merely retrieved are dimmed.
import { ChatMessage, Citation, Verification } from "@/lib/api";
import { MarkdownMessage } from "./MarkdownMessage";
import { IconFile, IconCopy, IconRefresh, IconShieldCheck, IconAlertTriangle } from "./icons";
import { useToast } from "./Toast";

// Badge for the agentic self-check that ran after the answer: every claim was
// verified against the retrieved sources (and the draft rewritten if needed).
// Pass/revised = a marker swipe (evidence); doubt = the examiner's red pen.
function VerificationBadge({ v }: { v: Verification }) {
  if (v.revised) {
    return (
      <span
        className="mark-swipe inline-flex items-center gap-1 px-2 py-1 text-xs font-medium"
        title="The first draft contained claims the sources didn't support, so the answer was rewritten from the sources."
      >
        <IconShieldCheck size={13} /> Rewritten from your sources
      </span>
    );
  }
  if (v.verdict === "pass") {
    return (
      <span
        className="mark-swipe inline-flex items-center gap-1 px-2 py-1 text-xs font-medium"
        title="A second pass checked every claim in this answer against the cited sources."
      >
        <IconShieldCheck size={13} /> Verified against your sources
      </span>
    );
  }
  return (
    <span
      className="pen-note inline-flex items-center gap-1 rounded-r-md px-2 py-1 text-xs font-medium"
      title={(v.unsupported || []).join("\n") || "Some claims couldn't be verified against your documents."}
    >
      <IconAlertTriangle size={13} /> Some claims couldn&apos;t be verified
    </span>
  );
}

export function MessageBubble({
  message,
  onCitation,
  onRegenerate,
}: {
  message: ChatMessage;
  onCitation: (c: Citation) => void;
  onRegenerate?: () => void;
}) {
  const isUser = message.role === "user";
  const citations = message.citations || [];
  const examLinks = message.exam_links || [];
  const { toast } = useToast();

  async function copyAnswer() {
    try {
      await navigator.clipboard.writeText(message.content);
      toast("Answer copied", "success");
    } catch {
      toast("Couldn't copy to clipboard", "error");
    }
  }

  if (isUser) {
    return (
      <div className="msg-in flex justify-end">
        <div className="max-w-[80%] rounded-lg rounded-br-none bg-(--btn) px-4 py-2.5 text-sm leading-relaxed text-(--on-btn)">
          {message.content}
        </div>
      </div>
    );
  }

  return (
    <div className="msg-in flex justify-start">
      <div className="max-w-[85%] space-y-3">
        {/* Ruled transcript entry: the margin rule runs marker-yellow while the
            answer streams, then settles to a quiet hairline. */}
        <div
          className={`rule-entry py-0.5 pl-4 text-sm leading-relaxed text-foreground ${
            message.streaming ? "streaming" : ""
          }`}
        >
          {message.streaming && !message.content ? (
            // Waiting on retrieval + the model's first token.
            <span className="inline-flex items-center gap-1.5 text-(--primary-3)">
              Thinking
              <span className="inline-flex gap-0.5">
                <span className="h-1 w-1 animate-bounce rounded-full bg-current" />
                <span className="h-1 w-1 animate-bounce rounded-full bg-current [animation-delay:120ms]" />
                <span className="h-1 w-1 animate-bounce rounded-full bg-current [animation-delay:240ms]" />
              </span>
            </span>
          ) : (
            // Markdown renders progressively during the stream (incomplete syntax
            // just falls back to plain text), so there's no jarring re-layout when
            // the answer finishes.
            <>
              <MarkdownMessage content={message.content} citations={citations} onCitation={onCitation} />
              {message.streaming && <span className="streaming-cursor" />}
            </>
          )}
        </div>

        {!message.streaming && message.content && (
          <div className="flex flex-wrap items-center gap-1 pl-4">
            {message.verification && <VerificationBadge v={message.verification} />}
            <button
              onClick={copyAnswer}
              title="Copy answer"
              className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-(--primary-3) transition-colors hover:bg-(--soft) hover:text-foreground"
            >
              <IconCopy size={13} /> Copy
            </button>
            {onRegenerate && (
              <button
                onClick={onRegenerate}
                title="Regenerate this answer"
                className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-(--primary-3) transition-colors hover:bg-(--soft) hover:text-foreground"
              >
                <IconRefresh size={13} /> Regenerate
              </button>
            )}
          </div>
        )}

        {citations.length > 0 && (
          <div className="flex flex-wrap gap-1.5 pl-4">
            {citations.map((c, i) => {
              const used = c.used !== false; // older messages have no flag -> treat as used
              return (
                <button
                  key={c.tag}
                  onClick={() => onCitation(c)}
                  // Chips cascade in one after another once the answer settles.
                  style={{ animationDelay: `${Math.min(i, 8) * 45}ms` }}
                  // Retrieved-but-uncited sources get a dashed rule: no highlight
                  // earned, honestly marked.
                  className={`msg-in inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-(--hairline) bg-surface px-2 py-1 text-xs text-(--primary-2) transition-colors hover:border-mark hover:bg-(--mark)/15 ${
                    used ? "" : "border-dashed opacity-60"
                  }`}
                  title={used ? c.snippet : "Retrieved but not cited in the answer"}
                >
                  <span className="font-mono font-semibold text-foreground">{c.tag}</span>
                  {c.source_file} · p{c.page ?? "?"}
                </button>
              );
            })}
          </div>
        )}

        {examLinks.length > 0 && (
          <div className="ml-4 rounded-r-md border-l-2 border-pen bg-(--pen)/5 p-3">
            <p className="mb-2 flex items-center gap-1.5 font-mono text-xs font-semibold uppercase tracking-wide text-pen">
              <IconFile size={14} /> Appeared in your exams
            </p>
            <ul className="space-y-2">
              {examLinks.map((e, i) => (
                <li key={i} className="text-sm text-foreground">
                  <span className="font-mono text-xs font-medium text-pen">
                    {e.source_file} · p{e.page ?? "?"}
                  </span>
                  <p className="line-clamp-2 text-primary-3">{e.snippet}</p>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  );
}
