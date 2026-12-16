"""Issues #37-#43: Complaints integration tests, Full Operations E2E & Guest PII audit."""
from datetime import timedelta
from decimal import Decimal

from app.core.security import encrypt_cccd, hash_cccd
from app.core.time_utils import now_local, today_local
from app.models import Booking, Room, RoomType, ShiftAssignment
from tests.conftest import auth_header, make_user


def test_complaints_on_duty_staff_submit_48h_wrong_shift_and_admin_resolve(client, db_session):
    """Issues #37-#41: On-duty lookup, Guest/User complaint submit (<=48h), wrong staff 400 & Admin resolve 409."""
    today = today_local()
    now = now_local()

    admin = make_user(db_session, email="c_adm@hms.vn", role="ADMIN", cccd="079000037001")
    rec_on = make_user(db_session, email="c_rec1@hms.vn", role="STAFF", full_name="Le Tan Truc", cccd="079000037002")
    rec_off = make_user(db_session, email="c_rec2@hms.vn", role="STAFF", full_name="Le Tan Ngoai Ca", cccd="079000037003")
    stf_room1 = make_user(db_session, email="c_stf1@hms.vn", role="STAFF", full_name="NV Phong 1", cccd="079000037004")
    stf_room2 = make_user(db_session, email="c_stf2@hms.vn", role="STAFF", full_name="NV Phong 2", cccd="079000037005")
    user = make_user(db_session, email="c_usr@hms.vn", role="USER", cccd="079000037006")

    rt = RoomType(name="Std Cmp", base_price=Decimal("900000"), max_guests=2, required_staff_count=1)
    db_session.add(rt)
    db_session.flush()
    r1 = Room(room_number="C101", floor=1, room_type_id=rt.id, status="AVAILABLE", image_urls=[])
    r2 = Room(room_number="C102", floor=1, room_type_id=rt.id, status="AVAILABLE", image_urls=[])
    db_session.add_all([r1, r2])
    db_session.flush()

    # Shifts: rec_on & stf_room1 on duty today (within stay); rec_off outside stay; stf_room2 on different room
    db_session.add_all(
        [
            ShiftAssignment(room_id=None, staff_id=rec_on.id, duty_role="RECEPTIONIST", work_date=today, shift_type="MORNING"),
            ShiftAssignment(room_id=None, staff_id=rec_off.id, duty_role="RECEPTIONIST", work_date=today + timedelta(days=5), shift_type="MORNING"),
            ShiftAssignment(room_id=r1.id, staff_id=stf_room1.id, duty_role="ROOM_STAFF", work_date=today, shift_type="MORNING"),
            ShiftAssignment(room_id=r2.id, staff_id=stf_room2.id, duty_role="ROOM_STAFF", work_date=today, shift_type="MORNING"),
        ]
    )

    # Booking 1: Guest CHECKED_OUT 12h ago (eligible <= 48h, PII already scrubbed, hash retained!)
    b_guest_ok = Booking(
        booking_code="BKCMPGST1",
        user_id=None,
        room_id=r1.id,
        guest_name="Khach Khieu Nai",
        guest_phone=None,
        guest_cccd_encrypted=None,
        guest_cccd_hash=hash_cccd("079200888111"),
        check_in=today - timedelta(days=1),
        check_out=today,
        unit_price=rt.base_price,
        discount_percent=0,
        is_vip_reward_applied=False,
        final_price=Decimal("900000"),
        payment_source="PAY_AT_HOTEL",
        paid_amount=Decimal("900000"),
        status="CHECKED_OUT",
        checked_out_at=now - timedelta(hours=12),
    )
    # Booking 2: Guest CHECKED_OUT 50h ago (expired > 48h -> 400 COMPLAINT_NOT_ELIGIBLE)
    b_guest_expired = Booking(
        booking_code="BKCMPOLD1",
        user_id=None,
        room_id=r1.id,
        guest_name="Khach Qua Han",
        guest_cccd_hash=hash_cccd("079200888222"),
        check_in=today - timedelta(days=4),
        check_out=today - timedelta(days=3),
        unit_price=rt.base_price,
        discount_percent=0,
        is_vip_reward_applied=False,
        final_price=Decimal("900000"),
        payment_source="PAY_AT_HOTEL",
        paid_amount=Decimal("900000"),
        status="CHECKED_OUT",
        checked_out_at=now - timedelta(hours=50),
    )
    # Booking 3: User CHECKED_IN (eligible with JWT, ignores cccd)
    b_user_ok = Booking(
        booking_code="BKCMPUSR1",
        user_id=user.id,
        room_id=r1.id,
        check_in=today,
        check_out=today + timedelta(days=2),
        unit_price=rt.base_price,
        discount_percent=0,
        is_vip_reward_applied=False,
        final_price=Decimal("1800000"),
        payment_source="WALLET",
        paid_amount=Decimal("1800000"),
        status="CHECKED_IN",
    )
    db_session.add_all([b_guest_ok, b_guest_expired, b_user_ok])
    db_session.commit()

    # 1. Guest lookup on-duty staff (#37) -> returns ONLY rec_on for RECEPTIONIST, stf_room1 for STAFF
    r_rec = client.post(
        "/api/v1/complaints/on-duty-staff",
        json={"bookingCode": "BKCMPGST1", "cccd": "079200888111", "targetType": "RECEPTIONIST"},
    )
    assert r_rec.status_code == 200
    assert [x["id"] for x in r_rec.json()["data"]] == [rec_on.id]

    r_stf = client.post(
        "/api/v1/complaints/on-duty-staff",
        json={"bookingCode": "BKCMPGST1", "cccd": "079200888111", "targetType": "STAFF"},
    )
    assert r_stf.status_code == 200
    assert [x["id"] for x in r_stf.json()["data"]] == [stf_room1.id]

    # 2. > 48h checkout -> 400 COMPLAINT_NOT_ELIGIBLE
    r_old = client.post(
        "/api/v1/complaints",
        json={
            "bookingCode": "BKCMPOLD1",
            "cccd": "079200888222",
            "targetType": "ROOM",
            "reason": "Khiếu nại quá hạn 48 giờ sau checkout",
        },
    )
    assert r_old.status_code == 400 and r_old.json()["errorCode"] == "COMPLAINT_NOT_ELIGIBLE"

    # 3. Complaining about off-duty receptionist or wrong-room staff -> 400 COMPLAINT_NOT_ELIGIBLE
    r_wrong_rec = client.post(
        "/api/v1/complaints",
        json={
            "bookingCode": "BKCMPGST1",
            "cccd": "079200888111",
            "targetType": "RECEPTIONIST",
            "targetStaffId": rec_off.id,
            "reason": "Lễ tân không trực trong khoảng lưu trú",
        },
    )
    assert r_wrong_rec.status_code == 400 and r_wrong_rec.json()["errorCode"] == "COMPLAINT_NOT_ELIGIBLE"

    r_wrong_stf = client.post(
        "/api/v1/complaints",
        json={
            "bookingCode": "BKCMPGST1",
            "cccd": "079200888111",
            "targetType": "STAFF",
            "targetStaffId": stf_room2.id,
            "reason": "Nhân viên trực phòng khác",
        },
    )
    assert r_wrong_stf.status_code == 400 and r_wrong_stf.json()["errorCode"] == "COMPLAINT_NOT_ELIGIBLE"

    # 4. Valid Guest complaint on STAFF + Valid User complaint on ROOM (JWT ignores cccd) (#38)
    r_g_ok = client.post(
        "/api/v1/complaints",
        json={
            "bookingCode": "BKCMPGST1",
            "cccd": "079200888111",
            "targetType": "STAFF",
            "targetStaffId": stf_room1.id,
            "reason": "Dọn phòng hơi trễ so với lịch hẹn",
        },
    )
    assert r_g_ok.status_code == 201 and r_g_ok.json()["status"] == "OPEN"

    usr_hdr = auth_header(user)
    r_u_ok = client.post(
        "/api/v1/complaints",
        headers=usr_hdr,
        json={
            "bookingCode": "BKCMPUSR1",
            "targetType": "ROOM",
            "reason": "Điều hòa phòng kêu nhẹ vào ban đêm",
        },
    )
    assert r_u_ok.status_code == 201
    u_cmp_id = r_u_ok.json()["id"]

    # 5. User lists own complaints (#39)
    r_me = client.get("/api/v1/complaints/me", headers=usr_hdr)
    assert r_me.status_code == 200 and r_me.json()["meta"]["total"] == 1

    # 6. Admin lists & resolves complaints (#40)
    adm_hdr = auth_header(admin)
    r_adm_list = client.get(f"/api/v1/admin/complaints?roomId={r1.id}", headers=adm_hdr)
    assert r_adm_list.status_code == 200 and r_adm_list.json()["meta"]["total"] == 2

    # Missing adminResponse for RESOLVED -> 400 VALIDATION_ERROR
    r_bad_res = client.patch(
        f"/api/v1/admin/complaints/{u_cmp_id}/resolve",
        headers=adm_hdr,
        json={"status": "RESOLVED"},
    )
    assert r_bad_res.status_code == 400 and r_bad_res.json()["errorCode"] == "VALIDATION_ERROR"

    # OPEN -> IN_PROGRESS -> RESOLVED
    r_prog = client.patch(
        f"/api/v1/admin/complaints/{u_cmp_id}/resolve",
        headers=adm_hdr,
        json={"status": "IN_PROGRESS", "adminResponse": "Đang cử kỹ thuật kiểm tra"},
    )
    assert r_prog.status_code == 200 and r_prog.json()["status"] == "IN_PROGRESS"

    r_done = client.patch(
        f"/api/v1/admin/complaints/{u_cmp_id}/resolve",
        headers=adm_hdr,
        json={"status": "RESOLVED", "adminResponse": "Đã bảo trì và thay lọc điều hòa"},
    )
    assert r_done.status_code == 200 and r_done.json()["status"] == "RESOLVED"

    # Transitioning closed RESOLVED complaint -> 409 COMPLAINT_INVALID_TRANSITION
    r_closed = client.patch(
        f"/api/v1/admin/complaints/{u_cmp_id}/resolve",
        headers=adm_hdr,
        json={"status": "REJECTED", "adminResponse": "Đổi ý"},
    )
    assert r_closed.status_code == 409 and r_closed.json()["errorCode"] == "COMPLAINT_INVALID_TRANSITION"

    # User sees adminResponse on /complaints/me
    r_me2 = client.get("/api/v1/complaints/me?status=RESOLVED", headers=usr_hdr)
    assert r_me2.json()["data"][0]["adminResponse"] == "Đã bảo trì và thay lọc điều hòa"


