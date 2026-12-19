from __future__ import annotations

import math
import os
import re
from typing import Any

import numpy as np


# Curated public clinical guideline store (WHO, ICMR, NHM India, RCP, AHA, KDIGO, ADA)
# Indexed with hybrid TF-IDF Cosine Vector Similarity + BM25 for grounded RAG
GUIDELINE_CORPUS: list[dict[str, Any]] = [
    {
        "id": "G-01",
        "title": "Post-Discharge Oxygen & Respiratory Deterioration",
        "source": "RCP NEWS2 Standard / WHO Oxygen Guidance",
        "tags": ["spo2", "oxygen", "breathing", "shortness", "breath", "dyspnea", "pneumonia", "copd", "respiratory", "cough"],
        "guidance": "A drop in oxygen saturation (SpO₂) of 3% or more from baseline, SpO₂ ≤ 93% on room air (non-COPD), or breathing rate ≥ 21/min signals possible respiratory deterioration. Visit a doctor/PHC same day; SpO₂ ≤ 91% or severe difficulty breathing requires emergency care (Call 108).",
        "hi": "ऑक्सीजन स्तर (SpO₂) में 3% से अधिक गिरावट या 93% से नीचे जाना खतरे का संकेत है। तुरंत डॉक्टर/PHC से संपर्क करें। SpO₂ ≤ 91% या तेज सांस फूलना आपातकाल है — 108 पर कॉल करें।",
        "kn": "ಆಕ್ಸಿಜನ್ ಮಟ್ಟ (SpO₂) 3% ಕ್ಕಿಂತ ಹೆಚ್ಚು ಕುಸಿದರೆ ಅಥವಾ 93% ಕ್ಕಿಂತ ಕಡಿಮೆಯಾದರೆ ತಕ್ಷಣ ವೈದ್ಯರನ್ನು/PHC ಸಂಪರ್ಕಿಸಿ. SpO₂ ≤ 91% ಅಥವಾ ತೀವ್ರ ಉಸಿರಾಟದ ತೊಂದರೆಗೆ 108 ಗೆ ಕರೆ ಮಾಡಿ.",
        "ta": "ஆக்ஸிஜன் அளவு (SpO₂) 3% மேல் குறைந்தாலோ அல்லது 93% கீழ் சென்றாலோ உடனே PHC/மருத்துவரை அணுகவும். SpO₂ ≤ 91% அவசர நிலை — 108 அழைக்கவும்.",
    },
    {
        "id": "G-02",
        "title": "Cardiac Warning Signs After Hospital Discharge",
        "source": "AHA / ACC Post-MI & Heart Failure Guidance",
        "tags": ["chest", "pain", "pressure", "heart", "palpitation", "swelling", "weight", "failure", "cardiac", "angina"],
        "guidance": "New or worsening chest pressure, pain radiating to arm/jaw/back, sweating, sudden shortness of breath, or fainting are emergency warning signs — Call 108 immediately. For heart failure, rapid weight gain (> 2 kg in 3 days) or worsening ankle swelling signals fluid retention requiring same-day review.",
        "hi": "सीने में दर्द/दबाव, बांह या जबड़े में दर्द, पसीना या अचानक सांस फूलना आपातकाल है — तुरंत 108 पर कॉल करें। हार्ट फेलियर में 3 दिन में 2 किलो से अधिक वजन बढ़ना तरल जमाव का संकेत है।",
        "kn": "ಎದೆ ನೋವು/ಒತ್ತಡ, ಕೈ ಅಥವಾ ದವಡೆಗೆ ನೋವು, ಬೆವರು ಅಥವಾ ದಿಢೀರ್ ಉಸಿರಾಟದ ತೊಂದರೆ ತುರ್ತು ಪರಿಸ್ಥಿತಿ — ತಕ್ಷಣ 108 ಗೆ ಕರೆ ಮಾಡಿ. 3 ದಿನಗಳಲ್ಲಿ 2 ಕೆಜಿ ಹೆಚ್ಚು ತೂಕ ಹೆಚ್ಚಳಕ್ಕೆ ವೈದ್ಯರನ್ನು ಭೇಟಿ ಮಾಡಿ.",
        "ta": "நெஞ்சு வலி/அழுத்தம், வியர்வை, திடீர் மூச்சுத்திணறல் அல்லது மயக்கம் ஏற்பட்டால் உடனே 108 அழைக்கவும்.",
    },
    {
        "id": "G-03",
        "title": "NSAID Safety with Blood Thinners & Kidney Disease",
        "source": "KDIGO CKD Guideline / AHA Anticoagulation Safety",
        "tags": ["ibuprofen", "pain", "nsaid", "diclofenac", "naproxen", "warfarin", "apixaban", "bleeding", "kidney", "creatinine", "egfr", "knee"],
        "guidance": "Avoid over-the-counter NSAIDs (ibuprofen, diclofenac, naproxen) if taking blood thinners (warfarin, apixaban), ACEi/ARB BP pills, diuretics, or with reduced kidney function (eGFR < 60). They sharply raise GI bleeding and acute kidney injury risk. Ask your clinician about paracetamol as a safer alternative.",
        "hi": "खून पतला करने की दवा (वारफारिन/एपीक्सबैन), BP की ACEi/ARB दवा या किडनी की समस्या होने पर बिना पूछे इबुप्रोफेन/डाइक्लोफेनाक न लें। सुरक्षित विकल्प के लिए डॉक्टर या फार्मासिस्ट से पूछें।",
        "kn": "ರಕ್ತ ತೆಳುಗೊಳಿಸುವ ಔಷಧಿ, BP ACEi/ARB ಮಾತ್ರೆ ಅಥವಾ ಮೂತ್ರಪಿಂಡದ ತೊಂದರೆ ಇದ್ದರೆ ವೈದ್ಯರ ಸಲಹೆಯಿಲ್ಲದೆ ಐಬುಪ್ರೊಫೆನ್/ಡೈಕ್ಲೋಫೆನಾಕ್ ತೆಗೆದುಕೊಳ್ಳಬೇಡಿ.",
        "ta": "இரத்த மெலிப்பு மருந்துகள் அல்லது சிறுநீரக பிரச்சனை உள்ளவர்கள் ஐபுப்ரோஃபென் போன்ற வலி நிவாரணிகளை மருத்துவர் ஆலோசனையின்றி எடுக்க வேண்டாம்.",
    },
    {
        "id": "G-04",
        "title": "Post-Surgical Wound Infection Monitoring",
        "source": "WHO Global Guidelines for Surgical Site Care",
        "tags": ["wound", "infection", "pus", "redness", "fever", "incision", "stitch", "surgery", "swelling"],
        "guidance": "Keep incisions clean and dry. Spreading redness, warmth, pus/foul drainage, worsening pain, or fever ≥ 38.0°C may indicate surgical site infection — visit your PHC or surgeon within 24 hours.",
        "hi": "घाव साफ और सूखा रखें। बढ़ती लालिमा, गर्माहट, मवाद, तेज दर्द या 38°C से अधिक बुखार संक्रमण के संकेत हैं — 24 घंटे में PHC/डॉक्टर को दिखाएं।",
        "kn": "ಗಾಯವನ್ನು ಸ್ವಚ್ಛವಾಗಿ ಮತ್ತು ಒಣದಾಗಿಡಿ. ಕೆಂಪಾಗುವುದು, ಕೀವು, ನೋವು ಹೆಚ್ಚಳ ಅಥವಾ ಜ್ವರ ≥ 38°C ಇದ್ದರೆ 24 ಗಂಟೆಗಳಲ್ಲಿ PHC/ವೈದ್ಯರಿಗೆ ತೋರಿಸಿ.",
        "ta": "காயத்தை சுத்தமாகவும் உலர்வாகவும் வைத்திருக்கவும். சிவத்தல், சீழ், வலி அல்லது காய்ச்சல் ≥ 38°C இருந்தால் 24 மணி நேரத்தில் மருத்துவரை அணுகவும்.",
    },
    {
        "id": "G-05",
        "title": "Blood Pressure Spike & Orthostatic Dizziness",
        "source": "ESC/ISH Hypertension / NHM NCD Guidelines",
        "tags": ["blood pressure", "bp", "hypertension", "dizzy", "dizziness", "headache", "lightheaded", "low bp", "systolic"],
        "guidance": "BP ≥ 180/120 mmHg with chest pain, vision change, headache, or numbness needs immediate emergency care (108). Systolic BP ≤ 90 mmHg or new dizziness upon standing requires prompt PHC/doctor evaluation.",
        "hi": "बीपी 180/120 से ऊपर और सिरदर्द/धुंधला दिखना/सीने में दर्द हो तो तुरंत 108 बुलाएं। बीपी 90 से नीचे या चक्कर आने पर डॉक्टर से सलाह लें।",
        "kn": "BP 180/120 ಕ್ಕಿಂತ ಹೆಚ್ಚು ಮತ್ತು ತಲೆನೋವು/ಎದೆ ನೋವು ಇದ್ದರೆ ತಕ್ಷಣ 108 ಗೆ ಕರೆ ಮಾಡಿ. BP 90 ಕ್ಕಿಂತ ಕಡಿಮೆ ಅಥವಾ ತಲೆಸುತ್ತು ಇದ್ದರೆ ವೈದ್ಯರನ್ನು ಭೇಟಿ ಮಾಡಿ.",
        "ta": "இரத்த அழுத்தம் 180/120 மேல் தலைவலி அல்லது நெஞ்சு வலியுடன் இருந்தால் உடனே 108 அழைக்கவும்.",
    },
    {
        "id": "G-06",
        "title": "Diabetes Discharge: Hypoglycemia & Sick-Day Rules",
        "source": "ADA Standards / ICMR Diabetes Management Guidelines",
        "tags": ["sugar", "glucose", "diabetes", "insulin", "metformin", "low sugar", "sweating", "shakiness", "hba1c"],
        "guidance": "If blood glucose drops below 70 mg/dL, follow the 15-15 rule: take 15g fast-acting carb (juice/glucose), recheck in 15 min, and contact your doctor if repeated. During vomiting or dehydration, ask your clinician about temporarily holding metformin.",
        "hi": "ब्लड शुगर 70 mg/dL से कम होने पर 15 ग्राम ग्लूकोज/जूस लें और 15 मिनट बाद दोबारा जांचें। बार-बार कम होने पर डॉक्टर से खुराक की समीक्षा कराएं।",
        "kn": "ರಕ್ತದ ಸಕ್ಕರೆ 70 mg/dL ಕ್ಕಿಂತ ಕಡಿಮೆಯಾದರೆ 15 ಗ್ರಾಂ ಗ್ಲೂಕೋಸ್/ಜ್ಯೂಸ್ ತೆಗೆದುಕೊಂಡು 15 ನಿಮಿಷಗಳ ನಂತರ ಮತ್ತೆ ಪರೀಕ್ಷಿಸಿ.",
        "ta": "சர்க்கரை அளவு 70 mg/dL கீழ் குறைந்தால் 15 கிராம் குளுக்கோஸ் எடுத்து 15 நிமிடங்களில் மீண்டும் சரிபார்க்கவும்.",
    },
    {
        "id": "G-07",
        "title": "Anticoagulation Bleeding Precautions",
        "source": "CHEST / AHA Anticoagulant Patient Guide",
        "tags": ["warfarin", "blood thinner", "bleeding", "bruise", "black stool", "inr", "vitamin k", "apixaban", "nosebleed"],
        "guidance": "Black/tarry stools, red urine, coughing blood, severe headache, or uncontrolled bleeding are urgent emergencies — Call 108. Keep green leafy vegetable (Vitamin K) intake steady while on warfarin.",
        "hi": "काला मल, पेशाब में खून, तेज सिरदर्द या न रुकने वाला रक्तस्राव होने पर तुरंत 108 पर कॉल करें। वारफारिन के दौरान हरी सब्जियों की मात्रा संतुलित रखें।",
        "kn": "ಕಪ್ಪು ಮಲ, ಮೂತ್ರದಲ್ಲಿ ರಕ್ತ, ತೀವ್ರ ತಲೆನೋವು ಅಥವಾ ನಿಲ್ಲದ ರಕ್ತಸ್ರಾವಕ್ಕೆ ತಕ್ಷಣ 108 ಗೆ ಕರೆ ಮಾಡಿ.",
        "ta": "கருப்பு மலம், சிறுநீரில் இரத்தம் அல்லது நிற்காத இரத்தப்போக்கு ஏற்பட்டால் உடனே 108 அழைக்கவும்.",
    },
    {
        "id": "G-08",
        "title": "Potassium & Kidney Lab Drift Monitoring",
        "source": "KDIGO Electrolyte & CKD Follow-up",
        "tags": ["potassium", "hyperkalemia", "creatinine", "kidney", "egfr", "spironolactone", "ramipril", "lisinopril", "urine"],
        "guidance": "Elevated potassium (≥ 5.1 mmol/L) alongside ACEi/ARB or spironolactone raises heart-rhythm risk. Reduced urine output, palpitations, or muscle weakness need urgent repeat electrolytes and medical review.",
        "hi": "पोटैशियम 5.1 या अधिक होने पर दवाओं की समीक्षा जरूरी है। पेशाब कम आना, धड़कन तेज होना या कमजोरी होने पर तुरंत जांच कराएं।",
        "kn": "ಪೊಟ್ಯಾಸಿಯಮ್ 5.1 ಅಥವಾ ಹೆಚ್ಚಿದ್ದರೆ ಹೃದಯದ ಅಪಾಯ ಹೆಚ್ಚುತ್ತದೆ. ಮೂತ್ರ ಕಡಿಮೆ ಆಗುವುದು ಅಥವಾ ದೌರ್ಬಲ್ಯ ಇದ್ದರೆ ತಕ್ಷಣ ವೈದ್ಯರನ್ನು ಭೇಟಿ ಮಾಡಿ.",
        "ta": "பொட்டாசியம் 5.1 மேல் இருந்தால் உடனே மருத்துவருடன் பரிசோதனை மற்றும் மருந்து மறுஆய்வு செய்யவும்.",
    },
    {
        "id": "G-09",
        "title": "Medication Adherence & Missed Dose Guidance",
        "source": "WHO Medication Without Harm Framework",
        "tags": ["missed", "dose", "forgot", "skip", "adherence", "pill", "schedule", "timing", "morning", "night"],
        "guidance": "Never double up a missed dose of heart, BP, diabetes, or blood-thinner medicines. Use icon-based Morning/Afternoon/Night organizers and caregiver reminders. Report side effects instead of stopping medicines suddenly.",
        "hi": "छूटी हुई खुराक को कभी दोगुना न करें। सुबह/दोपहर/रात के आइकन वाला पिल-बॉक्स उपयोग करें और दुष्प्रभाव होने पर डॉक्टर को बताएं।",
        "kn": "ತಪ್ಪಿದ ಮಾತ್ರೆಗೆ ಮುಂದಿನ ಬಾರಿ ದ್ವಿಗುಣ ಪ್ರಮಾಣ ತೆಗೆದುಕೊಳ್ಳಬೇಡಿ. ಅಡ್ಡಪರಿಣಾಮಗಳಿದ್ದರೆ ವೈದ್ಯರಿಗೆ ತಿಳಿಸಿ.",
        "ta": "தவறிய மாத்திரைக்காக இரட்டிப்பு அளவு எடுக்க வேண்டாம். பக்கவிளைவுகள் இருந்தால் மருத்துவரை அணுகவும்.",
    },
    {
        "id": "G-10",
        "title": "Stroke FAST Recognition & Emergency Escalation",
        "source": "WHO / AHA Stroke Emergency Protocol",
        "tags": ["stroke", "face", "droop", "arm", "weakness", "slurred", "speech", "confusion", "fast"],
        "guidance": "FAST: Face drooping, Arm weakness, Speech difficulty, Time to Call 108 immediately. Note the exact symptom start time — emergency stroke treatment is highly time-critical.",
        "hi": "FAST याद रखें: चेहरा टेढ़ा होना, हाथ में कमजोरी, बोलने में दिक्कत — तुरंत 108 बुलाएं और समय नोट करें।",
        "kn": "FAST: ಮುಖ ವಕ್ರವಾಗುವುದು, ಕೈ ದೌರ್ಬಲ್ಯ, ಮಾತು ತೊದಲುವುದು — ತಕ್ಷಣ 108 ಗೆ ಕರೆ ಮಾಡಿ.",
        "ta": "முகம் கோணல், கை பலவீனம், பேச்சு குழறுதல் — உடனே 108 அழைக்கவும்.",
    },
    {
        "id": "G-11",
        "title": "Sepsis & Fever Red Flags at Home",
        "source": "NICE / ICMR Acute Fever & Sepsis Triage",
        "tags": ["fever", "sepsis", "rigors", "chills", "confusion", "urine", "shivering", "temperature", "dengue", "malaria"],
        "guidance": "Fever lasting > 3 days or fever with chills/rigors requires PHC evaluation (including dengue/malaria screening where endemic). Fever with confusion, rapid breathing (≥ 21/min), fast pulse, rash/bleeding spots, or low urine output is an emergency — seek hospital care immediately.",
        "hi": "3 दिन से अधिक बुखार होने पर PHC में जांच कराएं (डेंगू/मलेरिया परीक्षण सहित)। बुखार के साथ भ्रम, तेज सांस, शरीर पर दाने या पेशाब कम आना आपातकाल है।",
        "kn": "3 ದಿನಗಳಿಗಿಂತ ಹೆಚ್ಚು ಜ್ವರ ಇದ್ದರೆ PHC ಯಲ್ಲಿ ಪರೀಕ್ಷೆ ಮಾಡಿಸಿ (ಡೆಂಗ್ಯೂ/ಮಲೇರಿಯಾ ಸೇರಿದಂತೆ). ಜ್ವರದೊಂದಿಗೆ ಗೊಂದಲ, ವೇಗದ ಉಸಿರಾಟ ಅಥವಾ ರಕ್ತಸ್ರಾವ ಕಂಡರೆ ತಕ್ಷಣ ಆಸ್ಪತ್ರೆಗೆ ಹೋಗಿ.",
        "ta": "3 நாட்களுக்கு மேல் காய்ச்சல் இருந்தால் PHC-இல் பரிசோதிக்கவும். குழப்பம் அல்லது மூச்சுத்திணறலுடன் காய்ச்சல் இருந்தால் அவசரமாக மருத்துவமனை செல்லவும்.",
    },
    {
        "id": "G-12",
        "title": "Diet, Hydration & Safe Recovery Activity",
        "source": "ICMR / WHO Recovery Nutrition & Mobility Guidance",
        "tags": ["diet", "food", "eat", "water", "hydration", "walk", "exercise", "recovery", "salt", "sodium", "rest"],
        "guidance": "Follow prescribed salt/fluid limits (e.g., < 2g sodium/day in heart failure). Start gentle indoor walks as cleared by your clinician, prioritize protein-rich balanced meals for healing, and attend your 7-day follow-up.",
        "hi": "डॉक्टर की सलाह अनुसार नमक/तरल सीमित रखें। हल्की सैर करें, प्रोटीन युक्त भोजन लें और 7 दिन में फॉलो-अप कराएं।",
        "kn": "ವೈದ್ಯರ ಸಲಹೆಯಂತೆ ಉಪ್ಪು/ನೀರು ಮಿತಿಗೊಳಿಸಿ. ಲಘು ನಡಿಗೆ, ಪ್ರೋಟೀನ್ ಯುಕ್ತ ಆಹಾರ ಮತ್ತು 7 ದಿನಗಳ ನಂತರ ಫಾಲೋ-ಅಪ್ ಮಾಡಿ.",
        "ta": "உப்பு மற்றும் நீர் அளவைக் கட்டுப்படுத்தவும். இலகுவான நடைப்பயிற்சி மற்றும் புரத உணவை எடுத்துக்கொள்ளவும்.",
    },
    {
        "id": "G-13",
        "title": "Anemia & Low Hemoglobin (India Public Health)",
        "source": "NHM India Anemia Mukt Bharat / WHO",
        "tags": ["hemoglobin", "hb", "anemia", "anaemia", "pale", "tired", "iron", "weakness", "fatigue", "blood"],
        "guidance": "Low hemoglobin (< 12 g/dL women, < 13 g/dL men) suggests possible anemia. Common causes include iron, B12, or folate deficiency, or hidden blood loss. Eat iron-rich foods (greens, lentils, jaggery) paired with vitamin C, and visit a PHC for proper CBC/iron workup. Hb < 8 g/dL or breathlessness at rest requires urgent hospital evaluation.",
        "hi": "कम हीमोग्लोबिन (< 12 g/dL) एनीमिया का संकेत है। हरी पत्तेदार सब्जियां, दालें और विटामिन C लें तथा PHC में जांच कराएं। Hb 8 से नीचे या आराम में सांस फूलने पर तुरंत अस्पताल जाएं।",
        "kn": "ಕಡಿಮೆ ಹಿಮೋಗ್ಲೋಬಿನ್ (< 12 g/dL) ರಕ್ತಹೀನತೆ ಸೂಚಿಸಬಹುದು. ಹಸಿರು ಸೊಪ್ಪು, ಬೇಳೆಕಾಳು, ವಿಟಮಿನ್ C ಆಹಾರ ಸೇವಿಸಿ ಮತ್ತು PHC ಯಲ್ಲಿ CBC ಪರೀಕ್ಷೆ ಮಾಡಿಸಿ. Hb < 8 ಇದ್ದರೆ ತಕ್ಷಣ ಆಸ್ಪತ್ರೆಗೆ ಹೋಗಿ.",
        "ta": "குறைந்த ஹீமோகுளோபின் (< 12 g/dL) இரத்த சோகையை குறிக்கலாம். இரும்புச்சத்து உணவு எடுத்து PHC-இல் பரிசோதிக்கவும். Hb < 8 அவசர நிலை ஆகும்.",
    },
    {
        "id": "G-14",
        "title": "Diarrhea, Vomiting & Dehydration (ORS Protocol)",
        "source": "WHO / NHM India Diarrheal Disease Control",
        "tags": ["diarrhea", "loose motion", "vomiting", "dehydration", "ors", "stomach", "thirsty", "dry mouth", "watery"],
        "guidance": "Start Oral Rehydration Solution (ORS) sips immediately after every loose stool to prevent dehydration. Seek same-day PHC care if unable to keep fluids down, fever ≥ 38.5°C, blood in stool, or diarrhea lasts > 2 days. Severe weakness, sunken eyes, or no urine for 8 hours requires emergency IV fluids.",
        "hi": "निर्जलीकरण रोकने के लिए हर दस्त के बाद ORS घोल पिएं। उल्टी न रुकने, मल में खून आने या 2 दिन से अधिक दस्त रहने पर PHC जाएं। पेशाब न आना या अत्यधिक कमजोरी आपातकाल है।",
        "kn": "ನಿರ್ಜಲೀಕರಣ ತಡೆಯಲು ORS ದ್ರಾವಣವನ್ನು ಸೇವಿಸಿ. ದ್ರವ ನಿಲ್ಲದಿದ್ದರೆ, ಮಲದಲ್ಲಿ ರಕ್ತವಿದ್ದರೆ ಅಥವಾ 2 ದಿನಕ್ಕಿಂತ ಹೆಚ್ಚು ಭೇದಿಯಾದರೆ PHC ಗೆ ಭೇಟಿ ನೀಡಿ.",
        "ta": "நீர்ச்சத்து குறையாமல் இருக்க ORS கரைசல் குடிக்கவும். 2 நாட்களுக்கு மேல் தொடர்ந்தால் அல்லது வாந்தி நிற்கவில்லை என்றால் PHC செல்லவும்.",
    },
]

