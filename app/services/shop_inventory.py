"""Real-time agricultural shop inventory management, atomic stock updates, CSV import, and POS sync."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Any

from flask import current_app
from itsdangerous import BadSignature, URLSafeSerializer
from sqlalchemy import update

from app.extensions import db
from app.models import Enquiry, Notification, ShopInventory, ShopProduct, StockHistory, User
from app.services.notifications import create_notification

SHOP_CATEGORIES = (
    "seeds",
    "fertilizers",
    "crop_care",
    "organic_fertilizers",
    "farming_equipment",
)

STALE_INVENTORY_HOURS = 72


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def is_inventory_stale(last_updated: datetime | None, threshold_hours: int = STALE_INVENTORY_HOURS) -> bool:
    """Return True when inventory has not been updated within threshold_hours."""
    if last_updated is None:
        return True
    if last_updated.tzinfo is not None:
        last_updated = last_updated.astimezone(timezone.utc).replace(tzinfo=None)
    return (_utcnow_naive() - last_updated) > timedelta(hours=threshold_hours)


def derive_stock_status(
    quantity: float,
    low_stock_threshold: float = 5.0,
    explicit_status: str | None = None,
) -> str:
    """Compute canonical stock_status from quantity and threshold."""
    if explicit_status == "out_of_stock" or quantity <= 0:
        return "out_of_stock"
    if explicit_status == "limited" or quantity <= max(0.0, low_stock_threshold):
        return "limited"
    return "in_stock"


def ensure_inventory_record(
    product: ShopProduct,
    quantity: float | None = None,
    low_stock_threshold: float = 5.0,
    source_type: str = "owner_manual",
) -> ShopInventory:
    """Ensure a ShopInventory row exists for the given ShopProduct."""
    inv = ShopInventory.query.filter_by(product_id=product.id).first()
    if inv is not None:
        return inv

    if quantity is None:
        if product.availability_status == "out_of_stock":
            quantity = 0.0
        elif product.availability_status == "limited":
            quantity = float(low_stock_threshold)
        else:
            quantity = 0.0

    qty = max(0.0, float(quantity))
    status = derive_stock_status(qty, low_stock_threshold, product.availability_status)
    now = product.last_updated_at or _utcnow_naive()
    inv = ShopInventory(
        shop_id=product.shop_id,
        product_id=product.id,
        quantity=qty,
        low_stock_threshold=max(0.0, float(low_stock_threshold)),
        unit=product.unit or "pack",
        selling_price=float(product.price),
        stock_status=status,
        source_type=source_type,
        last_updated=now,
    )
    db.session.add(inv)
    db.session.flush()
    return inv


def _notify_back_in_stock(product: ShopProduct, shop_user: User | None) -> None:
    """Notify farmers who enquired or live in the shop's district when a product returns in stock."""
    if not shop_user:
        return
    district = (shop_user.shop_profile.district if shop_user.shop_profile else shop_user.district) or ""
    enquirer_ids = [
        row[0]
        for row in db.session.query(Enquiry.sender_id)
        .filter_by(target_user_id=shop_user.id, product_id=product.id)
        .distinct()
        .all()
    ]
    district_farmer_ids: list[int] = []
    if district:
        district_farmer_ids = [
            u.id
            for u in User.query.filter_by(role="farmer", status="active", is_demo=product.is_demo)
            .filter(User.district.ilike(f"%{district}%"))
            .limit(20)
            .all()
        ]
    for fid in set(enquirer_ids + district_farmer_ids):
        create_notification(
            user_id=fid,
            category="shop_availability",
            severity="info",
            title=f"Back in Stock: {product.product_name}",
            message=f"{product.product_name} ({product.pack_size}) is now available at {shop_user.shop_profile.shop_name if shop_user.shop_profile else shop_user.full_name} ({district}).",
            link_url="/shops",
            source_label="Shop Stock Update",
            is_demo=product.is_demo,
            dedupe_hours=12,
        )


