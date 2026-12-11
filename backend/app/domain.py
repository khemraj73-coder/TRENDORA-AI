from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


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


class GenerateScriptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    strategy_id: UUID
    topic: str = Field(min_length=2, max_length=300)
    language: str = Field(min_length=2, max_length=16)
    duration_seconds: int = Field(default=45, gt=0, le=180)


class GeneratedScene(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_seconds: int = Field(ge=0)
    end_seconds: int = Field(gt=0)
    visual_description: str = Field(min_length=2, max_length=500)
    on_screen_text: str = Field(default="", max_length=180)


class GeneratedScript(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hook: str = Field(min_length=2, max_length=500)
    narration: str = Field(min_length=10, max_length=10000)
    scenes: list[GeneratedScene] = Field(min_length=1, max_length=30)


class StoryboardCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    script_id: UUID
    scenes: list[dict[str, Any]] = Field(min_length=1)
    export_profile: str = Field(default="reel-vertical", max_length=40)
