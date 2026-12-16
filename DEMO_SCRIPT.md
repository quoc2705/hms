# KỊCH BẢN DEMO BÁO CÁO MILESTONE 2 (ISSUE #1 – #23)

**Dự án:** Tre Xanh Sanctuary — Hotel Management System (HMS) — Nhóm 6  
**Thành viên:** Đinh Ngọc Quốc (`#1–#8`), Trần Thị Bình (`#9–#16`), Đào Minh Anh Quân (`#17–#23`)  
**Thời lượng dự kiến:** ~10–12 phút (mỗi thành viên ~3 phút + 2 phút chạy `pytest` & Q&A)

---

## 0. Chuẩn bị trước giờ báo cáo (30 giây)

Mở PowerShell tại `D:\python_sun\python-naitei26_hotel-management-system` và chạy:

```powershell
# 1. Reset toàn bộ dữ liệu demo về trạng thái sạch ban đầu
.\.venv\Scripts\python.exe prepare_demo_data.py

# 2. Khởi chạy server (nếu chưa chạy)
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

Mở sẵn **2 tab trình duyệt**:
- **Tab 1 (Giao diện Web Tre Xanh):** http://127.0.0.1:8000
- **Tab 2 (Swagger UI):** http://127.0.0.1:8000/docs

### Bảng tra cứu nhanh dữ liệu demo (đã nạp sẵn bởi `prepare_demo_data.py`)

| Tài khoản / Mã đơn | Thông tin chi tiết | Dùng cho bước demo |
|---|---|---|
| `admin@trexanh.vn` / `Admin@123` | Vai trò **ADMIN** | Duyệt nạp ví (`#7`), Quản lý phòng (`#9–#11`), Phân ca (`#17–#18`) |
| `user@trexanh.vn` / `User@123` | **STANDARD**, ví `2.500.000đ`, có sẵn lệnh nạp `PENDING` `3.500.000đ` (`DEP261209STD01`) | Demo tạo nạp QR (`#6`) + Admin duyệt lên hạng **SILVER** (`#7`) |
| `silver@trexanh.vn` / `User@123` | **SILVER** (giảm 10%), ví `6.500.000đ`, **4/5 lần check-out**, CCCD `079092000006` | Demo Check-out lần 5 tự nâng lên **VIP** (`#22`) |
| `vip@trexanh.vn` / `User@123` | **VIP** (giảm 20%), ví `18.500.000đ`, **2 lượt VIP**, **4/5 lần**, CCCD `079092000007` | Demo đặt phòng VIP Reward (`#14`), hủy hoàn tiền/lượt (`#15`), Check-out +1 lượt VIP (`#22`) |
| `letan@trexanh.vn` / `Staff@123` | **STAFF** (ID `2`), ca `MORNING` Lễ tân hôm nay | Demo lịch ca (`#18`), tra cứu, Check-in, NO_SHOW, Check-out (`#19–#22`) |
| `buong1@trexanh.vn` / `Staff@123` | **STAFF** (ID `3`), ca `MORNING` Phòng `101` & `301` | Demo định mức 1 NV phòng thường / 2 NV phòng VIP (`#17`) |
| `BK261209CI01` | Guest **APPROVED** hôm nay, P.`102`, CCCD `079200555666`, cần thu `1.900.000đ` | Demo S01 Lookup (`#19`) + S02 Check-in thu tiền (`#20`) |
| `BK261208NS01` | Guest **APPROVED** quá hạn hôm qua, P.`201`, CCCD `079200777888` | Demo đánh dấu `NO_SHOW` giải phóng phòng (`#21`) |
| `BK261209CO01` | `silver@trexanh.vn`, **CHECKED_IN**, P.`101` | Demo Check-out lần 5 → tự nâng **SILVER → VIP** (`#22`) |
| `BK261209VIP1` | `vip@trexanh.vn`, **CHECKED_IN**, P.`301` | Demo Check-out lần 5 → tự cộng **+1 lượt VIP** (`#22`) |
| `BK261215GST1` | Guest **PENDING**, P.`202`, CCCD `079200112233` | Demo Guest tự hủy đơn & xóa PII (`#15`) |

---

## PHẦN 1 — QUỐC (3 phút): Hạ tầng, Auth, RBAC, Hồ sơ & Ví VietQR (`Issue #1 – #8`)

