import json
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app import worker
from app.auth import require_user
from app.database import get_db
from app.main import app, settings
from app.models import (
    AutomationPolicy,
    Base,
    ContentStrategy,
    MediaAsset,
    OAuthCredential,
    PlatformAccount,
    PublishingJob,
    Script,
    User,
)
from app.publishing_service import settings as service_settings
from app.token_vault import TokenVault


def _setup(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'quality.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_db

    with Session(engine) as session:
        user = User(
            id=uuid4(),
            email="quality-owner@example.com",
            display_name="Quality Owner",
            password_hash="test",
            is_active=True,
        )
        script = Script(
            id=uuid4(),
            user_id=user.id,
            topic="Tech",
            language="en",
            hook="Original hook",
            narration="Original narration about circuits.",
            duration_seconds=30,
        )
        duplicate = Script(
            id=uuid4(),
            user_id=user.id,
            topic="Tech copy",
            language="en",
            hook="Original hook",
            narration="Original narration about circuits.",
            duration_seconds=30,
        )
        session.add_all([user, script, duplicate])
        session.commit()
        user_id, script_id = user.id, script.id
        app.dependency_overrides[require_user] = lambda: User(
            id=user_id,
            email="quality-owner@example.com",
            display_name="Quality Owner",
            is_active=True,
        )
    return factory, user_id, script_id, engine


def test_copyright_check_flags_duplicates(tmp_path, monkeypatch) -> None:
    _factory, _user_id, script_id, engine = _setup(tmp_path, monkeypatch)
    client = TestClient(app)
    result = client.post(f"/api/v1/scripts/{script_id}/copyright-check")
    assert result.status_code == 200, result.text
    assert result.json()["copyright_status"] == "flagged"
    assert result.json()["duplicate_script_id"]

    app.dependency_overrides.clear()
    engine.dispose()


def test_fact_check_endpoint_sets_status(tmp_path, monkeypatch) -> None:
    _factory, _user_id, script_id, engine = _setup(tmp_path, monkeypatch)

    class FakeAdapter:
        def __init__(self, *args, **kwargs):
            pass

        async def generate(self, request):
            return {
                "model": "test-qwen",
                "response": json.dumps(
                    {"status": "passed", "notes": ["No verifiable false claims found."]}
                ),
                "done": True,
            }

    monkeypatch.setattr("app.main.OllamaAdapter", FakeAdapter)
    client = TestClient(app)
    result = client.post(f"/api/v1/scripts/{script_id}/fact-check")
    assert result.status_code == 200, result.text
    assert result.json()["fact_check_status"] == "passed"

    app.dependency_overrides.clear()
    engine.dispose()


def test_worker_executes_script_writing_and_copyright_tasks(tmp_path, monkeypatch) -> None:
    factory, user_id, script_id, engine = _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(worker, "SessionLocal", factory)

    class FakeAdapter:
        def __init__(self, *args, **kwargs):
            pass

        async def generate(self, request):
            return {
                "model": "test-qwen",
                "response": json.dumps(
                    {
                        "hook": "New hook",
                        "narration": "New narration.",
                        "scenes": [
                            {
                                "start_seconds": 0,
                                "end_seconds": 45,
                                "visual_description": "Scene",
                                "on_screen_text": "Hi",
                            }
                        ],
                    }
                ),
                "done": True,
            }

    # Worker service creates adapters through its own factory default; patch there.
    monkeypatch.setattr("app.script_service.OllamaAdapter", FakeAdapter)

    with factory() as session:
        strategy = ContentStrategy(
            id=uuid4(),
            user_id=user_id,
            title="Tech daily",
            objective="Teach tech",
            languages=["en"],
            categories=["technology"],
            restrictions=[],
            publishing_frequency=1,
        )
        from app.models import AgentTask

        write_task = AgentTask(
            user_id=user_id,
            task_type="script_writing",
            status="queued",
            input_data={
                "strategy_id": str(strategy.id),
                "topic": "Circuits explained",
                "language": "en",
                "duration_seconds": 45,
            },
        )
        copyright_task = AgentTask(
            user_id=user_id,
            task_type="copyright_check",
            status="queued",
            input_data={"script_id": str(script_id)},
        )
        session.add_all([strategy, write_task, copyright_task])
        session.commit()

    counts = worker.process_agent_tasks()
    assert counts["succeeded"] == 2, counts

    with factory() as session:
        scripts = session.query(Script).filter_by(topic="Circuits explained").all()
        assert len(scripts) == 1
        checked = session.get(Script, script_id)
        assert checked.copyright_status == "flagged"

    app.dependency_overrides.clear()
    engine.dispose()


def test_publishing_blocks_flagged_script(tmp_path, monkeypatch) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'gate.sqlite3'}",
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
    monkeypatch.setattr(service_settings, "token_encryption_key", key)
    monkeypatch.setattr(service_settings, "media_storage_path", media_root)
    app.dependency_overrides[get_db] = override_db

    with Session(engine) as session:
        user = User(
            id=uuid4(),
            email="gate-owner@example.com",
            display_name="Gate Owner",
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
        script = Script(
            id=uuid4(),
            user_id=user.id,
            topic="Flagged topic",
            language="en",
            hook="Hook",
            narration="Narration",
            duration_seconds=30,
            fact_check_status="flagged",
        )
        asset = MediaAsset(
            id=uuid4(),
            user_id=user.id,
            original_filename="clip.mp4",
            content_type="video/mp4",
            size_bytes=10,
            sha256="7" * 64,
            storage_key="media/clip.mp4",
            rights_status="user_confirmed",
        )
        job = PublishingJob(
            id=uuid4(),
            user_id=user.id,
            platform_account_id=account.id,
            script_id=script.id,
            media_asset_id=asset.id,
            platform="youtube",
            status="queued",
            payload={"video_asset_id": str(asset.id), "title": "Flagged"},
            idempotency_key="gate-1",
        )
        session.add_all(
            [
                user,
                account,
                script,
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
                    encrypted_access_token=TokenVault(key).encrypt("token"),
                ),
            ]
        )
        session.commit()
        user_id, job_id = user.id, job.id
        app.dependency_overrides[require_user] = lambda: User(
            id=user_id,
            email="gate-owner@example.com",
            display_name="Gate Owner",
            is_active=True,
        )

    path = media_root / "media/clip.mp4"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"mp4")

    calls = []

    async def fake_upload(*args):
        calls.append(args)
        return "should-not-publish"

    monkeypatch.setattr("app.main.upload_video", fake_upload)
    client = TestClient(app)
    response = client.post(f"/api/v1/publishing/jobs/{job_id}/publish")
    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "script_fact_check_flagged"
    assert not calls

    app.dependency_overrides.clear()
    engine.dispose()
