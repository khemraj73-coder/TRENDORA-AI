from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RightsConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: bool
    license_note: str = Field(min_length=8, max_length=2000)

    @field_validator("license_note")
    @classmethod
    def require_nonblank_license_note(cls, value: str) -> str:
        note = value.strip()
        if len(note) < 8:
            raise ValueError("A meaningful rights or license note is required")
        return note


class MediaAssetView(BaseModel):
    id: UUID
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str
    provenance: str
    rights_status: str
    rights_note: str | None
    created_at: str
