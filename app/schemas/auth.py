import re
from decimal import Decimal
from pydantic import EmailStr, Field, field_validator

from app.schemas.common import CamelModel


PHONE_RE = re.compile(r"^\d{10}$")
CCCD_RE = re.compile(r"^\d{12}$")


class RegisterRequest(CamelModel):
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=100)
    phone: str = Field(..., description="Số điện thoại đúng 10 chữ số")
    cccd: str = Field(..., description="Số CCCD đúng 12 chữ số")

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        if not PHONE_RE.match(v.strip()):
            raise ValueError("SĐT phải gồm đúng 10 chữ số")
        return v.strip()

    @field_validator("cccd")
    @classmethod
    def validate_cccd(cls, v: str) -> str:
        if not CCCD_RE.match(v.strip()):
            raise ValueError("CCCD phải gồm đúng 12 chữ số")
        return v.strip()


class LoginRequest(CamelModel):
    email: EmailStr
    password: str = Field(..., min_length=1)


class LoginResponse(CamelModel):
    access_token: str
    token_type: str = "Bearer"
    user_id: int
    email: str
    full_name: str
    role: str
    member_tier: str
    wallet_balance: Decimal
