import asyncio
import logging
from datetime import UTC, datetime
from threading import Event

import httpx
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.database import SessionLocal
from app.trends import YouTubeTrendProvider, persist_youtube_observations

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
    scheduler.start()
    logger.info(
        "Trendora worker started",
        extra={"trend_refresh_interval_minutes": settings.trend_refresh_interval_minutes},
    )
    try:
        Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        scheduler.shutdown(wait=True)


if __name__ == "__main__":
    main()
