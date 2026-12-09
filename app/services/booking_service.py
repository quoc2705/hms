from datetime import date
from decimal import Decimal
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import AppError
from app.core.locking import resource_lock
from app.core.pagination import PaginationParams, build_meta, parse_sort
from app.core.security import encrypt_cccd, hash_cccd, verify_cccd_hash
from app.core.time_utils import now_local, today_local
from app.models.booking import Booking
from app.models.room import Room
from app.models.user import User
from app.models.wallet_transaction import WalletTransaction
from app.schemas.booking import (
    BookingResponse,
    GuestBookingCreateRequest,
    GuestCancelBookingRequest,
    UserBookingCreateRequest,
    UserCancelBookingRequest,
)
from app.services.room_service import HOLDING_STATUSES, validate_booking_dates
from app.services.wallet_service import generate_tx_code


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


# ---- G06: Guest Booking ----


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


# ---- U05: Member Booking ----

TIER_DISCOUNTS = {"STANDARD": 0, "SILVER": 10, "VIP": 20}
VIP_REWARD_DISCOUNT_NORMAL_ROOM = 100
VIP_REWARD_DISCOUNT_VIP_ROOM = 50


def _calc_price(unit_price: Decimal, nights: int, discount_percent: int) -> Decimal:
    return (
        unit_price * Decimal(nights) * Decimal(100 - discount_percent) / Decimal(100)
    ).quantize(Decimal("0.01"))


def create_user_booking(db: Session, user: User, payload: UserBookingCreateRequest) -> Booking:
    """API-014 (U05, QT1-QT3): Member booking with tier discount or VIP reward and atomic wallet deduction.

    - KYC: user must have phone + CCCD (400 USER_KYC_INCOMPLETE).
    - useVipReward=true requires paymentSource=WALLET (400 VIP_REWARD_REQUIRES_WALLET), consumes 1 reward via
      UPDATE ... WHERE member_tier='VIP' AND vip_reward_count > 0 (400 VIP_REWARD_NOT_AVAILABLE):
      100% off normal room (required_staff_count=1), 50% off VIP room (required_staff_count=2).
    - Otherwise tier discount STANDARD 0% / SILVER 10% / VIP 20%.
    - WALLET: UPDATE ... WHERE wallet_balance >= amount (400 WALLET_INSUFFICIENT_BALANCE) -> CONFIRMED,
      plus BOOKING_PAYMENT transaction when amount > 0. PAY_AT_HOTEL -> PENDING.
    - Overlap (QT1) and PostgreSQL ExclusionViolation -> 409 BOOKING_ROOM_CONFLICT; all in one transaction.
    """
    user_id = user.id
    user_tier = user.member_tier
    if not user.phone or not user.cccd_encrypted:
        raise AppError(
            400,
            "USER_KYC_INCOMPLETE",
            "Tài khoản cần cập nhật đầy đủ SĐT và CCCD trong hồ sơ trước khi đặt phòng",
        )

    if payload.use_vip_reward and payload.payment_source != "WALLET":
        raise AppError(
            400,
            "VIP_REWARD_REQUIRES_WALLET",
            "Dùng lượt ưu đãi VIP bắt buộc chọn hình thức thanh toán bằng ví (WALLET)",
        )

    nights = validate_booking_dates(payload.check_in, payload.check_out)

    with resource_lock(db, "user", user_id), resource_lock(db, "room", payload.room_id):
        room = lock_room(db, payload.room_id)
        if room.status != "AVAILABLE":
            raise AppError(409, "BOOKING_ROOM_CONFLICT", "Phòng hiện đang bảo trì, không thể đặt")

        assert_no_overlap(db, room.id, payload.check_in, payload.check_out)

        unit_price = room.room_type.base_price
        is_vip_room = room.room_type.required_staff_count == 2

        if payload.use_vip_reward:
            discount_percent = (
                VIP_REWARD_DISCOUNT_VIP_ROOM if is_vip_room else VIP_REWARD_DISCOUNT_NORMAL_ROOM
            )
        else:
            discount_percent = TIER_DISCOUNTS.get(user_tier, 0)
        final_price = _calc_price(unit_price, nights, discount_percent)

        if payload.use_vip_reward:
            res_vip = db.execute(
                update(User)
                .where(
                    User.id == user_id,
                    User.member_tier == "VIP",
                    User.vip_reward_count > 0,
                )
                .values(vip_reward_count=User.vip_reward_count - 1)
            )
            if res_vip.rowcount == 0:
                db.rollback()
                raise AppError(400, "VIP_REWARD_NOT_AVAILABLE", "Không còn lượt ưu đãi VIP khả dụng")

        is_wallet = payload.payment_source == "WALLET"
        now = now_local()
        if is_wallet and final_price > Decimal("0.00"):
            res_wallet = db.execute(
                update(User)
                .where(User.id == user_id, User.wallet_balance >= final_price)
                .values(wallet_balance=User.wallet_balance - final_price)
            )
            if res_wallet.rowcount == 0:
                db.rollback()
                raise AppError(400, "WALLET_INSUFFICIENT_BALANCE", "Số dư ví không đủ để thanh toán")

        booking = Booking(
            booking_code=generate_booking_code(),
            user_id=user_id,
            room_id=room.id,
            note=payload.note,
            check_in=payload.check_in,
            check_out=payload.check_out,
            unit_price=unit_price,
            discount_percent=discount_percent,
            is_vip_reward_applied=payload.use_vip_reward,
            final_price=final_price,
            payment_source=payload.payment_source,
            paid_amount=final_price if is_wallet else Decimal("0.00"),
            paid_at=now if is_wallet else None,
            status="CONFIRMED" if is_wallet else "PENDING",
        )
        db.add(booking)
        try:
            db.flush()
            if is_wallet and final_price > Decimal("0.00"):
                db.add(
                    WalletTransaction(
                        tx_code=generate_tx_code("PAY"),
                        user_id=user_id,
                        booking_id=booking.id,
                        type="BOOKING_PAYMENT",
                        amount=final_price,
                        status="COMPLETED",
                        approved_at=now,
                    )
                )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if is_booking_overlap_integrity_error(exc):
                raise AppError(
                    409,
                    "BOOKING_ROOM_CONFLICT",
                    "Phòng đã có đơn đặt giữ chỗ trùng khoảng ngày",
                )
            raise AppError(409, "BOOKING_ROOM_CONFLICT", "Không thể tạo đơn do xung đột dữ liệu đặt phòng")
        booking_id = booking.id

    return load_booking(db, booking_id)


