"""Analytics sync and deterministic insights used by API and worker."""

from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy.orm import Session

from app.analytics import (
    AnalyticsError,
    fetch_facebook_metrics,
    fetch_youtube_analytics_metrics,
    fetch_youtube_metrics,
)
from app.config import get_settings
from app.models import (
    AnalyticsSnapshot,
    OAuthCredential,
    PlatformAccount,
    PublishingJob,
    Script,
    User,
)
from app.token_vault import TokenVault
from app.youtube_publisher import YouTubePublishError, refresh_access_token

settings = get_settings()


class AnalyticsSyncError(Exception):
    def __init__(self, code: str, http_status: int = 502) -> None:
        super().__init__(code)
        self.code = code
        self.http_status = http_status


async def sync_job_analytics(
    db: Session,
    job: PublishingJob,
    user: User,
    *,
    fetch_youtube=fetch_youtube_metrics,
    fetch_facebook=fetch_facebook_metrics,
    fetch_analytics=fetch_youtube_analytics_metrics,
    refresh_fn=refresh_access_token,
) -> AnalyticsSnapshot:
    if job.status != "succeeded" or not job.external_post_id:
        raise AnalyticsSyncError("job_not_published", http_status=409)
    account = db.get(PlatformAccount, job.platform_account_id)
    if not account or account.user_id != user.id:
        raise AnalyticsSyncError("platform_account_not_found", http_status=404)
    credential = (
        db.query(OAuthCredential)
        .filter(OAuthCredential.platform_account_id == account.id)
        .first()
    )
    if not credential:
        raise AnalyticsSyncError("platform_credentials_unavailable", http_status=409)

    try:
        vault = TokenVault()
        access_token = vault.decrypt(credential.encrypted_access_token)
        if job.platform == "youtube":
            expiration = credential.token_expires_at
            if expiration and expiration.tzinfo is None:
                expiration = expiration.replace(tzinfo=UTC)
            if expiration and expiration <= datetime.now(UTC) + timedelta(seconds=60):
                if not credential.encrypted_refresh_token:
                    raise AnalyticsSyncError("youtube_authorization_expired", http_status=409)
                refresh_token = vault.decrypt(credential.encrypted_refresh_token)
                async with httpx.AsyncClient(timeout=20) as client:
                    access_token, expires_in = await refresh_fn(
                        refresh_token,
                        settings.google_client_id,
                        settings.google_client_secret,
                        client,
                    )
                credential.encrypted_access_token = vault.encrypt(access_token)
                credential.token_expires_at = datetime.now(UTC) + timedelta(seconds=expires_in)
                credential.updated_at = datetime.now(UTC)
                db.commit()
    except AnalyticsSyncError:
        raise
    except (ValueError, YouTubePublishError) as exc:
        raise AnalyticsSyncError("platform_authorization_unavailable", http_status=503) from exc

    try:
        async with httpx.AsyncClient(timeout=20) as client:
            if job.platform == "youtube":
                metrics = await fetch_youtube(
                    access_token=access_token,
                    video_id=job.external_post_id,
                    client=client,
                )
                source = "youtube_videos_statistics"
            else:
                metrics = await fetch_facebook(
                    access_token=access_token,
                    video_id=job.external_post_id,
                    client=client,
                    api_version=settings.meta_api_version,
                )
                source = "facebook_video_insights"
    except AnalyticsError as exc:
        raise AnalyticsSyncError(exc.code, http_status=502) from exc

    snapshot = AnalyticsSnapshot(
        user_id=user.id,
        publishing_job_id=job.id,
        platform=job.platform,
        external_post_id=job.external_post_id,
        metrics=metrics,
        source=source,
        observed_at=datetime.now(UTC),
    )
    db.add(snapshot)
    db.commit()
    db.refresh(snapshot)

    # Channel-level watch-time totals when the Analytics scope was granted.
    # Best-effort: a failure here never invalidates the video snapshot.
    analytics_scope = "https://www.googleapis.com/auth/yt-analytics.readonly"
    if job.platform == "youtube" and analytics_scope in (account.authorized_scopes or []):
        try:
            end = datetime.now(UTC).date()
            start = end - timedelta(days=28)
            async with httpx.AsyncClient(timeout=20) as client:
                channel_metrics = await fetch_analytics(
                    access_token=access_token,
                    client=client,
                    start_date=start.isoformat(),
                    end_date=end.isoformat(),
                )
            db.add(
                AnalyticsSnapshot(
                    user_id=user.id,
                    publishing_job_id=job.id,
                    platform=job.platform,
                    external_post_id=f"channel-analytics:{account.external_account_id or 'mine'}",
                    metrics=channel_metrics,
                    source="youtube_analytics_channel",
                    observed_at=datetime.now(UTC),
                )
            )
            db.commit()
        except (AnalyticsError, ValueError):
            db.rollback()

    return snapshot


def _latest_by_job(db: Session, user_id: UUID) -> list[AnalyticsSnapshot]:
    snapshots = (
        db.query(AnalyticsSnapshot)
        .filter(AnalyticsSnapshot.user_id == user_id)
        .order_by(AnalyticsSnapshot.observed_at.desc())
        .all()
    )
    latest: dict[Any, AnalyticsSnapshot] = {}
    for snapshot in snapshots:
        key = snapshot.publishing_job_id or snapshot.external_post_id
        if key not in latest:
            latest[key] = snapshot
    return list(latest.values())


