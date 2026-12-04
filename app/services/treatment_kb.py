"""Verified disease explanation (#7) and AI Treatment & Recovery Planner (#8)."""

from __future__ import annotations

import json
from typing import Any

from app.extensions import db
from app.i18n import localized_field
from app.models.agriculture import DiseaseAnalysis, DiseaseKnowledge, TreatmentPlan


STARTER_DISEASE_KB: list[dict[str, Any]] = [
    {
        "class_key": "tomato_early_blight",
        "crop_name": "Tomato",
        "disease_name_en": "Tomato — Early Blight",
        "disease_name_hi": "टमाटर — अगेती झुलसा (Early Blight)",
        "disease_name_gu": "ટામેટા — અગેતી સુકારો / અર્લી બ્લાઇટ",
        "summary_en": "A common fungal leaf-spot disease caused by Alternaria species that develops on older lower leaves during warm, humid weather.",
        "summary_hi": "यह अल्टरनेरिया फफूंद से होने वाला रोग है जो गर्म व नमी वाले मौसम में नीचे की पुरानी पत्तियों से शुरू होता है।",
        "summary_gu": "ગરમ અને ભેજવાળા વાતાવરણમાં નીચેના જૂના પાંદડાઓ પર અલ્ટરનેરિયા ફૂગથી થતો સામાન્ય રોગ છે.",
        "symptoms_en": "Dark brown circular spots with target-like concentric rings on older leaves, often surrounded by yellowing tissue.",
        "symptoms_hi": "पुरानी पत्तियों पर गोल गहरे भूरे धब्बे जिनमें छल्ले जैसे निशान दिखते हैं और आसपास पीलापन होता है।",
        "symptoms_gu": "જૂના પાંદડા પર ગોળ ઘેરા બદામી ડાઘ જેમાં વલયાકાર રેખાઓ અને આસપાસ પીળાશ દેખાય છે.",
        "immediate_steps_en": "Remove heavily spotted lower leaves carefully without shaking spores onto healthy foliage. Avoid overhead watering late in the day.",
        "immediate_steps_hi": "अधिक संक्रमित निचली पत्तियों को सावधानी से हटाएँ और शाम को ऊपर से पानी देने से बचें।",
        "immediate_steps_gu": "વધુ અસરગ્રસ્ત નીચેના પાંદડા સાવચેતીપૂર્વક દૂર કરો અને સાંજે ઉપરથી છંટકાવ પિયત ટાળો.",
        "prevention_en": "Use disease-free seed, follow crop rotation (2-3 years away from tomato/potato), space plants for airflow, and mulch soil to reduce splash.",
        "prevention_hi": "रोगमुक्त बीज बोएँ, फसल चक्र अपनाएँ, पौधों के बीच हवा के लिए उचित दूरी रखें और मल्चिंग करें।",
        "prevention_gu": "રોગમુક્ત બિયારણ વાપરો, પાક ફેરબદલી કરો, પૂરતી હવા માટે યોગ્ય અંતર રાખો અને મલ્ચિંગ કરો.",
        "verified_treatment_en": "For fungicide selection and label-approved dosage, consult your local Krishi Vigyan Kendra (KVK) or state agriculture officer based on crop stage.",
        "verified_treatment_hi": "सही फफूंदनाशी और अनुमोदित मात्रा की जानकारी के लिए नज़दीकी कृषि विज्ञान केंद्र (KVK) या कृषि अधिकारी से परामर्श लें।",
        "verified_treatment_gu": "યોગ્ય ફૂગનાશક અને માન્ય માત્રા માટે નજીકના કૃષિ વિજ્ઞાન કેન્દ્ર (KVK) અથવા કૃષિ અધિકારીની સલાહ લો.",
        "safety_warnings_en": "Never apply unregistered mixtures or exceed official label intervals before harvest. Wear protective gloves and mask during any approved spray.",
        "safety_warnings_hi": "अप्रमाणित रसायन न मिलाएँ और फसल कटाई से पहले प्रतीक्षा अवधि का पालन करें। छिड़काव में मास्क व दस्ताने पहनें।",
        "safety_warnings_gu": "બિનમાન્ય દવાઓનું મિશ્રણ ન કરો અને કાપણી પહેલાંની સુરક્ષિત અવધિનું પાલન કરો. છંટકાવ સમયે મોજા અને માસ્ક પહેરો.",
        "severity_guidance": "moderate",
        "source_reference": "ICAR-IIVR & State Agricultural University Plant Pathology Advisory",
    },
    {
        "class_key": "tomato_late_blight",
        "crop_name": "Tomato",
        "disease_name_en": "Tomato — Late Blight",
        "disease_name_hi": "टमाटर — पछेती झुलसा (Late Blight)",
        "disease_name_gu": "ટામેટા — પછેતી સુકારો / લેટ બ્લાઇટ",
        "summary_en": "Fast-spreading water-mold disease (Phytophthora infestans) favored by cool, wet, foggy weather.",
        "summary_hi": "ठंडे, गीले और कोहरे वाले मौसम में तेजी से फैलने वाला रोग।",
        "summary_gu": "ઠંડા, ભેજવાળા અને ધુમ્મસવાળા વાતાવરણમાં ઝડપથી ફેલાતો રોગ.",
        "symptoms_en": "Irregular water-soaked dark green to brown patches on leaves and stems with pale white fungal growth under leaves in high humidity.",
        "symptoms_hi": "पत्तियों व तनों पर पानी से भीगे गहरे धब्बे और नमी में पत्ती के नीचे सफेद फफूंद।",
        "symptoms_gu": "પાંદડા અને દાંડી પર પાણીથી ભીંજાયેલા ઘેરા ડાઘ અને ભેજમાં પાંદડાની નીચે સફેદ ફૂગ.",
        "immediate_steps_en": "Isolate or destroy severely blighted plants immediately to protect neighboring crops and notify local extension support.",
        "immediate_steps_hi": "अत्यधिक प्रभावित पौधों को तुरंत अलग कर नष्ट करें ताकि बाकी फसल बच सके।",
        "immediate_steps_gu": "વધુ અસરગ્રસ્ત છોડ તાત્કાલિક અલગ કરી નષ્ટ કરો જેથી બાકીનો પાક બચાવી શકાય.",
        "prevention_en": "Ensure good field drainage, avoid dense planting, and monitor regularly during cool humid spells.",
        "prevention_hi": "खेत में जल निकासी सही रखें और घनी बुवाई से बचें।",
        "prevention_gu": "ખેતરમાં પાણીના નિકાલની યોગ્ય વ્યવસ્થા રાખો અને ગીચ વાવેતર ટાળો.",
        "verified_treatment_en": "Seek urgent verification from a qualified agronomist/KVK for region-approved management matching official product labels.",
        "verified_treatment_hi": "क्षेत्रीय कृषि अधिकारी या KVK से तुरंत सलाह लेकर अनुमोदित प्रबंधन अपनाएँ।",
        "verified_treatment_gu": "કૃષિ અધિકારી અથવા KVK પાસેથી તાત્કાલિક માન્ય ઉપચાર માર્ગદર્શન મેળવો.",
        "safety_warnings_en": "Do not compost infected vines. Follow strict pre-harvest waiting periods on any approved input.",
        "safety_warnings_hi": "संक्रमित पौधों की खाद न बनाएँ और लेबल पर लिखे निर्देशों का पालन करें।",
        "safety_warnings_gu": "રોગગ્રસ્ત છોડનું ખાતર ન બનાવો અને અધિકૃત લેબલની સૂચનાઓનું પાલન કરો.",
        "severity_guidance": "high",
        "source_reference": "ICAR National Pest Surveillance & SAU Guidelines",
    },
    {
        "class_key": "wheat_rust",
        "crop_name": "Wheat",
        "disease_name_en": "Wheat — Leaf / Yellow Rust",
        "disease_name_hi": "गेहूँ — रतुआ / गेरुआ रोग",
        "disease_name_gu": "ઘઉં — ગેરુ રોગ",
        "summary_en": "Airborne fungal rust forming dusty orange-yellow pustules on wheat leaves.",
        "summary_hi": "हवा से फैलने वाला फफूंद रोग जो गेहूँ की पत्तियों पर नारंगी-पीले पाउडर जैसे दाने बनाता है।",
        "summary_gu": "હવાથી ફેલાતો ફૂગ રોગ જે ઘઉંના પાંદડા પર નારંગી-પીળી ભૂકી જેવા ફોલ્લા બનાવે છે.",
        "symptoms_en": "Small yellow-orange or reddish-brown powdery streaks or pustules arranged along leaf veins.",
        "symptoms_hi": "पत्तियों पर पीले-नारंगी या भूरे रंग की पाउडर जैसी धारियाँ।",
        "symptoms_gu": "પાંદડા પર પીળા-નારંગી કે બદામી રંગની ભૂકી જેવી રેખાઓ.",
        "immediate_steps_en": "Inspect neighboring plots for rust pockets and report early outbreaks to your village agriculture worker.",
        "immediate_steps_hi": "आसपास की फसल की जांच करें और कृषि विभाग को प्रारंभिक सूचना दें।",
        "immediate_steps_gu": "આસપાસના ખેતરની તપાસ કરો અને ગ્રામસેવક/કૃષિ વિભાગને જાણ કરો.",
        "prevention_en": "Plant rust-resistant wheat varieties recommended for your zone and avoid excessive nitrogen fertilizer.",
        "prevention_hi": "अपने क्षेत्र की अनुशंसित रतुआ-रोधी किस्में बोएँ और अत्यधिक यूरिया से बचें।",
        "prevention_gu": "તમારા વિસ્તાર માટે ભલામણ કરેલી ગેરુ-પ્રતિરોધક જાતો વાવો અને વધારે નાઇટ્રોજન ખાતર ટાળો.",
        "verified_treatment_en": "Confirm rust type (yellow vs. brown) with a local agriculture specialist before selecting any labeled intervention.",
        "verified_treatment_hi": "प्रभावी नियंत्रण के लिए पहले कृषि विशेषज्ञ से रतुआ के प्रकार की पुष्टि कराएँ।",
        "verified_treatment_gu": "યોગ્ય પગલાં માટે પહેલાં કૃષિ નિષ્ણાત પાસે ગેરુના પ્રકારની ખાતરી કરાવો.",
        "safety_warnings_en": "Only use registered agricultural products strictly according to official label instructions.",
        "safety_warnings_hi": "केवल पंजीकृत उत्पादों का लेबल निर्देशानुसार उपयोग करें।",
        "safety_warnings_gu": "ફક્ત નોંધાયેલ ઉત્પાદનોનો અધિકૃત લેબલ મુજબ જ ઉપયોગ કરો.",
        "severity_guidance": "high",
        "source_reference": "ICAR-IIWBR Wheat Crop Protection Advisory",
    },
    {
        "class_key": "healthy_leaf",
        "crop_name": "General Crop",
        "disease_name_en": "Healthy Foliage (No Visible Disease)",
        "disease_name_hi": "स्वस्थ पत्तियाँ (कोई स्पष्ट रोग नहीं)",
        "disease_name_gu": "તંદુરસ્ત પાંદડું (કોઈ દેખીતો રોગ નથી)",
        "summary_en": "The sample leaf appears healthy without clear visual signs of common foliar diseases.",
        "summary_hi": "नमूना पत्ती स्वस्थ दिखती है और सामान्य रोग के स्पष्ट लक्षण नहीं हैं।",
        "summary_gu": "નમૂનાનું પાંદડું તંદુરસ્ત દેખાય છે અને સામાન્ય રોગના સ્પષ્ટ લક્ષણો જણાતા નથી.",
        "symptoms_en": "Uniform natural leaf color without concentric lesions, powdery rust, or water-soaked patches.",
        "symptoms_hi": "समान प्राकृतिक हरा रंग, कोई धब्बे या फफूंद नहीं।",
        "symptoms_gu": "કોઈ ડાઘ, ફૂગ કે સુકારા વગરનો કુદરતી લીલો રંગ.",
        "immediate_steps_en": "No disease intervention needed. Continue routine scouting across different parts of the field.",
        "immediate_steps_hi": "किसी उपचार की आवश्यकता नहीं। खेत के अन्य हिस्सों की नियमित निगरानी जारी रखें।",
        "immediate_steps_gu": "કોઈ દવાના છંટકાવની જરૂર નથી. ખેતરમાં નિયમિત નિરીક્ષણ ચાલુ રાખો.",
        "prevention_en": "Maintain balanced nutrition, clean irrigation channels, and periodic field inspection.",
        "prevention_hi": "संतुलित पोषण, साफ सिंचाई और नियमित निरीक्षण बनाए रखें।",
        "prevention_gu": "સંતુલિત પોષણ, સ્વચ્છ પિયત અને નિયમિત નિરીક્ષણ જાળવો.",
        "verified_treatment_en": "No chemical treatment recommended for healthy foliage.",
        "verified_treatment_hi": "स्वस्थ फसल पर किसी रसायन के छिड़काव की आवश्यकता नहीं है।",
        "verified_treatment_gu": "તંદુરસ્ત પાક પર કોઈ રાસાયણિક દવાની જરૂર નથી.",
        "safety_warnings_en": "Avoid unnecessary preventive spraying without confirmed pest or disease pressure.",
        "safety_warnings_hi": "बिना रोग की पुष्टि के अनावश्यक छिड़काव न करें।",
        "safety_warnings_gu": "રોગની ખાતરી વગર બિનજરૂરી છંટકાવ ટાળો.",
        "severity_guidance": "low",
        "source_reference": "AgriTech Curated Agronomy Baseline",
    },
]


