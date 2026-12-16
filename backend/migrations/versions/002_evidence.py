"""Keep the Phase 1 index available when publishing token-safe chunks."""
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "002_evidence"
down_revision = "001_stabilize"


def upgrade():
    op.add_column("messages", sa.Column("evidence", sa.Text()))
    op.add_column("documents", sa.Column("source_version", sa.String()))
    db = op.get_bind()
    for doc_id in db.scalars(sa.text("SELECT id FROM documents")).all():
        db.execute(sa.text("UPDATE documents SET source_version=:version WHERE id=:id"),
                   {"version": uuid4().hex, "id": doc_id})
    for table, name in [("documents", "active_index"), ("chunks", "index_version")]:
        op.add_column(table, sa.Column(name, sa.Integer(), nullable=False, server_default="1"))
    op.create_index("uq_chunk_version", "chunks", ["doc_id", "index_version", "chunk_index"], unique=True)
    op.drop_index("uq_chunk", table_name="chunks")


def downgrade():
    raise RuntimeError("Switch active_index back to 1 where retained or restore a Phase 1 backup")
