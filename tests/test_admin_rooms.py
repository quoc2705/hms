"""Issue #11: Unit & Integration tests for Admin Rooms CRUD (A05, QT6, D5)."""
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError

from app.core.time_utils import today_local
from app.models import Amenity, Booking, Room, RoomType, ShiftAssignment
from tests.conftest import auth_header, make_user


def test_admin_rooms_crud_rbac_filters_amenities_and_qt6_delete_protection(client, db_session):
    admin = make_user(db_session, email="rm_adm@hms.vn", role="ADMIN", cccd="079000001101")
    staff = make_user(db_session, email="rm_stf@hms.vn", role="STAFF", cccd="079000001102")
    user = make_user(db_session, email="rm_usr@hms.vn", role="USER", cccd="079000001103")

    rt_std = RoomType(
        name="Standard Bamboo",
        base_price=Decimal("1000000.00"),
        max_guests=2,
        required_staff_count=1,
    )
    rt_vip = RoomType(
        name="VIP Bamboo Villa",
        base_price=Decimal("3500000.00"),
        max_guests=4,
        required_staff_count=2,
    )
    am_wifi = Amenity(name="Wi-Fi", icon="wifi")
    am_bath = Amenity(name="Bồn tắm gỗ", icon="bath")
    db_session.add_all([rt_std, rt_vip, am_wifi, am_bath])
    db_session.commit()

    payload = {
        "roomNumber": "101",
        "floor": 1,
        "roomTypeId": rt_std.id,
        "status": "AVAILABLE",
        "description": "Phòng tầng 1 hướng vườn tre",
        "imageUrls": ["/uploads/rooms/101.jpg"],
        "amenityIds": [am_wifi.id, am_bath.id, am_wifi.id],  # duplicate ID should be deduplicated
    }

    # 1. RBAC: unauthenticated -> 401, USER/STAFF -> 403 on all 4 Admin Room endpoints
    assert client.get("/api/v1/admin/rooms").status_code == 401
    assert client.post("/api/v1/admin/rooms", json=payload).status_code == 401
    for non_admin in (user, staff):
        hdr = auth_header(non_admin)
        assert client.get("/api/v1/admin/rooms", headers=hdr).status_code == 403
        assert client.post("/api/v1/admin/rooms", headers=hdr, json=payload).status_code == 403
        assert client.patch("/api/v1/admin/rooms/1", headers=hdr, json={"floor": 2}).status_code == 403
        assert client.delete("/api/v1/admin/rooms/1", headers=hdr).status_code == 403

    admin_hdr = auth_header(admin)

    # 2. Validation (400) & Foreign Key Not Found (404)
    r_blank = client.post("/api/v1/admin/rooms", headers=admin_hdr, json={**payload, "roomNumber": "   "})
    assert r_blank.status_code == 400 and r_blank.json()["errorCode"] == "VALIDATION_ERROR"

    r_floor = client.post("/api/v1/admin/rooms", headers=admin_hdr, json={**payload, "floor": 0})
    assert r_floor.status_code == 400 and r_floor.json()["errorCode"] == "VALIDATION_ERROR"

    r_status = client.post("/api/v1/admin/rooms", headers=admin_hdr, json={**payload, "status": "BOOKED"})
    assert r_status.status_code == 400 and r_status.json()["errorCode"] == "VALIDATION_ERROR"

    r_no_rt = client.post("/api/v1/admin/rooms", headers=admin_hdr, json={**payload, "roomTypeId": 999999})
    assert r_no_rt.status_code == 404 and r_no_rt.json()["errorCode"] == "RESOURCE_NOT_FOUND"

    r_no_am = client.post("/api/v1/admin/rooms", headers=admin_hdr, json={**payload, "amenityIds": [999999]})
    assert r_no_am.status_code == 404 and r_no_am.json()["errorCode"] == "RESOURCE_NOT_FOUND"

    # 3. Admin Create Room (201) + Duplicate roomNumber case-insensitive (409 RESOURCE_IN_USE)
    r_c1 = client.post("/api/v1/admin/rooms", headers=admin_hdr, json=payload)
    assert r_c1.status_code == 201
    room1 = r_c1.json()
    assert room1["roomNumber"] == "101"
    assert room1["roomType"]["name"] == "Standard Bamboo"
    assert sorted(a["name"] for a in room1["amenities"]) == ["Bồn tắm gỗ", "Wi-Fi"]
    room1_id = room1["id"]

    r_dup = client.post(
        "/api/v1/admin/rooms",
        headers=admin_hdr,
        json={**payload, "roomNumber": "  101  "},
    )
    assert r_dup.status_code == 409 and r_dup.json()["errorCode"] == "RESOURCE_IN_USE"

    # Create a second room directly in MAINTENANCE status
    r_c2 = client.post(
        "/api/v1/admin/rooms",
        headers=admin_hdr,
        json={
            "roomNumber": "301A",
            "floor": 3,
            "roomTypeId": rt_vip.id,
            "status": "MAINTENANCE",
            "description": "Đang bảo trì điều hòa",
            "amenityIds": [am_wifi.id],
        },
    )
    assert r_c2.status_code == 201
    room2_id = r_c2.json()["id"]

    # 4. GET /api/v1/admin/rooms returns BOTH AVAILABLE and MAINTENANCE + filters + meta + no N+1
    query_count = 0

    def count_sql(_conn, _cursor, _stmt, _params, _ctx, _many):
        nonlocal query_count
        query_count += 1

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", count_sql)
    try:
        r_all = client.get("/api/v1/admin/rooms?sort=basePrice,desc", headers=admin_hdr)
    finally:
        event.remove(engine, "before_cursor_execute", count_sql)

    assert r_all.status_code == 200
    assert [r["roomNumber"] for r in r_all.json()["data"]] == ["301A", "101"]
    assert r_all.json()["meta"] == {"page": 1, "size": 20, "total": 2, "totalPages": 1}
    assert query_count <= 6

    r_maint = client.get("/api/v1/admin/rooms?status=MAINTENANCE", headers=admin_hdr)
    assert r_maint.status_code == 200
    assert [r["roomNumber"] for r in r_maint.json()["data"]] == ["301A"]

    r_floor3 = client.get(f"/api/v1/admin/rooms?floor=3&roomTypeId={rt_vip.id}", headers=admin_hdr)
    assert r_floor3.status_code == 200
    assert [r["roomNumber"] for r in r_floor3.json()["data"]] == ["301A"]

    r_kw = client.get("/api/v1/admin/rooms?keyword=bảo trì", headers=admin_hdr)
    assert r_kw.status_code == 200
    assert [r["roomNumber"] for r in r_kw.json()["data"]] == ["301A"]

    # 5. PATCH /api/v1/admin/rooms/{id}: update info & amenities, duplicate check (409), 404
    assert client.patch("/api/v1/admin/rooms/999999", headers=admin_hdr, json={"floor": 5}).status_code == 404
    assert (
        client.patch(
            f"/api/v1/admin/rooms/{room1_id}",
            headers=admin_hdr,
            json={"roomNumber": "301a"},
        ).status_code
        == 409
    )

    r_upd = client.patch(
        f"/api/v1/admin/rooms/{room1_id}",
        headers=admin_hdr,
        json={"description": "Đã nâng cấp nội thất", "amenityIds": [am_wifi.id]},
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["description"] == "Đã nâng cấp nội thất"
    assert [a["name"] for a in r_upd.json()["amenities"]] == ["Wi-Fi"]

    # 6. QT6 & D5: Room that has EVER had a booking (even CANCELLED/CHECKED_OUT) CANNOT be deleted -> 409 RESOURCE_IN_USE
    today = today_local()
    bk = Booking(
        booking_code="BK110001",
        user_id=user.id,
        room_id=room1_id,
        check_in=today + timedelta(days=1),
        check_out=today + timedelta(days=2),
        unit_price=Decimal("1000000.00"),
        final_price=Decimal("1000000.00"),
        payment_source="PAY_AT_HOTEL",
        status="CANCELLED",
    )
    db_session.add(bk)
    db_session.commit()

    r_del_booked = client.delete(f"/api/v1/admin/rooms/{room1_id}", headers=admin_hdr)
    assert r_del_booked.status_code == 409
    assert r_del_booked.json()["errorCode"] == "RESOURCE_IN_USE"

    # DB-level FK ON DELETE RESTRICT also protects rooms referenced by bookings
    room1_obj = db_session.get(Room, room1_id)
    db_session.delete(room1_obj)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Instead of hard-deleting, Admin transitions room1 to MAINTENANCE
    r_to_maint = client.patch(
        f"/api/v1/admin/rooms/{room1_id}",
        headers=admin_hdr,
        json={"status": "MAINTENANCE"},
    )
    assert r_to_maint.status_code == 200 and r_to_maint.json()["status"] == "MAINTENANCE"

    # Room with ShiftAssignment is also protected from hard delete -> 409 RESOURCE_IN_USE
    shift = ShiftAssignment(
        room_id=room2_id,
        staff_id=staff.id,
        duty_role="ROOM_STAFF",
        work_date=today,
        shift_type="MORNING",
    )
    db_session.add(shift)
    db_session.commit()

    r_del_shifted = client.delete(f"/api/v1/admin/rooms/{room2_id}", headers=admin_hdr)
    assert r_del_shifted.status_code == 409 and r_del_shifted.json()["errorCode"] == "RESOURCE_IN_USE"

    # Create an unused room 202 and verify DELETE succeeds (200) while keeping Amenity intact
    r_c3 = client.post(
        "/api/v1/admin/rooms",
        headers=admin_hdr,
        json={"roomNumber": "202", "floor": 2, "roomTypeId": rt_std.id, "amenityIds": [am_bath.id]},
    )
    room3_id = r_c3.json()["id"]
    assert client.delete("/api/v1/admin/rooms/999999", headers=admin_hdr).status_code == 404
    assert client.delete(f"/api/v1/admin/rooms/{room3_id}", headers=admin_hdr).status_code == 200
    assert db_session.get(Amenity, am_bath.id) is not None
