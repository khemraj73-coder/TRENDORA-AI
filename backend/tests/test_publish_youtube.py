from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.auth import require_user
from app.database import get_db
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


def test_authorized_owner_can_publish_confirmed_asset_once(tmp_path, monkeypatch) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'youtube-publish.sqlite3'}",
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
            email="youtube-owner@example.com",
            display_name="YouTube Owner",
            password_hash="test",
            is_active=True,
        )
        account = PlatformAccount(
            id=uuid4(),
            user_id=user.id,
            platform="youtube",
            external_account_id="channel-1",
            display_name="Test channel",
            status="authorized",
            authorized_scopes=["https://www.googleapis.com/auth/youtube.upload"],
        )
        asset = MediaAsset(
            id=uuid4(),
            user_id=user.id,
            original_filename="short.mp4",
            content_type="video/mp4",
            size_bytes=16,
            sha256="a" * 64,
            storage_key="media/short.mp4",
            rights_status="user_confirmed",
        )
        job = PublishingJob(
            id=uuid4(),
            user_id=user.id,
            platform_account_id=account.id,
            media_asset_id=asset.id,
            platform="youtube",
            status="queued",
            payload={"video_asset_id": str(asset.id), "title": "Original Short"},
            idempotency_key="publish-short-1",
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
                    allowed_platforms=["youtube"],
                    daily_publish_limit=2,
                    max_resource_units=1000,
                    emergency_stop=False,
                ),
                OAuthCredential(
                    platform_account_id=account.id,
                    encrypted_access_token=TokenVault(key).encrypt("secure-access-token"),
                    encrypted_refresh_token=None,
                ),
            ]
        )
        session.commit()
        user_id, job_id, asset_id, account_id = user.id, job.id, asset.id, account.id
        app.dependency_overrides[require_user] = lambda: User(
            id=user_id,
            email="youtube-owner@example.com",
            display_name="YouTube Owner",
            is_active=True,
        )

    file_path = media_root / "media/short.mp4"
    file_path.parent.mkdir(parents=True)
    file_path.write_bytes(b"mp4-video-content")
    calls = []

    async def fake_upload(access_token, video_path, metadata, _client):
        calls.append((access_token, video_path, metadata))
        return "youtube-video-456"

    monkeypatch.setattr("app.main.upload_video", fake_upload)
    client = TestClient(app)
    response = client.post(f"/api/v1/publishing/jobs/{job_id}/publish")
    assert response.status_code == 200
    assert response.json()["status"] == "succeeded"
    assert response.json()["external_post_id"] == "youtube-video-456"
    assert response.json()["media_asset_id"] == str(asset_id)
    assert calls[0][0] == "secure-access-token"
    assert calls[0][2]["title"] == "Original Short"

    duplicate = client.post(
        "/api/v1/publishing/jobs",
        json={
            "user_id": str(user_id),
            "platform_account_id": str(account_id),
            "platform": "youtube",
            "payload": {"video_asset_id": str(asset_id), "title": "Duplicate"},
            "idempotency_key": "publish-short-duplicate",
        },
    )
    assert duplicate.status_code == 409
    assert len(calls) == 1

    app.dependency_overrides.clear()
    engine.dispose()
