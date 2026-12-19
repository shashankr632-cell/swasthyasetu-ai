from __future__ import annotations

from typing import Any


def build_indian_diet_plan(patient: dict[str, Any], language: str = "en") -> dict[str, Any]:
    """Generates a personalized Eat / Limit / Avoid Indian diet guide from condition & labs."""
    cond = (patient.get("condition") or "").lower()
    comorbs = " ".join(patient.get("comorbidities") or []).lower()
    blob = f"{cond} {comorbs}"
    labs = patient.get("labs") or {}

    tags: list[str] = []
    eat: list[str] = []
    limit: list[str] = []
    avoid: list[str] = []

    is_diabetes = ("diabet" in blob) or (labs.get("hba1c", 0) >= 6.5) or (labs.get("fasting_glucose", 0) >= 126)
    is_cardiac = ("heart" in blob) or ("cardiac" in blob) or ("hypertens" in blob) or ("stent" in blob) or ("bp" in blob)
    is_ckd = ("ckd" in blob) or ("kidney" in blob) or (0 < labs.get("egfr", 100) < 60) or (labs.get("potassium", 0) >= 5.1)
    is_anemia = ("anemi" in blob) or (0 < labs.get("hemoglobin", 14) < 12.0)
    is_warfarin = any("warfarin" in (m.get("name") or "").lower() for m in patient.get("medications") or [])

    if is_diabetes:
        tags.append("Diabetes / Blood Sugar")
        eat.extend({
            "en": ["Ragi mudde / oats / multigrain roti", "Moong dal, sprouts, paneer, boiled eggs", "Bitter gourd (karela), bhindi, cucumber salad"],
            "kn": ["ರಾಗಿ ಮುದ್ದೆ / ಓಟ್ಸ್ / ಮಲ್ಟಿಗ್ರೇನ್ ರೊಟ್ಟಿ", "ಹೆಸರು ಬೇಳೆ, ಮೊಳಕೆ ಕಾಳು, ಪನೀರ್, ಮೊಟ್ಟೆ", "ಹಾಗಲಕಾಯಿ, ಬೆಂಡೆಕಾಯಿ, ಸೌತೆಕಾಯಿ ಸಲಾಡ್"],
            "hi": ["रागी रोटी / ओट्स / मल्टीग्रेन रोटी", "मूंग दाल, अंकुरित चना, पनीर, उबले अंडे", "करेला, भिंडी, खीरा सलाद"],
            "ta": ["ராகி கூழ் / ஓட்ஸ் / சிறுதானிய தோசை", "பாசிப்பருப்பு, முளைಕட்டிய பயறு, முட்டை", "பாகற்காய், வெண்டைக்காய், வெள்ளரி"],
        }.get(language, []))
        limit.extend({
            "en": ["White rice (keep to 1 small katori)", "Sweet fruits (mango, banana, sapota)"],
            "kn": ["ಬಿಳಿ ಅನ್ನ (ಸಣ್ಣ ಬಟ್ಟಲು ಮಾತ್ರ)", "ಸಿಹಿ ಹಣ್ಣುಗಳು (ಮಾವು, ಬಾಳೆಹಣ್ಣು, ಸಪೋಟ)"],
            "hi": ["सफेद चावल (छोटी कटोरी तक सीमित)", "मीठे फल (आम, केला, चीकू)"],
            "ta": ["வெள்ளை சாதம் (சிறிய கிண்ணம்)", "இனிப்பு பழங்கள் (மாம்பழம், வாழைப்பழம்)"],
        }.get(language, []))
        avoid.extend({
            "en": ["Sugary tea/coffee, jaggery, sweets, packaged juices", "Maida biscuits, deep-fried snacks (vada/pakoda)"],
            "kn": ["ಸಕ್ಕರೆ ಟೀ/ಕಾಫಿ, ಬೆಲ್ಲ, ಸಿಹಿತಿಂಡಿ, ಪ್ಯಾಕ್ ಜ್ಯೂಸ್", "ಮೈದಾ ಬಿಸ್ಕೆಟ್, ಎಣ್ಣೆಯಲ್ಲಿ ಕರಿದ ತಿಂಡಿಗಳು"],
            "hi": ["चीनी वाली चाय, मिठाई, गुड़, पैक जूस", "मैदा बिस्किट, तले हुए स्नैक्स"],
            "ta": ["சர்க்கரை தேநீர், இனிப்பு, ஜூஸ்", "மைதா பிஸ்கட், எண்ணெய் பலகாரங்கள்"],
        }.get(language, []))

    if is_cardiac:
        tags.append("Heart & Blood Pressure")
        eat.extend({
            "en": ["Steamed idli / upma with vegetables (low salt)", "Unsalted roasted chana, almonds, walnuts", "Flaxseed (alsi), fresh curd (dahi)"],
            "kn": ["ಕಡಿಮೆ ಉಪ್ಪಿನ ಇಡ್ಲಿ / ತರಕಾರಿ ಉಪ್ಪಿಟ್ಟು", "ಉಪ್ಪಿಲ್ಲದ ಹುರಿಗಡಲೆ, ಬಾದಾಮಿ, ಅಕ್ರೋಟ್", "ಅಗಸೆ ಬೀಜ, ತಾಜಾ ಮೊಸರು"],
            "hi": ["कम नमक वाली इडली / सब्ज़ी उपमा", "बिना नमक भुने चने, बादाम, अखरोट", "अलसी के बीज, ताज़ा दही"],
            "ta": ["குறைந்த உப்பு இட்லி / காய்கறி உப்புமா", "உப்பில்லாத பாதாம், வால்நட்", "ஆளி விதை, தயிர்"],
        }.get(language, []))
        limit.extend({
            "en": ["Added table salt (< 1 tsp / day)", "Ghee, butter & coconut oil"],
            "kn": ["ಹೆಚ್ಚುವರಿ ಉಪ್ಪು (ದಿನಕ್ಕೆ 1 ಚಮಚಕ್ಕಿಂತ ಕಡಿಮೆ)", "ತುಪ್ಪ, ಬೆಣ್ಣೆ & ತೆಂಗಿನ ಎಣ್ಣೆ"],
            "hi": ["अतिरिक्त नमक (दिन में < 1 चम्मच)", "घी, मक्खन और नारियल तेल"],
            "ta": ["கூடுதல் உப்பு (நாளைக்கு < 1 டீஸ்பூன்)", "நெய், வெண்ணெய்"],
        }.get(language, []))
        avoid.extend({
            "en": ["Pickles (achaar), papad, salted chips, chutneys", "Processed soups, instant noodles & bakery items"],
            "kn": ["ಉಪ್ಪಿನಕಾಯಿ, ಹಪ್ಪಳ, ಉಪ್ಪು ಚಿಪ್ಸ್", "ಇನ್‌ಸ್ಟಂಟ್ ನೂಡಲ್ಸ್ & ಬೇಕರಿ ಆಹಾರ"],
            "hi": ["अचार, पापड़, नमकीन चिप्स", "इंस्टेंट नूडल्स और बेकरी उत्पाद"],
            "ta": ["ஊறுகாய், அப்பளம், உப்பு சிப்ஸ்", "இன்ஸ்டன்ட் நூடுல்ஸ்"],
        }.get(language, []))

    if is_ckd:
        tags.append("Kidney Protection (CKD)")
        eat.extend({
            "en": ["Bottle gourd (lauki), ridge gourd (turi), apple, guava", "Well-boiled/leached veggies with light spices"],
            "kn": ["ಸೋರೆಕಾಯಿ, ಹೀರೆಕಾಯಿ, ಸೇಬು, ಸೀಬೆಹಣ್ಣು", "ಚೆನ್ನಾಗಿ ಬೇಯಿಸಿದ ಕಡಿಮೆ ಮಸಾಲೆಯ ತರಕಾರಿಗಳು"],
            "hi": ["लौकी, तोरी, सेब, अमरूद", "उबालकर हल्के मसाले वाली सब्ज़ियाँ"],
            "ta": ["சுரைக்காய், பீர்க்கங்காய், ஆப்பிள், கொய्या"],
        }.get(language, []))
        limit.extend({
            "en": ["Potassium-rich foods if K⁺ high (banana, coconut water, tomato)", "Excess protein supplements"],
            "kn": ["ಪೊಟ್ಯಾಸಿಯಮ್ ಹೆಚ್ಚಿದ್ದರೆ ಬಾಳೆಹಣ್ಣು, ಎಳನೀರು, ಟೊಮೇಟೊ ಮಿತಿಗೊಳಿಸಿ", "ಅಧಿಕ ಪ್ರೋಟೀನ್ ಪೌಡರ್"],
            "hi": ["पोटैशियम अधिक हो तो केला, नारियल पानी, टमाटर सीमित रखें", "अतिरिक्त प्रोटीन पाउडर"],
            "ta": ["பொட்டாசியம் அதிகமென்றால் வாழைப்பழம், இளநீர் குறைக்கவும்"],
        }.get(language, []))
        avoid.extend({
            "en": ["Salt substitutes containing potassium chloride", "Over-the-counter painkillers (NSAIDs) & high-sodium pickles"],
            "kn": ["ಪೊಟ್ಯಾಸಿಯಮ್ ಉಪ್ಪು ಪರ್ಯಾಯಗಳು", "ವೈದ್ಯರ ಸಲಹೆಯಿಲ್ಲದ ನೋವು ನಿವಾರಕಗಳು"],
            "hi": ["पोटैशियम क्लोराइड वाले लो-सोडियम नमक", "बिना पूछे दर्द निवारक दवाएं"],
            "ta": ["மருத்துவர் ஆலோசனையின்றி வலி நிவாரணிகள்"],
        }.get(language, []))

    if is_anemia:
        tags.append("Iron & Hemoglobin Boost")
        eat.extend({
            "en": ["Spinach (palak), drumstick leaves (moringa), methi", "Ragi, dates, black chana, dal paired with lemon/amla (Vitamin C)"],
            "kn": ["ಪಾಲಕ್, ನುಗ್ಗೆಸೊಪ್ಪು, ಮೆಂತೆ ಸೊಪ್ಪು", "ರಾಗಿ, ಖರ್ಜೂರ, ಕಪ್ಪು ಕಡಲೆ + ನಿಂಬೆ/ನೆಲ್ಲಿಕಾಯಿ (ವಿಟಮಿನ್ C)"],
            "hi": ["पालक, सहजन की पत्तियाँ, मेथी", "रागी, खजूर, काला चना + नींबू/आंवला (विटामिन C)"],
            "ta": ["கீரை வகைகள், முருங்கைக்கீரை", "ராகி, பேரீச்சம்பழம் + எலுமிச்சை/நெல்லிக்காய்"],
        }.get(language, []))
        limit.extend({
            "en": ["Tea/coffee right after meals (blocks iron absorption — wait 1 hour)"],
            "kn": ["ಊಟದ ತಕ್ಷಣ ಟೀ/ಕಾಫಿ ಕುಡಿಯುವುದನ್ನು ತಪ್ಪಿಸಿ (1 ಗಂಟೆ ಬಿಟ್ಟು ಕುಡಿಯಿರಿ)"],
            "hi": ["खाने के तुरंत बाद चाय/कॉफी न पिएं (1 घंटा रुकें)"],
            "ta": ["உணவுக்குப் பிறகு உடனே தேநீர்/காபி தவிர்க்கவும்"],
        }.get(language, []))

    if is_warfarin:
        tags.append("Warfarin Vitamin-K Balance")
        limit.extend({
            "en": ["Keep green leafy vegetables (palak, cabbage) steady — same amount daily while on Warfarin"],
            "kn": ["ವಾರ್ಫರಿನ್ ತೆಗೆದುಕೊಳ್ಳುವಾಗ ಹಸಿರು ಸೊಪ್ಪಿನ ಪ್ರಮಾಣವನ್ನು ಪ್ರತಿದಿನ ಒಂದೇ ರೀತಿ ಇಡಿ"],
            "hi": ["वारफारिन लेते समय हरी पत्तेदार सब्ज़ियों की मात्रा रोज़ एक जैसी रखें"],
            "ta": ["வார்ஃபரின் எடுக்கும்போது கீரை அளவை தினமும் சமமாக வைத்திருங்கள்"],
        }.get(language, []))

    if not tags:
        tags.append("Balanced Home Recovery")
        eat = {
            "en": ["Warm khichdi, moong dal soup, curd rice, fresh seasonal fruits", "Protein-rich dal, sprouts, eggs or paneer for healing", "Boiled/clean water, buttermilk & home-made ORS if fatigued"],
            "kn": ["ಬಿಸಿ ಕಿಚಡಿ, ಹೆಸರು ಬೇಳೆ ಸೂಪ್, ಮೊಸರನ್ನ, ತಾಜಾ ಹಣ್ಣುಗಳು", "ಚೇತರಿಕೆಗೆ ಬೇಳೆಕಾಳು, ಮೊಳಕೆ ಕಾಳು, ಮೊಟ್ಟೆ ಅಥವಾ ಪನೀರ್", "ಶುದ್ಧ ನೀರು, ಮಜ್ಜಿಗೆ"],
            "hi": ["गर्म खिचड़ी, मूंग दाल सूप, दही-चावल, ताज़े फल", "रिकवरी के लिए दाल, अंकुरित अनाज, अंडे या पनीर", "साफ पानी और छाछ"],
            "ta": ["கிச்சடி, பாசிப்பருப்பு சூப், தயிர் சாதம், பழங்கள்", "புரதத்திற்கு பருப்பு, முட்டை அல்லது பன்னீர்", "சுத்தமான தண்ணீர், மோர்"],
        }.get(language, [])
        limit = {
            "en": ["Heavy oily gravies, excess caffeine & late-night dinners"],
            "kn": ["ಭಾರೀ ಎಣ್ಣೆ ಆಹಾರ, ಹೆಚ್ಚು ಕಾಫಿ & ರಾತ್ರಿ ತಡವಾಗಿ ಊಟ"],
            "hi": ["भारी तला खाना, अधिक चाय-कॉफी व देर रात भोजन"],
            "ta": ["அதிக எண்ணெய் உணவு மற்றும் இரவு தாமதமாக உண்பது"],
        }.get(language, [])
        avoid = {
            "en": ["Alcohol, tobacco, street food & unprescribed herbal powders"],
            "kn": ["ಮದ್ಯ, ತಂಬಾಕು, ಬೀದಿ ಆಹಾರ ಮತ್ತು ಅನುಮೋದನೆಯಿಲ್ಲದ ಪುಡಿಗಳು"],
            "hi": ["शराब, तंबाकू, बाहर का खुला खाना"],
            "ta": ["மது, புகையிலை, சுகாதாரமற்ற வெளி உணவு"],
        }.get(language, [])

    # Deduplicate preserving order
    def uniq(items: list[str]) -> list[str]:
        seen: set[str] = set()
        out = []
        for x in items:
            if x and x not in seen:
                seen.add(x)
                out.append(x)
        return out[:6]

    return {
        "patient_name": patient.get("name", ""),
        "language": language,
        "focus_tags": tags,
        "eat_more": uniq(eat),
        "limit": uniq(limit),
        "avoid": uniq(avoid),
        "note": {
            "en": "Personalized Indian nutrition guidance aligned with WHO/ICMR principles. Confirm strict fluid/salt limits with your doctor.",
            "kn": "WHO/ICMR ಆಧಾರಿತ ಭಾರತೀಯ ಆಹಾರ ಮಾರ್ಗದರ್ಶಿ. ನೀರು/ಉಪ್ಪಿನ ಮಿತಿಗಳನ್ನು ವೈದ್ಯರಿಂದ ದೃಢೀಕರಿಸಿ.",
            "hi": "WHO/ICMR सिद्धांतों पर आधारित भारतीय आहार गाइड। सख्त नमक/तरल सीमा डॉक्टर से पूछें।",
            "ta": "WHO/ICMR அடிப்படையிலான இந்திய உணவு வழிகாட்டி. மருத்துவரிடம் உறுதிப்படுத்தவும்.",
        }.get(language, "Confirm strict fluid/salt limits with your doctor."),
    }


