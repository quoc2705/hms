from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.models.user import User
from app.schemas.booking import BookingListResponse
from app.schemas.staff_booking import StaffBookingLookupRequest
from app.services import staff_booking_service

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