> **Lời dẫn mở đầu:**  
> *"Em chào thầy/cô. Nhóm 6 xây dựng hệ thống Quản lý Khách sạn Tre Xanh Sanctuary bằng FastAPI, SQLAlchemy 2.0 và Alembic. Hiện tại nhóm đã hoàn tất 100% Milestone 2 (từ Issue #1 đến #23). Trên thanh menu có sẵn tab **Issue #1–#23** ánh xạ rõ từng chức năng, và mọi API đều chuẩn hóa đầy đủ trên Swagger `/docs`."*

1. **Giới thiệu Hạ tầng & Bảo mật (`#1`, `#2`):**
   - Mở tab **Issue #1–#23** → bấm **Kiểm tra Health** (`GET /api/v1/health` trả `200 ok, database: connected`).
   - Nhấn mạnh: 9 bảng chuẩn hóa qua Alembic (`btree_gist` Exclusion Constraint, Partial Unique `cccd_hash`, `UNIQUE NULLS NOT DISTINCT`), lỗi tập trung qua `app.exception_handler`, múi giờ `Asia/Ho_Chi_Minh`, mã hóa CCCD bằng **AES-256-GCM + HMAC-SHA256**.
2. **Đăng ký & Đăng nhập JWT (`#3`, `#4`):**
   - Bấm **Đăng nhập** → chuyển tab **Đăng ký** → tạo thử 1 tài khoản mới (vd `demo@trexanh.vn`, SĐT `0909111222`, CCCD `079099111222`) → báo thành công `201`.
   - Thử đăng ký lại cùng email/CCCD (hoặc trên Swagger) → chứng minh trả về **`409 EMAIL_ALREADY_EXISTS` / `CCCD_ALREADY_EXISTS`**.
   - Giải thích **#4 (RBAC + LOCKED)**: JWT chỉ chứa `sub` và `exp`, mỗi request `get_current_user` đều kiểm tra DB nên tài khoản bị khóa sẽ bị chặn ngay (`403 USER_ACCOUNT_LOCKED`) kể cả dùng token cũ. Dashboard cũng lọc ẩn hoàn toàn tab không thuộc vai trò.
3. **Hồ sơ & Nạp ví VietQR (`#5`, `#6`):**
   - Chọn menu **Đổi tài khoản Demo** → **`USER · STANDARD (user@trexanh.vn)`**.
   - Vào **Tài khoản & Ví**: chỉ cho thấy số dư hiện tại **`2.500.000đ`**, hạng **`STANDARD`**, CCCD đã được che dạng **`079******005`** (không lộ số gốc).
   - Chuyển subtab **Nạp ví VietQR & Sao kê (`#6`)** → chọn **`1.000.000đ`** → bấm **Tạo lệnh nạp & mã VietQR** → hiện mã QR ngân hàng + mã giao dịch `PENDING` và xuất hiện ngay trong bảng sao kê.
4. **Admin duyệt nạp ví & tự động nâng hạng lần đầu (`#7`):**
   - Bấm nút **Chuyển sang Admin để duyệt ngay →** (hoặc chọn `ADMIN` trên menu).
   - Ở **Quản trị → Duyệt nạp ví (`#7`)**, thấy lệnh `DEP261209STD01` (**`3.500.000đ`**, `PENDING`) của `user@trexanh.vn` và lệnh `1.000.000đ` vừa tạo.
   - Bấm **Duyệt** lệnh `3.500.000đ` (và bấm **Từ chối** lệnh `1.000.000đ` để chứng minh luồng `REJECTED`).
   - Đổi nhanh lại `user@trexanh.vn` → chỉ thấy **Số dư ví tăng lên `6.000.000đ`** và **Hạng tự động nâng từ `STANDARD` → `SILVER`** (đạt mốc lần nạp đầu ≥ 3 triệu).
   - *(Nhấn mạnh thêm)*: Đã có test song song trong `#8` (`tests/test_auth_rbac_wallet.py`) chứng minh 2 request duyệt cùng lúc chỉ 1 thành công, request thứ 2 trả **`409 DEPOSIT_ALREADY_PROCESSED`**.

---

## PHẦN 2 — BÌNH (3.5 phút): Danh mục Phòng, Tìm kiếm, Đặt phòng & Hủy hoàn tiền (`Issue #9 – #16`)

