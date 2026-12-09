from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.booking import BookingResponse, GuestBookingCreateRequest
from app.services import booking_service

router = APIRouter(tags=["Bookings (G06)"])


@router.post(
    "/bookings/guest",
    status_code=status.HTTP_201_CREATED,
    response_model=BookingResponse,
    summary="API-006 (G06): Đặt phòng không cần tài khoản (Guest)",
)
def create_guest_booking(payload: GuestBookingCreateRequest, db: Session = Depends(get_db)):
    b = booking_service.create_guest_booking(db, payload)
    return booking_service.to_booking_response(b)
