from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.time_utils import today_local
from app.models.booking import Booking
from app.models.complaint import Complaint
from app.models.room import Room
from app.models.user import User
from app.schemas.statistics import (
    RevenueSeriesItem,
    RevenueStatisticsResponse,
    RevenueSummary,
)

REVENUE_ELIGIBLE_STATUSES = ("CONFIRMED", "CHECKED_IN", "CHECKED_OUT")
ALL_BOOKING_STATUSES = (
    "PENDING",
    "APPROVED",
    "REJECTED",
    "CONFIRMED",
    "CANCELLED",
    "CHECKED_IN",
    "CHECKED_OUT",
    "NO_SHOW",
)
ALL_MEMBER_TIERS = ("STANDARD", "SILVER", "VIP")
ALL_COMPLAINT_TARGETS = ("ROOM", "RECEPTIONIST", "STAFF")
ALL_COMPLAINT_STATUSES = ("OPEN", "IN_PROGRESS", "RESOLVED", "REJECTED")


def get_revenue_statistics(
    db: Session,
    *,
    from_date: date | None = None,
    to_date: date | None = None,
    group_by: Literal["day", "month"] = "day",
) -> RevenueStatisticsResponse:
    """
    API-041 (A12):
    - Actual revenue ONLY counts CONFIRMED, CHECKED_IN, CHECKED_OUT (excludes NO_SHOW/PENDING/APPROVED/CANCELLED/REJECTED).
    - Zero N+1 queries: uses compact SQL GROUP BY aggregations.
    """
    today = today_local()
    effective_to = to_date or today
    effective_from = from_date or (effective_to - timedelta(days=29))

    if effective_from > effective_to:
        raise AppError(400, "VALIDATION_ERROR", "fromDate không được lớn hơn toDate")

    # 1. Aggregated bookings by (check_in, status) inside [effective_from, effective_to]
    booking_agg_rows = db.execute(
        select(
            Booking.check_in,
            Booking.status,
            func.count(Booking.id).label("cnt"),
            func.coalesce(func.sum(Booking.final_price), 0).label("sum_price"),
        )
        .where(
            Booking.check_in >= effective_from,
            Booking.check_in <= effective_to,
        )
        .group_by(Booking.check_in, Booking.status)
    ).all()

    bookings_by_status = {st: 0 for st in ALL_BOOKING_STATUSES}
    total_revenue = Decimal("0.00")
    total_bookings = 0
    check_in_count = 0
    check_out_count = 0

    series_map: dict[str, dict] = defaultdict(
        lambda: {
            "revenue": Decimal("0.00"),
            "booking_count": 0,
            "check_in_count": 0,
            "check_out_count": 0,
        }
    )

    for check_in_val, st, cnt, sum_price in booking_agg_rows:
        cnt_int = int(cnt or 0)
        price_dec = Decimal(str(sum_price or 0)).quantize(Decimal("0.01"))

        if st in bookings_by_status:
            bookings_by_status[st] += cnt_int
        total_bookings += cnt_int

        period_key = (
            check_in_val.strftime("%Y-%m")
            if group_by == "month"
            else check_in_val.isoformat()
        )
        bucket = series_map[period_key]
        bucket["booking_count"] += cnt_int

        if st in REVENUE_ELIGIBLE_STATUSES:
            total_revenue += price_dec
            bucket["revenue"] += price_dec
        if st in ("CHECKED_IN", "CHECKED_OUT"):
            check_in_count += cnt_int
            bucket["check_in_count"] += cnt_int
        if st == "CHECKED_OUT":
            check_out_count += cnt_int
            bucket["check_out_count"] += cnt_int

    series = [
        RevenueSeriesItem(
            period=period,
            revenue=vals["revenue"].quantize(Decimal("0.01")),
            booking_count=vals["booking_count"],
            check_in_count=vals["check_in_count"],
            check_out_count=vals["check_out_count"],
        )
        for period, vals in sorted(series_map.items())
    ]

    # 2. Room inventory & occupancy rate over [effective_from, effective_to]
    room_rows = db.execute(
        select(Room.status, func.count(Room.id)).group_by(Room.status)
    ).all()
    room_counts = {st: int(cnt) for st, cnt in room_rows}
    available_rooms = room_counts.get("AVAILABLE", 0)
    maintenance_rooms = room_counts.get("MAINTENANCE", 0)
    total_rooms = available_rooms + maintenance_rooms

    range_end_exclusive = effective_to + timedelta(days=1)
    overlap_rows = db.execute(
        select(Booking.check_in, Booking.check_out).where(
            Booking.status.in_(REVENUE_ELIGIBLE_STATUSES),
            Booking.check_in < range_end_exclusive,
            Booking.check_out > effective_from,
        )
    ).all()
    occupied_room_nights = 0
    for b_in, b_out in overlap_rows:
        start = max(b_in, effective_from)
        end = min(b_out, range_end_exclusive)
        if end > start:
            occupied_room_nights += (end - start).days

    total_days = (effective_to - effective_from).days + 1
    capacity_denominator = (available_rooms or total_rooms) * total_days
    occupancy_rate = (
        round(min(100.0, (occupied_room_nights / capacity_denominator) * 100.0), 2)
        if capacity_denominator > 0
        else 0.0
    )

    # 3. Member tier distribution (role = USER)
    tier_rows = db.execute(
        select(User.member_tier, func.count(User.id))
        .where(User.role == "USER")
        .group_by(User.member_tier)
    ).all()
    member_tier_distribution = {tier: 0 for tier in ALL_MEMBER_TIERS}
    for tier, cnt in tier_rows:
        if tier in member_tier_distribution:
            member_tier_distribution[tier] = int(cnt)

    # 4. Complaints breakdown in [effective_from, effective_to]
    start_dt = datetime.combine(effective_from, time.min)
    end_dt_exclusive = datetime.combine(effective_to + timedelta(days=1), time.min)
    complaint_rows = db.execute(
        select(Complaint.target_type, Complaint.status, func.count(Complaint.id))
        .where(
            Complaint.created_at >= start_dt,
            Complaint.created_at < end_dt_exclusive,
        )
        .group_by(Complaint.target_type, Complaint.status)
    ).all()
    complaints_by_target = {t: 0 for t in ALL_COMPLAINT_TARGETS}
    complaints_by_status = {s: 0 for s in ALL_COMPLAINT_STATUSES}
    total_complaints = 0
    for target_type, st, cnt in complaint_rows:
        c_int = int(cnt)
        total_complaints += c_int
        if target_type in complaints_by_target:
            complaints_by_target[target_type] += c_int
        if st in complaints_by_status:
            complaints_by_status[st] += c_int

    complaint_rate = (
        round((total_complaints / check_in_count) * 100.0, 2)
        if check_in_count > 0
        else 0.0
    )

    return RevenueStatisticsResponse(
        from_date=effective_from,
        to_date=effective_to,
        group_by=group_by,
        summary=RevenueSummary(
            total_revenue=total_revenue.quantize(Decimal("0.01")),
            total_bookings=total_bookings,
            bookings_by_status=bookings_by_status,
            check_in_count=check_in_count,
            check_out_count=check_out_count,
            total_rooms=total_rooms,
            available_rooms=available_rooms,
            maintenance_rooms=maintenance_rooms,
            occupancy_rate=occupancy_rate,
            member_tier_distribution=member_tier_distribution,
            total_complaints=total_complaints,
            complaints_by_target=complaints_by_target,
            complaints_by_status=complaints_by_status,
            complaint_rate=complaint_rate,
        ),
        series=series,
    )