> **Lời dẫn chuyển tiếp:**  
> *"Tiếp theo em trình bày phân hệ quản trị phòng và luồng đặt/hủy phòng từ Issue #9 đến #16."*

1. **Quản trị Loại phòng, Tiện nghi & Phòng (`#9`, `#10`, `#11`):**
   - Chọn **ADMIN** → vào **Quản trị → Phòng (`#11`)**: chỉ rõ Admin thấy **cả phòng `103` đang `MAINTENANCE`** (trong khi khách public không thấy).
   - Thử bấm **Xóa** phòng **`101`** (đã có đơn đặt) → hệ thống chặn trả **`409 RESOURCE_IN_USE`** (đúng quy tắc QT6: chỉ chuyển sang bảo trì, không xóa cứng).
   - Mở tab **Loại phòng & Tiện nghi (`#9–#10`)**: chỉ rõ định mức nhân viên mỗi ca (`1 NV` cho phòng thường, `2 NV` cho VIP Sanctuary Villa).
2. **Tìm phòng & Đặt phòng Guest + Tự hủy xóa PII (`#12`, `#13`, `#15`):**
   - Bấm **Thoát** về vai trò **GUEST**.
   - Trên trang chủ **Phòng**, lọc theo khoảng ngày (vd 10 ngày tới → 12 ngày tới) và loại phòng → mở **Chi tiết & Lịch trống (`#12`)** trên phòng `202` xem kết quả kiểm tra `availability`.
   - Bấm **Đặt phòng** trên phòng `202` (chọn ngày cách hôm nay 10–12 ngày, nhập SĐT 10 số, CCCD 12 số) → tạo thành công đơn `PENDING` (`#13`, không giảm giá).
   - Sang tab **Hủy đơn Guest (`#15`)** → nhập mã **`BK261215GST1`** + thử CCCD sai `000000000000` → trả **`403 BOOKING_CCCD_MISMATCH`**; nhập đúng CCCD **`079200112233`** → hủy thành công, hệ thống xóa trắng `guest_phone` và `guest_cccd_encrypted`, chỉ giữ `guest_cccd_hash`.
3. **Đặt phòng Thành viên VIP, Chống trùng lịch & Hủy hoàn ví/lượt VIP (`#14`, `#15`):**
   - Đổi tài khoản sang **`USER · VIP (vip@trexanh.vn)`** (Ví `18.500.000đ`, có `2` lượt thưởng VIP).
   - Vào **Phòng** → bấm **Đặt phòng** trên **Phòng `301` (VIP Sanctuary Villa — 3.8tr/đêm)**, chọn ngày cách hôm nay 14–16 ngày (2 đêm):
     - Tích **"Dùng 1 lượt ưu đãi VIP (Giảm 50%)"** + thử chọn **"Thanh toán tại quầy (PAY_AT_HOTEL)"** → hệ thống chặn **`400 VIP_REWARD_REQUIRES_WALLET`** (đúng QT3).
     - Đổi sang **"Trừ ví điện tử (WALLET)"** → thấy giá tự tính giảm 50% còn **`3.800.000đ`** → bấm **Xác nhận đặt phòng** → đơn vào thẳng **`CONFIRMED`**, ví bị trừ `3.8tr` còn `14.7tr`, lượt VIP giảm `2 → 1`.
   - *(Demo QT1 trùng lịch)*: Vào lại **Phòng `301`** đặt trùng đúng ngày 14–16 ngày tới → hệ thống chặn ngay **`409 BOOKING_ROOM_CONFLICT`**.
   - Vào **Tài khoản & Ví → Đơn đặt phòng (`#15`)** → bấm **Hủy đơn** vừa đặt → **ví được hoàn đủ 100% về `18.500.000đ`** và **lượt thưởng VIP hoàn lại `1 → 2` lượt**!

---

## PHẦN 3 — QUÂN (3.5 phút): Phân ca trực & Vận hành Quầy Lễ tân (`Issue #17 – #23`)

> **Lời dẫn chuyển tiếp:**  
> *"Cuối cùng em trình bày phân hệ phân ca nhân viên và vận hành quầy Lễ tân (Check-in, NO_SHOW, Check-out lên VIP) từ Issue #17 đến #23."*

