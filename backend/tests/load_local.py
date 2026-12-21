"""Linux-only synthetic ASGI diagnostic in an isolated container, no live provider."""
from contextvars import ContextVar
import os
import secrets
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
import json
from statistics import quantiles
import sys
import logging

start = time.monotonic()
root = tempfile.TemporaryDirectory()
os.environ.update(STUDYMATE_ENV_FILE="", DATABASE_URL="sqlite:///"+root.name+"/test.db",
                  SECRET_KEY=secrets.token_hex(32), HF_HUB_OFFLINE="1", GROQ_API_KEY="",
                  ACCESS_TOKEN_EXPIRE_MINUTES="60", STORAGE_BACKEND="local",
                  UPLOAD_DIR=root.name+"/objects", QUEUE_BACKEND="inline")

from fastapi.testclient import TestClient
from app.main import app, limiter
from app.rag import llm
from app.services import chat_runs


class Stream(list):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


def create(**kw):
    # Only the provider is synthetic. Fail on an unexpected operation.
    obj = SimpleNamespace
    usage = obj(prompt_tokens=500, completion_tokens=30)
    if kw["stream"] and kw["max_completion_tokens"] == 650:
        delta = obj(content="Offline answer [S1]")
        return Stream([obj(choices=[obj(delta=delta, finish_reason="stop")], usage=usage)])
    if kw.get("response_format") and kw["max_completion_tokens"] == 300:
        msg = obj(content='{"verdict":"pass","unsupported":[]}')
        return obj(choices=[obj(finish_reason="stop", message=msg)], usage=usage)
    raise AssertionError("Unexpected provider operation")


logging.getLogger("rag.trace").disabled = True

# Rate limits have separate tests. Do not benchmark the caller's quota.
limiter.enabled = False
llm._client = lambda: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
llm.reserve_provider = llm.settle_provider = chat_runs.charge_in = lambda *a, **kw: None


def sample(stage, **metrics):
    cg = Path("/sys/fs/cgroup")
    cpu = dict(line.split() for line in (cg/"cpu.stat").read_text().splitlines())
    print(json.dumps(dict(stage=stage, elapsed=round(time.monotonic()-start, 3),
                          memory=int((cg/"memory.current").read_text()),
                          peak=int((cg/"memory.peak").read_text()),
                          cpu_us=int(cpu["usage_usec"]), throttled_us=int(cpu["throttled_usec"]),
                          **metrics)), flush=True)


# TestClient buffers a full response. Timestamp the first SSE token at the
# ASGI boundary, using one mutable timing record per calling thread.
timing = ContextVar("timing", default=None)


async def instrumented(scope, receive, send):
    record = timing.get()

    async def capture(frame):
        if record is not None and not record and b'"type": "token"' in frame.get("body", b""):
            record.append(time.monotonic())
        await send(frame)

    await app(scope, receive, capture)


with TestClient(instrumented) as client:
    assert client.get("/health").is_success
    if "--cold" in sys.argv:
        assert client.get("/ready").is_success and client.get("/startup").is_success
    sample("boot")
    response = client.post("/auth/register", json=dict(email="test@example.org", password="offline-synthetic"))
    headers = {"Authorization": "Bearer "+response.json()["access_token"]}
    kb = client.post("/kb", json=dict(name="Synthetic"), headers=headers).json()["id"]
    docs = f"/kb/{kb}/documents"
    pdf = (Path(__file__).parent/"fixtures/DS_notes.pdf").read_bytes()
    t0 = time.monotonic()
    doc = client.post(docs, files={"file": ("sample.pdf", pdf)}, headers=headers).json()["id"]
    assert client.get(docs, headers=headers).json()[0]["status"] == "ready"
    sample("indexed", seconds=time.monotonic()-t0)

    def turn(i):
        record = []
        token = timing.set(record)
        before = time.monotonic()
        try:
            res = client.post(f"/chat/{kb}", headers=headers, json=dict(question="What is a binary search tree?"))
        finally:
            timing.reset(token)
        elapsed = time.monotonic()-before
        code = res.status_code
        if code == 200 and (not record or '"type": "done"' not in res.text):
            code = 500
        return code, elapsed, record[0]-before if record else None

    def preview():
        return client.post(f"{docs}/{doc}/page/1", json={}, headers=headers).status_code

    first = turn(0)
    sample("first", result=first)
    if "--cold" in sys.argv:
        assert first[0] == 200
        sys.exit(0)
    with ThreadPoolExecutor(2) as pool:
        work = pool.submit(client.post, f"{docs}/{doc}/retry", headers=headers)
        sample("overlap", preview=preview(), retry=work.result().status_code)
    for n in (1, 2, 4, 8):
        count = int(sys.argv[1])
        with ThreadPoolExecutor(n) as pool:
            if "--waves" in sys.argv:
                results = []
                for offset in range(0, count, n):
                    results.extend(pool.map(turn, range(offset, min(offset+n, count))))
                    if len(results) >= count and sum(c == 200 for c, _, _ in results) < count:
                        # Bound overload experiments even if all requests are refused.
                        for _ in range(count):
                            if sum(c == 200 for c, _, _ in results) >= count:
                                break
                            time.sleep(2)
                            results.extend(pool.map(turn, range(n)))
            else:
                results = list(pool.map(turn, range(count)))
        ok = [s for code, s, _ in results if code == 200]
        ttft = [t for code, _, t in results if code == 200]
        sample("warm", clients=n, success=len(ok), rejected=sum(c == 429 for c, _, _ in results),
               errors=sum(c not in (200, 429) for c, _, _ in results),
               ttft_p95=quantiles(ttft, n=100, method="inclusive")[94] if len(ttft)>1 else None,
               p95=quantiles(ok, n=100, method="inclusive")[94] if len(ok)>1 else None)
    until = time.monotonic() + int(sys.argv[2])
    total = errors = 0
    while time.monotonic() < until:
        errors += turn(total)[0] != 200
        if total % 10 == 0:
            errors += preview() != 200
        total += 1
        if total % 30 == 0:
            sample("soak", turns=total, errors=errors)
        time.sleep(3)
    sample("end", turns=total, errors=errors)
