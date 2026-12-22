import secrets
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from app.auth import REFRESH_COOKIE
from app.config import settings
from app.database import SessionLocal
from app.main import _check_secret_key
from app.models import Grant
from app.routers import google

pytestmark = pytest.mark.fast
SITE = "http://localhost:3000"


@pytest.mark.parametrize("key", ["", " ", "replace-with-a-long-random-string", "x" * 32, "short"])
def test_unsafe_secret(monkeypatch, key):
    monkeypatch.setattr(settings, "secret_key", key)
    with pytest.raises(RuntimeError):
        _check_secret_key()


@pytest.mark.parametrize("days", [0, 31])
def test_refresh_lifetime_is_bounded(monkeypatch, days):
    monkeypatch.setattr(settings, "secret_key", secrets.token_hex(32))
    monkeypatch.setattr(settings, "refresh_token_expire_days", days)
    with pytest.raises(RuntimeError, match="refresh"):
        _check_secret_key()


@pytest.fixture
def local_site(monkeypatch):
    # Plain-http cookies, so the test client's jar stores and sends them.
    monkeypatch.setattr(settings, "frontend_url", SITE)
    monkeypatch.setattr(settings, "cors_origins", SITE)


def test_refresh_restores_the_session(local_site, client, owner):
    cookie = client.cookies.get(REFRESH_COOKIE)
    assert cookie
    renewed = client.post("/auth/refresh", headers={"Origin": SITE})
    assert renewed.status_code == 200 and renewed.headers["cache-control"] == "no-store"
    assert REFRESH_COOKIE in renewed.headers["set-cookie"]
    bearer = {"Authorization": "Bearer " + renewed.json()["access_token"]}
    assert client.get("/auth/me", headers=bearer).json()["email"] == "owner@example.org"
    # Neither kind of token stands in for the other.
    assert client.get("/auth/me", headers={"Authorization": "Bearer " + cookie}).status_code == 401
    client.cookies.clear()
    client.cookies.set(REFRESH_COOKIE, owner["Authorization"].split()[1])
    assert client.post("/auth/refresh").status_code == 401
    client.cookies.clear()
    assert client.post("/auth/refresh").status_code == 401


def test_logout_without_access_token_ends_the_session(local_site, client, owner):
    cookie = client.cookies.get(REFRESH_COOKIE)
    # An expired access token is the same as none: the cookie alone signs out.
    ended = client.post("/auth/logout")
    assert ended.is_success and "max-age=0" in ended.headers["set-cookie"].lower()
    client.cookies.clear()
    client.cookies.set(REFRESH_COOKIE, cookie)
    assert client.post("/auth/refresh").status_code == 401
    assert client.get("/auth/me", headers=owner).status_code == 401
    assert client.post("/auth/logout").is_success


def test_password_change_ends_refresh(local_site, client, owner):
    assert client.post("/auth/change-password", headers=owner, json={
        "current_password": "offline-passphrase", "new_password": "different-password"}).is_success
    assert client.post("/auth/refresh").status_code == 401


def test_other_sites_cannot_use_the_cookie(local_site, client, owner):
    evil = {"Origin": "https://evil.example"}
    assert client.post("/auth/refresh", headers=evil).status_code == 403
    assert client.post("/auth/logout", headers=evil).status_code == 403
    assert client.post("/auth/login", headers=evil, data={
        "username": "owner@example.org", "password": "offline-passphrase"}).status_code == 403
    assert client.get("/auth/me", headers=owner).status_code == 200


def test_production_cookie_flags(monkeypatch, client):
    monkeypatch.setattr(settings, "frontend_url", "https://www.studymate.example")
    result = client.post("/auth/register", json={"email": "prod@example.org", "password": "offline-passphrase"})
    cookie = result.headers["set-cookie"].lower()
    for flag in ("httponly", "secure", "samesite=none", "partitioned", "path=/auth",
                 f"max-age={settings.refresh_token_expire_days * 86400}"):
        assert flag in cookie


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
    signed_in = exchange(proof)
    assert signed_in.json()["access_token"] and REFRESH_COOKIE in signed_in.headers["set-cookie"]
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
