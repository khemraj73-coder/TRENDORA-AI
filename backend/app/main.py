import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated
from urllib.parse import urlencode
from uuid import UUID, uuid4

import httpx
from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.agents import TASK_TRANSITIONS, TASK_TYPES, TaskCreate, TaskTransition
from app.ai import GenerateRequest, OllamaAdapter
from app.analytics import (
    fetch_facebook_metrics,
    fetch_youtube_metrics,
)
from app.analytics_service import (
    AnalyticsSyncError,
    build_audience_insights,
    build_insights,
    run_learning_cycle,
    sync_job_analytics,
)
from app.auth import (
    LoginRequest,
    PasswordChangeRequest,
    PasswordResetConfirm,
    PasswordResetRequest,
    RegisterRequest,
    create_access_token,
    hash_password,
    record_audit,
    require_owner,
    require_user,
    verify_password,
)
from app.automation import AutomationPolicyUpdate
from app.config import get_settings
from app.database import engine, get_db
from app.domain import (
    GenerateScriptRequest,
    ScriptCreate,
    StoryboardCreate,
    StrategyCreate,
)
from app.email_service import (
    EmailDeliveryError,
    EmailNotConfigured,
    build_test_email,
    send_email,
    smtp_configured,
)
from app.facebook_publisher import publish_reel
from app.facebook_signals import FacebookSignalsError, fetch_page_post_signals
from app.google_trends import GoogleTrendsError, discover_google_trends
from app.image_generation import ImageGenerationError, generate_image_bytes, image_sha256
from app.media import RightsConfirmation
from app.memory import MemoryCreate, MemoryUpdate, serialize_memory
from app.models import (
    AgentTask,
    AnalyticsSnapshot,
    AutomationPolicy,
    ContentStrategy,
    MediaAsset,
    MemoryEntry,
    OAuthCredential,
    OAuthState,
    PasswordResetToken,
    PlatformAccount,
    PublishingJob,
    RateLimitBucket,
    RenderJob,
    Script,
    Storyboard,
    TaskExecution,
    TrendRecord,
    TrendSnapshot,
    User,
)
from app.publishing import (
    PUBLISHING_TRANSITIONS,
    PublishingJobCreate,
    PublishingTransition,
)
from app.publishing_service import PublishExecutionError, run_publishing_job
from app.render_service import RenderExecutionError, execute_render_job
from app.rendering import (
    PROFILES,
    RenderError,
    RenderJobCreate,
    render_video,
)
from app.script_service import (
    ScriptGenerationError,
    copyright_check_script,
    fact_check_script,
)
from app.script_service import generate_script as generate_script_content
from app.stock_media import (
    StockError,
    download_stock_video,
    search_stock_videos,
    validate_download_url,
)
from app.storage import LocalStorage, get_storage
from app.thumbnail import ThumbnailCreate, ThumbnailError, generate_thumbnail
from app.token_vault import TokenVault
from app.trends import YouTubeTrendProvider, persist_youtube_observations
from app.voice import (
    VoiceError,
    VoiceoverRequest,
    synthesize_with_engine,
    transcribe_media,
    whisper_available,
)
from app.voice_service import VoiceoverGenerationError, generate_voiceover_asset
from app.youtube_publisher import refresh_access_token, upload_video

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
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

import threading as _threading

from fastapi import Request as _Request
from fastapi.responses import JSONResponse as _JSONResponse
from sqlalchemy.exc import IntegrityError as _IntegrityError
from sqlalchemy.exc import SQLAlchemyError as _SQLAlchemyError

_rate_table_ready = False
_rate_table_lock = _threading.Lock()


def _ensure_rate_table() -> None:
    global _rate_table_ready
    if _rate_table_ready:
        return
    with _rate_table_lock:
        if _rate_table_ready:
            return
        RateLimitBucket.__table__.create(bind=engine, checkfirst=True)
        _rate_table_ready = True


def _increment_rate_bucket(bucket_key: str, window_start: int) -> int:
    from app.database import SessionLocal

    _ensure_rate_table()
    with SessionLocal() as rate_db:
        bucket = (
            rate_db.query(RateLimitBucket)
            .filter(RateLimitBucket.bucket_key == bucket_key)
            .first()
        )
        if bucket is None or bucket.window_start != window_start:
            if bucket is None:
                rate_db.add(
                    RateLimitBucket(
                        bucket_key=bucket_key,
                        window_start=window_start,
                        count=1,
                    )
                )
            else:
                bucket.window_start = window_start
                bucket.count = 1
            try:
                rate_db.commit()
                return 1
            except _IntegrityError:
                rate_db.rollback()
        bucket = (
            rate_db.query(RateLimitBucket)
            .filter(RateLimitBucket.bucket_key == bucket_key)
            .first()
        )
        if bucket is None:
            return 1
        if bucket.window_start != window_start:
            bucket.window_start = window_start
            bucket.count = 1
        else:
            bucket.count = int(bucket.count or 0) + 1
        rate_db.commit()
        return int(bucket.count)


@app.middleware("http")
async def auth_rate_limit(request: _Request, call_next):
    if request.url.path in {"/api/v1/auth/login", "/api/v1/auth/register"} and request.method == "POST":
        minute = int(datetime.now(UTC).timestamp() // 60)
        client_ip = request.client.host if request.client else "unknown"
        bucket_key = f"{client_ip}:{request.url.path}"
        try:
            count = await run_in_threadpool(_increment_rate_bucket, bucket_key, minute)
        except _SQLAlchemyError:
            count = 0  # fail open: rate limiting must not break authentication
        if count > settings.auth_rate_limit_per_minute:
            return _JSONResponse(
                status_code=429,
                content={"detail": {"error": "too_many_auth_attempts"}},
            )
    return await call_next(request)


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


@app.post("/api/v1/ai/generate", tags=["ai"])
async def generate_ai(
    payload: GenerateRequest,
    _user: Annotated[User, Depends(require_user)],
) -> dict:
    adapter = OllamaAdapter(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
    )
    try:
        return await adapter.generate(payload)
    except httpx.ConnectError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "ollama_unavailable",
                "model": settings.ollama_model,
                "base_url": settings.ollama_base_url,
            },
        ) from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502,
            detail={"error": "ollama_generation_failed", "status": exc.response.status_code},
        ) from exc


@app.post("/api/v1/auth/register", tags=["auth"], status_code=201)
def register(
    payload: RegisterRequest,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    existing = db.query(User).filter(User.email == str(payload.email)).first()
    if existing:
        raise HTTPException(status_code=409, detail={"error": "email_already_registered"})
    user = User(
        email=str(payload.email),
        display_name=payload.display_name,
        password_hash=hash_password(payload.password),
        role="member",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {
        "access_token": create_access_token(user),
        "token_type": "bearer",
        "user": {
            "id": str(user.id),
            "email": user.email,
            "display_name": user.display_name,
            "role": user.role,
        },
    }


@app.post("/api/v1/auth/login", tags=["auth"])
def login(
    payload: LoginRequest,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    user = db.query(User).filter(User.email == str(payload.email)).first()
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail={"error": "invalid_credentials"})
    return {
        "access_token": create_access_token(user),
        "token_type": "bearer",
        "user": {
            "id": str(user.id),
            "email": user.email,
            "display_name": user.display_name,
            "role": user.role,
        },
    }


@app.get("/api/v1/auth/me", tags=["auth"])
def current_user(user: Annotated[User, Depends(require_user)]) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "role": user.role,
        "is_active": user.is_active,
    }


@app.post("/api/v1/auth/password-reset/request", tags=["auth"])
async def request_password_reset(
    payload: PasswordResetRequest,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    """Always returns the same generic response (no account enumeration)."""

    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if user and user.is_active:
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = datetime.now(UTC)
        db.query(PasswordResetToken).filter(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        ).update({"used_at": now}, synchronize_session=False)
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=token_hash,
                expires_at=now + timedelta(hours=1),
            )
        )
        record_audit(db, user.id, "password_reset_requested", {})
        db.commit()
        if smtp_configured():
            subject = "[TRENDORA AI] Password reset"
            text_body = (
                "A password reset was requested for your TRENDORA AI account.\n"
                f"Use this token within 1 hour: {token}\n"
                "If you did not request this, ignore this email."
            )
            try:
                await run_in_threadpool(
                    send_email,
                    recipient=user.email,
                    subject=subject,
                    text_body=text_body,
                    html_body=text_body.replace("\n", "<br/>"),
                )
            except (EmailNotConfigured, EmailDeliveryError):
                pass
    return {"status": "ok"}


