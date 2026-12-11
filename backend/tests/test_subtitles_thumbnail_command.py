import shutil
import subprocess
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.auth import require_user
from app.database import get_db
from app.main import app, settings
from app.models import Base, MediaAsset, Script, Storyboard, User
from app.rendering import PROFILES, build_ass_subtitles, build_ffmpeg_command
from app.thumbnail import generate_thumbnail


def test_ass_subtitles_from_storyboard(tmp_path) -> None:
    output = build_ass_subtitles(
        [
            {"start_seconds": 0, "end_seconds": 5, "on_screen_text": "Hello world"},
            {"start_seconds": 5, "end_seconds": 10, "on_screen_text": ""},
            {"start_seconds": 10, "end_seconds": 15, "on_screen_text": "Second line"},
        ],
        tmp_path / "subs.ass",
    )
    content = output.read_text(encoding="utf-8")
    assert "Dialogue: 0,0:00:00.00,0:00:05.00" in content
    assert "Hello world" in content
    assert "Second line" in content
    assert content.count("Dialogue:") == 2


def test_ffmpeg_command_includes_subtitle_filter(tmp_path) -> None:
    command = build_ffmpeg_command(
        ffmpeg_binary="ffmpeg",
        input_path=tmp_path / "in.mp4",
        output_path=tmp_path / "out.mp4",
        profile=PROFILES["reel-vertical"],
        max_duration_seconds=60,
        max_output_bytes=100_000_000,
        threads=1,
        subtitle_path=tmp_path / "subs.ass",
    )
    filter_chain = command[command.index("-vf") + 1]
    assert "subtitles=" in filter_chain


FAKE_ACTIONS = shutil.which(settings.ffmpeg_binary) is not None


def _make_video(path) -> None:
    subprocess.run(
        [
            settings.ffmpeg_binary,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=320x240:rate=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440",
            "-t",
            "2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.skipif(not FAKE_ACTIONS, reason="FFmpeg is not installed")
def test_thumbnail_generation(tmp_path) -> None:
    video = tmp_path / "clip.mp4"
    _make_video(video)
    output = tmp_path / "thumb.png"
    metadata = generate_thumbnail(
        video_path=video,
        output_path=output,
        title="Big technology news",
        profile="shorts",
        ffmpeg_binary=settings.ffmpeg_binary,
    )
    assert output.is_file()
    assert (metadata["width"], metadata["height"]) == (1080, 1920)
    assert metadata["size_bytes"] > 0


def test_command_center_creates_validated_tasks(tmp_path, monkeypatch) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'command.sqlite3'}",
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
            email="command-owner@example.com",
            display_name="Command Owner",
            password_hash="test",
            is_active=True,
        )
        session.add(user)
        session.commit()
        user_id = user.id
        app.dependency_overrides[require_user] = lambda: User(
            id=user_id,
            email="command-owner@example.com",
            display_name="Command Owner",
            is_active=True,
        )

    class FakeAdapter:
        def __init__(self, *args, **kwargs):
            pass

        async def generate(self, request):
            return {
                "model": "fake-test-model",
                "response": (
                    '{"summary":"Plan ready","tasks":['
                    '{"title":"Research trends","task_type":"trend_research","input":{"region":"NP"}},'
                    '{"title":"Write script","task_type":"script_writing","input":{}}]}'
                ),
                "done": True,
            }

    monkeypatch.setattr("app.main.OllamaAdapter", FakeAdapter)
    client = TestClient(app)
    response = client.post(
        "/api/v1/command",
        json={"instruction": "Research technology trends and write a script"},
    )
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["summary"] == "Plan ready"
    assert len(data["tasks"]) == 2
    assert data["tasks"][0]["task_type"] == "trend_research"

    tasks = client.get("/api/v1/tasks")
    assert tasks.status_code == 200
    assert len(tasks.json()) == 2

    app.dependency_overrides.clear()
    engine.dispose()


def test_render_with_storyboard_passes_subtitle_path(tmp_path, monkeypatch) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'rendersub.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as session:
            yield session

    media_root = tmp_path / "storage"
    monkeypatch.setattr(settings, "media_storage_path", media_root)
    app.dependency_overrides[get_db] = override_db

    with Session(engine) as session:
        user = User(
            id=uuid4(),
            email="sub-owner@example.com",
            display_name="Sub Owner",
            password_hash="test",
            is_active=True,
        )
        script = Script(
            id=uuid4(),
            user_id=user.id,
            topic="Tech",
            language="en",
            hook="Hook",
            narration="Narration",
            duration_seconds=30,
        )
        storyboard = Storyboard(
            id=uuid4(),
            script_id=script.id,
            scenes=[
                {"start_seconds": 0, "end_seconds": 5, "visual_description": "Intro", "on_screen_text": "Hello"}
            ],
        )
        asset = MediaAsset(
            id=uuid4(),
            user_id=user.id,
            original_filename="source.mp4",
            content_type="video/mp4",
            size_bytes=16,
            sha256="9" * 64,
            storage_key="media/source.mp4",
            rights_status="user_confirmed",
        )
        session.add_all([user, script, storyboard, asset])
        session.commit()
        user_id, asset_id, storyboard_id = user.id, asset.id, storyboard.id
        app.dependency_overrides[require_user] = lambda: User(
            id=user_id,
            email="sub-owner@example.com",
            display_name="Sub Owner",
            is_active=True,
        )

    source_path = media_root / "media/source.mp4"
    source_path.parent.mkdir(parents=True)
    source_path.write_bytes(b"mp4-source")

    seen: dict = {}

    def fake_render_video(**kwargs):
        seen.update(kwargs)
        kwargs["output_path"].parent.mkdir(parents=True, exist_ok=True)
        kwargs["output_path"].write_bytes(b"rendered")
        assert kwargs["subtitle_path"] is not None
        assert kwargs["subtitle_path"].is_file()
        return {
            "size_bytes": 8,
            "sha256": "8" * 64,
            "duration_seconds": 5.0,
            "profile": "reel-vertical",
        }

    monkeypatch.setattr("app.main.render_video", fake_render_video)
    client = TestClient(app)
    created = client.post(
        "/api/v1/render-jobs",
        json={
            "user_id": str(user_id),
            "media_asset_id": str(asset_id),
            "storyboard_id": str(storyboard_id),
            "idempotency_key": "render-sub-1",
        },
    )
    assert created.status_code == 201, created.text
    rendered = client.post(f"/api/v1/render-jobs/{created.json()['id']}/run")
    assert rendered.status_code == 200, rendered.text
    assert seen["subtitle_path"] is not None

    app.dependency_overrides.clear()
    engine.dispose()
