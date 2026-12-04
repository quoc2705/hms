from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Hotel Management System (HMS)"
    APP_ENV: str = "development"
    APP_HOST: str = "127.0.0.1"
    APP_PORT: int = 8000
    DEBUG: bool = True

    # Override DATABASE_URL via .env (PostgreSQL in Docker/CI/Prod; SQLite fallback for local dev)
    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'hms_local.db').as_posix()}"

    # Security keys (MUST be overridden via .env in staging/production)
    JWT_SECRET_KEY: str = "dev-only-jwt-secret-key-change-in-env-32bytes"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440

    CCCD_AES_KEY: str = "dev-only-aes-256-key-change-in-env-32bytes"
    CCCD_HMAC_KEY: str = "dev-only-hmac-sha256-key-change-in-env-32bytes"

    # VietQR Configuration
    VIETQR_BANK_ID: str = "VCB"
    VIETQR_ACCOUNT_NO: str = "1029384756"
    VIETQR_ACCOUNT_NAME: str = "TRE XANH SANCTUARY HOTEL"
    VIETQR_TEMPLATE: str = "compact2"

    # File upload (outside app/ source directory)
    UPLOAD_DIR: str = str(BASE_DIR / "uploads")
    MAX_UPLOAD_SIZE_BYTES: int = 5 * 1024 * 1024
    ALLOWED_IMAGE_TYPES: list[str] = ["image/jpeg", "image/png", "image/webp"]

    # CORS allowlist
    CORS_ORIGINS: list[str] = [
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    TIMEZONE: str = "Asia/Ho_Chi_Minh"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
