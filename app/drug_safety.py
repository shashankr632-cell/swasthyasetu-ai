from __future__ import annotations

import base64
import io
import os
import re
from typing import Any

try:
    import pymupdf as fitz  # PyMuPDF
except ImportError:  # pragma: no cover
    fitz = None

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None


# Canonical drug dictionary for normalization & purpose labeling
DRUG_CATALOG: dict[str, dict[str, Any]] = {
    "warfarin": {"classes": ["anticoagulant"], "purpose": "Blood thinner to prevent clots"},
    "apixaban": {"classes": ["anticoagulant", "doac"], "purpose": "Direct oral blood thinner"},
    "rivaroxaban": {"classes": ["anticoagulant", "doac"], "purpose": "Direct oral blood thinner"},
    "aspirin": {"classes": ["antiplatelet", "nsaid"], "purpose": "Antiplatelet heart protection / pain relief"},
    "clopidogrel": {"classes": ["antiplatelet"], "purpose": "Prevents stent/artery blood clots"},
    "ibuprofen": {"classes": ["nsaid"], "purpose": "OTC pain & inflammation reliever"},
    "diclofenac": {"classes": ["nsaid"], "purpose": "NSAID pain reliever"},
    "naproxen": {"classes": ["nsaid"], "purpose": "NSAID pain reliever"},
    "ketorolac": {"classes": ["nsaid"], "purpose": "Potent NSAID pain reliever"},
    "paracetamol": {"classes": ["analgesic"], "purpose": "Fever & mild-moderate pain relief"},
    "acetaminophen": {"classes": ["analgesic"], "purpose": "Fever & mild-moderate pain relief"},
    "metformin": {"classes": ["biguanide", "antidiabetic"], "purpose": "First-line blood sugar control"},
    "glimepiride": {"classes": ["sulfonylurea", "antidiabetic"], "purpose": "Stimulates insulin release"},
    "insulin": {"classes": ["insulin", "antidiabetic"], "purpose": "Lowers blood glucose"},
    "lisinopril": {"classes": ["acei", "antihypertensive"], "purpose": "Lowers BP & protects heart/kidneys"},
    "ramipril": {"classes": ["acei", "antihypertensive"], "purpose": "Lowers BP & protects heart/kidneys"},
    "enalapril": {"classes": ["acei", "antihypertensive"], "purpose": "Lowers BP & protects heart/kidneys"},
    "losartan": {"classes": ["arb", "antihypertensive"], "purpose": "ARB blood pressure & kidney protection"},
    "telmisartan": {"classes": ["arb", "antihypertensive"], "purpose": "ARB blood pressure control"},
    "spironolactone": {"classes": ["potassium_sparing", "diuretic"], "purpose": "Heart failure / fluid control (retains K+)"},
    "furosemide": {"classes": ["loop_diuretic", "diuretic"], "purpose": "Removes excess fluid / swelling"},
    "amlodipine": {"classes": ["ccb", "antihypertensive"], "purpose": "Calcium-channel blocker for BP"},
    "verapamil": {"classes": ["non_dhp_ccb", "rate_control"], "purpose": "Slows heart rate & lowers BP"},
    "diltiazem": {"classes": ["non_dhp_ccb", "rate_control"], "purpose": "Slows heart rate & lowers BP"},
    "metoprolol": {"classes": ["beta_blocker"], "purpose": "Controls heart rate, BP & post-MI protection"},
    "bisoprolol": {"classes": ["beta_blocker"], "purpose": "Beta-blocker for heart failure / BP"},
    "propranolol": {"classes": ["beta_blocker", "nonselective_bb"], "purpose": "Non-selective beta-blocker"},
    "atorvastatin": {"classes": ["statin"], "purpose": "Lowers LDL cholesterol & stabilizes plaques"},
    "rosuvastatin": {"classes": ["statin"], "purpose": "Lowers LDL cholesterol"},
    "omeprazole": {"classes": ["ppi"], "purpose": "Stomach acid protection (strong CYP2C19 inhibitor)"},
    "pantoprazole": {"classes": ["ppi_safe"], "purpose": "Stomach acid protection (lower CYP2C19 impact)"},
    "digoxin": {"classes": ["cardiac_glycoside"], "purpose": "Heart rhythm / contractility control"},
    "amiodarone": {"classes": ["antiarrhythmic"], "purpose": "Controls serious irregular heart rhythms"},
    "sertraline": {"classes": ["ssri"], "purpose": "Mood / anxiety management"},
    "tramadol": {"classes": ["opioid_serotonergic"], "purpose": "Moderate pain reliever"},
    "azithromycin": {"classes": ["macrolide", "antibiotic"], "purpose": "Antibiotic for respiratory infections"},
    "amoxicillin": {"classes": ["penicillin", "antibiotic"], "purpose": "Penicillin-class antibiotic"},
    "potassium chloride": {"classes": ["potassium_supplement"], "purpose": "Potassium replacement supplement"},
    "vitamin k": {"classes": ["vitamin_k"], "purpose": "Affects blood clotting factor synthesis"},
}

ALIASES = {
    "tylenol": "paracetamol",
    "dolo": "paracetamol",
    "crocin": "paracetamol",
    "advil": "ibuprofen",
    "motrin": "ibuprofen",
    "brufen": "ibuprofen",
    "combiflam": "ibuprofen",
    "ecosprin": "aspirin",
    "disprin": "aspirin",
    "lasix": "furosemide",
    "pan": "pantoprazole",
    "prilosec": "omeprazole",
    "plavix": "clopidogrel",
    "eliquis": "apixaban",
    "xarelto": "rivaroxaban",
    "glucophage": "metformin",
}


