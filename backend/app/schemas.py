"""Pydantic request/response models — the API's typed contract, kept separate
from the ORM models. Phase 1 covers auth; later phases extend this file."""
from datetime import UTC, datetime
from typing import Annotated, Literal
from pydantic import (BaseModel, EmailStr, ConfigDict, Field, PlainSerializer, SecretStr,
                      model_validator)



def _utc(value: datetime) -> str:
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).isoformat()


# The database stores naive UTC. Send an explicit offset, or a browser in India
# reads 23:30 UTC as the same calendar day and shows dates a day early.
UTCDatetime = Annotated[datetime, PlainSerializer(_utc, return_type=str, when_used="json")]


# ---- Auth ----
class UserCreate(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: int
    email: EmailStr
    name: str | None = None
    institution: str | None = None
    picture: str | None = None
    created_at: UTCDatetime
    model_config = ConfigDict(from_attributes=True)


class ProfileUpdate(BaseModel):
    name: str | None = None
    institution: str | None = None
    picture: str | None = None


class ChangePassword(BaseModel):
    current_password: str
    new_password: str


# ---- Progress / stats ----
class Badge(BaseModel):
    name: str
    emoji: str
    description: str


class WeakTopic(BaseModel):
    topic: str
    avg_pct: int
    attempts: int


class RecentItem(BaseModel):
    kind: str  # "chat" | "quiz"
    title: str
    kb_id: int | None = None
    created_at: UTCDatetime


class StatsResponse(BaseModel):
    questions_asked: int
    documents_uploaded: int
    quizzes_taken: int
    highest_score_pct: int
    current_streak: int
    longest_streak: int
    member_since: UTCDatetime
    badges: list[Badge]
    weak_topics: list[WeakTopic]
    recent: list[RecentItem]


class QuizAttemptCreate(BaseModel):
    kb_id: int
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    topic: str = Field(min_length=1, max_length=500)
    score: int = Field(ge=0)
    total: int = Field(ge=1, le=15)

    @model_validator(mode="after")
    def valid_score(self):
        if self.score > self.total:
            raise ValueError("Score exceeds the question count")
        return self


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


# ---- Knowledge bases ----
class KBCreate(BaseModel):
    name: str


class KBOut(BaseModel):
    id: int
    name: str
    created_at: UTCDatetime
    model_config = ConfigDict(from_attributes=True)


# ---- Documents ----
class DocumentOut(BaseModel):
    id: int
    filename: str
    doc_type: str
    status: str
    error: str | None = None
    num_chunks: int
    skipped_pages: int
    attempts: int = 0
    size_bytes: int | None = None
    created_at: UTCDatetime
    model_config = ConfigDict(from_attributes=True)


# ---- Chat / conversations ----
class ChatRequest(BaseModel):
    stream_version: int = Field(default=1, ge=1, le=2)
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: int | None = Field(None, gt=0)
    regenerate: bool = False
    target_id: int | None = Field(None, gt=0)
    run_id: str | None = Field(None, pattern=r"^[A-Za-z0-9_-]{16,64}$")
    request_id: str | None = Field(None, pattern=r"^[A-Za-z0-9_-]{16,64}$")
    model: str | None = None


class ConversationUpdate(BaseModel):
    title: str


class ConversationOut(BaseModel):
    id: int
    title: str
    created_at: UTCDatetime
    model_config = ConfigDict(from_attributes=True)


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    citations: list = []
    exam_links: list = []
    verification: dict | None = None
    created_at: UTCDatetime


class ConversationDetail(BaseModel):
    id: int
    title: str
    created_at: UTCDatetime
    messages: list[MessageOut]


# ---- Practice questions ----
class PracticeRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    topic: str = Field(min_length=1, max_length=500)
    n: int = Field(5, ge=1, le=20)


class PracticeResponse(BaseModel):
    questions: str


# ---- Quiz ----
class QuizRequest(PracticeRequest):
    n: int = Field(5, ge=1, le=15)


class QuizQuestion(BaseModel):
    question: str
    options: list[str]
    answer_index: int
    explanation: str = ""


class QuizResponse(BaseModel):
    questions: list[QuizQuestion]


# ---- Exam analysis ----
class ExamTopic(BaseModel):
    topic: str
    count: int
    example: str = ""


class ExamAnalysisResponse(BaseModel):
    has_exams: bool
    topics: list[ExamTopic]


# ---- Study (cross-document) topic insights ----
class StudyTopic(BaseModel):
    topic: str
    exam_frequency: int
    in_notes: bool
    importance: str  # high | medium | low
    example: str = ""


class StudyInsightsResponse(BaseModel):
    has_docs: bool
    topics: list[StudyTopic]


# ---- Study plan ----
class StudyPlanRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    days: int = Field(7, ge=1, le=30)
    hours_per_day: int = Field(2, ge=1, le=12)


class StudyPlanDay(BaseModel):
    day: int = Field(ge=1, le=30)
    date: str
    hours: int = Field(ge=1, le=12)
    focus: str
    topics: list[str] = []
    tasks: list[str] = []


class StudyPlanResponse(BaseModel):
    has_docs: bool
    overview: str = ""
    days: list[StudyPlanDay] = []


# ---- Personal model provider ----
class ProviderModelOut(BaseModel):
    id: str
    label: str


class ProviderOut(BaseModel):
    id: str
    label: str
    description: str
    key_url: str
    strong: str
    fast: str
    models: list[ProviderModelOut]


class ProviderSettingsOut(BaseModel):
    enabled: bool
    provider: str
    strong: str | None
    fast: str | None
    keys: dict[str, str]          # provider -> last four characters, never the key
    providers: list[ProviderOut]


class ProviderSettingsIn(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    provider: Literal["free", "groq", "gemini"]
    strong: str | None = Field(None, max_length=100)
    fast: str | None = Field(None, max_length=100)
    key: SecretStr | None = Field(None, min_length=16, max_length=300)
