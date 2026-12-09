from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.exceptions import AppError
from app.core.pagination import PaginationParams, build_meta, parse_sort
from app.models.amenity import Amenity
from app.models.booking import Booking
from app.models.room import Room, RoomAmenity
from app.models.room_type import RoomType
from app.models.shift_assignment import ShiftAssignment
from app.schemas.amenity import AmenityResponse
from app.schemas.room import RoomCreateRequest, RoomResponse, RoomUpdateRequest
from app.schemas.room_type import RoomTypeResponse


def to_room_response(room: Room, is_available: bool | None = None) -> RoomResponse:
    return RoomResponse(
        id=room.id,
        room_number=room.room_number,
        floor=room.floor,
        room_type_id=room.room_type_id,
        status=room.status,
        description=room.description,
        image_urls=room.image_urls or [],
        room_type=RoomTypeResponse.model_validate(room.room_type),
        amenities=[AmenityResponse.model_validate(a) for a in room.amenities],
        is_available=is_available,
        created_at=room.created_at,
    )


def query_rooms_base():
    return select(Room).options(
        joinedload(Room.room_type),
        selectinload(Room.amenity_links).joinedload(RoomAmenity.amenity),
    )


def get_room_detail(db: Session, room_id: int) -> Room:
    room = db.scalars(query_rooms_base().where(Room.id == room_id)).unique().first()
    if room is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy phòng")
    return room


def list_admin_rooms(
    db: Session,
    pagination: PaginationParams,
    room_type_id: int | None = None,
    status: str | None = None,
    floor: int | None = None,
    keyword: str | None = None,
    sort: str | None = None,
) -> dict:
    stmt = select(Room).join(RoomType, Room.room_type_id == RoomType.id)
    if room_type_id is not None:
        stmt = stmt.where(Room.room_type_id == room_type_id)
    if status:
        stmt = stmt.where(Room.status == status)
    if floor is not None:
        stmt = stmt.where(Room.floor == floor)
    if keyword:
        kw = f"%{keyword.strip()}%"
        stmt = stmt.where(
            or_(
                Room.room_number.ilike(kw),
                Room.description.ilike(kw),
                RoomType.name.ilike(kw),
            )
        )

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    order_col = parse_sort(
        sort,
        {
            "id": Room.id,
            "roomNumber": Room.room_number,
            "floor": Room.floor,
            "basePrice": RoomType.base_price,
            "status": Room.status,
            "createdAt": Room.created_at,
        },
        Room.room_number.asc(),
    )
    room_ids = db.scalars(
        stmt.with_only_columns(Room.id)
        .order_by(order_col)
        .offset(pagination.offset)
        .limit(pagination.size)
    ).all()

    if not room_ids:
        return {"data": [], "meta": build_meta(pagination.page, pagination.size, total)}

    rooms = db.scalars(query_rooms_base().where(Room.id.in_(room_ids))).unique().all()
    room_map = {r.id: r for r in rooms}
    ordered_rooms = [room_map[rid] for rid in room_ids if rid in room_map]

    return {
        "data": [to_room_response(r) for r in ordered_rooms],
        "meta": build_meta(pagination.page, pagination.size, total),
    }


def create_room(db: Session, payload: RoomCreateRequest) -> Room:
    rt = db.get(RoomType, payload.room_type_id)
    if rt is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy loại phòng")

    dup = db.scalar(
        select(Room.id).where(func.lower(Room.room_number) == payload.room_number.strip().lower())
    )
    if dup is not None:
        raise AppError(409, "RESOURCE_IN_USE", "Số phòng đã tồn tại")

    amenity_ids = list(dict.fromkeys(payload.amenity_ids))
    if amenity_ids:
        found_count = db.scalar(select(func.count(Amenity.id)).where(Amenity.id.in_(amenity_ids)))
        if found_count != len(amenity_ids):
            raise AppError(404, "RESOURCE_NOT_FOUND", "Một hoặc nhiều tiện nghi không tồn tại")

    room = Room(
        room_number=payload.room_number.strip(),
        floor=payload.floor,
        room_type_id=payload.room_type_id,
        status=payload.status,
        description=payload.description,
        image_urls=payload.image_urls or [],
    )
    db.add(room)
    db.flush()

    for aid in amenity_ids:
        db.add(RoomAmenity(room_id=room.id, amenity_id=aid))

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "RESOURCE_IN_USE", "Số phòng đã tồn tại")

    return get_room_detail(db, room.id)


def update_room(db: Session, room_id: int, payload: RoomUpdateRequest) -> Room:
    room = db.get(Room, room_id)
    if room is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy phòng")

    if payload.room_number is not None:
        dup = db.scalar(
            select(Room.id).where(
                func.lower(Room.room_number) == payload.room_number.strip().lower(),
                Room.id != room_id,
            )
        )
        if dup is not None:
            raise AppError(409, "RESOURCE_IN_USE", "Số phòng đã tồn tại")
        room.room_number = payload.room_number.strip()

    if payload.room_type_id is not None:
        if db.get(RoomType, payload.room_type_id) is None:
            raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy loại phòng")
        room.room_type_id = payload.room_type_id

    if payload.floor is not None:
        room.floor = payload.floor
    if payload.status is not None:
        room.status = payload.status
    if payload.description is not None:
        room.description = payload.description
    if payload.image_urls is not None:
        room.image_urls = payload.image_urls

    if payload.amenity_ids is not None:
        amenity_ids = list(dict.fromkeys(payload.amenity_ids))
        if amenity_ids:
            found_count = db.scalar(
                select(func.count(Amenity.id)).where(Amenity.id.in_(amenity_ids))
            )
            if found_count != len(amenity_ids):
                raise AppError(404, "RESOURCE_NOT_FOUND", "Một hoặc nhiều tiện nghi không tồn tại")
        db.query(RoomAmenity).filter(RoomAmenity.room_id == room_id).delete()
        for aid in amenity_ids:
            db.add(RoomAmenity(room_id=room_id, amenity_id=aid))

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "RESOURCE_IN_USE", "Số phòng đã tồn tại")

    return get_room_detail(db, room_id)


def delete_room(db: Session, room_id: int) -> None:
    room = db.get(Room, room_id)
    if room is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy phòng")

    has_booking = db.scalar(select(func.count(Booking.id)).where(Booking.room_id == room_id))
    if has_booking and has_booking > 0:
        raise AppError(
            409,
            "RESOURCE_IN_USE",
            "Phòng đã từng có đơn đặt phòng nên không thể xóa cứng; hãy chuyển trạng thái sang MAINTENANCE",
        )

    has_shift = db.scalar(
        select(func.count(ShiftAssignment.id)).where(ShiftAssignment.room_id == room_id)
    )
    if has_shift and has_shift > 0:
        raise AppError(
            409,
            "RESOURCE_IN_USE",
            "Phòng đã có lịch phân ca nên không thể xóa cứng; hãy chuyển trạng thái sang MAINTENANCE",
        )

    db.delete(room)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "RESOURCE_IN_USE", "Phòng đang có dữ liệu ràng buộc, không thể xóa")
