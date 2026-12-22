"""Authentication loading and backend Role-Based Access Control (RBAC) decorators."""

from __future__ import annotations

from functools import wraps

from flask import abort, flash, g, jsonify, redirect, request, session, url_for

from app.extensions import db
from app.i18n import translate
from app.models.user import User


def load_current_user() -> User | None:
    """Load the active authenticated user into flask.g for the current request."""
    user_id = session.get("user_id")
    if not user_id:
        g.current_user = None
        return None
    user = db.session.get(User, user_id)
    if not user or user.status != "active":
        session.pop("user_id", None)
        session.pop("user_role", None)
        g.current_user = None
        return None
    g.current_user = user
    return user


def _wants_json() -> bool:
    return request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json"


def login_required(fn):
    """Require an active authenticated user."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        if getattr(g, "current_user", None) is None:
            if _wants_json():
                return jsonify({"error": "Authentication required"}), 401
            flash(translate("flash.login_required"), "warning")
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return fn(*args, **kwargs)

    return wrapper


def role_required(*allowed_roles: str):
    """Require an authenticated user whose role is in allowed_roles."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = getattr(g, "current_user", None)
            if user is None:
                if _wants_json():
                    return jsonify({"error": "Authentication required"}), 401
                flash(translate("flash.login_required"), "warning")
                return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
            if user.role not in allowed_roles:
                if _wants_json():
                    return jsonify({"error": "Forbidden: insufficient role permissions"}), 403
                abort(403)
            return fn(*args, **kwargs)

        return wrapper

    return decorator

