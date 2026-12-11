import asyncio
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import email_service
from app.analytics import fetch_youtube_metrics
from app.auth import require_user
from app.database import get_db
from app.main import app, settings
from app.models import (
    Base,
    OAuthCredential,
    PlatformAccount,
    PublishingJob,
    User,
)
from app.token_vault import TokenVault


def _setup_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'platform.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as session:
            yield session

    key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "token_encryption_key", key)
    app.dependency_overrides[get_db] = override_db

    with Session(engine) as session:
        user = User(
            id=uuid4(),
            email="platform-owner@example.com",
            display_name="Platform Owner",
            password_hash="test",
            is_active=True,
        )
        account = PlatformAccount(
            id=uuid4(),
            user_id=user.id,
            platform="youtube",
            external_account_id="channel-1",
            display_name="Channel",
            status="authorized",
            authorized_scopes=["https://www.googleapis.com/auth/youtube.upload"],
        )
        job = PublishingJob(
            id=uuid4(),
            user_id=user.id,
            platform_account_id=account.id,
            platform="youtube",
            status="succeeded",
            payload={"title": "Published Short"},
            idempotency_key="analytics-job-1",
            external_post_id="video-abc",
        )
        session.add_all(
            [
                user,
                account,
                job,
                OAuthCredential(
                    platform_account_id=account.id,
                    encrypted_access_token=TokenVault(key).encrypt("access-token"),
                ),
            ]
        )
        session.commit()
        user_id, job_id = user.id, job.id
        app.dependency_overrides[require_user] = lambda: User(
            id=user_id,
            email="platform-owner@example.com",
            display_name="Platform Owner",
            is_active=True,
        )
    return TestClient(app), user_id, job_id, engine


def test_youtube_metrics_adapter_parses_statistics(tmp_path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "statistics": {
                            "viewCount": "1234",
                            "likeCount": "56",
                            "commentCount": "7",
                        }
                    }
                ]
            },
        )

    async def exercise():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            return await fetch_youtube_metrics(
                access_token="token", video_id="video-abc", client=client
            )

    metrics = asyncio.new_event_loop().run_until_complete(exercise())
    assert metrics == {"view_count": 1234, "like_count": 56, "comment_count": 7}


def test_analytics_sync_and_memory_crud(tmp_path, monkeypatch) -> None:
    client, _user_id, job_id, engine = _setup_client(tmp_path, monkeypatch)

    async def fake_fetch(**kwargs):
        return {"view_count": 999, "like_count": 12}

    monkeypatch.setattr("app.main.fetch_youtube_metrics", fake_fetch)
    synced = client.post(f"/api/v1/analytics/sync/{job_id}")
    assert synced.status_code == 201, synced.text
    assert synced.json()["metrics"]["view_count"] == 999
    assert synced.json()["external_post_id"] == "video-abc"

    listed = client.get("/api/v1/analytics")
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    created = client.post(
        "/api/v1/memory",
        json={"category": "preference", "content": "Posts technology videos in Nepali"},
    )
    assert created.status_code == 201, created.text
    memory_id = created.json()["id"]
    assert created.json()["is_verified_user_preference"] is True

    updated = client.put(
        f"/api/v1/memory/{memory_id}",
        json={"content": "Posts technology videos in Nepali and Hindi"},
    )
    assert updated.status_code == 200
    assert "Hindi" in updated.json()["content"]

    exported = client.get("/api/v1/memory/export")
    assert exported.status_code == 200
    assert len(exported.json()["memories"]) == 1

    deleted = client.delete(f"/api/v1/memory/{memory_id}")
    assert deleted.status_code == 200
    remaining = client.get("/api/v1/memory")
    assert remaining.json() == []

    app.dependency_overrides.clear()
    engine.dispose()


def test_email_test_endpoint_requires_smtp_configuration(tmp_path, monkeypatch) -> None:
    client, _user_id, _job_id, engine = _setup_client(tmp_path, monkeypatch)
    monkeypatch.setattr(email_service.settings, "smtp_host", "")
    monkeypatch.setattr(email_service.settings, "smtp_from", "")
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "smtp_from", "")

    response = client.post("/api/v1/email/test")
    assert response.status_code == 503
    assert response.json()["detail"]["error"] == "smtp_not_configured"

    app.dependency_overrides.clear()
    engine.dispose()
