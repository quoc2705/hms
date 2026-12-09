from datetime import date, datetime
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.amenity import AmenityResponse
from app.schemas.common import CamelModel, MetaSchema
from app.schemas.room_type import RoomTypeResponse


class RoomCreateRequest(CamelModel):
    room_number: str = Field(..., min_length=1, max_length=20)
    floor: int = Field(..., ge=1, le=200)
    room_type_id: int
    status: Literal["AVAILABLE", "MAINTENANCE"] = "AVAILABLE"
    description: str | None = None
    image_urls: list[str] = Field(default_factory=list)
    amenity_ids: list[int] = Field(default_factory=list)

    @field_validator("room_number")
    @classmethod
    def validate_room_number(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Số phòng không được để trống")
        return cleaned


class RoomUpdateRequest(CamelModel):
    room_number: str | None = Field(default=None, min_length=1, max_length=20)
    floor: int | None = Field(default=None, ge=1, le=200)
    room_type_id: int | None = None
    status: Literal["AVAILABLE", "MAINTENANCE"] | None = None
    description: str | None = None
    image_urls: list[str] | None = None
    amenity_ids: list[int] | None = None

    @field_validator("room_number")
    @classmethod
    def validate_room_number(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Số phòng không được để trống")
        return cleaned


class RoomResponse(CamelModel):
    id: int
    room_number: str
    floor: int
    room_type_id: int
    status: str
    description: str | None = None
    image_urls: list[str] = Field(default_factory=list)
    room_type: RoomTypeResponse
    amenities: list[AmenityResponse] = Field(default_factory=list)
    is_available: bool | None = None
    created_at: datetime | None = None


class RoomListResponse(CamelModel):
    data: list[RoomResponse]
    meta: MetaSchema


class DateRangeItem(CamelModel):
    check_in: date
    check_out: date
    status: str


class RoomAvailabilityResponse(CamelModel):
    room_id: int
    available: bool
    conflicting_ranges: list[DateRangeItem] = Field(default_factory=list)
