r"""Automated LIVE visual demo in real Google Chrome for Tre Xanh Sanctuary (HMS).

Follows KICH_BAN_DEMO_THEO_ROLE.txt across all 4 flows:
  1. Unauthenticated Landing -> Search -> Login-gated Booking -> Register (NO CCCD) -> KYC -> Upload Avatar
  2. Role USER (STANDARD VietQR deposit -> VIP reward booking, conflict/wallet guard, cancel refund -> Complaint)
  3. Role STAFF (Shifts -> Lookup & Check-in -> No-show -> Check-out SILVER->VIP & +1 VIP reward)
  4. Role ADMIN (Approve/Conflict/Reject/Expired bookings -> Resolve complaint -> Approve deposit -> Users guard -> Stats)

Usage:
    .\.venv\Scripts\python.exe run_visual_web_demo.py
    .\.venv\Scripts\python.exe run_visual_web_demo.py --speed fast
"""
from __future__ import annotations

import argparse
from datetime import timedelta
from pathlib import Path
import sys
import time

from playwright.sync_api import Browser, Dialog, Page, Playwright, sync_playwright

from app.core.time_utils import today_local

sys.stdout.reconfigure(encoding="utf-8")

BASE_URL = "http://127.0.0.1:8000"
PROJECT_DIR = Path(__file__).resolve().parent
SAMPLE_AVATAR = PROJECT_DIR / "static" / "images" / "room-standard.jpg"


def pause(seconds: float, speed_factor: float) -> None:
    time.sleep(max(0.15, seconds * speed_factor))


def show_banner(page: Page, step_title: str, detail: str = "") -> None:
    """Render a non-intrusive visual step indicator overlay during live demo."""
    print(f"  -> {step_title}" + (f" | {detail}" if detail else ""))
    page.evaluate(
        """([title, detail]) => {
            let el = document.getElementById('__demoBanner');
            if (!el) {
                el = document.createElement('div');
                el.id = '__demoBanner';
                Object.assign(el.style, {
                    position: 'fixed',
                    left: '18px',
                    bottom: '18px',
                    zIndex: '99999',
                    maxWidth: '520px',
                    background: 'rgba(20, 62, 43, 0.94)',
                    color: '#ffffff',
                    padding: '12px 16px',
                    borderRadius: '14px',
                    boxShadow: '0 10px 28px rgba(0,0,0,0.28)',
                    fontFamily: 'Be Vietnam Pro, Segoe UI, sans-serif',
                    fontSize: '13px',
                    lineHeight: '1.45',
                    border: '1px solid rgba(149, 213, 178, 0.55)',
                    pointerEvents: 'none',
                });
                document.body.appendChild(el);
            }
            el.innerHTML = `<div style="font-weight:700;color:#b7e4c7;margin-bottom:2px;">${title}</div>`
                + (detail ? `<div style="opacity:0.95;">${detail}</div>` : '');
        }""",
        [step_title, detail],
    )


def launch_browser(p: Playwright, slow_mo: int) -> Browser:
    """Prefer installed Chrome or Edge so no extra browser binary download is needed."""
    for channel in ("chrome", "msedge"):
        try:
            return p.chromium.launch(
                channel=channel,
                headless=False,
                slow_mo=slow_mo,
                args=["--start-maximized"],
            )
        except Exception:
            continue
    return p.chromium.launch(headless=False, slow_mo=slow_mo, args=["--start-maximized"])


def login_via_ui(page: Page, email: str, password: str, speed: float) -> None:
    page.locator("#authHeaderSlot button", has_text="Đăng nhập").click()
    page.locator("#loginEmail").wait_for(state="visible")
    page.fill("#loginEmail", email)
    page.fill("#loginPassword", password)
    page.locator("#loginForm button[type='submit']").click()
    page.locator("#authHeaderSlot button", has_text="Đăng xuất").wait_for(state="visible", timeout=8000)
    pause(0.8, speed)


def logout_via_ui(page: Page, speed: float) -> None:
    logout_btn = page.locator("#authHeaderSlot button", has_text="Đăng xuất")
    if logout_btn.is_visible():
        logout_btn.click()
        page.locator("#authHeaderSlot button", has_text="Đăng nhập").wait_for(state="visible", timeout=5000)
        pause(0.6, speed)


