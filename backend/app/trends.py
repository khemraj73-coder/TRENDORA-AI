from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.models import TrendRecord, TrendSnapshot


@dataclass(frozen=True)
class DiscoveredVideo:
    video_id: str
    title: str
    category_id: str | None
    published_at: datetime | None
    view_count: int
    like_count: int | None
    comment_count: int | None


def opportunity_score(
    rank: int,
    total: int,
    video: DiscoveredVideo,
    now: datetime | None = None,
) -> float:
    """Heuristic score for currently popular items, not a virality prediction."""
    now = now or datetime.now(UTC)
    popularity = 100.0 if total < 2 else 100 * (1 - rank / (total - 1))
    engagement = 0.0
    interactions = (video.like_count or 0) + (video.comment_count or 0)
    if video.view_count > 0:
        engagement = min(interactions / video.view_count / 0.1, 1.0) * 100
    freshness = 0.0
    if video.published_at:
        age_seconds = max(0.0, (now - video.published_at).total_seconds())
        freshness = max(0.0, 100 * (1 - age_seconds / (30 * 24 * 60 * 60)))
    return round(0.5 * popularity + 0.25 * engagement + 0.25 * freshness, 2)


class YouTubeTrendProvider:
    endpoint = "https://www.googleapis.com/youtube/v3/videos"

    def __init__(self, api_key: str, timeout_seconds: float = 15) -> None:
        if not api_key:
            raise ValueError("YOUTUBE_DATA_API_KEY is not configured")
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds

    async def discover(self, region_code: str) -> list[DiscoveredVideo]:
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            response = await client.get(
                self.endpoint,
                params={
                    "part": "snippet,statistics",
                    "chart": "mostPopular",
                    "regionCode": region_code,
                    "maxResults": 50,
                    "key": self.api_key,
                },
            )
            response.raise_for_status()
            payload: dict[str, Any] = response.json()

        videos = []
        for item in payload.get("items", []):
            snippet = item.get("snippet", {})
            statistics = item.get("statistics", {})
            published_at = snippet.get("publishedAt")
            videos.append(
                DiscoveredVideo(
                    video_id=item["id"],
                    title=snippet.get("title", "Untitled"),
                    category_id=snippet.get("categoryId"),
                    published_at=datetime.fromisoformat(published_at)
                    if published_at
                    else None,
                    view_count=int(statistics.get("viewCount", 0)),
                    like_count=int(statistics["likeCount"])
                    if "likeCount" in statistics
                    else None,
                    comment_count=int(statistics["commentCount"])
                    if "commentCount" in statistics
                    else None,
                )
            )
        return videos


def persist_youtube_observations(
    db: Session,
    videos: list[DiscoveredVideo],
    region_code: str,
    retrieved_at: datetime | None = None,
) -> dict[str, Any]:
    retrieved_at = retrieved_at or datetime.now(UTC)
    created_count = 0
    for rank, video in enumerate(videos):
        source_id = f"{region_code}:{video.video_id}"
        measured_data = {
            "region_code": region_code,
            "rank": rank + 1,
            "view_count": video.view_count,
            "like_count": video.like_count,
            "comment_count": video.comment_count,
            "published_at": video.published_at.isoformat() if video.published_at else None,
            "retrieved_at": retrieved_at.isoformat(),
            "provider": "YouTube Data API videos.list chart=mostPopular",
        }
        trend = (
            db.query(TrendRecord)
            .filter(
                TrendRecord.source == "youtube_data_api",
                TrendRecord.source_record_id == source_id,
            )
            .first()
        )
        if not trend:
            trend = TrendRecord(
                source="youtube_data_api",
                source_record_id=source_id,
                topic=video.title,
                category=video.category_id,
                source_url=f"https://www.youtube.com/watch?v={video.video_id}",
                measured_data=measured_data,
                confidence_estimate=0.25,
                opportunity_score_estimate=opportunity_score(
                    rank,
                    len(videos),
                    video,
                    retrieved_at,
                ),
                observed_at=retrieved_at,
            )
            db.add(trend)
            db.flush()
            created_count += 1
        else:
            trend.topic = video.title
            trend.category = video.category_id
            trend.measured_data = measured_data
            trend.confidence_estimate = 0.25
            trend.opportunity_score_estimate = opportunity_score(
                rank,
                len(videos),
                video,
                retrieved_at,
            )
            trend.observed_at = retrieved_at
        db.add(
            TrendSnapshot(
                trend_id=trend.id,
                measured_data=measured_data,
                observed_at=retrieved_at,
            )
        )
    db.commit()
    return {
        "source": "YouTube Data API",
        "region_code": region_code,
        "retrieved_at": retrieved_at.isoformat(),
        "items_returned": len(videos),
        "new_records": created_count,
        "limitations": [
            "Most-popular video chart is a snapshot, not historical growth.",
            "Opportunity score is a heuristic estimate, not a virality prediction.",
            "YouTube API quota and regional coverage apply.",
        ],
    }
