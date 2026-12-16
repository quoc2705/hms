from contextlib import asynccontextmanager
import logging
from pathlib import Path
import time
import uuid

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1 import api_v1_router
from app.core.config import BASE_DIR, settings
from app.core.database import check_db_connection, engine
from app.core.exceptions import register_exception_handlers
import app.models  # noqa: F401 - ensure all 9 ORM models are registered on Base.metadata

logger = logging.getLogger("hms.lifecycle")
req_logger = logging.getLogger("hms.http")

OPENAPI_DESCRIPTION = """
Hệ thống Quản lý Khách sạn **Tre Xanh Sanctuary (HMS)** xây dựng bằng **FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL**.

### Quy ước chung (Tab 2 — Tài liệu API)
- **Tiền tố đường dẫn:** `/api/v1`
- **Xác thực:** Header `Authorization: Bearer <accessToken>` (JWT payload chỉ gồm `sub` và `exp`, kiểm tra trạng thái `LOCKED` từ DB mỗi request).
- **Phân trang đồng nhất:** `page` (bắt đầu từ `1`), `size` (mặc định `20`, tối đa `100`), trả kèm khối `meta: { page, size, total, totalPages }`.
- **Định dạng lỗi tập trung:** `{ statusCode, errorCode, message, timestamp, path }` sinh bởi `app.exception_handler`.
- **Múi giờ nghiệp vụ:** `Asia/Ho_Chi_Minh` (`today_local()`).
- **Bảo mật CCCD:** Mã hóa `AES-256-GCM` (nonce ngẫu nhiên) + băm tra cứu `HMAC-SHA256`; không bao giờ lộ CCCD gốc hoặc `password_hash` trong response/log.

### Danh mục mã lỗi chuẩn hóa (`errorCode`)
`AUTH_INVALID_CREDENTIALS` (401) · `USER_ACCOUNT_LOCKED` (403) · `FORBIDDEN` / `AUTH_FORBIDDEN` (403) · `USER_KYC_INCOMPLETE` (400) · `EMAIL_ALREADY_EXISTS` (409) · `CCCD_ALREADY_EXISTS` (409) · `INVALID_OLD_PASSWORD` (400) · `WALLET_INSUFFICIENT_BALANCE` (400) · `VIP_REWARD_NOT_AVAILABLE` (400) · `VIP_REWARD_REQUIRES_WALLET` (400) · `BOOKING_DATE_INVALID` (400) · `BOOKING_ROOM_CONFLICT` (409) · `BOOKING_CCCD_MISMATCH` (403) · `BOOKING_EXPIRED` (409) · `BOOKING_INVALID_TRANSITION` (409) · `CHECKIN_DATE_INVALID` (400) · `CANNOT_LOCK_SELF` (400) · `SHIFT_TARGET_NOT_STAFF` (400) · `SHIFT_DUPLICATE` (409) · `SHIFT_CAPACITY_EXCEEDED` (409) · `DEPOSIT_ALREADY_PROCESSED` (409) · `RESOURCE_NOT_FOUND` (404) · `RESOURCE_IN_USE` (409) · `VALIDATION_ERROR` (400)
"""


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Startup initialization and graceful shutdown disposing DB engine pool."""
    Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    logger.info("HMS application started (env=%s)", settings.APP_ENV)
    try:
        yield
    finally:
        logger.info("Graceful shutdown: disposing database engine pool...")
        engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        description=OPENAPI_DESCRIPTION.strip(),
        version="1.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    allow_credentials = "*" not in settings.CORS_ORIGINS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=allow_credentials,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_logging_and_security_headers(request: Request, call_next):
        """Attach correlation ID, timing header, and basic security headers without logging PII."""
        correlation_id = request.headers.get("X-Correlation-ID") or uuid.uuid4().hex[:12]
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)

        response.headers["X-Correlation-ID"] = correlation_id
        response.headers["X-Process-Time-Ms"] = str(elapsed_ms)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        req_logger.info(
            "cid=%s method=%s path=%s status=%s duration_ms=%s",
            correlation_id,
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response

    register_exception_handlers(app)
    app.include_router(api_v1_router)

    uploads_dir = Path(settings.UPLOAD_DIR)
    uploads_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/uploads", StaticFiles(directory=str(uploads_dir)), name="uploads")

    static_dir = BASE_DIR / "static"
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

        @app.get("/", include_in_schema=False)
        def serve_web_ui():
            return FileResponse(static_dir / "index.html")

    @app.get("/api/v1/health", tags=["Health"], summary="Kiểm tra sức khỏe ứng dụng & kết nối CSDL")
    def health_check():
        db_ok = check_db_connection()
        return JSONResponse(
            status_code=status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "ok" if db_ok else "degraded",
                "database": "connected" if db_ok else "disconnected",
            },
        )

    return app


app = create_app()
