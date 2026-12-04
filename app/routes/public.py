"""Public discovery routes: Home, Market (+ Price History), Agri Shops, and Enquiries."""

from __future__ import annotations

import math
from datetime import datetime, timezone

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, url_for

from app.adapters.mandi_adapter import get_mandi_price_history, get_mandi_prices, sync_mandi_prices_if_configured
from app.auth.decorators import login_required
from app.extensions import db
from app.i18n import translate
from app.models.marketplace import BuyerOffer, Enquiry, EnquiryMessage, ShopProduct
from app.models.system import ContentReport
from app.models.user import BuyerProfile, ShopProfile, User
from app.services.notifications import create_notification
from app.services.security import safe_referrer_or

public_bp = Blueprint("public", __name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(d_lon / 2) ** 2
    )
    return round(2 * r * math.asin(math.sqrt(a)), 1)


@public_bp.route("/")
def home():
    """Homepage with verified Market & Shop preview data."""
    now = _utcnow()
    mandi_preview = get_mandi_prices(include_demo=False)[:4]
    offer_preview = (
        db.session.query(BuyerOffer, BuyerProfile)
        .join(User, BuyerOffer.buyer_id == User.id)
        .join(BuyerProfile, BuyerProfile.user_id == User.id)
        .filter(
            BuyerOffer.is_demo.is_(False),
            BuyerOffer.status == "active",
            BuyerOffer.verification_status == "approved",
            BuyerProfile.verification_status == "approved",
            BuyerOffer.valid_until >= now,
            User.status == "active",
        )
        .order_by(BuyerOffer.updated_at.desc())
        .limit(3)
        .all()
    )
    shop_preview = (
        db.session.query(ShopProduct, ShopProfile)
        .join(User, ShopProduct.shop_id == User.id)
        .join(ShopProfile, ShopProfile.user_id == User.id)
        .filter(
            ShopProduct.is_demo.is_(False),
            ShopProduct.is_active.is_(True),
            ShopProduct.verification_status == "approved",
            ShopProfile.verification_status == "approved",
            User.status == "active",
        )
        .order_by(ShopProduct.last_updated_at.desc())
        .limit(3)
        .all()
    )
    return render_template(
        "public/home.html",
        mandi_preview=mandi_preview,
        offer_preview=offer_preview,
        shop_preview=shop_preview,
    )


