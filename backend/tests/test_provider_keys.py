"""Personal API keys: sealing, the settings API, model routing and error mapping.
All keys below are synthetic. No test reaches a real provider."""
import base64
import json
import logging
import os
from types import SimpleNamespace as Record

import httpx
import pytest

from app.config import settings
from app.database import SessionLocal
from app.models import Chunk, Document, ProviderKey
from app.rag import byok, llm
from app.services import provider_keys

pytestmark = pytest.mark.fast

GEMINI_KEY = "AIza-synthetic-test-key-0000wxyz"
GROQ_KEY = "gsk_synthetic_test_key_000000abcd"


def secret(version=1):
    return f"{version}:" + base64.b64encode(os.urandom(32)).decode()


@pytest.fixture
def sealed(monkeypatch):
    monkeypatch.setattr(settings, "provider_key_secrets", secret())


@pytest.fixture
def checked(monkeypatch):
    calls = []
    monkeypatch.setattr(byok, "check_key", lambda spec, key, models: calls.append((spec.id, key, models)))
    return calls


def test_seal_binds_owner_provider_and_version(sealed, monkeypatch):
    version, blob = provider_keys.seal(1, "groq", GROQ_KEY)
    assert GROQ_KEY.encode() not in blob
    assert provider_keys.unseal(1, "groq", version, blob) == GROQ_KEY
    for owner, provider in ((2, "groq"), (1, "gemini")):
        with pytest.raises(ValueError):
            provider_keys.unseal(owner, provider, version, blob)
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(ValueError):
        provider_keys.unseal(1, "groq", version, tampered)
    # Rotation: a new first entry seals; the old one still opens existing keys.
    monkeypatch.setattr(settings, "provider_key_secrets", secret(2) + "," + settings.provider_key_secrets)
    assert provider_keys.seal(1, "groq", GROQ_KEY)[0] == 2
    assert provider_keys.unseal(1, "groq", version, blob) == GROQ_KEY


@pytest.mark.parametrize("value", ["x:" + base64.b64encode(bytes(32)).decode(), "1:" + base64.b64encode(bytes(16)).decode(),
                                   "1:not-base64!"])
def test_malformed_master_key_is_refused(monkeypatch, value):
    monkeypatch.setattr(settings, "provider_key_secrets", value)
    with pytest.raises(RuntimeError):
        provider_keys.ring()


def test_disabled_without_master_key(client, owner, checked):
    view = client.get("/provider", headers=owner).json()
    assert view["enabled"] is False and view["provider"] == "free"
    response = client.put("/provider", headers=owner, json={"provider": "gemini", "key": GEMINI_KEY})
    assert response.status_code == 503 and not checked


def test_settings_never_return_the_key(client, owner, sealed, checked):
    assert client.get("/provider").status_code == 401
    response = client.put("/provider", headers=owner, json={"provider": "gemini", "key": GEMINI_KEY})
    assert response.status_code == 200, response.text
    view = response.json()
    assert view["provider"] == "gemini" and view["keys"] == {"gemini": "…wxyz"}
    assert view["strong"] == "gemini-3.8-flash" and view["fast"] == "gemini-3.5-flash-lite"
    assert checked == [("gemini", GEMINI_KEY, {"gemini-3.8-flash", "gemini-3.5-flash-lite"})]
    assert GEMINI_KEY not in response.text and GEMINI_KEY not in client.get("/provider", headers=owner).text
    with SessionLocal() as db:
        row = db.query(ProviderKey).one()
        assert GEMINI_KEY.encode() not in row.ciphertext and row.hint == "wxyz"

    # Models must come from the provider's list, and a provider needs its own key.
    bad = client.put("/provider", headers=owner, json={"provider": "gemini", "strong": "gpt-4o"})
    assert bad.status_code == 422
    missing = client.put("/provider", headers=owner, json={"provider": "groq"})
    assert missing.status_code == 422 and "Groq" in missing.json()["detail"]
    for body in ({"provider": "gemini", "key": "short"}, {"provider": "gemini", "key": "has spaces in the key 123"},
                 {"provider": "openai", "key": GEMINI_KEY}, {"provider": "gemini", "base_url": "http://169.254.169.254/"}):
        assert client.put("/provider", headers=owner, json=body).status_code == 422

    # Switching models keeps the saved key; switching to free keeps it too.
    view = client.put("/provider", headers=owner, json={"provider": "gemini", "strong": "gemini-3.6-flash",
                                                       "fast": "gemini-3.1-flash-lite"}).json()
    assert (view["strong"], view["fast"]) == ("gemini-3.6-flash", "gemini-3.1-flash-lite") and len(checked) == 1
    assert client.put("/provider", headers=owner, json={"provider": "free"}).json()["keys"] == {"gemini": "…wxyz"}
    assert provider_keys.load(1) is None

    view = client.put("/provider", headers=owner, json={"provider": "gemini"}).json()
    profile = provider_keys.load(1)
    assert profile.key == GEMINI_KEY and GEMINI_KEY not in repr(profile)
    assert client.delete("/provider/keys/gemini", headers=owner).json() == {**view, "provider": "free", "keys": {},
                                                                       "strong": None, "fast": None}
    assert client.delete("/provider/keys/openai", headers=owner).status_code == 404


