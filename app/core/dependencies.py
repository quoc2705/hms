from collections.abc import Callable

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.exceptions import AppError
from app.core.security import decode_access_token
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


def _resolve_user_from_credentials(
    credentials: HTTPAuthorizationCredentials | None,
    db: Session,
    required: bool,
) -> User | None:
    if credentials is None or not credentials.credentials:
        if required:
            raise AppError(401, "AUTH_UNAUTHORIZED", "Thiếu token xác thực")
        return None

    try:
        payload = decode_access_token(credentials.credentials)
        sub = payload.get("sub")
        if sub is None:
            raise AppError(401, "AUTH_UNAUTHORIZED", "Token không hợp lệ")
        user_id = int(sub)
    except AppError:
        raise
    except (jwt.PyJWTError, ValueError, TypeError):
        raise AppError(401, "AUTH_UNAUTHORIZED", "Token không hợp lệ hoặc đã hết hạn")

    user = db.get(User, user_id)
    if user is None:
        raise AppError(401, "AUTH_UNAUTHORIZED", "Tài khoản không tồn tại")

    if user.status == "LOCKED":
        raise AppError(403, "USER_ACCOUNT_LOCKED", "Tài khoản người dùng đã bị khóa")

    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """QT7: Queries DB on every request to check LOCKED status and fetch latest role."""
    user = _resolve_user_from_credentials(credentials, db, required=True)
    if user is None:
        raise AppError(401, "AUTH_UNAUTHORIZED", "Thiếu token xác thực")
    return user


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    """Resolves user if Bearer token is sent; returns None for unauthenticated Guests."""
    if credentials is None:
        return None
    return _resolve_user_from_credentials(credentials, db, required=True)


def require_roles(*allowed_roles: str) -> Callable:
    """Reusable RBAC FastAPI dependency enforcing QT7 across endpoints."""

    def _checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise AppError(
                403,
                "AUTH_FORBIDDEN",
                f"Vai trò {current_user.role} không có quyền thực hiện chức năng này",
            )
        return current_user

    return _checker
