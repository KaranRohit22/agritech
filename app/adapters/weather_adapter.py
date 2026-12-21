"""Weather adapter separating Live/Current Observations (#13) from 24h & 7-day Forecasts (#14, #16)."""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from app.extensions import db
from app.models.agriculture import WeatherCache

# Verified district centroid coordinates across Gujarat (all 33 districts) and major Indian agri hubs.
DISTRICT_COORDS: dict[str, tuple[float, float]] = {
    "ahmedabad": (23.0225, 72.5714),
    "amreli": (21.6032, 71.2221),
    "anand": (22.5645, 72.9289),
    "aravalli": (23.4570, 73.2974),
    "banaskantha": (24.1724, 72.4346),
    "bharuch": (21.7051, 72.9959),
    "bhavnagar": (21.7645, 72.1519),
    "botad": (22.1704, 71.6684),
    "chhota udepur": (22.3046, 74.0145),
    "dahod": (22.8359, 74.2597),
    "dang": (20.7510, 73.6897),
    "devbhumi dwarka": (22.2442, 68.9685),
    "gandhinagar": (23.2156, 72.6369),
    "gir somnath": (20.9060, 70.3690),
    "jamnagar": (22.4707, 70.0577),
    "junagadh": (21.5222, 70.4579),
    "kheda": (22.7507, 72.6847),
    "kutch": (23.7337, 69.8597),
    "mahisagar": (23.1286, 73.6114),
    "mehsana": (23.5880, 72.3693),
    "morbi": (22.8173, 70.8377),
    "narmada": (21.8753, 73.5048),
    "navsari": (20.9467, 72.9520),
    "panchmahal": (22.7788, 73.6143),
    "patan": (23.8493, 72.1266),
    "porbandar": (21.6417, 69.6293),
    "rajkot": (22.3039, 70.8022),
    "sabarkantha": (23.6000, 73.0000),
    "surat": (21.1702, 72.8311),
    "surendranagar": (22.7284, 71.6371),
    "tapi": (21.1167, 73.4000),
    "vadodara": (22.3072, 73.1812),
    "valsad": (20.5992, 72.9342),
    # Major neighboring Indian cities / districts
    "palanpur": (24.1724, 72.4346),
    "deesa": (24.2584, 72.1907),
    "unjha": (23.8037, 72.3910),
    "gondal": (21.9612, 70.7931),
    "nadiad": (22.6916, 72.8634),
    "himatnagar": (23.5977, 72.9698),
    "godhra": (22.7788, 73.6143),
    "bhuj": (23.2420, 69.6669),
    "nashik": (19.9975, 73.7898),
    "pune": (18.5204, 73.8567),
    "mumbai": (19.0760, 72.8777),
    "indore": (22.7196, 75.8577),
    "bhopal": (23.2599, 77.4126),
    "jaipur": (26.9124, 75.7873),
    "udaipur": (24.5854, 73.7125),
    "kota": (25.2138, 75.8648),
    "delhi": (28.7041, 77.1025),
    "ludhiana": (30.9010, 75.8573),
    "karnal": (29.6857, 76.9905),
    "lucknow": (26.8467, 80.9462),
}

