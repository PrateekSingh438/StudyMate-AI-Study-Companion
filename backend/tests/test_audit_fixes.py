"""Regression tests for the 21 December 2026 audit fixes."""
import json
from datetime import timedelta
from io import BytesIO
from pathlib import Path

import pytest
from fastapi import HTTPException
from PIL import Image

from app.agent.budgets import COMPLEX, SIMPLE, Exhausted
from app.database import SessionLocal
from app.models import ChatRun, Document, Message
from app.rag import byok, store
from app.schemas import ChatRequest
from app.services import chat_runs

from test_agent import events, evidence  # noqa: F401  (the evidence fixture)

pytestmark = pytest.mark.fast


def image_bytes(fmt, size=(600, 450), **options):
    out = BytesIO()
    Image.new("RGB", size, "white").save(out, fmt, **options)
    return out.getvalue()


@pytest.mark.parametrize("ext,fmt", [(".jpg", "JPEG"), (".jpeg", "JPEG"), (".png", "PNG"), (".webp", "WEBP")])
def test_every_advertised_image_type_validates(ext, fmt):
    """Audit 03: JPEG has no is_animated in Pillow 12, so every JPEG upload failed."""
    from app.services.decode import validate
    validate(image_bytes(fmt), ext)


def test_animated_images_are_still_rejected():
    from app.services.decode import validate
    frames = [Image.new("RGB", (64, 64), c) for c in ("red", "blue")]
    out = BytesIO()
    frames[0].save(out, "WEBP", save_all=True, append_images=frames[1:])
    with pytest.raises(ValueError):
        validate(out.getvalue(), ".webp")


def rotated(tmp_path, fmt="JPEG", ext=".jpg"):
    """A 480 x 320 image whose EXIF says: rotate 90 degrees to display (320 x 480)."""
    image = Image.new("RGB", (480, 320), "white")
    exif = image.getexif()
    exif[0x0112] = 6
    path = tmp_path / ("photo" + ext)
    image.save(path, fmt, exif=exif.tobytes())
    return path


def test_phone_photo_preview_is_upright(tmp_path):
    """Audit 11: the preview kept the sensor orientation."""
    from app.services.decode import render
    preview = Image.open(BytesIO(render(rotated(tmp_path), 1, "")))
    assert preview.size == (320, 480)


def test_phone_photo_ocr_input_is_upright(tmp_path, monkeypatch):
    from app.rag import loader
    shapes = []
    monkeypatch.setattr(loader, "_ocr_decoded", lambda array: shapes.append(array.shape) or "text")
    assert loader._ocr_image_file(str(rotated(tmp_path))) == "text"
    assert shapes == [(480, 320, 3)]  # height x width after the EXIF transform


def test_login_accepts_the_registered_spelling(client):
    """Audit 24: registration lowercased the domain, login compared the raw value."""
    body = {"email": "Student@EXAMPLE.ORG", "password": "offline-passphrase"}
    assert client.post("/auth/register", json=body).status_code == 200
    for spelling in ("Student@EXAMPLE.ORG", "Student@example.org"):
        response = client.post("/auth/login", data={"username": spelling, "password": body["password"]})
        assert response.status_code == 200, spelling
    wrong = client.post("/auth/login", data={"username": "not-an-email", "password": body["password"]})
    assert wrong.status_code == 401


def test_filename_spaces_are_stripped(client, owner, course, monkeypatch):
    """Audit 12: a leading space broke the citation check for every chat and quiz."""
    monkeypatch.setattr(store, "embed", lambda texts: [[1.] + [0.] * 383 for _ in texts])
    content = (Path(__file__).parent / "fixtures/DS_notes.pdf").read_bytes()
    response = client.post(f"/kb/{course}/documents", headers=owner,
                           files={"file": ("  Notes.pdf ", content)})
    assert response.status_code == 200, response.text
    with SessionLocal() as db:
        assert db.get(Document, response.json()["id"]).filename == "Notes.pdf"


def test_lease_covers_the_agent_budget(client, owner, course, monkeypatch):
    """Audit 06: the lease expired at 40 s while the agent may run for 50 s."""
    assert chat_runs.turn_seconds(False) == SIMPLE["seconds"]
    assert chat_runs.turn_seconds(True) == COMPLEX["seconds"]
    start = chat_runs.now()
    monkeypatch.setattr(chat_runs, "now", lambda: start)
    turn = chat_runs.admit(1, 0, course, ChatRequest(question="Explain trees"))
    with SessionLocal() as db:
        lease = db.get(ChatRun, turn.run_id).lease_until
    assert lease - start >= timedelta(seconds=SIMPLE["seconds"])
    # Late in the budget, the run is still authorized.
    monkeypatch.setattr(chat_runs, "now", lambda: start + timedelta(seconds=SIMPLE["seconds"] - 1))
    chat_runs.authorize(turn)
    monkeypatch.setattr(chat_runs, "now", lambda: lease)
    with pytest.raises(HTTPException) as expired:
        chat_runs.authorize(turn)
    assert expired.value.status_code == 409


