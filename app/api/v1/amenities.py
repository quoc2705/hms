from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.core.pagination import PaginationParams
from app.models.user import User
from app.schemas.amenity import AmenityCreateRequest, AmenityListResponse, AmenityResponse
from app.schemas.common import MessageResponse
from app.services import amenity_service

router = APIRouter(tags=["Amenities (G04, A04)"])


@router.get(
    "/amenities",
    response_model=AmenityListResponse,
    summary="API-042 (G04, A04): Xem danh sách tiện nghi phòng",
)
def list_amenities(
    keyword: str | None = Query(default=None),
    pagination: PaginationParams = Depends(),
    db: Session = Depends(get_db),
):
    return amenity_service.list_amenities(db, pagination=pagination, keyword=keyword)


@router.post(
    "/admin/amenities",
    status_code=status.HTTP_201_CREATED,
    response_model=AmenityResponse,
    summary="API-029 (A04): Admin tạo tiện nghi",
)
def create_amenity(
    payload: AmenityCreateRequest,
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    return amenity_service.create_amenity(db, payload)


@router.delete(
    "/admin/amenities/{amenity_id}",
    response_model=MessageResponse,
    summary="API-043 (A04): Admin xóa tiện nghi",
)
def delete_amenity(
    amenity_id: int,
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    amenity_service.delete_amenity(db, amenity_id)
    return MessageResponse(message="Xóa tiện nghi thành công")