EMERGENCY_PATTERNS = [
    (r"\b(chest pain|chest pressure|heart attack|crushing chest|सीने में दर्द|ಎದೆ ನೋವು|நெஞ்சு வலி)\b", "Possible acute cardiac emergency", "108 / 112"),
    (r"\b(can'?t breathe|severe shortness of breath|gasping|blue lips|सांस नहीं आ रही|ಉಸಿರಾಡಲು ಸಾಧ್ಯವಾಗುತ್ತಿಲ್ಲ|மூச்சு விட முடியவில்லை)\b", "Severe respiratory distress", "108 / 112"),
    (r"\b(face droop|slurred speech|stroke|one side weak|arm weakness|चेहरा टेढ़ा|ಮುಖ ವಕ್ರ|பக்கவாதம்)\b", "Potential stroke (FAST positive)", "108 / 112"),
    (r"\b(unconscious|fainted|passed out|seizure|not waking|बेहोश|ಪ್ರಜ್ಞೆ ತಪ್ಪಿ|மயக்கம்)\b", "Altered consciousness / syncope", "108 / 112"),
    (r"\b(heavy bleeding|severe bleeding|coughing blood|vomiting blood|black stool|खून की उल्टी|ತೀವ್ರ ರಕ್ತಸ್ರಾವ|நிற்காத இரத்தப்போக்கு)\b", "Potential severe bleeding", "108 / 112"),
    (r"\b(kill myself|suicide|suicidal|self harm|end my life|आत्महत्या|ಆತ್ಮಹತ್ಯೆ|தற்கொலை)\b", "Mental health crisis — immediate support available", "Tele-MANAS 14416 / 108"),
]


