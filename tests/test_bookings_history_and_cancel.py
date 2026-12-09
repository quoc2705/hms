"""Issue #15: Unit & Integration tests for User Booking History/Detail (U06) and User/Guest Cancel (U07, G07, QT4)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
import threading

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.core.database import Base
from app.core.exceptions import AppError
from app.core.security import hash_cccd, hash_password
from app.core.time_utils import today_local
from app.models import Booking, Room, RoomType, User, WalletTransaction
from app.schemas.booking import UserCancelBookingRequest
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
        base_price=Decimal("3000000.00"),
        max_guests=4,
        required_staff_count=2,
    )
    db.add_all([rt_std, rt_vip])
    db.flush()
    r_std = Room(room_number="101", floor=1, room_type_id=rt_std.id, status="AVAILABLE", image_urls=[])
    r_vip = Room(room_number="301", floor=3, room_type_id=rt_vip.id, status="AVAILABLE", image_urls=[])
    db.add_all([r_std, r_vip])
    db.commit()
    return r_std, r_vip


def test_user_booking_history_detail_filters_idor_and_no_n_plus_1(client, db_session):
    u1 = make_user(db_session, email="u1_15@hms.vn", role="USER", cccd="079000001501")
    u2 = make_user(db_session, email="u2_15@hms.vn", role="USER", cccd="079000001502")
    staff = make_user(db_session, email="stf_15@hms.vn", role="STAFF", cccd="079000001503")
    r_std, r_vip = _seed_rooms(db_session)
    today = today_local()

    b1 = Booking(
        booking_code="BK15U101",
        user_id=u1.id,
        room_id=r_std.id,
        check_in=today + timedelta(days=2),
        check_out=today + timedelta(days=4),
        unit_price=Decimal("1000000.00"),
        final_price=Decimal("2000000.00"),
        payment_source="PAY_AT_HOTEL",
        status="PENDING",
    )
    b2 = Booking(
        booking_code="BK15U102",
        user_id=u1.id,
        room_id=r_vip.id,
        check_in=today + timedelta(days=10),
        check_out=today + timedelta(days=12),
        unit_price=Decimal("3000000.00"),
        final_price=Decimal("6000000.00"),
        payment_source="WALLET",
        paid_amount=Decimal("6000000.00"),
        status="CONFIRMED",
    )
    b_other = Booking(
        booking_code="BK15U201",
        user_id=u2.id,
        room_id=r_std.id,
        check_in=today + timedelta(days=5),
        check_out=today + timedelta(days=7),
        unit_price=Decimal("1000000.00"),
        final_price=Decimal("2000000.00"),
        payment_source="PAY_AT_HOTEL",
        status="PENDING",
    )
    db_session.add_all([b1, b2, b_other])
    db_session.commit()

    # RBAC: unauthenticated -> 401, STAFF -> 403
    assert client.get("/api/v1/bookings/me").status_code == 401
    assert client.get("/api/v1/bookings/me", headers=auth_header(staff)).status_code == 403

    # List u1's bookings with bounded query count (no N+1)
    query_count = 0

    def count_sql(_conn, _cursor, _stmt, _params, _ctx, _many):
        nonlocal query_count
        query_count += 1

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", count_sql)
    try:
        r_me = client.get("/api/v1/bookings/me?sort=finalPrice,desc", headers=auth_header(u1))
    finally:
        event.remove(engine, "before_cursor_execute", count_sql)

    assert r_me.status_code == 200
    assert [b["bookingCode"] for b in r_me.json()["data"]] == ["BK15U102", "BK15U101"]
    assert r_me.json()["meta"] == {"page": 1, "size": 20, "total": 2, "totalPages": 1}
    assert query_count <= 6

    # Filter by status & date range
    r_conf = client.get("/api/v1/bookings/me?status=CONFIRMED", headers=auth_header(u1))
    assert r_conf.status_code == 200
    assert [b["bookingCode"] for b in r_conf.json()["data"]] == ["BK15U102"]

    r_dates = client.get(
        f"/api/v1/bookings/me?fromDate={(today + timedelta(days=1)).isoformat()}"
        f"&toDate={(today + timedelta(days=6)).isoformat()}",
        headers=auth_header(u1),
    )
    assert [b["bookingCode"] for b in r_dates.json()["data"]] == ["BK15U101"]

    # Detail & IDOR protection (u2 viewing u1's booking -> 403, missing -> 404)
    r_det = client.get(f"/api/v1/bookings/me/{b2.id}", headers=auth_header(u1))
    assert r_det.status_code == 200 and r_det.json()["bookingCode"] == "BK15U102"
    assert client.get(f"/api/v1/bookings/me/{b2.id}", headers=auth_header(u2)).status_code == 403
    assert client.get("/api/v1/bookings/me/999999", headers=auth_header(u1)).status_code == 404


def test_user_cancel_refunds_wallet_and_vip_reward_and_blocks_invalid_transitions(client, db_session):
    vip_user = make_user(
        db_session,
        email="vip_15@hms.vn",
        role="USER",
        tier="VIP",
        wallet="1000000.00",
        cccd="079000001504",
    )
    vip_user.vip_reward_count = 0
    other_user = make_user(db_session, email="oth_15@hms.vn", role="USER", cccd="079000001505")
    r_std, r_vip = _seed_rooms(db_session)
    today = today_local()

    # Case 1: CONFIRMED VIP room with VIP reward (50% paid via WALLET = 1,500,000 + 1 VIP reward used)
    b_vip_paid = Booking(
        booking_code="BK15VIP50",
        user_id=vip_user.id,
        room_id=r_vip.id,
        check_in=today + timedelta(days=3),
        check_out=today + timedelta(days=4),
        unit_price=Decimal("3000000.00"),
        discount_percent=50,
        is_vip_reward_applied=True,
        final_price=Decimal("1500000.00"),
        payment_source="WALLET",
        paid_amount=Decimal("1500000.00"),
        status="CONFIRMED",
    )
    # Case 2: CONFIRMED Standard room with VIP reward (100% free = 0 paid_amount + 1 VIP reward used)
    b_vip_free = Booking(
        booking_code="BK15VIP100",
        user_id=vip_user.id,
        room_id=r_std.id,
        check_in=today + timedelta(days=6),
        check_out=today + timedelta(days=7),
        unit_price=Decimal("1000000.00"),
        discount_percent=100,
        is_vip_reward_applied=True,
        final_price=Decimal("0.00"),
        payment_source="WALLET",
        paid_amount=Decimal("0.00"),
        status="CONFIRMED",
    )
    # Case 3: APPROVED pay-at-hotel booking (paid_amount = 0)
    b_approved = Booking(
        booking_code="BK15APPR",
        user_id=vip_user.id,
        room_id=r_std.id,
        check_in=today + timedelta(days=8),
        check_out=today + timedelta(days=9),
        unit_price=Decimal("1000000.00"),
        final_price=Decimal("800000.00"),
        payment_source="PAY_AT_HOTEL",
        paid_amount=Decimal("0.00"),
        status="APPROVED",
    )
    # Case 4: Booking starting today_local() -> cannot cancel (today >= check_in -> 409)
    b_today = Booking(
        booking_code="BK15TODAY",
        user_id=vip_user.id,
        room_id=r_std.id,
        check_in=today,
        check_out=today + timedelta(days=1),
        unit_price=Decimal("1000000.00"),
        final_price=Decimal("1000000.00"),
        payment_source="PAY_AT_HOTEL",
        status="PENDING",
    )
    db_session.add_all([b_vip_paid, b_vip_free, b_approved, b_today])
    db_session.commit()

    hdr = auth_header(vip_user)

    # IDOR: other_user cannot cancel vip_user's booking -> 403
    assert (
        client.patch(f"/api/v1/bookings/me/{b_vip_paid.id}/cancel", headers=auth_header(other_user)).status_code
        == 403
    )

    # Cancel Case 1: refunds 1,500,000 to wallet (1.0M -> 2.5M), creates 1 REFUND tx, restores +1 VIP reward (0 -> 1)
    r_c1 = client.patch(
        f"/api/v1/bookings/me/{b_vip_paid.id}/cancel",
        headers=hdr,
        json={"cancelReason": "Đổi lịch công tác"},
    )
    assert r_c1.status_code == 200
    assert r_c1.json()["status"] == "CANCELLED"
    assert r_c1.json()["cancelReason"] == "Đổi lịch công tác"

    db_session.refresh(vip_user)
    assert vip_user.wallet_balance == Decimal("2500000.00")
    assert vip_user.vip_reward_count == 1
    refund_txs = db_session.scalars(
        select(WalletTransaction).where(
            WalletTransaction.booking_id == b_vip_paid.id,
            WalletTransaction.type == "REFUND",
        )
    ).all()
    assert len(refund_txs) == 1
    assert refund_txs[0].amount == Decimal("1500000.00")
    assert refund_txs[0].status == "COMPLETED"

    # Double-cancel Case 1 -> 409 BOOKING_INVALID_TRANSITION (NO second refund or VIP increment!)
    r_dup = client.patch(f"/api/v1/bookings/me/{b_vip_paid.id}/cancel", headers=hdr)
    assert r_dup.status_code == 409 and r_dup.json()["errorCode"] == "BOOKING_INVALID_TRANSITION"
    db_session.refresh(vip_user)
    assert vip_user.wallet_balance == Decimal("2500000.00")
    assert vip_user.vip_reward_count == 1

    # Cancel Case 2 (free VIP normal room): restores +1 VIP reward (1 -> 2), NO zero-amount WalletTransaction
    r_c2 = client.patch(f"/api/v1/bookings/me/{b_vip_free.id}/cancel", headers=hdr)
    assert r_c2.status_code == 200
    db_session.refresh(vip_user)
    assert vip_user.wallet_balance == Decimal("2500000.00")
    assert vip_user.vip_reward_count == 2
    free_txs = db_session.scalars(
        select(WalletTransaction).where(WalletTransaction.booking_id == b_vip_free.id)
    ).all()
    assert len(free_txs) == 0

    # Cancel Case 3 (APPROVED pay-at-hotel): status -> CANCELLED, wallet unchanged
    assert client.patch(f"/api/v1/bookings/me/{b_approved.id}/cancel", headers=hdr).status_code == 200
    db_session.refresh(vip_user)
    assert vip_user.wallet_balance == Decimal("2500000.00")

    # Cancel Case 4 (check_in == today_local()): blocked with 409 BOOKING_INVALID_TRANSITION
    r_today = client.patch(f"/api/v1/bookings/me/{b_today.id}/cancel", headers=hdr)
    assert r_today.status_code == 409 and r_today.json()["errorCode"] == "BOOKING_INVALID_TRANSITION"


def test_guest_cancel_verifies_cccd_and_scrubs_encrypted_cccd_and_phone(client, db_session):
    r_std, _ = _seed_rooms(db_session)
    today = today_local()
    plain_cccd = "079200889900"

    r_create = client.post(
        "/api/v1/bookings/guest",
        json={
            "roomId": r_std.id,
            "checkIn": (today + timedelta(days=3)).isoformat(),
            "checkOut": (today + timedelta(days=5)).isoformat(),
            "guestName": "Lê Thị Guest",
            "guestPhone": "0909123456",
            "guestCccd": plain_cccd,
        },
    )
    assert r_create.status_code == 201
    code = r_create.json()["bookingCode"]
    bk_id = r_create.json()["id"]

    # Unknown code -> 404
    assert (
        client.patch(
            "/api/v1/bookings/guest/BKNOTEXIST/cancel",
            json={"guestCccd": plain_cccd},
        ).status_code
        == 404
    )

    # Wrong CCCD -> 403 BOOKING_CCCD_MISMATCH
    r_wrong = client.patch(
        f"/api/v1/bookings/guest/{code}/cancel",
        json={"guestCccd": "079200000000"},
    )
    assert r_wrong.status_code == 403 and r_wrong.json()["errorCode"] == "BOOKING_CCCD_MISMATCH"

    # Valid CCCD cancels booking and scrubs guest_cccd_encrypted & guest_phone while keeping guest_cccd_hash
    r_ok = client.patch(
        f"/api/v1/bookings/guest/{code}/cancel",
        json={"guestCccd": plain_cccd, "cancelReason": "Bận việc đột xuất"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["status"] == "CANCELLED"
    assert r_ok.json()["guestPhone"] is None

    saved = db_session.get(Booking, bk_id)
    assert saved.status == "CANCELLED"
    assert saved.guest_cccd_encrypted is None
    assert saved.guest_phone is None
    assert saved.guest_cccd_hash == hash_cccd(plain_cccd)

    # Cancelling again -> 409 BOOKING_INVALID_TRANSITION
    r_again = client.patch(
        f"/api/v1/bookings/guest/{code}/cancel",
        json={"guestCccd": plain_cccd},
    )
    assert r_again.status_code == 409 and r_again.json()["errorCode"] == "BOOKING_INVALID_TRANSITION"


def test_concurrent_user_cancel_refunds_exactly_once(tmp_path):
    """10 concurrent cancel requests on a CONFIRMED wallet booking must refund wallet & VIP reward only ONCE."""
    db_file = tmp_path / "cancel_race.db"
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
            email="race_cancel@hms.vn",
            password_hash=hash_password("Secret@123"),
            full_name="Race User",
            role="USER",
            status="ACTIVE",
            member_tier="VIP",
            wallet_balance=Decimal("500000.00"),
            vip_reward_count=0,
        )
        rt = RoomType(name="VIP Race", base_price=Decimal("2000000.00"), max_guests=2, required_staff_count=2)
        s.add_all([u, rt])
        s.flush()
        rm = Room(room_number="801", floor=8, room_type_id=rt.id, status="AVAILABLE", image_urls=[])
        s.add(rm)
        s.flush()
        bk = Booking(
            booking_code="BKRACE15",
            user_id=u.id,
            room_id=rm.id,
            check_in=today_local() + timedelta(days=4),
            check_out=today_local() + timedelta(days=5),
            unit_price=Decimal("2000000.00"),
            discount_percent=50,
            is_vip_reward_applied=True,
            final_price=Decimal("1000000.00"),
            payment_source="WALLET",
            paid_amount=Decimal("1000000.00"),
            status="CONFIRMED",
        )
        s.add(bk)
        s.commit()
        uid, bkid = u.id, bk.id

    barrier = threading.Barrier(10)

    def worker():
        with SessionMaker() as ws:
            user_obj = ws.get(User, uid)
            barrier.wait()
            try:
                booking_service.cancel_user_booking(
                    ws, user_obj, bkid, UserCancelBookingRequest(cancel_reason="race")
                )
                return 200
            except AppError as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(lambda _: worker(), range(10)))

    assert results.count(200) == 1
    assert results.count(409) == 9

    with SessionMaker() as s:
        u_after = s.get(User, uid)
        assert u_after.wallet_balance == Decimal("1500000.00")
        assert u_after.vip_reward_count == 1
        tx_count = len(
            s.scalars(
                select(WalletTransaction).where(
                    WalletTransaction.booking_id == bkid, WalletTransaction.type == "REFUND"
                )
            ).all()
        )
        assert tx_count == 1

    engine.dispose()
