"""Shared publishing execution used by the HTTP endpoint and the worker.

The service enforces account, scope, policy, daily-limit, topic, rights, and
idempotency checks identically for manual and scheduled execution. Upload
callables are injected so tests can substitute mocked provider transports
without touching production code paths.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import func, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import record_audit
from app.config import get_settings
from app.email_service import notify_publish_result
from app.facebook_publisher import FacebookPublishError, publish_reel
from app.models import (
    AutomationPolicy,
    MediaAsset,
    OAuthCredential,
    PlatformAccount,
    PublishingJob,
    Script,
    User,
)
from app.token_vault import TokenVault
from app.youtube_publisher import YouTubePublishError, refresh_access_token, upload_video

settings = get_settings()

UploadVideoFn = Callable[..., Awaitable[str]]
PublishReelFn = Callable[..., Awaitable[str]]
RefreshTokenFn = Callable[..., Awaitable[tuple[str, int]]]

DELIVERY_UNCERTAIN_CODES = {"youtube_upload_failed", "facebook_delivery_uncertain"}


class PublishExecutionError(Exception):
    def __init__(self, code: str, http_status: int = 502, delivery_uncertain: bool = False) -> None:
        super().__init__(code)
        self.code = code
        self.http_status = http_status
        self.delivery_uncertain = delivery_uncertain


def get_or_create_policy(user_id: UUID, db: Session) -> AutomationPolicy:
    policy = db.get(AutomationPolicy, user_id)
    if policy:
        return policy
    policy = AutomationPolicy(
        user_id=user_id,
        mode="manual",
        allowed_platforms=[],
        daily_publish_limit=1,
        max_resource_units=1000,
        emergency_stop=True,
    )
    db.add(policy)
    db.commit()
    db.refresh(policy)
    return policy


def enforce_content_topic_policy(policy: AutomationPolicy, content_text: str) -> None:
    lowered = content_text.lower()
    for restricted in policy.restricted_topics or []:
        term = str(restricted).strip().lower()
        if term and term in lowered:
            raise PublishExecutionError("restricted_topic", http_status=403)


async def run_publishing_job(
    db: Session,
    job: PublishingJob,
    user: User,
    *,
    upload_video_fn: UploadVideoFn | None = None,
    publish_reel_fn: PublishReelFn | None = None,
    refresh_token_fn: RefreshTokenFn | None = None,
) -> PublishingJob:
    upload_video_fn = upload_video_fn or upload_video
    publish_reel_fn = publish_reel_fn or publish_reel
    refresh_token_fn = refresh_token_fn or refresh_access_token

    if job.status != "queued":
        raise PublishExecutionError("publishing_job_not_queued", http_status=409)
    scheduled_at = job.scheduled_at
    if scheduled_at and scheduled_at.tzinfo is None:
        scheduled_at = scheduled_at.replace(tzinfo=UTC)
    if scheduled_at and scheduled_at > datetime.now(UTC):
        raise PublishExecutionError("publishing_job_scheduled_for_future", http_status=409)

    account = db.get(PlatformAccount, job.platform_account_id)
    if not account or account.user_id != user.id or account.status != "authorized":
        raise PublishExecutionError(f"{job.platform}_account_not_authorized", http_status=409)
    if job.platform == "youtube" and (
        "https://www.googleapis.com/auth/youtube.upload" not in account.authorized_scopes
    ):
        raise PublishExecutionError("youtube_upload_scope_required", http_status=403)
    if job.platform == "facebook" and "pages_manage_posts" not in account.authorized_scopes:
        raise PublishExecutionError("facebook_publish_scope_required", http_status=403)

    policy = get_or_create_policy(user.id, db)
    if policy.emergency_stop:
        raise PublishExecutionError("emergency_stop_enabled", http_status=423)
    if job.platform not in policy.allowed_platforms:
        raise PublishExecutionError("platform_not_allowed", http_status=403)

    day_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    other_jobs_today = (
        db.query(PublishingJob)
        .filter(
            PublishingJob.user_id == user.id,
            PublishingJob.id != job.id,
            PublishingJob.status.in_(("queued", "publishing", "succeeded")),
            func.coalesce(PublishingJob.scheduled_at, PublishingJob.created_at) >= day_start,
            func.coalesce(PublishingJob.scheduled_at, PublishingJob.created_at)
            < day_start + timedelta(days=1),
        )
        .count()
    )
    if other_jobs_today >= policy.daily_publish_limit:
        raise PublishExecutionError("daily_publish_limit_reached", http_status=429)

    content_parts = [value for value in job.payload.values() if isinstance(value, str)]
    if job.script_id:
        script = db.get(Script, job.script_id)
        if not script or script.user_id != user.id:
            raise PublishExecutionError("script_not_found", http_status=404)
        if script.fact_check_status == "flagged":
            raise PublishExecutionError("script_fact_check_flagged", http_status=409)
        if script.copyright_status == "flagged":
            raise PublishExecutionError("script_copyright_flagged", http_status=409)
        content_parts.append(script.topic)
    enforce_content_topic_policy(policy, " ".join(content_parts))

    try:
        asset_id = UUID(str(job.payload["video_asset_id"]))
    except (KeyError, ValueError, TypeError) as exc:
        raise PublishExecutionError("video_asset_required", http_status=422) from exc
    asset = db.get(MediaAsset, asset_id)
    if not asset or asset.user_id != user.id:
        raise PublishExecutionError("media_asset_not_found", http_status=404)
    if asset.rights_status != "user_confirmed":
        raise PublishExecutionError("media_rights_confirmation_required", http_status=403)
    if job.media_asset_id and job.media_asset_id != asset.id:
        raise PublishExecutionError("publishing_job_asset_mismatch", http_status=409)

    credential = (
        db.query(OAuthCredential)
        .filter(OAuthCredential.platform_account_id == account.id)
        .first()
    )
    if not credential:
        raise PublishExecutionError(f"{job.platform}_credentials_unavailable", http_status=409)

    try:
        vault = TokenVault()
        access_token = vault.decrypt(credential.encrypted_access_token)
        if job.platform == "youtube":
            expiration = credential.token_expires_at
            if expiration and expiration.tzinfo is None:
                expiration = expiration.replace(tzinfo=UTC)
            if expiration and expiration <= datetime.now(UTC) + timedelta(seconds=60):
                if not credential.encrypted_refresh_token:
                    account.status = "expired"
                    db.commit()
                    raise PublishExecutionError("youtube_authorization_expired", http_status=409)
                refresh_token = vault.decrypt(credential.encrypted_refresh_token)
                async with httpx.AsyncClient(timeout=20) as client:
                    access_token, expires_in = await refresh_token_fn(
                        refresh_token,
                        settings.google_client_id,
                        settings.google_client_secret,
                        client,
                    )
                credential.encrypted_access_token = vault.encrypt(access_token)
                credential.token_expires_at = datetime.now(UTC) + timedelta(seconds=expires_in)
                credential.updated_at = datetime.now(UTC)
                db.commit()
        else:
            expiration = credential.token_expires_at
            if expiration and expiration.tzinfo is None:
                expiration = expiration.replace(tzinfo=UTC)
            if expiration and expiration <= datetime.now(UTC):
                account.status = "expired"
                db.commit()
                raise PublishExecutionError("facebook_authorization_expired", http_status=409)
    except PublishExecutionError:
        raise
    except (ValueError, YouTubePublishError) as exc:
        error_name = "youtube" if job.platform == "youtube" else "facebook"
        raise PublishExecutionError(f"{error_name}_authorization_unavailable", http_status=503) from exc

    asset_root = settings.media_storage_path.resolve()
    video_path = (asset_root / asset.storage_key).resolve()
    if not video_path.is_relative_to(asset_root) or not video_path.is_file():
        raise PublishExecutionError("media_asset_unavailable", http_status=409)

    try:
        transition = db.execute(
            update(PublishingJob)
            .where(
                PublishingJob.id == job.id,
                PublishingJob.status == "queued",
            )
            .values(status="publishing", media_asset_id=asset.id)
        )
        if transition.rowcount != 1:
            db.rollback()
            raise PublishExecutionError("publishing_job_not_queued", http_status=409)
        db.commit()
        db.expire(job)
    except PublishExecutionError:
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise PublishExecutionError("media_already_published_to_account", http_status=409) from exc

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10)) as client:
            upload_metadata: dict[str, Any] = dict(job.payload)
            upload_metadata.pop("video_asset_id", None)
            if not scheduled_at or scheduled_at <= datetime.now(UTC):
                upload_metadata.pop("publish_at", None)
            if job.platform == "facebook":
                if not account.external_account_id:
                    raise FacebookPublishError(
                        "facebook_page_required", "The authorized Facebook Page is unavailable."
                    )
                external_id = await publish_reel_fn(
                    page_id=account.external_account_id,
                    access_token=access_token,
                    video_path=video_path,
                    metadata=upload_metadata,
                    client=client,
                    api_version=settings.meta_api_version,
                )
            else:
                external_id = await upload_video_fn(access_token, video_path, upload_metadata, client)
    except (YouTubePublishError, FacebookPublishError) as exc:
        failed_job = db.get(PublishingJob, job.id)
        if failed_job:
            failed_job.status = "failed"
            failed_job.error_data = {
                "code": exc.code,
                "delivery_uncertain": exc.code in DELIVERY_UNCERTAIN_CODES,
            }
            record_audit(db, user.id, "publishing_failed", {"platform": job.platform, "code": exc.code})
            db.commit()
        await _notify_owner(
            user=user,
            succeeded=False,
            platform=job.platform,
            payload=job.payload,
            external_id=None,
        )
        raise PublishExecutionError(
            exc.code,
            http_status=502,
            delivery_uncertain=exc.code in DELIVERY_UNCERTAIN_CODES,
        ) from exc

    completed_job = db.get(PublishingJob, job.id)
    if not completed_job:
        raise PublishExecutionError("publishing_job_state_lost", http_status=409)
    completed_job.status = "succeeded"
    completed_job.external_post_id = external_id
    completed_job.published_at = datetime.now(UTC)
    record_audit(
        db,
        user.id,
        "publishing_succeeded",
        {"platform": completed_job.platform, "external_post_id": external_id},
    )
    db.commit()
    db.refresh(completed_job)
    await _notify_owner(
        user=user,
        succeeded=True,
        platform=completed_job.platform,
        payload=completed_job.payload,
        external_id=external_id,
    )
    return completed_job


async def _notify_owner(
    *,
    user: User,
    succeeded: bool,
    platform: str,
    payload: dict,
    external_id: str | None,
) -> None:
    title = str(payload.get("title") or payload.get("description") or "Untitled video")[:100]
    try:
        await asyncio.to_thread(
            notify_publish_result,
            recipient=user.email,
            succeeded=succeeded,
            platform=platform,
            title=title,
            external_id=external_id,
        )
    except Exception:  # noqa: BLE001 - notifications must never fail publishing
        return


def resolve_media_path(asset: MediaAsset) -> Path:
    asset_root = settings.media_storage_path.resolve()
    return (asset_root / asset.storage_key).resolve()


__all__ = [
    "DELIVERY_UNCERTAIN_CODES",
    "PublishExecutionError",
    "enforce_content_topic_policy",
    "get_or_create_policy",
    "resolve_media_path",
    "run_publishing_job",
]