def test_e2e_full_operations_deposit_5_stays_vip_reward_complaint_and_stats(client, db_session):
    """Issue #42: Complete operational E2E from deposit -> SILVER -> 5 stays VIP -> VIP reward -> complaint -> stats."""
    today = today_local()
    admin = make_user(db_session, email="fe_adm@hms.vn", role="ADMIN", cccd="079000042001")
    staff = make_user(db_session, email="fe_stf@hms.vn", role="STAFF", cccd="079000042002")
    adm_hdr = auth_header(admin)
    stf_hdr = auth_header(staff)

    rt_std = RoomType(name="E2E Std", base_price=Decimal("1000000"), max_guests=2, required_staff_count=1)
    rt_vip = RoomType(name="E2E VIP", base_price=Decimal("4000000"), max_guests=4, required_staff_count=2)
    db_session.add_all([rt_std, rt_vip])
    db_session.flush()
    r_std = Room(room_number="E101", floor=1, room_type_id=rt_std.id, status="AVAILABLE", image_urls=[])
    r_vip = Room(room_number="E301", floor=3, room_type_id=rt_vip.id, status="AVAILABLE", image_urls=[])
    db_session.add_all([r_std, r_vip])
    db_session.commit()

    # 1. Register new member & login
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "e2e_hero@hms.vn",
            "password": "Hero@123",
            "fullName": "Hero Member",
            "phone": "0907778889",
            "cccd": "079200777889",
        },
    )
    assert reg.status_code == 201
    tok = client.post("/api/v1/auth/login", json={"email": "e2e_hero@hms.vn", "password": "Hero@123"}).json()["accessToken"]
    u_hdr = {"Authorization": f"Bearer {tok}"}

    # 2. Deposit 5,000,000 -> Admin approve -> auto upgrades STANDARD -> SILVER
    dep = client.post("/api/v1/wallet/deposits", headers=u_hdr, json={"amount": 5000000}).json()
    assert client.patch(f"/api/v1/admin/wallet/deposits/{dep['id']}/approve", headers=adm_hdr).status_code == 200
    me = client.get("/api/v1/users/me", headers=u_hdr).json()
    assert me["memberTier"] == "SILVER" and Decimal(str(me["walletBalance"])) == Decimal("5000000.00")

    # 3. Complete 5 check-outs as SILVER -> auto upgrades to VIP (tier_stays_counter resets to 0)
    hero_id = me["id"]
    for i in range(5):
        b = Booking(
            booking_code=f"E2ESIL{i+1}",
            user_id=hero_id,
            room_id=r_std.id,
            check_in=today,
            check_out=today + timedelta(days=1),
            unit_price=Decimal("1000000"),
            discount_percent=10,
            is_vip_reward_applied=False,
            final_price=Decimal("900000"),
            payment_source="WALLET",
            paid_amount=Decimal("900000"),
            status="CHECKED_IN",
            checked_in_by=staff.id,
        )
        db_session.add(b)
        db_session.commit()
        assert client.patch(f"/api/v1/staff/bookings/{b.id}/check-out", headers=stf_hdr).status_code == 200

    me_vip = client.get("/api/v1/users/me", headers=u_hdr).json()
    assert me_vip["memberTier"] == "VIP" and me_vip["tierStaysCounter"] == 0 and me_vip["completedStaysCount"] == 5

    # 4. Complete 5 check-outs as VIP -> earns +1 VIP reward (and let's earn 2 by completing 10 stays, or 5 -> 1 reward)
    for i in range(10):
        b = Booking(
            booking_code=f"E2EVIP{i+1:02d}",
            user_id=hero_id,
            room_id=r_std.id,
            check_in=today,
            check_out=today + timedelta(days=1),
            unit_price=Decimal("1000000"),
            discount_percent=20,
            is_vip_reward_applied=False,
            final_price=Decimal("800000"),
            payment_source="WALLET",
            paid_amount=Decimal("800000"),
            status="CHECKED_IN",
            checked_in_by=staff.id,
        )
        db_session.add(b)
        db_session.commit()
        assert client.patch(f"/api/v1/staff/bookings/{b.id}/check-out", headers=stf_hdr).status_code == 200

    me_rew = client.get("/api/v1/users/me", headers=u_hdr).json()
    assert me_rew["vipRewardCount"] == 2

    # 5. Use 1st VIP reward on normal room (100% free = 0đ, CONFIRMED) & 2nd VIP reward on VIP room (50% = 2,000,000đ)
    b_free = client.post(
        "/api/v1/bookings",
        headers=u_hdr,
        json={
            "roomId": r_std.id,
            "checkIn": today.isoformat(),
            "checkOut": (today + timedelta(days=1)).isoformat(),
            "paymentSource": "WALLET",
            "useVipReward": True,
        },
    )
    assert b_free.status_code == 201 and Decimal(str(b_free.json()["finalPrice"])) == Decimal("0.00")

    b_half = client.post(
        "/api/v1/bookings",
        headers=u_hdr,
        json={
            "roomId": r_vip.id,
            "checkIn": today.isoformat(),
            "checkOut": (today + timedelta(days=1)).isoformat(),
            "paymentSource": "WALLET",
            "useVipReward": True,
        },
    )
    assert b_half.status_code == 201 and Decimal(str(b_half.json()["finalPrice"])) == Decimal("2000000.00")

    # 6. Check-in VIP room -> Submit complaint -> Admin resolves -> Check-out -> Check stats
    ci = client.patch(
        f"/api/v1/staff/bookings/{b_half.json()['id']}/check-in",
        headers=stf_hdr,
        json={"verifiedCccd": "079200777889", "collectCashAtCounter": False},
    )
    assert ci.status_code == 200

    cmp_res = client.post(
        "/api/v1/complaints",
        headers=u_hdr,
        json={
            "bookingCode": b_half.json()["bookingCode"],
            "targetType": "ROOM",
            "reason": "Ánh sáng đèn ngủ hơi tối",
        },
    )
    assert cmp_res.status_code == 201
    assert (
        client.patch(
            f"/api/v1/admin/complaints/{cmp_res.json()['id']}/resolve",
            headers=adm_hdr,
            json={"status": "RESOLVED", "adminResponse": "Đã thay bóng đèn mới"},
        ).status_code
        == 200
    )
    assert client.patch(f"/api/v1/staff/bookings/{b_half.json()['id']}/check-out", headers=stf_hdr).status_code == 200

    stats = client.get(
        f"/api/v1/admin/statistics/revenue?fromDate={today.isoformat()}&toDate={today.isoformat()}",
        headers=adm_hdr,
    )
    assert stats.status_code == 200 and stats.json()["summary"]["totalComplaints"] == 1


