"""Provider analytics adapters.

Only measured values returned by official APIs are stored. Metrics a
provider does not return stay absent rather than being reported as zero.
"""

from typing import Any

import httpx


class AnalyticsError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


async def fetch_youtube_metrics(
    *,
    access_token: str,
    video_id: str,
    client: httpx.AsyncClient,
) -> dict[str, Any]:
    try:
        response = await client.get(
            "https://www.googleapis.com/youtube/v3/videos",
            params={"part": "statistics", "id": video_id},
            headers={"Authorization": f"Bearer {access_token}"},
        )
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPError as exc:
        raise AnalyticsError("youtube_analytics_failed", "YouTube analytics request failed.") from exc
    except ValueError as exc:
        raise AnalyticsError("youtube_analytics_failed", "YouTube returned invalid analytics data.") from exc

    items = payload.get("items") if isinstance(payload, dict) else None
    if not items:
        raise AnalyticsError("youtube_video_not_found", "The published YouTube video was not found.")
    statistics = items[0].get("statistics", {}) if isinstance(items[0], dict) else {}
    metrics: dict[str, Any] = {}
    mapping = {
        "view_count": "viewCount",
        "like_count": "likeCount",
        "comment_count": "commentCount",
        "favorite_count": "favoriteCount",
    }
    for metric_name, field in mapping.items():
        value = _int_or_none(statistics.get(field)) if isinstance(statistics, dict) else None
        if value is not None:
            metrics[metric_name] = value
    return metrics


async def fetch_youtube_analytics_metrics(
    *,
    access_token: str,
    client: httpx.AsyncClient,
    start_date: str,
    end_date: str,
) -> dict[str, Any]:
    """Channel-level watch-time totals (requires yt-analytics.readonly scope)."""

    try:
        response = await client.get(
            "https://youtubeanalytics.googleapis.com/v2/reports",
            params={
                "ids": "channel==MINE",
                "startDate": start_date,
                "endDate": end_date,
                "metrics": (
                    "views,estimatedMinutesWatched,averageViewDuration,"
                    "likes,comments,shares,subscribersGained"
                ),
            },
            headers={"Authorization": f"Bearer {access_token}"},
        )
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPError as exc:
        raise AnalyticsError("youtube_analytics_failed", "YouTube Analytics request failed.") from exc
    except ValueError as exc:
        raise AnalyticsError("youtube_analytics_failed", "YouTube Analytics returned invalid data.") from exc

    headers = [column.get("name") for column in payload.get("columnHeaders", []) if isinstance(column, dict)]
    rows = payload.get("rows") or []
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], list):
        raise AnalyticsError("youtube_analytics_empty", "YouTube Analytics returned no rows.")
    values = rows[0]
    mapping = {
        "views": "view_count",
        "estimatedMinutesWatched": "estimated_minutes_watched",
        "averageViewDuration": "average_view_duration_seconds",
        "likes": "like_count",
        "comments": "comment_count",
        "shares": "share_count",
        "subscribersGained": "subscribers_gained",
    }
    metrics: dict[str, Any] = {}
    for index, name in enumerate(headers):
        mapped = mapping.get(str(name))
        if mapped and index < len(values):
            parsed = _int_or_none(values[index])
            if parsed is not None:
                metrics[mapped] = parsed
    if not metrics:
        raise AnalyticsError("youtube_analytics_empty", "YouTube Analytics returned no usable metrics.")
    return metrics


async def fetch_facebook_metrics(
    *,
    access_token: str,
    video_id: str,
    client: httpx.AsyncClient,
    api_version: str,
) -> dict[str, Any]:
    try:
        response = await client.get(
            f"https://graph.facebook.com/{api_version}/{video_id}/video_insights",
            params={
                "metric": "total_views,video_views_unique,likes,comments,shares",
                "access_token": access_token,
            },
        )
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPError as exc:
        raise AnalyticsError("facebook_analytics_failed", "Facebook analytics request failed.") from exc
    except ValueError as exc:
        raise AnalyticsError("facebook_analytics_failed", "Facebook returned invalid analytics data.") from exc

    metrics: dict[str, Any] = {}
    entries = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(entries, list):
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            name = entry.get("name")
            values = entry.get("values") or []
            current = values[-1].get("value") if values and isinstance(values[-1], dict) else None
            parsed = _int_or_none(current)
            if isinstance(name, str) and parsed is not None:
                metrics[name] = parsed
    if not metrics:
        raise AnalyticsError("facebook_analytics_unavailable", "Facebook returned no usable video insights.")
    return metrics
