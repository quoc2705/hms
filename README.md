# Tre Xanh Sanctuary — Hotel Management System (HMS)

Hệ thống Quản lý Khách sạn xây dựng bằng **FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL/SQLite**, đi kèm giao diện web tối giản **phông xanh lá nhạt & trắng, hình ảnh chủ đạo là tre**.

> **Phạm vi triển khai hiện tại:** Hoàn tất **Milestone 2 (`Issue #1` → `#23`)** và **phần Milestone 3 của Quốc (`Issue #24` → `#30`)**. Xem tài liệu kiến trúc & bảo mật chi tiết tại [docs/README.md](docs/README.md).

## 1. Phạm vi chức năng (`Issue #1` – `#30`)

- **Hạ tầng & Bảo mật (#1, #2, #26, #28, #29, #30):** 9 bảng chuẩn hóa qua Alembic (kèm `btree_gist` Exclusion Constraint trên PostgreSQL, Partial Unique Index `cccd_hash`, `UNIQUE NULLS NOT DISTINCT`), chuẩn hóa lỗi `app.exception_handler`, phân trang `meta` đồng nhất, múi giờ `Asia/Ho_Chi_Minh` (`today_local()`), mã hóa CCCD `AES-256-GCM` + `HMAC-SHA256`, correlation-ID & security headers middleware, OpenAPI `/docs`, `seed.py --reset`, Docker Compose và CI GitHub Actions.
- **Auth, RBAC, Hồ sơ, Ví & Quản trị User/Thống kê (#3 – #8, #24, #25, #27):** Đăng ký/Đăng nhập JWT (`sub`, `exp`), `get_current_user` (chặn token cũ khi `LOCKED`) & `require_roles`, hồ sơ/CCCD/đổi mật khẩu, nạp ví VietQR, Admin duyệt/từ chối nạp ví (chống race & xét lần nạp đầu 3tr `SILVER` / 10tr `VIP`), **Admin quản lý User/Staff (khóa/mở khóa/đổi role `A01–A02`)** và **Admin thống kê doanh thu/hiệu suất phòng/khiếu nại (`A12`)**.
- **Phòng & Đặt phòng (#9 – #16):** CRUD Loại phòng, Tiện nghi, Phòng (Admin + Public), tìm kiếm & kiểm tra lịch trống, đặt phòng Guest & User (giảm 10%/20%, trừ ví nguyên tử, lượt ưu đãi VIP 100%/50%), lịch sử & hủy đơn hoàn ví/lượt VIP, xóa trắng PII Guest.
- **Phân ca & Vận hành quầy (#17 – #23):** Admin phân ca Lễ tân/Buồng phòng (định mức 1/2 NV), Staff xem ca trực cá nhân, tra cứu đơn tại quầy bằng CCCD/mã đơn, Check-in, đánh dấu `NO_SHOW`, Check-out (tích lũy mốc 5 lần lên `VIP` / `+1` lượt thưởng VIP).

## 2. Chạy nhanh cục bộ (Windows PowerShell)

```powershell
# 1. Kích hoạt môi trường ảo (đã cài sẵn trong .venv)
.\.venv\Scripts\Activate.ps1

# 2. Chạy migration & tạo dữ liệu mẫu
alembic upgrade head
python seed.py

# 3. Khởi động server (Web UI + REST API + Swagger)
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

- **Giao diện Web (Tre Xanh Sanctuary):** http://127.0.0.1:8000
- **Tài liệu API (Swagger UI):** http://127.0.0.1:8000/docs
- **Health Check:** http://127.0.0.1:8000/api/v1/health

## 3. Chạy với Docker Compose (PostgreSQL 16)

```bash
docker compose up --build
```

## 4. Kiểm thử & Lint

```powershell
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\pytest.exe
```

## 5. Tài khoản mẫu (từ `seed.py`)

| Vai trò | Email | Mật khẩu | Ghi chú |
|---|---|---|---|
| **ADMIN** | `admin@trexanh.vn` | `Admin@123` | Quản trị danh mục, duyệt nạp ví, phân ca |
| **STAFF (Lễ tân)** | `letan@trexanh.vn` | `Staff@123` | Tra cứu đơn, Check-in/Check-out/NO_SHOW |
| **STAFF (Buồng phòng)** | `buong1@trexanh.vn` | `Staff@123` | Xem ca trực cá nhân |
| **USER (VIP)** | `vip@trexanh.vn` | `User@123` | Ví 18.5tr, giảm 20%, có 2 lượt thưởng VIP |
| **USER (SILVER)** | `silver@trexanh.vn` | `User@123` | Ví 6.5tr, giảm 10%, 4/5 lần lên VIP |
| **USER (STANDARD)** | `user@trexanh.vn` | `User@123` | Ví 2.5tr, có 1 lệnh nạp 3.5tr đang `PENDING` |
