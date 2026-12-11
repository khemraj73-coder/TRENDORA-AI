"""Branded thumbnail generation from an owned video frame."""

import shutil
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, ConfigDict, Field


class ThumbnailCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="", max_length=120)
    profile: str = Field(default="shorts", max_length=20)

SIZES = {
    "shorts": (1080, 1920),
    "reel": (1080, 1920),
    "youtube": (1280, 720),
}


class ThumbnailError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _extract_frame(ffmpeg_binary: str, video_path: Path, frame_path: Path, size: tuple[int, int]) -> None:
    if shutil.which(ffmpeg_binary) is None:
        raise ThumbnailError("ffmpeg_unavailable")
    width, height = size
    command = [
        ffmpeg_binary,
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        "1",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-vf",
        f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}",
        str(frame_path),
    ]
    try:
        result = subprocess.run(  # fixed argv, never a shell
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ThumbnailError("thumbnail_timeout") from exc
    except OSError as exc:
        raise ThumbnailError("ffmpeg_unavailable") from exc
    if result.returncode != 0 or not frame_path.is_file():
        raise ThumbnailError("thumbnail_frame_failed")


def generate_thumbnail(
    *,
    video_path: Path,
    output_path: Path,
    title: str,
    profile: str = "shorts",
    ffmpeg_binary: str = "ffmpeg",
) -> dict:
    if profile not in SIZES:
        raise ThumbnailError("unsupported_thumbnail_profile")
    if not video_path.is_file():
        raise ThumbnailError("source_media_missing")
    size = SIZES[profile]
    width, height = size
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame_path = output_path.with_name(f"{output_path.stem}.frame.png")
    try:
        _extract_frame(ffmpeg_binary, video_path, frame_path, size)
        image = Image.open(frame_path).convert("RGB")
        overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        band_height = max(120, height // 7)
        draw.rectangle([(0, height - band_height), (width, height)], fill=(7, 17, 32, 205))
        try:
            font = ImageFont.load_default(size=max(28, width // 22))
            small_font = ImageFont.load_default(size=max(20, width // 34))
        except TypeError:
            font = ImageFont.load_default()
            small_font = font
        wrapped = textwrap.wrap(title.strip() or "TRENDORA AI", width=34)[:3]
        y = height - band_height + 18
        for line in wrapped:
            draw.text((36, y), line, fill=(255, 255, 255), font=font)
            y += font.size + 10 if hasattr(font, "size") else 36
        draw.text((36, 36), "TRENDORA AI", fill=(94, 234, 212), font=small_font)
        combined = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
        combined.save(output_path, format="PNG")
    finally:
        frame_path.unlink(missing_ok=True)
    return {
        "width": width,
        "height": height,
        "size_bytes": output_path.stat().st_size,
        "profile": profile,
    }
