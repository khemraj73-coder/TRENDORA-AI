import hashlib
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
from app.render_service import sha256_file
from app.rendering import (
    PROFILES,
    RenderError,
    build_ffmpeg_command,
    render_video,
    validate_output,
)

FFMPEG_AVAILABLE = shutil.which(settings.ffmpeg_binary) is not None


def _probe(
    *,
    width: int = 1080,
    height: int = 1920,
    fps: str = "30/1",
    duration: str = "30.0",
    video_codec: str = "h264",
    audio_codec: str = "aac",
) -> dict:
    return {
        "streams": [
            {
                "codec_type": "video",
                "codec_name": video_codec,
                "width": width,
                "height": height,
                "avg_frame_rate": fps,
                "r_frame_rate": fps,
            },
            {"codec_type": "audio", "codec_name": audio_codec},
        ],
        "format": {"duration": duration},
    }


def test_ffmpeg_command_is_bounded_and_vertical(tmp_path) -> None:
    command = build_ffmpeg_command(
        ffmpeg_binary="ffmpeg",
        input_path=tmp_path / "in.mp4",
        output_path=tmp_path / "out.mp4",
        profile=PROFILES["reel-vertical"],
        max_duration_seconds=60,
        max_output_bytes=100_000_000,
        threads=2,
    )
    assert command[0] == "ffmpeg"
    assert "shell" not in command
    filter_chain = command[command.index("-vf") + 1]
    assert "scale=1080:1920" in filter_chain
    assert "pad=1080:1920" in filter_chain
    assert "fps=30" in filter_chain
    assert command[command.index("-t") + 1] == "60"
    assert command[command.index("-fs") + 1] == "100000000"
    assert command[command.index("-threads") + 1] == "2"
    assert command[command.index("-c:v") + 1] == "libx264"
    assert command[command.index("-c:a") + 1] == "aac"


def test_validate_output_accepts_expected_profile() -> None:
    metadata = validate_output(
        _probe(),
        profile=PROFILES["reel-vertical"],
        max_duration_seconds=60,
        max_output_bytes=1_000_000,
        actual_size_bytes=500_000,
    )
    assert metadata["width"] == 1080
    assert metadata["height"] == 1920
    assert metadata["duration_seconds"] == 30.0
    assert metadata["audio_codec"] == "aac"


@pytest.mark.parametrize(
    ("probe", "size", "expected_code"),
    [
        (_probe(width=720), 1000, "render_output_dimensions_mismatch"),
        (_probe(video_codec="hevc"), 1000, "render_output_codec_mismatch"),
        (_probe(audio_codec="opus"), 1000, "render_output_audio_codec_mismatch"),
        (_probe(duration="120.0"), 1000, "render_output_too_long"),
        (_probe(), 2_000_000, "render_output_too_large"),
    ],
)
def test_validate_output_rejects_invalid_results(probe, size, expected_code) -> None:
    with pytest.raises(RenderError) as exc_info:
        validate_output(
            probe,
            profile=PROFILES["reel-vertical"],
            max_duration_seconds=60,
            max_output_bytes=1_000_000,
            actual_size_bytes=size,
        )
    assert exc_info.value.code == expected_code


