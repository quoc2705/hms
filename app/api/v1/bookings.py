from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.core.pagination import PaginationParams
from app.models.user import User
from app.schemas.booking import (
    BookingListResponse,
    BookingResponse,
    GuestBookingCreateRequest,
    GuestCancelBookingRequest,
    UserBookingCreateRequest,
    UserCancelBookingRequest,
)
from app.schemas.common import error_responses
from app.services import booking_service

router = APIRouter(tags=["Bookings (G06-G07, U05-U07)"])


USER_BOOKING_ERROR_RESPONSES = error_responses(
    {
        400: [
            ("USER_KYC_INCOMPLETE", "Tài khoản cần cập nhật đầy đủ SĐT và CCCD trước khi đặt phòng"),
            ("BOOKING_DATE_INVALID", "Ngày nhận/trả phòng không hợp lệ hoặc vượt quá 30 đêm"),
            (
                "VIP_REWARD_REQUIRES_WALLET",
                "Dùng lượt ưu đãi VIP bắt buộc chọn hình thức thanh toán bằng ví (WALLET)",
            ),
            ("VIP_REWARD_NOT_AVAILABLE", "Không còn lượt ưu đãi VIP khả dụng"),
            ("WALLET_INSUFFICIENT_BALANCE", "Số dư ví không đủ để thanh toán"),
            ("VALIDATION_ERROR", "Dữ liệu đầu vào không hợp lệ"),
        ],
        401: [("AUTH_UNAUTHORIZED", "Thiếu hoặc token xác thực không hợp lệ")],
        403: [
            ("AUTH_FORBIDDEN", "Chỉ tài khoản vai trò USER mới được đặt phòng thành viên"),
            ("USER_ACCOUNT_LOCKED", "Tài khoản người dùng đã bị khóa"),
        ],
        404: [("RESOURCE_NOT_FOUND", "Không tìm thấy phòng")],
        409: [("BOOKING_ROOM_CONFLICT", "Phòng đang bảo trì hoặc đã có đơn giữ chỗ trùng ngày")],
    }
)


@router.post(
    "/bookings/guest",
    status_code=status.HTTP_201_CREATED,
    response_model=BookingResponse,
    summary="API-006 (G06): Đặt phòng không cần tài khoản (Guest)",
)
def create_guest_booking(payload: GuestBookingCreateRequest, db: Session = Depends(get_db)):
    b = booking_service.create_guest_booking(db, payload)
    return booking_service.to_booking_response(b)


@router.patch(
    "/bookings/guest/{booking_code}/cancel",
    response_model=BookingResponse,
    summary="API-007 (G07): Guest tự hủy đơn bằng mã đơn + CCCD",
)
def cancel_guest_booking(
    booking_code: str,
    payload: GuestCancelBookingRequest,
    db: Session = Depends(get_db),
):
    b = booking_service.cancel_guest_booking(db, booking_code, payload)
    return booking_service.to_booking_response(b)


@router.post(
    "/bookings",
    status_code=status.HTTP_201_CREATED,
    response_model=BookingResponse,
    responses=USER_BOOKING_ERROR_RESPONSES,
    summary="API-014 (U05): Đặt phòng thành viên (giảm 10%/20%, trừ ví & lượt VIP 100%/50%)",
)
def create_user_booking(
    payload: UserBookingCreateRequest,
    current_user: User = Depends(require_roles("USER")),
    db: Session = Depends(get_db),
):
    b = booking_service.create_user_booking(db, current_user, payload)
    return booking_service.to_booking_response(b)


@router.get(
    "/bookings/me",
    response_model=BookingListResponse,
    summary="API-015 (U06): Xem lịch sử đặt phòng cá nhân",
)
def list_my_bookings(
    status_filter: str | None = Query(default=None, alias="status"),
    from_date: date | None = Query(default=None, alias="fromDate"),
    to_date: date | None = Query(default=None, alias="toDate"),
    sort: str | None = Query(default=None),
    pagination: PaginationParams = Depends(),
    current_user: User = Depends(require_roles("USER")),
    db: Session = Depends(get_db),
):
    return booking_service.list_my_bookings(
        db,
        user=current_user,
        pagination=pagination,
        status=status_filter,
        from_date=from_date,
        to_date=to_date,
        sort=sort,
    )


@router.get(
    "/bookings/me/{booking_id}",
    response_model=BookingResponse,
    summary="API-046 (U06): Xem chi tiết đơn đặt phòng cá nhân",
)
def get_my_booking(
    booking_id: int,
    current_user: User = Depends(require_roles("USER")),
    db: Session = Depends(get_db),
):
    b = booking_service.get_my_booking_detail(db, current_user, booking_id)
    return booking_service.to_booking_response(b)


@router.patch(
    "/bookings/me/{booking_id}/cancel",
    response_model=BookingResponse,
    summary="API-016 (U07): Thành viên hủy đơn đặt phòng (hoàn ví & lượt VIP nếu CONFIRMED)",
)
def cancel_my_booking(
    booking_id: int,
    payload: UserCancelBookingRequest | None = None,
    current_user: User = Depends(require_roles("USER")),
    db: Session = Depends(get_db),
):
    b = booking_service.cancel_user_booking(
        db, current_user, booking_id, payload or UserCancelBookingRequest()
    )
    return booking_service.to_booking_response(b)
