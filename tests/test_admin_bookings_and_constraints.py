"""Issues #31-#36: Integration, edge-case, DB constraint & E2E tests for Admin Bookings & Rooms."""
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.security import encrypt_cccd, hash_cccd
from app.core.time_utils import today_local
from app.models import Booking, Room, RoomType
from tests.conftest import auth_header, make_user


def _setup_rooms(db):
    rt_std = RoomType(
        name="Std M3",
        base_price=Decimal("1000000.00"),
        max_guests=2,
        area_sqm=Decimal("28.00"),
        required_staff_count=1,
    )
    rt_vip = RoomType(
        name="VIP M3",
        base_price=Decimal("3000000.00"),
        max_guests=4,
        area_sqm=Decimal("80.00"),
        required_staff_count=2,
    )
    db.add_all([rt_std, rt_vip])
    db.flush()
    r1 = Room(room_number="M301", floor=3, room_type_id=rt_std.id, status="AVAILABLE", image_urls=[])
    r2 = Room(room_number="M302", floor=3, room_type_id=rt_vip.id, status="AVAILABLE", image_urls=[])
    db.add_all([r1, r2])
    db.commit()
    db.refresh(r1)
    db.refresh(r2)
    return rt_std, rt_vip, r1, r2


def test_admin_bookings_list_detail_approve_reject_conflicts_and_expired(client, db_session):
    today = today_local()
    admin = make_user(db_session, email="ab_adm@hms.vn", role="ADMIN", cccd="079000031001")
    staff = make_user(db_session, email="ab_stf@hms.vn", role="STAFF", cccd="079000031002")
    user = make_user(db_session, email="ab_usr@hms.vn", role="USER", cccd="079000031003")
    rt_std, _, r1, _ = _setup_rooms(db_session)

    # 1. RBAC checks
    assert client.get("/api/v1/admin/bookings").status_code == 401
    assert client.get("/api/v1/admin/bookings", headers=auth_header(user)).status_code == 403
    assert client.get("/api/v1/admin/bookings", headers=auth_header(staff)).status_code == 403

    # 2. Two overlapping PENDING bookings on same room (d+2 -> d+4)
    ci = (today + timedelta(days=2)).isoformat()
    co = (today + timedelta(days=4)).isoformat()
    b1 = client.post(
        "/api/v1/bookings/guest",
        json={
            "roomId": r1.id,
            "checkIn": ci,
            "checkOut": co,
            "guestName": "Guest One",
            "guestPhone": "0901111111",
            "guestCccd": "079200111111",
        },
    )
    assert b1.status_code == 201
    b1_id = b1.json()["id"]

    b2 = client.post(
        "/api/v1/bookings/guest",
        json={
            "roomId": r1.id,
            "checkIn": ci,
            "checkOut": co,
            "guestName": "Guest Two",
            "guestPhone": "0902222222",
            "guestCccd": "079200222222",
        },
    )
    assert b2.status_code == 201
    b2_id = b2.json()["id"]

    # Overdue PENDING booking (check_in = yesterday) -> approve must return 409 BOOKING_EXPIRED
    b_expired = Booking(
        booking_code="BKEXP001",
        user_id=None,
        room_id=r1.id,
        guest_name="Late Guest",
        guest_phone="0903333333",
        guest_cccd_encrypted=encrypt_cccd("079200333333"),
        guest_cccd_hash=hash_cccd("079200333333"),
        check_in=today - timedelta(days=1),
        check_out=today + timedelta(days=1),
        unit_price=rt_std.base_price,
        discount_percent=0,
        is_vip_reward_applied=False,
        final_price=Decimal("2000000.00"),
        payment_source="PAY_AT_HOTEL",
        paid_amount=Decimal("0.00"),
        status="PENDING",
    )
    db_session.add(b_expired)
    db_session.commit()

    adm_hdr = auth_header(admin)

    # Admin list & detail (A06, A07)
    r_list = client.get(f"/api/v1/admin/bookings?status=PENDING&roomId={r1.id}", headers=adm_hdr)
    assert r_list.status_code == 200 and r_list.json()["meta"]["total"] == 3

    r_det = client.get(f"/api/v1/admin/bookings/{b1_id}", headers=adm_hdr)
    assert r_det.status_code == 200 and r_det.json()["guestName"] == "Guest One"
    assert client.get("/api/v1/admin/bookings/999999", headers=adm_hdr).status_code == 404

    # Approve booking 1 -> 200 APPROVED; approve overlapping booking 2 -> 409 BOOKING_ROOM_CONFLICT (QT1)
    r_app1 = client.patch(f"/api/v1/admin/bookings/{b1_id}/approve", headers=adm_hdr)
    assert r_app1.status_code == 200 and r_app1.json()["status"] == "APPROVED"

    r_app2 = client.patch(f"/api/v1/admin/bookings/{b2_id}/approve", headers=adm_hdr)
    assert r_app2.status_code == 409 and r_app2.json()["errorCode"] == "BOOKING_ROOM_CONFLICT"

    # Approve expired PENDING -> 409 BOOKING_EXPIRED
    r_exp = client.patch(f"/api/v1/admin/bookings/{b_expired.id}/approve", headers=adm_hdr)
    assert r_exp.status_code == 409 and r_exp.json()["errorCode"] == "BOOKING_EXPIRED"

    # Reject requires non-empty rejectReason
    r_rej_bad = client.patch(f"/api/v1/admin/bookings/{b2_id}/reject", headers=adm_hdr, json={"rejectReason": "  "})
    assert r_rej_bad.status_code == 400 and r_rej_bad.json()["errorCode"] == "VALIDATION_ERROR"

    # Reject booking 2 -> REJECTED + Guest PII scrubbed, hash retained
    r_rej_ok = client.patch(
        f"/api/v1/admin/bookings/{b2_id}/reject",
        headers=adm_hdr,
        json={"rejectReason": "Phòng đã được xác nhận cho đơn trước"},
    )
    assert r_rej_ok.status_code == 200
    assert r_rej_ok.json()["status"] == "REJECTED"
    assert r_rej_ok.json()["guestPhone"] is None

    db_session.expire_all()
    b2_db = db_session.get(Booking, b2_id)
    assert b2_db.guest_cccd_encrypted is None
    assert b2_db.guest_phone is None
    assert b2_db.guest_cccd_hash is not None

    # Double reject -> 409 BOOKING_INVALID_TRANSITION
    r_rej_again = client.patch(
        f"/api/v1/admin/bookings/{b2_id}/reject",
        headers=adm_hdr,
        json={"rejectReason": "Thử từ chối lại"},
    )
    assert r_rej_again.status_code == 409 and r_rej_again.json()["errorCode"] == "BOOKING_INVALID_TRANSITION"


