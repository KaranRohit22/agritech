"""End-to-end integration tests for Crops, Copilot, Weather, Notifications, History/CSV, Mobile Header, and Admin suspension."""

from __future__ import annotations

from app.extensions import db
from app.models.system import AuditLog
from app.models.user import FarmCrop, User
from tests.conftest import create_user, login_as


def test_theme_and_language_persistence_across_pages(app, client):
    with app.app_context():
        create_user("farmer", "lang_farmer@test.com")

    login_as(client, "lang_farmer@test.com", "TestPass@123")
    resp = client.post("/auth/preferences", json={"lang": "gu", "theme": "dark"})
    assert resp.status_code == 200
    assert resp.get_json() == {"lang": "gu", "theme": "dark"}

    dash = client.get("/farmer/dashboard")
    assert dash.status_code == 200
    assert b'lang="gu"' in dash.data
    assert b'data-theme="dark"' in dash.data
    assert "ફાર્મ કોપાયલટ".encode("utf-8") in dash.data


def test_farmer_crops_copilot_weather_history_csv_and_notifications(app, client):
    with app.app_context():
        create_user("farmer", "flow_farmer@test.com")

    login_as(client, "flow_farmer@test.com", "TestPass@123")

    assert client.post(
        "/farmer/crops",
        data={"action": "add", "crop_name": "Wheat", "season": "rabi", "growth_stage": "Tillering"},
        follow_redirects=True,
    ).status_code == 200
    assert FarmCrop.query.filter_by(crop_name="Wheat").first() is not None

    crop_resp = client.post(
        "/farmer/crop-recommend",
        data={"district": "Anand", "season": "rabi", "soil_type": "alluvial", "ph": "7.2", "water_availability": "moderate", "reading_source": "measured"},
    )
    assert crop_resp.status_code == 200
    assert b"Wheat" in crop_resp.data

    assert client.get("/farmer/copilot").status_code == 200
    assert client.get("/farmer/assistant").status_code == 200
    assert client.get("/farmer/risk-warnings").status_code == 200
    assert client.get("/farmer/weather").status_code == 200

    assert client.post(
        "/farmer/history",
        data={"action": "log_activity", "title": "Applied drip irrigation", "details": "2 hours"},
        follow_redirects=True,
    ).status_code == 200
    csv_resp = client.get("/farmer/reports/export/activities")
    assert csv_resp.status_code == 200
    assert b"Applied drip irrigation" in csv_resp.data

    notif_resp = client.get("/notifications/")
    assert notif_resp.status_code == 200
    assert client.post("/notifications/read-all", follow_redirects=True).status_code == 200


def test_admin_user_suspension_blocks_login_and_audits(app, client):
    with app.app_context():
        farmer = create_user("farmer", "suspend_me@test.com")
        create_user("admin", "super_admin@test.com")
        farmer_id = farmer.id

    login_as(client, "super_admin@test.com", "TestPass@123")
    resp = client.post(f"/admin/users/{farmer_id}/status", data={"status": "suspended"}, follow_redirects=True)
    assert resp.status_code == 200
    assert AuditLog.query.filter_by(action="user.status_changed", target_id=str(farmer_id)).first() is not None
    assert db.session.get(User, farmer_id).status == "suspended"

    client.post("/auth/logout")
    assert login_as(client, "suspend_me@test.com", "TestPass@123").status_code == 403


def test_redesigned_homepage_no_demo_and_mobile_dashboard_button(app, client):
    with app.app_context():
        create_user("farmer", "mobile_farmer@test.com")

    # Expo Demo route is completely removed
    assert client.get("/demo").status_code == 404

    home_en = client.get("/")
    assert home_en.status_code == 200
    assert b"Smart Agriculture. Better Decisions. Stronger Harvests." in home_en.data
    assert b"How AgriTech Works" in home_en.data
    assert b"Expo Demo" not in home_en.data

    # Authenticated user sees Dashboard link in public header & mobile drawer
    login_as(client, "mobile_farmer@test.com", "TestPass@123")
    home_auth = client.get("/")
    assert home_auth.status_code == 200
    assert b"/farmer/dashboard" in home_auth.data
    assert b"desktop-pref-controls" in home_auth.data

    # Switch to Hindi and Gujarati
    client.post("/auth/preferences", data={"lang": "hi", "next": "/"})
    assert "स्मार्ट कृषि। बेहतर निर्णय। अधिक उपज।".encode("utf-8") in client.get("/").data

    client.post("/auth/preferences", data={"lang": "gu", "next": "/"})
    assert "સ્માર્ટ ખેતી. શ્રેષ્ઠ નિર્ણયો. મજબૂત પાક.".encode("utf-8") in client.get("/").data
