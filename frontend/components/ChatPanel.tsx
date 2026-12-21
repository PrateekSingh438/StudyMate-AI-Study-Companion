"use client";
// Chat workspace: past conversations beside the active thread. A question
// streams through the agent loop (shown live in the answer bubble), then the
// done event swaps in the checked answer with its citations and exam links.
// Streams can be stopped, resumed after a dropped connection, or retried.
import { useEffect, useState, useCallback, useRef, KeyboardEvent } from "react";
import Link from "next/link";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import * as api from "@/lib/api";
import { ChatMessage, Citation, Progress } from "@/lib/api";
import { MessageBubble } from "./MessageBubble";
import { EASE } from "./Dialog";
import { Button } from "./ui";
import { useToast } from "./Toast";
import {
  IconTarget, IconCalendar, IconSparkles, IconClipboard, IconChart,
  IconPlus, IconX, IconChevronDown, IconSend, IconCpu, IconCheck,
  IconStop, IconMenu, IconPencil, IconSearch, IconKey,
} from "./icons";

const MODEL_STORAGE_KEY = "sm_model";
const SUGGESTIONS = ["Summarise the main ideas in my notes", "Which topics come up most in my exams?"];

// Backend timestamps are naive UTC; pin them to UTC before diffing.
function timeAgo(iso: string): string {
  const utc = /Z|[+-]\d\d:?\d\d$/.test(iso) ? iso : iso + "Z";
  const s = Math.floor((Date.now() - new Date(utc).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  if (s < 7 * 86400) return `${Math.floor(s / 86400)}d ago`;
  return new Date(utc).toLocaleDateString();
}

const waiting = (label: string): Progress => ({ run: "", step: "search", label, revisions: 0, drafting: false });
const menuItem = "flex w-full cursor-pointer items-center gap-2.5 px-3 py-2 text-left text-sm text-(--primary-2) transition-colors hover:bg-(--soft) hover:text-foreground";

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
  const reduced = useReducedMotion();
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
  const [confirmId, setConfirmId] = useState<number | null>(null);
  const [activeId, setActiveId] = useState<number | null>(null);
  // The chat open right now. A slow delete reads this, not the id it closed over.
  const activeRef = useRef<number | null>(null);
  useEffect(() => { activeRef.current = activeId; }, [activeId]);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [recovery, setRecovery] = useState<api.Run | null>(null);
  const pending = useRef<{ key: string; run?: string; stopped?: boolean } | null>(null);
  const selection = useRef(0);
  const scrollRef = useRef<HTMLDivElement>(null);
  const atBottomRef = useRef(true); // only auto-scroll while the user is at the bottom
  const abortRef = useRef<AbortController | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const drawerRef = useRef<HTMLDivElement>(null);
  const toolsRef = useRef<HTMLButtonElement>(null);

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

  // With a personal key, the key's models answer and the free-tier picker steps aside.
  const [own, setOwn] = useState<{ label: string; strong: string; fast: string } | null>(null);
  useEffect(() => {
    let live = true;
    api.getProvider(token).then((s) => {
      const spec = s.providers?.find((p) => p.id === s.provider);
      const name = (id: string | null) => spec?.models.find((m) => m.id === id)?.label ?? id ?? "";
      if (live) setOwn(spec ? { label: spec.label, strong: name(s.strong), fast: name(s.fast) } : null);
    }).catch(() => {});
    return () => { live = false; };
  }, [token]);

  // Esc closes menus and the drawer, "/" focuses the composer, Ctrl/Cmd+K starts a new chat.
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

  useEffect(() => {
    if (convOpen) drawerRef.current?.querySelector<HTMLElement>("button")?.focus();
  }, [convOpen]);

  // A first tap arms delete; it disarms itself after a few seconds.
  useEffect(() => {
    if (confirmId == null) return;
    const timer = setTimeout(() => setConfirmId(null), 3500);
    return () => clearTimeout(timer);
  }, [confirmId]);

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
      /* the list refreshes again after the next answer */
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

  // Follow the stream only while the user is at the bottom.
  useEffect(() => {
    if (atBottomRef.current) scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight });
  }, [messages, progress]);

  // Grow the composer with its text, up to about five rows.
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
    textareaRef.current?.focus();
  }

  async function removeConversation(id: number) {
    if (sending) return;
    if (confirmId !== id) {
      setConfirmId(id);
      return;
    }
    setConfirmId(null);
    try {
      await api.deleteConversation(token, id);
    } catch {
      toast("Couldn't delete the conversation", "error");
      return;
    }
    // Only clear the screen if the deleted chat is still the one open and no
    // answer is streaming. The user may have moved to another chat meanwhile.
    if (activeRef.current === id && !pending.current) newChat();
    loadConversations();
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
      if (!last) return prev;
      next[next.length - 1] = { ...last, streaming: false, ...patch };
      return next;
    });
  }

  async function stop() {
    const entry = pending.current;
    if (!entry || entry.stopped) return;
    entry.stopped = true;
    setProgress((p) => p && { ...p, label: "Stopping" });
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
      // The run opened its conversation; a retry belongs in the same one.
      setActiveId((id) => id ?? run.conversation_id);
      setRecovery(run.resumable || run.status === "active" ? run : null);
      void loadConversations();
    }
  }

  async function runStream(question: string, regenerate: boolean, resume?: api.Run) {
    selection.current++;
    const entry = { key: resume?.request_id ?? crypto.randomUUID(), run: resume?.run_id, stopped: false };
    pending.current = entry;
    setRecovery(null);
    setProgress(waiting(resume ? "Resuming" : "Connecting"));
    if (resume) finalizeLast({ content: "", streaming: true, incomplete: false,
      verification: null, citations: [], exam_links: [] });
    setSending(true);
    atBottomRef.current = true;

    const appendToken = (t: string) =>
      setMessages((prev) => {
        const next = [...prev];
        const last = next[next.length - 1];
        if (!last) return prev; // the thread was cleared under the stream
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
          // A revised, withheld or tidied answer replaces the streamed draft.
          ...(meta.content ? { content: meta.content } : {}),
        });
        if (!activeId) setActiveId(meta.conversation_id);
        loadConversations();
      }, { requestId: entry.key, resume: resume?.run_id, progress(p) {
          if (pending.current !== entry || entry.stopped) return;
          entry.run = p.run;
          setProgress(p);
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
        setProgress(null);
        setSending(false);
        abortRef.current = null;
      }
    }
  }

  async function send(text = input) {
    const question = text.trim();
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

  // An interrupted turn saved nothing, so ask the same question again in its place.
  function retry() {
    const question = messages.at(-2);
    if (sending || !messages.at(-1)?.incomplete || question?.role !== "user") return;
    setMessages((prev) => [...prev.slice(0, -1),
      { role: "assistant", content: "", streaming: true, citations: [], exam_links: [] }]);
    void runStream(question.content, false);
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      send();
    }
  }

  const visibleConversations = convFilter.trim()
    ? conversations.filter((c) => c.title.toLowerCase().includes(convFilter.trim().toLowerCase()))
    : conversations;

  const rowAction = "touch-reveal grid h-7 w-7 cursor-pointer place-items-center rounded-md text-(--primary-3) opacity-0 transition-opacity hover:bg-(--soft) focus-visible:opacity-100 group-hover:opacity-100 disabled:cursor-not-allowed";

  // Conversation list, shared by the desktop sidebar and the mobile drawer.
  const conversationList = (onPick?: () => void) => (
    <>
      {visibleConversations.map((c) => (
        <div key={c.id} className={`group relative flex items-center rounded-lg transition-colors duration-150 ${
          activeId === c.id ? "bg-(--soft) text-foreground" : "text-(--primary-2) hover:bg-(--soft)"}`}>
          {editingId === c.id ? (
            <input
              value={editTitle}
              autoFocus
              aria-label="Conversation title"
              maxLength={60}
              onChange={(e) => setEditTitle(e.target.value)}
              onBlur={commitRename}
              onKeyDown={(e) => {
                e.stopPropagation();
                if (e.key === "Enter") commitRename();
                if (e.key === "Escape") setEditingId(null);
              }}
              className="m-1 w-full rounded-md border border-(--hairline) bg-surface px-2 py-1 text-sm text-foreground outline-none focus:ring-2 focus:ring-(--mark)/60"
            />
          ) : (
            <>
              <button
                disabled={sending}
                aria-current={activeId === c.id ? "true" : undefined}
                onClick={() => {
                  selectConversation(c.id);
                  onPick?.();
                }}
                className="min-w-0 flex-1 cursor-pointer rounded-lg px-2.5 py-2 text-left text-sm disabled:cursor-not-allowed disabled:opacity-60"
              >
                <span className="block truncate">{c.title}</span>
                <span className="block text-[11px] text-(--primary-3)">{timeAgo(c.created_at)}</span>
              </button>
              <span className="flex shrink-0 items-center pr-1">
                <button
                  disabled={sending}
                  onClick={() => {
                    setEditingId(c.id);
                    setEditTitle(c.title);
                  }}
                  title="Rename conversation"
                  aria-label="Rename conversation"
                  className={`${rowAction} hover:text-foreground`}
                >
                  <IconPencil size={13} />
                </button>
                <button
                  disabled={sending}
                  onClick={() => removeConversation(c.id)}
                  onBlur={() => confirmId === c.id && setConfirmId(null)}
                  title={confirmId === c.id ? "Click again to delete" : "Delete conversation"}
                  aria-label={confirmId === c.id ? "Confirm delete" : "Delete conversation"}
                  className={confirmId === c.id
                    ? "grid h-7 cursor-pointer place-items-center rounded-md bg-(--pen)/10 px-2 text-[11px] font-medium text-pen"
                    : `${rowAction} hover:text-pen`}
                >
                  {confirmId === c.id ? "Delete?" : <IconX size={14} />}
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

  // Keep the search while a filter is applied, or a delete below the threshold
  // leaves "No matches." with no way to clear it.
  const conversationSearch = (conversations.length > 3 || convFilter !== "") && (
    <div className="relative mb-2">
      <IconSearch size={14} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-(--primary-3)" />
      <input
        value={convFilter}
        onChange={(e) => setConvFilter(e.target.value)}
        placeholder="Search chats"
        aria-label="Search chats"
        className="w-full rounded-lg border border-(--hairline) bg-transparent py-1.5 pl-8 pr-2 text-sm text-foreground outline-none placeholder:text-(--primary-3) focus:border-(--primary-3)"
      />
    </div>
  );

  const newChatButton = (after?: () => void) => (
    <Button onClick={() => { newChat(); after?.(); }} disabled={sending} className="w-full" variant="secondary"
      title="New chat (Ctrl+K)">
      <IconPlus size={16} /> New chat
    </Button>
  );

  return (
    <div className="flex h-full">
      {/* conversation sidebar (desktop) */}
      <nav aria-label="Conversations" className="hidden w-60 shrink-0 flex-col border-r border-(--hairline) md:flex">
        <div className="p-3 pb-2">{newChatButton()}</div>
        <div className="px-3">{conversationSearch}</div>
        <div className="scroll-thin flex-1 space-y-0.5 overflow-y-auto px-2 pb-2">{conversationList()}</div>
      </nav>

      {/* conversation drawer (mobile) */}
      <AnimatePresence>
        {convOpen && (
          <motion.div key="drawer" className="fixed inset-0 z-40 md:hidden"
            initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            transition={{ duration: reduced ? 0 : 0.2 }}>
            <div className="absolute inset-0 bg-black/40" onClick={() => setConvOpen(false)} />
            <motion.div ref={drawerRef} role="dialog" aria-modal="true" aria-label="Conversations"
              initial={reduced ? false : { x: "-100%" }} animate={{ x: 0 }} exit={reduced ? undefined : { x: "-100%" }}
              transition={{ duration: reduced ? 0 : 0.3, ease: EASE }}
              className="absolute left-0 top-0 flex h-full w-72 max-w-[82%] flex-col border-r border-(--hairline) bg-surface p-3 shadow-(--shadow-md)">
              <div className="mb-2 flex items-center justify-between">
                <span className="text-sm font-semibold text-foreground">Conversations</span>
                <button onClick={() => setConvOpen(false)} aria-label="Close conversations"
                  className="grid h-9 w-9 cursor-pointer place-items-center rounded-lg text-(--primary-3) hover:bg-(--soft) hover:text-foreground">
                  <IconX size={18} />
                </button>
              </div>
              <div className="mb-2">{newChatButton(() => setConvOpen(false))}</div>
              {conversationSearch}
              <div className="scroll-thin flex-1 space-y-0.5 overflow-y-auto">
                {conversationList(() => setConvOpen(false))}
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* thread */}
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center justify-between gap-2 border-b border-(--hairline) px-4 py-2.5">
          <div className="flex items-center gap-1.5">
            <button onClick={() => setConvOpen(true)} aria-label="Conversations" title="Conversations"
              className="grid h-9 w-9 cursor-pointer place-items-center rounded-lg text-(--primary-3) hover:bg-(--soft) hover:text-foreground md:hidden">
              <IconMenu size={18} />
            </button>
            <h2 className="font-display text-sm font-semibold text-foreground">Chat</h2>
          </div>
          <div className="flex items-center gap-2">
            {own ? (
              <Link href="/profile#model-provider" title={`${own.strong} writes · ${own.fast} checks`}
                aria-label={`Using your ${own.label} key: ${own.strong} writes, ${own.fast} checks. Change in Profile.`}
                className="inline-flex items-center gap-1.5 rounded-md border border-(--hairline) px-2.5 py-2 text-sm font-medium text-(--primary-2) transition-colors hover:bg-(--soft) hover:text-foreground">
                <IconKey size={15} />
                <span className="hidden max-w-36 truncate sm:inline">Your {own.label} key</span>
              </Link>
            ) : models.length > 0 && (
              <div className="relative">
                <button
                  onClick={() => setModelOpen((o) => !o)}
                  title="Choose the AI model"
                  aria-haspopup="menu"
                  aria-expanded={modelOpen}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-(--hairline) px-2.5 py-2 text-sm font-medium text-(--primary-2) transition-colors hover:bg-(--soft) hover:text-foreground"
                >
                  <IconCpu size={15} />
                  <span className="hidden max-w-28 truncate sm:inline">{currentModel?.label || "Model"}</span>
                  <IconChevronDown size={14} className={`transition-transform ${modelOpen ? "rotate-180" : ""}`} />
                </button>
                {modelOpen && (
                  <>
                    <div className="fixed inset-0 z-10" onClick={() => setModelOpen(false)} />
                    <div role="menu" className="glass-strong pop-in absolute right-0 z-20 mt-1.5 w-60 overflow-hidden rounded-lg py-1">
                      {models.map((m) => (
                        <button key={m.id} role="menuitemradio" aria-checked={m.id === model}
                          onClick={() => pickModel(m.id)} className={`${menuItem} items-start`}>
                          <IconCheck size={15} className={`mt-0.5 shrink-0 ${m.id === model ? "text-foreground" : "text-transparent"}`} />
                          <span className="min-w-0">
                            <span className="block font-medium text-foreground">{m.label}</span>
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
              <Button ref={toolsRef} variant="secondary" onClick={() => setToolsOpen((o) => !o)} aria-haspopup="menu"
                aria-label="Study tools" aria-expanded={toolsOpen}>
                <IconSparkles size={16} /> <span className="hidden sm:inline">Study tools</span>
                <IconChevronDown size={15} className={`transition-transform ${toolsOpen ? "rotate-180" : ""}`} />
              </Button>
              {toolsOpen && (
                <>
                  <div className="fixed inset-0 z-10" onClick={() => setToolsOpen(false)} />
                  <div role="menu" className="glass-strong pop-in absolute right-0 z-20 mt-1.5 w-52 overflow-hidden rounded-lg py-1">
                    {tools.map(({ label, icon: Icon, fn }) => (
                      <button key={label} role="menuitem" className={menuItem}
                        onClick={() => {
                          // The dialog returns focus to whatever had it when it opened.
                          toolsRef.current?.focus();
                          setToolsOpen(false);
                          fn();
                        }}>
                        <Icon size={16} /> {label}
                      </button>
                    ))}
                  </div>
                </>
              )}
            </div>
          </div>
        </div>

        <div ref={scrollRef} onScroll={onThreadScroll} className="scroll-thin flex-1 space-y-5 overflow-y-auto p-4">
          {messages.length === 0 ? (
            <div className="grid h-full place-items-center text-center">
              <div className="fade-in max-w-sm">
                <p className="font-display text-lg font-semibold text-foreground">
                  Ask about <span className="text-gradient">your notes</span>
                </p>
                <p className="mt-1.5 text-sm text-(--primary-3)">
                  Answers come only from this course&apos;s documents, cited to the page and checked before they settle.
                </p>
                <div className="mt-5 flex flex-col items-center gap-2">
                  {SUGGESTIONS.map((s) => (
                    <button key={s} onClick={() => send(s)}
                      className="cursor-pointer rounded-full border border-(--hairline) px-3.5 py-1.5 text-xs text-(--primary-2) transition-colors hover:border-(--primary-3) hover:text-foreground">
                      {s}
                    </button>
                  ))}
                </div>
                <p className="mt-5 hidden text-xs text-(--primary-3) md:block">
                  <kbd className="rounded border border-(--hairline) bg-(--soft) px-1.5 py-0.5 font-mono text-[11px]">/</kbd> to type ·{" "}
                  <kbd className="rounded border border-(--hairline) bg-(--soft) px-1.5 py-0.5 font-mono text-[11px]">Ctrl K</kbd> new chat
                </p>
              </div>
            </div>
          ) : (
            messages.map((m, i) => {
              const last = i === messages.length - 1;
              return (
                <MessageBubble
                  key={i}
                  message={m}
                  progress={last && m.streaming ? progress : null}
                  onCitation={onCitation}
                  onRegenerate={m.role === "assistant" && last && !sending && !m.incomplete ? regenerate : undefined}
                  onRetry={last && m.incomplete && !sending && !recovery?.resumable ? retry : undefined}
                />
              );
            })
          )}
        </div>

        <div className="border-t border-(--hairline) p-3">
          {recovery && (
            <div role="status" className="msg-in mb-2 flex flex-wrap items-center gap-3 text-sm text-(--primary-2)">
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
            </div>
          )}
          <div className="flex items-end gap-2 rounded-xl border border-(--hairline) bg-surface p-2 transition-shadow focus-within:border-(--primary-3) focus-within:ring-2 focus-within:ring-(--mark)/50">
            <textarea
              aria-label="Ask about your notes"
              ref={textareaRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={onKeyDown}
              rows={1}
              maxLength={4000}
              placeholder="Ask about your notes…"
              className="max-h-32 min-w-0 flex-1 resize-none overflow-y-auto bg-transparent px-2 py-1.5 text-sm text-foreground outline-none placeholder:text-(--primary-3)"
            />
            {sending ? (
              <Button variant="secondary" onClick={stop} title="Stop generating">
                <IconStop size={15} /> Stop
              </Button>
            ) : (
              <Button onClick={() => send()} disabled={!input.trim()}>
                <IconSend size={16} /> Send
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
