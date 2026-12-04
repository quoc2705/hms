from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.user import (
    ChangePasswordRequest,
    UpdateProfileRequest,
    UserProfileResponse,
)
from app.services import user_service

router = APIRouter(tags=["Users & Profile (U01-U03)"])


@router.get(
    "/users/me",
    response_model=UserProfileResponse,
    summary="API-010 (U01): Xem hồ sơ cá nhân",
)
def get_me(current_user: User = Depends(get_current_user)):
    return user_service.to_user_profile(current_user)


@router.patch(
    "/users/me",
    response_model=UserProfileResponse,
    summary="API-011 (U02): Cập nhật hồ sơ và CCCD",
)
def update_me(
    payload: UpdateProfileRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    updated = user_service.update_my_profile(db, current_user, payload)
    return user_service.to_user_profile(updated)


@router.patch(
    "/users/me/password",
    response_model=MessageResponse,
    summary="API-012 (U03): Đổi mật khẩu",
)
def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user_service.change_my_password(db, current_user, payload)
    return MessageResponse(message="Đổi mật khẩu thành công")