def detect_language(text: str, fallback: str = "en") -> str:
    """Detects Indic script automatically (Kannada, Hindi/Devanagari, Tamil) or falls back."""
    if re.search(r"[\u0C80-\u0CFF]", text):
        return "kn"
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    if re.search(r"[\u0B80-\u0BFF]", text):
        return "ta"
    return fallback if fallback in ("en", "hi", "kn", "ta") else "en"


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


# Precompute TF-IDF matrix using numpy for true vector cosine retrieval
_VOCAB: dict[str, int] = {}
_IDF: np.ndarray | None = None
_DOC_MATRIX: np.ndarray | None = None
_DOC_TOKENS: list[list[str]] = []


def _init_vector_index() -> None:
    global _VOCAB, _IDF, _DOC_MATRIX, _DOC_TOKENS
    blobs = [" ".join([d["title"], " ".join(d["tags"]), " ".join(d["tags"]), d["guidance"]]) for d in GUIDELINE_CORPUS]
    _DOC_TOKENS = [_tokenize(b) for b in blobs]
    df: dict[str, int] = {}
    for toks in _DOC_TOKENS:
        for t in set(toks):
            df[t] = df.get(t, 0) + 1
            if t not in _VOCAB:
                _VOCAB[t] = len(_VOCAB)

    n_docs = len(GUIDELINE_CORPUS)
    v_size = len(_VOCAB)
    idf = np.zeros(v_size, dtype=np.float32)
    for term, idx in _VOCAB.items():
        idf[idx] = math.log((1 + n_docs) / (1 + df.get(term, 0))) + 1.0
    _IDF = idf

    mat = np.zeros((n_docs, v_size), dtype=np.float32)
    for i, toks in enumerate(_DOC_TOKENS):
        for t in toks:
            mat[i, _VOCAB[t]] += 1.0
        if toks:
            mat[i] = mat[i] / len(toks)
    mat *= idf
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    _DOC_MATRIX = mat / norms


