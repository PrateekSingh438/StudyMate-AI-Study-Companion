import { test, expect } from "@playwright/test";
import { createServer } from "node:http";

const gemini = {
  id: "gemini", label: "Google Gemini", description: "Your own Gemini quota.", key_url: "https://example.org/keys",
  strong: "gemini-3.8-flash", fast: "gemini-3.5-flash-lite",
  models: [{ id: "gemini-3.8-flash", label: "Gemini 3.8 Flash" }, { id: "gemini-3.5-flash-lite", label: "Gemini 3.5 Flash-Lite" }],
};
const login = { access_token: "fake." + Buffer.from(JSON.stringify({ exp: Date.now()/1000+600 })).toString("base64url") + ".mock" };

for (const mobile of [false, true]) {
  test(mobile ? "mobile dark" : "desktop", async ({ page }) => {
    page.setDefaultTimeout(15000);
    const kb = { id: 1, name: "Synthetic algorithms", created_at: new Date().toISOString() };
    const citation = { tag: "S1", source_file: "graph.pdf", page: 4, doc_id: 1, snippet: "Queue", used: true };
    let request = "", cancelled = false, uploaded = false, deleted = false, interruptions = 0;
    const server = createServer(async (req, res) => {
      res.setHeader("Access-Control-Allow-Origin", "http://127.0.0.1:3178");
      res.setHeader("Access-Control-Allow-Credentials", "true");
      res.setHeader("Access-Control-Allow-Headers", "authorization,content-type,idempotency-key");
      res.setHeader("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS");
      if (req.method === "OPTIONS") return res.end();
      const path = req.url!.split("?")[0];
      let raw = "";
      for await (const part of req) raw += part;
      const data = raw.startsWith("{") ? JSON.parse(raw) : {};
      if (path === "/chat/1") {
        request = data.request_id || request;
        res.writeHead(200, { "Content-Type": "text/event-stream" });
        let seq = 0;
        const send = (type: string, extra = {}) => res.write("data: " + JSON.stringify({
          type, v: 2, seq: ++seq, request_id: request, run_id: "run", conversation_id: 1, ...extra
        }) + "\n\n");
        send("run_started");
        send("token", { content: "Provisional text", provisional: true });
        send("verifying");
        if (data.question === "Stop this") return;
        if (data.question === "Withhold") {
          send("done", { message_id: 5, content: "I couldn't find this in your uploaded documents.",
            citations: [citation], exam_links: [],
            verification: { verdict: "fail", unsupported: [], withheld: true, reason: "citations" } });
          return res.end();
        }
        // "Interrupt" drops the first attempt; the retry completes.
        if (data.question !== "Interrupt" || interruptions++) {
          send("done", { message_id: 3, content: "BFS uses a queue [S1].", citations: [citation],
            exam_links: [], verification: { verdict: "pass", unsupported: [] } });
        }
        return res.end();
      }
      if (path.endsWith("/cancel")) cancelled = true;
      if (path === "/chat/conversations/1" && req.method === "DELETE") deleted = true;
      if (path === "/kb/1/documents" && req.method === "POST") uploaded = raw.includes("synthetic.pdf");
      const responses: Record<string, unknown> = {
        "/auth/login": login,
        "/auth/me": { ...kb, email: "local@example.org" },
        "/kb/1/documents": uploaded ? [{id:1, filename:"synthetic.pdf", doc_type:"notes", status:"ready",
          num_chunks:1, skipped_pages:0, created_at:kb.created_at}] : [],
        "/kb": [kb], "/kb/1": kb, "/models": { models: [], default: "" },
        "/provider": { enabled: true, provider: "gemini", strong: "gemini-3.8-flash", fast: "gemini-3.5-flash-lite",
          keys: { gemini: "…wxyz" }, providers: [gemini] },
        "/chat/conversations": deleted ? [] : [{ id: 1, title: "Synthetic thread", created_at: kb.created_at }],
        "/kb/1/quiz": { questions: [{ question: "Which structure?", answer_index: 0,
          options: ["Queue","Stack","Set","Tree"], explanation: "Queue [S1]" }] },
        "/kb/1/study-plan": { has_docs: true, overview: "Draft schedule", days: [{ day: 1, focus: "BFS", topics: ["Trees"], tasks: ["Review graphs"] }] },
        "/kb/1/practice": { questions: "1. Explain a queue." },
        "/stats": { weak_topics: [], recent: [], quizzes_taken: 0, questions_asked: 0, current_streak: 0, documents_uploaded: 0 },
        "/chat/runs/run": { kb_id: 1, run_id: "run", request_id: request, conversation_id: 1,
          status: cancelled ? "cancelled" : "failed" },
      };
      res.setHeader("Content-Type","application/json");
      res.end(JSON.stringify(responses[path] ?? []));
    });
    await new Promise<void>(resolve => server.listen(8178, "127.0.0.1", resolve));
    try {
      if (mobile) {
        await page.setViewportSize({ width: 375, height: 812 });
        await page.addInitScript(() => localStorage.setItem("studymate_theme","dark"));
      }
      await page.goto("/login");
      const click = (name: string) => page.getByRole("button", {name, exact:true}).click();
      await page.getByLabel("Email").fill("local@example.org");
      await page.getByLabel("Password", {exact:true}).fill("synthetic-password");
      await click("Sign in");
      await page.getByRole("heading", { name: kb.name }).first().click();
      if (mobile) await click("Documents");
      // The drop zone is a keyboard target, and the Notes / Exam switch reports its state.
      await expect(page.getByRole("button", { name: /Upload notes/ })).toBeVisible();
      await click("exam");
      await expect(page.getByRole("button", { name: "exam", exact: true })).toHaveAttribute("aria-pressed", "true");
      await expect(page.getByRole("button", { name: /Upload exam papers/ })).toBeVisible();
      await click("notes");
      await page.locator('input[type=file]').setInputFiles({
        name:"synthetic.pdf", mimeType:"application/pdf", buffer:Buffer.from("%PDF-1.4 synthetic fixture")
      });
      await expect(page.getByText("synthetic.pdf").first()).toBeVisible();
      if (mobile) await click("Chat");
      // A personal key replaces the free-tier model picker with a link to its settings.
      await expect(page.getByRole("link", { name: /Using your Google Gemini key: Gemini 3.8 Flash writes/ })).toBeVisible();
      const ask = async (q: string) => {
        await page.getByLabel("Ask about your notes").fill(q);
        await click("Send");
      };
      await ask("Stop this");
      await expect(page.getByText("Checking sources")).toBeVisible();
      await expect(page.getByText("Draft · not yet checked")).toBeVisible();
      await expect(page.getByTitle("Copy answer")).toHaveCount(0);
      await click("Stop");
      await expect.poll(() => cancelled).toBe(true);
      cancelled = false;
      await ask("Interrupt");
      await click("Retry");
      await expect(page.getByText("Verified against your sources")).toBeVisible();
      await page.getByRole("button", {name:"[S1]"}).first().click();
      await expect(page.getByRole("heading", {name:"Source detail"})).toBeVisible();
      await click("Close source");
      await click("Regenerate");
      await expect(page.getByTitle("Copy answer")).toBeVisible();
      await ask("Withhold");
      await expect(page.getByText("Draft withheld")).toBeVisible();
      await expect(page.getByText(/didn't tie its statements to your sources/)).toBeVisible();
      if (!mobile) {
        // Deleting a conversation takes a second, deliberate tap.
        await click("Delete conversation");
        await expect(page.getByRole("button", { name: "Confirm delete" })).toBeVisible();
        expect(deleted).toBe(false);
        await click("Confirm delete");
        await expect.poll(() => deleted).toBe(true);
      }
      for (const name of ["Quiz","Practice questions","Study plan"]) {
        await click("Study tools");
        await page.getByRole("menuitem",{name}).click();
        const dialog = page.getByRole("dialog");
        if (name === "Study plan") {
          await dialog.getByLabel("Days").fill("1");
          await click("Generate plan");
          await expect(dialog.getByText("Review graphs")).toBeVisible();
        } else {
          await dialog.getByLabel("Topic").fill("BFS");
          await dialog.getByLabel("Question count").fill("1");
          await click(name === "Quiz" ? "Start" : "Generate");
          await expect(dialog.getByText(name === "Quiz" ? /Which structure/ : /Explain a queue/)).toBeVisible();
        }
        if (name === "Quiz") {
          await dialog.getByRole("button", {name:/Queue/}).click();
          await click("Submit");
          await expect(dialog.getByText(/Score: 1/)).toBeVisible();
        }
        if (name === "Study plan") {
          // Escape closes a dialog and hands focus back to the menu button.
          await page.keyboard.press("Escape");
          await expect(dialog).toHaveCount(0);
          await expect(page.getByRole("button", { name: "Study tools" })).toBeFocused();
        } else {
          await dialog.getByTitle("Close").click();
        }
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    } finally {
      server.closeAllConnections();
      server.close();
    }
  });
}

test("model provider settings", async ({ page }) => {
  page.setDefaultTimeout(15000);
  const created = new Date().toISOString();
  let state = { enabled: true, provider: "free", strong: null as string | null, fast: null as string | null,
    keys: {} as Record<string, string>, providers: [gemini] };
  const sent: Record<string, unknown>[] = [];
  let signedIn = false;
  const server = createServer(async (req, res) => {
    res.setHeader("Access-Control-Allow-Origin", "http://127.0.0.1:3178");
    res.setHeader("Access-Control-Allow-Credentials", "true");
    res.setHeader("Access-Control-Allow-Headers", "authorization,content-type,idempotency-key");
    res.setHeader("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS");
    if (req.method === "OPTIONS") return res.end();
    const path = req.url!.split("?")[0];
    let raw = "";
    for await (const part of req) raw += part;
    res.setHeader("Content-Type", "application/json");
    if (path === "/provider" && req.method === "PUT") {
      const body = JSON.parse(raw);
      sent.push(body);
      if (body.key === "bad-synthetic-key-0000") {
        res.statusCode = 422;
        return res.end(JSON.stringify({ detail: "Google Gemini rejected this key." }));
      }
      const keys = body.key ? { ...state.keys, [body.provider]: "…" + body.key.slice(-4) } : state.keys;
      state = { ...state, provider: body.provider, strong: body.strong ?? null, fast: body.fast ?? null, keys };
      return res.end(JSON.stringify(state));
    }
    if (path === "/provider/keys/gemini" && req.method === "DELETE") {
      state = { ...state, provider: "free", strong: null, fast: null, keys: {} };
      return res.end(JSON.stringify(state));
    }
    if (path === "/auth/login") signedIn = true;
    const responses: Record<string, unknown> = {
      "/auth/login": login,
      // Stands in for the HttpOnly refresh cookie the real API sets at sign-in.
      "/auth/refresh": signedIn ? login : {},
      "/auth/me": { id: 1, email: "local@example.org", name: "Synthetic", institution: null, picture: null, created_at: created },
      "/stats": { questions_asked: 0, documents_uploaded: 0, quizzes_taken: 0, highest_score_pct: 0, current_streak: 0,
        longest_streak: 0, member_since: created, badges: [], weak_topics: [], recent: [] },
      "/provider": state,
    };
    res.end(JSON.stringify(responses[path] ?? []));
  });
  await new Promise<void>(resolve => server.listen(8178, "127.0.0.1", resolve));
  try {
    await page.goto("/login");
    await page.getByLabel("Email").fill("local@example.org");
    await page.getByLabel("Password", { exact: true }).fill("synthetic-password");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page).toHaveURL(/dashboard/);
    // A reload restores the session from the refresh cookie.
    await page.reload();
    await expect(page.getByRole("link", { name: "Profile and settings" })).toBeVisible();
    await expect(page).toHaveURL(/dashboard/);
    await page.getByRole("link", { name: "Profile and settings" }).click();
    const provider = page.getByLabel("Provider");
    await expect(provider).toHaveValue("free");
    await expect(page.getByText("In use")).toBeVisible();

    await provider.selectOption("gemini");
    await expect(page.getByLabel("Strong model")).toHaveValue("gemini-3.8-flash");
    await expect(page.getByLabel("Fast model")).toHaveValue("gemini-3.5-flash-lite");
    await expect(page.getByText("Add your Google Gemini key to use it.")).toBeVisible();
    const save = page.getByRole("button", { name: "Save", exact: true });
    await expect(save).toBeDisabled();

    const key = page.getByLabel("API key");
    await expect(key).toHaveAttribute("type", "password");
    await key.fill("bad-synthetic-key-0000");
    await save.click();
    await expect(page.getByRole("alert").filter({ hasText: "rejected" })).toHaveText("Google Gemini rejected this key.");

    await key.fill("good-synthetic-key-wxyz");
    await page.getByLabel("Fast model").selectOption("gemini-3.8-flash");
    await save.click();
    await expect(page.getByText("Saved. New answers use your Google Gemini key.")).toBeVisible();
    await expect(page.getByText("…wxyz")).toBeVisible();
    await expect(page.getByText("In use")).toBeVisible();
    await expect(page.locator("input[type=password]#api-key")).toHaveCount(0);
    expect(sent.at(-1)).toEqual({ provider: "gemini", strong: "gemini-3.8-flash", fast: "gemini-3.8-flash",
      key: "good-synthetic-key-wxyz" });

    // Removing takes a second tap, then the key field returns.
    await page.getByRole("button", { name: "Remove your Google Gemini key" }).click();
    await page.getByRole("button", { name: "Confirm removing your Google Gemini key" }).click();
    await expect(page.getByText("Google Gemini key removed. New answers use the free tier.")).toBeVisible();
    await expect(page.getByLabel("API key")).toBeVisible();
  } finally {
    server.closeAllConnections();
    server.close();
  }
});

// Audit 02: deleting chat A, then answering in chat B, cleared B mid-stream and crashed React.
test("a slow delete of another chat leaves the live answer alone", async ({ page }) => {
  page.setDefaultTimeout(15000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const created = new Date().toISOString();
  const kb = { id: 1, name: "Synthetic algorithms", created_at: created };
  const threads = [{ id: 1, title: "Thread A", created_at: created }, { id: 2, title: "Thread B", created_at: created }];
  let releaseDelete = () => {};
  const deleteGate = new Promise<void>((resolve) => { releaseDelete = resolve; });
  let deleted = false;
  const server = createServer(async (req, res) => {
    res.setHeader("Access-Control-Allow-Origin", "http://127.0.0.1:3178");
    res.setHeader("Access-Control-Allow-Credentials", "true");
    res.setHeader("Access-Control-Allow-Headers", "authorization,content-type,idempotency-key");
    res.setHeader("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS");
    if (req.method === "OPTIONS") return res.end();
    const path = req.url!.split("?")[0];
    let raw = "";
    for await (const part of req) raw += part;
    const data = raw.startsWith("{") ? JSON.parse(raw) : {};
    if (path === "/chat/conversations/1" && req.method === "DELETE") {
      await deleteGate; // held until the answer in B is streaming
      deleted = true;
      res.setHeader("Content-Type", "application/json");
      return res.end(JSON.stringify({ deleted: 1 }));
    }
    if (path === "/chat/1") {
      res.writeHead(200, { "Content-Type": "text/event-stream" });
      let seq = 0;
      const send = (type: string, extra = {}) => res.write("data: " + JSON.stringify({
        type, v: 2, seq: ++seq, request_id: data.request_id, run_id: "run", conversation_id: 2, ...extra,
      }) + "\n\n");
      send("run_started");
      send("token", { content: "BFS uses ", provisional: true });
      releaseDelete();
      await new Promise((r) => setTimeout(r, 800)); // let the delete response land first
      send("token", { content: "a queue [S1].", provisional: true });
      send("done", { message_id: 9, content: "BFS uses a queue [S1].", exam_links: [],
        citations: [{ tag: "S1", source_file: "graph.pdf", page: 4, doc_id: 1, snippet: "Queue", used: true }],
        verification: { verdict: "pass", unsupported: [] } });
      return res.end();
    }
    const detail = (id: number) => ({ ...threads[id - 1], messages: [
      { id: id * 10, role: "user", content: `Earlier question in ${threads[id - 1].title}`, created_at: created }] });
    const responses: Record<string, unknown> = {
      "/auth/login": login,
      "/auth/me": { ...kb, email: "local@example.org" },
      "/kb": [kb], "/kb/1": kb, "/kb/1/documents": [], "/models": { models: [], default: "" },
      "/provider": { enabled: true, provider: "free", strong: null, fast: null, keys: {}, providers: [gemini] },
      "/chat/conversations": deleted ? threads.slice(1) : threads,
      "/chat/conversations/1": detail(1), "/chat/conversations/2": detail(2),
      "/stats": { weak_topics: [], recent: [], quizzes_taken: 0, questions_asked: 0, current_streak: 0, documents_uploaded: 0 },
    };
    res.setHeader("Content-Type", "application/json");
    res.end(JSON.stringify(responses[path] ?? []));
  });
  await new Promise<void>((resolve) => server.listen(8178, "127.0.0.1", resolve));
  try {
    await page.goto("/login");
    await page.getByLabel("Email").fill("local@example.org");
    await page.getByLabel("Password", { exact: true }).fill("synthetic-password");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await page.getByRole("heading", { name: kb.name }).first().click();
    const row = (title: string) => page.locator("div.group", { hasText: title });
    await row("Thread A").getByRole("button", { name: /Thread A/ }).click();
    await expect(page.getByText("Earlier question in Thread A")).toBeVisible();
    await row("Thread A").getByRole("button", { name: "Delete conversation" }).click();
    await row("Thread A").getByRole("button", { name: "Confirm delete" }).click();
    // The delete is still in flight. Move to B and ask there.
    await row("Thread B").getByRole("button", { name: /Thread B/ }).click();
    await expect(page.getByText("Earlier question in Thread B")).toBeVisible();
    await page.getByLabel("Ask about your notes").fill("How does BFS work?");
    await page.getByRole("button", { name: "Send", exact: true }).click();
    await expect.poll(() => deleted).toBe(true);
    await expect(page.getByText("BFS uses a queue")).toBeVisible();
    await expect(page.getByText("Earlier question in Thread B")).toBeVisible();
    await expect(row("Thread A")).toHaveCount(0);
    expect(errors).toEqual([]);
  } finally {
    server.closeAllConnections();
    server.close();
  }
});

// Audit 08: a pending "Confirm remove" for one provider carried over to another.
test("a removal confirmation stays with its own provider", async ({ page }) => {
  page.setDefaultTimeout(15000);
  const created = new Date().toISOString();
  const groq = { ...gemini, id: "groq", label: "Groq", strong: "openai/gpt-oss-120b", fast: "openai/gpt-oss-20b",
    models: [{ id: "openai/gpt-oss-120b", label: "GPT-OSS 120B" }, { id: "openai/gpt-oss-20b", label: "GPT-OSS 20B" }] };
  const state = { enabled: true, provider: "gemini", strong: "gemini-3.8-flash", fast: "gemini-3.5-flash-lite",
    keys: { gemini: "…wxyz", groq: "…abcd" }, providers: [gemini, groq] };
  const removed: string[] = [];
  const server = createServer(async (req, res) => {
    res.setHeader("Access-Control-Allow-Origin", "http://127.0.0.1:3178");
    res.setHeader("Access-Control-Allow-Credentials", "true");
    res.setHeader("Access-Control-Allow-Headers", "authorization,content-type");
    res.setHeader("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS");
    if (req.method === "OPTIONS") return res.end();
    const path = req.url!.split("?")[0];
    for await (const part of req) void part;
    res.setHeader("Content-Type", "application/json");
    if (path.startsWith("/provider/keys/") && req.method === "DELETE") {
      removed.push(path.split("/").at(-1)!);
      return res.end(JSON.stringify(state));
    }
    const responses: Record<string, unknown> = {
      "/auth/login": login,
      "/auth/me": { id: 1, email: "local@example.org", name: "Synthetic", institution: null, picture: null, created_at: created },
      "/stats": { questions_asked: 0, documents_uploaded: 0, quizzes_taken: 0, highest_score_pct: 0, current_streak: 0,
        longest_streak: 0, member_since: created, badges: [], weak_topics: [], recent: [] },
      "/provider": state,
    };
    res.end(JSON.stringify(responses[path] ?? []));
  });
  await new Promise<void>((resolve) => server.listen(8178, "127.0.0.1", resolve));
  try {
    await page.goto("/login");
    await page.getByLabel("Email").fill("local@example.org");
    await page.getByLabel("Password", { exact: true }).fill("synthetic-password");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page).toHaveURL(/dashboard/);
    await page.getByRole("link", { name: "Profile and settings" }).click();
    await page.getByRole("button", { name: "Remove your Google Gemini key" }).click();
    await expect(page.getByRole("button", { name: "Confirm removing your Google Gemini key" })).toBeVisible();
    await page.getByLabel("Provider").selectOption("groq");
    await expect(page.getByLabel("Strong model")).toHaveValue("openai/gpt-oss-120b");
    // Read the label once, without retrying: an auto-waiting check would sit out the
    // 3.5 s reset timer and pass even when the confirmation carried over.
    const groqButton = page.getByRole("button", { name: /your Groq key$/ });
    expect(await groqButton.getAttribute("aria-label")).toBe("Remove your Groq key");
    // One click on Groq only arms its own confirmation; nothing is deleted.
    await groqButton.click();
    await page.waitForTimeout(300);
    expect(removed).toEqual([]);
    await expect(page.getByRole("button", { name: "Confirm removing your Groq key" })).toBeVisible();
  } finally {
    server.closeAllConnections();
    server.close();
  }
});
