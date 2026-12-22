"""Browser-bound Google login with single-use state and proof-bound handoff."""
import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.id_token import verify_oauth2_token
from pydantic import BaseModel, Field
from sqlalchemy import delete
from sqlalchemy.orm import Session

from ..auth import check_origin, hash_password, start_session
from ..config import settings
from ..database import get_db
from ..models import Grant, User
from ..ratelimit import limiter
from ..schemas import Token

router = APIRouter(prefix="/google")
COOKIE = "study_oauth"
PROOF = r"^[A-Za-z0-9_-]{43}$"


def digest(value):
    return base64.urlsafe_b64encode(hashlib.sha256(value.encode()).digest()).decode().rstrip("=")


def derive(state, purpose):
    return hmac.new(settings.secret_key.encode(), (purpose + state).encode(), "sha256").hexdigest()


def redirect(url):
    return RedirectResponse(url, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.get("/login")
@limiter.limit("15/minute")
def google_login(request: Request, challenge: str = Query(pattern=PROOF), db: Session = Depends(get_db)):
    if not (settings.google_client_id and settings.google_client_secret):
        raise HTTPException(503, "Google login is not configured")
    state = secrets.token_urlsafe(32)
    now = datetime.utcnow()
    db.execute(delete(Grant).where(Grant.expires <= now))
    db.add(Grant(digest=digest(state), challenge=challenge, expires=now + timedelta(minutes=5)))
    db.commit()
    params = dict(client_id=settings.google_client_id, redirect_uri=settings.google_redirect_uri,
                  response_type="code", scope="openid email profile", state=state,
                  nonce=derive(state, "nonce"), code_challenge=digest(derive(state, "pkce")),
                  code_challenge_method="S256", prompt="select_account")
    response = redirect("https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params))
    response.set_cookie(COOKIE, derive(state, "cookie"), path="/auth/google/callback",
                        secure=settings.google_redirect_uri.startswith("https:"), httponly=True,
                        samesite="lax", max_age=300)
    return response


def identity(code, state):
    result = httpx.post("https://oauth2.googleapis.com/token", timeout=12, data={
        "code": code, "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret, "redirect_uri": settings.google_redirect_uri,
        "grant_type": "authorization_code", "code_verifier": derive(state, "pkce")})
    result.raise_for_status()
    return verify_oauth2_token(result.json()["id_token"], GoogleRequest(), settings.google_client_id)


@router.get("/callback")
def google_callback(request: Request, state: str = "", code: str = "", db: Session = Depends(get_db)):
    fail = redirect(settings.frontend_url + "/login?error=google")
    cookie = request.cookies.get(COOKIE, "")
    if not settings.google_client_id or not settings.google_client_secret:
        return fail
    if not code or not state or not cookie.isascii() or not hmac.compare_digest(cookie, derive(state, "cookie")):
        return fail
    challenge = db.scalar(delete(Grant).where(
        Grant.digest == digest(state), Grant.user_id.is_(None),
        Grant.expires > datetime.utcnow()).returning(Grant.challenge))
    db.commit()
    if not challenge:
        return fail
    try:
        info = identity(code, state)
        if (info.get("nonce") != derive(state, "nonce") or info.get("email_verified") is not True
                or not info.get("email") or not info.get("sub")):
            return fail
        user = db.query(User).filter_by(google_sub=info["sub"]).first()
        if not user:
            # Existing email-only identities require an explicit, verified migration.
            if db.query(User).filter_by(email=info["email"]).first():
                return fail
            user = User(email=info["email"], google_sub=info["sub"], name=info.get("name"),
                        picture=info.get("picture"), hashed_password=hash_password(secrets.token_urlsafe(32)))
            db.add(user)
            db.flush()
        ticket = secrets.token_urlsafe(32)
        db.add(Grant(digest=digest(ticket), challenge=challenge, user_id=user.id,
                     version=user.session_version, expires=datetime.utcnow() + timedelta(seconds=60)))
        db.commit()
    except Exception:
        db.rollback()
        return fail
    response = redirect(settings.frontend_url + "/login#code=" + ticket)
    response.delete_cookie(COOKIE, path="/auth/google/callback")
    return response


class Exchange(BaseModel):
    code: str = Field(pattern=PROOF)
    verifier: str = Field(pattern=PROOF)


@router.post("/exchange", response_model=Token)
@limiter.limit("20/minute")
def exchange(request: Request, response: Response, body: Exchange, db: Session = Depends(get_db)):
    check_origin(request)
    row = db.execute(delete(Grant).where(
        Grant.digest == digest(body.code), Grant.user_id.is_not(None),
        Grant.challenge == digest(body.verifier), Grant.expires > datetime.utcnow()
    ).returning(Grant.user_id, Grant.version)).first()
    db.commit()
    user = db.get(User, row.user_id) if row else None
    if not user or user.session_version != row.version:
        raise HTTPException(401, "Sign-in expired or invalid")
    return start_session(response, user)
