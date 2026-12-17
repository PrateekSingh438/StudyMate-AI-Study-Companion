"""Groq catalog and bounded client shared by chat and structured study tools."""
from functools import lru_cache

from groq import APIConnectionError, Groq

from ..config import settings
from ..agent.budgets import current_stage, input_bound
from ..ratelimit import reserve_provider, settle_provider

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
    stage = current_stage.get()
    output = min(stage.output, max_tokens) if stage else max_tokens + 256
    prompt = input_bound(messages)
    kwargs = dict(model=resolve_model(model, mode), messages=messages, stream=stream,
                  temperature=temperature, max_completion_tokens=output,
                  reasoning_effort="low", include_reasoning=False)
    if response_format:
        kwargs["response_format"] = response_format
    while True:
        if stage:
            stage.remaining()
            stage.budget.reserve(prompt, output, stage.checking)
        if stage and stage.budget.run_id:
            hold = stage.budget.limits["input"] + 300 if stage.checking else 0
            receipt = reserve_provider(prompt + output, hold=stage.budget.run_id, checking=hold)
        else:
            receipt = reserve_provider(prompt + output)
        if stage:
            if stage.budget.guard:
                stage.budget.guard()
            kwargs["timeout"] = stage.remaining()
        try:
            response = _client().chat.completions.create(**kwargs)
            return response, (receipt, stage, (prompt, output))
        except Exception as exc:
            code = getattr(exc, "status_code", None)
            transient = isinstance(exc, (APIConnectionError, TimeoutError)) or code in {500, 502, 503, 504}
            if stage and transient and not stage.budget.used["retries"]:
                stage.budget.take("retries")
                continue
            raise ProviderError(429 if code == 429 else 503) from None


def _settle(ticket, response):
    receipt, stage, reservation = ticket
    usage = getattr(response, "usage", None) or getattr(getattr(response, "x_groq", None), "usage", None)
    if usage is None:
        return
    prompt = getattr(usage, "prompt_tokens", None)
    output = getattr(usage, "completion_tokens", None)
    if type(prompt) is int and type(output) is int and min(prompt, output) >= 0:
        settle_provider(receipt, prompt + output)
        if stage:
            stage.budget.settle(reservation, prompt, output)


def chat(messages, temperature=0.2, max_tokens=1024, response_format=None,
         model: str | None = None) -> str:
    result, ticket = _create(messages, temperature, max_tokens, model, response_format=response_format)
    _settle(ticket, result)
    if result.choices:
        choice = result.choices[0]
        if choice.finish_reason == "stop" and (choice.message.content or "").strip():
            return choice.message.content
    raise ProviderError()


def chat_stream(messages, temperature=0.2, max_tokens=1024, model: str | None = None):
    stream, ticket = _create(messages, temperature, max_tokens, model, stream=True)
    last = None
    content = finished = False
    try:
        with stream:
            for chunk in stream:
                if ticket[1]:
                    ticket[1].remaining()
                if getattr(chunk, "usage", None) or getattr(getattr(chunk, "x_groq", None), "usage", None):
                    last = chunk
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                delta = choice.delta.content
                if delta:
                    content |= bool(delta.strip())
                    yield delta
                if choice.finish_reason:
                    finished = choice.finish_reason == "stop"
    except Exception:
        raise ProviderError() from None
    _settle(ticket, last)
    if not (content and finished):
        raise ProviderError()


def close_client():
    if getattr(_client, "cache_info", None) and _client.cache_info().currsize:
        _client().close()
        _client.cache_clear()
