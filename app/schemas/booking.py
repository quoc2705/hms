import re
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import ConfigDict, Field, field_validator

from app.schemas.common import CamelModel, MetaSchema

PHONE_RE = re.compile(r"^\d{10}$")
CCCD_RE = re.compile(r"^\d{12}$")


class GuestBookingCreateRequest(CamelModel):
    room_id: int
    check_in: date
    check_out: date
    guest_name: str = Field(..., min_length=2, max_length=100)
    guest_phone: str
    guest_cccd: str
    note: str | None = Field(default=None, max_length=500)

    @field_validator("guest_name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Họ tên khách phải có ít nhất 2 ký tự")
        return cleaned

    @field_validator("guest_phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        if not PHONE_RE.match(v.strip()):
            raise ValueError("SĐT phải gồm đúng 10 chữ số")
        return v.strip()

    @field_validator("guest_cccd")
    @classmethod
    def validate_cccd(cls, v: str) -> str:
        if not CCCD_RE.match(v.strip()):
            raise ValueError("CCCD phải gồm đúng 12 chữ số")
        return v.strip()


class UserBookingCreateRequest(CamelModel):
    """API-014 (U05): Member booking request."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "roomId": 1,
                "checkIn": "2026-12-20",
                "checkOut": "2026-12-22",
                "paymentSource": "WALLET",
                "useVipReward": False,
                "note": "Nhận phòng sau 14h",
            }
        }
    )

    room_id: int = Field(..., gt=0, description="ID phòng muốn đặt")
    check_in: date = Field(..., description="Ngày nhận phòng (>= today_local())")
    check_out: date = Field(..., description="Ngày trả phòng (1-30 đêm sau checkIn)")
    payment_source: Literal["WALLET", "PAY_AT_HOTEL"] = Field(
        default="PAY_AT_HOTEL",
        description="WALLET: trừ ví ngay -> CONFIRMED; PAY_AT_HOTEL: chờ Admin duyệt -> PENDING",
    )
    use_vip_reward: bool = Field(
        default=False,
        description="Dùng 1 lượt ưu đãi VIP (100% phòng thường / 50% phòng VIP), bắt buộc paymentSource=WALLET",
    )
    note: str | None = Field(default=None, max_length=500)


class GuestCancelBookingRequest(CamelModel):
    guest_cccd: str
    cancel_reason: str | None = Field(default=None, max_length=500)

    @field_validator("guest_cccd")
    @classmethod
    def validate_cccd(cls, v: str) -> str:
        if not CCCD_RE.match(v.strip()):
            raise ValueError("CCCD phải gồm đúng 12 chữ số")
        return v.strip()


class UserCancelBookingRequest(CamelModel):
    cancel_reason: str | None = Field(default=None, max_length=500)


class AdminRejectBookingRequest(CamelModel):
    """API-035 (A08): Admin rejects a PENDING booking with mandatory rejectReason."""

    reject_reason: str = Field(..., min_length=2, max_length=500, description="Lý do từ chối đơn (bắt buộc)")

    @field_validator("reject_reason")
    @classmethod
    def validate_reject_reason(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Lý do từ chối không được để trống")
        return cleaned


class BookingResponse(CamelModel):
    id: int
    booking_code: str
    user_id: int | None = None
    room_id: int
    room_number: str | None = None
    room_type_name: str | None = None
    guest_name: str | None = None
    guest_phone: str | None = None
    customer_name: str | None = None
    customer_email: str | None = None
    customer_phone: str | None = None
    note: str | None = None
    check_in: date
    check_out: date
    nights: int
    unit_price: Decimal
    discount_percent: int
    is_vip_reward_applied: bool
    final_price: Decimal
    payment_source: str
    paid_amount: Decimal
    amount_due_at_counter: Decimal = Decimal("0.00")
    paid_at: datetime | None = None
    status: str
    cancel_reason: str | None = None
    reject_reason: str | None = None
    checked_in_by: int | None = None
    checked_in_by_name: str | None = None
    checked_out_at: datetime | None = None
    created_at: datetime | None = None


class BookingListResponse(CamelModel):
    data: list[BookingResponse]
    meta: MetaSchema
