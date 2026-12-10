from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.models.user import User
from app.schemas.booking import BookingListResponse, BookingResponse
from app.schemas.staff_booking import StaffBookingLookupRequest, StaffCheckInRequest
from app.services import staff_booking_service
from app.services.booking_service import to_booking_response

router = APIRouter(tags=["Staff Operations (S01-S03)"])


@router.post(
    "/staff/bookings/lookup",
    status_code=status.HTTP_200_OK,
    response_model=BookingListResponse,
    summary="API-020 (S01): Staff/Admin tra cứu đơn đặt phòng tại quầy bằng CCCD hoặc mã đơn",
)
def staff_lookup_bookings(
    payload: StaffBookingLookupRequest,
    _staff: User = Depends(require_roles("STAFF", "ADMIN")),
    db: Session = Depends(get_db),
):
    return staff_booking_service.lookup_bookings(db, payload)

@router.patch(
    "/staff/bookings/{booking_id}/check-in",
    status_code=status.HTTP_200_OK,
    response_model=BookingResponse,
    summary="API-021 (S02): Staff/Admin xác nhận check-in tại quầy bằng CCCD",
)
def staff_check_in_booking(
    booking_id: int,
    payload: StaffCheckInRequest,
    current_staff: User = Depends(require_roles("STAFF", "ADMIN")),
    db: Session = Depends(get_db),
):
    booking = staff_booking_service.check_in_booking(db, booking_id, payload, current_staff)
    return to_booking_response(booking)

@router.patch(
    "/staff/bookings/{booking_id}/no-show",
    status_code=status.HTTP_200_OK,
    response_model=BookingResponse,
    summary="API-047 (S02): Staff/Admin đánh dấu NO_SHOW giải phóng phòng khi quá ngày check-in",
)
def staff_mark_no_show(
    booking_id: int,
    _staff: User = Depends(require_roles("STAFF", "ADMIN")),
    db: Session = Depends(get_db),
):
    booking = staff_booking_service.mark_booking_no_show(db, booking_id)
    return to_booking_response(booking)

@router.patch(
    "/staff/bookings/{booking_id}/check-out",
    status_code=status.HTTP_200_OK,
    response_model=BookingResponse,
    summary="API-022 (S03): Staff/Admin xác nhận check-out, xóa CCCD Guest & xét thưởng VIP",
)
def staff_check_out_booking(
    booking_id: int,
    _staff: User = Depends(require_roles("STAFF", "ADMIN")),
    db: Session = Depends(get_db),
):
    booking = staff_booking_service.check_out_booking(db, booking_id)
    return to_booking_response(booking)