def test_deleting_data_or_account_removes_keys(client, owner, sealed, checked):
    client.put("/provider", headers=owner, json={"provider": "gemini", "key": GEMINI_KEY})
    assert client.delete("/auth/me/data", headers=owner).status_code == 200
    assert client.get("/provider", headers=owner).json()["keys"] == {}
    client.put("/provider", headers=owner, json={"provider": "groq", "key": GROQ_KEY})
    assert client.delete("/auth/me", headers=owner).status_code == 200
    with SessionLocal() as db:
        assert db.query(ProviderKey).count() == 0


def test_unreadable_key_asks_for_it_again(client, owner, sealed, checked, monkeypatch):
    client.put("/provider", headers=owner, json={"provider": "gemini", "key": GEMINI_KEY})
    monkeypatch.setattr(settings, "provider_key_secrets", secret(1))  # a different master key
    with pytest.raises(Exception) as exc:
        provider_keys.load(1)
    assert exc.value.status_code == 409


class Stream(list):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


def chunk(text, finish=None):
    return Record(choices=[Record(delta=Record(content=text), finish_reason=finish)])


def reply(text):
    return Record(choices=[Record(finish_reason="stop", message=Record(content=text))])


@pytest.fixture
def personal(monkeypatch):
    """Record every request a personal key would send, and forbid the shared quota."""
    sent = []

    def shared(*a, **kw):
        raise AssertionError("A personal key must not touch the shared quota")

    monkeypatch.setattr(llm, "reserve_provider", shared)
    monkeypatch.setattr("app.services.chat_runs.provider_admission", shared)

    def send(profile, body, timeout):
        sent.append(dict(body, key=profile.key))
        if body["stream"]:
            return Stream([chunk("Trees have nodes [S1]."), chunk("", "stop")])
        return reply('{"verdict": "pass", "unsupported": []}')

    monkeypatch.setattr(llm, "_personal_send", send)
    return sent


def test_roles_pick_models_and_provider_parameters(personal):
    with byok.using(byok.Profile("gemini", GEMINI_KEY, "gemini-3.8-flash", "gemini-3.5-flash-lite")):
        assert "".join(llm.chat_stream([{"role": "user", "content": "q"}], max_tokens=500)) == "Trees have nodes [S1]."
        llm.chat([{"role": "user", "content": "q"}], max_tokens=400, response_format={"type": "json_object"},
                 role="fast")
    with byok.using(byok.Profile("groq", GROQ_KEY, "openai/gpt-oss-120b", "openai/gpt-oss-20b")):
        llm.chat([{"role": "user", "content": "q"}], max_tokens=60, temperature=0, role="fast")
    draft, check, rewrite = personal
    assert (draft["model"], check["model"], rewrite["model"]) == (
        "gemini-3.8-flash", "gemini-3.5-flash-lite", "openai/gpt-oss-20b")
    # Gemini always thinks: room for it, and its default temperature.
    assert draft["max_tokens"] == 500 + 256 + 1024 and "temperature" not in draft
    assert "include_reasoning" not in draft and check["response_format"] == {"type": "json_object"}
    assert rewrite["max_completion_tokens"] == 60 + 256 and rewrite["include_reasoning"] is False
    assert rewrite["key"] == GROQ_KEY and draft["key"] == GEMINI_KEY


def failing(status):
    def send(profile, body, timeout):
        request = httpx.Request("POST", profile.spec.base + "chat/completions")
        raise httpx.HTTPStatusError("provider said no", request=request,
                                    response=httpx.Response(status, request=request, text=profile.key))
    return send


# A rejected key is 403: a 401 would sign the student out of StudyMate.
@pytest.mark.parametrize("status,expected,words", [(401, 403, "rejected"), (403, 403, "rejected"),
                                                   (429, 429, "rate limit"), (413, 429, "rate limit"),
                                                   (404, 422, "can't use"), (500, 503, "unavailable")])
def test_provider_errors_name_the_users_key(monkeypatch, caplog, status, expected, words):
    monkeypatch.setattr(llm, "_personal_send", failing(status))
    caplog.set_level(logging.DEBUG)
    with byok.using(byok.Profile("groq", GROQ_KEY, "openai/gpt-oss-120b", "openai/gpt-oss-20b")):
        with pytest.raises(llm.ProviderError) as exc:
            llm.chat([{"role": "user", "content": "q"}])
    assert exc.value.status == expected and words in str(exc.value).lower()
    assert GROQ_KEY not in str(exc.value) and GROQ_KEY not in caplog.text


