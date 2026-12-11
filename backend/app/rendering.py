"""Bounded FFmpeg rendering for vertical short-form video.

The renderer only turns a user-owned, rights-confirmed source file into a new
vertical MP4. It does not download media, synthesise speech, or claim that a
generated asset is licensed. Every render is duration, size, thread, and
concurrency bounded, and the output is re-probed before it is accepted.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RenderError(Exception):
    """A rendering failure with a stable, client-safe error code."""

    def __init__(self, code: str, detail: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class RenderProfile:
    name: str
    width: int
    height: int
    fps: int
    video_codec: str = "libx264"
    audio_codec: str = "aac"
    pixel_format: str = "yuv420p"
    crf: int = 23
    preset: str = "veryfast"
    audio_bitrate: str = "128k"


PROFILES: dict[str, RenderProfile] = {
    "reel-vertical": RenderProfile(
        name="reel-vertical",
        width=1080,
        height=1920,
        fps=30,
    ),
    "shorts-vertical": RenderProfile(
        name="shorts-vertical",
        width=1080,
        height=1920,
        fps=30,
    ),
}


class RenderJobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    media_asset_id: UUID
    storyboard_id: UUID | None = None
    voiceover_media_asset_id: UUID | None = None
    profile: str = Field(default="reel-vertical", max_length=40)
    idempotency_key: str = Field(min_length=1, max_length=128)


_slot_lock = threading.Lock()
_render_slots: dict[int, threading.BoundedSemaphore] = {}


def _acquire_render_slot(limit: int) -> threading.BoundedSemaphore:
    with _slot_lock:
        slot = _render_slots.setdefault(limit, threading.BoundedSemaphore(limit))
    if not slot.acquire(blocking=False):
        raise RenderError("render_capacity_reached")
    return slot


def _profile(name: str) -> RenderProfile:
    try:
        return PROFILES[name]
    except KeyError as exc:
        raise RenderError("unsupported_render_profile") from exc


def _ass_timestamp(seconds: float) -> str:
    total_centiseconds = round(max(0.0, seconds) * 100)
    hours, remainder = divmod(total_centiseconds, 360000)
    minutes, remainder = divmod(remainder, 6000)
    secs, centiseconds = divmod(remainder, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centiseconds:02d}"


def build_ass_subtitles(scenes: list[dict[str, Any]], output_path: Path) -> Path:
    """Generate an ASS subtitle file from storyboard on-screen text."""

    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Default,Arial,54,&H00FFFFFF,&H0000FFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,3,1,2,48,48,64,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for scene in scenes:
        text = str(scene.get("on_screen_text") or "").strip()
        if not text:
            continue
        start = _ass_timestamp(float(scene.get("start_seconds") or 0))
        end = _ass_timestamp(max(float(scene.get("start_seconds") or 0) + 0.5, float(scene.get("end_seconds") or 0)))
        escaped = text.replace("\\", "").replace("\n", " ").replace("{", "").replace("}", "")
        lines.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{escaped}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output_path


def _escape_subtitle_filter_path(path: Path) -> str:
    normalized = str(path.resolve()).replace("\\", "/")
    return normalized.replace(":", "\\:").replace("'", "\\'")


def build_ffmpeg_command(
    *,
    ffmpeg_binary: str,
    input_path: Path,
    output_path: Path,
    profile: RenderProfile,
    max_duration_seconds: int,
    max_output_bytes: int,
    threads: int,
    subtitle_path: Path | None = None,
    voiceover_path: Path | None = None,
) -> list[str]:
    filter_chain = (
        f"scale={profile.width}:{profile.height}:force_original_aspect_ratio=decrease,"
        f"pad={profile.width}:{profile.height}:(ow-iw)/2:(oh-ih)/2:color=black,"
        f"fps={profile.fps}"
    )
    if subtitle_path is not None:
        filter_chain += f",subtitles='{_escape_subtitle_filter_path(subtitle_path)}'"

    inputs: list[str] = ["-i", str(input_path)]
    audio_map = "0:a:0?"
    audio_pad: list[str] = []
    if voiceover_path is not None:
        inputs += ["-i", str(voiceover_path)]
        audio_map = "1:a:0"
        audio_pad = ["-af", "apad", "-shortest"]
    return [
        ffmpeg_binary,
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "error",
        "-y",
        *inputs,
        "-t",
        str(max_duration_seconds),
        "-map",
        "0:v:0",
        "-map",
        audio_map,
        *audio_pad,
        "-vf",
        filter_chain,
        "-c:v",
        profile.video_codec,
        "-preset",
        profile.preset,
        "-crf",
        str(profile.crf),
        "-pix_fmt",
        profile.pixel_format,
        "-c:a",
        profile.audio_codec,
        "-b:a",
        profile.audio_bitrate,
        "-ar",
        "48000",
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        "-map_metadata",
        "-1",
        "-threads",
        str(threads),
        "-fs",
        str(max_output_bytes),
        str(output_path),
    ]


def _run(
    command: list[str],
    *,
    timeout_seconds: int,
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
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
        raise RenderError("render_timeout") from exc
    except OSError as exc:
        raise RenderError("ffmpeg_unavailable", str(exc)) from exc


def probe_media(ffprobe_binary: str, path: Path) -> dict[str, Any]:
    if shutil.which(ffprobe_binary) is None:
        raise RenderError("ffprobe_unavailable")
    command = [
        ffprobe_binary,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    result = _run(command, timeout_seconds=30)
    if result.returncode != 0:
        raise RenderError("probe_failed", _stderr_tail(result.stderr))
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RenderError("probe_failed", "ffprobe returned invalid JSON") from exc


def _stderr_tail(stderr: str | None, limit: int = 2000) -> str:
    text = (stderr or "").strip()
    return text[-limit:]


def _as_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _frame_rate(value: str | None) -> float | None:
    if not value or "/" not in value:
        return _as_float(value)
    numerator, denominator = value.split("/", 1)
    try:
        divisor = float(denominator)
        return float(numerator) / divisor if divisor else None
    except ValueError:
        return None


def validate_output(
    probe: dict[str, Any],
    *,
    profile: RenderProfile,
    max_duration_seconds: int,
    max_output_bytes: int,
    actual_size_bytes: int,
) -> dict[str, Any]:
    if actual_size_bytes <= 0:
        raise RenderError("empty_render_output")
    if actual_size_bytes > max_output_bytes:
        raise RenderError("render_output_too_large")
    streams = probe.get("streams") or []
    video_streams = [stream for stream in streams if stream.get("codec_type") == "video"]
    if not video_streams:
        raise RenderError("render_output_missing_video")
    video = video_streams[0]
    if video.get("codec_name") != "h264":
        raise RenderError("render_output_codec_mismatch")
    if video.get("width") != profile.width or video.get("height") != profile.height:
        raise RenderError("render_output_dimensions_mismatch")
    frame_rate = _frame_rate(video.get("avg_frame_rate") or video.get("r_frame_rate"))
    if frame_rate is None or abs(frame_rate - profile.fps) > 0.5:
        raise RenderError("render_output_fps_mismatch")

    format_data = probe.get("format") or {}
    duration = _as_float(format_data.get("duration"))
    if duration is None or duration <= 0:
        raise RenderError("render_output_duration_unknown")
    if duration > max_duration_seconds + 0.5:
        raise RenderError("render_output_too_long")

    audio_streams = [stream for stream in streams if stream.get("codec_type") == "audio"]
    for audio in audio_streams:
        if audio.get("codec_name") != "aac":
            raise RenderError("render_output_audio_codec_mismatch")

    return {
        "duration_seconds": duration,
        "video_codec": video.get("codec_name"),
        "audio_codec": audio_streams[0].get("codec_name") if audio_streams else None,
        "width": video.get("width"),
        "height": video.get("height"),
        "fps": frame_rate,
    }


def render_video(
    *,
    input_path: Path,
    output_path: Path,
    profile_name: str,
    max_duration_seconds: int,
    timeout_seconds: int,
    max_output_bytes: int,
    threads: int,
    ffmpeg_binary: str,
    ffprobe_binary: str,
    max_concurrency: int = 1,
    subtitle_path: Path | None = None,
    voiceover_path: Path | None = None,
) -> dict[str, Any]:
    """Render one bounded vertical MP4 and verify the result.

    Raises ``RenderError`` for every expected failure. The destination only
    receives a file after probing and validation succeed.
    """

    profile = _profile(profile_name)
    if not input_path.is_file():
        raise RenderError("source_media_missing")
    if shutil.which(ffmpeg_binary) is None:
        raise RenderError("ffmpeg_unavailable")

    slot = _acquire_render_slot(max(1, max_concurrency))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    partial_path = output_path.with_name(f"{output_path.stem}.partial.mp4")
    try:
        command = build_ffmpeg_command(
            ffmpeg_binary=ffmpeg_binary,
            input_path=input_path,
            output_path=partial_path,
            profile=profile,
            max_duration_seconds=max_duration_seconds,
            max_output_bytes=max_output_bytes,
            threads=threads,
            subtitle_path=subtitle_path,
            voiceover_path=voiceover_path,
        )
        result = _run(command, timeout_seconds=timeout_seconds)
        if result.returncode != 0:
            raise RenderError("render_failed", _stderr_tail(result.stderr))
        if not partial_path.is_file():
            raise RenderError("empty_render_output")
        size_bytes = partial_path.stat().st_size
        probe = probe_media(ffprobe_binary, partial_path)
        metadata = validate_output(
            probe,
            profile=profile,
            max_duration_seconds=max_duration_seconds,
            max_output_bytes=max_output_bytes,
            actual_size_bytes=size_bytes,
        )
        digest = _sha256(partial_path)
        partial_path.replace(output_path)
        return {
            **metadata,
            "size_bytes": size_bytes,
            "sha256": digest,
            "profile": profile.name,
        }
    finally:
        partial_path.unlink(missing_ok=True)
        slot.release()


def _sha256(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as media_file:
        for chunk in iter(lambda: media_file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
