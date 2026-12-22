"""Regression tests covering all QA security, validation, AI, and error-handling fixes."""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

from PIL import Image

from app.extensions import db
from app.models import (
    BuyerOffer,
    BuyerProfile,
    ContentReport,
    CropRecommendation,
    Enquiry,
    Farm,
    FarmCrop,
    FarmingActivity,
    Notification,
    ShopProduct,
    ShopProfile,
)
from app.services.copilot import answer_knowledge_question
from app.services.disease_ai import run_plant_disease_inference
from app.services.security import generate_reset_token
from tests.conftest import create_user, login_as


def test_password_reset_token_invalidated_after_use(app, client):
    farmer = create_user("farmer", "reset_qa@agritech.test")
    token = generate_reset_token(farmer.id, farmer.password_hash)

    r1 = client.post(
        f"/auth/reset-password/{token}",
        data={"password": "NewPass@123", "confirm_password": "NewPass@123"},
        follow_redirects=False,
    )
    assert r1.status_code == 302
    assert "/auth/login" in (r1.headers.get("Location") or "")

    # Second attempt reusing the exact same token must be rejected
    r2 = client.get(f"/auth/reset-password/{token}", follow_redirects=False)
    assert r2.status_code == 302
    assert "/auth/forgot-password" in (r2.headers.get("Location") or "")


def test_open_redirect_blocked_on_referrer_routes(app, client):
    farmer = create_user("farmer", "redir_f@agritech.test")
    buyer = create_user("buyer", "redir_b@agritech.test")
    offer = BuyerOffer(
        buyer_id=buyer.id,
        crop_name="Wheat",
        quantity=20,
        price_per_unit=2500,
        district="Anand",
        valid_until=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=5),
        status="active",
        verification_status="approved",
    )
    notif = Notification(user_id=farmer.id, category="weather", title="Alert", message="Test")
    db.session.add_all([offer, notif])
    db.session.commit()

    login_as(client, "redir_f@agritech.test", "TestPass@123")
    evil_headers = {"Referer": "https://evil.example/phish"}

    r_enq = client.post(
        "/enquiries",
        data={"target_user_id": buyer.id, "target_role": "buyer", "offer_id": offer.id, "message": "Interested in wheat"},
        headers=evil_headers,
        follow_redirects=False,
    )
    assert "evil.example" not in (r_enq.headers.get("Location") or "")

    r_rep = client.post(
        "/report",
        data={"target_type": "buyer_offer", "target_id": offer.id, "reason": "Test reason"},
        headers=evil_headers,
        follow_redirects=False,
    )
    assert "evil.example" not in (r_rep.headers.get("Location") or "")

    r_notif = client.post(
        f"/notifications/{notif.id}/read",
        headers=evil_headers,
        follow_redirects=False,
    )
    assert "evil.example" not in (r_notif.headers.get("Location") or "")


def test_farmer_crops_rejects_foreign_and_nonexistent_farm_id(app, client):
    f1 = create_user("farmer", "idor1@agritech.test")
    f2 = create_user("farmer", "idor2@agritech.test")
    foreign_farm = Farm(farmer_id=f2.id, farm_name="Secret Plot", area_acres=4.0, district="Surat")
    db.session.add(foreign_farm)
    db.session.commit()

    login_as(client, "idor1@agritech.test", "TestPass@123")
    client.post("/farmer/crops", data={"action": "add", "crop_name": "Wheat", "farm_id": foreign_farm.id})
    client.post("/farmer/crops", data={"action": "add", "crop_name": "Bajra", "farm_id": 99999})
    assert FarmCrop.query.filter_by(farmer_id=f1.id).count() == 0


