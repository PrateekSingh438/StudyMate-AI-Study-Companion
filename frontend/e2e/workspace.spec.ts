import { test, expect } from "@playwright/test";
import { createServer } from "node:http";

for (const mobile of [false, true]) {
  test(mobile ? "mobile dark" : "desktop", async ({ page }) => {
    page.setDefaultTimeout(15000);
    const kb = { id: 1, name: "Synthetic algorithms", created_at: new Date().toISOString() };
    const citation = { tag: "S1", source_file: "graph.pdf", page: 4, doc_id: 1, snippet: "Queue", used: true };
    let request = "", cancelled = false, uploaded = false;
    const server = createServer(async (req, res) => {
      res.setHeader("Access-Control-Allow-Origin", "http://127.0.0.1:3178");
      res.setHeader("Access-Control-Allow-Headers", "authorization,content-type");
      res.setHeader("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
      if (req.method === "OPTIONS") return res.end();
      const path = req.url!.split("?")[0];
      let raw = "";
      for await (const part of req) raw += part;
      const data = raw.startsWith("{") ? JSON.parse(raw) : {};
      if (path === "/chat/1" || path.endsWith("/resume")) {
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
        if (data.question !== "Interrupt") {
          send("done", { message_id: 3, content: "BFS uses a queue [S1].", citations: [citation],
            exam_links: [], verification: { verdict: "pass", unsupported: [] } });
        }
        return res.end();
      }
      if (path.endsWith("/cancel")) cancelled = true;
      if (path === "/kb/1/documents" && req.method === "POST") uploaded = raw.includes("synthetic.pdf");
      const responses: Record<string, unknown> = {
        "/auth/login": { access_token: "fake." + Buffer.from(JSON.stringify({ exp: Date.now()/1000+600 })).toString("base64url") + ".mock" },
        "/auth/me": { ...kb, email: "local@example.org" },
        "/kb/1/documents": uploaded ? [{id:1, filename:"synthetic.pdf", doc_type:"notes", status:"ready",
          num_chunks:1, skipped_pages:0, created_at:kb.created_at}] : [],
        "/kb": [kb], "/kb/1": kb, "/models": { models: [], default: "" },
        "/kb/1/quiz": { questions: [{ question: "Which structure?", answer_index: 0,
          options: ["Queue","Stack","Set","Tree"], explanation: "Queue [S1]" }] },
        "/kb/1/study-plan": { has_docs: true, overview: "Draft schedule", days: [{ day: 1, focus: "BFS", topics: ["Trees"], tasks: ["Review graphs"] }] },
        "/kb/1/practice": { questions: "1. Explain a queue." },
        "/stats": { weak_topics: [], recent: [], quizzes_taken: 0, questions_asked: 0, current_streak: 0, documents_uploaded: 0 },
        "/chat/runs/run": { kb_id: 1, run_id: "run", request_id: request, conversation_id: 1,
          status: cancelled ? "cancelled" : "interrupted", resumable: !cancelled },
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
      await page.locator('input[type=file]').setInputFiles({
        name:"synthetic.pdf", mimeType:"application/pdf", buffer:Buffer.from("%PDF-1.4 synthetic fixture")
      });
      await expect(page.getByText("synthetic.pdf").first()).toBeVisible();
      if (mobile) await click("Chat");
      const ask = async (q: string) => {
        await page.getByLabel("Ask about your notes").fill(q);
        await click("Send");
      };
      await ask("Stop this");
      await expect(page.getByText("Checking sources")).toBeVisible();
      await expect(page.getByTitle("Copy answer")).toHaveCount(0);
      await click("Stop");
      await expect.poll(() => cancelled).toBe(true);
      cancelled = false;
      await ask("Interrupt");
      await click("Resume answer");
      await expect(page.getByText("Verified against your sources")).toBeVisible();
      await page.getByRole("button", {name:"[S1]"}).first().click();
      await expect(page.getByRole("heading", {name:"Source detail"})).toBeVisible();
      await click("Close source");
      await click("Regenerate");
      await expect(page.getByTitle("Copy answer")).toBeVisible();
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
        await dialog.getByTitle("Close").click();
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    } finally {
      server.closeAllConnections();
      server.close();
    }
  });
}
