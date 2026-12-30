"""Government Mandi price adapter, verified APMC location matcher & Price History tracker (#17, #21)."""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import requests

from app.extensions import db
from app.models.agriculture import MandiPriceCache, MandiPriceHistory

APMC_DATASET_PATH = Path(__file__).resolve().parent.parent / "data" / "apmc_mandis.json"
AGMARKNET_RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
AGMARKNET_FALLBACK_RESOURCE_ID = "35985678-0d79-46b4-9ed6-6f13308a1d24"
AGMARKNET_RESOURCE_URL = f"https://api.data.gov.in/resource/{AGMARKNET_RESOURCE_ID}"
AGMARKNET_FALLBACK_URL = f"https://api.data.gov.in/resource/{AGMARKNET_FALLBACK_RESOURCE_ID}"
OUTDATED_AFTER_HOURS = 48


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


def _norm_token(value: str | None) -> str:
    if not value:
        return ""
    cleaned = value.lower().strip()
    cleaned = re.sub(r"\([^)]*\)", "", cleaned)
    cleaned = re.sub(r"\b(apmc|mandi|market|yard|samiti|sub\s*yard|veg|f&v|fv)\b", "", cleaned)
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned)
    return " ".join(cleaned.split())


@lru_cache(maxsize=1)
def load_apmc_dataset() -> list[dict[str, Any]]:
    """Load verified APMC mandi location metadata with coordinates."""
    if not APMC_DATASET_PATH.is_file():
        return []
    with APMC_DATASET_PATH.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    return [item for item in data if item.get("lat") is not None and item.get("lon") is not None]


def parse_price_date(raw_date: str | None) -> datetime | None:
    """Parse AGMARKNET DD/MM/YYYY or ISO YYYY-MM-DD price date strings."""
    if not raw_date:
        return None
    text = raw_date.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text[:10], fmt)
        except ValueError:
            continue
    return None


def is_record_outdated(price_date: str | None, fetched_at: datetime | None = None, max_hours: int = OUTDATED_AFTER_HOURS) -> bool:
    """Return True when price arrival date or fetch timestamp is older than max_hours."""
    now = _utcnow()
    parsed = parse_price_date(price_date)
    if parsed is not None:
        return (now - parsed) > timedelta(hours=max_hours + 24)
    if fetched_at is not None:
        return (now - fetched_at) > timedelta(hours=max_hours)
    return False


def match_mandi_location(market_name: str, district: str = "", state: str = "") -> dict[str, Any] | None:
    """Match an AGMARKNET price record to a verified APMC mandi entry accurately."""
    dataset = load_apmc_dataset()
    norm_market = _norm_token(market_name)
    norm_market_raw = (market_name or "").strip().lower()
    norm_dist = _norm_token(district)
    norm_state = _norm_token(state)

    # 1. Exact alias or normalized market name + matching state (when provided)
    for entry in dataset:
        if norm_state and _norm_token(entry["state"]) != norm_state:
            continue
        aliases = {a.strip().lower() for a in entry.get("aliases", [])}
        norm_aliases = {_norm_token(a) for a in aliases}
        entry_norm = _norm_token(entry["market_name"])
        if norm_market_raw in aliases or (norm_market and (norm_market == entry_norm or norm_market in norm_aliases)):
            return entry

    # 2. Substring match within the same district & state (prevents cross-district false matches)
    if norm_dist:
        for entry in dataset:
            if norm_state and _norm_token(entry["state"]) != norm_state:
                continue
            if _norm_token(entry["district"]) != norm_dist:
                continue
            entry_norm = _norm_token(entry["market_name"])
            if norm_market and (norm_market in entry_norm or entry_norm in norm_market):
                return entry
    return None


def _rec_field(rec: dict[str, Any], *keys: str) -> Any:
    """Read field from a data.gov.in record supporting both lowercase and TitleCase schemas."""
    for key in keys:
        if key in rec and rec[key] not in (None, ""):
            return rec[key]
    return None


