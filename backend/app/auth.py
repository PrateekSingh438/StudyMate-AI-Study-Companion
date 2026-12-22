"""JWT authentication: hash/verify passwords, mint tokens, resolve current user.

Access tokens are short-lived bearer tokens that the frontend keeps in memory.
A longer-lived refresh token lives in an HttpOnly cookie that page scripts cannot
read; it only buys new access tokens. Both carry the user's session_version, so
signing out or changing the password revokes every copy at once.
"""
from datetime import datetime, timedelta
from jose import jwt, JWTError
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, Request, Response
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from .config import settings
from .database import get_db
from .models import User, KnowledgeBase
from .schemas import Token

pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2 = OAuth2PasswordBearer(tokenUrl="/auth/login")

ACCESS = "studymate-api"
REFRESH = "studymate-refresh"
REFRESH_COOKIE = "studymate_refresh"


def hash_password(p: str) -> str:
    if len(p) < 6 or len(p.encode()) > 72:
        raise HTTPException(400, "Use at least 6 characters and at most 72 bytes.")
    return pwd.hash(p)


def verify_password(p: str, h: str) -> bool:
    return pwd.verify(p, h)


def _encode(user: User, audience: str, lifetime: timedelta) -> str:
    return jwt.encode({"sub": str(user.id), "tenant": user.storage_id, "exp": datetime.utcnow() + lifetime,
                       "ver": user.session_version, "iss": "studymate", "aud": audience},
                      settings.secret_key, algorithm=settings.algorithm)


def create_access_token(user: User) -> str:
    return _encode(user, ACCESS, timedelta(minutes=settings.access_token_expire_minutes))


def resolve(token: str, audience: str, db: Session):
    """The live user and claims for a token of this audience, or None.

    The audience keeps the two kinds apart: a refresh token is never accepted as
    an access token, and an access token cannot renew a session.
    """
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm],
                             issuer="studymate", audience=audience,
                             options={"require_exp": True, "require_aud": True})
        uid = int(payload["sub"])
    except (JWTError, KeyError, ValueError, TypeError):
        return None
    user = db.get(User, uid)
    if not user or user.storage_id != payload.get("tenant") or user.session_version != payload.get("ver"):
        return None
    return user, payload


def get_current_user(request: Request, token: str = Depends(oauth2), db: Session = Depends(get_db)) -> User:
    found = resolve(token, ACCESS, db)
    if not found:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    user, payload = found
    request.state.auth_expires = int(payload["exp"])
    return user


def check_origin(request: Request):
    """Refuse browser requests from sites outside the CORS list.

    The refresh cookie has to be SameSite=None while the API and the frontend sit
    on different sites, so the browser would attach it to a form or fetch from any
    page. Browsers always send Origin on such POSTs; clients without one (tests,
    scripts) carry no cookie for another site to borrow.
    """
    origin = request.headers.get("origin")
    if origin is not None and origin not in {o.strip() for o in settings.cors_origins.split(",")}:
        raise HTTPException(403, "Origin not allowed")


def _cookie_flags() -> dict:
    # Production serves the frontend over https from a different site than the API,
    # so the cookie must be Secure and SameSite=None. Partitioned keys it to the
    # frontend's site, which lets browsers that block third-party cookies keep it.
    # Local http development is same-site (localhost), where Lax works.
    secure = settings.frontend_url.startswith("https:")
    return dict(path="/auth", httponly=True, secure=secure,
                samesite="none" if secure else "lax", partitioned=secure)


def _set_refresh_cookie(response: Response, value: str, max_age: int):
    flags = _cookie_flags()
    partitioned = flags.pop("partitioned")
    response.set_cookie(REFRESH_COOKIE, value, max_age=max_age, expires=max_age, **flags)
    if partitioned:
        # Starlette writes Partitioned only on Python 3.14+; the image runs 3.11.
        name, header = response.raw_headers[-1]
        response.raw_headers[-1] = (name, header + b"; Partitioned")


def start_session(response: Response, user: User) -> Token:
    """Set a fresh refresh cookie and return a new access token."""
    _set_refresh_cookie(response, _encode(user, REFRESH, timedelta(days=settings.refresh_token_expire_days)),
                        settings.refresh_token_expire_days * 86400)
    response.headers["Cache-Control"] = "no-store"
    return Token(access_token=create_access_token(user))


def end_session(response: Response):
    # Not delete_cookie: it cannot mark the cookie Partitioned, and only a
    # partitioned cookie replaces a partitioned one.
    _set_refresh_cookie(response, "", 0)


def owned_kb(kb_id: int, user: User, db: Session, *, lock=False) -> KnowledgeBase:
    query = db.query(KnowledgeBase).filter_by(id=kb_id, owner_id=user.id)
    kb = (query.with_for_update() if lock else query).first()
    if not kb:
        raise HTTPException(404, "Knowledge base not found")
    return kb