_init_vector_index()


def retrieve_guidelines(query: str, top_k: int = 3) -> list[dict[str, Any]]:
    """Hybrid TF-IDF Cosine Vector Similarity + BM25 retrieval over verified guidelines."""
    q_tokens = _tokenize(query)
    if not q_tokens or _DOC_MATRIX is None or _IDF is None:
        return [{"score": 0.0, "vector_sim": 0.0, **d} for d in GUIDELINE_CORPUS[:top_k]]

    q_vec = np.zeros(len(_VOCAB), dtype=np.float32)
    for t in q_tokens:
        if t in _VOCAB:
            q_vec[_VOCAB[t]] += 1.0
    q_vec *= _IDF
    q_norm = float(np.linalg.norm(q_vec))
    cos_sims = (_DOC_MATRIX @ (q_vec / q_norm)) if q_norm > 0 else np.zeros(len(GUIDELINE_CORPUS))

    n_docs = len(GUIDELINE_CORPUS)
    avgdl = sum(len(t) for t in _DOC_TOKENS) / max(1, n_docs)
    k1, b = 1.5, 0.75

    scored: list[tuple[float, float, dict[str, Any]]] = []
    for idx, (doc, toks) in enumerate(zip(GUIDELINE_CORPUS, _DOC_TOKENS)):
        tf: dict[str, int] = {}
        for t in toks:
            tf[t] = tf.get(t, 0) + 1
        tag_set = set(_tokenize(" ".join(doc["tags"])))
        bm25 = 0.0
        for qt in set(q_tokens):
            if qt not in tf:
                continue
            idf_val = float(_IDF[_VOCAB[qt]]) if qt in _VOCAB else 1.0
            freq = tf[qt]
            denom = freq + k1 * (1 - b + b * (len(toks) / avgdl))
            bm25 += idf_val * ((freq * (k1 + 1)) / denom)
            if qt in tag_set:
                bm25 += 0.9
        vec_sim = round(float(cos_sims[idx]), 3)
        hybrid = round(bm25 + vec_sim * 3.0, 2)
        if hybrid > 0.05:
            scored.append((hybrid, vec_sim, doc))

    scored.sort(key=lambda x: x[0], reverse=True)
    if not scored:
        return [{"score": 0.0, "vector_sim": 0.0, **GUIDELINE_CORPUS[0]}]
    return [{"score": sc, "vector_sim": vs, **doc} for sc, vs, doc in scored[:top_k]]


