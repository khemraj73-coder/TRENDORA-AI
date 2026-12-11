"""AI scene image generation through the Pollinations free image service.

Generation calls the unauthenticated Pollinations endpoint
(https://image.pollinations.ai). Output is size-capped and validated as an
image before storage. Generated assets record their provenance; users must
verify the service terms for commercial distribution.
"""

import hashlib
from urllib.parse import quote

import httpx


class ImageGenerationError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def generate_image_bytes(
    prompt: str,
    *,
    width: int = 1080,
    height: int = 1920,
    seed: int | None = None,
    max_bytes: int = 10_000_000,
) -> bytes:
    if not prompt.strip():
        raise ImageGenerationError("prompt_required")
    url = f"https://image.pollinations.ai/prompt/{quote(prompt.strip())}"
    params: dict[str, str] = {
        "width": str(width),
        "height": str(height),
        "nologo": "true",
    }
    if seed is not None:
        params["seed"] = str(seed)
    try:
        with httpx.stream("GET", url, params=params, timeout=120, follow_redirects=True) as response:
            response.raise_for_status()
            content_type = response.headers.get("content-type", "")
            if not content_type.startswith("image/"):
                raise ImageGenerationError("image_generation_failed")
            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_bytes(64 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise ImageGenerationError("image_too_large")
                chunks.append(chunk)
    except httpx.HTTPError as exc:
        raise ImageGenerationError("image_generation_failed") from exc
    data = b"".join(chunks)
    if not data:
        raise ImageGenerationError("image_generation_empty")
    return data


def image_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