@app.post("/api/v1/auth/password-reset/confirm", tags=["auth"])
def confirm_password_reset(
    payload: PasswordResetConfirm,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    token_hash = hashlib.sha256(payload.token.encode("utf-8")).hexdigest()
    reset = db.query(PasswordResetToken).filter(PasswordResetToken.token_hash == token_hash).first()
    now = datetime.now(UTC)
    if not reset or reset.used_at is not None:
        raise HTTPException(status_code=400, detail={"error": "invalid_or_expired_token"})
    expires_at = reset.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= now:
        raise HTTPException(status_code=400, detail={"error": "invalid_or_expired_token"})
    user = db.get(User, reset.user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=400, detail={"error": "invalid_or_expired_token"})
    user.password_hash = hash_password(payload.new_password)
    user.token_version = int(getattr(user, "token_version", 0) or 0) + 1
    reset.used_at = now
    record_audit(db, user.id, "password_reset_completed", {})
    db.commit()
    return {"status": "password_updated"}


@app.post("/api/v1/auth/password/change", tags=["auth"])
def change_password(
    payload: PasswordChangeRequest,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail={"error": "invalid_current_password"})
    user.password_hash = hash_password(payload.new_password)
    user.token_version = int(getattr(user, "token_version", 0) or 0) + 1
    record_audit(db, user.id, "password_changed", {})
    db.commit()
    db.refresh(user)
    return {"status": "password_updated", "access_token": create_access_token(user)}


def create_oauth_authorization(platform: str, user: User, db: Session) -> dict:
    state = secrets.token_urlsafe(32)
    state_hash = hashlib.sha256(state.encode("utf-8")).hexdigest()
    if platform == "google":
        client_id = settings.google_client_id
        redirect_uri = settings.google_redirect_uri
        auth_endpoint = "https://accounts.google.com/o/oauth2/v2/auth"
        scopes = [
            "https://www.googleapis.com/auth/youtube.upload",
            "https://www.googleapis.com/auth/youtube.readonly",
            "https://www.googleapis.com/auth/yt-analytics.readonly",
        ]
        if not client_id or not settings.google_client_secret:
            raise HTTPException(status_code=503, detail={"error": "google_oauth_not_configured"})
        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(scopes),
            "state": state,
            "access_type": "offline",
            "prompt": "consent",
        }
    else:
        client_id = settings.meta_client_id
        redirect_uri = settings.meta_redirect_uri
        auth_endpoint = f"https://www.facebook.com/{settings.meta_api_version}/dialog/oauth"
        scopes = ["pages_show_list", "pages_read_engagement", "pages_manage_posts"]
        if not client_id or not settings.meta_client_secret:
            raise HTTPException(status_code=503, detail={"error": "meta_oauth_not_configured"})
        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": ",".join(scopes),
            "state": state,
        }

    db.add(
        OAuthState(
            state_hash=state_hash,
            user_id=user.id,
            platform=platform,
            redirect_uri=redirect_uri,
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
    )
    db.commit()
    return {"authorization_url": f"{auth_endpoint}?{urlencode(params)}", "expires_in": 600}


def consume_oauth_state(platform: str, state: str, db: Session) -> OAuthState:
    state_hash = hashlib.sha256(state.encode("utf-8")).hexdigest()
    oauth_state = db.get(OAuthState, state_hash)
    if not oauth_state or oauth_state.platform != platform:
        raise HTTPException(status_code=400, detail={"error": "invalid_oauth_state"})
    expiration = oauth_state.expires_at
    if expiration.tzinfo is None:
        expiration = expiration.replace(tzinfo=UTC)
    if expiration <= datetime.now(UTC):
        db.delete(oauth_state)
        db.commit()
        raise HTTPException(status_code=400, detail={"error": "expired_oauth_state"})
    db.delete(oauth_state)
    db.commit()
    return oauth_state


@app.get("/api/v1/oauth/google/start", tags=["oauth"])
def google_oauth_start(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    return create_oauth_authorization("google", user, db)


@app.get("/api/v1/oauth/meta/start", tags=["oauth"])
def meta_oauth_start(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    return create_oauth_authorization("meta", user, db)


@app.get("/api/v1/oauth/google/callback", tags=["oauth"])
async def google_oauth_callback(
    code: str,
    state: str,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    try:
        vault = TokenVault()
    except ValueError as exc:
        raise HTTPException(status_code=503, detail={"error": "token_encryption_not_configured"}) from exc
    oauth_state = consume_oauth_state("google", state, db)
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            token_response = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.google_client_id,
                    "client_secret": settings.google_client_secret,
                    "redirect_uri": oauth_state.redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            token_response.raise_for_status()
            token_data = token_response.json()
            access_token = token_data["access_token"]
            channels_response = await client.get(
                "https://www.googleapis.com/youtube/v3/channels",
                params={"part": "id,snippet", "mine": "true"},
                headers={"Authorization": f"Bearer {access_token}"},
            )
            channels_response.raise_for_status()
            channels = channels_response.json().get("items", [])
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail={"error": "google_oauth_exchange_failed"}) from exc

    if not channels:
        raise HTTPException(status_code=422, detail={"error": "no_youtube_channel_available"})
    granted_scopes = set(token_data.get("scope", "").split())
    upload_scope = "https://www.googleapis.com/auth/youtube.upload"
    if upload_scope not in granted_scopes:
        raise HTTPException(status_code=403, detail={"error": "youtube_upload_scope_not_granted"})
    connected = []
    for channel in channels:
        channel_id = channel["id"]
        channel_name = channel.get("snippet", {}).get("title", channel_id)
        account = (
            db.query(PlatformAccount)
            .filter(
                PlatformAccount.user_id == oauth_state.user_id,
                PlatformAccount.platform == "youtube",
                PlatformAccount.external_account_id == channel_id,
            )
            .first()
        )
        if not account:
            account = PlatformAccount(
                user_id=oauth_state.user_id,
                platform="youtube",
                external_account_id=channel_id,
                display_name=channel_name,
                status="authorized",
                authorized_scopes=sorted(granted_scopes),
            )
            db.add(account)
            db.flush()
        else:
            account.display_name = channel_name
            account.status = "authorized"
            account.authorized_scopes = sorted(granted_scopes)
        credential = (
            db.query(OAuthCredential)
            .filter(OAuthCredential.platform_account_id == account.id)
            .first()
        )
        expires_in = token_data.get("expires_in")
        credential_values = {
            "encrypted_access_token": vault.encrypt(access_token),
            "encrypted_refresh_token": vault.encrypt(token_data["refresh_token"])
            if token_data.get("refresh_token")
            else (credential.encrypted_refresh_token if credential else None),
            "token_expires_at": datetime.now(UTC) + timedelta(seconds=int(expires_in))
            if expires_in
            else None,
        }
        if credential:
            for key, value in credential_values.items():
                setattr(credential, key, value)
        else:
            db.add(OAuthCredential(platform_account_id=account.id, **credential_values))
        connected.append({"id": str(account.id), "display_name": account.display_name})
    db.commit()
    return {"status": "connected", "platform": "youtube", "channels": connected}


@app.get("/api/v1/oauth/meta/callback", tags=["oauth"])
async def meta_oauth_callback(
    code: str,
    state: str,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    try:
        vault = TokenVault()
    except ValueError as exc:
        raise HTTPException(status_code=503, detail={"error": "token_encryption_not_configured"}) from exc
    oauth_state = consume_oauth_state("meta", state, db)
    token_endpoint = f"https://graph.facebook.com/{settings.meta_api_version}/oauth/access_token"
    graph_base = f"https://graph.facebook.com/{settings.meta_api_version}"
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            token_response = await client.get(
                token_endpoint,
                params={
                    "client_id": settings.meta_client_id,
                    "client_secret": settings.meta_client_secret,
                    "redirect_uri": oauth_state.redirect_uri,
                    "code": code,
                },
            )
            token_response.raise_for_status()
            token_data = token_response.json()
            pages_response = await client.get(
                f"{graph_base}/me/accounts",
                params={
                    "fields": "id,name,access_token,tasks",
                    "access_token": token_data["access_token"],
                },
            )
            pages_response.raise_for_status()
            pages = pages_response.json().get("data", [])
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise HTTPException(status_code=502, detail={"error": "meta_oauth_exchange_failed"}) from exc

    connected = []
    for page in pages:
        page_id = page["id"]
        page_name = page.get("name", page_id)
        account = (
            db.query(PlatformAccount)
            .filter(
                PlatformAccount.user_id == oauth_state.user_id,
                PlatformAccount.platform == "facebook",
                PlatformAccount.external_account_id == page_id,
            )
            .first()
        )
        if not account:
            account = PlatformAccount(
                user_id=oauth_state.user_id,
                platform="facebook",
                external_account_id=page_id,
                display_name=page_name,
                status="authorized",
                authorized_scopes=["pages_show_list", "pages_read_engagement", "pages_manage_posts"],
            )
            db.add(account)
            db.flush()
        else:
            account.display_name = page_name
            account.status = "authorized"
            account.authorized_scopes = [
                "pages_show_list",
                "pages_read_engagement",
                "pages_manage_posts",
            ]
        credential = (
            db.query(OAuthCredential)
            .filter(OAuthCredential.platform_account_id == account.id)
            .first()
        )
        encrypted_access_token = vault.encrypt(page["access_token"])
        if credential:
            credential.encrypted_access_token = encrypted_access_token
            credential.encrypted_refresh_token = None
            credential.token_expires_at = None
        else:
            db.add(
                OAuthCredential(
                    platform_account_id=account.id,
                    encrypted_access_token=encrypted_access_token,
                )
            )
        connected.append({"id": str(account.id), "display_name": account.display_name})
    db.commit()
    return {"status": "connected", "platform": "facebook", "pages": connected}


def get_or_create_policy(user_id: UUID, db: Session) -> AutomationPolicy:
    policy = db.get(AutomationPolicy, user_id)
    if not policy:
        policy = AutomationPolicy(
            user_id=user_id,
            mode="manual",
            allowed_platforms=[],
            allowed_topics=[],
            restricted_topics=[],
            daily_publish_limit=1,
            max_resource_units=1000,
            emergency_stop=True,
        )
        db.add(policy)
        db.commit()
        db.refresh(policy)
    return policy


def serialize_policy(policy: AutomationPolicy) -> dict:
    return {
        "user_id": str(policy.user_id),
        "mode": policy.mode,
        "allowed_platforms": policy.allowed_platforms,
        "allowed_topics": policy.allowed_topics,
        "restricted_topics": policy.restricted_topics,
        "daily_publish_limit": policy.daily_publish_limit,
        "max_resource_units": policy.max_resource_units,
        "emergency_stop": policy.emergency_stop,
        "updated_at": policy.updated_at.isoformat(),
    }


def enforce_content_topic_policy(policy: AutomationPolicy, content_text: str) -> None:
    normalized_text = content_text.casefold()
    if any(term.casefold() in normalized_text for term in policy.restricted_topics):
        raise HTTPException(status_code=422, detail={"error": "restricted_topic"})
    if policy.allowed_topics and not any(
        term.casefold() in normalized_text for term in policy.allowed_topics
    ):
        raise HTTPException(status_code=403, detail={"error": "topic_not_allowlisted"})


@app.get("/api/v1/automation/policy", tags=["automation"])
def read_automation_policy(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    return serialize_policy(get_or_create_policy(user.id, db))


@app.put("/api/v1/automation/policy", tags=["automation"])
def update_automation_policy(
    payload: AutomationPolicyUpdate,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_owner)],
) -> dict:
    policy = get_or_create_policy(user.id, db)
    for field, value in payload.model_dump().items():
        setattr(policy, field, value)
    record_audit(db, user.id, "automation_policy_updated", {"mode": policy.mode})
    db.commit()
    db.refresh(policy)
    return serialize_policy(policy)


@app.post("/api/v1/automation/emergency-stop", tags=["automation"])
def trigger_emergency_stop(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_owner)],
) -> dict:
    policy = get_or_create_policy(user.id, db)
    policy.emergency_stop = True
    db.query(PublishingJob).filter(
        PublishingJob.user_id == user.id,
        PublishingJob.status.in_(("draft", "needs_approval", "queued")),
    ).update({"status": "cancelled"}, synchronize_session=False)
    record_audit(db, user.id, "emergency_stop_triggered", {})
    db.commit()
    return {"emergency_stop": True}


@app.post("/api/v1/tasks", tags=["agents"], status_code=201)
def create_task(
    payload: TaskCreate,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    try:
        task_type = payload.validated_task_type()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"error": str(exc)}) from exc

    if payload.user_id != user.id:
        raise HTTPException(status_code=403, detail={"error": "user_scope_mismatch"})

    if payload.idempotency_key:
        existing = db.query(AgentTask).filter(
            AgentTask.user_id == payload.user_id,
            AgentTask.idempotency_key == payload.idempotency_key,
        ).first()
        if existing:
            return serialize_task(db, existing)

    task = AgentTask(
        user_id=payload.user_id,
        task_type=task_type,
        input_data=payload.input_data,
        idempotency_key=payload.idempotency_key,
        deadline=payload.deadline,
        status="queued",
        attempts=0,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return serialize_task(db, task)


@app.get("/api/v1/tasks", tags=["agents"])
def list_tasks(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
    user_id: Annotated[UUID | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict]:
    query = db.query(AgentTask)
    if user_id and user_id != user.id:
        raise HTTPException(status_code=403, detail={"error": "user_scope_mismatch"})
    query = query.filter(AgentTask.user_id == user.id)
    if status:
        query = query.filter(AgentTask.status == status)
    tasks = query.order_by(AgentTask.created_at.desc()).limit(limit).all()
    return [serialize_task(db, task) for task in tasks]


@app.get("/api/v1/tasks/{task_id}", tags=["agents"])
def get_task(
    task_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    task = db.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "task_not_found"})
    return serialize_task(db, task)


@app.post("/api/v1/tasks/{task_id}/transition", tags=["agents"])
def transition_task(
    task_id: UUID,
    payload: TaskTransition,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    task = db.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "task_not_found"})

    if payload.status not in TASK_TRANSITIONS.get(task.status, set()):
        raise HTTPException(
            status_code=409,
            detail={
                "error": "invalid_status_transition",
                "from": task.status,
                "to": payload.status,
            },
        )

    task.status = payload.status
    task.attempts = task.attempts + 1 if payload.status == "running" else task.attempts
    if payload.status == "running" and task.deadline:
        if task.deadline.tzinfo is None:
            deadline = task.deadline.replace(tzinfo=UTC)
        else:
            deadline = task.deadline
        if deadline <= datetime.now(UTC):
            raise HTTPException(status_code=409, detail={"error": "task_deadline_expired"})

    execution = TaskExecution(
        task_id=task.id,
        agent_name=payload.agent_name,
        status=payload.status,
        result_data=payload.result_data,
        error_data=payload.error_data,
        completed_at=datetime.now(UTC)
        if payload.status in {"succeeded", "failed", "cancelled"}
        else None,
    )
    db.add(execution)
    db.commit()
    db.refresh(task)
    return serialize_task(db, task)


