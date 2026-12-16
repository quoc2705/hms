"""Reset local SQLite database and prepare complete demo data for ALL 43 Issues (Milestone 2 + 3).

Covers all 4 role demo flows: GUEST -> USER -> STAFF -> ADMIN.

Usage:
    python prepare_demo_data.py
"""
from datetime import timedelta
from decimal import Decimal
import sys

from sqlalchemy import text

from app.core.database import Base, IS_SQLITE, SessionLocal, engine
from app.core.security import encrypt_cccd, hash_cccd, hash_password
from app.core.time_utils import now_local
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

sys.stdout.reconfigure(encoding="utf-8")


def reset_and_prepare_demo_data() -> None:
    if IS_SQLITE:
        with engine.begin() as conn:
            conn.execute(text("PRAGMA foreign_keys=OFF"))
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        with engine.begin() as conn:
            conn.execute(text("PRAGMA foreign_keys=ON"))
    else:
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        now = now_local()
        today = now.date()

        # 1. Users (Admin, 3 Staff, 3 Users: STANDARD / SILVER 4-of-5 / VIP 4-of-5)
        admin = User(
            email="admin@trexanh.vn",
            password_hash=hash_password("Admin@123"),
            full_name="Nguyễn Quản Trị",
            phone="0901000001",
            cccd_encrypted=encrypt_cccd("079090000001"),
            cccd_hash=hash_cccd("079090000001"),
            role="ADMIN",
            status="ACTIVE",
            wallet_balance=Decimal("0.00"),
            member_tier="VIP",
        )
        staff_rec = User(
            email="letan@trexanh.vn",
            password_hash=hash_password("Staff@123"),
            full_name="Trần Minh Lễ Tân",
            phone="0902000001",
            cccd_encrypted=encrypt_cccd("079091000002"),
            cccd_hash=hash_cccd("079091000002"),
            role="STAFF",
            status="ACTIVE",
        )
        staff_room1 = User(
            email="buong1@trexanh.vn",
            password_hash=hash_password("Staff@123"),
            full_name="Lê Thanh Trúc",
            phone="0902000002",
            cccd_encrypted=encrypt_cccd("079091000003"),
            cccd_hash=hash_cccd("079091000003"),
            role="STAFF",
            status="ACTIVE",
        )
        staff_room2 = User(
            email="buong2@trexanh.vn",
            password_hash=hash_password("Staff@123"),
            full_name="Phạm Ngọc Mai",
            phone="0902000003",
            cccd_encrypted=encrypt_cccd("079091000004"),
            cccd_hash=hash_cccd("079091000004"),
            role="STAFF",
            status="ACTIVE",
        )
        user_std = User(
            email="user@trexanh.vn",
            password_hash=hash_password("User@123"),
            full_name="Hoàng Minh Khôi",
            phone="0903000001",
            cccd_encrypted=encrypt_cccd("079092000005"),
            cccd_hash=hash_cccd("079092000005"),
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
            password_hash=hash_password("User@123"),
            full_name="Vũ Thảo Nguyên",
            phone="0903000002",
            cccd_encrypted=encrypt_cccd("079092000006"),
            cccd_hash=hash_cccd("079092000006"),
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
            password_hash=hash_password("User@123"),
            full_name="Đặng Gia Bảo",
            phone="0903000003",
            cccd_encrypted=encrypt_cccd("079092000007"),
            cccd_hash=hash_cccd("079092000007"),
            role="USER",
            status="ACTIVE",
            wallet_balance=Decimal("18500000.00"),
            member_tier="VIP",
            completed_stays_count=9,
            tier_stays_counter=4,
            vip_reward_count=2,
        )
        db.add_all([admin, staff_rec, staff_room1, staff_room2, user_std, user_silver, user_vip])
        db.flush()

        # 2. Room Types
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
            description="Phòng cao cấp có ban công riêng nhìn ra rặng trúc xanh.",
            base_price=Decimal("1650000.00"),
            max_guests=3,
            area_sqm=Decimal("42.00"),
            required_staff_count=1,
        )
        rt_vip = RoomType(
            name="VIP Sanctuary Villa",
            description="Biệt thự VIP định mức 2 nhân viên/ca kèm bồn tắm gỗ thảo mộc.",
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

        # 4. Rooms (6 rooms: 101-103, 201-202, 301)
        rooms_spec = [
            ("101", 1, rt_std, "AVAILABLE", "Phòng Standard tầng 1 hướng vườn tre.", [0, 3, 4], ["/static/images/room-standard.jpg"]),
            ("102", 1, rt_std, "AVAILABLE", "Phòng Standard tràn ngập ánh sáng tự nhiên.", [0, 3, 4, 5], ["/static/images/room-standard.jpg"]),
            ("103", 1, rt_std, "MAINTENANCE", "Phòng đang bảo dưỡng định kỳ.", [0, 3], ["/static/images/room-standard.jpg"]),
            ("201", 2, rt_deluxe, "AVAILABLE", "Phòng Deluxe tầng 2 có ban công và bồn tắm gỗ.", [0, 1, 2, 3, 4, 5], ["/static/images/room-deluxe.jpg"]),
            ("202", 2, rt_deluxe, "AVAILABLE", "Phòng Deluxe góc vườn trúc yên tĩnh.", [0, 1, 3, 4, 5], ["/static/images/room-deluxe.jpg"]),
            ("301", 3, rt_vip, "AVAILABLE", "VIP Sanctuary Villa tầng thượng, 2 nhân viên/ca.", [0, 1, 2, 3, 4, 5], ["/static/images/room-vip.jpg"]),
        ]
        rooms: dict[str, Room] = {}
        for num, floor, rtype, st, desc, am_idxs, imgs in rooms_spec:
            r = Room(
                room_number=num,
                floor=floor,
                room_type_id=rtype.id,
                status=st,
                description=desc,
                image_urls=imgs,
            )
            db.add(r)
            db.flush()
            for idx in am_idxs:
                db.add(RoomAmenity(room_id=r.id, amenity_id=amenities[idx].id))
            rooms[num] = r

        # 5. Shift Assignments (today & yesterday for on-duty complaint lookup + capacity tests)
        db.add_all([
            ShiftAssignment(room_id=None, staff_id=staff_rec.id, duty_role="RECEPTIONIST", work_date=today, shift_type="MORNING"),
            ShiftAssignment(room_id=None, staff_id=staff_rec.id, duty_role="RECEPTIONIST", work_date=today - timedelta(days=1), shift_type="MORNING"),
            ShiftAssignment(room_id=rooms["101"].id, staff_id=staff_room1.id, duty_role="ROOM_STAFF", work_date=today, shift_type="MORNING"),
            ShiftAssignment(room_id=rooms["202"].id, staff_id=staff_room1.id, duty_role="ROOM_STAFF", work_date=today - timedelta(days=1), shift_type="AFTERNOON"),
            ShiftAssignment(room_id=rooms["301"].id, staff_id=staff_room1.id, duty_role="ROOM_STAFF", work_date=today, shift_type="MORNING"),
            ShiftAssignment(room_id=rooms["301"].id, staff_id=staff_room2.id, duty_role="ROOM_STAFF", work_date=today, shift_type="MORNING"),
        ])

        # 6. Demo Bookings covering ALL 4 roles (Issues #1-#43):
        # --- GUEST FLOW ---
        # (g1) BKGUESTCANC: Guest PENDING (P.202) -> Demo Guest self-cancel (#15)
        b_guest_cancel = Booking(
            booking_code="BKGUESTCANC",
            user_id=None,
            room_id=rooms["202"].id,
            guest_name="Nguyễn Văn An",
            guest_phone="0912345678",
            guest_cccd_encrypted=encrypt_cccd("079200112233"),
            guest_cccd_hash=hash_cccd("079200112233"),
            note="Đơn mẫu để demo Guest tự hủy.",
            check_in=today + timedelta(days=5),
            check_out=today + timedelta(days=7),
            unit_price=rt_deluxe.base_price,
            discount_percent=0,
            is_vip_reward_applied=False,
            final_price=Decimal("3300000.00"),
            payment_source="PAY_AT_HOTEL",
            paid_amount=Decimal("0.00"),
            status="PENDING",
        )
        # (g2) BKCMPGUEST: Guest CHECKED_OUT 6h ago (P.202, <= 48h) -> Demo Guest on-duty lookup (#37) & complaint (#38)
        b_guest_cmp_ok = Booking(
            booking_code="BKCMPGUEST",
            user_id=None,
            room_id=rooms["202"].id,
            guest_name="Phạm Minh Đức",
            guest_phone=None,
            guest_cccd_encrypted=None,
            guest_cccd_hash=hash_cccd("079200888111"),
            note="Đã check-out 6 giờ trước, đủ điều kiện khiếu nại <= 48h.",
            check_in=today - timedelta(days=2),
            check_out=today,
            unit_price=rt_deluxe.base_price,
            discount_percent=0,
            is_vip_reward_applied=False,
            final_price=Decimal("3300000.00"),
            payment_source="PAY_AT_HOTEL",
            paid_amount=Decimal("3300000.00"),
            status="CHECKED_OUT",
            checked_in_by=staff_rec.id,
            checked_out_at=now - timedelta(hours=6),
        )
        # (g3) BKCMPOLD48: Guest CHECKED_OUT 52h ago (> 48h) -> Demo 400 COMPLAINT_NOT_ELIGIBLE
        b_guest_cmp_old = Booking(
            booking_code="BKCMPOLD48",
            user_id=None,
            room_id=rooms["202"].id,
            guest_name="Trịnh Quá Hạn",
            guest_phone=None,
            guest_cccd_encrypted=None,
            guest_cccd_hash=hash_cccd("079200888222"),
            note="Đã check-out quá 48h.",
            check_in=today - timedelta(days=5),
            check_out=today - timedelta(days=3),
            unit_price=rt_deluxe.base_price,
            discount_percent=0,
            is_vip_reward_applied=False,
            final_price=Decimal("3300000.00"),
            payment_source="PAY_AT_HOTEL",
            paid_amount=Decimal("3300000.00"),
            status="CHECKED_OUT",
            checked_in_by=staff_rec.id,
            checked_out_at=now - timedelta(hours=52),
        )

        # --- STAFF FLOW ---
        # (s1) BKCHECKIN01: Guest APPROVED today (P.102) -> Demo Staff lookup (#19) & Check-in cash (#20)
        b_checkin_today = Booking(
            booking_code="BKCHECKIN01",
            user_id=None,
            room_id=rooms["102"].id,
            guest_name="Trần Minh Khánh",
            guest_phone="0912555666",
            guest_cccd_encrypted=encrypt_cccd("079200555666"),
            guest_cccd_hash=hash_cccd("079200555666"),
            note="Khách nhận phòng hôm nay, thu tiền tại quầy.",
            check_in=today,
            check_out=today + timedelta(days=2),
            unit_price=rt_std.base_price,
            discount_percent=0,
            is_vip_reward_applied=False,
            final_price=Decimal("1900000.00"),
            payment_source="PAY_AT_HOTEL",
            paid_amount=Decimal("0.00"),
            status="APPROVED",
        )
        # (s2) BKNOSHOW01: Guest APPROVED overdue yesterday (P.201) -> Demo NO_SHOW (#21)
        b_noshow = Booking(
            booking_code="BKNOSHOW01",
            user_id=None,
            room_id=rooms["201"].id,
            guest_name="Lê Quốc Huy",
            guest_phone="0912777888",
            guest_cccd_encrypted=encrypt_cccd("079200777888"),
            guest_cccd_hash=hash_cccd("079200777888"),
            note="Quá ngày check-in chưa đến nhận phòng.",
            check_in=today - timedelta(days=1),
            check_out=today + timedelta(days=1),
            unit_price=rt_deluxe.base_price,
            discount_percent=0,
            is_vip_reward_applied=False,
            final_price=Decimal("3300000.00"),
            payment_source="PAY_AT_HOTEL",
            paid_amount=Decimal("0.00"),
            status="APPROVED",
        )
        # (s3) BKSILVERCO: SILVER User CHECKED_IN (P.101, 4/5 stays) -> Check-out upgrades SILVER -> VIP (#22)
        b_silver_co = Booking(
            booking_code="BKSILVERCO",
            user_id=user_silver.id,
            room_id=rooms["101"].id,
            note="Lần lưu trú thứ 5 của khách SILVER.",
            check_in=today - timedelta(days=1),
            check_out=today + timedelta(days=1),
            unit_price=rt_std.base_price,
            discount_percent=10,
            is_vip_reward_applied=False,
            final_price=Decimal("1710000.00"),
            payment_source="WALLET",
            paid_amount=Decimal("1710000.00"),
            paid_at=now - timedelta(days=2),
            status="CHECKED_IN",
            checked_in_by=staff_rec.id,
        )
        # (s4) BKVIPCO001: VIP User CHECKED_IN (P.301, 4/5 stays) -> Demo User complaint (#38) & Check-out +1 VIP reward (#22)
        b_vip_co = Booking(
            booking_code="BKVIPCO001",
            user_id=user_vip.id,
            room_id=rooms["301"].id,
            note="Chuẩn bị trà sen tại phòng VIP.",
            check_in=today,
            check_out=today + timedelta(days=2),
            unit_price=rt_vip.base_price,
            discount_percent=20,
            is_vip_reward_applied=False,
            final_price=Decimal("6080000.00"),
            payment_source="WALLET",
            paid_amount=Decimal("6080000.00"),
            paid_at=now - timedelta(hours=3),
            status="CHECKED_IN",
            checked_in_by=staff_rec.id,
        )

        # --- ADMIN BOOKING APPROVAL FLOW (#31-#32) ---
        # (a1 & a2) Two overlapping PENDING bookings on Room 201 (today+8 -> today+10) -> Approve #1 OK, Approve #2 -> 409 conflict, then Reject #2!
        b_pnd1 = Booking(
            booking_code="BKPENDING1",
            user_id=None,
            room_id=rooms["201"].id,
            guest_name="Võ Khách Thứ Nhất",
            guest_phone="0904111222",
            guest_cccd_encrypted=encrypt_cccd("079200411222"),
            guest_cccd_hash=hash_cccd("079200411222"),
            note="Đơn chờ duyệt số 1 (trùng ngày với BKPENDING2).",
            check_in=today + timedelta(days=8),
            check_out=today + timedelta(days=10),
            unit_price=rt_deluxe.base_price,
            discount_percent=0,
            is_vip_reward_applied=False,
            final_price=Decimal("3300000.00"),
            payment_source="PAY_AT_HOTEL",
            paid_amount=Decimal("0.00"),
            status="PENDING",
        )
        b_pnd2 = Booking(
            booking_code="BKPENDING2",
            user_id=None,
            room_id=rooms["201"].id,
            guest_name="Đỗ Khách Thứ Hai",
            guest_phone="0904333444",
            guest_cccd_encrypted=encrypt_cccd("079200433444"),
            guest_cccd_hash=hash_cccd("079200433444"),
            note="Đơn chờ duyệt số 2 (trùng ngày với BKPENDING1 -> 409 khi duyệt sau).",
            check_in=today + timedelta(days=8),
            check_out=today + timedelta(days=10),
            unit_price=rt_deluxe.base_price,
            discount_percent=0,
            is_vip_reward_applied=False,
            final_price=Decimal("3300000.00"),
            payment_source="PAY_AT_HOTEL",
            paid_amount=Decimal("0.00"),
            status="PENDING",
        )
        # (a3) Overdue PENDING booking (check_in = today - 2) -> Demo 409 BOOKING_EXPIRED on approve!
        b_pnd_exp = Booking(
            booking_code="BKEXPIRED1",
            user_id=None,
            room_id=rooms["102"].id,
            guest_name="Ngô Đơn Quá Hạn",
            guest_phone="0904555666",
            guest_cccd_encrypted=encrypt_cccd("079200455666"),
            guest_cccd_hash=hash_cccd("079200455666"),
            note="Đơn PENDING đã qua ngày nhận phòng -> Admin bấm duyệt trả 409 BOOKING_EXPIRED.",
            check_in=today - timedelta(days=2),
            check_out=today,
            unit_price=rt_std.base_price,
            discount_percent=0,
            is_vip_reward_applied=False,
            final_price=Decimal("1900000.00"),
            payment_source="PAY_AT_HOTEL",
            paid_amount=Decimal("0.00"),
            status="PENDING",
        )

        db.add_all([
            b_guest_cancel,
            b_guest_cmp_ok,
            b_guest_cmp_old,
            b_checkin_today,
            b_noshow,
            b_silver_co,
            b_vip_co,
            b_pnd1,
            b_pnd2,
            b_pnd_exp,
        ])
        db.flush()

        # 7. Wallet Transactions (Issue #6 & #7)
        db.add_all([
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
                tx_code="DEP261214STD01",
                user_id=user_std.id,
                type="DEPOSIT",
                amount=Decimal("3500000.00"),
                status="PENDING",
            ),
        ])

        # 8. Sample OPEN Complaint (for Admin resolve demo #40)
        db.add(
            Complaint(
                booking_id=b_vip_co.id,
                target_type="ROOM",
                target_staff_id=None,
                reason="Nước nóng trong bồn tắm gỗ thảo mộc lên hơi chậm.",
                status="OPEN",
            )
        )

        db.commit()
        print(f"=== ĐÃ NẠP ĐỦ DATA DEMO FULL 43 ISSUE (ngày {today}) ===")
        print("  - GUEST : BKGUESTCANC (hủy), BKCMPGUEST (khiếu nại <=48h), BKCMPOLD48 (>48h -> 400)")
        print("  - USER  : user@trexanh.vn (PENDING 3.5tr), silver@trexanh.vn (4/5), vip@trexanh.vn (2 lượt VIP, 4/5)")
        print("  - STAFF : BKCHECKIN01 (Check-in hôm nay), BKNOSHOW01 (quá hạn), BKSILVERCO (lên VIP), BKVIPCO001 (+1 lượt VIP)")
        print("  - ADMIN : BKPENDING1 & BKPENDING2 (tranh chấp duyệt), BKEXPIRED1 (409 BOOKING_EXPIRED), DEP261214STD01 (duyệt 3.5tr)")
    finally:
        db.close()


if __name__ == "__main__":
    reset_and_prepare_demo_data()
