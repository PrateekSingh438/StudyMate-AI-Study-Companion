import json
import pytest

from app.database import SessionLocal
from app.models import QuizAttempt
from test_agent import evidence

pytestmark = [pytest.mark.agent, pytest.mark.fast]


def test_quiz_and_practice(client, owner, course, evidence, monkeypatch):
    from app.agent import study
    q = dict(question="What do trees have?", options=["Nodes", "Only keys", "Pages", "Neither"],
             answer_index=0, explanation="Trees have nodes.", source="S1")
    monkeypatch.setattr(study, "chat", lambda *a, **kw: json.dumps({"questions": [q]}))
    monkeypatch.setattr(study, "self_check", lambda *a: {"verdict": "pass", "unsupported": []})
    def ask(n=1, tool="quiz"):
        return client.post(f"/kb/{course}/{tool}", headers=owner, json=dict(topic="Trees", n=n))
    assert "notes.pdf" in ask().json()["questions"][0]["explanation"]
    assert ask(2).status_code == 422
    for patch in (dict(answer_index=4), dict(source="S2"), dict(options=["A", "a", "c", "d"])):
        old = q.copy()
        q.update(patch)
        assert ask().status_code == 422
        q.update(old)
    q.clear()
    q.update(question="What do trees have?", answer="Nodes", source="S1")
    assert "Nodes" in ask(tool="practice").json()["questions"]
    monkeypatch.setattr(study, "self_check", lambda *a: {"verdict": "unavailable"})
    assert ask(tool="practice").status_code == 422


def test_plan_scoped(client, owner, course, evidence):
    from app.agent.study import get_weak_topics, analyze_exam_topics
    other = client.post("/kb", headers=owner, json={"name": "Other"}).json()["id"]
    with SessionLocal.begin() as db:
        for kb, score in [(course, 1), (other, 0), (course, 2)]:
            db.add(QuizAttempt(user_id=1, kb_id=kb, score=score, total=3, topic="Trees"))
    topics = get_weak_topics(1, course)
    assert topics[0].attempts == 2 and topics[0].percentage == 50
    hit = dict(evidence[0], text="1. Explain trees?", metadata=dict(evidence[0]["metadata"], doc_type="exam"))
    assert len(analyze_exam_topics([hit, hit])) == 1
    plan = client.post(f"/kb/{course}/study-plan", headers=owner, json={"days":30, "hours_per_day":12})
    days = plan.json()["days"]
    assert [item["day"] for item in days] == list(range(1,31))
    from datetime import date, timedelta
    assert all(day["hours"] == 12 and date.fromisoformat(day["date"]) ==
               date.fromisoformat(days[0]["date"]) + timedelta(days=i) for i, day in enumerate(days))
    assert all("notes.pdf" in item["focus"] and item["tasks"] for item in days)