@app.get("/api/v1/trends", tags=["trends"])
def list_trends(
    db: Annotated[Session, Depends(get_db)],
    _user: Annotated[User, Depends(require_user)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict]:
    trends = db.query(TrendRecord).order_by(TrendRecord.observed_at.desc()).limit(limit).all()
    return [serialize_trend(trend) for trend in trends]


@app.post("/api/v1/trends/discover/youtube", tags=["trends"])
async def discover_youtube_trends(
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    region_code: Annotated[str, Query(pattern=r"^[A-Z]{2}$")] = "US",
) -> dict:
    del user
    if not settings.youtube_data_api_key:
        raise HTTPException(
            status_code=503,
            detail={"error": "youtube_data_api_not_configured"},
        )
    try:
        provider = YouTubeTrendProvider(settings.youtube_data_api_key)
        videos = await provider.discover(region_code)
    except httpx.ConnectError as exc:
        raise HTTPException(status_code=503, detail={"error": "youtube_api_unavailable"}) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail={"error": "youtube_api_timeout"}) from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502,
            detail={"error": "youtube_api_request_failed", "status": exc.response.status_code},
        ) from exc

    return persist_youtube_observations(db, videos, region_code)


class GoogleTrendDiscoverRequest(BaseModel):
    keywords: list[str] = Field(min_length=1, max_length=5)
    geo: str = Field(default="NP", pattern=r"^[A-Z]{2}$")
    timeframe: str = Field(default="now 1-d", max_length=40)


@app.post("/api/v1/trends/discover/google", tags=["trends"])
async def discover_google_trends_endpoint(
    payload: GoogleTrendDiscoverRequest,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    del user
    try:
        records = await run_in_threadpool(
            discover_google_trends,
            payload.keywords,
            geo=payload.geo,
            timeframe=payload.timeframe,
        )
    except GoogleTrendsError as exc:
        status = 503 if exc.code == "pytrends_not_installed" else 502
        raise HTTPException(status_code=status, detail={"error": exc.code}) from exc

    observed_at = datetime.now(UTC)
    created = 0
    output: list[dict] = []
    for record in records:
        source_record_id = f"{payload.geo}:{payload.timeframe}:{record['topic']}:{observed_at.date().isoformat()}"
        existing = (
            db.query(TrendRecord)
            .filter(
                TrendRecord.source == "google_trends",
                TrendRecord.source_record_id == source_record_id,
            )
            .first()
        )
        if existing:
            existing.measured_data = record
            existing.observed_at = observed_at
            output.append(serialize_trend(existing))
            continue
        trend = TrendRecord(
            source="google_trends",
            source_record_id=source_record_id,
            topic=record["topic"],
            category=None,
            source_url=None,
            measured_data=record,
            confidence_estimate=None,
            opportunity_score_estimate=None,
            observed_at=observed_at,
        )
        db.add(trend)
        db.flush()
        db.add(
            TrendSnapshot(
                trend_id=trend.id,
                measured_data=record,
                observed_at=observed_at,
            )
        )
        created += 1
        output.append(serialize_trend(trend))
    db.commit()
    return {"items_returned": len(records), "new_records": created, "trends": output}


class FacebookDiscoverRequest(BaseModel):
    account_id: UUID


@app.post("/api/v1/trends/discover/facebook", tags=["trends"])
async def discover_facebook_trends(
    payload: FacebookDiscoverRequest,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    account = db.get(PlatformAccount, payload.account_id)
    if not account or account.user_id != user.id or account.platform != "facebook":
        raise HTTPException(status_code=404, detail={"error": "platform_account_not_found"})
    if account.status != "authorized" or not account.external_account_id:
        raise HTTPException(status_code=409, detail={"error": "facebook_account_not_authorized"})
    credential = (
        db.query(OAuthCredential)
        .filter(OAuthCredential.platform_account_id == account.id)
        .first()
    )
    if not credential:
        raise HTTPException(status_code=409, detail={"error": "facebook_credentials_unavailable"})
    try:
        access_token = TokenVault().decrypt(credential.encrypted_access_token)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail={"error": "facebook_authorization_unavailable"}) from exc

    try:
        async with httpx.AsyncClient(timeout=20) as client:
            records = await fetch_page_post_signals(
                access_token=access_token,
                page_id=account.external_account_id,
                client=client,
                api_version=settings.meta_api_version,
            )
    except FacebookSignalsError as exc:
        raise HTTPException(status_code=502, detail={"error": exc.code}) from exc

    observed_at = datetime.now(UTC)
    created = 0
    output: list[dict] = []
    for record in records:
        existing = (
            db.query(TrendRecord)
            .filter(
                TrendRecord.source == "facebook_page",
                TrendRecord.source_record_id == record["source_record_id"],
            )
            .first()
        )
        if existing:
            existing.measured_data = record["measured_data"]
            existing.observed_at = observed_at
            output.append(serialize_trend(existing))
            continue
        trend = TrendRecord(
            source="facebook_page",
            source_record_id=record["source_record_id"],
            topic=record["topic"],
            category=None,
            source_url=record["source_url"],
            measured_data=record["measured_data"],
            confidence_estimate=None,
            opportunity_score_estimate=None,
            observed_at=observed_at,
        )
        db.add(trend)
        db.flush()
        db.add(TrendSnapshot(trend_id=trend.id, measured_data=record["measured_data"], observed_at=observed_at))
        created += 1
        output.append(serialize_trend(trend))
    db.commit()
    return {"items_returned": len(records), "new_records": created, "trends": output}


class ImageGenerateRequest(BaseModel):
    prompt: str = Field(default="", max_length=500)
    storyboard_id: UUID | None = None
    width: int = Field(default=1080, ge=256, le=3840)
    height: int = Field(default=1920, ge=256, le=3840)
    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)


