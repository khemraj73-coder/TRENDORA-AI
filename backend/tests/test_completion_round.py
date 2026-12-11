import asyncio
import re
import sys
import types
from datetime import UTC, datetime
from typing import ClassVar
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app import worker
from app.analytics_service import settings as analytics_settings
from app.auth import require_user, verify_password
from app.database import get_db
from app.main import app, settings
from app.models import (
    AgentTask,
    AnalyticsSnapshot,
    AuditLog,
    AutomationPolicy,
    Base,
    ContentStrategy,
    OAuthCredential,
    PlatformAccount,
    PublishingJob,
    Script,
    User,
)
from app.stock_media import search_stock_videos
from app.token_vault import TokenVault
from app.trends import DiscoveredVideo


def _engine(tmp_path, name):
    engine = create_engine(
        f"sqlite:///{tmp_path / name}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine)


def _override(app_module, engine, user):
    def override_db():
        with Session(engine) as session:
            yield session

    app_module.dependency_overrides[get_db] = override_db
    app_module.dependency_overrides[require_user] = lambda: user


def test_analytics_and_audience_insights(tmp_path, monkeypatch) -> None:
    engine, factory = _engine(tmp_path, "insights.sqlite3")
    with factory() as session:
        user = User(
            id=uuid4(), email="insights@example.com", display_name="Insights",
            password_hash="test", is_active=True, role="owner",
        )
        script = Script(
            id=uuid4(), user_id=user.id, topic="Tech", language="ne",
            hook="Hook", narration="Narration", duration_seconds=30,
        )
        job = PublishingJob(
            id=uuid4(), user_id=user.id, platform_account_id=uuid4(),
            script_id=script.id, platform="youtube", status="succeeded",
            payload={}, idempotency_key="insights-1", external_post_id="vid-1",
        )
        snapshot = AnalyticsSnapshot(
            user_id=user.id, publishing_job_id=job.id, platform="youtube",
            external_post_id="vid-1",
            metrics={"view_count": 1000, "like_count": 100, "comment_count": 50},
            source="youtube_videos_statistics", observed_at=datetime.now(UTC),
        )
        session.add_all([user, script, snapshot])
        session.commit()
        # job needs a real account FK target not enforced by sqlite FK pragma off; add job after
        job.platform_account_id = uuid4()
        session.add(job)
        session.commit()
        owner = User(id=user.id, email=user.email, display_name=user.display_name, role="owner", is_active=True)
    _override(app, engine, owner)
    client = TestClient(app)

    insights = client.get("/api/v1/analytics/insights")
    assert insights.status_code == 200, insights.text
    data = insights.json()
    assert data["total_views"] == 1000
    assert data["average_engagement_rate"] == 0.15
    assert data["platforms"]["youtube"]["posts"] == 1

    audience = client.get("/api/v1/audience/insights")
    assert audience.status_code == 200
    assert audience.json()["languages"][0]["language"] == "ne"
    assert audience.json()["languages"][0]["measured_views"] == 1000

    app.dependency_overrides.clear()
    engine.dispose()


def test_worker_auto_syncs_analytics(tmp_path, monkeypatch) -> None:
    engine, factory = _engine(tmp_path, "autosync.sqlite3")
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(analytics_settings, "token_encryption_key", key)
    monkeypatch.setattr(worker, "SessionLocal", factory)

    with factory() as session:
        user = User(
            id=uuid4(), email="sync@example.com", display_name="Sync",
            password_hash="test", is_active=True, role="owner",
        )
        account = PlatformAccount(
            id=uuid4(), user_id=user.id, platform="youtube",
            external_account_id="chan-1", display_name="Chan",
            status="authorized", authorized_scopes=["https://www.googleapis.com/auth/youtube.upload"],
        )
        job = PublishingJob(
            id=uuid4(), user_id=user.id, platform_account_id=account.id,
            platform="youtube", status="succeeded", payload={},
            idempotency_key="sync-1", external_post_id="vid-9",
            published_at=datetime.now(UTC),
        )
        session.add_all([
            user, account, job,
            OAuthCredential(
                platform_account_id=account.id,
                encrypted_access_token=TokenVault(key).encrypt("tok"),
            ),
        ])
        session.commit()

    async def fake_fetch(**kwargs):
        return {"view_count": 42}

    monkeypatch.setattr(worker, "fetch_youtube_metrics", fake_fetch)
    counts = worker.sync_all_analytics()
    assert counts["succeeded"] == 1, counts

    with factory() as session:
        snapshots = session.query(AnalyticsSnapshot).all()
        assert len(snapshots) == 1
        assert snapshots[0].metrics["view_count"] == 42
    engine.dispose()


def test_autonomous_chain_trend_to_script(tmp_path, monkeypatch) -> None:
    engine, factory = _engine(tmp_path, "chain.sqlite3")
    monkeypatch.setattr(worker, "SessionLocal", factory)
    monkeypatch.setattr(worker.settings if hasattr(worker, "settings") else analytics_settings, "youtube_data_api_key", "test-key", raising=False)

    with factory() as session:
        user = User(
            id=uuid4(), email="chain@example.com", display_name="Chain",
            password_hash="test", is_active=True, role="owner",
        )
        strategy = ContentStrategy(
            id=uuid4(), user_id=user.id, title="Daily tech", objective="Teach tech",
            languages=["en"], categories=["technology"], restrictions=[],
            publishing_frequency=1,
        )
        session.add_all([
            user, strategy,
            AutomationPolicy(
                user_id=user.id, mode="autonomous", allowed_platforms=["youtube"],
                daily_publish_limit=2, max_resource_units=1000, emergency_stop=False,
            ),
        ])
        session.flush()
        task = AgentTask(
            user_id=user.id, task_type="trend_research", status="queued",
            input_data={"region": "US"},
        )
        session.add(task)
        session.commit()
        strategy_id = strategy.id

    class FakeProvider:
        def __init__(self, api_key):
            pass

        async def discover(self, region):
            return [
                DiscoveredVideo(
                    video_id="v1", title="AI breakthrough today", category_id="28",
                    published_at=datetime.now(UTC), view_count=5000,
                    like_count=100, comment_count=10,
                )
            ]

    monkeypatch.setattr(worker, "YouTubeTrendProvider", FakeProvider)
    # worker reads get_settings() youtube key
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "youtube_data_api_key", "test-key")

    counts = worker.process_agent_tasks()
    assert counts["succeeded"] == 1, counts

    with factory() as session:
        chained = (
            session.query(AgentTask)
            .filter_by(task_type="script_writing")
            .all()
        )
        assert len(chained) == 1
        assert chained[0].input_data["topic"] == "AI breakthrough today"
        assert chained[0].input_data["strategy_id"] == str(strategy_id)
        assert chained[0].input_data["source"] == "autonomous_chain"
    engine.dispose()


