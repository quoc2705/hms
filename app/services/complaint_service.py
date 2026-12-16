from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import AppError
from app.core.pagination import PaginationParams, build_meta, parse_sort
from app.core.security import verify_cccd_hash
from app.core.time_utils import now_local
from app.models.booking import Booking
from app.models.complaint import Complaint
from app.models.shift_assignment import ShiftAssignment
from app.models.user import User
from app.schemas.complaint import (
    AdminResolveComplaintRequest,
    ComplaintCreateRequest,
    ComplaintResponse,
    OnDutyStaffItem,
    OnDutyStaffLookupRequest,
)

COMPLAINT_WINDOW_HOURS = 48
CLOSED_COMPLAINT_STATUSES = ("RESOLVED", "REJECTED")


def _verify_booking_for_complaint(
    db: Session,
    *,
    booking_code: str,
    cccd: str | None,
    current_user: User | None,
) -> Booking:
    """
    QT5 + K4:
    - Finds booking by booking_code (404 if not found).
    - If authenticated USER JWT: ignores cccd and checks booking.user_id == current_user.id.
    - If Guest (unauthenticated): verifies cccd via HMAC-SHA256 against guest_cccd_hash (or user.cccd_hash).
    - Checks booking status is CHECKED_IN or CHECKED_OUT within <= 48 hours.
    """
    booking = db.scalars(
        select(Booking)
        .options(joinedload(Booking.room), joinedload(Booking.user))
        .where(Booking.booking_code == booking_code)
    ).first()
    if booking is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy đơn đặt phòng")

    if current_user is not None and current_user.role == "USER":
        if booking.user_id != current_user.id:
            raise AppError(
                400,
                "COMPLAINT_NOT_ELIGIBLE",
                "Đơn đặt phòng không thuộc tài khoản của bạn",
            )
    else:
        if not cccd:
            raise AppError(
                400,
                "COMPLAINT_NOT_ELIGIBLE",
                "Khách vãng lai bắt buộc nhập số CCCD 12 chữ số để xác thực đơn",
            )
        stored_hash = (
            booking.guest_cccd_hash
            if booking.user_id is None
            else (booking.user.cccd_hash if booking.user else None)
        )
        if not verify_cccd_hash(cccd, stored_hash):
            raise AppError(
                400,
                "COMPLAINT_NOT_ELIGIBLE",
                "Mã đơn hoặc số CCCD không khớp với đơn đặt phòng",
            )

    if booking.status == "CHECKED_IN":
        return booking

    if booking.status == "CHECKED_OUT":
        if booking.checked_out_at is None:
            raise AppError(400, "COMPLAINT_NOT_ELIGIBLE", "Đơn chưa có thời điểm check-out hợp lệ")
        now = now_local()
        co_at = booking.checked_out_at
        if co_at.tzinfo is None:
            co_at = co_at.replace(tzinfo=now.tzinfo)
        else:
            co_at = co_at.astimezone(now.tzinfo)
        if now - co_at > timedelta(hours=COMPLAINT_WINDOW_HOURS):
            raise AppError(
                400,
                "COMPLAINT_NOT_ELIGIBLE",
                "Đã quá thời hạn 48 giờ sau khi check-out để gửi khiếu nại",
            )
        return booking

    raise AppError(
        400,
        "COMPLAINT_NOT_ELIGIBLE",
        f"Chỉ được khiếu nại đơn đang CHECKED_IN hoặc đã CHECKED_OUT trong vòng 48h (hiện tại: {booking.status})",
    )


def _on_duty_shifts_query(booking: Booking, target_type: str):
    duty_role = "RECEPTIONIST" if target_type == "RECEPTIONIST" else "ROOM_STAFF"
    stmt = (
        select(ShiftAssignment)
        .options(joinedload(ShiftAssignment.staff))
        .where(
            ShiftAssignment.duty_role == duty_role,
            ShiftAssignment.work_date >= booking.check_in,
            ShiftAssignment.work_date <= booking.check_out,
        )
    )
    if target_type == "STAFF":
        stmt = stmt.where(ShiftAssignment.room_id == booking.room_id)
    return stmt


