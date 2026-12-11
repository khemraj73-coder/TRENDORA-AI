from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AutomationPolicyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: str = Field(pattern=r"^(manual|assisted|autonomous)$")
    allowed_platforms: list[str] = Field(default_factory=list)
    allowed_topics: list[str] = Field(default_factory=list)
    restricted_topics: list[str] = Field(default_factory=list)
    daily_publish_limit: int = Field(default=1, ge=0, le=100)
    max_resource_units: int = Field(default=1000, gt=0, le=1_000_000)
    emergency_stop: bool = True

    @field_validator("allowed_platforms")
    @classmethod
    def validate_platforms(cls, value: list[str]) -> list[str]:
        if any(platform not in {"facebook", "youtube"} for platform in value):
            raise ValueError("allowed_platforms supports facebook and youtube only")
        return list(dict.fromkeys(value))


class AutomationPolicyResponse(AutomationPolicyUpdate):
    user_id: UUID
