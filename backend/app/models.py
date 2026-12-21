"""SQLAlchemy ORM models. One user -> many knowledge bases -> many documents
and conversations. Conversations hold messages. Citations are stored as JSON.

Vectors live in the `chunks` table (pgvector) and uploaded files in
`document_files`, both in Postgres — so retrieval and the PDF preview survive a
container rebuild instead of being lost on the Space's ephemeral disk."""
from datetime import datetime
from uuid import uuid4
from sqlalchemy import Boolean, CheckConstraint, ForeignKeyConstraint, Index, UniqueConstraint, false, text
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text, LargeBinary
from sqlalchemy.orm import relationship, declarative_base
from pgvector.sqlalchemy import Vector

Base = declarative_base()

# Embedding dimension of BAAI/bge-small-en-v1.5.
EMBED_DIM = 384


class User(Base):
    __tablename__ = "users"
    storage_id = Column(String, unique=True, default=lambda: uuid4().hex)
    id = Column(Integer, primary_key=True)
    session_version = Column(Integer, nullable=False, server_default="0")
    google_sub = Column(String, unique=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)  # random/unusable for OAuth users
    name = Column(String, nullable=True)              # display name (profile / Google)
    institution = Column(String, nullable=True)       # user-editable profile field
    picture = Column(String, nullable=True)           # avatar URL (from Google)
    # Personal model provider. NULL means the shared free tier.
    llm_provider = Column(String, nullable=True)
    llm_strong = Column(String, nullable=True)        # writes and revises answers
    llm_fast = Column(String, nullable=True)          # rewrites queries and checks answers
    created_at = Column(DateTime, default=datetime.utcnow)
    knowledge_bases = relationship("KnowledgeBase", back_populates="owner",
                                   cascade="all, delete-orphan")


class ProviderKey(Base):
    """A user's API key for one provider, sealed with AES-GCM (services/provider_keys.py)."""
    __tablename__ = "provider_keys"
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    provider = Column(String, primary_key=True)
    key_version = Column(Integer, nullable=False)
    ciphertext = Column(LargeBinary, nullable=False)
    hint = Column(String(4), nullable=False)          # last four characters, for display
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class KnowledgeBase(Base):
    __tablename__ = "knowledge_bases"
    storage_id = Column(String, unique=True, default=lambda: uuid4().hex)
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)            # e.g. "Data Structures"
    # Unused since the multi-hop planner was removed. Kept until a migration drops them.
    multi_hop = Column(Boolean, nullable=False, server_default=false())
    graph_enabled = Column(Boolean, nullable=False, server_default=false())
    owner_id = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, default=datetime.utcnow)
    owner = relationship("User", back_populates="knowledge_bases")
    documents = relationship("Document", back_populates="kb",
                             cascade="all, delete-orphan")
    conversations = relationship("Conversation", back_populates="kb",
                                 cascade="all, delete-orphan")


class Document(Base):
    __tablename__ = "documents"
    id = Column(Integer, primary_key=True)
    __table_args__ = (UniqueConstraint("id", "kb_id"),)
    object_key = Column(String, unique=True)
    location = Column(String)
    sha256 = Column(String)
    size_bytes = Column(Integer)
    etag = Column(String)
    content_type = Column(String)
    upload_digest = Column(String, unique=True)
    active_index = Column(Integer, nullable=False, server_default="1")
    source_version = Column(String, default=lambda: uuid4().hex)
    generation = Column(String, default=lambda: uuid4().hex)
    claim = Column(String)
    lease_until = Column(DateTime)
    attempts = Column(Integer, nullable=False, server_default="0")
    skipped_pages = Column(Integer, nullable=False, server_default="0")
    filename = Column(String, nullable=False)
    doc_type = Column(String, default="notes")       # "notes" | "exam"
    status = Column(String, default="processing")    # processing | ready | failed
    error = Column(String, nullable=True)            # human-readable reason when failed
    num_chunks = Column(Integer, default=0)
    kb_id = Column(Integer, ForeignKey("knowledge_bases.id"))
    created_at = Column(DateTime, default=datetime.utcnow)
    kb = relationship("KnowledgeBase", back_populates="documents")


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (UniqueConstraint("id", "kb_id"),)
    id = Column(Integer, primary_key=True)
    title = Column(String, default="New chat")
    kb_id = Column(Integer, ForeignKey("knowledge_bases.id"))
    created_at = Column(DateTime, default=datetime.utcnow)
    kb = relationship("KnowledgeBase", back_populates="conversations")
    messages = relationship("Message", back_populates="conversation",
                            cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"))
    run_id = Column(String, unique=True)
    role = Column(String)                            # "user" | "assistant"
    content = Column(Text)
    citations = Column(Text, default="[]")           # JSON string
    evidence = Column(Text)
    verification = Column(Text, nullable=True)       # self-check verdict, JSON string
    created_at = Column(DateTime, default=datetime.utcnow)
    conversation = relationship("Conversation", back_populates="messages")


class QuizAttempt(Base):
    """One completed quiz, recorded for progress stats (scores, streaks, weak topics)."""
    __tablename__ = "quiz_attempts"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    kb_id = Column(Integer, ForeignKey("knowledge_bases.id"))
    topic = Column(String)
    score = Column(Integer)
    total = Column(Integer)
    created_at = Column(DateTime, default=datetime.utcnow)


class SiteStat(Base):
    """Single-row, site-wide counters (e.g. total visits) shown as social proof on
    the landing page and the profile's community card."""
    __tablename__ = "site_stats"
    id = Column(Integer, primary_key=True)
    visits = Column(Integer, default=0)


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        ForeignKeyConstraint(["doc_id", "kb_id"], ["documents.id", "documents.kb_id"]),
        UniqueConstraint("doc_id", "index_version", "chunk_index"),
    )
    id = Column(Integer, primary_key=True)
    index_version = Column(Integer, nullable=False, server_default="1")
    chunk_uid = Column(String, index=True)
    kb_id = Column(Integer, index=True, nullable=False)
    doc_id = Column(Integer, index=True, nullable=False)
    text = Column(Text)
    source_file = Column(String)
    doc_type = Column(String)
    page = Column(Integer)
    chunk_index = Column(Integer, nullable=False)
    embedding = Column(Vector(EMBED_DIM))


