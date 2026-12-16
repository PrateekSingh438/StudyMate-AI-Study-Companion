"""Use the caller's transaction at startup or the configured engine for the CLI."""
from alembic import context
from sqlalchemy import text

from app.database import engine
from app.models import Base


def migrate(connection):
    if connection.dialect.name == "postgresql":
        connection.execute(text("SELECT pg_advisory_xact_lock(180881237)"))
    context.configure(connection=connection, target_metadata=Base.metadata)
    context.run_migrations()


if "connection" in context.config.attributes:
    migrate(context.config.attributes["connection"])
else:
    with engine.begin() as conn:
        migrate(conn)
