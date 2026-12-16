"""Adopt unversioned StudyMate databases. Refuse conflicting rows without deleting them."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import Column, DateTime, ForeignKey, Integer, LargeBinary, String, Text
from pgvector.sqlalchemy import Vector

revision = "001_stabilize"
down_revision = None


def baseline(connection):
    # Frozen pre-Alembic schema. Future ORM changes must not affect upgrades.
    meta = sa.MetaData()
    sa.Table("users", meta,
             Column("id", Integer, primary_key=True),
             Column("email", String, unique=True, index=True, nullable=False),
             Column("hashed_password", String, nullable=False),
             Column("name", String, nullable=True),
             Column("institution", String, nullable=True),
             Column("picture", String, nullable=True),
             Column("created_at", DateTime),
             )
    sa.Table("knowledge_bases", meta,
             Column("id", Integer, primary_key=True),
             Column("name", String, nullable=False),
             Column("owner_id", Integer, ForeignKey("users.id")),
             Column("created_at", DateTime),
             )
    sa.Table("documents", meta,
             Column("id", Integer, primary_key=True),
             Column("filename", String, nullable=False),
             Column("doc_type", String),
             Column("status", String),
             Column("error", String, nullable=True),
             Column("num_chunks", Integer),
             Column("kb_id", Integer, ForeignKey("knowledge_bases.id")),
             Column("created_at", DateTime),
             )
    sa.Table("conversations", meta,
             Column("id", Integer, primary_key=True),
             Column("title", String),
             Column("kb_id", Integer, ForeignKey("knowledge_bases.id")),
             Column("created_at", DateTime),
             )
    sa.Table("messages", meta,
             Column("id", Integer, primary_key=True),
             Column("conversation_id", Integer, ForeignKey("conversations.id")),
             Column("role", String),
             Column("content", Text),
             Column("citations", Text),
             Column("verification", Text, nullable=True),
             Column("created_at", DateTime),
             )
    sa.Table("quiz_attempts", meta,
             Column("id", Integer, primary_key=True),
             Column("user_id", Integer, ForeignKey("users.id"), index=True),
             Column("kb_id", Integer, ForeignKey("knowledge_bases.id")),
             Column("topic", String),
             Column("score", Integer),
             Column("total", Integer),
             Column("created_at", DateTime),
             )
    sa.Table("site_stats", meta,
             Column("id", Integer, primary_key=True),
             Column("visits", Integer),
             )
    sa.Table("chunks", meta,
             Column("id", Integer, primary_key=True),
             Column("chunk_uid", String, index=True),
             Column("kb_id", Integer, index=True),
             Column("doc_id", Integer, index=True),
             Column("text", Text),
             Column("source_file", String),
             Column("doc_type", String),
             Column("page", Integer),
             Column("chunk_index", Integer),
             Column("embedding", Vector(384)),
             )
    sa.Table("document_files", meta,
             Column("doc_id", Integer, primary_key=True),
             Column("kb_id", Integer, index=True),
             Column("content", LargeBinary),
             )
    meta.create_all(connection)


def upgrade():
    db = op.get_bind()
    postgres = db.dialect.name == "postgresql"
    if postgres:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    baseline(db)
    for table in ("chunks", "document_files"):
        orphan = db.scalar(sa.text(
            f"SELECT 1 FROM {table} t LEFT JOIN documents d "
            "ON d.id=t.doc_id AND d.kb_id=t.kb_id WHERE d.id IS NULL LIMIT 1"))
        if orphan:
            raise RuntimeError(f"Resolve orphan or mismatched rows in {table} before migration")
    if db.scalar(sa.text("SELECT 1 FROM chunks GROUP BY doc_id, chunk_index HAVING count(*)>1 LIMIT 1")):
        raise RuntimeError("Resolve duplicate document chunks before migration")

    def counter(name):
        return Column(name, Integer, nullable=False, server_default="0")

    for table, fields in {
        "users": [Column("name", String), Column("institution", String), Column("picture", String),
                  Column("google_sub", String), counter("session_version")],
        "messages": [Column("verification", String), Column("run_id", String)],
        "documents": [Column("error", String), Column("generation", String), Column("claim", String),
                      Column("lease_until", DateTime), counter("attempts"), counter("skipped_pages")],
    }.items():
        existing = {c["name"] for c in sa.inspect(db).get_columns(table)}
        for column in fields:
            if column.name not in existing:
                op.add_column(table, column)
    op.create_index("uq_identity", "users", ["google_sub"], unique=True)
    op.create_index("uq_run", "messages", ["run_id"], unique=True)
    op.create_index("uq_document_course", "documents", ["id", "kb_id"], unique=True)
    op.create_index("ix_pending", "documents", ["status", "lease_until"])
    op.create_index("uq_chunk", "chunks", ["doc_id", "chunk_index"], unique=True)
    for table in ("chunks", "document_files"):
        overrides = [Column("embedding", Vector(384))] if table == "chunks" else []
        with op.batch_alter_table(table, reflect_args=overrides) as batch:
            for name in ("doc_id", "kb_id"):
                batch.alter_column(name, existing_type=Integer(), nullable=False)
            if table == "chunks":
                batch.alter_column("chunk_index", existing_type=Integer(), nullable=False)
            batch.create_foreign_key(f"fk_{table}_document", "documents",
                                     ["doc_id", "kb_id"], ["id", "kb_id"])
    op.create_table("oauth_grants", Column("digest", String, primary_key=True),
                    Column("challenge", String, nullable=False), Column("expires", DateTime, nullable=False),
                    Column("user_id", Integer, ForeignKey("users.id")), Column("version", Integer))
    op.create_table("budgets", Column("key", String, primary_key=True),
                    Column("window", Integer, nullable=False), Column("used", Integer, nullable=False))
    op.create_table("file_cleanup", Column("id", Integer, primary_key=True),
                    Column("kb_id", Integer, nullable=False), Column("doc_id", Integer, nullable=False),
                    Column("filename", String, nullable=False))
    if postgres:
        op.execute("CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw "
                   "ON chunks USING hnsw (embedding vector_cosine_ops)")
        op.execute("CREATE INDEX IF NOT EXISTS chunks_text_fts "
                   "ON chunks USING gin (to_tsvector('english', text))")


def downgrade():
    raise RuntimeError("Keep additive data or restore the pre-upgrade backup")
