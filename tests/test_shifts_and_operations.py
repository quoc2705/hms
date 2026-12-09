"""Issue #23: Unit & Integration tests for Shifts (A09/S04), Lookup (S01), Check-in/NO_SHOW (S02) and Check-out (S03)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
import threading

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.core.database import Base
from app.core.exceptions import AppError
from app.core.security import encrypt_cccd, hash_cccd, hash_password
from app.core.time_utils import today_local
from app.models import Booking, Room, RoomType, User
from app.schemas.shift import ShiftAssignRequest
from app.services import shift_service, staff_booking_service
from tests.conftest import auth_header, make_user


def _make_room(db, *, name: str, room_number: str, required_staff: int) -> Room:
    rt = RoomType(
        name=name,
        base_price=Decimal("1000000.00"),
        max_guests=2,
        required_staff_count=required_staff,
    )
    db.add(rt)
    db.flush()
    room = Room(room_number=room_number, floor=1, room_type_id=rt.id, status="AVAILABLE")
    db.add(room)
    db.commit()
    db.refresh(room)
    return room


def _make_booking(
    db,
    *,
    code: str,
    room_id: int,
    check_in: date,
    status: str,
    user_id: int | None = None,
    guest_cccd: str | None = None,
    payment_source: str = "PAY_AT_HOTEL",
    final_price: Decimal = Decimal("2000000.00"),
    paid_amount: Decimal = Decimal("0.00"),
) -> Booking:
    booking = Booking(
        booking_code=code,
        user_id=user_id,
        room_id=room_id,
        guest_name="Khach Vang Lai" if user_id is None else None,
        guest_phone="0912345678" if user_id is None else None,
        guest_cccd_encrypted=encrypt_cccd(guest_cccd) if guest_cccd else None,
        guest_cccd_hash=hash_cccd(guest_cccd) if guest_cccd else None,
        check_in=check_in,
        check_out=check_in + timedelta(days=2),
        unit_price=Decimal("1000000.00"),
        discount_percent=0,
        is_vip_reward_applied=False,
        final_price=final_price,
        payment_source=payment_source,
        paid_amount=paid_amount,
        status=status,
    )
    db.add(booking)
    db.commit()
    db.refresh(booking)
    return booking


def _make_wal_session_factory(tmp_path, filename: str):
    """Tạo file SQLite WAL tạm thời để test đa luồng (concurrency) an toàn."""
    db_file = tmp_path / filename
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _pragma(conn, _rec):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.close()

    Base.metadata.create_all(bind=engine)
    return engine, sessionmaker(autocommit=False, autoflush=False, bind=engine)

def test_shift_assignment_and_listing(client, db_session):
    admin = make_user(db_session, email="adm_s@t.vn", role="ADMIN", cccd="079200100001")
    s1 = make_user(db_session, email="s1@t.vn", role="STAFF", cccd="079200100002")
    s2 = make_user(db_session, email="s2@t.vn", role="STAFF", cccd="079200100003")
    s3 = make_user(db_session, email="s3@t.vn", role="STAFF", cccd="079200100004")
    user = make_user(db_session, email="u_s@t.vn", role="USER", cccd="079200100005")

    std_room = _make_room(db_session, name="Standard Test", room_number="101", required_staff=1)
    vip_room = _make_room(db_session, name="VIP Test", room_number="201", required_staff=2)
    work_day = "2026-12-20"

    r_rec = client.post(
        "/api/v1/admin/shifts",
        headers=auth_header(admin),
        json={"roomId": None, "staffId": s1.id, "workDate": work_day, "shiftType": "MORNING"},
    )
    assert r_rec.status_code == 201
    assert r_rec.json()["dutyRole"] == "RECEPTIONIST"

    r_dup = client.post(
        "/api/v1/admin/shifts",
        headers=auth_header(admin),
        json={"roomId": None, "staffId": s1.id, "workDate": work_day, "shiftType": "MORNING"},
    )
    assert r_dup.status_code == 409
    assert r_dup.json()["errorCode"] == "SHIFT_DUPLICATE"

    r_non_staff = client.post(
        "/api/v1/admin/shifts",
        headers=auth_header(admin),
        json={"roomId": None, "staffId": user.id, "workDate": work_day, "shiftType": "MORNING"},
    )
    assert r_non_staff.status_code == 400
    assert r_non_staff.json()["errorCode"] == "SHIFT_TARGET_NOT_STAFF"

    assert (
        client.post(
            "/api/v1/admin/shifts",
            headers=auth_header(admin),
            json={"roomId": std_room.id, "staffId": s1.id, "workDate": work_day, "shiftType": "AFTERNOON"},
        ).status_code
        == 201
    )
    r_std_dup = client.post(
        "/api/v1/admin/shifts",
        headers=auth_header(admin),
        json={"roomId": std_room.id, "staffId": s1.id, "workDate": work_day, "shiftType": "AFTERNOON"},
    )
    assert r_std_dup.status_code == 409 and r_std_dup.json()["errorCode"] == "SHIFT_DUPLICATE"

    r_std_cap = client.post(
        "/api/v1/admin/shifts",
        headers=auth_header(admin),
        json={"roomId": std_room.id, "staffId": s2.id, "workDate": work_day, "shiftType": "AFTERNOON"},
    )
    assert r_std_cap.status_code == 409 and r_std_cap.json()["errorCode"] == "SHIFT_CAPACITY_EXCEEDED"

    for staff in (s1, s2):
        assert (
            client.post(
                "/api/v1/admin/shifts",
                headers=auth_header(admin),
                json={"roomId": vip_room.id, "staffId": staff.id, "workDate": work_day, "shiftType": "NIGHT"},
            ).status_code
            == 201
        )
    r_vip_cap = client.post(
        "/api/v1/admin/shifts",
        headers=auth_header(admin),
        json={"roomId": vip_room.id, "staffId": s3.id, "workDate": work_day, "shiftType": "NIGHT"},
    )
    assert r_vip_cap.status_code == 409 and r_vip_cap.json()["errorCode"] == "SHIFT_CAPACITY_EXCEEDED"

    r_list = client.get(
        f"/api/v1/admin/shifts?workDate={work_day}&roomId={vip_room.id}",
        headers=auth_header(admin),
    )
    assert r_list.status_code == 200
    assert r_list.json()["meta"]["total"] == 2

    r_me = client.get(
        f"/api/v1/staff/shifts/me?fromDate={work_day}&toDate={work_day}",
        headers=auth_header(s2),
    )
    assert r_me.status_code == 200
    assert r_me.json()["meta"]["total"] == 1
    assert r_me.json()["data"][0]["staffId"] == s2.id

    assert (
        client.get(
            "/api/v1/staff/shifts/me?fromDate=2026-12-25&toDate=2026-12-20",
            headers=auth_header(s2),
        ).status_code
        == 400
    )

    assert client.get("/api/v1/admin/shifts", headers=auth_header(s1)).status_code == 403
    assert client.get("/api/v1/admin/shifts", headers=auth_header(user)).status_code == 403
    assert client.get("/api/v1/staff/shifts/me", headers=auth_header(admin)).status_code == 403

def test_staff_lookup_and_checkin_flow(client, db_session):
    staff = make_user(db_session, email="rec@t.vn", role="STAFF", cccd="079200200001")
    member = make_user(db_session, email="mem@t.vn", role="USER", cccd="079200200002")
    room = _make_room(db_session, name="Deluxe", room_number="301", required_staff=1)
    today = today_local()

    guest_cccd = "079200200099"
    b_guest = _make_booking(
        db_session,
        code="BKGST01",
        room_id=room.id,
        check_in=today,
        status="APPROVED",
        guest_cccd=guest_cccd,
    )
    b_pending = _make_booking(
        db_session,
        code="BKPEND01",
        room_id=room.id,
        check_in=today + timedelta(days=5),
        status="PENDING",
        guest_cccd="079200200088",
    )
    b_future = _make_booking(
        db_session,
        code="BKFUT01",
        room_id=room.id,
        check_in=today + timedelta(days=2),
        status="CONFIRMED",
        user_id=member.id,
        payment_source="WALLET",
        paid_amount=Decimal("2000000.00"),
    )

    r_lk = client.post(
        "/api/v1/staff/bookings/lookup",
        headers=auth_header(staff),
        json={"cccd": guest_cccd},
    )
    assert r_lk.status_code == 200
    assert r_lk.json()["data"][0]["bookingCode"] == b_guest.booking_code
    assert Decimal(str(r_lk.json()["data"][0]["amountDueAtCounter"])) == Decimal("2000000.00")

    r_pend = client.post(
        "/api/v1/staff/bookings/lookup",
        headers=auth_header(staff),
        json={"bookingCode": b_pending.booking_code},
    )
    assert r_pend.status_code == 404 and r_pend.json()["errorCode"] == "RESOURCE_NOT_FOUND"

    r_date = client.patch(
        f"/api/v1/staff/bookings/{b_future.id}/check-in",
        headers=auth_header(staff),
        json={"verifiedCccd": "079200200002", "collectCashAtCounter": False},
    )
    assert r_date.status_code == 400 and r_date.json()["errorCode"] == "CHECKIN_DATE_INVALID"

    r_cccd = client.patch(
        f"/api/v1/staff/bookings/{b_guest.id}/check-in",
        headers=auth_header(staff),
        json={"verifiedCccd": "079200999999", "collectCashAtCounter": True},
    )
    assert r_cccd.status_code == 403 and r_cccd.json()["errorCode"] == "BOOKING_CCCD_MISMATCH"

    r_nocash = client.patch(
        f"/api/v1/staff/bookings/{b_guest.id}/check-in",
        headers=auth_header(staff),
        json={"verifiedCccd": guest_cccd, "collectCashAtCounter": False},
    )
    assert r_nocash.status_code == 400 and r_nocash.json()["errorCode"] == "VALIDATION_ERROR"

    r_ok = client.patch(
        f"/api/v1/staff/bookings/{b_guest.id}/check-in",
        headers=auth_header(staff),
        json={"verifiedCccd": guest_cccd, "collectCashAtCounter": True},
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["status"] == "CHECKED_IN"
    assert body["checkedInBy"] == staff.id
    assert Decimal(str(body["amountDueAtCounter"])) == Decimal("0.00")


def test_staff_no_show_clears_guest_pii(client, db_session):
    staff = make_user(db_session, email="rec_ns@t.vn", role="STAFF", cccd="079200300001")
    room = _make_room(db_session, name="Std NS", room_number="401", required_staff=1)
    today = today_local()

    b_today = _make_booking(
        db_session,
        code="BKTODAY1",
        room_id=room.id,
        check_in=today,
        status="APPROVED",
        guest_cccd="079200300011",
    )
    b_past = _make_booking(
        db_session,
        code="BKPAST01",
        room_id=room.id,
        check_in=today - timedelta(days=1),
        status="APPROVED",
        guest_cccd="079200300022",
    )

    r_early = client.patch(
        f"/api/v1/staff/bookings/{b_today.id}/no-show",
        headers=auth_header(staff),
    )
    assert r_early.status_code == 409 and r_early.json()["errorCode"] == "BOOKING_INVALID_TRANSITION"

    r_ns = client.patch(
        f"/api/v1/staff/bookings/{b_past.id}/no-show",
        headers=auth_header(staff),
    )
    assert r_ns.status_code == 200
    assert r_ns.json()["status"] == "NO_SHOW"

    db_session.expire_all()
    saved = db_session.get(Booking, b_past.id)
    assert saved.guest_cccd_encrypted is None
    assert saved.guest_phone is None
    assert saved.guest_cccd_hash == hash_cccd("079200300022")

def test_checkout_guest_and_vip_5_stays_progression(client, db_session):
    staff = make_user(db_session, email="rec_co@t.vn", role="STAFF", cccd="079200400001")
    u_silver = make_user(
        db_session, email="silver@t.vn", role="USER", tier="SILVER", cccd="079200400002"
    )
    u_std = make_user(
        db_session, email="std@t.vn", role="USER", tier="STANDARD", cccd="079200400003"
    )
    room = _make_room(db_session, name="Suite CO", room_number="501", required_staff=2)
    today = today_local()

    b_guest = _make_booking(
        db_session,
        code="BKGCO01",
        room_id=room.id,
        check_in=today,
        status="CHECKED_IN",
        guest_cccd="079200400099",
    )
    r_g = client.patch(f"/api/v1/staff/bookings/{b_guest.id}/check-out", headers=auth_header(staff))
    assert r_g.status_code == 200 and r_g.json()["status"] == "CHECKED_OUT"
    db_session.expire_all()
    saved_g = db_session.get(Booking, b_guest.id)
    assert saved_g.guest_cccd_encrypted is None
    assert saved_g.guest_phone is None
    assert saved_g.guest_cccd_hash == hash_cccd("079200400099")

    b_std = _make_booking(
        db_session, code="BKSTD01", room_id=room.id, check_in=today, status="CHECKED_IN", user_id=u_std.id
    )
    assert client.patch(f"/api/v1/staff/bookings/{b_std.id}/check-out", headers=auth_header(staff)).status_code == 200
    db_session.expire_all()
    refreshed_std = db_session.get(User, u_std.id)
    assert refreshed_std.completed_stays_count == 1
    assert refreshed_std.tier_stays_counter == 0
    assert refreshed_std.member_tier == "STANDARD"

    for i in range(1, 11):
        b = _make_booking(
            db_session,
            code=f"BKVIP{i:02d}",
            room_id=room.id,
            check_in=today + timedelta(days=i * 3),
            status="CHECKED_IN",
            user_id=u_silver.id,
        )
        r = client.patch(f"/api/v1/staff/bookings/{b.id}/check-out", headers=auth_header(staff))
        assert r.status_code == 200

        db_session.expire_all()
        u = db_session.get(User, u_silver.id)
        assert u.completed_stays_count == i
        if i < 5:
            assert u.member_tier == "SILVER"
            assert u.tier_stays_counter == i
            assert u.vip_reward_count == 0
        elif i == 5:
            assert u.member_tier == "VIP"
            assert u.tier_stays_counter == 0
            assert u.vip_reward_count == 0
        elif i < 10:
            assert u.member_tier == "VIP"
            assert u.tier_stays_counter == i - 5
            assert u.vip_reward_count == 0
        else:
            assert u.member_tier == "VIP"
            assert u.tier_stays_counter == 5
            assert u.vip_reward_count == 1

def test_concurrent_checkout_only_one_succeeds(tmp_path):
    engine, SessionFactory = _make_wal_session_factory(tmp_path, "concurrent_checkout.db")

    with SessionFactory() as db:
        u = User(
            email="race_co@t.vn",
            password_hash=hash_password("Pass@123"),
            full_name="Silver Race",
            role="USER",
            status="ACTIVE",
            member_tier="SILVER",
            completed_stays_count=4,
            tier_stays_counter=4,
            vip_reward_count=0,
        )
        rt = RoomType(name="Race RT", base_price=Decimal("1000000"), max_guests=2, required_staff_count=1)
        db.add_all([u, rt])
        db.flush()
        room = Room(room_number="601", floor=6, room_type_id=rt.id, status="AVAILABLE")
        db.add(room)
        db.flush()
        b = Booking(
            booking_code="BKRACECO1",
            user_id=u.id,
            room_id=room.id,
            check_in=today_local(),
            check_out=today_local() + timedelta(days=1),
            unit_price=Decimal("1000000"),
            discount_percent=10,
            is_vip_reward_applied=False,
            final_price=Decimal("900000"),
            payment_source="WALLET",
            paid_amount=Decimal("900000"),
            status="CHECKED_IN",
        )
        db.add(b)
        db.commit()
        user_id, booking_id = u.id, b.id

    barrier = threading.Barrier(5)

    def worker(_i):
        with SessionFactory() as db:
            barrier.wait()
            try:
                staff_booking_service.check_out_booking(db, booking_id)
                return "OK"
            except AppError as exc:
                return exc.error_code

    with ThreadPoolExecutor(max_workers=5) as ex:
        results = list(ex.map(worker, range(5)))

    assert results.count("OK") == 1
    assert results.count("BOOKING_INVALID_TRANSITION") == 4

    with SessionFactory() as db:
        u_after = db.get(User, user_id)
        assert u_after.completed_stays_count == 5
        assert u_after.member_tier == "VIP"
        assert u_after.tier_stays_counter == 0
    engine.dispose()

def test_concurrent_shift_assignment_respects_capacity(tmp_path):
    engine, SessionFactory = _make_wal_session_factory(tmp_path, "concurrent_shift.db")

    with SessionFactory() as db:
        rt = RoomType(name="Std Race", base_price=Decimal("1000000"), max_guests=2, required_staff_count=1)
        db.add(rt)
        db.flush()
        room = Room(room_number="701", floor=7, room_type_id=rt.id, status="AVAILABLE")
        db.add(room)
        staff_ids = []
        for idx in range(4):
            s = User(
                email=f"race_s{idx}@t.vn",
                password_hash=hash_password("Pass@123"),
                full_name=f"Staff {idx}",
                role="STAFF",
                status="ACTIVE",
            )
            db.add(s)
            db.flush()
            staff_ids.append(s.id)
        db.commit()
        room_id = room.id

    barrier = threading.Barrier(4)

    def worker(staff_id):
        with SessionFactory() as db:
            barrier.wait()
            try:
                shift_service.create_shift_assignment(
                    db,
                    ShiftAssignRequest(
                        room_id=room_id,
                        staff_id=staff_id,
                        work_date=date(2026, 12, 28),
                        shift_type="MORNING",
                    ),
                )
                return "OK"
            except AppError as exc:
                return exc.error_code

    with ThreadPoolExecutor(max_workers=4) as ex:
        results = list(ex.map(worker, staff_ids))

    assert results.count("OK") == 1
    assert results.count("SHIFT_CAPACITY_EXCEEDED") == 3
    engine.dispose()