class DocumentFile(Base):
    """The raw bytes of an uploaded file, kept in Postgres so the PDF page preview
    (and re-ingestion) still works after the ephemeral disk is wiped. One row per
    document. For production scale this would move to object storage (S3/R2)."""
    __tablename__ = "document_files"
    __table_args__ = (
        ForeignKeyConstraint(["doc_id", "kb_id"], ["documents.id", "documents.kb_id"]),
    )
    doc_id = Column(Integer, primary_key=True, nullable=False)
    kb_id = Column(Integer, index=True, nullable=False)
    content = Column(LargeBinary)


class Grant(Base):
    __tablename__ = "oauth_grants"
    digest = Column(String, primary_key=True)
    challenge = Column(String, nullable=False)
    expires = Column(DateTime, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"))
    version = Column(Integer)


class Budget(Base):
    __tablename__ = "budgets"
    key = Column(String, primary_key=True)
    window = Column(Integer, nullable=False)
    used = Column(Integer, nullable=False)


class Outbox(Base):
    __tablename__ = "outbox"
    id = Column(String, primary_key=True)
    doc_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), unique=True, nullable=False)
    owner = Column(String, nullable=False)
    source = Column(String, nullable=False)
    generation = Column(String)
    sequence = Column(Integer, nullable=False)
    available = Column(DateTime, nullable=False, index=True)
    sent = Column(DateTime)
    quarantine = Column(String)


class ObjectWork(Base):
    __tablename__ = "object_work"
    key = Column(String, primary_key=True)
    location = Column(String, nullable=False)
    due = Column(DateTime, nullable=False, index=True)
    size = Column(Integer, nullable=False)
    digest = Column(String, unique=True)
    fingerprint = Column(String)


class Tombstone(Base):
    __tablename__ = "tombstones"
    token = Column(String, primary_key=True)
    deleted = Column(DateTime, nullable=False, default=datetime.utcnow)


class FileCleanup(Base):
    __tablename__ = "file_cleanup"
    id = Column(Integer, primary_key=True)
    kb_id = Column(Integer, nullable=False)
    doc_id = Column(Integer, nullable=False)
    filename = Column(String, nullable=False)


class ChatRun(Base):
    __tablename__ = "chat_runs"
    __table_args__ = (
        UniqueConstraint("owner_id", "request_id"),
        ForeignKeyConstraint(["conversation_id", "kb_id"], ["conversations.id", "conversations.kb_id"],
                             ondelete="CASCADE"),
        CheckConstraint("status IN ('active','completed','failed','cancelled','expired')"),
        Index("uq_active_chat", "conversation_id", unique=True,
              sqlite_where=text("status='active'"), postgresql_where=text("status='active'")),
    )
    id = Column(String, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kb_id = Column(Integer, nullable=False)
    conversation_id = Column(Integer, nullable=False)
    request_id = Column(String, nullable=False)
    digest = Column(String, nullable=False)
    epoch = Column(Integer, nullable=False, server_default="0")
    thread_id = Column(String)
    expected_latest = Column(Integer)
    target_id = Column(Integer)
    graph = Column(Boolean, nullable=False)
    status = Column(String, nullable=False)
    lease_until = Column(DateTime, nullable=False)
    route = Column(String)
    usage = Column(Text)