def test_guest_pii_scrubbed_across_all_4_terminal_states(client, db_session):
    """Issue #43: Verify guest_cccd_encrypted & guest_phone are NULL after CANCELLED, REJECTED, CHECKED_OUT, NO_SHOW."""
    today = today_local()
    admin = make_user(db_session, email="pii_adm@hms.vn", role="ADMIN", cccd="079000043001")
    staff = make_user(db_session, email="pii_stf@hms.vn", role="STAFF", cccd="079000043002")
    adm_hdr = auth_header(admin)
    stf_hdr = auth_header(staff)

    rt = RoomType(name="PII Room", base_price=Decimal("1000000"), max_guests=2, required_staff_count=1)
    db_session.add(rt)
    db_session.flush()
    rooms = [
        Room(room_number=f"P10{i}", floor=1, room_type_id=rt.id, status="AVAILABLE", image_urls=[])
        for i in range(1, 5)
    ]
    db_session.add_all(rooms)
    db_session.flush()

    def _make_guest_booking(code, room, ci, co, status, cccd):
        b = Booking(
            booking_code=code,
            user_id=None,
            room_id=room.id,
            guest_name=f"Guest {code}",
            guest_phone="0912345678",
            guest_cccd_encrypted=encrypt_cccd(cccd),
            guest_cccd_hash=hash_cccd(cccd),
            check_in=ci,
            check_out=co,
            unit_price=rt.base_price,
            discount_percent=0,
            is_vip_reward_applied=False,
            final_price=Decimal("1000000"),
            payment_source="PAY_AT_HOTEL",
            paid_amount=Decimal("0"),
            status=status,
        )
        db_session.add(b)
        db_session.flush()
        return b

    b_cancel = _make_guest_booking("PIICANC", rooms[0], today + timedelta(days=2), today + timedelta(days=3), "PENDING", "079200430001")
    b_reject = _make_guest_booking("PIIREJT", rooms[1], today + timedelta(days=2), today + timedelta(days=3), "PENDING", "079200430002")
    b_out = _make_guest_booking("PIICOUT", rooms[2], today, today + timedelta(days=1), "CHECKED_IN", "079200430003")
    b_noshow = _make_guest_booking("PIINOSH", rooms[3], today - timedelta(days=1), today + timedelta(days=1), "APPROVED", "079200430004")
    db_session.commit()

    # Execute all 4 terminal transitions
    assert client.patch(f"/api/v1/bookings/guest/{b_cancel.booking_code}/cancel", json={"guestCccd": "079200430001"}).status_code == 200
    assert client.patch(f"/api/v1/admin/bookings/{b_reject.id}/reject", headers=adm_hdr, json={"rejectReason": "Hết phòng"}).status_code == 200
    assert client.patch(f"/api/v1/staff/bookings/{b_out.id}/check-out", headers=stf_hdr).status_code == 200
    assert client.patch(f"/api/v1/staff/bookings/{b_noshow.id}/no-show", headers=stf_hdr).status_code == 200

    db_session.expire_all()
    for b_id, expected_status in (
        (b_cancel.id, "CANCELLED"),
        (b_reject.id, "REJECTED"),
        (b_out.id, "CHECKED_OUT"),
        (b_noshow.id, "NO_SHOW"),
    ):
        row = db_session.get(Booking, b_id)
        assert row.status == expected_status
        assert row.guest_cccd_encrypted is None, f"{expected_status} leaked guest_cccd_encrypted!"
        assert row.guest_phone is None, f"{expected_status} leaked guest_phone!"
        assert row.guest_cccd_hash is not None and len(row.guest_cccd_hash) == 64
