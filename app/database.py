from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app.clinical_engine import evaluate_patient_risk, score_asha_screening
from app.drug_safety import check_medication_safety


DB_PATH = Path("data/dischargeguard.db")


def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(reset: bool = False) -> None:
    conn = get_conn()
    cur = conn.cursor()

    if reset:
        cur.executescript(
            """
            DROP TABLE IF EXISTS asha_kit_items;
            DROP TABLE IF EXISTS user_family;
            DROP TABLE IF EXISTS appointments;
            DROP TABLE IF EXISTS reminder_logs;
            DROP TABLE IF EXISTS reminder_settings;
            DROP TABLE IF EXISTS users;
            DROP TABLE IF EXISTS asha_households;
            DROP TABLE IF EXISTS triage_sessions;
            DROP TABLE IF EXISTS lab_history;
            DROP TABLE IF EXISTS alerts;
            DROP TABLE IF EXISTS checkins;
            DROP TABLE IF EXISTS audit_log;
            DROP TABLE IF EXISTS patients;
            """
        )

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS patients (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            age INTEGER NOT NULL,
            sex TEXT NOT NULL,
            language TEXT NOT NULL DEFAULT 'en',
            condition TEXT NOT NULL,
            discharge_day INTEGER NOT NULL DEFAULT 1,
            copd_scale2 INTEGER NOT NULL DEFAULT 0,
            caregiver_name TEXT DEFAULT '',
            caregiver_phone TEXT DEFAULT '',
            allergies_json TEXT DEFAULT '[]',
            comorbidities_json TEXT DEFAULT '[]',
            medications_json TEXT DEFAULT '[]',
            labs_json TEXT DEFAULT '{}',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS checkins (
            id TEXT PRIMARY KEY,
            patient_id TEXT NOT NULL,
            day_number INTEGER NOT NULL,
            timestamp TEXT NOT NULL,
            respiratory_rate REAL NOT NULL,
            spo2 REAL NOT NULL,
            on_supplemental_o2 INTEGER NOT NULL DEFAULT 0,
            systolic_bp REAL NOT NULL,
            diastolic_bp REAL NOT NULL DEFAULT 80,
            heart_rate REAL NOT NULL,
            temperature_c REAL NOT NULL,
            consciousness TEXT NOT NULL DEFAULT 'A',
            pain_score INTEGER NOT NULL DEFAULT 0,
            adherence_taken INTEGER NOT NULL DEFAULT 1,
            adherence_total INTEGER NOT NULL DEFAULT 1,
            symptoms_json TEXT DEFAULT '[]',
            notes TEXT DEFAULT '',
            FOREIGN KEY (patient_id) REFERENCES patients(id)
        );

        CREATE TABLE IF NOT EXISTS alerts (
            id TEXT PRIMARY KEY,
            patient_id TEXT NOT NULL,
            severity TEXT NOT NULL,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            detail TEXT NOT NULL,
            acknowledged INTEGER NOT NULL DEFAULT 0,
            acknowledged_by TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (patient_id) REFERENCES patients(id)
        );

        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            event_type TEXT NOT NULL,
            patient_id TEXT,
            summary TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS lab_history (
            id TEXT PRIMARY KEY,
            patient_id TEXT NOT NULL,
            recorded_date TEXT NOT NULL,
            label TEXT NOT NULL,
            labs_json TEXT NOT NULL,
            FOREIGN KEY (patient_id) REFERENCES patients(id)
        );

        CREATE TABLE IF NOT EXISTS triage_sessions (
            id TEXT PRIMARY KEY,
            patient_id TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            chief_symptom TEXT NOT NULL,
            duration_days INTEGER NOT NULL,
            severity TEXT NOT NULL,
            risk_score INTEGER NOT NULL,
            risk_level TEXT NOT NULL,
            care_tier TEXT NOT NULL,
            tier_code TEXT NOT NULL,
            language TEXT NOT NULL DEFAULT 'en',
            result_json TEXT NOT NULL,
            FOREIGN KEY (patient_id) REFERENCES patients(id)
        );

        CREATE TABLE IF NOT EXISTS asha_households (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            age INTEGER NOT NULL,
            sex TEXT NOT NULL,
            village TEXT NOT NULL,
            phone TEXT DEFAULT '',
            category TEXT NOT NULL DEFAULT 'general',
            language TEXT NOT NULL DEFAULT 'kn',
            due_note TEXT DEFAULT '',
            pregnancy_weeks INTEGER,
            vaccine_due TEXT DEFAULT '',
            pregnancy_status TEXT NOT NULL DEFAULT 'none',
            systolic_bp REAL,
            diastolic_bp REAL,
            blood_sugar REAL,
            symptoms_json TEXT DEFAULT '[]',
            risk_score INTEGER NOT NULL DEFAULT 0,
            risk_level TEXT NOT NULL DEFAULT 'Low',
            action_code TEXT NOT NULL DEFAULT 'home',
            action_text TEXT NOT NULL DEFAULT '',
            reasons_json TEXT DEFAULT '[]',
            priority_rank INTEGER NOT NULL DEFAULT 0,
            followup_done INTEGER NOT NULL DEFAULT 0,
            sent_to_doctor INTEGER NOT NULL DEFAULT 0,
            linked_patient_id TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            salt TEXT NOT NULL,
            role TEXT NOT NULL,
            language TEXT NOT NULL DEFAULT 'en',
            patient_id TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS appointments (
            id TEXT PRIMARY KEY,
            patient_id TEXT NOT NULL,
            doctor_name TEXT NOT NULL,
            clinic TEXT DEFAULT 'PHC / Tele-Consult',
            appt_date TEXT NOT NULL,
            appt_time TEXT DEFAULT '10:00',
            reason TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (patient_id) REFERENCES patients(id)
        );

        CREATE TABLE IF NOT EXISTS user_family (
            id TEXT PRIMARY KEY,
            owner_user_id TEXT NOT NULL,
            patient_id TEXT NOT NULL,
            relation TEXT NOT NULL DEFAULT 'Family',
            created_at TEXT NOT NULL,
            FOREIGN KEY (patient_id) REFERENCES patients(id)
        );

        CREATE TABLE IF NOT EXISTS reminder_settings (
            patient_id TEXT PRIMARY KEY,
            enabled INTEGER NOT NULL DEFAULT 1,
            morning_time TEXT NOT NULL DEFAULT '08:00',
            afternoon_time TEXT NOT NULL DEFAULT '14:00',
            night_time TEXT NOT NULL DEFAULT '21:00',
            language TEXT NOT NULL DEFAULT 'en',
            last_sent_morning TEXT DEFAULT '',
            last_sent_afternoon TEXT DEFAULT '',
            last_sent_night TEXT DEFAULT '',
            updated_at TEXT NOT NULL,
            FOREIGN KEY (patient_id) REFERENCES patients(id)
        );

        CREATE TABLE IF NOT EXISTS reminder_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id TEXT NOT NULL,
            slot TEXT NOT NULL,
            channel TEXT NOT NULL,
            status TEXT NOT NULL,
            recipient TEXT DEFAULT '',
            message TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (patient_id) REFERENCES patients(id)
        );

        CREATE TABLE IF NOT EXISTS asha_kit_items (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            unit TEXT NOT NULL,
            qty INTEGER NOT NULL DEFAULT 0,
            min_threshold INTEGER NOT NULL DEFAULT 5,
            updated_at TEXT NOT NULL
        );
        """
    )
    conn.commit()

    count = cur.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
    if count == 0:
        _seed_patients(conn)
    else:
        lh_count = cur.execute("SELECT COUNT(*) FROM lab_history").fetchone()[0]
        if lh_count == 0:
            _seed_lab_history(conn)
    asha_count = cur.execute("SELECT COUNT(*) FROM asha_households").fetchone()[0]
    if asha_count == 0:
        _seed_asha_households(conn)
    kit_count = cur.execute("SELECT COUNT(*) FROM asha_kit_items").fetchone()[0]
    if kit_count == 0:
        _seed_asha_kit(conn)
    user_count = cur.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if user_count == 0:
        _seed_users(conn)
    else:
        # Auto-migrate existing DBs to include users.patient_id and link demo patient account
        cols = [r[1] for r in cur.execute("PRAGMA table_info(users)").fetchall()]
        if "patient_id" not in cols:
            cur.execute("ALTER TABLE users ADD COLUMN patient_id TEXT DEFAULT ''")
        cur.execute(
            "UPDATE users SET patient_id = 'PT-101' WHERE email = 'patient@swasthyasetu.in' AND (patient_id IS NULL OR patient_id = '')"
        )
        conn.commit()
    conn.close()


def _hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
    return digest.hex(), salt.hex()


def verify_password(password: str, stored_hash: str, salt_hex: str) -> bool:
    check, _ = _hash_password(password, salt_hex)
    return hmac.compare_digest(check, stored_hash)


def _seed_users(conn: sqlite3.Connection) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    demo_users = [
        ("USR-DOC", "Dr. Ananya Sharma", "doctor@swasthyasetu.in", "demo123", "doctor", "en", ""),
        ("USR-ASHA", "Kavitha Gowda (ASHA)", "asha@swasthyasetu.in", "demo123", "asha", "kn", ""),
        ("USR-PAT", "Ramesh Kulkarni", "patient@swasthyasetu.in", "demo123", "patient", "hi", "PT-101"),
    ]
    for uid, name, email, pwd, role, lang, pid in demo_users:
        pw_hash, salt = _hash_password(pwd)
        conn.execute(
            "INSERT OR IGNORE INTO users (id, name, email, password_hash, salt, role, language, patient_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (uid, name, email.lower(), pw_hash, salt, role, lang, pid, now),
        )
    conn.commit()


def create_user_account(name: str, email: str, password: str, role: str, language: str = "en") -> dict[str, Any]:
    conn = get_conn()
    clean_email = email.strip().lower()
    existing = conn.execute("SELECT 1 FROM users WHERE email = ?", (clean_email,)).fetchone()
    if existing:
        conn.close()
        raise ValueError("An account with this email already exists.")
    uid = f"USR-{uuid.uuid4().hex[:6].upper()}"
    pw_hash, salt = _hash_password(password)
    now = datetime.now().isoformat(timespec="seconds")
    clean_name = name.strip()
    linked_pid = ""

    # Each new Patient account gets their OWN private personal health record (never another patient's!)
    if role == "patient":
        linked_pid = f"PT-{uuid.uuid4().hex[:5].upper()}"
        conn.execute(
            """
            INSERT INTO patients (
                id, name, age, sex, language, condition, discharge_day, copd_scale2,
                caregiver_name, caregiver_phone, allergies_json, comorbidities_json,
                medications_json, labs_json, created_at
            ) VALUES (?, ?, 30, 'Other', ?, 'Personal Wellness & Home Monitoring', 1, 0, '', '', '[]', '[]', '[]', '{}', ?)
            """,
            (linked_pid, clean_name, language, now),
        )
        conn.execute(
            """
            INSERT INTO checkins (
                id, patient_id, day_number, timestamp, respiratory_rate, spo2,
                on_supplemental_o2, systolic_bp, diastolic_bp, heart_rate,
                temperature_c, consciousness, pain_score, adherence_taken,
                adherence_total, symptoms_json, notes
            ) VALUES (?, ?, 1, ?, 16, 98, 0, 120, 78, 74, 36.7, 'A', 0, 1, 1, '[]', 'Welcome! Your private health profile was created.')
            """,
            (f"CI-{uuid.uuid4().hex[:8].upper()}", linked_pid, now),
        )

    conn.execute(
        "INSERT INTO users (id, name, email, password_hash, salt, role, language, patient_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (uid, clean_name, clean_email, pw_hash, salt, role, language, linked_pid, now),
    )
    conn.commit()
    conn.close()
    return {
        "id": uid,
        "name": clean_name,
        "email": clean_email,
        "role": role,
        "language": language,
        "patient_id": linked_pid,
        "is_guest": False,
    }


def authenticate_user(email: str, password: str, role: str | None = None) -> dict[str, Any] | None:
    conn = get_conn()
    row = conn.execute("SELECT * FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()
    if not row:
        conn.close()
        return None
    if not verify_password(password, row["password_hash"], row["salt"]):
        conn.close()
        return None
    linked_pid = row["patient_id"] if "patient_id" in row.keys() else ""
    if not linked_pid and row["email"] == "patient@swasthyasetu.in":
        linked_pid = "PT-101"
    # If an older patient account wasn't linked yet, auto-create their private record now
    target_role = role or row["role"]
    if target_role == "patient" and not linked_pid:
        linked_pid = f"PT-{uuid.uuid4().hex[:5].upper()}"
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            """
            INSERT INTO patients (
                id, name, age, sex, language, condition, discharge_day, copd_scale2,
                caregiver_name, caregiver_phone, allergies_json, comorbidities_json,
                medications_json, labs_json, created_at
            ) VALUES (?, ?, 30, 'Other', ?, 'Personal Wellness & Home Monitoring', 1, 0, '', '', '[]', '[]', '[]', '{}', ?)
            """,
            (linked_pid, row["name"], row["language"], now),
        )
        conn.execute(
            """
            INSERT INTO checkins (
                id, patient_id, day_number, timestamp, respiratory_rate, spo2,
                on_supplemental_o2, systolic_bp, diastolic_bp, heart_rate,
                temperature_c, consciousness, pain_score, adherence_taken,
                adherence_total, symptoms_json, notes
            ) VALUES (?, ?, 1, ?, 16, 98, 0, 120, 78, 74, 36.7, 'A', 0, 1, 1, '[]', 'Welcome! Your private health profile was created.')
            """,
            (f"CI-{uuid.uuid4().hex[:8].upper()}", linked_pid, now),
        )
        conn.execute("UPDATE users SET patient_id = ? WHERE id = ?", (linked_pid, row["id"]))
        conn.commit()
    conn.close()
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "role": target_role,
        "account_role": row["role"],
        "language": row["language"],
        "patient_id": linked_pid,
        "is_guest": False,
    }


def _log_event(conn: sqlite3.Connection, event_type: str, summary: str, patient_id: str | None = None) -> None:
    conn.execute(
        "INSERT INTO audit_log (timestamp, event_type, patient_id, summary) VALUES (?, ?, ?, ?)",
        (datetime.now().isoformat(timespec="seconds"), event_type, patient_id, summary),
    )


def _seed_patients(conn: sqlite3.Connection) -> None:
    now = datetime.now()
    seed = [
        {
            "id": "PT-101",
            "name": "Ramesh Kulkarni",
            "age": 68,
            "sex": "Male",
            "language": "hi",
            "condition": "Heart Failure & Atrial Fibrillation",
            "discharge_day": 5,
            "copd_scale2": False,
            "caregiver_name": "Sunita Kulkarni (Daughter)",
            "caregiver_phone": "+91 98201 44102",
            "allergies": [],
            "comorbidities": ["Heart Failure", "Atrial Fibrillation", "CKD Stage 3"],
            "medications": [
                {"name": "Warfarin", "dose": "5 mg", "frequency": "OD", "schedule": ["Night"], "purpose": "Blood thinner for AF", "taken_today": True},
                {"name": "Ramipril", "dose": "5 mg", "frequency": "OD", "schedule": ["Morning"], "purpose": "Heart & BP protection", "taken_today": True},
                {"name": "Spironolactone", "dose": "25 mg", "frequency": "OD", "schedule": ["Morning"], "purpose": "Fluid & heart protection", "taken_today": False},
                {"name": "Furosemide", "dose": "40 mg", "frequency": "OD", "schedule": ["Morning"], "purpose": "Removes excess fluid", "taken_today": True},
                {"name": "Ibuprofen", "dose": "400 mg", "frequency": "PRN", "schedule": ["As needed"], "purpose": "Self-started OTC knee pain", "taken_today": True},
            ],
            "labs": {"egfr": 48, "creatinine": 1.48, "potassium": 5.2, "sodium": 137, "inr": 3.1, "hemoglobin": 11.8},
            "checkins": [
                (1, 17, 97, 0, 128, 78, 76, 36.7, "A", 1, 4, 4, [], "Discharged comfortable on home oxygen-free monitoring."),
                (2, 18, 96, 0, 134, 80, 82, 36.8, "A", 2, 4, 4, [], "Slight knee pain, took OTC pain tablet."),
                (3, 20, 95, 0, 140, 84, 90, 36.9, "A", 3, 3, 4, ["fatigue"], "Mild ankle tightness by evening."),
                (4, 22, 93, 0, 146, 86, 102, 37.2, "A", 4, 2, 4, ["shortness_of_breath", "dizziness"], "Needed two pillows to sleep last night."),
                (5, 24, 92, 0, 152, 88, 114, 37.4, "A", 4, 2, 4, ["shortness_of_breath", "leg_swelling"], "Feeling breathless walking to bathroom."),
            ],
        },
        {
            "id": "PT-102",
            "name": "Meena Subramanian",
            "age": 61,
            "sex": "Female",
            "language": "ta",
            "condition": "Post-PCI Cardiac Stent & Type 2 Diabetes",
            "discharge_day": 4,
            "copd_scale2": False,
            "caregiver_name": "Karthik Subramanian (Son)",
            "caregiver_phone": "+91 94440 22319",
            "allergies": ["Penicillin"],
            "comorbidities": ["Coronary Artery Disease", "Type 2 Diabetes", "CKD Stage 4"],
            "medications": [
                {"name": "Clopidogrel", "dose": "75 mg", "frequency": "OD", "schedule": ["Morning"], "purpose": "Stent clot protection", "taken_today": True},
                {"name": "Aspirin", "dose": "75 mg", "frequency": "OD", "schedule": ["Morning"], "purpose": "Antiplatelet protection", "taken_today": True},
                {"name": "Omeprazole", "dose": "20 mg", "frequency": "OD", "schedule": ["Morning"], "purpose": "Stomach acid shield", "taken_today": True},
                {"name": "Atorvastatin", "dose": "80 mg", "frequency": "HS", "schedule": ["Night"], "purpose": "Cholesterol lowering", "taken_today": True},
                {"name": "Metformin", "dose": "1000 mg", "frequency": "BID", "schedule": ["Morning", "Night"], "purpose": "Blood sugar control", "taken_today": False},
            ],
            "labs": {"egfr": 28, "creatinine": 2.15, "potassium": 4.5, "hba1c": 8.6, "fasting_glucose": 168, "ldl": 112},
            "checkins": [
                (1, 16, 97, 0, 126, 76, 72, 36.7, "A", 1, 5, 5, [], "Recovering well after stent placement."),
                (2, 16, 97, 0, 130, 78, 74, 36.7, "A", 1, 5, 5, [], "Appetite improved; no bleeding at wrist site."),
                (3, 17, 96, 0, 134, 80, 78, 36.8, "A", 2, 4, 5, ["nausea"], "Mild nausea after morning metformin."),
                (4, 18, 96, 0, 138, 82, 82, 36.9, "A", 2, 4, 5, ["nausea", "fatigue"], "Feeling tired; skipped evening metformin dose."),
            ],
        },
        {
            "id": "PT-103",
            "name": "Aarav Deshmukh",
            "age": 54,
            "sex": "Male",
            "language": "en",
            "condition": "Community-Acquired Pneumonia Recovery",
            "discharge_day": 6,
            "copd_scale2": False,
            "caregiver_name": "Priya Deshmukh (Spouse)",
            "caregiver_phone": "+91 98112 77045",
            "allergies": [],
            "comorbidities": ["Hypertension"],
            "medications": [
                {"name": "Amoxicillin", "dose": "500 mg", "frequency": "TID", "schedule": ["Morning", "Afternoon", "Night"], "purpose": "Complete antibiotic course", "taken_today": True},
                {"name": "Paracetamol", "dose": "500 mg", "frequency": "PRN", "schedule": ["As needed"], "purpose": "Fever / body ache relief", "taken_today": True},
                {"name": "Amlodipine", "dose": "5 mg", "frequency": "OD", "schedule": ["Morning"], "purpose": "Blood pressure control", "taken_today": True},
            ],
            "labs": {"egfr": 86, "creatinine": 0.92, "potassium": 4.1, "hemoglobin": 13.6},
            "checkins": [
                (1, 19, 95, 0, 128, 80, 86, 37.3, "A", 2, 3, 3, ["fatigue"], "Home from ward, mild cough."),
                (3, 17, 96, 0, 124, 78, 78, 36.9, "A", 1, 3, 3, [], "Walking indoors comfortably."),
                (5, 16, 97, 0, 122, 76, 74, 36.7, "A", 0, 3, 3, [], "No fever, cough nearly gone."),
                (6, 15, 98, 0, 120, 76, 72, 36.6, "A", 0, 3, 3, [], "Feeling back to normal energy."),
            ],
        },
        {
            "id": "PT-104",
            "name": "Fatima Begum",
            "age": 72,
            "sex": "Female",
            "language": "hi",
            "condition": "COPD Exacerbation & Recovery",
            "discharge_day": 3,
            "copd_scale2": True,
            "caregiver_name": "Imran Khan (Son)",
            "caregiver_phone": "+91 97015 33981",
            "allergies": ["Aspirin"],
            "comorbidities": ["COPD", "Hypertension"],
            "medications": [
                {"name": "Telmisartan", "dose": "40 mg", "frequency": "OD", "schedule": ["Morning"], "purpose": "Blood pressure control", "taken_today": True},
                {"name": "Pantoprazole", "dose": "40 mg", "frequency": "OD", "schedule": ["Morning"], "purpose": "Stomach protection", "taken_today": True},
                {"name": "Paracetamol", "dose": "500 mg", "frequency": "PRN", "schedule": ["As needed"], "purpose": "Mild discomfort", "taken_today": False},
            ],
            "labs": {"egfr": 70, "creatinine": 1.02, "potassium": 4.3, "hemoglobin": 12.9},
            "checkins": [
                (1, 20, 91, 0, 134, 80, 88, 36.8, "A", 1, 3, 3, [], "Stable on COPD target saturation 88–92%."),
                (2, 19, 90, 0, 132, 78, 84, 36.7, "A", 1, 3, 3, [], "Comfortable at rest using inhalers."),
                (3, 19, 91, 0, 128, 78, 82, 36.7, "A", 1, 3, 3, [], "Completed short breathing exercises."),
            ],
        },
    ]

    for p in seed:
        conn.execute(
            """
            INSERT INTO patients (
                id, name, age, sex, language, condition, discharge_day, copd_scale2,
                caregiver_name, caregiver_phone, allergies_json, comorbidities_json,
                medications_json, labs_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                p["id"], p["name"], p["age"], p["sex"], p["language"], p["condition"],
                p["discharge_day"], 1 if p["copd_scale2"] else 0,
                p["caregiver_name"], p["caregiver_phone"],
                json.dumps(p["allergies"]), json.dumps(p["comorbidities"]),
                json.dumps(p["medications"]), json.dumps(p["labs"]),
                (now - timedelta(days=p["discharge_day"])).isoformat(timespec="seconds"),
            ),
        )
        for ci in p["checkins"]:
            day_no, rr, spo2, o2, sbp, dbp, hr, temp, acvpu, pain, taken, total, syms, note = ci
            ts = (now - timedelta(days=max(0, p["discharge_day"] - day_no))).isoformat(timespec="seconds")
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
                    f"CI-{uuid.uuid4().hex[:8].upper()}", p["id"], day_no, ts,
                    rr, spo2, o2, sbp, dbp, hr, temp, acvpu, pain, taken, total,
                    json.dumps(syms), note,
                ),
            )
    conn.commit()
    _seed_lab_history(conn)
    _log_event(conn, "SYSTEM_INIT", "Seeded 4 synthetic post-discharge patient cohorts with multi-day vitals & lab trends.")
    conn.commit()

    # Generate initial clinical alerts
    for p in seed:
        sync_patient_alerts(p["id"], conn)