# ---- G07: Guest Cancel Booking ----


def cancel_guest_booking(
    db: Session,
    booking_code: str,
    payload: GuestCancelBookingRequest,
) -> Booking:
    """API-007 (G07, QT4, K1): Guest cancels PENDING/APPROVED booking before check_in and scrubs PII."""
    booking = db.scalar(
        select(Booking).where(
            Booking.booking_code == booking_code.strip(),
            Booking.user_id.is_(None),
        )
    )
    if booking is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy đơn đặt phòng của khách vãng lai")

    if not verify_cccd_hash(payload.guest_cccd, booking.guest_cccd_hash):
        raise AppError(403, "BOOKING_CCCD_MISMATCH", "Số CCCD không khớp với đơn đặt phòng")

    if booking.status not in ("PENDING", "APPROVED") or today_local() >= booking.check_in:
        raise AppError(
            409,
            "BOOKING_INVALID_TRANSITION",
            "Chỉ có thể hủy đơn ở trạng thái PENDING hoặc APPROVED trước ngày nhận phòng",
        )

    booking_id = booking.id
    with resource_lock(db, "booking", booking_id):
        res = db.execute(
            update(Booking)
            .where(Booking.id == booking_id, Booking.status.in_(("PENDING", "APPROVED")))
            .values(
                status="CANCELLED",
                cancel_reason=payload.cancel_reason,
                guest_cccd_encrypted=None,
                guest_phone=None,
                updated_at=now_local(),
            )
        )
        if res.rowcount == 0:
            db.rollback()
            raise AppError(409, "BOOKING_INVALID_TRANSITION", "Đơn đã thay đổi trạng thái trước đó")
        db.commit()

    return load_booking(db, booking_id)


