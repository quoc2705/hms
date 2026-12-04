from decimal import Decimal
from urllib.parse import quote
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.core.pagination import PaginationParams, build_meta, parse_sort
from app.core.time_utils import now_local
from app.models.user import User
from app.models.wallet_transaction import WalletTransaction
from app.schemas.wallet import (
    DepositCreateRequest,
    DepositCreateResponse,
    WalletTransactionResponse,
)


def generate_tx_code(prefix: str = "TX") -> str:
    return f"{prefix}{now_local().strftime('%y%m%d')}{uuid.uuid4().hex[:8].upper()}"


def build_vietqr_url(amount: Decimal, transfer_content: str) -> str:
    amt_int = int(amount)
    info = quote(transfer_content)
    acc_name = quote(settings.VIETQR_ACCOUNT_NAME)
    return (
        f"https://img.vietqr.io/image/{settings.VIETQR_BANK_ID}-"
        f"{settings.VIETQR_ACCOUNT_NO}-{settings.VIETQR_TEMPLATE}.png"
        f"?amount={amt_int}&addInfo={info}&accountName={acc_name}"
    )


def create_deposit_request(
    db: Session,
    user: User,
    payload: DepositCreateRequest,
) -> DepositCreateResponse:
    tx_code = generate_tx_code("DEP")
    tx = WalletTransaction(
        tx_code=tx_code,
        user_id=user.id,
        type="DEPOSIT",
        amount=payload.amount.quantize(Decimal("0.01")),
        status="PENDING",
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)

    transfer_content = f"NAPVI {tx_code}"
    qr_url = build_vietqr_url(tx.amount, transfer_content)

    return DepositCreateResponse(
        id=tx.id,
        tx_code=tx.tx_code,
        amount=tx.amount,
        status=tx.status,
        bank_id=settings.VIETQR_BANK_ID,
        account_no=settings.VIETQR_ACCOUNT_NO,
        account_name=settings.VIETQR_ACCOUNT_NAME,
        transfer_content=transfer_content,
        qr_image_url=qr_url,
        created_at=tx.created_at,
    )


def to_wallet_tx_response(tx: WalletTransaction) -> WalletTransactionResponse:
    return WalletTransactionResponse(
        id=tx.id,
        tx_code=tx.tx_code,
        user_id=tx.user_id,
        user_email=tx.user.email if tx.user else None,
        user_full_name=tx.user.full_name if tx.user else None,
        user_member_tier=tx.user.member_tier if tx.user else None,
        booking_id=tx.booking_id,
        type=tx.type,
        amount=tx.amount,
        status=tx.status,
        approved_by=tx.approved_by,
        approved_at=tx.approved_at,
        created_at=tx.created_at,
    )


def list_my_wallet_transactions(
    db: Session,
    user: User,
    pagination: PaginationParams,
    tx_type: str | None = None,
    sort: str | None = None,
) -> dict:
    stmt = (
        select(WalletTransaction)
        .options(joinedload(WalletTransaction.user))
        .where(WalletTransaction.user_id == user.id)
    )
    if tx_type:
        stmt = stmt.where(WalletTransaction.type == tx_type)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    order_col = parse_sort(
        sort,
        {
            "id": WalletTransaction.id,
            "amount": WalletTransaction.amount,
            "createdAt": WalletTransaction.created_at,
        },
        WalletTransaction.created_at.desc(),
    )
    items = db.scalars(
        stmt.order_by(order_col).offset(pagination.offset).limit(pagination.size)
    ).all()
    return {
        "data": [to_wallet_tx_response(tx) for tx in items],
        "meta": build_meta(pagination.page, pagination.size, total),
    }
