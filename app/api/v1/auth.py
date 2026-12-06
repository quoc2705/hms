from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.exceptions import AppError
from app.core.rate_limit import login_rate_limiter
from app.schemas.auth import LoginRequest, LoginResponse, RegisterRequest
from app.schemas.user import UserProfileResponse
from app.services import auth_service, user_service

router = APIRouter(prefix="/auth", tags=["Auth (G01, G02)"])


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    response_model=UserProfileResponse,
    summary="API-001 (G01): Đăng ký tài khoản thành viên",
)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    user = auth_service.register_user(db, payload)
    return user_service.to_user_profile(user)


@router.post(
    "/login",
    status_code=status.HTTP_200_OK,
    response_model=LoginResponse,
    summary="API-002 (G02): Đăng nhập nhận JWT access token",
)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    rate_key = f"{client_ip}:{payload.email.strip().lower()}"
    login_rate_limiter.check(rate_key)
    try:
        res = auth_service.login_user(db, payload)
    except AppError as exc:
        if exc.status_code == 401:
            login_rate_limiter.record_failure(rate_key)
        raise
    login_rate_limiter.reset(rate_key)
    return res
