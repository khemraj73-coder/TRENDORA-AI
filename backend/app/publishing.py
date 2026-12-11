from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

PUBLISHING_TRANSITIONS = {
    "draft": {"needs_approval", "queued", "cancelled"},
    "needs_approval": {"queued", "cancelled"},
    "queued": {"publishing", "cancelled"},
    "publishing": {"succeeded", "failed", "cancelled"},
    "succeeded": set(),
    "failed": {"queued", "cancelled"},
    "cancelled": set(),
}


class PlatformAccountCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    platform: str = Field(pattern=r"^(facebook|youtube)$")
    external_account_id: str | None = Field(default=None, max_length=256)
    display_name: str = Field(min_length=1, max_length=200)
    status: str = Field(
        default="disconnected",
        pattern=r"^(connected|authorized|expired|disconnected)$",
    )
    authorized_scopes: list[str] = Field(default_factory=list)


class PublishingJobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    platform_account_id: UUID
    script_id: UUID | None = None
    platform: str = Field(pattern=r"^(facebook|youtube)$")
    payload: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str = Field(min_length=1, max_length=128)
    scheduled_at: datetime | None = None


class PublishingTransition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = Field(
        pattern=r"^(draft|needs_approval|queued|publishing|succeeded|failed|cancelled)$"
    )
    external_post_id: str | None = Field(default=None, max_length=256)
    error_data: dict[str, Any] | None = None
