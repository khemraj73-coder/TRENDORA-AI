import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.analytics_service import settings as analytics_settings
from app.analytics_service import sync_job_analytics
from app.auth import hash_password, require_user
from app.database import get_db
from app.main import app, settings
from app.models import (
    AnalyticsSnapshot,
    Base,
    MemoryEntry,
    OAuthCredential,
    PlatformAccount,
    PublishingJob,
    RateLimitBucket,
    User,
)
from app.storage import LocalStorage, StorageError
from app.token_vault import TokenVault


def _engine(tmp_path, name):
    engine = create_engine(
        f"sqlite:///{tmp_path / name}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine)


def _override(engine, user):
    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[require_user] = lambda: user


def test_storage_local_resolve_guards_escape(tmp_path) -> None:
    storage = LocalStorage(tmp_path)
    target = storage.write_bytes("images/a.jpg", b"123")
    assert target.read_bytes() == b"123"
    try:
        storage.resolve("../evil.txt")
        raise AssertionError("expected StorageError")
    except StorageError:
        pass


def test_youtube_analytics_channel_snapshot_merges(tmp_path, monkeypatch) -> None:
    engine, factory = _engine(tmp_path, "yt-analytics.sqlite3")
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(analytics_settings, "token_encryption_key", key)

    with factory() as session:
        user = User(
            id=uuid4(), email="yta@example.com", display_name="YTA",
            password_hash="test", is_active=True, role="owner",
        )
        account = PlatformAccount(
            id=uuid4(), user_id=user.id, platform="youtube",
            external_account_id="chan-9", display_name="Chan",
            status="authorized",
            authorized_scopes=[
                "https://www.googleapis.com/auth/youtube.upload",
                "https://www.googleapis.com/auth/yt-analytics.readonly",
            ],
        )
        job = PublishingJob(
            id=uuid4(), user_id=user.id, platform_account_id=account.id,
            platform="youtube", status="succeeded", payload={},
            idempotency_key="yta-1", external_post_id="vid-1",
        )
        session.add_all([
            user, account, job,
            OAuthCredential(
                platform_account_id=account.id,
                encrypted_access_token=TokenVault(key).encrypt("tok"),
            ),
        ])
        session.commit()
        user_id, job_id = user.id, job.id

    async def fake_video(**kwargs):
        return {"view_count": 100}

    async def fake_channel(**kwargs):
        assert kwargs["start_date"] < kwargs["end_date"]
        return {"view_count": 5000, "estimated_minutes_watched": 9000, "average_view_duration_seconds": 42}

    with factory() as session:
        job = session.get(PublishingJob, job_id)
        user = session.get(User, user_id)
        snapshot = asyncio.new_event_loop().run_until_complete(
            sync_job_analytics(
                session, job, user,
                fetch_youtube=fake_video,
                fetch_analytics=fake_channel,
            )
        )
        assert snapshot.metrics["view_count"] == 100

    with factory() as session:
        channel_snapshots = (
            session.query(AnalyticsSnapshot)
            .filter_by(source="youtube_analytics_channel")
            .all()
        )
        assert len(channel_snapshots) == 1
        assert channel_snapshots[0].metrics["estimated_minutes_watched"] == 9000
    engine.dispose()


def test_learning_cycle_endpoint(tmp_path, monkeypatch) -> None:
    engine, factory = _engine(tmp_path, "learn.sqlite3")
    with factory() as session:
        user = User(
            id=uuid4(), email="learn@example.com", display_name="Learn",
            password_hash="test", is_active=True, role="owner",
        )
        session.add(user)
        session.flush()
        session.add(
            AnalyticsSnapshot(
                user_id=user.id, publishing_job_id=None, platform="youtube",
                external_post_id="vid-learn",
                metrics={"view_count": 200, "like_count": 20},
                source="youtube_videos_statistics", observed_at=datetime.now(UTC),
            )
        )
        session.commit()
        owner = User(id=user.id, email=user.email, display_name="Learn", role="owner", is_active=True)
    _override(engine, owner)
    client = TestClient(app)

    response = client.post("/api/v1/analytics/learn")
    assert response.status_code == 200, response.text
    assert response.json()["observations"]

    again = client.post("/api/v1/analytics/learn")
    assert again.status_code == 200

    with factory() as session:
        entries = session.query(MemoryEntry).filter_by(origin="learning_agent").all()
        assert 0 < len(entries) <= 10
        assert all(entry.is_verified_user_preference is False for entry in entries)

    app.dependency_overrides.clear()
    engine.dispose()


def test_facebook_discover_endpoint(tmp_path, monkeypatch) -> None:
    engine, factory = _engine(tmp_path, "fb-trends.sqlite3")
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "token_encryption_key", key)

    with factory() as session:
        user = User(
            id=uuid4(), email="fb@example.com", display_name="FB",
            password_hash="test", is_active=True, role="owner",
        )
        account = PlatformAccount(
            id=uuid4(), user_id=user.id, platform="facebook",
            external_account_id="page-1", display_name="Page",
            status="authorized", authorized_scopes=["pages_manage_posts"],
        )
        session.add_all([
            user, account,
            OAuthCredential(
                platform_account_id=account.id,
                encrypted_access_token=TokenVault(key).encrypt("page-token"),
            ),
        ])
        session.commit()
        user_id, account_id = user.id, account.id
        owner = User(id=user_id, email=user.email, display_name="FB", role="owner", is_active=True)
    _override(engine, owner)

    async def fake_signals(**kwargs):
        assert kwargs["page_id"] == "page-1"
        return [
            {
                "topic": "Big announcement today",
                "source_record_id": "post-1",
                "source_url": "https://www.facebook.com/post-1",
                "measured_data": {"post_id": "post-1", "likes": 5, "comments": 2, "shares": 1},
            }
        ]

    monkeypatch.setattr("app.main.fetch_page_post_signals", fake_signals)
    client = TestClient(app)
    response = client.post(
        "/api/v1/trends/discover/facebook", json={"account_id": str(account_id)}
    )
    assert response.status_code == 200, response.text
    assert response.json()["new_records"] == 1

    again = client.post(
        "/api/v1/trends/discover/facebook", json={"account_id": str(account_id)}
    )
    assert again.json()["new_records"] == 0

    app.dependency_overrides.clear()
    engine.dispose()