@app.post("/api/v1/images/generate", tags=["media"], status_code=201)
async def generate_image_endpoint(
    payload: ImageGenerateRequest,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    prompt = payload.prompt.strip()
    if payload.storyboard_id:
        storyboard = db.get(Storyboard, payload.storyboard_id)
        if not storyboard:
            raise HTTPException(status_code=404, detail={"error": "storyboard_not_found"})
        script = db.get(Script, storyboard.script_id)
        if not script or script.user_id != user.id:
            raise HTTPException(status_code=404, detail={"error": "storyboard_not_found"})
        if not prompt and storyboard.scenes:
            first_scene = storyboard.scenes[0]
            if isinstance(first_scene, dict):
                prompt = str(first_scene.get("visual_description") or "").strip()
    if len(prompt) < 3:
        raise HTTPException(status_code=422, detail={"error": "prompt_required"})

    try:
        data = await run_in_threadpool(
            generate_image_bytes,
            prompt,
            width=payload.width,
            height=payload.height,
            seed=payload.seed,
            max_bytes=settings.image_generation_max_bytes,
        )
    except ImageGenerationError as exc:
        status = 413 if exc.code == "image_too_large" else 502
        raise HTTPException(status_code=status, detail={"error": exc.code}) from exc

    image_id = uuid4()
    storage_key = f"images/{image_id}.jpg"
    storage = get_storage()
    if isinstance(storage, LocalStorage):
        await run_in_threadpool(storage.write_bytes, storage_key, data)
    else:
        await run_in_threadpool(storage.write_bytes, storage_key, data)

    digest = image_sha256(data)
    existing = db.query(MediaAsset).filter(
        MediaAsset.user_id == user.id,
        MediaAsset.sha256 == digest,
    ).first()
    if existing:
        return serialize_media_asset(existing)

    asset = MediaAsset(
        id=image_id,
        user_id=user.id,
        original_filename=f"{prompt[:60].strip() or 'ai-image'}.jpg",
        content_type="image/jpeg",
        size_bytes=len(data),
        sha256=digest,
        storage_key=storage_key,
        provenance="ai_generated",
        rights_status="user_confirmed",
        rights_note="AI-generated via Pollinations free image service; verify current terms before commercial distribution.",
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return serialize_media_asset(asset)


class StockSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=120)
    per_page: int = Field(default=5, ge=1, le=10)


@app.post("/api/v1/stock/search", tags=["media"])
async def search_stock_endpoint(
    payload: StockSearchRequest,
    user: Annotated[User, Depends(require_user)],
) -> list[dict]:
    del user
    if not settings.pexels_api_key:
        raise HTTPException(status_code=503, detail={"error": "stock_not_configured"})
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            return await search_stock_videos(
                query=payload.query,
                api_key=settings.pexels_api_key,
                client=client,
                per_page=payload.per_page,
            )
    except StockError as exc:
        raise HTTPException(status_code=502, detail={"error": exc.code}) from exc


class StockDownloadRequest(BaseModel):
    url: str = Field(min_length=10, max_length=2048)
    title: str = Field(default="", max_length=300)


@app.post("/api/v1/stock/download", tags=["media"], status_code=201)
async def download_stock_endpoint(
    payload: StockDownloadRequest,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    if not settings.pexels_api_key:
        raise HTTPException(status_code=503, detail={"error": "stock_not_configured"})
    try:
        validate_download_url(payload.url)
    except StockError as exc:
        raise HTTPException(status_code=422, detail={"error": exc.code}) from exc

    stock_id = uuid4()
    storage_key = f"media/{stock_id}.mp4"
    destination = settings.media_storage_path / storage_key
    try:
        metadata = await run_in_threadpool(
            download_stock_video,
            url=payload.url,
            destination=destination,
            max_bytes=settings.max_video_upload_bytes,
        )
    except StockError as exc:
        destination.unlink(missing_ok=True)
        status = 413 if exc.code == "stock_video_too_large" else 502
        raise HTTPException(status_code=status, detail={"error": exc.code}) from exc

    existing = db.query(MediaAsset).filter(
        MediaAsset.user_id == user.id,
        MediaAsset.sha256 == metadata["sha256"],
    ).first()
    if existing:
        destination.unlink(missing_ok=True)
        return serialize_media_asset(existing)

    filename = payload.title.strip()[:80] or "pexels-stock-video"
    asset = MediaAsset(
        id=stock_id,
        user_id=user.id,
        original_filename=f"{filename}.mp4",
        content_type="video/mp4",
        size_bytes=metadata["size_bytes"],
        sha256=metadata["sha256"],
        storage_key=storage_key,
        provenance="stock_pexels",
        rights_status="user_confirmed",
        rights_note="Downloaded from Pexels under the Pexels License (free to use); verify current terms before commercial distribution.",
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return serialize_media_asset(asset)


@app.post("/api/v1/strategies", tags=["content"], status_code=201)
def create_strategy(
    payload: StrategyCreate,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    if payload.user_id != user.id:
        raise HTTPException(status_code=403, detail={"error": "user_scope_mismatch"})
    strategy = ContentStrategy(
        user_id=payload.user_id,
        title=payload.title,
        objective=payload.objective,
        languages=payload.languages,
        categories=payload.categories,
        restrictions=payload.restrictions,
        publishing_frequency=payload.publishing_frequency,
        status="draft",
    )
    db.add(strategy)
    db.commit()
    db.refresh(strategy)
    return serialize_strategy(strategy)


@app.get("/api/v1/strategies", tags=["content"])
def list_strategies(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
    user_id: Annotated[UUID | None, Query()] = None,
) -> list[dict]:
    if user_id and user_id != user.id:
        raise HTTPException(status_code=403, detail={"error": "user_scope_mismatch"})
    query = db.query(ContentStrategy)
    query = query.filter(ContentStrategy.user_id == user.id)
    return [serialize_strategy(strategy) for strategy in query.order_by(ContentStrategy.created_at.desc()).all()]


@app.post("/api/v1/scripts", tags=["content"], status_code=201)
def create_script(
    payload: ScriptCreate,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    if payload.user_id != user.id:
        raise HTTPException(status_code=403, detail={"error": "user_scope_mismatch"})
    if payload.strategy_id:
        strategy = db.get(ContentStrategy, payload.strategy_id)
        if not strategy or strategy.user_id != user.id:
            raise HTTPException(status_code=404, detail={"error": "strategy_not_found"})
    script = Script(
        user_id=payload.user_id,
        strategy_id=payload.strategy_id,
        topic=payload.topic,
        language=payload.language,
        hook=payload.hook,
        narration=payload.narration,
        duration_seconds=payload.duration_seconds,
    )
    db.add(script)
    db.commit()
    db.refresh(script)
    return serialize_script(script)


@app.post("/api/v1/scripts/generate", tags=["content"], status_code=201)
async def generate_script(
    payload: GenerateScriptRequest,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    try:
        script, storyboard, model = await generate_script_content(
            db,
            user,
            strategy_id=payload.strategy_id,
            topic=payload.topic,
            language=payload.language,
            duration_seconds=payload.duration_seconds,
            adapter_factory=OllamaAdapter,
        )
    except ScriptGenerationError as exc:
        raise HTTPException(status_code=exc.http_status, detail={"error": exc.code}) from exc
    return {
        "script": serialize_script(script),
        "storyboard": serialize_storyboard(storyboard),
        "model": model,
        "fact_check_status": "pending",
        "copyright_status": "pending",
    }

@app.post("/api/v1/storyboards", tags=["content"], status_code=201)
def create_storyboard(
    payload: StoryboardCreate,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    script = db.get(Script, payload.script_id)
    if not script or script.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "script_not_found"})
    existing = db.query(Storyboard).filter(Storyboard.script_id == payload.script_id).first()
    if existing:
        return serialize_storyboard(existing)
    storyboard = Storyboard(
        script_id=payload.script_id,
        scenes=payload.scenes,
        export_profile=payload.export_profile,
    )
    db.add(storyboard)
    db.commit()
    db.refresh(storyboard)
    return serialize_storyboard(storyboard)


def serialize_trend(trend: TrendRecord) -> dict:
    return {
        "id": str(trend.id),
        "source": trend.source,
        "source_record_id": trend.source_record_id,
        "topic": trend.topic,
        "category": trend.category,
        "source_url": trend.source_url,
        "measured_data": trend.measured_data,
        "confidence_estimate": trend.confidence_estimate,
        "opportunity_score_estimate": trend.opportunity_score_estimate,
        "observed_at": trend.observed_at.isoformat(),
        "recorded_at": trend.recorded_at.isoformat(),
    }


def serialize_strategy(strategy: ContentStrategy) -> dict:
    return {
        "id": str(strategy.id),
        "user_id": str(strategy.user_id),
        "title": strategy.title,
        "objective": strategy.objective,
        "languages": strategy.languages,
        "categories": strategy.categories,
        "restrictions": strategy.restrictions,
        "publishing_frequency": strategy.publishing_frequency,
        "status": strategy.status,
        "created_at": strategy.created_at.isoformat(),
    }


def serialize_script(script: Script) -> dict:
    return {
        "id": str(script.id),
        "user_id": str(script.user_id),
        "strategy_id": str(script.strategy_id) if script.strategy_id else None,
        "topic": script.topic,
        "language": script.language,
        "hook": script.hook,
        "narration": script.narration,
        "duration_seconds": script.duration_seconds,
        "fact_check_status": script.fact_check_status,
        "copyright_status": script.copyright_status,
        "created_at": script.created_at.isoformat(),
    }


def serialize_storyboard(storyboard: Storyboard) -> dict:
    return {
        "id": str(storyboard.id),
        "script_id": str(storyboard.script_id),
        "scenes": storyboard.scenes,
        "export_profile": storyboard.export_profile,
        "created_at": storyboard.created_at.isoformat(),
    }


@app.get("/api/v1/platform-accounts", tags=["publishing"])
def list_platform_accounts(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
    user_id: Annotated[UUID | None, Query()] = None,
) -> list[dict]:
    query = db.query(PlatformAccount)
    if user_id and user_id != user.id:
        raise HTTPException(status_code=403, detail={"error": "user_scope_mismatch"})
    query = query.filter(PlatformAccount.user_id == user.id)
    return [serialize_platform_account(account) for account in query.order_by(PlatformAccount.created_at.desc()).all()]


@app.post("/api/v1/platform-accounts/{account_id}/disconnect", tags=["publishing"])
def disconnect_platform_account(
    account_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_owner)],
) -> dict:
    account = db.get(PlatformAccount, account_id)
    if not account or account.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "platform_account_not_found"})
    credential = (
        db.query(OAuthCredential)
        .filter(OAuthCredential.platform_account_id == account.id)
        .first()
    )
    if credential:
        db.delete(credential)
    account.status = "disconnected"
    db.query(PublishingJob).filter(
        PublishingJob.platform_account_id == account.id,
        PublishingJob.status.in_(("draft", "needs_approval", "queued")),
    ).update({"status": "cancelled"}, synchronize_session=False)
    record_audit(db, user.id, "platform_account_disconnected", {"platform": account.platform})
    db.commit()
    return {"id": str(account.id), "status": "disconnected"}


@app.post("/api/v1/media-assets", tags=["media"], status_code=201)
async def upload_video_asset(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
    video: Annotated[UploadFile, File()],
) -> dict:
    filename = Path(video.filename or "").name.strip()
    if not filename or len(filename) > 255 or Path(filename).suffix.lower() != ".mp4":
        raise HTTPException(status_code=415, detail={"error": "mp4_file_required"})
    if video.content_type not in {"video/mp4", "application/mp4", "application/octet-stream"}:
        raise HTTPException(status_code=415, detail={"error": "unsupported_media_type"})

    storage_dir = settings.media_storage_path / "media"
    storage_dir.mkdir(parents=True, exist_ok=True)
    asset_id = uuid4()
    storage_key = f"media/{asset_id}.mp4"
    destination = settings.media_storage_path / storage_key
    temp_path = destination.with_suffix(".uploading")
    digest = hashlib.sha256()
    size = 0
    header = b""
    try:
        with temp_path.open("wb") as target:
            while chunk := await video.read(1024 * 1024):
                size += len(chunk)
                if size > settings.max_video_upload_bytes:
                    raise HTTPException(status_code=413, detail={"error": "video_too_large"})
                if len(header) < 12:
                    header += chunk[: 12 - len(header)]
                digest.update(chunk)
                target.write(chunk)
        if size < 12 or header[4:8] != b"ftyp":
            raise HTTPException(status_code=415, detail={"error": "invalid_mp4_container"})
        if not has_required_mp4_boxes(temp_path):
            raise HTTPException(status_code=415, detail={"error": "invalid_mp4_structure"})
        if db.query(MediaAsset.id).filter(
            MediaAsset.user_id == user.id,
            MediaAsset.sha256 == digest.hexdigest(),
        ).first():
            raise HTTPException(status_code=409, detail={"error": "duplicate_media_asset"})
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp_path.replace(destination)
        asset = MediaAsset(
            id=asset_id,
            user_id=user.id,
            original_filename=filename,
            content_type="video/mp4",
            size_bytes=size,
            sha256=digest.hexdigest(),
            storage_key=storage_key,
        )
        db.add(asset)
        db.commit()
        db.refresh(asset)
        return serialize_media_asset(asset)
    except HTTPException:
        temp_path.unlink(missing_ok=True)
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        destination.unlink(missing_ok=True)
        temp_path.unlink(missing_ok=True)
        if "uq_media_asset_user_checksum" in str(exc) or "media_assets.user_id, media_assets.sha256" in str(exc):
            raise HTTPException(status_code=409, detail={"error": "duplicate_media_asset"}) from exc
        raise HTTPException(status_code=500, detail={"error": "media_asset_persistence_failed"}) from exc
    finally:
        await video.close()


@app.get("/api/v1/media-assets", tags=["media"])
def list_video_assets(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[dict]:
    assets = (
        db.query(MediaAsset)
        .filter(MediaAsset.user_id == user.id)
        .order_by(MediaAsset.created_at.desc())
        .limit(limit)
        .all()
    )
    return [serialize_media_asset(asset) for asset in assets]


@app.post("/api/v1/media-assets/{asset_id}/rights-confirmation", tags=["media"])
def confirm_media_rights(
    asset_id: UUID,
    payload: RightsConfirmation,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    asset = db.get(MediaAsset, asset_id)
    if not asset or asset.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "media_asset_not_found"})
    if not payload.confirmed:
        raise HTTPException(status_code=422, detail={"error": "rights_confirmation_required"})
    asset.rights_status = "user_confirmed"
    asset.rights_note = payload.license_note.strip()
    db.commit()
    db.refresh(asset)
    return serialize_media_asset(asset)


@app.post("/api/v1/render-jobs", tags=["media"], status_code=201)
def create_render_job(
    payload: RenderJobCreate,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    if payload.user_id != user.id:
        raise HTTPException(status_code=403, detail={"error": "user_scope_mismatch"})
    if payload.profile not in PROFILES:
        raise HTTPException(
            status_code=422, detail={"error": "unsupported_render_profile"}
        )
    existing = db.query(RenderJob).filter(
        RenderJob.user_id == user.id,
        RenderJob.idempotency_key == payload.idempotency_key,
    ).first()
    if existing:
        return serialize_render_job(existing)

    source = db.get(MediaAsset, payload.media_asset_id)
    if not source or source.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "media_asset_not_found"})
    if source.rights_status != "user_confirmed":
        raise HTTPException(
            status_code=409, detail={"error": "media_rights_not_confirmed"}
        )
    if payload.storyboard_id:
        storyboard = db.get(Storyboard, payload.storyboard_id)
        if not storyboard:
            raise HTTPException(status_code=404, detail={"error": "storyboard_not_found"})
        script = db.get(Script, storyboard.script_id)
        if not script or script.user_id != user.id:
            raise HTTPException(status_code=404, detail={"error": "storyboard_not_found"})
    if payload.voiceover_media_asset_id:
        voiceover = db.get(MediaAsset, payload.voiceover_media_asset_id)
        if not voiceover or voiceover.user_id != user.id:
            raise HTTPException(status_code=404, detail={"error": "voiceover_asset_not_found"})
        if voiceover.provenance != "voiceover":
            raise HTTPException(status_code=422, detail={"error": "invalid_voiceover_asset"})

    active = db.query(RenderJob.id).filter(
        RenderJob.user_id == user.id,
        RenderJob.source_media_asset_id == source.id,
        RenderJob.status.in_(("queued", "running")),
    ).first()
    if active:
        raise HTTPException(
            status_code=409, detail={"error": "render_already_in_progress"}
        )

    job = RenderJob(
        user_id=user.id,
        source_media_asset_id=source.id,
        storyboard_id=payload.storyboard_id,
        voiceover_media_asset_id=payload.voiceover_media_asset_id,
        profile=payload.profile,
        idempotency_key=payload.idempotency_key,
        max_duration_seconds=settings.render_max_duration_seconds,
        timeout_seconds=settings.render_timeout_seconds,
        max_output_bytes=settings.render_max_output_bytes,
    )
    db.add(job)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        existing = db.query(RenderJob).filter(
            RenderJob.user_id == user.id,
            RenderJob.idempotency_key == payload.idempotency_key,
        ).first()
        if existing:
            return serialize_render_job(existing)
        raise HTTPException(
            status_code=409, detail={"error": "render_job_conflict"}
        ) from exc
    db.refresh(job)
    return serialize_render_job(job)


