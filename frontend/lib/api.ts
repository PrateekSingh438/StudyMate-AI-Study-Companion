// API client for the StudyMate backend. Centralizes the base URL, auth header,
// and JSON handling. The one non-trivial piece is streamChat(), which consumes
// the backend's Server-Sent Events stream: progress events, provisional draft
// tokens, then a final done event carrying the checked answer.

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

// Lightweight liveness check (used to detect a cold/sleeping backend). Resolves
// true if the server answers OK within the timeout; throws on network failure.
export async function health(timeoutMs = 4000): Promise<boolean> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(`${API}/health`, { signal: ctrl.signal });
    return res.ok;
  } finally {
    clearTimeout(timer);
  }
}

// ---- Types (mirror the backend schemas) ----
export interface KB {
  id: number;
  name: string;
  created_at: string;
}
export interface Doc {
  id: number;
  filename: string;
  doc_type: "notes" | "exam";
  status: "processing" | "ready" | "failed";
  error: string | null;
  num_chunks: number;
  skipped_pages: number;
  created_at: string;
}
interface SourceVersion {
  source_version?: string;
  index_version?: number;
  chunk_index?: number;
  available?: boolean;
}

export interface Citation extends SourceVersion {
  tag: string;
  source_file: string;
  page: number | null;
  doc_type: string | null;
  doc_id: number | null;
  snippet: string;
  // True when the answer actually cites this source inline; absent on older
  // messages saved before the flag existed (treat as used).
  used?: boolean;
}

// Fetch a rendered+highlighted PDF page as an object URL (authed; for <img src>).
export async function fetchDocumentPageImage(
  token: string,
  kbId: number,
  docId: number,
  page: number,
  q?: string,
  source_version?: string,
  signal?: AbortSignal,
): Promise<string> {
  const res = await fetch(`${API}/kb/${kbId}/documents/${docId}/page/${page}`, {
    method: "POST",
    signal,
    body: JSON.stringify({ snippet: q ?? "", source_version }),
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
  });
  if (!res.ok) throw new Error(`page ${res.status}`);
  return URL.createObjectURL(await res.blob());
}
export interface ExamLink extends SourceVersion {
  doc_id?: number;
  source_file: string;
  page: number | null;
  snippet: string;
}
export interface ConversationMeta {
  id: number;
  title: string;
  created_at: string;
}
// Result of the backend's agentic self-check: the answer's claims were verified
// against the retrieved sources after generation. `revised` means the draft
// failed and was rewritten from the sources before being finalized.
export interface Verification {
  verdict: "pass" | "fail" | "unavailable";
  rechecked?: boolean;
  unsupported?: string[];
  revised?: boolean;
  // The draft did not hold up and the refusal replaced it; reason says why.
  withheld?: boolean;
  reason?: "citations" | "unsupported";
}
export interface ChatMessage {
  id?: number;
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  exam_links?: ExamLink[];
  verification?: Verification | null;
  created_at?: string;
  streaming?: boolean;
  incomplete?: boolean;
}
export interface ConversationDetail {
  id: number;
  title: string;
  created_at: string;
  messages: ChatMessage[];
}

