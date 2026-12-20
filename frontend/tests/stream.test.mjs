import { test } from "node:test";
import assert from "node:assert/strict";
import { fetchDocumentPageImage, streamChat, getMe, advance } from "../lib/api.ts";

function mockStream(t, end) {
  t.mock.method(globalThis, "fetch", async (url, options) => {
    const body = JSON.parse(options.body);
    const token = { type: "token", content: "first" };
    const data = [token, ...end(body)].map((event) => "data: " + JSON.stringify(event) + "\n\n").join("");
    return new Response(data);
  });
}

test("unexpected EOF does not finalize partial text", async (t) => {
  mockStream(t, () => []);
  const done = t.mock.fn();
  await assert.rejects(streamChat(1, "Hi", "test", null, () => {}, done), /interrupted/);
  assert.equal(done.mock.callCount(), 0);
});

test("an error event rejects the turn", async (t) => {
  mockStream(t, () => [{ type: "error", error: "retry later" }]);
  await assert.rejects(streamChat(1, "Hi", "test", null, () => {}, assert.fail), /retry later/);
});

test("only a matching run can finish regeneration", async (t) => {
  mockStream(t, (body) => {
    assert.equal(body.target_id, 7);
    return [{ type: "done", run_id: body.run_id, message_id: 8, conversation_id: 2 }];
  });
  const done = t.mock.fn();
  await streamChat(1, "Hi", "test", 2, () => {}, done, { regenerate: true, targetId: 7 });
  assert.equal(done.mock.calls[0].arguments[0].message_id, 8);
});

test("only an authentication failure redirects to sign-in", async (t) => {
  const location = { pathname: "/dashboard", href: "" };
  globalThis.window = { location };
  t.after(() => { delete globalThis.window; });
  const fetch = t.mock.method(globalThis, "fetch", async () => { throw new Error("timeout"); });
  await assert.rejects(getMe("test"), /timeout/);
  assert.equal(location.href, "");
  fetch.mock.mockImplementation(async () => new Response("", { status: 401 }));
  await assert.rejects(getMe("test"));
  assert.equal(location.href, "/login?expired=1");
});


test("switching sources cancels the versioned page request", async (t) => {
  const request = new AbortController();
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(JSON.parse(options.body).source_version, "original");
    assert.equal(options.signal, request.signal);
    return new Promise((_, reject) => options.signal.addEventListener("abort", () => reject(options.signal.reason)));
  });
  const pending = fetchDocumentPageImage("token", 1, 2, 3, "text", "original", request.signal);
  request.abort();
  await assert.rejects(pending, { name: "AbortError" });
});

for (const gap of [false, true]) {
  test("fragmented v2 stream " + (gap ? "interrupts on gaps" : "ignores repeats and old runs"), async t => {
    const requestId = crypto.randomUUID();
    const frame = (seq, type, extra={}) => "data: " + JSON.stringify({
      v: 2, seq, type, run_id: "current", request_id: requestId, ...extra
    }) + "\r\n\r\n";
    const wire = ": heartbeat\r\n\r\n" + frame(1, "run_started", {conversation_id:2})
      + frame(2, "token", {content:"\u2713"}) + frame(2, "token", {content:"duplicate"})
      + frame(3, "token", {run_id:"other", content:"old"}) + frame(3, "future")
      + frame(gap ? 5 : 4, "done", {conversation_id:2, message_id:3, content:"final", citations:[], exam_links:[]});
    t.mock.method(globalThis,"fetch",async () => new Response(new ReadableStream({
      start(c) { for (const byte of new TextEncoder().encode(wire)) c.enqueue(Uint8Array.of(byte)); c.close(); }
    })));
    const tokens = [], done = t.mock.fn();
    const read = streamChat(1,"Hi","token",2,tok=>tokens.push(tok),done,{requestId});
    if (gap) await assert.rejects(read,/interrupted/);
    else await read;
    assert.deepEqual(tokens,["\u2713"]);
    assert.equal(done.mock.callCount(),gap?0:1);
  });
}

