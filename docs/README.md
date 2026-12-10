# Tài liệu Dự án — Tre Xanh Sanctuary (Hotel Management System)

## 1. Thông tin chung (Milestone 1)

- **Đề tài:** Đề 1 — Hệ thống Quản lý Khách sạn (Hotel Booking & Management System)
- **Tech Stack:** Python · FastAPI · SQLAlchemy 2.0 · Alembic · Pydantic v2 · PostgreSQL 16 (SQLite fallback cho local dev)
- **Nhóm thực hiện:** Nhóm 6 — Đinh Ngọc Quốc (Trưởng nhóm), Trần Thị Bình, Đào Minh Anh Quân
- **Trainer / Mentor:** Nguyễn Thị Hương, Nguyễn Văn Giang
- **Repository:** https://github.com/awesome-academy/python-naitei26_hotel-management-system
- **GitHub Project:** https://github.com/orgs/awesome-academy/projects/97/views/1
- **Tài liệu Milestone 1 (4 Tabs):** `Milestone1_HeThongQuanLyKhachSan_Full_5Tabs_v2.xlsx` *(Phân tích yêu cầu, 49 API, 9 bảng CSDL, 43 Break Tasks)*

---

## 2. Kiến trúc hệ thống & Phân tầng

```text
app/
├── main.py                # FastAPI factory, lifespan, CORS, correlation-id & security middleware
├── core/
│   ├── config.py          # pydantic-settings (.env)
│   ├── database.py        # SQLAlchemy 2.0 Engine, SessionLocal, SQLite PRAGMA FK/WAL
│   ├── dependencies.py    # get_current_user (check LOCKED per request), require_roles (RBAC)
│   ├── exceptions.py      # Centralized AppError / RequestValidationError / HTTPException handlers
│   ├── locking.py         # Dual-dialect resource locks (PostgreSQL FOR UPDATE + SQLite lock)
│   ├── pagination.py      # Shared PaginationParams (page>=1, size<=100), build_meta, parse_sort
│   ├── rate_limit.py      # Login brute-force protection
│   ├── security.py        # bcrypt, JWT (sub, exp), AES-256-GCM + HMAC-SHA256 CCCD
│   └── time_utils.py      # today_local() & now_local() in Asia/Ho_Chi_Minh
├── models/                # 9 normalized SQLAlchemy 2.0 ORM tables
├── schemas/               # Pydantic v2 CamelModel DTOs & standardized ErrorResponse
├── services/              # Business logic & atomic SQL transactions
└── api/v1/                # Versioned REST routers (/api/v1/...)
```

---

## 3. Bảo mật & Chống Race Condition (Rà soát Issue #28)

1. **Bảo mật CCCD (`AES-256-GCM` + `HMAC-SHA256`):**
   - Mỗi lần mã hóa CCCD sinh nonce 96-bit ngẫu nhiên (`os.urandom(12)`) → cùng 1 số CCCD mã hóa 2 lần luôn cho 2 ciphertext khác nhau.
   - Tra cứu & kiểm tra trùng dùng `HMAC-SHA256` (`cccd_hash`, Partial Unique Index `WHERE cccd_hash IS NOT NULL`) kết hợp so sánh hằng thời gian `hmac.compare_digest`.
   - Không trả về CCCD gốc hoặc `password_hash` trong bất kỳ API response hay log nào; hồ sơ chỉ trả dạng che (`079******005`).
   - Dữ liệu tạm của Guest (`guest_cccd_encrypted`, `guest_phone`) bị xóa trắng (`NULL`) khi `CANCELLED`, `REJECTED`, `CHECKED_OUT` hoặc `NO_SHOW`, chỉ giữ lại `guest_cccd_hash`.
2. **Xác thực JWT & Phân quyền RBAC (`QT7`):**
   - JWT chỉ chứa `sub` (user ID) và `exp`.
   - `get_current_user` truy vấn DB ở mỗi request để kiểm tra `status == 'LOCKED'` (`403 USER_ACCOUNT_LOCKED`) và lấy `role` mới nhất.
   - Admin không thể tự khóa mình (`400 CANNOT_LOCK_SELF`), không thể sửa tài khoản `ADMIN` khác (`403 FORBIDDEN`), và không thể hạ `STAFF → USER` nếu còn ca trực từ hôm nay trở đi (`409 RESOURCE_IN_USE`).
3. **CORS & HTTP Security Headers:**
   - CORS dùng allowlist cấu hình qua `CORS_ORIGINS` (tự động tắt `allow_credentials` nếu chứa `*`).
   - Middleware gắn `X-Correlation-ID`, `X-Process-Time-Ms`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy` và chỉ ghi log metadata (không ghi body/token).
4. **Tính nguyên tử & Khóa đồng thời:**
   - `btree_gist` Exclusion Constraint (PostgreSQL) + `SELECT ... FOR UPDATE` chống trùng lịch phòng (`QT1`).
   - Atomic conditional `UPDATE` kiểm tra `rowcount` cho trừ ví, trừ lượt VIP, duyệt/từ chối nạp ví và check-out (`QT3`, `QT4`).

---

## 4. Hướng dẫn triển khai & Kiểm thử

### Chạy cục bộ (Python `.venv`)
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe seed.py
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
```

### Chạy bằng Docker Compose (PostgreSQL 16)
```bash
docker compose up --build
```

### Kiểm thử & Lint (CI)
```powershell
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\pytest.exe
```

- **Swagger UI:** http://127.0.0.1:8000/docs
- **Web Demo UI:** http://127.0.0.1:8000
- **Health Check:** http://127.0.0.1:8000/api/v1/health