def ensure_starter_disease_kb() -> None:
    existing = {row.class_key for row in DiseaseKnowledge.query.with_entities(DiseaseKnowledge.class_key).all()}
    added = False
    for item in STARTER_DISEASE_KB:
        if item["class_key"] not in existing:
            db.session.add(DiseaseKnowledge(**item))
            added = True
    if added:
        db.session.commit()


def lookup_disease_guidance(class_key: str | None, lang: str) -> dict[str, Any] | None:
    if not class_key:
        return None
    normalized = class_key.strip().lower()
    record = DiseaseKnowledge.query.filter_by(class_key=normalized, is_active=True).first()
    if not record and "healthy" in normalized:
        record = DiseaseKnowledge.query.filter_by(class_key="healthy_leaf", is_active=True).first()
    if not record:
        return None

    fields = (
        "disease_name",
        "summary",
        "symptoms",
        "immediate_steps",
        "prevention",
        "verified_treatment",
        "safety_warnings",
    )
    localized: dict[str, Any] = {
        "class_key": record.class_key,
        "crop_name": record.crop_name,
        "severity_guidance": record.severity_guidance,
        "source_reference": record.source_reference,
        "last_reviewed_at": record.last_reviewed_at,
        "has_fallback": False,
    }
    for field in fields:
        text, fell_back = localized_field(record, field, lang)
        localized[field] = text
        if fell_back:
            localized["has_fallback"] = True
    return localized


