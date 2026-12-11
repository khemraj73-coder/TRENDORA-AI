import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import urlparse

import httpx


class YouTubePublishError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


async def refresh_access_token(
    refresh_token: str,
    client_id: str,
    client_secret: str,
    client: httpx.AsyncClient,
) -> tuple[str, int]:
    try:
        response = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
        response.raise_for_status()
        token_data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise YouTubePublishError("google_token_refresh_failed", "Google access token refresh failed.") from exc
    access_token = token_data.get("access_token") if isinstance(token_data, dict) else None
    expires_in = token_data.get("expires_in", 3600) if isinstance(token_data, dict) else None
    if not isinstance(access_token, str) or not access_token or not isinstance(expires_in, int):
        raise YouTubePublishError("google_token_response_invalid", "Google returned invalid token data.")
    return access_token, expires_in


async def upload_video(
    access_token: str,
    video_path: Path,
    metadata: dict,
    client: httpx.AsyncClient,
) -> str:
    title = metadata.get("title")
    description = metadata.get("description", "")
    privacy = metadata.get("privacy", "private")
    if not isinstance(title, str) or not title.strip() or len(title) > 100:
        raise YouTubePublishError("invalid_title", "A YouTube title of 1–100 characters is required.")
    if not isinstance(description, str) or len(description) > 5000:
        raise YouTubePublishError("invalid_description", "YouTube descriptions may not exceed 5000 characters.")
    if not isinstance(privacy, str) or privacy not in {"private", "unlisted", "public"}:
        raise YouTubePublishError("invalid_privacy", "Unsupported YouTube privacy setting.")
    if not video_path.is_file():
        raise YouTubePublishError("media_asset_missing", "The selected video asset is unavailable.")

    size = video_path.stat().st_size
    category_id = str(metadata.get("category_id", "22"))
    if not category_id.isdigit():
        raise YouTubePublishError("invalid_category", "YouTube category ID must be numeric.")
    snippet = {
        "title": title.strip(),
        "description": description,
        "categoryId": category_id,
    }
    if metadata.get("tags"):
        snippet["tags"] = metadata["tags"]
    status = {"privacyStatus": privacy}
    if metadata.get("publish_at"):
        if privacy != "private":
            raise YouTubePublishError("invalid_schedule", "Scheduled YouTube videos must be private.")
        publish_at = metadata["publish_at"]
        if not isinstance(publish_at, str):
            raise YouTubePublishError("invalid_schedule", "YouTube publish time must be RFC 3339 text.")
        status["publishAt"] = publish_at
    request_metadata = {"snippet": snippet, "status": status}

    try:
        response = await client.post(
            "https://www.googleapis.com/upload/youtube/v3/videos",
            params={"uploadType": "resumable", "part": "snippet,status"},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Length": str(size),
                "X-Upload-Content-Type": "video/mp4",
            },
            json=request_metadata,
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise YouTubePublishError("youtube_session_creation_failed", "YouTube rejected the upload request.") from exc

    upload_url = response.headers.get("Location")
    parsed_url = urlparse(upload_url or "")
    if parsed_url.scheme != "https" or parsed_url.hostname != "www.googleapis.com":
        raise YouTubePublishError("youtube_upload_url_invalid", "YouTube returned an invalid upload location.")

    try:
        with video_path.open("rb") as source:
            response = await client.put(
                upload_url,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "video/mp4",
                    "Content-Length": str(size),
                },
                content=_file_chunks(source),
            )
            response.raise_for_status()
            video_id = response.json().get("id")
    except httpx.HTTPError as exc:
        raise YouTubePublishError("youtube_upload_failed", "YouTube did not accept the video upload.") from exc
    except (ValueError, KeyError) as exc:
        raise YouTubePublishError("youtube_response_invalid", "YouTube returned an invalid upload response.") from exc
    if not isinstance(video_id, str) or not video_id:
        raise YouTubePublishError("youtube_response_invalid", "YouTube did not return a video identifier.")
    return video_id


async def _file_chunks(source) -> AsyncIterator[bytes]:
    while chunk := await asyncio.to_thread(source.read, 1024 * 1024):
        yield chunk
