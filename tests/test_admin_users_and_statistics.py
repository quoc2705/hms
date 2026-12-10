"""Issues #24, #25, #27: Integration tests for Admin Users (A01, A02) & Revenue Statistics (A12)."""
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import event

from app.core.time_utils import now_local, today_local
from app.models import Booking, Complaint, Room, RoomType, ShiftAssignment
from tests.conftest import auth_header, make_user


def test_admin_users_list_filters_sort_rbac_and_no_pii_leak(client, db_session):
    admin = make_user(db_session, email="uadm@hms.vn", role="ADMIN", cccd="079000024001")
    staff = make_user(db_session, email="ustf@hms.vn", role="STAFF", full_name="Tran Staff", cccd="079000024002")
    u_vip = make_user(
        db_session,
        email="uvip@hms.vn",
        role="USER",
        tier="VIP",
        wallet="12000000.00",
        full_name="Dang VIP Guest",
        phone="0908887776",
        cccd="079000024003",
    )
    make_user(
        db_session,
        email="ulocked@hms.vn",
        role="USER",
        status="LOCKED",
        tier="SILVER",
        full_name="Locked Member",
        cccd="079000024004",
    )

    # RBAC: 401 unauth, 403 USER/STAFF
    assert client.get("/api/v1/admin/users").status_code == 401
    assert client.get("/api/v1/admin/users", headers=auth_header(u_vip)).status_code == 403
    assert client.get("/api/v1/admin/users", headers=auth_header(staff)).status_code == 403

    adm_hdr = auth_header(admin)
    r_all = client.get("/api/v1/admin/users?sort=walletBalance,desc", headers=adm_hdr)
    assert r_all.status_code == 200
    body = r_all.json()
    assert body["meta"]["total"] == 4
    assert body["data"][0]["email"] == "uvip@hms.vn"

    # Security: never leak passwordHash or raw 12-digit CCCD
    raw_text = r_all.text
    assert "passwordHash" not in raw_text
    assert "079000024003" not in raw_text
    assert body["data"][0]["cccdMasked"] == "079******003"

    # Filters: keyword, role, status, memberTier
    r_kw = client.get("/api/v1/admin/users?keyword=0908887776", headers=adm_hdr)
    assert r_kw.status_code == 200 and r_kw.json()["meta"]["total"] == 1

    r_role = client.get("/api/v1/admin/users?role=STAFF", headers=adm_hdr)
    assert r_role.status_code == 200 and [u["email"] for u in r_role.json()["data"]] == ["ustf@hms.vn"]

    r_locked = client.get("/api/v1/admin/users?status=LOCKED&memberTier=SILVER", headers=adm_hdr)
    assert r_locked.status_code == 200 and [u["email"] for u in r_locked.json()["data"]] == ["ulocked@hms.vn"]