def test_render_job_lifecycle_requires_rights_and_is_bounded(tmp_path, monkeypatch) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'renders.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as session:
            yield session

    media_root = tmp_path / "storage"
    monkeypatch.setattr(settings, "media_storage_path", media_root)
    monkeypatch.setattr(settings, "render_max_duration_seconds", 45)
    monkeypatch.setattr(settings, "render_timeout_seconds", 120)
    monkeypatch.setattr(settings, "render_max_output_bytes", 50_000_000)
    app.dependency_overrides[get_db] = override_db

    with Session(engine) as session:
        user = User(
            id=uuid4(),
            email="render-owner@example.com",
            display_name="Render Owner",
            password_hash="test",
            is_active=True,
        )
        asset = MediaAsset(
            id=uuid4(),
            user_id=user.id,
            original_filename="source.mp4",
            content_type="video/mp4",
            size_bytes=16,
            sha256="b" * 64,
            storage_key="media/source.mp4",
        )
        session.add_all([user, asset])
        session.commit()
        user_id, asset_id = user.id, asset.id
        app.dependency_overrides[require_user] = lambda: User(
            id=user_id,
            email="render-owner@example.com",
            display_name="Render Owner",
            is_active=True,
        )

    source_path = media_root / "media/source.mp4"
    source_path.parent.mkdir(parents=True)
    source_path.write_bytes(b"mp4-source-content")

    calls: list[dict] = []

    def fake_render_video(**kwargs):
        calls.append(kwargs)
        kwargs["output_path"].parent.mkdir(parents=True, exist_ok=True)
        kwargs["output_path"].write_bytes(b"rendered-mp4")
        return {
            "size_bytes": 12,
            "sha256": "c" * 64,
            "duration_seconds": 30.0,
            "profile": "reel-vertical",
        }

    monkeypatch.setattr("app.main.render_video", fake_render_video)
    client = TestClient(app)

    unconfirmed = client.post(
        "/api/v1/render-jobs",
        json={
            "user_id": str(user_id),
            "media_asset_id": str(asset_id),
            "idempotency_key": "render-1",
        },
    )
    assert unconfirmed.status_code == 409
    assert unconfirmed.json()["detail"]["error"] == "media_rights_not_confirmed"

    confirmed = client.post(
        f"/api/v1/media-assets/{asset_id}/rights-confirmation",
        json={"confirmed": True, "license_note": "I own this source video"},
    )
    assert confirmed.status_code == 200

    created = client.post(
        "/api/v1/render-jobs",
        json={
            "user_id": str(user_id),
            "media_asset_id": str(asset_id),
            "idempotency_key": "render-1",
        },
    )
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["status"] == "queued"
    assert job["profile"] == "reel-vertical"
    assert job["max_duration_seconds"] == 45
    assert job["timeout_seconds"] == 120
    assert job["max_output_bytes"] == 50_000_000
    job_id = job["id"]

    duplicate = client.post(
        "/api/v1/render-jobs",
        json={
            "user_id": str(user_id),
            "media_asset_id": str(asset_id),
            "idempotency_key": "render-1",
        },
    )
    assert duplicate.status_code == 201
    assert duplicate.json()["id"] == job_id

    listed = client.get("/api/v1/render-jobs")
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    rendered = client.post(f"/api/v1/render-jobs/{job_id}/run")
    assert rendered.status_code == 200, rendered.text
    result = rendered.json()
    assert result["status"] == "succeeded"
    assert result["progress"] == 100
    assert result["attempts"] == 1
    assert result["output_media_asset_id"]
    assert result["output_size_bytes"] == 12
    assert result["output_sha256"] == "c" * 64
    assert result["output_duration_seconds"] == 30.0
    assert calls[0]["max_duration_seconds"] == 45
    assert calls[0]["max_output_bytes"] == 50_000_000
    assert calls[0]["profile_name"] == "reel-vertical"

    again = client.post(f"/api/v1/render-jobs/{job_id}/run")
    assert again.status_code == 200
    assert len(calls) == 1

    assets = client.get("/api/v1/media-assets")
    assert assets.status_code == 200
    rendered_assets = [
        item for item in assets.json() if item["provenance"] == "rendered"
    ]
    assert len(rendered_assets) == 1
    assert rendered_assets[0]["rights_status"] == "user_confirmed"

    def failing_render_video(**kwargs):
        raise RenderError("ffmpeg_unavailable")

    monkeypatch.setattr("app.main.render_video", failing_render_video)
    second = client.post(
        "/api/v1/render-jobs",
        json={
            "user_id": str(user_id),
            "media_asset_id": str(asset_id),
            "idempotency_key": "render-2",
        },
    )
    assert second.status_code == 201
    failed = client.post(f"/api/v1/render-jobs/{second.json()['id']}/run")
    assert failed.status_code == 503
    assert failed.json()["detail"]["error"] == "ffmpeg_unavailable"
    failed_job = client.get(f"/api/v1/render-jobs/{second.json()['id']}").json()
    assert failed_job["status"] == "failed"
    assert failed_job["error"]["error"] == "ffmpeg_unavailable"

    app.dependency_overrides.clear()
    engine.dispose()


@pytest.mark.skipif(
    not FFMPEG_AVAILABLE, reason="FFmpeg/ffprobe are not installed on this host"
)
def test_real_ffmpeg_render_produces_verified_vertical_mp4(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    ffmpeg = settings.ffmpeg_binary
    subprocess.run(
        [
            ffmpeg,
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
            "1",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(source),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    output = tmp_path / "rendered.mp4"
    result = render_video(
        input_path=source,
        output_path=output,
        profile_name="reel-vertical",
        max_duration_seconds=5,
        timeout_seconds=60,
        max_output_bytes=50_000_000,
        threads=1,
        ffmpeg_binary=settings.ffmpeg_binary,
        ffprobe_binary=settings.ffprobe_binary,
        max_concurrency=1,
    )
    assert output.is_file()
    assert result["width"] == 1080
    assert result["height"] == 1920
    assert result["video_codec"] == "h264"
    assert result["audio_codec"] == "aac"
    assert result["duration_seconds"] <= 5.5
    assert result["size_bytes"] == output.stat().st_size


def test_render_job_is_scoped_to_owner(tmp_path, monkeypatch) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'render-scope.sqlite3'}",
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
        owner = User(
            id=uuid4(),
            email="owner@example.com",
            display_name="Owner",
            password_hash="test",
            is_active=True,
        )
        stranger = User(
            id=uuid4(),
            email="stranger@example.com",
            display_name="Stranger",
            password_hash="test",
            is_active=True,
        )
        asset = MediaAsset(
            id=uuid4(),
            user_id=owner.id,
            original_filename="private.mp4",
            content_type="video/mp4",
            size_bytes=10,
            sha256="d" * 64,
            storage_key="media/private.mp4",
            rights_status="user_confirmed",
        )
        session.add_all([owner, stranger, asset])
        session.commit()
        owner_id, stranger_id, asset_id = owner.id, stranger.id, asset.id

    client = TestClient(app)
    app.dependency_overrides[require_user] = lambda: User(
        id=owner_id,
        email="owner@example.com",
        display_name="Owner",
        is_active=True,
    )
    created = client.post(
        "/api/v1/render-jobs",
        json={
            "user_id": str(owner_id),
            "media_asset_id": str(asset_id),
            "idempotency_key": "private-render",
        },
    )
    assert created.status_code == 201
    job_id = created.json()["id"]

    app.dependency_overrides[require_user] = lambda: User(
        id=stranger_id,
        email="stranger@example.com",
        display_name="Stranger",
        is_active=True,
    )
    hidden = client.get(f"/api/v1/render-jobs/{job_id}")
    assert hidden.status_code == 404
    hidden_run = client.post(f"/api/v1/render-jobs/{job_id}/run")
    assert hidden_run.status_code == 404

    app.dependency_overrides.clear()
    engine.dispose()

def test_sha256_file_streams_large_media_with_stable_digest(tmp_path) -> None:
    media = tmp_path / "large-render.bin"
    payload = (b"trendora-media-chunk-" * 100_000) + b"end"
    media.write_bytes(payload)
    assert sha256_file(media) == hashlib.sha256(payload).hexdigest()
