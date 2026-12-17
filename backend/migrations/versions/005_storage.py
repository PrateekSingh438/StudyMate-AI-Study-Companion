"""Additive original metadata, upload reservations and opaque deletion receipts."""
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "005_storage"
down_revision = "004_recovery"


def upgrade():
    conn = op.get_bind()
    for table in ("users", "knowledge_bases"):
        op.add_column(table, sa.Column("storage_id", sa.String()))
        for row in conn.execute(sa.text(f"SELECT id FROM {table}")):
            conn.execute(sa.text(f"UPDATE {table} SET storage_id=:uid WHERE id=:id"),
                         dict(uid=uuid4().hex, id=row.id))
        op.create_index(f"uq_{table}_storage", table, ["storage_id"], unique=True)
    for key in ("object_key", "location", "sha256", "etag", "content_type", "upload_digest"):
        op.add_column("documents", sa.Column(key, sa.String()))
    op.add_column("documents", sa.Column("size_bytes", sa.Integer()))
    op.create_index("uq_document_object", "documents", ["object_key"], unique=True)
    op.create_index("uq_upload_digest", "documents", ["upload_digest"], unique=True)
    op.create_table("object_work",
                    sa.Column("key", sa.String(), primary_key=True),
                    sa.Column("location", sa.String(), nullable=False),
                    sa.Column("size", sa.Integer(), nullable=False),
                    sa.Column("due", sa.DateTime(), nullable=False, index=True),
                    sa.Column("digest", sa.String(), unique=True),
                    sa.Column("fingerprint", sa.String()))
    op.create_table("tombstones", sa.Column("token", sa.String(), primary_key=True),
                    sa.Column("deleted", sa.DateTime(), nullable=False))


def downgrade():
    raise RuntimeError("Keep verified original metadata for rollback")