INTERACTION_RULES: list[dict[str, Any]] = [
    {
        "id": "DDI-001",
        "class_a": "anticoagulant",
        "class_b": "nsaid",
        "severity": "critical",
        "title": "Severe Bleeding Risk (Anticoagulant + NSAID)",
        "mechanism": "NSAIDs impair platelets and irritate gastric mucosa while anticoagulants suppress clotting.",
        "recommendation": "Avoid OTC NSAIDs like ibuprofen/diclofenac. Ask clinician about paracetamol or alternative analgesia.",
        "source": "AHA/ACC Anticoagulation Safety Guidance",
    },
    {
        "id": "DDI-002",
        "class_a": "anticoagulant",
        "class_b": "antiplatelet",
        "severity": "high",
        "title": "Major Bleeding Risk (Dual Antithrombotic Therapy)",
        "mechanism": "Combined clotting-cascade and platelet inhibition markedly elevates GI and intracranial bleeding risk.",
        "recommendation": "Only continue if explicitly ordered post-stent/valve; verify duration and gastroprotection (PPI) with cardiologist.",
        "source": "ESC/AHA Antithrombotic Consensus",
    },
    {
        "id": "DDI-003",
        "class_a": "acei",
        "class_b": "potassium_sparing",
        "severity": "high",
        "title": "Hyperkalemia Risk (ACEi + Spironolactone)",
        "mechanism": "Both reduce renal potassium excretion, risking dangerous cardiac arrhythmias.",
        "recommendation": "Check serum potassium and eGFR within 7–14 days; hold K+ supplements unless ordered.",
        "source": "KDIGO / AHA Heart Failure Guideline",
    },
    {
        "id": "DDI-004",
        "class_a": "arb",
        "class_b": "potassium_sparing",
        "severity": "high",
        "title": "Hyperkalemia Risk (ARB + Spironolactone)",
        "mechanism": "Dual aldosterone/RAAS suppression elevates serum potassium.",
        "recommendation": "Monitor potassium & creatinine closely; seek urgent care for muscle weakness or palpitations.",
        "source": "KDIGO / AHA Heart Failure Guideline",
    },
    {
        "id": "DDI-005",
        "class_a": "acei",
        "class_b": "potassium_supplement",
        "severity": "high",
        "title": "Dangerous Potassium Elevation (ACEi + K+ Supplement)",
        "mechanism": "ACE inhibitors retain potassium, compounding exogenous supplementation.",
        "recommendation": "Do not take extra potassium supplements without a recent lab check and doctor order.",
        "source": "NICE Hypertension & CKD Guidance",
    },
    {
        "id": "DDI-006",
        "class_a": "clopidogrel",
        "drug_a": "clopidogrel",
        "drug_b": "omeprazole",
        "severity": "high",
        "title": "Reduced Antiplatelet Protection (Clopidogrel + Omeprazole)",
        "mechanism": "Omeprazole inhibits CYP2C19 needed to activate clopidogrel, increasing stent thrombosis risk.",
        "recommendation": "Discuss switching omeprazole to pantoprazole with the prescribing doctor or pharmacist.",
        "source": "FDA Drug Safety Communication",
    },
    {
        "id": "DDI-007",
        "class_a": "acei",
        "class_b": "nsaid",
        "severity": "high",
        "title": "Acute Kidney Injury Risk (ACEi + NSAID)",
        "mechanism": "NSAIDs constrict afferent renal arterioles while ACEi dilates efferent arterioles, dropping filtration pressure.",
        "recommendation": "Avoid NSAIDs (especially if also taking a diuretic — 'triple whammy' kidney risk).",
        "source": "KDIGO Acute Kidney Injury Guideline",
    },
    {
        "id": "DDI-008",
        "class_a": "arb",
        "class_b": "nsaid",
        "severity": "high",
        "title": "Kidney Stress & BP Spike (ARB + NSAID)",
        "mechanism": "NSAIDs blunt antihypertensive benefit and reduce renal perfusion.",
        "recommendation": "Prefer non-NSAID pain relief and verify kidney labs with clinician.",
        "source": "KDIGO / NICE CKD Guidance",
    },
    {
        "id": "DDI-009",
        "class_a": "beta_blocker",
        "class_b": "non_dhp_ccb",
        "severity": "high",
        "title": "Severe Bradycardia / Heart Block Risk",
        "mechanism": "Additive AV-node suppression from beta-blocker plus verapamil/diltiazem.",
        "recommendation": "Avoid combination unless closely monitored by cardiology; report dizziness or pulse < 55 bpm.",
        "source": "AHA/ACC Arrhythmia Guideline",
    },
    {
        "id": "DDI-010",
        "drug_a": "digoxin",
        "drug_b": "amiodarone",
        "severity": "critical",
        "title": "Digoxin Toxicity Risk (Digoxin + Amiodarone)",
        "mechanism": "Amiodarone inhibits P-gp clearance, nearly doubling serum digoxin levels.",
        "recommendation": "Typically requires 30–50% digoxin dose reduction and urgent serum level check.",
        "source": "ACC/AHA Atrial Fibrillation Guideline",
    },
    {
        "id": "DDI-011",
        "drug_a": "warfarin",
        "drug_b": "vitamin k",
        "severity": "moderate",
        "title": "Reduced Blood Thinner Effect (Warfarin + Vitamin K)",
        "mechanism": "Vitamin K directly antagonizes warfarin, lowering INR and risking clots.",
        "recommendation": "Keep vitamin K intake consistent; avoid sudden supplements without INR monitoring.",
        "source": "CHEST Antithrombotic Guidelines",
    },
    {
        "id": "DDI-012",
        "class_a": "ssri",
        "class_b": "opioid_serotonergic",
        "severity": "high",
        "title": "Serotonin Syndrome Risk (SSRI + Tramadol)",
        "mechanism": "Additive serotonergic activity may cause tremor, agitation, tachycardia, or fever.",
        "recommendation": "Discuss alternative pain reliever with prescriber.",
        "source": "WHO Medication Safety Guidance",
    },
    {
        "id": "DDI-013",
        "class_a": "nsaid",
        "class_b": "nsaid",
        "severity": "moderate",
        "title": "Duplicate NSAID Therapy",
        "mechanism": "Stacking two NSAIDs multiplies GI ulcer, bleeding, and kidney injury risk with no extra benefit.",
        "recommendation": "Use at most one anti-inflammatory and confirm whether low-dose aspirin is cardioprotective.",
        "source": "NICE Prescribing Safety",
    },
    {
        "id": "DDI-014",
        "drug_a": "amiodarone",
        "drug_b": "azithromycin",
        "severity": "high",
        "title": "QT Prolongation / Arrhythmia Risk",
        "mechanism": "Both prolong cardiac repolarization, raising risk of dangerous rhythm disturbances.",
        "recommendation": "Review ECG / alternative antibiotic with clinician before starting.",
        "source": "CredibleMeds / AHA Safety Alert",
    },
]


