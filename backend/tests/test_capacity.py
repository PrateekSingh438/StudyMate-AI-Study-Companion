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
