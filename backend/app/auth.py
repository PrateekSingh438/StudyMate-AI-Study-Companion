"""JWT authentication: hash/verify passwords, mint tokens, resolve current user."""
from datetime import datetime, timedelta
from jose import jwt, JWTError
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from .config import settings
from .database import get_db
from .models import User, KnowledgeBase

pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2 = OAuth2PasswordBearer(tokenUrl="/auth/login")


def hash_password(p: str) -> str:
    if len(p) < 6 or len(p.encode()) > 72:
        raise HTTPException(400, "Use at least 6 characters and at most 72 bytes.")
    return pwd.hash(p)


def verify_password(p: str, h: str) -> bool:
    return pwd.verify(p, h)


def create_access_token(user: User) -> str:
    expire = datetime.utcnow() + timedelta(minutes=settings.access_token_expire_minutes)
    return jwt.encode({"sub": str(user.id), "tenant": user.storage_id, "exp": expire, "ver": user.session_version,
                       "iss": "studymate", "aud": "studymate-api"},
                      settings.secret_key, algorithm=settings.algorithm)


def get_current_user(request: Request, token: str = Depends(oauth2), db: Session = Depends(get_db)) -> User:
    err = HTTPException(status_code=401, detail="Invalid credentials")
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm],
                             issuer="studymate", audience="studymate-api",
                             options={"require_exp": True, "require_aud": True})
        uid = int(payload["sub"])
    except (JWTError, KeyError, ValueError):
        raise err
    user = db.get(User, uid)
    if not user or user.storage_id != payload.get("tenant") or user.session_version != payload.get('ver'):
        raise err
    request.state.auth_expires = int(payload["exp"])
    return user


def owned_kb(kb_id: int, user: User, db: Session, *, lock=False) -> KnowledgeBase:
    query = db.query(KnowledgeBase).filter_by(id=kb_id, owner_id=user.id)
    kb = (query.with_for_update() if lock else query).first()
    if not kb:
        raise HTTPException(404, "Knowledge base not found")
    return kb
