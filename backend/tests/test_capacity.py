import asyncio
import pytest

pytestmark = pytest.mark.jobs


def test_readiness(client):
    for path in ("/health", "/startup", "/ready"):
        assert client.get(path).status_code == 200


def test_admission_bounds():
    from app.runtime import Admission
    async def exercise():
        active = peak = 0
        release = asyncio.Event()
        refused = []

        async def serve(*args):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await release.wait()
            active -= 1

        async def record(msg):
            if msg.get("status") == 429:
                refused.append(True)

        gate = Admission(serve)
        tasks = [asyncio.create_task(gate(dict(type="http", method="POST", path="/chat/1"),
                                          None, record)) for _ in range(8)]
        for _ in range(8):
            await asyncio.sleep(0)
        release.set()
        await asyncio.gather(*tasks)
        assert peak == 2 and len(refused) == 2
    asyncio.run(exercise())


def test_idle_probes_share_one_database_query(client):
    from sqlalchemy import event
    from app import database
    from app.config import settings
    from app.main import _maintenance
    from unittest.mock import Mock, patch
    queries = []

    @event.listens_for(database.engine, "before_cursor_execute")
    def record(*args):
        queries.append(1)

    for _ in range(20):
        assert client.get("/health").is_success
        assert client.get("/startup").is_success
        assert client.get("/ready").is_success
    assert len(queries) == 1
    stop = Mock()
    with patch.object(settings, "queue_backend", "azure"):
        _maintenance(stop)
    stop.wait.assert_not_called()
    assert len(queries) == 1
