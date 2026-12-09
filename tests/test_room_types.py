"""Issue #9: Unit & Integration tests for Room Types CRUD (A03), Public listing (G03), and QT6 constraints."""
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import Room, RoomType
from tests.conftest import auth_header, make_user


def test_room_type_db_constraints_qt6(db_session):
    """Verify DB CHECK required_staff_count IN (1, 2) and FK ON DELETE RESTRICT."""
    bad_rt = RoomType(
        name="Invalid Staff Count",
        base_price=Decimal("500000.00"),
        max_guests=2,
        required_staff_count=3,
    )
    db_session.add(bad_rt)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    rt = RoomType(
        name="Standard Room",
        base_price=Decimal("1000000.00"),
        max_guests=2,
        required_staff_count=1,
    )
    db_session.add(rt)
    db_session.flush()
    db_session.add(
        Room(
            room_number="101",
            floor=1,
            room_type_id=rt.id,
            status="AVAILABLE",
            image_urls=[],
        )
    )
    db_session.commit()

    db_session.delete(rt)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_room_types_admin_crud_rbac_validation_and_public_filters(client, db_session):
    admin = make_user(db_session, email="rt_adm@hms.vn", role="ADMIN", cccd="079000000901")
    staff = make_user(db_session, email="rt_stf@hms.vn", role="STAFF", cccd="079000000902")
    user = make_user(db_session, email="rt_usr@hms.vn", role="USER", cccd="079000000903")

    rt_std = RoomType(
        name="Standard Bamboo",
        description="Phòng tiêu chuẩn hướng vườn",
        base_price=Decimal("1000000.00"),
        max_guests=2,
        area_sqm=Decimal("28.00"),
        required_staff_count=1,
    )
    rt_vip = RoomType(
        name="VIP Bamboo Villa",
        description="Biệt thự VIP riêng biệt",
        base_price=Decimal("4000000.00"),
        max_guests=4,
        area_sqm=Decimal("85.00"),
        required_staff_count=2,
    )
    db_session.add_all([rt_std, rt_vip])
    db_session.flush()
    db_session.add(
        Room(
            room_number="301",
            floor=3,
            room_type_id=rt_vip.id,
            status="AVAILABLE",
            image_urls=[],
        )
    )
    db_session.commit()

    payload = {
        "name": "Bamboo Deluxe",
        "description": "Phòng tre có ban công",
        "basePrice": 1500000,
        "maxGuests": 3,
        "areaSqm": 40,
        "requiredStaffCount": 1,
    }

    # 1. RBAC: unauthenticated -> 401, USER/STAFF -> 403
    assert client.post("/api/v1/admin/room-types", json=payload).status_code == 401
    for non_admin in (user, staff):
        hdr = auth_header(non_admin)
        assert client.post("/api/v1/admin/room-types", headers=hdr, json=payload).status_code == 403
        assert (
            client.patch(
                f"/api/v1/admin/room-types/{rt_std.id}",
                headers=hdr,
                json={"basePrice": 1200000},
            ).status_code
            == 403
        )
        assert client.delete(f"/api/v1/admin/room-types/{rt_std.id}", headers=hdr).status_code == 403

    admin_hdr = auth_header(admin)

    # 2. Validation (400 VALIDATION_ERROR): requiredStaffCount outside (1, 2), blank name, price <= 0
    for bad_staff in (0, 3):
        r_bad = client.post(
            "/api/v1/admin/room-types",
            headers=admin_hdr,
            json={**payload, "requiredStaffCount": bad_staff},
        )
        assert r_bad.status_code == 400 and r_bad.json()["errorCode"] == "VALIDATION_ERROR"

    r_blank = client.post(
        "/api/v1/admin/room-types",
        headers=admin_hdr,
        json={**payload, "name": "   "},
    )
    assert r_blank.status_code == 400 and r_blank.json()["errorCode"] == "VALIDATION_ERROR"

    r_price = client.post(
        "/api/v1/admin/room-types",
        headers=admin_hdr,
        json={**payload, "basePrice": 0},
    )
    assert r_price.status_code == 400 and r_price.json()["errorCode"] == "VALIDATION_ERROR"

    # 3. Admin Create (201) + Duplicate name case-insensitive (409 RESOURCE_IN_USE)
    r_created = client.post("/api/v1/admin/room-types", headers=admin_hdr, json=payload)
    assert r_created.status_code == 201
    created = r_created.json()
    assert created["name"] == "Bamboo Deluxe"
    assert created["requiredStaffCount"] == 1
    rt_id = created["id"]

    r_dup = client.post(
        "/api/v1/admin/room-types",
        headers=admin_hdr,
        json={**payload, "name": "  bamboo deluxe  "},
    )
    assert r_dup.status_code == 409 and r_dup.json()["errorCode"] == "RESOURCE_IN_USE"

    # 4. Public GET /api/v1/room-types filters (minPrice, maxPrice, capacity, keyword, sort, meta)
    r_range = client.get("/api/v1/room-types?minPrice=1200000&maxPrice=2000000")
    assert r_range.status_code == 200
    assert [item["name"] for item in r_range.json()["data"]] == ["Bamboo Deluxe"]
    assert r_range.json()["meta"] == {"page": 1, "size": 20, "total": 1, "totalPages": 1}

    r_cap = client.get("/api/v1/room-types?capacity=3&sort=basePrice,desc")
    assert r_cap.status_code == 200
    assert [item["name"] for item in r_cap.json()["data"]] == ["VIP Bamboo Villa", "Bamboo Deluxe"]
    assert r_cap.json()["meta"]["total"] == 2

    r_kw = client.get("/api/v1/room-types?keyword=ban công")
    assert r_kw.status_code == 200
    assert [item["name"] for item in r_kw.json()["data"]] == ["Bamboo Deluxe"]

    r_page = client.get("/api/v1/room-types?page=2&size=2&sort=basePrice,asc")
    assert r_page.status_code == 200
    assert [item["name"] for item in r_page.json()["data"]] == ["VIP Bamboo Villa"]
    assert r_page.json()["meta"] == {"page": 2, "size": 2, "total": 3, "totalPages": 2}

    # 5. Admin Update: 200, 400 validation, 409 duplicate name, 404 not found
    r_upd = client.patch(
        f"/api/v1/admin/room-types/{rt_id}",
        headers=admin_hdr,
        json={"basePrice": 1800000, "requiredStaffCount": 2},
    )
    assert r_upd.status_code == 200
    assert float(r_upd.json()["basePrice"]) == 1800000.0
    assert r_upd.json()["requiredStaffCount"] == 2

    r_upd_bad = client.patch(
        f"/api/v1/admin/room-types/{rt_id}",
        headers=admin_hdr,
        json={"requiredStaffCount": 3},
    )
    assert r_upd_bad.status_code == 400 and r_upd_bad.json()["errorCode"] == "VALIDATION_ERROR"

    r_upd_dup = client.patch(
        f"/api/v1/admin/room-types/{rt_id}",
        headers=admin_hdr,
        json={"name": "vip bamboo villa"},
    )
    assert r_upd_dup.status_code == 409 and r_upd_dup.json()["errorCode"] == "RESOURCE_IN_USE"

    assert (
        client.patch(
            "/api/v1/admin/room-types/999999",
            headers=admin_hdr,
            json={"basePrice": 900000},
        ).status_code
        == 404
    )

    # 6. Admin Delete: 404 non-existent, 409 when rooms exist (QT6), 200 when unused
    assert client.delete("/api/v1/admin/room-types/999999", headers=admin_hdr).status_code == 404

    r_del_used = client.delete(f"/api/v1/admin/room-types/{rt_vip.id}", headers=admin_hdr)
    assert r_del_used.status_code == 409 and r_del_used.json()["errorCode"] == "RESOURCE_IN_USE"

    r_del_ok = client.delete(f"/api/v1/admin/room-types/{rt_id}", headers=admin_hdr)
    assert r_del_ok.status_code == 200
    assert client.get("/api/v1/room-types").json()["meta"]["total"] == 2
