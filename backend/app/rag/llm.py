"""Provider catalogs and bounded clients shared by chat and study tools."""
import json
import logging
from functools import lru_cache
from types import SimpleNamespace

import httpx
from fastapi import HTTPException
from groq import APIConnectionError, Groq

from ..config import settings
from ..cost import allowed
from ..agent.budgets import current_stage, input_bound
from ..ratelimit import reserve_provider, settle_provider
from . import byok

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "openai/gpt-oss-20b"
RETIRED = {"llama-3.1-8b-instant", "llama-3.3-70b-versatile"}
AVAILABLE_MODELS = [
    {"id": DEFAULT_MODEL, "label": "GPT-OSS 20B", "description": "Faster answers",
     "capabilities": ["chat", "stream", "json"]},
    {"id": "openai/gpt-oss-120b", "label": "GPT-OSS 120B", "description": "Larger model",
     "capabilities": ["chat", "stream", "json"]},
]
_CAPS = {entry["id"]: entry["capabilities"] for entry in AVAILABLE_MODELS}
FREE_MODEL = "nvidia/nemotron-3.5-super-vl:free"
FREE_MODELS = [
    {"id": FREE_MODEL, "label": "Nemotron 3.5 Super (Free)", "description": "OpenRouter free model",
     "capabilities": ["chat", "stream", "json"]},
]


def model_catalog():
    return FREE_MODELS if settings.llm_provider == "openrouter" else AVAILABLE_MODELS


class ProviderError(Exception):
    def __init__(self, status=503, detail=None):
        self.status = status
        self.detail = detail
        super().__init__(detail or {429: "Model quota reached. Try again later.",
                                    422: "Unsupported model or request format."}.get(
                                        status, "Generation unavailable. Try again later."))


class Truncated(ProviderError):
    """The stream hit its token cap after producing visible text."""


def resolve_model(model: str | None, capability="chat") -> str:
    if settings.llm_provider == "openrouter":
        if model is None or model in RETIRED or model in _CAPS or model == "recursive/flint-v1.1:free":
            model = FREE_MODEL
        if model != FREE_MODEL or capability not in FREE_MODELS[0]["capabilities"]:
            raise ProviderError(422)
        return model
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


@lru_cache
def _openrouter_client():
    if not settings.openrouter_api_key:
        raise ProviderError()
    return httpx.Client(
        base_url="https://openrouter.ai/api/v1/",
        headers={"Authorization": f"Bearer {settings.openrouter_api_key}"},
        timeout=35,
        follow_redirects=False,
    )


class _SSEStream:
    """OpenAI-style server-sent chunks. OpenRouter must end with [DONE]; other
    providers may just close, and chat_stream still requires finish_reason "stop"."""
    def __init__(self, response, strict=True):
        self.response = response
        self.strict = strict

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.response.close()

    def __iter__(self):
        for line in self.response.iter_lines():
            if not line.startswith("data: "):
                continue
            payload = line[6:]
            if payload == "[DONE]":
                return
            chunk = json.loads(payload, object_hook=lambda data: SimpleNamespace(**data))
            if getattr(chunk, "error", None):
                raise ProviderError()
            yield chunk
        if self.strict:
            raise ProviderError()


def _openrouter_create(**kwargs):
    timeout = kwargs.pop("timeout", 35)
    kwargs["max_tokens"] = kwargs.pop("max_completion_tokens")
    kwargs.pop("reasoning_effort")
    kwargs.pop("include_reasoning")
    kwargs["reasoning"] = {"enabled": False, "exclude": True}
    kwargs["provider"] = {"require_parameters": True, "max_price": {"prompt": 0, "completion": 0}}
    streaming = kwargs["stream"]
    client = _openrouter_client()
    request = client.build_request("POST", "chat/completions", json=kwargs, timeout=timeout)
    response = client.send(request, stream=streaming)
    try:
        response.raise_for_status()
        if streaming:
            return _SSEStream(response)
        result = json.loads(response.content, object_hook=lambda data: SimpleNamespace(**data))
        if getattr(result, "error", None):
            raise ProviderError()
        return result
    finally:
        if not streaming or not response.is_success:
            response.close()


# (provider, model) pairs that rejected JSON mode. One model's fallback must not
# turn off structured output for the provider's other models.
_NO_JSON_MODE: set[tuple[str, str]] = set()


def _personal_send(profile, body, timeout):
    request = byok.client().build_request(
        "POST", profile.spec.base + "chat/completions", json=body, timeout=timeout,
        headers={"Authorization": "Bearer " + profile.key})
    response = byok.client().send(request, stream=body["stream"])
    try:
        response.raise_for_status()
        if body["stream"]:
            return _SSEStream(response, strict=False)
        result = json.loads(response.content, object_hook=lambda data: SimpleNamespace(**data))
        if getattr(result, "error", None):
            raise ProviderError()
        return result
    finally:
        if not body["stream"] or not response.is_success:
            response.close()


