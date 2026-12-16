from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.core.pagination import PaginationParams
from app.models.user import User
from app.schemas.booking import (
    AdminRejectBookingRequest,
    BookingListResponse,
    BookingResponse,
)
from app.schemas.common import error_responses
from app.services import booking_admin_service
from app.services.booking_service import to_booking_response

router = APIRouter(tags=["Admin Bookings (A06-A08)"])

BookingStatusParam = Literal[
    "PENDING",
    "APPROVED",
    "REJECTED",
    "CONFIRMED",
    "CANCELLED",
    "CHECKED_IN",
    "CHECKED_OUT",
    "NO_SHOW",
]

APPROVE_ERRORS = error_responses(
    {
        401: [("AUTH_UNAUTHORIZED", "Thiếu hoặc token xác thực không hợp lệ")],
        403: [
            ("AUTH_FORBIDDEN", "Chỉ ADMIN mới có quyền duyệt đơn"),
            ("USER_ACCOUNT_LOCKED", "Tài khoản người dùng đã bị khóa"),
        ],
        404: [("RESOURCE_NOT_FOUND", "Không tìm thấy đơn đặt phòng")],
        409: [
            ("BOOKING_ROOM_CONFLICT", "Phòng đang bảo trì hoặc đã có đơn giữ chỗ trùng ngày"),
            ("BOOKING_EXPIRED", "Đơn đặt phòng đã quá ngày nhận phòng"),
            ("BOOKING_INVALID_TRANSITION", "Chỉ đơn PENDING mới được duyệt"),
        ],
    }
)

REJECT_ERRORS = error_responses(
    {
        400: [("VALIDATION_ERROR", "Bắt buộc nhập rejectReason")],
        401: [("AUTH_UNAUTHORIZED", "Thiếu hoặc token xác thực không hợp lệ")],
        403: [
            ("AUTH_FORBIDDEN", "Chỉ ADMIN mới có quyền từ chối đơn"),
            ("USER_ACCOUNT_LOCKED", "Tài khoản người dùng đã bị khóa"),
        ],
        404: [("RESOURCE_NOT_FOUND", "Không tìm thấy đơn đặt phòng")],
        409: [("BOOKING_INVALID_TRANSITION", "Chỉ đơn PENDING mới được từ chối")],
    }
)


@router.get(
    "/admin/bookings",
    response_model=BookingListResponse,
    summary="API-033 (A06): Admin xem danh sách toàn bộ đơn đặt phòng",
)
def admin_list_bookings(
    status_filter: BookingStatusParam | None = Query(default=None, alias="status"),
    room_id: int | None = Query(default=None, gt=0, alias="roomId"),
    user_id: int | None = Query(default=None, gt=0, alias="userId"),
    from_date: date | None = Query(default=None, alias="fromDate"),
    to_date: date | None = Query(default=None, alias="toDate"),
    sort: str | None = Query(default=None),
    pagination: PaginationParams = Depends(),
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    return booking_admin_service.admin_list_bookings(
        db,
        pagination=pagination,
        status=status_filter,
        room_id=room_id,
        user_id=user_id,
        from_date=from_date,
        to_date=to_date,
        sort=sort,
    )


@router.get(
    "/admin/bookings/{booking_id}",
    response_model=BookingResponse,
    summary="API-045 (A07): Admin xem chi tiết đơn đặt phòng",
)
def admin_get_booking_detail(
    booking_id: int,
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    booking = booking_admin_service.admin_get_booking_detail(db, booking_id)
    return to_booking_response(booking)


@router.patch(
    "/admin/bookings/{booking_id}/approve",
    response_model=BookingResponse,
    responses=APPROVE_ERRORS,
    summary="API-034 (A08): Admin duyệt đơn PENDING -> APPROVED trong transaction (QT1)",
)
def admin_approve_booking(
    booking_id: int,
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    booking = booking_admin_service.admin_approve_booking(db, booking_id)
    return to_booking_response(booking)


@router.patch(
    "/admin/bookings/{booking_id}/reject",
    response_model=BookingResponse,
    responses=REJECT_ERRORS,
    summary="API-035 (A08): Admin từ chối đơn PENDING -> REJECTED & xóa PII Guest",
)
def admin_reject_booking(
    booking_id: int,
    payload: AdminRejectBookingRequest,
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    booking = booking_admin_service.admin_reject_booking(db, booking_id, payload)
    return to_booking_response(booking)
