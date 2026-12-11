from fastapi.testclient import TestClient

from app.main import app


def test_ai_endpoint_reports_ollama_unavailable(monkeypatch) -> None:
    monkeypatch.setattr("app.main.settings.ollama_base_url", "http://127.0.0.1:9")
    monkeypatch.setattr("app.main.settings.ollama_model", "test-model")

    response = TestClient(app).post(
        "/api/v1/ai/generate",
        json={"prompt": "Write a short educational hook"},
    )

    assert response.status_code in {503, 502}
    if response.status_code == 503:
        assert response.json()["detail"]["error"] == "ollama_unavailable"
