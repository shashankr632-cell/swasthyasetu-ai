from __future__ import annotations

from typing import Any


RED_FLAG_SYMPTOMS = {
    "chest_pain": {"label": "Chest pain or pressure", "weight": 28, "emergency": True},
    "shortness_of_breath": {"label": "Worsening shortness of breath", "weight": 20, "emergency": False},
    "confusion": {"label": "New confusion or drowsiness", "weight": 24, "emergency": True},
    "severe_bleeding": {"label": "Unusual or severe bleeding", "weight": 28, "emergency": True},
    "fainting": {"label": "Fainting / syncope", "weight": 26, "emergency": True},
    "stroke_signs": {"label": "Face droop / arm weakness / slurred speech", "weight": 30, "emergency": True},
    "high_fever": {"label": "Persistent high fever / rigors", "weight": 14, "emergency": False},
    "wound_redness": {"label": "Spreading wound redness or pus", "weight": 14, "emergency": False},
    "leg_swelling": {"label": "Sudden one-sided leg swelling", "weight": 18, "emergency": False},
    "dizziness": {"label": "Dizziness or lightheadedness", "weight": 10, "emergency": False},
    "nausea": {"label": "Persistent nausea / vomiting", "weight": 8, "emergency": False},
    "low_urine": {"label": "Markedly reduced urine output", "weight": 16, "emergency": False},
    "fatigue": {"label": "New severe fatigue", "weight": 7, "emergency": False},
}


def compute_news2(vitals: dict[str, Any], copd_scale2: bool = False) -> dict[str, Any]:
    """Royal College of Physicians NEWS2 clinical early warning score."""
    rr = float(vitals.get("respiratory_rate", 16))
    spo2 = float(vitals.get("spo2", 97))
    on_o2 = bool(vitals.get("on_supplemental_o2", False))
    sbp = float(vitals.get("systolic_bp", 120))
    hr = float(vitals.get("heart_rate", 75))
    temp = float(vitals.get("temperature_c", 36.8))
    consciousness = str(vitals.get("consciousness", "A")).upper()

    # Respiratory rate
    if rr <= 8 or rr >= 25:
        rr_score = 3
    elif 21 <= rr <= 24:
        rr_score = 2
    elif 9 <= rr <= 11:
        rr_score = 1
    else:
        rr_score = 0

    # SpO2
    if copd_scale2:
        if spo2 <= 83:
            spo2_score = 3
        elif 84 <= spo2 <= 85:
            spo2_score = 2
        elif 86 <= spo2 <= 87:
            spo2_score = 1
        elif 88 <= spo2 <= 92:
            spo2_score = 0
        elif not on_o2:
            spo2_score = 0
        elif 93 <= spo2 <= 94:
            spo2_score = 1
        elif 95 <= spo2 <= 96:
            spo2_score = 2
        else:
            spo2_score = 3
    else:
        if spo2 <= 91:
            spo2_score = 3
        elif 92 <= spo2 <= 93:
            spo2_score = 2
        elif 94 <= spo2 <= 95:
            spo2_score = 1
        else:
            spo2_score = 0

    # Supplemental oxygen
    o2_score = 2 if on_o2 else 0

    # Systolic BP
    if sbp <= 90 or sbp >= 220:
        sbp_score = 3
    elif 91 <= sbp <= 100:
        sbp_score = 2
    elif 101 <= sbp <= 110:
        sbp_score = 1
    else:
        sbp_score = 0

    # Pulse / HR
    if hr <= 40 or hr >= 131:
        hr_score = 3
    elif 111 <= hr <= 130:
        hr_score = 2
    elif 41 <= hr <= 50 or 91 <= hr <= 110:
        hr_score = 1
    else:
        hr_score = 0

    # Consciousness (ACVPU)
    acvpu_score = 0 if consciousness == "A" else 3

    # Temperature
    if temp <= 35.0:
        temp_score = 3
    elif temp >= 39.1:
        temp_score = 2
    elif 35.1 <= temp <= 36.0 or 38.1 <= temp <= 39.0:
        temp_score = 1
    else:
        temp_score = 0

    parameters = [
        {"name": "Respiratory Rate", "value": f"{rr:.0f} /min", "score": rr_score, "max": 3},
        {"name": "SpO₂", "value": f"{spo2:.0f}%", "score": spo2_score, "max": 3},
        {"name": "Supplemental O₂", "value": "Yes" if on_o2 else "Air", "score": o2_score, "max": 2},
        {"name": "Systolic BP", "value": f"{sbp:.0f} mmHg", "score": sbp_score, "max": 3},
        {"name": "Heart Rate", "value": f"{hr:.0f} bpm", "score": hr_score, "max": 3},
        {"name": "Consciousness", "value": consciousness, "score": acvpu_score, "max": 3},
        {"name": "Temperature", "value": f"{temp:.1f} °C", "score": temp_score, "max": 3},
    ]

    total = sum(p["score"] for p in parameters)
    has_single_red = any(p["score"] == 3 for p in parameters)

    if total >= 7:
        tier = "Critical"
        color = "red"
        action = "Emergency response — immediate clinician review / ER evaluation."
    elif total >= 5:
        tier = "High"
        color = "red"
        action = "Urgent clinical review within 30 minutes and continuous monitoring."
    elif has_single_red:
        tier = "Low-Medium"
        color = "amber"
        action = "Single extreme vital parameter detected — urgent nurse/doctor callback."
    elif total >= 1:
        tier = "Low"
        color = "green" if total <= 2 else "amber"
        action = "Continue scheduled check-ins and monitor trend over next 6–12 hours."
    else:
        tier = "Baseline"
        color = "green"
        action = "Vitals within safe baseline range. Continue recovery plan."

    return {
        "total": total,
        "has_single_parameter_3": has_single_red,
        "tier": tier,
        "color": color,
        "scale": "Scale 2 (COPD)" if copd_scale2 else "Scale 1 (Standard)",
        "recommended_action": action,
        "parameters": parameters,
    }


