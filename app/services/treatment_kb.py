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
        "class_key": "rice_leaf_blast",
        "crop_name": "Rice / Paddy",
        "disease_name_en": "Rice — Leaf Blast",
        "disease_name_hi": "धान — पत्ती झोंका (Leaf Blast)",
        "disease_name_gu": "ડાંગર — પાનનો કરમો / બ્લાસ્ટ રોગ",
        "summary_en": "Fungal disease (Magnaporthe oryzae) causing spindle-shaped lesions on paddy leaves, especially under humid nights and heavy nitrogen.",
        "summary_hi": "धान में फफूंद जनित रोग जो अधिक नमी व ज्यादा यूरिया से पत्तियों पर आंख जैसे धब्बे बनाता है।",
        "summary_gu": "વધુ ભેજ અને વધારે નાઇટ્રોજન ખાતરથી ડાંગરના પાંદડા પર આંખ આકારના ડાઘ પાડતો ફૂગ રોગ.",
        "symptoms_en": "Diamond or spindle-shaped lesions with grey-white centers and brown margins that can coalesce and dry leaves.",
        "symptoms_hi": "पत्तियों पर नाव या आंख के आकार के धब्बे जिनका केंद्र राख जैसा सफेद और किनारा भूरा होता है।",
        "symptoms_gu": "પાંદડા પર વચ્ચે રાખોડી-સફેદ અને કિનારે બદામી રંગના ડાઘ.",
        "immediate_steps_en": "Avoid further top-dressing of nitrogen fertilizer and maintain shallow uniform standing water rather than alternating drought.",
        "immediate_steps_hi": "नाइट्रोजन (यूरिया) की अतिरिक्त खुराक तुरंत रोकें और खेत में हल्का पानी बनाए रखें।",
        "immediate_steps_gu": "નાઇટ્રોજન ખાતરનો વધુ ઉપયોગ બંધ કરો અને ખેતરમાં હળવું પાણી જાળવો.",
        "prevention_en": "Use blast-tolerant paddy varieties, treat seeds before sowing, and destroy infected rice straw/stubble after harvest.",
        "prevention_hi": "रोग-रोधी किस्में बोएँ, बुवाई से पहले बीज उपचार करें और कटाई के बाद रोगग्रस्त पुआल नष्ट करें।",
        "prevention_gu": "રોગ-પ્રતિરોધક જાતો વાવો, વાવણી પહેલાં બીજ માવજત કરો અને પાકના અવશેષો દૂર કરો.",
        "verified_treatment_en": "Consult your local Krishi Vigyan Kendra (KVK) for stage-appropriate, label-approved rice blast management.",
        "verified_treatment_hi": "धान की अवस्था के अनुसार अनुमोदित प्रबंधन के लिए नज़दीकी KVK या कृषि अधिकारी से सलाह लें।",
        "verified_treatment_gu": "ડાંગરની અવસ્થા મુજબ માન્ય ઉપચાર માટે નજીકના KVK અથવા કૃષિ અધિકારીની સલાહ લો.",
        "safety_warnings_en": "Never exceed recommended nitrogen rates or spray unverified chemical mixes near water bodies.",
        "safety_warnings_hi": "जल स्रोतों के पास अप्रमाणित रसायन न छिड़कें और लेबल निर्देशों का पालन करें।",
        "safety_warnings_gu": "પાણીના સ્ત્રોત પાસે બિનમાન્ય દવાઓનો છંટકાવ ન કરો અને લેબલ સૂચનાઓ અનુસરો.",
        "severity_guidance": "high",
        "source_reference": "ICAR-NRRI Rice Crop Protection Advisory",
    },
    {
        "class_key": "potato_mosaic_virus",
        "crop_name": "Potato",
        "disease_name_en": "Potato — Mosaic Virus",
        "disease_name_hi": "आलू — मोज़ेक वायरस रोग",
        "disease_name_gu": "બટાકા — મોઝેક વાયરસ રોગ",
        "summary_en": "Viral infection (PVY/PVX) spread primarily by aphids and infected seed tubers, causing mottled foliage and yield loss.",
        "summary_hi": "माहू (एफिड) और संक्रमित बीज कंद से फैलने वाला विषाणु रोग।",
        "summary_gu": "મોલોમશી (એફિડ) અને ચેપી બિયારણથી ફેલાતો વાયરસ રોગ.",
        "symptoms_en": "Light and dark green mosaic mottling, leaf crinkling, stunting, and reduced tuber size.",
        "symptoms_hi": "पत्तियों पर हल्के-गहरे हरे चकत्ते, पत्तियों का मुड़ना और पौधे का बौना रहना।",
        "symptoms_gu": "પાંદડા પર આછા-ઘેરા લીલા ધાબા, પાંદડા વળી જવા અને છોડની વૃદ્ધિ અટકવી.",
        "immediate_steps_en": "Rogue (uproot and remove) symptomatic plants carefully in a bag so sap/aphids do not transfer to healthy plants.",
        "immediate_steps_hi": "संक्रमित पौधों को सावधानी से उखाड़कर खेत से बाहर नष्ट करें ताकि अन्य पौधों में वायरस न फैले।",
        "immediate_steps_gu": "ચેપી છોડને સાવચેતીથી ઉપાડી ખેતર બહાર નષ્ટ કરો જેથી બાકીના છોડમાં વાયરસ ન ફેલાય.",
        "prevention_en": "Always plant certified virus-free seed tubers, control weed hosts, and monitor aphid vectors with yellow sticky traps.",
        "prevention_hi": "प्रमाणित रोगमुक्त बीज कंद बोएँ, खरपतवार हटाएँ और माहू की निगरानी के लिए पीले चिपचिपे ट्रैप लगाएँ।",
        "prevention_gu": "પ્રમાણિત રોગમુક્ત બિયારણ વાવો, નીંદણ દૂર કરો અને મોલોમશીની દેખરેખ માટે પીળા સ્ટીકી ટ્રેપ મૂકો.",
        "verified_treatment_en": "Viral infections cannot be cured chemically after infection; focus on roguing and KVK-guided vector management.",
        "verified_treatment_hi": "वायरस का रासायनिक इलाज नहीं होता; रोगग्रस्त पौधे हटाएँ और माहू नियंत्रण हेतु KVK से सलाह लें।",
        "verified_treatment_gu": "વાયરસનો સીધો રાસાયણિક ઉપચાર નથી; ચેપી છોડ દૂર કરો અને મોલોમશી નિયંત્રણ માટે KVK ની સલાહ લો.",
        "safety_warnings_en": "Do not save seed tubers from mosaic-affected plots for next season. Sanitize cutting knives between tubers.",
        "safety_warnings_hi": "प्रभावित खेत से अगले मौसम के लिए बीज न रखें और कटाई के औजार साफ रखें।",
        "safety_warnings_gu": "રોગગ્રસ્ત ખેતરમાંથી આગામી સિઝન માટે બિયારણ ન રાખો અને સાધનો સ્વચ્છ રાખો.",
        "severity_guidance": "moderate",
        "source_reference": "ICAR-CPRI Potato Virus Management Guidelines",
    },
    {
        "class_key": "potato_leafroll_virus",
        "crop_name": "Potato",
        "disease_name_en": "Potato — Leafroll Virus (PLRV)",
        "disease_name_hi": "आलू — लीफरोल वायरस (PLRV)",
        "disease_name_gu": "બટાકા — લીફરોલ વાયરસ (PLRV)",
        "summary_en": "Aphid-transmitted luteovirus causing upward rolling and leathery thickening of potato leaves.",
        "summary_hi": "माहू से फैलने वाला वायरस जिससे आलू की पत्तियाँ ऊपर की ओर मुड़कर सख्त हो जाती हैं।",
        "summary_gu": "મોલોમશીથી ફેલાતો વાયરસ જેનાથી બટાકાના પાંદડા ઉપર તરફ વળીને કડક થઈ જાય છે.",
        "symptoms_en": "Upward rolling of lower or upper leaflets, leathery/brittle texture, chlorosis, and stunted plant growth.",
        "symptoms_hi": "पत्तियों का ऊपर की ओर मुड़ना, कड़ा व भंगुर होना और पौधों का विकास रुकना।",
        "symptoms_gu": "પાંદડા ઉપર તરફ વળવા, કડક થવા અને છોડનો વિકાસ અટકવો.",
        "immediate_steps_en": "Remove isolated infected plants early and inspect the crop underside for green peach aphids.",
        "immediate_steps_hi": "प्रभावित पौधों को जल्दी हटाएँ और पत्तियों की निचली सतह पर माहू की जांच करें।",
        "immediate_steps_gu": "અસરગ્રસ્ત છોડ વહેલા દૂર કરો અને પાંદડાની નીચે મોલોમશી તપાસો.",
        "prevention_en": "Use certified seed tubers, maintain clean field borders, and manage aphid populations per local extension advice.",
        "prevention_hi": "प्रमाणित बीज का उपयोग करें और मेड़ों से खरपतवार साफ रखें।",
        "prevention_gu": "પ્રમાણિત બિયારણ વાપરો અને ખેતરના શેઢા નીંદણમુક્ત રાખો.",
        "verified_treatment_en": "No direct curative spray exists for PLRV; consult KVK for aphid vector suppression if thresholds are crossed.",
        "verified_treatment_hi": "PLRV का सीधा इलाज नहीं है; माहू नियंत्रण के लिए KVK विशेषज्ञ की सलाह लें।",
        "verified_treatment_gu": "PLRV નો સીધો ઉપચાર નથી; મોલોમશી નિયંત્રણ માટે KVK નિષ્ણાતની સલાહ લો.",
        "safety_warnings_en": "Never reuse tubers from PLRV-affected plants as seed stock.",
        "safety_warnings_hi": "संक्रमित पौधों के कंद बीज के रूप में न बोएँ।",
        "safety_warnings_gu": "ચેપી છોડના બટાકા બિયારણ તરીકે ફરી ન વાવો.",
        "severity_guidance": "moderate",
        "source_reference": "ICAR-CPRI Seed Certification & Virus Control Manual",
    },
    {
        "class_key": "powdery_mildew",
        "crop_name": "General Crop",
        "disease_name_en": "Powdery Mildew",
        "disease_name_hi": "चूर्णिल आसिता (Powdery Mildew)",
        "disease_name_gu": "ભૂકી છારો (Powdery Mildew)",
        "summary_en": "Superficial white powdery fungal growth on upper leaf surfaces favored by warm days, cool nights, and shaded canopies.",
        "summary_hi": "पत्तियों की ऊपरी सतह पर सफेद पाउडर जैसी फफूंद जो शुष्क-गर्म दिन और ठंडी रातों में बढ़ती है।",
        "summary_gu": "પાંદડાની ઉપરની સપાટી પર સફેદ ભૂકી જેવી ફૂગ જે ગરમ દિવસ અને ઠંડી રાતમાં વધે છે.",
        "symptoms_en": "White talcum-like powdery patches on leaves, shoots, or buds leading to yellowing and premature leaf drop.",
        "symptoms_hi": "पत्तियों और कोपलों पर सफेद पाउडर जैसे धब्बे और पत्तियों का पीला पड़ना।",
        "symptoms_gu": "પાંદડા અને કળીઓ પર સફેદ પાવડર જેવા ડાઘ અને પાંદડા પીળા પડવા.",
        "immediate_steps_en": "Prune overcrowded shaded shoots to improve sunlight and airflow; avoid excessive nitrogen.",
        "immediate_steps_hi": "घनी छायादार शाखाओं की हल्की छंटाई करें ताकि हवा व धूप मिले; अत्यधिक नाइट्रोजन से बचें।",
        "immediate_steps_gu": "વધારે ગીચ ડાળીઓની છાંટણી કરો જેથી હવા અને તડકો મળે; વધુ નાઇટ્રોજન ટાળો.",
        "prevention_en": "Space plants properly, remove heavily mildewed debris, and monitor early during dry-cool transitions.",
        "prevention_hi": "उचित दूरी पर बुवाई करें और संक्रमित अवशेष हटाएँ।",
        "prevention_gu": "યોગ્ય અંતરે વાવેતર કરો અને રોગગ્રસ્ત અવશેષો દૂર કરો.",
        "verified_treatment_en": "Consult your local KVK or agronomist for crop-specific, label-approved sulfur or bio-fungicide options.",
        "verified_treatment_hi": "फसल के अनुसार अनुमोदित सल्फर या जैव-फफूंदनाशी की सलाह KVK से प्राप्त करें।",
        "verified_treatment_gu": "પાક મુજબ માન્ય સલ્ફર અથવા જૈવિક ફૂગનાશક માટે KVK ની સલાહ લો.",
        "safety_warnings_en": "Do not apply sulfur sprays when temperatures exceed 32°C to avoid leaf scorching.",
        "safety_warnings_hi": "32°C से अधिक तापमान में सल्फर का छिड़काव न करें अन्यथा पत्तियाँ झुलस सकती हैं।",
        "safety_warnings_gu": "32°C થી વધુ તાપમાનમાં સલ્ફરનો છંટકાવ ન કરો નહીંતર પાંદડા બળી શકે છે.",
        "severity_guidance": "moderate",
        "source_reference": "ICAR Integrated Pest Management (IPM) Compendium",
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


def _match_kb_record(normalized_key: str) -> tuple[DiseaseKnowledge | None, bool]:
    """Return (DiseaseKnowledge, is_exact_match) using exact key, healthy alias, or pathogen-family match."""
    record = DiseaseKnowledge.query.filter_by(class_key=normalized_key, is_active=True).first()
    if record:
        return record, True
    if "healthy" in normalized_key:
        rec = DiseaseKnowledge.query.filter_by(class_key="healthy_leaf", is_active=True).first()
        return rec, True

    keyword_map = (
        ("late_blight", "tomato_late_blight"),
        ("early_blight", "tomato_early_blight"),
        ("blight", "tomato_early_blight"),
        ("blast", "rice_leaf_blast"),
        ("rust", "wheat_rust"),
        ("mildew", "powdery_mildew"),
        ("leafroll", "potato_leafroll_virus"),
        ("mosaic", "potato_mosaic_virus"),
        ("virus", "potato_mosaic_virus"),
    )
    for kw, target_key in keyword_map:
        if kw in normalized_key:
            rec = DiseaseKnowledge.query.filter_by(class_key=target_key, is_active=True).first()
            if rec:
                return rec, False
    return None, False


def lookup_disease_guidance(class_key: str | None, lang: str) -> dict[str, Any] | None:
    if not class_key:
        return None
    normalized = class_key.strip().lower()
    record, exact_match = _match_kb_record(normalized)
    if not record:
        display = normalized.replace("___", " — ").replace("_", " ").title()
        return {
            "class_key": normalized,
            "crop_name": "Detected Crop",
            "disease_name": display,
            "summary": {
                "en": f"Detected condition '{display}'. No exact crop-specific protocol is cached locally; follow verified IPM containment steps and confirm with KVK.",
                "hi": f"पहचानी गई स्थिति '{display}'। सटीक स्थानीय प्रोटोकॉल उपलब्ध नहीं है; प्राथमिक रोकथाम अपनाएँ और KVK से पुष्टि करें।",
                "gu": f"ઓળખાયેલ સ્થિતિ '{display}'. ચોક્કસ સ્થાનિક માર્ગદર્શિકા ઉપલબ્ધ નથી; પ્રાથમિક નિયંત્રણ પગલાં લો અને KVK પાસે ખાતરી કરો.",
            }.get(lang, f"Detected condition '{display}'."),
            "symptoms": "Inspect affected leaves, stems, and neighboring plants for lesion expansion or vector insects.",
            "immediate_steps": "Isolate heavily affected leaves/plants and avoid overhead irrigation until verified.",
            "prevention": "Maintain field sanitation, balanced nutrition, and clean tools between plots.",
            "verified_treatment": "Do not apply chemical pesticides without a crop-specific diagnosis from your local KVK or agronomist.",
            "safety_warnings": "Never use unverified chemical mixtures or unapproved dosages.",
            "severity_guidance": "moderate",
            "source_reference": "AgriTech IPM Baseline & KVK Referral Protocol",
            "last_reviewed_at": None,
            "has_fallback": True,
            "is_exact_kb": False,
        }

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
        "class_key": normalized if not exact_match else record.class_key,
        "kb_key": record.class_key,
        "crop_name": record.crop_name,
        "severity_guidance": record.severity_guidance,
        "source_reference": record.source_reference,
        "last_reviewed_at": record.last_reviewed_at,
        "has_fallback": False,
        "is_exact_kb": exact_match,
    }
    for field in fields:
        text, fell_back = localized_field(record, field, lang)
        localized[field] = text
        if fell_back:
            localized["has_fallback"] = True
    return localized


