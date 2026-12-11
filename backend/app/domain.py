from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TrendCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1, max_length=80)
    source_record_id: str | None = Field(default=None, max_length=256)
    topic: str = Field(min_length=2, max_length=300)
    category: str | None = Field(default=None, max_length=100)
    source_url: str | None = Field(default=None, max_length=2048)
    measured_data: dict[str, Any] = Field(default_factory=dict)
    confidence_estimate: float | None = Field(default=None, ge=0, le=1)
    opportunity_score_estimate: float | None = Field(default=None, ge=0, le=100)
    observed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class StrategyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    title: str = Field(min_length=2, max_length=300)
    objective: str = Field(min_length=2)
    languages: list[str] = Field(default_factory=lambda: ["en"])
    categories: list[str] = Field(default_factory=list)
    restrictions: list[str] = Field(default_factory=list)
    publishing_frequency: int = Field(default=1, ge=0, le=7)


class ScriptCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    strategy_id: UUID | None = None
    topic: str = Field(min_length=2, max_length=300)
    language: str = Field(min_length=2, max_length=16)
    hook: str = Field(min_length=2)
    narration: str = Field(min_length=2)
    duration_seconds: int = Field(gt=0, le=3600)


class StoryboardCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    script_id: UUID
    scenes: list[dict[str, Any]] = Field(min_length=1)
    export_profile: str = Field(default="reel-vertical", max_length=40)
