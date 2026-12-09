from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.models.user import User
from app.schemas.shift import ShiftAssignRequest, ShiftAssignmentResponse
from app.services import shift_service

from datetime import date

from fastapi import Query

from app.core.pagination import PaginationParams
from app.schemas.shift import (
    ShiftAssignmentListResponse,
    ShiftType,
)

router = APIRouter(tags=["Shifts (A09, S04)"])


@router.post(
    "/admin/shifts",
    status_code=status.HTTP_201_CREATED,
    response_model=ShiftAssignmentResponse,
    summary="API-038 (A09): Admin phân ca trực Lễ tân & Nhân viên phòng",
)
def admin_assign_shift(
    payload: ShiftAssignRequest,
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    shift = shift_service.create_shift_assignment(db, payload)
    return shift_service.to_shift_response(shift)

@router.get(
    "/admin/shifts",
    response_model=ShiftAssignmentListResponse,
    summary="API-039 (A09): Admin lọc danh sách phân ca trực theo ngày/ca/phòng/nhân viên",
)
def admin_list_shifts(
    work_date: date | None = Query(default=None, alias="workDate"),
    shift_type: ShiftType | None = Query(default=None, alias="shiftType"),
    room_id: int | None = Query(default=None, gt=0, alias="roomId"),
    staff_id: int | None = Query(default=None, gt=0, alias="staffId"),
    pagination: PaginationParams = Depends(),
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    return shift_service.list_admin_shifts(
        db,
        pagination=pagination,
        work_date=work_date,
        shift_type=shift_type,
        room_id=room_id,
        staff_id=staff_id,
    )


@router.get(
    "/staff/shifts/me",
    response_model=ShiftAssignmentListResponse,
    summary="API-023 (S04): Staff xem lịch ca trực cá nhân theo khoảng ngày",
)
def staff_list_my_shifts(
    from_date: date | None = Query(default=None, alias="fromDate"),
    to_date: date | None = Query(default=None, alias="toDate"),
    pagination: PaginationParams = Depends(),
    current_staff: User = Depends(require_roles("STAFF")),
    db: Session = Depends(get_db),
):
    return shift_service.list_staff_my_shifts(
        db,
        staff_user=current_staff,
        pagination=pagination,
        from_date=from_date,
        to_date=to_date,
    )
