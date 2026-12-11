from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models import AgentTask, Base, User, UserProfile


def test_user_profile_and_task_persist_across_sessions(tmp_path) -> None:
    database_path = tmp_path / "persistence.sqlite3"
    engine = create_engine(f"sqlite:///{database_path}")
    Base.metadata.create_all(engine)

    user_id = uuid4()
    with Session(engine) as session:
        user = User(id=user_id, email="owner@example.com", display_name="Owner")
        user.profile = UserProfile(
            goals="Grow an educational channel",
            preferred_languages=["en", "ne"],
        )
        user.tasks.append(
            AgentTask(
                task_type="content_plan",
                status="queued",
                input_data={"period": "weekly"},
                idempotency_key="weekly-plan-1",
            )
        )
        session.add(user)
        session.commit()

    with Session(engine) as session:
        saved_user = session.scalar(select(User).where(User.id == user_id))

        assert saved_user is not None
        assert saved_user.profile is not None
        assert saved_user.profile.preferred_languages == ["en", "ne"]
        assert saved_user.tasks[0].input_data == {"period": "weekly"}
        assert saved_user.tasks[0].status == "queued"

    engine.dispose()