def _seed_lab_history(conn: sqlite3.Connection) -> None:
    """Seeds multi-visit lab snapshots so judges immediately see longitudinal lab trends."""
    snapshots = [
        ("PT-101", "2026-06-12", "Annual OPD Panel", {"egfr": 62, "creatinine": 1.15, "potassium": 4.4, "hemoglobin": 12.6, "inr": 2.3}),
        ("PT-101", "2026-09-20", "Hospital Admission", {"egfr": 54, "creatinine": 1.32, "potassium": 4.8, "hemoglobin": 12.1, "inr": 2.7}),
        ("PT-101", "2026-12-14", "Discharge Panel", {"egfr": 48, "creatinine": 1.48, "potassium": 5.2, "hemoglobin": 11.8, "inr": 3.1}),
        ("PT-102", "2026-05-08", "Diabetes Check", {"egfr": 46, "creatinine": 1.55, "hba1c": 7.6, "fasting_glucose": 142, "potassium": 4.2, "ldl": 136}),
        ("PT-102", "2026-09-14", "Pre-PCI Workup", {"egfr": 35, "creatinine": 1.88, "hba1c": 8.2, "fasting_glucose": 156, "potassium": 4.4, "ldl": 124}),
        ("PT-102", "2026-12-15", "Discharge Panel", {"egfr": 28, "creatinine": 2.15, "hba1c": 8.6, "fasting_glucose": 168, "potassium": 4.5, "ldl": 112}),
        ("PT-103", "2026-11-28", "Admission Labs", {"egfr": 82, "creatinine": 0.98, "hemoglobin": 12.9, "potassium": 4.0}),
        ("PT-103", "2026-12-12", "Discharge Panel", {"egfr": 86, "creatinine": 0.92, "hemoglobin": 13.6, "potassium": 4.1}),
        ("PT-104", "2026-10-10", "OPD Baseline", {"egfr": 72, "creatinine": 1.0, "hemoglobin": 12.4, "potassium": 4.2}),
        ("PT-104", "2026-12-16", "Discharge Panel", {"egfr": 70, "creatinine": 1.02, "hemoglobin": 12.9, "potassium": 4.3}),
    ]
    for pid, dt, lbl, labs in snapshots:
        exists = conn.execute("SELECT 1 FROM patients WHERE id = ?", (pid,)).fetchone()
        if exists:
            conn.execute(
                "INSERT INTO lab_history (id, patient_id, recorded_date, label, labs_json) VALUES (?, ?, ?, ?, ?)",
                (f"LH-{uuid.uuid4().hex[:8].upper()}", pid, dt, lbl, json.dumps(labs)),
            )
    conn.commit()