# WMO weather interpretation codes mapped to Lucide icon names and EN/HI/GU labels.
WMO_CODES: dict[int, dict[str, Any]] = {
    0: {"icon": "sun", "en": "Clear Sky", "hi": "साफ़ आसमान", "gu": "સ્વચ્છ આકાશ"},
    1: {"icon": "sun", "en": "Mainly Clear", "hi": "मुख्यतः साफ़", "gu": "મુખ્યત્વે સ્વચ્છ"},
    2: {"icon": "cloud-sun", "en": "Partly Cloudy", "hi": "आंशिक बादल", "gu": "આંશિક વાદળછાયું"},
    3: {"icon": "cloud", "en": "Overcast", "hi": "घने बादल", "gu": "વાદળછાયું"},
    45: {"icon": "cloud-fog", "en": "Fog", "hi": "कोहरा", "gu": "ધુમ્મસ"},
    48: {"icon": "cloud-fog", "en": "Depositing Rime Fog", "hi": "घना कोहरा", "gu": "ગાઢ ધુમ્મસ"},
    51: {"icon": "cloud-drizzle", "en": "Light Drizzle", "hi": "हल्की बूंदाबांदी", "gu": "હળવો ઝરમર વરસાદ"},
    53: {"icon": "cloud-drizzle", "en": "Moderate Drizzle", "hi": "मध्यम बूंदाबांदी", "gu": "મધ્યમ ઝરમર વરસાદ"},
    55: {"icon": "cloud-drizzle", "en": "Dense Drizzle", "hi": "तेज़ बूंदाबांदी", "gu": "ભારે ઝરમર વરસાદ"},
    61: {"icon": "cloud-rain", "en": "Slight Rain", "hi": "हल्की बारिश", "gu": "હળવો વરસાદ"},
    63: {"icon": "cloud-rain", "en": "Moderate Rain", "hi": "मध्यम बारिश", "gu": "મધ્યમ વરસાદ"},
    65: {"icon": "cloud-rain", "en": "Heavy Rain", "hi": "भारी बारिश", "gu": "ભારે વરસાદ"},
    66: {"icon": "cloud-rain", "en": "Freezing Rain", "hi": "बर्फीली बारिश", "gu": "ઠંડો વરસાદ"},
    67: {"icon": "cloud-rain", "en": "Heavy Freezing Rain", "hi": "तेज़ बर्फीली बारिश", "gu": "ભારે ઠંડો વરસાદ"},
    80: {"icon": "cloud-rain", "en": "Light Rain Showers", "hi": "हल्की बौछारें", "gu": "હળવા ઝાપટાં"},
    81: {"icon": "cloud-rain", "en": "Moderate Rain Showers", "hi": "मध्यम बौछारें", "gu": "મધ્યમ ઝાપટાં"},
    82: {"icon": "cloud-lightning", "en": "Violent Rain Showers", "hi": "तेज़ बौछारें", "gu": "ભારે ઝાપટાં"},
    95: {"icon": "cloud-lightning", "en": "Thunderstorm", "hi": "आंधी-तूफ़ान", "gu": "વાવાઝોડું અને ગાજવીજ"},
    96: {"icon": "cloud-lightning", "en": "Thunderstorm with Hail", "hi": "ओलों के साथ तूफ़ान", "gu": "કરા સાથે વાવાઝોડું"},
    99: {"icon": "cloud-lightning", "en": "Severe Thunderstorm with Hail", "hi": "तेज़ ओलावृष्टि तूफ़ान", "gu": "ભારે કરા સાથે વાવાઝોડું"},
}

DAY_NAMES: dict[str, list[str]] = {
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "hi": ["सोम", "मंगल", "बुध", "गुरु", "शुक्र", "शनि", "रवि"],
    "gu": ["સોમ", "મંગળ", "બુધ", "ગુરુ", "શુક્ર", "શનિ", "રવિ"],
}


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


def describe_wmo_code(code: int | None, lang: str = "en") -> tuple[str, str]:
    """Return (condition_label, lucide_icon) for a WMO weather code."""
    entry = WMO_CODES.get(int(code)) if code is not None else None
    if not entry:
        fallback = {"en": "Weather Update", "hi": "मौसम जानकारी", "gu": "હવામાન માહિતી"}
        return fallback.get(lang, fallback["en"]), "cloud-sun"
    return entry.get(lang, entry["en"]), entry["icon"]


def resolve_district_coords(district: str | None) -> tuple[float, float] | None:
    """Return (lat, lon) for a known district/city name, or None."""
    if not district:
        return None
    return DISTRICT_COORDS.get(district.strip().lower())


def nearest_known_district(lat: float, lon: float) -> str:
    """Return closest mapped city/district label for GPS coordinates."""
    best_name = "GPS Location"
    best_dist = 999999.0
    for name, (d_lat, d_lon) in DISTRICT_COORDS.items():
        d = _haversine_km(lat, lon, d_lat, d_lon)
        if d < best_dist:
            best_dist = d
            best_name = name.title()
    return best_name if best_dist <= 120.0 else f"GPS ({lat:.2f}, {lon:.2f})"


def _geocode_city(query: str) -> tuple[float, float, str] | None:
    """Resolve an unmapped city/district name using Open-Meteo Geocoding API."""
    try:
        resp = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": query, "count": 1, "language": "en", "format": "json", "countryCode": "IN"},
            timeout=4,
        )
        resp.raise_for_status()
        results = resp.json().get("results") or []
        if not results:
            return None
        top = results[0]
        label = ", ".join(filter(None, [top.get("name"), top.get("admin1")]))
        return float(top["latitude"]), float(top["longitude"]), label or query
    except Exception:
        return None


