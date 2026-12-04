"""Tests for Buyer/Shop profile & listing moderation, expiry, and notifications."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.extensions import db
from app.models.marketplace import BuyerOffer, ShopProduct
from app.models.system import AuditLog, Notification
from app.models.user import BuyerProfile, ShopProfile
from tests.conftest import create_user, login_as


def test_buyer_profile_and_offer_moderation_expiry_and_notifications(app, client):
    with app.app_context():
        farmer = create_user("farmer", "price_watcher@test.com", district="Anand")
        buyer = create_user("buyer", "buyer_mod@test.com", district="Anand")
        bp = BuyerProfile(user_id=buyer.id, business_name="Mod Traders", district="Anand")
        db.session.add(bp)
        create_user("admin", "admin_mod@test.com")
        db.session.commit()
        bp_id = bp.id
        farmer_id = farmer.id

    login_as(client, "buyer_mod@test.com", "TestPass@123")
    client.post(
        "/buyer/offers",
        data={"crop_name": "Groundnut", "quantity": "50", "price_per_unit": "6200", "district": "Anand", "valid_days": "10"},
    )
    offer = BuyerOffer.query.filter_by(crop_name="Groundnut").first()
    assert offer.verification_status == "pending_verification"

    client.post("/auth/logout")
    assert b"Groundnut" not in client.get("/market").data

    # Approve offer ONLY (profile still pending) -> still hidden!
    login_as(client, "admin_mod@test.com", "TestPass@123")
    client.post(f"/admin/verify/offer/{offer.id}/approved")
    assert AuditLog.query.filter_by(action="offer.approved", target_id=str(offer.id)).first() is not None
    assert Notification.query.filter_by(user_id=farmer_id, category="price_update").count() >= 1

    client.post("/auth/logout")
    assert b"Groundnut" not in client.get("/market").data

    # Approve Buyer profile too -> now visible on /market
    login_as(client, "admin_mod@test.com", "TestPass@123")
    client.post(f"/admin/verify/profile/buyer/{bp_id}/approved")
    client.post("/auth/logout")
    assert b"Groundnut" in client.get("/market").data

    # Expired offer auto-expires and hides
    with app.app_context():
        o = db.session.get(BuyerOffer, offer.id)
        o.valid_until = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)
        db.session.commit()

    assert b"Groundnut" not in client.get("/market").data
    with app.app_context():
        assert db.session.get(BuyerOffer, offer.id).status == "expired"


def test_shop_product_moderation_and_stock_availability_notification(app, client):
    with app.app_context():
        farmer = create_user("farmer", "shop_watcher@test.com", district="Surat")
        shop = create_user("shop_owner", "shop_mod@test.com", district="Surat")
        sp = ShopProfile(user_id=shop.id, shop_name="Mod Krishi Shop", district="Surat", verification_status="approved")
        db.session.add(sp)
        create_user("admin", "admin_shop@test.com")
        db.session.commit()
        farmer_id = farmer.id
        shop_id = shop.id

    login_as(client, "shop_mod@test.com", "TestPass@123")
    client.post(
        "/shop/products",
        data={"category": "seeds", "product_name": "Hybrid Cotton Seed X1", "pack_size": "450 g", "unit": "packet", "price": "864", "availability_status": "out_of_stock"},
    )
    prod = ShopProduct.query.filter_by(product_name="Hybrid Cotton Seed X1").first()
    assert prod.verification_status == "pending_verification"

    client.post("/auth/logout")
    assert b"Hybrid Cotton Seed X1" not in client.get("/shops").data

    login_as(client, "admin_shop@test.com", "TestPass@123")
    client.post(f"/admin/verify/product/{prod.id}/approved")
    client.post("/auth/logout")
    assert b"Hybrid Cotton Seed X1" in client.get("/shops").data

    login_as(client, "shop_watcher@test.com", "TestPass@123")
    client.post("/enquiries", data={"target_user_id": shop_id, "target_role": "shop_owner", "product_id": prod.id, "message": "Notify when packet arrives"})
    assert Notification.query.filter_by(user_id=shop_id, category="enquiry").count() == 1
    client.post("/auth/logout")

    login_as(client, "shop_mod@test.com", "TestPass@123")
    client.post(f"/shop/products/{prod.id}/stock", data={"availability_status": "in_stock", "price": "864"})
    assert Notification.query.filter_by(user_id=farmer_id, category="shop_availability").count() >= 1
