"""Official Meta Graph API adapter for publishing Facebook Reels.

Flow (resumable upload):
1. ``POST /{page_id}/video_reels`` with ``upload_type=resumable`` returns a
   ``video_id`` and ``upload_session_id``.
2. ``POST /{video_id}`` with ``upload_phase=transfer`` sends file chunks with
   monotonically increasing ``start_offset`` values.
3. ``POST /{video_id}`` with ``upload_phase=finish`` finalizes and publishes.

Failures are surfaced with stable codes. A failure after the transfer phase
may leave Meta state uncertain (``facebook_delivery_uncertain``) and must not
be retried automatically by callers.
"""

from collections.abc import AsyncIterator
from pathlib import Path

import httpx

GRAPH_BASE = "https://graph.facebook.com"
CHUNK_SIZE = 8 * 1024 * 1024
MAX_DESCRIPTION_LENGTH = 2200


class FacebookPublishError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _graph_error_code(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return "unknown"
    error = payload.get("error", {}) if isinstance(payload, dict) else {}
    code = error.get("code")
    return str(code) if code is not None else "unknown"


async def _post_json(
    client: httpx.AsyncClient,
    url: str,
    *,
    params: dict | None = None,
    data: dict | None = None,
    files: dict | None = None,
    error_code: str,
    message: str,
) -> dict:
    try:
        response = await client.post(url, params=params, data=data, files=files)
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPError as exc:
        raise FacebookPublishError(error_code, message) from exc
    except ValueError as exc:
        raise FacebookPublishError(f"{error_code}_response_invalid", message) from exc
    if not isinstance(payload, dict):
        raise FacebookPublishError(f"{error_code}_response_invalid", message)
    return payload


async def publish_reel(
    *,
    page_id: str,
    access_token: str,
    video_path: Path,
    metadata: dict,
    client: httpx.AsyncClient,
    api_version: str,
) -> str:
    """Publish one local MP4 as a Facebook Page Reel. Returns the video id."""

    if not page_id or not page_id.strip():
        raise FacebookPublishError("facebook_page_required", "A Facebook Page is required.")
    if not access_token:
        raise FacebookPublishError(
            "facebook_credentials_unavailable", "Facebook Page credentials are unavailable."
        )
    if not video_path.is_file():
        raise FacebookPublishError("media_asset_missing", "The selected video asset is unavailable.")

    description = metadata.get("description")
    if description is None:
        description = metadata.get("title", "")
    if not isinstance(description, str):
        raise FacebookPublishError("invalid_description", "Reel description must be text.")
    description = description.strip()
    if len(description) > MAX_DESCRIPTION_LENGTH:
        raise FacebookPublishError(
            "invalid_description", f"Reel description may not exceed {MAX_DESCRIPTION_LENGTH} characters."
        )

    base = f"{GRAPH_BASE}/{api_version}"

    initialize = await _post_json(
        client,
        f"{base}/{page_id}/video_reels",
        params={
            "upload_type": "resumable",
            "access_token": access_token,
            "description": description,
        },
        error_code="facebook_reel_initialize_failed",
        message="Facebook rejected the Reel upload session request.",
    )
    video_id = initialize.get("video_id")
    upload_session_id = initialize.get("upload_session_id")
    if not isinstance(video_id, str) or not video_id:
        raise FacebookPublishError(
            "facebook_reel_initialize_failed", "Facebook did not return a video id."
        )
    if not isinstance(upload_session_id, str) or not upload_session_id:
        raise FacebookPublishError(
            "facebook_reel_initialize_failed", "Facebook did not return an upload session."
        )

    size = video_path.stat().st_size
    offset = 0
    with video_path.open("rb") as source:
        while offset < size:
            chunk = source.read(CHUNK_SIZE)
            if not chunk:
                break
            try:
                response = await client.post(
                    f"{base}/{video_id}",
                    params={
                        "upload_phase": "transfer",
                        "start_offset": str(offset),
                        "access_token": access_token,
                    },
                    files={"video_file_chunk": ("video.mp4", chunk, "video/mp4")},
                )
                response.raise_for_status()
                transfer = response.json()
            except httpx.HTTPError as exc:
                raise FacebookPublishError(
                    "facebook_reel_transfer_failed", "Facebook did not accept the video data."
                ) from exc
            except ValueError as exc:
                raise FacebookPublishError(
                    "facebook_reel_transfer_failed", "Facebook returned an invalid transfer response."
                ) from exc
            if not isinstance(transfer, dict) or "end_offset" not in transfer:
                raise FacebookPublishError(
                    "facebook_reel_transfer_failed", "Facebook returned an invalid transfer response."
                )
            try:
                next_offset = int(transfer["end_offset"])
            except (TypeError, ValueError) as exc:
                raise FacebookPublishError(
                    "facebook_reel_transfer_failed", "Facebook returned an invalid transfer offset."
                ) from exc
            if next_offset <= offset:
                raise FacebookPublishError(
                    "facebook_reel_transfer_failed", "Facebook upload offset did not advance."
                )
            offset = next_offset

    try:
        await _post_json(
            client,
            f"{base}/{video_id}",
            params={
                "upload_phase": "finish",
                "access_token": access_token,
                "upload_session_id": upload_session_id,
                "description": description,
            },
            error_code="facebook_delivery_uncertain",
            message="Facebook Reel finalization failed; delivery state is uncertain.",
        )
    except FacebookPublishError as exc:
        if exc.code == "facebook_delivery_uncertain":
            raise
        raise

    return video_id


async def _file_chunks(source, chunk_size: int = CHUNK_SIZE) -> AsyncIterator[bytes]:
    while chunk := source.read(chunk_size):
        yield chunk
