from uuid import uuid4

from fastapi.testclient import TestClient

from app.auth import require_user
from app.main import app
from app.models import User


def test_ai_endpoint_reports_ollama_unavailable(monkeypatch) -> None:
    monkeypatch.setattr("app.main.settings.ollama_base_url", "http://127.0.0.1:9")
    monkeypatch.setattr("app.main.settings.ollama_model", "test-model")
    app.dependency_overrides[require_user] = lambda: User(
        id=uuid4(), email="ai-test@example.com", display_name="AI Test"
    )

    response = TestClient(app).post(
        "/api/v1/ai/generate",
        json={"prompt": "Write a short educational hook"},
    )

    assert response.status_code in {503, 502}
    if response.status_code == 503:
        assert response.json()["detail"]["error"] == "ollama_unavailable"
    app.dependency_overrides.clear()
