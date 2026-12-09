from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.database import IS_SQLITE
from app.core.exceptions import AppError
from app.core.locking import resource_lock
from app.models.room import Room
from app.models.room_type import RoomType
from app.models.shift_assignment import ShiftAssignment
from app.models.user import User
from app.schemas.shift import ShiftAssignRequest, ShiftAssignmentResponse
from app.core.pagination import PaginationParams, build_meta

from datetime import date

def to_shift_response(shift: ShiftAssignment) -> ShiftAssignmentResponse:
    return ShiftAssignmentResponse(
        id=shift.id,
        room_id=shift.room_id,
        room_number=shift.room.room_number if shift.room else None,
        staff_id=shift.staff_id,
        staff_full_name=shift.staff.full_name if shift.staff else None,
        staff_avatar_url=shift.staff.avatar_url if shift.staff else None,
        duty_role=shift.duty_role,
        work_date=shift.work_date,
        shift_type=shift.shift_type,
        created_at=shift.created_at,
    )


def create_shift_assignment(db: Session, payload: ShiftAssignRequest) -> ShiftAssignment:
    staff = db.get(User, payload.staff_id)
    if staff is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy nhân viên")
    if staff.role != "STAFF":
        raise AppError(400, "SHIFT_TARGET_NOT_STAFF", "Nhân sự được phân ca phải có vai trò STAFF")
    if staff.status == "LOCKED":
        raise AppError(400, "VALIDATION_ERROR", "Tài khoản nhân viên đang bị khóa")

    if payload.room_id is None:
        duty_role = "RECEPTIONIST"
        lock_name = "receptionist_shift"
        lock_id = payload.staff_id
    else:
        duty_role = "ROOM_STAFF"
        lock_name = "room_shift"
        lock_id = payload.room_id

    with resource_lock(db, lock_name, lock_id):
        room: Room | None = None

        if duty_role == "ROOM_STAFF":
            room_stmt = select(Room).where(Room.id == payload.room_id)
            if not IS_SQLITE:
                room_stmt = room_stmt.with_for_update()

            room = db.scalar(room_stmt)
            if room is None:
                raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy phòng")

        dup_stmt = select(ShiftAssignment.id).where(
            ShiftAssignment.staff_id == payload.staff_id,
            ShiftAssignment.work_date == payload.work_date,
            ShiftAssignment.shift_type == payload.shift_type,
        )
        if payload.room_id is None:
            dup_stmt = dup_stmt.where(ShiftAssignment.room_id.is_(None))
        else:
            dup_stmt = dup_stmt.where(ShiftAssignment.room_id == payload.room_id)

        if db.scalar(dup_stmt) is not None:
            raise AppError(409, "SHIFT_DUPLICATE", "Nhân viên đã được phân ca trùng lịch này")

        if duty_role == "ROOM_STAFF" and room is not None:
            room_type = db.get(RoomType, room.room_type_id)
            max_staff = room_type.required_staff_count

            assigned_count = (
                db.scalar(
                    select(func.count(ShiftAssignment.id)).where(
                        ShiftAssignment.room_id == room.id,
                        ShiftAssignment.work_date == payload.work_date,
                        ShiftAssignment.shift_type == payload.shift_type,
                        ShiftAssignment.duty_role == "ROOM_STAFF",
                    )
                )
                or 0
            )
            if assigned_count >= max_staff:
                raise AppError(
                    409,
                    "SHIFT_CAPACITY_EXCEEDED",
                    f"Phòng {room.room_number} đã đủ định mức {max_staff} nhân viên trong ca",
                )

        shift = ShiftAssignment(
            room_id=payload.room_id,
            staff_id=payload.staff_id,
            duty_role=duty_role,
            work_date=payload.work_date,
            shift_type=payload.shift_type,
        )
        db.add(shift)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise AppError(
                409, "SHIFT_DUPLICATE", "Nhân viên đã được phân ca trùng lịch này"
            ) from exc

    refreshed = db.scalars(
        select(ShiftAssignment)
        .options(joinedload(ShiftAssignment.room), joinedload(ShiftAssignment.staff))
        .where(ShiftAssignment.id == shift.id)
    ).first()
    if refreshed is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy phân ca vừa tạo")
    return refreshed

def list_admin_shifts(
    db: Session,
    pagination: PaginationParams,
    work_date: date | None = None,
    shift_type: str | None = None,
    room_id: int | None = None,
    staff_id: int | None = None,
) -> dict:
    stmt = select(ShiftAssignment)
    if work_date is not None:
        stmt = stmt.where(ShiftAssignment.work_date == work_date)
    if shift_type is not None:
        stmt = stmt.where(ShiftAssignment.shift_type == shift_type)
    if room_id is not None:
        stmt = stmt.where(ShiftAssignment.room_id == room_id)
    if staff_id is not None:
        stmt = stmt.where(ShiftAssignment.staff_id == staff_id)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    items = db.scalars(
        stmt.options(joinedload(ShiftAssignment.room), joinedload(ShiftAssignment.staff))
        .order_by(
            ShiftAssignment.work_date.desc(),
            ShiftAssignment.shift_type.asc(),
            ShiftAssignment.id.asc(),
        )
        .offset(pagination.offset)
        .limit(pagination.size)
    ).all()

    return {
        "data": [to_shift_response(item) for item in items],
        "meta": build_meta(pagination.page, pagination.size, total),
    }


def list_staff_my_shifts(
    db: Session,
    staff_user: User,
    pagination: PaginationParams,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict:
    if from_date is not None and to_date is not None and to_date < from_date:
        raise AppError(400, "VALIDATION_ERROR", "toDate phải lớn hơn hoặc bằng fromDate")

    stmt = select(ShiftAssignment).where(ShiftAssignment.staff_id == staff_user.id)
    if from_date is not None:
        stmt = stmt.where(ShiftAssignment.work_date >= from_date)
    if to_date is not None:
        stmt = stmt.where(ShiftAssignment.work_date <= to_date)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.options(joinedload(ShiftAssignment.room), joinedload(ShiftAssignment.staff))
        .order_by(
            ShiftAssignment.work_date.asc(),
            ShiftAssignment.shift_type.asc(),
            ShiftAssignment.id.asc(),
        )
        .offset(pagination.offset)
        .limit(pagination.size)
    ).all()

    return {
        "data": [to_shift_response(item) for item in items],
        "meta": build_meta(pagination.page, pagination.size, total),
    }