def _personal(profile, role, messages, temperature, max_tokens, stream, response_format):
    """The user's own key: no shared quota, but the same per-turn limits."""
    if not allowed("provider"):
        raise HTTPException(429, "Generation paused")
    spec = profile.spec
    stage = current_stage.get()
    output = min(stage.output, max_tokens) if stage else max_tokens + 256
    prompt = input_bound(messages)
    body = dict(model=profile.model(role), messages=messages, stream=stream, **spec.params(output, temperature))
    if response_format and (spec.id, body["model"]) not in _NO_JSON_MODE:
        body["response_format"] = response_format
    dropped = False
    while True:
        if stage:
            stage.remaining()
            stage.budget.reserve(prompt, output, stage.checking)
            if stage.budget.guard:
                stage.budget.guard()
        try:
            # Usage is counted in the provider's own tokens. Keep the reservation
            # (our own estimate) instead of settling against a different tokenizer.
            result = _personal_send(profile, body, stage.remaining() if stage else 35)
            if dropped:
                _NO_JSON_MODE.add((spec.id, body["model"]))  # It worked without JSON mode: stop asking this model.
            return result, (None, stage, None)
        except ProviderError:
            raise
        except Exception as exc:
            code = getattr(getattr(exc, "response", None), "status_code", None)
            logger.warning("Generation rejected provider=%s role=%s status=%s", spec.id, role, code)
            if code == 400 and "response_format" in body:
                # Perhaps no JSON mode. The prompts already ask for JSON only.
                body.pop("response_format")
                dropped = True
                continue
            transient = isinstance(exc, (TimeoutError, httpx.TransportError)) or code in {500, 502, 503, 504}
            if stage and transient and not stage.budget.used["retries"]:
                stage.budget.take("retries")
                continue
            if code in (401, 403):
                # 403, not 401: a 401 means the StudyMate session expired and signs the student out.
                raise ProviderError(403, f"Your {spec.label} key was rejected. Update it in Profile.") from None
            if code in (413, 429):  # Groq answers 413 when one request exceeds the per-minute tokens
                raise ProviderError(429, f"Your {spec.label} key hit its rate limit. Try again in a minute.") from None
            if code == 404:
                raise ProviderError(422, f"Your {spec.label} key can't use {body['model']}. "
                                         "Pick another model in Profile.") from None
            raise ProviderError(503) from None


def _create(messages, temperature, max_tokens, model, stream=False, response_format=None, role="strong"):
    profile = byok.active.get()
    if profile:
        return _personal(profile, role, messages, temperature, max_tokens, stream, response_format)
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
            hold = stage.budget.check_hold() if stage.checking else 0
            receipt = reserve_provider(prompt + output, hold=stage.budget.run_id, checking=hold)
        else:
            receipt = reserve_provider(prompt + output)
        if stage:
            if stage.budget.guard:
                stage.budget.guard()
            kwargs["timeout"] = stage.remaining()
        try:
            if settings.llm_provider == "openrouter":
                response = _openrouter_create(**kwargs)
            else:
                response = _client().chat.completions.create(**kwargs)
            return response, (receipt, stage, (prompt, output))
        except Exception as exc:
            code = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
            logger.warning("Generation rejected provider=%s role=%s status=%s", settings.llm_provider, role, code)
            transient = isinstance(exc, (APIConnectionError, TimeoutError, httpx.TransportError)) or code in {500, 502, 503, 504}
            if stage and transient and not stage.budget.used["retries"]:
                stage.budget.take("retries")
                continue
            raise ProviderError(429 if code == 429 else 503) from None


def _settle(ticket, response):
    receipt, stage, reservation = ticket
    if receipt is None:
        return  # A personal key: nothing was taken from the shared quota.
    usage = getattr(response, "usage", None) or getattr(getattr(response, "x_groq", None), "usage", None)
    if usage is None:
        return
    prompt = getattr(usage, "prompt_tokens", None)
    output = getattr(usage, "completion_tokens", None)
    if type(prompt) is int and type(output) is int and min(prompt, output) >= 0:
        settle_provider(receipt, prompt + output)
        if stage:
            stage.budget.settle(reservation, prompt, output)


def _unfence(text):
    """JSON wrapped in a Markdown code fence, from a provider without JSON mode."""
    body = text.strip()
    if body.startswith("```") and body.endswith("```"):
        body = body[3:-3].strip()
        if body[:4].lower() == "json":
            body = body[4:]
    return body.strip()


def chat(messages, temperature=0.2, max_tokens=1024, response_format=None,
         model: str | None = None, role: str = "strong") -> str:
    """role picks the model on a personal key: "fast" for rewrites and checks,
    "strong" for anything the user reads. The free tier keeps its own choice."""
    result, ticket = _create(messages, temperature, max_tokens, model, response_format=response_format, role=role)
    _settle(ticket, result)
    if result.choices:
        choice = result.choices[0]
        if choice.finish_reason == "stop" and (choice.message.content or "").strip():
            return _unfence(choice.message.content) if response_format else choice.message.content
    raise ProviderError()


def chat_stream(messages, temperature=0.2, max_tokens=1024, model: str | None = None, role: str = "strong"):
    stream, ticket = _create(messages, temperature, max_tokens, model, stream=True, role=role)
    last = reason = None
    content = finished = False
    try:
        with stream:
            for chunk in stream:
                if ticket[1]:
                    ticket[1].remaining()
                if getattr(chunk, "usage", None) or getattr(getattr(chunk, "x_groq", None), "usage", None):
                    last = chunk
                if not getattr(chunk, "choices", None):
                    continue
                choice = chunk.choices[0]
                delta = getattr(choice.delta, "content", None)
                if delta:
                    content |= bool(delta.strip())
                    yield delta
                if getattr(choice, "finish_reason", None):
                    reason = choice.finish_reason
                    finished = reason == "stop"
    except Exception:
        raise ProviderError() from None
    _settle(ticket, last)
    if content and reason == "length":
        raise Truncated()
    if not (content and finished):
        raise ProviderError()


def close_client():
    if getattr(_client, "cache_info", None) and _client.cache_info().currsize:
        _client().close()
        _client.cache_clear()
    if _openrouter_client.cache_info().currsize:
        _openrouter_client().close()
        _openrouter_client.cache_clear()
    byok.close()