@app.get("/api/v1/render-jobs", tags=["media"])
def list_render_jobs(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[dict]:
    jobs = (
        db.query(RenderJob)
        .filter(RenderJob.user_id == user.id)
        .order_by(RenderJob.created_at.desc())
        .limit(limit)
        .all()
    )
    return [serialize_render_job(job) for job in jobs]


@app.get("/api/v1/render-jobs/{job_id}", tags=["media"])
def get_render_job(
    job_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    job = db.get(RenderJob, job_id)
    if not job or job.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "render_job_not_found"})
    return serialize_render_job(job)


RENDER_ERROR_HTTP_STATUS = {
    "ffmpeg_unavailable": 503,
    "ffprobe_unavailable": 503,
    "render_capacity_reached": 429,
    "render_timeout": 504,
}


def render_http_error(error: RenderError) -> HTTPException:
    detail: dict[str, str] = {"error": error.code}
    if error.detail:
        detail["detail"] = error.detail[:1000]
    return HTTPException(
        status_code=RENDER_ERROR_HTTP_STATUS.get(error.code, 500),
        detail=detail,
    )


@app.post("/api/v1/render-jobs/{job_id}/run", tags=["media"])
async def run_render_job(
    job_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    job = db.get(RenderJob, job_id)
    if not job or job.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "render_job_not_found"})
    try:
        completed = await execute_render_job(db, job, user, render_fn=render_video)
    except RenderExecutionError as exc:
        raise HTTPException(status_code=exc.http_status, detail={"error": exc.code}) from exc
    return serialize_render_job(completed)