def test_json_mode_dropped_only_after_it_proves_unsupported(monkeypatch):
    monkeypatch.setattr(llm, "_NO_JSON_MODE", set())
    bodies = []

    def send(profile, body, timeout):
        bodies.append(dict(body))
        if "response_format" in body:
            return failing(400)(profile, body, timeout)
        return reply('```json\n{"verdict": "pass", "unsupported": []}\n```')

    monkeypatch.setattr(llm, "_personal_send", send)
    with byok.using(byok.Profile("gemini", GEMINI_KEY, "gemini-3.8-flash", "gemini-3.5-flash-lite")):
        assert json.loads(llm.chat([], response_format={"type": "json_object"})) == {"verdict": "pass", "unsupported": []}
        llm.chat([], response_format={"type": "json_object"})
        # The fast model has not failed, so it still asks for JSON mode.
        llm.chat([], response_format={"type": "json_object"}, role="fast")
    assert ["response_format" in b for b in bodies] == [True, False, False, True, False]
    assert [b["model"] for b in bodies[3:]] == ["gemini-3.5-flash-lite"] * 2
    assert llm._NO_JSON_MODE == {("gemini", "gemini-3.8-flash"), ("gemini", "gemini-3.5-flash-lite")}


def evidence(course):
    with SessionLocal.begin() as db:
        doc = Document(kb_id=course, filename="notes.pdf")
        db.add(doc)
        db.flush()
        db.add(Chunk(doc_id=doc.id, kb_id=course, chunk_index=0, source_file=doc.filename,
                     text="Trees have nodes.", doc_type="notes", page=3))
    from app.rag import store
    return store.get_chunks(course)


def test_chat_turn_writes_with_strong_and_checks_with_fast(client, owner, course, sealed, checked, personal,
                                                           monkeypatch):
    hits = evidence(course)
    monkeypatch.setattr("app.rag.retriever.retrieve", lambda *a, **kw: hits)
    client.put("/provider", headers=owner, json={"provider": "gemini", "key": GEMINI_KEY})
    response = client.post(f"/chat/{course}", headers=owner, json={"question": "What do trees have?",
                                                                   "model": "not-a-catalog-model"})
    done = json.loads(response.text.strip().split("data: ")[-1])
    assert done["type"] == "done" and done["verification"]["verdict"] == "pass", done
    assert [(b["model"], b["stream"]) for b in personal] == [("gemini-3.8-flash", True),
                                                             ("gemini-3.5-flash-lite", False)]
    assert all(b["key"] == GEMINI_KEY for b in personal)


def test_rejected_key_ends_the_turn_with_its_own_code(client, owner, course, sealed, checked, personal, monkeypatch):
    hits = evidence(course)
    monkeypatch.setattr("app.rag.retriever.retrieve", lambda *a, **kw: hits)
    monkeypatch.setattr(llm, "_personal_send", failing(401))
    client.put("/provider", headers=owner, json={"provider": "groq", "key": GROQ_KEY})
    response = client.post(f"/chat/{course}", headers=owner, json={
        "question": "What do trees have?", "stream_version": 2, "request_id": "r" * 16})
    error = json.loads(response.text.strip().split("data: ")[-1])
    assert error["type"] == "error" and error["code"] == "key_rejected" and error["retryable"] is False
    assert "Groq key was rejected" in error["detail"] and GROQ_KEY not in response.text


def test_free_tier_is_unchanged(monkeypatch):
    """Without a personal key the picker's model writes and the default model checks."""
    models = []

    def create(**kw):
        models.append(kw["model"])
        return reply("{}")

    monkeypatch.setattr(llm, "reserve_provider", lambda tokens: "mock")
    monkeypatch.setattr(llm, "_client", lambda: Record(chat=Record(completions=Record(create=create))))
    llm.chat([], model="openai/gpt-oss-120b")
    llm.chat([], role="fast")
    assert models == ["openai/gpt-oss-120b", llm.DEFAULT_MODEL]


def test_check_key_reads_the_model_list(monkeypatch):
    spec = byok.PROVIDERS["gemini"]
    seen = {}

    def get(url, headers, timeout):
        seen.update(url=url, auth=headers["Authorization"])
        return httpx.Response(200, json={"data": [{"id": "models/gemini-3.8-flash"}, {"id": "gemini-3.5-flash-lite"}]})

    monkeypatch.setattr(byok, "client", lambda: Record(get=get))
    byok.check_key(spec, GEMINI_KEY, {"gemini-3.8-flash", "gemini-3.5-flash-lite"})
    assert seen == {"url": spec.base + "models", "auth": "Bearer " + GEMINI_KEY}
    with pytest.raises(Exception) as exc:
        byok.check_key(spec, GEMINI_KEY, {"gemini-3.6-flash"})
    assert exc.value.status_code == 422 and "gemini-3.6-flash" in exc.value.detail
    for status, expected in ((401, 422), (400, 422), (500, 502)):
        monkeypatch.setattr(byok, "client", lambda s=status: Record(get=lambda *a, **kw: httpx.Response(s)))
        with pytest.raises(Exception) as exc:
            byok.check_key(spec, GEMINI_KEY, set())
        assert exc.value.status_code == expected
    monkeypatch.setattr(byok, "client", lambda: Record(get=lambda *a, **kw: httpx.Response(429)))
    byok.check_key(spec, GEMINI_KEY, set())  # busy, but the key works
    assert all(p.base.startswith("https://") for p in byok.PROVIDERS.values())
