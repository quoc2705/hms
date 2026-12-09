from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.models.user import User
from app.schemas.shift import ShiftAssignRequest, ShiftAssignmentResponse
from app.services import shift_service

router = APIRouter(tags=["Admin Shifts (A09)"])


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
