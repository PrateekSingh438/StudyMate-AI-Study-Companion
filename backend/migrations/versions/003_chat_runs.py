"""Reserve one active turn per conversation without rewriting existing messages."""
from alembic import op
import sqlalchemy as sa

revision = "003_chat_runs"
down_revision = "002_evidence"


def upgrade():
    op.add_column("knowledge_bases", sa.Column("graph_enabled", sa.Boolean(), nullable=False,
                                               server_default=sa.false()))
    op.create_index("uq_conversation_course", "conversations", ["id", "kb_id"], unique=True)
    op.create_table(
        "chat_runs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kb_id", sa.Integer(), nullable=False),
        sa.Column("conversation_id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(), nullable=False),
        sa.Column("digest", sa.String(), nullable=False),
        sa.Column("expected_latest", sa.Integer()),
        sa.Column("target_id", sa.Integer()),
        sa.Column("graph", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("lease_until", sa.DateTime(), nullable=False),
        sa.Column("route", sa.String()),
        sa.Column("usage", sa.Text()),
        sa.UniqueConstraint("owner_id", "request_id"),
        sa.ForeignKeyConstraint(["conversation_id", "kb_id"], ["conversations.id", "conversations.kb_id"],
                                ondelete="CASCADE"),
        sa.CheckConstraint("status IN ('active','completed','failed','cancelled','expired')"),
    )
    active = sa.text("status='active'")
    op.create_index("uq_active_chat", "chat_runs", ["conversation_id"], unique=True,
                    sqlite_where=active, postgresql_where=active)


def downgrade():
    raise RuntimeError("Disable graph dispatch and retain the run ledger")
