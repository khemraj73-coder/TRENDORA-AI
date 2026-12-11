from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.auth import require_user
from app.database import get_db
from app.main import app
from app.models import Base, User


def make_client(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'agents.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)

    with Session(engine) as session:
        user = User(id=uuid4(), email="agent-owner@example.com", display_name="Agent Owner")
        session.add(user)
        session.commit()
        user_id = str(user.id)
        app.dependency_overrides[require_user] = lambda: user

    return client, engine, user_id


def test_task_creation_is_idempotent(tmp_path) -> None:
    client, engine, user_id = make_client(tmp_path)

    payload = {
        "user_id": user_id,
        "task_type": "trend_research",
        "input_data": {"language": "en"},
        "idempotency_key": "research-daily",
    }
    first = client.post("/api/v1/tasks", json=payload)
    second = client.post("/api/v1/tasks", json=payload)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["status"] == "queued"

    app.dependency_overrides.clear()
    engine.dispose()


def test_task_lifecycle_records_execution_history(tmp_path) -> None:
    client, engine, user_id = make_client(tmp_path)
    created = client.post(
        "/api/v1/tasks",
        json={
            "user_id": user_id,
            "task_type": "script_writing",
            "input_data": {"topic": "AI safety"},
        },
    )
    task_id = created.json()["id"]

    running = client.post(
        f"/api/v1/tasks/{task_id}/transition",
        json={"status": "running", "agent_name": "script_writer"},
    )
    succeeded = client.post(
        f"/api/v1/tasks/{task_id}/transition",
        json={
            "status": "succeeded",
            "agent_name": "script_writer",
            "result_data": {"script_id": "script-1"},
        },
    )

    assert running.status_code == 200
    assert succeeded.status_code == 200
    assert succeeded.json()["status"] == "succeeded"
    assert len(succeeded.json()["executions"]) == 2
    assert succeeded.json()["executions"][-1]["result"] == {"script_id": "script-1"}

    app.dependency_overrides.clear()
    engine.dispose()


def test_invalid_transition_is_rejected(tmp_path) -> None:
    client, engine, user_id = make_client(tmp_path)
    created = client.post(
        "/api/v1/tasks",
        json={"user_id": user_id, "task_type": "quality_control"},
    )
    task_id = created.json()["id"]

    response = client.post(
        f"/api/v1/tasks/{task_id}/transition",
        json={"status": "succeeded"},
    )

    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "invalid_status_transition"

    app.dependency_overrides.clear()
    engine.dispose()


def test_unknown_task_type_is_rejected(tmp_path) -> None:
    client, engine, user_id = make_client(tmp_path)

    response = client.post(
        "/api/v1/tasks",
        json={"user_id": user_id, "task_type": "delete_everything"},
    )

    assert response.status_code == 422

    app.dependency_overrides.clear()
    engine.dispose()


def test_task_routes_require_auth_and_enforce_user_scope(tmp_path) -> None:
    client, engine, user_id = make_client(tmp_path)
    app.dependency_overrides.pop(require_user)

    unauthenticated = client.post(
        "/api/v1/tasks",
        json={"user_id": user_id, "task_type": "trend_research"},
    )
    assert unauthenticated.status_code == 401

    app.dependency_overrides[require_user] = lambda: User(
        id=uuid4(), email="other@example.com", display_name="Other"
    )
    mismatched = client.post(
        "/api/v1/tasks",
        json={"user_id": user_id, "task_type": "trend_research"},
    )
    assert mismatched.status_code == 403

    app.dependency_overrides.clear()
    engine.dispose()
