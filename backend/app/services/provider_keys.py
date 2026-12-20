"""Personal API keys, sealed with AES-GCM before they reach the database.

PROVIDER_KEY_SECRETS holds one or more `version:base64` master keys of 32 bytes,
newest first. New keys are sealed with the first. Older versions only decrypt,
so a master key can be replaced without losing saved keys. Each ciphertext is
bound to its owner and provider as associated data: copied into another row,
it fails to decrypt. The API returns only the last four characters.
"""
import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException

from ..config import settings
from ..database import SessionLocal
from ..models import ProviderKey, User
from ..rag import byok


def ring() -> list[tuple[int, bytes]]:
    keys = []
    for part in settings.provider_key_secrets.split(","):
        if not part.strip():
            continue
        version, _, value = part.strip().partition(":")
        try:
            secret = base64.b64decode(value, validate=True)
        except binascii.Error:
            secret = b""
        if not version.isdigit() or len(secret) != 32:
            raise RuntimeError("PROVIDER_KEY_SECRETS must be version:base64 entries of 32 bytes")
        keys.append((int(version), secret))
    return keys


def enabled() -> bool:
    return bool(settings.provider_key_secrets.strip())


def _aad(user_id: int, provider: str) -> bytes:
    return f"studymate/provider-key/{user_id}/{provider}".encode()


def seal(user_id: int, provider: str, key: str) -> tuple[int, bytes]:
    version, secret = ring()[0]
    nonce = os.urandom(12)
    return version, nonce + AESGCM(secret).encrypt(nonce, key.encode(), _aad(user_id, provider))


def unseal(user_id: int, provider: str, version: int, blob: bytes) -> str:
    secret = dict(ring()).get(version)
    if secret is None:
        raise ValueError("unknown key version")
    try:
        return AESGCM(secret).decrypt(blob[:12], blob[12:], _aad(user_id, provider)).decode()
    except InvalidTag:
        raise ValueError("ciphertext does not match") from None


def load(user_id: int) -> byok.Profile | None:
    """The user's active personal profile, or None for the shared free tier."""
    if not enabled():
        return None
    with SessionLocal() as db:
        user = db.get(User, user_id)
        spec = byok.PROVIDERS.get(user.llm_provider or "") if user else None
        row = db.get(ProviderKey, (user_id, spec.id)) if spec else None
        if not row:
            return None
        version, blob = row.key_version, row.ciphertext
        strong = user.llm_strong if spec.has(user.llm_strong) else spec.strong
        fast = user.llm_fast if spec.has(user.llm_fast) else spec.fast
    try:
        key = unseal(user_id, spec.id, version, blob)
    except ValueError:
        raise HTTPException(409, "Your saved API key can't be read. Enter it again in Profile.") from None
    return byok.Profile(spec.id, key, strong, fast)


def view(user_id: int) -> dict:
    with SessionLocal() as db:
        user = db.get(User, user_id)
        hints = {row.provider: row.hint for row in db.query(ProviderKey).filter_by(user_id=user_id)}
        provider = user.llm_provider if user.llm_provider in byok.PROVIDERS and enabled() else "free"
        spec = byok.PROVIDERS.get(provider)
        return dict(
            enabled=enabled(), provider=provider,
            strong=(user.llm_strong if spec.has(user.llm_strong) else spec.strong) if spec else None,
            fast=(user.llm_fast if spec.has(user.llm_fast) else spec.fast) if spec else None,
            keys={p: "…" + hint for p, hint in hints.items() if p in byok.PROVIDERS},
            providers=[dict(id=p.id, label=p.label, description=p.description, key_url=p.key_url,
                            strong=p.strong, fast=p.fast,
                            models=[dict(id=m.id, label=m.label) for m in p.models])
                       for p in byok.PROVIDERS.values()])


def save(user_id: int, provider: str, strong: str | None, fast: str | None, key: str | None) -> dict:
    if provider == "free":
        with SessionLocal.begin() as db:
            db.get(User, user_id).llm_provider = None
        return view(user_id)
    if not enabled():
        raise HTTPException(503, "Personal API keys aren't enabled on this server.")
    spec = byok.PROVIDERS[provider]
    strong, fast = strong or spec.strong, fast or spec.fast
    if not (spec.has(strong) and spec.has(fast)):
        raise HTTPException(422, f"Pick models from the {spec.label} list.")
    if key is not None:
        key = key.strip()
        if not key.isascii() or not key.isprintable() or any(c.isspace() for c in key):
            raise HTTPException(422, "That doesn't look like an API key.")
        # Check with the provider before storing, outside any database transaction.
        byok.check_key(spec, key, {strong, fast})
        version, blob = seal(user_id, provider, key)
    with SessionLocal.begin() as db:
        user = db.get(User, user_id)
        row = db.get(ProviderKey, (user_id, provider))
        if key is not None:
            if row is None:
                row = ProviderKey(user_id=user_id, provider=provider)
                db.add(row)
            row.key_version, row.ciphertext, row.hint = version, blob, key[-4:]
        elif row is None:
            raise HTTPException(422, f"Add your {spec.label} API key first.")
        user.llm_provider, user.llm_strong, user.llm_fast = provider, strong, fast
    return view(user_id)


def forget(db, user_id: int, provider: str | None = None):
    """Delete one saved key, or all of them. Falls back to the free tier."""
    query = db.query(ProviderKey).filter_by(user_id=user_id)
    if provider:
        query = query.filter_by(provider=provider)
    query.delete(synchronize_session=False)
    user = db.get(User, user_id)
    if user and (provider is None or user.llm_provider == provider):
        user.llm_provider = None
