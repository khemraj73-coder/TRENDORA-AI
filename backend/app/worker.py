import asyncio
import logging
from datetime import UTC, datetime
from threading import Event
from uuid import UUID

import httpx
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import func, or_
from sqlalchemy.exc import SQLAlchemyError

from app.analytics import fetch_facebook_metrics, fetch_youtube_metrics
from app.analytics_service import AnalyticsSyncError, run_learning_cycle, sync_job_analytics
from app.config import get_settings
from app.database import SessionLocal
from app.facebook_publisher import publish_reel
from app.models import AgentTask, PublishingJob, Script, TaskExecution, User
from app.publishing_service import PublishExecutionError, run_publishing_job
from app.render_service import RenderExecutionError, execute_render_job
from app.rendering import render_video
from app.script_service import (
    ScriptGenerationError,
    copyright_check_script,
    fact_check_script,
)
from app.script_service import generate_script as generate_script_content
from app.trends import YouTubeTrendProvider, persist_youtube_observations
from app.voice import synthesize_with_engine
from app.voice_service import VoiceoverGenerationError, generate_voiceover_asset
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


EXECUTABLE_TASK_AGENTS = {
    "trend_research": "trend_hunter",
    "script_writing": "script_writer",
    "fact_check": "fact_checker",
    "copyright_check": "copyright_agent",
    "voice_generation": "voice_agent",
    "video_render": "video_creator",
}


def _execute_trend_research(db, task, execution, settings) -> dict:
    if not settings.youtube_data_api_key:
        raise _TaskFailure("youtube_api_key_not_configured")
    region = str((task.input_data or {}).get("region") or "US")
    videos = asyncio.run(YouTubeTrendProvider(settings.youtube_data_api_key).discover(region))
    result = persist_youtube_observations(db, videos, region)
    ranked_topics = [
        str(video.title)
        for video in sorted(videos, key=lambda item: int(getattr(item, "view_count", 0) or 0), reverse=True)
        if getattr(video, "title", None)
    ]
    return {
        "source": result["source"],
        "items_returned": result["items_returned"],
        "new_records": result["new_records"],
        "region": region,
        "top_topics": ranked_topics[:5],
    }


def _execute_script_writing(db, task, execution, settings) -> dict:
    data = task.input_data or {}
    try:
        strategy_id = UUID(str(data["strategy_id"]))
        topic = str(data["topic"])
        language = str(data.get("language") or "en")
        duration_seconds = int(data.get("duration_seconds") or 45)
    except (KeyError, ValueError, TypeError) as exc:
        raise _TaskFailure("missing_task_input") from exc
    user = db.get(User, task.user_id)
    if not user:
        raise _TaskFailure("task_user_not_found")
    script, storyboard, model = asyncio.run(
        generate_script_content(
            db,
            user,
            strategy_id=strategy_id,
            topic=topic,
            language=language,
            duration_seconds=duration_seconds,
        )
    )
    return {"script_id": str(script.id), "storyboard_id": str(storyboard.id), "model": model}


def _execute_fact_check(db, task, execution, settings) -> dict:
    data = task.input_data or {}
    try:
        script_id = UUID(str(data["script_id"]))
    except (KeyError, ValueError, TypeError) as exc:
        raise _TaskFailure("missing_task_input") from exc
    script = db.get(Script, script_id)
    user = db.get(User, task.user_id)
    if not script or not user or script.user_id != user.id:
        raise _TaskFailure("script_not_found")
    return asyncio.run(fact_check_script(db, user, script))


def _execute_copyright_check(db, task, execution, settings) -> dict:
    data = task.input_data or {}
    try:
        script_id = UUID(str(data["script_id"]))
    except (KeyError, ValueError, TypeError) as exc:
        raise _TaskFailure("missing_task_input") from exc
    script = db.get(Script, script_id)
    user = db.get(User, task.user_id)
    if not script or not user or script.user_id != user.id:
        raise _TaskFailure("script_not_found")
    return copyright_check_script(db, user, script)


