"""Tests for real-time Agricultural Shop Inventory Discovery, Atomic Stock, CSV Import, POS Sync & RBAC."""

from datetime import datetime, timedelta, timezone
import io

from app.extensions import db
from app.models import ShopInventory, ShopProduct, StockHistory, User
from app.services.shop_inventory import generate_pos_sync_token
from tests.conftest import login_as


def _create_verified_shop_with_product(app, email, shop_name, district, lat, lon, product_name, category="fertilizers", brand="IFFCO", qty=20.0, price=266.0):
    from app.services.security import hash_password
    from app.models import ShopProfile

    with app.app_context():
        user = User(
            role="shop_owner",
            full_name=f"Owner {shop_name}",
            email=email,
            password_hash=hash_password("ShopPass123!"),
            state="Gujarat",
            district=district,
            status="active",
        )
        db.session.add(user)
        db.session.flush()
        prof = ShopProfile(
            user_id=user.id,
            shop_name=shop_name,
            district=district,
            address=f"Main Road, {district}",
            latitude=lat,
            longitude=lon,
            verification_status="approved",
        )
        db.session.add(prof)
        prod = ShopProduct(
            shop_id=user.id,
            category=category,
            product_name=product_name,
            brand=brand,
            pack_size="45 kg",
            unit="bag",
            price=price,
            availability_status="in_stock" if qty > 5 else ("limited" if qty > 0 else "out_of_stock"),
            verification_status="approved",
            is_active=True,
        )
        db.session.add(prod)
        db.session.flush()
        inv = ShopInventory(
            shop_id=user.id,
            product_id=prod.id,
            quantity=qty,
            low_stock_threshold=5.0,
            unit="bag",
            selling_price=price,
            stock_status=prod.availability_status,
            source_type="owner_manual",
        )
        db.session.add(inv)
        db.session.commit()
        return user.id, prod.id


