"""Admin routes: Governance, Verification Queues, User Management, Reports, KB & Platform Control (#33-#39)."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from app.auth.decorators import role_required
from app.extensions import db
from app.models.agriculture import DiseaseAnalysis, DiseaseKnowledge, KnowledgeArticle
from app.models.marketplace import BuyerOffer, ShopProduct
from app.models.system import AuditLog, ContentReport
from app.models.user import BuyerProfile, FarmCrop, ShopProfile, User
from app.services.notifications import create_notification
from app.services.security import log_audit

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@admin_bp.route("")
@admin_bp.route("/")
def index():
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/login")
def admin_login():
    if getattr(g, "current_user", None) and g.current_user.role == "admin":
        return redirect(url_for("admin.dashboard"))
    return redirect(url_for("auth.login", next=url_for("admin.dashboard")))


@admin_bp.route("/dashboard")
@role_required("admin")
def dashboard():
    q_user = (request.args.get("q") or "").strip()
    role_filter = (request.args.get("role") or "").strip()
    page = max(1, request.args.get("page", 1, type=int))

    pending_offers = BuyerOffer.query.filter_by(verification_status="pending_verification").order_by(BuyerOffer.created_at.desc()).all()
    pending_products = ShopProduct.query.filter_by(verification_status="pending_verification", is_active=True).order_by(ShopProduct.created_at.desc()).all()
    pending_buyers = BuyerProfile.query.filter_by(verification_status="pending_verification").all()
    pending_shops = ShopProfile.query.filter_by(verification_status="pending_verification").all()

    user_q = User.query
    if q_user:
        user_q = user_q.filter(db.or_(User.full_name.ilike(f"%{q_user}%"), User.email.ilike(f"%{q_user}%"), User.district.ilike(f"%{q_user}%")))
    if role_filter in {"farmer", "buyer", "shop_owner", "admin"}:
        user_q = user_q.filter_by(role=role_filter)
    users_page = user_q.order_by(User.created_at.desc()).paginate(page=page, per_page=15, error_out=False)

    reports = ContentReport.query.filter_by(status="open").order_by(ContentReport.created_at.desc()).all()
    kb_items = DiseaseKnowledge.query.order_by(DiseaseKnowledge.class_key.asc()).all()
    articles = KnowledgeArticle.query.order_by(KnowledgeArticle.created_at.desc()).all()
    audit_logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(25).all()

    stats = {
        "total_users": User.query.count(),
        "total_scans": DiseaseAnalysis.query.count(),
        "pending_approvals": len(pending_offers) + len(pending_products) + len(pending_buyers) + len(pending_shops),
        "open_reports": len(reports),
    }

    return render_template(
        "admin/dashboard.html",
        stats=stats,
        pending_offers=pending_offers,
        pending_products=pending_products,
        pending_buyers=pending_buyers,
        pending_shops=pending_shops,
        users_page=users_page,
        q_user=q_user,
        role_filter=role_filter,
        reports=reports,
        kb_items=kb_items,
        articles=articles,
        audit_logs=audit_logs,
    )


@admin_bp.route("/verify/offer/<int:offer_id>/<decision>", methods=["POST"])
@role_required("admin")
def review_offer(offer_id: int, decision: str):
    if decision not in {"approved", "rejected"}:
        flash("Invalid review decision.", "error")
        return redirect(url_for("admin.dashboard"))
    offer = db.session.get(BuyerOffer, offer_id)
    if not offer:
        flash("Offer not found.", "error")
        return redirect(url_for("admin.dashboard"))

    offer.verification_status = decision
    offer.reviewed_by = g.current_user.id
    offer.reviewed_at = _utcnow()
    offer.rejection_reason = (request.form.get("reason") or "").strip() or None if decision == "rejected" else None
    log_audit(g.current_user.id, f"offer.{decision}", "buyer_offer", offer.id, {"crop": offer.crop_name})

    create_notification(
        user_id=offer.buyer_id,
        category="price_update",
        severity="info" if decision == "approved" else "warning",
        title=f"Purchase Offer {decision.title()}: {offer.crop_name}",
        message=f"Offer #{offer.id} has been {decision} by Admin.",
        link_url=url_for("buyer.offers"),
        source_label="Admin Verification",
        is_demo=offer.is_demo,
        dedupe_hours=0,
    )

    # Notify matching farmers in the same district or growing the same crop (#42)
    if decision == "approved":
        matching_farmers = (
            User.query.filter_by(role="farmer", status="active", is_demo=offer.is_demo)
            .filter(User.district.ilike(f"%{offer.district}%"))
            .all()
        )
        crop_farmers = {
            fc.farmer_id
            for fc in FarmCrop.query.filter(
                FarmCrop.crop_name.ilike(f"%{offer.crop_name}%"),
                FarmCrop.status == "active",
                FarmCrop.is_demo == offer.is_demo,
            ).all()
        }
        target_ids = {u.id for u in matching_farmers} | crop_farmers
        for fid in target_ids:
            create_notification(
                user_id=fid,
                category="price_update",
                severity="info",
                title=f"New Buyer Offer: {offer.crop_name} at {offer.price_per_unit} {offer.price_unit}",
                message=f"Verified offer in {offer.district} valid until {offer.valid_until.strftime('%Y-%m-%d')}.",
                link_url=url_for("public.market"),
                source_label="Buyer Offer Verification",
                is_demo=offer.is_demo,
            )

    db.session.commit()
    flash(f"Buyer offer #{offer.id} marked {decision}.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/verify/product/<int:product_id>/<decision>", methods=["POST"])
@role_required("admin")
def review_product(product_id: int, decision: str):
    if decision not in {"approved", "rejected"}:
        flash("Invalid review decision.", "error")
        return redirect(url_for("admin.dashboard"))
    product = db.session.get(ShopProduct, product_id)
    if not product:
        flash("Product not found.", "error")
        return redirect(url_for("admin.dashboard"))

    product.verification_status = decision
    product.reviewed_by = g.current_user.id
    product.reviewed_at = _utcnow()
    product.rejection_reason = (request.form.get("reason") or "").strip() or None if decision == "rejected" else None
    log_audit(g.current_user.id, f"product.{decision}", "shop_product", product.id, {"name": product.product_name})

    create_notification(
        user_id=product.shop_id,
        category="shop_availability",
        severity="info" if decision == "approved" else "warning",
        title=f"Product {decision.title()}: {product.product_name}",
        message=f"Listing #{product.id} has been {decision} by Admin.",
        link_url=url_for("shop.products"),
        source_label="Admin Verification",
        is_demo=product.is_demo,
        dedupe_hours=0,
    )

    db.session.commit()
    flash(f"Shop product #{product.id} marked {decision}.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/verify/profile/<kind>/<int:profile_id>/<decision>", methods=["POST"])
@role_required("admin")
def review_profile(kind: str, profile_id: int, decision: str):
    if kind not in {"buyer", "shop"} or decision not in {"approved", "rejected"}:
        flash("Invalid verification request.", "error")
        return redirect(url_for("admin.dashboard"))
    model = BuyerProfile if kind == "buyer" else ShopProfile
    profile = db.session.get(model, profile_id)
    if not profile:
        flash("Profile not found.", "error")
        return redirect(url_for("admin.dashboard"))

    profile.verification_status = decision
    profile.verified_by = g.current_user.id
    profile.verified_at = _utcnow()
    log_audit(g.current_user.id, f"{kind}_profile.{decision}", f"{kind}_profile", profile.id)
    db.session.commit()
    flash(f"{kind.title()} profile #{profile.id} marked {decision}.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/users/<int:user_id>/status", methods=["POST"])
@role_required("admin")
def set_user_status(user_id: int):
    new_status = (request.form.get("status") or "").strip()
    if new_status not in {"active", "suspended", "deactivated"}:
        flash("Invalid user status.", "error")
        return redirect(url_for("admin.dashboard"))
    target = db.session.get(User, user_id)
    if not target:
        flash("User not found.", "error")
        return redirect(url_for("admin.dashboard"))
    if target.id == g.current_user.id and new_status != "active":
        flash("You cannot suspend your own active admin account.", "error")
        return redirect(url_for("admin.dashboard"))

    old_status = target.status
    target.status = new_status
    log_audit(g.current_user.id, "user.status_changed", "user", target.id, {"from": old_status, "to": new_status})
    db.session.commit()
    flash(f"User #{target.id} status changed to {new_status}.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/reports/<int:report_id>/resolve", methods=["POST"])
@role_required("admin")
def resolve_report(report_id: int):
    report = db.session.get(ContentReport, report_id)
    if not report:
        flash("Report not found.", "error")
        return redirect(url_for("admin.dashboard"))
    action = (request.form.get("status") or "resolved").strip()
    if action not in {"resolved", "dismissed"}:
        action = "resolved"
    report.status = action
    report.resolved_by = g.current_user.id
    report.resolution_note = (request.form.get("note") or "").strip() or None
    log_audit(g.current_user.id, f"report.{action}", "content_report", report.id)
    db.session.commit()
    flash(f"Report #{report.id} marked {action}.", "info")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/kb", methods=["POST"])
@role_required("admin")
def add_kb_entry():
    class_key = (request.form.get("class_key") or "").strip().lower().replace(" ", "_")
    crop_name = (request.form.get("crop_name") or "").strip()
    disease_name_en = (request.form.get("disease_name_en") or "").strip()
    summary_en = (request.form.get("summary_en") or "").strip()
    symptoms_en = (request.form.get("symptoms_en") or "").strip()
    immediate_steps_en = (request.form.get("immediate_steps_en") or "").strip()
    prevention_en = (request.form.get("prevention_en") or "").strip()
    source_reference = (request.form.get("source_reference") or "").strip()

    if not all([class_key, crop_name, disease_name_en, summary_en, symptoms_en, immediate_steps_en, prevention_en, source_reference]):
        flash("All required English KB fields and source reference must be filled.", "error")
        return redirect(url_for("admin.dashboard"))

    if DiseaseKnowledge.query.filter_by(class_key=class_key).first():
        flash("A knowledge base entry for this class_key already exists.", "error")
        return redirect(url_for("admin.dashboard"))

    entry = DiseaseKnowledge(
        class_key=class_key,
        crop_name=crop_name,
        disease_name_en=disease_name_en,
        summary_en=summary_en,
        symptoms_en=symptoms_en,
        immediate_steps_en=immediate_steps_en,
        prevention_en=prevention_en,
        verified_treatment_en=(request.form.get("verified_treatment_en") or "").strip() or None,
        safety_warnings_en=(request.form.get("safety_warnings_en") or "").strip() or None,
        severity_guidance=(request.form.get("severity_guidance") or "moderate").strip(),
        source_reference=source_reference,
    )
    db.session.add(entry)
    log_audit(g.current_user.id, "kb.created", "disease_kb", class_key)
    db.session.commit()
    flash(f"Knowledge entry '{class_key}' saved.", "success")
    return redirect(url_for("admin.dashboard"))

