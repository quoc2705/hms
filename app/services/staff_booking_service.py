from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.pagination import build_meta
from app.core.security import hash_cccd
from app.models.booking import Booking
from app.models.user import User
from app.schemas.staff_booking import StaffBookingLookupRequest
from app.services.booking_service import booking_query, to_booking_response
from app.services.room_service import HOLDING_STATUSES


def lookup_bookings(db: Session, payload: StaffBookingLookupRequest) -> dict:
    if payload.cccd is None and payload.booking_code is None:
        raise AppError(
            400,
            "VALIDATION_ERROR",
            "Vui lòng nhập cccd hoặc bookingCode để tra cứu đơn đặt phòng",
        )

    stmt = booking_query().where(Booking.status.in_(HOLDING_STATUSES))

    if payload.booking_code is not None:
        stmt = stmt.where(Booking.booking_code == payload.booking_code)

    if payload.cccd is not None:
        cccd_hashed = hash_cccd(payload.cccd)
        stmt = stmt.outerjoin(User, Booking.user_id == User.id).where(
            or_(
                Booking.guest_cccd_hash == cccd_hashed,
                User.cccd_hash == cccd_hashed,
            )
        )

    items = (
        db.scalars(stmt.order_by(Booking.check_in.asc(), Booking.id.asc()))
        .unique()
        .all()
    )

    if not items:
        raise AppError(
            404,
            "RESOURCE_NOT_FOUND",
            "Không tìm thấy đơn đặt phòng phù hợp sẵn sàng nhận/trả phòng",
        )

    return {
        "data": [to_booking_response(b) for b in items],
        "meta": build_meta(1, len(items), len(items)),
    }