def _row_to_patient(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "age": row["age"],
        "sex": row["sex"],
        "language": row["language"],
        "condition": row["condition"],
        "discharge_day": row["discharge_day"],
        "copd_scale2": bool(row["copd_scale2"]),
        "caregiver_name": row["caregiver_name"],
        "caregiver_phone": row["caregiver_phone"],
        "allergies": json.loads(row["allergies_json"] or "[]"),
        "comorbidities": json.loads(row["comorbidities_json"] or "[]"),
        "medications": json.loads(row["medications_json"] or "[]"),
        "labs": json.loads(row["labs_json"] or "{}"),
        "created_at": row["created_at"],
    }


def _row_to_checkin(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "patient_id": row["patient_id"],
        "day_number": row["day_number"],
        "timestamp": row["timestamp"],
        "respiratory_rate": row["respiratory_rate"],
        "spo2": row["spo2"],
        "on_supplemental_o2": bool(row["on_supplemental_o2"]),
        "systolic_bp": row["systolic_bp"],
        "diastolic_bp": row["diastolic_bp"],
        "heart_rate": row["heart_rate"],
        "temperature_c": row["temperature_c"],
        "consciousness": row["consciousness"],
        "pain_score": row["pain_score"],
        "adherence_taken": row["adherence_taken"],
        "adherence_total": row["adherence_total"],
        "symptoms": json.loads(row["symptoms_json"] or "[]"),
        "notes": row["notes"],
    }