def _fetch_agmarknet_records(
    api_key: str,
    state: str | None = None,
    district: str | None = None,
    commodity: str | None = None,
    max_pages: int = 2,
    timeout_sec: int = 15,
) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Fetch records from official data.gov.in AGMARKNET API with pagination and resource fallback."""
    headers = {
        "User-Agent": "AgriTech/1.0 (+https://agritech-pi-orcin.vercel.app)",
        "Accept": "application/json",
    }
    base_params: dict[str, Any] = {
        "api-key": api_key,
        "format": "json",
        "limit": 100,
    }
    if state:
        base_params["filters[state]"] = state.strip()
    if district:
        base_params["filters[district]"] = district.strip()
    if commodity:
        base_params["filters[commodity]"] = commodity.strip()

    urls = (AGMARKNET_RESOURCE_URL, AGMARKNET_FALLBACK_URL)
    last_error: str | None = None

    for idx, url in enumerate(urls):
        all_records: list[dict[str, Any]] = []
        failed_for_url = False
        for page in range(max_pages):
            params = dict(base_params, offset=page * 100)
            try:
                resp = requests.get(url, params=params, headers=headers, timeout=timeout_sec)
            except requests.Timeout:
                last_error = "AGMARKNET (data.gov.in) request timed out. Please try refreshing again."
                failed_for_url = True
                break
            except requests.RequestException:
                last_error = "AGMARKNET (data.gov.in) temporarily unreachable. Showing cached data if available."
                failed_for_url = True
                break

            status_code = getattr(resp, "status_code", 200)
            if isinstance(status_code, int):
                if status_code in (401, 403):
                    return None, "AGMARKNET API key rejected (HTTP 403: Key not authorised). Verify your data.gov.in MANDI_API_KEY in environment variables."
                if status_code in (404, 410):
                    last_error = f"AGMARKNET dataset resource unavailable (HTTP {status_code})."
                    failed_for_url = True
                    break
                if status_code >= 500:
                    last_error = f"AGMARKNET (data.gov.in) server error (HTTP {status_code}). Showing cached data if available."
                    failed_for_url = True
                    break
                if not (200 <= status_code < 300):
                    last_error = f"AGMARKNET request failed (HTTP {status_code})."
                    failed_for_url = True
                    break
            else:
                try:
                    resp.raise_for_status()
                except requests.RequestException as exc:
                    last_error = f"AGMARKNET request failed ({type(exc).__name__})."
                    failed_for_url = True
                    break

            try:
                payload = resp.json()
            except ValueError:
                return None, "AGMARKNET returned an invalid JSON response."

            if isinstance(payload, dict) and payload.get("error"):
                err_msg = str(payload.get("error"))
                if "authori" in err_msg.lower() or "key" in err_msg.lower():
                    return None, f"AGMARKNET API key rejected: {err_msg}."
                return None, f"AGMARKNET error: {err_msg}"

            page_records = payload.get("records") if isinstance(payload, dict) else None
            if not isinstance(page_records, list):
                return None, "AGMARKNET returned an unexpected response structure."

            all_records.extend(page_records)
            total = int(payload.get("total") or 0) if str(payload.get("total") or "").isdigit() else 0
            if len(page_records) < 100 or (total and len(all_records) >= total):
                break

        if not failed_for_url:
            return all_records, None
        # Only try fallback resource on 404/unavailable/5xx
        if idx == 0:
            continue

    return None, last_error or "AGMARKNET (data.gov.in) temporarily unreachable. Showing cached data if available."


def sync_mandi_prices_with_status(
    api_key: str,
    state: str | None = "Gujarat",
    district: str | None = None,
    commodity: str | None = None,
    ttl_minutes: int = 360,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Fetch official AGMARKNET records from data.gov.in with deduplicated caching and status metadata."""
    clean_key = (api_key or "").strip().strip('"').strip("'")
    now = _utcnow()
    latest = (
        MandiPriceCache.query.filter_by(is_demo=False)
        .order_by(MandiPriceCache.fetched_at.desc())
        .first()
    )
    existing_count = MandiPriceCache.query.filter_by(is_demo=False).count()

    if not clean_key:
        return {
            "configured": False,
            "synced": False,
            "is_stale": existing_count > 0 and (latest is None or (now - latest.fetched_at) > timedelta(hours=OUTDATED_AFTER_HOURS)),
            "last_fetched": latest.fetched_at.strftime("%Y-%m-%d %H:%M UTC") if latest else None,
            "record_count": existing_count,
            "error": None,
        }

    # Check if cache is fresh AND has records for the requested filter
    cache_covers_filter = True
    if district or commodity:
        cache_covers_filter = len(get_mandi_prices(district=district, commodity=commodity, state=state, include_demo=False)) > 0

    if not force_refresh and cache_covers_filter and latest and latest.fetched_at > now - timedelta(minutes=ttl_minutes):
        return {
            "configured": True,
            "synced": True,
            "is_stale": is_record_outdated(latest.price_date, latest.fetched_at),
            "last_fetched": latest.fetched_at.strftime("%Y-%m-%d %H:%M UTC"),
            "record_count": existing_count,
            "error": None,
        }

    records, fetch_error = _fetch_agmarknet_records(
        api_key=clean_key,
        state=state,
        district=district,
        commodity=commodity,
    )
    if fetch_error is not None or records is None:
        return {
            "configured": True,
            "synced": False,
            "is_stale": latest is not None,
            "last_fetched": latest.fetched_at.strftime("%Y-%m-%d %H:%M UTC") if latest else None,
            "record_count": existing_count,
            "error": fetch_error,
        }

    if not records:
        return {
            "configured": True,
            "synced": False,
            "is_stale": latest is not None and is_record_outdated(latest.price_date, latest.fetched_at),
            "last_fetched": latest.fetched_at.strftime("%Y-%m-%d %H:%M UTC") if latest else None,
            "record_count": existing_count,
            "error": "No matching live records returned by AGMARKNET for this filter.",
        }

    try:
        saved = 0
        for rec in records:
            try:
                modal = float(_rec_field(rec, "modal_price", "Modal_Price") or 0)
                if modal <= 0:
                    continue
                min_raw = _rec_field(rec, "min_price", "Min_Price")
                max_raw = _rec_field(rec, "max_price", "Max_Price")
                min_p = float(min_raw) if min_raw is not None else None
                max_p = float(max_raw) if max_raw is not None else None
            except (TypeError, ValueError):
                continue

            rec_commodity = str(_rec_field(rec, "commodity", "Commodity") or "").strip()
            rec_market = str(_rec_field(rec, "market", "Market") or "").strip()
            rec_district = str(_rec_field(rec, "district", "District") or district or state or "").strip()
            rec_state = str(_rec_field(rec, "state", "State") or state or "").strip()
            rec_variety = str(_rec_field(rec, "variety", "Variety") or "").strip() or None
            raw_date = str(_rec_field(rec, "arrival_date", "Arrival_Date") or now.strftime("%Y-%m-%d")).strip()
            parsed_dt = parse_price_date(raw_date)
            p_date = parsed_dt.strftime("%Y-%m-%d") if parsed_dt else raw_date

            if not rec_commodity or not rec_market:
                continue

            existing_cache = MandiPriceCache.query.filter_by(
                commodity=rec_commodity,
                variety=rec_variety,
                market_name=rec_market,
                district=rec_district,
                state=rec_state,
                price_date=p_date,
                is_demo=False,
            ).first()
            if existing_cache is None:
                db.session.add(
                    MandiPriceCache(
                        commodity=rec_commodity,
                        variety=rec_variety,
                        market_name=rec_market,
                        district=rec_district,
                        state=rec_state,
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
            else:
                existing_cache.min_price = min_p
                existing_cache.max_price = max_p
                existing_cache.modal_price = modal
                existing_cache.fetched_at = now

            existing_hist = MandiPriceHistory.query.filter_by(
                commodity=rec_commodity,
                district=rec_district,
                market_name=rec_market,
                price_date=p_date,
                is_demo=False,
            ).first()
            if existing_hist is None:
                db.session.add(
                    MandiPriceHistory(
                        commodity=rec_commodity,
                        district=rec_district,
                        market_name=rec_market,
                        modal_price=modal,
                        unit="₹/quintal",
                        price_date=p_date,
                        source="AGMARKNET (data.gov.in)",
                        is_demo=False,
                    )
                )
            else:
                existing_hist.modal_price = modal
            saved += 1

        db.session.commit()
        new_count = MandiPriceCache.query.filter_by(is_demo=False).count()
        return {
            "configured": True,
            "synced": saved > 0,
            "is_stale": False,
            "last_fetched": now.strftime("%Y-%m-%d %H:%M UTC"),
            "record_count": new_count,
            "error": None if saved > 0 else "AGMARKNET returned records without valid modal prices.",
        }
    except Exception:
        db.session.rollback()
        return {
            "configured": True,
            "synced": False,
            "is_stale": latest is not None,
            "last_fetched": latest.fetched_at.strftime("%Y-%m-%d %H:%M UTC") if latest else None,
            "record_count": existing_count,
            "error": "Failed to save AGMARKNET mandi records to database.",
        }


def sync_mandi_prices_if_configured(api_key: str, state: str = "Gujarat", ttl_minutes: int = 360) -> bool:
    """Backward-compatible wrapper returning True when live/fresh cached AGMARKNET data is available."""
    status = sync_mandi_prices_with_status(api_key=api_key, state=state, ttl_minutes=ttl_minutes)
    return bool(status.get("synced"))


def get_mandi_prices(
    district: str | None = None,
    commodity: str | None = None,
    state: str | None = None,
    market_name: str | None = None,
    include_demo: bool = False,
) -> list[MandiPriceCache]:
    query = MandiPriceCache.query.filter_by(is_demo=include_demo)
    if state:
        query = query.filter(MandiPriceCache.state.ilike(f"%{state.strip()}%"))
    if district:
        query = query.filter(MandiPriceCache.district.ilike(f"%{district.strip()}%"))
    if commodity:
        query = query.filter(MandiPriceCache.commodity.ilike(f"%{commodity.strip()}%"))
    if market_name:
        query = query.filter(MandiPriceCache.market_name.ilike(f"%{market_name.strip()}%"))
    return query.order_by(MandiPriceCache.fetched_at.desc(), MandiPriceCache.commodity.asc()).all()


def get_mandi_price_history(
    commodity: str | None = None,
    district: str | None = None,
    market_name: str | None = None,
    include_demo: bool = False,
) -> list[MandiPriceHistory]:
    """Query historical mandi price records ordered chronologically."""
    query = MandiPriceHistory.query.filter_by(is_demo=include_demo)
    if commodity:
        query = query.filter(MandiPriceHistory.commodity.ilike(f"%{commodity.strip()}%"))
    if district:
        query = query.filter(MandiPriceHistory.district.ilike(f"%{district.strip()}%"))
    if market_name:
        query = query.filter(MandiPriceHistory.market_name.ilike(f"%{market_name.strip()}%"))
    return query.order_by(MandiPriceHistory.price_date.asc()).limit(120).all()


def get_mandi_filter_options() -> dict[str, list[str]]:
    """Return sorted states, districts, and APMC names from the verified dataset + cached official records."""
    dataset = load_apmc_dataset()
    states = sorted({e["state"] for e in dataset})
    districts = sorted({e["district"] for e in dataset})
    mandis = sorted({e["market_name"] for e in dataset})
    return {"states": states, "districts": districts, "mandis": mandis}


def get_nearby_mandis(
    user_lat: float | None = None,
    user_lon: float | None = None,
    state: str | None = None,
    district: str | None = None,
    commodity: str | None = None,
    mandi_query: str | None = None,
    q_text: str | None = None,
    include_demo: bool = False,
    max_results: int = 12,
) -> list[dict[str, Any]]:
    """Match verified APMC mandi locations with real AGMARKNET prices and exact distance when coords exist."""
    dataset = load_apmc_dataset()
    has_coords = user_lat is not None and user_lon is not None and -90.0 <= user_lat <= 90.0 and -180.0 <= user_lon <= 180.0

    # Fetch matching real price records once and group them by matched APMC slug.
    price_rows = get_mandi_prices(
        district=district or None,
        commodity=commodity or None,
        state=state or None,
        include_demo=include_demo,
    )
    prices_by_slug: dict[str, list[dict[str, Any]]] = {}
    for row in price_rows:
        matched = match_mandi_location(row.market_name, row.district, row.state)
        if not matched:
            continue
        if q_text:
            needle = q_text.strip().lower()
            hay = f"{row.commodity} {row.market_name} {row.district} {matched['market_name']}".lower()
            if needle not in hay:
                continue
        prices_by_slug.setdefault(matched["slug"], []).append(
            {
                "commodity": row.commodity,
                "variety": row.variety,
                "market_name": row.market_name,
                "min_price": row.min_price,
                "max_price": row.max_price,
                "modal_price": row.modal_price,
                "unit": row.unit,
                "price_date": row.price_date,
                "source": row.source,
                "is_outdated": is_record_outdated(row.price_date, row.fetched_at),
            }
        )

    results: list[dict[str, Any]] = []
    for entry in dataset:
        if state and state.strip().lower() not in entry["state"].lower():
            continue
        if district and district.strip().lower() not in entry["district"].lower():
            continue
        if mandi_query:
            mq = mandi_query.strip().lower()
            if mq not in entry["market_name"].lower() and mq not in entry["slug"].lower() and not any(mq in a for a in entry.get("aliases", [])):
                continue

        matched_prices = prices_by_slug.get(entry["slug"], [])
        if (commodity or q_text) and not matched_prices:
            # If user searched for a crop/keyword, keep mandi if its own name/district matches q_text
            if commodity:
                continue
            if q_text:
                needle = q_text.strip().lower()
                if needle not in f"{entry['market_name']} {entry['district']} {entry['state']}".lower():
                    continue

        dist_km = _haversine_km(float(user_lat), float(user_lon), float(entry["lat"]), float(entry["lon"])) if has_coords else None
        results.append(
            {
                "slug": entry["slug"],
                "market_name": entry["market_name"],
                "district": entry["district"],
                "state": entry["state"],
                "lat": entry["lat"],
                "lon": entry["lon"],
                "distance_km": dist_km,
                "prices": matched_prices,
                "price_count": len(matched_prices),
                "latest_price_date": matched_prices[0]["price_date"] if matched_prices else None,
                "has_outdated": any(p["is_outdated"] for p in matched_prices),
            }
        )

    if has_coords:
        results.sort(
            key=lambda item: (
                item["distance_km"] is None,
                item["distance_km"] if item["distance_km"] is not None else 99999.0,
                -item["price_count"],
            )
        )
    else:
        results.sort(key=lambda item: (-item["price_count"], item["state"], item["district"], item["market_name"]))
    return results[:max_results]


def get_mandi_detail(
    slug: str,
    user_lat: float | None = None,
    user_lon: float | None = None,
    include_demo: bool = False,
) -> dict[str, Any] | None:
    """Return verified APMC mandi detail with matched official commodity prices and price history."""
    entry = next((e for e in load_apmc_dataset() if e["slug"] == slug), None)
    if entry is None:
        return None

    has_coords = user_lat is not None and user_lon is not None and -90.0 <= user_lat <= 90.0 and -180.0 <= user_lon <= 180.0
    dist_km = _haversine_km(float(user_lat), float(user_lon), float(entry["lat"]), float(entry["lon"])) if has_coords else None

    all_state_prices = get_mandi_prices(state=entry["state"], include_demo=include_demo)
    matched_prices = []
    for row in all_state_prices:
        m = match_mandi_location(row.market_name, row.district, row.state)
        if m and m["slug"] == entry["slug"]:
            matched_prices.append(
                {
                    "commodity": row.commodity,
                    "variety": row.variety,
                    "market_name": row.market_name,
                    "min_price": row.min_price,
                    "max_price": row.max_price,
                    "modal_price": row.modal_price,
                    "unit": row.unit,
                    "price_date": row.price_date,
                    "source": row.source,
                    "update_frequency": row.update_frequency,
                    "fetched_at_str": row.fetched_at.strftime("%Y-%m-%d %H:%M UTC"),
                    "is_outdated": is_record_outdated(row.price_date, row.fetched_at),
                }
            )

    hist_rows = get_mandi_price_history(district=entry["district"], include_demo=include_demo)
    matched_history = []
    for h in hist_rows:
        m = match_mandi_location(h.market_name, h.district, entry["state"])
        if m and m["slug"] == entry["slug"]:
            matched_history.append(h)

    return {
        **entry,
        "distance_km": dist_km,
        "prices": matched_prices,
        "history": matched_history,
        "has_outdated": any(p["is_outdated"] for p in matched_prices),
    }