# ---- U06: User Booking History & Detail ----


def list_my_bookings(
    db: Session,
    user: User,
    pagination: PaginationParams,
    status: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    sort: str | None = None,
) -> dict:
    """API-015 (U06): Paginated list of current user's bookings with eager loading."""
    stmt = select(Booking).where(Booking.user_id == user.id)
    if status:
        stmt = stmt.where(Booking.status == status)
    if from_date:
        stmt = stmt.where(Booking.check_in >= from_date)
    if to_date:
        stmt = stmt.where(Booking.check_out <= to_date)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    order_col = parse_sort(
        sort,
        {
            "id": Booking.id,
            "checkIn": Booking.check_in,
            "finalPrice": Booking.final_price,
            "createdAt": Booking.created_at,
        },
        Booking.created_at.desc(),
    )
    ids = db.scalars(
        stmt.with_only_columns(Booking.id)
        .order_by(order_col, Booking.id.desc())
        .offset(pagination.offset)
        .limit(pagination.size)
    ).all()
    if not ids:
        return {"data": [], "meta": build_meta(pagination.page, pagination.size, total)}

    items = db.scalars(booking_query().where(Booking.id.in_(ids))).all()
    imap = {b.id: b for b in items}
    ordered = [imap[i] for i in ids if i in imap]
    return {
        "data": [to_booking_response(b) for b in ordered],
        "meta": build_meta(pagination.page, pagination.size, total),
    }


def get_my_booking_detail(db: Session, user: User, booking_id: int) -> Booking:
    """API-046 (U06): Detail of a single booking owned by current user (blocks IDOR with 403)."""
    booking = load_booking(db, booking_id)
    if booking.user_id != user.id:
        raise AppError(403, "AUTH_FORBIDDEN", "Bạn không có quyền xem đơn đặt phòng này")
    return booking


# ---- U07: User Cancel Booking ----


def cancel_user_booking(
    db: Session,
    user: User,
    booking_id: int,
    payload: UserCancelBookingRequest,
) -> Booking:
    """API-016 (U07, QT4, QT3): Cancel user booking before check_in with atomic refund & VIP restore."""
    user_id = user.id
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy đơn đặt phòng")
    if booking.user_id != user_id:
        raise AppError(403, "AUTH_FORBIDDEN", "Bạn chỉ có thể hủy đơn đặt phòng của chính mình")

    if booking.status not in ("PENDING", "APPROVED", "CONFIRMED") or today_local() >= booking.check_in:
        raise AppError(
            409,
            "BOOKING_INVALID_TRANSITION",
            "Chỉ được hủy đơn PENDING/APPROVED/CONFIRMED trước ngày nhận phòng",
        )

    prev_status = booking.status
    paid_amount = booking.paid_amount
    vip_applied = booking.is_vip_reward_applied

    with resource_lock(db, "booking", booking_id):
        res = db.execute(
            update(Booking)
            .where(Booking.id == booking_id, Booking.status == prev_status)
            .values(
                status="CANCELLED",
                cancel_reason=payload.cancel_reason,
                updated_at=now_local(),
            )
        )
        if res.rowcount == 0:
            db.rollback()
            raise AppError(409, "BOOKING_INVALID_TRANSITION", "Đơn đã thay đổi trạng thái")

        if prev_status == "CONFIRMED":
            now = now_local()
            if paid_amount > Decimal("0.00"):
                db.execute(
                    update(User)
                    .where(User.id == user_id)
                    .values(wallet_balance=User.wallet_balance + paid_amount)
                )
                db.add(
                    WalletTransaction(
                        tx_code=generate_tx_code("REF"),
                        user_id=user_id,
                        booking_id=booking_id,
                        type="REFUND",
                        amount=paid_amount,
                        status="COMPLETED",
                        approved_at=now,
                    )
                )
            if vip_applied:
                db.execute(
                    update(User)
                    .where(User.id == user_id)
                    .values(vip_reward_count=User.vip_reward_count + 1)
                )

        db.commit()

    return load_booking(db, booking_id)
