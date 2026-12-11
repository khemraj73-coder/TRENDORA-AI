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
from app.models import Base, MediaAsset, User
from app.rendering import PROFILES, build_ffmpeg_command, render_video
from app.voice import parse_srt

FFMPEG_AVAILABLE = shutil.which(settings.ffmpeg_binary) is not None


def test_ffmpeg_command_mixes_voiceover(tmp_path) -> None:
    command = build_ffmpeg_command(
        ffmpeg_binary="ffmpeg",
        input_path=tmp_path / "in.mp4",
        output_path=tmp_path / "out.mp4",
        profile=PROFILES["reel-vertical"],
        max_duration_seconds=60,
        max_output_bytes=100_000_000,
        threads=1,
        voiceover_path=tmp_path / "voice.wav",
    )
    assert command.count("-i") == 2
    assert "1:a:0" in command
    assert "apad" in command


def test_parse_srt_cues() -> None:
    text = """1
00:00:00,000 --> 00:00:02,500
Hello world

2
00:00:03,000 --> 00:00:05,000
Second
cue line
"""
    scenes = parse_srt(text)
    assert len(scenes) == 2
    assert scenes[0]["start_seconds"] == 0.0
    assert scenes[0]["end_seconds"] == 2.5
    assert scenes[0]["on_screen_text"] == "Hello world"
    assert scenes[1]["on_screen_text"] == "Second cue line"


@pytest.mark.skipif(not FFMPEG_AVAILABLE, reason="FFmpeg is not installed")
def test_real_render_mixes_voiceover_audio(tmp_path) -> None:
    video = tmp_path / "clip.mp4"
    voice = tmp_path / "voice.wav"
    subprocess.run(
        [
            settings.ffmpeg_binary, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=size=320x240:rate=30",
            "-f", "lavfi", "-i", "sine=frequency=220",
            "-t", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            str(video),
        ],
        check=True, capture_output=True, text=True, timeout=60,
    )
    subprocess.run(
        [
            settings.ffmpeg_binary, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "sine=frequency=880",
            "-t", "1", "-c:a", "pcm_s16le",
            str(voice),
        ],
        check=True, capture_output=True, text=True, timeout=60,
    )
    output = tmp_path / "mixed.mp4"
    result = render_video(
        input_path=video,
        output_path=output,
        profile_name="reel-vertical",
        max_duration_seconds=5,
        timeout_seconds=60,
        max_output_bytes=50_000_000,
        threads=1,
        ffmpeg_binary=settings.ffmpeg_binary,
        ffprobe_binary=settings.ffprobe_binary,
        voiceover_path=voice,
    )
    assert result["audio_codec"] == "aac"
    assert output.is_file()


def test_render_job_with_voiceover_requires_owned_voice_asset(tmp_path, monkeypatch) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'vo.sqlite3'}",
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
            email="vo-owner@example.com",
            display_name="VO Owner",
            password_hash="test",
            is_active=True,
        )
        source = MediaAsset(
            id=uuid4(),
            user_id=user.id,
            original_filename="clip.mp4",
            content_type="video/mp4",
            size_bytes=10,
            sha256="1" * 64,
            storage_key="media/clip.mp4",
            rights_status="user_confirmed",
        )
        voiceover = MediaAsset(
            id=uuid4(),
            user_id=user.id,
            original_filename="narration.wav",
            content_type="audio/wav",
            size_bytes=10,
            sha256="2" * 64,
            storage_key="voiceovers/narration.wav",
            provenance="voiceover",
            rights_status="user_confirmed",
        )
        session.add_all([user, source, voiceover])
        session.commit()
        user_id, source_id, voice_id = user.id, source.id, voiceover.id
        app.dependency_overrides[require_user] = lambda: User(
            id=user_id,
            email="vo-owner@example.com",
            display_name="VO Owner",
            is_active=True,
        )

    for relative, payload in [
        ("media/clip.mp4", b"mp4"),
        ("voiceovers/narration.wav", b"wav"),
    ]:
        path = media_root / relative
        path.parent.mkdir(parents=True)
        path.write_bytes(payload)

    seen: dict = {}

    def fake_render_video(**kwargs):
        seen.update(kwargs)
        kwargs["output_path"].parent.mkdir(parents=True, exist_ok=True)
        kwargs["output_path"].write_bytes(b"rendered")
        return {
            "size_bytes": 8,
            "sha256": "3" * 64,
            "duration_seconds": 5.0,
            "profile": "reel-vertical",
        }

    monkeypatch.setattr("app.main.render_video", fake_render_video)
    client = TestClient(app)

    bad = client.post(
        "/api/v1/render-jobs",
        json={
            "user_id": str(user_id),
            "media_asset_id": str(source_id),
            "voiceover_media_asset_id": str(source_id),
            "idempotency_key": "vo-bad",
        },
    )
    assert bad.status_code == 422

    created = client.post(
        "/api/v1/render-jobs",
        json={
            "user_id": str(user_id),
            "media_asset_id": str(source_id),
            "voiceover_media_asset_id": str(voice_id),
            "idempotency_key": "vo-good",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["voiceover_media_asset_id"] == str(voice_id)

    rendered = client.post(f"/api/v1/render-jobs/{created.json()['id']}/run")
    assert rendered.status_code == 200, rendered.text
    assert seen["voiceover_path"] is not None
    assert seen["voiceover_path"].name == "narration.wav"

    app.dependency_overrides.clear()
    engine.dispose()


def test_transcribe_endpoint_gated_and_mocked(tmp_path, monkeypatch) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'whisper.sqlite3'}",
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
            email="whisper-owner@example.com",
            display_name="Whisper Owner",
            password_hash="test",
            is_active=True,
        )
        asset = MediaAsset(
            id=uuid4(),
            user_id=user.id,
            original_filename="talk.mp4",
            content_type="video/mp4",
            size_bytes=10,
            sha256="4" * 64,
            storage_key="media/talk.mp4",
            rights_status="user_confirmed",
        )
        session.add_all([user, asset])
        session.commit()
        user_id, asset_id = user.id, asset.id
        app.dependency_overrides[require_user] = lambda: User(
            id=user_id,
            email="whisper-owner@example.com",
            display_name="Whisper Owner",
            is_active=True,
        )

    path = media_root / "media/talk.mp4"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"mp4")

    monkeypatch.setattr("app.main.whisper_available", lambda binary, model: False)
    client = TestClient(app)
    gated = client.post(f"/api/v1/media-assets/{asset_id}/transcribe-subtitles")
    assert gated.status_code == 503
    assert gated.json()["detail"]["error"] == "whisper_not_configured"

    monkeypatch.setattr("app.main.whisper_available", lambda binary, model: True)

    def fake_transcribe(**kwargs):
        kwargs["output_ass_path"].parent.mkdir(parents=True, exist_ok=True)
        kwargs["output_ass_path"].write_text("[Script Info]\n", encoding="utf-8")
        return {"size_bytes": 14, "cue_count": 3, "model": "fake.gguf"}

    monkeypatch.setattr("app.main.transcribe_media", fake_transcribe)
    created = client.post(f"/api/v1/media-assets/{asset_id}/transcribe-subtitles")
    assert created.status_code == 201, created.text
    assert created.json()["provenance"] == "transcript_subtitles"
    assert created.json()["content_type"] == "text/x-ass"

    app.dependency_overrides.clear()
    engine.dispose()
