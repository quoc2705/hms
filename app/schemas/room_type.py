from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.common import CamelModel, MetaSchema


class RoomTypeCreateRequest(CamelModel):
    name: str = Field(..., min_length=2, max_length=100)
    description: str | None = None
    base_price: Decimal = Field(..., gt=0)
    max_guests: int = Field(..., ge=1, le=20)
    area_sqm: Decimal | None = Field(default=None, gt=0)
    required_staff_count: Literal[1, 2] = 1

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Tên loại phòng phải có ít nhất 2 ký tự (không chỉ khoảng trắng)")
        return cleaned


class RoomTypeUpdateRequest(CamelModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = None
    base_price: Decimal | None = Field(default=None, gt=0)
    max_guests: int | None = Field(default=None, ge=1, le=20)
    area_sqm: Decimal | None = Field(default=None, gt=0)
    required_staff_count: Literal[1, 2] | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Tên loại phòng phải có ít nhất 2 ký tự (không chỉ khoảng trắng)")
        return cleaned


class RoomTypeResponse(CamelModel):
    id: int
    name: str
    description: str | None = None
    base_price: Decimal
    max_guests: int
    area_sqm: Decimal | None = None
    required_staff_count: int
    created_at: datetime | None = None
    updated_at: datetime | None = None


class RoomTypeListResponse(CamelModel):
    data: list[RoomTypeResponse]
    meta: MetaSchema
