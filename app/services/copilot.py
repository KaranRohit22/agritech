"""AI Farm Copilot (#11) and Smart Farm Knowledge Assistant (#12)."""

from __future__ import annotations

import json
import os
from typing import Any

from app.extensions import db
from app.i18n import localized_field
from app.models.agriculture import CropRecommendation, DiseaseAnalysis, KnowledgeArticle, TreatmentPlan
from app.models.user import FarmCrop, User


STARTER_KNOWLEDGE_ARTICLES: list[dict[str, Any]] = [
    {
        "slug": "soil-health-card-sampling",
        "category": "soil",
        "crop_name": "General",
        "title_en": "How to collect a soil sample for Soil Health Card testing",
        "title_hi": "मृदा स्वास्थ्य कार्ड जांच के लिए मिट्टी का नमूना कैसे लें",
        "title_gu": "સોઇલ હેલ્થ કાર્ડ પરીક્ષણ માટે જમીનનો નમૂનો કેવી રીતે લેવો",
        "answer_en": "Collect 8–10 V-shaped sub-samples (15 cm deep) in a zig-zag pattern across a uniform field after removing surface litter, mix thoroughly in a clean bucket, quarter down to ~500 g, shade-dry, and submit to your nearest soil testing lab.",
        "answer_hi": "खेत के ऊपरी कचरे को हटाकर ज़िग-ज़ैग तरीके से 8–10 स्थानों से 15 सेमी गहराई तक V-आकार में मिट्टी लें, साफ बाल्टी में मिलाकर लगभग 500 ग्राम नमूना छाया में सुखाएँ और मृदा परीक्षण प्रयोगशाला में दें।",
        "answer_gu": "ખેતરની સપાટી પરનો કચરો દૂર કરી ઝિગ-ઝેગ રીતે 8–10 જગ્યાએથી 15 સેમી ઊંડાઈએથી માટી લો, સ્વચ્છ ડોલમાં ભેળવી આશરે 500 ગ્રામ નમૂનો છાંયડામાં સૂકવી નજીકની જમીન પરીક્ષણ લેબમાં આપો.",
        "source_reference": "Department of Agriculture & Farmers Welfare — Soil Health Card Manual",
    },
    {
        "slug": "tomato-blight-field-hygiene",
        "category": "pests",
        "crop_name": "Tomato",
        "title_en": "Preventing fungal leaf blight in tomato fields",
        "title_hi": "टमाटर के खेत में झुलसा रोग की रोकथाम",
        "title_gu": "ટામેટાના ખેતરમાં સુકારા / બ્લાઇટ રોગની અટકાયત",
        "answer_en": "Avoid overhead irrigation late in the afternoon, stake plants for airflow, apply organic straw mulch to reduce soil splash, rotate away from solanaceous crops for 2–3 seasons, and remove infected lower leaves carefully.",
        "answer_hi": "दोपहर बाद ऊपर से सिंचाई न करें, पौधों को सहारा दें ताकि हवा चले, मिट्टी की छींटें रोकने के लिए मल्चिंग करें और 2–3 सीजन का फसल चक्र अपनाएँ।",
        "answer_gu": "બપોર પછી ઉપરથી પિયત ન આપો, હવાની અવરજવર માટે છોડને ટેકો આપો, જમીનના છાંટા અટકાવવા મલ્ચિંગ કરો અને 2–3 ઋતુ સુધી પાક ફેરબદલી કરો.",
        "source_reference": "ICAR-IIVR Integrated Disease Management Guide",
    },
    {
        "slug": "seed-germination-test-home",
        "category": "seeds",
        "crop_name": "General",
        "title_en": "Simple rag-doll seed germination check before sowing",
        "title_hi": "बुवाई से पहले बीज अंकुरण जांच की सरल विधि",
        "title_gu": "વાવેતર પહેલાં બિયારણના ઉગાવાની સરળ ચકાસણી",
        "answer_en": "Place 100 random seeds evenly on a moist clean cotton cloth or newspaper, roll gently, keep damp in shade for 5–7 days, and count sprouted seeds. If germination is below 70–80%, adjust seed rate or consult the seed supplier.",
        "answer_hi": "100 बीज साफ गीले सूती कपड़े पर रखकर हल्के से लपेटें और 5–7 दिन छाया में नम रखें। अंकुरित बीजों की गिनती करें; यदि अंकुरण 70% से कम हो तो बीज दर या बीज स्रोत जांचें।",
        "answer_gu": "100 દાણા ભીના સ્વચ્છ સુતરાઉ કપડા પર મૂકી હળવેથી વીંટી 5–7 દિવસ છાંયડામાં ભેજવાળા રાખો. ઉગેલા દાણા ગણો; જો ઉગાવો 70% થી ઓછો હોય તો બિયારણ દર કે ગુણવત્તા તપાસો.",
        "source_reference": "State Agricultural University Seed Quality Extension Bulletin",
    },
    {
        "slug": "grain-moisture-storage-safety",
        "category": "storage",
        "crop_name": "Wheat",
        "title_en": "Safe post-harvest drying and storage for wheat and pulses",
        "title_hi": "गेहूँ और दालों के सुरक्षित भंडारण के नियम",
        "title_gu": "ઘઉં અને કઠોળના સુરક્ષિત સંગ્રહ માટે જરૂરી સાવચેતી",
        "answer_en": "Sun-dry harvested grain until moisture drops below ~12% before bagging, clean storage rooms thoroughly to remove old weevil residue, stack bags on wooden pallets away from damp walls, and inspect monthly.",
        "answer_hi": "भंडारण से पहले अनाज को ~12% से कम नमी तक सुखाएँ, गोदाम की सफाई करें, बोरियों को दीवारों से दूर लकड़ी के फट्टों पर रखें और हर महीने जांच करें।",
        "answer_gu": "સંગ્રહ પહેલાં અનાજને ~12% થી ઓછા ભેજ સુધી સૂકવો, ગોદામ સાફ કરો, કોથળા દીવાલથી દૂર લાકડાના પાટિયા પર રાખો અને દર મહિને તપાસ કરો.",
        "source_reference": "ICAR Post-Harvest Engineering & Storage Advisory",
    },
]


