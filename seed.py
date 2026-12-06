"""Idempotent seed script for Hotel Management System (HMS) — Issue #1."""
import base64
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
import os
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import bcrypt
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select

from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.models import (
    Amenity,
    Booking,
    Complaint,
    Room,
    RoomAmenity,
    RoomType,
    ShiftAssignment,
    User,
    WalletTransaction,
)


def _now_local() -> datetime:
    try:
        tz = ZoneInfo(settings.TIMEZONE)
    except ZoneInfoNotFoundError:
        tz = timezone(timedelta(hours=7))
    return datetime.now(tz)


def _hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt(rounds=10)).decode("utf-8")


def _encrypt_cccd(cccd: str) -> str:
    key = hashlib.sha256(settings.CCCD_AES_KEY.encode("utf-8")).digest()
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, cccd.encode("utf-8"), None)
    return base64.b64encode(nonce + ct).decode("ascii")


def _hash_cccd(cccd: str) -> str:
    return hmac.new(
        settings.CCCD_HMAC_KEY.encode("utf-8"),
        cccd.strip().encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def seed_data() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.scalar(select(User.id).where(User.email == "admin@trexanh.vn")) is not None:
            print("Seed data already exists — skipping.")
            return

        now = _now_local()
        today = now.date()

        # 1. Users (Admin, Staff, STANDARD / SILVER / VIP Members)
        admin = User(
            email="admin@trexanh.vn",
            password_hash=_hash_password("Admin@123"),
            full_name="Nguyễn Quản Trị",
            phone="0901000001",
            cccd_encrypted=_encrypt_cccd("079090000001"),
            cccd_hash=_hash_cccd("079090000001"),
            role="ADMIN",
            status="ACTIVE",
            wallet_balance=Decimal("0.00"),
            member_tier="VIP",
        )
        staff_rec = User(
            email="letan@trexanh.vn",
            password_hash=_hash_password("Staff@123"),
            full_name="Trần Minh Lễ Tân",
            phone="0902000001",
            cccd_encrypted=_encrypt_cccd("079091000002"),
            cccd_hash=_hash_cccd("079091000002"),
            role="STAFF",
            status="ACTIVE",
            wallet_balance=Decimal("0.00"),
            member_tier="STANDARD",
        )
        staff_room1 = User(
            email="buong1@trexanh.vn",
            password_hash=_hash_password("Staff@123"),
            full_name="Lê Thanh Trúc",
            phone="0902000002",
            cccd_encrypted=_encrypt_cccd("079091000003"),
            cccd_hash=_hash_cccd("079091000003"),
            role="STAFF",
            status="ACTIVE",
            wallet_balance=Decimal("0.00"),
            member_tier="STANDARD",
        )
        staff_room2 = User(
            email="buong2@trexanh.vn",
            password_hash=_hash_password("Staff@123"),
            full_name="Phạm Ngọc Mai",
            phone="0902000003",
            cccd_encrypted=_encrypt_cccd("079091000004"),
            cccd_hash=_hash_cccd("079091000004"),
            role="STAFF",
            status="ACTIVE",
            wallet_balance=Decimal("0.00"),
            member_tier="STANDARD",
        )
        user_std = User(
            email="user@trexanh.vn",
            password_hash=_hash_password("User@123"),
            full_name="Hoàng Minh Khôi",
            phone="0903000001",
            cccd_encrypted=_encrypt_cccd("079092000005"),
            cccd_hash=_hash_cccd("079092000005"),
            role="USER",
            status="ACTIVE",
            wallet_balance=Decimal("2500000.00"),
            member_tier="STANDARD",
            completed_stays_count=1,
            tier_stays_counter=0,
            vip_reward_count=0,
        )
        user_silver = User(
            email="silver@trexanh.vn",
            password_hash=_hash_password("User@123"),
            full_name="Vũ Thảo Nguyên",
            phone="0903000002",
            cccd_encrypted=_encrypt_cccd("079092000006"),
            cccd_hash=_hash_cccd("079092000006"),
            role="USER",
            status="ACTIVE",
            wallet_balance=Decimal("6500000.00"),
            member_tier="SILVER",
            completed_stays_count=4,
            tier_stays_counter=4,
            vip_reward_count=0,
        )
        user_vip = User(
            email="vip@trexanh.vn",
            password_hash=_hash_password("User@123"),
            full_name="Đặng Gia Bảo",
            phone="0903000003",
            cccd_encrypted=_encrypt_cccd("079092000007"),
            cccd_hash=_hash_cccd("079092000007"),
            role="USER",
            status="ACTIVE",
            wallet_balance=Decimal("18500000.00"),
            member_tier="VIP",
            completed_stays_count=10,
            tier_stays_counter=5,
            vip_reward_count=2,
        )
        db.add_all([admin, staff_rec, staff_room1, staff_room2, user_std, user_silver, user_vip])
        db.flush()

        # 2. Room Types (1 staff normal, 2 staff VIP)
        rt_std = RoomType(
            name="Standard Tre Xanh",
            description="Phòng tiêu chuẩn thiết kế tre mộc, hướng vườn tre.",
            base_price=Decimal("950000.00"),
            max_guests=2,
            area_sqm=Decimal("28.00"),
            required_staff_count=1,
        )
        rt_deluxe = RoomType(
            name="Deluxe Vườn Trúc",
            description="Phòng cao cấp kèm ban công riêng nhìn ra rặng trúc xanh.",
            base_price=Decimal("1650000.00"),
            max_guests=3,
            area_sqm=Decimal("42.00"),
            required_staff_count=1,
        )
        rt_vip = RoomType(
            name="VIP Sanctuary Villa",
            description="Biệt thự VIP với định mức 2 nhân viên/ca và bồn tắm thảo mộc.",
            base_price=Decimal("3800000.00"),
            max_guests=4,
            area_sqm=Decimal("88.00"),
            required_staff_count=2,
        )
        db.add_all([rt_std, rt_deluxe, rt_vip])
        db.flush()

        # 3. Amenities
        amenities = [
            Amenity(name="Wi-Fi tốc độ cao", icon="wifi", description="Internet cáp quang miễn phí"),
            Amenity(name="Ban công vườn tre", icon="balcony", description="Ban công rộng ngắm vườn tre"),
            Amenity(name="Bồn tắm gỗ thảo mộc", icon="bath", description="Bồn ngâm lá tre thiên nhiên"),
            Amenity(name="Điều hòa 2 chiều", icon="ac", description="Hệ thống điều hòa êm ái"),
            Amenity(name="Trà đạo Tre Xanh", icon="tea", description="Bộ ấm trà gốm & trà hữu cơ"),
            Amenity(name="Smart TV 55 inch", icon="tv", description="Màn hình 4K giải trí"),
        ]
        db.add_all(amenities)
        db.flush()

        # 4. Rooms
        rooms_spec = [
            ("101", 1, rt_std, "AVAILABLE", "Phòng Standard tầng 1 hướng vườn tre.", [0, 3, 4]),
            ("102", 1, rt_std, "AVAILABLE", "Phòng Standard tràn ngập ánh sáng tự nhiên.", [0, 3, 4, 5]),
            ("103", 1, rt_std, "MAINTENANCE", "Phòng đang bảo dưỡng định kỳ.", [0, 3]),
            ("201", 2, rt_deluxe, "AVAILABLE", "Phòng Deluxe tầng 2 có ban công và bồn tắm.", [0, 1, 2, 3, 4, 5]),
            ("301", 3, rt_vip, "AVAILABLE", "VIP Sanctuary Villa tầng thượng, 2 nhân viên/ca.", [0, 1, 2, 3, 4, 5]),
        ]
        rooms = []
        for num, floor, rtype, st, desc, am_idxs in rooms_spec:
            r = Room(
                room_number=num,
                floor=floor,
                room_type_id=rtype.id,
                status=st,
                description=desc,
                image_urls=[],
            )
            db.add(r)
            db.flush()
            for idx in am_idxs:
                db.add(RoomAmenity(room_id=r.id, amenity_id=amenities[idx].id))
            rooms.append(r)

        # 5. Shift Assignments
        shifts = [
            ShiftAssignment(room_id=None, staff_id=staff_rec.id, duty_role="RECEPTIONIST", work_date=today, shift_type="MORNING"),
            ShiftAssignment(room_id=rooms[0].id, staff_id=staff_room1.id, duty_role="ROOM_STAFF", work_date=today, shift_type="MORNING"),
            ShiftAssignment(room_id=rooms[4].id, staff_id=staff_room1.id, duty_role="ROOM_STAFF", work_date=today, shift_type="MORNING"),
            ShiftAssignment(room_id=rooms[4].id, staff_id=staff_room2.id, duty_role="ROOM_STAFF", work_date=today, shift_type="MORNING"),
        ]
        db.add_all(shifts)

        # 6. Sample Bookings
        b_vip = Booking(
            booking_code="BK261202VIP1",
            user_id=user_vip.id,
            room_id=rooms[4].id,
            note="Chuẩn bị trà sen tại phòng.",
            check_in=today,
            check_out=today + timedelta(days=2),
            unit_price=rt_vip.base_price,
            discount_percent=20,
            is_vip_reward_applied=False,
            final_price=Decimal("6080000.00"),
            payment_source="WALLET",
            paid_amount=Decimal("6080000.00"),
            paid_at=now - timedelta(hours=4),
            status="CHECKED_IN",
            checked_in_by=staff_rec.id,
        )
        b_guest = Booking(
            booking_code="BK261205GST1",
            user_id=None,
            room_id=rooms[0].id,
            guest_name="Nguyễn Văn An",
            guest_phone="0912345678",
            guest_cccd_encrypted=_encrypt_cccd("079200112233"),
            guest_cccd_hash=_hash_cccd("079200112233"),
            note="Khách đặt cuối tuần.",
            check_in=today + timedelta(days=3),
            check_out=today + timedelta(days=5),
            unit_price=rt_std.base_price,
            discount_percent=0,
            is_vip_reward_applied=False,
            final_price=Decimal("1900000.00"),
            payment_source="PAY_AT_HOTEL",
            paid_amount=Decimal("0.00"),
            status="PENDING",
        )
        db.add_all([b_vip, b_guest])
        db.flush()

        # 7. Wallet Transactions
        db.add_all(
            [
                WalletTransaction(
                    tx_code="DEP261125VIP01",
                    user_id=user_vip.id,
                    type="DEPOSIT",
                    amount=Decimal("25000000.00"),
                    status="COMPLETED",
                    approved_by=admin.id,
                    approved_at=now - timedelta(days=7),
                ),
                WalletTransaction(
                    tx_code="DEP261202STD01",
                    user_id=user_std.id,
                    type="DEPOSIT",
                    amount=Decimal("3500000.00"),
                    status="PENDING",
                ),
            ]
        )

        # 8. Sample Complaint
        db.add(
            Complaint(
                booking_id=b_vip.id,
                target_type="ROOM",
                target_staff_id=None,
                reason="Nước nóng trong bồn tắm gỗ thảo mộc lên hơi chậm.",
                status="OPEN",
            )
        )

        db.commit()
        print("Seeded HMS sample data successfully!")
    finally:
        db.close()


if __name__ == "__main__":
    seed_data()
