import asyncio
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.auth import require_user
from app.database import get_db
from app.facebook_publisher import FacebookPublishError, publish_reel
from app.main import app, settings
from app.models import (
    AutomationPolicy,
    Base,
    MediaAsset,
    OAuthCredential,
    PlatformAccount,
    PublishingJob,
    User,
)
from app.token_vault import TokenVault


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def test_publish_reel_resumable_flow(tmp_path) -> None:
    video = tmp_path / "reel.mp4"
    video.write_bytes(b"fake-mp4-bytes")
    requests_seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(request)
        url = str(request.url)
        if request.method == "POST" and request.url.path.endswith("/page-123/video_reels"):
            assert "upload_type=resumable" in url
            return httpx.Response(200, json={"video_id": "video-999", "upload_session_id": "session-1"})
        if "upload_phase=transfer" in url:
            assert "start_offset=0" in url
            return httpx.Response(
                200,
                json={"start_offset": 0, "end_offset": len(video.read_bytes())},
            )
        if "upload_phase=finish" in url:
            assert "upload_session_id=session-1" in url
            return httpx.Response(200, json={"id": "video-999", "success": True})
        return httpx.Response(404, json={"error": {"message": "not found"}})

    async def exercise() -> str:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            return await publish_reel(
                page_id="page-123",
                access_token="page-token",
                video_path=video,
                metadata={"description": "Original reel caption #trendora"},
                client=client,
                api_version="v22.0",
            )

    result = _run(exercise())
    assert result == "video-999"
    assert len(requests_seen) == 3


def test_publish_reel_rejects_oversized_description(tmp_path) -> None:
    video = tmp_path / "reel.mp4"
    video.write_bytes(b"x")

    async def exercise():
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json={}))
        async with httpx.AsyncClient(transport=transport) as client:
            await publish_reel(
                page_id="page-123",
                access_token="token",
                video_path=video,
                metadata={"description": "x" * 3000},
                client=client,
                api_version="v22.0",
            )

    with pytest.raises(FacebookPublishError) as exc_info:
        _run(exercise())
    assert exc_info.value.code == "invalid_description"


def test_authorized_owner_can_publish_facebook_reel_once(tmp_path, monkeypatch) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'facebook-publish.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as session:
            yield session

    key = Fernet.generate_key().decode()
    media_root = tmp_path / "storage"
    monkeypatch.setattr(settings, "token_encryption_key", key)
    monkeypatch.setattr(settings, "media_storage_path", media_root)
    app.dependency_overrides[get_db] = override_db

    with Session(engine) as session:
        user = User(
            id=uuid4(),
            email="facebook-owner@example.com",
            display_name="Facebook Owner",
            password_hash="test",
            is_active=True,
        )
        account = PlatformAccount(
            id=uuid4(),
            user_id=user.id,
            platform="facebook",
            external_account_id="page-789",
            display_name="Test Page",
            status="authorized",
            authorized_scopes=["pages_show_list", "pages_manage_posts"],
        )
        asset = MediaAsset(
            id=uuid4(),
            user_id=user.id,
            original_filename="reel.mp4",
            content_type="video/mp4",
            size_bytes=16,
            sha256="e" * 64,
            storage_key="media/reel.mp4",
            rights_status="user_confirmed",
        )
        job = PublishingJob(
            id=uuid4(),
            user_id=user.id,
            platform_account_id=account.id,
            media_asset_id=asset.id,
            platform="facebook",
            status="queued",
            payload={"video_asset_id": str(asset.id), "description": "Original Reel"},
            idempotency_key="publish-reel-1",
        )
        session.add_all(
            [
                user,
                account,
                asset,
                job,
                AutomationPolicy(
                    user_id=user.id,
                    mode="manual",
                    allowed_platforms=["facebook"],
                    daily_publish_limit=2,
                    max_resource_units=1000,
                    emergency_stop=False,
                ),
                OAuthCredential(
                    platform_account_id=account.id,
                    encrypted_access_token=TokenVault(key).encrypt("page-access-token"),
                    encrypted_refresh_token=None,
                ),
            ]
        )
        session.commit()
        user_id, job_id = user.id, job.id
        app.dependency_overrides[require_user] = lambda: User(
            id=user_id,
            email="facebook-owner@example.com",
            display_name="Facebook Owner",
            is_active=True,
        )

    file_path = media_root / "media/reel.mp4"
    file_path.parent.mkdir(parents=True)
    file_path.write_bytes(b"mp4-reel-content")

    calls = []

    async def fake_publish_reel(**kwargs):
        calls.append(kwargs)
        return "facebook-video-123"

    monkeypatch.setattr("app.main.publish_reel", fake_publish_reel)
    client = TestClient(app)
    response = client.post(f"/api/v1/publishing/jobs/{job_id}/publish")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "succeeded"
    assert response.json()["external_post_id"] == "facebook-video-123"
    assert calls[0]["page_id"] == "page-789"
    assert calls[0]["access_token"] == "page-access-token"
    assert calls[0]["metadata"]["description"] == "Original Reel"

    duplicate = client.post(f"/api/v1/publishing/jobs/{job_id}/publish")
    assert duplicate.status_code == 409
    assert len(calls) == 1

    app.dependency_overrides.clear()
    engine.dispose()
