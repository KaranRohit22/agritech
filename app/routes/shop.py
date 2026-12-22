"""Shop Owner routes: dashboard, real-time inventory CRUD, atomic stock updates, CSV import, POS sync, and enquiries."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, Response, flash, g, jsonify, redirect, render_template, request, url_for

from app.auth.decorators import role_required
from app.extensions import csrf, db
from app.i18n import translate
from app.models import Enquiry, EnquiryMessage, ShopInventory, ShopProduct, StockHistory, User
from app.services.notifications import create_notification
from app.services.shop_inventory import (
    SHOP_CATEGORIES,
    derive_stock_status,
    ensure_inventory_record,
    generate_pos_sync_token,
    import_inventory_csv,
    is_inventory_stale,
    record_atomic_stock_change,
    verify_pos_sync_token,
)

shop_bp = Blueprint("shop", __name__, url_prefix="/shop")


@shop_bp.route("", strict_slashes=False)
@shop_bp.route("/")
@role_required("shop_owner")
def index():
    return redirect(url_for("shop.dashboard"))


@shop_bp.route("/dashboard")
@role_required("shop_owner")
def dashboard():
    user = g.current_user
    products = ShopProduct.query.filter_by(shop_id=user.id, is_active=True).order_by(ShopProduct.last_updated_at.desc()).all()
    for p in products:
        ensure_inventory_record(p)
    db.session.commit()

    low_stock_products = [
        p for p in products
        if p.inventory and p.inventory.stock_status in {"limited", "out_of_stock"}
    ]
    stale_count = sum(1 for p in products if is_inventory_stale(p.inventory.last_updated if p.inventory else p.last_updated_at))
    recent_history = (
        StockHistory.query.filter_by(shop_id=user.id)
        .order_by(StockHistory.created_at.desc())
        .limit(8)
        .all()
    )
    enquiries = Enquiry.query.filter_by(target_user_id=user.id, target_role="shop_owner").order_by(Enquiry.created_at.desc()).limit(10).all()
    pos_token = generate_pos_sync_token(user.id)
    return render_template(
        "shop/dashboard.html",
        user=user,
        products=products,
        low_stock_products=low_stock_products,
        stale_count=stale_count,
        recent_history=recent_history,
        enquiries=enquiries,
        pos_token=pos_token,
    )


@shop_bp.route("/products", methods=["GET", "POST"])
@role_required("shop_owner")
def products():
    user = g.current_user
    if request.method == "POST":
        if user.shop_profile and user.shop_profile.verification_status == "rejected":
            flash("Your shop verification was rejected. Contact support before adding listings.", "error")
            return redirect(url_for("shop.products"))

        category = (request.form.get("category") or "").strip()
        product_name = (request.form.get("product_name") or "").strip()
        brand = (request.form.get("brand") or "").strip() or None
        crop_use_notes = (request.form.get("crop_use_notes") or "").strip() or None
        pack_size = (request.form.get("pack_size") or "").strip()
        unit = (request.form.get("unit") or "pack").strip()
        price = request.form.get("price", type=float)
        quantity = request.form.get("quantity", type=float)
        low_stock_threshold = request.form.get("low_stock_threshold", type=float)
        availability = (request.form.get("availability_status") or "in_stock").strip()

        if category not in SHOP_CATEGORIES or not product_name or not pack_size or not price or price <= 0:
            flash("Valid category, product name, pack size, and positive price are required.", "error")
            return redirect(url_for("shop.products"))
        if quantity is None:
            quantity = 0.0 if availability == "out_of_stock" else 10.0
        if quantity < 0:
            flash("Stock quantity cannot be negative.", "error")
            return redirect(url_for("shop.products"))
        if low_stock_threshold is None or low_stock_threshold < 0:
            low_stock_threshold = 5.0

        computed_status = derive_stock_status(quantity, low_stock_threshold, availability if availability in {"in_stock", "limited", "out_of_stock"} else None)

        prod = ShopProduct(
            shop_id=user.id,
            category=category,
            product_name=product_name,
            brand=brand,
            crop_use_notes=crop_use_notes,
            pack_size=pack_size,
            unit=unit,
            price=price,
            currency="INR",
            availability_status=computed_status,
            verification_status="pending_verification",
            is_active=True,
            is_demo=bool(user.is_demo),
        )
        db.session.add(prod)
        db.session.flush()
        ensure_inventory_record(prod, quantity=quantity, low_stock_threshold=low_stock_threshold, source_type="owner_manual")
        db.session.add(
            StockHistory(
                shop_id=user.id,
                product_id=prod.id,
                actor_id=user.id,
                change_type="initial",
                quantity_delta=quantity,
                quantity_before=0.0,
                quantity_after=quantity,
                note="Initial product inventory added",
            )
        )
        db.session.commit()
        flash("Product listing saved and marked Pending Verification until Admin review.", "success")
        return redirect(url_for("shop.products"))

    all_products = ShopProduct.query.filter_by(shop_id=user.id, is_active=True).order_by(ShopProduct.last_updated_at.desc()).all()
    for p in all_products:
        ensure_inventory_record(p)
    db.session.commit()

    low_stock_products = [p for p in all_products if p.inventory and p.inventory.stock_status in {"limited", "out_of_stock"}]
    history_rows = StockHistory.query.filter_by(shop_id=user.id).order_by(StockHistory.created_at.desc()).limit(15).all()
    pos_token = generate_pos_sync_token(user.id)
    return render_template(
        "shop/products.html",
        user=user,
        products=all_products,
        low_stock_products=low_stock_products,
        history_rows=history_rows,
        categories=SHOP_CATEGORIES,
        is_inventory_stale=is_inventory_stale,
        pos_token=pos_token,
    )


@shop_bp.route("/products/<int:product_id>/stock", methods=["POST"])
@role_required("shop_owner")
def update_stock(product_id: int):
    product = ShopProduct.query.filter_by(id=product_id, shop_id=g.current_user.id, is_active=True).first_or_404()
    ensure_inventory_record(product)

    mode = (request.form.get("mode") or "set").strip()
    availability = (request.form.get("availability_status") or "").strip()
    if availability not in {"in_stock", "limited", "out_of_stock"}:
        availability = None

    price_raw = (request.form.get("price") or "").strip()
    new_price = None
    if price_raw:
        try:
            new_price = float(price_raw)
        except ValueError:
            new_price = -1.0
        if new_price <= 0:
            flash("Product price must be a positive number.", "error")
            return redirect(url_for("shop.products"))

    qty_raw = (request.form.get("quantity") or "").strip()
    delta_raw = (request.form.get("quantity_delta") or "").strip()
    threshold_raw = (request.form.get("low_stock_threshold") or "").strip()
    note = (request.form.get("note") or "").strip() or None

    threshold = None
    if threshold_raw:
        try:
            threshold = max(0.0, float(threshold_raw))
        except ValueError:
            threshold = None

    if mode in {"sale", "restock"} and delta_raw:
        try:
            delta_val = abs(float(delta_raw))
        except ValueError:
            flash("Quantity change must be numeric.", "error")
            return redirect(url_for("shop.products"))
        signed_delta = -delta_val if mode == "sale" else delta_val
        ok, msg, _ = record_atomic_stock_change(
            product,
            actor_id=g.current_user.id,
            change_type=mode,
            quantity_delta=signed_delta,
            low_stock_threshold=threshold,
            selling_price=new_price,
            explicit_status=availability,
            source_type="owner_manual",
            note=note or f"Owner recorded {mode}",
        )
    else:
        new_qty = None
        if qty_raw:
            try:
                new_qty = max(0.0, float(qty_raw))
            except ValueError:
                flash("Stock quantity must be numeric.", "error")
                return redirect(url_for("shop.products"))
        ok, msg, _ = record_atomic_stock_change(
            product,
            actor_id=g.current_user.id,
            change_type="adjustment",
            new_quantity=new_qty,
            low_stock_threshold=threshold,
            selling_price=new_price,
            explicit_status=availability,
            source_type="owner_manual",
            note=note or "Owner updated stock/price",
        )

    flash(msg if not ok else "Product inventory & availability updated.", "error" if not ok else "success")
    return redirect(url_for("shop.products"))


@shop_bp.route("/products/<int:product_id>/edit", methods=["POST"])
@role_required("shop_owner")
def edit_product(product_id: int):
    product = ShopProduct.query.filter_by(id=product_id, shop_id=g.current_user.id, is_active=True).first_or_404()
    category = (request.form.get("category") or product.category).strip()
    product_name = (request.form.get("product_name") or "").strip()
    brand = (request.form.get("brand") or "").strip() or None
    pack_size = (request.form.get("pack_size") or "").strip()
    unit = (request.form.get("unit") or product.unit).strip()
    crop_use_notes = (request.form.get("crop_use_notes") or "").strip() or None
    price = request.form.get("price", type=float)

    if category not in SHOP_CATEGORIES or not product_name or not pack_size or not price or price <= 0:
        flash("Valid category, product name, pack size, and positive price are required.", "error")
        return redirect(url_for("shop.products"))

    product.category = category
    product.product_name = product_name
    product.brand = brand
    product.pack_size = pack_size
    product.unit = unit
    product.crop_use_notes = crop_use_notes
    if price != product.price:
        product.price = price
        product.verification_status = "pending_verification"

    inv = ensure_inventory_record(product)
    inv.unit = unit
    inv.selling_price = price
    inv.last_updated = datetime.now(timezone.utc).replace(tzinfo=None)
    product.last_updated_at = inv.last_updated
    db.session.commit()
    flash("Product details updated.", "success")
    return redirect(url_for("shop.products"))


@shop_bp.route("/products/import-csv", methods=["POST"])
@role_required("shop_owner")
def import_csv():
    file = request.files.get("csv_file")
    if not file or not file.filename:
        flash("Please choose a CSV file to upload.", "error")
        return redirect(url_for("shop.products"))
    try:
        raw_text = file.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        flash("CSV file must be UTF-8 encoded.", "error")
        return redirect(url_for("shop.products"))

    result = import_inventory_csv(g.current_user, raw_text)
    msg = f"CSV imported: {result['created']} created, {result['updated']} updated."
    if result["errors"]:
        msg += f" {len(result['errors'])} row(s) skipped: {result['errors'][0]}"
    flash(msg, "warning" if result["errors"] else "success")
    return redirect(url_for("shop.products"))


@shop_bp.route("/products/csv-template")
@role_required("shop_owner")
def download_csv_template():
    csv_body = (
        "product_name,category,brand,pack_size,unit,selling_price,quantity,low_stock_threshold,crop_use_notes\n"
        "BT Cotton Hybrid BG-II,seeds,Mahyco,450 g,pack,864,25,5,Suitable for irrigated Kharif cotton\n"
        "Neem Coated Urea,fertilizers,IFFCO,45 kg,bag,266,40,10,Basal or top dressing nitrogen\n"
    )
    return Response(
        csv_body,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=agritech_inventory_template.csv"},
    )


@shop_bp.route("/api/pos-sync", methods=["POST"])
@csrf.exempt
def pos_sync():
    """Authenticated webhook endpoint for shop billing/POS software to sync stock atomically."""
    auth_header = (request.headers.get("Authorization") or "").strip()
    token = request.headers.get("X-POS-Token") or (auth_header[7:].strip() if auth_header.startswith("Bearer ") else "")
    shop_id = verify_pos_sync_token(token)
    if not shop_id:
        return jsonify({"error": "Unauthorized POS sync token."}), 401

    shop_user = db.session.get(User, shop_id)
    if not shop_user or shop_user.role != "shop_owner" or shop_user.status != "active":
        return jsonify({"error": "Shop owner account inactive or not found."}), 403

    payload = request.get_json(silent=True) or {}
    items = payload.get("items") or []
    if not isinstance(items, list) or not items:
        return jsonify({"error": "JSON payload must contain a non-empty 'items' list."}), 400

    synced = 0
    errors: list[str] = []
    for item in items[:100]:
        pid = item.get("product_id")
        pname = (item.get("product_name") or "").strip()
        product = None
        if pid:
            product = ShopProduct.query.filter_by(id=pid, shop_id=shop_id, is_active=True).first()
        elif pname:
            product = (
                ShopProduct.query.filter_by(shop_id=shop_id, is_active=True)
                .filter(db.func.lower(ShopProduct.product_name) == pname.lower())
                .first()
            )
        if not product:
            errors.append(f"Product not found: {pid or pname}")
            continue

        delta = item.get("quantity_delta")
        qty = item.get("quantity")
        price = item.get("selling_price")
        note = (item.get("note") or "POS billing sync").strip()
        ok, msg, _ = record_atomic_stock_change(
            product,
            actor_id=shop_id,
            change_type="pos_sync",
            quantity_delta=float(delta) if delta is not None else None,
            new_quantity=float(qty) if qty is not None else None,
            selling_price=float(price) if price is not None else None,
            source_type="pos_sync",
            note=note,
        )
        if ok:
            synced += 1
        else:
            errors.append(f"{product.product_name}: {msg}")

    return jsonify({"synced": synced, "errors": errors}), (200 if synced else 400)


@shop_bp.route("/products/<int:product_id>/remove", methods=["POST"])
@role_required("shop_owner")
def remove_product(product_id: int):
    product = ShopProduct.query.filter_by(id=product_id, shop_id=g.current_user.id).first_or_404()
    product.is_active = False
    db.session.commit()
    flash("Product listing removed.", "info")
    return redirect(url_for("shop.products"))


@shop_bp.route("/enquiries", methods=["GET", "POST"])
@role_required("shop_owner")
def enquiries():
    user = g.current_user
    if request.method == "POST":
        enq_id = request.form.get("enquiry_id", type=int)
        reply = (request.form.get("reply_message") or "").strip()
        new_status = (request.form.get("status") or "responded").strip()
        enq = Enquiry.query.filter_by(id=enq_id, target_user_id=user.id, target_role="shop_owner").first_or_404()

        if new_status == "closed":
            enq.status = "closed"
        elif len(reply) >= 3:
            enq.reply_message = reply
            enq.status = "responded"
            db.session.add(EnquiryMessage(enquiry_id=enq.id, author_id=user.id, body=reply, is_demo=enq.is_demo))
            sender_link = url_for("farmer.history") if (enq.sender and enq.sender.role == "farmer") else url_for("notifications.index")
            create_notification(
                user_id=enq.sender_id,
                category="enquiry",
                severity="info",
                title=f"Shop Reply from {user.full_name}",
                message=reply[:180],
                link_url=sender_link,
                source_label="Shop Enquiry",
                is_demo=enq.is_demo,
                dedupe_hours=0,
            )
        else:
            flash("Please enter a short reply.", "error")
            return redirect(url_for("shop.enquiries"))

        db.session.commit()
        flash(translate("flash.reply_sent"), "success")
        return redirect(url_for("shop.enquiries"))

    items = Enquiry.query.filter_by(target_user_id=user.id, target_role="shop_owner").order_by(Enquiry.created_at.desc()).all()
    return render_template("shop/enquiries.html", enquiries=items)