def test_shop_inventory_atomic_sale_restock_and_prevent_negative(client, app):
    shop_id, prod_id = _create_verified_shop_with_product(
        app, "shop_atomic@test.in", "Kisan Kendra", "Anand", 22.5645, 72.9289, "Neem Coated Urea", qty=8.0
    )

    login_as(client, "shop_atomic@test.in", "ShopPass123!")

    # Deduct 5 bags -> 3 left (limited)
    res = client.post(
        f"/shop/products/{prod_id}/stock",
        data={"mode": "sale", "quantity_delta": "5", "note": "Counter sale"},
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Product inventory &amp; availability updated." in res.data or b"Product inventory & availability updated." in res.data

    with app.app_context():
        inv = ShopInventory.query.filter_by(product_id=prod_id).first()
        assert inv.quantity == 3.0
        assert inv.stock_status == "limited"

    # Attempt over-sale of 10 bags -> rejected, quantity stays 3.0
    res_over = client.post(
        f"/shop/products/{prod_id}/stock",
        data={"mode": "sale", "quantity_delta": "10"},
        follow_redirects=True,
    )
    assert b"Insufficient stock" in res_over.data

    with app.app_context():
        inv = ShopInventory.query.filter_by(product_id=prod_id).first()
        assert inv.quantity == 3.0
        history = StockHistory.query.filter_by(product_id=prod_id).all()
        assert len(history) == 1
        assert history[0].change_type == "sale"
        assert history[0].quantity_delta == -5.0

    # Restock +12 -> 15 (in_stock)
    client.post(
        f"/shop/products/{prod_id}/stock",
        data={"mode": "restock", "quantity_delta": "12"},
        follow_redirects=True,
    )
    with app.app_context():
        inv = ShopInventory.query.filter_by(product_id=prod_id).first()
        assert inv.quantity == 15.0
        assert inv.stock_status == "in_stock"


def test_shop_csv_upload_and_pos_sync_api(client, app):
    shop_id, prod_id = _create_verified_shop_with_product(
        app, "shop_csv@test.in", "Patel Agro", "Surat", 21.1702, 72.8311, "DAP 18-46-0", qty=10.0, price=1350.0
    )

    login_as(client, "shop_csv@test.in", "ShopPass123!")

    csv_content = (
        "product_name,category,brand,pack_size,unit,selling_price,quantity,low_stock_threshold,crop_use_notes\n"
        "DAP 18-46-0,fertilizers,IFFCO,45 kg,bag,1350,25,5,Updated via CSV\n"
        "Vermicompost Gold,organic_fertilizers,KrishiBio,25 kg,bag,320,18,4,Organic soil booster\n"
    )
    res_csv = client.post(
        "/shop/products/import-csv",
        data={"csv_file": (io.BytesIO(csv_content.encode("utf-8")), "stock.csv")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert res_csv.status_code == 200
    assert b"CSV imported: 1 created, 1 updated." in res_csv.data

    with app.app_context():
        token = generate_pos_sync_token(shop_id)

    # POS sync deducts 4 bags from DAP 18-46-0 without CSRF cookie
    client.get("/auth/logout", follow_redirects=True)
    res_pos = client.post(
        "/shop/api/pos-sync",
        headers={"X-POS-Token": token},
        json={"items": [{"product_id": prod_id, "quantity_delta": -4, "note": "POS Invoice #401"}]},
    )
    assert res_pos.status_code == 200
    data = res_pos.get_json()
    assert data["synced"] == 1

    with app.app_context():
        inv = ShopInventory.query.filter_by(product_id=prod_id).first()
        assert inv.quantity == 21.0
        assert inv.source_type == "pos_sync"


def test_nearby_shops_radius_in_stock_stale_and_live_api(client, app):
    # Shop 1: ~1.5 km from Anand center (22.5645, 72.9289), in stock
    _, p1 = _create_verified_shop_with_product(
        app, "near@test.in", "Anand Agro", "Anand", 22.5700, 72.9300, "Hybrid Cotton Seed", category="seeds", brand="Mahyco", qty=14.0, price=864.0
    )
    # Shop 2: ~18 km away, out of stock
    _, p2 = _create_verified_shop_with_product(
        app, "mid@test.in", "Nadiad Krishi", "Kheda", 22.6916, 72.8634, "Hybrid Cotton Seed", category="seeds", brand="Mahyco", qty=0.0, price=850.0
    )
    # Shop 3: >100 km away (Surat), stale (>72h)
    _, p3 = _create_verified_shop_with_product(
        app, "far@test.in", "Surat Seeds", "Surat", 21.1702, 72.8311, "Hybrid Cotton Seed", category="seeds", brand="Mahyco", qty=9.0, price=860.0
    )
    with app.app_context():
        inv3 = ShopInventory.query.filter_by(product_id=p3).first()
        inv3.last_updated = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=96)
        db.session.commit()

    # Search within 5 km -> only Anand Agro
    res_5km = client.get("/api/shops/live?lat=22.5645&lon=72.9289&radius_km=5&q=Cotton")
    assert res_5km.status_code == 200
    items_5 = res_5km.get_json()["items"]
    assert len(items_5) == 1
    assert items_5[0]["shop_name"] == "Anand Agro"
    assert items_5[0]["quantity"] == 14.0

    # Search within 20 km with in_stock_only=1 -> excludes out-of-stock Nadiad Krishi
    res_20km_instock = client.get("/api/shops/live?lat=22.5645&lon=72.9289&radius_km=20&in_stock_only=1")
    items_20 = res_20km_instock.get_json()["items"]
    assert [i["shop_name"] for i in items_20] == ["Anand Agro"]

    # Search Surat shop -> marked is_stale=True
    res_surat = client.get("/api/shops/live?district=Surat")
    items_surat = res_surat.get_json()["items"]
    assert len(items_surat) == 1
    assert items_surat[0]["is_stale"] is True


def test_shop_rbac_prevents_cross_shop_modification(client, app):
    _, p1 = _create_verified_shop_with_product(
        app, "owner1@test.in", "Shop One", "Anand", 22.56, 72.92, "Urea One", qty=10.0
    )
    _create_verified_shop_with_product(
        app, "owner2@test.in", "Shop Two", "Anand", 22.57, 72.93, "Urea Two", qty=10.0
    )

    login_as(client, "owner2@test.in", "ShopPass123!")
    res = client.post(
        f"/shop/products/{p1}/stock",
        data={"mode": "sale", "quantity_delta": "2"},
    )
    assert res.status_code == 404