def run_demo(speed_name: str = "normal") -> None:
    speed_map = {"slow": (1.5, 650), "normal": (1.0, 420), "fast": (0.4, 150)}
    speed, slow_mo = speed_map[speed_name]

    today = today_local()
    ci_search = (today + timedelta(days=4)).isoformat()
    co_search = (today + timedelta(days=6)).isoformat()
    ci_vip = (today + timedelta(days=12)).isoformat()
    co_vip = (today + timedelta(days=14)).isoformat()

    dialog_prompt_reply = {"text": "Xác nhận thao tác demo"}

    def on_dialog(dialog: Dialog) -> None:
        msg = dialog.message
        if dialog.type == "prompt":
            if "hủy đơn" in msg.lower():
                dialog.accept("Thay đổi lịch trình cá nhân")
            elif "từ chối" in msg.lower():
                dialog.accept("Trùng lịch phòng với đơn đã duyệt")
            elif "phản hồi" in msg.lower():
                dialog.accept("Khách sạn đã cử nhân viên hỗ trợ và gửi lời xin lỗi tới quý khách.")
            else:
                dialog.accept(dialog_prompt_reply["text"])
        else:
            dialog.accept()

    print("=== BẮT ĐẦU CHẠY DEMO TRỰC QUAN TRÊN TRÌNH DUYỆT ===")
    with sync_playwright() as p:
        browser = launch_browser(p, slow_mo=slow_mo)
        context = browser.new_context(no_viewport=True)
        page = context.new_page()
        page.on("dialog", on_dialog)

        try:
            # ==================================================================
            # LUỒNG 1: LANDING (CHƯA ĐĂNG NHẬP) -> ĐĂNG KÝ KHÔNG CCCD -> KYC + AVATAR
            # ==================================================================
            page.goto(BASE_URL, wait_until="networkidle")
            logout_via_ui(page, speed)
            show_banner(
                page,
                "LUỒNG 1 — Trang Landing (Chưa đăng nhập)",
                "Chỉ hiển thị danh sách Phòng & nút Đăng nhập (đã bỏ nút Demo/Swagger/Guest).",
            )
            assert page.locator("#navExplore").is_visible()
            assert page.locator("#authHeaderSlot button", has_text="Đăng nhập").is_visible()
            assert page.locator("#navMember").is_hidden()
            assert page.locator("#navComplaints").is_hidden()
            pause(1.4, speed)

            # 1.1 Search rooms & check room 202 detail
            show_banner(page, "LUỒNG 1.1 — Tìm phòng trống & Xem lịch trống", f"Lọc Deluxe Vườn Trúc ({ci_search} → {co_search})")
            page.fill("#searchCheckIn", ci_search)
            page.fill("#searchCheckOut", co_search)
            page.locator("#searchRoomType").select_option(label="Deluxe Vườn Trúc")
            page.locator("#roomSearchForm button[type='submit']").click()
            page.locator(".room-card", has_text="Phòng 202").wait_for(state="visible")
            pause(1.0, speed)

            card_202 = page.locator(".room-card", has_text="Phòng 202")
            card_202.locator("button", has_text="Chi tiết & Lịch trống").click()
            page.locator("#roomDetailModal.open").wait_for(state="visible")
            page.locator("#availResult", has_text="Còn trống").wait_for(state="visible")
            pause(1.4, speed)

            # 1.2 Click Book while unauthenticated -> Login gate -> Register WITHOUT CCCD
            show_banner(
                page,
                "LUỒNG 1.2 — Bấm Đặt phòng bị yêu cầu Đăng nhập",
                "Đăng ký thành viên mới chỉ cần 4 trường (đã bỏ CCCD lúc đăng ký).",
            )
            page.locator("#roomDetailModal button", has_text="Đặt phòng này").click()
            page.locator("#authModal.open").wait_for(state="visible")
            assert page.locator("#authBookingHint").is_visible()
            pause(1.2, speed)

            page.locator("#tabRegisterBtn").click()
            assert page.locator("#regCccd").count() == 0
            page.fill("#regFullName", "Tran Thanh Vien")
            page.fill("#regEmail", "demo_new@trexanh.vn")
            page.fill("#regPhone", "0909888111")
            page.fill("#regPassword", "User@123")
            page.locator("#registerForm button[type='submit']").click()

            # Auto opens booking modal for Room 202 with orange KYC warning
            page.locator("#bookingModal.open").wait_for(state="visible", timeout=8000)
            show_banner(
                page,
                "LUỒNG 1.3 — Cảnh báo KYC & Cập nhật CCCD + Upload ảnh đại diện",
                "Tự mở lại Phòng 202 sau đăng ký; hiện nút Cập nhật CCCD vì tài khoản mới chưa có CCCD.",
            )
            assert page.locator("#bkModalBody", has_text="chưa cập nhật CCCD").is_visible()
            pause(1.5, speed)

            page.locator("#bkModalBody button", has_text="Cập nhật CCCD").click()
            page.locator("#mtab-profile").wait_for(state="visible")
            pause(0.8, speed)

            # Upload real avatar file + fill CCCD + Save
            if SAMPLE_AVATAR.is_file():
                page.locator("#profAvatarFile").set_input_files(str(SAMPLE_AVATAR))
                pause(0.9, speed)
            page.fill("#profCccd", "079099888111")
            page.locator("#mtab-profile form").first.locator("button[type='submit']").click()
            page.locator("#memberGreeting", has_text="079******111").wait_for(state="visible", timeout=8000)
            show_banner(
                page,
                "LUỒNG 1.3 — Hoàn tất KYC & Upload ảnh đại diện",
                "Ảnh đại diện đã tải lên & CCCD được mã hóa hiển thị dạng che 079******111.",
            )
            pause(1.5, speed)
            logout_via_ui(page, speed)

            # ==================================================================
            # LUỒNG 2: ROLE USER (STANDARD VIETQR -> VIP BOOKING/CANCEL -> COMPLAINT)
            # ==================================================================
            show_banner(page, "LUỒNG 2.1 — Thành viên STANDARD tạo lệnh nạp ví VietQR", "Đăng nhập user@trexanh.vn → nạp 1.000.000đ")
            login_via_ui(page, "user@trexanh.vn", "User@123", speed)
            page.locator("#navMember").click()
            page.locator("#mtabBtnWallet").click()
            page.locator("#depositForm button", has_text="1.000.000đ").click()
            page.locator("#depositSubmitBtn").click()
            page.locator("#depositQrResult .qr-box").wait_for(state="visible", timeout=8000)
            pause(1.8, speed)
            logout_via_ui(page, speed)

            show_banner(page, "LUỒNG 2.2 — Thành viên VIP đặt phòng ưu đãi & Chống vi phạm QT3", "Đăng nhập vip@trexanh.vn → Phòng 301 VIP")
            login_via_ui(page, "vip@trexanh.vn", "User@123", speed)
            page.locator("#navExplore").click()
            page.locator("#roomSearchForm button", has_text="Đặt lại").click()
            page.locator(".room-card", has_text="Phòng 301").wait_for(state="visible")
            page.locator(".room-card", has_text="Phòng 301").locator("button", has_text="Đặt phòng").click()
            page.locator("#bookingModal.open").wait_for(state="visible")

            page.fill("#bkCheckIn", ci_vip)
            page.fill("#bkCheckOut", co_vip)
            page.locator("#bkUseVipReward").check()
            pause(0.8, speed)

            # Try PAY_AT_HOTEL with VIP reward -> blocked 400
            show_banner(page, "LUỒNG 2.2 — Test quy tắc QT3", "Dùng ưu đãi VIP + Thanh toán tại quầy -> hệ thống chặn ngay!")
            page.locator("#bkPaymentSource").select_option("PAY_AT_HOTEL")
            page.locator("#bookingModal button[type='submit']").click()
            pause(1.4, speed)

            # Switch to WALLET -> CONFIRMED immediately
            show_banner(page, "LUỒNG 2.2 — Đặt phòng trừ ví thành công (CONFIRMED)", "Giảm 50% phòng VIP -> trừ 3.800.000đ & 1 lượt VIP")
            page.locator("#bkPaymentSource").select_option("WALLET")
            page.locator("#bookingModal button[type='submit']").click()
            page.locator("#bookingModal.open").wait_for(state="hidden", timeout=8000)
            pause(1.2, speed)

            # Go to My Bookings & Cancel -> 100% refund + VIP reward restored
            page.locator("#navMember").click()
            page.locator("#mtabBtnBookings").click()
            page.locator("#myBookingsTableWrap table").wait_for(state="visible")
            show_banner(page, "LUỒNG 2.2 — Hủy đơn hoàn 100% ví & hoàn lượt VIP", "Hủy đơn Phòng 301 vừa đặt -> ví hoàn về 18.500.000đ, lượt VIP về 2")
            pause(1.2, speed)
            row_301 = page.locator(
                "#myBookingsTableWrap tbody tr",
                has=page.locator("button", has_text="Hủy đơn"),
            ).first
            row_301.locator("button", has_text="Hủy đơn").click()
            page.locator("#memberKpiGrid", has_text="18.500.000đ").wait_for(state="visible", timeout=8000)
            pause(1.4, speed)

            # 2.3 User Complaint with On-Duty Staff Lookup
            show_banner(page, "LUỒNG 2.3 — Gửi khiếu nại theo nhân sự trực ca (JWT)", "Mã đơn BKVIPCO001 -> tra cứu Lễ tân trực ca -> gửi khiếu nại")
            page.locator("#navComplaints").click()
            page.fill("#cmpBookingCode", "BKVIPCO001")
            page.locator("#cmpTargetType").select_option("RECEPTIONIST")
            page.locator("#cmpLookupBtnWrap button").click()
            page.wait_for_function(
                "() => !!document.querySelector('#cmpTargetStaffId option:not([value=\"\"])')",
                timeout=8000,
            )
            page.fill("#cmpReason", "Cần bổ sung thêm gối mềm cho phòng VIP 301")
            page.locator("#view-complaints form button[type='submit']").click()
            page.locator("#myComplaintsWrap", has_text="gối mềm").wait_for(state="visible", timeout=8000)
            pause(1.5, speed)
            logout_via_ui(page, speed)

            # ==================================================================
            # LUỒNG 3: ROLE STAFF (QUẦY LỄ TÂN: CHECK-IN, NO_SHOW, CHECK-OUT)
            # ==================================================================
            show_banner(page, "LUỒNG 3 — Quầy Lễ tân (STAFF)", "Đăng nhập letan@trexanh.vn — chỉ thấy Quầy Lễ tân & Hồ sơ cá nhân")
            login_via_ui(page, "letan@trexanh.vn", "Staff@123", speed)
            page.locator("#myShiftsWrap table").wait_for(state="visible", timeout=8000)
            pause(1.2, speed)

            # 3.2 Check-in BKCHECKIN01
            show_banner(page, "LUỒNG 3.2 — Tra cứu & Check-in thu tiền mặt tại quầy", "Đơn BKCHECKIN01 (P.102) -> đối chiếu CCCD 079200555666")
            page.fill("#staffLookupCode", "BKCHECKIN01")
            page.locator("#view-staff form button[type='submit']").click()
            page.locator("#staffLookupResults button", has_text="Nhận phòng").wait_for(state="visible")
            page.locator("#staffLookupResults button", has_text="Nhận phòng").click()
            page.locator("#checkInModal.open").wait_for(state="visible")
            page.fill("#ciVerifiedCccd", "079200555666")
            page.locator("#checkInModal button[type='submit']").click()
            page.locator("#checkInModal.open").wait_for(state="hidden", timeout=8000)
            pause(1.2, speed)

            # 3.3 NO_SHOW BKNOSHOW01
            show_banner(page, "LUỒNG 3.3 — Đánh dấu NO_SHOW đơn quá hạn", "Đơn BKNOSHOW01 (P.201) -> giải phóng phòng")
            page.fill("#staffLookupCode", "BKNOSHOW01")
            page.locator("#view-staff form button[type='submit']").click()
            page.locator("#staffLookupResults button", has_text="No-show").wait_for(state="visible")
            page.locator("#staffLookupResults button", has_text="No-show").click()
            page.locator("#staffLookupResults button", has_text="No-show").wait_for(state="hidden", timeout=8000)
            pause(1.0, speed)

            # 3.4 Check-out BKSILVERCO & BKVIPCO001
            show_banner(page, "LUỒNG 3.4 — Check-out tự nâng hạng SILVER -> VIP", "Đơn BKSILVERCO (lần lưu trú 5/5) -> tự nâng hạng VIP!")
            page.fill("#staffLookupCode", "BKSILVERCO")
            page.locator("#view-staff form button[type='submit']").click()
            page.locator("#staffLookupResults button", has_text="Trả phòng").wait_for(state="visible")
            page.locator("#staffLookupResults button", has_text="Trả phòng").click()
            page.locator("#staffLookupResults button", has_text="Trả phòng").wait_for(state="hidden", timeout=8000)
            pause(1.0, speed)

            show_banner(page, "LUỒNG 3.4 — Check-out cộng +1 lượt thưởng VIP", "Đơn BKVIPCO001 (lần 5/5 của VIP) -> tăng 2 -> 3 lượt thưởng VIP!")
            page.fill("#staffLookupCode", "BKVIPCO001")
            page.locator("#view-staff form button[type='submit']").click()
            page.locator("#staffLookupResults button", has_text="Trả phòng").wait_for(state="visible")
            page.locator("#staffLookupResults button", has_text="Trả phòng").click()
            page.locator("#staffLookupResults button", has_text="Trả phòng").wait_for(state="hidden", timeout=8000)
            pause(1.1, speed)
            logout_via_ui(page, speed)

            # ==================================================================
            # LUỒNG 4: ROLE ADMIN (DUYỆT ĐƠN, KHIẾU NẠI, NẠP VÍ, USER, THỐNG KÊ)
            # ==================================================================
            show_banner(page, "LUỒNG 4.1 — Admin duyệt/từ chối đơn & Chống trùng lịch", "Đăng nhập admin@trexanh.vn -> duyệt BKPENDING1, chặn BKPENDING2 & BKEXPIRED1")
            login_via_ui(page, "admin@trexanh.vn", "Admin@123", speed)
            page.locator("#adminBookingsWrap table").wait_for(state="visible", timeout=8000)
            pause(1.0, speed)

            # Approve BKPENDING1
            page.locator("#adminBookingsWrap tbody tr", has_text="BKPENDING1").locator("button", has_text="Duyệt").click()
            pause(1.0, speed)
            # Try approve overlapping BKPENDING2 -> 409 toast, then Reject
            page.locator("#adminBookingsWrap tbody tr", has_text="BKPENDING2").locator("button", has_text="Duyệt").click()
            pause(1.2, speed)
            page.locator("#adminBookingsWrap tbody tr", has_text="BKPENDING2").locator("button", has_text="Từ chối").click()
            pause(1.0, speed)
            # Try approve expired BKEXPIRED1 -> 409 toast
            page.locator("#adminBookingsWrap tbody tr", has_text="BKEXPIRED1").locator("button", has_text="Duyệt").click()
            pause(1.3, speed)

            # 4.2 Complaints
            show_banner(page, "LUỒNG 4.2 — Admin tiếp nhận & giải quyết khiếu nại", "Chuyển OPEN -> IN_PROGRESS -> RESOLVED kèm phản hồi")
            page.locator("[data-atab='complaints']").click()
            page.locator("#adminComplaintsWrap table").wait_for(state="visible")
            first_open_row = page.locator("#adminComplaintsWrap tbody tr", has_text="Mở mới").first
            first_open_row.locator("button", has_text="Tiếp nhận").click()
            in_prog_row = page.locator("#adminComplaintsWrap tbody tr", has_text="Đang xử lý").first
            in_prog_row.wait_for(state="visible", timeout=8000)
            pause(0.8, speed)
            in_prog_row.locator("button", has_text="Giải quyết").click()
            page.locator("#adminComplaintsWrap tbody tr", has_text="Đã giải quyết").first.wait_for(
                state="visible", timeout=8000
            )
            pause(1.2, speed)

            # 4.3 Deposits
            show_banner(page, "LUỒNG 4.3 — Admin duyệt nạp ví VietQR & Tự động nâng SILVER", "Duyệt DEP261214STD01 (3.500.000đ) -> nâng user@trexanh.vn lên SILVER")
            page.locator("[data-atab='deposits']").click()
            page.locator("#adminDepositsWrap table").wait_for(state="visible")
            dep_std = page.locator("#adminDepositsWrap tbody tr", has_text="DEP261214STD01")
            dep_std.locator("button", has_text="Duyệt").click()
            dep_std.wait_for(state="detached", timeout=8000)
            pause(1.0, speed)
            # Reject the extra 1tr deposit
            dep_1tr = page.locator("#adminDepositsWrap tbody tr", has_text="1.000.000đ").first
            if dep_1tr.is_visible():
                dep_1tr.locator("button", has_text="Từ chối").click()
                dep_1tr.wait_for(state="detached", timeout=8000)
                pause(1.0, speed)

            # 4.4 Users & Staff guard
            show_banner(page, "LUỒNG 4.4 — Quản lý Người dùng & Nhân viên", "Thử hạ quyền Trần Minh Lễ Tân đang có ca trực -> chặn 409 RESOURCE_IN_USE")
            page.locator("[data-atab='users']").click()
            page.locator("#adminUsersWrap table").wait_for(state="visible")
            page.locator("#adminUsersWrap tbody tr", has_text="Trần Minh Lễ Tân").locator("button", has_text="Chuyển USER").click()
            pause(1.4, speed)

            # 4.5 Revenue Statistics
            show_banner(page, "LUỒNG 4.5 — Báo cáo Doanh thu, Hiệu suất phòng & Khiếu nại", "Hoàn tất 100% kịch bản demo 4 luồng trên Web UI!")
            page.locator("[data-atab='stats']").click()
            page.locator("#statsKpiGrid .kpi-card").first.wait_for(state="visible", timeout=8000)
            pause(3.5, speed)

            print("=== HOÀN TẤT DEMO TRỰC QUAN 4 LUỒNG THÀNH CÔNG 100%! ===")
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Live visual Chrome demo for Tre Xanh Sanctuary HMS")
    parser.add_argument("--speed", choices=["slow", "normal", "fast"], default="normal")
    args = parser.parse_args()
    run_demo(args.speed)
