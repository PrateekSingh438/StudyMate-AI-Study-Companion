"""Practice question generation endpoint. Verifies KB ownership, then generates
questions grounded in that KB's notes via the RAG practice module."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from ..agent.study import artifact
from ..database import get_db
from ..auth import get_current_user
from ..models import User
from ..schemas import PracticeRequest, PracticeResponse
from ..ratelimit import limiter

router = APIRouter(prefix="/kb/{kb_id}/practice", tags=["practice"])


@router.post("", response_model=PracticeResponse)
@limiter.limit("20/minute")
def make_practice(request: Request, kb_id: int, body: PracticeRequest,
                  db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    return artifact("practice", request, kb_id, body, user, db)
