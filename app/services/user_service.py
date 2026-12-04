from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.security import (
    encrypt_cccd,
    hash_cccd,
    hash_password,
    mask_cccd,
    verify_password,
)
from app.models.user import User
from app.schemas.user import (
    ChangePasswordRequest,
    UpdateProfileRequest,
    UserProfileResponse,
)


def to_user_profile(user: User) -> UserProfileResponse:
    return UserProfileResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        phone=user.phone,
        cccd_masked=mask_cccd(user.cccd_encrypted),
        has_cccd=bool(user.cccd_encrypted),
        avatar_url=user.avatar_url,
        role=user.role,
        status=user.status,
        wallet_balance=user.wallet_balance,
        member_tier=user.member_tier,
        completed_stays_count=user.completed_stays_count,
        tier_stays_counter=user.tier_stays_counter,
        vip_reward_count=user.vip_reward_count,
        created_at=user.created_at,
    )


def update_my_profile(db: Session, user: User, payload: UpdateProfileRequest) -> User:
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.phone is not None:
        user.phone = payload.phone
    if payload.avatar_url is not None:
        user.avatar_url = payload.avatar_url.strip() or None
    if payload.cccd is not None:
        new_hash = hash_cccd(payload.cccd)
        conflict = db.scalar(
            select(User.id).where(User.cccd_hash == new_hash, User.id != user.id)
        )
        if conflict is not None:
            raise AppError(409, "CCCD_ALREADY_EXISTS", "Số CCCD đã được đăng ký cho tài khoản khác")
        user.cccd_encrypted = encrypt_cccd(payload.cccd)
        user.cccd_hash = new_hash

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "CCCD_ALREADY_EXISTS", "Số CCCD đã được đăng ký cho tài khoản khác")
    db.refresh(user)
    return user


def change_my_password(db: Session, user: User, payload: ChangePasswordRequest) -> None:
    if not verify_password(payload.old_password, user.password_hash):
        raise AppError(400, "INVALID_OLD_PASSWORD", "Mật khẩu cũ không chính xác")
    user.password_hash = hash_password(payload.new_password)
    db.commit()
