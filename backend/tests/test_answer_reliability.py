"""Answers that stream and then disappear: citation formats, reworded refusals,
revisions over full-size sources, token caps and the provider's per-minute window.
These run through the real budget and provider plumbing with a scripted client."""
import json
from types import SimpleNamespace as Obj
from uuid import uuid4

import pytest

from app.agent.budgets import input_bound
from app.database import SessionLocal
from app.models import ChatRun, Chunk, Document
from app.rag import llm, retriever, store
from app.rag.generator import NOT_FOUND_ANSWER, SYSTEM_PROMPT, is_refusal, normalize_citations
from app.rag.query_router import CONVERSATIONAL_SYSTEM

pytestmark = [pytest.mark.fast, pytest.mark.agent, pytest.mark.contracts]

PASS = '{"verdict": "pass", "unsupported": []}'
FAIL = '{"verdict": "fail", "unsupported": ["larger keys on the right"]}'
WORDS = ("A binary search tree keeps keys ordered so that every left subtree holds smaller keys and "
         "every right subtree holds larger keys, which makes lookup insertion and deletion take time "
         "proportional to the height of the tree. ").split()


@pytest.mark.parametrize("raw, expected", [
    ("Nodes [S1, S2].", "Nodes [S1][S2]."),
    ("Nodes (S1).", "Nodes [S1]."),
    ("Nodes \u3010S2\u2020L3-L5\u3011.", "Nodes [S2]."),
    ("Nodes [s1; S3].", "Nodes [S1][S3]."),
    ("Nodes [S1-S3].", "Nodes [S1][S2][S3]."),
    ("Nodes [S1][S2].", "Nodes [S1][S2]."),
    ("Arrays [1] and (see page 2) stay.", "Arrays [1] and (see page 2) stay."),
])
def test_citation_variants_become_canonical(raw, expected):
    assert normalize_citations(raw) == expected


@pytest.mark.parametrize("text, refusal", [
    (NOT_FOUND_ANSWER, True),
    ("I couldn\u2019t find this in your uploaded documents", True),
    ("The notes don't mention who invented paging.", True),
    ("The provided sources do not contain that information.", True),
    ("I couldn't find a date, but paging maps pages to frames [S1].", False),
    ("Paging maps pages to frames [S1].", False),
    ("Paging maps pages to frames. " * 20 + "I couldn't find more.", False),
])
def test_reworded_refusals_are_recognised(text, refusal):
    assert is_refusal(text) is refusal


def kind(messages):
    system, user = messages[0]["content"], messages[-1]["content"]
    if system.startswith("You are a strict fact-checker"):
        return "verify"
    if system == SYSTEM_PROMPT:
        return "revise" if "Your previous draft" in user else "draft"
    return "talk" if system == CONVERSATIONAL_SYSTEM else "rewrite"


class Provider:
    """Scripted Groq client. Each stage pops its next reply; usage mirrors the prompt bound."""

    def __init__(self, **replies):
        self.replies = {k: list(v) if isinstance(v, list) else [v] for k, v in replies.items()}
        self.calls = []
        self.chat = self.completions = self

    def create(self, **kw):
        stage = kind(kw["messages"])
        queue = self.replies[stage]
        text = queue.pop(0) if len(queue) > 1 else queue[0]
        cap, finish = kw["max_completion_tokens"], "stop"
        if text == "LONG":
            text, finish = "Trees hold keys [S1]. " * 40, "length"
        out = cap if finish == "length" else 40
        self.calls.append(stage)
        usage = Obj(prompt_tokens=input_bound(kw["messages"]) - 128, completion_tokens=out)
        if not kw["stream"]:
            return Obj(choices=[Obj(finish_reason=finish, message=Obj(content=text))], usage=usage)

        class Stream(list):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass
        pieces = [text[i:i + 16] for i in range(0, len(text), 16)]
        chunks = [Obj(choices=[Obj(delta=Obj(content=p), finish_reason=None)]) for p in pieces]
        chunks += [Obj(choices=[Obj(delta=Obj(content=None), finish_reason=finish)]),
                   Obj(choices=[], x_groq=Obj(usage=usage))]
        return Stream(chunks)


