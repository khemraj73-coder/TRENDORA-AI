"""Piper text-to-speech adapter for script narration.

Piper is a local, offline TTS engine. It must be installed separately with a
voice model (``PIPER_VOICE_MODEL``). When Pi per or the voice model is not
available the API reports ``piper_not_configured`` instead of fabricating
audio.
"""

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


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
    try:
        result = subprocess.run(  # fixed argv, never a shell
            command,
            input=text,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
            shell=False,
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

    srt_path = srt_base.with_suffix(".srt")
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
