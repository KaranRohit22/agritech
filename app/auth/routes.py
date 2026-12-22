"""Authentication, registration, password reset, profile, farm management, and settings routes."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, current_app, flash, g, jsonify, redirect, render_template, request, session, url_for

from app.auth.decorators import login_required
from app.extensions import db, limiter
from app.i18n import translate
from app.models.user import BuyerProfile, Farm, FarmerProfile, ShopProfile, User
from app.services.security import (
    generate_reset_token,
    hash_password,
    is_safe_redirect_url,
    is_valid_email,
    is_valid_phone,
    log_audit,
    needs_rehash,
    normalize_email,
    normalize_phone,
    password_fingerprint,
    validate_password_strength,
    verify_password,
    verify_reset_token_payload,
)

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")

PUBLIC_ROLES = {"farmer", "buyer", "shop_owner"}

ROLE_DASHBOARD_ENDPOINT = {
    "farmer": "farmer.dashboard",
    "buyer": "buyer.dashboard",
    "shop_owner": "shop.dashboard",
    "admin": "admin.dashboard",
}


def dashboard_url_for(role: str) -> str:
    return url_for(ROLE_DASHBOARD_ENDPOINT.get(role, "public.home"))


def _find_user_by_identifier(identifier: str) -> User | None:
    cleaned = identifier.strip()
    if "@" in cleaned:
        return User.query.filter_by(email=cleaned.lower()).first()
    phone = normalize_phone(cleaned)
    return User.query.filter_by(phone=phone).first() if phone else None


@auth_bp.route("/register", methods=["GET", "POST"])
@limiter.limit("20 per hour")
def register():
    if g.current_user is not None:
        return redirect(dashboard_url_for(g.current_user.role))

    selected_role = (request.values.get("role") or "farmer").strip().lower()
    if selected_role not in PUBLIC_ROLES:
        selected_role = "farmer"

    if request.method == "GET":
        return render_template("auth/register.html", selected_role=selected_role)

    role = (request.form.get("role") or "").strip().lower()
    if role not in PUBLIC_ROLES:
        flash(translate("flash.invalid_role"), "error")
        return render_template("auth/register.html", selected_role="farmer"), 400

    full_name = (request.form.get("full_name") or "").strip()
    email = normalize_email(request.form.get("email"))
    phone = normalize_phone(request.form.get("phone"))
    password = request.form.get("password") or ""
    confirm_password = request.form.get("confirm_password") or ""
    district = (request.form.get("district") or "").strip()
    city_village = (request.form.get("city_village") or "").strip()
    preferred_language = (request.form.get("preferred_language") or session.get("lang") or "en").strip().lower()
    if preferred_language not in current_app.config["SUPPORTED_LANGUAGES"]:
        preferred_language = "en"

    errors: list[str] = []
    if len(full_name) < 2:
        errors.append("Full name must be at least 2 characters.")
    if not email and not phone:
        errors.append("Provide at least an email address or a mobile number.")
    if email and not is_valid_email(email):
        errors.append("Please enter a valid email address.")
    if phone and not is_valid_phone(phone):
        errors.append("Please enter a valid 10-15 digit mobile number.")
    if password != confirm_password:
        errors.append("Passwords do not match.")
    pw_err = validate_password_strength(password)
    if pw_err:
        errors.append(translate(pw_err))
    if not district:
        errors.append("District is required.")

    business_name = (request.form.get("business_name") or "").strip()
    shop_name = (request.form.get("shop_name") or "").strip()
    if role == "buyer" and len(business_name) < 2:
        errors.append("Business name is required for Buyer accounts.")
    if role == "shop_owner" and len(shop_name) < 2:
        errors.append("Shop name is required for Shop Owner accounts.")

    if not errors:
        if email and User.query.filter_by(email=email).first():
            errors.append("An account with this email is already registered.")
        if phone and User.query.filter_by(phone=phone).first():
            errors.append("An account with this mobile number is already registered.")

    if errors:
        for err in errors:
            flash(err, "error")
        return render_template("auth/register.html", selected_role=role), 400

    user = User(
        role=role,
        full_name=full_name,
        email=email,
        phone=phone,
        password_hash=hash_password(password),
        status="active",
        preferred_language=preferred_language,
        preferred_theme=session.get("theme", "light"),
        state=(request.form.get("state") or "Gujarat").strip(),
        district=district,
        city_village=city_village or None,
    )
    db.session.add(user)
    db.session.flush()

    if role == "farmer":
        primary_crop = (request.form.get("primary_crop") or "").strip() or None
        db.session.add(FarmerProfile(user_id=user.id, primary_crop=primary_crop))
        farm_name = (request.form.get("farm_name") or "").strip()
        if farm_name or primary_crop:
            db.session.add(
                Farm(
                    farmer_id=user.id,
                    farm_name=farm_name or f"{full_name}'s Farm",
                    primary_crops=primary_crop,
                    soil_type=(request.form.get("soil_type") or "").strip() or None,
                    district=district,
                    city_village=city_village or None,
                )
            )
    elif role == "buyer":
        db.session.add(
            BuyerProfile(
                user_id=user.id,
                business_name=business_name,
                contact_person=full_name,
                district=district,
                city_village=city_village or None,
                address=(request.form.get("address") or "").strip() or None,
                verification_status="pending_verification",
            )
        )
    elif role == "shop_owner":
        categories = request.form.getlist("categories") or ["seeds", "fertilizers", "crop_care"]
        db.session.add(
            ShopProfile(
                user_id=user.id,
                shop_name=shop_name,
                categories=",".join(categories),
                district=district,
                city_village=city_village or None,
                address=(request.form.get("address") or "").strip() or None,
                public_phone=phone,
                verification_status="pending_verification",
            )
        )

    log_audit(user.id, "user.registered", "user", user.id, {"role": role})
    db.session.commit()

    session.clear()
    session["user_id"] = user.id
    session["user_role"] = user.role
    session["lang"] = user.preferred_language
    session["theme"] = user.preferred_theme
    session.permanent = True

    if role in {"buyer", "shop_owner"}:
        flash(translate("auth.instant_activation_note"), "success")
    return redirect(dashboard_url_for(role))


@auth_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("30 per hour")
def login():
    if g.current_user is not None:
        return redirect(dashboard_url_for(g.current_user.role))

    if request.method == "GET":
        return render_template("auth/login.html")

    identifier = (request.form.get("identifier") or "").strip()
    password = request.form.get("password") or ""
    next_url = request.form.get("next") or request.args.get("next")

    if not identifier or not password:
        flash(translate("flash.invalid_credentials"), "error")
        return render_template("auth/login.html"), 400

    user = _find_user_by_identifier(identifier)
    if not user or not verify_password(user.password_hash, password):
        flash(translate("flash.invalid_credentials"), "error")
        return render_template("auth/login.html"), 401

    if user.status != "active":
        flash(translate("flash.account_suspended"), "error")
        return render_template("auth/login.html"), 403

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.last_login_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.session.commit()

    session.clear()
    session["user_id"] = user.id
    session["user_role"] = user.role
    session["lang"] = user.preferred_language
    session["theme"] = user.preferred_theme
    session.permanent = True

    if next_url and is_safe_redirect_url(next_url):
        return redirect(next_url)
    return redirect(dashboard_url_for(user.role))


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    lang = session.get("lang", "en")
    theme = session.get("theme", "light")
    session.clear()
    session["lang"] = lang
    session["theme"] = theme
    flash(translate("flash.logged_out"), "info")
    return redirect(url_for("public.home"))


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("10 per hour")
def forgot_password():
    if request.method == "GET":
        return render_template("auth/forgot_password.html")

    identifier = (request.form.get("identifier") or "").strip()
    user = _find_user_by_identifier(identifier) if identifier else None

    demo_reset_link = None
    if user and user.status == "active":
        token = generate_reset_token(user.id, user.password_hash)
        log_audit(user.id, "auth.password_reset_requested", "user", user.id, commit=True)
        if current_app.debug or current_app.testing:
            demo_reset_link = url_for("auth.reset_password", token=token, _external=False)

    flash("If a matching active account exists, password reset instructions have been prepared.", "info")
    return render_template("auth/forgot_password.html", dev_reset_link=demo_reset_link)


@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token: str):
    parsed = verify_reset_token_payload(token)
    user = db.session.get(User, parsed[0]) if parsed else None
    token_valid = bool(
        parsed
        and user
        and user.status == "active"
        and parsed[1] is not None
        and parsed[1] == password_fingerprint(user.password_hash)
    )
    if not token_valid:
        flash("This password reset link is invalid or has expired.", "error")
        return redirect(url_for("auth.forgot_password"))

    if request.method == "GET":
        return render_template("auth/reset_password.html", token=token)

    password = request.form.get("password") or ""
    confirm = request.form.get("confirm_password") or ""
    if password != confirm:
        flash("Passwords do not match.", "error")
        return render_template("auth/reset_password.html", token=token), 400

    pw_err = validate_password_strength(password)
    if pw_err:
        flash(translate(pw_err), "error")
        return render_template("auth/reset_password.html", token=token), 400

    user.password_hash = hash_password(password)
    log_audit(user.id, "auth.password_reset_completed", "user", user.id)
    db.session.commit()
    flash(translate("flash.pw_changed"), "success")
    return redirect(url_for("auth.login"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    user: User = g.current_user

    if request.method == "POST":
        action = request.form.get("action") or "update_profile"

        if action == "update_profile":
            full_name = (request.form.get("full_name") or "").strip()
            district = (request.form.get("district") or "").strip()
            city_village = (request.form.get("city_village") or "").strip()
            lang = (request.form.get("preferred_language") or user.preferred_language).strip().lower()
            theme = (request.form.get("preferred_theme") or user.preferred_theme).strip().lower()

            if len(full_name) < 2 or not district:
                flash("Full name and district are required.", "error")
                return redirect(url_for("auth.profile"))

            user.full_name = full_name
            user.district = district
            user.city_village = city_village or None
            user.notifications_enabled = request.form.get("notifications_enabled") == "1"
            if lang in current_app.config["SUPPORTED_LANGUAGES"]:
                user.preferred_language = lang
                session["lang"] = lang
            if theme in current_app.config["SUPPORTED_THEMES"]:
                user.preferred_theme = theme
                session["theme"] = theme

            if user.role == "farmer" and user.farmer_profile:
                user.farmer_profile.primary_crop = (request.form.get("primary_crop") or "").strip() or None
            elif user.role == "buyer" and user.buyer_profile:
                b_name = (request.form.get("business_name") or "").strip()
                if b_name:
                    user.buyer_profile.business_name = b_name
                user.buyer_profile.district = district
                user.buyer_profile.city_village = city_village or None
            elif user.role == "shop_owner" and user.shop_profile:
                s_name = (request.form.get("shop_name") or "").strip()
                if s_name:
                    user.shop_profile.shop_name = s_name
                user.shop_profile.district = district
                user.shop_profile.city_village = city_village or None
                user.shop_profile.address = (request.form.get("address") or "").strip() or None
                user.shop_profile.public_phone = (request.form.get("public_phone") or "").strip() or None
                lat_raw = (request.form.get("latitude") or "").strip()
                lon_raw = (request.form.get("longitude") or "").strip()
                if lat_raw and lon_raw:
                    try:
                        lat_v = float(lat_raw)
                        lon_v = float(lon_raw)
                        if -90.0 <= lat_v <= 90.0 and -180.0 <= lon_v <= 180.0:
                            user.shop_profile.latitude = round(lat_v, 6)
                            user.shop_profile.longitude = round(lon_v, 6)
                    except ValueError:
                        pass

            db.session.commit()
            flash(translate("flash.profile_updated"), "success")

        elif action == "change_password":
            current_pw = request.form.get("current_password") or ""
            new_pw = request.form.get("new_password") or ""
            confirm_pw = request.form.get("confirm_password") or ""
            if not verify_password(user.password_hash, current_pw):
                flash(translate("flash.invalid_credentials"), "error")
                return redirect(url_for("auth.profile"))
            if new_pw != confirm_pw or validate_password_strength(new_pw):
                flash(translate("flash.pw_short"), "error")
                return redirect(url_for("auth.profile"))
            user.password_hash = hash_password(new_pw)
            log_audit(user.id, "auth.password_changed", "user", user.id)
            db.session.commit()
            flash(translate("flash.pw_changed"), "success")

        elif action == "add_farm" and user.role == "farmer":
            farm_name = (request.form.get("farm_name") or "").strip()
            if not farm_name:
                flash("Farm name is required.", "error")
                return redirect(url_for("auth.profile"))
            area_raw = (request.form.get("area_acres") or "").strip()
            area_acres = None
            if area_raw:
                try:
                    area_acres = float(area_raw)
                except ValueError:
                    flash("Farm area must be a valid positive number.", "error")
                    return redirect(url_for("auth.profile"))
                if area_acres <= 0:
                    flash("Farm area must be greater than zero acres.", "error")
                    return redirect(url_for("auth.profile"))
            db.session.add(
                Farm(
                    farmer_id=user.id,
                    farm_name=farm_name,
                    area_acres=area_acres,
                    soil_type=(request.form.get("soil_type") or "").strip() or None,
                    irrigation_source=(request.form.get("irrigation_source") or "").strip() or None,
                    primary_crops=(request.form.get("primary_crops") or "").strip() or None,
                    district=(request.form.get("farm_district") or user.district),
                    city_village=(request.form.get("farm_city") or user.city_village),
                    is_demo=bool(user.is_demo),
                )
            )
            db.session.commit()
            flash(translate("flash.farm_added"), "success")

        elif action == "edit_farm" and user.role == "farmer":
            farm_id = request.form.get("farm_id", type=int)
            farm = Farm.query.filter_by(id=farm_id, farmer_id=user.id).first_or_404()
            new_farm_name = (request.form.get("farm_name") or "").strip()
            if new_farm_name:
                farm.farm_name = new_farm_name
            elif "farm_name" in request.form:
                flash("Farm name cannot be blank.", "error")
                return redirect(url_for("auth.profile"))
            farm.soil_type = (request.form.get("soil_type") or "").strip() or None
            farm.irrigation_source = (request.form.get("irrigation_source") or "").strip() or None
            farm.primary_crops = (request.form.get("primary_crops") or "").strip() or None
            db.session.commit()
            flash(translate("flash.farm_updated"), "success")

        elif action == "delete_farm" and user.role == "farmer":
            farm_id = request.form.get("farm_id", type=int)
            farm = Farm.query.filter_by(id=farm_id, farmer_id=user.id).first_or_404()
            db.session.delete(farm)
            db.session.commit()
            flash(translate("flash.farm_deleted"), "info")

        return redirect(url_for("auth.profile"))

    return render_template("auth/profile.html", user=user)


@auth_bp.route("/preferences", methods=["POST"])
def update_preferences():
    data = request.get_json(silent=True) or request.form
    lang = (data.get("lang") or "").strip().lower()
    theme = (data.get("theme") or "").strip().lower()

    if lang in current_app.config["SUPPORTED_LANGUAGES"]:
        session["lang"] = lang
        if g.current_user:
            g.current_user.preferred_language = lang
    if theme in current_app.config["SUPPORTED_THEMES"]:
        session["theme"] = theme
        if g.current_user:
            g.current_user.preferred_theme = theme

    if g.current_user:
        db.session.commit()

    if request.is_json:
        return jsonify({"lang": session.get("lang", "en"), "theme": session.get("theme", "light")})
    next_url = request.form.get("next") or request.referrer
    if next_url and is_safe_redirect_url(next_url):
        return redirect(next_url)
    return redirect(url_for("public.home"))