def get_patient_bundle(patient_id: str) -> dict[str, Any] | None:
    conn = get_conn()
    prow = conn.execute("SELECT * FROM patients WHERE id = ?", (patient_id,)).fetchone()
    if not prow:
        conn.close()
        return None
    patient = _row_to_patient(prow)
    crows = conn.execute(
        "SELECT * FROM checkins WHERE patient_id = ? ORDER BY day_number ASC, timestamp ASC",
        (patient_id,),
    ).fetchall()
    checkins = [_row_to_checkin(r) for r in crows]
    arows = conn.execute(
        "SELECT * FROM alerts WHERE patient_id = ? ORDER BY acknowledged ASC, created_at DESC",
        (patient_id,),
    ).fetchall()
    alerts = [dict(r) for r in arows]
    trows = conn.execute(
        "SELECT * FROM triage_sessions WHERE patient_id = ? ORDER BY timestamp DESC LIMIT 5",
        (patient_id,),
    ).fetchall()
    triage_sessions = [
        {**dict(r), "result": json.loads(r["result_json"])}
        for r in trows
    ]
    lhrows = conn.execute(
        "SELECT * FROM lab_history WHERE patient_id = ? ORDER BY recorded_date ASC",
        (patient_id,),
    ).fetchall()
    lab_history = [
        {
            "id": r["id"],
            "recorded_date": r["recorded_date"],
            "label": r["label"],
            "labs": json.loads(r["labs_json"] or "{}"),
        }
        for r in lhrows
    ]
    conn.close()

    latest_hr = checkins[-1]["heart_rate"] if checkins else None
    latest_triage = triage_sessions[0]["result"] if triage_sessions else None
    drug_alerts = check_medication_safety(
        [m["name"] for m in patient["medications"]],
        labs=patient["labs"],
        allergies=patient["allergies"],
        comorbidities=patient["comorbidities"],
        heart_rate=latest_hr,
    )
    evaluation = evaluate_patient_risk(patient, checkins, drug_alerts, latest_triage=latest_triage)

    return {
        "patient": patient,
        "checkins": checkins,
        "drug_alerts": drug_alerts,
        "evaluation": evaluation,
        "alerts": alerts,
        "triage_sessions": triage_sessions,
        "lab_history": lab_history,
    }