def _execute_voice_generation(db, task, execution, settings) -> dict:
    data = task.input_data or {}
    try:
        script_id = UUID(str(data["script_id"]))
    except (KeyError, ValueError, TypeError) as exc:
        raise _TaskFailure("missing_task_input") from exc
    script = db.get(Script, script_id)
    user = db.get(User, task.user_id)
    if not script or not user or script.user_id != user.id:
        raise _TaskFailure("script_not_found")
    reference_id = data.get("reference_media_asset_id")
    asset = asyncio.run(
        generate_voiceover_asset(
            db,
            user,
            script,
            engine=str(data.get("engine") or "auto"),
            voice=str(data.get("voice") or ""),
            language=str(data.get("language") or ""),
            exaggeration=float(data.get("exaggeration") or 0.5),
            speed=float(data.get("speed") or 1.0),
            reference_media_asset_id=UUID(str(reference_id)) if reference_id else None,
            synthesize_fn=synthesize_with_engine,
        )
    )
    return {"voiceover_media_asset_id": str(asset.id), "engine": asset.rights_note or ""}


def _execute_video_render(db, task, execution, settings) -> dict:
    data = task.input_data or {}
    try:
        render_job_id = UUID(str(data["render_job_id"]))
    except (KeyError, ValueError, TypeError) as exc:
        raise _TaskFailure("missing_task_input") from exc
    from app.models import RenderJob

    job = db.get(RenderJob, render_job_id)
    user = db.get(User, task.user_id)
    if not job or not user or job.user_id != user.id:
        raise _TaskFailure("render_job_not_found")
    completed = asyncio.run(execute_render_job(db, job, user, render_fn=render_video))
    return {
        "render_job_id": str(completed.id),
        "output_media_asset_id": str(completed.output_media_asset_id) if completed.output_media_asset_id else None,
        "status": completed.status,
    }


TASK_HANDLERS = {
    "trend_research": _execute_trend_research,
    "script_writing": _execute_script_writing,
    "fact_check": _execute_fact_check,
    "copyright_check": _execute_copyright_check,
    "voice_generation": _execute_voice_generation,
    "video_render": _execute_video_render,
}


def sync_all_analytics() -> dict[str, int]:
    """Refresh measured metrics for recently published jobs."""

    settings = get_settings()
    counts = {"processed": 0, "succeeded": 0, "failed": 0}
    try:
        with SessionLocal() as db:
            jobs = (
                db.query(PublishingJob)
                .filter(
                    PublishingJob.status == "succeeded",
                    PublishingJob.external_post_id.isnot(None),
                )
                .order_by(PublishingJob.published_at.desc())
                .limit(settings.publishing_batch_size)
                .all()
            )
            job_ids = [job.id for job in jobs]

        synced_user_ids: set = set()
        for job_id in job_ids:
            counts["processed"] += 1
            try:
                with SessionLocal() as db:
                    job = db.get(PublishingJob, job_id)
                    user = db.get(User, job.user_id) if job else None
                    if not job or not user:
                        counts["failed"] += 1
                        continue
                    asyncio.run(
                        sync_job_analytics(
                            db,
                            job,
                            user,
                            fetch_youtube=fetch_youtube_metrics,
                            fetch_facebook=fetch_facebook_metrics,
                            refresh_fn=refresh_access_token,
                        )
                    )
                    counts["succeeded"] += 1
                    synced_user_ids.add(user.id)
            except AnalyticsSyncError as exc:
                counts["failed"] += 1
                logger.warning(
                    "Analytics sync failed",
                    extra={"job_id": str(job_id), "error": exc.code},
                )
            except (SQLAlchemyError, RuntimeError):
                counts["failed"] += 1
                logger.exception("Analytics sync worker error", extra={"job_id": str(job_id)})

        for user_id in synced_user_ids:
            try:
                with SessionLocal() as db:
                    user = db.get(User, user_id)
                    if user:
                        run_learning_cycle(db, user)
            except SQLAlchemyError:
                logger.exception("Learning cycle failed", extra={"user_id": str(user_id)})
    except SQLAlchemyError:
        logger.exception("Analytics sync poll failed")
    return counts