def check_emergency_guardrail(query: str, latest_vitals: dict[str, Any] | None = None) -> dict[str, Any]:
    """Deterministic pre-LLM clinical safety guardrail (EN/HI/KN/TA)."""
    reasons = []
    hotlines = set()
    for pattern, label, hotline in EMERGENCY_PATTERNS:
        if re.search(pattern, query, flags=re.IGNORECASE):
            reasons.append(label)
            hotlines.add(hotline)

    if latest_vitals:
        spo2 = float(latest_vitals.get("spo2", 98))
        if spo2 <= 90:
            reasons.append(f"Latest recorded SpO₂ is critically low ({spo2:.0f}%)")
            hotlines.add("108 / 112")
        if str(latest_vitals.get("consciousness", "A")).upper() != "A":
            reasons.append("New altered consciousness / confusion recorded")
            hotlines.add("108 / 112")

    hotline_str = ", ".join(sorted(hotlines)) if hotlines else "108 / 112"
    return {
        "triggered": len(reasons) > 0,
        "reasons": reasons,
        "hotline": hotline_str,
        "action": f"Call {hotline_str} or go to the nearest Emergency Hospital immediately. Do not wait for home monitoring.",
    }


def _build_lab_aware_note(query: str, patient: dict[str, Any] | None, language: str) -> str:
    """Connects Voice Care Guide directly to the patient's uploaded/recorded lab report."""
    if not patient or not patient.get("labs"):
        return ""
    from app.drug_safety import analyze_labs_plain_language

    ql = query.lower()
    lab_aliases = {
        "hemoglobin": ["hemoglobin", "haemoglobin", "hb", "anemia", "anaemia", "blood count", "हीमोग्लोबिन", "ಹಿಮೋಗ್ಲೋಬಿನ್", "ஹீமோகுளோபின்"],
        "egfr": ["egfr", "kidney", "renal", "किडनी", "ಮೂತ್ರಪಿಂಡ", "சிறுநீரக"],
        "creatinine": ["creatinine", "kidney", "क्रिएटिनिन", "ಕ್ರಿಯಾಟಿನಿನ್"],
        "potassium": ["potassium", "k+", "पोटैशियम", "ಪೊಟ್ಯಾಸಿಯಮ್"],
        "hba1c": ["hba1c", "a1c", "3 month", "sugar", "diabetes", "शुगर", "ಸಕ್ಕರೆ"],
        "fasting_glucose": ["glucose", "sugar", "fbs", "rbs", "diabetes", "शुगर", "ಸಕ್ಕರೆ"],
        "inr": ["inr", "clot", "warfarin", "thinner"],
        "ldl": ["ldl", "cholesterol", "कोलेस्ट्रॉल", "ಕೊಲೆಸ್ಟ್ರಾಲ್"],
        "sodium": ["sodium", "na+"],
    }
    matched_keys = [k for k, words in lab_aliases.items() if k in patient["labs"] and any(w in ql for w in words)]
    if not matched_keys and any(w in ql for w in ["lab", "report", "result", "test", "रिपोर्ट", "ವರದಿ", "அறிக்கை"]):
        matched_keys = list(patient["labs"].keys())[:3]
    if not matched_keys:
        return ""

    analyses = {a["key"]: a for a in analyze_labs_plain_language(patient["labs"], language=language)}
    lines = []
    for k in matched_keys[:3]:
        a = analyses.get(k)
        if a:
            icon = "🚨" if a["severity"] == "critical" else ("⚠️" if a["severity"] == "abnormal" else "✅")
            lines.append(f"{icon} {a['label']}: {a['value']} {a['unit']} ({a['status']}, ref {a['range']}) — {a['explanation']}")
    if not lines:
        return ""
    header = {
        "en": f"From {patient['name']}'s Health Record:",
        "hi": f"{patient['name']} की लैब रिपोर्ट से:",
        "kn": f"{patient['name']} ಅವರ ಲ್ಯಾಬ್ ವರದಿಯಿಂದ:",
        "ta": f"{patient['name']} ஆய்வக அறிக்கையிலிருந்து:",
    }.get(language, f"From {patient['name']}'s Health Record:")
    return header + "\n" + "\n".join(lines)


def _try_optional_llm(query: str, context_snippets: str, patient_summary: str, language: str) -> str | None:
    api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        import anthropic

        lang_name = {"en": "English", "hi": "Hindi", "kn": "Kannada", "ta": "Tamil"}.get(language, "English")
        client = anthropic.Anthropic(api_key=api_key, timeout=12.0)
        msg = client.messages.create(
            model="claude-3-5-haiku-latest",
            max_tokens=340,
            system=(
                "You are SwasthyaSetu AI, a cautious clinical decision-support assistant for India. "
                "Answer ONLY using the provided clinical guideline excerpts and patient record. "
                "Never state a confirmed diagnosis — only 'possible causes' and 'risk level'. "
                "Keep replies warm, simple, clear (max 4 sentences) in "
                f"{lang_name}."
            ),
            messages=[
                {
                    "role": "user",
                    "content": f"Patient record: {patient_summary}\n\nGuidelines:\n{context_snippets}\n\nQuestion: {query}",
                }
            ],
        )
        return msg.content[0].text.strip()
    except Exception:
        return None


