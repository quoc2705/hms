"""Issue #13: Unit & Integration tests for Guest Booking API (G06, QT1, QT2, ExclusionViolation)."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import psycopg.errors
import pytest
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import AppError
from app.core.security import decrypt_cccd, hash_cccd
from app.core.time_utils import today_local
from app.models import Booking, Room, RoomType
from app.schemas.booking import GuestBookingCreateRequest
from app.services import booking_service
from tests.conftest import make_user


def test_guest_booking_happy_path_encrypted_cccd_and_price_snapshot(client, db_session):
    rt = RoomType(
        name="Standard Bamboo",
        base_price=Decimal("1200000.00"),
        max_guests=2,
        required_staff_count=1,
    )
    db_session.add(rt)
    db_session.flush()
    room = Room(
        room_number="101",
        floor=1,
        room_type_id=rt.id,
        status="AVAILABLE",
        image_urls=[],
    )
    db_session.add(room)
    db_session.commit()

    today = today_local()
    ci = (today + timedelta(days=1)).isoformat()
    co = (today + timedelta(days=4)).isoformat()  # 3 nights

    plain_cccd = "079200112233"
    payload = {
        "roomId": room.id,
        "checkIn": ci,
        "checkOut": co,
        "guestName": "  Trần Văn Khách  ",
        "guestPhone": "0912345678",
        "guestCccd": plain_cccd,
        "note": "Nhận phòng buổi chiều",
    }

    r = client.post("/api/v1/bookings/guest", json=payload)
    assert r.status_code == 201
    body = r.json()
    assert body["bookingCode"].startswith("BK")
    assert body["userId"] is None
    assert body["roomId"] == room.id
    assert body["roomNumber"] == "101"
    assert body["guestName"] == "Trần Văn Khách"
    assert body["guestPhone"] == "0912345678"
    assert body["nights"] == 3
    assert float(body["unitPrice"]) == 1200000.0
    assert body["discountPercent"] == 0
    assert body["isVipRewardApplied"] is False
    assert float(body["finalPrice"]) == 3600000.0
    assert body["paymentSource"] == "PAY_AT_HOTEL"
    assert float(body["paidAmount"]) == 0.0
    assert float(body["amountDueAtCounter"]) == 3600000.0
    assert body["status"] == "PENDING"

    # Response must NEVER expose plaintext, encrypted, or hashed CCCD
    raw_json = r.text
    assert plain_cccd not in raw_json
    assert "guestCccd" not in body
    assert "guestCccdEncrypted" not in body
    assert "guestCccdHash" not in body

    # Verify DB stores AES-256-GCM encrypted CCCD + HMAC-SHA256 hash (not plaintext)
    saved = db_session.get(Booking, body["id"])
    assert saved is not None
    assert saved.guest_cccd_encrypted is not None
    assert saved.guest_cccd_encrypted != plain_cccd
    assert plain_cccd not in saved.guest_cccd_encrypted
    assert decrypt_cccd(saved.guest_cccd_encrypted) == plain_cccd
    assert saved.guest_cccd_hash == hash_cccd(plain_cccd)
    assert len(saved.guest_cccd_hash) == 64

    # QT3: Changing RoomType.base_price afterwards must NOT mutate locked unit_price/final_price
    rt.base_price = Decimal("2000000.00")
    db_session.commit()
    db_session.refresh(saved)
    assert saved.unit_price == Decimal("1200000.00")
    assert saved.final_price == Decimal("3600000.00")


def test_guest_booking_qt2_validation_and_qt1_overlap_conflicts(client, db_session):
    member = make_user(db_session, email="m13@hms.vn", role="USER", cccd="079000001301")
    rt = RoomType(
        name="Deluxe Bamboo",
        base_price=Decimal("1500000.00"),
        max_guests=2,
        required_staff_count=1,
    )
    db_session.add(rt)
    db_session.flush()

    room_ok = Room(room_number="201", floor=2, room_type_id=rt.id, status="AVAILABLE", image_urls=[])
    room_maint = Room(room_number="202", floor=2, room_type_id=rt.id, status="MAINTENANCE", image_urls=[])
    db_session.add_all([room_ok, room_maint])
    db_session.commit()

    today = today_local()
    base = {
        "roomId": room_ok.id,
        "checkIn": (today + timedelta(days=2)).isoformat(),
        "checkOut": (today + timedelta(days=4)).isoformat(),
        "guestName": "Nguyen Guest",
        "guestPhone": "0987654321",
        "guestCccd": "079200445566",
    }

    # 1. QT2 Input Validation (400 VALIDATION_ERROR): phone 10 digits, CCCD 12 digits, non-blank name
    for bad_field in (
        {"guestPhone": "098765432"},      # 9 digits
        {"guestPhone": "09876543210"},    # 11 digits
        {"guestPhone": "09876abcde"},     # non-digits
        {"guestCccd": "07920044556"},     # 11 digits
        {"guestCccd": "0792004455667"},   # 13 digits
        {"guestCccd": "0792004455ab"},    # non-digits
        {"guestName": "   "},             # blank name
    ):
        r_val = client.post("/api/v1/bookings/guest", json={**base, **bad_field})
        assert r_val.status_code == 400 and r_val.json()["errorCode"] == "VALIDATION_ERROR"

    # Missing required phone or CCCD -> 400 VALIDATION_ERROR
    no_phone = {k: v for k, v in base.items() if k != "guestPhone"}
    assert client.post("/api/v1/bookings/guest", json=no_phone).status_code == 400
    no_cccd = {k: v for k, v in base.items() if k != "guestCccd"}
    assert client.post("/api/v1/bookings/guest", json=no_cccd).status_code == 400

    # 2. QT2 Date Boundaries via today_local() (1..30 nights -> 400 BOOKING_DATE_INVALID)
    bad_dates = [
        ((today - timedelta(days=1)).isoformat(), (today + timedelta(days=1)).isoformat()),  # past
        (today.isoformat(), today.isoformat()),  # 0 nights
        ((today + timedelta(days=4)).isoformat(), (today + timedelta(days=2)).isoformat()),  # checkOut < checkIn
        (today.isoformat(), (today + timedelta(days=31)).isoformat()),  # 31 nights
    ]
    for ci, co in bad_dates:
        r_dt = client.post("/api/v1/bookings/guest", json={**base, "checkIn": ci, "checkOut": co})
        assert r_dt.status_code == 400 and r_dt.json()["errorCode"] == "BOOKING_DATE_INVALID"

    # Exact 30 nights starting today_local() succeeds (PENDING does not hold room yet)
    r_30 = client.post(
        "/api/v1/bookings/guest",
        json={
            **base,
            "checkIn": today.isoformat(),
            "checkOut": (today + timedelta(days=30)).isoformat(),
        },
    )
    assert r_30.status_code == 201

    # 3. Non-existent room (404) & MAINTENANCE room (409 BOOKING_ROOM_CONFLICT)
    assert client.post("/api/v1/bookings/guest", json={**base, "roomId": 999999}).status_code == 404
    r_maint = client.post("/api/v1/bookings/guest", json={**base, "roomId": room_maint.id})
    assert r_maint.status_code == 409 and r_maint.json()["errorCode"] == "BOOKING_ROOM_CONFLICT"

    # 4. QT1 Overlap: APPROVED / CONFIRMED / CHECKED_IN block -> 409 BOOKING_ROOM_CONFLICT
    d5 = today + timedelta(days=5)
    d8 = today + timedelta(days=8)
    db_session.add(
        Booking(
            booking_code="BK13HOLD1",
            user_id=member.id,
            room_id=room_ok.id,
            check_in=d5,
            check_out=d8,
            unit_price=Decimal("1500000"),
            final_price=Decimal("4500000"),
            payment_source="WALLET",
            paid_amount=Decimal("4500000"),
            status="APPROVED",
        )
    )
    db_session.commit()

    r_conflict = client.post(
        "/api/v1/bookings/guest",
        json={
            **base,
            "checkIn": (today + timedelta(days=6)).isoformat(),
            "checkOut": (today + timedelta(days=9)).isoformat(),
        },
    )
    assert r_conflict.status_code == 409 and r_conflict.json()["errorCode"] == "BOOKING_ROOM_CONFLICT"

    # Adjacent half-open boundary [d8, d8+2) does NOT overlap -> 201
    r_adj = client.post(
        "/api/v1/bookings/guest",
        json={
            **base,
            "checkIn": d8.isoformat(),
            "checkOut": (today + timedelta(days=10)).isoformat(),
        },
    )
    assert r_adj.status_code == 201


def test_guest_booking_catches_postgresql_exclusion_violation_to_409(db_session):
    """Verify PostgreSQL btree_gist ExclusionViolation (SQLSTATE 23P01) on commit maps to 409 BOOKING_ROOM_CONFLICT."""
    rt = RoomType(
        name="Eco Tent",
        base_price=Decimal("900000.00"),
        max_guests=2,
        required_staff_count=1,
    )
    db_session.add(rt)
    db_session.flush()
    room = Room(room_number="501", floor=5, room_type_id=rt.id, status="AVAILABLE", image_urls=[])
    db_session.add(room)
    db_session.commit()

    today = today_local()
    req = GuestBookingCreateRequest(
        room_id=room.id,
        check_in=today + timedelta(days=1),
        check_out=today + timedelta(days=3),
        guest_name="Test Exclusion",
        guest_phone="0901112233",
        guest_cccd="079200778899",
    )

    pg_excl = psycopg.errors.ExclusionViolation(
        'conflicting key value violates exclusion constraint "excl_bookings_no_overlap"'
    )
    fake_ie = IntegrityError("INSERT INTO bookings ...", params={}, orig=pg_excl)
    assert booking_service.is_booking_overlap_integrity_error(fake_ie) is True

    with patch.object(db_session, "commit", side_effect=fake_ie):
        with pytest.raises(AppError) as exc_info:
            booking_service.create_guest_booking(db_session, req)

    assert exc_info.value.status_code == 409
    assert exc_info.value.error_code == "BOOKING_ROOM_CONFLICT"