@app.post("/api/v1/publishing/jobs", tags=["publishing"], status_code=201)
def create_publishing_job(
    payload: PublishingJobCreate,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    if payload.user_id != user.id:
        raise HTTPException(status_code=403, detail={"error": "user_scope_mismatch"})
    existing = db.query(PublishingJob).filter(
        PublishingJob.user_id == user.id,
        PublishingJob.idempotency_key == payload.idempotency_key,
    ).first()
    if existing:
        return serialize_publishing_job(existing)

    account = db.get(PlatformAccount, payload.platform_account_id)
    if not account:
        raise HTTPException(status_code=404, detail={"error": "platform_account_not_found"})
    if account.user_id != payload.user_id:
        raise HTTPException(status_code=409, detail={"error": "account_user_mismatch"})
    if account.platform != payload.platform:
        raise HTTPException(status_code=409, detail={"error": "platform_mismatch"})
    if account.status not in {"connected", "authorized"}:
        raise HTTPException(status_code=409, detail={"error": "platform_account_not_authorized"})

    policy = get_or_create_policy(user.id, db)
    if policy.emergency_stop:
        raise HTTPException(status_code=423, detail={"error": "emergency_stop_enabled"})
    if payload.platform not in policy.allowed_platforms:
        raise HTTPException(status_code=403, detail={"error": "platform_not_allowed"})
    content_text = " ".join(
        str(value) for value in payload.payload.values() if isinstance(value, str)
    )
    enforce_content_topic_policy(policy, content_text)
    day_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = day_start + timedelta(days=1)
    day_count = (
        db.query(PublishingJob)
        .filter(
            PublishingJob.user_id == user.id,
            PublishingJob.status.in_(("queued", "publishing", "succeeded")),
            func.coalesce(PublishingJob.scheduled_at, PublishingJob.created_at) >= day_start,
            func.coalesce(PublishingJob.scheduled_at, PublishingJob.created_at) < day_end,
        )
        .count()
    )
    if day_count >= policy.daily_publish_limit:
        raise HTTPException(status_code=429, detail={"error": "daily_publish_limit_reached"})

    initial_status = {
        "manual": "draft",
        "assisted": "needs_approval",
        "autonomous": "queued",
    }[policy.mode]
    media_asset_id = None
    requested_asset = payload.payload.get("video_asset_id")
    if requested_asset is not None:
        try:
            media_asset_id = UUID(str(requested_asset))
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail={"error": "invalid_video_asset_id"}) from exc
        asset = db.get(MediaAsset, media_asset_id)
        if not asset or asset.user_id != user.id:
            raise HTTPException(status_code=404, detail={"error": "media_asset_not_found"})
    if payload.script_id:
        script = db.get(Script, payload.script_id)
        if not script or script.user_id != user.id:
            raise HTTPException(status_code=404, detail={"error": "script_not_found"})
    job = PublishingJob(
        user_id=payload.user_id,
        platform_account_id=payload.platform_account_id,
        script_id=payload.script_id,
        media_asset_id=media_asset_id,
        platform=payload.platform,
        status=initial_status,
        payload=payload.payload,
        idempotency_key=payload.idempotency_key,
        scheduled_at=payload.scheduled_at,
    )
    db.add(job)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail={"error": "video_already_queued_or_published_for_account"},
        ) from exc
    db.refresh(job)
    return serialize_publishing_job(job)


@app.get("/api/v1/publishing/jobs", tags=["publishing"])
def list_publishing_jobs(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[dict]:
    jobs = (
        db.query(PublishingJob)
        .filter(PublishingJob.user_id == user.id)
        .order_by(PublishingJob.created_at.desc())
        .limit(limit)
        .all()
    )
    return [serialize_publishing_job(job) for job in jobs]


@app.post("/api/v1/publishing/jobs/{job_id}/transition", tags=["publishing"])
def transition_publishing_job(
    job_id: UUID,
    payload: PublishingTransition,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    job = db.get(PublishingJob, job_id)
    if not job or job.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "publishing_job_not_found"})
    if payload.status not in PUBLISHING_TRANSITIONS.get(job.status, set()):
        raise HTTPException(
            status_code=409,
            detail={
                "error": "invalid_publishing_transition",
                "from": job.status,
                "to": payload.status,
            },
        )
    if payload.status in {"publishing", "succeeded", "failed"}:
        raise HTTPException(
            status_code=403,
            detail={"error": "provider_worker_transition_required"},
        )
    if (
        payload.status == "queued"
        and job.status == "failed"
        and job.error_data
        and job.error_data.get("delivery_uncertain")
    ):
        raise HTTPException(
            status_code=409,
            detail={"error": "provider_delivery_requires_manual_review"},
        )
    if payload.status == "queued":
        policy = get_or_create_policy(user.id, db)
        if policy.emergency_stop:
            raise HTTPException(status_code=423, detail={"error": "emergency_stop_enabled"})
        if job.platform not in policy.allowed_platforms:
            raise HTTPException(status_code=403, detail={"error": "platform_not_allowed"})
        day_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)
        day_count = (
            db.query(PublishingJob)
            .filter(
                PublishingJob.user_id == user.id,
                PublishingJob.status.in_(("queued", "publishing", "succeeded")),
                func.coalesce(PublishingJob.scheduled_at, PublishingJob.created_at) >= day_start,
                func.coalesce(PublishingJob.scheduled_at, PublishingJob.created_at) < day_end,
            )
            .count()
        )
        if day_count >= policy.daily_publish_limit:
            raise HTTPException(status_code=429, detail={"error": "daily_publish_limit_reached"})
    job.status = payload.status
    if payload.external_post_id:
        job.external_post_id = payload.external_post_id
    if payload.error_data:
        job.error_data = payload.error_data
    if payload.status == "succeeded":
        job.published_at = datetime.now(UTC)
    db.commit()
    db.refresh(job)
    return serialize_publishing_job(job)


@app.post("/api/v1/publishing/jobs/{job_id}/publish", tags=["publishing"])
async def publish_video_now(
    job_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    job = db.get(PublishingJob, job_id)
    if not job or job.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "publishing_job_not_found"})
    try:
        completed = await run_publishing_job(
            db,
            job,
            user,
            upload_video_fn=upload_video,
            publish_reel_fn=publish_reel,
            refresh_token_fn=refresh_access_token,
        )
    except PublishExecutionError as exc:
        raise HTTPException(status_code=exc.http_status, detail={"error": exc.code}) from exc
    return serialize_publishing_job(completed)

@app.get("/api/v1/analytics", tags=["analytics"])
def list_analytics_snapshots(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[dict]:
    snapshots = (
        db.query(AnalyticsSnapshot)
        .filter(AnalyticsSnapshot.user_id == user.id)
        .order_by(AnalyticsSnapshot.observed_at.desc())
        .limit(limit)
        .all()
    )
    return [serialize_analytics_snapshot(snapshot) for snapshot in snapshots]


@app.post("/api/v1/analytics/sync/{job_id}", tags=["analytics"], status_code=201)
async def sync_publishing_analytics(
    job_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    job = db.get(PublishingJob, job_id)
    if not job or job.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "publishing_job_not_found"})
    try:
        snapshot = await sync_job_analytics(
            db,
            job,
            user,
            fetch_youtube=fetch_youtube_metrics,
            fetch_facebook=fetch_facebook_metrics,
            refresh_fn=refresh_access_token,
        )
    except AnalyticsSyncError as exc:
        raise HTTPException(status_code=exc.http_status, detail={"error": exc.code}) from exc
    return serialize_analytics_snapshot(snapshot)


