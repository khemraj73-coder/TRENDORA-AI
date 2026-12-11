from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app


def test_cors_origins_accept_comma_separated_environment_value() -> None:
    settings = Settings(
        cors_origins="https://app.example.com, https://admin.example.com",
    )

    assert settings.cors_origins == [
        "https://app.example.com",
        "https://admin.example.com",
    ]


def test_health_returns_public_service_metadata() -> None:
    response = TestClient(app).get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "TRENDORA AI",
        "version": "0.1.0",
        "environment": "development",
        "contact_email": "khemraj73@gmail.com",
    }


def test_health_does_not_expose_settings_or_credentials() -> None:
    response = TestClient(app).get("/api/v1/health")

    assert "secret" not in response.text.lower()
    assert "password" not in response.text.lower()
    assert "token" not in response.text.lower()


def test_readiness_checks_database_connectivity() -> None:
    response = TestClient(app).get("/api/v1/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "available"}
