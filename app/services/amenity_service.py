from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.pagination import PaginationParams, build_meta
from app.models.amenity import Amenity
from app.models.room import RoomAmenity
from app.schemas.amenity import AmenityCreateRequest, AmenityResponse


def list_amenities(
    db: Session,
    pagination: PaginationParams,
    keyword: str | None = None,
) -> dict:
    stmt = select(Amenity)
    if keyword:
        kw = f"%{keyword.strip()}%"
        stmt = stmt.where(or_(Amenity.name.ilike(kw), Amenity.description.ilike(kw)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.order_by(Amenity.name.asc()).offset(pagination.offset).limit(pagination.size)
    ).all()
    return {
        "data": [AmenityResponse.model_validate(a) for a in items],
        "meta": build_meta(pagination.page, pagination.size, total),
    }


def create_amenity(db: Session, payload: AmenityCreateRequest) -> Amenity:
    exists = db.scalar(
        select(Amenity.id).where(func.lower(Amenity.name) == payload.name.strip().lower())
    )
    if exists is not None:
        raise AppError(409, "RESOURCE_IN_USE", "Tên tiện nghi đã tồn tại")

    amenity = Amenity(
        name=payload.name.strip(),
        icon=payload.icon,
        description=payload.description,
    )
    db.add(amenity)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "RESOURCE_IN_USE", "Tên tiện nghi đã tồn tại")
    db.refresh(amenity)
    return amenity


def delete_amenity(db: Session, amenity_id: int) -> None:
    amenity = db.get(Amenity, amenity_id)
    if amenity is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy tiện nghi")

    linked_count = db.scalar(
        select(func.count()).select_from(RoomAmenity).where(RoomAmenity.amenity_id == amenity_id)
    )
    if linked_count and linked_count > 0:
        raise AppError(409, "RESOURCE_IN_USE", "Không thể xóa tiện nghi đang được gán cho phòng")

    db.delete(amenity)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "RESOURCE_IN_USE", "Không thể xóa tiện nghi đang được gán cho phòng")
