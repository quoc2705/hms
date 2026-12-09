from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.pagination import PaginationParams, build_meta, parse_sort
from app.core.time_utils import today_local
from app.models.booking import Booking
from app.models.room import Room, RoomAmenity
from app.models.room_type import RoomType
from app.schemas.room import DateRangeItem, RoomAvailabilityResponse
from app.services.room_admin_service import get_room_detail, query_rooms_base, to_room_response

HOLDING_STATUSES = ("APPROVED", "CONFIRMED", "CHECKED_IN")


def validate_booking_dates(check_in: date, check_out: date) -> int:
    """QT2: checkIn >= today_local(), checkOut > checkIn, nights in [1, 30]."""
    today = today_local()
    if check_in < today:
        raise AppError(400, "BOOKING_DATE_INVALID", "Ngày nhận phòng không được ở trong quá khứ")
    nights = (check_out - check_in).days
    if nights < 1 or nights > 30:
        raise AppError(
            400,
            "BOOKING_DATE_INVALID",
            "Ngày trả phòng phải sau ngày nhận phòng và số đêm từ 1 đến 30",
        )
    return nights


def list_public_rooms(
    db: Session,
    pagination: PaginationParams,
    room_type_id: int | None = None,
    amenity_ids: list[int] | None = None,
    check_in: date | None = None,
    check_out: date | None = None,
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
    sort: str | None = None,
) -> dict:
    if (check_in is not None) ^ (check_out is not None):
        raise AppError(400, "BOOKING_DATE_INVALID", "Cần truyền đồng thời checkIn và checkOut")

    booked_room_ids: set[int] = set()
    if check_in is not None and check_out is not None:
        validate_booking_dates(check_in, check_out)
        booked_room_ids = set(
            db.scalars(
                select(Booking.room_id).where(
                    Booking.status.in_(HOLDING_STATUSES),
                    Booking.check_in < check_out,
                    Booking.check_out > check_in,
                )
            ).all()
        )

    stmt = (
        select(Room)
        .join(RoomType, Room.room_type_id == RoomType.id)
        .where(Room.status == "AVAILABLE")
    )

    if room_type_id is not None:
        stmt = stmt.where(Room.room_type_id == room_type_id)
    if min_price is not None:
        stmt = stmt.where(RoomType.base_price >= min_price)
    if max_price is not None:
        stmt = stmt.where(RoomType.base_price <= max_price)
    if amenity_ids:
        for aid in list(dict.fromkeys(amenity_ids)):
            stmt = stmt.where(
                Room.id.in_(select(RoomAmenity.room_id).where(RoomAmenity.amenity_id == aid))
            )
    if check_in is not None and check_out is not None and booked_room_ids:
        stmt = stmt.where(Room.id.notin_(booked_room_ids))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    order_col = parse_sort(
        sort,
        {
            "id": Room.id,
            "roomNumber": Room.room_number,
            "floor": Room.floor,
            "basePrice": RoomType.base_price,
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
        "data": [
            to_room_response(
                r,
                is_available=(r.id not in booked_room_ids) if check_in else True,
            )
            for r in ordered_rooms
        ],
        "meta": build_meta(pagination.page, pagination.size, total),
    }


def check_room_availability(
    db: Session,
    room_id: int,
    check_in: date,
    check_out: date,
) -> RoomAvailabilityResponse:
    validate_booking_dates(check_in, check_out)
    room = db.get(Room, room_id)
    if room is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Không tìm thấy phòng")

    conflicts = db.scalars(
        select(Booking)
        .where(
            Booking.room_id == room_id,
            Booking.status.in_(HOLDING_STATUSES),
            Booking.check_in < check_out,
            Booking.check_out > check_in,
        )
        .order_by(Booking.check_in.asc())
    ).all()

    available = room.status == "AVAILABLE" and len(conflicts) == 0
    return RoomAvailabilityResponse(
        room_id=room_id,
        available=available,
        conflicting_ranges=[
            DateRangeItem(check_in=b.check_in, check_out=b.check_out, status=b.status)
            for b in conflicts
        ],
    )


__all__ = [
    "HOLDING_STATUSES",
    "validate_booking_dates",
    "list_public_rooms",
    "get_room_detail",
    "check_room_availability",
]
