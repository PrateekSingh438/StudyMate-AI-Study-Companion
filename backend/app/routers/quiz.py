"""Quiz endpoint. Verifies KB ownership, then returns structured multiple-choice
questions grounded in that KB's notes for the interactive quiz UI."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from ..agent.study import artifact
from ..database import get_db
from ..auth import get_current_user
from ..models import User
from ..schemas import QuizRequest, QuizResponse
from ..ratelimit import limiter

router = APIRouter(prefix="/kb/{kb_id}/quiz", tags=["quiz"])


@router.post("", response_model=QuizResponse)
@limiter.limit("20/minute")
def make_quiz(request: Request, kb_id: int, body: QuizRequest,
              db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    return artifact("quiz", request, kb_id, body, user, db)