@pytest.fixture
def ask(client, owner, course, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "provider_rpm", 60)
    monkeypatch.setattr(settings, "provider_tpm", 100000)

    def run(question, provider, chunks=1, words=40):
        with SessionLocal.begin() as db:
            doc = Document(kb_id=course, filename="trees.pdf", status="ready")
            db.add(doc)
            db.flush()
            for i in range(chunks):
                db.add(Chunk(doc_id=doc.id, kb_id=course, chunk_index=i, source_file=doc.filename,
                             text=" ".join((WORDS * 30)[i * 7: i * 7 + words]), doc_type="notes", page=i + 1))
        hits = store.get_chunks(course) if chunks else []
        monkeypatch.setattr(retriever, "retrieve",
                            lambda kb, q, **kw: [] if kw.get("doc_type") == "exam" else hits)
        monkeypatch.setattr(llm, "_client", lambda: provider)
        rid = uuid4().hex
        response = client.post(f"/chat/{course}", headers=owner,
                               json=dict(question=question, request_id=rid, run_id=rid, stream_version=2))
        assert response.status_code == 200, response.text
        events = [json.loads(line.removeprefix("data: ")) for line in response.text.strip().split("\n\n")
                  if line.startswith("data: ")]
        with SessionLocal() as db:
            run_ = db.query(ChatRun).filter_by(request_id=rid).one()
            status = run_.status
        return events, status
    return run


def test_comma_joined_tags_pass_without_a_revision(ask):
    provider = Provider(draft="Trees keep keys ordered [S1, S2].", verify=PASS)
    events, status = ask("Explain binary search trees", provider, chunks=2)
    done = events[-1]
    assert status == "completed" and done["type"] == "done"
    assert done["content"] == "Trees keep keys ordered [S1][S2]."
    assert done["verification"]["verdict"] == "pass"
    assert provider.calls == ["draft", "verify"]


def test_reworded_refusal_is_not_sent_for_revision(ask):
    provider = Provider(draft="I couldn\u2019t find this in your uploaded documents.")
    events, status = ask("Who invented trees?", provider)
    done = events[-1]
    assert status == "completed"
    assert done["content"] == NOT_FOUND_ANSWER and done["verification"] is None
    assert provider.calls == ["draft"]


def test_untagged_draft_is_revised_over_five_full_sources(ask):
    provider = Provider(draft="Trees keep smaller keys on the left.",
                        revise="Trees keep smaller keys on the left [S1].", verify=PASS)
    events, status = ask("Explain binary search trees", provider, chunks=5, words=220)
    done = events[-1]
    assert provider.calls == ["draft", "revise", "verify"]
    assert done["content"] == "Trees keep smaller keys on the left [S1]."
    assert done["verification"]["verdict"] == "pass" and done["verification"]["rechecked"]
    assert status == "completed"


def test_failed_check_is_revised_and_rechecked_over_five_full_sources(ask):
    provider = Provider(draft="Trees keep larger keys on the right [S1].",
                        revise="Trees keep smaller keys on the left [S1].", verify=[FAIL, PASS])
    events, _ = ask("Explain binary search trees", provider, chunks=5, words=220)
    done = events[-1]
    assert provider.calls == ["draft", "verify", "revise", "verify"]
    assert done["content"] == "Trees keep smaller keys on the left [S1]."
    assert done["verification"]["verdict"] == "pass"


def test_withheld_answer_says_why(ask):
    provider = Provider(draft="Trees keep smaller keys on the left.", revise="Trees keep keys sorted.")
    events, _ = ask("Explain binary search trees", provider)
    done = events[-1]
    assert done["content"] == NOT_FOUND_ANSWER
    assert done["verification"]["withheld"] is True
    assert done["verification"]["reason"] == "citations"
    assert not any(c["used"] for c in done["citations"])


def test_capped_draft_is_kept_with_a_notice(ask):
    provider = Provider(draft="LONG", verify=PASS)
    events, status = ask("Explain binary search trees in detail", provider)
    done = events[-1]
    assert status == "completed" and done["type"] == "done"
    assert done["content"].startswith("Trees hold keys [S1].")
    assert "length limit" in done["content"]
    assert done["verification"]["verdict"] == "pass"


def test_capped_greeting_is_kept(ask):
    provider = Provider(talk="LONG")
    events, status = ask("hi", provider, chunks=0)
    assert status == "completed" and events[-1]["type"] == "done"
    assert "length limit" in events[-1]["content"]


def test_full_provider_window_does_not_fail_the_optional_rewrite(ask, monkeypatch):
    from fastapi import HTTPException
    from app.rag import llm as provider_module

    def full(*args, **kwargs):
        raise HTTPException(429, "Model budget reached. Try again in a minute.")
    monkeypatch.setattr(provider_module, "reserve_provider", full)
    events, status = ask("Explain an absent topic", Provider(rewrite="unused"), chunks=0)
    assert status == "completed"
    assert events[-1]["content"] == NOT_FOUND_ANSWER


def test_rate_limit_error_carries_its_detail(ask, monkeypatch):
    from fastapi import HTTPException
    from app.rag import llm as provider_module

    def full(*args, **kwargs):
        raise HTTPException(429, "Model budget reached. Try again in a minute.")
    monkeypatch.setattr(provider_module, "reserve_provider", full)
    events, status = ask("Explain binary search trees", Provider(draft="unused"))
    assert status == "failed"
    assert events[-1]["code"] == "provider_limited"
    assert events[-1]["detail"] == "Model budget reached. Try again in a minute."
