from datetime import datetime
from decimal import Decimal
from pydantic import Field

from app.schemas.common import CamelModel, MetaSchema


class DepositCreateRequest(CamelModel):
    amount: Decimal = Field(..., gt=0, description="Số tiền nạp phải > 0")


class DepositCreateResponse(CamelModel):
    id: int
    tx_code: str
    amount: Decimal
    status: str
    bank_id: str
    account_no: str
    account_name: str
    transfer_content: str
    qr_image_url: str
    created_at: datetime | None = None


class RejectDepositRequest(CamelModel):
    reject_reason: str | None = Field(default=None, max_length=500)


class WalletTransactionResponse(CamelModel):
    id: int
    tx_code: str
    user_id: int
    user_email: str | None = None
    user_full_name: str | None = None
    user_member_tier: str | None = None
    booking_id: int | None = None
    type: str
    amount: Decimal
    status: str
    approved_by: int | None = None
    approved_at: datetime | None = None
    created_at: datetime | None = None


class WalletTransactionListResponse(CamelModel):
    data: list[WalletTransactionResponse]
    meta: MetaSchema