def test_google_trends_endpoint_with_fake_pytrends(tmp_path, monkeypatch) -> None:
    engine, factory = _engine(tmp_path, "gtrends.sqlite3")
    with factory() as session:
        user = User(
            id=uuid4(), email="gt@example.com", display_name="GT",
            password_hash="test", is_active=True, role="owner",
        )
        session.add(user)
        session.commit()
        owner = User(id=user.id, email=user.email, display_name=user.display_name, role="owner", is_active=True)
    _override(app, engine, owner)

    class FakeSeries:
        def tolist(self):
            return [10, 50, 90]

    class FakeFrame:
        columns: ClassVar[list[str]] = ["AI technology"]

        def __len__(self):
            return 3

        def __getitem__(self, key):
            return FakeSeries()

    class FakeTrendReq:
        def __init__(self, *args, **kwargs):
            pass

        def build_payload(self, keywords, **kwargs):
            pass

        def interest_over_time(self):
            return FakeFrame()

    request_module = types.ModuleType("pytrends.request")
    request_module.TrendReq = FakeTrendReq
    package = types.ModuleType("pytrends")
    monkeypatch.setitem(sys.modules, "pytrends", package)
    monkeypatch.setitem(sys.modules, "pytrends.request", request_module)

    client = TestClient(app)
    response = client.post(
        "/api/v1/trends/discover/google",
        json={"keywords": ["AI technology"], "geo": "NP"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["items_returned"] == 1
    assert data["trends"][0]["measured_data"]["average_interest"] == 50.0

    again = client.post(
        "/api/v1/trends/discover/google",
        json={"keywords": ["AI technology"], "geo": "NP"},
    )
    assert again.json()["new_records"] == 0

    app.dependency_overrides.clear()
    engine.dispose()


def test_stock_search_parser_and_gated_endpoint(tmp_path, monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("Authorization") == "test-key"
        return httpx.Response(
            200,
            json={
                "videos": [
                    {
                        "id": 123,
                        "url": "https://www.pexels.com/video/123/",
                        "duration": 12,
                        "video_files": [
                            {"link": "https://videos.pexels.com/video-files/small.mp4", "width": 640, "height": 360},
                            {"link": "https://videos.pexels.com/video-files/hd.mp4", "width": 1920, "height": 1080},
                        ],
                    }
                ]
            },
        )

    async def exercise():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            return await search_stock_videos(
                query="ocean waves", api_key="test-key", client=client
            )

    results = asyncio.new_event_loop().run_until_complete(exercise())
    assert results[0]["download_url"].endswith("hd.mp4")
    assert results[0]["width"] == 1920

    engine, factory = _engine(tmp_path, "stock.sqlite3")
    with factory() as session:
        user = User(
            id=uuid4(), email="stock@example.com", display_name="Stock",
            password_hash="test", is_active=True, role="owner",
        )
        session.add(user)
        session.commit()
        owner = User(id=user.id, email=user.email, display_name=user.display_name, role="owner", is_active=True)
    _override(app, engine, owner)
    monkeypatch.setattr(settings, "pexels_api_key", "")
    client = TestClient(app)
    gated = client.post("/api/v1/stock/search", json={"query": "ocean"})
    assert gated.status_code == 503
    assert gated.json()["detail"]["error"] == "stock_not_configured"

    app.dependency_overrides.clear()
    engine.dispose()


def test_password_reset_flow_and_audit(tmp_path, monkeypatch) -> None:
    from app.auth import hash_password

    engine, factory = _engine(tmp_path, "reset.sqlite3")

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    with factory() as session:
        user = User(
            id=uuid4(), email="reset@example.com", display_name="Reset",
            password_hash=hash_password("old-password-123"), is_active=True, role="owner",
        )
        session.add(user)
        session.commit()

    captured: dict = {}

    def fake_send_email(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr("app.main.smtp_configured", lambda: True)
    monkeypatch.setattr("app.main.send_email", fake_send_email)

    client = TestClient(app)
    requested = client.post(
        "/api/v1/auth/password-reset/request", json={"email": "reset@example.com"}
    )
    assert requested.status_code == 200
    assert requested.json()["status"] == "ok"
    match = re.search(r"Use this token within 1 hour: (\S+)", captured.get("text_body", ""))
    assert match, captured
    token = match.group(1)

    confirmed = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": token, "new_password": "new-password-456"},
    )
    assert confirmed.status_code == 200, confirmed.text

    reuse = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": token, "new_password": "another-password-789"},
    )
    assert reuse.status_code == 400

    with factory() as session:
        user = session.query(User).filter_by(email="reset@example.com").first()
        assert verify_password("new-password-456", user.password_hash)
        actions = [row.action for row in session.query(AuditLog).all()]
        assert "password_reset_requested" in actions
        assert "password_reset_completed" in actions

    # Unknown email still returns generic ok without sending.
    captured.clear()
    unknown = client.post(
        "/api/v1/auth/password-reset/request", json={"email": "nobody@example.com"}
    )
    assert unknown.status_code == 200
    assert "text_body" not in captured

    app.dependency_overrides.clear()
    engine.dispose()


def test_rbac_member_cannot_update_policy(tmp_path, monkeypatch) -> None:
    engine, factory = _engine(tmp_path, "rbac.sqlite3")
    with factory() as session:
        user = User(
            id=uuid4(), email="member@example.com", display_name="Member",
            password_hash="test", is_active=True, role="member",
        )
        session.add(user)
        session.commit()
        member = User(id=user.id, email=user.email, display_name="Member", role="member", is_active=True)
    _override(app, engine, member)
    client = TestClient(app)
    response = client.put(
        "/api/v1/automation/policy",
        json={
            "mode": "manual",
            "allowed_platforms": ["youtube"],
            "allowed_topics": [],
            "restricted_topics": [],
            "daily_publish_limit": 1,
            "max_resource_units": 1000,
            "emergency_stop": True,
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "owner_role_required"

    app.dependency_overrides.clear()
    engine.dispose()
