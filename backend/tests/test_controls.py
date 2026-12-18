import pytest
from fastapi import HTTPException

from app.config import settings
from app.database import SessionLocal
from test_storage import local, send

pytestmark = pytest.mark.jobs


def test_shared_transfer_quota(client, owner, local, monkeypatch):
    from app.cost import transfer
    monkeypatch.setattr(settings, "monthly_transfer_kib", 2)
    with SessionLocal.begin() as db:
        transfer(db, 1025)
    with pytest.raises(HTTPException):
        with SessionLocal.begin() as db:
            transfer(db, 1)
    assert send(client, local, owner).status_code == 429


def test_cost_caps(monkeypatch):
    from app.cost import estimate, allowed
    assert estimate(8, storage_gb=1, egress_gb=1) == pytest.approx(1.929045)
    assert estimate(20) == pytest.approx(4.929045)
    assert estimate(35) == pytest.approx(8.169045)
    assert estimate(35, grants=True) == pytest.approx(2.277045)
    assert estimate(20, logs_gb=1) - estimate(20) == pytest.approx(4.03)
    monkeypatch.setattr(settings, "combined_hours", 20)
    assert not allowed("ingest")
    monkeypatch.setattr(settings, "verified_grants", True)
    for hours, kind in [(40, "demo"), (45, "ingest"), (45, "provider"), (47, "api")]:
        monkeypatch.setattr(settings, "combined_hours", hours)
        assert not allowed(kind)


def test_storage_tenant_and_session(client, owner, local, monkeypatch):
    from app.storage import Objects
    upload = Objects.put

    def revoke(*args):
        etag = upload(*args)
        assert client.post("/auth/logout", headers=owner).is_success
        return etag

    with monkeypatch.context() as patch:
        patch.setattr(Objects, "put", revoke)
        assert send(client, local, owner).status_code == 401
    token = client.post("/auth/login", data=dict(username="owner@example.org",
                        password="offline-passphrase")).json()["access_token"]
    auth = {"Authorization": "Bearer "+token}
    assert send(client, local, auth).is_success
    other = client.post("/auth/register", json=dict(email="other@example.org",
                        password="different-passphrase")).json()["access_token"]
    for verb, path in (("GET", "/download"), ("POST", "/page/1"), ("POST", "/retry"), ("DELETE", "")):
        result = client.request(verb, local+"/1"+path, headers={"Authorization": "Bearer "+other})
        assert result.status_code == 404
