"""Issue #14: Unit & Integration tests for Member Booking API (U05, QT1-QT3, OpenAPI /docs)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
import threading
from unittest.mock import patch

import psycopg.errors
import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.core.database import Base
from app.core.exceptions import AppError
from app.core.security import encrypt_cccd, hash_cccd, hash_password
from app.core.time_utils import today_local
from app.main import app
from app.models import Booking, Room, RoomType, User, WalletTransaction
from app.schemas.booking import UserBookingCreateRequest
from app.services import booking_service
from tests.conftest import auth_header, make_user


def _seed_rooms(db):
    rt_std = RoomType(
        name="Standard Bamboo",
        base_price=Decimal("1000000.00"),
        max_guests=2,
        required_staff_count=1,
    )
    rt_vip = RoomType(
        name="VIP Bamboo Villa",
        base_price=Decimal("4000000.00"),
        max_guests=4,
        required_staff_count=2,
    )
    db.add_all([rt_std, rt_vip])
    db.flush()
    r_std = Room(room_number="101", floor=1, room_type_id=rt_std.id, status="AVAILABLE", image_urls=[])
    r_vip = Room(room_number="301", floor=3, room_type_id=rt_vip.id, status="AVAILABLE", image_urls=[])
    r_maint = Room(room_number="302", floor=3, room_type_id=rt_std.id, status="MAINTENANCE", image_urls=[])
    db.add_all([r_std, r_vip, r_maint])
    db.commit()
    return r_std, r_vip, r_maint


def test_user_booking_rbac_kyc_dates_and_tier_discounts(client, db_session):
    no_kyc = make_user(db_session, email="nokyc@hms.vn", role="USER", cccd=None, phone=None)
    std_u = make_user(db_session, email="std@hms.vn", role="USER", tier="STANDARD", wallet="5000000", cccd="079000001401")
    sil_u = make_user(db_session, email="sil@hms.vn", role="USER", tier="SILVER", wallet="5000000", cccd="079000001402")
    vip_u = make_user(db_session, email="vip@hms.vn", role="USER", tier="VIP", wallet="5000000", cccd="079000001403")
    staff = make_user(db_session, email="stf14@hms.vn", role="STAFF", cccd="079000001404")
    r_std, r_vip, r_maint = _seed_rooms(db_session)

    today = today_local()
    ci = (today + timedelta(days=2)).isoformat()
    co = (today + timedelta(days=4)).isoformat()  # 2 nights

    # 1. RBAC: unauthenticated -> 401, STAFF -> 403
    assert client.post("/api/v1/bookings", json={"roomId": r_std.id, "checkIn": ci, "checkOut": co}).status_code == 401
    assert (
        client.post(
            "/api/v1/bookings",
            headers=auth_header(staff),
            json={"roomId": r_std.id, "checkIn": ci, "checkOut": co},
        ).status_code
        == 403
    )

    # 2. KYC incomplete -> 400 USER_KYC_INCOMPLETE
    r_kyc = client.post(
        "/api/v1/bookings",
        headers=auth_header(no_kyc),
        json={"roomId": r_std.id, "checkIn": ci, "checkOut": co},
    )
    assert r_kyc.status_code == 400 and r_kyc.json()["errorCode"] == "USER_KYC_INCOMPLETE"

    # 3. QT2 invalid dates -> 400 BOOKING_DATE_INVALID; missing room -> 404; MAINTENANCE -> 409
    r_bad_dt = client.post(
        "/api/v1/bookings",
        headers=auth_header(std_u),
        json={"roomId": r_std.id, "checkIn": today.isoformat(), "checkOut": (today + timedelta(days=31)).isoformat()},
    )
    assert r_bad_dt.status_code == 400 and r_bad_dt.json()["errorCode"] == "BOOKING_DATE_INVALID"

    assert (
        client.post(
            "/api/v1/bookings",
            headers=auth_header(std_u),
            json={"roomId": 999999, "checkIn": ci, "checkOut": co},
        ).status_code
        == 404
    )
    r_maint_res = client.post(
        "/api/v1/bookings",
        headers=auth_header(std_u),
        json={"roomId": r_maint.id, "checkIn": ci, "checkOut": co},
    )
    assert r_maint_res.status_code == 409 and r_maint_res.json()["errorCode"] == "BOOKING_ROOM_CONFLICT"

    # 4. STANDARD 0% PAY_AT_HOTEL -> PENDING, no wallet deduction
    r_std_bk = client.post(
        "/api/v1/bookings",
        headers=auth_header(std_u),
        json={"roomId": r_std.id, "checkIn": ci, "checkOut": co, "paymentSource": "PAY_AT_HOTEL"},
    )
    assert r_std_bk.status_code == 201
    b_std = r_std_bk.json()
    assert b_std["status"] == "PENDING"
    assert b_std["discountPercent"] == 0
    assert float(b_std["finalPrice"]) == 2000000.0
    assert float(b_std["paidAmount"]) == 0.0

    # 5. SILVER 10% WALLET -> CONFIRMED, wallet deducted 1,800,000 + BOOKING_PAYMENT tx
    r_sil_bk = client.post(
        "/api/v1/bookings",
        headers=auth_header(sil_u),
        json={"roomId": r_std.id, "checkIn": ci, "checkOut": co, "paymentSource": "WALLET"},
    )
    assert r_sil_bk.status_code == 201
    b_sil = r_sil_bk.json()
    assert b_sil["status"] == "CONFIRMED"
    assert b_sil["discountPercent"] == 10
    assert float(b_sil["finalPrice"]) == 1800000.0
    assert float(b_sil["paidAmount"]) == 1800000.0
    db_session.refresh(sil_u)
    assert sil_u.wallet_balance == Decimal("3200000.00")
    pay_txs = db_session.scalars(
        select(WalletTransaction).where(WalletTransaction.booking_id == b_sil["id"])
    ).all()
    assert len(pay_txs) == 1 and pay_txs[0].type == "BOOKING_PAYMENT" and pay_txs[0].amount == Decimal("1800000.00")

    # 6. QT1 overlap against CONFIRMED booking -> 409 BOOKING_ROOM_CONFLICT
    r_ov = client.post(
        "/api/v1/bookings",
        headers=auth_header(vip_u),
        json={"roomId": r_std.id, "checkIn": ci, "checkOut": co, "paymentSource": "WALLET"},
    )
    assert r_ov.status_code == 409 and r_ov.json()["errorCode"] == "BOOKING_ROOM_CONFLICT"

    # 7. VIP 20% WALLET on VIP room (4M * 1 night * 0.8 = 3.2M)
    r_vip_bk = client.post(
        "/api/v1/bookings",
        headers=auth_header(vip_u),
        json={
            "roomId": r_vip.id,
            "checkIn": (today + timedelta(days=5)).isoformat(),
            "checkOut": (today + timedelta(days=6)).isoformat(),
            "paymentSource": "WALLET",
        },
    )
    assert r_vip_bk.status_code == 201
    assert r_vip_bk.json()["discountPercent"] == 20
    assert float(r_vip_bk.json()["finalPrice"]) == 3200000.0
    db_session.refresh(vip_u)
    assert vip_u.wallet_balance == Decimal("1800000.00")


def test_user_booking_vip_reward_100_percent_and_50_percent_and_rollback(client, db_session):
    vip_u = make_user(db_session, email="vip_rw@hms.vn", role="USER", tier="VIP", wallet="1500000", cccd="079000001410")
    vip_u.vip_reward_count = 2
    sil_u = make_user(db_session, email="sil_rw@hms.vn", role="USER", tier="SILVER", wallet="5000000", cccd="079000001411")
    db_session.commit()
    r_std, r_vip, _ = _seed_rooms(db_session)
    today = today_local()

    # 1. useVipReward=true with PAY_AT_HOTEL -> 400 VIP_REWARD_REQUIRES_WALLET
    r_req_w = client.post(
        "/api/v1/bookings",
        headers=auth_header(vip_u),
        json={
            "roomId": r_std.id,
            "checkIn": (today + timedelta(days=1)).isoformat(),
            "checkOut": (today + timedelta(days=2)).isoformat(),
            "paymentSource": "PAY_AT_HOTEL",
            "useVipReward": True,
        },
    )
    assert r_req_w.status_code == 400 and r_req_w.json()["errorCode"] == "VIP_REWARD_REQUIRES_WALLET"

    # 2. Non-VIP using useVipReward -> 400 VIP_REWARD_NOT_AVAILABLE
    r_no_rw = client.post(
        "/api/v1/bookings",
        headers=auth_header(sil_u),
        json={
            "roomId": r_std.id,
            "checkIn": (today + timedelta(days=1)).isoformat(),
            "checkOut": (today + timedelta(days=2)).isoformat(),
            "paymentSource": "WALLET",
            "useVipReward": True,
        },
    )
    assert r_no_rw.status_code == 400 and r_no_rw.json()["errorCode"] == "VIP_REWARD_NOT_AVAILABLE"

    # 3. VIP room (4M * 1 night * 50% = 2M) with wallet 1.5M -> 400 WALLET_INSUFFICIENT_BALANCE & reward NOT consumed!
    r_insuff = client.post(
        "/api/v1/bookings",
        headers=auth_header(vip_u),
        json={
            "roomId": r_vip.id,
            "checkIn": (today + timedelta(days=2)).isoformat(),
            "checkOut": (today + timedelta(days=3)).isoformat(),
            "paymentSource": "WALLET",
            "useVipReward": True,
        },
    )
    assert r_insuff.status_code == 400 and r_insuff.json()["errorCode"] == "WALLET_INSUFFICIENT_BALANCE"
    db_session.refresh(vip_u)
    assert vip_u.vip_reward_count == 2  # rolled back atomically!
    assert vip_u.wallet_balance == Decimal("1500000.00")

    # 4. Normal room (required_staff_count=1): 100% free, CONFIRMED, reward 2 -> 1, wallet unchanged, NO 0-amount tx
    r_free = client.post(
        "/api/v1/bookings",
        headers=auth_header(vip_u),
        json={
            "roomId": r_std.id,
            "checkIn": (today + timedelta(days=3)).isoformat(),
            "checkOut": (today + timedelta(days=5)).isoformat(),
            "paymentSource": "WALLET",
            "useVipReward": True,
        },
    )
    assert r_free.status_code == 201
    b_free = r_free.json()
    assert b_free["status"] == "CONFIRMED"
    assert b_free["discountPercent"] == 100
    assert b_free["isVipRewardApplied"] is True
    assert float(b_free["finalPrice"]) == 0.0
    db_session.refresh(vip_u)
    assert vip_u.vip_reward_count == 1
    assert vip_u.wallet_balance == Decimal("1500000.00")
    assert len(db_session.scalars(select(WalletTransaction).where(WalletTransaction.booking_id == b_free["id"])).all()) == 0

    # 5. Top up wallet to 2.5M and book VIP room (50% = 2M) -> CONFIRMED, reward 1 -> 0, wallet 2.5M -> 0.5M, 1 PAY tx
    vip_u.wallet_balance = Decimal("2500000.00")
    db_session.commit()
    r_half = client.post(
        "/api/v1/bookings",
        headers=auth_header(vip_u),
        json={
            "roomId": r_vip.id,
            "checkIn": (today + timedelta(days=6)).isoformat(),
            "checkOut": (today + timedelta(days=7)).isoformat(),
            "paymentSource": "WALLET",
            "useVipReward": True,
        },
    )
    assert r_half.status_code == 201
    b_half = r_half.json()
    assert b_half["status"] == "CONFIRMED"
    assert b_half["discountPercent"] == 50
    assert float(b_half["finalPrice"]) == 2000000.0
    db_session.refresh(vip_u)
    assert vip_u.vip_reward_count == 0
    assert vip_u.wallet_balance == Decimal("500000.00")
    txs = db_session.scalars(select(WalletTransaction).where(WalletTransaction.booking_id == b_half["id"])).all()
    assert len(txs) == 1 and txs[0].amount == Decimal("2000000.00")


def test_user_booking_exclusion_violation_rollback_and_openapi_docs(db_session):
    vip_u = make_user(db_session, email="excl_u@hms.vn", role="USER", tier="VIP", wallet="5000000", cccd="079000001420")
    vip_u.vip_reward_count = 1
    db_session.commit()
    _, r_vip, _ = _seed_rooms(db_session)
    today = today_local()

    req = UserBookingCreateRequest(
        room_id=r_vip.id,
        check_in=today + timedelta(days=1),
        check_out=today + timedelta(days=2),
        payment_source="WALLET",
        use_vip_reward=True,
    )
    pg_excl = psycopg.errors.ExclusionViolation(
        'conflicting key value violates exclusion constraint "excl_bookings_no_overlap"'
    )
    fake_ie = IntegrityError("INSERT INTO bookings ...", params={}, orig=pg_excl)

    with patch.object(db_session, "commit", side_effect=fake_ie):
        with pytest.raises(AppError) as exc_info:
            booking_service.create_user_booking(db_session, vip_u, req)

    assert exc_info.value.status_code == 409
    assert exc_info.value.error_code == "BOOKING_ROOM_CONFLICT"
    db_session.refresh(vip_u)
    assert vip_u.wallet_balance == Decimal("5000000.00")
    assert vip_u.vip_reward_count == 1

    # Verify OpenAPI /docs documents request schema, response schema, and all business errorCodes
    schema = app.openapi()
    post_op = schema["paths"]["/api/v1/bookings"]["post"]
    assert "UserBookingCreateRequest" in str(post_op["requestBody"])
    assert "BookingResponse" in str(post_op["responses"]["201"])
    examples_400 = post_op["responses"]["400"]["content"]["application/json"]["examples"]
    for code in (
        "USER_KYC_INCOMPLETE",
        "BOOKING_DATE_INVALID",
        "VIP_REWARD_REQUIRES_WALLET",
        "VIP_REWARD_NOT_AVAILABLE",
        "WALLET_INSUFFICIENT_BALANCE",
    ):
        assert code in examples_400
    assert "BOOKING_ROOM_CONFLICT" in post_op["responses"]["409"]["content"]["application/json"]["examples"]


def test_user_booking_concurrent_last_wallet_and_last_vip_reward(tmp_path):
    """10 concurrent bookings for the last wallet balance / last VIP reward must allow exactly 1."""
    db_file = tmp_path / "user_bk_race.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _pragma(dbapi_connection, _record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

    Base.metadata.create_all(bind=engine)
    SessionMaker = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    with SessionMaker() as s:
        u = User(
            email="race_u14@hms.vn",
            password_hash=hash_password("Secret@123"),
            full_name="Race VIP",
            phone="0901234567",
            cccd_encrypted=encrypt_cccd("079000001499"),
            cccd_hash=hash_cccd("079000001499"),
            role="USER",
            status="ACTIVE",
            member_tier="VIP",
            wallet_balance=Decimal("1000000.00"),
            vip_reward_count=1,
        )
        rt = RoomType(name="VIP Race", base_price=Decimal("2000000.00"), max_guests=2, required_staff_count=2)
        s.add_all([u, rt])
        s.flush()
        rooms = [
            Room(room_number=f"9{i:02d}", floor=9, room_type_id=rt.id, status="AVAILABLE", image_urls=[])
            for i in range(10)
        ]
        s.add_all(rooms)
        s.commit()
        uid = u.id
        room_ids = [r.id for r in rooms]

    barrier = threading.Barrier(10)
    today = today_local()

    def worker(rid: int):
        with SessionMaker() as ws:
            user_obj = ws.get(User, uid)
            req = UserBookingCreateRequest(
                room_id=rid,
                check_in=today + timedelta(days=2),
                check_out=today + timedelta(days=3),
                payment_source="WALLET",
                use_vip_reward=True,
            )
            barrier.wait()
            try:
                booking_service.create_user_booking(ws, user_obj, req)
                return 201
            except AppError as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(worker, room_ids))

    assert results.count(201) == 1
    assert results.count(400) == 9

    with SessionMaker() as s:
        u_after = s.get(User, uid)
        assert u_after.wallet_balance == Decimal("0.00")
        assert u_after.vip_reward_count == 0
        assert len(s.scalars(select(Booking).where(Booking.user_id == uid)).all()) == 1

    engine.dispose()
