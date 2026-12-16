"""Practice question generation endpoint. Verifies KB ownership, then generates
questions grounded in that KB's notes via the RAG practice module."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from ..database import get_db
from ..auth import get_current_user, owned_kb
from ..models import User, KnowledgeBase
from ..schemas import PracticeRequest, PracticeResponse
from ..rag.practice import generate_practice_questions
from ..ratelimit import limiter, charge

router = APIRouter(prefix="/kb/{kb_id}/practice", tags=["practice"])


@router.post("", response_model=PracticeResponse)
@limiter.limit("20/minute")
def make_practice(request: Request, kb_id: int, body: PracticeRequest,
                  db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    owned_kb(kb_id, user, db)
    charge(user.id)
    db.close()
    n = max(1, min(body.n, 20))  # keep the request bounded
    questions = generate_practice_questions(kb_id, body.topic, n=n)
    return PracticeResponse(questions=questions)
