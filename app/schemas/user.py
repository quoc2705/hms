import re
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.common import CamelModel, MetaSchema

PHONE_RE = re.compile(r"^\d{10}$")
CCCD_RE = re.compile(r"^\d{12}$")


class UserProfileResponse(CamelModel):
    id: int
    email: str
    full_name: str
    phone: str | None = None
    cccd_masked: str | None = None
    has_cccd: bool = False
    avatar_url: str | None = None
    role: str
    status: str
    wallet_balance: Decimal
    member_tier: str
    completed_stays_count: int
    tier_stays_counter: int
    vip_reward_count: int
    created_at: datetime | None = None


class UpdateProfileRequest(CamelModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=100)
    phone: str | None = None
    cccd: str | None = None
    avatar_url: str | None = Field(default=None, max_length=500)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not PHONE_RE.match(v.strip()):
            raise ValueError("SĐT phải gồm đúng 10 chữ số")
        return v.strip()

    @field_validator("cccd")
    @classmethod
    def validate_cccd(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not CCCD_RE.match(v.strip()):
            raise ValueError("CCCD phải gồm đúng 12 chữ số")
        return v.strip()


class ChangePasswordRequest(CamelModel):
    old_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6, max_length=128)


class AdminUserUpdateRequest(CamelModel):
    """API-025 (A02): Admin lock/unlock account or change role between USER and STAFF."""

    status: Literal["ACTIVE", "LOCKED"] | None = Field(
        default=None, description="Trạng thái tài khoản (ACTIVE | LOCKED)"
    )
    role: Literal["USER", "STAFF"] | None = Field(
        default=None, description="Cấp hoặc thu hồi quyền STAFF (USER | STAFF)"
    )

    @model_validator(mode="after")
    def validate_non_empty(self):
        if self.status is None and self.role is None:
            raise ValueError("Cần cung cấp ít nhất một trường: status hoặc role")
        return self


class AdminUserListResponse(CamelModel):
    data: list[UserProfileResponse]
    meta: MetaSchema