def create_treatment_plan_from_analysis(
    user_id: int,
    analysis: DiseaseAnalysis,
    lang: str = "en",
) -> TreatmentPlan | None:
    """Create a multi-day Treatment & Recovery Planner strictly from verified KB guidance (#8)."""
    guidance = lookup_disease_guidance(analysis.predicted_class, lang)
    if not guidance or guidance["class_key"] == "healthy_leaf":
        return None

    steps = [
        {"day": "Day 1", "task": guidance["immediate_steps"], "done": False},
        {"day": "Day 2–3", "task": guidance["verified_treatment"], "done": False},
        {"day": "Day 4–7", "task": guidance["prevention"], "done": False},
        {"day": "Safety Check", "task": guidance["safety_warnings"], "done": False},
        {"day": "Day 7–14", "task": "Re-inspect treated plot and upload a follow-up leaf scan to verify recovery.", "done": False},
    ]

    plan = TreatmentPlan(
        user_id=user_id,
        analysis_id=analysis.id,
        disease_key=guidance["class_key"],
        title=f"Recovery Plan: {guidance['disease_name']}",
        steps_json=json.dumps(steps, ensure_ascii=False),
        source_reference=guidance["source_reference"],
        status="active",
        is_demo=bool(analysis.is_demo),
    )
    db.session.add(plan)
    db.session.commit()
    return plan