def record_atomic_stock_change(
    product: ShopProduct,
    actor_id: int | None,
    change_type: str,
    quantity_delta: float | None = None,
    new_quantity: float | None = None,
    low_stock_threshold: float | None = None,
    selling_price: float | None = None,
    explicit_status: str | None = None,
    source_type: str = "owner_manual",
    note: str | None = None,
) -> tuple[bool, str, ShopInventory | None]:
    """Perform an atomic stock update and log an immutable StockHistory entry."""
    inv = ensure_inventory_record(product, source_type=source_type)
    now = _utcnow_naive()
    old_status = inv.stock_status
    qty_before = float(inv.quantity)
    threshold = max(0.0, float(low_stock_threshold if low_stock_threshold is not None else inv.low_stock_threshold))
    price = float(selling_price) if (selling_price is not None and selling_price > 0) else float(inv.selling_price)

    if quantity_delta is not None:
        delta = float(quantity_delta)
        qty_after_est = qty_before + delta
        if qty_after_est < 0:
            return False, "Insufficient stock for this sale/deduction.", inv
        new_status = derive_stock_status(qty_after_est, threshold, explicit_status)
        stmt = (
            update(ShopInventory)
            .where(
                ShopInventory.id == inv.id,
                ShopInventory.shop_id == product.shop_id,
                (ShopInventory.quantity + delta) >= 0,
            )
            .values(
                quantity=ShopInventory.quantity + delta,
                low_stock_threshold=threshold,
                selling_price=price,
                stock_status=new_status,
                source_type=source_type,
                last_updated=now,
            )
        )
        res = db.session.execute(stmt)
        if res.rowcount == 0:
            db.session.rollback()
            return False, "Insufficient stock (concurrent update prevented negative quantity).", inv
        db.session.expire(inv)
        inv = db.session.get(ShopInventory, inv.id)
        qty_after = float(inv.quantity)
        actual_delta = qty_after - qty_before
    else:
        if new_quantity is None and explicit_status in {"in_stock", "limited"} and qty_before <= 0:
            target_qty = max(1.0, threshold + 1.0) if explicit_status == "in_stock" else max(1.0, min(threshold, 1.0))
        else:
            target_qty = max(0.0, float(new_quantity if new_quantity is not None else qty_before))
        if explicit_status == "out_of_stock":
            target_qty = 0.0
        new_status = derive_stock_status(target_qty, threshold, explicit_status)
        stmt = (
            update(ShopInventory)
            .where(ShopInventory.id == inv.id, ShopInventory.shop_id == product.shop_id)
            .values(
                quantity=target_qty,
                low_stock_threshold=threshold,
                selling_price=price,
                stock_status=new_status,
                source_type=source_type,
                last_updated=now,
            )
        )
        db.session.execute(stmt)
        db.session.expire(inv)
        inv = db.session.get(ShopInventory, inv.id)
        qty_after = float(inv.quantity)
        actual_delta = qty_after - qty_before

    product.availability_status = inv.stock_status
    product.last_updated_at = now
    if selling_price is not None and selling_price > 0 and selling_price != product.price:
        product.price = float(selling_price)
        product.verification_status = "pending_verification"

    db.session.add(
        StockHistory(
            shop_id=product.shop_id,
            product_id=product.id,
            actor_id=actor_id,
            change_type=change_type,
            quantity_delta=round(actual_delta, 3),
            quantity_before=round(qty_before, 3),
            quantity_after=round(qty_after, 3),
            note=(note or "")[:255] or None,
            created_at=now,
        )
    )

    if old_status == "out_of_stock" and inv.stock_status in {"in_stock", "limited"} and product.verification_status == "approved":
        _notify_back_in_stock(product, product.shop)

    db.session.commit()
    return True, "Stock updated.", inv


def import_inventory_csv(shop_user: User, csv_text: str) -> dict[str, Any]:
    """Parse and upsert shop inventory rows from CSV text."""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    if not reader.fieldnames:
        return {"created": 0, "updated": 0, "errors": ["CSV file is empty or missing headers."]}

    created = 0
    updated = 0
    errors: list[str] = []

    for idx, row in enumerate(reader, start=2):
        norm = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        name = norm.get("product_name") or norm.get("name") or ""
        category = (norm.get("category") or "seeds").lower()
        brand = norm.get("brand") or None
        pack_size = norm.get("pack_size") or "1 unit"
        unit = norm.get("unit") or "pack"
        notes = norm.get("crop_use_notes") or norm.get("notes") or None

        if not name or category not in SHOP_CATEGORIES:
            errors.append(f"Row {idx}: invalid product_name or category ({category}).")
            continue
        try:
            price = float(norm.get("selling_price") or norm.get("price") or 0)
            qty = float(norm.get("quantity") or 0)
            threshold = float(norm.get("low_stock_threshold") or 5)
        except ValueError:
            errors.append(f"Row {idx}: price, quantity, and low_stock_threshold must be numeric.")
            continue

        if price <= 0 or qty < 0:
            errors.append(f"Row {idx}: price must be > 0 and quantity >= 0.")
            continue

        existing = (
            ShopProduct.query.filter_by(shop_id=shop_user.id, is_active=True)
            .filter(db.func.lower(ShopProduct.product_name) == name.lower())
            .filter(db.func.lower(ShopProduct.pack_size) == pack_size.lower())
            .first()
        )
        if existing:
            existing.brand = brand or existing.brand
            existing.category = category
            existing.unit = unit
            existing.crop_use_notes = notes or existing.crop_use_notes
            ok, msg, _ = record_atomic_stock_change(
                existing,
                actor_id=shop_user.id,
                change_type="csv_import",
                new_quantity=qty,
                low_stock_threshold=threshold,
                selling_price=price,
                source_type="csv_import",
                note="CSV inventory bulk upload",
            )
            if ok:
                updated += 1
            else:
                errors.append(f"Row {idx}: {msg}")
        else:
            status = derive_stock_status(qty, threshold)
            prod = ShopProduct(
                shop_id=shop_user.id,
                category=category,
                product_name=name,
                brand=brand,
                crop_use_notes=notes,
                pack_size=pack_size,
                unit=unit,
                price=price,
                currency="INR",
                availability_status=status,
                verification_status="pending_verification",
                is_active=True,
                is_demo=bool(shop_user.is_demo),
            )
            db.session.add(prod)
            db.session.flush()
            inv = ensure_inventory_record(prod, quantity=qty, low_stock_threshold=threshold, source_type="csv_import")
            db.session.add(
                StockHistory(
                    shop_id=shop_user.id,
                    product_id=prod.id,
                    actor_id=shop_user.id,
                    change_type="csv_import",
                    quantity_delta=qty,
                    quantity_before=0.0,
                    quantity_after=qty,
                    note="Created via CSV import",
                )
            )
            db.session.commit()
            created += 1

    return {"created": created, "updated": updated, "errors": errors}


def generate_pos_sync_token(user_id: int) -> str:
    """Create a deterministic signed POS integration token scoped to a shop owner."""
    s = URLSafeSerializer(current_app.config["SECRET_KEY"], salt="agritech-pos-sync")
    return s.dumps({"shop_id": user_id})


def verify_pos_sync_token(token: str) -> int | None:
    """Verify POS sync token and return shop_id or None."""
    if not token:
        return None
    s = URLSafeSerializer(current_app.config["SECRET_KEY"], salt="agritech-pos-sync")
    try:
        data = s.loads(token)
        shop_id = int(data.get("shop_id"))
        return shop_id
    except (BadSignature, ValueError, TypeError):
        return None
