"""Tests for upgraded Open-Meteo Weather (24h/7-day, GPS, i18n) and Nearby APMC Mandis."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from app.adapters.mandi_adapter import (
    get_mandi_detail,
    get_nearby_mandis,
    is_record_outdated,
    load_apmc_dataset,
    match_mandi_location,
    sync_mandi_prices_with_status,
)
from app.adapters.weather_adapter import describe_wmo_code, get_weather_for_district
from app.extensions import db
from app.models.agriculture import MandiPriceCache, MandiPriceHistory
from tests.conftest import create_user, login_as


def _sample_open_meteo_json():
    now_ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    base_hour = now_ist.replace(minute=0, second=0, microsecond=0)
    h_times = [(base_hour + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(48)]
    d_times = [(base_hour + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(7)]
    return {
        "current": {
            "time": h_times[0],
            "temperature_2m": 31.5,
            "apparent_temperature": 34.2,
            "relative_humidity_2m": 62,
            "precipitation": 0.4,
            "rain": 0.4,
            "weather_code": 61,
            "wind_speed_10m": 14.5,
        },
        "hourly": {
            "time": h_times,
            "temperature_2m": [28.0 + (i % 6) for i in range(48)],
            "apparent_temperature": [30.0 + (i % 6) for i in range(48)],
            "relative_humidity_2m": [60 + (i % 15) for i in range(48)],
            "precipitation_probability": [20 + (i % 50) for i in range(48)],
            "precipitation": [0.2 if i % 4 == 0 else 0.0 for i in range(48)],
            "weather_code": [61 if i % 4 == 0 else 2 for i in range(48)],
            "wind_speed_10m": [10.0 + (i % 8) for i in range(48)],
        },
        "daily": {
            "time": d_times,
            "weather_code": [61, 2, 0, 80, 3, 1, 95],
            "temperature_2m_max": [34.0, 35.1, 36.0, 33.2, 32.5, 34.8, 31.0],
            "temperature_2m_min": [24.0, 24.5, 25.0, 23.8, 23.1, 24.2, 22.9],
            "precipitation_sum": [2.4, 0.0, 0.0, 6.2, 0.5, 0.0, 12.0],
            "precipitation_probability_max": [65, 20, 10, 80, 35, 15, 90],
            "wind_speed_10m_max": [18.0, 14.0, 12.0, 22.0, 16.0, 13.0, 28.0],
        },
    }


def _mock_resp(payload: dict):
    resp = MagicMock()
    resp.json.return_value = payload
    resp.raise_for_status.return_value = None
    return resp


def test_open_meteo_24h_7day_i18n_refresh_and_stale_fallback(app, client):
    create_user("farmer", "weather_qa@test.local", district="Anand")
    login_as(client, "weather_qa@test.local", "TestPass@123")

    mock_payload = _sample_open_meteo_json()
    with patch("app.adapters.weather_adapter.requests.get", return_value=_mock_resp(mock_payload)) as mock_get:
        # First call fetches live Open-Meteo data
        w_en = get_weather_for_district("Anand", lang="en")
        assert w_en["available"] is True
        assert w_en["feels_like_c"] == 34.2
        assert w_en["rainfall_mm"] == 0.4
        assert len(w_en["hourly_forecast"]) == 24
        assert len(w_en["daily_forecast"]) == 7
        assert w_en["condition"] == "Slight Rain"
        assert mock_get.call_count == 1

        # Second call uses cache (localized without extra API hit!)
        w_hi = get_weather_for_district("Anand", lang="hi")
        assert w_hi["condition"] == "हल्की बारिश"
        assert mock_get.call_count == 1

        w_gu = get_weather_for_district("Anand", lang="gu")
        assert w_gu["condition"] == "હળવો વરસાદ"
        assert mock_get.call_count == 1

        # force_refresh bypasses cache
        w_ref = get_weather_for_district("Anand", lang="en", force_refresh=True)
        assert w_ref["available"] is True
        assert mock_get.call_count == 2

    # Provider outage serves cached stale data honestly
    with patch("app.adapters.weather_adapter.requests.get", side_effect=RuntimeError("timeout")):
        w_stale = get_weather_for_district("Anand", force_refresh=True, lang="en")
        assert w_stale["available"] is True
        assert w_stale["is_stale"] is True

        # No cache for GPS point => honest unavailable state
        w_unavail = get_weather_for_district(None, lat=21.17, lon=72.83)
        assert w_unavail["available"] is False

    # Weather page & JSON API render cleanly
    with patch("app.adapters.weather_adapter.requests.get", return_value=_mock_resp(mock_payload)):
        rw = client.get("/farmer/weather?lat=22.56&lon=72.93")
        assert rw.status_code == 200
        assert b"34.2" in rw.data
        api_r = client.get("/farmer/api/weather?district=Anand&refresh=1")
        assert api_r.status_code == 200
        data = api_r.get_json()
        assert len(data["weather"]["hourly_forecast"]) == 24
        assert len(data["weather"]["daily_forecast"]) == 7

    # Dashboard includes enhanced weather & nearby mandis
    with patch("app.adapters.weather_adapter.requests.get", return_value=_mock_resp(mock_payload)):
        rd = client.get("/farmer/dashboard")
        assert rd.status_code == 200
        assert b"Anand APMC" in rd.data


def test_wmo_localization_icons():
    label_en, icon = describe_wmo_code(95, "en")
    label_hi, _ = describe_wmo_code(95, "hi")
    label_gu, _ = describe_wmo_code(95, "gu")
    assert icon == "cloud-lightning"
    assert label_en and label_hi and label_gu


def test_apmc_dataset_matching_and_nearby_distance(app, client):
    dataset = load_apmc_dataset()
    assert len(dataset) >= 35

    matched = match_mandi_location("Anand(Veg,Yard)", "Anand", "Gujarat")
    assert matched is not None and matched["slug"] == "anand-apmc"

    # Unconfigured API key returns honest status and never inserts fake prices
    st = sync_mandi_prices_with_status(api_key="", state="Gujarat")
    assert st["configured"] is False
    assert st["synced"] is False
    assert MandiPriceCache.query.count() == 0

    # Mock official AGMARKNET response and verify deduplicated upsert
    today_str = datetime.now(timezone.utc).strftime("%d/%m/%Y")
    old_str = (datetime.now(timezone.utc) - timedelta(days=5)).strftime("%Y-%m-%d")
    ag_payload = {
        "records": [
            {
                "state": "Gujarat",
                "district": "Anand",
                "market": "Anand(Veg,Yard)",
                "commodity": "Tomato",
                "variety": "Local",
                "min_price": "1200",
                "max_price": "1800",
                "modal_price": "1500",
                "arrival_date": today_str,
            },
            {
                "state": "Gujarat",
                "district": "Mehsana",
                "market": "Unjha",
                "commodity": "Cumin Seed(Jeera)",
                "variety": "Bold",
                "min_price": "22000",
                "max_price": "25000",
                "modal_price": "23500",
                "arrival_date": old_str,
            },
        ]
    }
    with patch("app.adapters.mandi_adapter.requests.get", return_value=_mock_resp(ag_payload)):
        s1 = sync_mandi_prices_with_status(api_key="test-key", state="Gujarat", force_refresh=True)
        s2 = sync_mandi_prices_with_status(api_key="test-key", state="Gujarat", force_refresh=True)
        assert s1["synced"] is True
        assert s2["synced"] is True
        assert MandiPriceCache.query.count() == 2
        assert MandiPriceHistory.query.count() == 2

    assert is_record_outdated(old_str) is True
    assert is_record_outdated(datetime.now(timezone.utc).strftime("%Y-%m-%d")) is False

    # Distance calculation works with GPS coordinates and is None without coords
    near = get_nearby_mandis(user_lat=22.5645, user_lon=72.9289, state="Gujarat", max_results=5)
    assert near[0]["slug"] == "anand-apmc"
    assert near[0]["distance_km"] == 0.0
    assert near[0]["prices"][0]["modal_price"] == 1500.0

    no_coords = get_nearby_mandis(state="Gujarat", max_results=5)
    assert all(item["distance_km"] is None for item in no_coords)

    # Individual mandi detail + market page + JSON API
    detail = get_mandi_detail("anand-apmc", user_lat=22.5645, user_lon=72.9289)
    assert detail is not None and len(detail["prices"]) == 1

    rm = client.get("/market?state=Gujarat&lat=22.5645&lon=72.9289&commodity=Tomato")
    assert rm.status_code == 200
    assert b"Anand APMC" in rm.data
    assert b"1500" in rm.data

    rd = client.get("/market/mandi/anand-apmc?lat=22.5645&lon=72.9289")
    assert rd.status_code == 200
    assert b"Tomato" in rd.data
    assert b"1500" in rd.data

    ra = client.get("/api/mandis/nearby?lat=22.5645&lon=72.9289&state=Gujarat")
    assert ra.status_code == 200
    j = ra.get_json()
    assert j["has_location"] is True
    assert j["mandis"][0]["slug"] == "anand-apmc"

    assert client.get("/market/mandi/nonexistent-mandi").status_code == 404


def test_agmarknet_api_sync_cases_and_filters(app, client):
    import requests as _req
    from app.adapters.mandi_adapter import sync_mandi_prices_with_status

    def _resp(status_code=200, json_data=None, json_err=False):
        r = MagicMock()
        r.status_code = status_code
        r.ok = 200 <= status_code < 300
        if json_err:
            r.json.side_effect = ValueError("bad json")
        else:
            r.json.return_value = json_data or {}
        return r

    with app.app_context():
        # 1. Valid records (mixed lowercase & TitleCase fields)
        valid_payload = {
            "total": 2,
            "records": [
                {
                    "state": "Gujarat",
                    "district": "Anand",
                    "market": "Anand APMC",
                    "commodity": "Cotton",
                    "variety": "Shankar-6",
                    "arrival_date": "30/12/2026",
                    "min_price": "6800",
                    "max_price": "7400",
                    "modal_price": "7150",
                },
                {
                    "State": "Gujarat",
                    "District": "Rajkot",
                    "Market": "Gondal APMC",
                    "Commodity": "Groundnut",
                    "Variety": "Bold",
                    "Arrival_Date": "30/12/2026",
                    "Min_Price": "5500",
                    "Max_Price": "6200",
                    "Modal_Price": "5900",
                },
            ],
        }
        with patch("app.adapters.mandi_adapter.requests.get", return_value=_resp(200, valid_payload)):
            res = sync_mandi_prices_with_status("valid_key_123", state="Gujarat", district="Anand", commodity="Cotton", force_refresh=True)
        assert res["synced"] is True
        assert res["record_count"] == 2
        assert res["error"] is None

        # 2. Zero records
        with patch("app.adapters.mandi_adapter.requests.get", return_value=_resp(200, {"records": []})):
            res_empty = sync_mandi_prices_with_status("valid_key_123", state="Gujarat", district="Kutch", force_refresh=True)
        assert res_empty["synced"] is False
        assert "No matching live records" in res_empty["error"]

        # 3. Invalid API key (403)
        with patch("app.adapters.mandi_adapter.requests.get", return_value=_resp(403, {"error": "Key not authorised"})):
            res_403 = sync_mandi_prices_with_status("bad_key", state="Gujarat", force_refresh=True)
        assert res_403["synced"] is False
        assert "403" in res_403["error"]

        # 4. Unavailable resource (404 primary & fallback)
        with patch("app.adapters.mandi_adapter.requests.get", return_value=_resp(404)):
            res_404 = sync_mandi_prices_with_status("valid_key_123", state="Gujarat", force_refresh=True)
        assert res_404["synced"] is False
        assert "404" in res_404["error"]

        # 5. Timeout
        with patch("app.adapters.mandi_adapter.requests.get", side_effect=_req.Timeout("timed out")):
            res_to = sync_mandi_prices_with_status("valid_key_123", state="Gujarat", force_refresh=True)
        assert res_to["synced"] is False
        assert "timed out" in res_to["error"].lower()

    # 6 & 7. Gujarat district & commodity filters on /market
    r_filt = client.get("/market?state=Gujarat&district=Anand&commodity=Cotton")
    assert r_filt.status_code == 200
    assert b"Cotton" in r_filt.data
    assert b"7150" in r_filt.data