def analyze_trends(checkins: list[dict[str, Any]]) -> dict[str, Any]:
    """Detects silent longitudinal deterioration across check-ins."""
    if not checkins:
        return {"drift_score": 0, "signals": [], "deltas": {}}

    ordered = sorted(checkins, key=lambda c: c.get("day_number", 0))
    latest = ordered[-1]
    baseline = ordered[0]
    prev = ordered[-2] if len(ordered) >= 2 else baseline

    signals: list[dict[str, Any]] = []
    drift = 0

    spo2_delta = float(latest["spo2"]) - float(baseline["spo2"])
    spo2_recent = float(latest["spo2"]) - float(prev["spo2"])
    hr_delta = float(latest["heart_rate"]) - float(baseline["heart_rate"])
    sbp_delta = float(latest["systolic_bp"]) - float(baseline["systolic_bp"])
    rr_delta = float(latest["respiratory_rate"]) - float(baseline["respiratory_rate"])
    temp_delta = float(latest["temperature_c"]) - float(baseline["temperature_c"])

    if spo2_delta <= -4 or spo2_recent <= -3:
        pts = 20 if spo2_delta <= -5 or float(latest["spo2"]) <= 92 else 14
        drift += pts
        signals.append({
            "metric": "SpO₂",
            "severity": "high" if pts >= 18 else "moderate",
            "message": f"Oxygen saturation dropped {spo2_delta:+.0f}% from Day {baseline.get('day_number', 1)} baseline ({baseline['spo2']:.0f}% → {latest['spo2']:.0f}%).",
            "points": pts,
        })
    elif spo2_delta <= -2:
        drift += 6
        signals.append({
            "metric": "SpO₂",
            "severity": "low",
            "message": f"Mild downward oxygen trend ({baseline['spo2']:.0f}% → {latest['spo2']:.0f}%).",
            "points": 6,
        })

    if hr_delta >= 18:
        pts = 15 if hr_delta >= 28 else 10
        drift += pts
        signals.append({
            "metric": "Heart Rate",
            "severity": "high" if pts >= 14 else "moderate",
            "message": f"Resting heart rate climbed {hr_delta:+.0f} bpm above baseline ({baseline['heart_rate']:.0f} → {latest['heart_rate']:.0f} bpm).",
            "points": pts,
        })

    if rr_delta >= 5:
        pts = 12 if rr_delta >= 7 else 8
        drift += pts
        signals.append({
            "metric": "Respiratory Rate",
            "severity": "high" if pts >= 12 else "moderate",
            "message": f"Breathing rate increased {rr_delta:+.0f} /min ({baseline['respiratory_rate']:.0f} → {latest['respiratory_rate']:.0f} /min).",
            "points": pts,
        })

    if abs(sbp_delta) >= 24:
        pts = 12 if abs(sbp_delta) >= 35 else 8
        drift += pts
        direction = "dropped" if sbp_delta < 0 else "surged"
        signals.append({
            "metric": "Systolic BP",
            "severity": "moderate" if abs(sbp_delta) < 35 else "high",
            "message": f"Blood pressure {direction} {sbp_delta:+.0f} mmHg ({baseline['systolic_bp']:.0f} → {latest['systolic_bp']:.0f} mmHg).",
            "points": pts,
        })

    if temp_delta >= 1.2 or float(latest["temperature_c"]) >= 38.2:
        pts = 10 if float(latest["temperature_c"]) >= 38.5 else 6
        drift += pts
        signals.append({
            "metric": "Temperature",
            "severity": "moderate",
            "message": f"Temperature rising ({baseline['temperature_c']:.1f}°C → {latest['temperature_c']:.1f}°C).",
            "points": pts,
        })

    adherence_rates = [
        (float(c.get("adherence_taken", 1)) / max(1.0, float(c.get("adherence_total", 1))))
        for c in ordered[-3:]
    ]
    avg_adherence = sum(adherence_rates) / len(adherence_rates)
    if avg_adherence < 0.7:
        drift += 10
        signals.append({
            "metric": "Adherence",
            "severity": "moderate",
            "message": f"Recent medication adherence dropped to {avg_adherence * 100:.0f}% over last {len(adherence_rates)} check-in(s).",
            "points": 10,
        })

    return {
        "drift_score": min(35, drift),
        "avg_adherence_pct": round(avg_adherence * 100, 1),
        "signals": signals,
        "deltas": {
            "spo2": round(spo2_delta, 1),
            "heart_rate": round(hr_delta, 1),
            "systolic_bp": round(sbp_delta, 1),
            "respiratory_rate": round(rr_delta, 1),
            "temperature_c": round(temp_delta, 1),
        },
    }


