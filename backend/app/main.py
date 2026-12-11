from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agents import TASK_TRANSITIONS, TaskCreate, TaskTransition
from app.ai import GenerateRequest, OllamaAdapter
from app.auth import (
    LoginRequest,
    RegisterRequest,
    create_access_token,
    hash_password,
    require_user,
    verify_password,
)
from app.config import get_settings
from app.database import engine, get_db
from app.domain import (
    ScriptCreate,
    StoryboardCreate,
    StrategyCreate,
    TrendCreate,
)
from app.models import (
    AgentTask,
    ContentStrategy,
    PlatformAccount,
    PublishingJob,
    Script,
    Storyboard,
    TaskExecution,
    TrendRecord,
    User,
)
from app.publishing import (
    PUBLISHING_TRANSITIONS,
    PlatformAccountCreate,
    PublishingJobCreate,
    PublishingTransition,
)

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
    allow_methods=["GET", "POST", "OPTIONS"],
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


@app.post("/api/v1/ai/generate", tags=["ai"])
async def generate_ai(payload: GenerateRequest) -> dict:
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
        role="owner",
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


@app.post("/api/v1/tasks", tags=["agents"], status_code=201)
def create_task(
    payload: TaskCreate,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    try:
        task_type = payload.validated_task_type()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"error": str(exc)}) from exc

    if not db.get(User, payload.user_id):
        raise HTTPException(status_code=404, detail={"error": "user_not_found"})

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
    user_id: Annotated[UUID | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict]:
    query = db.query(AgentTask)
    if user_id:
        query = query.filter(AgentTask.user_id == user_id)
    if status:
        query = query.filter(AgentTask.status == status)
    tasks = query.order_by(AgentTask.created_at.desc()).limit(limit).all()
    return [serialize_task(db, task) for task in tasks]


@app.get("/api/v1/tasks/{task_id}", tags=["agents"])
def get_task(
    task_id: UUID,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    task = db.get(AgentTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail={"error": "task_not_found"})
    return serialize_task(db, task)


@app.post("/api/v1/tasks/{task_id}/transition", tags=["agents"])
def transition_task(
    task_id: UUID,
    payload: TaskTransition,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    task = db.get(AgentTask, task_id)
    if not task:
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
    task.attempts = task.attempts + 1 if payload.status in {"running", "failed"} else task.attempts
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


@app.post("/api/v1/trends", tags=["trends"], status_code=201)
def create_trend(
    payload: TrendCreate,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    trend = TrendRecord(
        source=payload.source,
        source_record_id=payload.source_record_id,
        topic=payload.topic,
        category=payload.category,
        source_url=payload.source_url,
        measured_data=payload.measured_data,
        confidence_estimate=payload.confidence_estimate,
        opportunity_score_estimate=payload.opportunity_score_estimate,
        observed_at=payload.observed_at,
    )
    db.add(trend)
    db.commit()
    db.refresh(trend)
    return serialize_trend(trend)


@app.get("/api/v1/trends", tags=["trends"])
def list_trends(
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict]:
    trends = db.query(TrendRecord).order_by(TrendRecord.observed_at.desc()).limit(limit).all()
    return [serialize_trend(trend) for trend in trends]


@app.post("/api/v1/strategies", tags=["content"], status_code=201)
def create_strategy(
    payload: StrategyCreate,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    if not db.get(User, payload.user_id):
        raise HTTPException(status_code=404, detail={"error": "user_not_found"})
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
    user_id: Annotated[UUID | None, Query()] = None,
) -> list[dict]:
    query = db.query(ContentStrategy)
    if user_id:
        query = query.filter(ContentStrategy.user_id == user_id)
    return [serialize_strategy(strategy) for strategy in query.order_by(ContentStrategy.created_at.desc()).all()]


@app.post("/api/v1/scripts", tags=["content"], status_code=201)
def create_script(
    payload: ScriptCreate,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    if not db.get(User, payload.user_id):
        raise HTTPException(status_code=404, detail={"error": "user_not_found"})
    if payload.strategy_id and not db.get(ContentStrategy, payload.strategy_id):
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


@app.post("/api/v1/storyboards", tags=["content"], status_code=201)
def create_storyboard(
    payload: StoryboardCreate,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    if not db.get(Script, payload.script_id):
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


@app.post("/api/v1/platform-accounts", tags=["publishing"], status_code=201)
def create_platform_account(
    payload: PlatformAccountCreate,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    if not db.get(User, payload.user_id):
        raise HTTPException(status_code=404, detail={"error": "user_not_found"})
    account = PlatformAccount(
        user_id=payload.user_id,
        platform=payload.platform,
        external_account_id=payload.external_account_id,
        display_name=payload.display_name,
        status=payload.status,
        authorized_scopes=payload.authorized_scopes,
    )
    db.add(account)
    db.commit()
    db.refresh(account)
    return serialize_platform_account(account)


@app.get("/api/v1/platform-accounts", tags=["publishing"])
def list_platform_accounts(
    db: Annotated[Session, Depends(get_db)],
    user_id: Annotated[UUID | None, Query()] = None,
) -> list[dict]:
    query = db.query(PlatformAccount)
    if user_id:
        query = query.filter(PlatformAccount.user_id == user_id)
    return [serialize_platform_account(account) for account in query.order_by(PlatformAccount.created_at.desc()).all()]


@app.post("/api/v1/publishing/jobs", tags=["publishing"], status_code=201)
def create_publishing_job(
    payload: PublishingJobCreate,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    existing = db.query(PublishingJob).filter(
        PublishingJob.idempotency_key == payload.idempotency_key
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

    job = PublishingJob(
        user_id=payload.user_id,
        platform_account_id=payload.platform_account_id,
        script_id=payload.script_id,
        platform=payload.platform,
        status="draft",
        payload=payload.payload,
        idempotency_key=payload.idempotency_key,
        scheduled_at=payload.scheduled_at,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return serialize_publishing_job(job)


@app.post("/api/v1/publishing/jobs/{job_id}/transition", tags=["publishing"])
def transition_publishing_job(
    job_id: UUID,
    payload: PublishingTransition,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    job = db.get(PublishingJob, job_id)
    if not job:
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
