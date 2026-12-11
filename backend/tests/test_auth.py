from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import get_db
from app.main import app
from app.models import Base


def test_register_login_and_me(tmp_path) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'auth.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)

    register = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@trendora.ai",
            "display_name": "Trendora Owner",
            "password": "correct-horse-battery",
        },
    )
    assert register.status_code == 201
    token = register.json()["access_token"]

    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "owner@trendora.ai",
            "password": "correct-horse-battery",
        },
    )
    assert login.status_code == 200

    me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me.status_code == 200
    assert me.json()["email"] == "owner@trendora.ai"
    assert me.json()["role"] == "member"

    unauthorized = client.get("/api/v1/auth/me")
    assert unauthorized.status_code == 401

    app.dependency_overrides.clear()
    engine.dispose()


def test_production_settings_reject_development_jwt_secret() -> None:
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(
            app_environment="production",
            jwt_secret="development-only-change-before-production-please",
        )
