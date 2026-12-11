"""Piper text-to-speech adapter for script narration.

Piper is a local, offline TTS engine. It must be installed separately with a
voice model (``PIPER_VOICE_MODEL``). When Pi per or the voice model is not
available the API reports ``piper_not_configured`` instead of fabricating
audio.
"""

import shutil
import subprocess
from pathlib import Path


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