def test_admin_update_user_lock_unlock_self_lock_admin_target_and_staff_shift_guard(client, db_session):
    today = today_local()
    admin1 = make_user(db_session, email="adm1@hms.vn", role="ADMIN", cccd="079000024101")
    admin2 = make_user(db_session, email="adm2@hms.vn", role="ADMIN", cccd="079000024102")
    user1 = make_user(db_session, email="mem1@hms.vn", role="USER", cccd="079000024103")
    staff_busy = make_user(db_session, email="stf_busy@hms.vn", role="STAFF", cccd="079000024104")
    staff_past = make_user(db_session, email="stf_past@hms.vn", role="STAFF", cccd="079000024105")

    # Future/today shift for staff_busy; past shift only for staff_past
    db_session.add_all(
        [
            ShiftAssignment(
                room_id=None,
                staff_id=staff_busy.id,
                duty_role="RECEPTIONIST",
                work_date=today,
                shift_type="MORNING",
            ),
            ShiftAssignment(
                room_id=None,
                staff_id=staff_past.id,
                duty_role="RECEPTIONIST",
                work_date=today - timedelta(days=1),
                shift_type="NIGHT",
            ),
        ]
    )
    db_session.commit()

    adm_hdr = auth_header(admin1)

    # 1. Validation & 404
    r_empty = client.patch(f"/api/v1/admin/users/{user1.id}", headers=adm_hdr, json={})
    assert r_empty.status_code == 400 and r_empty.json()["errorCode"] == "VALIDATION_ERROR"

    r_nf = client.patch("/api/v1/admin/users/999999", headers=adm_hdr, json={"status": "LOCKED"})
    assert r_nf.status_code == 404 and r_nf.json()["errorCode"] == "RESOURCE_NOT_FOUND"

    # 2. Cannot self-lock -> 400 CANNOT_LOCK_SELF
    r_self = client.patch(f"/api/v1/admin/users/{admin1.id}", headers=adm_hdr, json={"status": "LOCKED"})
    assert r_self.status_code == 400 and r_self.json()["errorCode"] == "CANNOT_LOCK_SELF"

    # 3. Cannot modify another ADMIN -> 403 FORBIDDEN
    r_adm2 = client.patch(f"/api/v1/admin/users/{admin2.id}", headers=adm_hdr, json={"status": "LOCKED"})
    assert r_adm2.status_code == 403 and r_adm2.json()["errorCode"] == "FORBIDDEN"

    # 4. Lock USER -> immediately blocks old JWT token (403 USER_ACCOUNT_LOCKED) -> Unlock restores
    user_hdr = auth_header(user1)
    assert client.get("/api/v1/users/me", headers=user_hdr).status_code == 200

    r_lock = client.patch(f"/api/v1/admin/users/{user1.id}", headers=adm_hdr, json={"status": "LOCKED"})
    assert r_lock.status_code == 200 and r_lock.json()["status"] == "LOCKED"

    r_old_tok = client.get("/api/v1/users/me", headers=user_hdr)
    assert r_old_tok.status_code == 403 and r_old_tok.json()["errorCode"] == "USER_ACCOUNT_LOCKED"

    r_unlock = client.patch(f"/api/v1/admin/users/{user1.id}", headers=adm_hdr, json={"status": "ACTIVE"})
    assert r_unlock.status_code == 200 and r_unlock.json()["status"] == "ACTIVE"
    assert client.get("/api/v1/users/me", headers=user_hdr).status_code == 200

    # 5. Promote USER -> STAFF
    r_prom = client.patch(f"/api/v1/admin/users/{user1.id}", headers=adm_hdr, json={"role": "STAFF"})
    assert r_prom.status_code == 200 and r_prom.json()["role"] == "STAFF"

    # 6. Demote STAFF -> USER blocked if shift >= today (409 RESOURCE_IN_USE)
    r_dem_busy = client.patch(f"/api/v1/admin/users/{staff_busy.id}", headers=adm_hdr, json={"role": "USER"})
    assert r_dem_busy.status_code == 409 and r_dem_busy.json()["errorCode"] == "RESOURCE_IN_USE"

    # 7. Demote STAFF -> USER allowed if only past shifts exist
    r_dem_past = client.patch(f"/api/v1/admin/users/{staff_past.id}", headers=adm_hdr, json={"role": "USER"})
    assert r_dem_past.status_code == 200 and r_dem_past.json()["role"] == "USER"


