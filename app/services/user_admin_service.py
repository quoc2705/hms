from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.pagination import PaginationParams, build_meta, parse_sort
from app.core.time_utils import now_local, today_local
from app.models.shift_assignment import ShiftAssignment
from app.models.user import User
from app.schemas.user import AdminUserUpdateRequest
from app.services.user_service import to_user_profile


def admin_list_users(
    db: Session,
    *,
    pagination: PaginationParams,
    keyword: str | None = None,
    role: str | None = None,
    status: str | None = None,
    member_tier: str | None = None,
    sort: str | None = None,
) -> dict:
    stmt = select(User)
    if keyword and keyword.strip():
        pattern = f"%{keyword.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(User.full_name).like(pattern),
                func.lower(User.email).like(pattern),
                func.lower(func.coalesce(User.phone, "")).like(pattern),
            )
        )
    if role:
        stmt = stmt.where(User.role == role)
    if status:
        stmt = stmt.where(User.status == status)
    if member_tier:
        stmt = stmt.where(User.member_tier == member_tier)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    order_col = parse_sort(
        sort,
        {
            "id": User.id,
            "email": User.email,
            "fullName": User.full_name,
            "role": User.role,
            "status": User.status,
            "memberTier": User.member_tier,
            "walletBalance": User.wallet_balance,
            "completedStaysCount": User.completed_stays_count,
            "createdAt": User.created_at,
        },
        User.created_at.desc(),
    )
    items = db.scalars(
        stmt.order_by(order_col, User.id.desc()).offset(pagination.offset).limit(pagination.size)
    ).all()
    return {
        "data": [to_user_profile(u) for u in items],
        "meta": build_meta(pagination.page, pagination.size, total),
    }


def admin_update_user(
    db: Session,
    admin_user: User,
    user_id: int,
    payload: AdminUserUpdateRequest,
) -> User:
    """
    API-025 (A02, QT7):
    - 404 RESOURCE_NOT_FOUND if user_id does not exist.
    - 400 CANNOT_LOCK_SELF if admin tries to lock their own account.
    - 403 FORBIDDEN if target account is ADMIN.
    - 409 RESOURCE_IN_USE if demoting STAFF -> USER while having shifts on or after today_local().
    """
    target = db.get(User, user_id)
    if target is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy người dùng")

    if target.id == admin_user.id and payload.status == "LOCKED":
        raise AppError(400, "CANNOT_LOCK_SELF", "Admin không thể tự khóa tài khoản của chính mình")

    if target.role == "ADMIN":
        raise AppError(403, "FORBIDDEN", "Không được phép thay đổi trạng thái hoặc vai trò tài khoản ADMIN")

    if target.role == "STAFF" and payload.role == "USER":
        today = today_local()
        has_upcoming_shift = db.scalar(
            select(ShiftAssignment.id)
            .where(
                ShiftAssignment.staff_id == target.id,
                ShiftAssignment.work_date >= today,
            )
            .limit(1)
        )
        if has_upcoming_shift is not None:
            raise AppError(
                409,
                "RESOURCE_IN_USE",
                "Nhân viên vẫn còn ca trực từ hôm nay trở đi, không thể hạ vai trò xuống USER",
            )

    if payload.status is not None:
        target.status = payload.status
    if payload.role is not None:
        target.role = payload.role
    target.updated_at = now_local()

    db.commit()
    db.refresh(target)
    return target
