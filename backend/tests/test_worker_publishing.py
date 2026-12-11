from datetime import UTC, datetime, timedelta
from uuid import uuid4

from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import worker
from app.models import (
    AutomationPolicy,
    Base,
    MediaAsset,
    OAuthCredential,
    PlatformAccount,
    PublishingJob,
    User,
)
from app.publishing_service import settings as service_settings
from app.token_vault import TokenVault


def _setup(tmp_path, monkeypatch, *, emergency_stop=False, scheduled_delta=None):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'worker.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    key = Fernet.generate_key().decode()
    media_root = tmp_path / "storage"
    monkeypatch.setattr(service_settings, "token_encryption_key", key)
    monkeypatch.setattr(service_settings, "media_storage_path", media_root)
    monkeypatch.setattr(worker, "SessionLocal", factory)

    with factory() as session:
        user = User(
            id=uuid4(),
            email="worker-owner@example.com",
            display_name="Worker Owner",
            password_hash="test",
            is_active=True,
        )
        account = PlatformAccount(
            id=uuid4(),
            user_id=user.id,
            platform="youtube",
            external_account_id="channel-1",
            display_name="Worker channel",
            status="authorized",
            authorized_scopes=["https://www.googleapis.com/auth/youtube.upload"],
        )
        asset = MediaAsset(
            id=uuid4(),
            user_id=user.id,
            original_filename="scheduled.mp4",
            content_type="video/mp4",
            size_bytes=16,
            sha256="f" * 64,
            storage_key="media/scheduled.mp4",
            rights_status="user_confirmed",
        )
        scheduled_at = None
        if scheduled_delta is not None:
            scheduled_at = datetime.now(UTC) + scheduled_delta
        job = PublishingJob(
            id=uuid4(),
            user_id=user.id,
            platform_account_id=account.id,
            media_asset_id=asset.id,
            platform="youtube",
            status="queued",
            payload={"video_asset_id": str(asset.id), "title": "Scheduled Short"},
            idempotency_key="worker-job-1",
            scheduled_at=scheduled_at,
        )
        session.add_all(
            [
                user,
                account,
                asset,
                job,
                AutomationPolicy(
                    user_id=user.id,
                    mode="autonomous",
                    allowed_platforms=["youtube"],
                    daily_publish_limit=5,
                    max_resource_units=1000,
                    emergency_stop=emergency_stop,
                ),
                OAuthCredential(
                    platform_account_id=account.id,
                    encrypted_access_token=TokenVault(key).encrypt("worker-token"),
                    encrypted_refresh_token=None,
                ),
            ]
        )
        session.commit()
        job_id = job.id

    file_path = media_root / "media/scheduled.mp4"
    file_path.parent.mkdir(parents=True)
    file_path.write_bytes(b"scheduled-video")
    return factory, job_id


def _job_status(factory, job_id) -> str:
    with factory() as session:
        job = session.get(PublishingJob, job_id)
        return job.status if job else "missing"


def test_worker_processes_due_scheduled_job(tmp_path, monkeypatch) -> None:
    factory, job_id = _setup(tmp_path, monkeypatch, scheduled_delta=timedelta(minutes=-5))
    calls = []

    async def fake_upload(access_token, video_path, metadata, _client):
        calls.append(metadata)
        return "worker-video-1"

    monkeypatch.setattr(worker, "upload_video", fake_upload)
    counts = worker.process_due_publishing_jobs()
    assert counts["succeeded"] == 1
    assert _job_status(factory, job_id) == "succeeded"
    assert len(calls) == 1


def test_worker_skips_future_job(tmp_path, monkeypatch) -> None:
    factory, job_id = _setup(tmp_path, monkeypatch, scheduled_delta=timedelta(hours=1))
    calls = []

    async def fake_upload(*args):
        calls.append(args)
        return "should-not-happen"

    monkeypatch.setattr(worker, "upload_video", fake_upload)
    counts = worker.process_due_publishing_jobs()
    assert counts["processed"] == 0
    assert _job_status(factory, job_id) == "queued"
    assert not calls


def test_worker_defers_when_emergency_stop_is_enabled(tmp_path, monkeypatch) -> None:
    factory, job_id = _setup(tmp_path, monkeypatch, emergency_stop=True)

    async def fake_upload(*args):
        return "should-not-happen"

    monkeypatch.setattr(worker, "upload_video", fake_upload)
    counts = worker.process_due_publishing_jobs()
    assert counts["skipped"] == 1
    assert _job_status(factory, job_id) == "queued"
