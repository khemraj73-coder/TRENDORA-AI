from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.auth import require_user
from app.database import get_db
from app.main import app, settings
from app.models import Base, User


def _box(name: bytes, data: bytes = b"") -> bytes:
    return (len(data) + 8).to_bytes(4, "big") + name + data


def test_video_upload_checks_container_deduplicates_and_requires_rights_attestation(
    tmp_path, monkeypatch
) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'media.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as session:
            yield session

    monkeypatch.setattr(settings, "media_storage_path", tmp_path / "storage")
    app.dependency_overrides[get_db] = override_db
    with Session(engine) as session:
        user = User(
            id=uuid4(),
            email="media-owner@example.com",
            display_name="Media Owner",
            password_hash="test",
            is_active=True,
        )
        session.add(user)
        session.commit()
        user_id = user.id
        app.dependency_overrides[require_user] = lambda: User(
            id=user_id,
            email="media-owner@example.com",
            display_name="Media Owner",
            is_active=True,
        )

    client = TestClient(app)
    sample = _box(b"ftyp", b"isom") + _box(b"moov") + _box(b"mdat", b"video")
    response = client.post(
        "/api/v1/media-assets",
        files={"video": ("original.mp4", sample, "video/mp4")},
    )
    assert response.status_code == 201, response.text
    asset = response.json()
    assert asset["rights_status"] == "unverified"
    assert asset["provenance"] == "user_upload"

    duplicate = client.post(
        "/api/v1/media-assets",
        files={"video": ("copy.mp4", sample, "video/mp4")},
    )
    assert duplicate.status_code == 409

    confirmed = client.post(
        f"/api/v1/media-assets/{asset['id']}/rights-confirmation",
        json={"confirmed": True, "license_note": "I created this original video"},
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["rights_status"] == "user_confirmed"

    invalid = client.post(
        "/api/v1/media-assets",
        files={"video": ("invalid.mp4", b"not an mp4 file", "video/mp4")},
    )
    assert invalid.status_code == 415

    app.dependency_overrides.clear()
    engine.dispose()
