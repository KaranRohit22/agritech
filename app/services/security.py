"""Security utilities: Argon2 password hashing, reset tokens, and audit logging."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any
from urllib.parse import urljoin, urlparse

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from flask import current_app, request, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.extensions import db
from app.models.system import AuditLog

_hasher = PasswordHasher()

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9]{10,15}$")


def hash_password(plain_password: str) -> str:
    """Hash a password using Argon2id."""
    return _hasher.hash(plain_password)


def verify_password(password_hash: str, plain_password: str) -> bool:
    """Verify a plain password against an Argon2 hash."""
    if not password_hash or not plain_password:
        return False
    try:
        return _hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """Return True if stored Argon2 hash parameters should be upgraded."""
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def normalize_email(email: str | None) -> str | None:
    if not email:
        return None
    cleaned = email.strip().lower()
    return cleaned or None


def normalize_phone(phone: str | None) -> str | None:
    if not phone:
        return None
    cleaned = re.sub(r"[\s\-()]", "", phone.strip())
    return cleaned or None


def is_valid_email(email: str) -> bool:
    return bool(EMAIL_RE.match(email))


def is_valid_phone(phone: str) -> bool:
    return bool(PHONE_RE.match(phone))


def validate_password_strength(password: str) -> str | None:
    if not password or len(password) < 8:
        return "flash.pw_short"
    if len(password) > 128:
        return "flash.pw_long"
    return None


def password_fingerprint(password_hash: str) -> str:
    """Short non-reversible hash fingerprint so reset tokens invalidate after password changes."""
    return hashlib.sha256((password_hash or "").encode("utf-8")).hexdigest()[:16]


def generate_reset_token(user_id: int, password_hash: str | None = None) -> str:
    serializer = URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="agritech-password-reset")
    if password_hash is None:
        from app.models.user import User

        user = db.session.get(User, user_id)
        password_hash = user.password_hash if user else ""
    payload: dict[str, Any] = {"uid": user_id, "fp": password_fingerprint(password_hash)}
    return serializer.dumps(payload)


def verify_reset_token_payload(token: str, max_age_seconds: int = 1800) -> tuple[int, str | None] | None:
    serializer = URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="agritech-password-reset")
    try:
        payload = serializer.loads(token, max_age=max_age_seconds)
        fp = payload.get("fp")
        return int(payload["uid"]), (str(fp) if fp is not None else None)
    except (BadSignature, SignatureExpired, KeyError, ValueError, TypeError):
        return None


def verify_reset_token(token: str, max_age_seconds: int = 1800) -> int | None:
    parsed = verify_reset_token_payload(token, max_age_seconds=max_age_seconds)
    return parsed[0] if parsed else None


def is_safe_redirect_url(target: str | None) -> bool:
    if not target:
        return False
    ref_url = urlparse(request.host_url)
    test_url = urlparse(urljoin(request.host_url, target))
    return test_url.scheme in ("http", "https") and ref_url.netloc == test_url.netloc


def safe_referrer_or(default_endpoint: str, **values: Any) -> str:
    """Return request.referrer only if it stays on-origin, else url_for(default_endpoint)."""
    ref = request.referrer
    if ref and is_safe_redirect_url(ref):
        return ref
    return url_for(default_endpoint, **values)


def log_audit(
    actor_id: int | None,
    action: str,
    target_type: str,
    target_id: Any = None,
    details: dict[str, Any] | None = None,
    commit: bool = False,
) -> AuditLog:
    """Create a structured AuditLog entry for security and admin actions."""
    ip_addr = request.remote_addr if request else None
    entry = AuditLog(
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        details_json=json.dumps(details, ensure_ascii=False) if details else None,
        ip_address=ip_addr,
    )
    db.session.add(entry)
    if commit:
        db.session.commit()
    return entry

