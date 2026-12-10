from decimal import Decimal

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.core.database import IS_SQLITE
from app.core.exceptions import AppError
from app.core.locking import resource_lock
from app.core.pagination import build_meta
from app.core.security import hash_cccd, verify_cccd_hash
from app.core.time_utils import now_local, today_local
from app.models.booking import Booking
from app.models.user import User
from app.schemas.staff_booking import StaffBookingLookupRequest, StaffCheckInRequest
from app.services.booking_service import booking_query, load_booking, to_booking_response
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

def check_in_booking(
    db: Session,
    booking_id: int,
    payload: StaffCheckInRequest,
    staff_user: User,
) -> Booking:
    booking = load_booking(db, booking_id)

    if booking.status not in ("APPROVED", "CONFIRMED"):
        raise AppError(
            409,
            "BOOKING_INVALID_TRANSITION",
            f"Không thể check-in đơn đang ở trạng thái {booking.status}",
        )

    if today_local() != booking.check_in:
        raise AppError(
            400,
            "CHECKIN_DATE_INVALID",
            "Chỉ được phép check-in đúng ngày nhận phòng",
        )

    if booking.user_id is None:
        expected_hash = booking.guest_cccd_hash
    else:
        expected_hash = booking.user.cccd_hash if booking.user else None

    if not verify_cccd_hash(payload.verified_cccd, expected_hash):
        raise AppError(403, "BOOKING_CCCD_MISMATCH", "Số CCCD không khớp với đơn đặt phòng")

    now = now_local()
    update_values: dict = {
        "status": "CHECKED_IN",
        "checked_in_by": staff_user.id,
        "updated_at": now,
    }

    amount_due = booking.final_price - booking.paid_amount
    if booking.status == "APPROVED" and amount_due > Decimal("0.00"):
        if not payload.collect_cash_at_counter:
            raise AppError(
                400,
                "VALIDATION_ERROR",
                "Đơn APPROVED cần xác nhận thu tiền tại quầy (collectCashAtCounter = true)",
            )
        update_values["paid_amount"] = booking.final_price
        update_values["paid_at"] = now

    result = db.execute(
        update(Booking)
        .where(
            Booking.id == booking_id,
            Booking.status.in_(("APPROVED", "CONFIRMED")),
        )
        .values(**update_values)
    )
    if result.rowcount == 0:
        db.rollback()
        raise AppError(
            409,
            "BOOKING_INVALID_TRANSITION",
            "Đơn đặt phòng đã được xử lý trước đó, không thể check-in",
        )

    db.commit()
    return load_booking(db, booking_id)

def mark_booking_no_show(db: Session, booking_id: int) -> Booking:
    booking = load_booking(db, booking_id)

    if booking.status not in ("APPROVED", "CONFIRMED"):
        raise AppError(
            409,
            "BOOKING_INVALID_TRANSITION",
            f"Không thể đánh dấu NO_SHOW cho đơn đang ở trạng thái {booking.status}",
        )

    if today_local() <= booking.check_in:
        raise AppError(
            409,
            "BOOKING_INVALID_TRANSITION",
            "Chỉ được đánh dấu NO_SHOW khi đã quá ngày nhận phòng",
        )

    now = now_local()
    update_values: dict = {
        "status": "NO_SHOW",
        "updated_at": now,
    }
    if booking.user_id is None:
        update_values["guest_cccd_encrypted"] = None
        update_values["guest_phone"] = None

    result = db.execute(
        update(Booking)
        .where(
            Booking.id == booking_id,
            Booking.status.in_(("APPROVED", "CONFIRMED")),
        )
        .values(**update_values)
    )
    if result.rowcount == 0:
        db.rollback()
        raise AppError(
            409,
            "BOOKING_INVALID_TRANSITION",
            "Đơn đặt phòng đã thay đổi trạng thái, không thể đánh dấu NO_SHOW",
        )

    db.commit()
    return load_booking(db, booking_id)

def check_out_booking(db: Session, booking_id: int) -> Booking:
    with resource_lock(db, "booking_checkout", booking_id):
        booking = db.get(Booking, booking_id)
        if booking is None:
            raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy đơn đặt phòng")

        now = now_local()
        update_values: dict = {
            "status": "CHECKED_OUT",
            "checked_out_at": now,
            "updated_at": now,
        }

        if booking.user_id is None:
            update_values["guest_cccd_encrypted"] = None
            update_values["guest_phone"] = None

        result = db.execute(
            update(Booking)
            .where(
                Booking.id == booking_id,
                Booking.status == "CHECKED_IN",
            )
            .values(**update_values)
        )
        if result.rowcount == 0:
            db.rollback()
            raise AppError(
                409,
                "BOOKING_INVALID_TRANSITION",
                "Đơn đặt phòng không ở trạng thái CHECKED_IN hoặc đã được trả phòng trước đó",
            )

        if booking.user_id is not None:
            user_stmt = select(User).where(User.id == booking.user_id)
            if not IS_SQLITE:
                user_stmt = user_stmt.with_for_update()
            user = db.scalar(user_stmt)

            if user is not None:
                new_completed = user.completed_stays_count + 1
                new_tier = user.member_tier
                new_tier_counter = user.tier_stays_counter
                new_vip_rewards = user.vip_reward_count

                if user.member_tier == "SILVER":
                    new_tier_counter += 1
                    if new_tier_counter >= 5:
                        new_tier = "VIP"
                        new_tier_counter = 0
                elif user.member_tier == "VIP":
                    new_tier_counter += 1
                    if new_tier_counter % 5 == 0:
                        new_vip_rewards += 1

                db.execute(
                    update(User)
                    .where(User.id == user.id)
                    .values(
                        completed_stays_count=new_completed,
                        member_tier=new_tier,
                        tier_stays_counter=new_tier_counter,
                        vip_reward_count=new_vip_rewards,
                        updated_at=now,
                    )
                )

        db.commit()

    return load_booking(db, booking_id)
