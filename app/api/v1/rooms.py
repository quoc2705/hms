from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.exceptions import AppError
from app.core.pagination import PaginationParams
from app.schemas.room import RoomAvailabilityResponse, RoomListResponse, RoomResponse
from app.services import room_service
from app.services.room_admin_service import to_room_response

router = APIRouter(tags=["Rooms & Availability (G04, G05, U04)"])


def _parse_amenity_ids(raw_ids: list[str] | None) -> list[int] | None:
    if not raw_ids:
        return None
    parsed: list[int] = []
    for entry in raw_ids:
        for token in entry.split(","):
            part = token.strip()
            if not part:
                continue
            try:
                parsed.append(int(part))
            except ValueError:
                raise AppError(400, "VALIDATION_ERROR", f"amenityIds không hợp lệ: {part}")
    return parsed or None


@router.get(
    "/rooms",
    response_model=RoomListResponse,
    summary="API-004 (G04): Tìm kiếm và lọc phòng trống",
)
def list_public_rooms(
    room_type_id: int | None = Query(default=None, alias="roomTypeId"),
    amenity_ids: list[str] | None = Query(default=None, alias="amenityIds"),
    check_in: date | None = Query(default=None, alias="checkIn"),
    check_out: date | None = Query(default=None, alias="checkOut"),
    min_price: Decimal | None = Query(default=None, alias="minPrice"),
    max_price: Decimal | None = Query(default=None, alias="maxPrice"),
    sort: str | None = Query(default=None),
    pagination: PaginationParams = Depends(),
    db: Session = Depends(get_db),
):
    return room_service.list_public_rooms(
        db,
        pagination=pagination,
        room_type_id=room_type_id,
        amenity_ids=_parse_amenity_ids(amenity_ids),
        check_in=check_in,
        check_out=check_out,
        min_price=min_price,
        max_price=max_price,
        sort=sort,
    )


@router.get(
    "/rooms/{room_id}",
    response_model=RoomResponse,
    summary="API-005 (G05): Xem chi tiết phòng",
)
def get_room(room_id: int, db: Session = Depends(get_db)):
    room = room_service.get_room_detail(db, room_id)
    return to_room_response(room)


@router.get(
    "/rooms/{room_id}/availability",
    response_model=RoomAvailabilityResponse,
    summary="API-013 (U04): Kiểm tra lịch trống của một phòng",
)
def check_availability(
    room_id: int,
    check_in: date = Query(..., alias="checkIn"),
    check_out: date = Query(..., alias="checkOut"),
    db: Session = Depends(get_db),
):
    return room_service.check_room_availability(db, room_id, check_in, check_out)