def test_image_generation_endpoint(tmp_path, monkeypatch) -> None:
    engine, factory = _engine(tmp_path, "images.sqlite3")
    media_root = tmp_path / "storage"
    monkeypatch.setattr(settings, "media_storage_path", media_root)
    with factory() as session:
        user = User(
            id=uuid4(), email="img@example.com", display_name="Img",
            password_hash="test", is_active=True, role="owner",
        )
        session.add(user)
        session.commit()
        owner = User(id=user.id, email=user.email, display_name="Img", role="owner", is_active=True)
    _override(engine, owner)

    jpeg_bytes = b"\xff\xd8\xff\xe0fake-jpeg-data"

    def fake_generate(prompt, **kwargs):
        assert "mountain" in prompt
        return jpeg_bytes

    monkeypatch.setattr("app.main.generate_image_bytes", fake_generate)
    client = TestClient(app)
    response = client.post(
        "/api/v1/images/generate", json={"prompt": "mountain sunrise village"}
    )
    assert response.status_code == 201, response.text
    assert response.json()["provenance"] == "ai_generated"
    assert response.json()["content_type"] == "image/jpeg"

    app.dependency_overrides.clear()
    engine.dispose()


def test_password_change_revokes_old_token(tmp_path, monkeypatch) -> None:
    engine, factory = _engine(tmp_path, "pwchange.sqlite3")

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    with factory() as session:
        session.add(
            User(
                id=uuid4(), email="pwchange@example.com", display_name="PW",
                password_hash=hash_password("old-password-123"),
                is_active=True, role="owner",
            )
        )
        session.commit()

    client = TestClient(app)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "pwchange@example.com", "password": "old-password-123"},
    )
    assert login.status_code == 200, login.text
    old_token = login.json()["access_token"]

    changed = client.post(
        "/api/v1/auth/password/change",
        json={"current_password": "old-password-123", "new_password": "new-password-456"},
        headers={"Authorization": f"Bearer {old_token}"},
    )
    assert changed.status_code == 200, changed.text
    new_token = changed.json()["access_token"]

    stale = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {old_token}"})
    assert stale.status_code == 401

    fresh = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_token}"})
    assert fresh.status_code == 200

    app.dependency_overrides.clear()
    engine.dispose()


def test_auth_rate_limit_enforced(tmp_path, monkeypatch) -> None:
    from app.database import SessionLocal
    from app.database import engine as default_engine

    Base.metadata.create_all(default_engine)
    with SessionLocal() as rate_db:
        rate_db.query(RateLimitBucket).delete()
        rate_db.commit()
    monkeypatch.setattr(settings, "auth_rate_limit_per_minute", 2)
    client = TestClient(app, raise_server_exceptions=False)
    statuses = []
    for _ in range(4):
        response = client.post(
            "/api/v1/auth/login",
            json={"email": "ratelimit@example.com", "password": "some-password-1234"},
        )
        statuses.append(response.status_code)
    assert 429 in statuses
    assert statuses.index(429) >= 2