def create_daily_autonomous_plans() -> dict[str, int]:
    """Create one daily trend-research task per eligible autonomous user.

    Eligibility: autonomous mode, emergency stop off, daily limit above
    zero, active account. Idempotent per UTC day — repeated polls on the
    same day create nothing.
    """

    from app.models import AutomationPolicy

    counts = {"eligible": 0, "created": 0, "skipped": 0}
    day_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        with SessionLocal() as db:
            policies = (
                db.query(AutomationPolicy)
                .filter(
                    AutomationPolicy.mode == "autonomous",
                    AutomationPolicy.emergency_stop.is_(False),
                    AutomationPolicy.daily_publish_limit > 0,
                )
                .all()
            )
            for policy in policies:
                user = db.get(User, policy.user_id)
                if not user or not user.is_active:
                    counts["skipped"] += 1
                    continue
                counts["eligible"] += 1
                existing = (
                    db.query(AgentTask.id)
                    .filter(
                        AgentTask.user_id == user.id,
                        AgentTask.task_type == "trend_research",
                        AgentTask.created_at >= day_start,
                    )
                    .first()
                )
                if existing:
                    counts["skipped"] += 1
                    continue
                region = "US"
                profile = getattr(user, "profile", None)
                languages = getattr(profile, "preferred_languages", None) or []
                if "ne" in languages:
                    region = "NP"
                db.add(
                    AgentTask(
                        user_id=user.id,
                        task_type="trend_research",
                        status="queued",
                        input_data={
                            "region": region,
                            "source": "daily_planner",
                            "date": day_start.date().isoformat(),
                        },
                    )
                )
                counts["created"] += 1
            db.commit()
    except SQLAlchemyError:
        logger.exception("Daily autonomous planner failed")
    return counts