def checked_answer(monkeypatch):
    from app.agent import nodes
    monkeypatch.setattr(nodes, "chat_stream", lambda *a, **kw: iter(["Trees have nodes [S1]"]))
    monkeypatch.setattr(nodes, "self_check", lambda *a, **kw: dict(verdict="pass", unsupported=[]))
    return nodes


def assert_one_saved_answer(result):
    assert result[-1]["type"] == "done", result[-1]
    assert result[-1]["verification"]["verdict"] == "pass"
    assert result[-1]["exam_links"] == []
    with SessionLocal() as db:
        answer = db.query(Message).filter_by(role="assistant").one()
        assert answer.content == "Trees have nodes [S1]"


def test_busy_exam_lookup_keeps_the_checked_answer(client, owner, course, evidence, monkeypatch):  # noqa: F811
    """Audit 07: a busy CPU slot in the optional exam lookup discarded a verified answer."""
    nodes = checked_answer(monkeypatch)
    original = nodes.search

    def busy(turn, budget, task, args):
        if task.id == "exam":
            raise Exhausted("CPU capacity")
        return original(turn, budget, task, args)

    monkeypatch.setattr(nodes, "search", busy)
    assert_one_saved_answer(events(client, owner, course, question="Explain trees"))


def test_slow_exam_lookup_keeps_the_checked_answer(client, owner, course, evidence, monkeypatch):  # noqa: F811
    import time
    from app.agent.budgets import STAGES
    nodes = checked_answer(monkeypatch)
    monkeypatch.setitem(STAGES, "exam", (.05, 0))
    original = nodes.search

    def slow(turn, budget, task, args):
        if task.id == "exam":
            time.sleep(.2)
            return [], []
        return original(turn, budget, task, args)

    monkeypatch.setattr(nodes, "search", slow)
    assert_one_saved_answer(events(client, owner, course, question="Explain trees"))


def test_revoked_run_still_fails_in_the_exam_lookup(client, owner, course, evidence, monkeypatch):  # noqa: F811
    """Authorization failures must still stop the turn."""
    nodes = checked_answer(monkeypatch)
    original = nodes.search

    def revoked(turn, budget, task, args):
        if task.id == "exam":
            raise HTTPException(409, "Run no longer active")
        return original(turn, budget, task, args)

    monkeypatch.setattr(nodes, "search", revoked)
    result = events(client, owner, course, question="Explain trees")
    assert result[-1]["type"] == "error"
    with SessionLocal() as db:
        assert db.query(Message).filter_by(role="assistant").count() == 0


def test_key_topics_recompute_after_a_model_switch(client, owner, course, monkeypatch):
    """Audit 18: the cache ignored the model, so a switch returned the old model's topics."""
    from app.routers import insights
    insights._cached.cache_clear()
    calls = []
    monkeypatch.setattr(insights, "analyze_study_topics", lambda kb: calls.append(byok.active.get()) or [])
    profiles = iter([None, byok.Profile("groq", "k" * 20, "openai/gpt-oss-120b", "openai/gpt-oss-20b"),
                     byok.Profile("groq", "k" * 20, "openai/gpt-oss-120b", "openai/gpt-oss-20b")])
    monkeypatch.setattr(insights.provider_keys, "load", lambda owner_id: next(profiles))
    for _ in range(3):
        assert client.get(f"/kb/{course}/study-insights", headers=owner).status_code == 200
    assert len(calls) == 2  # free tier, then the personal model; the repeat is cached
    assert calls[1].strong == "openai/gpt-oss-120b"


def test_exam_analysis_ignores_a_broken_saved_key(client, owner, course, monkeypatch):
    """Audit 19: exam analysis uses no model, so an unreadable key must not block it."""
    from app.routers import insights
    insights._cached.cache_clear()

    def unreadable(owner_id):
        raise HTTPException(409, "Your saved API key can't be read. Enter it again in Profile.")

    monkeypatch.setattr(insights.provider_keys, "load", unreadable)
    response = client.get(f"/kb/{course}/exam-analysis", headers=owner)
    assert response.status_code == 200, response.text
    assert response.json() == {"has_exams": False, "topics": []}


def test_timestamps_carry_a_utc_offset(client, owner, course):
    """Audit 48: naive UTC read as local time showed dates a day early in India."""
    created = client.get("/kb", headers=owner).json()[0]["created_at"]
    assert created.endswith("+00:00")
    me = client.get("/auth/me", headers=owner).json()["created_at"]
    assert json.dumps(me).strip('"').endswith("+00:00")
