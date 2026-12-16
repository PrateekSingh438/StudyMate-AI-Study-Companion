"""Insight endpoints for a KB: exam-frequency analysis (exam papers only) and the
richer cross-document study insights (notes + exams -> ranked high-yield topics).
Both verify KB ownership."""
from functools import lru_cache
from time import monotonic
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from ..database import get_db
from ..auth import get_current_user, owned_kb
from ..models import User, Document
from ..schemas import (ExamAnalysisResponse, StudyInsightsResponse,
                       StudyPlanRequest, StudyPlanResponse)
from ..rag.exam_analysis import analyze_exams
from ..rag.topic_analysis import analyze_study_topics
from ..rag.study_plan import generate_study_plan
from ..ratelimit import limiter, charge

router = APIRouter(prefix="/kb/{kb_id}", tags=["insights"])


@lru_cache(maxsize=32)
def _cached(analyze, kb_id, owner_id, version, period):
    return analyze(kb_id)


def _topics(analyze, kb_id, user, db):
    owned_kb(kb_id, user, db)
    charge(user.id)
    version = tuple(db.query(Document.id, Document.generation, Document.status, Document.num_chunks)
                    .filter_by(kb_id=kb_id).order_by(Document.id))
    db.close()
    return _cached(analyze, kb_id, user.id, version, int(monotonic() // 300))


@router.get("/exam-analysis", response_model=ExamAnalysisResponse)
def exam_analysis(kb_id: int, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    topics = _topics(analyze_exams, kb_id, user, db)
    if topics is None:
        return ExamAnalysisResponse(has_exams=False, topics=[])
    return ExamAnalysisResponse(has_exams=True, topics=topics)


@router.get("/study-insights", response_model=StudyInsightsResponse)
def study_insights(kb_id: int, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    topics = _topics(analyze_study_topics, kb_id, user, db)
    if topics is None:
        return StudyInsightsResponse(has_docs=False, topics=[])
    return StudyInsightsResponse(has_docs=True, topics=topics)


@router.post("/study-plan", response_model=StudyPlanResponse)
@limiter.limit("20/minute")
def study_plan(request: Request, kb_id: int, body: StudyPlanRequest,
               db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    owned_kb(kb_id, user, db)
    charge(user.id)
    db.close()
    days = max(1, min(body.days, 30))
    hours = max(1, min(body.hours_per_day, 12))
    plan = generate_study_plan(kb_id, days=days, hours_per_day=hours)
    if plan is None:
        return StudyPlanResponse(has_docs=False)
    return StudyPlanResponse(has_docs=True, overview=plan["overview"], days=plan["days"])
