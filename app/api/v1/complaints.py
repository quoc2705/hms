from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_roles
from app.core.pagination import PaginationParams
from app.models.user import User
from app.schemas.common import error_responses
from app.schemas.complaint import (
    AdminResolveComplaintRequest,
    ComplaintCreateRequest,
    ComplaintListResponse,
    ComplaintResponse,
    ComplaintStatus,
    ComplaintTargetType,
    OnDutyStaffListResponse,
    OnDutyStaffLookupRequest,
)
from app.services import complaint_service
from app.services.complaint_service import to_complaint_response

router = APIRouter(tags=["Complaints (G08, U08-U09, A10)"])

COMPLAINT_SUBMIT_ERRORS = error_responses(
    {
        400: [
            ("COMPLAINT_NOT_ELIGIBLE", "Đơn/CCCD không hợp lệ, quá hạn 48h sau check-out hoặc nhân sự không trực ca"),
            ("VALIDATION_ERROR", "Dữ liệu đầu vào không hợp lệ"),
        ],
        404: [("RESOURCE_NOT_FOUND", "Không tìm thấy đơn đặt phòng")],
    }
)

COMPLAINT_RESOLVE_ERRORS = error_responses(
    {
        400: [("VALIDATION_ERROR", "Bắt buộc nhập adminResponse khi RESOLVED hoặc REJECTED")],
        401: [("AUTH_UNAUTHORIZED", "Thiếu hoặc token xác thực không hợp lệ")],
        403: [
            ("AUTH_FORBIDDEN", "Chỉ ADMIN mới có quyền xử lý khiếu nại"),
            ("USER_ACCOUNT_LOCKED", "Tài khoản người dùng đã bị khóa"),
        ],
        404: [("RESOURCE_NOT_FOUND", "Không tìm thấy phiếu khiếu nại")],
        409: [("COMPLAINT_INVALID_TRANSITION", "Khiếu nại đã RESOLVED/REJECTED không thể chuyển tiếp")],
    }
)


@router.post(
    "/complaints/on-duty-staff",
    response_model=OnDutyStaffListResponse,
    responses=COMPLAINT_SUBMIT_ERRORS,
    summary="API-008 (G08): Lấy danh sách lễ tân / nhân viên trực ca trong khoảng lưu trú [check_in, check_out]",
)
def lookup_on_duty_staff(
    payload: OnDutyStaffLookupRequest,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    return complaint_service.list_on_duty_staff(db, payload, current_user)


@router.post(
    "/complaints",
    status_code=status.HTTP_201_CREATED,
    response_model=ComplaintResponse,
    responses=COMPLAINT_SUBMIT_ERRORS,
    summary="API-009 (G08, U08): Guest hoặc User gửi khiếu nại (<= 48h sau check-out)",
)
def create_complaint(
    payload: ComplaintCreateRequest,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    c = complaint_service.create_complaint(db, payload, current_user)
    return to_complaint_response(c)


@router.get(
    "/complaints/me",
    response_model=ComplaintListResponse,
    summary="API-017 (U09): Thành viên xem danh sách khiếu nại đã gửi và phản hồi Admin",
)
def list_my_complaints(
    status_filter: ComplaintStatus | None = Query(default=None, alias="status"),
    sort: str | None = Query(default=None),
    pagination: PaginationParams = Depends(),
    current_user: User = Depends(require_roles("USER")),
    db: Session = Depends(get_db),
):
    return complaint_service.list_my_complaints(
        db,
        user=current_user,
        pagination=pagination,
        status=status_filter,
        sort=sort,
    )


@router.get(
    "/admin/complaints",
    response_model=ComplaintListResponse,
    summary="API-036 (A10): Admin xem và lọc toàn bộ khiếu nại",
)
def admin_list_complaints(
    target_type: ComplaintTargetType | None = Query(default=None, alias="targetType"),
    status_filter: ComplaintStatus | None = Query(default=None, alias="status"),
    room_id: int | None = Query(default=None, gt=0, alias="roomId"),
    sort: str | None = Query(default=None),
    pagination: PaginationParams = Depends(),
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    return complaint_service.admin_list_complaints(
        db,
        pagination=pagination,
        target_type=target_type,
        status=status_filter,
        room_id=room_id,
        sort=sort,
    )


@router.patch(
    "/admin/complaints/{complaint_id}/resolve",
    response_model=ComplaintResponse,
    responses=COMPLAINT_RESOLVE_ERRORS,
    summary="API-037 (A10): Admin tiếp nhận / giải quyết / từ chối khiếu nại",
)
def admin_resolve_complaint(
    complaint_id: int,
    payload: AdminResolveComplaintRequest,
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    c = complaint_service.admin_resolve_complaint(db, complaint_id, payload)
    return to_complaint_response(c)
