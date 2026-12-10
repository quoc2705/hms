from datetime import date
from decimal import Decimal
from typing import Literal

from app.schemas.common import CamelModel


class RevenueSeriesItem(CamelModel):
    period: str
    revenue: Decimal
    booking_count: int
    check_in_count: int
    check_out_count: int


class RevenueSummary(CamelModel):
    total_revenue: Decimal
    total_bookings: int
    bookings_by_status: dict[str, int]
    check_in_count: int
    check_out_count: int
    total_rooms: int
    available_rooms: int
    maintenance_rooms: int
    occupancy_rate: float
    member_tier_distribution: dict[str, int]
    total_complaints: int
    complaints_by_target: dict[str, int]
    complaints_by_status: dict[str, int]
    complaint_rate: float


class RevenueStatisticsResponse(CamelModel):
    from_date: date
    to_date: date
    group_by: Literal["day", "month"]
    summary: RevenueSummary
    series: list[RevenueSeriesItem]
