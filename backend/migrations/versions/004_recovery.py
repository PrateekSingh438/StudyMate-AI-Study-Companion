"""Optional, course-gated multi-hop execution and private resume records."""
from alembic import op
import sqlalchemy as sa

revision = "004_recovery"
down_revision = "003_chat_runs"


def upgrade():
    op.add_column("knowledge_bases", sa.Column("multi_hop", sa.Boolean(), nullable=False,
                                               server_default=sa.false()))
    op.add_column("chat_runs", sa.Column("epoch", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("chat_runs", sa.Column("thread_id", sa.String()))
    op.create_table("graph_checkpoints",
                    sa.Column("thread_id", sa.String(), primary_key=True),
                    sa.Column("run_id", sa.String(), sa.ForeignKey("chat_runs.id", ondelete="CASCADE"),
                              nullable=False, unique=True),
                    sa.Column("payload", sa.LargeBinary(), nullable=False),
                    sa.Column("expires", sa.DateTime(), nullable=False, index=True))


def downgrade():
    raise RuntimeError("Disable new admissions and keep resume readers")
