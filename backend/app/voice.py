"""Piper text-to-speech adapter for script narration.

Piper is a local, offline TTS engine. It must be installed separately with a
voice model (``PIPER_VOICE_MODEL``). When Pi per or the voice model is not
available the API reports ``piper_not_configured`` instead of fabricating
audio.
"""

import importlib.util
import os
import re
import shutil
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class VoiceError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def piper_available(binary: str, voice_model: str) -> bool:
    return bool(voice_model) and Path(voice_model).is_file() and shutil.which(binary) is not None


def synthesize_narration(
    *,
    text: str,
    output_path: Path,
    piper_binary: str,
    voice_model: str,
    timeout_seconds: int = 120,
) -> dict:
    if not text.strip():
        raise VoiceError("empty_narration")
    if not piper_available(piper_binary, voice_model):
        raise VoiceError("piper_not_configured")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        piper_binary,
        "--model",
        voice_model,
        "--output_file",
        str(output_path),
    ]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    try:
        result = subprocess.run(  # fixed argv, never a shell
            command,
            input=text.encode("utf-8"),
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
            shell=False,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise VoiceError("tts_timeout") from exc
    except OSError as exc:
        raise VoiceError("piper_not_configured") from exc
    if result.returncode != 0:
        raise VoiceError("tts_failed")
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise VoiceError("tts_empty_output")
    return {"size_bytes": output_path.stat().st_size, "voice_model": Path(voice_model).name}


def whisper_available(binary: str, model: str) -> bool:
    return bool(model) and Path(model).is_file() and shutil.which(binary) is not None


# ---------------------------------------------------------------------------
# Premium multi-engine TTS
#
# Three open-source engines are supported, selected automatically by language:
# - Kokoro-82M (Apache-licensed weights): fast, high-quality EN/HI voices.
# - Chatterbox Multilingual (MIT): zero-shot voice cloning from a reference
#   clip plus expressive multilingual speech (EN/HI and 20+ others).
# - Piper (local VITS): lightweight CPU fallback and the only option with a
#   Nepali voice; quality is lower than the two engines above.
#
# XTTS-v2 is intentionally not supported: its weights use the Coqui Public
# Model License (non-commercial), which is unsuitable for a commercial SaaS.
# ---------------------------------------------------------------------------

VOICE_ENGINES = {"piper", "kokoro", "chatterbox"}

KOKORO_LANG_CODES = {
    "en": "a",
    "hi": "h",
    "es": "e",
    "fr": "f",
    "it": "i",
    "pt": "p",
    "ja": "j",
    "zh": "z",
}

KOKORO_DEFAULT_VOICES = {
    "en": "af_heart",
    "hi": "hf_alpha",
}

CHATTERBOX_LANGUAGES = {
    "ar", "da", "de", "el", "en", "es", "fi", "fr", "he", "hi", "it", "ja",
    "ko", "ms", "nl", "no", "pl", "pt", "ru", "sv", "sw", "tr", "zh",
}


class VoiceoverRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    engine: str = Field(default="auto", max_length=20)
    voice: str = Field(default="", max_length=80)
    language: str = Field(default="", max_length=16)
    exaggeration: float = Field(default=0.5, ge=0.0, le=2.0)
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    reference_media_asset_id: UUID | None = None


def _base_language(language: str) -> str:
    return re.split(r"[-_]", (language or "").strip().lower(), maxsplit=1)[0]


def engine_available(engine: str, *, piper_binary: str, piper_voice_model: str) -> bool:
    if engine == "piper":
        return piper_available(piper_binary, piper_voice_model)
    if engine == "kokoro":
        return importlib.util.find_spec("kokoro") is not None
    if engine == "chatterbox":
        return importlib.util.find_spec("chatterbox") is not None
    return False


def resolve_engine(
    requested: str,
    language: str,
    *,
    has_reference: bool,
    is_available,
) -> str:
    requested = (requested or "auto").strip().lower()
    if requested in VOICE_ENGINES:
        return requested
    lang = _base_language(language)
    if has_reference:
        return "chatterbox"
    if lang == "ne":
        return "piper"
    if lang in KOKORO_LANG_CODES and is_available("kokoro"):
        return "kokoro"
    if lang in CHATTERBOX_LANGUAGES and is_available("chatterbox"):
        return "chatterbox"
    return "piper"


def _write_wav(samples: Any, output_path: Path, sample_rate: int) -> None:
    if hasattr(samples, "detach"):
        samples = samples.detach().cpu()
    values = samples.tolist() if hasattr(samples, "tolist") else list(samples)
    flat: list[float] = []
    for value in values:
        if isinstance(value, (list, tuple)):
            flat.extend(float(item) for item in value)
        else:
            flat.append(float(value))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frames = b"".join(
        struct.pack("<h", max(-32767, min(32767, int(value * 32767)))) for value in flat
    )
    with wave.open(str(output_path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(frames)


_kokoro_pipelines: dict[str, Any] = {}
_chatterbox_models: dict[str, Any] = {}


def synthesize_kokoro(
    *,
    text: str,
    language: str,
    voice: str,
    speed: float,
    output_path: Path,
) -> dict:
    lang = _base_language(language)
    lang_code = KOKORO_LANG_CODES.get(lang)
    if lang_code is None:
        raise VoiceError("engine_language_unsupported")
    chosen_voice = voice.strip() or KOKORO_DEFAULT_VOICES.get(lang, "")
    if not chosen_voice:
        raise VoiceError("engine_voice_required")
    try:
        from kokoro import KPipeline
    except ImportError as exc:
        raise VoiceError("kokoro_not_configured") from exc

    pipeline = _kokoro_pipelines.get(lang_code)
    if pipeline is None:
        pipeline = KPipeline(lang_code=lang_code)
        _kokoro_pipelines[lang_code] = pipeline

    chunks: list[Any] = []
    for _graphemes, _phonemes, audio in pipeline(text, voice=chosen_voice, speed=speed):
        chunks.append(audio)
    if not chunks:
        raise VoiceError("tts_empty_output")

    flat: list[float] = []
    for chunk in chunks:
        values = chunk.tolist() if hasattr(chunk, "tolist") else list(chunk)
        flat.extend(float(v) for v in values)
    _write_wav(flat, output_path, 24000)
    return {
        "size_bytes": output_path.stat().st_size,
        "engine": "kokoro",
        "voice": chosen_voice,
    }


def synthesize_chatterbox(
    *,
    text: str,
    language: str,
    exaggeration: float,
    reference_path: Path | None,
    device: str,
    output_path: Path,
) -> dict:
    lang = _base_language(language)
    if lang not in CHATTERBOX_LANGUAGES:
        raise VoiceError("engine_language_unsupported")
    try:
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    except ImportError as exc:
        raise VoiceError("chatterbox_not_configured") from exc

    model = _chatterbox_models.get(device)
    if model is None:
        model = ChatterboxMultilingualTTS.from_pretrained(device=device, t3_model="v3")
        _chatterbox_models[device] = model

    kwargs: dict[str, Any] = {"language_id": lang, "exaggeration": exaggeration}
    if reference_path is not None:
        kwargs["audio_prompt_path"] = str(reference_path)
    wav_tensor = model.generate(text, **kwargs)
    sample_rate = int(getattr(model, "sr", 24000) or 24000)
    _write_wav(wav_tensor, output_path, sample_rate)
    return {
        "size_bytes": output_path.stat().st_size,
        "engine": "chatterbox",
        "voice": "reference-clone" if reference_path else "default",
    }


def synthesize_with_engine(
    *,
    engine: str,
    text: str,
    language: str,
    output_path: Path,
    voice: str = "",
    reference_path: Path | None = None,
    exaggeration: float = 0.5,
    speed: float = 1.0,
    device: str = "cpu",
    piper_binary: str = "piper",
    piper_voice_model: str = "",
    timeout_seconds: int = 120,
) -> dict:
    if not text.strip():
        raise VoiceError("empty_narration")
    if engine == "kokoro":
        return synthesize_kokoro(
            text=text,
            language=language,
            voice=voice,
            speed=speed,
            output_path=output_path,
        )
    if engine == "chatterbox":
        return synthesize_chatterbox(
            text=text,
            language=language,
            exaggeration=exaggeration,
            reference_path=reference_path,
            device=device,
            output_path=output_path,
        )
    if engine == "piper":
        metadata = synthesize_narration(
            text=text,
            output_path=output_path,
            piper_binary=piper_binary,
            voice_model=piper_voice_model,
            timeout_seconds=timeout_seconds,
        )
        return {**metadata, "engine": "piper", "voice": Path(piper_voice_model).name}
    raise VoiceError("unsupported_voice_engine")


_SRT_TIME = re.compile(r"(\d+):(\d+):(\d+),(\d+)\s*-->\s*(\d+):(\d+):(\d+),(\d+)")


def _srt_seconds(groups: tuple[str, ...], offset: int) -> float:
    hours, minutes, seconds, millis = (int(groups[offset + i]) for i in range(4))
    return hours * 3600 + minutes * 60 + seconds + millis / 1000.0


def parse_srt(text: str) -> list[dict[str, Any]]:
    """Parse SRT cues into storyboard-shaped scenes for ASS generation."""

    scenes: list[dict[str, Any]] = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [line for line in block.splitlines() if line.strip()]
        if len(lines) < 2:
            continue
        match = _SRT_TIME.search(lines[1]) if lines[0].strip().isdigit() else _SRT_TIME.search(lines[0])
        if not match:
            continue
        cue_text = " ".join(lines[2:] if lines[0].strip().isdigit() else lines[1:]).strip()
        if not cue_text:
            continue
        start = _srt_seconds(match.groups(), 0)
        end = _srt_seconds(match.groups(), 4)
        if end <= start:
            end = start + 0.5
        scenes.append(
            {
                "start_seconds": start,
                "end_seconds": end,
                "visual_description": "",
                "on_screen_text": cue_text,
            }
        )
    return scenes


def transcribe_media(
    *,
    media_path: Path,
    output_ass_path: Path,
    whisper_binary: str,
    whisper_model: str,
    language: str = "auto",
    timeout_seconds: int = 300,
) -> dict:
    """Transcribe media with whisper.cpp and write an ASS subtitle file."""

    if not media_path.is_file():
        raise VoiceError("media_asset_missing")
    if not whisper_available(whisper_binary, whisper_model):
        raise VoiceError("whisper_not_configured")

    from app.rendering import build_ass_subtitles

    output_ass_path.parent.mkdir(parents=True, exist_ok=True)
    srt_base = output_ass_path.with_name(f"{output_ass_path.stem}.whisper")
    command = [
        whisper_binary,
        "-m",
        whisper_model,
        "-f",
        str(media_path),
        "-osrt",
        "-of",
        str(srt_base),
    ]
    if language and language != "auto":
        command += ["-l", language]
    try:
        result = subprocess.run(  # fixed argv, never a shell
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise VoiceError("transcription_timeout") from exc
    except OSError as exc:
        raise VoiceError("whisper_not_configured") from exc
    if result.returncode != 0:
        raise VoiceError("transcription_failed")

    srt_path = Path(f"{srt_base}.srt")
    if not srt_path.is_file():
        raise VoiceError("transcription_failed")
    scenes = parse_srt(srt_path.read_text(encoding="utf-8", errors="replace"))
    srt_path.unlink(missing_ok=True)
    if not scenes:
        raise VoiceError("transcription_empty")
    build_ass_subtitles(scenes, output_ass_path)
    return {
        "size_bytes": output_ass_path.stat().st_size,
        "cue_count": len(scenes),
        "model": Path(whisper_model).name,
    }
