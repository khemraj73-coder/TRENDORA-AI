from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.auth import require_user
from app.database import get_db
from app.main import app
from app.models import Base, TrendRecord, TrendSnapshot, User
from app.trends import DiscoveredVideo, opportunity_score


def test_opportunity_score_is_bounded_and_favors_rank_and_freshness() -> None:
    now = datetime.now(UTC)
    popular = DiscoveredVideo("a", "A", None, now, 100_000, 10_000, 500)
    stale = DiscoveredVideo("b", "B", None, now - timedelta(days=60), 100_000, 0, 0)

    top = opportunity_score(0, 10, popular, now)
    bottom = opportunity_score(9, 10, stale, now)

    assert 0 <= top <= 100
    assert 0 <= bottom <= 100
    assert top > bottom


def test_youtube_discovery_persists_measured_snapshots(tmp_path, monkeypatch) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'youtube-trends.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as session:
            yield session

    user = User(id=uuid4(), email="trend-owner@example.com", display_name="Trend Owner")
    with Session(engine) as session:
        session.add(user)
        session.commit()

    class FakeProvider:
        def __init__(self, _api_key: str) -> None:
            pass

        async def discover(self, region_code: str) -> list[DiscoveredVideo]:
            assert region_code == "US"
            return [
                DiscoveredVideo(
                    "video-123",
                    "Public topic title",
                    "28",
                    datetime.now(UTC),
                    12000,
                    700,
                    24,
                )
            ]

    monkeypatch.setattr("app.main.YouTubeTrendProvider", FakeProvider)
    monkeypatch.setattr("app.main.settings.youtube_data_api_key", "server-api-key")
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[require_user] = lambda: user
    client = TestClient(app)

    first = client.post("/api/v1/trends/discover/youtube?region_code=US")
    second = client.post("/api/v1/trends/discover/youtube?region_code=US")
    assert first.status_code == 200
    assert first.json()["new_records"] == 1
    assert second.json()["new_records"] == 0

    with Session(engine) as session:
        trend = session.scalar(select(TrendRecord))
        snapshots = session.scalars(select(TrendSnapshot)).all()
        assert trend is not None
        assert trend.measured_data["view_count"] == 12000
        assert trend.opportunity_score_estimate is not None
        assert len(snapshots) == 2

    app.dependency_overrides.clear()
    engine.dispose()