def _localize_payload(payload: dict[str, Any], lang: str) -> dict[str, Any]:
    """Attach localized labels for condition, daily forecast, and icons without altering cached JSON."""
    data = dict(payload)
    w_code = data.get("weather_code")
    if w_code is not None:
        cond_label, cond_icon = describe_wmo_code(w_code, lang)
        data["condition"] = cond_label
        data["condition_icon"] = cond_icon
    else:
        data.setdefault("condition_icon", "cloud-sun")

    localized_days = []
    for day in data.get("daily_forecast") or []:
        d_copy = dict(day)
        d_label, d_icon = describe_wmo_code(d_copy.get("weather_code"), lang)
        d_copy["condition"] = d_label
        d_copy["condition_icon"] = d_icon
        try:
            dt = datetime.strptime(str(d_copy.get("date", "")), "%Y-%m-%d")
            d_copy["day_name"] = DAY_NAMES.get(lang, DAY_NAMES["en"])[dt.weekday()]
        except ValueError:
            d_copy["day_name"] = str(d_copy.get("date", ""))
        localized_days.append(d_copy)
    data["daily_forecast"] = localized_days

    if "feels_like_c" not in data:
        data["feels_like_c"] = data.get("temperature_c")
    if "rainfall_mm" not in data:
        data["rainfall_mm"] = 0.0
    return data


def _build_open_meteo_payload(data: dict[str, Any], now: datetime) -> dict[str, Any]:
    current = data.get("current", {}) or {}
    hourly = data.get("hourly", {}) or {}
    daily = data.get("daily", {}) or {}

    h_times = hourly.get("time") or []
    h_temps = hourly.get("temperature_2m") or []
    h_feels = hourly.get("apparent_temperature") or []
    h_hum = hourly.get("relative_humidity_2m") or []
    h_rains = hourly.get("precipitation_probability") or []
    h_precips = hourly.get("precipitation") or []
    h_winds = hourly.get("wind_speed_10m") or []
    h_codes = hourly.get("weather_code") or []

    # Start 24-hour forecast from the current local observation hour returned by Open-Meteo.
    cur_time_str = str(current.get("time") or "")
    start_idx = 0
    if len(cur_time_str) >= 13:
        cur_hour_prefix = cur_time_str[:13]
        for idx, t_str in enumerate(h_times):
            if str(t_str)[:13] >= cur_hour_prefix:
                start_idx = idx
                break

    hourly_slots: list[dict[str, Any]] = []
    for idx in range(start_idx, min(len(h_times), start_idx + 24)):
        t_val = str(h_times[idx])
        w_code = int(h_codes[idx]) if idx < len(h_codes) and h_codes[idx] is not None else None
        _, icon_name = describe_wmo_code(w_code, "en")
        hourly_slots.append(
            {
                "time": t_val[11:16] if len(t_val) >= 16 else t_val[-5:],
                "temp": round(float(h_temps[idx]), 1) if idx < len(h_temps) and h_temps[idx] is not None else 0.0,
                "feels_like": round(float(h_feels[idx]), 1) if idx < len(h_feels) and h_feels[idx] is not None else None,
                "humidity": int(h_hum[idx]) if idx < len(h_hum) and h_hum[idx] is not None else None,
                "rain_prob": int(h_rains[idx]) if idx < len(h_rains) and h_rains[idx] is not None else 0,
                "rainfall_mm": round(float(h_precips[idx]), 2) if idx < len(h_precips) and h_precips[idx] is not None else 0.0,
                "wind_kmh": round(float(h_winds[idx]), 1) if idx < len(h_winds) and h_winds[idx] is not None else None,
                "weather_code": w_code,
                "condition_icon": icon_name,
            }
        )

    d_times = daily.get("time") or []
    d_max = daily.get("temperature_2m_max") or []
    d_min = daily.get("temperature_2m_min") or []
    d_precip_sum = daily.get("precipitation_sum") or []
    d_rain_prob = daily.get("precipitation_probability_max") or []
    d_wind_max = daily.get("wind_speed_10m_max") or []
    d_codes = daily.get("weather_code") or []

    daily_forecast: list[dict[str, Any]] = []
    for idx in range(min(len(d_times), 7)):
        d_code = int(d_codes[idx]) if idx < len(d_codes) and d_codes[idx] is not None else None
        daily_forecast.append(
            {
                "date": str(d_times[idx]),
                "temp_max": round(float(d_max[idx]), 1) if idx < len(d_max) and d_max[idx] is not None else None,
                "temp_min": round(float(d_min[idx]), 1) if idx < len(d_min) and d_min[idx] is not None else None,
                "precip_sum": round(float(d_precip_sum[idx]), 2) if idx < len(d_precip_sum) and d_precip_sum[idx] is not None else 0.0,
                "rain_prob": int(d_rain_prob[idx]) if idx < len(d_rain_prob) and d_rain_prob[idx] is not None else 0,
                "wind_max": round(float(d_wind_max[idx]), 1) if idx < len(d_wind_max) and d_wind_max[idx] is not None else None,
                "weather_code": d_code,
            }
        )

    cur_code = int(current["weather_code"]) if current.get("weather_code") is not None else None
    cur_cond_en, cur_icon = describe_wmo_code(cur_code, "en")
    cur_precip = round(float(current.get("rain") if current.get("rain") is not None else current.get("precipitation", 0) or 0), 2)
    cur_temp = round(float(current.get("temperature_2m", h_temps[start_idx] if start_idx < len(h_temps) else 0)), 1)
    cur_feels = (
        round(float(current["apparent_temperature"]), 1)
        if current.get("apparent_temperature") is not None
        else cur_temp
    )

    return {
        "temperature_c": cur_temp,
        "feels_like_c": cur_feels,
        "humidity_pct": int(current.get("relative_humidity_2m", 0) or 0),
        "rainfall_mm": cur_precip,
        "wind_kmh": round(float(current.get("wind_speed_10m", 0) or 0), 1),
        "precip_probability": hourly_slots[0]["rain_prob"] if hourly_slots else 0,
        "weather_code": cur_code,
        "condition": cur_cond_en,
        "condition_icon": cur_icon,
        "observed_at": cur_time_str.replace("T", " ") + " IST" if "T" in cur_time_str else (cur_time_str or now.strftime("%Y-%m-%d %H:%M UTC")),
        "hourly_forecast": hourly_slots,
        "daily_forecast": daily_forecast,
    }


