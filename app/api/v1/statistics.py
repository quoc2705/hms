from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.models.user import User
from app.schemas.common import error_responses
from app.schemas.statistics import RevenueStatisticsResponse
from app.services import statistics_service

router = APIRouter(tags=["Admin Statistics (A12)"])

STATS_ERRORS = error_responses(
    {
        400: [("VALIDATION_ERROR", "Khoảng ngày hoặc tham số groupBy không hợp lệ")],
        401: [("AUTH_UNAUTHORIZED", "Thiếu hoặc token xác thực không hợp lệ")],
        403: [
            ("AUTH_FORBIDDEN", "Chỉ ADMIN mới có quyền xem thống kê"),
            ("USER_ACCOUNT_LOCKED", "Tài khoản người dùng đã bị khóa"),
        ],
    }
)


@router.get(
    "/admin/statistics/revenue",
    response_model=RevenueStatisticsResponse,
    responses=STATS_ERRORS,
    summary="API-041 (A12): Admin thống kê doanh thu thực tế, hiệu suất phòng & tỷ lệ khiếu nại",
)
def get_revenue_statistics(
    from_date: date | None = Query(
        default=None,
        alias="fromDate",
        description="Ngày bắt đầu (YYYY-MM-DD, mặc định 30 ngày gần nhất)",
    ),
    to_date: date | None = Query(
        default=None,
        alias="toDate",
        description="Ngày kết thúc (YYYY-MM-DD, mặc định hôm nay)",
    ),
    group_by: Literal["day", "month"] = Query(
        default="day",
        alias="groupBy",
        description="Nhóm chuỗi doanh thu theo ngày (day) hoặc tháng (month)",
    ),
    _admin: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    return statistics_service.get_revenue_statistics(
        db,
        from_date=from_date,
        to_date=to_date,
        group_by=group_by,
    )