def list_on_duty_staff(
    db: Session,
    payload: OnDutyStaffLookupRequest,
    current_user: User | None,
) -> dict:
    """API-008 (G08, K4): Return staff/receptionists on duty during booking [check_in, check_out]."""
    booking = _verify_booking_for_complaint(
        db,
        booking_code=payload.booking_code,
        cccd=payload.cccd,
        current_user=current_user,
    )
    shifts = db.scalars(
        _on_duty_shifts_query(booking, payload.target_type).order_by(
            ShiftAssignment.work_date.asc(),
            ShiftAssignment.shift_type.asc(),
            ShiftAssignment.staff_id.asc(),
        )
    ).all()

    items = [
        OnDutyStaffItem(
            id=s.staff_id,
            full_name=s.staff.full_name if s.staff else f"Staff #{s.staff_id}",
            avatar_url=s.staff.avatar_url if s.staff else None,
            shift_type=s.shift_type,
            work_date=s.work_date,
            duty_role=s.duty_role,
        )
        for s in shifts
    ]
    return {"data": items}


def complaint_query():
    return select(Complaint).options(
        joinedload(Complaint.booking).joinedload(Booking.room),
        joinedload(Complaint.booking).joinedload(Booking.user),
        joinedload(Complaint.target_staff),
    )


def load_complaint(db: Session, complaint_id: int) -> Complaint:
    c = db.scalars(complaint_query().where(Complaint.id == complaint_id)).first()
    if c is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy phiếu khiếu nại")
    return c


