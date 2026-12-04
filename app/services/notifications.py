"""Event-backed Notification dispatcher (#40-#45) and Farming Activity logger (#48)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.extensions import db
from app.models.system import FarmingActivity, Notification
from app.models.user import User

NOTIFICATION_CATEGORIES = (
    "disease_risk",
    "weather_alert",
    "price_update",
    "enquiry",
    "shop_availability",
    "farming_recommendation",
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def create_notification(
    user_id: int,
    category: str,
    title: str,
    message: str,
    severity: str = "info",
    link_url: str | None = None,
    source_label: str | None = None,
    is_demo: bool = False,
    dedupe_hours: int = 6,
    commit: bool = False,
) -> Notification | None:
    """Create an event-backed notification if user allows notifications and no recent duplicate exists."""
    if category not in NOTIFICATION_CATEGORIES:
        return None
    user = db.session.get(User, user_id)
    if not user or not user.notifications_enabled:
        return None

    if dedupe_hours > 0:
        cutoff = _utcnow() - timedelta(hours=dedupe_hours)
        existing = Notification.query.filter(
            Notification.user_id == user_id,
            Notification.category == category,
            Notification.title == title,
            Notification.created_at >= cutoff,
        ).first()
        if existing:
            return existing

    notif = Notification(
        user_id=user_id,
        category=category,
        severity=severity,
        title=title[:180],
        message=message,
        link_url=link_url,
        source_label=source_label,
        is_demo=bool(is_demo or user.is_demo),
    )
    db.session.add(notif)
    if commit:
        db.session.commit()
    return notif


def log_farming_activity(
    user_id: int,
    activity_type: str,
    title: str,
    details: str | None = None,
    farm_id: int | None = None,
    is_demo: bool = False,
    commit: bool = False,
) -> FarmingActivity:
    """Append an entry to the farmer's chronological activity journal."""
    entry = FarmingActivity(
        user_id=user_id,
        farm_id=farm_id,
        activity_type=activity_type,
        title=title[:180],
        details=details,
        is_demo=is_demo,
    )
    db.session.add(entry)
    if commit:
        db.session.commit()
    return entry

