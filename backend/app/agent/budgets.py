"""One coordinator per admitted turn. A timed-out worker retains its debit."""
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import os
from pathlib import Path
from threading import Event
from time import monotonic

from ..config import settings
from ..rag import byok

# A turn must afford draft, check, one revision and a recheck over five full
# sources: four prompts of up to `input` tokens plus their outputs. Reservations
# settle to actual usage, so these are ceilings, not typical spend.
SIMPLE = dict(steps=16, nodes=18, tasks=1, parallel=1, cpu=1, tools=7, searches=3,
              rewrites=1, revisions=1, checks=2, candidates=40, chunks=5, input=3200,
              generated=3000, calls=5, tokens=16000, seconds=50, retries=1)
COMPLEX = dict(SIMPLE, steps=24, nodes=30, tasks=3, parallel=2, tools=12, searches=5,
               chunks=8, input=3200, generated=3600, calls=7, tokens=20000, seconds=75)
# Seconds and maximum completion tokens, including reasoning.
STAGES = dict(facet=(8, 0), merge=(.25, 0), analytics=(2, 0),
              route=(.1, 0), talk=(8, 400), plan=(8, 300), search=(8, 0), exam=(8, 0),
              grade=(.25, 0), rewrite=(5, 64), draft=(20, 1100), validate=(.2, 0),
              verify=(9, 300), revise=(16, 1100), safe=(.1, 0), commit=(3, 0))


class Exhausted(Exception):
    pass


@dataclass(frozen=True)
class Stage:
    budget: "Budget"
    until: float
    output: int
    checking: bool

    def remaining(self):
        seconds = min(self.until - self.budget.clock(), self.budget.remaining())
        if seconds <= 0:
            raise Exhausted("stage timeout")
        return seconds


current_stage: ContextVar[Stage | None] = ContextVar("chat_stage", default=None)


@lru_cache
def encoding():
    """Only open an installed vocabulary. Never download tokenizer data at request time."""
    directory = os.getenv("TIKTOKEN_CACHE_DIR")
    if directory:
        # tiktoken 0.14 cache key and SHA256 for o200k_base.
        path = Path(directory) / "fb374d419588a4632f3f557e76b4b70aebbca790"
        digest = "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"
        if path.is_file() and sha256(path.read_bytes()).hexdigest() == digest:
            import tiktoken
            return tiktoken.get_encoding("o200k_base")
    return None


def clip_tokens(text, capacity):
    codec = encoding()
    if codec:
        return codec.decode(codec.encode_ordinary(text)[:capacity], errors="ignore")
    return text.encode()[:capacity].decode(errors="ignore")


def input_bound(messages):
    # Reserve chat framing. Without the offline vocabulary, UTF-8 bytes give
    # a conservative upper bound on the number of byte-pair tokens.
    codec = encoding()
    encode = codec.encode_ordinary if codec else str.encode
    return 128 + sum(16 + len(encode(m["content"])) for m in messages)


class Budget:
    def __init__(self, complex_turn=False, *, clock=monotonic, started=None, run_id=None, guard=None):
        self.run_id = run_id
        self.guard = guard
        self.limits = COMPLEX if complex_turn else SIMPLE
        self.clock = clock
        self.deadline = (clock() if started is None else started) + self.limits["seconds"]
        self.cancelled = Event()
        self.used = Counter()
        self.persist = None
        self.hold = 0  # tokens kept for the verification of the draft being written

    def check_hold(self):
        """Tokens a draft keeps aside so its verification can always run."""
        return self.hold or self.limits["input"] + 300

    def require(self, key, value):
        if value < 0 or value > self.limits[key]:
            raise Exhausted(key)

    def take(self, key):
        self.require(key, self.used[key] + 1)
        self.used[key] += 1

    def remaining(self, final=False):
        seconds = self.deadline - self.clock() - (0 if final else 3)
        if self.cancelled.is_set() or seconds <= 0:
            raise Exhausted("cancelled or timed out")
        return seconds

    @contextmanager
    def stage(self, name, checking=False):
        duration, output = STAGES[name]
        if name == "draft" and self.limits is COMPLEX:
            duration, output = 25, 1400
        # Free OpenRouter requests can spend several seconds waiting for a
        # provider, and Gemini always thinks first. Keep the overall turn
        # deadline and token limits intact.
        profile = byok.active.get()
        if profile.spec.slow if profile else settings.llm_provider == "openrouter":
            duration = max(duration, {
                "talk": 18, "plan": 14, "rewrite": 12, "draft": 28,
                "verify": 15, "revise": 22,
            }.get(name, duration))
            if name == "rewrite" and not profile:
                output = 180
        seconds = min(duration, self.remaining(final=name == "commit"))
        stage = Stage(self, self.clock() + seconds, output, checking)
        token = current_stage.set(stage)
        try:
            yield seconds
            if name != "commit":
                stage.remaining()
        finally:
            current_stage.reset(token)

    def reserve(self, prompt, output, checking=False):
        self.remaining()
        self.require("input", prompt)
        if not output:
            raise Exhausted("no model allocation")
        # Leave a complete verification call available before emitting a draft.
        self.require("calls", self.used["calls"] + 1 + int(checking))
        self.require("generated", self.used["generated"] + output + (300 if checking else 0))
        held = self.check_hold() if checking else 0
        self.require("tokens", self.used["tokens"] + prompt + output + held)
        self.used.update(calls=1, generated=output, tokens=prompt + output)
        if self.persist:
            self.persist(28)
        return prompt, output

    def settle(self, ticket, prompt, output):
        if type(prompt) is not int or type(output) is not int or min(prompt, output) < 0:
            return  # Missing or ambiguous usage retains the entire reservation.
        self.used["generated"] += output - ticket[1]
        self.used["tokens"] += prompt + output - sum(ticket)
        self.require("input", prompt)
        self.require("generated", self.used["generated"])
        self.require("tokens", self.used["tokens"])
        if output > ticket[1]:
            raise Exhausted("provider exceeded cap")
