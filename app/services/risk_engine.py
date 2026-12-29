"""Weather-Based Farming Alerts (#15) and Disease Risk & Early Warning Engine (#9)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from flask import url_for

from app.extensions import db
from app.models.agriculture import DiseaseAnalysis, DiseaseRiskAlert
from app.models.user import FarmCrop, User
from app.services.notifications import create_notification
from app.services.treatment_kb import lookup_disease_guidance


def evaluate_weather_alerts(weather: dict[str, Any], lang: str = "en") -> list[dict[str, str]]:
    """Derive transparent weather-based farming alerts from weather data."""
    if not weather or not weather.get("available"):
        return []

    alerts: list[dict[str, str]] = []
    temp = weather.get("temperature_c")
    humidity = weather.get("humidity_pct")
    rain_prob = weather.get("precip_probability")
    wind = weather.get("wind_kmh")

    if rain_prob is not None and rain_prob >= 55:
        alerts.append(
            {
                "code": "rain_spray_hold",
                "severity": "warning",
                "title": {
                    "en": "High Rain Probability — Pause Spraying & Check Drainage",
                    "hi": "उच्च वर्षा संभावना — छिड़काव रोकें और जल निकासी जांचें",
                    "gu": "વધુ વરસાદની શક્યતા — છંટકાવ ટાળો અને પાણી નિકાલ તપાસો",
                }.get(lang, "High Rain Probability"),
                "message": {
                    "en": f"Forecast precipitation probability is {rain_prob}%. Avoid foliar sprays to prevent runoff and inspect field drainage.",
                    "hi": f"वर्षा की संभावना {rain_prob}% है। छिड़काव टालें और खेत में जल निकासी सुनिश्चित करें।",
                    "gu": f"વરસાદની શક્યતા {rain_prob}% છે. પાંદડા પર છંટકાવ ટાળો અને ખેતરનો નિતાર સાફ રાખો.",
                }.get(lang, f"Rain probability: {rain_prob}%"),
            }
        )

    if temp is not None and temp >= 38.0:
        alerts.append(
            {
                "code": "heat_stress",
                "severity": "high",
                "title": {
                    "en": "High Heat Stress Advisory",
                    "hi": "उच्च ताप तनाव चेतावनी",
                    "gu": "વધુ ગરમી તાણ ચેતવણી",
                }.get(lang, "Heat Stress Advisory"),
                "message": {
                    "en": f"Observed/forecast temperature is {temp}°C. Prefer early-morning or evening irrigation for sensitive crops.",
                    "hi": f"तापमान {temp}°C है। संवेदनशील फसलों की सिंचाई सुबह या शाम को करें।",
                    "gu": f"તાપમાન {temp}°C છે. સંવેદનશીલ પાકને વહેલી સવારે કે સાંજે પિયત આપો.",
                }.get(lang, f"Temperature: {temp}°C"),
            }
        )

    if wind is not None and wind >= 25.0:
        alerts.append(
            {
                "code": "high_wind",
                "severity": "warning",
                "title": {
                    "en": "Strong Wind Advisory — Avoid Drift-Prone Spraying",
                    "hi": "तेज़ हवा चेतावनी — छिड़काव से बचें",
                    "gu": "તેજ પવન ચેતવણી — છંટકાવ ટાળો",
                }.get(lang, "Strong Wind Advisory"),
                "message": {
                    "en": f"Wind speed is {wind} km/h. Spraying may cause chemical drift; wait for calmer conditions.",
                    "hi": f"हवा की गति {wind} km/h है। हवा शांत होने पर ही छिड़काव करें।",
                    "gu": f"પવનની ઝડપ {wind} km/h છે. પવન શાંત થાય ત્યારે જ છંટકાવ કરો.",
                }.get(lang, f"Wind: {wind} km/h"),
            }
        )

    if humidity is not None and humidity >= 80 and temp is not None and 18 <= temp <= 32:
        alerts.append(
            {
                "code": "humid_foliar",
                "severity": "info",
                "title": {
                    "en": "Humid Canopy Conditions",
                    "hi": "उच्च आर्द्रता की स्थिति",
                    "gu": "વધુ ભેજવાળું વાતાવરણ",
                }.get(lang, "Humid Canopy Conditions"),
                "message": {
                    "en": f"Humidity is {humidity}% at {temp}°C. Scout lower leaves for early fungal spots.",
                    "hi": f"{temp}°C पर आर्द्रता {humidity}% है। निचली पत्तियों पर फफूंद के लक्षण देखें।",
                    "gu": f"{temp}°C તાપમાને {humidity}% ભેજ છે. નીચેના પાંદડા પર ફૂગના ડાઘ તપાસો.",
                }.get(lang, f"Humidity {humidity}%"),
            }
        )

    return alerts


def _score_disease_environment(
    disease_key: str,
    humidity: float | None,
    temp: float | None,
    rain_prob: float | None,
    wind: float | None,
    matching_crop_active: bool,
) -> tuple[int, list[str]]:
    """Compute environmental spread risk (0-100) for a specific confirmed disease (independent of AI confidence)."""
    pts = 10  # Base presence of confirmed inoculum in field
    reasons: list[str] = []

    is_viral = any(k in disease_key for k in ("virus", "mosaic", "leafroll"))
    is_mildew = "mildew" in disease_key

    if is_viral:
        if temp is not None and 22 <= temp <= 34:
            pts += 30
            reasons.append(f"Warm temperature ({temp}°C) favors aphid/whitefly vector activity")
        if humidity is not None and 40 <= humidity <= 75:
            pts += 15
            reasons.append(f"Moderate humidity ({humidity}%) supports vector survival")
        if rain_prob is not None and rain_prob < 35:
            pts += 15
            reasons.append(f"Low rain probability ({rain_prob}%) allows vector movement")
    elif is_mildew:
        if temp is not None and 16 <= temp <= 28:
            pts += 25
            reasons.append(f"Mild temperature ({temp}°C) favors powdery mildew sporulation")
        if humidity is not None and 45 <= humidity <= 80:
            pts += 25
            reasons.append(f"Humidity ({humidity}%) favors surface mildew growth")
        if rain_prob is not None and rain_prob < 40:
            pts += 10
            reasons.append("Dry-humid cycle favors conidia dispersal")
    else:
        # Fungal/oomycete foliar diseases (blight, blast, rust, spot)
        if humidity is not None and humidity >= 75:
            pts += 35
            reasons.append(f"High humidity ({humidity}%) strongly favors fungal infection")
        elif humidity is not None and humidity >= 60:
            pts += 20
            reasons.append(f"Moderate humidity ({humidity}%) supports spore germination")
        if temp is not None and 18 <= temp <= 32:
            pts += 20
            reasons.append(f"Favorable pathogen temperature ({temp}°C)")
        if rain_prob is not None and rain_prob >= 50:
            pts += 20
            reasons.append(f"High rain probability ({rain_prob}%) increases splash spread")
        if wind is not None and wind >= 18 and "rust" in disease_key:
            pts += 10
            reasons.append(f"Wind ({wind} km/h) accelerates airborne rust spore spread")

    if matching_crop_active:
        pts += 15
        reasons.append("Susceptible host crop is currently active on farm")

    return min(100, pts), reasons


def _level_from_score(score: int) -> str:
    if score >= 80:
        return "critical"
    if score >= 60:
        return "high"
    if score >= 35:
        return "moderate"
    return "low"


def assess_disease_risk(
    user: User,
    weather: dict[str, Any],
    active_crops: list[FarmCrop],
    recent_scans: list[DiseaseAnalysis],
    lang: str = "en",
    dispatch_notifications: bool = True,
) -> dict[str, Any]:
    """Compute crop disease risk score & persisted early warnings from weather + active crops + confirmed scans."""
    triggers: list[str] = []
    risk_points = 0
    weather_available = bool(weather and weather.get("available"))

    humidity = weather.get("humidity_pct") if weather_available else None
    temp = weather.get("temperature_c") if weather_available else None
    rain_prob = weather.get("precip_probability") if weather_available else None
    wind = weather.get("wind_kmh") if weather_available else None

    if weather_available:
        if humidity is not None and humidity >= 75:
            risk_points += 35
            triggers.append(f"High humidity ({humidity}%)")
        elif humidity is not None and humidity >= 60:
            risk_points += 20
            triggers.append(f"Moderate humidity ({humidity}%)")

        if temp is not None and 20 <= temp <= 32:
            risk_points += 20
            triggers.append(f"Favorable pathogen temperature ({temp}°C)")

        if rain_prob is not None and rain_prob >= 50:
            risk_points += 20
            triggers.append(f"Rain splash probability ({rain_prob}%)")

    crop_names = [c.crop_name for c in active_crops if c.crop_name]
    if any(c.lower() in {"tomato", "potato", "cotton", "wheat", "paddy", "rice"} for c in crop_names):
        risk_points += 15
        triggers.append(f"Susceptible active crops: {', '.join(crop_names[:3])}")

    confirmed_scans = [
        s for s in recent_scans
        if s.status in ("identified", "demo")
        and s.predicted_class
        and "healthy" not in s.predicted_class.lower()
    ]
    if confirmed_scans:
        risk_points += 15
        triggers.append("Confirmed disease detection in recent field scans (environmental spread evaluated separately from AI confidence)")

    insufficient_data = (not weather_available) and (not confirmed_scans) and (not crop_names)
    level = _level_from_score(min(100, risk_points))

    advice_map = {
        "low": {
            "en": "Maintain routine weekly field scouting and keep irrigation balanced.",
            "hi": "सप्ताह में एक बार खेत का नियमित निरीक्षण और संतुलित सिंचाई जारी रखें।",
            "gu": "અઠવાડિયે એકવાર ખેતરનું નિરીક્ષણ અને સંતુલિત પિયત જાળવો.",
        },
        "moderate": {
            "en": "Inspect lower foliage every 2–3 days, improve airflow, and upload a photo if new spots appear.",
            "hi": "हर 2–3 दिन में निचली पत्तियों की जांच करें और धब्बे दिखने पर तुरंत फोटो स्कैन करें।",
            "gu": "દર 2–3 દિવસે નીચેના પાંદડા તપાસો અને ડાઘ દેખાય તો તરત ફોટો સ્કેન કરો.",
        },
        "high": {
            "en": "High disease-favorable conditions detected. Scout fields immediately, isolate affected leaves, and consult your local KVK before spraying.",
            "hi": "रोग फैलने की उच्च अनुकूल परिस्थितियाँ हैं। तुरंत निरीक्षण करें और किसी छिड़काव से पहले KVK विशेषज्ञ से सलाह लें।",
            "gu": "રોગ ફેલાવા માટે વધુ અનુકૂળ સ્થિતિ છે. તરત નિરીક્ષણ કરો અને કોઈ દવા છાંટતા પહેલાં KVK નિષ્ણાતની સલાહ લો.",
        },
        "critical": {
            "en": "Critical outbreak risk: active confirmed disease combined with highly favorable weather. Isolate affected plots immediately and contact your local KVK today.",
            "hi": "गंभीर प्रकोप जोखिम: पुष्ट रोग और अत्यधिक अनुकूल मौसम। प्रभावित हिस्से को तुरंत अलग करें और आज ही KVK विशेषज्ञ से संपर्क करें।",
            "gu": "ગંભીર રોગ ફેલાવાનું જોખમ: પુષ્ટિ થયેલ રોગ અને અત્યંત અનુકૂળ હવામાન. અસરગ્રસ્ત ભાગ તાત્કાલિક અલગ કરો અને આજે જ KVK નો સંપર્ક કરો.",
        },
    }
    advice = advice_map[level].get(lang, advice_map[level]["en"])
    weather_alerts = evaluate_weather_alerts(weather, lang=lang)

    # Persist per-disease DiseaseRiskAlert records when sufficient data exists (confirmed scan + weather or active crop)
    persisted_alerts: list[DiseaseRiskAlert] = []
    if confirmed_scans and (weather_available or crop_names):
        seen_keys: set[str] = set()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        weather_factors = {
            "temperature_c": temp,
            "humidity_pct": humidity,
            "precip_probability": rain_prob,
            "wind_kmh": wind,
            "location": user.district,
            "weather_available": weather_available,
        }
        for scan in confirmed_scans:
            dkey = scan.predicted_class.strip().lower()
            if dkey in seen_keys:
                continue
            seen_keys.add(dkey)
            guidance = lookup_disease_guidance(dkey, lang)
            dname = guidance["disease_name"] if guidance else dkey.replace("_", " ").title()
            crop_guess = guidance.get("crop_name") if guidance else None
            matched_crop = next(
                (c for c in active_crops if crop_guess and crop_guess.lower().split("/")[0].strip() in (c.crop_name or "").lower()),
                active_crops[0] if active_crops else None,
            )
            crop_label = matched_crop.crop_name if matched_crop else (crop_guess or "Farm Crop")

            d_score, d_reasons = _score_disease_environment(
                dkey,
                humidity=humidity,
                temp=temp,
                rain_prob=rain_prob,
                wind=wind,
                matching_crop_active=matched_crop is not None,
            )
            d_level = _level_from_score(d_score)
            reason_text = "; ".join(d_reasons) if d_reasons else "Confirmed detection recorded; live weather data unavailable for environmental multiplier."
            preventive = guidance["prevention"] if guidance else advice_map[d_level].get(lang, advice_map[d_level]["en"])

            existing_alert = (
                DiseaseRiskAlert.query.filter_by(user_id=user.id, disease_key=dkey, status="active")
                .order_by(DiseaseRiskAlert.updated_at.desc())
                .first()
            )
            if existing_alert is not None:
                existing_alert.analysis_id = scan.id
                existing_alert.farm_crop_id = matched_crop.id if matched_crop else existing_alert.farm_crop_id
                existing_alert.disease_name = dname
                existing_alert.crop_name = crop_label
                existing_alert.risk_level = d_level
                existing_alert.risk_score = d_score
                existing_alert.reason = reason_text
                existing_alert.weather_factors_json = json.dumps(weather_factors)
                existing_alert.preventive_action = preventive
                existing_alert.updated_at = now
                alert_obj = existing_alert
            else:
                alert_obj = DiseaseRiskAlert(
                    user_id=user.id,
                    analysis_id=scan.id,
                    farm_crop_id=matched_crop.id if matched_crop else None,
                    disease_key=dkey,
                    disease_name=dname,
                    crop_name=crop_label,
                    risk_level=d_level,
                    risk_score=d_score,
                    reason=reason_text,
                    weather_factors_json=json.dumps(weather_factors),
                    preventive_action=preventive,
                    status="active",
                    is_demo=bool(scan.is_demo or user.is_demo),
                )
                db.session.add(alert_obj)
            persisted_alerts.append(alert_obj)

        # Keep overall risk score/level aligned with highest active confirmed disease risk
        if persisted_alerts:
            top_alert = max(persisted_alerts, key=lambda a: a.risk_score)
            if top_alert.risk_score > risk_points:
                risk_points = top_alert.risk_score
                level = top_alert.risk_level
                advice = advice_map[level].get(lang, advice)

    if dispatch_notifications and not insufficient_data:
        if level in ("moderate", "high", "critical"):
            top_name = persisted_alerts[0].disease_name if persisted_alerts else (user.district or "Farm")
            create_notification(
                user_id=user.id,
                category="disease_risk",
                severity="high" if level in ("high", "critical") else "warning",
                title=f"Disease Risk ({level.title()}) — {top_name}",
                message=advice,
                link_url=url_for("farmer.risk_warnings"),
                source_label=weather.get("provider", "AgriTech Risk Engine") if weather_available else "AgriTech Crop Risk Engine",
                is_demo=bool(weather.get("is_demo") or user.is_demo),
                dedupe_hours=12,
            )
        for wa in weather_alerts:
            if wa["severity"] in ("warning", "high"):
                create_notification(
                    user_id=user.id,
                    category="weather_alert",
                    severity=wa["severity"],
                    title=wa["title"],
                    message=wa["message"],
                    link_url=url_for("farmer.weather_view"),
                    source_label=weather.get("provider", "Weather Adapter"),
                    is_demo=bool(weather.get("is_demo") or user.is_demo),
                    dedupe_hours=12,
                )

    return {
        "level": level,
        "score": min(100, risk_points),
        "triggers": triggers,
        "advice": advice,
        "weather_alerts": weather_alerts,
        "alerts": persisted_alerts,
        "weather_available": weather_available,
        "insufficient_data": insufficient_data,
        "confirmed_count": len(confirmed_scans),
        "is_demo": bool(weather.get("is_demo")) if weather else False,
    }

