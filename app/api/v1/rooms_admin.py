from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.core.pagination import PaginationParams
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.room import (
    RoomCreateRequest,
    RoomListResponse,
    RoomResponse,
    RoomUpdateRequest,
)
from app.services import room_admin_service

router = APIRouter(tags=["Admin Rooms (A05)"])


@router.get(
    "/admin/rooms",
    response_model=RoomListResponse,
    summary="API-044 (A05): Admin xem toàn bộ phòng (gồm MAINTENANCE)",
)
def admin_list_rooms(
    room_type_id: int | None = Query(default=None, alias="roomTypeId"),
    status_filter: Literal["AVAILABLE", "MAINTENANCE"] | None = Query(
        default=None, alias="status"
    ),
    floor: int | None = Query(default=None),
    keyword: str | None = Query(default=None),
    sort: str | None = Query(default=None),
    pagination: PaginationParams = Depends(),
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    return room_admin_service.list_admin_rooms(
        db,
        pagination=pagination,
        room_type_id=room_type_id,
        status=status_filter,
        floor=floor,
        keyword=keyword,
        sort=sort,
    )


@router.post(
    "/admin/rooms",
    status_code=status.HTTP_201_CREATED,
    response_model=RoomResponse,
    summary="API-030 (A05): Admin tạo phòng",
)
def create_room(
    payload: RoomCreateRequest,
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    room = room_admin_service.create_room(db, payload)
    return room_admin_service.to_room_response(room)


@router.patch(
    "/admin/rooms/{room_id}",
    response_model=RoomResponse,
    summary="API-031 (A05): Admin cập nhật phòng",
)
def update_room(
    room_id: int,
    payload: RoomUpdateRequest,
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    room = room_admin_service.update_room(db, room_id, payload)
    return room_admin_service.to_room_response(room)


@router.delete(
    "/admin/rooms/{room_id}",
    response_model=MessageResponse,
    summary="API-032 (A05): Admin xóa phòng",
)
def delete_room(
    room_id: int,
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    room_admin_service.delete_room(db, room_id)
    return MessageResponse(message="Xóa phòng thành công")