def test_room_availability_edge_cases_and_db_constraints_qt6(client, db_session):
    """Issues #34 & #36: Non-holding statuses release room; back-to-back dates OK; DB CHECK/RESTRICT active."""
    today = today_local()
    rt_std, _, r1, _ = _setup_rooms(db_session)

    d1 = today + timedelta(days=5)
    d2 = today + timedelta(days=7)
    d3 = today + timedelta(days=9)

    # Non-holding bookings (NO_SHOW, CANCELLED, REJECTED) must NOT block availability
    for idx, st in enumerate(("NO_SHOW", "CANCELLED", "REJECTED"), 1):
        db_session.add(
            Booking(
                booking_code=f"BKNH0{idx}",
                user_id=None,
                room_id=r1.id,
                guest_name="Non Holding",
                guest_cccd_hash=hash_cccd(f"07920044444{idx}"),
                check_in=d1,
                check_out=d2,
                unit_price=rt_std.base_price,
                discount_percent=0,
                is_vip_reward_applied=False,
                final_price=Decimal("2000000.00"),
                payment_source="PAY_AT_HOTEL",
                paid_amount=Decimal("0.00"),
                status=st,
                reject_reason="Hết phòng" if st == "REJECTED" else None,
            )
        )
    # Holding booking on [d1, d2)
    db_session.add(
        Booking(
            booking_code="BKHOLD1",
            user_id=None,
            room_id=r1.id,
            guest_name="Holding Guest",
            guest_cccd_hash=hash_cccd("079200444499"),
            check_in=d1,
            check_out=d2,
            unit_price=rt_std.base_price,
            discount_percent=0,
            is_vip_reward_applied=False,
            final_price=Decimal("2000000.00"),
            payment_source="PAY_AT_HOTEL",
            paid_amount=Decimal("0.00"),
            status="APPROVED",
        )
    )
    db_session.commit()

    # Overlap [d1, d2) -> NOT available; back-to-back [d2, d3) -> AVAILABLE!
    r_ov = client.get(f"/api/v1/rooms/{r1.id}/availability?checkIn={d1.isoformat()}&checkOut={d2.isoformat()}")
    assert r_ov.status_code == 200 and r_ov.json()["available"] is False and len(r_ov.json()["conflictingRanges"]) == 1

    r_b2b = client.get(f"/api/v1/rooms/{r1.id}/availability?checkIn={d2.isoformat()}&checkOut={d3.isoformat()}")
    assert r_b2b.status_code == 200 and r_b2b.json()["available"] is True

    # Public search excludes r1 on [d1, d2) and includes r1 on [d2, d3)
    s_ov = client.get(f"/api/v1/rooms?checkIn={d1.isoformat()}&checkOut={d2.isoformat()}")
    assert r1.id not in [x["id"] for x in s_ov.json()["data"]]
    s_b2b = client.get(f"/api/v1/rooms?checkIn={d2.isoformat()}&checkOut={d3.isoformat()}")
    assert r1.id in [x["id"] for x in s_b2b.json()["data"]]

    # Issue #36 DB CHECK constraints: area_sqm <= 0, REJECTED without reject_reason, ON DELETE RESTRICT
    db_session.add(RoomType(name="Bad Area", base_price=Decimal("500000"), max_guests=1, area_sqm=Decimal("-5")))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    db_session.add(
        Booking(
            booking_code="BKBADREJ",
            user_id=None,
            room_id=r1.id,
            guest_name="Bad Reject",
            check_in=d2,
            check_out=d3,
            unit_price=rt_std.base_price,
            discount_percent=0,
            is_vip_reward_applied=False,
            final_price=Decimal("2000000.00"),
            payment_source="PAY_AT_HOTEL",
            paid_amount=Decimal("0.00"),
            status="REJECTED",
            reject_reason=None,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_e2e_booking_lifecycle_guest_user_approve_cancel_refund(client, db_session):
    """Issue #35: Closed-loop E2E booking lifecycle for Guest & VIP User."""
    today = today_local()
    admin = make_user(db_session, email="e2e_adm@hms.vn", role="ADMIN", cccd="079000035001")
    vip = make_user(
        db_session,
        email="e2e_vip@hms.vn",
        role="USER",
        tier="VIP",
        wallet="10000000.00",
        cccd="079000035002",
    )
    vip.vip_reward_count = 1
    db_session.commit()
    _, _, r_std, r_vip = _setup_rooms(db_session)

    adm_hdr = auth_header(admin)
    vip_hdr = auth_header(vip)

    # 1. Guest books -> Admin approves -> Guest cancels before check-in (PII wiped)
    d1 = (today + timedelta(days=3)).isoformat()
    d2 = (today + timedelta(days=5)).isoformat()
    gb = client.post(
        "/api/v1/bookings/guest",
        json={
            "roomId": r_std.id,
            "checkIn": d1,
            "checkOut": d2,
            "guestName": "E2E Guest",
            "guestPhone": "0905556667",
            "guestCccd": "079200555667",
        },
    ).json()
    assert client.patch(f"/api/v1/admin/bookings/{gb['id']}/approve", headers=adm_hdr).status_code == 200
    gc = client.patch(
        f"/api/v1/bookings/guest/{gb['bookingCode']}/cancel",
        json={"guestCccd": "079200555667", "cancelReason": "Đổi kế hoạch"},
    )
    assert gc.status_code == 200 and gc.json()["status"] == "CANCELLED" and gc.json()["guestPhone"] is None

    # 2. VIP books VIP room using reward (50% off via wallet) -> CONFIRMED -> cancels -> full refund + reward restored
    vb = client.post(
        "/api/v1/bookings",
        headers=vip_hdr,
        json={
            "roomId": r_vip.id,
            "checkIn": d1,
            "checkOut": d2,
            "paymentSource": "WALLET",
            "useVipReward": True,
        },
    )
    assert vb.status_code == 201 and vb.json()["status"] == "CONFIRMED"
    assert Decimal(str(vb.json()["finalPrice"])) == Decimal("3000000.00")

    me_mid = client.get("/api/v1/users/me", headers=vip_hdr).json()
    assert Decimal(str(me_mid["walletBalance"])) == Decimal("7000000.00") and me_mid["vipRewardCount"] == 0

    vc = client.patch(f"/api/v1/bookings/me/{vb.json()['id']}/cancel", headers=vip_hdr, json={"cancelReason": "Hủy"})
    assert vc.status_code == 200 and vc.json()["status"] == "CANCELLED"

    me_end = client.get("/api/v1/users/me", headers=vip_hdr).json()
    assert Decimal(str(me_end["walletBalance"])) == Decimal("10000000.00") and me_end["vipRewardCount"] == 1
