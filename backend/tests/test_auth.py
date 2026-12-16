import secrets
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from app.config import settings
from app.database import SessionLocal
from app.main import _check_secret_key
from app.models import Grant
from app.routers import google

pytestmark = pytest.mark.fast


@pytest.mark.parametrize("key", ["", " ", "replace-with-a-long-random-string", "x" * 32, "short"])
def test_unsafe_secret(monkeypatch, key):
    monkeypatch.setattr(settings, "secret_key", key)
    with pytest.raises(RuntimeError):
        _check_secret_key()


def test_revocation_and_cors(client, owner):
    response = client.get("/auth/me", headers={**owner, "Origin": "https://other.vercel.app"})
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers
    assert client.post("/auth/change-password", headers=owner, json={
        "current_password": "offline-passphrase", "new_password": "different-password"}).is_success
    assert client.get("/auth/me", headers=owner).status_code == 401
    token = client.post("/auth/login", data={
        "username": "owner@example.org", "password": "different-password"}).json()["access_token"]
    headers = {"Authorization": "Bearer " + token}
    assert client.post("/auth/logout", headers=headers).is_success
    assert client.get("/auth/me", headers=headers).status_code == 401


def initiate(client, monkeypatch, email="new@example.org", verified=True):
    monkeypatch.setattr(settings, "google_client_id", "test-client")
    monkeypatch.setattr(settings, "google_client_secret", "test-secret")
    proof = secrets.token_urlsafe(32)
    response = client.get("/auth/google/login?challenge=" + google.digest(proof), follow_redirects=False)
    params = parse_qs(urlsplit(response.headers["location"]).query)
    assert params["code_challenge_method"] == ["S256"]
    monkeypatch.setattr(google, "identity", lambda code, state: {
        "email": email, "email_verified": verified, "nonce": params["nonce"][0], "sub": "subject"})
    return "/auth/google/callback?code=example&state=" + params["state"][0], proof


def test_state_and_exchange_are_one_use(client, monkeypatch):
    path, proof = initiate(client, monkeypatch)
    assert "error=" in client.get(path + "x", follow_redirects=False).headers["location"]
    cookie = client.cookies.get(google.COOKIE)
    client.cookies.clear()
    assert "error=" in client.get(path, follow_redirects=False).headers["location"]
    client.cookies.set(google.COOKIE, cookie)
    dest = client.get(path, follow_redirects=False).headers["location"]
    assert "token" not in dest and "#code=" in dest
    assert "error=" in client.get(path, follow_redirects=False).headers["location"]
    code = dest.split("#code=")[1]

    def exchange(verifier):
        return client.post("/auth/google/exchange", json={"code": code, "verifier": verifier})

    assert exchange(secrets.token_urlsafe(32)).status_code == 401
    assert exchange(proof).json()["access_token"]
    assert exchange(proof).status_code == 401


@pytest.mark.parametrize("email,verified,expired", [
    ("owner@example.org", True, False), ("wrong@example.org", False, False),
    ("expired@example.org", True, True)])
def test_callback_fails_closed(client, owner, monkeypatch, email, verified, expired):
    path, _ = initiate(client, monkeypatch, email, verified)
    if expired:
        with SessionLocal.begin() as db:
            db.query(Grant).update({"expires": datetime(2000, 1, 1)})
    assert "error=" in client.get(path, follow_redirects=False).headers["location"]
