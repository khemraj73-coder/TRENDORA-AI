from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app import worker
from app.auth import require_user
from app.database import get_db
from app.main import app, settings
from app.models import AgentTask, Base, Script, TaskExecution, User
from app.publishing_service import settings as service_settings


def test_voiceover_endpoint_uses_configured_piper(tmp_path, monkeypatch) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'voice.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as session:
            yield session

    media_root = tmp_path / "storage"
    voice_model = tmp_path / "voice.onnx"
    voice_model.write_bytes(b"model")
    monkeypatch.setattr(settings, "media_storage_path", media_root)
    monkeypatch.setattr(settings, "piper_voice_model", str(voice_model))
    monkeypatch.setattr("app.voice_service.engine_available", lambda engine, **kwargs: True)
    app.dependency_overrides[get_db] = override_db

    with Session(engine) as session:
        user = User(
            id=uuid4(),
            email="voice-owner@example.com",
            display_name="Voice Owner",
            password_hash="test",
            is_active=True,
        )
        script = Script(
            id=uuid4(),
            user_id=user.id,
            topic="Technology",
            language="ne",
            hook="Hook",
            narration="नमस्ते, यो परीक्षण हो।",
            duration_seconds=30,
        )
        session.add_all([user, script])
        session.commit()
        user_id, script_id = user.id, script.id
        app.dependency_overrides[require_user] = lambda: User(
            id=user_id,
            email="voice-owner@example.com",
            display_name="Voice Owner",
            is_active=True,
        )

    def fake_synthesize(**kwargs):
        assert kwargs["engine"] == "piper"  # Nepali script resolves to Piper
        kwargs["output_path"].parent.mkdir(parents=True, exist_ok=True)
        kwargs["output_path"].write_bytes(b"RIFFfakewav")
        return {"size_bytes": 11, "engine": "piper", "voice": "voice.onnx"}

    monkeypatch.setattr("app.main.synthesize_with_engine", fake_synthesize)
    client = TestClient(app)
    response = client.post(f"/api/v1/scripts/{script_id}/voiceover")
    assert response.status_code == 201, response.text
    assert response.json()["provenance"] == "voiceover"
    assert response.json()["content_type"] == "audio/wav"

    app.dependency_overrides.clear()
    engine.dispose()


def test_voiceover_endpoint_reports_missing_piper(tmp_path, monkeypatch) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'voice2.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    with Session(engine) as session:
        user = User(
            id=uuid4(),
            email="voice2@example.com",
            display_name="Voice2",
            password_hash="test",
            is_active=True,
        )
        script = Script(
            id=uuid4(),
            user_id=user.id,
            topic="Tech",
            language="en",
            hook="Hook",
            narration="Hello",
            duration_seconds=10,
        )
        session.add_all([user, script])
        session.commit()
        user_id, script_id = user.id, script.id
        app.dependency_overrides[require_user] = lambda: User(
            id=user_id,
            email="voice2@example.com",
            display_name="Voice2",
            is_active=True,
        )

    monkeypatch.setattr("app.voice_service.engine_available", lambda engine, **kwargs: False)
    client = TestClient(app)
    response = client.post(f"/api/v1/scripts/{script_id}/voiceover")
    assert response.status_code == 503
    assert response.json()["detail"]["error"] == "piper_not_configured"

    app.dependency_overrides.clear()
    engine.dispose()


def test_worker_executes_trend_research_task(tmp_path, monkeypatch) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'executor.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(worker, "SessionLocal", factory)
    monkeypatch.setattr(service_settings, "youtube_data_api_key", "test-key")

    with factory() as session:
        user = User(
            id=uuid4(),
            email="executor@example.com",
            display_name="Executor",
            password_hash="test",
            is_active=True,
        )
        task = AgentTask(
            user_id=user.id,
            task_type="trend_research",
            status="queued",
            input_data={"region": "NP"},
        )
        idle_task = AgentTask(
            user_id=user.id,
            task_type="growth_learning",
            status="queued",
            input_data={},
        )
        session.add_all([user, task, idle_task])
        session.commit()
        task_id, idle_id = task.id, idle_task.id

    class FakeProvider:
        def __init__(self, api_key):
            self.api_key = api_key

        async def discover(self, region):
            return []

    monkeypatch.setattr(worker, "YouTubeTrendProvider", FakeProvider)
    counts = worker.process_agent_tasks()
    assert counts["succeeded"] == 1
    assert counts["skipped"] == 1

    with factory() as session:
        done = session.get(AgentTask, task_id)
        assert done.status == "succeeded"
        assert done.attempts == 1
        execution = session.query(TaskExecution).filter_by(task_id=task_id).first()
        assert execution is not None
        assert execution.status == "succeeded"
        assert execution.agent_name == "trend_hunter"
        idle = session.get(AgentTask, idle_id)
        assert idle.status == "queued"
