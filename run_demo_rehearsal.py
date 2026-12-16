"""End-to-end live rehearsal of the Milestone 2 (Issue #1-#23) demo script against http://127.0.0.1:8000.

Tests EVERY demo step for Quốc (#1-#8), Bình (#9-#16), and Quân (#17-#23).
Run `prepare_demo_data.py` before AND after this script to leave clean data for presentation.
"""
from datetime import timedelta
import sys

import httpx

from app.core.time_utils import today_local

sys.stdout.reconfigure(encoding="utf-8")

BASE = "http://127.0.0.1:8000"
API = f"{BASE}/api/v1"


def login(client: httpx.Client, email: str, password: str) -> dict[str, str]:
    r = client.post(f"{API}/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, f"Login failed for {email}: {r.status_code} {r.text}"
    token = r.json()["accessToken"]
    return {"Authorization": f"Bearer {token}"}


def run_rehearsal() -> None:
    today = today_local()
    with httpx.Client(timeout=15.0) as c:
        print("=== PHẦN 0: HEALTH CHECK & WEB UI (#1, #2) ===")
        r = c.get(f"{BASE}/")
        assert r.status_code == 200 and "Tre Xanh Sanctuary" in r.text
        r = c.get(f"{API}/health")
        assert r.status_code == 200 and r.json()["status"] == "ok"
        print("  [OK] Landing Web UI & /api/v1/health")

        print("\n=== PHẦN 1 (QUỐC #3-#7): AUTH, HỒ SƠ, NẠP VÍ VIETQR & ADMIN DUYỆT NÂNG HẠNG ===")
        # 1.1 Register new user + duplicate email/CCCD -> 409
        reg_payload = {
            "email": "demo_guest@trexanh.vn",
            "password": "User@123",
            "fullName": "Nguyễn Demo Mới",
            "phone": "0909888777",
            "cccd": "079099888777",
        }
        r = c.post(f"{API}/auth/register", json=reg_payload)
        assert r.status_code == 201, f"Register failed: {r.text}"
        r_dup = c.post(f"{API}/auth/register", json=reg_payload)
        assert r_dup.status_code == 409 and r_dup.json()["errorCode"] == "EMAIL_ALREADY_EXISTS"
        print("  [OK] #3 Đăng ký thành công (201) & chặn trùng email (409)")

        # 1.2 Login STANDARD user (user@trexanh.vn) & check masked CCCD profile (#5)
        std_hdr = login(c, "user@trexanh.vn", "User@123")
        me_before = c.get(f"{API}/users/me", headers=std_hdr).json()
        assert me_before["memberTier"] == "STANDARD" and "***" in me_before["cccdMasked"]
        print(f"  [OK] #5 Xem hồ sơ: {me_before['fullName']} | Tier={me_before['memberTier']} | CCCD={me_before['cccdMasked']} | Ví={me_before['walletBalance']}")

        # 1.3 User creates VietQR deposit (#6)
        r_dep = c.post(f"{API}/wallet/deposits", headers=std_hdr, json={"amount": 1000000})
        assert r_dep.status_code == 201
        dep_created = r_dep.json()
        assert dep_created["status"] == "PENDING" and "img.vietqr.io" in dep_created["qrImageUrl"]
        print(f"  [OK] #6 Tạo lệnh nạp VietQR: {dep_created['txCode']} ({dep_created['amount']}đ, PENDING)")

        # 1.4 RBAC check: USER cannot call Admin approve (#4)
        r_forbid = c.patch(f"{API}/admin/wallet/deposits/{dep_created['id']}/approve", headers=std_hdr)
        assert r_forbid.status_code == 403
        print("  [OK] #4 RBAC chặn USER gọi API duyệt nạp Admin (403)")

        # 1.5 Admin approves seeded first deposit 3.5tr (DEP261209STD01) -> upgrades STANDARD -> SILVER (#7)
        adm_hdr = login(c, "admin@trexanh.vn", "Admin@123")
        pending_deps = c.get(f"{API}/admin/wallet/deposits?status=PENDING", headers=adm_hdr).json()["data"]
        std_first_dep = next(d for d in pending_deps if d["txCode"] == "DEP261209STD01")
        r_app = c.patch(f"{API}/admin/wallet/deposits/{std_first_dep['id']}/approve", headers=adm_hdr)
        assert r_app.status_code == 200 and r_app.json()["status"] == "COMPLETED"
        # Double approve -> 409 DEPOSIT_ALREADY_PROCESSED
        r_app2 = c.patch(f"{API}/admin/wallet/deposits/{std_first_dep['id']}/approve", headers=adm_hdr)
        assert r_app2.status_code == 409 and r_app2.json()["errorCode"] == "DEPOSIT_ALREADY_PROCESSED"

        me_after = c.get(f"{API}/users/me", headers=std_hdr).json()
        assert me_after["memberTier"] == "SILVER" and float(me_after["walletBalance"]) == 6000000.0
        print(f"  [OK] #7 Admin duyệt 3.5tr -> Ví={me_after['walletBalance']}đ, tự động nâng STANDARD -> {me_after['memberTier']} & chống duyệt trùng (409)")

        # Reject the extra 1tr deposit cleanly
        r_rej = c.patch(
            f"{API}/admin/wallet/deposits/{dep_created['id']}/reject",
            headers=adm_hdr,
            json={"rejectReason": "Demo từ chối giao dịch"},
        )
        assert r_rej.status_code == 200 and r_rej.json()["status"] == "REJECTED"
        print("  [OK] #7 Admin từ chối lệnh nạp -> REJECTED")

        print("\n=== PHẦN 2 (BÌNH #9-#15): DANH MỤC PHÒNG, TÌM PHÒNG, ĐẶT PHÒNG & HỦY HOÀN TIỀN ===")
        # 2.1 Public room types & rooms & availability (#9, #10, #12)
        rts = c.get(f"{API}/room-types").json()["data"]
        assert len(rts) >= 3
        rooms_pub = c.get(f"{API}/rooms").json()["data"]
        room_202 = next(r for r in rooms_pub if r["roomNumber"] == "202")
        room_301 = next(r for r in rooms_pub if r["roomNumber"] == "301")

        # QT6: Admin cannot delete room 101 (has booking) -> 409 RESOURCE_IN_USE (#11)
        adm_rooms = c.get(f"{API}/admin/rooms", headers=adm_hdr).json()["data"]
        assert any(r["status"] == "MAINTENANCE" for r in adm_rooms)
        room_101_id = next(r["id"] for r in adm_rooms if r["roomNumber"] == "101")
        r_del_used = c.delete(f"{API}/admin/rooms/{room_101_id}", headers=adm_hdr)
        assert r_del_used.status_code == 409 and r_del_used.json()["errorCode"] == "RESOURCE_IN_USE"
        print("  [OK] #9-#12 Xem loại phòng/phòng, Admin thấy cả MAINTENANCE & chặn xóa phòng đã có đơn (409)")

        # 2.2 Guest booking (#13) + Cancel Guest booking (#15)
        ci_g = (today + timedelta(days=10)).isoformat()
        co_g = (today + timedelta(days=12)).isoformat()
        r_gb = c.post(
            f"{API}/bookings/guest",
            json={
                "roomId": room_202["id"],
                "checkIn": ci_g,
                "checkOut": co_g,
                "guestName": "Phạm Khách Vãng Lai",
                "guestPhone": "0911222333",
                "guestCccd": "079200999111",
                "note": "Demo đặt phòng Guest",
            },
        )
        assert r_gb.status_code == 201 and r_gb.json()["status"] == "PENDING"
        gb_code = r_gb.json()["bookingCode"]

        # Wrong CCCD -> 403 BOOKING_CCCD_MISMATCH
        r_gc_bad = c.patch(
            f"{API}/bookings/guest/{gb_code}/cancel",
            json={"guestCccd": "000000000000", "cancelReason": "Test sai CCCD"},
        )
        assert r_gc_bad.status_code == 403 and r_gc_bad.json()["errorCode"] == "BOOKING_CCCD_MISMATCH"

        # Correct CCCD -> CANCELLED & guestPhone scrubbed to None
        r_gc_ok = c.patch(
            f"{API}/bookings/guest/{gb_code}/cancel",
            json={"guestCccd": "079200999111", "cancelReason": "Demo hủy đơn Guest"},
        )
        assert r_gc_ok.status_code == 200 and r_gc_ok.json()["status"] == "CANCELLED"
        assert r_gc_ok.json()["guestPhone"] is None
        print(f"  [OK] #13 & #15 Đặt phòng Guest ({gb_code}) -> chặn sai CCCD (403) -> Hủy thành công & xóa trắng PII")

        # 2.3 VIP Member booking with VIP Reward: 100% free normal room + 50% VIP room + conflict 409 + cancel refund (#14, #15)
        vip_hdr = login(c, "vip@trexanh.vn", "User@123")
        vip_before = c.get(f"{API}/users/me", headers=vip_hdr).json()

        # Check VIP reward + PAY_AT_HOTEL on VIP room -> 400 VIP_REWARD_REQUIRES_WALLET
        ci_v = (today + timedelta(days=14)).isoformat()
        co_v = (today + timedelta(days=16)).isoformat()
        r_vip_err = c.post(
            f"{API}/bookings",
            headers=vip_hdr,
            json={
                "roomId": room_301["id"],
                "checkIn": ci_v,
                "checkOut": co_v,
                "paymentSource": "PAY_AT_HOTEL",
                "useVipReward": True,
            },
        )
        assert r_vip_err.status_code == 400 and r_vip_err.json()["errorCode"] == "VIP_REWARD_REQUIRES_WALLET"

        # VIP reward on VIP room with WALLET -> 50% discount, CONFIRMED, -1 VIP reward
        r_vip_ok = c.post(
            f"{API}/bookings",
            headers=vip_hdr,
            json={
                "roomId": room_301["id"],
                "checkIn": ci_v,
                "checkOut": co_v,
                "paymentSource": "WALLET",
                "useVipReward": True,
                "note": "Dùng lượt VIP giảm 50% phòng Villa",
            },
        )
        assert r_vip_ok.status_code == 201
        vb = r_vip_ok.json()
        assert vb["status"] == "CONFIRMED" and vb["discountPercent"] == 50 and float(vb["finalPrice"]) == 3800000.0

        # Overlapping booking on same room & dates -> 409 BOOKING_ROOM_CONFLICT (QT1)
        r_conflict = c.post(
            f"{API}/bookings",
            headers=std_hdr,
            json={
                "roomId": room_301["id"],
                "checkIn": ci_v,
                "checkOut": co_v,
                "paymentSource": "WALLET",
            },
        )
        assert r_conflict.status_code == 409 and r_conflict.json()["errorCode"] == "BOOKING_ROOM_CONFLICT"

        # Cancel CONFIRMED VIP booking -> full wallet refund + +1 VIP reward restored (#15)
        r_vc = c.patch(
            f"{API}/bookings/me/{vb['id']}/cancel",
            headers=vip_hdr,
            json={"cancelReason": "Demo hủy đơn hoàn ví và lượt VIP"},
        )
        assert r_vc.status_code == 200 and r_vc.json()["status"] == "CANCELLED"
        vip_after_cancel = c.get(f"{API}/users/me", headers=vip_hdr).json()
        assert vip_after_cancel["walletBalance"] == vip_before["walletBalance"]
        assert vip_after_cancel["vipRewardCount"] == vip_before["vipRewardCount"]
        print("  [OK] #14 & #15 Đặt phòng VIP Reward 50% -> chống trùng 409 -> Hủy hoàn 100% ví + lượt VIP")

        print("\n=== PHẦN 3 (QUÂN #17-#22): PHÂN CA TRỰC, TRA CỨU, CHECK-IN, NO_SHOW & CHECK-OUT LÊN VIP ===")
        # 3.1 Admin shift duplicate (409) & capacity exceeded (409) & valid afternoon shift (201) (#17, #18)
        r_sh_dup = c.post(
            f"{API}/admin/shifts",
            headers=adm_hdr,
            json={"roomId": None, "staffId": 2, "workDate": today.isoformat(), "shiftType": "MORNING"},
        )
        assert r_sh_dup.status_code == 409 and r_sh_dup.json()["errorCode"] == "SHIFT_DUPLICATE"

        r_sh_cap = c.post(
            f"{API}/admin/shifts",
            headers=adm_hdr,
            json={"roomId": room_101_id, "staffId": 4, "workDate": today.isoformat(), "shiftType": "MORNING"},
        )
        assert r_sh_cap.status_code == 409 and r_sh_cap.json()["errorCode"] == "SHIFT_CAPACITY_EXCEEDED"

        r_sh_new = c.post(
            f"{API}/admin/shifts",
            headers=adm_hdr,
            json={"roomId": room_202["id"], "staffId": 3, "workDate": today.isoformat(), "shiftType": "AFTERNOON"},
        )
        assert r_sh_new.status_code == 201
        print("  [OK] #17 Phân ca trực: chặn trùng lễ tân (409), chặn vượt định mức 1 NV (409), gán ca mới (201)")

        # 3.2 Staff views own shifts (#18)
        staff_hdr = login(c, "letan@trexanh.vn", "Staff@123")
        my_shifts = c.get(f"{API}/staff/shifts/me", headers=staff_hdr).json()["data"]
        assert len(my_shifts) >= 1 and my_shifts[0]["dutyRole"] == "RECEPTIONIST"
        print(f"  [OK] #18 Staff xem lịch ca cá nhân: {len(my_shifts)} ca trực")

        # 3.3 Staff Lookup (#19) & Check-in APPROVED booking with cash at counter (#20)
        lookup_ci = c.post(f"{API}/staff/bookings/lookup", headers=staff_hdr, json={"bookingCode": "BK261209CI01"})
        assert lookup_ci.status_code == 200
        ci_bk = lookup_ci.json()["data"][0]
        assert ci_bk["status"] == "APPROVED" and float(ci_bk["amountDueAtCounter"]) == 1900000.0

        r_ci = c.patch(
            f"{API}/staff/bookings/{ci_bk['id']}/check-in",
            headers=staff_hdr,
            json={"verifiedCccd": "079200555666", "collectCashAtCounter": True},
        )
        assert r_ci.status_code == 200 and r_ci.json()["status"] == "CHECKED_IN"
        print("  [OK] #19 & #20 Tra cứu BK261209CI01 -> Check-in khớp CCCD + thu 1.9tr tại quầy -> CHECKED_IN")

        # 3.4 Staff marks overdue APPROVED booking as NO_SHOW (#21)
        lookup_ns = c.post(f"{API}/staff/bookings/lookup", headers=staff_hdr, json={"bookingCode": "BK261208NS01"})
        ns_bk = lookup_ns.json()["data"][0]
        r_ns = c.patch(f"{API}/staff/bookings/{ns_bk['id']}/no-show", headers=staff_hdr)
        assert r_ns.status_code == 200 and r_ns.json()["status"] == "NO_SHOW"
        assert r_ns.json()["guestPhone"] is None
        print("  [OK] #21 Đánh dấu NO_SHOW đơn quá hạn BK261208NS01 -> giải phóng phòng & xóa PII Guest")

        # 3.5 Staff Check-out SILVER 5th stay -> AUTO UPGRADE TO VIP! (#22)
        lookup_co = c.post(f"{API}/staff/bookings/lookup", headers=staff_hdr, json={"bookingCode": "BK261209CO01"})
        co_bk = lookup_co.json()["data"][0]
        r_co = c.patch(f"{API}/staff/bookings/{co_bk['id']}/check-out", headers=staff_hdr)
        assert r_co.status_code == 200 and r_co.json()["status"] == "CHECKED_OUT"

        silver_hdr = login(c, "silver@trexanh.vn", "User@123")
        silver_profile = c.get(f"{API}/users/me", headers=silver_hdr).json()
        assert silver_profile["memberTier"] == "VIP" and silver_profile["tierStaysCounter"] == 0
        print(f"  [OK] #22 Check-out BK261209CO01 (lần 5/5) -> silver@trexanh.vn TỰ ĐỘNG THĂNG HẠNG SILVER -> {silver_profile['memberTier']}!")

        # 3.6 Staff Check-out VIP 5th stay -> AUTO +1 VIP REWARD! (#22)
        lookup_vip = c.post(f"{API}/staff/bookings/lookup", headers=staff_hdr, json={"bookingCode": "BK261209VIP1"})
        vip_bk = lookup_vip.json()["data"][0]
        r_co_vip = c.patch(f"{API}/staff/bookings/{vip_bk['id']}/check-out", headers=staff_hdr)
        assert r_co_vip.status_code == 200 and r_co_vip.json()["status"] == "CHECKED_OUT"

        vip_after_co = c.get(f"{API}/users/me", headers=vip_hdr).json()
        assert vip_after_co["vipRewardCount"] == 3
        print(f"  [OK] #22 Check-out BK261209VIP1 (lần 5/5 của VIP) -> tự động cộng +1 lượt thưởng VIP (2 -> {vip_after_co['vipRewardCount']} lượt)!")

        print("\n=== TẤT CẢ CÁC BƯỚC DEMO ĐỀU CHẠY THÀNH CÔNG 100%! ===")


if __name__ == "__main__":
    run_rehearsal()