def ensure_starter_knowledge_articles() -> None:
    existing = {a.slug for a in KnowledgeArticle.query.with_entities(KnowledgeArticle.slug).all()}
    added = False
    for item in STARTER_KNOWLEDGE_ARTICLES:
        if item["slug"] not in existing:
            db.session.add(KnowledgeArticle(**item))
            added = True
    if added:
        db.session.commit()


def build_daily_copilot_plan(
    user: User,
    weather_info: dict[str, Any] | None,
    latest_scan: DiseaseAnalysis | None,
    latest_crop_rec: CropRecommendation | None,
    active_crops: list[FarmCrop] | None = None,
    active_plans: list[TreatmentPlan] | None = None,
    lang: str = "en",
) -> dict[str, Any]:
    """Generate a prioritized daily action plan strictly grounded in real/labeled context."""
    actions: list[dict[str, str]] = []
    missing_info: list[str] = []

    if active_plans:
        plan = active_plans[0]
        actions.append(
            {
                "priority": "High",
                "title": {
                    "en": f"Continue your active recovery checklist: {plan.title}",
                    "hi": f"अपनी सक्रिय उपचार योजना जारी रखें: {plan.title}",
                    "gu": f"તમારો સક્રિય રિકવરી પ્લાન ચાલુ રાખો: {plan.title}",
                }.get(lang, f"Continue recovery plan: {plan.title}"),
                "why": f"Active recovery plan created {plan.created_at.strftime('%Y-%m-%d')}.",
                "source": plan.source_reference,
            }
        )

    if latest_scan:
        if latest_scan.status in ("identified", "demo"):
            msg = {
                "en": f"Review recent screening ({latest_scan.predicted_class}) and verify leaves in your field before choosing any input.",
                "hi": f"हाल की जांच ({latest_scan.predicted_class}) की समीक्षा करें और किसी भी उपाय से पहले खेत में पत्तियों की जांच करें।",
                "gu": f"તાજેતરની તપાસ ({latest_scan.predicted_class}) તપાસો અને કોઈપણ દવા પહેલાં ખેતરમાં પાંદડાની ખરાઈ કરો.",
            }
            actions.append(
                {
                    "priority": "High",
                    "title": msg.get(lang, msg["en"]),
                    "why": f"Scan from {latest_scan.created_at.strftime('%Y-%m-%d %H:%M UTC')}.",
                    "source": f"Disease Analysis ({latest_scan.inference_mode})",
                }
            )
        else:
            msg = {
                "en": "Your last leaf upload was uncertain—retake a clear daylight photo or consult a local agriculture officer.",
                "hi": "आपकी पिछली पत्ती जांच अनिश्चित थी—दिन की रोशनी में साफ़ फोटो दोबारा लें या कृषि अधिकारी से मिलें।",
                "gu": "તમારો છેલ્લો ફોટો અનિશ્ચિત હતો—દિવસના પ્રકાશમાં ફરી સ્પષ્ટ ફોટો લો અથવા કૃષિ અધિકારીનો સંપર્ક કરો.",
            }
            actions.append(
                {
                    "priority": "Medium",
                    "title": msg.get(lang, msg["en"]),
                    "why": "Low-confidence screening requires visual confirmation.",
                    "source": "Disease Analysis",
                }
            )
    else:
        missing_info.append(
            {
                "en": "No plant disease scan recorded yet. Upload a leaf photo if you notice spots or wilting.",
                "hi": "अभी तक कोई पौध रोग जांच दर्ज नहीं है। लक्षण दिखने पर पत्ती की फोटो अपलोड करें।",
                "gu": "હજી કોઈ રોગ તપાસ નોંધાયેલ નથી. લક્ષણો દેખાય તો પાંદડાનો ફોટો અપलोड કરો.",
            }.get(lang, "No plant disease scan recorded yet.")
        )

    if weather_info and weather_info.get("available"):
        temp = weather_info.get("temperature_c")
        rain_prob = weather_info.get("precip_probability")
        provider = weather_info.get("provider", "Weather Provider")
        fetched = weather_info.get("fetched_at_str", "")
        if rain_prob is not None and rain_prob >= 50:
            title = {
                "en": f"Hold foliar spraying today ({rain_prob}% forecast precipitation) and clear field drainage channels.",
                "hi": f"आज छिड़काव टालें (वर्षा संभावना {rain_prob}%) और खेत में जल निकासी साफ रखें।",
                "gu": f"આજે છંટકાવ ટાળો ({rain_prob}% વરસાદની શક્યતા) અને ખેતરના પાણી નિકાલની નાળીઓ સાફ રાખો.",
            }
        else:
            title = {
                "en": f"Scout fields early morning ({temp}°C) and schedule irrigation only if topsoil moisture is low.",
                "hi": f"सुबह खेत का निरीक्षण करें (तापमान {temp}°C) और मिट्टी की नमी देखकर ही सिंचाई करें।",
                "gu": f"સવારે ખેતરનું નિરીક્ષણ કરો (તાપમાન {temp}°C) અને જમીનમાં ભેજ ઓછો હોય તો જ પિયત આપો.",
            }
        actions.append(
            {
                "priority": "Medium",
                "title": title.get(lang, title["en"]),
                "why": f"Weather ({weather_info.get('forecast_period', '24h')})"
                + (" — Stale cached data" if weather_info.get("is_stale") else ""),
                "source": f"{provider} ({fetched})",
            }
        )
    else:
        missing_info.append(
            {
                "en": "Live weather data is currently unavailable for your district.",
                "hi": "आपके ज़िले के लिए मौसम जानकारी अभी उपलब्ध नहीं है।",
                "gu": "તમારા જિલ્લા માટે હાલમાં હવામાન માહિતી ઉપલબ્ધ નથી.",
            }.get(lang, "Weather unavailable.")
        )

    if active_crops:
        crop_list = ", ".join(c.crop_name for c in active_crops[:3])
        actions.append(
            {
                "priority": "Normal",
                "title": {
                    "en": f"Track growth stage & moisture for active crops: {crop_list}.",
                    "hi": f"अपनी सक्रिय फसलों ({crop_list}) के विकास चरण और नमी की निगरानी करें।",
                    "gu": f"તમારા સક્રિય પાકો ({crop_list}) ની વૃદ્ધિ અવસ્થા અને ભેજની દેખરેખ રાખો.",
                }.get(lang, f"Monitor active crops: {crop_list}"),
                "why": "From your Crop Selection & Management records.",
                "source": "Farm Crop Records",
            }
        )
    else:
        missing_info.append(
            {
                "en": "Add active crops in Crop Management for crop-specific daily advice.",
                "hi": "फसल-विशिष्ट सलाह के लिए फसल प्रबंधन में अपनी सक्रिय फसलें जोड़ें।",
                "gu": "પાક મુજબ સલાહ માટે પાક વ્યવસ્થાપનમાં તમારા સક્રિય પાક ઉમેરો.",
            }.get(lang, "Add active crops.")
        )

    if latest_crop_rec:
        actions.append(
            {
                "priority": "Normal",
                "title": {
                    "en": f"Review your saved {latest_crop_rec.season or 'seasonal'} crop plan for {latest_crop_rec.district}.",
                    "hi": f"{latest_crop_rec.district} के लिए अपनी सहेजी गई फसल योजना की समीक्षा करें।",
                    "gu": f"{latest_crop_rec.district} માટે તમારી સાચવેલી પાક યોજના તપાસો.",
                }.get(lang, "Review saved crop plan."),
                "why": "Verify estimated/simulated inputs against a lab Soil Health Card before buying fertilizer.",
                "source": f"Crop Advisor ({latest_crop_rec.created_at.strftime('%Y-%m-%d')})",
            }
        )

    return {
        "actions": actions,
        "missing_info": missing_info,
        "district": user.district or "Gujarat",
        "primary_crop": user.farmer_profile.primary_crop if user.farmer_profile else None,
    }


