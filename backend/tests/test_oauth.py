import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.auth import require_user
from app.database import get_db
from app.main import app, consume_oauth_state
from app.models import Base, OAuthState, User
from app.token_vault import TokenVault


def test_token_vault_encrypts_and_decrypts_tokens() -> None:
    key = Fernet.generate_key().decode("ascii")
    vault = TokenVault(key)
    encrypted = vault.encrypt("secret-provider-token")

    assert encrypted != "secret-provider-token"
    assert vault.decrypt(encrypted) == "secret-provider-token"


def test_oauth_state_is_single_use(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'oauth-state.sqlite3'}")
    Base.metadata.create_all(engine)
    state = "random-state-from-provider"
    state_hash = hashlib.sha256(state.encode()).hexdigest()

    with Session(engine) as session:
        user = User(
            id=uuid4(),
            email="oauth-owner@example.com",
            display_name="OAuth Owner",
            password_hash="test",
        )
        session.add(user)
        session.flush()
        session.add(
            OAuthState(
                state_hash=state_hash,
                user_id=user.id,
                platform="google",
                redirect_uri="https://app.example/callback",
                expires_at=datetime.now(UTC) + timedelta(minutes=5),
            )
        )
        session.commit()

        assert consume_oauth_state("google", state, session).user_id == user.id
        with pytest.raises(HTTPException) as error:
            consume_oauth_state("google", state, session)
        assert error.value.status_code == 400

    engine.dispose()


def test_oauth_start_requires_configured_provider(tmp_path, monkeypatch) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'oauth-start.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as session:
            yield session

    user = User(
        id=uuid4(),
        email="oauth-start@example.com",
        display_name="OAuth Owner",
        password_hash="test",
    )
    with Session(engine) as session:
        session.add(user)
        session.commit()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[require_user] = lambda: user
    monkeypatch.setattr("app.main.settings.google_client_id", "")
    monkeypatch.setattr("app.main.settings.google_client_secret", "")

    response = TestClient(app).get("/api/v1/oauth/google/start")
    assert response.status_code == 503
    assert response.json()["detail"]["error"] == "google_oauth_not_configured"

    app.dependency_overrides.clear()
    engine.dispose()
