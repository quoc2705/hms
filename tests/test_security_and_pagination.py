"""Issues #26, #28, #29, #30: Security audit, OpenAPI sync, uniform pagination meta & seed checks."""
from app.core.security import (
    create_access_token,
    decode_access_token,
    decrypt_cccd,
    encrypt_cccd,
    hash_cccd,
    verify_cccd_hash,
)
from tests.conftest import auth_header, make_user


def test_crypto_jwt_security_headers_and_openapi_sync(client):
    # 1. AES-256-GCM random nonce + exact round-trip decryption (#28)
    raw_cccd = "079200123456"
    ct1 = encrypt_cccd(raw_cccd)
    ct2 = encrypt_cccd(raw_cccd)
    assert ct1 != ct2
    assert decrypt_cccd(ct1) == raw_cccd
    assert decrypt_cccd(ct2) == raw_cccd

    # 2. HMAC-SHA256 deterministic & constant-time verify (#28)
    h1 = hash_cccd(raw_cccd)
    h2 = hash_cccd(f"  {raw_cccd}  ")
    assert len(h1) == 64 and h1 == h2
    assert verify_cccd_hash(raw_cccd, h1) is True
    assert verify_cccd_hash("079200999999", h1) is False

    # 3. JWT strictly contains only sub and exp (#28, QT7)
    token = create_access_token(42)
    payload = decode_access_token(token)
    assert set(payload.keys()) == {"sub", "exp"}
    assert payload["sub"] == "42"

    # 4. Security headers & correlation ID middleware (#28)
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.headers.get("X-Correlation-ID")
    assert health.headers.get("X-Process-Time-Ms")
    assert health.headers.get("X-Content-Type-Options") == "nosniff"
    assert health.headers.get("X-Frame-Options") == "DENY"

    # 5. OpenAPI /docs & /openapi.json synced with all 43 issues endpoints (#26)
    spec = client.get("/openapi.json").json()
    paths = spec["paths"]
    for required_path in (
        "/api/v1/admin/users",
        "/api/v1/admin/users/{user_id}",
        "/api/v1/admin/statistics/revenue",
        "/api/v1/admin/bookings",
        "/api/v1/admin/bookings/{booking_id}",
        "/api/v1/admin/bookings/{booking_id}/approve",
        "/api/v1/admin/bookings/{booking_id}/reject",
        "/api/v1/complaints/on-duty-staff",
        "/api/v1/complaints",
        "/api/v1/complaints/me",
        "/api/v1/admin/complaints",
        "/api/v1/admin/complaints/{complaint_id}/resolve",
    ):
        assert required_path in paths, f"Missing from OpenAPI: {required_path}"
    assert "ErrorResponse" in spec["components"]["schemas"]


def test_uniform_pagination_meta_and_validation_across_all_list_endpoints(client, db_session):
    """Issue #30: Every GET list endpoint enforces PaginationParams (page>=1, size<=100) and returns identical meta."""
    admin = make_user(db_session, email="padm@hms.vn", role="ADMIN", cccd="079000030001")
    staff = make_user(db_session, email="pstf@hms.vn", role="STAFF", cccd="079000030002")
    user = make_user(db_session, email="pusr@hms.vn", role="USER", cccd="079000030003")

    list_endpoints = [
        ("/api/v1/room-types", None),
        ("/api/v1/amenities", None),
        ("/api/v1/rooms", None),
        ("/api/v1/admin/rooms", auth_header(admin)),
        ("/api/v1/admin/users", auth_header(admin)),
        ("/api/v1/admin/bookings", auth_header(admin)),
        ("/api/v1/admin/complaints", auth_header(admin)),
        ("/api/v1/admin/wallet/deposits", auth_header(admin)),
        ("/api/v1/admin/shifts", auth_header(admin)),
        ("/api/v1/bookings/me", auth_header(user)),
        ("/api/v1/complaints/me", auth_header(user)),
        ("/api/v1/wallet/transactions", auth_header(user)),
        ("/api/v1/staff/shifts/me", auth_header(staff)),
    ]

    for endpoint, headers in list_endpoints:
        r_ok = client.get(f"{endpoint}?page=1&size=10", headers=headers)
        assert r_ok.status_code == 200, f"{endpoint} failed: {r_ok.text}"
        body = r_ok.json()
        assert "data" in body and "meta" in body
        assert set(body["meta"].keys()) == {"page", "size", "total", "totalPages"}
        assert body["meta"]["page"] == 1 and body["meta"]["size"] == 10

        r_bad_page = client.get(f"{endpoint}?page=0", headers=headers)
        assert r_bad_page.status_code == 400 and r_bad_page.json()["errorCode"] == "VALIDATION_ERROR"

        r_bad_size = client.get(f"{endpoint}?size=101", headers=headers)
        assert r_bad_size.status_code == 400 and r_bad_size.json()["errorCode"] == "VALIDATION_ERROR"
