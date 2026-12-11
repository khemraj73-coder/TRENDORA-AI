from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import worker
from app.models import (
    AgentTask,
    AutomationPolicy,
    Base,
    MediaAsset,
    RenderJob,
    Script,
    User,
    UserProfile,
)
from app.render_service import settings as render_settings
from app.voice_service import settings as voice_settings


def _factory(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'executor2.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(worker, "SessionLocal", factory)
    media_root = tmp_path / "storage"
    monkeypatch.setattr(render_settings, "media_storage_path", media_root)
    monkeypatch.setattr(voice_settings, "media_storage_path", media_root)
    return factory, media_root


def test_worker_executes_voice_generation_task(tmp_path, monkeypatch) -> None:
    factory, _media_root = _factory(tmp_path, monkeypatch)
    monkeypatch.setattr(
        "app.voice_service.engine_available", lambda engine, **kwargs: True
    )

    def fake_synthesize(**kwargs):
        assert kwargs["engine"] == "piper"
        kwargs["output_path"].parent.mkdir(parents=True, exist_ok=True)
        kwargs["output_path"].write_bytes(b"RIFFfakewav")
        return {"size_bytes": 11, "engine": "piper", "voice": "ne-test"}

    monkeypatch.setattr(worker, "synthesize_with_engine", fake_synthesize)

    with factory() as session:
        user = User(
            id=uuid4(),
            email="exec-voice@example.com",
            display_name="Exec Voice",
            password_hash="test",
            is_active=True,
        )
        script = Script(
            id=uuid4(),
            user_id=user.id,
            topic="Tech",
            language="ne",
            hook="Hook",
            narration="नमस्ते",
            duration_seconds=10,
        )
        task = AgentTask(
            user_id=user.id,
            task_type="voice_generation",
            status="queued",
            input_data={"script_id": str(script.id), "engine": "piper"},
        )
        session.add_all([user, script, task])
        session.commit()

    counts = worker.process_agent_tasks()
    assert counts["succeeded"] == 1, counts

    with factory() as session:
        assets = session.query(MediaAsset).filter_by(provenance="voiceover").all()
        assert len(assets) == 1


def test_worker_executes_video_render_task(tmp_path, monkeypatch) -> None:
    factory, media_root = _factory(tmp_path, monkeypatch)

    def fake_render(**kwargs):
        kwargs["output_path"].parent.mkdir(parents=True, exist_ok=True)
        kwargs["output_path"].write_bytes(b"rendered")
        return {
            "size_bytes": 8,
            "sha256": "5" * 64,
            "duration_seconds": 5.0,
            "profile": "reel-vertical",
        }

    monkeypatch.setattr(worker, "render_video", fake_render)

    with factory() as session:
        user = User(
            id=uuid4(),
            email="exec-render@example.com",
            display_name="Exec Render",
            password_hash="test",
            is_active=True,
        )
        source = MediaAsset(
            id=uuid4(),
            user_id=user.id,
            original_filename="clip.mp4",
            content_type="video/mp4",
            size_bytes=10,
            sha256="6" * 64,
            storage_key="media/clip.mp4",
            rights_status="user_confirmed",
        )
        job = RenderJob(
            user_id=user.id,
            source_media_asset_id=source.id,
            profile="reel-vertical",
            idempotency_key="exec-render-1",
            max_duration_seconds=60,
            timeout_seconds=300,
            max_output_bytes=500_000_000,
        )
        session.add_all([user, source, job])
        session.flush()
        task = AgentTask(
            user_id=user.id,
            task_type="video_render",
            status="queued",
            input_data={"render_job_id": str(job.id)},
        )
        session.add(task)
        session.commit()
        job_id = job.id

    path = media_root / "media/clip.mp4"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"mp4")

    counts = worker.process_agent_tasks()
    assert counts["succeeded"] == 1, counts

    with factory() as session:
        completed = session.get(RenderJob, job_id)
        assert completed.status == "succeeded"
        assert completed.output_media_asset_id is not None


def test_daily_planner_creates_once_and_respects_emergency_stop(tmp_path, monkeypatch) -> None:
    factory, _media_root = _factory(tmp_path, monkeypatch)

    with factory() as session:
        autonomous = User(
            id=uuid4(),
            email="auto@example.com",
            display_name="Auto",
            password_hash="test",
            is_active=True,
        )
        stopped = User(
            id=uuid4(),
            email="stopped@example.com",
            display_name="Stopped",
            password_hash="test",
            is_active=True,
        )
        session.add_all(
            [
                autonomous,
                stopped,
                UserProfile(user_id=autonomous.id, preferred_languages=["ne"]),
                AutomationPolicy(
                    user_id=autonomous.id,
                    mode="autonomous",
                    allowed_platforms=["youtube"],
                    daily_publish_limit=2,
                    max_resource_units=1000,
                    emergency_stop=False,
                ),
                AutomationPolicy(
                    user_id=stopped.id,
                    mode="autonomous",
                    allowed_platforms=["youtube"],
                    daily_publish_limit=2,
                    max_resource_units=1000,
                    emergency_stop=True,
                ),
            ]
        )
        session.commit()

    first = worker.create_daily_autonomous_plans()
    assert first["created"] == 1
    second = worker.create_daily_autonomous_plans()
    assert second["created"] == 0

    with factory() as session:
        tasks = session.query(AgentTask).filter_by(task_type="trend_research").all()
        assert len(tasks) == 1
        assert tasks[0].input_data["region"] == "NP"
        assert tasks[0].input_data["source"] == "daily_planner"