def _optional_gemini_explanation(
    disease_name: str,
    crop_name: str,
    confidence: float | None,
    weather_summary: str,
    lang: str,
    gemini_api_key: str,
) -> str | None:
    """Generate a concise, source-safe AI explanation (never inventing chemical dosages)."""
    if not gemini_api_key:
        return None
    try:
        from google import genai

        lang_name = {"en": "English", "hi": "Hindi", "gu": "Gujarati"}.get(lang, "English")
        conf_pct = f"{round((confidence or 0.0) * 100, 1)}%"
        prompt = (
            f"You are an agricultural extension assistant. In 2-3 concise sentences in {lang_name}, "
            f"explain why {disease_name} on {crop_name} (AI confidence {conf_pct}; weather: {weather_summary}) "
            "develops and what recovery signs a farmer should monitor over the next 7-14 days. "
            "STRICT RULE: Never name specific chemical pesticides, fungicides, or dosages."
        )
        client = genai.Client(api_key=gemini_api_key)
        for model_name in ("gemini-3.5-flash-lite", "gemini-2.5-flash"):
            try:
                resp = client.models.generate_content(model=model_name, contents=prompt)
                if getattr(resp, "text", None):
                    return resp.text.strip()
            except Exception:
                continue
    except Exception:
        return None
    return None