def get_weather_for_district(
    district: str | None,
    provider_name: str = "open_meteo",
    ttl_minutes: int = 30,
    api_key: str = "",
    demo_mode: bool = False,
    lat: float | None = None,
    lon: float | None = None,
    lang: str = "en",
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Return current weather, 24h hourly, and 7-day forecast without fabricating live observations."""
    has_gps = lat is not None and lon is not None and -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0
    clean_district = (district or "").strip() or (nearest_known_district(lat, lon) if has_gps else "Anand")
    loc_key = f"gps:{round(lat, 2)},{round(lon, 2)}" if has_gps else clean_district.lower()
    now = _utcnow()

    if demo_mode:
        demo_row = WeatherCache.query.filter_by(location_key=f"demo:{clean_district.lower()}", is_demo=True).first()
        if not demo_row:
            demo_row = WeatherCache.query.filter_by(is_demo=True).first()
        if demo_row:
            payload = _localize_payload(json.loads(demo_row.payload_json), lang)
            return {
                "available": True,
                "is_demo": True,
                "is_stale": False,
                "is_gps": False,
                "district": demo_row.district,
                "provider": f"{demo_row.provider} (Demo Data)",
                "forecast_period": demo_row.forecast_period,
                "fetched_at_str": demo_row.fetched_at.strftime("%Y-%m-%d %H:%M UTC"),
                **payload,
            }

    cached = WeatherCache.query.filter_by(location_key=loc_key, is_demo=False).first()
    if cached and cached.expires_at > now and not force_refresh:
        payload = _localize_payload(json.loads(cached.payload_json), lang)
        # Re-fetch if cached payload was saved by an older schema lacking 7-day forecast or feels_like
        if payload.get("daily_forecast") or provider_name == "openweathermap":
            return {
                "available": True,
                "is_demo": False,
                "is_stale": False,
                "is_gps": has_gps,
                "district": cached.district,
                "provider": cached.provider,
                "forecast_period": cached.forecast_period,
                "fetched_at_str": cached.fetched_at.strftime("%Y-%m-%d %H:%M UTC"),
                **payload,
            }

    resolved_label = clean_district
    if has_gps:
        coords = (float(lat), float(lon))
        resolved_label = nearest_known_district(coords[0], coords[1])
    else:
        coords = DISTRICT_COORDS.get(clean_district.lower())
        if coords is None:
            geocoded = _geocode_city(clean_district)
            if geocoded is not None:
                coords = (geocoded[0], geocoded[1])
                resolved_label = geocoded[2]

    if coords is None:
        return {
            "available": False,
            "is_demo": False,
            "is_gps": has_gps,
            "district": clean_district,
            "error": "Location not found. Please select a Gujarat/Indian district or allow browser GPS.",
        }

    q_lat, q_lon = coords
    try:
        if provider_name == "openweathermap" and api_key:
            cur_resp = requests.get(
                "https://api.openweathermap.org/data/2.5/weather",
                params={"lat": q_lat, "lon": q_lon, "appid": api_key, "units": "metric"},
                timeout=5,
            )
            cur_resp.raise_for_status()
            cur = cur_resp.json()

            fc_resp = requests.get(
                "https://api.openweathermap.org/data/2.5/forecast",
                params={"lat": q_lat, "lon": q_lon, "appid": api_key, "units": "metric", "cnt": 16},
                timeout=5,
            )
            fc_resp.raise_for_status()
            fc = fc_resp.json()
            hourly_slots = [
                {
                    "time": item["dt_txt"][11:16],
                    "temp": round(float(item["main"]["temp"]), 1),
                    "feels_like": round(float(item["main"].get("feels_like", item["main"]["temp"])), 1),
                    "humidity": int(item["main"].get("humidity", 0)),
                    "rain_prob": int(round(float(item.get("pop", 0)) * 100)),
                    "rainfall_mm": round(float((item.get("rain") or {}).get("3h", 0.0)), 2),
                    "wind_kmh": round(float(item.get("wind", {}).get("speed", 0)) * 3.6, 1),
                    "weather_code": None,
                    "condition_icon": "cloud-sun",
                }
                for item in fc.get("list", [])[:8]
            ]
            payload = {
                "temperature_c": round(float(cur["main"]["temp"]), 1),
                "feels_like_c": round(float(cur["main"].get("feels_like", cur["main"]["temp"])), 1),
                "humidity_pct": int(cur["main"]["humidity"]),
                "rainfall_mm": round(float((cur.get("rain") or {}).get("1h", 0.0)), 2),
                "wind_kmh": round(float(cur["wind"]["speed"]) * 3.6, 1),
                "precip_probability": hourly_slots[0]["rain_prob"] if hourly_slots else 0,
                "weather_code": None,
                "condition": cur["weather"][0]["description"].title(),
                "condition_icon": "cloud-sun",
                "observed_at": datetime.fromtimestamp(cur["dt"], tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                "hourly_forecast": hourly_slots,
                "daily_forecast": [],
            }
            provider_label = "OpenWeatherMap (Current + Forecast)"
            forecast_period = "Current Observation + 24h Forecast"
        else:
            resp = requests.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": q_lat,
                    "longitude": q_lon,
                    "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,rain,weather_code,wind_speed_10m",
                    "hourly": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation_probability,precipitation,weather_code,wind_speed_10m",
                    "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,wind_speed_10m_max",
                    "forecast_days": 7,
                    "timezone": "Asia/Kolkata",
                },
                timeout=6,
            )
            resp.raise_for_status()
            payload = _build_open_meteo_payload(resp.json(), now)
            provider_label = "Open-Meteo API"
            forecast_period = "24h Hourly + 7-Day Forecast"

        if cached is None:
            cached = WeatherCache(
                location_key=loc_key,
                district=resolved_label,
                provider=provider_label,
                forecast_period=forecast_period,
                payload_json=json.dumps(payload),
                fetched_at=now,
                expires_at=now + timedelta(minutes=ttl_minutes),
                is_demo=False,
            )
            db.session.add(cached)
        else:
            cached.district = resolved_label
            cached.provider = provider_label
            cached.forecast_period = forecast_period
            cached.payload_json = json.dumps(payload)
            cached.fetched_at = now
            cached.expires_at = now + timedelta(minutes=ttl_minutes)
        db.session.commit()

        localized = _localize_payload(payload, lang)
        return {
            "available": True,
            "is_demo": False,
            "is_stale": False,
            "is_gps": has_gps,
            "district": resolved_label,
            "provider": provider_label,
            "forecast_period": forecast_period,
            "fetched_at_str": now.strftime("%Y-%m-%d %H:%M UTC"),
            **localized,
        }
    except Exception:
        db.session.rollback()
        if cached is not None:
            payload = _localize_payload(json.loads(cached.payload_json), lang)
            return {
                "available": True,
                "is_demo": False,
                "is_stale": True,
                "is_gps": has_gps,
                "district": cached.district,
                "provider": cached.provider,
                "forecast_period": cached.forecast_period,
                "fetched_at_str": cached.fetched_at.strftime("%Y-%m-%d %H:%M UTC"),
                **payload,
            }
        return {
            "available": False,
            "is_demo": False,
            "is_gps": has_gps,
            "district": resolved_label,
            "error": "Weather provider temporarily unreachable. Please try refreshing shortly.",
        }
