"""Issue #16: Unit & Integration concurrency tests for Booking overlap (QT1, ExclusionViolation), wallet & VIP reward race (QT3)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
import threading
from unittest.mock import patch

import psycopg.errors
import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.core.database import Base
from app.core.exceptions import AppError
from app.core.security import encrypt_cccd, hash_cccd, hash_password
from app.core.time_utils import today_local
from app.models import Booking, Room, RoomType, User, WalletTransaction
from app.schemas.booking import GuestBookingCreateRequest, UserBookingCreateRequest
from app.services import booking_service


@pytest.fixture()
def concurrent_session_factory(tmp_path):
    db_file = tmp_path / "booking_concurrency.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _pragma(dbapi_connection, _record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.close()

    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    try:
        yield factory
    finally:
        engine.dispose()


def _seed_user(
    db,
    *,
    email: str,
    tier: str = "STANDARD",
    wallet: str = "0.00",
    vip_rewards: int = 0,
    cccd: str = "079200001601",
) -> User:
    u = User(
        email=email,
        password_hash=hash_password("Pass@123"),
        full_name=email,
        phone="0901234567",
        cccd_encrypted=encrypt_cccd(cccd),
        cccd_hash=hash_cccd(cccd),
        role="USER",
        status="ACTIVE",
        wallet_balance=Decimal(wallet),
        member_tier=tier,
        vip_reward_count=vip_rewards,
    )
    db.add(u)
    db.flush()
    return u


def test_concurrent_2_same_room_bookings_one_succeeds_one_409(concurrent_session_factory):
    """QT1: 2 concurrent requests booking the same room for overlapping dates -> 1 succeeds (201), 1 fails (409)."""
    with concurrent_session_factory() as db:
        rt = RoomType(name="Standard Race", base_price=Decimal("1000000.00"), max_guests=2, required_staff_count=1)
        db.add(rt)
        db.flush()
        room = Room(room_number="101", floor=1, room_type_id=rt.id, status="AVAILABLE", image_urls=[])
        db.add(room)
        db.flush()
        u1 = _seed_user(db, email="u1_r2@hms.vn", wallet="5000000.00", cccd="079200001601")
        u2 = _seed_user(db, email="u2_r2@hms.vn", wallet="5000000.00", cccd="079200001602")
        room_id, uids = room.id, [u1.id, u2.id]
        db.commit()

    barrier = threading.Barrier(2)
    ci = today_local() + timedelta(days=2)
    co = today_local() + timedelta(days=4)  # 2 nights = 2,000,000

    def worker(uid: int):
        with concurrent_session_factory() as db:
            u = db.get(User, uid)
            barrier.wait()
            try:
                booking_service.create_user_booking(
                    db,
                    u,
                    UserBookingCreateRequest(
                        room_id=room_id, check_in=ci, check_out=co, payment_source="WALLET"
                    ),
                )
                return (201, "OK")
            except AppError as exc:
                return (exc.status_code, exc.error_code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, uids))

    assert results.count((201, "OK")) == 1
    assert results.count((409, "BOOKING_ROOM_CONFLICT")) == 1

    with concurrent_session_factory() as db:
        assert (
            db.scalar(select(func.count(Booking.id)).where(Booking.room_id == room_id, Booking.status == "CONFIRMED"))
            == 1
        )
        balances = sorted(db.get(User, uid).wallet_balance for uid in uids)
        assert balances == [Decimal("3000000.00"), Decimal("5000000.00")]


def test_concurrent_10_same_room_bookings_no_double_booking(concurrent_session_factory):
    """QT1 stress: 10 concurrent users booking the same room -> strictly 1 succeeds, 9 return 409 BOOKING_ROOM_CONFLICT."""
    with concurrent_session_factory() as db:
        rt = RoomType(name="Standard Stress", base_price=Decimal("1000000.00"), max_guests=2, required_staff_count=1)
        db.add(rt)
        db.flush()
        room = Room(room_number="102", floor=1, room_type_id=rt.id, status="AVAILABLE", image_urls=[])
        db.add(room)
        db.flush()
        uids = [
            _seed_user(db, email=f"u{i}_r10@hms.vn", wallet="3000000.00", cccd=f"0792000161{i:02d}").id
            for i in range(10)
        ]
        room_id = room.id
        db.commit()

    barrier = threading.Barrier(10)
    ci = today_local() + timedelta(days=5)
    co = today_local() + timedelta(days=7)

    def worker(uid: int):
        with concurrent_session_factory() as db:
            u = db.get(User, uid)
            barrier.wait()
            try:
                booking_service.create_user_booking(
                    db,
                    u,
                    UserBookingCreateRequest(
                        room_id=room_id, check_in=ci, check_out=co, payment_source="WALLET"
                    ),
                )
                return (201, "OK")
            except AppError as exc:
                return (exc.status_code, exc.error_code)

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(worker, uids))

    assert results.count((201, "OK")) == 1
    assert results.count((409, "BOOKING_ROOM_CONFLICT")) == 9

    with concurrent_session_factory() as db:
        assert (
            db.scalar(select(func.count(Booking.id)).where(Booking.room_id == room_id, Booking.status == "CONFIRMED"))
            == 1
        )


def test_concurrent_2_last_wallet_balance_one_succeeds_one_400(concurrent_session_factory):
    """QT3: 2 concurrent wallet bookings competing for the last 1,000,000 balance -> 1 succeeds (201), 1 returns 400."""
    with concurrent_session_factory() as db:
        rt = RoomType(name="Std Wallet", base_price=Decimal("1000000.00"), max_guests=2, required_staff_count=1)
        db.add(rt)
        db.flush()
        r1 = Room(room_number="201", floor=2, room_type_id=rt.id, status="AVAILABLE", image_urls=[])
        r2 = Room(room_number="202", floor=2, room_type_id=rt.id, status="AVAILABLE", image_urls=[])
        db.add_all([r1, r2])
        db.flush()
        u = _seed_user(db, email="last_wallet@hms.vn", wallet="1000000.00", cccd="079200001620")
        uid, rids = u.id, [r1.id, r2.id]
        db.commit()

    barrier = threading.Barrier(2)
    ci = today_local() + timedelta(days=2)
    co = today_local() + timedelta(days=3)

    def worker(rid: int):
        with concurrent_session_factory() as db:
            u = db.get(User, uid)
            barrier.wait()
            try:
                booking_service.create_user_booking(
                    db,
                    u,
                    UserBookingCreateRequest(
                        room_id=rid, check_in=ci, check_out=co, payment_source="WALLET"
                    ),
                )
                return (201, "OK")
            except AppError as exc:
                return (exc.status_code, exc.error_code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, rids))

    assert results.count((201, "OK")) == 1
    assert results.count((400, "WALLET_INSUFFICIENT_BALANCE")) == 1

    with concurrent_session_factory() as db:
        u_after = db.get(User, uid)
        assert u_after.wallet_balance == Decimal("0.00")
        assert db.scalar(select(func.count(Booking.id)).where(Booking.user_id == uid)) == 1
        assert db.scalar(select(func.count(WalletTransaction.id)).where(WalletTransaction.user_id == uid)) == 1


def test_concurrent_2_last_vip_reward_normal_room_one_succeeds_one_400(concurrent_session_factory):
    """QT3: 2 concurrent bookings competing for the last VIP reward (100% off normal room) -> 1 succeeds (201), 1 returns 400."""
    with concurrent_session_factory() as db:
        rt = RoomType(name="Std Free", base_price=Decimal("1000000.00"), max_guests=2, required_staff_count=1)
        db.add(rt)
        db.flush()
        r1 = Room(room_number="301", floor=3, room_type_id=rt.id, status="AVAILABLE", image_urls=[])
        r2 = Room(room_number="302", floor=3, room_type_id=rt.id, status="AVAILABLE", image_urls=[])
        db.add_all([r1, r2])
        db.flush()
        u = _seed_user(
            db, email="last_vip_free@hms.vn", tier="VIP", wallet="0.00", vip_rewards=1, cccd="079200001630"
        )
        uid, rids = u.id, [r1.id, r2.id]
        db.commit()

    barrier = threading.Barrier(2)
    ci = today_local() + timedelta(days=3)
    co = today_local() + timedelta(days=4)

    def worker(rid: int):
        with concurrent_session_factory() as db:
            u = db.get(User, uid)
            barrier.wait()
            try:
                booking_service.create_user_booking(
                    db,
                    u,
                    UserBookingCreateRequest(
                        room_id=rid,
                        check_in=ci,
                        check_out=co,
                        payment_source="WALLET",
                        use_vip_reward=True,
                    ),
                )
                return (201, "OK")
            except AppError as exc:
                return (exc.status_code, exc.error_code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, rids))

    assert results.count((201, "OK")) == 1
    assert results.count((400, "VIP_REWARD_NOT_AVAILABLE")) == 1

    with concurrent_session_factory() as db:
        u_after = db.get(User, uid)
        assert u_after.vip_reward_count == 0
        assert db.scalar(select(func.count(Booking.id)).where(Booking.user_id == uid)) == 1
        assert db.scalar(select(func.count(WalletTransaction.id)).where(WalletTransaction.user_id == uid)) == 0


def test_concurrent_2_last_vip_reward_vip_room_50_percent_one_succeeds_one_400(concurrent_session_factory):
    """QT3: 2 concurrent bookings competing for the last VIP reward + 50% wallet balance on VIP rooms -> 1 succeeds, 1 returns 400."""
    with concurrent_session_factory() as db:
        rt_vip = RoomType(name="VIP Villa", base_price=Decimal("4000000.00"), max_guests=4, required_staff_count=2)
        db.add(rt_vip)
        db.flush()
        r1 = Room(room_number="401", floor=4, room_type_id=rt_vip.id, status="AVAILABLE", image_urls=[])
        r2 = Room(room_number="402", floor=4, room_type_id=rt_vip.id, status="AVAILABLE", image_urls=[])
        db.add_all([r1, r2])
        db.flush()
        u = _seed_user(
            db, email="last_vip_50@hms.vn", tier="VIP", wallet="2000000.00", vip_rewards=1, cccd="079200001640"
        )
        uid, rids = u.id, [r1.id, r2.id]
        db.commit()

    barrier = threading.Barrier(2)
    ci = today_local() + timedelta(days=4)
    co = today_local() + timedelta(days=5)

    def worker(rid: int):
        with concurrent_session_factory() as db:
            u = db.get(User, uid)
            barrier.wait()
            try:
                booking_service.create_user_booking(
                    db,
                    u,
                    UserBookingCreateRequest(
                        room_id=rid,
                        check_in=ci,
                        check_out=co,
                        payment_source="WALLET",
                        use_vip_reward=True,
                    ),
                )
                return 201
            except AppError as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, rids))

    assert results.count(201) == 1
    assert results.count(400) == 1

    with concurrent_session_factory() as db:
        u_after = db.get(User, uid)
        assert u_after.vip_reward_count == 0
        assert u_after.wallet_balance == Decimal("0.00")
        assert db.scalar(select(func.count(Booking.id)).where(Booking.user_id == uid)) == 1
        assert db.scalar(select(func.count(WalletTransaction.id)).where(WalletTransaction.user_id == uid)) == 1


def test_unit_exclusion_violation_on_user_and_guest_booking_maps_to_409_and_rolls_back(db_session):
    """Unit test: PostgreSQL btree_gist ExclusionViolation maps to 409 BOOKING_ROOM_CONFLICT and rolls back deductions."""
    rt_vip = RoomType(name="VIP Excl", base_price=Decimal("4000000.00"), max_guests=4, required_staff_count=2)
    db_session.add(rt_vip)
    db_session.flush()
    room = Room(room_number="501", floor=5, room_type_id=rt_vip.id, status="AVAILABLE", image_urls=[])
    db_session.add(room)
    u = _seed_user(
        db_session, email="excl_16@hms.vn", tier="VIP", wallet="5000000.00", vip_rewards=2, cccd="079200001650"
    )
    db_session.commit()

    today = today_local()
    pg_excl = psycopg.errors.ExclusionViolation(
        'conflicting key value violates exclusion constraint "excl_bookings_no_overlap"'
    )
    fake_ie = IntegrityError("INSERT INTO bookings ...", params={}, orig=pg_excl)

    # 1. User booking with WALLET + VIP reward rolls back completely on ExclusionViolation -> 409
    user_req = UserBookingCreateRequest(
        room_id=room.id,
        check_in=today + timedelta(days=2),
        check_out=today + timedelta(days=3),
        payment_source="WALLET",
        use_vip_reward=True,
    )
    with patch.object(db_session, "commit", side_effect=fake_ie):
        with pytest.raises(AppError) as user_exc:
            booking_service.create_user_booking(db_session, u, user_req)

    assert user_exc.value.status_code == 409
    assert user_exc.value.error_code == "BOOKING_ROOM_CONFLICT"
    db_session.refresh(u)
    assert u.wallet_balance == Decimal("5000000.00")
    assert u.vip_reward_count == 2

    # 2. Guest booking also maps ExclusionViolation -> 409 BOOKING_ROOM_CONFLICT
    guest_req = GuestBookingCreateRequest(
        room_id=room.id,
        check_in=today + timedelta(days=2),
        check_out=today + timedelta(days=3),
        guest_name="Nguyen Exclusion",
        guest_phone="0912345678",
        guest_cccd="079200001699",
    )
    with patch.object(db_session, "commit", side_effect=fake_ie):
        with pytest.raises(AppError) as guest_exc:
            booking_service.create_guest_booking(db_session, guest_req)

    assert guest_exc.value.status_code == 409
    assert guest_exc.value.error_code == "BOOKING_ROOM_CONFLICT"
