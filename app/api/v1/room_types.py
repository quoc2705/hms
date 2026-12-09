from decimal import Decimal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.core.pagination import PaginationParams
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.room_type import (
    RoomTypeCreateRequest,
    RoomTypeListResponse,
    RoomTypeResponse,
    RoomTypeUpdateRequest,
)
from app.services import room_type_service

router = APIRouter(tags=["Room Types (G03, A03)"])


@router.get(
    "/room-types",
    response_model=RoomTypeListResponse,
    summary="API-003 (G03): Xem danh sách loại phòng",
)
def list_room_types(
    keyword: str | None = Query(default=None),
    min_price: Decimal | None = Query(default=None, alias="minPrice"),
    max_price: Decimal | None = Query(default=None, alias="maxPrice"),
    capacity: int | None = Query(default=None),
    sort: str | None = Query(default=None),
    pagination: PaginationParams = Depends(),
    db: Session = Depends(get_db),
):
    return room_type_service.list_room_types(
        db,
        pagination=pagination,
        keyword=keyword,
        min_price=min_price,
        max_price=max_price,
        capacity=capacity,
        sort=sort,
    )


@router.post(
    "/admin/room-types",
    status_code=status.HTTP_201_CREATED,
    response_model=RoomTypeResponse,
    summary="API-026 (A03): Admin tạo loại phòng",
)
def create_room_type(
    payload: RoomTypeCreateRequest,
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    return room_type_service.create_room_type(db, payload)


@router.patch(
    "/admin/room-types/{room_type_id}",
    response_model=RoomTypeResponse,
    summary="API-027 (A03): Admin cập nhật loại phòng",
)
def update_room_type(
    room_type_id: int,
    payload: RoomTypeUpdateRequest,
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    return room_type_service.update_room_type(db, room_type_id, payload)


@router.delete(
    "/admin/room-types/{room_type_id}",
    response_model=MessageResponse,
    summary="API-028 (A03): Admin xóa loại phòng",
)
def delete_room_type(
    room_type_id: int,
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    room_type_service.delete_room_type(db, room_type_id)
    return MessageResponse(message="Xóa loại phòng thành công")