def _engagement(metrics: dict[str, Any]) -> float | None:
    views = metrics.get("view_count") or metrics.get("total_views")
    if not views:
        return None
    engagement = sum(
        int(metrics.get(name) or 0)
        for name in ("like_count", "likes", "comment_count", "comments", "shares")
    )
    return round(engagement / int(views), 4)


def build_insights(db: Session, user: User) -> dict[str, Any]:
    snapshots = _latest_by_job(db, user.id)
    platforms: dict[str, dict[str, Any]] = {}
    for snapshot in snapshots:
        entry = platforms.setdefault(
            snapshot.platform,
            {"posts": 0, "total_views": 0, "views_reported": 0},
        )
        entry["posts"] += 1
        views = snapshot.metrics.get("view_count") or snapshot.metrics.get("total_views")
        if isinstance(views, int):
            entry["total_views"] += views
            entry["views_reported"] += 1

    ranked = sorted(
        snapshots,
        key=lambda item: int(item.metrics.get("view_count") or item.metrics.get("total_views") or 0),
        reverse=True,
    )
    engagements = [rate for rate in (_engagement(item.metrics) for item in snapshots) if rate is not None]

    return {
        "user_id": str(user.id),
        "generated_at": datetime.now(UTC).isoformat(),
        "posts_with_metrics": len(snapshots),
        "total_views": sum(entry["total_views"] for entry in platforms.values()),
        "average_engagement_rate": round(sum(engagements) / len(engagements), 4) if engagements else None,
        "platforms": platforms,
        "top_posts": [
            {
                "publishing_job_id": str(item.publishing_job_id) if item.publishing_job_id else None,
                "platform": item.platform,
                "external_post_id": item.external_post_id,
                "metrics": item.metrics,
                "engagement_rate": _engagement(item.metrics),
                "observed_at": item.observed_at.isoformat(),
            }
            for item in ranked[:5]
        ],
    }


def run_learning_cycle(db: Session, user: User) -> list[str]:
    """Replace prior learning observations with fresh measured summaries.

    Observations are deterministic aggregates over provider-measured data.
    They are stored as unverified agent memory (never as user preferences)
    so the planner can reference measured patterns without inventing facts.
    """

    from app.models import MemoryEntry

    insights = build_insights(db, user)
    audience = build_audience_insights(db, user)

    db.query(MemoryEntry).filter(
        MemoryEntry.user_id == user.id,
        MemoryEntry.origin == "learning_agent",
    ).delete(synchronize_session=False)

    observations: list[str] = []
    if insights["posts_with_metrics"] == 0:
        observations.append(
            "No measured post metrics yet; learning cycle found nothing to summarise."
        )
    else:
        observations.append(
            f"Measured across {insights['posts_with_metrics']} post(s): "
            f"{insights['total_views']} total views."
        )
        if insights["average_engagement_rate"] is not None:
            observations.append(
                f"Average engagement rate (measured): {insights['average_engagement_rate']:.1%}."
            )
        for entry in audience["languages"]:
            if entry["measured_views"] > 0 and entry["script_count"] > 0:
                per_script = round(entry["measured_views"] / entry["script_count"])
                observations.append(
                    f"{entry['language']} scripts: ~{per_script} measured views per script "
                    f"across {entry['script_count']} script(s)."
                )
        if insights["top_posts"]:
            top = insights["top_posts"][0]
            observations.append(
                f"Top measured post so far: {top['platform']} {top['external_post_id']}."
            )

    for text in observations[:10]:
        db.add(
            MemoryEntry(
                user_id=user.id,
                category="learning",
                content=text,
                origin="learning_agent",
                is_verified_user_preference=False,
                confidence=0.7,
            )
        )
    db.commit()
    return observations


def build_audience_insights(db: Session, user: User) -> dict[str, Any]:
    """Aggregates from the user's own scripts and measured snapshots only."""

    scripts = db.query(Script).filter(Script.user_id == user.id).all()
    language_counts = Counter(script.language for script in scripts)

    snapshots = _latest_by_job(db, user.id)
    views_by_language: dict[str, int] = defaultdict(int)
    jobs_by_id = {
        job.id: job
        for job in db.query(PublishingJob).filter(PublishingJob.user_id == user.id).all()
    }
    scripts_by_id = {script.id: script for script in scripts}
    hour_counts: Counter[int] = Counter()

    for snapshot in snapshots:
        observed = snapshot.observed_at
        if observed is not None:
            hour = observed.hour if observed.tzinfo else observed.replace(tzinfo=UTC).hour
            hour_counts[hour] += 1
        job = jobs_by_id.get(snapshot.publishing_job_id) if snapshot.publishing_job_id else None
        script = scripts_by_id.get(job.script_id) if job and job.script_id else None
        views = snapshot.metrics.get("view_count") or snapshot.metrics.get("total_views")
        if script and isinstance(views, int):
            views_by_language[script.language] += views

    return {
        "user_id": str(user.id),
        "generated_at": datetime.now(UTC).isoformat(),
        "script_count": len(scripts),
        "languages": [
            {
                "language": language,
                "script_count": count,
                "measured_views": views_by_language.get(language, 0),
            }
            for language, count in language_counts.most_common()
        ],
        "snapshot_observation_hours_utc": [
            {"hour_utc": hour, "snapshots": count}
            for hour, count in sorted(hour_counts.items())
        ],
        "notes": "Derived only from this account's scripts and provider-measured snapshots; no external audience data is inferred.",
    }
