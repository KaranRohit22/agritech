"""Notification Centre routes covering all 6 confirmed categories (#40-#45)."""

from __future__ import annotations

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from app.auth.decorators import login_required
from app.extensions import db
from app.models.system import Notification
from app.services.notifications import NOTIFICATION_CATEGORIES
from app.services.security import safe_referrer_or

notifications_bp = Blueprint("notifications", __name__, url_prefix="/notifications")


@notifications_bp.route("/")
@login_required
def index():
    category = (request.args.get("category") or "").strip()
    page = max(1, request.args.get("page", 1, type=int))

    q = Notification.query.filter_by(user_id=g.current_user.id)
    if category in NOTIFICATION_CATEGORIES:
        q = q.filter_by(category=category)

    pagination = q.order_by(Notification.created_at.desc()).paginate(page=page, per_page=15, error_out=False)
    return render_template(
        "notifications/index.html",
        pagination=pagination,
        category=category,
        categories=NOTIFICATION_CATEGORIES,
    )


@notifications_bp.route("/<int:notif_id>/read", methods=["POST"])
@login_required
def mark_read(notif_id: int):
    notif = Notification.query.filter_by(id=notif_id, user_id=g.current_user.id).first_or_404()
    notif.is_read = True
    db.session.commit()
    return redirect(safe_referrer_or("notifications.index"))


@notifications_bp.route("/read-all", methods=["POST"])
@login_required
def mark_all_read():
    Notification.query.filter_by(user_id=g.current_user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    flash("All notifications marked as read.", "info")
    return redirect(url_for("notifications.index"))

