from datetime import date, datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.booking import CCCD_RE
from app.schemas.common import CamelModel, MetaSchema

ComplaintTargetType = Literal["ROOM", "RECEPTIONIST", "STAFF"]
ComplaintStaffTargetType = Literal["RECEPTIONIST", "STAFF"]
ComplaintStatus = Literal["OPEN", "IN_PROGRESS", "RESOLVED", "REJECTED"]
AdminComplaintResolveStatus = Literal["IN_PROGRESS", "RESOLVED", "REJECTED"]


class OnDutyStaffLookupRequest(CamelModel):
    """API-008 (G08): Look up on-duty receptionist or room staff during booking [check_in, check_out]."""

    booking_code: str = Field(..., min_length=3, max_length=20)
    cccd: str | None = Field(default=None, description="Bắt buộc nếu là Guest (bỏ qua nếu đăng nhập JWT USER)")
    target_type: ComplaintStaffTargetType

    @field_validator("booking_code")
    @classmethod
    def validate_code(cls, v: str) -> str:
        cleaned = v.strip().upper()
        if not cleaned:
            raise ValueError("Mã đơn không được để trống")
        return cleaned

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


class OnDutyStaffItem(CamelModel):
    id: int
    full_name: str
    avatar_url: str | None = None
    shift_type: str
    work_date: date
    duty_role: str


class OnDutyStaffListResponse(CamelModel):
    data: list[OnDutyStaffItem]


class ComplaintCreateRequest(CamelModel):
    """API-009 (G08, U08): Submit complaint for ROOM, RECEPTIONIST, or STAFF (no roomNumber param)."""

    booking_code: str = Field(..., min_length=3, max_length=20)
    cccd: str | None = Field(default=None, description="Bắt buộc nếu Guest; bỏ qua nếu JWT USER")
    target_type: ComplaintTargetType
    target_staff_id: int | None = Field(default=None, gt=0)
    reason: str = Field(..., min_length=5, max_length=1000)

    @field_validator("booking_code")
    @classmethod
    def validate_code(cls, v: str) -> str:
        cleaned = v.strip().upper()
        if not cleaned:
            raise ValueError("Mã đơn không được để trống")
        return cleaned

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

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 5:
            raise ValueError("Nội dung khiếu nại phải có ít nhất 5 ký tự")
        return cleaned

    @model_validator(mode="after")
    def validate_target_staff_sync(self):
        if self.target_type == "ROOM" and self.target_staff_id is not None:
            raise ValueError("Khiếu nại ROOM không được truyền targetStaffId")
        if self.target_type in ("RECEPTIONIST", "STAFF") and self.target_staff_id is None:
            raise ValueError("Khiếu nại RECEPTIONIST hoặc STAFF bắt buộc truyền targetStaffId")
        return self


class AdminResolveComplaintRequest(CamelModel):
    """API-037 (A10): Update complaint status; adminResponse mandatory for RESOLVED/REJECTED."""

    status: AdminComplaintResolveStatus
    admin_response: str | None = Field(default=None, max_length=1000)

    @field_validator("admin_response")
    @classmethod
    def clean_response(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None

    @model_validator(mode="after")
    def validate_response_for_closure(self):
        if self.status in ("RESOLVED", "REJECTED") and not self.admin_response:
            raise ValueError("Bắt buộc nhập adminResponse khi chuyển sang RESOLVED hoặc REJECTED")
        return self


class ComplaintResponse(CamelModel):
    id: int
    booking_id: int
    booking_code: str | None = None
    room_id: int | None = None
    room_number: str | None = None
    customer_name: str | None = None
    target_type: str
    target_staff_id: int | None = None
    target_staff_name: str | None = None
    target_staff_avatar_url: str | None = None
    reason: str
    status: str
    admin_response: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ComplaintListResponse(CamelModel):
    data: list[ComplaintResponse]
    meta: MetaSchema
