"""Shared render execution used by the HTTP endpoint and the worker."""

import hashlib
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.models import MediaAsset, RenderJob, Storyboard, User
from app.rendering import RenderError, build_ass_subtitles, render_video

settings = get_settings()

RENDER_ERROR_HTTP_STATUS = {
    "ffmpeg_unavailable": 503,
    "ffprobe_unavailable": 503,
    "render_capacity_reached": 429,
    "render_timeout": 504,
}


class RenderExecutionError(Exception):
    def __init__(self, code: str, http_status: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.http_status = http_status or RENDER_ERROR_HTTP_STATUS.get(code, 500)


async def execute_render_job(
    db: Session,
    job: RenderJob,
    user: User,
    *,
    render_fn: Callable | None = None,
) -> RenderJob:
    render_fn = render_fn or render_video

    if job.status == "succeeded":
        return job
    if job.status == "running":
        raise RenderExecutionError("render_already_running", http_status=409)
    if job.status not in {"queued", "failed"}:
        raise RenderExecutionError("invalid_render_state", http_status=409)

    source = db.get(MediaAsset, job.source_media_asset_id)
    if not source or source.user_id != user.id:
        raise RenderExecutionError("source_media_not_found", http_status=404)
    if source.rights_status != "user_confirmed":
        raise RenderExecutionError("media_rights_not_confirmed", http_status=409)

    asset_root = settings.media_storage_path.resolve()
    input_path = (asset_root / source.storage_key).resolve()
    if not input_path.is_relative_to(asset_root) or not input_path.is_file():
        raise RenderExecutionError("source_media_file_missing", http_status=409)

    voiceover_path: Path | None = None
    if job.voiceover_media_asset_id:
        voiceover_asset = db.get(MediaAsset, job.voiceover_media_asset_id)
        if not voiceover_asset or voiceover_asset.user_id != user.id:
            raise RenderExecutionError("voiceover_asset_not_found", http_status=404)
        candidate = (asset_root / voiceover_asset.storage_key).resolve()
        if not candidate.is_relative_to(asset_root) or not candidate.is_file():
            raise RenderExecutionError("voiceover_asset_unavailable", http_status=409)
        voiceover_path = candidate

    subtitle_path: Path | None = None
    if job.storyboard_id:
        storyboard = db.get(Storyboard, job.storyboard_id)
        if storyboard and storyboard.scenes:
            subtitle_path = settings.media_storage_path / f"renders/{job.id}.ass"
            build_ass_subtitles(storyboard.scenes, subtitle_path)

    output_key = f"renders/{job.id}.mp4"
    output_path = settings.media_storage_path / output_key
    job.status = "running"
    job.started_at = datetime.now(UTC)
    job.completed_at = None
    job.attempts += 1
    job.progress = 5
    job.error_data = None
    db.commit()

    try:
        metadata = await run_in_threadpool(
            render_fn,
            input_path=input_path,
            output_path=output_path,
            profile_name=job.profile,
            max_duration_seconds=job.max_duration_seconds,
            timeout_seconds=job.timeout_seconds,
            max_output_bytes=job.max_output_bytes,
            threads=settings.render_threads,
            ffmpeg_binary=settings.ffmpeg_binary,
            ffprobe_binary=settings.ffprobe_binary,
            max_concurrency=settings.render_max_concurrency,
            subtitle_path=subtitle_path,
            voiceover_path=voiceover_path,
        )
    except RenderError as exc:
        output_path.unlink(missing_ok=True)
        failed_job = db.get(RenderJob, job.id) or job
        failed_job.status = "failed"
        failed_job.progress = 0
        failed_job.error_data = {"error": exc.code}
        if exc.detail:
            failed_job.error_data["detail"] = exc.detail[:1000]
        failed_job.completed_at = datetime.now(UTC)
        db.commit()
        raise RenderExecutionError(exc.code) from exc
    except Exception as exc:
        db.rollback()
        output_path.unlink(missing_ok=True)
        failed_job = db.get(RenderJob, job.id)
        if failed_job:
            failed_job.status = "failed"
            failed_job.progress = 0
            failed_job.error_data = {"error": "render_worker_failed"}
            failed_job.completed_at = datetime.now(UTC)
            db.commit()
        raise RenderExecutionError("render_worker_failed", http_status=500) from exc

    existing_asset = db.query(MediaAsset).filter(
        MediaAsset.user_id == user.id,
        MediaAsset.sha256 == metadata["sha256"],
    ).first()
    if existing_asset:
        output_path.unlink(missing_ok=True)
        output_asset = existing_asset
    else:
        output_asset = MediaAsset(
            id=uuid4(),
            user_id=user.id,
            original_filename=f"{Path(source.original_filename).stem}-vertical.mp4",
            content_type="video/mp4",
            size_bytes=metadata["size_bytes"],
            sha256=metadata["sha256"],
            storage_key=output_key,
            provenance="rendered",
            rights_status=source.rights_status,
            rights_note=f"Derived from user-confirmed source media asset {source.id}.",
        )
        db.add(output_asset)

    completed_job = db.get(RenderJob, job.id) or job
    completed_job.output_media_asset_id = output_asset.id
    completed_job.output_size_bytes = metadata["size_bytes"]
    completed_job.output_sha256 = metadata["sha256"]
    completed_job.output_duration_seconds = metadata["duration_seconds"]
    completed_job.status = "succeeded"
    completed_job.progress = 100
    completed_job.completed_at = datetime.now(UTC)
    db.commit()
    db.refresh(completed_job)
    return completed_job


def sha256_file(path: Path) -> str:
    """Hash large media files with bounded memory instead of reading them whole."""
    digest = hashlib.sha256()
    with path.open("rb") as media_file:
        for chunk in iter(lambda: media_file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