@app.get("/api/v1/analytics/insights", tags=["analytics"])
def read_analytics_insights(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    return build_insights(db, user)


@app.post("/api/v1/analytics/learn", tags=["analytics"])
def run_analytics_learning(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    observations = run_learning_cycle(db, user)
    record_audit(db, user.id, "analytics_learning_cycle", {"observations": len(observations)})
    db.commit()
    return {"observations": observations}


@app.get("/api/v1/audience/insights", tags=["audience"])
def read_audience_insights(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    return build_audience_insights(db, user)

@app.get("/api/v1/memory", tags=["memory"])
def list_memory(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[dict]:
    entries = (
        db.query(MemoryEntry)
        .filter(MemoryEntry.user_id == user.id)
        .order_by(MemoryEntry.created_at.desc())
        .limit(limit)
        .all()
    )
    return [serialize_memory(entry) for entry in entries]


@app.get("/api/v1/memory/export", tags=["memory"])
def export_memory(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    entries = (
        db.query(MemoryEntry)
        .filter(MemoryEntry.user_id == user.id)
        .order_by(MemoryEntry.created_at.asc())
        .all()
    )
    return {
        "user_id": str(user.id),
        "exported_at": datetime.now(UTC).isoformat(),
        "memories": [serialize_memory(entry) for entry in entries],
    }


@app.post("/api/v1/memory", tags=["memory"], status_code=201)
def create_memory(
    payload: MemoryCreate,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    entry = MemoryEntry(
        user_id=user.id,
        category=payload.category.strip(),
        content=payload.content.strip(),
        origin="user",
        is_verified_user_preference=True,
        confidence=1.0,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return serialize_memory(entry)


@app.put("/api/v1/memory/{memory_id}", tags=["memory"])
def update_memory(
    memory_id: UUID,
    payload: MemoryUpdate,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    entry = db.get(MemoryEntry, memory_id)
    if not entry or entry.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "memory_not_found"})
    if payload.category is not None:
        entry.category = payload.category.strip()
    if payload.content is not None:
        entry.content = payload.content.strip()
    db.commit()
    db.refresh(entry)
    return serialize_memory(entry)


@app.delete("/api/v1/memory/{memory_id}", tags=["memory"])
def delete_memory(
    memory_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    entry = db.get(MemoryEntry, memory_id)
    if not entry or entry.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "memory_not_found"})
    db.delete(entry)
    db.commit()
    return {"id": str(memory_id), "status": "deleted"}


@app.post("/api/v1/email/test", tags=["email"])
def send_test_email(
    user: Annotated[User, Depends(require_user)],
) -> dict:
    if not smtp_configured():
        raise HTTPException(status_code=503, detail={"error": "smtp_not_configured"})
    subject, text_body, html_body = build_test_email(user.email)
    try:
        send_email(recipient=user.email, subject=subject, text_body=text_body, html_body=html_body)
    except EmailNotConfigured as exc:
        raise HTTPException(status_code=503, detail={"error": "smtp_not_configured"}) from exc
    except EmailDeliveryError as exc:
        raise HTTPException(status_code=502, detail={"error": "email_delivery_failed"}) from exc
    return {"status": "sent", "recipient": user.email}


@app.post("/api/v1/email/weekly-report", tags=["email"])
def send_weekly_report(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    if not smtp_configured():
        raise HTTPException(status_code=503, detail={"error": "smtp_not_configured"})
    insights = build_insights(db, user)
    lines = [
        "Your TRENDORA AI weekly performance summary is ready.",
        f"Posts with measured metrics: {insights['posts_with_metrics']}",
        f"Total measured views: {insights['total_views']}",
        f"Average engagement rate: {insights['average_engagement_rate'] if insights['average_engagement_rate'] is not None else 'not enough measured data'}",
    ]
    for platform, entry in sorted(insights["platforms"].items()):
        lines.append(
            f"{platform}: {entry['posts']} posts, {entry['total_views']} measured views"
        )
    if insights["top_posts"]:
        top = insights["top_posts"][0]
        lines.append(
            f"Top post: {top['platform']} {top['external_post_id']} "
            f"({top['metrics'].get('view_count', top['metrics'].get('total_views', 'no view data'))} views)"
        )
    subject = "[TRENDORA AI] Weekly performance report"
    text_body = "\n".join(lines)
    html_body = "<br/>".join(line.replace("<", "&lt;").replace(">", "&gt;") for line in lines)
    try:
        send_email(recipient=user.email, subject=subject, text_body=text_body, html_body=html_body)
    except EmailNotConfigured as exc:
        raise HTTPException(status_code=503, detail={"error": "smtp_not_configured"}) from exc
    except EmailDeliveryError as exc:
        raise HTTPException(status_code=502, detail={"error": "email_delivery_failed"}) from exc
    record_audit(db, user.id, "weekly_report_sent", {"posts": insights["posts_with_metrics"]})
    db.commit()
    return {"status": "sent", "recipient": user.email, "posts_with_metrics": insights["posts_with_metrics"]}


def serialize_analytics_snapshot(snapshot: AnalyticsSnapshot) -> dict:
    return {
        "id": str(snapshot.id),
        "user_id": str(snapshot.user_id),
        "publishing_job_id": str(snapshot.publishing_job_id) if snapshot.publishing_job_id else None,
        "platform": snapshot.platform,
        "external_post_id": snapshot.external_post_id,
        "metrics": snapshot.metrics,
        "source": snapshot.source,
        "observed_at": snapshot.observed_at.isoformat(),
        "created_at": snapshot.created_at.isoformat(),
    }


@app.post("/api/v1/media-assets/{asset_id}/thumbnail", tags=["media"], status_code=201)
async def create_thumbnail(
    asset_id: UUID,
    payload: ThumbnailCreate,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    asset = db.get(MediaAsset, asset_id)
    if not asset or asset.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "media_asset_not_found"})
    if asset.rights_status != "user_confirmed":
        raise HTTPException(status_code=409, detail={"error": "media_rights_not_confirmed"})
    asset_root = settings.media_storage_path.resolve()
    video_path = (asset_root / asset.storage_key).resolve()
    if not video_path.is_relative_to(asset_root) or not video_path.is_file():
        raise HTTPException(status_code=409, detail={"error": "media_asset_unavailable"})

    thumbnail_id = uuid4()
    storage_key = f"thumbnails/{thumbnail_id}.png"
    output_path = settings.media_storage_path / storage_key
    try:
        metadata = await run_in_threadpool(
            generate_thumbnail,
            video_path=video_path,
            output_path=output_path,
            title=payload.title or Path(asset.original_filename).stem.replace("-", " ").replace("_", " "),
            profile=payload.profile,
            ffmpeg_binary=settings.ffmpeg_binary,
        )
    except ThumbnailError as exc:
        output_path.unlink(missing_ok=True)
        status = 503 if exc.code == "ffmpeg_unavailable" else 422
        raise HTTPException(status_code=status, detail={"error": exc.code}) from exc

    digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
    existing = db.query(MediaAsset).filter(
        MediaAsset.user_id == user.id,
        MediaAsset.sha256 == digest,
    ).first()
    if existing:
        output_path.unlink(missing_ok=True)
        return serialize_media_asset(existing)

    thumbnail_asset = MediaAsset(
        id=thumbnail_id,
        user_id=user.id,
        original_filename=f"{Path(asset.original_filename).stem}-thumbnail.png",
        content_type="image/png",
        size_bytes=metadata["size_bytes"],
        sha256=digest,
        storage_key=storage_key,
        provenance="rendered_thumbnail",
        rights_status=asset.rights_status,
        rights_note=f"Generated from user-confirmed source media asset {asset.id}.",
    )
    db.add(thumbnail_asset)
    db.commit()
    db.refresh(thumbnail_asset)
    return serialize_media_asset(thumbnail_asset)


class CommandRequest(BaseModel):
    instruction: str = Field(min_length=2, max_length=4000)


class PlannedTask(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    task_type: str = Field(min_length=2, max_length=80)
    input: dict = Field(default_factory=dict)


class CommandPlan(BaseModel):
    summary: str = Field(min_length=1, max_length=2000)
    tasks: list[PlannedTask] = Field(min_length=1, max_length=20)


@app.post("/api/v1/command", tags=["agents"], status_code=201)
async def run_command(
    payload: CommandRequest,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    allowed = ", ".join(sorted(TASK_TYPES))
    adapter = OllamaAdapter(settings.ollama_base_url, settings.ollama_model)
    try:
        generated = await adapter.generate(
            GenerateRequest(
                system=(
                    "You are the TRENDORA AI central orchestrator. Translate the user's "
                    "instruction into a bounded structured plan. Only use these task types: "
                    f"{allowed}. Never include credentials, system commands, or publishing "
                    "actions that bypass user policy. Return only JSON matching the schema."
                ),
                prompt=f"User instruction:\n{payload.instruction}",
                format=CommandPlan.model_json_schema(),
                temperature=0.3,
            )
        )
    except httpx.ConnectError as exc:
        raise HTTPException(status_code=503, detail={"error": "ollama_unavailable"}) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail={"error": "ollama_generation_timeout"}) from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502,
            detail={"error": "ollama_generation_failed", "status": exc.response.status_code},
        ) from exc

    try:
        plan = CommandPlan.model_validate_json(generated["response"])
    except (ValidationError, ValueError, KeyError) as exc:
        raise HTTPException(status_code=502, detail={"error": "invalid_model_output"}) from exc

    created: list[dict] = []
    for item in plan.tasks:
        if item.task_type not in TASK_TYPES:
            raise HTTPException(status_code=502, detail={"error": "invalid_model_output"})
        task = AgentTask(
            user_id=user.id,
            task_type=item.task_type,
            status="queued",
            input_data={
                "title": item.title,
                "instruction": payload.instruction,
                "params": item.input if isinstance(item.input, dict) else {},
                "source": "command_center",
            },
        )
        db.add(task)
        db.flush()
        created.append({"id": str(task.id), "title": item.title, "task_type": item.task_type, "status": task.status})
    db.commit()
    return {"summary": plan.summary, "model": generated.get("model", settings.ollama_model), "tasks": created}


@app.post("/api/v1/scripts/{script_id}/voiceover", tags=["content"], status_code=201)
async def generate_script_voiceover(
    script_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
    payload: VoiceoverRequest | None = None,
) -> dict:
    script = db.get(Script, script_id)
    if not script or script.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "script_not_found"})
    request = payload or VoiceoverRequest()
    try:
        asset = await generate_voiceover_asset(
            db,
            user,
            script,
            engine=request.engine,
            voice=request.voice,
            language=request.language,
            exaggeration=request.exaggeration,
            speed=request.speed,
            reference_media_asset_id=request.reference_media_asset_id,
            synthesize_fn=synthesize_with_engine,
        )
    except VoiceoverGenerationError as exc:
        raise HTTPException(status_code=exc.http_status, detail={"error": exc.code}) from exc
    return serialize_media_asset(asset)

@app.post("/api/v1/media-assets/{asset_id}/transcribe-subtitles", tags=["media"], status_code=201)
async def transcribe_media_subtitles(
    asset_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    asset = db.get(MediaAsset, asset_id)
    if not asset or asset.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "media_asset_not_found"})
    if not whisper_available(settings.whisper_binary, settings.whisper_model):
        raise HTTPException(status_code=503, detail={"error": "whisper_not_configured"})
    asset_root = settings.media_storage_path.resolve()
    media_path = (asset_root / asset.storage_key).resolve()
    if not media_path.is_relative_to(asset_root) or not media_path.is_file():
        raise HTTPException(status_code=409, detail={"error": "media_asset_unavailable"})

    subtitle_id = uuid4()
    storage_key = f"subtitles/{subtitle_id}.ass"
    output_path = settings.media_storage_path / storage_key
    try:
        metadata = await run_in_threadpool(
            transcribe_media,
            media_path=media_path,
            output_ass_path=output_path,
            whisper_binary=settings.whisper_binary,
            whisper_model=settings.whisper_model,
            timeout_seconds=settings.whisper_timeout_seconds,
        )
    except VoiceError as exc:
        output_path.unlink(missing_ok=True)
        status = 503 if exc.code == "whisper_not_configured" else 502
        raise HTTPException(status_code=status, detail={"error": exc.code}) from exc

    digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
    subtitle_asset = MediaAsset(
        id=subtitle_id,
        user_id=user.id,
        original_filename=f"{Path(asset.original_filename).stem}-subtitles.ass",
        content_type="text/x-ass",
        size_bytes=metadata["size_bytes"],
        sha256=digest,
        storage_key=storage_key,
        provenance="transcript_subtitles",
        rights_status=asset.rights_status,
        rights_note=f"Transcribed from user media asset {asset.id} with the configured local Whisper model.",
    )
    db.add(subtitle_asset)
    db.commit()
    db.refresh(subtitle_asset)
    return serialize_media_asset(subtitle_asset)


@app.post("/api/v1/scripts/{script_id}/fact-check", tags=["content"])
async def run_fact_check(
    script_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    script = db.get(Script, script_id)
    if not script or script.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "script_not_found"})
    try:
        return await fact_check_script(db, user, script, adapter_factory=OllamaAdapter)
    except ScriptGenerationError as exc:
        raise HTTPException(status_code=exc.http_status, detail={"error": exc.code}) from exc


@app.post("/api/v1/scripts/{script_id}/copyright-check", tags=["content"])
def run_copyright_check(
    script_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_user)],
) -> dict:
    script = db.get(Script, script_id)
    if not script or script.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "script_not_found"})
    return copyright_check_script(db, user, script)


