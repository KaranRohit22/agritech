"""Weather adapter separating Live/Current Observations (#13) from Multi-day Forecasts (#14, #16)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from app.extensions import db
from app.models.agriculture import WeatherCache

DISTRICT_COORDS: dict[str, tuple[float, float]] = {
    "ahmedabad": (23.0225, 72.5714),
    "anand": (22.5645, 72.9289),
    "banaskantha": (24.1724, 72.4346),
    "bharuch": (21.7051, 72.9959),
    "bhavnagar": (21.7645, 72.1519),
    "gandhinagar": (23.2156, 72.6369),
    "jamnagar": (22.4707, 70.0577),
    "junagadh": (21.5222, 70.4579),
    "kheda": (22.7507, 72.6847),
    "kutch": (23.7337, 69.8597),
    "mehsana": (23.5880, 72.3693),
    "rajkot": (22.3039, 70.8022),
    "sabarkantha": (23.6000, 73.0000),
    "surat": (21.1702, 72.8311),
    "vadodara": (22.3072, 73.1812),
    "valsad": (20.5992, 72.9342),
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_weather_for_district(
    district: str | None,
    provider_name: str = "open_meteo",
    ttl_minutes: int = 30,
    api_key: str = "",
    demo_mode: bool = False,
    lat: float | None = None,
    lon: float | None = None,
) -> dict[str, Any]:
    """Return current weather & forecast metadata without ever fabricating live observations."""
    clean_district = (district or "Anand").strip()
    loc_key = f"gps:{round(lat, 2)},{round(lon, 2)}" if (lat is not None and lon is not None) else clean_district.lower()
    now = _utcnow()

    if demo_mode:
        demo_row = WeatherCache.query.filter_by(location_key=f"demo:{clean_district.lower()}", is_demo=True).first()
        if not demo_row:
            demo_row = WeatherCache.query.filter_by(is_demo=True).first()
        if demo_row:
            payload = json.loads(demo_row.payload_json)
            return {
                "available": True,
                "is_demo": True,
                "is_stale": False,
                "district": demo_row.district,
                "provider": f"{demo_row.provider} (Demo Data)",
                "forecast_period": demo_row.forecast_period,
                "fetched_at_str": demo_row.fetched_at.strftime("%Y-%m-%d %H:%M UTC"),
                **payload,
            }

    cached = WeatherCache.query.filter_by(location_key=loc_key, is_demo=False).first()
    if cached and cached.expires_at > now:
        payload = json.loads(cached.payload_json)
        return {
            "available": True,
            "is_demo": False,
            "is_stale": False,
            "district": cached.district,
            "provider": cached.provider,
            "forecast_period": cached.forecast_period,
            "fetched_at_str": cached.fetched_at.strftime("%Y-%m-%d %H:%M UTC"),
            **payload,
        }

    coords = (lat, lon) if (lat is not None and lon is not None) else DISTRICT_COORDS.get(clean_district.lower())
    if coords is None:
        return {
            "available": False,
            "is_demo": False,
            "district": clean_district,
            "error": "No weather coordinates mapped for this district.",
        }

    q_lat, q_lon = coords
    try:
        if provider_name == "openweathermap" and api_key:
            cur_resp = requests.get(
                "https://api.openweathermap.org/data/2.5/weather",
                params={"lat": q_lat, "lon": q_lon, "appid": api_key, "units": "metric"},
                timeout=4,
            )
            cur_resp.raise_for_status()
            cur = cur_resp.json()

            fc_resp = requests.get(
                "https://api.openweathermap.org/data/2.5/forecast",
                params={"lat": q_lat, "lon": q_lon, "appid": api_key, "units": "metric", "cnt": 8},
                timeout=4,
            )
            fc_resp.raise_for_status()
            fc = fc_resp.json()
            hourly_slots = [
                {
                    "time": item["dt_txt"][11:16],
                    "temp": round(float(item["main"]["temp"]), 1),
                    "rain_prob": int(round(float(item.get("pop", 0)) * 100)),
                }
                for item in fc.get("list", [])[:8]
            ]
            payload = {
                "temperature_c": round(float(cur["main"]["temp"]), 1),
                "humidity_pct": int(cur["main"]["humidity"]),
                "wind_kmh": round(float(cur["wind"]["speed"]) * 3.6, 1),
                "precip_probability": hourly_slots[0]["rain_prob"] if hourly_slots else 0,
                "condition": cur["weather"][0]["description"].title(),
                "observed_at": datetime.fromtimestamp(cur["dt"], tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                "hourly_forecast": hourly_slots,
            }
            provider_label = "OpenWeatherMap (Current + Forecast)"
            forecast_period = "Current Observation + 24h Forecast"
        else:
            resp = requests.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": q_lat,
                    "longitude": q_lon,
                    "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation",
                    "hourly": "temperature_2m,relative_humidity_2m,precipitation_probability,wind_speed_10m",
                    "forecast_days": 2,
                    "timezone": "Asia/Kolkata",
                },
                timeout=5,
            )
            resp.raise_for_status()
            data = resp.json()
            current = data.get("current", {})
            hourly = data.get("hourly", {})
            times = hourly.get("time", [])[:8]
            temps = hourly.get("temperature_2m", [])[:8]
            rains = hourly.get("precipitation_probability", [])[:8]
            hourly_slots = [
                {
                    "time": str(t)[-5:],
                    "temp": round(float(tmp), 1),
                    "rain_prob": int(rp),
                }
                for t, tmp, rp in zip(times, temps, rains)
            ]
            payload = {
                "temperature_c": round(float(current.get("temperature_2m", temps[0] if temps else 0)), 1),
                "humidity_pct": int(current.get("relative_humidity_2m", 0)),
                "wind_kmh": round(float(current.get("wind_speed_10m", 0)), 1),
                "precip_probability": int(rains[0]) if rains else 0,
                "condition": f"Current Precip: {current.get('precipitation', 0)} mm",
                "observed_at": str(current.get("time", now.strftime("%Y-%m-%d %H:%M"))),
                "hourly_forecast": hourly_slots,
            }
            provider_label = "Open-Meteo (Current + Forecast)"
            forecast_period = "Current Snapshot + 24h Forecast"

        if cached is None:
            cached = WeatherCache(
                location_key=loc_key,
                district=clean_district,
                provider=provider_label,
                forecast_period=forecast_period,
                payload_json=json.dumps(payload),
                fetched_at=now,
                expires_at=now + timedelta(minutes=ttl_minutes),
                is_demo=False,
            )
            db.session.add(cached)
        else:
            cached.provider = provider_label
            cached.forecast_period = forecast_period
            cached.payload_json = json.dumps(payload)
            cached.fetched_at = now
            cached.expires_at = now + timedelta(minutes=ttl_minutes)
        db.session.commit()

        return {
            "available": True,
            "is_demo": False,
            "is_stale": False,
            "district": clean_district,
            "provider": provider_label,
            "forecast_period": forecast_period,
            "fetched_at_str": now.strftime("%Y-%m-%d %H:%M UTC"),
            **payload,
        }
    except Exception:
        db.session.rollback()
        if cached is not None:
            payload = json.loads(cached.payload_json)
            return {
                "available": True,
                "is_demo": False,
                "is_stale": True,
                "district": cached.district,
                "provider": cached.provider,
                "forecast_period": cached.forecast_period,
                "fetched_at_str": cached.fetched_at.strftime("%Y-%m-%d %H:%M UTC"),
                **payload,
            }
        return {
            "available": False,
            "is_demo": False,
            "district": clean_district,
            "error": "Weather provider temporarily unreachable.",
        }