function v2Wire(requestId, events) {
  return events.map(([type, extra = {}], i) => "data: " + JSON.stringify({
    v: 2, seq: i + 1, type, run_id: "run", request_id: requestId, conversation_id: 2, ...extra,
  }) + "\n\n").join("");
}

test("progress follows the agent loop, including a revision", async (t) => {
  const requestId = crypto.randomUUID();
  const wire = v2Wire(requestId, [
    ["run_started"], ["tool_started", { tool: "search_notes" }], ["evidence_ready", { source_count: 3 }],
    ["status", { stage: "writing" }], ["token", { content: "Draft" }], ["token", { content: " text" }],
    ["verifying"], ["revision"], ["verifying"],
    ["done", { message_id: 4, content: "Final [S1].", citations: [], exam_links: [],
      verification: { verdict: "pass", unsupported: [], revised: true, rechecked: true } }],
  ]);
  t.mock.method(globalThis, "fetch", async () => new Response(wire));
  const seen = [];
  await streamChat(1, "Hi", "token", 2, () => {}, () => {}, { requestId, progress: (p) => seen.push(p) });
  assert.deepEqual(seen.map((p) => p.step),
    ["search", "search", "sources", "write", "write", "check", "write", "check"]);
  assert.deepEqual(seen.map((p) => p.label).slice(2), ["Found 3 sources", "Writing the answer",
    "Writing the answer", "Checking sources", "Revising the answer", "Checking sources"]);
  assert.equal(seen.at(-1).revisions, 1);
  assert.equal(seen.at(-1).sources, 3);
  assert.ok(seen.at(-1).drafting);
});

test("repeated tokens do not report new progress", () => {
  const writing = { run: "r", step: "write", label: "Writing the answer", revisions: 0, drafting: true };
  assert.equal(advance(writing, { type: "token", content: "x" }), null);
  assert.equal(advance(writing, { type: "tool_completed" }), null);
  assert.equal(advance(writing, { type: "evidence_ready", source_count: 1, partial: true }).label,
    "Some sources are missing");
});

test("a rate limit keeps the server's explanation", async (t) => {
  const requestId = crypto.randomUUID();
  const detail = "The model's daily token budget is used up. Try again tomorrow.";
  const wire = v2Wire(requestId, [["run_started"], ["error", { code: "provider_limited", detail }]]);
  t.mock.method(globalThis, "fetch", async () => new Response(wire));
  await assert.rejects(streamChat(1, "Hi", "token", 2, () => {}, assert.fail, { requestId }), { message: detail });
});

test("a rejected personal key says which key and where to fix it", async (t) => {
  const requestId = crypto.randomUUID();
  const detail = "Your Google Gemini key was rejected. Update it in Profile.";
  const wire = v2Wire(requestId, [["run_started"], ["error", { code: "key_rejected", retryable: false, detail }]]);
  t.mock.method(globalThis, "fetch", async () => new Response(wire));
  await assert.rejects(streamChat(1, "Hi", "token", 2, () => {}, assert.fail, { requestId }), { message: detail });
});

test("an unreadable saved key is reported instead of a conversation conflict", async (t) => {
  const detail = "Your saved API key can't be read. Enter it again in Profile.";
  t.mock.method(globalThis, "fetch", async () => new Response(JSON.stringify({ detail }), { status: 409 }));
  await assert.rejects(streamChat(1, "Hi", "token", 2, () => {}, assert.fail), { message: detail });
  t.mock.restoreAll();
  t.mock.method(globalThis, "fetch", async () => new Response(JSON.stringify({ detail: "Conversation busy." }), { status: 409 }));
  await assert.rejects(streamChat(1, "Hi", "token", 2, () => {}, assert.fail),
    { message: "Conversation changed. Reload it before retrying." });
});
