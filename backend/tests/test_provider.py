from types import SimpleNamespace as Record

import pytest

from app.rag import llm

pytestmark = pytest.mark.fast


def stub(monkeypatch, create):
    monkeypatch.setattr(llm, "reserve_provider", lambda tokens: "mock")
    monkeypatch.setattr(llm, "_client", lambda: Record(chat=Record(completions=Record(create=create))))


def test_catalog_and_json(monkeypatch):
    monkeypatch.setattr(llm.settings, "groq_model", "retired")
    assert llm.resolve_model(None) == llm.DEFAULT_MODEL
    with pytest.raises(llm.ProviderError):
        llm.resolve_model("unknown")

    def create(**kw):
        assert kw["response_format"] == {"type": "json_object"}
        assert kw["model"] == llm.DEFAULT_MODEL
        assert kw["include_reasoning"] is False
        return Record(choices=[Record(finish_reason="stop", message=Record(content="{}"))])

    stub(monkeypatch, create)
    assert llm.chat([], response_format={"type": "json_object"}) == "{}"


@pytest.mark.parametrize("status,expected", [(429, 429), (400, 503), (404, 503)])
def test_provider_failure(monkeypatch, status, expected):
    def create(**kw):
        err = RuntimeError("sensitive provider body")
        err.status_code = status
        raise err

    stub(monkeypatch, create)
    with pytest.raises(llm.ProviderError) as exc:
        llm.chat([])
    assert exc.value.status == expected and "sensitive" not in str(exc.value)


@pytest.mark.parametrize("finish", [None, "length", "stop"])
def test_stream_completion(monkeypatch, finish):
    class Stream(list):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.closed = True

    stream = Stream([Record(choices=[Record(delta=Record(content="hi"), finish_reason=finish)])])
    stub(monkeypatch, lambda **kw: stream)
    if finish == "stop":
        assert list(llm.chat_stream([])) == ["hi"]
    else:
        with pytest.raises(llm.ProviderError):
            list(llm.chat_stream([]))
    assert stream.closed


def test_no_query_text_in_traces(monkeypatch):
    from app.rag import retriever

    lines = []
    monkeypatch.setattr(retriever.trace_logger, "info", lines.append)
    monkeypatch.setattr(retriever, "hybrid_search", lambda *a, **kw: [])
    monkeypatch.setattr(llm, "chat", lambda *a, **kw: "private-rewrite")
    retriever.retrieve_with_retry(1, "private-input")
    assert lines and "private" not in "".join(lines)


def test_openrouter_free_route_and_stream(monkeypatch):
    import httpx
    import json

    monkeypatch.setattr(llm.settings, "llm_provider", "openrouter")
    assert llm.resolve_model("openai/gpt-oss-20b") == llm.FREE_MODEL
    assert llm.resolve_model("recursive/flint-v1.1:free") == llm.FREE_MODEL
    assert llm.model_catalog()[0]["id"] == llm.FREE_MODEL
    with pytest.raises(llm.ProviderError):
        llm.resolve_model("recursive/flint-v1.1")

    def handler(request):
        body = json.loads(request.content)
        assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
        assert body["model"] == llm.FREE_MODEL
        assert body["provider"] == {"require_parameters": True, "max_price": {"prompt": 0, "completion": 0}}
        assert body["reasoning"] == {"enabled": False, "exclude": True}
        assert body["max_tokens"] > 0
        assert "max_completion_tokens" not in body
        if body["stream"]:
            return httpx.Response(200, content=(
                ': waiting\n\n'
                'data: {"choices":[{"delta":{"content":"hi"},"finish_reason":"stop"}]}\n\n'
                'data: [DONE]\n\n'
            ))
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]})

    with httpx.Client(base_url="https://openrouter.ai/api/v1/", transport=httpx.MockTransport(handler)) as client:
        monkeypatch.setattr(llm, "_openrouter_client", lambda: client)
        monkeypatch.setattr(llm, "reserve_provider", lambda tokens: "mock")
        assert llm.chat([], response_format={"type": "json_object"}) == "{}"
        assert list(llm.chat_stream([])) == ["hi"]


def test_openrouter_stage_wait_preserves_turn_deadline(monkeypatch):
    from app.agent.budgets import Budget, current_stage

    monkeypatch.setattr(llm.settings, "llm_provider", "openrouter")
    budget = Budget(clock=lambda: 0)
    with budget.stage("talk") as duration:
        assert duration == 18
        assert current_stage.get().output == 400
    budget.deadline = 5
    with budget.stage("talk") as duration:
        assert duration == 2  # reserve three seconds for finalization
    monkeypatch.setattr(llm.settings, "llm_provider", "groq")
    with Budget(clock=lambda: 0).stage("talk") as duration:
        assert duration == 8
