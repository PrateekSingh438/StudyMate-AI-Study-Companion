"""Insight endpoints for a KB: exam-frequency analysis (exam papers only) and the
richer cross-document study insights (notes + exams -> ranked high-yield topics).
Both verify KB ownership."""
from functools import lru_cache
from time import monotonic
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from ..agent.study import analyze_exams, artifact
from ..database import get_db
from ..auth import get_current_user, owned_kb
from ..models import User, Document
from ..schemas import (ExamAnalysisResponse, StudyInsightsResponse,
                       StudyPlanRequest, StudyPlanResponse)
from ..agent.budgets import Budget, Exhausted
from ..rag import byok
from ..rag.topic_analysis import analyze_study_topics
from ..ratelimit import limiter, charge
from ..services import provider_keys

router = APIRouter(prefix="/kb/{kb_id}", tags=["insights"])


@lru_cache(maxsize=32)
def _cached(analyze, kb_id, owner_id, version, period, models):
    return analyze(kb_id)


def _topics(analyze, kb_id, user, db, uses_model=True):
    owned_kb(kb_id, user, db)
    charge(user.id)
    version = tuple(db.query(Document.id, Document.source_version, Document.active_index,
                             Document.generation, Document.status, Document.num_chunks)
                    .filter_by(kb_id=kb_id).order_by(Document.id))
    owner = user.id
    db.close()
    # Deterministic analysis needs no key, so a broken saved key can't block it.
    profile = provider_keys.load(owner) if uses_model else None
    # The cache key names the provider and models (never the key), so switching
    # models recomputes instead of returning the previous model's result.
    models = (profile.provider, profile.strong, profile.fast) if profile else None
    with byok.using(profile):
        return _cached(analyze, kb_id, owner, version, int(monotonic() // 300), models)


@router.get("/exam-analysis", response_model=ExamAnalysisResponse)
def exam_analysis(kb_id: int, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    budget = Budget()
    try:
        with budget.stage("analytics"):
            budget.take("tools")
            topics = _topics(analyze_exams, kb_id, user, db, uses_model=False)
    except Exhausted:
        raise HTTPException(503, "Exam analysis timed out") from None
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
    return artifact("plan", request, kb_id, body, user, db)
