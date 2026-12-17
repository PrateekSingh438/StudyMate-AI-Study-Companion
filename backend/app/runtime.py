"""Bound work through the last stream frame. Never log request data."""
import asyncio
import json
import logging
import random
from pathlib import Path
import time

from fastapi.responses import JSONResponse

from .config import settings
from .cost import allowed, projected

for name in ("azure", "urllib3", "httpx", "httpcore", "groq", "slowapi"):
    logging.getLogger(name).setLevel(logging.CRITICAL)


def report(event, start, **counts):
    if not settings.telemetry:
        return
    metrics = {k: v for k, v in counts.items() if type(v) in (float, int, bool)}
    try:
        metrics["memory_bytes"] = int(Path("/sys/fs/cgroup/memory.current").read_text())
    except (OSError, ValueError):
        pass
    print(json.dumps(dict(event=event, elapsed_ms=round(1000*(time.monotonic()-start)),
                          estimated_usd=round(projected(), 4), process_cpu_ms=round(1000*time.process_time()), **metrics)), flush=True)


class Admission:
    def __init__(self, app):
        self.app = app
        self.active = asyncio.Semaphore(2)
        self.pending = 0

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in ("/health", "/ready", "/startup"):
            return await self.app(scope, receive, send)
        start = time.monotonic()
        status = 500
        sent = False

        async def record(message):
            nonlocal status, sent
            if message["type"] == "http.response.start":
                status = message["status"]
                sent = True
            await send(message)

        async def reject():
            await JSONResponse({"detail": "Busy. Retry shortly."}, 429,
                               headers={"Retry-After": "2"})(scope, receive, record)

        if self.pending >= 6 or not allowed("api"):
            report("refused", start)
            return await reject()
        self.pending += 1
        try:
            try:
                await asyncio.wait_for(self.active.acquire(), timeout=2)
            except TimeoutError:
                return await reject()
            try:
                await self.app(scope, receive, record)
            except Exception:
                if not settings.telemetry:
                    raise
                # Keep untrusted exception messages and bound parameters out of hosted logs.
                report("request_failed", start)
                if not sent:
                    await JSONResponse({"detail": "Request unavailable"}, 503)(scope, receive, record)
                else:
                    raise RuntimeError("Request interrupted") from None
            finally:
                self.active.release()
        finally:
            self.pending -= 1
            if status >= 400 or random.random() < .05:
                report("request", start, status=status, pending=self.pending)
