from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.core.pagination import PaginationParams
from app.models.user import User
from app.schemas.common import error_responses
from app.schemas.wallet import (
    RejectDepositRequest,
    WalletTransactionListResponse,
    WalletTransactionResponse,
)
from app.services import wallet_admin_service
from app.services.wallet_service import to_wallet_tx_response

router = APIRouter(tags=["Admin Wallet Deposits (A11)"])

DEPOSIT_ACTION_ERRORS = error_responses(
    {
        401: [("AUTH_UNAUTHORIZED", "Thiếu hoặc token xác thực không hợp lệ")],
        403: [
            ("AUTH_FORBIDDEN", "Chỉ ADMIN mới có quyền duyệt/từ chối nạp ví"),
            ("USER_ACCOUNT_LOCKED", "Tài khoản người dùng đã bị khóa"),
        ],
        404: [("RESOURCE_NOT_FOUND", "Không tìm thấy giao dịch nạp ví")],
        409: [("DEPOSIT_ALREADY_PROCESSED", "Giao dịch nạp tiền đã được xử lý trước đó")],
    }
)


@router.get(
    "/admin/wallet/deposits",
    response_model=WalletTransactionListResponse,
    summary="API-049 (A11): Admin xem danh sách lệnh nạp ví (lọc theo trạng thái/user/ngày)",
)
def admin_list_deposits(
    status_filter: str | None = Query(default=None, alias="status"),
    user_id: int | None = Query(default=None, gt=0, alias="userId"),
    from_date: date | None = Query(default=None, alias="fromDate"),
    to_date: date | None = Query(default=None, alias="toDate"),
    sort: str | None = Query(default=None),
    pagination: PaginationParams = Depends(),
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    return wallet_admin_service.admin_list_deposits(
        db,
        pagination=pagination,
        status=status_filter,
        user_id=user_id,
        from_date=from_date,
        to_date=to_date,
        sort=sort,
    )


@router.patch(
    "/admin/wallet/deposits/{tx_id}/approve",
    response_model=WalletTransactionResponse,
    responses=DEPOSIT_ACTION_ERRORS,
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
    responses=DEPOSIT_ACTION_ERRORS,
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
