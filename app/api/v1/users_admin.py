from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.core.pagination import PaginationParams
from app.models.user import User
from app.schemas.common import error_responses
from app.schemas.user import (
    AdminUserListResponse,
    AdminUserUpdateRequest,
    UserProfileResponse,
)
from app.services import user_admin_service
from app.services.user_service import to_user_profile

router = APIRouter(tags=["Admin Users (A01, A02)"])

ADMIN_USER_LIST_ERRORS = error_responses(
    {
        400: [("VALIDATION_ERROR", "Tham số lọc hoặc phân trang không hợp lệ")],
        401: [("AUTH_UNAUTHORIZED", "Thiếu hoặc token xác thực không hợp lệ")],
        403: [
            ("AUTH_FORBIDDEN", "Chỉ ADMIN mới có quyền truy cập"),
            ("USER_ACCOUNT_LOCKED", "Tài khoản người dùng đã bị khóa"),
        ],
    }
)

ADMIN_USER_UPDATE_ERRORS = error_responses(
    {
        400: [
            ("CANNOT_LOCK_SELF", "Admin không thể tự khóa tài khoản của chính mình"),
            ("VALIDATION_ERROR", "Dữ liệu đầu vào không hợp lệ"),
        ],
        401: [("AUTH_UNAUTHORIZED", "Thiếu hoặc token xác thực không hợp lệ")],
        403: [
            ("FORBIDDEN", "Không được phép thay đổi trạng thái hoặc vai trò tài khoản ADMIN"),
            ("AUTH_FORBIDDEN", "Chỉ ADMIN mới có quyền truy cập"),
            ("USER_ACCOUNT_LOCKED", "Tài khoản người dùng đã bị khóa"),
        ],
        404: [("RESOURCE_NOT_FOUND", "Không tìm thấy người dùng")],
        409: [
            (
                "RESOURCE_IN_USE",
                "Nhân viên vẫn còn ca trực từ hôm nay trở đi, không thể hạ vai trò xuống USER",
            )
        ],
    }
)


@router.get(
    "/admin/users",
    response_model=AdminUserListResponse,
    responses=ADMIN_USER_LIST_ERRORS,
    summary="API-024 (A01): Admin xem danh sách người dùng và nhân viên",
)
def admin_list_users(
    keyword: str | None = Query(default=None, description="Tìm theo họ tên, email hoặc SĐT"),
    role: Literal["USER", "STAFF", "ADMIN"] | None = Query(default=None),
    status_filter: Literal["ACTIVE", "LOCKED"] | None = Query(default=None, alias="status"),
    member_tier: Literal["STANDARD", "SILVER", "VIP"] | None = Query(
        default=None, alias="memberTier"
    ),
    sort: str | None = Query(default=None, description="VD: createdAt,desc hoặc walletBalance,desc"),
    pagination: PaginationParams = Depends(),
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    return user_admin_service.admin_list_users(
        db,
        pagination=pagination,
        keyword=keyword,
        role=role,
        status=status_filter,
        member_tier=member_tier,
        sort=sort,
    )


@router.patch(
    "/admin/users/{user_id}",
    response_model=UserProfileResponse,
    responses=ADMIN_USER_UPDATE_ERRORS,
    summary="API-025 (A02): Admin khóa/mở khóa tài khoản và cấp/thu hồi quyền STAFF",
)
def admin_update_user(
    user_id: int,
    payload: AdminUserUpdateRequest,
    admin_user: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    updated = user_admin_service.admin_update_user(db, admin_user, user_id, payload)
    return to_user_profile(updated)
