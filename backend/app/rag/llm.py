"""Groq catalog and bounded client shared by chat and structured study tools."""
from functools import lru_cache

from groq import Groq

from ..config import settings

DEFAULT_MODEL = "openai/gpt-oss-20b"
RETIRED = {"llama-3.1-8b-instant", "llama-3.3-70b-versatile"}
AVAILABLE_MODELS = [
    {"id": DEFAULT_MODEL, "label": "GPT-OSS 20B", "description": "Faster answers",
     "capabilities": ["chat", "stream", "json"]},
    {"id": "openai/gpt-oss-120b", "label": "GPT-OSS 120B", "description": "Larger model",
     "capabilities": ["chat", "stream", "json"]},
]
_CAPS = {entry["id"]: entry["capabilities"] for entry in AVAILABLE_MODELS}


class ProviderError(Exception):
    def __init__(self, status=503):
        self.status = status
        super().__init__({429: "Model quota reached. Try again later.",
                          422: "Unsupported model or request format."}.get(
                              status, "Generation unavailable. Try again later."))


def resolve_model(model: str | None, capability="chat") -> str:
    if model is None or model in RETIRED:
        model = settings.groq_model if settings.groq_model in _CAPS else DEFAULT_MODEL
    if capability not in _CAPS.get(model, ()):
        raise ProviderError(422)
    return model


@lru_cache
def _client():
    if not settings.groq_api_key:
        raise ProviderError()
    return Groq(api_key=settings.groq_api_key, timeout=35, max_retries=0)


def _create(messages, temperature, max_tokens, model, stream=False, response_format=None):
    mode = "stream" if stream else "json" if response_format else "chat"
    kwargs = dict(model=resolve_model(model, mode), messages=messages, stream=stream,
                  temperature=temperature, max_completion_tokens=max_tokens + 256,
                  reasoning_effort="low", include_reasoning=False)
    if response_format:
        kwargs["response_format"] = response_format
    try:
        return _client().chat.completions.create(**kwargs)
    except Exception as exc:
        raise ProviderError(429 if getattr(exc, "status_code", None) == 429 else 503) from None


def chat(messages, temperature=0.2, max_tokens=1024, response_format=None,
         model: str | None = None) -> str:
    result = _create(messages, temperature, max_tokens, model, response_format=response_format)
    if result.choices:
        choice = result.choices[0]
        if choice.finish_reason == "stop" and (choice.message.content or "").strip():
            return choice.message.content
    raise ProviderError()


def chat_stream(messages, temperature=0.2, max_tokens=1024, model: str | None = None):
    stream = _create(messages, temperature, max_tokens, model, stream=True)
    content = finished = False
    try:
        with stream:
            for chunk in stream:
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                delta = choice.delta.content
                if delta:
                    content |= bool(delta.strip())
                    yield delta
                if choice.finish_reason:
                    finished = choice.finish_reason == "stop"
                    break
    except Exception:
        raise ProviderError() from None
    if not (content and finished):
        raise ProviderError()
