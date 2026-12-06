from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.core.pagination import PaginationParams
from app.models.user import User
from app.schemas.wallet import (
    DepositCreateRequest,
    DepositCreateResponse,
    WalletTransactionListResponse,
)
from app.services import wallet_service

router = APIRouter(tags=["Wallet & VietQR (U10)"])


@router.post(
    "/wallet/deposits",
    status_code=status.HTTP_201_CREATED,
    response_model=DepositCreateResponse,
    summary="API-018 (U10): Tạo lệnh nạp ví và sinh mã QR VietQR",
)
def create_deposit(
    payload: DepositCreateRequest,
    current_user: User = Depends(require_roles("USER")),
    db: Session = Depends(get_db),
):
    return wallet_service.create_deposit_request(db, current_user, payload)


@router.get(
    "/wallet/transactions",
    response_model=WalletTransactionListResponse,
    summary="API-019 (U10): Xem lịch sử biến động số dư ví",
)
def list_my_transactions(
    tx_type: str | None = Query(default=None, alias="type"),
    sort: str | None = Query(default=None),
    pagination: PaginationParams = Depends(),
    current_user: User = Depends(require_roles("USER")),
    db: Session = Depends(get_db),
):
    return wallet_service.list_my_wallet_transactions(
        db,
        user=current_user,
        pagination=pagination,
        tx_type=tx_type,
        sort=sort,
    )
