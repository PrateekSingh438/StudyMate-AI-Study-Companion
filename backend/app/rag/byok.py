"""Personal provider keys: a fixed catalog, the active profile, and the key check.

Users choose a provider from this catalog. They can never supply a base URL, so
a saved key cannot point the server at an internal address. The profile for a
request lives in a context variable. asyncio tasks and asyncio.to_thread copy
it, so every model call in a chat run or study request sees the same profile.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import lru_cache

import httpx
from fastapi import HTTPException


@dataclass(frozen=True)
class Model:
    id: str
    label: str


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    description: str
    base: str
    key_url: str
    models: tuple[Model, ...]
    strong: str
    fast: str
    # Extra completion tokens for providers whose models always think. Gemini 3
    # cannot switch thinking off, so the cap must leave room for it.
    thinking: int = 0
    # Groq accepts max_completion_tokens and include_reasoning.
    groq: bool = False
    # Slower first token: give each stage more time, inside the same turn deadline.
    slow: bool = False

    def has(self, model: str | None) -> bool:
        return any(m.id == model for m in self.models)

    def params(self, output: int, temperature: float) -> dict:
        if self.groq:
            return dict(max_completion_tokens=output, temperature=temperature,
                        reasoning_effort="low", include_reasoning=False)
        # Gemini 3 is tuned for its default temperature; lower values can loop.
        return dict(max_tokens=output + self.thinking, reasoning_effort="low")


PROVIDERS = {p.id: p for p in (
    Provider(
        id="groq", label="Groq", description="Your own Groq quota. Same models as the free tier, "
        "plus GPT-OSS 120B for writing.",
        base="https://api.groq.com/openai/v1/", key_url="https://console.groq.com/keys",
        models=(Model("openai/gpt-oss-120b", "GPT-OSS 120B"), Model("openai/gpt-oss-20b", "GPT-OSS 20B")),
        strong="openai/gpt-oss-120b", fast="openai/gpt-oss-20b", groq=True),
    Provider(
        id="gemini", label="Google Gemini", description="Your own Gemini quota from Google AI Studio.",
        base="https://generativelanguage.googleapis.com/v1beta/openai/",
        key_url="https://aistudio.google.com/apikey",
        models=(Model("gemini-3.8-flash", "Gemini 3.8 Flash"), Model("gemini-3.6-flash", "Gemini 3.6 Flash"),
                Model("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite"),
                Model("gemini-3.1-flash-lite", "Gemini 3.1 Flash-Lite")),
        strong="gemini-3.8-flash", fast="gemini-3.5-flash-lite", thinking=1024, slow=True),
)}


@dataclass(frozen=True)
class Profile:
    """One user's provider, key and models for the length of a request."""
    provider: str
    key: str = field(repr=False)
    strong: str
    fast: str

    @property
    def spec(self) -> Provider:
        return PROVIDERS[self.provider]

    def model(self, role: str) -> str:
        return self.fast if role == "fast" else self.strong


active: ContextVar[Profile | None] = ContextVar("provider_profile", default=None)


@contextmanager
def using(profile: Profile | None):
    token = active.set(profile)
    try:
        yield profile
    finally:
        active.reset(token)


@lru_cache
def client() -> httpx.Client:
    # One pooled client. Keys travel per request in the Authorization header,
    # never in a URL, and redirects are refused.
    return httpx.Client(timeout=35, follow_redirects=False)


def close():
    if client.cache_info().currsize:
        client().close()
        client.cache_clear()


def check_key(spec: Provider, key: str, models: set[str]):
    """List the provider's models with the key. Cheap, and spends no generation quota."""
    try:
        response = client().get(spec.base + "models", headers={"Authorization": "Bearer " + key}, timeout=10)
    except httpx.HTTPError:
        raise HTTPException(502, f"Couldn't reach {spec.label}. Try again.") from None
    if response.status_code == 429:
        return  # The key works. It is only busy right now.
    if response.status_code in (400, 401, 403):
        raise HTTPException(422, f"{spec.label} rejected this key.")
    if not response.is_success:
        raise HTTPException(502, f"{spec.label} didn't answer the key check. Try again.")
    try:
        ids = {str(m["id"]).removeprefix("models/") for m in response.json()["data"]}
    except (ValueError, KeyError, TypeError):
        return
    missing = sorted(m for m in models if m not in ids)
    if ids and missing:
        raise HTTPException(422, f"This key can't use {', '.join(missing)}. Pick another model.")
