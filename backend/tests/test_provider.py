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