def build_doctor_questions(
    patient: dict[str, Any],
    evaluation: dict[str, Any],
    drug_alerts: list[dict[str, Any]],
) -> dict[str, Any]:
    """Generates smart personalized questions for the patient to ask during tele-consult / OPD."""
    questions: list[str] = []
    labs = patient.get("labs") or {}
    meds = patient.get("medications") or []

    if labs.get("egfr") is not None and labs["egfr"] < 60:
        questions.append(
            f"My kidney score (eGFR) is {labs['egfr']} — do any of my current medicines or doses need adjustment?"
        )
    if labs.get("potassium") is not None and labs["potassium"] >= 5.1:
        questions.append(
            f"My potassium is elevated ({labs['potassium']} mmol/L) — when should I repeat my electrolyte blood test?"
        )
    if labs.get("hba1c") is not None and labs["hba1c"] >= 7.0:
        questions.append(
            f"My HbA1c is {labs['hba1c']}% — what target blood sugar range should I aim for over the next 3 months?"
        )
    if labs.get("hemoglobin") is not None and labs["hemoglobin"] < 12.0:
        questions.append(
            f"My hemoglobin is {labs['hemoglobin']} g/dL — should I start iron/vitamin supplements or repeat a CBC?"
        )
    if labs.get("inr") is not None and labs["inr"] > 3.0:
        questions.append(
            f"My INR is {labs['inr']} — should my warfarin dose change and when is my next INR check?"
        )
    if drug_alerts:
        top = drug_alerts[0]
        questions.append(
            f"I saw a safety flag ({top['title']}). Is there a safer alternative medicine I should take?"
        )
    low_stock = [m["name"] for m in meds if m.get("stock_left") is not None and int(m["stock_left"]) <= 3]
    if low_stock:
        questions.append(
            f"I am running low on {', '.join(low_stock[:2])} — can you renew my prescription for 30 days?"
        )
    if evaluation.get("trends", {}).get("avg_adherence_pct", 100) < 80:
        questions.append(
            "I missed a few tablet doses recently — can we simplify my schedule to fewer daily times?"
        )
    if evaluation.get("risk_level") in ("Elevated", "Critical"):
        questions.append(
            f"My home risk score is {evaluation['risk_score']}/100 ({evaluation['risk_level']}). Which warning signs mean I should go to the ER immediately?"
        )

    if not questions:
        questions = [
            "Are my current vitals and recovery progress on track?",
            "When should I schedule my next lab check or follow-up visit?",
            "Can I safely start light walking or resume regular daily activities?",
        ]

    return {
        "patient_name": patient.get("name", ""),
        "questions": questions[:5],
        "esanjeevani_url": "https://esanjeevani.mohfw.gov.in/",
        "checklist": [
            "Keep your latest lab report PDF or ABHA QR Card ready",
            "List any side effects or missed doses from the past week",
            "Record today's BP, SpO₂, and temperature before the call",
        ],
    }
