"use client";
// One chat message. While an answer streams it shows the agent rail and the
// text as a draft; once the check finishes the rail folds away into a badge that
// says what the check found. Inline [S1] tags become citation chips, and exam
// links list where the topic appeared in past papers.
import { useId } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { ChatMessage, Citation, Progress, Verification } from "@/lib/api";
import { MarkdownMessage } from "./MarkdownMessage";
import { AgentTrace } from "./AgentTrace";
import { EASE } from "./Dialog";
import { IconFile, IconCopy, IconRefresh, IconShieldCheck, IconAlertTriangle } from "./icons";
import { useToast } from "./Toast";

const quiet = "inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-(--primary-3)";

function VerificationBadge({ v }: { v: Verification }) {
  if (v.withheld) {
    return (
      <span className={`pen-note ${quiet} rounded-l-none font-medium`}>
        <IconAlertTriangle size={13} /> Draft withheld
      </span>
    );
  }
  if (v.verdict === "unavailable" || (v.revised && !v.rechecked)) {
    return (
      <span className={quiet} title="The check couldn't run this time. Open the cited pages before relying on this answer.">
        Not verified
      </span>
    );
  }
  if (v.verdict === "pass" && !v.unsupported?.length) {
    return (
      <span className="mark-swipe inline-flex items-center gap-1 px-2 py-1 text-xs font-medium"
        title={v.revised ? "The first draft failed the check, was rewritten from the sources and passed a second check."
          : "A second pass checked this answer against the cited sources."}>
        <IconShieldCheck size={13} /> Verified against your sources{v.revised ? " · revised" : ""}
      </span>
    );
  }
  return (
    <span className={`pen-note ${quiet} rounded-l-none font-medium`}
      title={(v.unsupported || []).join("\n") || "Some claims couldn't be matched to your documents."}>
      <IconAlertTriangle size={13} /> Some claims couldn&apos;t be verified
    </span>
  );
}

function withheldNote(v: Verification) {
  return v.reason === "citations"
    ? "A draft was written, but it didn't tie its statements to your sources, so it was withheld."
    : "A draft was written, but the check couldn't match all of it to your notes, so it was withheld.";
}

export function MessageBubble({
  message,
  progress,
  onCitation,
  onRegenerate,
  onRetry,
}: {
  message: ChatMessage;
  progress?: Progress | null;
  onCitation: (c: Citation) => void;
  onRegenerate?: () => void;
  onRetry?: () => void;
}) {
  const id = useId();
  const reduced = useReducedMotion();
  const { toast } = useToast();
  const citations = message.citations || [];
  const examLinks = message.exam_links || [];
  const v = message.verification;
  const draft = message.streaming || message.incomplete;

  async function copyAnswer() {
    try {
      await navigator.clipboard.writeText(message.content);
      toast("Answer copied", "success");
    } catch {
      toast("Couldn't copy to clipboard", "error");
    }
  }

  if (message.role === "user") {
    return (
      <div className="msg-in flex justify-end">
        <div className="max-w-[80%] whitespace-pre-wrap rounded-lg rounded-br-sm bg-(--btn) px-4 py-2.5 text-sm leading-relaxed text-(--on-btn)">
          {message.content}
        </div>
      </div>
    );
  }

  return (
    <div className="msg-in flex justify-start">
      <div className="min-w-0 max-w-[85%] space-y-3">
        <AnimatePresence initial={false}>
          {message.streaming && progress && (
            <motion.div key="trace" className="overflow-hidden pl-4"
              initial={reduced ? false : { opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: "auto" }}
              exit={reduced ? { opacity: 0 } : { opacity: 0, height: 0 }}
              transition={{ duration: reduced ? 0 : 0.28, ease: EASE }}>
              <AgentTrace progress={progress} id={id} />
            </motion.div>
          )}
        </AnimatePresence>

        {(message.content || message.incomplete) && (
          <div className={`rule-entry py-0.5 pl-4 text-sm leading-relaxed ${message.streaming ? "streaming" : ""}`}>
            {message.streaming && (
              <p className="mb-1 font-mono text-[10.5px] uppercase tracking-[0.08em] text-(--primary-3)">
                Draft · not yet checked
              </p>
            )}
            {message.incomplete && (
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <p className="pen-note rounded-r-md px-2 py-0.5 text-xs">Interrupted · not checked</p>
                {onRetry && (
                  <button onClick={onRetry}
                    className={`${quiet} cursor-pointer transition-colors hover:bg-(--soft) hover:text-foreground`}>
                    <IconRefresh size={13} /> Retry
                  </button>
                )}
              </div>
            )}
            <div className={`transition-colors duration-500 ${draft ? "text-(--primary-2)" : "text-foreground"}`}>
              <MarkdownMessage content={message.content} citations={citations} onCitation={onCitation}
                provisional={draft} />
            </div>
            {!draft && v?.withheld && (
              <p className="mt-2 text-xs text-(--primary-3)">
                {withheldNote(v)} Try asking about one part of the topic at a time.
              </p>
            )}
          </div>
        )}

        {!draft && message.content && (
          <div className="flex flex-wrap items-center gap-1 pl-4">
            {v && <VerificationBadge v={v} />}
            <button onClick={copyAnswer} title="Copy answer"
              className={`${quiet} cursor-pointer transition-colors hover:bg-(--soft) hover:text-foreground`}>
              <IconCopy size={13} /> Copy
            </button>
            {onRegenerate && (
              <button onClick={onRegenerate} title="Regenerate this answer"
                className={`${quiet} cursor-pointer transition-colors hover:bg-(--soft) hover:text-foreground`}>
                <IconRefresh size={13} /> Regenerate
              </button>
            )}
          </div>
        )}

        {!draft && citations.length > 0 && !v?.withheld && (
          <div className="flex flex-wrap gap-1.5 pl-4">
            {citations.map((c, i) => {
              const used = c.used !== false; // older messages have no flag: treat as used
              return (
                <button
                  key={c.tag}
                  onClick={() => onCitation(c)}
                  style={{ animationDelay: `${Math.min(i, 8) * 45}ms` }}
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

        {!draft && examLinks.length > 0 && (
          <div className="ml-4 rounded-r-md border-l-2 border-pen bg-(--pen)/5 p-3">
            <p className="mb-2 flex items-center gap-1.5 font-mono text-xs font-semibold uppercase tracking-wide text-pen">
              <IconFile size={14} /> Appeared in your exams
            </p>
            <ul className="space-y-2">
              {examLinks.map((e, i) => (
                <li key={i} className="text-sm text-foreground">
                  <span className="font-mono text-xs font-medium text-pen">
                    {e.source_file} · p{e.page ?? "?"}{e.available === false && " · saved excerpt"}
                  </span>
                  <p className="line-clamp-2 text-(--primary-3)">{e.snippet}</p>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  );
}
