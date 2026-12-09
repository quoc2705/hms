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
    UserCancelBookingRequest,
)
from app.services import booking_service

router = APIRouter(tags=["Bookings (G06-G07, U06-U07)"])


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
