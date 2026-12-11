import json

import httpx
import pytest

from app.youtube_publisher import YouTubePublishError, upload_video


@pytest.mark.anyio
async def test_youtube_resumable_upload_sends_metadata_and_streams_asset(tmp_path) -> None:
    video_path = tmp_path / "short.mp4"
    video_path.write_bytes(b"mp4-video-content")
    observed = {}

    async def transport(request: httpx.Request) -> httpx.Response:
        observed["method"] = request.method
        if request.method == "POST":
            observed["metadata"] = json.loads(await request.aread())
            return httpx.Response(
                200,
                headers={"Location": "https://www.googleapis.com/upload-session/123"},
            )
        observed["video"] = await request.aread()
        return httpx.Response(200, json={"id": "youtube-video-123"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
        video_id = await upload_video(
            "access-token",
            video_path,
            {"title": "Original Short", "privacy": "private", "tags": ["science"]},
            client,
        )

    assert video_id == "youtube-video-123"
    assert observed["metadata"]["snippet"]["title"] == "Original Short"
    assert observed["metadata"]["snippet"]["tags"] == ["science"]
    assert observed["video"] == b"mp4-video-content"


@pytest.mark.anyio
async def test_youtube_upload_rejects_non_google_resumable_url(tmp_path) -> None:
    video_path = tmp_path / "short.mp4"
    video_path.write_bytes(b"video")

    async def transport(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"Location": "https://attacker.example/upload"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
        with pytest.raises(YouTubePublishError, match="invalid upload location"):
            await upload_video("access-token", video_path, {"title": "Short"}, client)