def serialize_platform_account(account: PlatformAccount) -> dict:
    return {
        "id": str(account.id),
        "user_id": str(account.user_id),
        "platform": account.platform,
        "external_account_id": account.external_account_id,
        "display_name": account.display_name,
        "status": account.status,
        "authorized_scopes": account.authorized_scopes,
        "created_at": account.created_at.isoformat(),
    }


def serialize_publishing_job(job: PublishingJob) -> dict:
    return {
        "id": str(job.id),
        "user_id": str(job.user_id),
        "platform_account_id": str(job.platform_account_id),
        "script_id": str(job.script_id) if job.script_id else None,
        "media_asset_id": str(job.media_asset_id) if job.media_asset_id else None,
        "platform": job.platform,
        "status": job.status,
        "payload": job.payload,
        "idempotency_key": job.idempotency_key,
        "external_post_id": job.external_post_id,
        "error": job.error_data,
        "scheduled_at": job.scheduled_at.isoformat() if job.scheduled_at else None,
        "published_at": job.published_at.isoformat() if job.published_at else None,
        "created_at": job.created_at.isoformat(),
    }


def serialize_media_asset(asset: MediaAsset) -> dict:
    return {
        "id": str(asset.id),
        "original_filename": asset.original_filename,
        "content_type": asset.content_type,
        "size_bytes": asset.size_bytes,
        "sha256": asset.sha256,
        "provenance": asset.provenance,
        "rights_status": asset.rights_status,
        "rights_note": asset.rights_note,
        "created_at": asset.created_at.isoformat(),
    }


def serialize_render_job(job: RenderJob) -> dict:
    return {
        "id": str(job.id),
        "user_id": str(job.user_id),
        "source_media_asset_id": str(job.source_media_asset_id),
        "storyboard_id": str(job.storyboard_id) if job.storyboard_id else None,
        "voiceover_media_asset_id": str(job.voiceover_media_asset_id)
        if job.voiceover_media_asset_id
        else None,
        "output_media_asset_id": str(job.output_media_asset_id)
        if job.output_media_asset_id
        else None,
        "profile": job.profile,
        "status": job.status,
        "idempotency_key": job.idempotency_key,
        "attempts": job.attempts,
        "progress": job.progress,
        "max_duration_seconds": job.max_duration_seconds,
        "timeout_seconds": job.timeout_seconds,
        "max_output_bytes": job.max_output_bytes,
        "output_size_bytes": job.output_size_bytes,
        "output_sha256": job.output_sha256,
        "output_duration_seconds": job.output_duration_seconds,
        "error": job.error_data,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
        "created_at": job.created_at.isoformat(),
    }


def has_required_mp4_boxes(path: Path) -> bool:
    file_size = path.stat().st_size
    offset = 0
    found = set()
    with path.open("rb") as media_file:
        while offset + 8 <= file_size:
            media_file.seek(offset)
            box_header = media_file.read(8)
            box_size = int.from_bytes(box_header[:4], "big")
            box_type = box_header[4:8]
            header_size = 8
            if box_size == 1:
                extended_size = media_file.read(8)
                if len(extended_size) != 8:
                    return False
                box_size = int.from_bytes(extended_size, "big")
                header_size = 16
            elif box_size == 0:
                box_size = file_size - offset
            if box_size < header_size or box_size > file_size - offset:
                return False
            found.add(box_type)
            offset += box_size
    return offset == file_size and b"moov" in found and b"mdat" in found


def serialize_task(db: Session, task: AgentTask) -> dict:
    executions = (
        db.query(TaskExecution)
        .filter(TaskExecution.task_id == task.id)
        .order_by(TaskExecution.started_at.asc())
        .all()
    )
    return {
        "id": str(task.id),
        "user_id": str(task.user_id),
        "task_type": task.task_type,
        "status": task.status,
        "input": task.input_data,
        "idempotency_key": task.idempotency_key,
        "attempts": task.attempts,
        "deadline": task.deadline.isoformat() if task.deadline else None,
        "created_at": task.created_at.isoformat(),
        "updated_at": task.updated_at.isoformat(),
        "executions": [
            {
                "id": str(execution.id),
                "agent_name": execution.agent_name,
                "status": execution.status,
                "result": execution.result_data,
                "error": execution.error_data,
                "started_at": execution.started_at.isoformat(),
                "completed_at": execution.completed_at.isoformat()
                if execution.completed_at
                else None,
            }
            for execution in executions
        ],
    }


@app.get("/{full_path:path}", include_in_schema=False)
def serve_frontend(full_path: str):
    """Serve the built SPA when FRONTEND_DIST is configured (desktop app)."""

    from fastapi.responses import FileResponse

    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail={"error": "not_found"})
    dist = Path(settings.frontend_dist) if settings.frontend_dist else None
    if not dist or not dist.is_dir():
        raise HTTPException(status_code=404, detail={"error": "frontend_not_configured"})
    candidate = (dist / full_path).resolve()
    if full_path and candidate.is_relative_to(dist.resolve()) and candidate.is_file():
        return FileResponse(candidate)
    index = dist / "index.html"
    if index.is_file():
        return FileResponse(index)
    raise HTTPException(status_code=404, detail={"error": "frontend_not_configured"})