def create_treatment_plan_from_analysis(
    user_id: int,
    analysis: DiseaseAnalysis,
    lang: str = "en",
    weather: dict[str, Any] | None = None,
    crop_name: str | None = None,
    farm_crop_id: int | None = None,
    gemini_api_key: str = "",
) -> TreatmentPlan | None:
    """Create or update a structured Treatment & Recovery Plan strictly from confirmed AI detection (#8)."""
    if analysis.status == "uncertain" or not analysis.predicted_class:
        return None

    guidance = lookup_disease_guidance(analysis.predicted_class, lang)
    if not guidance or guidance["class_key"] == "healthy_leaf" or "healthy" in guidance["class_key"]:
        return None

    resolved_crop = (crop_name or guidance.get("crop_name") or "Crop").strip()
    conf_pct = round((analysis.confidence or 0.0) * 100, 1)

    weather_note = "Weather data unavailable — check local forecast before any foliar spray."
    weather_summary = "Unavailable"
    if weather and weather.get("available"):
        t = weather.get("temperature_c")
        h = weather.get("humidity_pct")
        rain = weather.get("precip_probability")
        weather_summary = f"{t}°C, {h}% humidity, {rain}% rain probability"
        if rain is not None and rain >= 55:
            weather_note = f"Weather Alert ({weather_summary}): High rain probability — pause foliar spraying to prevent wash-off and inspect drainage."
        elif h is not None and h >= 75:
            weather_note = f"Weather Alert ({weather_summary}): High humidity favors pathogen spread — prioritize airflow and morning-only watering."
        else:
            weather_note = f"Current Weather ({weather_summary}): Suitable for morning field inspection and containment."

    steps: list[dict[str, Any]] = [
        {
            "day": "Diagnosis",
            "section": "identification",
            "kind": "verified",
            "task": f"{guidance['disease_name']} ({resolved_crop}, AI confidence {conf_pct}%): {guidance['summary']} Symptoms: {guidance['symptoms']}",
            "done": False,
        },
        {
            "day": "Day 1",
            "section": "immediate",
            "kind": "verified",
            "task": guidance["immediate_steps"],
            "done": False,
        },
        {
            "day": "Day 2–3",
            "section": "treatment",
            "kind": "weather_adjusted" if (weather and weather.get("available")) else "verified",
            "task": f"{guidance['verified_treatment']} | {weather_note}",
            "done": False,
        },
        {
            "day": "Day 4–7",
            "section": "prevention",
            "kind": "verified",
            "task": guidance["prevention"],
            "done": False,
        },
        {
            "day": "Safety Check",
            "section": "safety",
            "kind": "verified",
            "task": guidance["safety_warnings"],
            "done": False,
        },
        {
            "day": "Day 7–14",
            "section": "recovery_indicators",
            "kind": "monitoring",
            "task": "Expected recovery indicators: no new lesions on fresh upper leaves and stabilized leaf color. Re-scan a new leaf photo in 7–10 days.",
            "done": False,
        },
    ]

    ai_note = _optional_gemini_explanation(
        guidance["disease_name"],
        resolved_crop,
        analysis.confidence,
        weather_summary,
        lang,
        gemini_api_key,
    )
    if ai_note:
        steps.insert(
            1,
            {
                "day": "AI Explanation",
                "section": "ai_explanation",
                "kind": "ai_explanation",
                "task": ai_note,
                "done": False,
            },
        )

    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    existing = TreatmentPlan.query.filter_by(user_id=user_id, analysis_id=analysis.id).first()
    if existing is None:
        cutoff = now - timedelta(hours=24)
        existing = (
            TreatmentPlan.query.filter_by(user_id=user_id, disease_key=guidance["class_key"], status="active")
            .filter(TreatmentPlan.created_at >= cutoff)
            .order_by(TreatmentPlan.created_at.desc())
            .first()
        )

    if existing is not None:
        existing.analysis_id = analysis.id
        if farm_crop_id is not None:
            existing.farm_crop_id = farm_crop_id
        existing.title = f"Recovery Plan: {guidance['disease_name']} ({resolved_crop})"
        existing.steps_json = json.dumps(steps, ensure_ascii=False)
        existing.source_reference = guidance["source_reference"]
        existing.updated_at = now
        db.session.commit()
        return existing

    plan = TreatmentPlan(
        user_id=user_id,
        analysis_id=analysis.id,
        farm_crop_id=farm_crop_id,
        disease_key=guidance["class_key"],
        title=f"Recovery Plan: {guidance['disease_name']} ({resolved_crop})",
        steps_json=json.dumps(steps, ensure_ascii=False),
        source_reference=guidance["source_reference"],
        status="active",
        is_demo=bool(analysis.is_demo),
    )
    db.session.add(plan)
    db.session.commit()
    return plan

