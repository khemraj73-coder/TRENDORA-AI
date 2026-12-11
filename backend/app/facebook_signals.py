"""Facebook Page engagement signals through the official Graph API.

Only the connected Page's own posts are read (requires the Page access
token stored by OAuth). Engagement counts are stored as measured data;
no opportunity score is fabricated for these records.
"""

from typing import Any

import httpx


class FacebookSignalsError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _summary_count(payload: Any) -> int:
    if isinstance(payload, dict):
        summary = payload.get("summary")
        if isinstance(summary, dict):
            total = summary.get("total_count")
            if isinstance(total, int):
                return total
    return 0


async def fetch_page_post_signals(
    *,
    access_token: str,
    page_id: str,
    client: httpx.AsyncClient,
    api_version: str,
    limit: int = 10,
) -> list[dict[str, Any]]:
    try:
        response = await client.get(
            f"https://graph.facebook.com/{api_version}/{page_id}/posts",
            params={
                "fields": "id,message,created_time,shares,reactions.summary(true),comments.summary(true)",
                "access_token": access_token,
                "limit": str(limit),
            },
        )
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPError as exc:
        raise FacebookSignalsError("facebook_signals_failed") from exc
    except ValueError as exc:
        raise FacebookSignalsError("facebook_signals_failed") from exc

    records: list[dict[str, Any]] = []
    posts = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(posts, list):
        return records
    for post in posts:
        if not isinstance(post, dict) or not post.get("id"):
            continue
        message = str(post.get("message") or "").strip()
        shares = post.get("shares") if isinstance(post.get("shares"), dict) else {}
        records.append(
            {
                "topic": (message[:120] if message else f"Facebook post {post['id']}"),
                "source_record_id": str(post["id"]),
                "source_url": f"https://www.facebook.com/{post['id']}",
                "measured_data": {
                    "post_id": str(post["id"]),
                    "created_time": post.get("created_time"),
                    "likes": _summary_count(post.get("reactions")),
                    "comments": _summary_count(post.get("comments")),
                    "shares": int(shares.get("count") or 0) if isinstance(shares, dict) else 0,
                },
            }
        )
    return records