def evaluate_patient_risk(
    patient: dict[str, Any],
    checkins: list[dict[str, Any]],
    drug_alerts: list[dict[str, Any]],
    latest_triage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Combines NEWS2 + longitudinal trend drift + symptoms + adherence + medication safety."""
    ordered = sorted(checkins, key=lambda c: c.get("day_number", 0))
    latest = ordered[-1] if ordered else {
        "respiratory_rate": 16,
        "spo2": 97,
        "on_supplemental_o2": False,
        "systolic_bp": 120,
        "diastolic_bp": 78,
        "heart_rate": 76,
        "temperature_c": 36.7,
        "consciousness": "A",
        "symptoms": [],
        "adherence_taken": 1,
        "adherence_total": 1,
        "day_number": patient.get("discharge_day", 1),
    }

    news2 = compute_news2(latest, copd_scale2=bool(patient.get("copd_scale2", False)))
    trends = analyze_trends(ordered)

    # SHAP-style transparent additive risk contributions (capped 0..100)
    contributions: list[dict[str, Any]] = []

    news_contrib = min(40, news2["total"] * 5 + (6 if news2["has_single_parameter_3"] and news2["total"] < 5 else 0))
    if news_contrib > 0:
        contributions.append({
            "factor": "NEWS2 Physiological Acuity",
            "points": news_contrib,
            "detail": f"NEWS2 score {news2['total']} ({news2['tier']})",
            "category": "vitals",
        })

    if trends["drift_score"] > 0:
        contributions.append({
            "factor": "Longitudinal Trend Drift",
            "points": trends["drift_score"],
            "detail": f"{len(trends['signals'])} negative trajectory signal(s)",
            "category": "trend",
        })

    symptoms = latest.get("symptoms", [])
    emergency_symptom_hit = False
    sym_pts = 0
    sym_labels = []
    for key in symptoms:
        meta = RED_FLAG_SYMPTOMS.get(key)
        if meta:
            sym_pts += meta["weight"]
            sym_labels.append(meta["label"])
            if meta["emergency"]:
                emergency_symptom_hit = True
        else:
            sym_pts += 6
            sym_labels.append(key.replace("_", " ").title())
    sym_pts = min(30, sym_pts)
    if sym_pts > 0:
        contributions.append({
            "factor": "Reported Warning Symptoms",
            "points": sym_pts,
            "detail": ", ".join(sym_labels[:3]),
            "category": "symptoms",
        })

    severe_drug_alerts = [a for a in drug_alerts if a.get("severity") in ("critical", "high")]
    med_pts = min(22, len(severe_drug_alerts) * 11 + (len(drug_alerts) - len(severe_drug_alerts)) * 4)
    if med_pts > 0:
        contributions.append({
            "factor": "Medication / Lab Safety Flags",
            "points": med_pts,
            "detail": f"{len(severe_drug_alerts)} high/critical, {len(drug_alerts)} total interaction alert(s)",
            "category": "medication",
        })

    adherence_pct = trends.get("avg_adherence_pct", 100.0)
    adh_pts = 0
    if adherence_pct < 60:
        adh_pts = 12
    elif adherence_pct < 80:
        adh_pts = 6
    if adh_pts > 0:
        contributions.append({
            "factor": "Medication Adherence Gap",
            "points": adh_pts,
            "detail": f"{adherence_pct:.0f}% average dose adherence",
            "category": "adherence",
        })

    # Guided voice/symptom triage integration
    triage_emergency = False
    if latest_triage:
        t_score = int(latest_triage.get("risk_score", 0))
        t_tier = latest_triage.get("tier_code", "home")
        if t_tier == "emergency":
            triage_emergency = True
            t_pts = 20
        elif t_tier == "phc":
            t_pts = 10
        else:
            t_pts = 0
        if t_pts > 0:
            contributions.append({
                "factor": "Guided Symptom Triage",
                "points": t_pts,
                "detail": f"{latest_triage.get('chief_symptom', 'Triage')} → {latest_triage.get('care_tier', '')} ({t_score}/100)",
                "category": "triage",
            })

    # Post-discharge vulnerability modifier (days 1-7 highest)
    d_day = int(latest.get("day_number", patient.get("discharge_day", 1)))
    comorb_count = len(patient.get("comorbidities", []))
    vuln_pts = (5 if d_day <= 7 else 2) + min(5, comorb_count * 2)
    contributions.append({
        "factor": "Discharge Window & Comorbidities",
        "points": vuln_pts,
        "detail": f"Post-discharge Day {d_day} • {comorb_count} comorbidity(ies)",
        "category": "context",
    })

    raw_score = sum(c["points"] for c in contributions)
    risk_score = min(100, raw_score)
    if emergency_symptom_hit or triage_emergency or news2["total"] >= 7:
        risk_score = max(risk_score, 85)

    if risk_score >= 70 or emergency_symptom_hit or triage_emergency or news2["total"] >= 7:
        risk_level = "Critical"
        badge_color = "red"
        escalation = "Immediate clinician call / Emergency Department (Call 108) advised."
    elif risk_score >= 45 or news2["total"] >= 5 or len(severe_drug_alerts) >= 1:
        risk_level = "Elevated"
        badge_color = "amber"
        escalation = "Same-day tele-consult / PHC visit & medication review recommended."
    else:
        risk_level = "Stable"
        badge_color = "green"
        escalation = "Continue home recovery plan and scheduled daily check-in."

    contributions.sort(key=lambda x: x["points"], reverse=True)

    return {
        "risk_score": round(risk_score),
        "risk_level": risk_level,
        "badge_color": badge_color,
        "emergency_triggered": emergency_symptom_hit or triage_emergency or news2["total"] >= 7,
        "escalation_advice": escalation,
        "news2": news2,
        "trends": trends,
        "contributions": contributions,
        "latest_vitals": latest,
        "latest_triage": latest_triage,
        "symptom_labels": sym_labels,
        "confidence": round(min(0.96, 0.72 + min(len(ordered), 5) * 0.04 + (0.04 if patient.get("labs") else 0.0)), 2),
    }


def build_doctor_handoff_brief(
    patient: dict[str, Any],
    evaluation: dict[str, Any],
    drug_alerts: list[dict[str, Any]],
    checkins: list[dict[str, Any]],
) -> dict[str, Any]:
    """Generates a structured 1-page SOAP clinical handoff brief."""
    latest = evaluation["latest_vitals"]
    news2 = evaluation["news2"]
    trends = evaluation["trends"]
    ordered = sorted(checkins, key=lambda c: c.get("day_number", 0))

    subjective_parts = [
        f"{patient['age']}y {patient['sex']} on post-discharge Day {latest.get('day_number', patient.get('discharge_day', 1))} following {patient['condition']}."
    ]
    if evaluation["symptom_labels"]:
        subjective_parts.append(f"Reported symptoms: {', '.join(evaluation['symptom_labels'])}.")
    else:
        subjective_parts.append("Denies active red-flag symptoms on latest check-in.")
    if latest.get("notes"):
        subjective_parts.append(f"Patient note: \"{latest['notes']}\"")

    objective_vitals = (
        f"RR {latest['respiratory_rate']:.0f}/min | SpO₂ {latest['spo2']:.0f}% "
        f"({'O₂' if latest.get('on_supplemental_o2') else 'Room Air'}) | "
        f"BP {latest['systolic_bp']:.0f}/{latest.get('diastolic_bp', 80):.0f} mmHg | "
        f"HR {latest['heart_rate']:.0f} bpm | Temp {latest['temperature_c']:.1f}°C | "
        f"ACVPU: {latest.get('consciousness', 'A')} | Pain: {latest.get('pain_score', 0)}/10"
    )

    assessment_lines = [
        f"Composite Deterioration Risk: {evaluation['risk_score']}/100 ({evaluation['risk_level']}).",
        f"NEWS2 Score: {news2['total']} ({news2['tier']} — {news2['scale']}).",
        f"Medication adherence (recent avg): {trends.get('avg_adherence_pct', 100):.0f}%.",
    ]
    for sig in trends["signals"]:
        assessment_lines.append(f"Trend alert — {sig['message']}")
    for alert in drug_alerts[:4]:
        assessment_lines.append(f"Safety alert [{alert['severity'].upper()}]: {alert['title']} — {alert['recommendation']}")
    if evaluation.get("latest_triage"):
        lt = evaluation["latest_triage"]
        assessment_lines.append(
            f"Guided Triage ({lt.get('chief_symptom')} / {lt.get('duration_days')}d, {lt.get('severity')}): "
            f"{lt.get('risk_level')} → {lt.get('care_tier')}."
        )

    plan_lines = [evaluation["escalation_advice"]]
    if drug_alerts:
        plan_lines.append("Perform pharmacist/physician medication reconciliation for flagged interaction(s).")
    if trends.get("avg_adherence_pct", 100) < 80:
        plan_lines.append("Review dosing barriers and caregiver support to improve adherence.")
    plan_lines.append(
        "Emergency return precautions reinforced: chest pain, SpO₂ < 92%, new confusion, severe bleeding, fainting, or worsening breathlessness."
    )

    return {
        "patient_name": patient["name"],
        "patient_id": patient["id"],
        "age_sex": f"{patient['age']} / {patient['sex']}",
        "condition": patient["condition"],
        "allergies": patient.get("allergies", []),
        "comorbidities": patient.get("comorbidities", []),
        "risk_score": evaluation["risk_score"],
        "risk_level": evaluation["risk_level"],
        "news2_total": news2["total"],
        "news2_tier": news2["tier"],
        "soap": {
            "S": " ".join(subjective_parts),
            "O": {
                "vitals_summary": objective_vitals,
                "labs": patient.get("labs", {}),
                "checkins_recorded": len(ordered),
            },
            "A": assessment_lines,
            "P": plan_lines,
        },
        "medications": patient.get("medications", []),
        "drug_alerts": drug_alerts,
        "contributions": evaluation["contributions"],
        "disclaimer": "Generated by SwasthyaSetu AI decision-support engine for clinician review. Not a standalone medical diagnosis.",
    }


def score_asha_screening(
    systolic_bp: float | None = None,
    diastolic_bp: float | None = None,
    blood_sugar: float | None = None,
    pregnancy_status: str = "none",
    symptoms: list[str] | None = None,
    age: int = 30,
    language: str = "en",
) -> dict[str, Any]:
    """Community/ASHA field risk screening with maternal pre-eclampsia, NCD & emergency rules."""
    symptoms = [s.lower().strip() for s in (symptoms or [])]
    sym_set = set(symptoms)
    reasons: list[str] = []
    score = 0
    emergency = False

    is_preg = pregnancy_status in ("pregnant", "postpartum")

    # Blood pressure & pre-eclampsia checks
    if systolic_bp is not None:
        sbp = float(systolic_bp)
        dbp = float(diastolic_bp or 80)
        if sbp >= 180 or dbp >= 120:
            score += 45
            emergency = True
            reasons.append(f"Severely elevated BP ({sbp:.0f}/{dbp:.0f} mmHg) — hypertensive crisis risk.")
        elif sbp <= 90:
            score += 40
            emergency = True
            reasons.append(f"Critically low BP ({sbp:.0f}/{dbp:.0f} mmHg) — shock/dehydration risk.")
        elif is_preg and (sbp >= 140 or dbp >= 90):
            score += 36
            if sym_set & {"headache_vision", "swelling", "severe_weakness"}:
                emergency = True
                reasons.append(f"High BP ({sbp:.0f}/{dbp:.0f}) with warning symptoms in pregnancy — urgent pre-eclampsia rule-out.")
            else:
                reasons.append(f"High BP ({sbp:.0f}/{dbp:.0f}) during pregnancy — urgent ANC/PHC evaluation.")
        elif sbp >= 140 or dbp >= 90:
            score += 20
            reasons.append(f"Elevated BP ({sbp:.0f}/{dbp:.0f} mmHg) — needs PHC confirmation.")

    # Blood sugar checks
    if blood_sugar is not None:
        bg = float(blood_sugar)
        if bg < 70:
            score += 40
            emergency = True
            reasons.append(f"Low blood sugar ({bg:.0f} mg/dL) — hypoglycemia risk.")
        elif bg >= 300:
            score += 38
            emergency = True
            reasons.append(f"Very high blood sugar ({bg:.0f} mg/dL) — urgent diabetic crisis check.")
        elif bg >= 200:
            score += 22
            reasons.append(f"High blood sugar ({bg:.0f} mg/dL) — refer to PHC for testing.")
        elif bg >= 140 and is_preg:
            score += 18
            reasons.append(f"Elevated sugar ({bg:.0f} mg/dL) in pregnancy — screen for gestational diabetes.")

    # Red-flag symptom screening
    emerg_symptoms = {
        "chest_pain": "Chest pain / pressure",
        "breathing_difficulty": "Difficulty breathing",
        "heavy_bleeding": "Heavy / vaginal bleeding",
        "convulsions": "Fits / convulsions",
        "confusion": "Confusion / unconsciousness",
        "reduced_fetal_movement": "Reduced baby movement",
    }
    mod_symptoms = {
        "headache_vision": "Severe headache / blurred vision",
        "swelling": "Face / hand / leg swelling",
        "high_fever": "Fever > 2 days / high fever",
        "severe_weakness": "Extreme weakness / pale eyes (possible anemia)",
        "diarrhea": "Loose motions / vomiting",
        "cough": "Persistent cough (> 2 weeks)",
    }

    for k, label in emerg_symptoms.items():
        if k in sym_set:
            score += 42
            emergency = True
            reasons.append(f"Emergency warning sign: {label}.")
    for k, label in mod_symptoms.items():
        if k in sym_set:
            score += 18 if is_preg and k in ("headache_vision", "swelling") else 14
            reasons.append(f"Referral sign: {label}.")

    if age >= 65 and score >= 14:
        score += 8
        reasons.append("Older adult (65+) — lower threshold for follow-up.")
    if is_preg and not reasons:
        reasons.append("Routine pregnancy/postpartum monitoring — keep scheduled ANC/PNC visits.")

    score = min(100, score)

    if emergency or score >= 60:
        risk_level = "High"
        action_code = "emergency"
        action = {
            "en": "Emergency — Call 108 / Refer to Hospital Immediately",
            "hi": "आपातकाल — तुरंत 108 पर कॉल करें / अस्पताल भेजें",
            "kn": "ತುರ್ತು — ತಕ್ಷಣ 108 ಗೆ ಕರೆ ಮಾಡಿ / ಆಸ್ಪತ್ರೆಗೆ ಕಳುಹಿಸಿ",
            "ta": "அவசரம் — உடனே 108 அழைக்கவும் / மருத்துவமனைக்கு அனுப்பவும்",
        }.get(language, "Emergency — Call 108 / Refer to Hospital Immediately")
    elif score >= 28:
        risk_level = "Medium"
        action_code = "phc"
        action = {
            "en": "Refer to PHC (Within 24 Hours)",
            "hi": "PHC रेफर करें (24 घंटे के भीतर)",
            "kn": "PHC ಗೆ ರೆಫರ್ ಮಾಡಿ (24 ಗಂಟೆಗಳ ಒಳಗೆ)",
            "ta": "PHC-க்கு பரிந்துரைக்கவும் (24 மணி நேரத்தில்)",
        }.get(language, "Refer to PHC (Within 24 Hours)")
    else:
        risk_level = "Low"
        action_code = "home"
        action = {
            "en": "Advise Home Care & Scheduled Follow-Up",
            "hi": "घर पर देखभाल व अगली विजिट की सलाह दें",
            "kn": "ಮನೆ ಆರೈಕೆ ಮತ್ತು ಮುಂದಿನ ಭೇಟಿಯ ಸಲಹೆ ನೀಡಿ",
            "ta": "வீட்டு பராமரிப்பு மற்றும் பின்தொடர்தல் அறிவுறுத்தவும்",
        }.get(language, "Advise Home Care & Scheduled Follow-Up")

    if not reasons:
        reasons.append("Vitals and screening answers appear within low-risk range.")

    return {
        "risk_score": score,
        "risk_level": risk_level,
        "action_code": action_code,
        "action": action,
        "reasons": reasons,
        "disclaimer": "ASHA field screening support only — not a medical diagnosis.",
    }