def test_enquiry_and_report_validation(app, client):
    farmer = create_user("farmer", "enq_f@agritech.test")
    buyer = create_user("buyer", "enq_b@agritech.test")
    other_buyer = create_user("buyer", "enq_b2@agritech.test")
    other_offer = BuyerOffer(
        buyer_id=other_buyer.id,
        crop_name="Cotton",
        quantity=10,
        price_per_unit=6200,
        district="Anand",
        valid_until=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=5),
    )
    db.session.add(other_offer)
    db.session.commit()

    login_as(client, "enq_f@agritech.test", "TestPass@123")
    client.post(
        "/enquiries",
        data={"target_user_id": buyer.id, "target_role": "buyer", "offer_id": other_offer.id, "message": "Hello world"},
    )
    assert Enquiry.query.count() == 0

    client.post("/report", data={"target_type": "buyer_offer", "target_id": 99999, "reason": "Nonexistent target"})
    assert ContentReport.query.count() == 0


def test_buyer_cannot_reactivate_withdrawn_offer_or_save_negative_price(app, client):
    buyer = create_user("buyer", "boffer@agritech.test")
    db.session.add(BuyerProfile(user_id=buyer.id, business_name="Agro Buyers", district="Anand", verification_status="approved"))
    offer = BuyerOffer(
        buyer_id=buyer.id,
        crop_name="Wheat",
        quantity=30,
        price_per_unit=2600,
        district="Anand",
        valid_until=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=7),
        status="active",
        verification_status="approved",
    )
    db.session.add(offer)
    db.session.commit()

    login_as(client, "boffer@agritech.test", "TestPass@123")
    r_neg = client.post(
        f"/buyer/offers/{offer.id}/update",
        data={"price_per_unit": "-100", "quantity": "15"},
        follow_redirects=True,
    )
    assert b"positive number" in r_neg.data
    db.session.refresh(offer)
    assert offer.price_per_unit == 2600

    client.post(f"/buyer/offers/{offer.id}/withdraw")
    r_withdrawn = client.post(
        f"/buyer/offers/{offer.id}/update",
        data={"price_per_unit": "2750", "quantity": "25"},
        follow_redirects=True,
    )
    assert b"Withdrawn offers cannot be updated" in r_withdrawn.data
    db.session.refresh(offer)
    assert offer.status == "withdrawn"


def test_shop_update_stock_rejects_negative_price(app, client):
    shop = create_user("shop_owner", "shop_qa_reg@agritech.test")
    db.session.add(ShopProfile(user_id=shop.id, shop_name="Shop QA", district="Anand", verification_status="approved"))
    prod = ShopProduct(
        shop_id=shop.id,
        category="seeds",
        product_name="Hybrid Seed",
        pack_size="5 kg",
        price=850,
        availability_status="in_stock",
        verification_status="approved",
        is_active=True,
    )
    db.session.add(prod)
    db.session.commit()

    login_as(client, "shop_qa_reg@agritech.test", "TestPass@123")
    resp = client.post(
        f"/shop/products/{prod.id}/stock",
        data={"price": "-50", "availability_status": "in_stock"},
        follow_redirects=True,
    )
    assert b"positive number" in resp.data
    db.session.refresh(prod)
    assert prod.price == 850


def test_profile_farm_validation(app, client):
    farmer = create_user("farmer", "farm_val@agritech.test")
    farm = Farm(farmer_id=farmer.id, farm_name="Valid Plot", area_acres=2.5, district="Anand")
    db.session.add(farm)
    db.session.commit()

    login_as(client, "farm_val@agritech.test", "TestPass@123")
    r_neg = client.post(
        "/auth/profile",
        data={"action": "add_farm", "farm_name": "Bad Plot", "area_acres": "-3"},
        follow_redirects=True,
    )
    assert b"greater than zero" in r_neg.data
    assert Farm.query.filter_by(farmer_id=farmer.id, farm_name="Bad Plot").first() is None

    r_blank = client.post(
        "/auth/profile",
        data={"action": "edit_farm", "farm_id": farm.id, "farm_name": "   "},
        follow_redirects=True,
    )
    assert b"cannot be blank" in r_blank.data
    db.session.refresh(farm)
    assert farm.farm_name == "Valid Plot"


