from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

TASK_TYPES = {
    "trend_research",
    "trend_analysis",
    "audience_analysis",
    "content_strategy",
    "script_writing",
    "storyboard",
    "voice_generation",
    "video_render",
    "subtitle_generation",
    "thumbnail_generation",
    "fact_check",
    "copyright_check",
    "quality_control",
    "facebook_publish",
    "youtube_publish",
    "growth_learning",
}

TASK_TRANSITIONS: dict[str, set[str]] = {
    "queued": {"running", "needs_approval", "cancelled"},
    "running": {"needs_approval", "succeeded", "failed", "cancelled"},
    "needs_approval": {"running", "cancelled"},
    "succeeded": set(),
    "failed": {"queued", "cancelled"},
    "cancelled": set(),
}


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    task_type: str = Field(min_length=2, max_length=80)
    input_data: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    deadline: datetime | None = None

    def validated_task_type(self) -> str:
        if self.task_type not in TASK_TYPES:
            raise ValueError("unsupported_task_type")
        return self.task_type


class TaskTransition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = Field(
        pattern=r"^(queued|running|needs_approval|succeeded|failed|cancelled)$"
    )
    agent_name: str = Field(default="central_brain", min_length=1, max_length=80)
    result_data: dict[str, Any] | None = None
    error_data: dict[str, Any] | None = None
