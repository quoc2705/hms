from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.core.pagination import PaginationParams
from app.models.user import User
from app.schemas.wallet import (
    RejectDepositRequest,
    WalletTransactionListResponse,
    WalletTransactionResponse,
)
from app.services import wallet_admin_service
from app.services.wallet_service import to_wallet_tx_response

router = APIRouter(tags=["Admin Wallet Deposits (A11)"])


@router.get(
    "/admin/wallet/deposits",
    response_model=WalletTransactionListResponse,
    summary="Admin xem danh sách lệnh nạp ví (lọc theo trạng thái)",
)
def admin_list_deposits(
    status_filter: str | None = Query(default=None, alias="status"),
    sort: str | None = Query(default=None),
    pagination: PaginationParams = Depends(),
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    return wallet_admin_service.admin_list_deposits(
        db, pagination=pagination, status=status_filter, sort=sort
    )


@router.patch(
    "/admin/wallet/deposits/{tx_id}/approve",
    response_model=WalletTransactionResponse,
    summary="API-040 (A11): Admin duyệt giao dịch nạp ví & xét nâng hạng thành viên",
)
def admin_approve_deposit(
    tx_id: int,
    admin_user: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    tx = wallet_admin_service.admin_approve_deposit(db, admin_user, tx_id)
    return to_wallet_tx_response(tx)


@router.patch(
    "/admin/wallet/deposits/{tx_id}/reject",
    response_model=WalletTransactionResponse,
    summary="API-048 (A11): Admin từ chối giao dịch nạp ví (PENDING -> REJECTED)",
)
def admin_reject_deposit(
    tx_id: int,
    _payload: RejectDepositRequest | None = None,
    admin_user: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    tx = wallet_admin_service.admin_reject_deposit(db, admin_user, tx_id)
    return to_wallet_tx_response(tx)
