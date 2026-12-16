from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.security import (
    create_access_token,
    encrypt_cccd,
    hash_cccd,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.schemas.auth import LoginRequest, LoginResponse, RegisterRequest


def register_user(db: Session, payload: RegisterRequest) -> User:
    email_norm = payload.email.strip().lower()
    cccd_h = hash_cccd(payload.cccd) if payload.cccd else None

    existing_email = db.scalar(select(User.id).where(User.email == email_norm))
    if existing_email is not None:
        raise AppError(409, "EMAIL_ALREADY_EXISTS", "Email đã được đăng ký")

    if cccd_h is not None:
        existing_cccd = db.scalar(select(User.id).where(User.cccd_hash == cccd_h))
        if existing_cccd is not None:
            raise AppError(409, "CCCD_ALREADY_EXISTS", "Số CCCD đã được đăng ký cho tài khoản khác")

    user = User(
        email=email_norm,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        phone=payload.phone,
        cccd_encrypted=encrypt_cccd(payload.cccd) if payload.cccd else None,
        cccd_hash=cccd_h,
        avatar_url="/static/images/avatar-default.svg",
        role="USER",
        status="ACTIVE",
        wallet_balance=Decimal("0.00"),
        member_tier="STANDARD",
        completed_stays_count=0,
        tier_stays_counter=0,
        vip_reward_count=0,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        msg = str(exc.orig).lower()
        if "email" in msg:
            raise AppError(409, "EMAIL_ALREADY_EXISTS", "Email đã được đăng ký")
        if "cccd" in msg:
            raise AppError(409, "CCCD_ALREADY_EXISTS", "Số CCCD đã được đăng ký cho tài khoản khác")
        raise AppError(409, "RESOURCE_IN_USE", "Dữ liệu tài khoản bị trùng")

    db.refresh(user)
    return user


def login_user(db: Session, payload: LoginRequest) -> LoginResponse:
    email_norm = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email_norm))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise AppError(401, "AUTH_INVALID_CREDENTIALS", "Sai email hoặc mật khẩu")

    if user.status == "LOCKED":
        raise AppError(403, "USER_ACCOUNT_LOCKED", "Tài khoản người dùng đã bị khóa")

    token = create_access_token(user.id)
    return LoginResponse(
        access_token=token,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        member_tier=user.member_tier,
        wallet_balance=user.wallet_balance,
    )
