"""Issue #8: Unit & Integration tests for Auth, RBAC, LOCKED old token, and concurrent wallet deposits."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import threading

import jwt
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import Base
from app.core.exceptions import AppError
from app.core.security import encrypt_cccd, hash_cccd, hash_password
from app.models import User, WalletTransaction
from app.services import wallet_admin_service
from tests.conftest import auth_header, make_user


def test_register_login_profile_and_duplicate_cccd(client):
    payload = {
        "email": "alice@example.com",
        "password": "Password123",
        "fullName": "Nguyen Alice",
        "phone": "0912345678",
        "cccd": "079200123456",
    }
    r = client.post("/api/v1/auth/register", json=payload)
    assert r.status_code == 201
    assert r.json()["memberTier"] == "STANDARD"
    assert r.json()["cccdMasked"] == "079******456"

    # Duplicate email -> 409 EMAIL_ALREADY_EXISTS
    r_dup_e = client.post("/api/v1/auth/register", json={**payload, "cccd": "079200999888"})
    assert r_dup_e.status_code == 409 and r_dup_e.json()["errorCode"] == "EMAIL_ALREADY_EXISTS"

    # Duplicate CCCD -> 409 CCCD_ALREADY_EXISTS
    r_dup_c = client.post("/api/v1/auth/register", json={**payload, "email": "bob@example.com"})
    assert r_dup_c.status_code == 409 and r_dup_c.json()["errorCode"] == "CCCD_ALREADY_EXISTS"

    # Login wrong password -> 401
    r_bad = client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": "wrong"})
    assert r_bad.status_code == 401 and r_bad.json()["errorCode"] == "AUTH_INVALID_CREDENTIALS"

    # Login ok -> 200
    tok = client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": "Password123"}).json()["accessToken"]
    hdr = {"Authorization": f"Bearer {tok}"}

    assert client.get("/api/v1/users/me", headers=hdr).status_code == 200
    assert client.patch("/api/v1/users/me", headers=hdr, json={"fullName": "Alice Updated"}).json()["fullName"] == "Alice Updated"
    assert (
        client.patch(
            "/api/v1/users/me/password",
            headers=hdr,
            json={"oldPassword": "wrong", "newPassword": "NewPassword123"},
        ).status_code
        == 400
    )
    assert (
        client.patch(
            "/api/v1/users/me/password",
            headers=hdr,
            json={"oldPassword": "Password123", "newPassword": "NewPassword123"},
        ).status_code
        == 200
    )


def test_register_without_cccd_allows_multiple_users(client):
    r1 = client.post(
        "/api/v1/auth/register",
        json={
            "email": "nocccd1@example.com",
            "password": "Password123",
            "fullName": "Member One",
            "phone": "0911111111",
        },
    )
    assert r1.status_code == 201
    assert r1.json()["hasCccd"] is False
    assert r1.json()["cccdMasked"] is None

    # A second user without CCCD (or empty string) must also succeed (NULL cccd_hash is not unique-conflicted)
    r2 = client.post(
        "/api/v1/auth/register",
        json={
            "email": "nocccd2@example.com",
            "password": "Password123",
            "fullName": "Member Two",
            "phone": "0922222222",
            "cccd": "",
        },
    )
    assert r2.status_code == 201
    assert r2.json()["hasCccd"] is False
    assert r2.json()["cccdMasked"] is None

    # Invalid CCCD when provided is still rejected
    r_bad = client.post(
        "/api/v1/auth/register",
        json={
            "email": "badcccd@example.com",
            "password": "Password123",
            "fullName": "Bad Cccd",
            "phone": "0933333333",
            "cccd": "12345",
        },
    )
    assert r_bad.status_code == 400 and r_bad.json()["errorCode"] == "VALIDATION_ERROR"


def test_upload_profile_avatar_and_validation(client, db_session):
    user = make_user(db_session, email="avatar@test.vn", role="USER", cccd="079000000888")
    hdr = auth_header(user)

    # Valid minimal PNG signature
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    r_ok = client.post(
        "/api/v1/users/me/avatar",
        headers=hdr,
        files={"file": ("me.png", png_bytes, "image/png")},
    )
    assert r_ok.status_code == 200
    avatar_url = r_ok.json()["avatarUrl"]
    assert avatar_url.startswith("/uploads/avatars/user_")
    assert avatar_url.endswith(".png")

    # Uploaded avatar is publicly served from /uploads
    r_serve = client.get(avatar_url)
    assert r_serve.status_code == 200
    assert r_serve.content == png_bytes

    # Spoofed non-image bytes -> 400 INVALID_FILE_TYPE
    r_fake = client.post(
        "/api/v1/users/me/avatar",
        headers=hdr,
        files={"file": ("evil.png", b"not-a-real-png", "image/png")},
    )
    assert r_fake.status_code == 400 and r_fake.json()["errorCode"] == "INVALID_FILE_TYPE"

    # Unsupported MIME type -> 400 INVALID_FILE_TYPE
    r_txt = client.post(
        "/api/v1/users/me/avatar",
        headers=hdr,
        files={"file": ("note.txt", b"hello", "text/plain")},
    )
    assert r_txt.status_code == 400 and r_txt.json()["errorCode"] == "INVALID_FILE_TYPE"

    # Oversized (> 5MB) -> 400 FILE_TOO_LARGE
    r_big = client.post(
        "/api/v1/users/me/avatar",
        headers=hdr,
        files={"file": ("big.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * (5 * 1024 * 1024), "image/png")},
    )
    assert r_big.status_code == 400 and r_big.json()["errorCode"] == "FILE_TOO_LARGE"

    # Cleanup test uploaded file
    uploaded_file = Path(settings.UPLOAD_DIR) / "avatars" / Path(avatar_url).name
    uploaded_file.unlink(missing_ok=True)


def test_rbac_jwt_exp_and_locked_old_token_blocked(client, db_session):
    user = make_user(db_session, email="u@test.vn", role="USER", cccd="079000000101")
    staff = make_user(db_session, email="s@test.vn", role="STAFF", cccd="079000000102")

    # Missing token -> 401
    assert client.get("/api/v1/users/me").status_code == 401

    # JWT missing exp -> 401
    no_exp = jwt.encode({"sub": str(user.id)}, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    assert client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {no_exp}"}).status_code == 401

    # Expired JWT -> 401
    expired = jwt.encode(
        {"sub": str(user.id), "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    assert client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401

    # RBAC: USER & STAFF cannot access admin deposit approval -> 403
    assert client.patch("/api/v1/admin/wallet/deposits/1/approve", headers=auth_header(user)).status_code == 403
    assert client.patch("/api/v1/admin/wallet/deposits/1/approve", headers=auth_header(staff)).status_code == 403

    # LOCKED user calling API with previously issued JWT -> immediately 403 USER_ACCOUNT_LOCKED
    old_hdr = auth_header(user)
    assert client.get("/api/v1/users/me", headers=old_hdr).status_code == 200
    user.status = "LOCKED"
    db_session.commit()
    r_locked = client.get("/api/v1/users/me", headers=old_hdr)
    assert r_locked.status_code == 403
    assert r_locked.json()["errorCode"] == "USER_ACCOUNT_LOCKED"


def test_first_deposit_tier_boundaries_and_reject(client, db_session):
    admin = make_user(db_session, email="adm@w.vn", role="ADMIN", cccd="079000000200")
    cases = [
        (2999999, "STANDARD", "079000000201"),
        (3000000, "SILVER", "079000000202"),
        (9999999, "SILVER", "079000000203"),
        (10000000, "VIP", "079000000204"),
    ]
    for i, (amt, expected_tier, cccd) in enumerate(cases):
        u = make_user(db_session, email=f"w{i}@w.vn", role="USER", cccd=cccd)
        dep = client.post("/api/v1/wallet/deposits", headers=auth_header(u), json={"amount": amt})
        assert dep.status_code == 201 and "img.vietqr.io" in dep.json()["qrImageUrl"]
        tx_id = dep.json()["id"]

        assert client.patch(f"/api/v1/admin/wallet/deposits/{tx_id}/approve", headers=auth_header(admin)).status_code == 200
        # Double approve -> 409 DEPOSIT_ALREADY_PROCESSED
        r_dup = client.patch(f"/api/v1/admin/wallet/deposits/{tx_id}/approve", headers=auth_header(admin))
        assert r_dup.status_code == 409 and r_dup.json()["errorCode"] == "DEPOSIT_ALREADY_PROCESSED"

        me = client.get("/api/v1/users/me", headers=auth_header(u)).json()
        assert me["memberTier"] == expected_tier
        assert Decimal(str(me["walletBalance"])) == Decimal(str(amt))

    # Reject PENDING deposit does not credit balance
    u_rej = make_user(db_session, email="rej@w.vn", role="USER", cccd="079000000205")
    dep_r = client.post("/api/v1/wallet/deposits", headers=auth_header(u_rej), json={"amount": 5000000}).json()
    res_rej = client.patch(
        f"/api/v1/admin/wallet/deposits/{dep_r['id']}/reject",
        headers=auth_header(admin),
        json={"rejectReason": "Chưa nhận được tiền"},
    )
    assert res_rej.status_code == 200 and res_rej.json()["status"] == "REJECTED"
    assert Decimal(str(client.get("/api/v1/users/me", headers=auth_header(u_rej)).json()["walletBalance"])) == Decimal("0")


def test_concurrent_deposit_approvals_no_double_credit_and_no_lost_update(tmp_path):
    db_file = tmp_path / "concurrent_wallet.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _pragma(conn, _rec):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.close()

    Base.metadata.create_all(bind=engine)
    SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    with SessionFactory() as db:
        adm = User(
            email="adm_c@w.vn",
            password_hash=hash_password("Pass@123"),
            full_name="Admin",
            role="ADMIN",
            status="ACTIVE",
            wallet_balance=Decimal("0"),
            member_tier="VIP",
        )
        u1 = User(
            email="u1_c@w.vn",
            password_hash=hash_password("Pass@123"),
            full_name="User 1",
            phone="0901234567",
            cccd_encrypted=encrypt_cccd("079200000801"),
            cccd_hash=hash_cccd("079200000801"),
            role="USER",
            status="ACTIVE",
            wallet_balance=Decimal("0"),
            member_tier="STANDARD",
        )
        db.add_all([adm, u1])
        db.flush()
        tx = WalletTransaction(
            tx_code="DEPRACE01", user_id=u1.id, type="DEPOSIT", amount=Decimal("3000000"), status="PENDING"
        )
        db.add(tx)
        db.commit()
        adm_id, u1_id, tx_id = adm.id, u1.id, tx.id

    barrier = threading.Barrier(10)

    def worker(_i):
        with SessionFactory() as db:
            a = db.get(User, adm_id)
            barrier.wait()
            try:
                wallet_admin_service.admin_approve_deposit(db, a, tx_id)
                return "OK"
            except AppError as exc:
                return exc.error_code

    with ThreadPoolExecutor(max_workers=10) as ex:
        results = list(ex.map(worker, range(10)))

    assert results.count("OK") == 1
    assert results.count("DEPOSIT_ALREADY_PROCESSED") == 9
    with SessionFactory() as db:
        u = db.get(User, u1_id)
        assert u.wallet_balance == Decimal("3000000.00")
        assert u.member_tier == "SILVER"
    engine.dispose()
