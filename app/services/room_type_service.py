from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.pagination import PaginationParams, build_meta, parse_sort
from app.models.room import Room
from app.models.room_type import RoomType
from app.schemas.room_type import (
    RoomTypeCreateRequest,
    RoomTypeResponse,
    RoomTypeUpdateRequest,
)


def list_room_types(
    db: Session,
    pagination: PaginationParams,
    keyword: str | None = None,
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
    capacity: int | None = None,
    sort: str | None = None,
) -> dict:
    stmt = select(RoomType)
    if keyword:
        kw = f"%{keyword.strip()}%"
        stmt = stmt.where(or_(RoomType.name.ilike(kw), RoomType.description.ilike(kw)))
    if min_price is not None:
        stmt = stmt.where(RoomType.base_price >= min_price)
    if max_price is not None:
        stmt = stmt.where(RoomType.base_price <= max_price)
    if capacity is not None:
        stmt = stmt.where(RoomType.max_guests >= capacity)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    order_col = parse_sort(
        sort,
        {
            "id": RoomType.id,
            "name": RoomType.name,
            "basePrice": RoomType.base_price,
            "maxGuests": RoomType.max_guests,
            "createdAt": RoomType.created_at,
        },
        RoomType.base_price.asc(),
    )
    items = db.scalars(
        stmt.order_by(order_col).offset(pagination.offset).limit(pagination.size)
    ).all()
    return {
        "data": [RoomTypeResponse.model_validate(rt) for rt in items],
        "meta": build_meta(pagination.page, pagination.size, total),
    }


def create_room_type(db: Session, payload: RoomTypeCreateRequest) -> RoomType:
    exists = db.scalar(
        select(RoomType.id).where(func.lower(RoomType.name) == payload.name.strip().lower())
    )
    if exists is not None:
        raise AppError(409, "RESOURCE_IN_USE", "Tên loại phòng đã tồn tại")

    rt = RoomType(
        name=payload.name.strip(),
        description=payload.description,
        base_price=payload.base_price,
        max_guests=payload.max_guests,
        area_sqm=payload.area_sqm,
        required_staff_count=payload.required_staff_count,
    )
    db.add(rt)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "RESOURCE_IN_USE", "Tên loại phòng đã tồn tại")
    db.refresh(rt)
    return rt


def update_room_type(db: Session, room_type_id: int, payload: RoomTypeUpdateRequest) -> RoomType:
    rt = db.get(RoomType, room_type_id)
    if rt is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy loại phòng")

    if payload.name is not None:
        dup = db.scalar(
            select(RoomType.id).where(
                func.lower(RoomType.name) == payload.name.strip().lower(),
                RoomType.id != room_type_id,
            )
        )
        if dup is not None:
            raise AppError(409, "RESOURCE_IN_USE", "Tên loại phòng đã tồn tại")
        rt.name = payload.name.strip()

    if payload.description is not None:
        rt.description = payload.description
    if payload.base_price is not None:
        rt.base_price = payload.base_price
    if payload.max_guests is not None:
        rt.max_guests = payload.max_guests
    if payload.area_sqm is not None:
        rt.area_sqm = payload.area_sqm
    if payload.required_staff_count is not None:
        rt.required_staff_count = payload.required_staff_count

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "RESOURCE_IN_USE", "Tên loại phòng đã tồn tại")
    db.refresh(rt)
    return rt


def delete_room_type(db: Session, room_type_id: int) -> None:
    rt = db.get(RoomType, room_type_id)
    if rt is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy loại phòng")

    room_count = db.scalar(select(func.count(Room.id)).where(Room.room_type_id == room_type_id))
    if room_count and room_count > 0:
        raise AppError(409, "RESOURCE_IN_USE", "Không thể xóa loại phòng khi vẫn còn phòng trực thuộc")

    db.delete(rt)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "RESOURCE_IN_USE", "Không thể xóa loại phòng đang được sử dụng")
