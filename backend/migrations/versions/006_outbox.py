"""One current notification per document. Existing jobs are adopted by repair."""
from alembic import op
import sqlalchemy as sa

revision = "006_outbox"
down_revision = "005_storage"


def upgrade():
    op.create_table("outbox",
                    sa.Column("id", sa.String(), primary_key=True),
                    sa.Column("doc_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="CASCADE"),
                              nullable=False, unique=True),
                    sa.Column("owner", sa.String(), nullable=False),
                    sa.Column("source", sa.String(), nullable=False),
                    sa.Column("generation", sa.String()),
                    sa.Column("sequence", sa.Integer(), nullable=False),
                    sa.Column("available", sa.DateTime(), nullable=False, index=True),
                    sa.Column("sent", sa.DateTime()),
                    sa.Column("quarantine", sa.String()))


def downgrade():
    raise RuntimeError("Drain jobs and keep the outbox")