class _TaskFailure(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _autonomous_eligible(db, user_id) -> bool:
    from app.models import AutomationPolicy

    policy = db.get(AutomationPolicy, user_id)
    return bool(
        policy
        and policy.mode == "autonomous"
        and not policy.emergency_stop
        and policy.daily_publish_limit > 0
    )


def _task_exists_today(db, user_id, task_type: str, marker: str) -> bool:
    day_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = (
        db.query(AgentTask)
        .filter(
            AgentTask.user_id == user_id,
            AgentTask.task_type == task_type,
            AgentTask.created_at >= day_start,
        )
        .all()
    )
    return any(str((row.input_data or {}).get("source", "")) == marker for row in rows)


def _chain_autonomous_next(db, task, result_data: dict) -> None:
    """Queue the next autonomous pipeline step after a successful task.

    Chain: trend_research -> script_writing -> fact_check + copyright_check
    -> voice_generation (only when both quality checks passed). Every step
    re-checks the user's autonomous permission and is deduped per day/script
    so scheduled polls cannot create duplicates.
    """

    if not _autonomous_eligible(db, task.user_id):
        return

    if task.task_type == "trend_research":
        if _task_exists_today(db, task.user_id, "script_writing", "autonomous_chain"):
            return
        from app.models import ContentStrategy

        strategy = (
            db.query(ContentStrategy)
            .filter(ContentStrategy.user_id == task.user_id)
            .order_by(ContentStrategy.created_at.desc())
            .first()
        )
        if not strategy:
            return
        topics = result_data.get("top_topics") or []
        topic = str(topics[0]) if topics else "Today's trending topic"
        user = db.get(User, task.user_id)
        languages = []
        if user is not None and getattr(user, "profile", None) is not None:
            languages = getattr(user.profile, "preferred_languages", []) or []
        db.add(
            AgentTask(
                user_id=task.user_id,
                task_type="script_writing",
                status="queued",
                input_data={
                    "strategy_id": str(strategy.id),
                    "topic": topic[:300],
                    "language": str(languages[0]) if languages else "en",
                    "duration_seconds": 45,
                    "source": "autonomous_chain",
                    "region": result_data.get("region", "US"),
                },
            )
        )
        return

    if task.task_type == "script_writing":
        script_id = result_data.get("script_id")
        if not script_id:
            return
        for check_type in ("fact_check", "copyright_check"):
            exists = (
                db.query(AgentTask.id)
                .filter(
                    AgentTask.user_id == task.user_id,
                    AgentTask.task_type == check_type,
                )
                .all()
            )
            already = False
            for (existing_id,) in exists:
                existing_task = db.get(AgentTask, existing_id)
                if existing_task and str((existing_task.input_data or {}).get("script_id")) == str(script_id):
                    already = True
                    break
            if not already:
                db.add(
                    AgentTask(
                        user_id=task.user_id,
                        task_type=check_type,
                        status="queued",
                        input_data={"script_id": str(script_id), "source": "autonomous_chain"},
                    )
                )
        return

    if task.task_type in {"fact_check", "copyright_check"}:
        script_id = (task.input_data or {}).get("script_id")
        if not script_id:
            return
        script = db.get(Script, UUID(str(script_id)))
        if not script:
            return
        if script.fact_check_status != "passed" or script.copyright_status != "passed":
            return
        existing_voice = (
            db.query(AgentTask)
            .filter(
                AgentTask.user_id == task.user_id,
                AgentTask.task_type == "voice_generation",
                AgentTask.status.in_(("queued", "running", "succeeded")),
            )
            .all()
        )
        if any(str((row.input_data or {}).get("script_id")) == str(script.id) for row in existing_voice):
            return
        db.add(
            AgentTask(
                user_id=task.user_id,
                task_type="voice_generation",
                status="queued",
                input_data={
                    "script_id": str(script.id),
                    "language": script.language,
                    "source": "autonomous_chain",
                },
            )
        )


def process_agent_tasks() -> dict[str, int]:
    """Execute queued tasks the worker knows how to run.

    Executable types: trend research (YouTube chart discovery), script
    writing (Ollama structured generation), fact check (model-assisted
    review), and copyright check (deterministic duplicate detection). Other
    task types stay queued for the explicit transition workflow instead of
    being silently dropped.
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
                handler = TASK_HANDLERS.get(task.task_type)
                if handler is None:
                    counts["skipped"] += 1
                    continue

                execution = TaskExecution(
                    task_id=task.id,
                    agent_name=EXECUTABLE_TASK_AGENTS[task.task_type],
                    status="running",
                )
                db.add(execution)
                task.status = "running"
                task.attempts += 1
                db.commit()
                execution_id = execution.id

                try:
                    result_data = handler(db, task, execution, settings)
                except _TaskFailure as exc:
                    task = db.get(AgentTask, task_id)
                    execution = db.get(TaskExecution, execution_id)
                    if task:
                        task.status = "failed"
                    if execution:
                        execution.status = "failed"
                        execution.error_data = {"error": exc.code}
                        execution.completed_at = datetime.now(UTC)
                    db.commit()
                    counts["failed"] += 1
                    continue
                except (
                    ScriptGenerationError,
                    VoiceoverGenerationError,
                    RenderExecutionError,
                    httpx.HTTPError,
                    ValueError,
                    SQLAlchemyError,
                ) as exc:
                    db.rollback()
                    task = db.get(AgentTask, task_id)
                    execution = db.get(TaskExecution, execution_id)
                    if task:
                        task.status = "failed"
                    if execution:
                        execution.status = "failed"
                        execution.error_data = {"error": getattr(exc, "code", "agent_task_failed")}
                        execution.completed_at = datetime.now(UTC)
                    db.commit()
                    counts["failed"] += 1
                    logger.exception("Agent task failed", extra={"task_id": str(task_id)})
                    continue

                task = db.get(AgentTask, task_id)
                execution = db.get(TaskExecution, execution_id)
                if task:
                    task.status = "succeeded"
                if execution:
                    execution.status = "succeeded"
                    execution.result_data = result_data
                    execution.completed_at = datetime.now(UTC)
                if task:
                    try:
                        _chain_autonomous_next(db, task, result_data or {})
                    except SQLAlchemyError:
                        db.rollback()
                        task = db.get(AgentTask, task_id)
                        execution = db.get(TaskExecution, execution_id)
                        if task:
                            task.status = "succeeded"
                        if execution:
                            execution.status = "succeeded"
                            execution.result_data = result_data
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
    scheduler.add_job(
        sync_all_analytics,
        "interval",
        minutes=settings.analytics_sync_interval_minutes,
        id="analytics-sync",
        max_instances=1,
        coalesce=True,
        next_run_time=datetime.now(UTC),
    )
    scheduler.add_job(
        create_daily_autonomous_plans,
        "interval",
        minutes=60,
        id="daily-autonomous-planner",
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
