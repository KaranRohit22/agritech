"""Tests for registration, password hashing, RBAC enforcement, and admin security."""

from __future__ import annotations

from app.models.user import BuyerProfile, ShopProfile, User
from tests.conftest import create_user, login_as


def test_public_registration_blocks_admin_role(client):
    resp = client.post(
        "/auth/register",
        data={
            "role": "admin",
            "full_name": "Malicious User",
            "email": "hack@example.com",
            "district": "Anand",
            "password": "StrongPassword123",
            "confirm_password": "StrongPassword123",
        },
    )
    assert resp.status_code == 400
    assert User.query.filter_by(email="hack@example.com").first() is None


def test_buyer_and_shop_instant_activation_but_pending_verification(client):
    resp_buyer = client.post(
        "/auth/register",
        data={
            "role": "buyer",
            "full_name": "Kiran Buyer",
            "email": "kiran@buyer.test",
            "district": "Surat",
            "business_name": "Surat Grains",
            "password": "StrongPassword123",
            "confirm_password": "StrongPassword123",
        },
        follow_redirects=False,
    )
    assert resp_buyer.status_code == 302
    assert "/buyer/dashboard" in resp_buyer.location
    buyer = User.query.filter_by(email="kiran@buyer.test").first()
    assert buyer.status == "active"
    assert not buyer.password_hash.startswith("StrongPassword")
    assert BuyerProfile.query.filter_by(user_id=buyer.id).first().verification_status == "pending_verification"

    client.post("/auth/logout")

    resp_shop = client.post(
        "/auth/register",
        data={
            "role": "shop_owner",
            "full_name": "Manish Shop",
            "email": "manish@shop.test",
            "district": "Rajkot",
            "shop_name": "Rajkot Agro Store",
            "password": "StrongPassword123",
            "confirm_password": "StrongPassword123",
        },
        follow_redirects=False,
    )
    assert resp_shop.status_code == 302
    assert "/shop/dashboard" in resp_shop.location
    shop = User.query.filter_by(email="manish@shop.test").first()
    assert shop.status == "active"
    assert ShopProfile.query.filter_by(user_id=shop.id).first().verification_status == "pending_verification"


def test_rbac_prevents_cross_role_access(app, client):
    with app.app_context():
        create_user("farmer", "farmer1@test.com")
        create_user("buyer", "buyer1@test.com")

    login_as(client, "farmer1@test.com", "TestPass@123")
    assert client.get("/farmer/dashboard").status_code == 200
    assert client.get("/buyer/dashboard").status_code == 403
    assert client.get("/shop/dashboard").status_code == 403
    assert client.get("/admin/dashboard").status_code == 403

    client.post("/auth/logout")
    login_as(client, "buyer1@test.com", "TestPass@123")
    assert client.get("/buyer/dashboard").status_code == 200
    assert client.get("/farmer/dashboard").status_code == 403
    assert client.get("/admin/dashboard").status_code == 403


def test_forgot_password_does_not_leak_account_existence(client):
    resp = client.post("/auth/forgot-password", data={"identifier": "nobody@missing.test"})
    assert resp.status_code == 200
    assert b"If a matching active account exists" in resp.data

