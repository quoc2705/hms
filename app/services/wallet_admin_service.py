from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload

from app.core.database import IS_SQLITE
from app.core.exceptions import AppError
from app.core.locking import resource_lock
from app.core.pagination import PaginationParams, build_meta, parse_sort
from app.core.time_utils import now_local
from app.models.user import User
from app.models.wallet_transaction import WalletTransaction
from app.services.wallet_service import to_wallet_tx_response

SILVER_THRESHOLD = Decimal("3000000")
VIP_THRESHOLD = Decimal("10000000")


def admin_list_deposits(
    db: Session,
    pagination: PaginationParams,
    status: str | None = None,
    user_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    sort: str | None = None,
) -> dict:
    if from_date and to_date and from_date > to_date:
        raise AppError(400, "VALIDATION_ERROR", "fromDate không được lớn hơn toDate")

    stmt = (
        select(WalletTransaction)
        .options(joinedload(WalletTransaction.user))
        .where(WalletTransaction.type == "DEPOSIT")
    )
    if status:
        stmt = stmt.where(WalletTransaction.status == status)
    if user_id is not None:
        stmt = stmt.where(WalletTransaction.user_id == user_id)
    if from_date is not None:
        stmt = stmt.where(WalletTransaction.created_at >= datetime.combine(from_date, time.min))
    if to_date is not None:
        stmt = stmt.where(
            WalletTransaction.created_at < datetime.combine(to_date + timedelta(days=1), time.min)
        )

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


def admin_approve_deposit(db: Session, admin_user: User, tx_id: int) -> WalletTransaction:
    """
    A11 + QT3 + K3:
    - SELECT ... FOR UPDATE on users row before counting COMPLETED deposits.
    - Atomic conditional UPDATE wallet_transactions WHERE id=:tx_id AND status='PENDING'
      (rowcount == 0 -> 409 DEPOSIT_ALREADY_PROCESSED).
    - Atomic SQL balance increment (wallet_balance = wallet_balance + amount) to prevent lost updates.
    - First COMPLETED deposit upgrades STANDARD: >= 10tr -> VIP, >= 3tr -> SILVER.
    """
    tx = db.get(WalletTransaction, tx_id)
    if tx is None or tx.type != "DEPOSIT":
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy giao dịch nạp ví")

    with resource_lock(db, "user_wallet", tx.user_id):
        user_stmt = select(User).where(User.id == tx.user_id)
        if not IS_SQLITE:
            user_stmt = user_stmt.with_for_update()
        user = db.scalar(user_stmt)
        if user is None:
            raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy chủ ví")

        completed_deposits_before = (
            db.scalar(
                select(func.count(WalletTransaction.id)).where(
                    WalletTransaction.user_id == user.id,
                    WalletTransaction.type == "DEPOSIT",
                    WalletTransaction.status == "COMPLETED",
                )
            )
            or 0
        )

        now = now_local()
        result = db.execute(
            update(WalletTransaction)
            .where(
                WalletTransaction.id == tx_id,
                WalletTransaction.type == "DEPOSIT",
                WalletTransaction.status == "PENDING",
            )
            .values(
                status="COMPLETED",
                approved_by=admin_user.id,
                approved_at=now,
                updated_at=now,
            )
        )
        if result.rowcount == 0:
            db.rollback()
            raise AppError(409, "DEPOSIT_ALREADY_PROCESSED", "Giao dịch nạp tiền đã được xử lý trước đó")

        new_tier = user.member_tier
        if completed_deposits_before == 0 and user.member_tier == "STANDARD":
            if tx.amount >= VIP_THRESHOLD:
                new_tier = "VIP"
            elif tx.amount >= SILVER_THRESHOLD:
                new_tier = "SILVER"

        db.execute(
            update(User)
            .where(User.id == user.id)
            .values(
                wallet_balance=User.wallet_balance + tx.amount,
                member_tier=new_tier,
                updated_at=now,
            )
        )
        db.commit()

    refreshed = db.scalars(
        select(WalletTransaction)
        .options(joinedload(WalletTransaction.user))
        .where(WalletTransaction.id == tx_id)
    ).first()
    if refreshed is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy giao dịch nạp ví")
    return refreshed


def admin_reject_deposit(db: Session, admin_user: User, tx_id: int) -> WalletTransaction:
    """API-048: Reject PENDING deposit -> REJECTED without crediting wallet."""
    tx = db.get(WalletTransaction, tx_id)
    if tx is None or tx.type != "DEPOSIT":
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy giao dịch nạp ví")

    now = now_local()
    result = db.execute(
        update(WalletTransaction)
        .where(
            WalletTransaction.id == tx_id,
            WalletTransaction.type == "DEPOSIT",
            WalletTransaction.status == "PENDING",
        )
        .values(
            status="REJECTED",
            approved_by=admin_user.id,
            approved_at=now,
            updated_at=now,
        )
    )
    if result.rowcount == 0:
        db.rollback()
        raise AppError(409, "DEPOSIT_ALREADY_PROCESSED", "Giao dịch nạp tiền đã được xử lý trước đó")

    db.commit()
    refreshed = db.scalars(
        select(WalletTransaction)
        .options(joinedload(WalletTransaction.user))
        .where(WalletTransaction.id == tx_id)
    ).first()
    if refreshed is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy giao dịch nạp ví")
    return refreshed
