"use client";
// Chat workspace: a sidebar of past conversations plus the active thread. Sending
// a question streams the assistant's answer token-by-token via the SSE client,
// then attaches citations and exam links from the final "done" event. The stream
// can be stopped mid-flight, and on small screens the conversation list moves into
// a slide-over drawer.
import { useEffect, useState, useCallback, useRef, KeyboardEvent, MouseEvent } from "react";
import * as api from "@/lib/api";
import { ChatMessage, Citation } from "@/lib/api";
import { MessageBubble } from "./MessageBubble";
import { Button } from "./ui";
import { useToast } from "./Toast";
import {
  IconTarget, IconCalendar, IconSparkles, IconClipboard, IconChart,
  IconPlus, IconX, IconChevronDown, IconSend, IconCpu, IconCheck,
  IconStop, IconMenu, IconPencil, IconSearch, IconMessage,
} from "./icons";

const MODEL_STORAGE_KEY = "sm_model";

// Backend timestamps are naive UTC; pin them to UTC before diffing so the
// relative time isn't off by the local timezone offset.
function timeAgo(iso: string): string {
  const utc = /Z|[+-]\d\d:?\d\d$/.test(iso) ? iso : iso + "Z";
  const s = Math.floor((Date.now() - new Date(utc).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  if (s < 7 * 86400) return `${Math.floor(s / 86400)}d ago`;
  return new Date(utc).toLocaleDateString();
}

export function ChatPanel({
  token,
  kbId,
  onCitation,
  onOpenPractice,
  onOpenQuiz,
  onOpenExamInsights,
  onOpenStudyInsights,
  onOpenStudyPlan,
}: {
  token: string;
  kbId: number;
  onCitation: (c: Citation) => void;
  onOpenPractice: () => void;
  onOpenQuiz: () => void;
  onOpenExamInsights: () => void;
  onOpenStudyInsights: () => void;
  onOpenStudyPlan: () => void;
}) {
  const { toast } = useToast();
  const [toolsOpen, setToolsOpen] = useState(false);
  const [convOpen, setConvOpen] = useState(false); // mobile conversation drawer
  const tools = [
    { label: "Key topics", icon: IconTarget, fn: onOpenStudyInsights },
    { label: "Study plan", icon: IconCalendar, fn: onOpenStudyPlan },
    { label: "Practice questions", icon: IconSparkles, fn: onOpenPractice },
    { label: "Quiz", icon: IconClipboard, fn: onOpenQuiz },
    { label: "Exam insights", icon: IconChart, fn: onOpenExamInsights },
  ];
  const [conversations, setConversations] = useState<api.ConversationMeta[]>([]);
  const [convFilter, setConvFilter] = useState("");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [activeId, setActiveId] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [stage, setStage] = useState("");
  const [recovery, setRecovery] = useState<api.Run | null>(null);
  const pending = useRef<{ key: string; run?: string; stopped?: boolean } | null>(null);
  const selection = useRef(0);
  const scrollRef = useRef<HTMLDivElement>(null);
  const atBottomRef = useRef(true); // only auto-scroll while the user is at the bottom
  const abortRef = useRef<AbortController | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // LLM picker: available models + current selection (persisted across sessions).
  const [models, setModels] = useState<api.ModelInfo[]>([]);
  const [model, setModel] = useState<string>("");
  const [modelOpen, setModelOpen] = useState(false);

  useEffect(() => {
    api.getModels().then(({ default: def, models }) => {
      setModels(models);
      const saved = typeof window !== "undefined" ? localStorage.getItem(MODEL_STORAGE_KEY) : null;
      setModel(saved && models.some((m) => m.id === saved) ? saved : def);
    }).catch(() => {});
  }, []);

  // Global keys: Esc closes menus/drawers, "/" focuses the composer, Ctrl/Cmd+K
  // starts a new chat.
  useEffect(() => {
    function onKey(e: globalThis.KeyboardEvent) {
      if (e.key === "Escape") {
        setModelOpen(false);
        setToolsOpen(false);
        setConvOpen(false);
        return;
      }
      const t = e.target as HTMLElement;
      const typing = t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable;
      if (e.key === "/" && !typing) {
        e.preventDefault();
        textareaRef.current?.focus();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (abortRef.current) return;
        selection.current++;
        setRecovery(null);
        setActiveId(null);
        setMessages([]);
        textareaRef.current?.focus();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  function pickModel(id: string) {
    setModel(id);
    setModelOpen(false);
    if (typeof window !== "undefined") localStorage.setItem(MODEL_STORAGE_KEY, id);
  }
  const currentModel = models.find((m) => m.id === model);

  const loadConversations = useCallback(async () => {
    try {
      setConversations(await api.listConversations(token, kbId));
    } catch {
      /* ignore */
    }
  }, [token, kbId]);

  useEffect(() => {
    let active = true;
    api.listConversations(token, kbId).then((list) => {
      if (active) setConversations(list);
    }).catch(() => {});
    return () => {
      active = false;
      pending.current = null;
      selection.current = -1;
      abortRef.current?.abort();
    };
  }, [token, kbId]);

  function onThreadScroll() {
    const el = scrollRef.current;
    if (!el) return;
    atBottomRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  }

  // Follow the stream only while the user is at the bottom; never yank them back
  // down if they've scrolled up to read something.
  useEffect(() => {
    if (atBottomRef.current) {
      scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight });
    }
  }, [messages]);

  // Auto-grow the input as the user types multi-line, capped at ~5 rows (max-h-32).
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 128)}px`;
  }, [input]);

  async function selectConversation(id: number) {
    if (sending) return;
    try {
      const ticket = ++selection.current;
      const detail = await api.getConversation(token, id);
      if (abortRef.current || ticket !== selection.current) return;
      setRecovery(null);
      setActiveId(id);
      setMessages(detail.messages);
      atBottomRef.current = true;
    } catch {
      toast("Couldn't load that conversation", "error");
    }
  }

  function newChat() {
    if (sending) return;
    selection.current++;
    setRecovery(null);
    setActiveId(null);
    setMessages([]);
  }

  async function removeConversation(id: number, e: MouseEvent) {
    e.stopPropagation();
    if (sending) return;
    try {
      await api.deleteConversation(token, id);
    } catch {
      toast("Couldn't delete the conversation", "error");
      return;
    }
    if (activeId === id) newChat();
    loadConversations();
  }

  function startRename(c: api.ConversationMeta, e: MouseEvent) {
    e.stopPropagation();
    setEditingId(c.id);
    setEditTitle(c.title);
  }

  async function commitRename() {
    const id = editingId;
    const title = editTitle.trim();
    setEditingId(null);
    if (id == null || !title) return;
    try {
      await api.renameConversation(token, id, title);
      loadConversations();
    } catch {
      toast("Couldn't rename the conversation", "error");
    }
  }

  function finalizeLast(patch: Partial<ChatMessage>) {
    setMessages((prev) => {
      const next = [...prev];
      const last = next[next.length - 1];
      next[next.length - 1] = { ...last, streaming: false, ...patch };
      return next;
    });
  }

  async function stop() {
    const entry = pending.current;
    if (!entry || entry.stopped) return;
    entry.stopped = true;
    setStage("Stopping");
    try {
      const id = entry.run ?? (await api.runStatus(token, entry.key)).run_id;
      await api.cancelRun(token, id);
    } catch {
      toast("Stop could not be confirmed. Check the conversation.", "error");
    } finally {
      if (pending.current === entry) abortRef.current?.abort();
    }
  }

  async function reconcile(run: api.Run) {
    if (run.kb_id !== kbId) return;
    if (run.status === "completed") {
      const ticket = ++selection.current;
      const detail = await api.getConversation(token, run.conversation_id);
      if (ticket !== selection.current) return;
      setMessages(detail.messages);
      setActiveId(detail.id);
      setRecovery(null);
      void loadConversations();
    } else {
      setRecovery(run.resumable || run.status === "active" ? run : null);
    }
  }

  async function runStream(question: string, regenerate: boolean, resume?: api.Run) {
    selection.current++;
    const entry = { key: resume?.request_id ?? crypto.randomUUID(), run: resume?.run_id, stopped: false };
    pending.current = entry;
    setRecovery(null);
    setStage(resume ? "Resuming" : "Connecting");
    if (resume) finalizeLast({ content: "", streaming: true, incomplete: false,
      verification: null, citations: [], exam_links: [] });
    setSending(true);
    atBottomRef.current = true;

    const appendToken = (t: string) =>
      setMessages((prev) => {
        const next = [...prev];
        const last = next[next.length - 1];
        next[next.length - 1] = { ...last, content: last.content + t };
        return next;
      });

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await api.streamChat(kbId, question, token, activeId, appendToken, (meta) => {
        if (entry !== pending.current) return;
        finalizeLast({
          id: meta.message_id,
          citations: meta.citations,
          exam_links: meta.exam_links,
          verification: meta.verification ?? null,
          // When the self-check revised the draft, swap in the corrected text.
          ...(meta.content ? { content: meta.content } : {}),
        });
        if (!activeId) setActiveId(meta.conversation_id);
        loadConversations();
      }, { requestId: entry.key, resume: resume?.run_id, progress(run, label) {
          if (pending.current !== entry || entry.stopped) return;
          entry.run = run;
          setStage(label);
        }, model: model || undefined, signal: controller.signal, regenerate,
        targetId: regenerate ? messages.at(-1)?.id : undefined });
    } catch (e) {
      if (pending.current !== entry) return;
      if (regenerate) setMessages(messages);
      else finalizeLast({ incomplete: true });
      const snapshot = await api.runStatus(token, entry.key, entry.run).catch(() => null);
      if (pending.current !== entry) return;
      if (snapshot) await reconcile(snapshot).catch(() => setRecovery(snapshot));
      if (snapshot?.status !== "completed" && !entry.stopped) {
        toast(e instanceof Error ? e.message : "The answer was interrupted.", "error");
      }
    } finally {
      if (pending.current === entry) {
        pending.current = null;
        setStage("");
        setSending(false);
        abortRef.current = null;
      }
    }
  }

  async function send() {
    const question = input.trim();
    if (!question || sending) return;
    setInput("");
    setMessages((prev) => [
      ...prev,
      { role: "user", content: question },
      { role: "assistant", content: "", streaming: true, citations: [], exam_links: [] },
    ]);
    await runStream(question, false);
  }

  // Re-ask the last question; the new answer replaces the old one (also in the DB).
  function regenerate() {
    if (sending) return;
    const lastUser = [...messages].reverse().find((m) => m.role === "user");
    if (!lastUser) return;
    setMessages((prev) => {
      const next = [...prev];
      if (next.length && next[next.length - 1].role === "assistant") next.pop();
      next.push({ role: "assistant", content: "", streaming: true, citations: [], exam_links: [] });
      return next;
    });
    void runStream(lastUser.content, true);
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  }

  const visibleConversations = convFilter.trim()
    ? conversations.filter((c) => c.title.toLowerCase().includes(convFilter.trim().toLowerCase()))
    : conversations;

  // Conversation list, reused by the desktop sidebar and the mobile drawer.
  const conversationList = (onPick?: () => void) => (
    <>
      {visibleConversations.map((c) => (
        <div
          key={c.id}
          onClick={() => {
            if (editingId === c.id) return;
            selectConversation(c.id);
            onPick?.();
          }}
          className={`group flex cursor-pointer items-center justify-between rounded-lg px-2.5 py-2 text-sm transition-colors duration-150 ${
            activeId === c.id
              ? "bg-[var(--soft)] text-[var(--primary)] dark:bg-[var(--soft)] dark:text-[var(--primary)]"
              : "text-(--primary-2) hover:bg-(--soft)  "
          }`}
        >
          {editingId === c.id ? (
            <input
              value={editTitle}
              autoFocus
              onChange={(e) => setEditTitle(e.target.value)}
              onClick={(e) => e.stopPropagation()}
              onBlur={commitRename}
              onKeyDown={(e) => {
                e.stopPropagation();
                if (e.key === "Enter") commitRename();
                if (e.key === "Escape") setEditingId(null);
              }}
              className="w-full rounded border border-[var(--hairline)] bg-white px-1.5 py-0.5 text-sm text-foreground outline-none dark:border-[var(--hairline)]  "
            />
          ) : (
            <>
              <span className="min-w-0 flex-1">
                <span className="block truncate">{c.title}</span>
                <span className="block text-[11px] text-(--primary-3)">{timeAgo(c.created_at)}</span>
              </span>
              <span className="ml-1 flex shrink-0 items-center">
                <button
                  onClick={(e) => startRename(c, e)}
                  title="Rename conversation"
                  aria-label="Rename conversation"
                  className="touch-reveal grid h-6 w-6 place-items-center rounded text-(--primary-2) opacity-0 transition-opacity hover:text-[var(--primary)] focus-visible:opacity-100 group-hover:opacity-100  dark:hover:text-[var(--primary)]"
                >
                  <IconPencil size={13} />
                </button>
                <button
                  onClick={(e) => removeConversation(c.id, e)}
                  title="Delete conversation"
                  aria-label="Delete conversation"
                  className="touch-reveal grid h-6 w-6 place-items-center rounded text-(--primary-2) opacity-0 transition-opacity hover:text-pen focus-visible:opacity-100 group-hover:opacity-100 "
                >
                  <IconX size={14} />
                </button>
              </span>
            </>
          )}
        </div>
      ))}
      {visibleConversations.length === 0 && (
        <p className="px-2 py-4 text-center text-xs text-(--primary-3)">
          {conversations.length === 0 ? "No conversations yet." : "No matches."}
        </p>
      )}
    </>
  );

  const conversationSearch = conversations.length > 3 && (
    <div className="relative mb-2">
      <IconSearch size={14} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-(--primary-3)" />
      <input
        value={convFilter}
        onChange={(e) => setConvFilter(e.target.value)}
        placeholder="Search chats"
        className="w-full rounded-lg border border-(--hairline) bg-transparent py-1.5 pl-8 pr-2 text-sm text-(--primary-2) outline-none placeholder:text-(--primary-3) focus:border-[var(--hairline)]   dark:focus:border-[var(--hairline)]"
      />
    </div>
  );

  return (
    <div className="flex h-full">
      {/* conversation sidebar (desktop) */}
      <div className="hidden w-56 shrink-0 flex-col border-r border-(--hairline)  md:flex">
        <div className="p-3 pb-2">
          <Button onClick={newChat} className="w-full" variant="secondary" title="New chat (Ctrl+K)">
            <IconPlus size={16} /> New chat
          </Button>
        </div>
        <div className="px-3">{conversationSearch}</div>
        <div className="scroll-thin flex-1 space-y-1 overflow-y-auto px-2 pb-2">
          {conversationList()}
        </div>
      </div>

      {/* conversation drawer (mobile) */}
      {convOpen && (
        <div className="fixed inset-0 z-40 md:hidden">
          <div className="fade-in absolute inset-0 bg-black/40" onClick={() => setConvOpen(false)} />
          <div className="drawer-in absolute left-0 top-0 flex h-full w-72 max-w-[80%] flex-col bg-white p-3 shadow-xl ">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-sm font-semibold text-foreground ">Conversations</span>
              <button
                onClick={() => setConvOpen(false)}
                aria-label="Close"
                className="grid h-7 w-7 place-items-center rounded text-(--primary-3) hover:text-foreground "
              >
                <IconX size={18} />
              </button>
            </div>
            <Button
              onClick={() => {
                newChat();
                setConvOpen(false);
              }}
              variant="secondary"
              className="mb-2 w-full"
            >
              <IconPlus size={16} /> New chat
            </Button>
            {conversationSearch}
            <div className="scroll-thin flex-1 space-y-1 overflow-y-auto">
              {conversationList(() => setConvOpen(false))}
            </div>
          </div>
        </div>
      )}

      {/* thread */}
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center justify-between gap-2 border-b border-(--hairline) px-4 py-2.5 ">
          <div className="flex items-center gap-1.5">
            <button
              onClick={() => setConvOpen(true)}
              aria-label="Conversations"
              title="Conversations"
              className="grid h-9 w-9 place-items-center rounded-lg text-(--primary-3) hover:bg-(--soft)   md:hidden"
            >
              <IconMenu size={18} />
            </button>
            <h2 className="font-display text-sm font-semibold text-foreground ">Chat</h2>
          </div>
          <div className="flex items-center gap-2">
            {/* Model picker */}
            {models.length > 0 && (
              <div className="relative">
                <button
                  onClick={() => setModelOpen((o) => !o)}
                  title="Choose the AI model"
                  aria-haspopup="menu"
                  aria-expanded={modelOpen}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-(--hairline) px-2.5 py-2 text-sm font-medium text-(--primary-2) transition-colors hover:bg-(--soft)   "
                >
                  <IconCpu size={15} className="text-[var(--primary)]" />
                  <span className="hidden max-w-28 truncate sm:inline">{currentModel?.label || "Model"}</span>
                  <IconChevronDown size={14} className={`transition-transform ${modelOpen ? "rotate-180" : ""}`} />
                </button>
                {modelOpen && (
                  <>
                    <div className="fixed inset-0 z-10" onClick={() => setModelOpen(false)} />
                    <div role="menu" className="glass-strong pop-in absolute right-0 z-20 mt-1.5 w-60 overflow-hidden rounded-xl py-1">
                      {models.map((m) => (
                        <button
                          key={m.id}
                          role="menuitemradio"
                          aria-checked={m.id === model}
                          onClick={() => pickModel(m.id)}
                          className="flex w-full items-start gap-2 px-3 py-2 text-left hover:bg-(--soft) "
                        >
                          <IconCheck size={15} className={`mt-0.5 shrink-0 ${m.id === model ? "text-[var(--primary)]" : "text-transparent"}`} />
                          <span className="min-w-0">
                            <span className="block text-sm font-medium text-foreground ">{m.label}</span>
                            <span className="block text-xs text-(--primary-3)">{m.description}</span>
                          </span>
                        </button>
                      ))}
                    </div>
                  </>
                )}
              </div>
            )}
            <div className="relative">
            <Button
              variant="secondary"
              onClick={() => setToolsOpen((o) => !o)}
              aria-haspopup="menu"
              aria-label="Study tools"
              aria-expanded={toolsOpen}
            >
              <IconSparkles size={16} /> <span className="hidden sm:inline">Study tools</span>
              <IconChevronDown size={15} className={`transition-transform ${toolsOpen ? "rotate-180" : ""}`} />
            </Button>
            {toolsOpen && (
              <>
                <div className="fixed inset-0 z-10" onClick={() => setToolsOpen(false)} />
                <div role="menu" className="glass-strong pop-in absolute right-0 z-20 mt-1.5 w-48 overflow-hidden rounded-xl py-1">
                  {tools.map(({ label, icon: Icon, fn }) => (
                    <button
                      key={label}
                      role="menuitem"
                      onClick={() => {
                        setToolsOpen(false);
                        fn();
                      }}
                      className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-sm text-(--primary-2) hover:bg-(--soft)  "
                    >
                      <Icon size={16} className="text-[var(--primary)]" /> {label}
                    </button>
                  ))}
                </div>
              </>
            )}
            </div>
          </div>
        </div>

        <div ref={scrollRef} onScroll={onThreadScroll} className="scroll-thin flex-1 space-y-4 overflow-y-auto p-4">
          {messages.length === 0 ? (
            <div className="grid h-full place-items-center text-center">
              <div className="max-w-sm">
                <div className="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-2xl bg-[var(--btn)] text-[var(--on-btn)] shadow-lg shadow-black/15 ring-1 ring-white/20">
                  <IconMessage size={26} />
                </div>
                <p className="font-display text-lg font-semibold text-(--primary-2) ">Ask a question</p>
                <p className="mt-1.5 text-sm text-(--primary-3) ">
                  Answers come only from this knowledge base&apos;s documents, with citations and links to past exam questions.
                </p>
                <p className="mt-4 text-xs text-(--primary-3)">
                  Tip: press <kbd className="rounded-md border border-(--hairline) bg-white/60 px-1.5 py-0.5 font-sans  ">/</kbd> to start typing,{" "}
                  <kbd className="rounded-md border border-(--hairline) bg-white/60 px-1.5 py-0.5 font-sans  ">Ctrl+K</kbd> for a new chat.
                </p>
              </div>
            </div>
          ) : (
            messages.map((m, i) => (
              <MessageBubble
                key={i}
                message={m}
                onCitation={onCitation}
                onRegenerate={
                  m.role === "assistant" && i === messages.length - 1 && !sending
                    ? regenerate
                    : undefined
                }
              />
            ))
          )}
        </div>

        <div className="border-t border-(--hairline) p-3 ">
          <div role="status" aria-live="polite" className="text-sm text-(--primary-2)">
            {stage && <p className="mb-2">{stage}</p>}
            {recovery && <div className="mb-2 flex flex-wrap items-center gap-3">
              <span>Connection interrupted</span>
              <Button variant="secondary" onClick={async () => {
                if (recovery.resumable) {
                  void runStream("", !!messages.at(-1)?.id, recovery);
                  return;
                }
                const ticket = selection.current;
                try {
                  const updated = await api.runStatus(token, recovery.request_id, recovery.run_id);
                  if (ticket === selection.current) await reconcile(updated);
                } catch { toast("Unable to check this answer.", "error"); }
              }}>{recovery.resumable ? "Resume answer" : "Check status"}</Button>
            </div>}
          </div>
          <div className="flex items-end gap-2 rounded-2xl border border-(--hairline) bg-white/70 p-2 backdrop-blur-sm transition-colors focus-within:border-[var(--hairline)] focus-within:ring-2 focus-within:ring-[var(--hairline)]   dark:focus-within:ring-[var(--hairline)]">
            <textarea
              aria-label="Ask about your notes"
              ref={textareaRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={onKeyDown}
              rows={1}
              placeholder="Ask about your notes…"
              className="min-w-0 max-h-32 flex-1 resize-none overflow-y-auto bg-transparent px-2 py-1.5 text-sm text-foreground outline-none "
            />
            {sending ? (
              <Button variant="secondary" onClick={stop} title="Stop generating">
                <IconStop size={15} /> Stop
              </Button>
            ) : (
              <Button onClick={send} disabled={!input.trim()}>
                <IconSend size={16} /> Send
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