1. **Admin phân ca trực chống trùng & kiểm soát định mức (`#17`, `#18`):**
   - Đổi sang **`ADMIN`** → vào **Quản trị → Phân ca trực (`#17–#18`)**.
   - Chỉ bảng phân ca hôm nay: `ID 2` (Lễ tân) đã trực ca `MORNING`, `ID 3` đã trực phòng `101` ca `MORNING`.
   - **Test trùng ca Lễ tân (`UNIQUE NULLS NOT DISTINCT`):** Nhập Staff ID `2`, để trống phòng (Ca Lễ tân), hôm nay, `MORNING` → báo ngay **`409 SHIFT_DUPLICATE`**.
   - **Test vượt định mức 1 NV phòng thường (`QT6` + `SELECT FOR UPDATE`):** Nhập Staff ID `4`, chọn **Phòng `101` (1 NV)**, hôm nay, `MORNING` → báo ngay **`409 SHIFT_CAPACITY_EXCEEDED`**.
   - **Gán ca hợp lệ:** Nhập Staff ID `3`, chọn **Phòng `202`**, hôm nay, ca **`AFTERNOON`** → tạo thành công `201` và hiện ngay trong bảng phân ca.
2. **Staff xem lịch ca & Tra cứu + Check-in thu tiền tại quầy (`#18`, `#19`, `#20`):**
   - Đổi sang **`STAFF · Lễ tân (letan@trexanh.vn)`** → thấy giao diện chỉ hiện đúng `Quầy Lễ tân` và `Hồ sơ cá nhân`.
   - Chỉ bên phải: **Lịch ca trực cá nhân (`#18`)** hiển thị ca `MORNING · RECEPTIONIST` hôm nay.
   - Bên trái **Tra cứu đơn (`#19`)**: nhập mã **`BK261209CI01`** → hiện đơn `APPROVED` của khách `Trần Minh Khánh`, Phòng `102`, **cần thu tại quầy `1.900.000đ`**.
   - Bấm **Check-in (`#20`)** → nhập CCCD đối chiếu **`079200555666`**, tích **"Đã thu tiền tại quầy"** → chuyển sang **`CHECKED_IN`**!
3. **Đánh dấu `NO_SHOW` cho đơn quá hạn (`#21`):**
   - Tra cứu mã **`BK261208NS01`** (đơn `APPROVED` ngày check-in là hôm qua, phòng `201`).
   - Bấm **NO_SHOW (`#21`)** → đơn chuyển **`NO_SHOW`**, giải phóng phòng `201` và tự động xóa trắng SĐT/CCCD mã hóa của Guest.
4. **Check-out tự động thăng hạng `SILVER → VIP` & cộng `+1` lượt thưởng VIP (`#22`):**
   - Tra cứu mã **`BK261209CO01`** (đơn `CHECKED_IN` của `silver@trexanh.vn` đang ở **4/5 lần check-out**).
   - Bấm **Check-out (`#22`)** → thành công (`CHECKED_OUT`).
   - Đổi nhanh sang **`USER · SILVER (silver@trexanh.vn)`** → chỉ vào KPI: **Hạng đã TỰ ĐỘNG NÂNG TỪ `SILVER` → `VIP`** và chu kỳ reset về **`0 / 5`**!
   - *(Nếu còn 20 giây)*: Đổi lại `letan@trexanh.vn`, tra cứu **`BK261209VIP1`** của `vip@trexanh.vn` (đang ở 4/5 lần, `2` lượt VIP) → bấm **Check-out** → đổi sang `vip@trexanh.vn` thấy lượt thưởng VIP tăng từ **`2` → `3` lượt**!

---

## PHẦN 4 — CHỐT BÁO CÁO: Automated Test (`#8`, `#16`, `#23`) & CI (1 phút)

Chạy ngay trên terminal cho Trainer xem:

```powershell
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\pytest.exe
```

- **Kết quả:** `All checks passed!` (`ruff`) và **`33 passed`** (`pytest`), bao phủ toàn bộ kiểm thử đồng thời (race condition duyệt nạp ví, đặt trùng phòng 10 luồng song song, tranh chấp số dư ví/lượt VIP cuối, check-out song song, phân ca song song vượt định mức).
- **Diễn tập tự động (chạy kiểm tra trước khi vào phòng báo cáo):**
  ```powershell
  .\.venv\Scripts\python.exe prepare_demo_data.py
  .\.venv\Scripts\python.exe run_demo_rehearsal.py
  .\.venv\Scripts\python.exe prepare_demo_data.py
  ```
