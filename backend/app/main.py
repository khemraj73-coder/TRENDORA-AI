from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.database import engine

settings = get_settings()

app = FastAPI(
    title="TRENDORA AI",
    summary="Your Vision. Our Intelligence.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["Content-Type"],
)


@app.get("/api/v1/health", tags=["system"])
def health() -> dict[str, str]:
    """Report API availability and public brand configuration."""
    return {
        "status": "ok",
        "service": "TRENDORA AI",
        "version": app.version,
        "environment": settings.app_environment,
        "contact_email": settings.contact_email,
    }


@app.get("/api/v1/ready", tags=["system"])
def readiness() -> dict[str, str]:
    """Report whether the API can reach its configured database."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail={"status": "not_ready", "database": "unavailable"},
        ) from exc

    return {"status": "ready", "database": "available"}
