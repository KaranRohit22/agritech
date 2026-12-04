"""Government Mandi price adapter & Market Price History tracker (#17, #21)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import requests

from app.extensions import db
from app.models.agriculture import MandiPriceCache, MandiPriceHistory


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def sync_mandi_prices_if_configured(api_key: str, state: str = "Gujarat", ttl_minutes: int = 360) -> bool:
    """Fetch AGMARKNET records from data.gov.in and archive snapshots into MandiPriceHistory."""
    if not api_key:
        return False

    latest = (
        MandiPriceCache.query.filter_by(is_demo=False)
        .order_by(MandiPriceCache.fetched_at.desc())
        .first()
    )
    now = _utcnow()
    if latest and latest.fetched_at > now - timedelta(minutes=ttl_minutes):
        return True

    try:
        resp = requests.get(
            "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070",
            params={"api-key": api_key, "format": "json", "limit": 50, "filters[state]": state},
            timeout=6,
        )
        resp.raise_for_status()
        records = resp.json().get("records", [])
        if not records:
            return False

        for rec in records:
            try:
                modal = float(rec.get("modal_price") or 0)
                if modal <= 0:
                    continue
                min_p = float(rec["min_price"]) if rec.get("min_price") else None
                max_p = float(rec["max_price"]) if rec.get("max_price") else None
            except (TypeError, ValueError):
                continue

            commodity = str(rec.get("commodity") or "Unknown").strip()
            market_name = str(rec.get("market") or "Mandi").strip()
            district = str(rec.get("district") or state).strip()
            p_date = str(rec.get("arrival_date") or now.strftime("%Y-%m-%d"))

            db.session.add(
                MandiPriceCache(
                    commodity=commodity,
                    variety=str(rec.get("variety") or "").strip() or None,
                    market_name=market_name,
                    district=district,
                    state=str(rec.get("state") or state).strip(),
                    min_price=min_p,
                    max_price=max_p,
                    modal_price=modal,
                    unit="₹/quintal",
                    price_date=p_date,
                    source="AGMARKNET (data.gov.in)",
                    update_frequency="Daily",
                    fetched_at=now,
                    is_demo=False,
                )
            )
            db.session.add(
                MandiPriceHistory(
                    commodity=commodity,
                    district=district,
                    market_name=market_name,
                    modal_price=modal,
                    unit="₹/quintal",
                    price_date=p_date,
                    source="AGMARKNET (data.gov.in)",
                    is_demo=False,
                )
            )
        db.session.commit()
        return True
    except Exception:
        db.session.rollback()
        return False


def get_mandi_prices(
    district: str | None = None,
    commodity: str | None = None,
    include_demo: bool = False,
) -> list[MandiPriceCache]:
    query = MandiPriceCache.query.filter_by(is_demo=include_demo)
    if district:
        query = query.filter(MandiPriceCache.district.ilike(f"%{district.strip()}%"))
    if commodity:
        query = query.filter(MandiPriceCache.commodity.ilike(f"%{commodity.strip()}%"))
    return query.order_by(MandiPriceCache.fetched_at.desc(), MandiPriceCache.commodity.asc()).all()


def get_mandi_price_history(
    commodity: str | None = None,
    district: str | None = None,
    include_demo: bool = False,
) -> list[MandiPriceHistory]:
    """Query historical mandi price records ordered chronologically."""
    query = MandiPriceHistory.query.filter_by(is_demo=include_demo)
    if commodity:
        query = query.filter(MandiPriceHistory.commodity.ilike(f"%{commodity.strip()}%"))
    if district:
        query = query.filter(MandiPriceHistory.district.ilike(f"%{district.strip()}%"))
    return query.order_by(MandiPriceHistory.price_date.asc()).limit(120).all()

