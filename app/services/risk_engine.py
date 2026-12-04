"""Weather-Based Farming Alerts (#15) and Disease Risk & Early Warning Engine (#9)."""

from __future__ import annotations

from typing import Any

from flask import url_for

from app.models.agriculture import DiseaseAnalysis
from app.models.user import FarmCrop, User
from app.services.notifications import create_notification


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


def assess_disease_risk(
    user: User,
    weather: dict[str, Any],
    active_crops: list[FarmCrop],
    recent_scans: list[DiseaseAnalysis],
    lang: str = "en",
    dispatch_notifications: bool = True,
) -> dict[str, Any]:
    """Compute crop disease risk score & early warnings from weather + active crops + scan history."""
    triggers: list[str] = []
    risk_points = 0

    humidity = weather.get("humidity_pct") if weather.get("available") else None
    temp = weather.get("temperature_c") if weather.get("available") else None
    rain_prob = weather.get("precip_probability") if weather.get("available") else None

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

    crop_names = [c.crop_name for c in active_crops]
    if any(c.lower() in {"tomato", "potato", "cotton", "wheat", "paddy"} for c in crop_names):
        risk_points += 15
        triggers.append(f"Susceptible active crops: {', '.join(crop_names[:3])}")

    if any(s.status in ("identified", "demo") and s.predicted_class != "healthy_leaf" for s in recent_scans[:3]):
        risk_points += 20
        triggers.append("Recent disease detection recorded in your field history")

    if risk_points >= 65:
        level = "high"
    elif risk_points >= 35:
        level = "moderate"
    else:
        level = "low"

    advice = {
        "low": {
            "en": "Maintain routine weekly field scouting and keep irrigation balanced.",
            "hi": "सप्ताह में एक बार खेत का नियमित निरीक्षण और संतुलित सिंचाई जारी रखें।",
            "gu": "અઠવાડિયે એકવાર ખેતરનું નિરીક્ષણ અને સંતુલિત પિયત જાળવો.",
        },
        "moderate": {
            "en": "Inspect lower foliage every 2–3 days, improve airflow, and upload a photo if spots appear.",
            "hi": "हर 2–3 दिन में निचली पत्तियों की जांच करें और धब्बे दिखने पर तुरंत फोटो स्कैन करें।",
            "gu": "દર 2–3 દિવસે નીચેના પાંદડા તપાસો અને ડાઘ દેખાય તો તરત ફોટો સ્કેન કરો.",
        },
        "high": {
            "en": "High blight/rust favorable conditions detected. Scout fields immediately, isolate affected leaves, and consult your local KVK before spraying.",
            "hi": "रोग फैलने की उच्च अनुकूल परिस्थितियाँ हैं। तुरंत निरीक्षण करें और किसी छिड़काव से पहले KVK विशेषज्ञ से सलाह लें।",
            "gu": "રોગ ફેલાવા માટે વધુ અનુકૂળ સ્થિતિ છે. તરત નિરીક્ષણ કરો અને કોઈ દવા છાંટતા પહેલાં KVK નિષ્ણાતની સલાહ લો.",
        },
    }[level].get(lang, "Inspect your field regularly.")

    weather_alerts = evaluate_weather_alerts(weather, lang=lang)

    if dispatch_notifications:
        if level in ("moderate", "high"):
            create_notification(
                user_id=user.id,
                category="disease_risk",
                severity="high" if level == "high" else "warning",
                title=f"Disease Risk ({level.title()}) — {user.district or 'Farm'}",
                message=advice,
                link_url=url_for("farmer.risk_warnings"),
                source_label=weather.get("provider", "AgriTech Risk Engine"),
                is_demo=bool(weather.get("is_demo") or user.is_demo),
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
                )

    return {
        "level": level,
        "score": min(100, risk_points),
        "triggers": triggers,
        "advice": advice,
        "weather_alerts": weather_alerts,
        "weather_available": bool(weather.get("available")),
        "is_demo": bool(weather.get("is_demo")),
    }

