import asyncio
import logging
from datetime import UTC, datetime
from threading import Event

import httpx
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import func, or_
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.database import SessionLocal
from app.facebook_publisher import publish_reel
from app.models import AgentTask, PublishingJob, TaskExecution, User
from app.publishing_service import PublishExecutionError, run_publishing_job
from app.trends import YouTubeTrendProvider, persist_youtube_observations
from app.youtube_publisher import refresh_access_token, upload_video

logger = logging.getLogger("trendora.worker")


def refresh_youtube_trends() -> None:
    settings = get_settings()
    if not settings.youtube_data_api_key:
        logger.info("Trend refresh skipped: YouTube Data API key is not configured")
        return
    try:
        videos = asyncio.run(
            YouTubeTrendProvider(settings.youtube_data_api_key).discover("US")
        )
        with SessionLocal() as db:
            result = persist_youtube_observations(db, videos, "US")
        logger.info(
            "Trend refresh completed",
            extra={
                "source": result["source"],
                "items_returned": result["items_returned"],
                "new_records": result["new_records"],
            },
        )
    except (httpx.HTTPError, ValueError, SQLAlchemyError):
        logger.exception("Trend refresh failed; no trend data was updated")


DEFERRED_PUBLISH_CODES = {
    "daily_publish_limit_reached",
    "emergency_stop_enabled",
    "publishing_job_scheduled_for_future",
}


def process_due_publishing_jobs() -> dict[str, int]:
    """Execute due queued publishing jobs within saved user permissions.

    Deferred conditions (emergency stop, daily cap not yet reached) leave the
    job queued. Definite validation/provider failures mark the job failed so
    the worker does not retry it in a tight loop; uncertain deliveries are
    already marked failed by the publishing service for manual review.
    """

    settings = get_settings()
    counts = {"processed": 0, "succeeded": 0, "failed": 0, "skipped": 0}
    now = datetime.now(UTC)
    try:
        with SessionLocal() as db:
            jobs = (
                db.query(PublishingJob)
                .filter(
                    PublishingJob.status == "queued",
                    or_(
                        PublishingJob.scheduled_at.is_(None),
                        PublishingJob.scheduled_at <= now,
                    ),
                )
                .order_by(
                    func.coalesce(PublishingJob.scheduled_at, PublishingJob.created_at).asc()
                )
                .limit(settings.publishing_batch_size)
                .all()
            )
            job_ids = [job.id for job in jobs]

        for job_id in job_ids:
            counts["processed"] += 1
            try:
                with SessionLocal() as db:
                    job = db.get(PublishingJob, job_id)
                    if not job or job.status != "queued":
                        counts["skipped"] += 1
                        continue
                    user = db.get(User, job.user_id)
                    if not user or not user.is_active:
                        counts["skipped"] += 1
                        continue
                    asyncio.run(
                        run_publishing_job(
                            db,
                            job,
                            user,
                            upload_video_fn=upload_video,
                            publish_reel_fn=publish_reel,
                            refresh_token_fn=refresh_access_token,
                        )
                    )
                    counts["succeeded"] += 1
            except PublishExecutionError as exc:
                if exc.code in DEFERRED_PUBLISH_CODES:
                    counts["skipped"] += 1
                    logger.info(
                        "Scheduled publishing deferred",
                        extra={"job_id": str(job_id), "reason": exc.code},
                    )
                    continue
                counts["failed"] += 1
                try:
                    with SessionLocal() as db:
                        failed_job = db.get(PublishingJob, job_id)
                        if failed_job and failed_job.status == "queued":
                            failed_job.status = "failed"
                            failed_job.error_data = {
                                "code": exc.code,
                                "delivery_uncertain": exc.delivery_uncertain,
                                "source": "scheduled_worker",
                            }
                            db.commit()
                except SQLAlchemyError:
                    logger.exception("Failed to persist publishing failure", extra={"job_id": str(job_id)})
                logger.warning(
                    "Scheduled publishing failed",
                    extra={"job_id": str(job_id), "error": exc.code},
                )
            except (SQLAlchemyError, RuntimeError):
                counts["failed"] += 1
                logger.exception("Scheduled publishing worker error", extra={"job_id": str(job_id)})
    except SQLAlchemyError:
        logger.exception("Publishing poll failed; jobs remain queued")
    return counts