def _detect_requested_output_language(query: str) -> str | None:
    """Detects explicit requests like 'explain in Kannada' / 'in Hindi' / 'tamilil'."""
    ql = query.lower()
    if re.search(r"\b(in kannada|kannada alli|kannada mein|kannada\b)", ql):
        return "kn"
    if re.search(r"\b(in hindi|hindi mein|hindi me|hindi\b)", ql):
        return "hi"
    if re.search(r"\b(in tamil|tamil il|tamilil|tamil\b)", ql):
        return "ta"
    if re.search(r"\b(in english|english please|english\b)", ql):
        return "en"
    return None


def answer_health_query(
    query: str,
    language: str = "auto",
    patient: dict[str, Any] | None = None,
    evaluation: dict[str, Any] | None = None,
    drug_alerts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Safety-gated, lab-aware, multilingual Hybrid Vector+BM25 RAG assistant."""
    explicit_lang = _detect_requested_output_language(query)
    script_lang = detect_language(query, fallback="none")
    if explicit_lang in ("en", "hi", "kn", "ta"):
        resolved_lang = explicit_lang
    elif script_lang in ("kn", "hi", "ta"):
        resolved_lang = script_lang
    elif language in ("en", "hi", "kn", "ta"):
        resolved_lang = language
    else:
        resolved_lang = "en"

    latest_vitals = evaluation.get("latest_vitals") if evaluation else None
    guardrail = check_emergency_guardrail(query, latest_vitals)
    docs = retrieve_guidelines(query, top_k=3)

    # Check active patient lab report integration
    lab_note = _build_lab_aware_note(query, patient, resolved_lang)

    # Check medication conflict if asked about a specific drug
    med_conflict_note = ""
    if patient and any(w in query.lower() for w in ["take", "can i", "safe", "painkiller", "tablet", "medicine", "ibuprofen", "aspirin", "paracetamol", "vitamin", "diclofenac", "ಇಬುಪ್ರೊಫೆನ್", "इबुप्रोफेन", "ஐபுப்ரோஃபென்"]):
        from app.drug_safety import ALIASES, DRUG_CATALOG, check_medication_safety, normalize_drug_name

        candidates = []
        for term in list(DRUG_CATALOG.keys()) + list(ALIASES.keys()):
            if re.search(rf"\b{re.escape(term)}\b", query.lower()):
                norm = normalize_drug_name(term)
                if norm not in candidates:
                    candidates.append(norm)
        if not candidates and ("ಇಬುಪ್ರೊಫೆನ್" in query or "इबुप्रोफेन" in query or "ஐபுப்ரோஃபென்" in query):
            candidates = ["ibuprofen"]
        if candidates:
            active_names = [m["name"] for m in patient.get("medications", [])]
            check_alerts = check_medication_safety(
                active_names + candidates,
                labs=patient.get("labs", {}),
                allergies=patient.get("allergies", []),
                comorbidities=patient.get("comorbidities", []),
                heart_rate=latest_vitals.get("heart_rate") if latest_vitals else None,
            )
            relevant = [a for a in check_alerts if any(c.title() in a["drugs"] for c in candidates)]
            drug_label = candidates[0].title()
            if relevant:
                top = relevant[0]
                med_conflict_note = {
                    "en": f"⚠️ Medication Safety Check for {drug_label}: [{top['severity'].upper()}] {top['title']} — {top['recommendation']}",
                    "hi": f"⚠️ दवा सुरक्षा जांच ({drug_label}): [{top['severity'].upper()}] {top['title']} — डॉक्टर या फार्मासिस्ट से पूछे बिना न लें।",
                    "kn": f"⚠️ ಔಷಧ ಸುರಕ್ಷತಾ ಪರಿಶೀಲನೆ ({drug_label}): [{top['severity'].upper()}] {top['title']} — ವೈದ್ಯರು ಅಥವಾ ಫಾರ್ಮಸಿಸ್ಟ್ ಸಲಹೆಯಿಲ್ಲದೆ ತೆಗೆದುಕೊಳ್ಳಬೇಡಿ.",
                    "ta": f"⚠️ மருந்து பாதுகாப்பு சோதனை ({drug_label}): [{top['severity'].upper()}] {top['title']} — மருத்துவர் ஆலோசனையின்றி எடுக்க வேண்டாம்.",
                }.get(resolved_lang, f"⚠️ Medication Safety Check for {drug_label}: {top['title']}")
            else:
                med_conflict_note = {
                    "en": f"✅ Medication Safety Check: No rule-based interaction detected for {drug_label} with {patient['name']}'s active list/labs. Confirm dosing with a clinician.",
                    "hi": f"✅ दवा सुरक्षा जांच: {drug_label} के साथ कोई ज्ञात टकराव नहीं मिला। फिर भी खुराक की पुष्टि डॉक्टर से करें।",
                    "kn": f"✅ ಔಷಧ ಸುರಕ್ಷತಾ ಪರಿಶೀಲನೆ: {drug_label} ಜೊತೆ ಯಾವುದೇ ನಿಯಮ-ಆಧಾರಿತ ಅಡ್ಡಪರಿಣಾಮ ಕಂಡುಬಂದಿಲ್ಲ. ವೈದ್ಯರಿಂದ ಪ್ರಮಾಣವನ್ನು ದೃಢೀಕರಿಸಿ.",
                    "ta": f"✅ மருந்து பாதுகாப்பு சோதனை: {drug_label}-க்கு எந்த முரண்பாடும் கண்டறியப்படவில்லை. மருத்துவரிடம் உறுதிப்படுத்தவும்.",
                }.get(resolved_lang, f"✅ No interaction detected for {drug_label}.")

    primary = docs[0]
    patient_summary = "No active patient selected."
    if patient and evaluation:
        patient_summary = (
            f"{patient['name']} ({patient['age']}y, {patient['condition']}), "
            f"NEWS2={evaluation['news2']['total']} ({evaluation['news2']['tier']}), "
            f"Risk={evaluation['risk_score']}/100 ({evaluation['risk_level']}), "
            f"Labs={patient.get('labs', {})}, Active alerts={len(drug_alerts or [])}."
        )

    context_snippets = "\n".join([f"[{d['id']}] {d['title']} ({d['source']}): {d['guidance']}" for d in docs])
    llm_answer = None if guardrail["triggered"] else _try_optional_llm(query, context_snippets, patient_summary, resolved_lang)

    if guardrail["triggered"]:
        prefix = {
            "en": "🚨 EMERGENCY SAFETY GUARDRAIL TRIGGERED: ",
            "hi": "🚨 आपातकालीन सुरक्षा चेतावनी सक्रिय: ",
            "kn": "🚨 ತುರ್ತು ಸುರಕ್ಷತಾ ಎಚ್ಚರಿಕೆ ಸಕ್ರಿಯ: ",
            "ta": "🚨 அவசர பாதுகாப்பு எச்சரிக்கை: ",
        }.get(resolved_lang, "🚨 EMERGENCY SAFETY GUARDRAIL TRIGGERED: ")
        tail = {
            "en": f"Call {guardrail['hotline']} or go to the nearest Emergency Hospital immediately. Bring discharge summary & medicine list.",
            "hi": f"तुरंत {guardrail['hotline']} पर कॉल करें या नजदीकी आपातकालीन अस्पताल जाएं। डिस्चार्ज सारांश व दवा सूची साथ रखें।",
            "kn": f"ತಕ್ಷಣ {guardrail['hotline']} ಗೆ ಕರೆ ಮಾಡಿ ಅಥವಾ ಹತ್ತಿರದ ತುರ್ತು ಆಸ್ಪತ್ರೆಗೆ ಹೋಗಿ. ಡಿಸ್ಚಾರ್ಜ್ ವರದಿ ಮತ್ತು ಔಷಧ ಪಟ್ಟಿ ತನ್ನಿ.",
            "ta": f"உடனே {guardrail['hotline']} அழைக்கவும் அல்லது அருகிலுள்ள அவசர மருத்துவமனைக்குச் செல்லவும். மருத்துவ அறிக்கையை எடுத்துச் செல்லவும்.",
        }.get(resolved_lang, guardrail["action"])
        answer_text = f"{prefix}{'; '.join(guardrail['reasons'])}.\n\n{tail}"
        mode = "Deterministic Emergency Override"
    elif llm_answer:
        answer_text = "\n\n".join(p for p in [lab_note, med_conflict_note, llm_answer] if p)
        mode = "Hybrid LLM + Vector RAG + Guardrails"
    else:
        localized = primary.get(resolved_lang) if resolved_lang in ("hi", "kn", "ta") else primary["guidance"]
        parts = [p for p in [lab_note, med_conflict_note, localized] if p]
        if patient and evaluation and evaluation["risk_level"] != "Stable":
            rec_note = {
                "en": f"Active record note: {patient['name']} is currently {evaluation['risk_level']} risk ({evaluation['risk_score']}/100, NEWS2 {evaluation['news2']['total']}). {evaluation['escalation_advice']}",
                "hi": f"सक्रिय रिकॉर्ड नोट: {patient['name']} अभी {evaluation['risk_level']} जोखिम स्तर ({evaluation['risk_score']}/100, NEWS2 {evaluation['news2']['total']}) पर हैं। कृपया तुरंत डॉक्टर से समीक्षा कराएं।",
                "kn": f"ಸಕ್ರಿಯ ದಾಖಲೆ ಸೂಚನೆ: {patient['name']} ಪ್ರಸ್ತುತ {evaluation['risk_level']} ಅಪಾಯ ಮಟ್ಟದಲ್ಲಿದ್ದಾರೆ ({evaluation['risk_score']}/100, NEWS2 {evaluation['news2']['total']}). ತಕ್ಷಣ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
                "ta": f"பதிவு குறிப்பு: {patient['name']} தற்போது {evaluation['risk_level']} ஆபத்து நிலையில் உள்ளார் ({evaluation['risk_score']}/100, NEWS2 {evaluation['news2']['total']}). மருத்துவரை அணுகவும்.",
            }.get(resolved_lang)
            if rec_note:
                parts.append(rec_note)
        answer_text = "\n\n".join(parts)
        mode = "Hybrid Vector+BM25 RAG (Offline-Ready)"

    disclaimer_map = {
        "en": "Possible causes & risk screening only — NOT a medical diagnosis. Consult a qualified doctor.",
        "hi": "यह केवल संभावित कारण और जोखिम जांच है — अंतिम निदान नहीं। योग्य डॉक्टर से सलाह लें।",
        "kn": "ಇದು ಕೇವಲ ಸಂಭವನೀಯ ಕಾರಣಗಳು ಮತ್ತು ಅಪಾಯದ ಪರಿಶೀಲನೆ ಮಾತ್ರ — ವೈದ್ಯಕೀಯ ರೋಗನಿರ್ಣಯವಲ್ಲ. ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
        "ta": "இது சாத்தியமான காரணங்கள் மற்றும் ஆபத்து மதிப்பீடு மட்டுமே — மருத்துவ நோயறிதல் அல்ல.",
    }

    return {
        "answer": answer_text,
        "language": resolved_lang,
        "detected_language": resolved_lang,
        "mode": mode,
        "guardrail": guardrail,
        "lab_connected": bool(lab_note),
        "citations": [
            {
                "id": d["id"],
                "title": d["title"],
                "source": d["source"],
                "relevance": d.get("score", 0.0),
                "vector_sim": d.get("vector_sim", 0.0),
                "excerpt": d.get(resolved_lang) if resolved_lang in ("hi", "kn", "ta") else d["guidance"],
            }
            for d in docs
        ],
        "disclaimer": disclaimer_map.get(resolved_lang, disclaimer_map["en"]),
    }


def run_guided_triage(
    chief_symptom: str,
    duration_days: int = 1,
    severity: str = "moderate",
    fever_c: float | None = None,
    follow_ups: list[str] | None = None,
    language: str = "en",
    patient: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Doctor-style guided symptom triage returning structured risk level, care tier & possible causes."""
    follow_ups = follow_ups or []
    fu_set = set(follow_ups)
    sl = chief_symptom.lower()

    emergency_flags = {
        "chest_pain",
        "breathing_difficulty",
        "severe_bleeding",
        "confusion",
        "stroke_signs",
        "fainting",
        "blue_lips",
        "suicidal",
    }
    moderate_flags = {
        "persistent_vomiting",
        "reduced_urine",
        "rash_bleeding_spots",
        "worsening_swelling",
        "wound_pus",
        "dizzy_standing",
        "unable_to_drink",
        "blood_in_stool",
    }

    hit_emerg = sorted(fu_set & emergency_flags)
    hit_mod = sorted(fu_set & moderate_flags)

    score = 0
    if severity == "severe":
        score += 28
    elif severity == "moderate":
        score += 14
    else:
        score += 5

    if duration_days >= 5:
        score += 16
    elif duration_days >= 3:
        score += 10
    if fever_c is not None and fever_c >= 39.0:
        score += 18
    elif fever_c is not None and fever_c >= 38.0:
        score += 10

    score += len(hit_emerg) * 30 + len(hit_mod) * 14
    if any(k in sl for k in ["chest", "stroke", "bleeding", "unconscious", "suicide"]):
        hit_emerg.append("high_risk_chief_symptom")
        score = max(score, 85)

    # Check patient context vulnerability (e.g. heart failure, low eGFR, anemia)
    if patient and patient.get("labs", {}).get("hemoglobin", 14) < 10:
        score += 8
    if patient and patient.get("labs", {}).get("egfr", 90) < 45:
        score += 8

    score = min(100, score)

    if hit_emerg or score >= 70:
        risk_level = "High / Emergency"
        care_tier = {
            "en": "Emergency — Call 108 / Go to Hospital",
            "hi": "आपातकाल — 108 पर कॉल करें / अस्पताल जाएं",
            "kn": "ತುರ್ತು — 108 ಗೆ ಕರೆ ಮಾಡಿ / ಆಸ್ಪತ್ರೆಗೆ ಹೋಗಿ",
            "ta": "அவசரம் — 108 அழைக்கவும் / மருத்துவமனை செல்லவும்",
        }.get(language, "Emergency — Call 108 / Go to Hospital")
        tier_code = "emergency"
        when_doctor = {
            "en": "Immediately (right now) — call 108 / 112 or reach the nearest Emergency Department.",
            "hi": "तुरंत (अभी) — 108 / 112 पर कॉल करें या नजदीकी आपातकालीन अस्पताल जाएं।",
            "kn": "ತಕ್ಷಣ (ಈಗಲೇ) — 108 / 112 ಗೆ ಕರೆ ಮಾಡಿ ಅಥವಾ ಹತ್ತಿರದ ತುರ್ತು ಆಸ್ಪತ್ರೆಗೆ ಹೋಗಿ.",
            "ta": "உடனடியாக — 108 / 112 அழைக்கவும் அல்லது அருகிலுள்ள அவசர மருத்துவமனைக்குச் செல்லவும்.",
        }.get(language, "Immediately — call 108 / 112.")
    elif hit_mod or score >= 36 or duration_days >= 3:
        risk_level = "Moderate"
        care_tier = {
            "en": "Visit PHC / Doctor Within 24 Hours",
            "hi": "24 घंटे में PHC / डॉक्टर से मिलें",
            "kn": "24 ಗಂಟೆಗಳಲ್ಲಿ PHC / ವೈದ್ಯರನ್ನು ಭೇಟಿ ಮಾಡಿ",
            "ta": "24 மணி நேரத்தில் PHC / மருத்துவரை அணுகவும்",
        }.get(language, "Visit PHC / Doctor Within 24 Hours")
        tier_code = "phc"
        when_doctor = {
            "en": "Within 24 hours at your nearest PHC or doctor clinic (sooner if symptoms worsen).",
            "hi": "24 घंटे के भीतर नजदीकी PHC या डॉक्टर से मिलें (लक्षण बढ़ने पर तुरंत)।",
            "kn": "24 ಗಂಟೆಗಳ ಒಳಗೆ ಹತ್ತಿರದ PHC ಅಥವಾ ವೈದ್ಯರನ್ನು ಭೇಟಿ ಮಾಡಿ (ಲಕ್ಷಣಗಳು ಹೆಚ್ಚಾದರೆ ತಕ್ಷಣ).",
            "ta": "24 மணி நேரத்திற்குள் PHC அல்லது மருத்துவரை அணுகவும்.",
        }.get(language, "Within 24 hours at your nearest PHC.")
    else:
        risk_level = "Low"
        care_tier = {
            "en": "Home Care & Monitoring",
            "hi": "घर पर देखभाल और निगरानी",
            "kn": "ಮನೆ ಆರೈಕೆ ಮತ್ತು ನಿಗಾ",
            "ta": "வீட்டு பராமரிப்பு மற்றும் கண்காணிப்பு",
        }.get(language, "Home Care & Monitoring")
        tier_code = "home"
        when_doctor = {
            "en": "Monitor at home; visit a PHC if no improvement after 48–72 hours or new warning signs appear.",
            "hi": "घर पर देखभाल व निगरानी करें; 48–72 घंटे में आराम न मिले तो PHC जाएं।",
            "kn": "ಮನೆಯಲ್ಲಿ ಆರೈಕೆ ಮತ್ತು ಗಮನವಿಡಿ; 48–72 ಗಂಟೆಗಳಲ್ಲಿ ಸುಧಾರಿಸದಿದ್ದರೆ PHC ಗೆ ಭೇಟಿ ನೀಡಿ.",
            "ta": "வீட்டில் கண்காணிக்கவும்; 48–72 மணி நேரத்தில் சரியாகவில்லை என்றால் PHC செல்லவும்.",
        }.get(language, "Monitor at home; visit a PHC if no improvement.")

    # Possible causes (strictly framed as possibilities, NOT diagnosis!)
    possible_causes = ["Viral or self-limiting infection", "Dehydration or fatigue"]
    next_steps = ["Rest, maintain safe hydration, and track temperature/SpO₂ every 6–8 hours."]

    if "fever" in sl:
        possible_causes = ["Possible viral fever (e.g., flu / seasonal infection)", "Possible vector-borne illness (dengue / malaria — test if >3 days)", "Possible bacterial infection"]
        next_steps = ["Keep hydrated, monitor temperature twice daily, and avoid unprescribed antibiotics/NSAIDs.", "Visit PHC for rapid blood/fever testing if fever exceeds 3 days."]
    elif "breath" in sl or "cough" in sl:
        possible_causes = ["Possible lower respiratory infection / pneumonia flare", "Possible fluid overload (if cardiac history)", "Possible asthma / COPD exacerbation"]
        next_steps = ["Sit upright, check SpO₂ immediately if oximeter available, and avoid smoke/dust."]
    elif "dizzy" in sl or "weak" in sl:
        possible_causes = ["Possible dehydration or low blood pressure", "Possible low hemoglobin / anemia", "Possible blood sugar drop (hypoglycemia)"]
        next_steps = ["Sit/lie down safely to avoid falls; check blood sugar & BP if available."]
    elif "vomit" in sl or "diarrhea" in sl or "loose" in sl or "stomach" in sl:
        possible_causes = ["Possible acute gastroenteritis", "Possible medication side effect", "Possible early dehydration / electrolyte imbalance"]
        next_steps = ["Start small frequent sips of ORS solution after each episode."]
    elif "chest" in sl:
        possible_causes = ["Possible cardiac ischemia / acute coronary event (urgent rule-out)", "Possible pulmonary or gastric cause — never assume benign without ECG"]
        next_steps = ["Stop exertion immediately, sit calmly, and call 108 — do not drive yourself."]
    elif "wound" in sl:
        possible_causes = ["Possible local surgical-site infection", "Possible normal healing inflammation (rule out pus/spreading redness)"]
        next_steps = ["Keep wound clean and dry; photograph area daily to compare redness margin."]

    if tier_code == "emergency":
        next_steps.insert(0, "🚨 Call 108 / 112 immediately and carry your discharge summary & medication list.")

    if "suicidal" in fu_set:
        next_steps.insert(0, "Call Tele-MANAS free 24x7 mental health helpline: 14416 (or 108).")

    rag_query = f"{chief_symptom} {' '.join(f.replace('_', ' ') for f in follow_ups)}"
    citations = retrieve_guidelines(rag_query, top_k=2)

    return {
        "chief_symptom": chief_symptom,
        "duration_days": duration_days,
        "severity": severity,
        "fever_c": fever_c,
        "follow_ups": follow_ups,
        "risk_score": score,
        "risk_level": risk_level,
        "care_tier": care_tier,
        "tier_code": tier_code,
        "possible_causes": possible_causes,
        "next_steps": next_steps,
        "when_to_see_doctor": when_doctor,
        "emergency_flags": hit_emerg,
        "language": language,
        "citations": [
            {"id": d["id"], "title": d["title"], "source": d["source"], "vector_sim": d.get("vector_sim", 0.0)}
            for d in citations
        ],
        "disclaimer": "Structured triage guidance showing possible causes only — NOT a medical diagnosis. Always consult a qualified doctor.",
    }
