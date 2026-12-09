from datetime import date
from decimal import Decimal
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import AppError
from app.core.locking import resource_lock
from app.core.security import encrypt_cccd, hash_cccd
from app.core.time_utils import now_local
from app.models.booking import Booking
from app.models.room import Room
from app.schemas.booking import BookingResponse, GuestBookingCreateRequest
from app.services.room_service import HOLDING_STATUSES, validate_booking_dates


def generate_booking_code() -> str:
    return f"BK{now_local().strftime('%y%m%d')}{uuid.uuid4().hex[:6].upper()}"


def _is_sqlite_session(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "sqlite"


def lock_room(db: Session, room_id: int) -> Room:
    stmt = select(Room).options(joinedload(Room.room_type)).where(Room.id == room_id)
    if not _is_sqlite_session(db):
        stmt = stmt.with_for_update()
    room = db.scalar(stmt)
    if room is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy phòng")
    return room


def assert_no_overlap(
    db: Session,
    room_id: int,
    check_in: date,
    check_out: date,
    exclude_booking_id: int | None = None,
) -> None:
    """QT1: Reject overlapping bookings in holding statuses (APPROVED, CONFIRMED, CHECKED_IN)."""
    stmt = select(Booking.id).where(
        Booking.room_id == room_id,
        Booking.status.in_(HOLDING_STATUSES),
        Booking.check_in < check_out,
        Booking.check_out > check_in,
    )
    if exclude_booking_id is not None:
        stmt = stmt.where(Booking.id != exclude_booking_id)

    conflict = db.scalar(stmt)
    if conflict is not None:
        raise AppError(
            409,
            "BOOKING_ROOM_CONFLICT",
            "Phòng đã có đơn đặt giữ chỗ trùng khoảng ngày yêu cầu",
        )


def is_booking_overlap_integrity_error(exc: IntegrityError) -> bool:
    """Detect PostgreSQL btree_gist ExclusionViolation (SQLSTATE 23P01 / excl_bookings_no_overlap)."""
    orig = getattr(exc, "orig", None)
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if sqlstate == "23P01":
        return True
    cls_name = type(orig).__name__ if orig is not None else ""
    if "ExclusionViolation" in cls_name:
        return True
    msg = str(orig or exc).lower()
    return "excl_bookings_no_overlap" in msg or "exclusion" in msg


def booking_query():
    return select(Booking).options(
        joinedload(Booking.room).joinedload(Room.room_type),
        joinedload(Booking.user),
        joinedload(Booking.checker),
    )


def load_booking(db: Session, booking_id: int) -> Booking:
    b = db.scalars(booking_query().where(Booking.id == booking_id)).first()
    if b is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy đơn đặt phòng")
    return b


def to_booking_response(booking: Booking) -> BookingResponse:
    nights = (booking.check_out - booking.check_in).days
    customer_name = booking.user.full_name if booking.user else booking.guest_name
    customer_email = booking.user.email if booking.user else None
    customer_phone = booking.user.phone if booking.user else booking.guest_phone
    due = max(Decimal("0.00"), booking.final_price - booking.paid_amount)
    if booking.status in ("CANCELLED", "REJECTED", "NO_SHOW", "CHECKED_OUT"):
        due = Decimal("0.00")

    return BookingResponse(
        id=booking.id,
        booking_code=booking.booking_code,
        user_id=booking.user_id,
        room_id=booking.room_id,
        room_number=booking.room.room_number if booking.room else None,
        room_type_name=(
            booking.room.room_type.name if booking.room and booking.room.room_type else None
        ),
        guest_name=booking.guest_name,
        guest_phone=booking.guest_phone,
        customer_name=customer_name,
        customer_email=customer_email,
        customer_phone=customer_phone,
        note=booking.note,
        check_in=booking.check_in,
        check_out=booking.check_out,
        nights=nights,
        unit_price=booking.unit_price,
        discount_percent=booking.discount_percent,
        is_vip_reward_applied=booking.is_vip_reward_applied,
        final_price=booking.final_price,
        payment_source=booking.payment_source,
        paid_amount=booking.paid_amount,
        amount_due_at_counter=due.quantize(Decimal("0.01")),
        paid_at=booking.paid_at,
        status=booking.status,
        cancel_reason=booking.cancel_reason,
        reject_reason=booking.reject_reason,
        checked_in_by=booking.checked_in_by,
        checked_in_by_name=booking.checker.full_name if booking.checker else None,
        checked_out_at=booking.checked_out_at,
        created_at=booking.created_at,
    )


def create_guest_booking(db: Session, payload: GuestBookingCreateRequest) -> Booking:
    """API-006 (G06, QT1, QT2): Guest booking with temporary AES-256 + HMAC CCCD and overlap protection."""
    nights = validate_booking_dates(payload.check_in, payload.check_out)
    with resource_lock(db, "room", payload.room_id):
        room = lock_room(db, payload.room_id)
        if room.status != "AVAILABLE":
            raise AppError(409, "BOOKING_ROOM_CONFLICT", "Phòng hiện đang bảo trì, không thể đặt")

        assert_no_overlap(db, room.id, payload.check_in, payload.check_out)

        unit_price = room.room_type.base_price
        final_price = (unit_price * Decimal(nights)).quantize(Decimal("0.01"))

        booking = Booking(
            booking_code=generate_booking_code(),
            user_id=None,
            room_id=room.id,
            guest_name=payload.guest_name.strip(),
            guest_phone=payload.guest_phone,
            guest_cccd_encrypted=encrypt_cccd(payload.guest_cccd),
            guest_cccd_hash=hash_cccd(payload.guest_cccd),
            note=payload.note,
            check_in=payload.check_in,
            check_out=payload.check_out,
            unit_price=unit_price,
            discount_percent=0,
            is_vip_reward_applied=False,
            final_price=final_price,
            payment_source="PAY_AT_HOTEL",
            paid_amount=Decimal("0.00"),
            status="PENDING",
        )
        db.add(booking)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if is_booking_overlap_integrity_error(exc):
                raise AppError(
                    409,
                    "BOOKING_ROOM_CONFLICT",
                    "Phòng đã có đơn đặt giữ chỗ trùng khoảng ngày",
                )
            raise AppError(409, "BOOKING_ROOM_CONFLICT", "Phòng đã có đơn đặt giữ chỗ trùng khoảng ngày")
        booking_id = booking.id

    return load_booking(db, booking_id)
