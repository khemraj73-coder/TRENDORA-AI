import json
from typing import ClassVar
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
        f"sqlite:///{tmp_path / 'domain.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)
    with Session(engine) as session:
        user = User(id=uuid4(), email="domain-owner@example.com", display_name="Domain Owner")
        session.add(user)
        session.commit()
        user_id = str(user.id)
        app.dependency_overrides[require_user] = lambda: user
    return client, engine, user_id


def test_users_cannot_inject_global_trend_observations(tmp_path) -> None:
    client, engine, _ = make_client(tmp_path)

    response = client.post(
        "/api/v1/trends",
        json={
            "source": "authorized_test_source",
            "source_record_id": "topic-1",
            "topic": "Open-source AI",
            "measured_data": {"views": 2500, "retrieved_at": "2026-12-11T00:00:00Z"},
            "confidence_estimate": 0.72,
            "opportunity_score_estimate": 68,
        },
    )

    assert response.status_code == 405
    assert client.get("/api/v1/trends").json() == []

    app.dependency_overrides.clear()
    engine.dispose()


def test_strategy_script_and_storyboard_workflow(tmp_path) -> None:
    client, engine, user_id = make_client(tmp_path)

    strategy = client.post(
        "/api/v1/strategies",
        json={
            "user_id": user_id,
            "title": "Nepali technology education",
            "objective": "Explain practical AI safely",
            "languages": ["ne", "en"],
            "categories": ["technology", "education"],
            "restrictions": ["politics"],
        },
    )
    script = client.post(
        "/api/v1/scripts",
        json={
            "user_id": user_id,
            "strategy_id": strategy.json()["id"],
            "topic": "How local AI can support schools",
            "language": "ne",
            "hook": "विद्यार्थीका लागि स्थानीय AI कसरी उपयोगी हुन सक्छ?",
            "narration": "वास्तविक उदाहरणमार्फत स्थानीय कृत्रिम बुद्धिमत्ताको उपयोग व्याख्या गरिन्छ।",
            "duration_seconds": 45,
        },
    )
    storyboard = client.post(
        "/api/v1/storyboards",
        json={
            "script_id": script.json()["id"],
            "export_profile": "reel-vertical",
            "scenes": [
                {"start": 0, "end": 5, "visual": "classroom", "text": "स्थानीय AI"},
                {"start": 5, "end": 45, "visual": "teacher and student", "text": "व्यवहारिक उपयोग"},
            ],
        },
    )

    assert strategy.status_code == 201
    assert script.status_code == 201
    assert storyboard.status_code == 201
    assert storyboard.json()["export_profile"] == "reel-vertical"
    assert len(storyboard.json()["scenes"]) == 2

    app.dependency_overrides.clear()
    engine.dispose()


def test_structured_script_generation_validates_and_persists(tmp_path, monkeypatch) -> None:
    client, engine, user_id = make_client(tmp_path)
    strategy = client.post(
        "/api/v1/strategies",
        json={
            "user_id": user_id,
            "title": "Learning",
            "objective": "Teach practical science",
            "restrictions": ["politics"],
        },
    )
    strategy_id = strategy.json()["id"]

    class FakeAdapter:
        result: ClassVar[dict] = {
            "hook": "Have you noticed how plants follow the light?",
            "narration": "Plants bend toward light through a process called phototropism.",
            "scenes": [
                {"start_seconds": 0, "end_seconds": 20, "visual_description": "Plant by window", "on_screen_text": "Light"},
                {"start_seconds": 20, "end_seconds": 45, "visual_description": "Plant time lapse", "on_screen_text": "Phototropism"},
            ],
        }

        def __init__(self, _base_url: str, _model: str) -> None:
            pass

        async def generate(self, _request):
            return {"model": "test-qwen", "response": json.dumps(self.result), "done": True}

    monkeypatch.setattr("app.main.OllamaAdapter", FakeAdapter)
    response = client.post(
        "/api/v1/scripts/generate",
        json={
            "strategy_id": strategy_id,
            "topic": "Why plants turn toward sunlight",
            "language": "en",
            "duration_seconds": 45,
        },
    )

    assert response.status_code == 201
    assert response.json()["model"] == "test-qwen"
    assert response.json()["fact_check_status"] == "pending"
    assert len(response.json()["storyboard"]["scenes"]) == 2

    FakeAdapter.result = {
        **FakeAdapter.result,
        "narration": "Politics and plants are unrelated examples.",
    }
    restricted = client.post(
        "/api/v1/scripts/generate",
        json={
            "strategy_id": strategy_id,
            "topic": "A restricted output test",
            "language": "en",
            "duration_seconds": 45,
        },
    )
    assert restricted.status_code == 422
    assert restricted.json()["detail"]["error"] == "generated_content_violates_restrictions"

    app.dependency_overrides.clear()
    engine.dispose()
