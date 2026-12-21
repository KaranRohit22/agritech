"""Buyer routes: Dashboard, Offer Create/Edit/Renew/Withdraw (#28-#31), and Enquiry Management (#32)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from app.auth.decorators import role_required
from app.extensions import db
from app.i18n import translate
from app.models.marketplace import BuyerOffer, Enquiry, EnquiryMessage
from app.services.notifications import create_notification

buyer_bp = Blueprint("buyer", __name__, url_prefix="/buyer")


@buyer_bp.route("")
@buyer_bp.route("/")
def index():
    return redirect(url_for("buyer.dashboard"))


@buyer_bp.route("/dashboard")
@role_required("buyer")
def dashboard():
    user = g.current_user
    offers = BuyerOffer.query.filter_by(buyer_id=user.id).order_by(BuyerOffer.created_at.desc()).all()
    enquiries = Enquiry.query.filter_by(target_user_id=user.id, target_role="buyer").order_by(Enquiry.created_at.desc()).limit(10).all()
    return render_template("buyer/dashboard.html", user=user, offers=offers, enquiries=enquiries)


@buyer_bp.route("/offers", methods=["GET", "POST"])
@role_required("buyer")
def offers():
    user = g.current_user
    if request.method == "POST":
        crop_name = (request.form.get("crop_name") or "").strip()
        variety = (request.form.get("variety") or "").strip() or None
        quantity = request.form.get("quantity", type=float)
        quantity_unit = (request.form.get("quantity_unit") or "quintal").strip()
        price_per_unit = request.form.get("price_per_unit", type=float)
        price_unit = (request.form.get("price_unit") or "₹/quintal").strip()
        district = (request.form.get("district") or user.district or "").strip()
        city_village = (request.form.get("city_village") or user.city_village or "").strip() or None
        days_valid = request.form.get("valid_days", type=int) or 7
        notes = (request.form.get("notes") or "").strip() or None

        if not crop_name or not quantity or quantity <= 0 or not price_per_unit or price_per_unit <= 0 or not district:
            flash("Crop name, positive quantity, positive price, and district are required.", "error")
            return redirect(url_for("buyer.offers"))

        days_valid = max(1, min(days_valid, 90))
        valid_until = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=days_valid)

        db.session.add(
            BuyerOffer(
                buyer_id=user.id,
                crop_name=crop_name,
                variety=variety,
                quantity=quantity,
                quantity_unit=quantity_unit,
                price_per_unit=price_per_unit,
                price_unit=price_unit,
                district=district,
                city_village=city_village,
                valid_until=valid_until,
                notes=notes,
                status="active",
                verification_status="pending_verification",
                is_demo=bool(user.is_demo),
            )
        )
        db.session.commit()
        flash("Purchase offer submitted and marked Pending Verification for Admin approval.", "success")
        return redirect(url_for("buyer.offers"))

    all_offers = BuyerOffer.query.filter_by(buyer_id=user.id).order_by(BuyerOffer.created_at.desc()).all()
    return render_template("buyer/offers.html", user=user, offers=all_offers)


@buyer_bp.route("/offers/<int:offer_id>/update", methods=["POST"])
@role_required("buyer")
def update_offer(offer_id: int):
    offer = BuyerOffer.query.filter_by(id=offer_id, buyer_id=g.current_user.id).first_or_404()
    if offer.status == "withdrawn":
        flash("Withdrawn offers cannot be updated; create a new offer instead.", "error")
        return redirect(url_for("buyer.offers"))

    price_raw = (request.form.get("price_per_unit") or "").strip()
    qty_raw = (request.form.get("quantity") or "").strip()
    days_valid = request.form.get("valid_days", type=int) or 7

    new_price = None
    if price_raw:
        try:
            new_price = float(price_raw)
        except ValueError:
            new_price = -1.0
        if new_price <= 0:
            flash("Offer price must be a positive number.", "error")
            return redirect(url_for("buyer.offers"))

    new_qty = None
    if qty_raw:
        try:
            new_qty = float(qty_raw)
        except ValueError:
            new_qty = -1.0
        if new_qty <= 0:
            flash("Offer quantity must be a positive number.", "error")
            return redirect(url_for("buyer.offers"))

    if new_price is not None:
        offer.price_per_unit = new_price
    if new_qty is not None:
        offer.quantity = new_qty
    offer.valid_until = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=max(1, min(days_valid, 90)))
    offer.status = "active"
    offer.verification_status = "pending_verification"
    db.session.commit()
    flash("Offer updated and queued for Admin re-verification.", "info")
    return redirect(url_for("buyer.offers"))


@buyer_bp.route("/offers/<int:offer_id>/withdraw", methods=["POST"])
@role_required("buyer")
def withdraw_offer(offer_id: int):
    offer = BuyerOffer.query.filter_by(id=offer_id, buyer_id=g.current_user.id).first_or_404()
    offer.status = "withdrawn"
    db.session.commit()
    flash("Offer withdrawn from marketplace.", "info")
    return redirect(url_for("buyer.offers"))


@buyer_bp.route("/enquiries", methods=["GET", "POST"])
@role_required("buyer")
def enquiries():
    user = g.current_user
    if request.method == "POST":
        enq_id = request.form.get("enquiry_id", type=int)
        reply = (request.form.get("reply_message") or "").strip()
        new_status = (request.form.get("status") or "responded").strip()
        enq = Enquiry.query.filter_by(id=enq_id, target_user_id=user.id, target_role="buyer").first_or_404()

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
                title=f"Buyer Reply from {user.full_name}",
                message=reply[:180],
                link_url=sender_link,
                source_label="Buyer Enquiry",
                is_demo=enq.is_demo,
                dedupe_hours=0,
            )
        else:
            flash("Please enter a short reply.", "error")
            return redirect(url_for("buyer.enquiries"))

        db.session.commit()
        flash(translate("flash.reply_sent"), "success")
        return redirect(url_for("buyer.enquiries"))

    status_filter = (request.args.get("status") or "").strip()
    q = Enquiry.query.filter_by(target_user_id=user.id, target_role="buyer")
    if status_filter in {"open", "responded", "closed"}:
        q = q.filter_by(status=status_filter)
    items = q.order_by(Enquiry.created_at.desc()).all()
    return render_template("buyer/enquiries.html", enquiries=items, status_filter=status_filter)

