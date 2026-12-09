from datetime import datetime

from pydantic import Field, field_validator

from app.schemas.common import CamelModel, MetaSchema


class AmenityCreateRequest(CamelModel):
    name: str = Field(..., min_length=1, max_length=80)
    icon: str | None = Field(default=None, max_length=100)
    description: str | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Tên tiện nghi không được để trống")
        return cleaned


class AmenityResponse(CamelModel):
    id: int
    name: str
    icon: str | None = None
    description: str | None = None
    created_at: datetime | None = None


class AmenityListResponse(CamelModel):
    data: list[AmenityResponse]
    meta: MetaSchema
