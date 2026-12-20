"""Personal provider keys and the per-user provider and model choice."""
from alembic import op
import sqlalchemy as sa

revision = "007_provider_keys"
down_revision = "006_outbox"


def upgrade():
    # Plain ADD COLUMN: a batch rebuild of users would cascade through its foreign keys on SQLite.
    for name in ("llm_provider", "llm_strong", "llm_fast"):
        op.add_column("users", sa.Column(name, sa.String()))
    op.create_table("provider_keys",
                    sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"),
                              primary_key=True),
                    sa.Column("provider", sa.String(), primary_key=True),
                    sa.Column("key_version", sa.Integer(), nullable=False),
                    sa.Column("ciphertext", sa.LargeBinary(), nullable=False),
                    sa.Column("hint", sa.String(4), nullable=False),
                    sa.Column("created_at", sa.DateTime(), nullable=False))


def downgrade():
    op.drop_table("provider_keys")
    for name in ("llm_fast", "llm_strong", "llm_provider"):
        op.drop_column("users", name)
