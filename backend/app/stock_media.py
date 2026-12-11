"""Licensed stock video sourcing through the Pexels API.

Search requires a configured ``PEXELS_API_KEY`` (free developer key).
Downloads are restricted to Pexels file hosts and size-capped; the created
media asset records the Pexels license provenance instead of claiming the
footage is original.
"""

import hashlib
from pathlib import Path
from urllib.parse import urlparse

import httpx

PEXELS_API_BASE = "https://api.pexels.com"
ALLOWED_DOWNLOAD_HOSTS = {"videos.pexels.com", "images.pexels.com"}
MAX_TITLE_LENGTH = 300


class StockError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _pick_download_url(video: dict) -> tuple[str, int, int] | None:
    files = video.get("video_files") or []
    best: tuple[str, int, int] | None = None
    for entry in files:
        if not isinstance(entry, dict):
            continue
        link = entry.get("link")
        width = int(entry.get("width") or 0)
        height = int(entry.get("height") or 0)
        if not isinstance(link, str) or not link:
            continue
        candidate = (link, width, height)
        if best is None or width * height > best[1] * best[2]:
            best = candidate
    return best


async def search_stock_videos(
    *,
    query: str,
    api_key: str,
    client: httpx.AsyncClient,
    per_page: int = 5,
) -> list[dict]:
    if not api_key:
        raise StockError("stock_not_configured")
    try:
        response = await client.get(
            f"{PEXELS_API_BASE}/videos/search",
            params={"query": query, "per_page": per_page, "orientation": "portrait"},
            headers={"Authorization": api_key},
        )
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPError as exc:
        raise StockError("stock_search_failed") from exc
    except ValueError as exc:
        raise StockError("stock_search_failed") from exc

    results: list[dict] = []
    for video in payload.get("videos", []) if isinstance(payload, dict) else []:
        if not isinstance(video, dict):
            continue
        picked = _pick_download_url(video)
        if picked is None:
            continue
        link, width, height = picked
        results.append(
            {
                "id": str(video.get("id", "")),
                "page_url": str(video.get("url", "")),
                "download_url": link,
                "width": width,
                "height": height,
                "duration_seconds": video.get("duration"),
            }
        )
    return results


def validate_download_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_DOWNLOAD_HOSTS:
        raise StockError("unsupported_stock_url")
    return url


def download_stock_video(
    *,
    url: str,
    destination: Path,
    max_bytes: int,
) -> dict:
    validate_download_url(url)
    destination.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    digest = hashlib.sha256()
    try:
        with httpx.stream("GET", url, timeout=120, follow_redirects=True) as response:
            response.raise_for_status()
            with destination.open("wb") as target:
                for chunk in response.iter_bytes(1024 * 1024):
                    size += len(chunk)
                    if size > max_bytes:
                        destination.unlink(missing_ok=True)
                        raise StockError("stock_video_too_large")
                    digest.update(chunk)
                    target.write(chunk)
    except httpx.HTTPError as exc:
        destination.unlink(missing_ok=True)
        raise StockError("stock_download_failed") from exc
    if size == 0:
        destination.unlink(missing_ok=True)
        raise StockError("stock_download_empty")
    return {"size_bytes": size, "sha256": digest.hexdigest()}
