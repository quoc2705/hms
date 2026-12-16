"""Smoke tests for clean Tre Xanh Sanctuary bamboo-themed Web UI & static assets."""


def test_web_ui_and_bamboo_assets_served(client):
    home = client.get("/")
    assert home.status_code == 200
    assert "Tre Xanh Sanctuary" in home.text
    assert "/static/styles.css" in home.text
    assert "/static/app.js" in home.text

    # Production landing checks: no demo dropdown, no Swagger button, no Issue pills, no CCCD in registration form
    assert "demoQuickLogin" not in home.text
    assert 'href="/docs"' not in home.text
    assert "Issue #" not in home.text
    assert "regCccd" not in home.text

    for asset_path in (
        "/static/styles.css",
        "/static/app.js",
        "/static/images/avatar-default.svg",
        "/static/images/hero-bamboo.jpg",
        "/static/images/room-standard.jpg",
        "/static/images/room-deluxe.jpg",
        "/static/images/room-vip.jpg",
    ):
        resp = client.get(asset_path)
        assert resp.status_code == 200, f"Asset missing: {asset_path}"
        assert len(resp.content) > 0
