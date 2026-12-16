from datetime import date

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.locking import resource_lock
from app.core.pagination import PaginationParams, build_meta, parse_sort
from app.core.time_utils import now_local, today_local
from app.models.booking import Booking
from app.schemas.booking import AdminRejectBookingRequest
from app.services.booking_service import (
    assert_no_overlap,
    booking_query,
    is_booking_overlap_integrity_error,
    load_booking,
    lock_room,
    to_booking_response,
)


def admin_list_bookings(
    db: Session,
    *,
    pagination: PaginationParams,
    status: str | None = None,
    room_id: int | None = None,
    user_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    sort: str | None = None,
) -> dict:
    """API-033 (A06): Admin filters and lists all Guest & User bookings without N+1."""
    if from_date and to_date and from_date > to_date:
        raise AppError(400, "VALIDATION_ERROR", "fromDate không được lớn hơn toDate")

    stmt = booking_query()
    if status:
        stmt = stmt.where(Booking.status == status)
    if room_id is not None:
        stmt = stmt.where(Booking.room_id == room_id)
    if user_id is not None:
        stmt = stmt.where(Booking.user_id == user_id)
    if from_date is not None:
        stmt = stmt.where(Booking.check_in >= from_date)
    if to_date is not None:
        stmt = stmt.where(Booking.check_in <= to_date)

    count_stmt = select(func.count(Booking.id))
    if status:
        count_stmt = count_stmt.where(Booking.status == status)
    if room_id is not None:
        count_stmt = count_stmt.where(Booking.room_id == room_id)
    if user_id is not None:
        count_stmt = count_stmt.where(Booking.user_id == user_id)
    if from_date is not None:
        count_stmt = count_stmt.where(Booking.check_in >= from_date)
    if to_date is not None:
        count_stmt = count_stmt.where(Booking.check_in <= to_date)

    total = db.scalar(count_stmt) or 0
    order_col = parse_sort(
        sort,
        {
            "id": Booking.id,
            "checkIn": Booking.check_in,
            "checkOut": Booking.check_out,
            "finalPrice": Booking.final_price,
            "status": Booking.status,
            "createdAt": Booking.created_at,
        },
        Booking.created_at.desc(),
    )
    items = db.scalars(
        stmt.order_by(order_col, Booking.id.desc())
        .offset(pagination.offset)
        .limit(pagination.size)
    ).all()
    return {
        "data": [to_booking_response(b) for b in items],
        "meta": build_meta(pagination.page, pagination.size, total),
    }


def admin_get_booking_detail(db: Session, booking_id: int) -> Booking:
    """API-045 (A07): Admin fetches full detail of a booking."""
    return load_booking(db, booking_id)


def admin_approve_booking(db: Session, booking_id: int) -> Booking:
    """
    API-034 (A08, QT1, QT4):
    - Only PENDING bookings can be approved (else 409 BOOKING_INVALID_TRANSITION).
    - If booking.check_in < today_local() -> 409 BOOKING_EXPIRED.
    - Locks room row (SELECT ... FOR UPDATE + SQLite lock), checks room status and date overlap
      in the same transaction, catches PostgreSQL ExclusionViolation -> 409 BOOKING_ROOM_CONFLICT.
    """
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy đơn đặt phòng")

    if booking.status != "PENDING":
        raise AppError(
            409,
            "BOOKING_INVALID_TRANSITION",
            f"Chỉ đơn PENDING mới được duyệt (trạng thái hiện tại: {booking.status})",
        )

    if booking.check_in < today_local():
        raise AppError(
            409,
            "BOOKING_EXPIRED",
            "Đơn đặt phòng đã quá ngày nhận phòng, vui lòng dùng chức năng Từ chối kèm lý do",
        )

    with resource_lock(db, "room", booking.room_id):
        room = lock_room(db, booking.room_id)
        if room.status != "AVAILABLE":
            raise AppError(409, "BOOKING_ROOM_CONFLICT", "Phòng đang bảo trì, không thể duyệt đơn")

        assert_no_overlap(
            db,
            room.id,
            booking.check_in,
            booking.check_out,
            exclude_booking_id=booking.id,
        )

        now = now_local()
        try:
            res = db.execute(
                update(Booking)
                .where(Booking.id == booking.id, Booking.status == "PENDING")
                .values(status="APPROVED", updated_at=now)
            )
            if res.rowcount == 0:
                db.rollback()
                raise AppError(
                    409,
                    "BOOKING_INVALID_TRANSITION",
                    "Đơn đặt phòng đã được xử lý trước đó",
                )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if is_booking_overlap_integrity_error(exc):
                raise AppError(
                    409,
                    "BOOKING_ROOM_CONFLICT",
                    "Phòng đã có đơn đặt giữ chỗ trùng khoảng ngày yêu cầu",
                )
            raise

    return load_booking(db, booking_id)


def admin_reject_booking(
    db: Session,
    booking_id: int,
    payload: AdminRejectBookingRequest,
) -> Booking:
    """
    API-035 (A08, QT4, K1):
    - Only PENDING bookings can be rejected (else 409 BOOKING_INVALID_TRANSITION).
    - Requires reject_reason.
    - Scrubs guest_cccd_encrypted and guest_phone for Guest bookings while retaining guest_cccd_hash.
    """
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy đơn đặt phòng")

    if booking.status != "PENDING":
        raise AppError(
            409,
            "BOOKING_INVALID_TRANSITION",
            f"Chỉ đơn PENDING mới được từ chối (trạng thái hiện tại: {booking.status})",
        )

    now = now_local()
    values: dict = {
        "status": "REJECTED",
        "reject_reason": payload.reject_reason,
        "updated_at": now,
    }
    if booking.user_id is None:
        values["guest_cccd_encrypted"] = None
        values["guest_phone"] = None

    res = db.execute(
        update(Booking)
        .where(Booking.id == booking.id, Booking.status == "PENDING")
        .values(**values)
    )
    if res.rowcount == 0:
        db.rollback()
        raise AppError(409, "BOOKING_INVALID_TRANSITION", "Đơn đặt phòng đã được xử lý trước đó")

    db.commit()
    return load_booking(db, booking_id)