@public_bp.route("/market")
def market():
    """Government mandi prices, price history, and approved local buyer purchase offers."""
    district = (request.args.get("district") or "").strip()
    commodity = (request.args.get("commodity") or "").strip()
    q_text = (request.args.get("q") or "").strip()
    page = max(1, request.args.get("page", 1, type=int))

    now = _utcnow()
    expired_rows = BuyerOffer.query.filter(
        BuyerOffer.status == "active",
        BuyerOffer.valid_until < now,
    ).all()
    if expired_rows:
        for row in expired_rows:
            row.status = "expired"
        db.session.commit()

    sync_mandi_prices_if_configured(
        current_app.config.get("MANDI_API_KEY", ""),
        ttl_minutes=current_app.config.get("MANDI_CACHE_TTL_MINUTES", 360),
    )

    mandi_prices = get_mandi_prices(
        district=district or None,
        commodity=commodity or q_text or None,
        include_demo=False,
    )
    price_history = get_mandi_price_history(
        commodity=commodity or q_text or None,
        district=district or None,
        include_demo=False,
    )

    offer_q = (
        db.session.query(BuyerOffer, User, BuyerProfile)
        .join(User, BuyerOffer.buyer_id == User.id)
        .join(BuyerProfile, BuyerProfile.user_id == User.id)
        .filter(
            BuyerOffer.is_demo.is_(False),
            BuyerOffer.status == "active",
            BuyerOffer.verification_status == "approved",
            BuyerProfile.verification_status == "approved",
            BuyerOffer.valid_until >= now,
            User.status == "active",
        )
    )
    if district:
        offer_q = offer_q.filter(BuyerOffer.district.ilike(f"%{district}%"))
    if commodity:
        offer_q = offer_q.filter(BuyerOffer.crop_name.ilike(f"%{commodity}%"))
    if q_text:
        offer_q = offer_q.filter(
            db.or_(
                BuyerOffer.crop_name.ilike(f"%{q_text}%"),
                BuyerProfile.business_name.ilike(f"%{q_text}%"),
                BuyerOffer.district.ilike(f"%{q_text}%"),
            )
        )

    per_page = current_app.config.get("DEFAULT_PAGE_SIZE", 10)
    total_offers = offer_q.count()
    total_pages = max(1, math.ceil(total_offers / per_page))
    page = min(page, total_pages)
    buyer_offers = (
        offer_q.order_by(BuyerOffer.updated_at.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )

    return render_template(
        "public/market.html",
        mandi_prices=mandi_prices,
        price_history=price_history,
        buyer_offers=buyer_offers,
        district=district,
        commodity=commodity,
        q_text=q_text,
        page=page,
        total_pages=total_pages,
    )


@public_bp.route("/shops")
def shops():
    """Discover nearby agricultural shops and approved product listings with search & pagination."""
    district = (request.args.get("district") or "").strip()
    category = (request.args.get("category") or "").strip()
    q_text = (request.args.get("q") or "").strip()
    page = max(1, request.args.get("page", 1, type=int))
    lat_raw = request.args.get("lat")
    lon_raw = request.args.get("lon")
    user_lat = user_lon = None
    try:
        if lat_raw and lon_raw:
            user_lat = float(lat_raw)
            user_lon = float(lon_raw)
    except ValueError:
        user_lat = user_lon = None

    q = (
        db.session.query(ShopProduct, User, ShopProfile)
        .join(User, ShopProduct.shop_id == User.id)
        .join(ShopProfile, ShopProfile.user_id == User.id)
        .filter(
            ShopProduct.is_demo.is_(False),
            ShopProduct.is_active.is_(True),
            ShopProduct.verification_status == "approved",
            ShopProfile.verification_status == "approved",
            User.status == "active",
        )
    )
    if district:
        q = q.filter(ShopProfile.district.ilike(f"%{district}%"))
    if category in {"seeds", "fertilizers", "crop_care"}:
        q = q.filter(ShopProduct.category == category)
    if q_text:
        q = q.filter(
            db.or_(
                ShopProduct.product_name.ilike(f"%{q_text}%"),
                ShopProduct.brand.ilike(f"%{q_text}%"),
                ShopProfile.shop_name.ilike(f"%{q_text}%"),
            )
        )

    rows = q.order_by(ShopProduct.last_updated_at.desc()).all()
    enriched = []
    for product, owner, profile in rows:
        dist_km = None
        if user_lat is not None and user_lon is not None and profile.latitude is not None and profile.longitude is not None:
            dist_km = _haversine_km(user_lat, user_lon, profile.latitude, profile.longitude)
        enriched.append((product, owner, profile, dist_km))

    if user_lat is not None and user_lon is not None:
        enriched.sort(key=lambda item: item[3] if item[3] is not None else 99999.0)

    per_page = 9
    total_pages = max(1, math.ceil(len(enriched) / per_page))
    page = min(page, total_pages)
    paged_listings = enriched[(page - 1) * per_page : page * per_page]

    return render_template(
        "public/shops.html",
        listings=paged_listings,
        district=district,
        category=category,
        q_text=q_text,
        page=page,
        total_pages=total_pages,
        has_gps=user_lat is not None,
    )


@public_bp.route("/enquiries", methods=["POST"])
@login_required
def send_enquiry():
    """Send privacy-preserving enquiry and notify target Buyer/Shop Owner (#20, #43)."""
    target_user_id = request.form.get("target_user_id", type=int)
    target_role = (request.form.get("target_role") or "").strip()
    offer_id = request.form.get("offer_id", type=int)
    product_id = request.form.get("product_id", type=int)
    message = (request.form.get("message") or "").strip()
    contact_pref = (request.form.get("contact_preference") or "").strip()

    if not target_user_id or target_role not in {"buyer", "shop_owner"} or len(message) < 5:
        flash("Please enter a valid enquiry message (at least 5 characters).", "error")
        return redirect(safe_referrer_or("public.market"))

    if target_user_id == g.current_user.id:
        flash("You cannot send an enquiry to your own account.", "error")
        return redirect(safe_referrer_or("public.market"))

    target_user = db.session.get(User, target_user_id)
    if not target_user or target_user.role != target_role or target_user.status != "active":
        flash("Target account not found.", "error")
        return redirect(safe_referrer_or("public.market"))

    if offer_id is not None:
        offer_ok = BuyerOffer.query.filter_by(id=offer_id, buyer_id=target_user.id).first()
        if not offer_ok:
            flash("Referenced buyer offer was not found.", "error")
            return redirect(safe_referrer_or("public.market"))
    if product_id is not None:
        prod_ok = ShopProduct.query.filter_by(id=product_id, shop_id=target_user.id).first()
        if not prod_ok:
            flash("Referenced shop product was not found.", "error")
            return redirect(safe_referrer_or("public.shops"))

    enq = Enquiry(
        sender_id=g.current_user.id,
        target_user_id=target_user.id,
        target_role=target_role,
        offer_id=offer_id,
        product_id=product_id,
        message=message,
        contact_preference=contact_pref or "Reply via AgriTech dashboard",
        is_demo=False,
    )
    db.session.add(enq)
    db.session.flush()
    db.session.add(
        EnquiryMessage(
            enquiry_id=enq.id,
            author_id=g.current_user.id,
            body=message,
            is_demo=False,
        )
    )
    create_notification(
        user_id=target_user.id,
        category="enquiry",
        severity="info",
        title=f"New Farmer Enquiry from {g.current_user.full_name}",
        message=message[:180],
        link_url=url_for("buyer.enquiries" if target_role == "buyer" else "shop.enquiries"),
        source_label="Enquiry System",
        is_demo=False,
        dedupe_hours=0,
    )
    db.session.commit()
    flash(translate("flash.enquiry_sent"), "success")
    return redirect(safe_referrer_or("public.market"))


@public_bp.route("/report", methods=["POST"])
@login_required
def report_listing():
    target_type = (request.form.get("target_type") or "").strip()
    target_id = request.form.get("target_id", type=int)
    reason = (request.form.get("reason") or "").strip()
    if target_type not in {"buyer_offer", "shop_product"} or not target_id or len(reason) < 5:
        flash("Provide a valid reason to report this listing.", "error")
        return redirect(safe_referrer_or("public.home"))

    listing = (
        db.session.get(BuyerOffer, target_id)
        if target_type == "buyer_offer"
        else db.session.get(ShopProduct, target_id)
    )
    if not listing:
        flash("Reported listing was not found.", "error")
        return redirect(safe_referrer_or("public.home"))

    db.session.add(
        ContentReport(
            reporter_id=g.current_user.id,
            target_type=target_type,
            target_id=target_id,
            reason=reason[:250],
        )
    )
    db.session.commit()
    flash(translate("flash.report_submitted"), "info")
    return redirect(safe_referrer_or("public.home"))
