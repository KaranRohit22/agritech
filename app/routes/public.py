"""Public discovery routes: Home, Market (+ Price History), Agri Shops, and Enquiries."""

from __future__ import annotations

import math
from datetime import datetime, timezone

from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, url_for

from app.adapters.mandi_adapter import (
    get_mandi_detail,
    get_mandi_filter_options,
    get_mandi_price_history,
    get_mandi_prices,
    get_nearby_mandis,
    is_record_outdated,
    sync_mandi_prices_with_status,
)
from app.adapters.weather_adapter import resolve_district_coords
from app.auth.decorators import login_required
from app.extensions import db, limiter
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
    """Government mandi prices, nearby APMC mandis, price history, and approved buyer purchase offers."""
    state = (request.args.get("state") or "").strip()
    district = (request.args.get("district") or "").strip()
    mandi_query = (request.args.get("mandi") or "").strip()
    commodity = (request.args.get("commodity") or "").strip()
    q_text = (request.args.get("q") or "").strip()
    page = max(1, request.args.get("page", 1, type=int))
    force_refresh = request.args.get("refresh") == "1"

    lat = request.args.get("lat", type=float)
    lon = request.args.get("lon", type=float)
    has_gps = lat is not None and lon is not None and -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0
    user_lat = lat if has_gps else None
    user_lon = lon if has_gps else None
    location_source = "gps" if has_gps else None
    if not has_gps and district:
        d_coords = resolve_district_coords(district)
        if d_coords:
            user_lat, user_lon = d_coords
            location_source = "district"
    elif not has_gps and g.current_user:
        if g.current_user.latitude is not None and g.current_user.longitude is not None:
            user_lat, user_lon = g.current_user.latitude, g.current_user.longitude
            location_source = "profile"
        elif g.current_user.district:
            d_coords = resolve_district_coords(g.current_user.district)
            if d_coords:
                user_lat, user_lon = d_coords
                location_source = "profile_district"

    now = _utcnow()
    expired_rows = BuyerOffer.query.filter(
        BuyerOffer.status == "active",
        BuyerOffer.valid_until < now,
    ).all()
    if expired_rows:
        for row in expired_rows:
            row.status = "expired"
        db.session.commit()

    sync_status = sync_mandi_prices_with_status(
        api_key=current_app.config.get("MANDI_API_KEY", ""),
        state=state or "Gujarat",
        district=district or None,
        commodity=commodity or None,
        ttl_minutes=current_app.config.get("MANDI_CACHE_TTL_MINUTES", 360),
        force_refresh=force_refresh,
    )

    mandi_prices = get_mandi_prices(
        state=state or None,
        district=district or None,
        commodity=commodity or q_text or None,
        market_name=mandi_query or None,
        include_demo=False,
    )
    mandi_outdated_ids = {m.id for m in mandi_prices if is_record_outdated(m.price_date, m.fetched_at)}

    price_history = get_mandi_price_history(
        commodity=commodity or q_text or None,
        district=district or None,
        market_name=mandi_query or None,
        include_demo=False,
    )

    nearby_mandis = get_nearby_mandis(
        user_lat=user_lat,
        user_lon=user_lon,
        state=state or None,
        district=district or None,
        commodity=commodity or None,
        mandi_query=mandi_query or None,
        q_text=q_text or None,
        include_demo=False,
        max_results=12,
    )
    filter_options = get_mandi_filter_options()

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
        mandi_outdated_ids=mandi_outdated_ids,
        nearby_mandis=nearby_mandis,
        filter_options=filter_options,
        sync_status=sync_status,
        price_history=price_history,
        buyer_offers=buyer_offers,
        state=state,
        district=district,
        mandi_query=mandi_query,
        commodity=commodity,
        q_text=q_text,
        page=page,
        total_pages=total_pages,
        has_gps=has_gps,
        has_location=(user_lat is not None and user_lon is not None),
        location_source=location_source,
        lat=round(lat, 4) if has_gps else "",
        lon=round(lon, 4) if has_gps else "",
    )


@public_bp.route("/market/mandi/<slug>")
def mandi_detail(slug: str):
    """Individual verified APMC mandi details with distance, live/cached prices, and history chart."""
    lat = request.args.get("lat", type=float)
    lon = request.args.get("lon", type=float)
    has_gps = lat is not None and lon is not None and -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0
    user_lat = lat if has_gps else None
    user_lon = lon if has_gps else None
    if not has_gps and g.current_user:
        if g.current_user.latitude is not None and g.current_user.longitude is not None:
            user_lat, user_lon = g.current_user.latitude, g.current_user.longitude
        elif g.current_user.district:
            d_coords = resolve_district_coords(g.current_user.district)
            if d_coords:
                user_lat, user_lon = d_coords

    detail = get_mandi_detail(slug, user_lat=user_lat, user_lon=user_lon, include_demo=False)
    if detail is None:
        abort(404)

    sync_status = sync_mandi_prices_with_status(
        api_key=current_app.config.get("MANDI_API_KEY", ""),
        state=detail["state"],
        district=detail["district"],
        ttl_minutes=current_app.config.get("MANDI_CACHE_TTL_MINUTES", 360),
    )
    if sync_status.get("synced"):
        detail = get_mandi_detail(slug, user_lat=user_lat, user_lon=user_lon, include_demo=False) or detail

    return render_template("public/mandi_detail.html", mandi=detail, sync_status=sync_status)


@public_bp.route("/api/mandis/nearby")
@limiter.limit("30 per minute")
def nearby_mandis_api():
    """Public JSON endpoint for nearby APMC mandis and official AGMARKNET prices (no secrets exposed)."""
    state = (request.args.get("state") or "").strip() or None
    district = (request.args.get("district") or "").strip() or None
    commodity = (request.args.get("commodity") or "").strip() or None
    mandi_query = (request.args.get("mandi") or "").strip() or None
    q_text = (request.args.get("q") or "").strip() or None
    lat = request.args.get("lat", type=float)
    lon = request.args.get("lon", type=float)
    has_gps = lat is not None and lon is not None and -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0

    user_lat = lat if has_gps else None
    user_lon = lon if has_gps else None
    if not has_gps and district:
        d_coords = resolve_district_coords(district)
        if d_coords:
            user_lat, user_lon = d_coords

    sync_status = sync_mandi_prices_with_status(
        api_key=current_app.config.get("MANDI_API_KEY", ""),
        state=state or "Gujarat",
        district=district,
        commodity=commodity,
        ttl_minutes=current_app.config.get("MANDI_CACHE_TTL_MINUTES", 360),
        force_refresh=(request.args.get("refresh") == "1"),
    )
    mandis = get_nearby_mandis(
        user_lat=user_lat,
        user_lon=user_lon,
        state=state,
        district=district,
        commodity=commodity,
        mandi_query=mandi_query,
        q_text=q_text,
        include_demo=False,
        max_results=20,
    )
    return jsonify(
        {
            "mandis": mandis,
            "has_location": user_lat is not None and user_lon is not None,
            "sync_status": sync_status,
        }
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
