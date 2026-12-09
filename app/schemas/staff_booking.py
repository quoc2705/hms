from pydantic import Field, field_validator

from app.schemas.booking import CCCD_RE
from app.schemas.common import CamelModel


class StaffBookingLookupRequest(CamelModel):
    cccd: str | None = Field(default=None, description="Số CCCD 12 chữ số của Guest hoặc User")
    booking_code: str | None = Field(default=None, max_length=20, description="Mã đơn đặt phòng")

    @field_validator("cccd")
    @classmethod
    def validate_cccd(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            return None
        if not CCCD_RE.match(cleaned):
            raise ValueError("CCCD phải gồm đúng 12 chữ số")
        return cleaned

    @field_validator("booking_code")
    @classmethod
    def validate_booking_code(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip().upper()
        return cleaned or None