def process_agent_tasks() -> dict[str, int]:
    """Execute queued tasks the worker knows how to run.

    Currently only ``trend_research`` is executable (YouTube chart discovery
    through the configured API key). Other task types stay queued for the
    explicit transition workflow instead of being silently dropped.
    """

    settings = get_settings()
    counts = {"processed": 0, "succeeded": 0, "failed": 0, "skipped": 0}
    try:
        with SessionLocal() as db:
            tasks = (
                db.query(AgentTask)
                .filter(AgentTask.status == "queued")
                .order_by(AgentTask.created_at.asc())
                .limit(settings.publishing_batch_size)
                .all()
            )
            task_ids = [task.id for task in tasks]

        for task_id in task_ids:
            counts["processed"] += 1
            with SessionLocal() as db:
                task = db.get(AgentTask, task_id)
                if not task or task.status != "queued":
                    counts["skipped"] += 1
                    continue
                if task.task_type != "trend_research":
                    counts["skipped"] += 1
                    continue
                execution = TaskExecution(
                    task_id=task.id,
                    agent_name="trend_hunter",
                    status="running",
                )
                db.add(execution)
                task.status = "running"
                task.attempts += 1
                db.commit()

                if not settings.youtube_data_api_key:
                    execution.status = "failed"
                    execution.error_data = {"error": "youtube_api_key_not_configured"}
                    execution.completed_at = datetime.now(UTC)
                    task.status = "failed"
                    db.commit()
                    counts["failed"] += 1
                    continue

                region = str((task.input_data or {}).get("region") or "US")
                try:
                    videos = asyncio.run(
                        YouTubeTrendProvider(settings.youtube_data_api_key).discover(region)
                    )
                    result = persist_youtube_observations(db, videos, region)
                except (httpx.HTTPError, ValueError, SQLAlchemyError):
                    db.rollback()
                    task = db.get(AgentTask, task_id)
                    execution = db.get(TaskExecution, execution.id) if task else None
                    if task:
                        task.status = "failed"
                    if execution:
                        execution.status = "failed"
                        execution.error_data = {"error": "trend_research_failed"}
                        execution.completed_at = datetime.now(UTC)
                    db.commit()
                    counts["failed"] += 1
                    logger.exception("Trend research task failed", extra={"task_id": str(task_id)})
                    continue

                task = db.get(AgentTask, task_id)
                execution = db.get(TaskExecution, execution.id)
                if task:
                    task.status = "succeeded"
                if execution:
                    execution.status = "succeeded"
                    execution.result_data = {
                        "source": result["source"],
                        "items_returned": result["items_returned"],
                        "new_records": result["new_records"],
                        "region": region,
                    }
                    execution.completed_at = datetime.now(UTC)
                db.commit()
                counts["succeeded"] += 1
    except SQLAlchemyError:
        logger.exception("Agent task poll failed; tasks remain queued")
    return counts


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = get_settings()
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(
        refresh_youtube_trends,
        "interval",
        minutes=settings.trend_refresh_interval_minutes,
        id="youtube-trend-refresh",
        max_instances=1,
        coalesce=True,
        next_run_time=datetime.now(UTC),
    )
    scheduler.add_job(
        process_due_publishing_jobs,
        "interval",
        seconds=settings.publishing_poll_seconds,
        id="scheduled-publishing",
        max_instances=1,
        coalesce=True,
        next_run_time=datetime.now(UTC),
    )
    scheduler.add_job(
        process_agent_tasks,
        "interval",
        seconds=60,
        id="agent-task-executor",
        max_instances=1,
        coalesce=True,
        next_run_time=datetime.now(UTC),
    )
    scheduler.start()
    logger.info(
        "Trendora worker started",
        extra={
            "trend_refresh_interval_minutes": settings.trend_refresh_interval_minutes,
            "publishing_poll_seconds": settings.publishing_poll_seconds,
        },
    )
    try:
        Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        scheduler.shutdown(wait=True)


if __name__ == "__main__":
    main()
