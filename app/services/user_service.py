from pathlib import Path
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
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


_IMAGE_EXT_BY_TYPE: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}


def _matches_image_magic(content_type: str, data: bytes) -> bool:
    if content_type == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if content_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return False


def upload_my_avatar(
    db: Session,
    user: User,
    content_type: str | None,
    content: bytes,
) -> User:
    if not content:
        raise AppError(400, "INVALID_FILE_TYPE", "Tệp ảnh trống hoặc không hợp lệ")
    if len(content) > settings.MAX_UPLOAD_SIZE_BYTES:
        max_mb = settings.MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)
        raise AppError(400, "FILE_TOO_LARGE", f"Ảnh đại diện vượt quá dung lượng tối đa {max_mb}MB")

    ctype = (content_type or "").lower().strip()
    if ctype not in settings.ALLOWED_IMAGE_TYPES or ctype not in _IMAGE_EXT_BY_TYPE:
        raise AppError(400, "INVALID_FILE_TYPE", "Chỉ chấp nhận định dạng ảnh JPG, PNG hoặc WEBP")
    if not _matches_image_magic(ctype, content):
        raise AppError(400, "INVALID_FILE_TYPE", "Nội dung tệp không đúng định dạng ảnh hợp lệ")

    avatars_dir = Path(settings.UPLOAD_DIR) / "avatars"
    avatars_dir.mkdir(parents=True, exist_ok=True)

    filename = f"user_{user.id}_{uuid.uuid4().hex[:12]}{_IMAGE_EXT_BY_TYPE[ctype]}"
    target_path = avatars_dir / filename
    target_path.write_bytes(content)

    old_url = user.avatar_url or ""
    if old_url.startswith("/uploads/avatars/"):
        old_name = Path(old_url).name
        old_path = avatars_dir / old_name
        if old_path.is_file() and old_path.resolve().parent == avatars_dir.resolve():
            old_path.unlink(missing_ok=True)

    user.avatar_url = f"/uploads/avatars/{filename}"
    db.commit()
    db.refresh(user)
    return user
