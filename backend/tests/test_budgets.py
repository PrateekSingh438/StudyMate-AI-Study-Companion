import pytest
from types import SimpleNamespace as Obj

from app.rag import llm

pytestmark = [pytest.mark.fast, pytest.mark.agent]


def test_every_counter_and_deadline():
    from app.agent.budgets import Budget, Exhausted
    for complex_turn, values in [(False, [16,18,1,1,1,7,3,1,1,2,40,5,2200,1800,4,5500,40]),
                                 (True, [24,30,3,2,1,12,5,1,1,2,40,8,3200,2800,6,7200,75])]:
        clock = [0]
        b = Budget(complex_turn, clock=lambda: clock[0])
        fields = ("steps nodes tasks parallel cpu tools searches rewrites revisions checks "
                  "candidates chunks input generated calls tokens seconds").split()
        for key, limit in zip(fields, values, strict=True):
            assert b.limits[key] == limit
            b.require(key, limit)
            with pytest.raises(Exhausted):
                b.require(key, limit + 1)
        for key in ("steps", "nodes", "tasks", "tools", "searches", "rewrites", "revisions", "checks"):
            for _ in range(b.limits[key]):
                b.take(key)
            with pytest.raises(Exhausted):
                b.take(key)
        clock[0] = values[-1] - 4
        assert b.remaining() == 1
        clock[0] += 1
        with pytest.raises(Exhausted):
            b.remaining()
        assert b.remaining(final=True) == 3


def test_meter_and_check_reservation():
    from app.agent.budgets import Budget, Exhausted

    b = Budget()
    with pytest.raises(Exhausted):
        b.reserve(2201, 1)
    ticket = b.reserve(2200, 650, checking=True)
    assert b.used["tokens"] == 2850
    b.settle(ticket, 500, 25)
    assert b.used["tokens"] == 525
    b.reserve(2200, 300)
    with pytest.raises(Exhausted):
        b.reserve(2000, 650)
    b.reserve(100, 650)
    with pytest.raises(Exhausted):
        b.reserve(20, 826)
    with pytest.raises(Exhausted):
        b.reserve(20, 300, checking=True)
    b.reserve(20, 300)
    with pytest.raises(Exhausted):
        b.reserve(5, 1)
    assert b.used["calls"] == 4


def test_retry_and_reasoning_cap(client, monkeypatch):
    from app.agent.budgets import Budget
    seen = []
    def create(**kw):
        seen.append(kw)
        if len(seen) == 1:
            raise TimeoutError()
        return Obj(choices=[Obj(finish_reason="stop", message=Obj(content="ok"))],
                   usage=Obj(prompt_tokens=12, completion_tokens=3))
    monkeypatch.setattr(llm, "_client", lambda: Obj(chat=Obj(completions=Obj(create=create))))
    b = Budget()
    with b.stage("rewrite"):
        assert llm.chat([{"role": "user", "content": "hello"}]) == "ok"
    assert len(seen) == b.used["calls"] == 2
    assert all(kw["max_completion_tokens"] == 64 and 0 < kw["timeout"] <= 5 for kw in seen)
    assert b.used["generated"] == 67


def test_rolling_limits(client, monkeypatch):
    from app.ratelimit import reserve_provider, settle_provider, settings
    from fastapi import HTTPException

    monkeypatch.setattr(settings, "provider_tpm", 100)
    monkeypatch.setattr(settings, "provider_rpd", 2)
    key = reserve_provider(100, now=59)
    with pytest.raises(HTTPException):
        reserve_provider(1, now=60)
    settle_provider(key, 90)
    reserve_provider(10, now=61)
    with pytest.raises(HTTPException):
        reserve_provider(10, now=121)
    reserve_provider(100, now=86461)


def test_no_midstream_retry(client, monkeypatch):
    from app.agent.budgets import Budget
    class Broken:
        def __enter__(self):
            return self
        def __exit__(self, *a):
            self.closed = True
        def __iter__(self):
            yield Obj(choices=[Obj(delta=Obj(content="partial"), finish_reason=None)])
            raise TimeoutError()
    broken = Broken()
    monkeypatch.setattr(llm, "_client", lambda: Obj(chat=Obj(completions=Obj(create=lambda **kw: broken))))
    b = Budget()
    with b.stage("draft", checking=True):
        stream = llm.chat_stream([])
        assert next(stream) == "partial"
        with pytest.raises(llm.ProviderError):
            next(stream)
    assert b.used["calls"] == 1 and b.used["generated"] == 650
    assert broken.closed


def test_stage_deadline_and_cancel_signal():
    from app.agent.budgets import Budget, Exhausted
    clock = [0]
    b = Budget(clock=lambda: clock[0])
    with pytest.raises(Exhausted):
        with b.stage("search") as allowed:
            assert allowed == 8
            clock[0] = 8
    b.cancelled.set()
    with pytest.raises(Exhausted):
        b.reserve(10, 100)


def test_prompt_leaves_space_for_check_and_all_five_sources():
    from app.agent.budgets import Budget, input_bound
    from app.agent.nodes import Context, _messages
    from app.rag.verifier import _CHECK_SYSTEM, _sources
    c = Context(Obj(history=()), "Trees?", None, Budget(), None)
    c.hits = [{"metadata": {"source_file": f"{i}.pdf", "page": 1},
               "text": "one two three " * 400} for i in range(5)]
    messages = _messages(c, False)
    assert input_bound(messages) <= 2200
    assert all(h["text"] for h in c.hits)
    check = [{"role": "system", "content": _CHECK_SYSTEM},
             {"role": "user", "content": f"SOURCES:\n{_sources(c.hits)}\n\nANSWER:\n"}]
    assert input_bound(check) + 650 <= 2200


def test_verification_hold_and_admission(client, course, monkeypatch):
    from app.ratelimit import reserve_provider, settings
    from app.services.chat_runs import admit
    from app.schemas import ChatRequest
    from app.models import ChatRun, Conversation
    from app.database import SessionLocal
    from fastapi import HTTPException

    monkeypatch.setattr(settings, "provider_rpm", 3)
    monkeypatch.setattr(settings, "provider_tpm", 3000)
    reserve_provider(500, hold="one", checking=2500)
    with pytest.raises(HTTPException):
        reserve_provider(1)
    with pytest.raises(HTTPException) as rejected:
        admit(1, 0, course, ChatRequest(question="Hi"))
    assert rejected.value.status_code == 429
    with SessionLocal() as db:
        assert not db.query(ChatRun).count() and not db.query(Conversation).count()
    reserve_provider(200, hold="one")
    reserve_provider(2300)
    with pytest.raises(HTTPException):
        reserve_provider(1)