// ---- Core fetch helper ----
async function req<T>(
  path: string,
  token: string | null,
  options: RequestInit = {},
): Promise<T> {
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string>),
  };
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(`${API}${path}`, { ...options, headers });
  if (!res.ok) {
    // A 401 on an authenticated call means the session expired or the token is
    // invalid — clear it and bounce to login so the user isn't stuck on errors.
    if (res.status === 401 && token && typeof window !== "undefined") {
      if (!window.location.pathname.startsWith("/login")) {
        window.location.href = "/login?expired=1";
      }
    }
    let detail = `Request failed (${res.status})`;
    if (res.status === 429) {
      detail = "Too many requests — please wait a moment and try again.";
    } else {
      try {
        const body = await res.json();
        if (body?.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
      } catch {
        /* ignore */
      }
    }
    throw new ApiError(detail, res.status);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

/** An HTTP error from the API. `status` separates "missing" (404) from "unavailable" (5xx). */
export class ApiError extends Error {
  // A plain field, not a constructor parameter property: Node's type stripping
  // (used by the unit tests) rejects parameter properties.
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function jsonBody(data: unknown): RequestInit {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  };
}

// ---- Auth ----
// Sign-in calls send and accept cookies: the API keeps the session in an
// HttpOnly refresh cookie that page scripts cannot read.
const withCookie: RequestInit = { credentials: "include" };

export async function register(email: string, password: string) {
  return req<{ access_token: string }>("/auth/register", null, { ...jsonBody({ email, password }), ...withCookie });
}

export async function login(email: string, password: string) {
  // Backend uses an OAuth2 password form: username + password, urlencoded.
  const body = new URLSearchParams({ username: email, password });
  return req<{ access_token: string }>("/auth/login", null, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body,
    ...withCookie,
  });
}

/** A new access token from the refresh cookie; null when there is no session to restore.
 * Throws when the server could not be reached, so a blip is not mistaken for a sign-out. */
export async function refresh(): Promise<string | null> {
  try {
    const { access_token } = await req<{ access_token?: unknown }>("/auth/refresh", null,
      { method: "POST", ...withCookie });
    return typeof access_token === "string" ? access_token : null;
  } catch (e) {
    if (e instanceof ApiError && e.status >= 400 && e.status < 500 && e.status !== 429) return null;
    throw e;
  }
}

export interface Profile {
  id: number;
  email: string;
  name: string | null;
  institution: string | null;
  picture: string | null;
  created_at: string;
}

export async function getMe(token: string) {
  return req<Profile>("/auth/me", token);
}

export const updateProfile = (
  token: string,
  data: { name?: string; institution?: string; picture?: string },
) => req<Profile>("/auth/me", token, { ...jsonBody(data), method: "PATCH" });

export const changePassword = (token: string, current_password: string, new_password: string) =>
  req<{ ok: boolean }>("/auth/change-password", token, jsonBody({ current_password, new_password }));

export const deleteAllData = (token: string) =>
  req<{ deleted: boolean }>("/auth/me/data", token, { method: "DELETE" });

// Ends the session everywhere and clears the cookie, even if the access token has expired.
export const logout = (token: string | null) =>
  req("/auth/logout", token, { method: "POST", ...withCookie });

function base64url(bytes: Uint8Array) {
  return btoa(String.fromCharCode(...bytes)).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}

export async function startGoogleLogin() {
  const verifier = base64url(crypto.getRandomValues(new Uint8Array(32)));
  const proof = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  sessionStorage.setItem("google_verifier", verifier);
  window.location.assign(`${API}/auth/google/login?challenge=${base64url(new Uint8Array(proof))}`);
}

export async function exchangeGoogleCode(code: string) {
  const verifier = sessionStorage.getItem("google_verifier");
  sessionStorage.removeItem("google_verifier");
  if (!verifier) throw new Error("Sign-in expired.");
  return req<{ access_token: string }>("/auth/google/exchange", null, { ...jsonBody({ code, verifier }), ...withCookie });
}

// ---- Knowledge bases ----
export const listKBs = (token: string) => req<KB[]>("/kb", token);
export const createKB = (token: string, name: string) => req<KB>("/kb", token, jsonBody({ name }));
export const createDemoKB = (token: string) => req<KB>("/kb/demo", token, { method: "POST" });
export const getKB = (token: string, id: number) => req<KB>(`/kb/${id}`, token);
export const deleteKB = (token: string, id: number) =>
  req<{ deleted: number }>(`/kb/${id}`, token, { method: "DELETE" });

// ---- Documents ----
export const listDocuments = (token: string, kbId: number) =>
  req<Doc[]>(`/kb/${kbId}/documents`, token);

// Mirrors the backend's max_upload_mb so oversized files are rejected before
// any bytes leave the browser.
export const MAX_UPLOAD_MB = 25;

// XHR instead of fetch purely for upload progress events.
export function uploadDocument(
  token: string,
  kbId: number,
  file: File,
  docType: string,
  onProgress?: (pct: number) => void,
): Promise<Doc> {
  // One key per upload. If the connection drops after the server saved the file,
  // the retry sends the same key and gets the first record back, not a duplicate.
  const key = crypto.randomUUID();
  const send = () => new Promise<Doc>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API}/kb/${kbId}/documents`);
    xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.setRequestHeader("Idempotency-Key", key);
    xhr.timeout = 5 * 60 * 1000;
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        // A malformed success must still settle, or the panel stays busy forever.
        try {
          const doc = JSON.parse(xhr.responseText) as Doc;
          if (doc && typeof doc.id === "number") {
            resolve(doc);
            return;
          }
        } catch {
          /* fall through */
        }
        reject(new ApiError("The server sent an unreadable reply. Refresh to check the upload.", xhr.status));
        return;
      }
      let detail = xhr.status === 429
        ? "Too many requests — please wait a moment and try again."
        : `Upload failed (${xhr.status})`;
      try {
        const body = JSON.parse(xhr.responseText);
        if (body?.detail && typeof body.detail === "string") detail = body.detail;
      } catch {
        /* keep generic message */
      }
      reject(new ApiError(detail, xhr.status));
    };
    xhr.onerror = () => reject(new LostUpload("Network error during upload"));
    xhr.ontimeout = () => reject(new LostUpload("The upload timed out"));
    xhr.onabort = () => reject(new Error("Upload cancelled"));
    const form = new FormData();
    form.append("file", file);
    form.append("doc_type", docType);
    xhr.send(form);
  });
  return send().catch((e) => {
    if (e instanceof LostUpload) return send(); // one retry, same key
    throw e;
  });
}

class LostUpload extends Error {}

export const deleteDocument = (token: string, kbId: number, docId: number) =>
  req<{ deleted: number }>(`/kb/${kbId}/documents/${docId}`, token, { method: "DELETE" });

export const retryDocument = (token: string, kbId: number, docId: number) =>
  req<Doc>(`/kb/${kbId}/documents/${docId}/retry`, token, { method: "POST" });

// ---- Conversations ----
export const listConversations = (token: string, kbId: number) =>
  req<ConversationMeta[]>(`/chat/conversations?kb_id=${kbId}`, token);
export const getConversation = (token: string, convId: number) =>
  req<ConversationDetail>(`/chat/conversations/${convId}`, token);
export const renameConversation = (token: string, convId: number, title: string) =>
  req<ConversationMeta>(`/chat/conversations/${convId}`, token, {
    ...jsonBody({ title }),
    method: "PATCH",
  });
export const deleteConversation = (token: string, convId: number) =>
  req<{ deleted: number }>(`/chat/conversations/${convId}`, token, { method: "DELETE" });

// ---- Practice ----
export const generatePractice = (token: string, kbId: number, topic: string, n: number) =>
  req<{ questions: string }>(`/kb/${kbId}/practice`, token, jsonBody({ topic, n }));

// ---- Quiz ----
export interface QuizQuestion {
  question: string;
  options: string[];
  answer_index: number;
  explanation: string;
}
export const generateQuiz = (token: string, kbId: number, topic: string, n: number) =>
  req<{ questions: QuizQuestion[] }>(`/kb/${kbId}/quiz`, token, jsonBody({ topic, n }));

// ---- Exam insights ----
export interface ExamTopic {
  topic: string;
  count: number;
  example: string;
}
export const getExamAnalysis = (token: string, kbId: number) =>
  req<{ has_exams: boolean; topics: ExamTopic[] }>(`/kb/${kbId}/exam-analysis`, token);

export interface StudyTopic {
  topic: string;
  exam_frequency: number;
  in_notes: boolean;
  importance: "high" | "medium" | "low";
  example: string;
}
export const getStudyInsights = (token: string, kbId: number) =>
  req<{ has_docs: boolean; topics: StudyTopic[] }>(`/kb/${kbId}/study-insights`, token);

export interface StudyPlanDay {
  day: number;
  focus: string;
  topics: string[];
  tasks: string[];
}
export const generateStudyPlan = (token: string, kbId: number, days: number, hoursPerDay: number) =>
  req<{ has_docs: boolean; overview: string; days: StudyPlanDay[] }>(
    `/kb/${kbId}/study-plan`,
    token,
    jsonBody({ days, hours_per_day: hoursPerDay }),
  );

// ---- Stats / progress ----
export interface Badge {
  name: string;
  emoji: string;
  description: string;
}
export interface WeakTopic {
  topic: string;
  avg_pct: number;
  attempts: number;
}
export interface RecentItem {
  kind: "chat" | "quiz";
  title: string;
  kb_id: number | null;
  created_at: string;
}
export interface Stats {
  questions_asked: number;
  documents_uploaded: number;
  quizzes_taken: number;
  highest_score_pct: number;
  current_streak: number;
  longest_streak: number;
  member_since: string;
  badges: Badge[];
  weak_topics: WeakTopic[];
  recent: RecentItem[];
}
export const getStats = (token: string) => req<Stats>("/stats", token);

export const recordQuizAttempt = (
  token: string,
  kbId: number,
  topic: string,
  score: number,
  total: number,
) => req<{ ok: boolean }>("/stats/quiz-attempts", token, jsonBody({ kb_id: kbId, topic, score, total }));

// ---- Models (LLM picker) ----
export interface ModelInfo {
  id: string;
  label: string;
  description: string;
}
export const getModels = () =>
  req<{ default: string; models: ModelInfo[] }>("/models", null);

// ---- Personal model provider (your own API key) ----
export type ProviderId = "free" | "groq" | "gemini";
export interface ProviderInfo {
  id: Exclude<ProviderId, "free">;
  label: string;
  description: string;
  key_url: string;
  // Default models: strong writes and revises, fast rewrites searches and checks answers.
  strong: string;
  fast: string;
  models: { id: string; label: string }[];
}
export interface ProviderSettings {
  enabled: boolean;
  provider: ProviderId;
  strong: string | null;
  fast: string | null;
  // Saved keys by provider, as "…" plus the last four characters. Never the key itself.
  keys: Partial<Record<string, string>>;
  providers: ProviderInfo[];
}
export const getProvider = (token: string) => req<ProviderSettings>("/provider", token);
export const saveProvider = (
  token: string,
  body: { provider: ProviderId; strong?: string; fast?: string; key?: string },
) => req<ProviderSettings>("/provider", token, { ...jsonBody(body), method: "PUT" });
export const deleteProviderKey = (token: string, provider: string) =>
  req<ProviderSettings>("/provider/keys/" + encodeURIComponent(provider), token, { method: "DELETE" });

// ---- Streaming chat (SSE) ----
export type Run = {
  request_id: string; run_id: string; status: string; conversation_id: number;
  kb_id: number;
};

export const runStatus = (token: string, request: string, run?: string) =>
  req<Run>(run ? '/chat/runs/' + encodeURIComponent(run) : '/chat/requests/' + encodeURIComponent(request), token);
export const cancelRun = (token: string, run: string) =>
  req<Run>('/chat/runs/' + encodeURIComponent(run) + '/cancel', token, { method: "POST" });

// Where a run is in the agent loop. The chat shows these as a rail of steps.
export type Step = "search" | "sources" | "write" | "check";
export interface Progress {
  run: string;
  step: Step;
  label: string;
  sources?: number;
  partial?: boolean;
  // Times the check sent the answer back to be rewritten.
  revisions: number;
  // Tokens have arrived: the visible text is a draft until the check passes.
  drafting: boolean;
}

const tools: Record<string, string> = {
  search_notes: "Searching your notes", search_exam_papers: "Checking exam papers",
  retrieve_evidence: "Looking for sources",
};

// Fold one stream event into the run's progress; null when it changes nothing shown.
export function advance(p: Progress, data: { type: string; [k: string]: unknown }): Progress | null {
  switch (data.type) {
    case "status":
      if (data.stage === "writing") return { ...p, step: "write", label: "Writing the answer" };
      return { ...p, step: "search", label: data.stage === "refining" ? "Refining the search" : "Planning searches" };
    case "tool_started":
      return { ...p, step: "search", label: tools[data.tool as string] ?? "Searching" };
    case "evidence_ready": {
      const n = Number(data.source_count) || 0;
      return { ...p, step: "sources", sources: n, partial: !!data.partial,
        label: data.partial ? "Some sources are missing" : `Found ${n} source${n === 1 ? "" : "s"}` };
    }
    case "token":
      return p.drafting && p.step === "write" ? null : { ...p, step: "write", drafting: true, label: "Writing the answer" };
    case "verifying":
      return { ...p, step: "check", label: "Checking sources" };
    case "revision":
      return { ...p, step: "write", revisions: p.revisions + 1, label: "Revising the answer" };
    default:
      return null;
  }
}

export async function streamChat(
  kbId: number,
  question: string,
  token: string,
  conversationId: number | null,
  onToken: (t: string) => void,
  onDone: (m: {
    conversation_id: number;
    message_id: number;
    citations: Citation[];
    exam_links: ExamLink[];
    verification?: Verification | null;
    // Present when the self-check revised the draft: replaces the streamed text.
    content?: string;
  }) => void,
  opts: { model?: string; signal?: AbortSignal; regenerate?: boolean; targetId?: number;
    requestId?: string; progress?: (p: Progress) => void } = {},
) {
  const runId = opts.requestId ?? crypto.randomUUID();
  const res = await fetch(`${API}/chat/${kbId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify({
      request_id: opts.requestId,
      stream_version: opts.requestId ? 2 : undefined,
      question,
      conversation_id: conversationId,
      model: opts.model,
      run_id: runId,
      target_id: opts.targetId,
      regenerate: opts.regenerate || undefined,
    }),
    signal: opts.signal,
  });
  if (!res.ok || !res.body) {
    if (res.status === 401) window.location.replace("/login?expired=1");
    if (res.status === 409) {
      // Also sent when a saved API key can no longer be read.
      let detail = "Conversation changed. Reload it before retrying.";
      try {
        const body = await res.json();
        if (typeof body?.detail === "string" && body.detail.includes("API key")) detail = body.detail;
      } catch {
        /* keep generic message */
      }
      throw new Error(detail);
    }
    if (res.status === 429) {
      // The server distinguishes a short request burst from the daily model budget.
      let detail = "Too many requests. Please wait a moment.";
      try {
        const body = await res.json();
        if (typeof body?.detail === "string" && body.detail) detail = body.detail;
      } catch {
        /* keep generic message */
      }
      throw new Error(detail);
    }
    throw new Error(`Chat failed (${res.status})`);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let buffer = "", current: string | undefined, seq = 0, conversation = conversationId;
  let progress: Progress | null = null;
  const interrupted = new Error("The answer was interrupted.");
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done || opts.signal?.aborted) throw interrupted;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split(/\r?\n\r?\n/);
      buffer = parts.pop() || "";
      if (buffer.length > 500000) throw interrupted;
      for (const part of parts) {
        if (part.startsWith(":")) continue;
        if (!part.startsWith("data:")) throw interrupted;
        let data;
        try { data = JSON.parse(part.slice(5)); } catch { throw interrupted; }
        if (data?.v === 2) {
          if (data.request_id !== runId || (current && data.run_id !== current)) continue;
          if (!Number.isSafeInteger(data.seq) || data.seq < 1 || !data.run_id) throw interrupted;
          if (data.seq <= seq) continue;
          if (!seq) {
            if (data.type !== "run_started" || data.seq !== 1
                || (conversation && data.conversation_id !== conversation)) throw interrupted;
            current = data.run_id;
            conversation = data.conversation_id;
            progress = { run: data.run_id, step: "search", label: "Starting",
              revisions: 0, drafting: false };
            opts.progress?.(progress);
          } else if (data.seq !== seq + 1 || data.type === "run_started") throw interrupted;
          seq = data.seq;
          const next: Progress | null = progress && advance(progress, data);
          if (next) opts.progress?.(progress = next);
        } else if (opts.requestId || seq || data?.v != null) throw interrupted;
        if (data.type === "token") {
          if (typeof data.content !== "string") throw interrupted;
          onToken(data.content);
        } else if (data.type === "cancelled") throw new Error("Stopped");
        else if (data.type === "error") {
          if (data.code === "provider_limited") {
            throw new Error(typeof data.detail === "string" && data.detail ? data.detail
              : "The model's rate limit was reached. Try again in a minute.");
          }
          if (data.code === "key_rejected") {
            throw new Error(typeof data.detail === "string" && data.detail ? data.detail
              : "Your API key was rejected. Update it in Profile.");
          }
          throw data.error ? new Error(data.error) : interrupted;
        } else if (data.type === "done") {
          if (data.run_id !== (current || runId) || !data.message_id || !data.conversation_id
              || (conversation && conversation !== data.conversation_id)) throw interrupted;
          if (seq && (!Array.isArray(data.citations) || !Array.isArray(data.exam_links))) throw interrupted;
          onDone(data);
          return;
        }
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
}