def to_complaint_response(c: Complaint) -> ComplaintResponse:
    booking = c.booking
    customer_name = None
    if booking is not None:
        customer_name = booking.user.full_name if booking.user else booking.guest_name
    return ComplaintResponse(
        id=c.id,
        booking_id=c.booking_id,
        booking_code=booking.booking_code if booking else None,
        room_id=booking.room_id if booking else None,
        room_number=booking.room.room_number if booking and booking.room else None,
        customer_name=customer_name,
        target_type=c.target_type,
        target_staff_id=c.target_staff_id,
        target_staff_name=c.target_staff.full_name if c.target_staff else None,
        target_staff_avatar_url=c.target_staff.avatar_url if c.target_staff else None,
        reason=c.reason,
        status=c.status,
        admin_response=c.admin_response,
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


def create_complaint(
    db: Session,
    payload: ComplaintCreateRequest,
    current_user: User | None,
) -> Complaint:
    """API-009 (G08, U08, QT5): Submit complaint verified against booking & on-duty shifts."""
    booking = _verify_booking_for_complaint(
        db,
        booking_code=payload.booking_code,
        cccd=payload.cccd,
        current_user=current_user,
    )

    if payload.target_type in ("RECEPTIONIST", "STAFF"):
        on_duty = db.scalar(
            _on_duty_shifts_query(booking, payload.target_type)
            .where(ShiftAssignment.staff_id == payload.target_staff_id)
            .with_only_columns(ShiftAssignment.id)
            .limit(1)
        )
        if on_duty is None:
            raise AppError(
                400,
                "COMPLAINT_NOT_ELIGIBLE",
                "Nhân sự được chọn không có ca trực phù hợp trong khoảng lưu trú của đơn",
            )

    complaint = Complaint(
        booking_id=booking.id,
        target_type=payload.target_type,
        target_staff_id=payload.target_staff_id,
        reason=payload.reason,
        status="OPEN",
    )
    db.add(complaint)
    db.commit()
    return load_complaint(db, complaint.id)


def list_my_complaints(
    db: Session,
    *,
    user: User,
    pagination: PaginationParams,
    status: str | None = None,
    sort: str | None = None,
) -> dict:
    """API-017 (U09): Logged-in user lists their own complaints with admin responses."""
    stmt = complaint_query().join(Booking, Complaint.booking_id == Booking.id).where(Booking.user_id == user.id)
    count_stmt = (
        select(func.count(Complaint.id))
        .join(Booking, Complaint.booking_id == Booking.id)
        .where(Booking.user_id == user.id)
    )
    if status:
        stmt = stmt.where(Complaint.status == status)
        count_stmt = count_stmt.where(Complaint.status == status)

    total = db.scalar(count_stmt) or 0
    order_col = parse_sort(
        sort,
        {
            "id": Complaint.id,
            "status": Complaint.status,
            "createdAt": Complaint.created_at,
        },
        Complaint.created_at.desc(),
    )
    items = db.scalars(
        stmt.order_by(order_col, Complaint.id.desc())
        .offset(pagination.offset)
        .limit(pagination.size)
    ).all()
    return {
        "data": [to_complaint_response(c) for c in items],
        "meta": build_meta(pagination.page, pagination.size, total),
    }


def admin_list_complaints(
    db: Session,
    *,
    pagination: PaginationParams,
    target_type: str | None = None,
    status: str | None = None,
    room_id: int | None = None,
    sort: str | None = None,
) -> dict:
    """API-036 (A10): Admin lists and filters all complaints."""
    stmt = complaint_query()
    count_stmt = select(func.count(Complaint.id))

    if room_id is not None:
        stmt = stmt.join(Booking, Complaint.booking_id == Booking.id).where(Booking.room_id == room_id)
        count_stmt = count_stmt.join(Booking, Complaint.booking_id == Booking.id).where(
            Booking.room_id == room_id
        )
    if target_type:
        stmt = stmt.where(Complaint.target_type == target_type)
        count_stmt = count_stmt.where(Complaint.target_type == target_type)
    if status:
        stmt = stmt.where(Complaint.status == status)
        count_stmt = count_stmt.where(Complaint.status == status)

    total = db.scalar(count_stmt) or 0
    order_col = parse_sort(
        sort,
        {
            "id": Complaint.id,
            "status": Complaint.status,
            "targetType": Complaint.target_type,
            "createdAt": Complaint.created_at,
        },
        Complaint.created_at.desc(),
    )
    items = db.scalars(
        stmt.order_by(order_col, Complaint.id.desc())
        .offset(pagination.offset)
        .limit(pagination.size)
    ).all()
    return {
        "data": [to_complaint_response(c) for c in items],
        "meta": build_meta(pagination.page, pagination.size, total),
    }


def admin_resolve_complaint(
    db: Session,
    complaint_id: int,
    payload: AdminResolveComplaintRequest,
) -> Complaint:
    """API-037 (A10): Admin updates complaint status (OPEN/IN_PROGRESS -> IN_PROGRESS/RESOLVED/REJECTED)."""
    existing = db.get(Complaint, complaint_id)
    if existing is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy phiếu khiếu nại")

    if existing.status in CLOSED_COMPLAINT_STATUSES:
        raise AppError(
            409,
            "COMPLAINT_INVALID_TRANSITION",
            f"Phiếu khiếu nại đã đóng ({existing.status}), không thể chuyển tiếp",
        )

    now = now_local()
    values: dict = {"status": payload.status, "updated_at": now}
    if payload.admin_response is not None:
        values["admin_response"] = payload.admin_response

    res = db.execute(
        update(Complaint)
        .where(
            Complaint.id == complaint_id,
            Complaint.status.notin_(CLOSED_COMPLAINT_STATUSES),
        )
        .values(**values)
    )
    if res.rowcount == 0:
        db.rollback()
        raise AppError(
            409,
            "COMPLAINT_INVALID_TRANSITION",
            "Phiếu khiếu nại đã được xử lý đóng trước đó",
        )

    db.commit()
    return load_complaint(db, complaint_id)
