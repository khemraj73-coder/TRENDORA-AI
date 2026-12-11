from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.auth import require_user
from app.database import get_db
from app.main import app
from app.models import Base, PlatformAccount, User


def test_publishing_job_is_idempotent_and_lifecycle_enforced(tmp_path) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'publishing.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)

    with Session(engine) as session:
        user = User(
            id=uuid4(),
            email="publisher@example.com",
            display_name="Publisher",
            password_hash="test",
            is_active=True,
        )
        session.add(user)
        session.commit()
        user_uuid = user.id
        user_id = str(user_uuid)
        account = PlatformAccount(
            user_id=user.id,
            platform="youtube",
            external_account_id="channel-123",
            display_name="TRENDORA Test Channel",
            status="authorized",
            authorized_scopes=["https://www.googleapis.com/auth/youtube.upload"],
        )
        session.add(account)
        session.commit()
        account_id = str(account.id)
        app.dependency_overrides[require_user] = lambda: User(
            id=user_uuid,
            email="publisher@example.com",
            display_name="Publisher",
            is_active=True,
        )

    policy = client.put(
        "/api/v1/automation/policy",
        json={
            "mode": "manual",
            "allowed_platforms": ["youtube"],
            "daily_publish_limit": 2,
            "emergency_stop": False,
        },
    )
    assert policy.status_code == 200

    payload = {
        "user_id": user_id,
        "platform_account_id": account_id,
        "platform": "youtube",
        "payload": {"title": "Test Short", "privacy": "private"},
        "idempotency_key": "youtube-test-1",
    }
    first = client.post("/api/v1/publishing/jobs", json=payload)
    second = client.post("/api/v1/publishing/jobs", json=payload)
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]

    job_id = first.json()["id"]
    queued = client.post(
        f"/api/v1/publishing/jobs/{job_id}/transition",
        json={"status": "needs_approval"},
    )
    assert queued.status_code == 200

    invalid = client.post(
        f"/api/v1/publishing/jobs/{job_id}/transition",
        json={"status": "succeeded"},
    )
    assert invalid.status_code == 409

    app.dependency_overrides.clear()
    engine.dispose()
