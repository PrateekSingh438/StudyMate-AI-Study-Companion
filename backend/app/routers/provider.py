"""The signed-in user's model provider: free tier, or their own Groq or Gemini key."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import SessionLocal, get_db
from ..models import User
from ..rag import byok
from ..ratelimit import limiter
from ..schemas import ProviderSettingsIn, ProviderSettingsOut
from ..services import provider_keys

router = APIRouter(prefix="/provider", tags=["provider"])


@router.get("", response_model=ProviderSettingsOut)
def get_settings(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    user_id = user.id
    db.close()
    return provider_keys.view(user_id)


@router.put("", response_model=ProviderSettingsOut)
@limiter.limit("10/minute")
def put_settings(request: Request, body: ProviderSettingsIn, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    user_id = user.id
    db.close()  # The key check calls the provider. Hold no connection meanwhile.
    key = body.key.get_secret_value() if body.key else None
    return provider_keys.save(user_id, body.provider, body.strong, body.fast, key)


@router.delete("/keys/{provider}", response_model=ProviderSettingsOut)
def delete_key(provider: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if provider not in byok.PROVIDERS:
        raise HTTPException(404, "Unknown provider")
    user_id = user.id
    db.close()
    with SessionLocal.begin() as session:
        provider_keys.forget(session, user_id, provider)
    return provider_keys.view(user_id)