def test_admin_revenue_statistics_day_month_excludes_noshow_and_no_n_plus_1(client, db_session):
    today = today_local()
    now = now_local()
    admin = make_user(db_session, email="sadm@hms.vn", role="ADMIN", cccd="079000025001")
    staff = make_user(db_session, email="sstf@hms.vn", role="STAFF", cccd="079000025002")
    u_std = make_user(db_session, email="sstd@hms.vn", role="USER", tier="STANDARD", cccd="079000025003")
    u_sil = make_user(db_session, email="ssil@hms.vn", role="USER", tier="SILVER", cccd="079000025004")
    u_vip = make_user(db_session, email="svip@hms.vn", role="USER", tier="VIP", cccd="079000025005")

    rt = RoomType(name="Deluxe Stat", base_price=Decimal("1000000.00"), max_guests=2, required_staff_count=1)
    db_session.add(rt)
    db_session.flush()
    r1 = Room(room_number="501", floor=5, room_type_id=rt.id, status="AVAILABLE", image_urls=[])
    r2 = Room(room_number="502", floor=5, room_type_id=rt.id, status="MAINTENANCE", image_urls=[])
    db_session.add_all([r1, r2])
    db_session.flush()

    # Seed bookings covering revenue-eligible vs excluded statuses
    b_confirmed = Booking(
        booking_code="ST001",
        user_id=u_std.id,
        room_id=r1.id,
        check_in=today - timedelta(days=2),
        check_out=today - timedelta(days=1),
        unit_price=Decimal("1000000.00"),
        discount_percent=0,
        is_vip_reward_applied=False,
        final_price=Decimal("1000000.00"),
        payment_source="WALLET",
        paid_amount=Decimal("1000000.00"),
        status="CONFIRMED",
    )
    b_checked_in = Booking(
        booking_code="ST002",
        user_id=u_sil.id,
        room_id=r1.id,
        check_in=today - timedelta(days=1),
        check_out=today,
        unit_price=Decimal("1000000.00"),
        discount_percent=10,
        is_vip_reward_applied=False,
        final_price=Decimal("900000.00"),
        payment_source="WALLET",
        paid_amount=Decimal("900000.00"),
        status="CHECKED_IN",
        checked_in_by=staff.id,
    )
    b_checked_out = Booking(
        booking_code="ST003",
        user_id=u_vip.id,
        room_id=r1.id,
        check_in=today,
        check_out=today + timedelta(days=1),
        unit_price=Decimal("1000000.00"),
        discount_percent=20,
        is_vip_reward_applied=False,
        final_price=Decimal("800000.00"),
        payment_source="WALLET",
        paid_amount=Decimal("800000.00"),
        status="CHECKED_OUT",
        checked_in_by=staff.id,
        checked_out_at=now,
    )
    # Excluded from revenue: NO_SHOW, PENDING, CANCELLED
    b_noshow = Booking(
        booking_code="ST004",
        user_id=u_std.id,
        room_id=r1.id,
        check_in=today - timedelta(days=2),
        check_out=today - timedelta(days=1),
        unit_price=Decimal("5000000.00"),
        discount_percent=0,
        is_vip_reward_applied=False,
        final_price=Decimal("5000000.00"),
        payment_source="WALLET",
        paid_amount=Decimal("5000000.00"),
        status="NO_SHOW",
    )
    b_pending = Booking(
        booking_code="ST005",
        user_id=u_std.id,
        room_id=r1.id,
        check_in=today,
        check_out=today + timedelta(days=2),
        unit_price=Decimal("2000000.00"),
        discount_percent=0,
        is_vip_reward_applied=False,
        final_price=Decimal("4000000.00"),
        payment_source="PAY_AT_HOTEL",
        paid_amount=Decimal("0.00"),
        status="PENDING",
    )
    db_session.add_all([b_confirmed, b_checked_in, b_checked_out, b_noshow, b_pending])
    db_session.flush()

    db_session.add_all(
        [
            Complaint(booking_id=b_checked_out.id, target_type="ROOM", reason="Đèn yếu", status="OPEN"),
            Complaint(
                booking_id=b_checked_in.id,
                target_type="STAFF",
                target_staff_id=staff.id,
                reason="Phục vụ chậm",
                status="RESOLVED",
                admin_response="Đã nhắc nhở",
            ),
        ]
    )
    db_session.commit()

    # RBAC & Validation
    assert client.get("/api/v1/admin/statistics/revenue").status_code == 401
    assert client.get("/api/v1/admin/statistics/revenue", headers=auth_header(staff)).status_code == 403

    adm_hdr = auth_header(admin)
    r_bad = client.get(
        f"/api/v1/admin/statistics/revenue?fromDate={today.isoformat()}&toDate={(today - timedelta(days=1)).isoformat()}",
        headers=adm_hdr,
    )
    assert r_bad.status_code == 400 and r_bad.json()["errorCode"] == "VALIDATION_ERROR"

    # Measure SQL query count to verify zero N+1
    queries = []

    def _count_queries(_conn, _cursor, statement, _params, _context, _executemany):
        queries.append(statement)

    event.listen(db_session.bind, "before_cursor_execute", _count_queries)
    try:
        from_d = (today - timedelta(days=3)).isoformat()
        to_d = today.isoformat()
        r_day = client.get(
            f"/api/v1/admin/statistics/revenue?fromDate={from_d}&toDate={to_d}&groupBy=day",
            headers=adm_hdr,
        )
    finally:
        event.remove(db_session.bind, "before_cursor_execute", _count_queries)

    assert r_day.status_code == 200
    assert len(queries) <= 8, f"Expected compact aggregated queries, got {len(queries)}"

    data = r_day.json()
    summary = data["summary"]
    # Revenue = 1,000,000 (CONFIRMED) + 900,000 (CHECKED_IN) + 800,000 (CHECKED_OUT) = 2,700,000 (excludes NO_SHOW & PENDING!)
    assert Decimal(str(summary["totalRevenue"])) == Decimal("2700000.00")
    assert summary["totalBookings"] == 5
    assert summary["bookingsByStatus"]["NO_SHOW"] == 1
    assert summary["bookingsByStatus"]["PENDING"] == 1
    assert summary["checkInCount"] == 2
    assert summary["checkOutCount"] == 1
    assert summary["availableRooms"] == 1 and summary["maintenanceRooms"] == 1
    assert summary["memberTierDistribution"] == {"STANDARD": 1, "SILVER": 1, "VIP": 1}
    assert summary["totalComplaints"] == 2
    assert summary["complaintsByTarget"] == {"ROOM": 1, "RECEPTIONIST": 0, "STAFF": 1}
    assert summary["complaintRate"] == 100.0
    assert sum(Decimal(str(item["revenue"])) for item in data["series"]) == Decimal("2700000.00")

    # Group by month
    r_month = client.get(
        f"/api/v1/admin/statistics/revenue?fromDate={from_d}&toDate={to_d}&groupBy=month",
        headers=adm_hdr,
    )
    assert r_month.status_code == 200
    m_data = r_month.json()
    assert m_data["groupBy"] == "month"
    assert sum(Decimal(str(item["revenue"])) for item in m_data["series"]) == Decimal("2700000.00")
