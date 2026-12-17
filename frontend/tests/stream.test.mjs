import { test } from "node:test";
import assert from "node:assert/strict";
import { fetchDocumentPageImage, streamChat, getMe } from "../lib/api.ts";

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
