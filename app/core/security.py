import base64
import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import settings


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=10)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def create_access_token(user_id: int) -> str:
    """JWT payload strictly contains only sub and exp (per QT7 design)."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    payload = {
        "sub": str(user_id),
        "exp": expire,
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    return jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM],
        options={"require": ["exp", "sub"]},
    )


def _get_aes_key() -> bytes:
    return hashlib.sha256(settings.CCCD_AES_KEY.encode("utf-8")).digest()


def encrypt_cccd(cccd: str) -> str:
    """Encrypt CCCD using AES-256-GCM with a random 96-bit nonce."""
    aesgcm = AESGCM(_get_aes_key())
    nonce = os.urandom(12)
    ciphertext = aesgcm.encrypt(nonce, cccd.encode("utf-8"), None)
    return base64.b64encode(nonce + ciphertext).decode("ascii")


def decrypt_cccd(encrypted: str | None) -> str | None:
    if not encrypted:
        return None
    raw = base64.b64decode(encrypted.encode("ascii"))
    nonce, ciphertext = raw[:12], raw[12:]
    aesgcm = AESGCM(_get_aes_key())
    return aesgcm.decrypt(nonce, ciphertext, None).decode("utf-8")


def hash_cccd(cccd: str) -> str:
    """Deterministic 64-char hex HMAC-SHA256 hash for CCCD lookup and uniqueness."""
    return hmac.new(
        settings.CCCD_HMAC_KEY.encode("utf-8"),
        cccd.strip().encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_cccd_hash(plain_cccd: str, stored_hash: str | None) -> bool:
    if not plain_cccd or not stored_hash:
        return False
    computed = hash_cccd(plain_cccd)
    return hmac.compare_digest(computed, stored_hash)


def mask_cccd(encrypted: str | None) -> str | None:
    plain = decrypt_cccd(encrypted)
    if not plain:
        return None
    if len(plain) <= 6:
        return "*" * len(plain)
    return f"{plain[:3]}{'*' * (len(plain) - 6)}{plain[-3:]}"