def answer_knowledge_question(
    query: str,
    lang: str = "en",
    gemini_api_key: str = "",
) -> dict[str, Any]:
    """Answer farming questions strictly grounded in curated KnowledgeArticle entries (and optional Gemini)."""
    ensure_starter_knowledge_articles()
    cleaned = query.strip()
    articles = KnowledgeArticle.query.filter_by(is_active=True).all()

    raw_tokens = (tok.strip(".,?!;:\"'()[]{}") for tok in cleaned.lower().split())
    tokens = [tok for tok in raw_tokens if len(tok) > 2]
    scored_matches: list[tuple[int, KnowledgeArticle]] = []
    for art in articles:
        haystack = " ".join(
            filter(None, [art.category, art.crop_name, art.title_en, art.answer_en, art.title_hi, art.title_gu])
        ).lower()
        hits = sum(1 for t in tokens if t in haystack)
        if hits > 0:
            scored_matches.append((hits, art))

    scored_matches.sort(key=lambda pair: pair[0], reverse=True)
    matched_articles = [art for _, art in scored_matches[:3]]

    localized_matches = []
    for art in matched_articles:
        title, _ = localized_field(art, "title", lang)
        answer, fb = localized_field(art, "answer", lang)
        localized_matches.append(
            {
                "title": title,
                "answer": answer,
                "source_reference": art.source_reference,
                "category": art.category,
                "has_fallback": fb,
            }
        )

    llm_answer = None
    if gemini_api_key and cleaned:
        try:
            from google import genai

            lang_name = {"en": "English", "hi": "Hindi", "gu": "Gujarati"}.get(lang, "English")
            kb_context = "\n".join(f"- {m['title']}: {m['answer']}" for m in localized_matches) or "No matching local FAQ."
            prompt = (
                f"You are AgriTech Smart Farm Knowledge Assistant. Respond concisely in {lang_name}. "
                "NEVER invent pesticide chemical names, dosages, mixing ratios, live market prices, or weather data. "
                "If regulated chemical treatment is asked, tell the farmer to consult a qualified agronomist or KVK and follow official product labels.\n"
                f"Trusted reference context:\n{kb_context}\n\nFarmer question: {cleaned}"
            )
            client = genai.Client(api_key=gemini_api_key)
            for model_name in ("gemini-3.5-flash-lite", "gemini-2.5-flash"):
                try:
                    resp = client.models.generate_content(model=model_name, contents=prompt)
                    if getattr(resp, "text", None):
                        llm_answer = resp.text.strip()
                        break
                except Exception:
                    continue
        except Exception:
            llm_answer = None

    if llm_answer:
        return {
            "answer": llm_answer,
            "mode": "grounded_gemini",
            "sources": [m["source_reference"] for m in localized_matches] or ["AgriTech Curated Agronomy Guidelines"],
            "matches": localized_matches,
        }

    if localized_matches:
        top = localized_matches[0]
        return {
            "answer": top["answer"],
            "mode": "curated_kb",
            "sources": [m["source_reference"] for m in localized_matches],
            "matches": localized_matches,
        }

    fallback_msg = {
        "en": "No exact curated guide matched your question. Try keywords like 'soil sample', 'tomato blight', 'seed germination', or 'wheat storage', or consult your local Krishi Vigyan Kendra (KVK).",
        "hi": "आपके प्रश्न से सटीक संदर्भ नहीं मिला। 'soil', 'tomato blight', 'seed germination' या 'wheat storage' जैसे शब्दों से खोजें, या नज़दीकी KVK से परामर्श लें।",
        "gu": "તમારા પ્રશ્ન માટે ચોક્કસ માર્ગદર્શન મળ્યું નથી. 'soil', 'tomato blight', 'seed germination' કે 'wheat storage' વડે શોધો અથવા નજીકના KVK ની સલાહ લો.",
    }.get(lang, "No exact curated guide matched your question.")

    return {
        "answer": fallback_msg,
        "mode": "curated_kb",
        "sources": ["AgriTech Curated Knowledge Base"],
        "matches": [],
    }

