from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class MemoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str = Field(default="preference", min_length=1, max_length=80)
    content: str = Field(min_length=1, max_length=10000)


class MemoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str | None = Field(default=None, min_length=1, max_length=80)
    content: str | None = Field(default=None, min_length=1, max_length=10000)


def serialize_memory(entry: Any) -> dict:
    return {
        "id": str(entry.id),
        "user_id": str(entry.user_id),
        "category": entry.category,
        "content": entry.content,
        "origin": entry.origin,
        "is_verified_user_preference": entry.is_verified_user_preference,
        "confidence": entry.confidence,
        "created_at": entry.created_at.isoformat(),
    }


__all__ = ["UUID", "MemoryCreate", "MemoryUpdate", "serialize_memory"]
