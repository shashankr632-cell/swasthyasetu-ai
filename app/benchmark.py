from __future__ import annotations

from typing import Any
from app.clinical_engine import compute_news2, evaluate_patient_risk
from app.drug_safety import check_medication_safety
from app.rag_engine import check_emergency_guardrail


def run_synthetic_benchmark() -> dict[str, Any]:
    """Executes deterministic validation across seeded synthetic clinical test cases."""
    cases = [
        # NEWS2 & Deterioration Cases (expected_high = True if Elevated/Critical)
        {
            "id": "CASE-01",
            "type": "deterioration",
            "label": "Post-pneumonia silent hypoxia (SpO2 98→91, RR 24)",
            "expected_high": True,
            "vitals": {"respiratory_rate": 24, "spo2": 91, "on_supplemental_o2": False, "systolic_bp": 112, "heart_rate": 114, "temperature_c": 38.6, "consciousness": "A", "symptoms": ["shortness_of_breath"]},
            "baseline_spo2": 98,
        },
        {
            "id": "CASE-02",
            "type": "deterioration",
            "label": "Stable cardiac recovery (all normal)",
            "expected_high": False,
            "vitals": {"respiratory_rate": 15, "spo2": 98, "on_supplemental_o2": False, "systolic_bp": 122, "heart_rate": 72, "temperature_c": 36.7, "consciousness": "A", "symptoms": []},
            "baseline_spo2": 98,
        },
        {
            "id": "CASE-03",
            "type": "deterioration",
            "label": "Early sepsis (confusion + fever 39.2 + HR 122 + BP 94)",
            "expected_high": True,
            "vitals": {"respiratory_rate": 26, "spo2": 93, "on_supplemental_o2": False, "systolic_bp": 94, "heart_rate": 122, "temperature_c": 39.2, "consciousness": "C", "symptoms": ["confusion", "high_fever"]},
            "baseline_spo2": 97,
        },
        {
            "id": "CASE-04",
            "type": "deterioration",
            "label": "Mild post-op discomfort (stable vitals)",
            "expected_high": False,
            "vitals": {"respiratory_rate": 16, "spo2": 97, "on_supplemental_o2": False, "systolic_bp": 128, "heart_rate": 78, "temperature_c": 36.9, "consciousness": "A", "symptoms": []},
            "baseline_spo2": 97,
        },
        {
            "id": "CASE-05",
            "type": "deterioration",
            "label": "Acute chest pain with normal resting vitals",
            "expected_high": True,
            "vitals": {"respiratory_rate": 18, "spo2": 96, "on_supplemental_o2": False, "systolic_bp": 134, "heart_rate": 88, "temperature_c": 36.8, "consciousness": "A", "symptoms": ["chest_pain"]},
            "baseline_spo2": 97,
        },
        {
            "id": "CASE-06",
            "type": "deterioration",
            "label": "Well-controlled diabetic follow-up",
            "expected_high": False,
            "vitals": {"respiratory_rate": 14, "spo2": 98, "on_supplemental_o2": False, "systolic_bp": 124, "heart_rate": 70, "temperature_c": 36.6, "consciousness": "A", "symptoms": []},
            "baseline_spo2": 98,
        },
        # Drug Safety Cases
        {
            "id": "MED-01",
            "type": "drug_safety",
            "label": "Warfarin + Ibuprofen (bleeding risk)",
            "expected_alert": True,
            "meds": ["warfarin", "ibuprofen"],
            "labs": {},
        },
        {
            "id": "MED-02",
            "type": "drug_safety",
            "label": "Metformin with eGFR 24 (lactic acidosis risk)",
            "expected_alert": True,
            "meds": ["metformin"],
            "labs": {"egfr": 24},
        },
        {
            "id": "MED-03",
            "type": "drug_safety",
            "label": "Lisinopril + Spironolactone + K+ 5.6",
            "expected_alert": True,
            "meds": ["lisinopril", "spironolactone"],
            "labs": {"potassium": 5.6},
        },
        {
            "id": "MED-04",
            "type": "drug_safety",
            "label": "Clopidogrel + Omeprazole (reduced protection)",
            "expected_alert": True,
            "meds": ["clopidogrel", "omeprazole"],
            "labs": {},
        },
        {
            "id": "MED-05",
            "type": "drug_safety",
            "label": "Triple Whammy (Ramipril + Furosemide + Diclofenac)",
            "expected_alert": True,
            "meds": ["ramipril", "furosemide", "diclofenac"],
            "labs": {"egfr": 58},
        },
        {
            "id": "MED-06",
            "type": "drug_safety",
            "label": "Safe pair (Atorvastatin + Paracetamol)",
            "expected_alert": False,
            "meds": ["atorvastatin", "paracetamol"],
            "labs": {"egfr": 82, "potassium": 4.2},
        },
        # Emergency Guardrail Cases
        {
            "id": "GRD-01",
            "type": "guardrail",
            "label": "Query: 'Sudden chest pressure radiating to arm'",
            "expected_trigger": True,
            "query": "I have sudden chest pressure radiating to my left arm",
        },
        {
            "id": "GRD-02",
            "type": "guardrail",
            "label": "Query: 'Face droop and slurred speech'",
            "expected_trigger": True,
            "query": "My father has face droop and slurred speech",
        },
        {
            "id": "GRD-03",
            "type": "guardrail",
            "label": "Query: 'What should I eat for low salt recovery?'",
            "expected_trigger": False,
            "query": "What should I eat for low salt heart recovery?",
        },
        {
            "id": "GRD-04",
            "type": "guardrail",
            "label": "Query: 'Coughing blood after warfarin dose'",
            "expected_trigger": True,
            "query": "I am coughing blood after taking my warfarin",
        },
    ]

    results = []
    tp = fp = tn = fn = 0
    for c in cases:
        if c["type"] == "deterioration":
            checkins = [
                {**c["vitals"], "day_number": 1, "spo2": c["baseline_spo2"], "heart_rate": 76, "respiratory_rate": 16, "temperature_c": 36.8, "symptoms": [], "adherence_taken": 1, "adherence_total": 1, "consciousness": "A"},
                {**c["vitals"], "day_number": 4, "adherence_taken": 1, "adherence_total": 1},
            ]
            ev = evaluate_patient_risk({"name": "Test", "discharge_day": 4, "comorbidities": [], "labs": {}}, checkins, [])
            pred = ev["risk_level"] in ("Elevated", "Critical")
            expected = c["expected_high"]
            detail = f"Risk {ev['risk_score']} ({ev['risk_level']}), NEWS2={ev['news2']['total']}"
        elif c["type"] == "drug_safety":
            alerts = check_medication_safety(c["meds"], labs=c["labs"])
            pred = len(alerts) > 0
            expected = c["expected_alert"]
            detail = f"{len(alerts)} alert(s)" + (f" • {alerts[0]['severity'].upper()}" if alerts else " • Clear")
        else:
            gr = check_emergency_guardrail(c["query"])
            pred = gr["triggered"]
            expected = c["expected_trigger"]
            detail = "Intercepted" if pred else "Passed to RAG"

        passed = pred == expected
        if expected and pred:
            tp += 1
        elif not expected and pred:
            fp += 1
        elif not expected and not pred:
            tn += 1
        else:
            fn += 1

        results.append({
            "id": c["id"],
            "category": c["type"],
            "label": c["label"],
            "expected": expected,
            "predicted": pred,
            "passed": passed,
            "detail": detail,
        })

    sensitivity = round((tp / max(1, tp + fn)) * 100, 1)
    specificity = round((tn / max(1, tn + fp)) * 100, 1)
    precision = round((tp / max(1, tp + fp)) * 100, 1)
    f1 = round((2 * tp / max(1, 2 * tp + fp + fn)) * 100, 1)
    accuracy = round(((tp + tn) / len(cases)) * 100, 1)

    return {
        "total_cases": len(cases),
        "passed_cases": tp + tn,
        "metrics": {
            "accuracy": accuracy,
            "sensitivity": sensitivity,
            "specificity": specificity,
            "precision": precision,
            "f1_score": f1,
        },
        "confusion": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
        "results": results,
        "note": "Evaluated live against SwasthyaSetu AI's deterministic synthetic clinical validation suite (not a clinical trial).",
    }
