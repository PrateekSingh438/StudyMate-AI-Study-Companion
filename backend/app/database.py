"""Database engine, session factory, and helpers.

Exposes `engine`, `SessionLocal` (request/worker sessions), `init_db` (create
tables on startup), and `get_db` (FastAPI dependency yielding a scoped session).

The engine adapts to the DATABASE_URL scheme: SQLite needs check_same_thread=False
because FastAPI serves requests from a threadpool; Postgres needs no special args.
"""
from pathlib import Path
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from .config import settings
connect_args = (
    {"check_same_thread": False}
    if settings.database_url.startswith("sqlite")
    else {'connect_timeout': 2}
)

pool_options = ({} if settings.database_url.startswith("sqlite") else
                dict(pool_size=3 if settings.process_role == 'api' else 1,
                     max_overflow=1 if settings.process_role == 'api' else 0, pool_timeout=2, pool_pre_ping=True))
engine = create_engine(settings.database_url, connect_args=connect_args, hide_parameters=True, **pool_options)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def sqlite_foreign_keys(connection, _):
    connection.execute("PRAGMA foreign_keys=ON")


if engine.dialect.name == "sqlite":
    event.listen(engine, "connect", sqlite_foreign_keys)


def is_postgres():
    return engine.dialect.name == "postgresql"


def init_db():
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "migrations"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
