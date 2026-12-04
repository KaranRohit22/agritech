"""Explainable Smart Crop Recommendation service with explicit input provenance (#10)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CropRule:
    key: str
    names: dict[str, str]
    seasons: tuple[str, ...]
    soils: tuple[str, ...]
    ph_range: tuple[float, float]
    water_needs: tuple[str, ...]
    notes: dict[str, str]


CROP_CATALOG: list[CropRule] = [
    CropRule(
        key="cotton",
        names={"en": "Cotton (Kapas)", "hi": "कपास", "gu": "કપાસ"},
        seasons=("kharif",),
        soils=("black", "alluvial", "loamy"),
        ph_range=(6.0, 8.2),
        water_needs=("moderate", "adequate"),
        notes={
            "en": "Suited to deep black cotton or well-drained alluvial soils with warm growing season.",
            "hi": "गहरी काली या अच्छी जल निकासी वाली दोमट मिट्टी और गर्म मौसम के लिए उपयुक्त।",
            "gu": "કાળી અને સારા નિતારવાળી ગોરાડુ જમીન તથા ગરમ ખરીફ ઋતુ માટે અનુકૂળ.",
        },
    ),
    CropRule(
        key="groundnut",
        names={"en": "Groundnut", "hi": "मूंगफली", "gu": "મગફળી"},
        seasons=("kharif", "summer"),
        soils=("sandy", "loamy", "red", "black"),
        ph_range=(6.0, 7.5),
        water_needs=("low", "moderate"),
        notes={
            "en": "Prefers friable sandy-loam soils to support pegging and clean pod development.",
            "hi": "फली विकास के लिए भुरभुरी बलुई दोमट मिट्टी और अच्छी जल निकासी आवश्यक है।",
            "gu": "ડોડવા સારી રીતે બેસે તે માટે ભુરભુરી રેતાળ-ગોરાડુ જમીન શ્રેષ્ઠ છે.",
        },
    ),
    CropRule(
        key="wheat",
        names={"en": "Wheat", "hi": "गेहूँ", "gu": "ઘઉં"},
        seasons=("rabi",),
        soils=("alluvial", "loamy", "clay", "black"),
        ph_range=(6.0, 7.8),
        water_needs=("moderate", "adequate"),
        notes={
            "en": "Cool rabi winter temperatures support tillering and grain filling with timely irrigation.",
            "hi": "रबी की ठंडी जलवायु और समय पर सिंचाई गेहूँ के कल्ले और दाने भरने में मदद करती है।",
            "gu": "શિયાળુ રવિ ઠંડું વાતાવરણ અને સમયસર પિયત ઘઉંના પાક માટે ઉત્તમ છે.",
        },
    ),
    CropRule(
        key="cumin",
        names={"en": "Cumin (Jeera)", "hi": "जीरा", "gu": "જીરું"},
        seasons=("rabi",),
        soils=("sandy", "loamy", "alluvial"),
        ph_range=(6.5, 8.0),
        water_needs=("low", "moderate"),
        notes={
            "en": "Requires dry, cool weather and well-drained sandy-loam soils; sensitive to excess moisture.",
            "hi": "सूखे, ठंडे मौसम और हल्की दोमट मिट्टी के लिए उपयुक्त; अधिक नमी से बचें।",
            "gu": "સૂકા અને ઠંડા વાતાવરણ તથા હળવી ગોરાડુ જમીન માટે અનુકૂળ; વધુ ભેજ ટાળવો.",
        },
    ),
    CropRule(
        key="tomato",
        names={"en": "Tomato", "hi": "टमाटर", "gu": "ટામેટા"},
        seasons=("kharif", "rabi", "summer"),
        soils=("loamy", "alluvial", "sandy", "red"),
        ph_range=(6.0, 7.2),
        water_needs=("moderate", "adequate"),
        notes={
            "en": "Needs well-drained fertile soil, staking, and regular scouting for blight during humid weeks.",
            "hi": "उपजाऊ जल-निकासी वाली मिट्टी और नमी वाले मौसम में झुलसा रोग की नियमित जांच आवश्यक है।",
            "gu": "સારા નિતારવાળી ફળદ્રુપ જમીન અને ભેજવાળા સમયમાં રોગની નિયમિત તપાસ જરૂરી છે.",
        },
    ),
    CropRule(
        key="bajra",
        names={"en": "Pearl Millet (Bajra)", "hi": "बाजरा", "gu": "બાજરી"},
        seasons=("kharif", "summer"),
        soils=("sandy", "loamy", "alluvial"),
        ph_range=(6.0, 8.0),
        water_needs=("low", "moderate"),
        notes={
            "en": "Drought-resilient cereal suited to low-to-moderate rainfall and light soils.",
            "hi": "कम से मध्यम वर्षा और हल्की मिट्टी में सूखा-सहनशील उपयुक्त फसल।",
            "gu": "ઓછાથી મધ્યમ વરસાદ અને હળવી જમીનમાં ટકાઉ પાક.",
        },
    ),
    CropRule(
        key="paddy",
        names={"en": "Paddy (Rice)", "hi": "धान", "gu": "ડાંગર"},
        seasons=("kharif",),
        soils=("clay", "alluvial", "loamy"),
        ph_range=(5.5, 7.2),
        water_needs=("adequate", "high"),
        notes={
            "en": "Requires high water availability and moisture-retentive clay or heavy alluvial soils.",
            "hi": "अधिक पानी की उपलब्धता और नमी रोकने वाली चिकनी/दोमट मिट्टी की आवश्यकता होती है।",
            "gu": "વધુ પાણીની ઉપલબ્ધતા અને ભેજ જાળવી રાખતી કાંપવાળી/ચિકણી જમીન જરૂરી છે.",
        },
    ),
]


def recommend_crops(inputs: dict[str, Any], input_sources: dict[str, str], lang: str = "en") -> dict[str, Any]:
    season = (inputs.get("season") or "kharif").strip().lower()
    soil = (inputs.get("soil_type") or "loamy").strip().lower()
    water = (inputs.get("water_availability") or "moderate").strip().lower()
    ph = inputs.get("ph")
    n_val = inputs.get("nitrogen")
    p_val = inputs.get("phosphorus")
    k_val = inputs.get("potassium")
    preferred = (inputs.get("preferred_crop") or "").strip().lower()

    scored: list[dict[str, Any]] = []
    for crop in CROP_CATALOG:
        score = 40
        reasons: list[str] = []

        if season in crop.seasons:
            score += 25
            reasons.append(f"Season match ({season})")
        if any(s in soil for s in crop.soils):
            score += 18
            reasons.append(f"Soil compatibility ({soil})")
        if water in crop.water_needs:
            score += 12
            reasons.append(f"Water fit ({water})")
        if ph is not None:
            if crop.ph_range[0] <= ph <= crop.ph_range[1]:
                score += 10
                reasons.append(f"Soil pH {ph} within {crop.ph_range[0]}–{crop.ph_range[1]}")
            else:
                score -= 10
                reasons.append(f"Soil pH {ph} outside ideal {crop.ph_range[0]}–{crop.ph_range[1]}")
        if preferred and preferred in (crop.key, crop.names["en"].lower()):
            score += 5
            reasons.append("Matches farmer preference")

        scored.append(
            {
                "crop_key": crop.key,
                "crop_name": crop.names.get(lang, crop.names["en"]),
                "suitability_score": max(10, min(98, score)),
                "reasons": reasons,
                "growing_note": crop.notes.get(lang, crop.notes["en"]),
            }
        )

    scored.sort(key=lambda item: item["suitability_score"], reverse=True)

    limitations: list[str] = []
    if any(v == "simulated" for v in input_sources.values()):
        limitations.append("One or more soil/weather inputs are marked Simulated rather than lab-measured.")
    if ph is None or n_val is None or p_val is None or k_val is None:
        limitations.append("Missing soil test values (pH/N/P/K) reduce recommendation precision; get a Soil Health Card test before major fertilizer investment.")
    limitations.append("Suitability scores indicate agronomic fit only and do not guarantee yield or market profit.")

    return {
        "suggestions": scored[:4],
        "input_sources": input_sources,
        "limitations": limitations,
    }