def list_patients_with_risk() -> list[dict[str, Any]]:
    conn = get_conn()
    ids = [r[0] for r in conn.execute("SELECT id FROM patients").fetchall()]
    conn.close()
    items = []
    for pid in ids:
        b = get_patient_bundle(pid)
        if b:
            items.append({
                **b["patient"],
                "risk_score": b["evaluation"]["risk_score"],
                "risk_level": b["evaluation"]["risk_level"],
                "badge_color": b["evaluation"]["badge_color"],
                "news2_total": b["evaluation"]["news2"]["total"],
                "news2_tier": b["evaluation"]["news2"]["tier"],
                "emergency_triggered": b["evaluation"]["emergency_triggered"],
                "drug_alert_count": len(b["drug_alerts"]),
                "unack_alerts": len([a for a in b["alerts"] if not a["acknowledged"]]),
                "latest_spo2": b["evaluation"]["latest_vitals"]["spo2"],
                "latest_hr": b["evaluation"]["latest_vitals"]["heart_rate"],
                "latest_bp": f"{b['evaluation']['latest_vitals']['systolic_bp']:.0f}/{b['evaluation']['latest_vitals'].get('diastolic_bp', 80):.0f}",
                "avg_adherence_pct": b["evaluation"]["trends"].get("avg_adherence_pct", 100),
                "checkin_count": len(b["checkins"]),
            })
    items.sort(key=lambda x: x["risk_score"], reverse=True)
    return items


