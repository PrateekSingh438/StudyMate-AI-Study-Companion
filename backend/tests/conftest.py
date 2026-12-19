"""All application imports below use synthetic settings and an isolated database."""
import os
import secrets
import socket

import pytest

os.environ.update(
    STUDYMATE_ENV_FILE="",
    DATABASE_URL="sqlite://",
    STORAGE_BACKEND="postgres", QUEUE_BACKEND="inline", AZURITE="false",
    TELEMETRY="false", AUTO_MIGRATE="true", WARM_MODELS="false",
    SUSPENDED="false", COMBINED_HOURS="0", TERM_SPEND_USD="0", FORECAST_USD="0",
    SECRET_KEY=secrets.token_hex(32),
    GROQ_API_KEY="",
    LLM_PROVIDER="groq",
    OPENROUTER_API_KEY="",
    GROQ_MODEL="openai/gpt-oss-20b",
    HF_HUB_OFFLINE="1",
    SELF_CHECK="true",
    GOOGLE_CLIENT_ID="",
    GOOGLE_CLIENT_SECRET="",
    FRONTEND_URL="http://localhost:3000",
    CORS_ORIGINS="http://localhost:3000",
)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    original = socket.socket.connect

    def blocked(sock, address):
        if isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1"):
            return original(sock, address)
        pytest.fail("Unexpected network connection")

    monkeypatch.setattr(socket.socket, "connect", blocked)


@pytest.fixture(scope="session")
def migrated_schema(tmp_path_factory):
    """Migrate once, then give every TestClient its own empty, file-backed DB."""
    from sqlalchemy import create_engine, event
    from app import database

    path = tmp_path_factory.mktemp("schema") / "empty.db"
    engine = create_engine("sqlite:///" + path.as_posix())
    event.listen(engine, "connect", database.sqlite_foreign_keys)
    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(database, "engine", engine)
            database.init_db()
    finally:
        engine.dispose()
    return path.read_bytes()


@pytest.fixture
def client(tmp_path, monkeypatch, migrated_schema):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from app import auth, database, main
    # Synthetic accounts still exercise real bcrypt, with a test-only work factor.
    monkeypatch.setattr(auth, "pwd", auth.pwd.copy(bcrypt__rounds=4))
    from app.config import settings
    from app.ratelimit import limiter

    path = tmp_path / "test.db"
    path.write_bytes(migrated_schema)
    engine = create_engine("sqlite:///" + path.as_posix(),
                           connect_args={"check_same_thread": False})
    from sqlalchemy import event
    event.listen(engine, "connect", database.sqlite_foreign_keys)
    monkeypatch.setattr(database, "engine", engine)
    database.SessionLocal.configure(bind=engine)
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))
    monkeypatch.setattr(main, "_maintenance", lambda stop: None)
    limiter.reset()
    try:
        with TestClient(main.app) as test_client:
            yield test_client
    finally:
        engine.dispose()
        database.SessionLocal.configure(bind=None)


@pytest.fixture
def owner(client):
    result = client.post("/auth/register", json={"email": "owner@example.org",
                                                  "password": "offline-passphrase"})
    assert result.status_code == 200
    return {"Authorization": "Bearer " + result.json()["access_token"]}


@pytest.fixture
def course(client, owner):
    return client.post("/kb", headers=owner, json={"name": "Algorithms"}).json()["id"]


@pytest.fixture(autouse=True)
def synthetic_windows(monkeypatch):
    from app.rag import chunker

    class CharacterTokenizer:
        def encode(self, text, add_special_tokens=True, verbose=False):
            return range(len(text) + 2 * add_special_tokens)

        def num_special_tokens_to_add(self, pair):
            return 3

    monkeypatch.setattr(chunker, "tokenizers", lambda: (CharacterTokenizer(), CharacterTokenizer()))
