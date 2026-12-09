"""Issue #10: Unit & Integration tests for Amenities CRUD (A04, G04) and room assignment constraint."""
from decimal import Decimal

from app.models import Amenity, Room, RoomAmenity, RoomType
from tests.conftest import auth_header, make_user


def test_amenities_public_list_admin_create_delete_rbac_and_in_use_constraint(client, db_session):
    admin = make_user(db_session, email="am_adm@hms.vn", role="ADMIN", cccd="079000001001")
    staff = make_user(db_session, email="am_stf@hms.vn", role="STAFF", cccd="079000001002")
    user = make_user(db_session, email="am_usr@hms.vn", role="USER", cccd="079000001003")

    rt = RoomType(
        name="Standard Bamboo",
        base_price=Decimal("1000000.00"),
        max_guests=2,
        required_staff_count=1,
    )
    am_wifi = Amenity(name="Wi-Fi", icon="wifi", description="Internet tốc độ cao")
    db_session.add_all([rt, am_wifi])
    db_session.flush()

    room = Room(
        room_number="101",
        floor=1,
        room_type_id=rt.id,
        status="AVAILABLE",
        image_urls=[],
    )
    db_session.add(room)
    db_session.flush()
    db_session.add(RoomAmenity(room_id=room.id, amenity_id=am_wifi.id))
    db_session.commit()

    payload = {
        "name": "Bồn tắm thảo mộc",
        "icon": "herbal-bath",
        "description": "Ngâm lá thuốc người Dao",
    }

    # 1. RBAC: unauthenticated -> 401, USER/STAFF -> 403
    assert client.post("/api/v1/admin/amenities", json=payload).status_code == 401
    assert client.delete(f"/api/v1/admin/amenities/{am_wifi.id}").status_code == 401
    for non_admin in (user, staff):
        hdr = auth_header(non_admin)
        assert client.post("/api/v1/admin/amenities", headers=hdr, json=payload).status_code == 403
        assert client.delete(f"/api/v1/admin/amenities/{am_wifi.id}", headers=hdr).status_code == 403

    admin_hdr = auth_header(admin)

    # 2. Validation (400 VALIDATION_ERROR): blank/whitespace name or name > 80 chars
    r_blank = client.post("/api/v1/admin/amenities", headers=admin_hdr, json={"name": "   "})
    assert r_blank.status_code == 400 and r_blank.json()["errorCode"] == "VALIDATION_ERROR"

    r_long = client.post("/api/v1/admin/amenities", headers=admin_hdr, json={"name": "A" * 81})
    assert r_long.status_code == 400 and r_long.json()["errorCode"] == "VALIDATION_ERROR"

    # 3. Admin Create (201) + Duplicate name case-insensitive (409 RESOURCE_IN_USE)
    r_created = client.post("/api/v1/admin/amenities", headers=admin_hdr, json=payload)
    assert r_created.status_code == 201
    created = r_created.json()
    assert created["name"] == "Bồn tắm thảo mộc"
    assert created["icon"] == "herbal-bath"
    am_id = created["id"]

    r_dup = client.post(
        "/api/v1/admin/amenities",
        headers=admin_hdr,
        json={"name": "  bồn tắm thảo mộc  "},
    )
    assert r_dup.status_code == 409 and r_dup.json()["errorCode"] == "RESOURCE_IN_USE"

    # 4. Public GET /api/v1/amenities: alphabetical order, keyword filter, pagination meta
    r_list = client.get("/api/v1/amenities")
    assert r_list.status_code == 200
    assert [item["name"] for item in r_list.json()["data"]] == ["Bồn tắm thảo mộc", "Wi-Fi"]
    assert r_list.json()["meta"] == {"page": 1, "size": 20, "total": 2, "totalPages": 1}

    r_kw = client.get("/api/v1/amenities?keyword=tốc độ cao")
    assert r_kw.status_code == 200
    assert [item["name"] for item in r_kw.json()["data"]] == ["Wi-Fi"]

    r_page = client.get("/api/v1/amenities?page=2&size=1")
    assert r_page.status_code == 200
    assert [item["name"] for item in r_page.json()["data"]] == ["Wi-Fi"]
    assert r_page.json()["meta"] == {"page": 2, "size": 1, "total": 2, "totalPages": 2}

    # 5. Admin Delete: 404 non-existent, 409 RESOURCE_IN_USE when assigned to room, 200 when unused
    assert client.delete("/api/v1/admin/amenities/999999", headers=admin_hdr).status_code == 404

    r_in_use = client.delete(f"/api/v1/admin/amenities/{am_wifi.id}", headers=admin_hdr)
    assert r_in_use.status_code == 409 and r_in_use.json()["errorCode"] == "RESOURCE_IN_USE"

    r_del_ok = client.delete(f"/api/v1/admin/amenities/{am_id}", headers=admin_hdr)
    assert r_del_ok.status_code == 200
    assert client.get("/api/v1/amenities").json()["meta"]["total"] == 1