def normalize_drug_name(raw: str) -> str:
    clean = re.sub(r"[^a-z0-9\s]", " ", raw.lower()).strip()
    clean = re.sub(r"\s+", " ", clean)
    for alias, canon in ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", clean):
            return canon
    for drug in sorted(DRUG_CATALOG.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(drug)}\b", clean):
            return drug
    return clean.split(" ")[0] if clean else raw.lower()


def _drug_classes(name: str) -> list[str]:
    norm = normalize_drug_name(name)
    return list(DRUG_CATALOG.get(norm, {}).get("classes", []))


def check_medication_safety(
    medications: list[str],
    labs: dict[str, float] | None = None,
    allergies: list[str] | None = None,
    comorbidities: list[str] | None = None,
    heart_rate: float | None = None,
) -> list[dict[str, Any]]:
    """Checks drug-drug, drug-lab, drug-allergy, and drug-condition conflicts."""
    labs = labs or {}
    allergies = [a.lower() for a in (allergies or [])]
    comorbidities = [c.lower() for c in (comorbidities or [])]

    norm_meds = []
    seen = set()
    for m in medications:
        n = normalize_drug_name(m)
        if n and n not in seen:
            seen.add(n)
            norm_meds.append(n)

    alerts: list[dict[str, Any]] = []
    added_keys = set()

    # 1. Drug-drug rules
    for i in range(len(norm_meds)):
        for j in range(i + 1, len(norm_meds)):
            a, b = norm_meds[i], norm_meds[j]
            cls_a, cls_b = _drug_classes(a), _drug_classes(b)
            for rule in INTERACTION_RULES:
                matched = False
                if "drug_a" in rule and "drug_b" in rule:
                    if (a == rule["drug_a"] and b == rule["drug_b"]) or (a == rule["drug_b"] and b == rule["drug_a"]):
                        matched = True
                elif "class_a" in rule and "class_b" in rule:
                    if (rule["class_a"] in cls_a and rule["class_b"] in cls_b) or (
                        rule["class_b"] in cls_a and rule["class_a"] in cls_b
                    ):
                        matched = True
                if matched:
                    key = f"{rule['id']}:{min(a,b)}:{max(a,b)}"
                    if key not in added_keys:
                        added_keys.add(key)
                        alerts.append({
                            "rule_id": rule["id"],
                            "type": "drug-drug",
                            "severity": rule["severity"],
                            "drugs": [a.title(), b.title()],
                            "title": rule["title"],
                            "mechanism": rule["mechanism"],
                            "recommendation": rule["recommendation"],
                            "source": rule["source"],
                        })

    # 2. Triple Whammy check (ACEi/ARB + Diuretic + NSAID)
    has_raas = any("acei" in _drug_classes(m) or "arb" in _drug_classes(m) for m in norm_meds)
    has_diuretic = any("diuretic" in _drug_classes(m) for m in norm_meds)
    has_nsaid = any("nsaid" in _drug_classes(m) and m != "aspirin" for m in norm_meds)
    if has_raas and has_diuretic and has_nsaid:
        alerts.append({
            "rule_id": "DDI-TW",
            "type": "drug-drug",
            "severity": "critical",
            "drugs": ["ACEi/ARB", "Diuretic", "NSAID"],
            "title": "'Triple Whammy' Acute Kidney Failure Risk",
            "mechanism": "Simultaneous loss of renal autoregulation, intravascular volume, and prostaglandin dilation.",
            "recommendation": "Stop OTC NSAID immediately and contact clinician for urgent renal panel (creatinine/eGFR).",
            "source": "ISN / KDIGO Nephrotoxicity Alert",
        })

    # 3. Drug-Lab & physiological rules
    egfr = labs.get("egfr")
    creat = labs.get("creatinine")
    potassium = labs.get("potassium")
    inr = labs.get("inr")
    glucose = labs.get("fasting_glucose")

    for med in norm_meds:
        classes = _drug_classes(med)

        if med == "metformin" and egfr is not None and egfr < 30:
            alerts.append({
                "rule_id": "DLAB-001",
                "type": "drug-lab",
                "severity": "critical",
                "drugs": ["Metformin"],
                "title": f"Metformin Contraindicated (eGFR {egfr:.0f})",
                "mechanism": "Severely reduced kidney clearance increases risk of lactic acidosis.",
                "recommendation": "Hold pending urgent physician review and alternative diabetes therapy.",
                "source": "ADA Standards of Care / FDA Label",
            })
        elif med == "metformin" and egfr is not None and 30 <= egfr < 45:
            alerts.append({
                "rule_id": "DLAB-002",
                "type": "drug-lab",
                "severity": "moderate",
                "drugs": ["Metformin"],
                "title": f"Metformin Dose Review Needed (eGFR {egfr:.0f})",
                "mechanism": "Moderate CKD requires lower maximum daily dose and repeat eGFR monitoring.",
                "recommendation": "Confirm dose <= 1000 mg/day with prescribing physician.",
                "source": "ADA / KDIGO Diabetes-CKD Guideline",
            })

        if "nsaid" in classes and med != "aspirin" and ((egfr is not None and egfr < 60) or (creat is not None and creat > 1.3)):
            detail = f"eGFR {egfr:.0f}" if egfr is not None else f"Creatinine {creat:.2f} mg/dL"
            alerts.append({
                "rule_id": "DLAB-003",
                "type": "drug-lab",
                "severity": "high",
                "drugs": [med.title()],
                "title": f"Avoid NSAID in Reduced Kidney Function ({detail})",
                "mechanism": "NSAIDs reduce renal blood flow and can precipitate acute-on-chronic kidney injury.",
                "recommendation": "Avoid OTC NSAIDs; consult clinician for kidney-safe pain relief.",
                "source": "KDIGO CKD Guideline",
            })

        if potassium is not None and potassium >= 5.1 and (
            "acei" in classes or "arb" in classes or "potassium_sparing" in classes or "potassium_supplement" in classes
        ):
            alerts.append({
                "rule_id": "DLAB-004",
                "type": "drug-lab",
                "severity": "critical" if potassium >= 5.5 else "high",
                "drugs": [med.title()],
                "title": f"Hyperkalemia Alert (K⁺ {potassium:.1f} mmol/L)",
                "mechanism": f"{med.title()} elevates potassium retention with already elevated serum K⁺.",
                "recommendation": "Repeat potassium stat and seek physician guidance before next dose.",
                "source": "KDIGO Electrolyte Safety",
            })

        if med == "warfarin" and inr is not None and inr > 3.5:
            alerts.append({
                "rule_id": "DLAB-005",
                "type": "drug-lab",
                "severity": "critical",
                "drugs": ["Warfarin"],
                "title": f"Supratherapeutic INR ({inr:.1f}) — High Bleeding Risk",
                "mechanism": "INR > 3.5 indicates excessive anticoagulation beyond usual target range.",
                "recommendation": "Contact anticoagulation clinic immediately; monitor for dark stools, bruising, or bleeding.",
                "source": "CHEST Anticoagulation Guideline",
            })

        if ("insulin" in classes or "sulfonylurea" in classes) and glucose is not None and glucose < 70:
            alerts.append({
                "rule_id": "DLAB-006",
                "type": "drug-lab",
                "severity": "critical",
                "drugs": [med.title()],
                "title": f"Hypoglycemia Alert (Glucose {glucose:.0f} mg/dL)",
                "mechanism": "Active glucose-lowering therapy with documented low blood sugar.",
                "recommendation": "Apply 15g fast-acting carb rule if symptomatic and notify diabetes team for dose titration.",
                "source": "ADA Hypoglycemia Protocol",
            })

        if "beta_blocker" in classes and heart_rate is not None and heart_rate < 52:
            alerts.append({
                "rule_id": "DLAB-007",
                "type": "drug-vital",
                "severity": "high",
                "drugs": [med.title()],
                "title": f"Low Heart Rate on Beta-Blocker ({heart_rate:.0f} bpm)",
                "mechanism": "Beta-blockade may be causing symptomatic or excessive bradycardia.",
                "recommendation": "Hold next dose only after calling clinician; seek urgent care if dizzy or faint.",
                "source": "AHA Bradycardia Guidance",
            })

        if "nonselective_bb" in classes and any("asthma" in c for c in comorbidities):
            alerts.append({
                "rule_id": "DCOND-001",
                "type": "drug-condition",
                "severity": "high",
                "drugs": [med.title()],
                "title": "Asthma Precaution (Non-selective Beta-Blocker)",
                "mechanism": "Beta-2 airway blockade can trigger bronchospasm.",
                "recommendation": "Discuss switching to cardioselective agent with physician.",
                "source": "GINA Asthma Safety",
            })

        # Allergy matching
        for allergy in allergies:
            if allergy in med or ("penicillin" in allergy and "penicillin" in classes) or ("nsaid" in allergy and "nsaid" in classes):
                alerts.append({
                    "rule_id": "DALG-001",
                    "type": "drug-allergy",
                    "severity": "critical",
                    "drugs": [med.title()],
                    "title": f"Documented Allergy Match ({allergy.title()})",
                    "mechanism": "Active medication conflicts with patient allergy profile.",
                    "recommendation": "DO NOT administer until verified with prescribing physician/pharmacist.",
                    "source": "Patient Allergy Guardrail",
                })

    sev_rank = {"critical": 0, "high": 1, "moderate": 2, "low": 3}
    alerts.sort(key=lambda a: sev_rank.get(a["severity"], 4))
    return alerts


