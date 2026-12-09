"""Issue #12: Unit & Integration tests for Public Rooms Search (G04), Detail (G05), and Availability (U04)."""
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import event

from app.core.time_utils import today_local
from app.models import Amenity, Booking, Room, RoomAmenity, RoomType
from tests.conftest import make_user


def test_public_rooms_search_filters_date_overlap_detail_and_availability(client, db_session):
    customer = make_user(db_session, email="pub_usr@hms.vn", role="USER", cccd="079000001201")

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
    am_pool = Amenity(name="Hồ bơi vô cực", icon="pool")
    db_session.add_all([rt_std, rt_vip, am_wifi, am_pool])
    db_session.flush()

    r101 = Room(
        room_number="101",
        floor=1,
        room_type_id=rt_std.id,
        status="AVAILABLE",
        description="Phòng tiêu chuẩn tầng 1",
        image_urls=["/uploads/rooms/101.jpg"],
    )
    r102 = Room(
        room_number="102",
        floor=1,
        room_type_id=rt_std.id,
        status="AVAILABLE",
        description="Phòng tiêu chuẩn yên tĩnh",
        image_urls=[],
    )
    r201 = Room(
        room_number="201",
        floor=2,
        room_type_id=rt_vip.id,
        status="AVAILABLE",
        description="Biệt thự VIP hồ bơi",
        image_urls=["/uploads/rooms/201.jpg"],
    )
    r301_maint = Room(
        room_number="301",
        floor=3,
        room_type_id=rt_vip.id,
        status="MAINTENANCE",
        description="Đang sửa chữa",
        image_urls=[],
    )
    db_session.add_all([r101, r102, r201, r301_maint])
    db_session.flush()

    db_session.add_all(
        [
            RoomAmenity(room_id=r101.id, amenity_id=am_wifi.id),
            RoomAmenity(room_id=r102.id, amenity_id=am_wifi.id),
            RoomAmenity(room_id=r201.id, amenity_id=am_wifi.id),
            RoomAmenity(room_id=r201.id, amenity_id=am_pool.id),
        ]
    )
    db_session.commit()

    # 1. Public GET /api/v1/rooms excludes MAINTENANCE rooms & supports price/type/amenity/sort/meta filters
    query_count = 0

    def count_sql(_conn, _cursor, _stmt, _params, _ctx, _many):
        nonlocal query_count
        query_count += 1

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", count_sql)
    try:
        r_all = client.get("/api/v1/rooms")
    finally:
        event.remove(engine, "before_cursor_execute", count_sql)

    assert r_all.status_code == 200
    assert [r["roomNumber"] for r in r_all.json()["data"]] == ["101", "102", "201"]
    assert r_all.json()["meta"] == {"page": 1, "size": 20, "total": 3, "totalPages": 1}
    assert query_count <= 6  # bounded eager loading (no N+1)

    # Filter by minPrice / maxPrice / roomTypeId
    r_price = client.get("/api/v1/rooms?minPrice=2000000&maxPrice=4000000")
    assert r_price.status_code == 200
    assert [r["roomNumber"] for r in r_price.json()["data"]] == ["201"]

    r_type = client.get(f"/api/v1/rooms?roomTypeId={rt_std.id}&sort=roomNumber,desc")
    assert r_type.status_code == 200
    assert [r["roomNumber"] for r in r_type.json()["data"]] == ["102", "101"]

    # Filter by multiple amenityIds (both repeated query params and comma-separated)
    r_am_rep = client.get(f"/api/v1/rooms?amenityIds={am_wifi.id}&amenityIds={am_pool.id}")
    assert r_am_rep.status_code == 200
    assert [r["roomNumber"] for r in r_am_rep.json()["data"]] == ["201"]

    r_am_csv = client.get(f"/api/v1/rooms?amenityIds={am_wifi.id},{am_pool.id}")
    assert r_am_csv.status_code == 200
    assert [r["roomNumber"] for r in r_am_csv.json()["data"]] == ["201"]

    assert client.get("/api/v1/rooms?amenityIds=abc").status_code == 400

    # 2. G05: GET /api/v1/rooms/{id} detail + 404
    r_det = client.get(f"/api/v1/rooms/{r201.id}")
    assert r_det.status_code == 200
    det = r_det.json()
    assert det["roomNumber"] == "201"
    assert det["roomType"]["name"] == "VIP Bamboo Villa"
    assert sorted(a["name"] for a in det["amenities"]) == ["Hồ bơi vô cực", "Wi-Fi"]
    assert client.get("/api/v1/rooms/999999").status_code == 404

    # 3. QT2 Date Validation on GET /rooms and GET /rooms/{id}/availability
    today = today_local()
    # Passing only checkIn or only checkOut -> 400 BOOKING_DATE_INVALID
    r_half1 = client.get(f"/api/v1/rooms?checkIn={today.isoformat()}")
    assert r_half1.status_code == 400 and r_half1.json()["errorCode"] == "BOOKING_DATE_INVALID"
    r_half2 = client.get(f"/api/v1/rooms?checkOut={(today + timedelta(days=2)).isoformat()}")
    assert r_half2.status_code == 400 and r_half2.json()["errorCode"] == "BOOKING_DATE_INVALID"

    invalid_ranges = [
        ((today - timedelta(days=1)).isoformat(), (today + timedelta(days=1)).isoformat()),  # past
        (today.isoformat(), today.isoformat()),  # 0 nights
        ((today + timedelta(days=3)).isoformat(), (today + timedelta(days=1)).isoformat()),  # checkOut < checkIn
        (today.isoformat(), (today + timedelta(days=31)).isoformat()),  # > 30 nights
    ]
    for ci, co in invalid_ranges:
        r_bad1 = client.get(f"/api/v1/rooms?checkIn={ci}&checkOut={co}")
        assert r_bad1.status_code == 400 and r_bad1.json()["errorCode"] == "BOOKING_DATE_INVALID"
        r_bad2 = client.get(f"/api/v1/rooms/{r101.id}/availability?checkIn={ci}&checkOut={co}")
        assert r_bad2.status_code == 400 and r_bad2.json()["errorCode"] == "BOOKING_DATE_INVALID"

    # Exact 30 nights starting today_local() is valid
    r_30 = client.get(
        f"/api/v1/rooms/{r101.id}/availability"
        f"?checkIn={today.isoformat()}&checkOut={(today + timedelta(days=30)).isoformat()}"
    )
    assert r_30.status_code == 200 and r_30.json()["available"] is True

    # 4. QT1 Overlap & Holding Statuses (APPROVED, CONFIRMED, CHECKED_IN hold; PENDING/CANCELLED/REJECTED/NO_SHOW do NOT)
    d2 = today + timedelta(days=2)
    d5 = today + timedelta(days=5)
    d7 = today + timedelta(days=7)

    # r101 has CONFIRMED [d2, d5); r102 has CANCELLED + PENDING on [d2, d5) (must NOT block!)
    db_session.add_all(
        [
            Booking(
                booking_code="BK120001",
                user_id=customer.id,
                room_id=r101.id,
                check_in=d2,
                check_out=d5,
                unit_price=Decimal("1000000"),
                final_price=Decimal("3000000"),
                payment_source="WALLET",
                paid_amount=Decimal("3000000"),
                status="CONFIRMED",
            ),
            Booking(
                booking_code="BK120002",
                user_id=customer.id,
                room_id=r102.id,
                check_in=d2,
                check_out=d5,
                unit_price=Decimal("1000000"),
                final_price=Decimal("3000000"),
                payment_source="PAY_AT_HOTEL",
                status="CANCELLED",
            ),
            Booking(
                booking_code="BK120003",
                user_id=customer.id,
                room_id=r102.id,
                check_in=d2,
                check_out=d5,
                unit_price=Decimal("1000000"),
                final_price=Decimal("3000000"),
                payment_source="PAY_AT_HOTEL",
                status="PENDING",
            ),
        ]
    )
    db_session.commit()

    # Overlap query [d2+1, d5+1): r101 excluded, r102 & r201 available
    r_ov = client.get(
        f"/api/v1/rooms?checkIn={(today + timedelta(days=3)).isoformat()}&checkOut={(today + timedelta(days=6)).isoformat()}"
    )
    assert r_ov.status_code == 200
    assert [r["roomNumber"] for r in r_ov.json()["data"]] == ["102", "201"]
    assert all(r["isAvailable"] is True for r in r_ov.json()["data"])

    # Adjacent half-open boundary [d5, d7) where checkIn == existing check_out (d5): r101 IS available!
    r_adj = client.get(f"/api/v1/rooms?checkIn={d5.isoformat()}&checkOut={d7.isoformat()}")
    assert r_adj.status_code == 200
    assert [r["roomNumber"] for r in r_adj.json()["data"]] == ["101", "102", "201"]

    # 5. U04: GET /api/v1/rooms/{id}/availability returns conflictingRanges, MAINTENANCE=false, and 404
    r_av_conflict = client.get(
        f"/api/v1/rooms/{r101.id}/availability"
        f"?checkIn={(today + timedelta(days=1)).isoformat()}&checkOut={(today + timedelta(days=4)).isoformat()}"
    )
    assert r_av_conflict.status_code == 200
    av_body = r_av_conflict.json()
    assert av_body["roomId"] == r101.id
    assert av_body["available"] is False
    assert av_body["conflictingRanges"] == [
        {"checkIn": d2.isoformat(), "checkOut": d5.isoformat(), "status": "CONFIRMED"}
    ]

    r_av_ok = client.get(
        f"/api/v1/rooms/{r102.id}/availability?checkIn={d2.isoformat()}&checkOut={d5.isoformat()}"
    )
    assert r_av_ok.status_code == 200
    assert r_av_ok.json() == {"roomId": r102.id, "available": True, "conflictingRanges": []}

    # MAINTENANCE room returns available=False even with no booking conflicts
    r_av_maint = client.get(
        f"/api/v1/rooms/{r301_maint.id}/availability?checkIn={d2.isoformat()}&checkOut={d5.isoformat()}"
    )
    assert r_av_maint.status_code == 200
    assert r_av_maint.json() == {"roomId": r301_maint.id, "available": False, "conflictingRanges": []}

    assert (
        client.get(
            f"/api/v1/rooms/999999/availability?checkIn={d2.isoformat()}&checkOut={d5.isoformat()}"
        ).status_code
        == 404
    )