def sync_patient_alerts(patient_id: str, existing_conn: sqlite3.Connection | None = None) -> None:
    close_after = existing_conn is None
    conn = existing_conn or get_conn()
    prow = conn.execute("SELECT * FROM patients WHERE id = ?", (patient_id,)).fetchone()
    if not prow:
        if close_after:
            conn.close()
        return
    patient = _row_to_patient(prow)
    checkins = [
        _row_to_checkin(r)
        for r in conn.execute("SELECT * FROM checkins WHERE patient_id = ? ORDER BY day_number ASC", (patient_id,)).fetchall()
    ]
    latest_hr = checkins[-1]["heart_rate"] if checkins else None
    trow = conn.execute(
        "SELECT result_json FROM triage_sessions WHERE patient_id = ? ORDER BY timestamp DESC LIMIT 1",
        (patient_id,),
    ).fetchone()
    latest_triage = json.loads(trow[0]) if trow else None
    drug_alerts = check_medication_safety(
        [m["name"] for m in patient["medications"]],
        labs=patient["labs"],
        allergies=patient["allergies"],
        comorbidities=patient["comorbidities"],
        heart_rate=latest_hr,
    )
    evaluation = evaluate_patient_risk(patient, checkins, drug_alerts, latest_triage=latest_triage)

    existing_titles = {
        r[0]
        for r in conn.execute("SELECT title FROM alerts WHERE patient_id = ? AND acknowledged = 0", (patient_id,)).fetchall()
    }
    now = datetime.now().isoformat(timespec="seconds")

    candidates: list[tuple[str, str, str, str]] = []
    if evaluation["risk_level"] == "Critical":
        candidates.append((
            "critical",
            "escalation",
            f"Critical Deterioration Risk ({evaluation['risk_score']}/100)",
            f"NEWS2 {evaluation['news2']['total']} ({evaluation['news2']['tier']}). {evaluation['escalation_advice']}",
        ))
    elif evaluation["risk_level"] == "Elevated":
        candidates.append((
            "high",
            "trend",
            f"Elevated Recovery Risk ({evaluation['risk_score']}/100)",
            f"NEWS2 {evaluation['news2']['total']}. {evaluation['escalation_advice']}",
        ))
    for da in drug_alerts:
        if da["severity"] in ("critical", "high"):
            candidates.append((da["severity"], "medication", da["title"], da["recommendation"]))
    if latest_triage and latest_triage.get("tier_code") in ("emergency", "phc"):
        sev = "critical" if latest_triage["tier_code"] == "emergency" else "high"
        candidates.append((
            sev,
            "triage",
            f"Guided Triage: {latest_triage['chief_symptom']} ({latest_triage['care_tier']})",
            latest_triage["when_to_see_doctor"],
        ))

    for sev, cat, title, detail in candidates:
        if title not in existing_titles:
            conn.execute(
                """
                INSERT INTO alerts (id, patient_id, severity, category, title, detail, acknowledged, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (f"AL-{uuid.uuid4().hex[:8].upper()}", patient_id, sev, cat, title, detail, now),
            )
    conn.commit()
    if close_after:
        conn.close()


def add_audit_entry(event_type: str, summary: str, patient_id: str | None = None) -> None:
    conn = get_conn()
    _log_event(conn, event_type, summary, patient_id)
    conn.commit()
    conn.close()


def get_audit_log(limit: int = 30) -> list[dict[str, Any]]:
    conn = get_conn()
    rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def _seed_asha_households(conn: sqlite3.Connection) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    rows = [
        {
            "id": "AH-201",
            "name": "Lakshmi Gowda",
            "age": 26,
            "sex": "Female",
            "village": "Mandya East (Ward 2)",
            "phone": "+91 98451 10922",
            "category": "pregnant",
            "language": "kn",
            "due_note": "3rd Trimester ANC Checkup Overdue (2 days)",
            "pregnancy_weeks": 32,
            "vaccine_due": "",
            "pregnancy_status": "pregnant",
            "systolic_bp": 148,
            "diastolic_bp": 96,
            "blood_sugar": 146,
            "symptoms": ["headache_vision", "swelling"],
            "notes": "Reported ankle swelling and mild headache since yesterday evening.",
        },
        {
            "id": "AH-202",
            "name": "Basavaraj Patil",
            "age": 66,
            "sex": "Male",
            "village": "Keregodi Hamlet",
            "phone": "+91 97400 88214",
            "category": "chronic",
            "language": "kn",
            "due_note": "High-risk sugar & BP revisit due today",
            "pregnancy_weeks": None,
            "vaccine_due": "",
            "pregnancy_status": "none",
            "systolic_bp": 156,
            "diastolic_bp": 94,
            "blood_sugar": 268,
            "symptoms": ["severe_weakness", "high_fever"],
            "notes": "Missed metformin for 2 days after running out of tablets.",
        },
        {
            "id": "AH-203",
            "name": "Baby Ananya",
            "age": 1,
            "sex": "Female",
            "village": "Maddur Colony",
            "phone": "+91 99012 66405",
            "category": "child",
            "language": "kn",
            "due_note": "MR-1 & Vitamin A Vaccination Due Today",
            "pregnancy_weeks": None,
            "vaccine_due": "MR-1 (Measles-Rubella) + Vitamin A",
            "pregnancy_status": "none",
            "systolic_bp": None,
            "diastolic_bp": None,
            "blood_sugar": None,
            "symptoms": ["diarrhea"],
            "notes": "Mother reported 2 loose stools; ORS advised.",
        },
        {
            "id": "AH-204",
            "name": "Savitha Devi",
            "age": 29,
            "sex": "Female",
            "village": "Keregodi Hamlet",
            "phone": "+91 96114 33091",
            "category": "pregnant",
            "language": "hi",
            "due_note": "Routine ANC checkup due in 3 days",
            "pregnancy_weeks": 22,
            "vaccine_due": "TT-2 Booster",
            "pregnancy_status": "pregnant",
            "systolic_bp": 116,
            "diastolic_bp": 74,
            "blood_sugar": 104,
            "symptoms": [],
            "notes": "Taking IFA tablets regularly; no complaints.",
        },
        {
            "id": "AH-205",
            "name": "Raghavendra Rao",
            "age": 48,
            "sex": "Male",
            "village": "Mandya East (Ward 2)",
            "phone": "+91 94801 55210",
            "category": "general",
            "language": "en",
            "due_note": "Post-fever home revisit",
            "pregnancy_weeks": None,
            "vaccine_due": "",
            "pregnancy_status": "none",
            "systolic_bp": 124,
            "diastolic_bp": 80,
            "blood_sugar": 118,
            "symptoms": [],
            "notes": "Recovering well after 2 days of viral fever.",
        },
    ]

    for r in rows:
        ev = score_asha_screening(
            systolic_bp=r["systolic_bp"],
            diastolic_bp=r["diastolic_bp"],
            blood_sugar=r["blood_sugar"],
            pregnancy_status=r["pregnancy_status"],
            symptoms=r["symptoms"],
            age=r["age"],
            language=r["language"],
        )
        priority = ev["risk_score"] + (18 if r["category"] == "pregnant" else 0) + (15 if r["vaccine_due"] else 0)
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
                r["id"], r["name"], r["age"], r["sex"], r["village"], r["phone"],
                r["category"], r["language"], r["due_note"], r["pregnancy_weeks"],
                r["vaccine_due"], r["pregnancy_status"], r["systolic_bp"], r["diastolic_bp"],
                r["blood_sugar"], json.dumps(r["symptoms"]), ev["risk_score"], ev["risk_level"],
                ev["action_code"], ev["action"], json.dumps(ev["reasons"]), priority,
                r["notes"], now,
            ),
        )
    conn.commit()


def _seed_asha_kit(conn: sqlite3.Connection) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    items = [
        ("KIT-ORS", "ORS Packets", "packets", 4, 8),
        ("KIT-PCM", "Paracetamol 500mg", "strips", 7, 5),
        ("KIT-IFA", "IFA (Iron + Folic Acid)", "strips", 3, 6),
        ("KIT-ZNC", "Zinc 20mg Tablets", "strips", 6, 4),
        ("KIT-UPT", "Pregnancy Test Kits (Nischay)", "kits", 2, 4),
        ("KIT-BND", "Bandages & Antiseptic", "packs", 5, 3),
    ]
    for iid, name, unit, qty, min_t in items:
        conn.execute(
            "INSERT OR IGNORE INTO asha_kit_items (id, name, unit, qty, min_threshold, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (iid, name, unit, qty, min_t, now),
        )
    conn.commit()


def list_asha_kit() -> list[dict[str, Any]]:
    conn = get_conn()
    rows = conn.execute("SELECT * FROM asha_kit_items ORDER BY id ASC").fetchall()
    conn.close()
    return [
        {**dict(r), "low_stock": r["qty"] <= r["min_threshold"]}
        for r in rows
    ]


def list_asha_households() -> list[dict[str, Any]]:
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT * FROM asha_households
        ORDER BY followup_done ASC, priority_rank DESC, updated_at DESC
        """
    ).fetchall()
    conn.close()
    items = []
    for r in rows:
        items.append({
            **dict(r),
            "symptoms": json.loads(r["symptoms_json"] or "[]"),
            "reasons": json.loads(r["reasons_json"] or "[]"),
            "followup_done": bool(r["followup_done"]),
            "sent_to_doctor": bool(r["sent_to_doctor"]),
        })
    return items


def get_all_alerts() -> list[dict[str, Any]]:
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT a.*, p.name AS patient_name, p.condition AS patient_condition
        FROM alerts a JOIN patients p ON a.patient_id = p.id
        ORDER BY a.acknowledged ASC,
            CASE a.severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'moderate' THEN 2 ELSE 3 END,
            a.created_at DESC
        """
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]