def extract_text_from_upload(filename: str, data: bytes) -> str:
    """Extracts text from PDF (PyMuPDF), plain text, or image (via optional vision API)."""
    lower = filename.lower()
    if lower.endswith(".pdf"):
        if fitz is None:
            raise RuntimeError("PyMuPDF (fitz) is not installed for PDF extraction.")
        doc = fitz.open(stream=data, filetype="pdf")
        pages = [page.get_text("text") for page in doc]
        doc.close()
        return "\n".join(pages).strip()

    if lower.endswith((".png", ".jpg", ".jpeg", ".webp")):
        meta = ""
        if Image is not None:
            img = Image.open(io.BytesIO(data))
            meta = f"{img.width}x{img.height} {img.mode}"
        api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
        if api_key:
            try:
                import anthropic

                media_type = "image/png" if lower.endswith(".png") else ("image/webp" if lower.endswith(".webp") else "image/jpeg")
                client = anthropic.Anthropic(api_key=api_key, timeout=20.0)
                resp = client.messages.create(
                    model="claude-3-5-haiku-latest",
                    max_tokens=900,
                    messages=[{
                        "role": "user",
                        "content": [
                            {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": base64.b64encode(data).decode("ascii")}},
                            {"type": "text", "text": "Transcribe all text from this medical lab report or prescription accurately line by line. Do not add commentary."},
                        ],
                    }],
                )
                return resp.content[0].text.strip()
            except Exception as exc:
                raise RuntimeError(f"Vision OCR failed ({meta}): {exc}") from exc
        raise RuntimeError(
            f"Image received ({meta}), but no offline OCR engine (Tesseract) or ANTHROPIC_API_KEY is configured. "
            "Upload a PDF/TXT report, paste the text below, or set ANTHROPIC_API_KEY in .env to enable Vision OCR."
        )

    return data.decode("utf-8", errors="ignore").strip()


LAB_REFERENCE_RANGES: dict[str, dict[str, Any]] = {
    "hemoglobin": {
        "label": "Hemoglobin (Hb)",
        "unit": "g/dL",
        "low": 12.0,
        "high": 16.5,
        "crit_low": 8.0,
        "low_en": "Low hemoglobin can indicate anemia, which causes fatigue, weakness, or breathlessness. Iron/diet evaluation with a doctor is advised.",
        "low_hi": "कम हीमोग्लोबिन एनीमिया (खून की कमी) का संकेत हो सकता है, जिससे थकान या सांस फूल सकती है। डॉक्टर से जांच कराएं।",
        "low_kn": "ಕಡಿಮೆ ಹಿಮೋಗ್ಲೋಬಿನ್ ರಕ್ತಹೀನತೆ (ಅನಿಮಿಯಾ) ಸೂಚಿಸಬಹುದು. ಆಯಾಸ ಅಥವಾ ಉಸಿರಾಟದ ತೊಂದರೆ ಉಂಟಾಗಬಹುದು; ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
        "low_ta": "குறைந்த ஹீமோகுளோபின் இரத்த சோகையை குறிக்கலாம். சோர்வு அல்லது மூச்சுத்திணறல் ஏற்படலாம்; மருத்துவரை அணுகவும்.",
        "high_en": "Elevated hemoglobin may reflect dehydration or low chronic oxygen levels. Confirm with your physician.",
    },
    "egfr": {
        "label": "eGFR (Kidney Filter)",
        "unit": "mL/min",
        "low": 60.0,
        "high": 140.0,
        "crit_low": 30.0,
        "low_en": "Reduced eGFR means kidneys are filtering more slowly. Avoid OTC painkillers (NSAIDs) and review metformin/BP doses with your doctor.",
        "low_hi": "कम eGFR का मतलब है कि किडनी धीरे काम कर रही है। बिना पूछे दर्द निवारक (NSAID) न लें और दवा की खुराक डॉक्टर से दिखवाएं।",
        "low_kn": "ಕಡಿಮೆ eGFR ಎಂದರೆ ಮೂತ್ರಪಿಂಡಗಳು ನಿಧಾನವಾಗಿ ಕೆಲಸ ಮಾಡುತ್ತಿವೆ. OTC ನೋವು ನಿವಾರಕಗಳನ್ನು ತಪ್ಪಿಸಿ ಮತ್ತು ವೈದ್ಯರೊಂದಿಗೆ ಔಷಧಿಗಳನ್ನು ಪರಿಶೀಲಿಸಿ.",
        "low_ta": "குறைந்த eGFR சிறுநீரக செயல்பாடு குறைவதைக் குறிக்கிறது. வலி நிவாரணிகளைத் தவிர்த்து மருத்துவரின் ஆலோசனை பெறவும்.",
    },
    "creatinine": {
        "label": "Serum Creatinine",
        "unit": "mg/dL",
        "low": 0.6,
        "high": 1.25,
        "crit_high": 2.0,
        "high_en": "Higher creatinine suggests extra kidney strain or dehydration. Avoid NSAIDs and schedule repeat kidney testing.",
        "high_hi": "बढ़ा हुआ क्रिएटिनिन किडनी पर दबाव या पानी की कमी दर्शा सकता है। दर्द निवारक (NSAID) से बचें और जांच दोहराएं।",
        "high_kn": "ಹೆಚ್ಚಾದ ಕ್ರಿಯಾಟಿನಿನ್ ಮೂತ್ರಪಿಂಡದ ಒತ್ತಡ ಅಥವಾ ನಿರ್ಜಲೀಕರಣವನ್ನು ಸೂಚಿಸಬಹುದು. NSAID ತಪ್ಪಿಸಿ ಮತ್ತು ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
        "high_ta": "அதிக கிரியாட்டினின் சிறுநீரக அழுத்தத்தைக் குறிக்கலாம். வலி நிவாரணிகளைத் தவிர்த்து பரிசோதனையை மீண்டும் செய்யவும்.",
    },
    "potassium": {
        "label": "Potassium (K⁺)",
        "unit": "mmol/L",
        "low": 3.5,
        "high": 5.0,
        "crit_high": 5.5,
        "crit_low": 3.0,
        "high_en": "Elevated potassium can affect heart rhythm, especially alongside ACEi/ARB or spironolactone. Repeat lab promptly with your doctor.",
        "high_hi": "बढ़ा हुआ पोटैशियम दिल की धड़कन को प्रभावित कर सकता है। डॉक्टर से तुरंत दोबारा जांच और दवा समीक्षा कराएं।",
        "high_kn": "ಹೆಚ್ಚಾದ ಪೊಟ್ಯಾಸಿಯಮ್ ಹೃದಯದ ಬಡಿತವನ್ನು ಪ್ರಭಾವಿಸಬಹುದು. ತಕ್ಷಣ ವೈದ್ಯರೊಂದಿಗೆ ಮರುಪರೀಕ್ಷೆ ನಡೆಸಿ.",
        "high_ta": "அதிக பொட்டாசியம் இதயத் துடிப்பை பாதிக்கலாம். மருத்துவருடன் உடனடியாக மறுபரிசோதனை செய்யவும்.",
        "low_en": "Low potassium can cause muscle cramps or palpitations. Discuss safe replacement with your doctor.",
    },
    "sodium": {
        "label": "Sodium (Na⁺)",
        "unit": "mmol/L",
        "low": 135.0,
        "high": 145.0,
        "crit_low": 128.0,
        "low_en": "Low sodium can cause dizziness, nausea, or confusion. Review fluid intake and diuretics with your doctor.",
        "high_en": "High sodium often signals dehydration. Discuss safe hydration with your care team.",
    },
    "hba1c": {
        "label": "HbA1c (3-Mo Sugar)",
        "unit": "%",
        "low": 4.0,
        "high": 6.4,
        "crit_high": 9.0,
        "high_en": "HbA1c ≥ 6.5% indicates elevated 3-month average blood sugar. Review diet, daily walking, and diabetes medications with your clinician.",
        "high_hi": "HbA1c 6.5% या अधिक होना 3 महीने की औसत शुगर अधिक दर्शाता है। आहार, व्यायाम और दवाओं की समीक्षा कराएं।",
        "high_kn": "HbA1c 6.5% ಕ್ಕಿಂತ ಹೆಚ್ಚಿದ್ದರೆ 3 ತಿಂಗಳ ಸರಾಸರಿ ಸಕ್ಕರೆ ಹೆಚ್ಚಿದೆ ಎಂದು ಅರ್ಥ. ಆಹಾರ ಮತ್ತು ಔಷಧಿಗಳನ್ನು ವೈದ್ಯರೊಂದಿಗೆ ಪರಿಶೀಲಿಸಿ.",
        "high_ta": "HbA1c 6.5% மேல் இருப்பது 3 மாத சராசரி சர்க்கரை அதிகம் என்பதைக் காட்டுகிறது.",
    },
    "fasting_glucose": {
        "label": "Blood Glucose",
        "unit": "mg/dL",
        "low": 70.0,
        "high": 125.0,
        "crit_low": 65.0,
        "crit_high": 250.0,
        "low_en": "Blood sugar below 70 mg/dL is low (hypoglycemia). Follow the 15g fast-carb rule if symptomatic and consult your clinician.",
        "high_en": "Elevated glucose may reflect diabetes control drift, stress, or infection. Recheck and discuss with your care team.",
        "high_hi": "ब्लड शुगर अधिक होना मधुमेह नियंत्रण में कमी या संक्रमण का संकेत हो सकता है। डॉक्टर से सलाह लें।",
        "high_kn": "ರಕ್ತದ ಸಕ್ಕರೆ ಹೆಚ್ಚಾಗಿರುವುದು ಮಧುಮೇಹ ನಿಯಂತ್ರಣದ ಕೊರತೆಯನ್ನು ಸೂಚಿಸಬಹುದು. ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
        "high_ta": "இரத்த சர்க்கரை அதிகமாக இருப்பது கட்டுப்பாடற்ற சர்க்கரை நோயை குறிக்கலாம்.",
    },
    "inr": {
        "label": "INR (Clotting Time)",
        "unit": "",
        "low": 0.8,
        "high": 3.0,
        "crit_high": 3.5,
        "high_en": "INR above 3.0 increases bleeding risk on warfarin. Contact your anticoagulation clinic before next dose if > 3.5.",
        "high_hi": "INR 3.0 से अधिक होने पर रक्तस्राव का खतरा बढ़ता है। तुरंत डॉक्टर/क्लिनिक से संपर्क करें।",
        "high_kn": "INR 3.0 ಕ್ಕಿಂತ ಹೆಚ್ಚಿದ್ದರೆ ರಕ್ತಸ್ರಾವದ ಅಪಾಯ ಹೆಚ್ಚಾಗುತ್ತದೆ. ತಕ್ಷಣ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
        "high_ta": "INR 3.0 மேல் இருந்தால் இரத்தப்போக்கு அபாயம் அதிகம். உடனே மருத்துவரை அணுகவும்.",
    },
    "ldl": {
        "label": "LDL Cholesterol",
        "unit": "mg/dL",
        "low": 0.0,
        "high": 100.0,
        "crit_high": 160.0,
        "high_en": "Elevated LDL increases long-term cardiovascular risk (target is often < 70 mg/dL after a stent or heart event).",
        "high_hi": "बढ़ा हुआ LDL हृदय जोखिम बढ़ाता है (स्टेंट के बाद लक्ष्य अक्सर < 70 mg/dL होता है)।",
        "high_kn": "ಹೆಚ್ಚಾದ LDL ಹೃದಯದ ಅಪಾಯವನ್ನು ಹೆಚ್ಚಿಸುತ್ತದೆ. ಆಹಾರ ಮತ್ತು ಸ್ಟ್ಯಾಟಿನ್ ಔಷಧಿಯನ್ನು ಪರಿಶೀಲಿಸಿ.",
        "high_ta": "அதிக LDL இதய நோயின் அபாயத்தை அதிகரிக்கும். மருத்துவருடன் ஆலோசிக்கவும்.",
    },
}


def analyze_labs_plain_language(labs: dict[str, float], language: str = "en") -> list[dict[str, Any]]:
    """Flags abnormal lab values with reference ranges and multilingual plain-language explanations."""
    results: list[dict[str, Any]] = []
    for key, val in (labs or {}).items():
        ref = LAB_REFERENCE_RANGES.get(key)
        if not ref:
            results.append({
                "key": key,
                "label": key.replace("_", " ").title(),
                "value": val,
                "unit": "",
                "range": "—",
                "status": "Recorded",
                "severity": "normal",
                "explanation": "Value recorded from report. Discuss interpretation with your clinician.",
            })
            continue

        status = "Normal"
        severity = "normal"
        explanation = "Within typical adult reference range."

        crit_low = ref.get("crit_low")
        crit_high = ref.get("crit_high")
        if val < ref["low"]:
            status = "Critical Low" if (crit_low is not None and val <= crit_low) else "Low"
            severity = "critical" if status == "Critical Low" else "abnormal"
            explanation = ref.get(f"low_{language}") or ref.get("low_en") or "Below typical reference range."
        elif val > ref["high"]:
            status = "Critical High" if (crit_high is not None and val >= crit_high) else "High"
            severity = "critical" if status == "Critical High" else "abnormal"
            explanation = ref.get(f"high_{language}") or ref.get("high_en") or "Above typical reference range."
        else:
            explanation = {
                "hi": "सामान्य संदर्भ सीमा के भीतर।",
                "kn": "ಸಾಮಾನ್ಯ ಉಲ್ಲೇಖ ವ್ಯಾಪ್ತಿಯೊಳಗಿದೆ.",
                "ta": "சாதாரண வரம்பிற்குள் உள்ளது.",
            }.get(language, "Within typical adult reference range.")

        results.append({
            "key": key,
            "label": ref["label"],
            "value": val,
            "unit": ref["unit"],
            "range": f"{ref['low']}–{ref['high']} {ref['unit']}".strip(),
            "status": status,
            "severity": severity,
            "explanation": explanation,
        })

    rank = {"critical": 0, "abnormal": 1, "normal": 2}
    results.sort(key=lambda r: rank.get(r["severity"], 3))
    return results


def _infer_schedule(line: str) -> list[str]:
    l = line.lower()
    if any(k in l for k in ["tid", "thrice", "three times", "1-1-1"]):
        return ["Morning", "Afternoon", "Night"]
    if any(k in l for k in ["bid", "bd", "twice", "two times", "1-0-1", "q12h"]):
        return ["Morning", "Night"]
    if any(k in l for k in ["night", "bedtime", "hs", "0-0-1", "qhs"]):
        return ["Night"]
    if any(k in l for k in ["prn", "as needed", "sos"]):
        return ["As needed"]
    return ["Morning"]


def parse_clinical_document(text: str) -> dict[str, Any]:
    """Structured RxLens parser extracting meds, labs, vitals, allergies & follow-up instructions."""
    medications: list[dict[str, Any]] = []
    seen_meds = set()

    # Check line-by-line for known drugs + brand aliases
    search_terms = sorted(list(DRUG_CATALOG.keys()) + list(ALIASES.keys()), key=len, reverse=True)
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low = line.lower()
        for term in search_terms:
            if re.search(rf"\b{re.escape(term)}\b", low):
                canon = ALIASES.get(term, term)
                if canon in seen_meds:
                    continue
                seen_meds.add(canon)
                dose_match = re.search(r"(\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|iu|units))", low)
                freq_match = re.search(
                    r"\b(once daily|twice daily|thrice daily|od|bd|bid|tid|qhs|hs|prn|sos|1-0-1|1-1-1|1-0-0|0-0-1)\b",
                    low,
                )
                medications.append({
                    "name": canon.title(),
                    "dose": dose_match.group(1) if dose_match else "Per Rx",
                    "frequency": freq_match.group(1).upper() if freq_match else "Daily",
                    "schedule": _infer_schedule(line),
                    "purpose": DRUG_CATALOG.get(canon, {}).get("purpose", "Prescribed medication"),
                    "taken_today": False,
                    "raw_line": line[:120],
                })

    # Lab extraction regexes
    labs: dict[str, float] = {}
    lab_patterns = {
        "egfr": r"egfr[^0-9]{0,12}(\d{1,3}(?:\.\d+)?)",
        "creatinine": r"creatinine[^0-9]{0,12}(\d+(?:\.\d+)?)",
        "potassium": r"(?:potassium|\bk\+|\bserum k\b)[^0-9]{0,10}(\d+(?:\.\d+)?)",
        "sodium": r"(?:sodium|\bna\+?)[^0-9]{0,10}(\d{2,3}(?:\.\d+)?)",
        "hba1c": r"hba1c[^0-9]{0,10}(\d+(?:\.\d+)?)",
        "fasting_glucose": r"(?:fasting glucose|glucose|blood sugar|rbs|fbs)[^0-9]{0,12}(\d{2,3}(?:\.\d+)?)",
        "inr": r"\binr\b[^0-9]{0,10}(\d+(?:\.\d+)?)",
        "hemoglobin": r"(?:hemoglobin|haemoglobin|\bhb\b)[^0-9]{0,10}(\d+(?:\.\d+)?)",
        "ldl": r"\bldl\b[^0-9]{0,10}(\d{2,3}(?:\.\d+)?)",
    }
    for key, pat in lab_patterns.items():
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            try:
                labs[key] = round(float(m.group(1)), 2)
            except ValueError:
                pass

    # Vitals extraction
    vitals: dict[str, Any] = {}
    bp_m = re.search(r"(?:bp|blood pressure)[^0-9]{0,8}(\d{2,3})\s*/\s*(\d{2,3})", text, re.IGNORECASE)
    if bp_m:
        vitals["systolic_bp"] = int(bp_m.group(1))
        vitals["diastolic_bp"] = int(bp_m.group(2))
    spo2_m = re.search(r"(?:spo2|oxygen|o2 sat)[^0-9]{0,10}(\d{2,3})\s*%", text, re.IGNORECASE)
    if spo2_m:
        vitals["spo2"] = int(spo2_m.group(1))
    hr_m = re.search(r"(?:hr|heart rate|pulse)[^0-9]{0,10}(\d{2,3})", text, re.IGNORECASE)
    if hr_m:
        vitals["heart_rate"] = int(hr_m.group(1))
    rr_m = re.search(r"(?:rr|resp(?:iratory)? rate)[^0-9]{0,10}(\d{1,2})", text, re.IGNORECASE)
    if rr_m:
        vitals["respiratory_rate"] = int(rr_m.group(1))
    temp_m = re.search(r"(?:temp(?:erature)?)[^0-9]{0,10}(\d{2}(?:\.\d)?)", text, re.IGNORECASE)
    if temp_m:
        vitals["temperature_c"] = float(temp_m.group(1))

    # Allergies extraction
    allergies: list[str] = []
    alg_m = re.search(r"allerg(?:y|ies)\s*[:\-]\s*([^\n]+)", text, re.IGNORECASE)
    if alg_m:
        raw_alg = alg_m.group(1)
        if not any(word in raw_alg.lower() for word in ["none", "nkda", "no known"]):
            allergies = [a.strip() for a in re.split(r"[,;/]", raw_alg) if a.strip()]

    # Diagnosis extraction
    dx_m = re.search(r"(?:diagnosis|discharge diagnosis|primary diagnosis)\s*[:\-]\s*([^\n]+)", text, re.IGNORECASE)
    diagnosis = dx_m.group(1).strip() if dx_m else None

    # Follow-up instructions
    instructions: list[str] = []
    for line in text.splitlines():
        if re.search(r"\b(follow[- ]?up|return if|warning|avoid|recheck|repeat|diet|fluid)\b", line, re.IGNORECASE):
            cleaned = line.strip(" -•*\t")
            if 10 < len(cleaned) < 220:
                instructions.append(cleaned)

    safety_alerts = check_medication_safety(
        [m["name"] for m in medications],
        labs=labs,
        allergies=allergies,
        heart_rate=vitals.get("heart_rate"),
    )
    lab_analysis = analyze_labs_plain_language(labs, language="en")
    abnormal_labs = len([l for l in lab_analysis if l["severity"] in ("abnormal", "critical")])

    return {
        "diagnosis": diagnosis,
        "medications": medications,
        "labs": labs,
        "lab_analysis": lab_analysis,
        "vitals": vitals,
        "allergies": allergies,
        "instructions": instructions[:6],
        "safety_alerts": safety_alerts,
        "summary": {
            "meds_found": len(medications),
            "labs_found": len(labs),
            "abnormal_labs": abnormal_labs,
            "vitals_found": len(vitals),
            "alerts_found": len(safety_alerts),
            "critical_or_high": len([a for a in safety_alerts if a["severity"] in ("critical", "high")]),
        },
        "raw_preview": text[:1600],
    }
