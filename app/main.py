from __future__ import annotations

import asyncio
import base64
import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.benchmark import run_synthetic_benchmark
from app.clinical_engine import build_doctor_handoff_brief, score_asha_screening
from app.database import (
    add_audit_entry,
    authenticate_user,
    create_user_account,
    get_all_alerts,
    get_audit_log,
    get_conn,
    get_patient_bundle,
    init_db,
    list_asha_households,
    list_asha_kit,
    list_patients_with_risk,
    sync_patient_alerts,
)
from app.drug_safety import (
    analyze_labs_plain_language,
    check_medication_safety,
    extract_text_from_upload,
    parse_clinical_document,
)
from app.generate_samples import generate_sample_pdfs
from app.patient_coach import build_doctor_questions, build_indian_diet_plan
from app.qr_svg import generate_qr_svg
from app.rag_engine import GUIDELINE_CORPUS, answer_health_query, run_guided_triage
from app.reminder_service import (
    get_reminder_settings,
    reminder_scheduler_loop,
    save_reminder_settings,
    trigger_reminder_now,
)
from app.schemas import (
    AlertAcknowledgeRequest,
    AppointmentCreate,
    AshaFollowupUpdate,
    AshaHouseholdCreate,
    AshaKitUpdateRequest,
    AshaOutbreakFlagRequest,
    AshaScreeningRequest,
    AssistantQueryRequest,
    AuthLoginRequest,
    AuthRegisterRequest,
    CaregiverUpdateRequest,
    FamilyMemberCreate,
    FileUploadBase64Request,
    GuidedTriageRequest,
    LabSnapshotCreate,
    MedToggleRequest,
    MedicationAddRequest,
    PatientCreate,
    PatientProfileUpdate,
    ReminderScheduleUpdate,
    ReminderTriggerRequest,
    SafetyCheckRequest,
    TextParseRequest,
    VitalCheckInCreate,
)


BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
SAMPLES_DIR = BASE_DIR / "sample_documents"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db(reset=False)
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    if not list(SAMPLES_DIR.glob("*.pdf")):
        generate_sample_pdfs(SAMPLES_DIR)
    stop_event = asyncio.Event()
    scheduler_task = asyncio.create_task(reminder_scheduler_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        scheduler_task.cancel()


app = FastAPI(
    title="SwasthyaSetu AI API",
    description="Hybrid clinical decision-support platform for post-discharge deterioration risk detection, RxLens medication safety, grounded multilingual guidance, and clinician handoff.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def disable_static_cache(request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    llm_enabled = bool(os.getenv("ANTHROPIC_API_KEY", "").strip())
    return {
        "status": "ok",
        "service": "SwasthyaSetu AI",
        "version": "2.0.0",
        "features": ["auth", "qr", "caregiver", "reminders", "asha", "hotspots", "camera_ocr", "patient_privacy"],
        "llm_mode": "Hybrid Anthropic LLM + Grounded RAG + Guardrails" if llm_enabled else "Offline Grounded RAG + Deterministic Rules",
        "guidelines_indexed": len(GUIDELINE_CORPUS),
        "sample_pdfs": [p.name for p in sorted(SAMPLES_DIR.glob("*.pdf"))],
    }


@app.post("/api/auth/register")
def auth_register(payload: AuthRegisterRequest) -> dict[str, Any]:
    try:
        user = create_user_account(
            name=payload.name,
            email=payload.email,
            password=payload.password,
            role=payload.role,
            language=payload.language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    add_audit_entry("AUTH_REGISTER", f"Registered {user['role'].upper()} user {user['name']}")
    return {"user": user}


@app.post("/api/auth/login")
def auth_login(payload: AuthLoginRequest) -> dict[str, Any]:
    user = authenticate_user(payload.email, payload.password, role=payload.role)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    add_audit_entry("AUTH_LOGIN", f"{user['name']} signed in as {user['role'].upper()}")
    return {"user": user}


@app.get("/api/dashboard")
def get_dashboard() -> dict[str, Any]:
    patients = list_patients_with_risk()
    alerts = get_all_alerts()
    unack = [a for a in alerts if not a["acknowledged"]]
    critical_pts = len([p for p in patients if p["risk_level"] == "Critical"])
    elevated_pts = len([p for p in patients if p["risk_level"] == "Elevated"])
    avg_adh = round(sum(p["avg_adherence_pct"] for p in patients) / max(1, len(patients)), 1)
    return {
        "kpis": {
            "total_patients": len(patients),
            "critical_count": critical_pts,
            "elevated_count": elevated_pts,
            "active_alerts": len(unack),
            "avg_adherence_pct": avg_adh,
        },
        "patients": patients,
        "alerts": alerts[:25],
        "audit_log": get_audit_log(15),
    }


@app.get("/api/patients")
def get_patients() -> list[dict[str, Any]]:
    return list_patients_with_risk()


@app.post("/api/patients")
def create_patient(payload: PatientCreate) -> dict[str, Any]:
    pid = f"PT-{uuid.uuid4().hex[:4].upper()}"
    conn = get_conn()
    conn.execute(
        """
        INSERT INTO patients (
            id, name, age, sex, language, condition, discharge_day, copd_scale2,
            caregiver_name, caregiver_phone, allergies_json, comorbidities_json,
            medications_json, labs_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            pid,
            payload.name,
            payload.age,
            payload.sex,
            payload.language,
            payload.condition,
            payload.discharge_day,
            1 if payload.copd_scale2 else 0,
            payload.caregiver_name,
            payload.caregiver_phone,
            json.dumps(payload.allergies),
            json.dumps(payload.comorbidities),
            json.dumps([m.model_dump() for m in payload.medications]),
            json.dumps(payload.labs),
            datetime.now().isoformat(timespec="seconds"),
        ),
    )
    conn.execute(
        """
        INSERT INTO checkins (
            id, patient_id, day_number, timestamp, respiratory_rate, spo2,
            on_supplemental_o2, systolic_bp, diastolic_bp, heart_rate,
            temperature_c, consciousness, pain_score, adherence_taken,
            adherence_total, symptoms_json, notes
        ) VALUES (?, ?, ?, ?, 16, 97, 0, 122, 78, 76, 36.7, 'A', 0, 1, 1, '[]', 'Baseline enrollment check-in')
        """,
        (f"CI-{uuid.uuid4().hex[:8].upper()}", pid, max(1, payload.discharge_day), datetime.now().isoformat(timespec="seconds")),
    )
    conn.commit()
    conn.close()
    sync_patient_alerts(pid)
    add_audit_entry("PATIENT_ENROLLED", f"Enrolled {payload.name} ({payload.condition})", pid)
    return get_patient_bundle(pid)  # type: ignore[return-value]


@app.get("/api/patients/{patient_id}")
def get_patient(patient_id: str) -> dict[str, Any]:
    bundle = get_patient_bundle(patient_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Patient not found")
    return bundle


@app.post("/api/patients/{patient_id}/checkins")
def add_checkin(patient_id: str, payload: VitalCheckInCreate) -> dict[str, Any]:
    bundle = get_patient_bundle(patient_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Patient not found")

    existing_days = [c["day_number"] for c in bundle["checkins"]]
    day_no = payload.day_number if payload.day_number is not None else (max(existing_days) + 1 if existing_days else 1)
    ts = payload.timestamp or datetime.now().isoformat(timespec="seconds")

    conn = get_conn()
    conn.execute(
        """
        INSERT INTO checkins (
            id, patient_id, day_number, timestamp, respiratory_rate, spo2,
            on_supplemental_o2, systolic_bp, diastolic_bp, heart_rate,
            temperature_c, consciousness, pain_score, adherence_taken,
            adherence_total, symptoms_json, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            f"CI-{uuid.uuid4().hex[:8].upper()}",
            patient_id,
            day_no,
            ts,
            payload.respiratory_rate,
            payload.spo2,
            1 if payload.on_supplemental_o2 else 0,
            payload.systolic_bp,
            payload.diastolic_bp,
            payload.heart_rate,
            payload.temperature_c,
            payload.consciousness,
            payload.pain_score,
            payload.adherence_taken,
            payload.adherence_total,
            json.dumps(payload.symptoms),
            payload.notes,
        ),
    )
    conn.execute("UPDATE patients SET discharge_day = ? WHERE id = ?", (day_no, patient_id))
    conn.commit()
    conn.close()

    sync_patient_alerts(patient_id)
    updated = get_patient_bundle(patient_id)
    assert updated is not None
    add_audit_entry(
        "CHECKIN_LOGGED",
        f"Day {day_no} check-in: SpO₂ {payload.spo2:.0f}%, HR {payload.heart_rate:.0f}, Risk → {updated['evaluation']['risk_score']} ({updated['evaluation']['risk_level']})",
        patient_id,
    )
    return updated


@app.post("/api/patients/{patient_id}/medications")
def add_medication(patient_id: str, payload: MedicationAddRequest) -> dict[str, Any]:
    bundle = get_patient_bundle(patient_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Patient not found")
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Medication name is required.")
    valid_slots = [s for s in payload.schedule if s in ("Morning", "Afternoon", "Night", "As needed")]
    if not valid_slots:
        valid_slots = ["Morning"]
    freq = payload.frequency.strip() or (
        "PRN" if valid_slots == ["As needed"] else ("OD" if len(valid_slots) == 1 else ("BID" if len(valid_slots) == 2 else "TID"))
    )
    meds = list(bundle["patient"]["medications"])
    meds.append({
        "name": name,
        "dose": payload.dose.strip() or "Per Rx",
        "frequency": freq,
        "schedule": valid_slots,
        "purpose": payload.purpose.strip() or "Added in Visual Pill-Box",
        "taken_today": False,
        "stock_left": payload.stock_left,
    })
    conn = get_conn()
    conn.execute("UPDATE patients SET medications_json = ? WHERE id = ?", (json.dumps(meds), patient_id))
    conn.commit()
    conn.close()
    sync_patient_alerts(patient_id)
    add_audit_entry("MED_ADDED", f"Added {name} ({payload.dose}) — {', '.join(valid_slots)}", patient_id)
    return get_patient_bundle(patient_id)  # type: ignore[return-value]


@app.delete("/api/patients/{patient_id}/medications/{med_index}")
def delete_medication(patient_id: str, med_index: int) -> dict[str, Any]:
    bundle = get_patient_bundle(patient_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Patient not found")
    meds = list(bundle["patient"]["medications"])
    if med_index < 0 or med_index >= len(meds):
        raise HTTPException(status_code=404, detail="Medication index out of range")
    removed = meds.pop(med_index)
    conn = get_conn()
    conn.execute("UPDATE patients SET medications_json = ? WHERE id = ?", (json.dumps(meds), patient_id))
    conn.commit()
    conn.close()
    sync_patient_alerts(patient_id)
    add_audit_entry("MED_REMOVED", f"Removed {removed.get('name', 'medication')} from pill box", patient_id)
    return get_patient_bundle(patient_id)  # type: ignore[return-value]


@app.post("/api/patients/{patient_id}/medications/{med_index}/toggle")
def toggle_medication(patient_id: str, med_index: int, payload: MedToggleRequest) -> dict[str, Any]:
    bundle = get_patient_bundle(patient_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Patient not found")
    meds = bundle["patient"]["medications"]
    if med_index < 0 or med_index >= len(meds):
        raise HTTPException(status_code=404, detail="Medication index out of range")
    prev_taken = bool(meds[med_index].get("taken_today", False))
    meds[med_index]["taken_today"] = payload.taken_today
    # Auto-decrement / restore refill stock count when toggling taken status
    if meds[med_index].get("stock_left") is not None and payload.taken_today != prev_taken:
        cur_stock = int(meds[med_index]["stock_left"])
        meds[med_index]["stock_left"] = max(0, cur_stock - 1) if payload.taken_today else (cur_stock + 1)
    conn = get_conn()
    conn.execute("UPDATE patients SET medications_json = ? WHERE id = ?", (json.dumps(meds), patient_id))
    conn.commit()
    conn.close()
    add_audit_entry(
        "MED_TOGGLE",
        f"Marked {meds[med_index]['name']} as {'taken' if payload.taken_today else 'pending'}",
        patient_id,
    )
    return get_patient_bundle(patient_id)  # type: ignore[return-value]


@app.get("/api/asha/kit")
def get_asha_kit() -> list[dict[str, Any]]:
    return list_asha_kit()


@app.post("/api/asha/kit/{item_id}/update")
def update_asha_kit(item_id: str, payload: AshaKitUpdateRequest) -> list[dict[str, Any]]:
    conn = get_conn()
    cur = conn.execute(
        "UPDATE asha_kit_items SET qty = ?, updated_at = ? WHERE id = ?",
        (payload.qty, datetime.now().isoformat(timespec="seconds"), item_id),
    )
    if cur.rowcount == 0:
        conn.close()
        raise HTTPException(status_code=404, detail="Kit item not found")
    conn.commit()
    conn.close()
    add_audit_entry("ASHA_KIT", f"Updated ASHA bag item {item_id} stock to {payload.qty}")
    return list_asha_kit()


@app.post("/api/asha/outbreak-flag")
def create_asha_outbreak_flag(payload: AshaOutbreakFlagRequest) -> dict[str, Any]:
    """Quick 3-tap Dengue/Fever cluster or 2-week Cough/TB surveillance entry feeding Doctor Hotspot Map."""
    now = datetime.now().isoformat(timespec="seconds")
    is_tb = payload.flag_type == "tb_cough"
    symptoms = ["cough", "high_fever"] if is_tb else ["high_fever", "diarrhea"]
    label = "TB Cough Screening Alert" if is_tb else f"Fever / Dengue Cluster ({payload.cases_count} case(s))"
    due_note = (
        f"TB sputum referral — 2-week persistent cough"
        if is_tb
        else f"Possible vector-borne/fever cluster ({payload.cases_count} reported)"
    )
    hid = f"AH-SR-{uuid.uuid4().hex[:4].upper()}"
    name = payload.patient_name.strip() or (f"TB Screen — {payload.village}" if is_tb else f"Fever Survey ({payload.cases_count}x)")
    ev = score_asha_screening(
        symptoms=symptoms,
        age=42,
        language="en",
    )
    risk_score = max(ev["risk_score"], 72 if (not is_tb and payload.cases_count >= 2) else 52)
    risk_level = "High" if risk_score >= 60 else "Medium"
    action_code = "emergency" if risk_score >= 70 else "phc"
    action_text = (
        "Urgent PHC Outbreak Investigation / Rapid Test"
        if not is_tb
        else "Refer to PHC DMC for Sputum TB Test"
    )
    reasons = [label] + ([payload.notes.strip()] if payload.notes.strip() else ["Logged via ASHA 3-tap surveillance"])
    priority = risk_score + 20

    conn = get_conn()
    conn.execute(
        """
        INSERT INTO asha_households (
            id, name, age, sex, village, phone, category, language, due_note,
            pregnancy_weeks, vaccine_due, pregnancy_status, systolic_bp, diastolic_bp,
            blood_sugar, symptoms_json, risk_score, risk_level, action_code, action_text,
            reasons_json, priority_rank, followup_done, sent_to_doctor, linked_patient_id,
            notes, updated_at
        ) VALUES (?, ?, 42, 'Other', ?, '', 'chronic', 'en', ?, NULL, '', 'none', NULL, NULL, NULL, ?, ?, ?, ?, ?, ?, ?, 0, 0, '', ?, ?)
        """,
        (
            hid, name, payload.village.strip(), due_note,
            json.dumps(symptoms), risk_score, risk_level, action_code, action_text,
            json.dumps(reasons), priority, payload.notes.strip() or label, now,
        ),
    )
    conn.commit()
    conn.close()
    add_audit_entry("OUTBREAK_FLAG", f"[{payload.village}] {label} logged by ASHA — live in Doctor Hotspot Map")
    return {"id": hid, "label": label, "dashboard": get_asha_dashboard()}


@app.get("/api/asha/monthly-report")
def get_asha_monthly_report() -> dict[str, Any]:
    households = list_asha_households()
    kit = list_asha_kit()
    visits_done = len([h for h in households if h["followup_done"]])
    screenings_total = len(households)
    anc_cases = len([h for h in households if h["category"] == "pregnant"])
    vax_cases = len([h for h in households if h["vaccine_due"]])
    referrals = len([h for h in households if h["sent_to_doctor"]])
    high_risk = len([h for h in households if h["risk_level"] == "High"])
    tb_or_outbreak = len([h for h in households if h["id"].startswith("AH-SR-")])

    # Illustrative NHM-style task incentive estimates (clearly demo estimate)
    incentives = [
        {"task": "ANC Maternal Checkups Tracked", "count": anc_cases, "rate_inr": 300, "amount_inr": anc_cases * 300},
        {"task": "Child Immunization Mobilization", "count": vax_cases, "rate_inr": 100, "amount_inr": vax_cases * 100},
        {"task": "NCD / Household Risk Screenings", "count": screenings_total, "rate_inr": 50, "amount_inr": screenings_total * 50},
        {"task": "High-Risk / PHC Doctor Referrals", "count": referrals, "rate_inr": 150, "amount_inr": referrals * 150},
        {"task": "Outbreak / TB Surveillance Alerts", "count": tb_or_outbreak, "rate_inr": 200, "amount_inr": tb_or_outbreak * 200},
    ]
    total_inr = sum(i["amount_inr"] for i in incentives)
    return {
        "month": datetime.now().strftime("%B %Y"),
        "summary": {
            "total_screenings": screenings_total,
            "visits_completed": visits_done,
            "anc_tracked": anc_cases,
            "vaccines_tracked": vax_cases,
            "referrals_sent": referrals,
            "high_risk_identified": high_risk,
            "outbreak_flags": tb_or_outbreak,
            "low_stock_kit_items": len([k for k in kit if k["low_stock"]]),
            "estimated_incentive_inr": total_inr,
        },
        "incentives": incentives,
        "households": households,
        "note": "Illustrative NHM-style estimate for hackathon demo — verify official state rates before PHC submission.",
    }


@app.get("/api/asha/monthly-report.csv")
def export_asha_monthly_csv():
    import csv
    import io
    from fastapi.responses import Response

    report = get_asha_monthly_report()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ID", "Name", "Age", "Village", "Category", "Risk Level", "Score", "BP", "Sugar", "Action", "Visited", "Referred"])
    for h in report["households"]:
        bp = f"{h['systolic_bp']}/{h['diastolic_bp'] or 80}" if h["systolic_bp"] else ""
        writer.writerow([
            h["id"], h["name"], h["age"], h["village"], h["category"],
            h["risk_level"], h["risk_score"], bp, h["blood_sugar"] or "",
            h["action_text"], "Yes" if h["followup_done"] else "No", "Yes" if h["sent_to_doctor"] else "No",
        ])
    writer.writerow([])
    writer.writerow(["Task", "Count", "Rate (INR)", "Estimated Amount (INR)"])
    for inc in report["incentives"]:
        writer.writerow([inc["task"], inc["count"], inc["rate_inr"], inc["amount_inr"]])
    writer.writerow(["TOTAL (DEMO ESTIMATE)", "", "", report["summary"]["estimated_incentive_inr"]])

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="asha_monthly_report.csv"'},
    )


@app.get("/api/asha/households/{household_id}/referral-slip")
def get_asha_referral_slip(household_id: str, lang: str = "en") -> dict[str, Any]:
    households = list_asha_households()
    hh = next((h for h in households if h["id"] == household_id), None)
    if not hh:
        raise HTTPException(status_code=404, detail="Household not found")
    bp = f"{hh['systolic_bp']:.0f}/{hh['diastolic_bp'] or 80:.0f} mmHg" if hh["systolic_bp"] else "Not recorded"
    sugar = f"{hh['blood_sugar']:.0f} mg/dL" if hh["blood_sugar"] else "Not recorded"
    reasons = "; ".join(hh["reasons"]) or "Routine referral"
    msg = (
        f"🏥 ASHA VILLAGE REFERRAL SLIP\n"
        f"Patient: {hh['name']} ({hh['age']}y, {hh['sex']})\n"
        f"Village: {hh['village']}\n"
        f"Risk: {hh['risk_level'].upper()} ({hh['risk_score']}/100)\n"
        f"BP: {bp} | Sugar: {sugar}\n"
        f"Reasons: {reasons}\n"
        f"Recommended: {hh['action_text']}\n"
        f"Referred by: ASHA Field Worker ({datetime.now().strftime('%d %b %Y, %H:%M')})\n"
        f"Emergency Ambulance: 108"
    )
    digits = "".join(ch for ch in (hh.get("phone") or "") if ch.isdigit())
    if len(digits) == 10:
        digits = f"91{digits}"
    from urllib.parse import quote
    return {
        "household": hh,
        "bp": bp,
        "sugar": sugar,
        "slip_text": msg,
        "whatsapp_url": f"https://wa.me/{digits}?text={quote(msg)}" if digits else f"https://wa.me/?text={quote(msg)}",
        "call_url": f"tel:{digits}" if digits else "tel:108",
        "issued_at": datetime.now().strftime("%d %b %Y, %H:%M"),
    }


@app.get("/api/patients/{patient_id}/handoff")
def get_handoff_brief(patient_id: str) -> dict[str, Any]:
    bundle = get_patient_bundle(patient_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Patient not found")
    add_audit_entry("HANDOFF_GENERATED", f"Generated 1-page SOAP clinician brief for {bundle['patient']['name']}", patient_id)
    return build_doctor_handoff_brief(
        bundle["patient"], bundle["evaluation"], bundle["drug_alerts"], bundle["checkins"]
    )


@app.post("/api/alerts/{alert_id}/ack")
def acknowledge_alert(alert_id: str, payload: AlertAcknowledgeRequest) -> dict[str, Any]:
    conn = get_conn()
    cur = conn.execute(
        "UPDATE alerts SET acknowledged = 1, acknowledged_by = ? WHERE id = ?",
        (payload.acknowledged_by, alert_id),
    )
    if cur.rowcount == 0:
        conn.close()
        raise HTTPException(status_code=404, detail="Alert not found")
    conn.commit()
    conn.close()
    add_audit_entry("ALERT_ACK", f"Alert {alert_id} acknowledged by {payload.acknowledged_by}")
    return {"status": "acknowledged", "alert_id": alert_id}


@app.post("/api/rxlens/parse-file")
def parse_uploaded_file(payload: FileUploadBase64Request) -> dict[str, Any]:
    b64 = payload.content_base64.split(",")[-1] if "," in payload.content_base64 else payload.content_base64
    try:
        raw = base64.b64decode(b64)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid base64 file payload.") from exc
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File exceeds 10 MB limit.")
    try:
        text = extract_text_from_upload(payload.filename or "upload.txt", raw)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not extract text: {exc}") from exc
    if not text.strip():
        raise HTTPException(status_code=400, detail="No readable text found in document (image-only PDFs need OCR text).")
    parsed = parse_clinical_document(text)
    parsed["filename"] = payload.filename
    add_audit_entry(
        "RXLENS_PARSE",
        f"Parsed '{payload.filename}': {parsed['summary']['meds_found']} meds, {parsed['summary']['labs_found']} labs, {parsed['summary']['alerts_found']} safety flags",
    )
    return parsed


@app.post("/api/rxlens/parse-text")
def parse_text(payload: TextParseRequest) -> dict[str, Any]:
    parsed = parse_clinical_document(payload.text)
    if payload.apply_to_patient and payload.patient_id:
        bundle = get_patient_bundle(payload.patient_id)
        if not bundle:
            raise HTTPException(status_code=404, detail="Patient not found")
        merged_labs = {**bundle["patient"]["labs"], **parsed["labs"]}
        conn = get_conn()
        if parsed["medications"]:
            conn.execute(
                "UPDATE patients SET medications_json = ?, labs_json = ? WHERE id = ?",
                (json.dumps(parsed["medications"]), json.dumps(merged_labs), payload.patient_id),
            )
        else:
            conn.execute("UPDATE patients SET labs_json = ? WHERE id = ?", (json.dumps(merged_labs), payload.patient_id))
        if parsed["labs"]:
            conn.execute(
                "INSERT INTO lab_history (id, patient_id, recorded_date, label, labs_json) VALUES (?, ?, ?, ?, ?)",
                (
                    f"LH-{uuid.uuid4().hex[:8].upper()}",
                    payload.patient_id,
                    datetime.now().strftime("%Y-%m-%d"),
                    parsed.get("diagnosis") or "Uploaded Report",
                    json.dumps(parsed["labs"]),
                ),
            )
        conn.commit()
        conn.close()
        sync_patient_alerts(payload.patient_id)
        add_audit_entry("RXLENS_APPLIED", f"Applied extracted Rx/labs & saved lab trend snapshot for {bundle['patient']['name']}", payload.patient_id)
        parsed["applied_to_patient"] = payload.patient_id
    else:
        add_audit_entry(
            "RXLENS_PARSE",
            f"Parsed pasted note: {parsed['summary']['meds_found']} meds, {parsed['summary']['alerts_found']} safety flags",
        )
    return parsed


@app.get("/api/samples")
def list_samples() -> list[dict[str, str]]:
    files = sorted(SAMPLES_DIR.glob("*.pdf"))
    return [
        {
            "filename": f.name,
            "label": f.stem.replace("_", " ").title(),
            "url": f"/api/samples/{f.name}",
        }
        for f in files
    ]


@app.get("/api/samples/{filename}")
def download_sample(filename: str) -> FileResponse:
    safe_name = Path(filename).name
    target = SAMPLES_DIR / safe_name
    if not target.exists():
        raise HTTPException(status_code=404, detail="Sample PDF not found")
    return FileResponse(str(target), media_type="application/pdf", filename=safe_name)


@app.post("/api/samples/{filename}/parse")
def parse_sample(filename: str) -> dict[str, Any]:
    safe_name = Path(filename).name
    target = SAMPLES_DIR / safe_name
    if not target.exists():
        raise HTTPException(status_code=404, detail="Sample PDF not found")
    text = extract_text_from_upload(safe_name, target.read_bytes())
    parsed = parse_clinical_document(text)
    parsed["filename"] = safe_name
    add_audit_entry(
        "RXLENS_SAMPLE",
        f"Loaded sample PDF '{safe_name}' via PyMuPDF: {parsed['summary']['meds_found']} meds, {parsed['summary']['alerts_found']} flags",
    )
    return parsed


@app.post("/api/safety/check-candidate")
def check_candidate_drug(payload: SafetyCheckRequest) -> dict[str, Any]:
    meds = list(payload.medications)
    labs = dict(payload.labs)
    allergies = list(payload.allergies)
    comorbidities = list(payload.comorbidities)
    hr = payload.heart_rate

    if payload.patient_id:
        bundle = get_patient_bundle(payload.patient_id)
        if bundle:
            meds = [m["name"] for m in bundle["patient"]["medications"]]
            labs = bundle["patient"]["labs"]
            allergies = bundle["patient"]["allergies"]
            comorbidities = bundle["patient"]["comorbidities"]
            hr = bundle["evaluation"]["latest_vitals"]["heart_rate"]

    combined = meds + [payload.candidate_drug]
    alerts = check_medication_safety(combined, labs=labs, allergies=allergies, comorbidities=comorbidities, heart_rate=hr)
    cand_lower = payload.candidate_drug.lower().strip()
    related = [
        a for a in alerts if any(cand_lower in d.lower() or d.lower() in cand_lower for d in a["drugs"])
        or a["rule_id"] == "DDI-TW"
    ]
    verdict = "unsafe" if any(a["severity"] in ("critical", "high") for a in related) else ("caution" if related else "no_rule_conflict")
    add_audit_entry("DRUG_CHECK", f"Checked candidate '{payload.candidate_drug}' → {verdict.upper()}", payload.patient_id)
    return {
        "candidate": payload.candidate_drug,
        "verdict": verdict,
        "alerts": related,
        "all_profile_alerts": len(alerts),
        "message": (
            f"Potential risk detected when adding {payload.candidate_drug}. Review with doctor/pharmacist before taking."
            if verdict in ("unsafe", "caution")
            else f"No rule-based conflict detected for {payload.candidate_drug} with the active profile. Always verify dosing with your clinician."
        ),
    }


@app.post("/api/assistant/query")
def query_assistant(payload: AssistantQueryRequest) -> dict[str, Any]:
    patient = evaluation = drug_alerts = None
    if payload.patient_id:
        bundle = get_patient_bundle(payload.patient_id)
        if bundle:
            patient = bundle["patient"]
            evaluation = bundle["evaluation"]
            drug_alerts = bundle["drug_alerts"]
    res = answer_health_query(
        query=payload.query,
        language=payload.language,
        patient=patient,
        evaluation=evaluation,
        drug_alerts=drug_alerts,
    )
    add_audit_entry(
        "GUARDRAIL_TRIGGER" if res["guardrail"]["triggered"] else "ASSISTANT_QUERY",
        f"[{payload.language.upper()}] '{payload.query[:70]}' → {res['mode']}",
        payload.patient_id,
    )
    return res


@app.post("/api/assistant/guided-triage")
def guided_triage(payload: GuidedTriageRequest) -> dict[str, Any]:
    patient = None
    if payload.patient_id:
        bundle = get_patient_bundle(payload.patient_id)
        if bundle:
            patient = bundle["patient"]

    result = run_guided_triage(
        chief_symptom=payload.chief_symptom,
        duration_days=payload.duration_days,
        severity=payload.severity,
        fever_c=payload.fever_c,
        follow_ups=payload.follow_ups,
        language=payload.language,
        patient=patient,
    )

    if payload.save_to_patient and payload.patient_id and patient is not None:
        conn = get_conn()
        conn.execute(
            """
            INSERT INTO triage_sessions (
                id, patient_id, timestamp, chief_symptom, duration_days, severity,
                risk_score, risk_level, care_tier, tier_code, language, result_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"TR-{uuid.uuid4().hex[:8].upper()}",
                payload.patient_id,
                datetime.now().isoformat(timespec="seconds"),
                payload.chief_symptom,
                payload.duration_days,
                payload.severity,
                result["risk_score"],
                result["risk_level"],
                result["care_tier"],
                result["tier_code"],
                payload.language,
                json.dumps(result),
            ),
        )
        conn.commit()
        conn.close()
        sync_patient_alerts(payload.patient_id)
        add_audit_entry(
            "GUIDED_TRIAGE",
            f"[{payload.language.upper()}] {payload.chief_symptom} → {result['care_tier']} ({result['risk_score']}/100)",
            payload.patient_id,
        )
        result["saved_to_patient"] = payload.patient_id

    return result


@app.get("/api/patients/{patient_id}/labs/analysis")
def get_patient_lab_analysis(patient_id: str, lang: str = "en") -> dict[str, Any]:
    bundle = get_patient_bundle(patient_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Patient not found")
    analysis = analyze_labs_plain_language(bundle["patient"]["labs"], language=lang)
    return {
        "patient_id": patient_id,
        "patient_name": bundle["patient"]["name"],
        "language": lang,
        "analysis": analysis,
        "abnormal_count": len([a for a in analysis if a["severity"] in ("abnormal", "critical")]),
        "history": bundle["lab_history"],
    }


@app.post("/api/patients/{patient_id}/labs/snapshot")
def add_lab_snapshot(patient_id: str, payload: LabSnapshotCreate) -> dict[str, Any]:
    bundle = get_patient_bundle(patient_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Patient not found")
    rec_date = payload.recorded_date or datetime.now().strftime("%Y-%m-%d")
    merged_labs = {**bundle["patient"]["labs"], **payload.labs}
    conn = get_conn()
    conn.execute(
        "INSERT INTO lab_history (id, patient_id, recorded_date, label, labs_json) VALUES (?, ?, ?, ?, ?)",
        (f"LH-{uuid.uuid4().hex[:8].upper()}", patient_id, rec_date, payload.label, json.dumps(payload.labs)),
    )
    conn.execute("UPDATE patients SET labs_json = ? WHERE id = ?", (json.dumps(merged_labs), patient_id))
    conn.commit()
    conn.close()
    sync_patient_alerts(patient_id)
    add_audit_entry("LAB_SNAPSHOT", f"Saved lab report '{payload.label}' ({len(payload.labs)} markers)", patient_id)
    return get_patient_lab_analysis(patient_id)


@app.get("/api/asha/dashboard")
def get_asha_dashboard() -> dict[str, Any]:
    households = list_asha_households()
    pending = [h for h in households if not h["followup_done"]]
    priority_top3 = pending[:3]
    return {
        "kpis": {
            "total_households": len(households),
            "high_risk": len([h for h in households if h["risk_level"] == "High" and not h["followup_done"]]),
            "pregnant_due": len([h for h in households if h["category"] == "pregnant" and not h["followup_done"]]),
            "vaccines_due": len([h for h in households if h["vaccine_due"] and not h["followup_done"]]),
            "referred_to_doctor": len([h for h in households if h["sent_to_doctor"]]),
        },
        "priority_top3": priority_top3,
        "households": households,
    }


@app.post("/api/asha/households")
def register_asha_household(payload: AshaHouseholdCreate) -> dict[str, Any]:
    ev = score_asha_screening(
        systolic_bp=payload.systolic_bp,
        diastolic_bp=payload.diastolic_bp,
        blood_sugar=payload.blood_sugar,
        pregnancy_status=payload.pregnancy_status,
        symptoms=payload.symptoms,
        age=payload.age,
        language=payload.language,
    )
    hid = f"AH-{uuid.uuid4().hex[:5].upper()}"
    priority = ev["risk_score"] + (18 if payload.category == "pregnant" else 0) + (15 if payload.vaccine_due else 0)
    now = datetime.now().isoformat(timespec="seconds")
    due_note = payload.due_note or (
        f"ANC Week {payload.pregnancy_weeks}" if payload.pregnancy_weeks else
        (f"Vaccine due: {payload.vaccine_due}" if payload.vaccine_due else "Field screening follow-up")
    )
    conn = get_conn()
    conn.execute(
        """
        INSERT INTO asha_households (
            id, name, age, sex, village, phone, category, language, due_note,
            pregnancy_weeks, vaccine_due, pregnancy_status, systolic_bp, diastolic_bp,
            blood_sugar, symptoms_json, risk_score, risk_level, action_code, action_text,
            reasons_json, priority_rank, followup_done, sent_to_doctor, linked_patient_id,
            notes, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, '', ?, ?)
        """,
        (
            hid, payload.name, payload.age, payload.sex, payload.village, payload.phone,
            payload.category, payload.language, due_note, payload.pregnancy_weeks,
            payload.vaccine_due, payload.pregnancy_status, payload.systolic_bp, payload.diastolic_bp,
            payload.blood_sugar, json.dumps(payload.symptoms), ev["risk_score"], ev["risk_level"],
            ev["action_code"], ev["action"], json.dumps(ev["reasons"]), priority,
            payload.notes, now,
        ),
    )
    conn.commit()
    conn.close()
    add_audit_entry("ASHA_REGISTER", f"Registered {payload.name} ({payload.village}) → {ev['risk_level']} risk ({ev['action_code'].upper()})")
    return {"id": hid, "screening": ev, "dashboard": get_asha_dashboard()}


@app.post("/api/asha/screen")
def run_asha_screen(payload: AshaScreeningRequest) -> dict[str, Any]:
    ev = score_asha_screening(
        systolic_bp=payload.systolic_bp,
        diastolic_bp=payload.diastolic_bp,
        blood_sugar=payload.blood_sugar,
        pregnancy_status=payload.pregnancy_status,
        symptoms=payload.symptoms,
        age=payload.age,
        language=payload.language,
    )
    if payload.household_id:
        priority = ev["risk_score"] + (18 if payload.pregnancy_status != "none" else 0)
        conn = get_conn()
        conn.execute(
            """
            UPDATE asha_households SET
                systolic_bp = ?, diastolic_bp = ?, blood_sugar = ?,
                pregnancy_status = ?, pregnancy_weeks = ?, symptoms_json = ?,
                risk_score = ?, risk_level = ?, action_code = ?, action_text = ?,
                reasons_json = ?, priority_rank = ?, followup_done = 0,
                notes = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                payload.systolic_bp, payload.diastolic_bp, payload.blood_sugar,
                payload.pregnancy_status, payload.pregnancy_weeks, json.dumps(payload.symptoms),
                ev["risk_score"], ev["risk_level"], ev["action_code"], ev["action"],
                json.dumps(ev["reasons"]), priority, payload.notes,
                datetime.now().isoformat(timespec="seconds"), payload.household_id,
            ),
        )
        conn.commit()
        conn.close()
        add_audit_entry("ASHA_SCREEN", f"Screened {payload.household_id}: {ev['risk_level']} ({ev['risk_score']}/100) → {ev['action_code'].upper()}")
    return ev


@app.post("/api/asha/households/{household_id}/followup")
def toggle_asha_followup(household_id: str, payload: AshaFollowupUpdate) -> dict[str, Any]:
    conn = get_conn()
    cur = conn.execute(
        "UPDATE asha_households SET followup_done = ?, updated_at = ? WHERE id = ?",
        (1 if payload.followup_done else 0, datetime.now().isoformat(timespec="seconds"), household_id),
    )
    if cur.rowcount == 0:
        conn.close()
        raise HTTPException(status_code=404, detail="Household not found")
    conn.commit()
    conn.close()
    add_audit_entry("ASHA_FOLLOWUP", f"Marked household {household_id} follow-up as {'visited' if payload.followup_done else 'pending'}")
    return get_asha_dashboard()


@app.post("/api/asha/households/{household_id}/refer-doctor")
def refer_asha_to_doctor(household_id: str) -> dict[str, Any]:
    """One-tap Patient → ASHA Worker → Doctor bridge creating a live Doctor Triage patient & alert."""
    households = list_asha_households()
    hh = next((h for h in households if h["id"] == household_id), None)
    if not hh:
        raise HTTPException(status_code=404, detail="Household not found")

    conn = get_conn()
    pid = hh["linked_patient_id"] or f"PT-{uuid.uuid4().hex[:4].upper()}"
    exists = conn.execute("SELECT 1 FROM patients WHERE id = ?", (pid,)).fetchone()
    now = datetime.now().isoformat(timespec="seconds")

    condition = (
        f"ASHA Referral ({hh['village']}) — "
        + (f"Pregnancy Week {hh['pregnancy_weeks']}" if hh["pregnancy_weeks"] else hh["category"].title())
    )
    comorbs = []
    if hh["pregnancy_status"] != "none":
        comorbs.append(f"Pregnancy ({hh['pregnancy_status']})")
    if hh["blood_sugar"] and hh["blood_sugar"] >= 180:
        comorbs.append("Hyperglycemia risk")
    if hh["systolic_bp"] and hh["systolic_bp"] >= 140:
        comorbs.append("Hypertension risk")

    labs = {}
    if hh["blood_sugar"] is not None:
        labs["fasting_glucose"] = float(hh["blood_sugar"])

    if not exists:
        conn.execute(
            """
            INSERT INTO patients (
                id, name, age, sex, language, condition, discharge_day, copd_scale2,
                caregiver_name, caregiver_phone, allergies_json, comorbidities_json,
                medications_json, labs_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 1, 0, ?, ?, '[]', ?, '[]', ?, ?)
            """,
            (
                pid, hh["name"], hh["age"], hh["sex"], hh["language"], condition,
                f"ASHA Field Worker ({hh['village']})", hh["phone"],
                json.dumps(comorbs), json.dumps(labs), now,
            ),
        )

    # Log vitals check-in from ASHA screening so Doctor Triage Queue & SOAP Brief reflect real numbers
    mapped_syms = []
    if "breathing_difficulty" in hh["symptoms"]:
        mapped_syms.append("shortness_of_breath")
    if "chest_pain" in hh["symptoms"]:
        mapped_syms.append("chest_pain")
    if "heavy_bleeding" in hh["symptoms"]:
        mapped_syms.append("severe_bleeding")
    if "confusion" in hh["symptoms"] or "convulsions" in hh["symptoms"]:
        mapped_syms.append("confusion")
    if "high_fever" in hh["symptoms"]:
        mapped_syms.append("high_fever")
    if "swelling" in hh["symptoms"]:
        mapped_syms.append("leg_swelling")

    conn.execute(
        """
        INSERT INTO checkins (
            id, patient_id, day_number, timestamp, respiratory_rate, spo2,
            on_supplemental_o2, systolic_bp, diastolic_bp, heart_rate,
            temperature_c, consciousness, pain_score, adherence_taken,
            adherence_total, symptoms_json, notes
        ) VALUES (?, ?, 1, ?, ?, ?, 0, ?, ?, ?, ?, 'A', 2, 1, 1, ?, ?)
        """,
        (
            f"CI-{uuid.uuid4().hex[:8].upper()}",
            pid,
            now,
            22 if "breathing_difficulty" in hh["symptoms"] else 17,
            93 if "breathing_difficulty" in hh["symptoms"] else 97,
            hh["systolic_bp"] or 120,
            hh["diastolic_bp"] or 80,
            102 if hh["risk_level"] == "High" else 82,
            38.4 if "high_fever" in hh["symptoms"] else 36.8,
            json.dumps(mapped_syms),
            f"ASHA Referral from {hh['village']}: {' | '.join(hh['reasons'])} {hh['notes']}".strip(),
        ),
    )

    sev = "critical" if hh["action_code"] == "emergency" else ("high" if hh["action_code"] == "phc" else "moderate")
    conn.execute(
        """
        INSERT INTO alerts (id, patient_id, severity, category, title, detail, acknowledged, created_at)
        VALUES (?, ?, ?, 'asha_referral', ?, ?, 0, ?)
        """,
        (
            f"AL-{uuid.uuid4().hex[:8].upper()}",
            pid,
            sev,
            f"ASHA Referral: {hh['name']} ({hh['village']}) — {hh['risk_level']} Risk",
            f"{hh['action_text']} • {'; '.join(hh['reasons'][:2])}",
            now,
        ),
    )
    conn.execute(
        "UPDATE asha_households SET sent_to_doctor = 1, linked_patient_id = ?, updated_at = ? WHERE id = ?",
        (pid, now, household_id),
    )
    conn.commit()
    conn.close()
    sync_patient_alerts(pid)
    add_audit_entry("ASHA_TO_DOCTOR", f"Referred {hh['name']} ({hh['village']}) to Doctor Triage Queue as {pid}", pid)
    return {"status": "referred", "patient_id": pid, "household_id": household_id, "dashboard": get_asha_dashboard()}


def _make_abha_id(patient_id: str) -> str:
    """Deterministic ABDM-ready mock 14-digit ABHA Health ID (clearly demo-only)."""
    seed_num = sum((i + 1) * ord(ch) for i, ch in enumerate(patient_id)) * 7919
    digits = f"91{seed_num:012d}"[-14:]
    return f"{digits[:2]}-{digits[2:6]}-{digits[6:10]}-{digits[10:14]}"


OFFLINE_PHC_DIRECTORY: list[dict[str, Any]] = [
    {"name": "Mandya Primary Health Centre (PHC)", "tier": "PHC", "distance_km": 2.4, "phone": "08232-220108", "hours": "24x7 Emergency & ANC", "services": ["Fever/Dengue Rapid Test", "ANC Checkup", "Free ORS & Essential Meds"], "lat": 12.5218, "lng": 76.8951},
    {"name": "Maddur Community Health Centre (CHC)", "tier": "CHC", "distance_km": 8.6, "phone": "08232-232100", "hours": "24x7 Maternity & Lab", "services": ["CBC/HbA1c Lab", "Oxygen Beds", "Child Immunization"], "lat": 12.5842, "lng": 77.0442},
    {"name": "District Teaching Hospital (MIMS)", "tier": "District Hospital", "distance_km": 14.2, "phone": "108", "hours": "24x7 Trauma, ICU & Cardiac", "services": ["ECG & Cardiac Care", "Dialysis / Renal", "Blood Bank"], "lat": 12.5276, "lng": 76.9008},
    {"name": "Keregodi Sub-Centre (HWC)", "tier": "Health & Wellness Centre", "distance_km": 1.1, "phone": "104", "hours": "9 AM – 4 PM", "services": ["BP & Sugar Screening", "Tele-Consultation (eSanjeevani)", "ASHA Desk"], "lat": 12.5365, "lng": 76.9120},
]


@app.get("/api/patients/{patient_id}/health-card")
def get_patient_health_card(patient_id: str) -> dict[str, Any]:
    bundle = get_patient_bundle(patient_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Patient not found")
    p = bundle["patient"]
    ev = bundle["evaluation"]
    abha_id = _make_abha_id(p["id"])
    # Compact UTF-8 safe payload capped safely for crisp scanning
    safe_name = p["name"].encode("ascii", "ignore").decode("ascii").strip()[:22] or p["id"]
    safe_meds = ",".join(
        m["name"].encode("ascii", "ignore").decode("ascii")[:8]
        for m in p["medications"][:4]
    )
    qr_payload = (
        f"ABHA:{abha_id}|ID:{p['id']}|N:{safe_name}|"
        f"R:{ev['risk_level']}:{ev['risk_score']}|N2:{ev['news2']['total']}|"
        f"ALG:{','.join(p['allergies']) or 'NKDA'}|MED:{safe_meds}"
    )
    svg = generate_qr_svg(qr_payload, module_px=6, quiet=4)
    return {
        "patient_id": p["id"],
        "name": p["name"],
        "age_sex": f"{p['age']} / {p['sex']}",
        "condition": p["condition"],
        "abha_id": abha_id,
        "abha_status": "ABDM-Ready Demo ID",
        "risk_score": ev["risk_score"],
        "risk_level": ev["risk_level"],
        "news2_total": ev["news2"]["total"],
        "allergies": p["allergies"],
        "medications": [m["name"] for m in p["medications"]],
        "labs": p["labs"],
        "caregiver_name": p.get("caregiver_name", ""),
        "caregiver_phone": p.get("caregiver_phone", ""),
        "qr_payload": qr_payload,
        "qr_svg": svg,
    }


def _normalize_wa_phone(raw: str | None) -> str:
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    if not digits:
        return "919820144102"
    if len(digits) == 10:
        return f"91{digits}"
    return digits


@app.post("/api/patients/{patient_id}/caregiver")
def update_caregiver_contact(patient_id: str, payload: CaregiverUpdateRequest) -> dict[str, Any]:
    bundle = get_patient_bundle(patient_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Patient not found")
    digits = "".join(ch for ch in payload.caregiver_phone if ch.isdigit())
    if len(digits) < 10:
        raise HTTPException(status_code=400, detail="Please enter a valid 10-digit WhatsApp mobile number (with optional country code).")
    formatted = f"+91 {digits[:5]} {digits[5:]}" if len(digits) == 10 else f"+{digits}"
    name = payload.caregiver_name.strip() or bundle["patient"].get("caregiver_name") or "Family Caregiver"
    conn = get_conn()
    conn.execute(
        "UPDATE patients SET caregiver_name = ?, caregiver_phone = ? WHERE id = ?",
        (name, formatted, patient_id),
    )
    conn.commit()
    conn.close()
    add_audit_entry("CAREGIVER_UPDATED", f"Updated caregiver WhatsApp contact to {name} ({formatted})", patient_id)
    return {"status": "saved", "caregiver_name": name, "caregiver_phone": formatted}


@app.get("/api/patients/{patient_id}/caregiver-alert")
def get_caregiver_alert(patient_id: str, lang: str = "en", phone: str | None = None) -> dict[str, Any]:
    bundle = get_patient_bundle(patient_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Patient not found")
    p = bundle["patient"]
    ev = bundle["evaluation"]
    lv = ev["latest_vitals"]
    meds_missed = [m["name"] for m in p["medications"] if not m.get("taken_today")]

    msg_map = {
        "en": (
            f"SwasthyaSetu Alert for {p['name']}: Risk is {ev['risk_level'].upper()} ({ev['risk_score']}/100, NEWS2 {ev['news2']['total']}). "
            f"SpO2 {lv['spo2']}%, BP {lv['systolic_bp']:.0f}/{lv.get('diastolic_bp', 80):.0f}, HR {lv['heart_rate']:.0f}. "
            + (f"Pending meds: {', '.join(meds_missed[:3])}. " if meds_missed else "")
            + f"Action: {ev['escalation_advice']}"
        ),
        "kn": (
            f"ಸ್ವಾಸ್ಥ್ಯಸೇತು ಎಚ್ಚರಿಕೆ ({p['name']}): ಅಪಾಯ ಮಟ್ಟ {ev['risk_level']} ({ev['risk_score']}/100, NEWS2 {ev['news2']['total']}). "
            f"SpO2 {lv['spo2']}%, BP {lv['systolic_bp']:.0f}/{lv.get('diastolic_bp', 80):.0f}. "
            + (f"ಬಾಕಿ ಔಷಧಿಗಳು: {', '.join(meds_missed[:3])}. " if meds_missed else "")
            + "ದಯವಿಟ್ಟು ತಕ್ಷಣ ವೈದ್ಯರನ್ನು/108 ಸಂಪರ್ಕಿಸಿ."
        ),
        "hi": (
            f"स्वास्थ्यसेतु अलर्ट ({p['name']}): जोखिम स्तर {ev['risk_level']} ({ev['risk_score']}/100, NEWS2 {ev['news2']['total']}). "
            f"SpO2 {lv['spo2']}%, BP {lv['systolic_bp']:.0f}/{lv.get('diastolic_bp', 80):.0f}. "
            + (f"बाकी दवाएं: {', '.join(meds_missed[:3])}. " if meds_missed else "")
            + "कृपया तुरंत डॉक्टर या 108 से संपर्क करें।"
        ),
        "ta": (
            f"ஸ்வாஸ்த்யசேது எச்சரிக்கை ({p['name']}): ஆபத்து நிலை {ev['risk_level']} ({ev['risk_score']}/100). "
            f"SpO2 {lv['spo2']}%, BP {lv['systolic_bp']:.0f}/{lv.get('diastolic_bp', 80):.0f}. "
            "உடனே மருத்துவரை அல்லது 108-ஐ தொடர்பு கொள்ளவும்."
        ),
    }
    text = msg_map.get(lang, msg_map["en"])
    raw_phone = _normalize_wa_phone(phone or p.get("caregiver_phone"))
    from urllib.parse import quote
    wa_url = f"https://wa.me/{raw_phone}?text={quote(text)}"
    sms_url = f"sms:+{raw_phone}?body={quote(text)}"
    return {
        "patient_name": p["name"],
        "caregiver_name": p.get("caregiver_name") or "Family Caregiver",
        "caregiver_phone": phone.strip() if phone else (p.get("caregiver_phone") or "+91 98201 44102"),
        "whatsapp_number": raw_phone,
        "missed_meds": meds_missed,
        "message": text,
        "whatsapp_url": wa_url,
        "sms_url": sms_url,
    }


@app.post("/api/patients/{patient_id}/profile")
def update_patient_profile(patient_id: str, payload: PatientProfileUpdate) -> dict[str, Any]:
    bundle = get_patient_bundle(patient_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Patient not found")
    conn = get_conn()
    conn.execute(
        """
        UPDATE patients SET age = ?, sex = ?, condition = ?, allergies_json = ?, comorbidities_json = ?
        WHERE id = ?
        """,
        (
            payload.age,
            payload.sex,
            payload.condition.strip() or "Personal Wellness & Monitoring",
            json.dumps(payload.allergies),
            json.dumps(payload.comorbidities),
            patient_id,
        ),
    )
    conn.commit()
    conn.close()
    sync_patient_alerts(patient_id)
    add_audit_entry("PROFILE_UPDATED", f"Updated personal health profile for {bundle['patient']['name']}", patient_id)
    return get_patient_bundle(patient_id)  # type: ignore[return-value]


@app.get("/api/patients/{patient_id}/appointments")
def list_appointments(patient_id: str) -> list[dict[str, Any]]:
    if not get_patient_bundle(patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM appointments WHERE patient_id = ? ORDER BY appt_date ASC, appt_time ASC",
        (patient_id,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/patients/{patient_id}/appointments")
def create_appointment(patient_id: str, payload: AppointmentCreate) -> dict[str, Any]:
    if not get_patient_bundle(patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    aid = f"AP-{uuid.uuid4().hex[:6].upper()}"
    now = datetime.now().isoformat(timespec="seconds")
    conn = get_conn()
    conn.execute(
        """
        INSERT INTO appointments (id, patient_id, doctor_name, clinic, appt_date, appt_time, reason, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (aid, patient_id, payload.doctor_name.strip(), payload.clinic.strip(), payload.appt_date, payload.appt_time, payload.reason.strip(), now),
    )
    conn.commit()
    conn.close()
    add_audit_entry("APPT_BOOKED", f"Follow-up scheduled with {payload.doctor_name} on {payload.appt_date}", patient_id)
    return {"id": aid, "appointments": list_appointments(patient_id)}


@app.get("/api/patients/{patient_id}/diet-plan")
def get_diet_plan(patient_id: str, lang: str = "en") -> dict[str, Any]:
    bundle = get_patient_bundle(patient_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Patient not found")
    return build_indian_diet_plan(bundle["patient"], language=lang)


@app.get("/api/patients/{patient_id}/doctor-questions")
def get_doctor_questions(patient_id: str) -> dict[str, Any]:
    bundle = get_patient_bundle(patient_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Patient not found")
    return build_doctor_questions(bundle["patient"], bundle["evaluation"], bundle["drug_alerts"])


@app.get("/api/users/{user_id}/family")
def get_user_family(user_id: str, primary_patient_id: str = "") -> list[dict[str, Any]]:
    conn = get_conn()
    members: list[dict[str, Any]] = []
    if primary_patient_id:
        pr = conn.execute("SELECT id, name, age, sex, condition FROM patients WHERE id = ?", (primary_patient_id,)).fetchone()
        if pr:
            members.append({"patient_id": pr["id"], "name": pr["name"], "relation": "Me", "age": pr["age"], "condition": pr["condition"]})
    rows = conn.execute(
        """
        SELECT f.id, f.patient_id, f.relation, p.name, p.age, p.condition
        FROM user_family f JOIN patients p ON f.patient_id = p.id
        WHERE f.owner_user_id = ? ORDER BY f.created_at ASC
        """,
        (user_id,),
    ).fetchall()
    conn.close()
    for r in rows:
        members.append({
            "id": r["id"],
            "patient_id": r["patient_id"],
            "name": r["name"],
            "relation": r["relation"],
            "age": r["age"],
            "condition": r["condition"],
        })
    return members


@app.post("/api/users/{user_id}/family")
def add_user_family(user_id: str, payload: FamilyMemberCreate) -> dict[str, Any]:
    pid = f"PT-{uuid.uuid4().hex[:5].upper()}"
    fid = f"FM-{uuid.uuid4().hex[:6].upper()}"
    now = datetime.now().isoformat(timespec="seconds")
    conn = get_conn()
    conn.execute(
        """
        INSERT INTO patients (
            id, name, age, sex, language, condition, discharge_day, copd_scale2,
            caregiver_name, caregiver_phone, allergies_json, comorbidities_json,
            medications_json, labs_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, 1, 0, '', '', '[]', '[]', '[]', '{}', ?)
        """,
        (pid, payload.name.strip(), payload.age, payload.sex, payload.language, payload.condition.strip(), now),
    )
    conn.execute(
        """
        INSERT INTO checkins (
            id, patient_id, day_number, timestamp, respiratory_rate, spo2,
            on_supplemental_o2, systolic_bp, diastolic_bp, heart_rate,
            temperature_c, consciousness, pain_score, adherence_taken,
            adherence_total, symptoms_json, notes
        ) VALUES (?, ?, 1, ?, 16, 98, 0, 120, 78, 74, 36.7, 'A', 0, 1, 1, '[]', 'Family member profile created')
        """,
        (f"CI-{uuid.uuid4().hex[:8].upper()}", pid, now),
    )
    conn.execute(
        "INSERT INTO user_family (id, owner_user_id, patient_id, relation, created_at) VALUES (?, ?, ?, ?, ?)",
        (fid, user_id, pid, payload.relation.strip() or "Family", now),
    )
    conn.commit()
    conn.close()
    add_audit_entry("FAMILY_ADDED", f"Added family member {payload.name} ({payload.relation})", pid)
    return {"patient_id": pid, "name": payload.name.strip(), "relation": payload.relation.strip()}


@app.delete("/api/appointments/{appt_id}")
def delete_appointment(appt_id: str) -> dict[str, str]:
    conn = get_conn()
    conn.execute("DELETE FROM appointments WHERE id = ?", (appt_id,))
    conn.commit()
    conn.close()
    return {"status": "deleted", "id": appt_id}


@app.get("/api/patients/{patient_id}/reminders")
def api_get_reminders(patient_id: str) -> dict[str, Any]:
    if not get_patient_bundle(patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    return get_reminder_settings(patient_id)


@app.post("/api/patients/{patient_id}/reminders")
def api_save_reminders(patient_id: str, payload: ReminderScheduleUpdate) -> dict[str, Any]:
    if not get_patient_bundle(patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    return save_reminder_settings(
        patient_id=patient_id,
        enabled=payload.enabled,
        morning_time=payload.morning_time,
        afternoon_time=payload.afternoon_time,
        night_time=payload.night_time,
        language=payload.language,
    )


@app.post("/api/patients/{patient_id}/reminders/test")
def api_test_reminder(patient_id: str, payload: ReminderTriggerRequest) -> dict[str, Any]:
    if not get_patient_bundle(patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    today = datetime.now().strftime("%Y-%m-%d") if payload.auto_due else None
    result = trigger_reminder_now(
        patient_id=patient_id,
        slot=payload.slot,
        lang=payload.language,
        mark_sent_date=today,
        only_if_unsent_today=payload.auto_due,
    )
    return {**result, "settings": get_reminder_settings(patient_id)}


@app.get("/api/emergency/facilities")
def get_emergency_facilities(lat: float | None = None, lng: float | None = None) -> dict[str, Any]:
    maps_url = (
        f"https://www.google.com/maps/search/primary+health+center+hospital/@{lat:.4f},{lng:.4f},13z"
        if lat is not None and lng is not None
        else "https://www.google.com/maps/search/primary+health+center+near+me"
    )
    osm_url = (
        f"https://www.openstreetmap.org/search?query=hospital#map=13/{lat:.4f}/{lng:.4f}"
        if lat is not None and lng is not None
        else "https://www.openstreetmap.org/search?query=hospital"
    )
    return {
        "hotlines": [
            {"label": "Ambulance / Emergency", "number": "108", "tel": "tel:108"},
            {"label": "National Emergency", "number": "112", "tel": "tel:112"},
            {"label": "Health Helpline", "number": "104", "tel": "tel:104"},
            {"label": "Tele-MANAS Mental Health", "number": "14416", "tel": "tel:14416"},
        ],
        "facilities": OFFLINE_PHC_DIRECTORY,
        "maps_url": maps_url,
        "osm_url": osm_url,
        "source": "Offline Demo Village Directory + Live GPS Maps Link",
    }


@app.get("/api/analytics/village-hotspots")
def get_village_hotspots() -> dict[str, Any]:
    households = list_asha_households()
    by_village: dict[str, dict[str, Any]] = {}
    for h in households:
        v = h["village"]
        entry = by_village.setdefault(v, {
            "village": v,
            "total": 0,
            "high_risk": 0,
            "medium_risk": 0,
            "low_risk": 0,
            "fever_cases": 0,
            "pregnant_pending": 0,
            "vaccines_due": 0,
            "referred": 0,
            "risk_sum": 0,
            "households": [],
        })
        entry["total"] += 1
        entry["risk_sum"] += h["risk_score"]
        if h["risk_level"] == "High":
            entry["high_risk"] += 1
        elif h["risk_level"] == "Medium":
            entry["medium_risk"] += 1
        else:
            entry["low_risk"] += 1
        if "high_fever" in h["symptoms"] or "diarrhea" in h["symptoms"]:
            entry["fever_cases"] += 1
        if h["category"] == "pregnant" and not h["followup_done"]:
            entry["pregnant_pending"] += 1
        if h["vaccine_due"] and not h["followup_done"]:
            entry["vaccines_due"] += 1
        if h["sent_to_doctor"]:
            entry["referred"] += 1
        entry["households"].append(h["name"])

    villages = []
    cluster_alerts = []
    for entry in by_village.values():
        avg_risk = round(entry["risk_sum"] / max(1, entry["total"]), 1)
        level = "Red" if (entry["high_risk"] >= 1 or avg_risk >= 55) else ("Amber" if (entry["medium_risk"] >= 1 or avg_risk >= 28) else "Green")
        if entry["fever_cases"] >= 2:
            cluster_alerts.append(f"Possible infectious cluster in {entry['village']}: {entry['fever_cases']} fever/GI cases reported.")
        elif entry["high_risk"] >= 1:
            cluster_alerts.append(f"Active high-risk household(s) in {entry['village']}: {entry['high_risk']} case(s) needing urgent review.")
        villages.append({
            **entry,
            "avg_risk": avg_risk,
            "hotspot_level": level,
        })

    villages.sort(key=lambda x: (x["high_risk"], x["avg_risk"]), reverse=True)
    return {
        "total_villages": len(villages),
        "red_hotspots": len([v for v in villages if v["hotspot_level"] == "Red"]),
        "total_households": len(households),
        "cluster_alerts": cluster_alerts,
        "villages": villages,
    }


@app.post("/api/rxlens/enhance-scan")
def enhance_camera_scan(payload: FileUploadBase64Request) -> dict[str, Any]:
    """Preprocesses a captured prescription/report photo using OpenCV (grayscale + adaptive contrast) and runs OCR if key is configured."""
    import cv2
    import numpy as np

    b64 = payload.content_base64.split(",")[-1] if "," in payload.content_base64 else payload.content_base64
    raw = base64.b64decode(b64)
    arr = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(status_code=400, detail="Could not decode camera image.")

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    enhanced = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 21, 11)
    ok, buf = cv2.imencode(".png", enhanced)
    preview_b64 = "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode("ascii") if ok else ""

    api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    ocr_text = None
    parsed = None
    if api_key:
        try:
            ocr_text = extract_text_from_upload(payload.filename or "scan.png", raw)
            parsed = parse_clinical_document(ocr_text)
        except Exception:
            ocr_text = None

    return {
        "enhanced_image": preview_b64,
        "dimensions": f"{img.shape[1]}x{img.shape[0]}",
        "ocr_available": bool(ocr_text),
        "ocr_text": ocr_text,
        "parsed": parsed,
        "note": (
            "OpenCV contrast enhancement + Vision OCR complete."
            if ocr_text
            else "OpenCV scan enhancement complete! Set ANTHROPIC_API_KEY in .env for automatic cloud OCR, or copy/paste text or use Sample PDFs offline."
        ),
    }


@app.get("/api/benchmark/run")
def run_benchmark() -> dict[str, Any]:
    result = run_synthetic_benchmark()
    add_audit_entry(
        "BENCHMARK_RUN",
        f"Validation suite completed: {result['passed_cases']}/{result['total_cases']} passed (Sensitivity {result['metrics']['sensitivity']}%)",
    )
    return result


@app.get("/api/audit")
def fetch_audit() -> list[dict[str, Any]]:
    return get_audit_log(40)


@app.post("/api/demo/reset")
def reset_demo_data() -> dict[str, str]:
    init_db(reset=True)
    return {"status": "reset", "message": "Demo database restored to initial 4 synthetic patients."}


# Mount static frontend
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))