def test_crop_recommend_rejects_out_of_range_inputs(app, client):
    create_user("farmer", "crop_bounds@agritech.test")
    login_as(client, "crop_bounds@agritech.test", "TestPass@123")
    resp = client.post(
        "/farmer/crop-recommend",
        data={"district": "Anand", "season": "kharif", "soil_type": "loamy", "ph": "99", "humidity": "500", "nitrogen": "-10"},
    )
    assert resp.status_code == 400
    assert CropRecommendation.query.count() == 0


def test_csv_export_neutralizes_formula_injection(app, client):
    farmer = create_user("farmer", "csv_qa@agritech.test")
    db.session.add(FarmingActivity(user_id=farmer.id, activity_type="manual_log", title="=CMD|' /C calc'!A0", details="+SUM(1,2)"))
    db.session.commit()

    login_as(client, "csv_qa@agritech.test", "TestPass@123")
    csv_resp = client.get("/farmer/reports/export/activities")
    text = csv_resp.data.decode("utf-8")
    assert "'=CMD" in text
    assert "'+SUM" in text


def test_knowledge_assistant_handles_question_punctuation(app):
    res = answer_knowledge_question("How to store wheat?", lang="en")
    assert res["matches"], "Expected punctuated question 'wheat?' to match curated wheat storage article"


def test_disease_ai_error_has_no_expo_demo_reference():
    buf = io.BytesIO()
    Image.new("RGB", (200, 200), (60, 140, 60)).save(buf, format="PNG")
    res = run_plant_disease_inference(buf.getvalue(), model_path="", demo_mode=False)
    assert res["ok"] is False
    assert "Expo Demo" not in res["error"]


def test_styled_413_error_handler(app, client):
    app.config["MAX_CONTENT_LENGTH"] = 1024  # 1 KB limit for test
    create_user("farmer", "big413@agritech.test")
    login_as(client, "big413@agritech.test", "TestPass@123")
    r = client.post(
        "/farmer/disease-detect",
        data={"plant_image": (io.BytesIO(b"A" * 4096), "large.png")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 413
    assert b"AgriTech" in r.data


def test_role_index_and_admin_login_routes_do_not_404(app, client):
    for path in ("/admin", "/admin/", "/admin/login", "/farmer", "/farmer/", "/buyer", "/buyer/", "/shop", "/shop/"):
        resp = client.get(path, follow_redirects=False)
        assert resp.status_code == 302, f"Expected redirect on {path}, got {resp.status_code}"

    create_user("admin", "admin_index@agritech.test")
    login_as(client, "admin_index@agritech.test", "TestPass@123")
    assert client.get("/admin", follow_redirects=True).status_code == 200
    assert client.get("/admin/login", follow_redirects=False).headers["Location"].endswith("/admin/dashboard")


def test_session_persists_across_weather_market_and_clears_on_logout(app, client):
    reg = client.post(
        "/auth/register",
        data={
            "role": "farmer",
            "full_name": "Persist Farmer",
            "email": "persist@agritech.test",
            "district": "Anand",
            "password": "TestPass@123",
            "confirm_password": "TestPass@123",
        },
        follow_redirects=False,
    )
    assert reg.status_code == 302
    assert client.get("/farmer/dashboard", follow_redirects=False).status_code == 200
    assert client.get("/farmer/weather", follow_redirects=False).status_code == 200
    assert client.get("/market", follow_redirects=False).status_code == 200
    assert client.get("/farmer/crops", follow_redirects=False).status_code == 200

    client.post("/auth/logout", follow_redirects=False)
    after_logout = client.get("/farmer/weather", follow_redirects=False)
    assert after_logout.status_code == 302
    assert "/auth/login" in after_logout.headers["Location"]

    hr = client.get("/health")
    assert hr.status_code == 200
    assert "db_backend" in hr.get_json()


