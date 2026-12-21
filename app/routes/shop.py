"""Shop Owner routes: Dashboard, Agricultural Input Catalog (#26-#27), and Enquiries."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from app.auth.decorators import role_required
from app.extensions import db
from app.i18n import translate
from app.models.marketplace import Enquiry, EnquiryMessage, ShopProduct
from app.services.notifications import create_notification

shop_bp = Blueprint("shop", __name__, url_prefix="/shop")


@shop_bp.route("")
@shop_bp.route("/")
def index():
    return redirect(url_for("shop.dashboard"))


@shop_bp.route("/dashboard")
@role_required("shop_owner")
def dashboard():
    user = g.current_user
    products = ShopProduct.query.filter_by(shop_id=user.id, is_active=True).order_by(ShopProduct.last_updated_at.desc()).all()
    enquiries = Enquiry.query.filter_by(target_user_id=user.id, target_role="shop_owner").order_by(Enquiry.created_at.desc()).limit(10).all()
    return render_template("shop/dashboard.html", user=user, products=products, enquiries=enquiries)


@shop_bp.route("/products", methods=["GET", "POST"])
@role_required("shop_owner")
def products():
    user = g.current_user
    if request.method == "POST":
        category = (request.form.get("category") or "").strip()
        product_name = (request.form.get("product_name") or "").strip()
        brand = (request.form.get("brand") or "").strip() or None
        crop_use_notes = (request.form.get("crop_use_notes") or "").strip() or None
        pack_size = (request.form.get("pack_size") or "").strip()
        unit = (request.form.get("unit") or "pack").strip()
        price = request.form.get("price", type=float)
        availability = (request.form.get("availability_status") or "in_stock").strip()

        if category not in {"seeds", "fertilizers", "crop_care"} or not product_name or not pack_size or not price or price <= 0:
            flash("Valid category, product name, pack size, and positive price are required.", "error")
            return redirect(url_for("shop.products"))
        if availability not in {"in_stock", "limited", "out_of_stock"}:
            availability = "in_stock"

        db.session.add(
            ShopProduct(
                shop_id=user.id,
                category=category,
                product_name=product_name,
                brand=brand,
                crop_use_notes=crop_use_notes,
                pack_size=pack_size,
                unit=unit,
                price=price,
                currency="INR",
                availability_status=availability,
                verification_status="pending_verification",
                is_active=True,
                is_demo=bool(user.is_demo),
            )
        )
        db.session.commit()
        flash("Product listing saved and marked Pending Verification until Admin review.", "success")
        return redirect(url_for("shop.products"))

    all_products = ShopProduct.query.filter_by(shop_id=user.id, is_active=True).order_by(ShopProduct.last_updated_at.desc()).all()
    return render_template("shop/products.html", user=user, products=all_products)


@shop_bp.route("/products/<int:product_id>/stock", methods=["POST"])
@role_required("shop_owner")
def update_stock(product_id: int):
    product = ShopProduct.query.filter_by(id=product_id, shop_id=g.current_user.id, is_active=True).first_or_404()
    old_status = product.availability_status
    availability = (request.form.get("availability_status") or product.availability_status).strip()
    if availability in {"in_stock", "limited", "out_of_stock"}:
        product.availability_status = availability

    price_raw = (request.form.get("price") or "").strip()
    if price_raw:
        try:
            new_price = float(price_raw)
        except ValueError:
            new_price = -1.0
        if new_price <= 0:
            flash("Product price must be a positive number.", "error")
            return redirect(url_for("shop.products"))
        if new_price != product.price:
            product.price = new_price
            product.verification_status = "pending_verification"
    product.last_updated_at = datetime.now(timezone.utc).replace(tzinfo=None)

    # Notify farmers who enquired about this product if stock returns to in_stock (#44)
    if old_status != "in_stock" and product.availability_status == "in_stock":
        enq_senders = {
            row.sender_id
            for row in Enquiry.query.filter_by(product_id=product.id).all()
        }
        for farmer_id in enq_senders:
            create_notification(
                user_id=farmer_id,
                category="shop_availability",
                severity="info",
                title=f"Back In Stock: {product.product_name}",
                message=f"Updated to In Stock at ₹{product.price} ({product.pack_size}).",
                link_url=url_for("public.shops"),
                source_label="Shop Stock Update",
                is_demo=product.is_demo,
            )

    db.session.commit()
    flash("Product availability updated.", "success")
    return redirect(url_for("shop.products"))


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

