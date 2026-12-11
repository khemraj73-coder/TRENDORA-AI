"""Shared voiceover generation used by the API and worker executor."""

import hashlib
from collections.abc import Callable
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.models import MediaAsset, Script, User
from app.voice import (
    VOICE_ENGINES,
    VoiceError,
    engine_available,
    resolve_engine,
    synthesize_with_engine,
)

settings = get_settings()


class VoiceoverGenerationError(Exception):
    def __init__(self, code: str, http_status: int) -> None:
        super().__init__(code)
        self.code = code
        self.http_status = http_status


ERROR_STATUS = {
    "piper_not_configured": 503,
    "kokoro_not_configured": 503,
    "chatterbox_not_configured": 503,
    "engine_language_unsupported": 422,
    "engine_voice_required": 422,
    "unsupported_voice_engine": 422,
    "tts_timeout": 504,
}


async def generate_voiceover_asset(
    db: Session,
    user: User,
    script: Script,
    *,
    engine: str = "auto",
    voice: str = "",
    language: str = "",
    exaggeration: float = 0.5,
    speed: float = 1.0,
    reference_media_asset_id: UUID | None = None,
    synthesize_fn: Callable | None = None,
) -> MediaAsset:
    synthesize_fn = synthesize_fn or synthesize_with_engine

    if engine != "auto" and engine not in VOICE_ENGINES:
        raise VoiceoverGenerationError("unsupported_voice_engine", 422)
    resolved_language = language or script.language

    reference_path: Path | None = None
    if reference_media_asset_id:
        reference_asset = db.get(MediaAsset, reference_media_asset_id)
        if not reference_asset or reference_asset.user_id != user.id:
            raise VoiceoverGenerationError("reference_asset_not_found", 404)
        asset_root = settings.media_storage_path.resolve()
        candidate = (asset_root / reference_asset.storage_key).resolve()
        if not candidate.is_relative_to(asset_root) or not candidate.is_file():
            raise VoiceoverGenerationError("reference_asset_unavailable", 409)
        reference_path = candidate

    def _available(engine_name: str) -> bool:
        return engine_available(
            engine_name,
            piper_binary=settings.piper_binary,
            piper_voice_model=settings.piper_voice_model,
        )

    resolved_engine = resolve_engine(
        engine,
        resolved_language,
        has_reference=reference_path is not None,
        is_available=_available,
    )
    if not _available(resolved_engine):
        raise VoiceoverGenerationError(f"{resolved_engine}_not_configured", 503)

    voiceover_id = uuid4()
    storage_key = f"voiceovers/{voiceover_id}.wav"
    output_path = settings.media_storage_path / storage_key
    try:
        metadata = await run_in_threadpool(
            synthesize_fn,
            engine=resolved_engine,
            text=script.narration,
            language=resolved_language,
            output_path=output_path,
            voice=voice,
            reference_path=reference_path,
            exaggeration=exaggeration,
            speed=speed,
            device=settings.tts_device,
            piper_binary=settings.piper_binary,
            piper_voice_model=settings.piper_voice_model,
            timeout_seconds=settings.tts_timeout_seconds,
        )
    except VoiceError as exc:
        output_path.unlink(missing_ok=True)
        raise VoiceoverGenerationError(
            exc.code, ERROR_STATUS.get(exc.code, 502)
        ) from exc

    digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
    asset = MediaAsset(
        id=voiceover_id,
        user_id=user.id,
        original_filename=f"{Path(script.topic).stem or 'script'}-voiceover.wav",
        content_type="audio/wav",
        size_bytes=metadata["size_bytes"],
        sha256=digest,
        storage_key=storage_key,
        provenance="voiceover",
        rights_status="user_confirmed",
        rights_note=(
            f"Generated from user-owned script narration with the local "
            f"{metadata.get('engine', resolved_engine)} TTS engine "
            f"(voice: {metadata.get('voice', 'default')})."
        ),
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return asset
