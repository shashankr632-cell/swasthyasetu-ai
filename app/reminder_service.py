from __future__ import annotations

import asyncio
import os
import urllib.parse
from datetime import datetime
from typing import Any

import requests

from app.database import add_audit_entry, get_conn, get_patient_bundle


def normalize_phone_digits(raw: str | None) -> str:
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    if not digits:
        return ""
    if len(digits) == 10:
        return f"91{digits}"
    return digits


def get_reminder_settings(patient_id: str) -> dict[str, Any]:
    conn = get_conn()
    row = conn.execute("SELECT * FROM reminder_settings WHERE patient_id = ?", (patient_id,)).fetchone()
    if not row:
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            """
            INSERT INTO reminder_settings (patient_id, enabled, morning_time, afternoon_time, night_time, language, updated_at)
            VALUES (?, 1, '08:00', '14:00', '21:00', 'en', ?)
            """,
            (patient_id, now),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM reminder_settings WHERE patient_id = ?", (patient_id,)).fetchone()
    logs = conn.execute(
        "SELECT * FROM reminder_logs WHERE patient_id = ? ORDER BY id DESC LIMIT 10",
        (patient_id,),
    ).fetchall()
    conn.close()
    return {
        "patient_id": row["patient_id"],
        "enabled": bool(row["enabled"]),
        "morning_time": row["morning_time"],
        "afternoon_time": row["afternoon_time"],
        "night_time": row["night_time"],
        "language": row["language"],
        "providers": get_configured_providers(),
        "logs": [dict(l) for l in logs],
    }


def save_reminder_settings(
    patient_id: str,
    enabled: bool,
    morning_time: str,
    afternoon_time: str,
    night_time: str,
    language: str,
) -> dict[str, Any]:
    get_reminder_settings(patient_id)
    now = datetime.now().isoformat(timespec="seconds")
    conn = get_conn()
    conn.execute(
        """
        UPDATE reminder_settings SET
            enabled = ?, morning_time = ?, afternoon_time = ?, night_time = ?,
            language = ?, updated_at = ?
        WHERE patient_id = ?
        """,
        (1 if enabled else 0, morning_time, afternoon_time, night_time, language, now, patient_id),
    )
    conn.commit()
    conn.close()
    add_audit_entry(
        "REMINDER_SAVED",
        f"Auto tablet reminders {'ON' if enabled else 'OFF'} ({morning_time} / {afternoon_time} / {night_time})",
        patient_id,
    )
    return get_reminder_settings(patient_id)


def get_configured_providers() -> dict[str, Any]:
    meta_ok = bool(os.getenv("WHATSAPP_TOKEN", "").strip() and os.getenv("WHATSAPP_PHONE_ID", "").strip())
    twilio_ok = bool(
        os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        and os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        and os.getenv("TWILIO_WHATSAPP_FROM", "").strip()
    )
    callmebot_ok = bool(os.getenv("CALLMEBOT_APIKEY", "").strip())
    active = "Meta WhatsApp Cloud API" if meta_ok else ("Twilio WhatsApp API" if twilio_ok else ("CallMeBot WhatsApp" if callmebot_ok else "Browser Alarm + Voice + One-Tap WhatsApp"))
    return {
        "auto_whatsapp_ready": meta_ok or twilio_ok or callmebot_ok,
        "active_provider": active,
    }


def build_slot_reminder_message(patient: dict[str, Any], slot: str, lang: str = "en") -> tuple[str, list[dict[str, Any]]]:
    meds = [
        m for m in patient.get("medications", [])
        if any(slot.lower() in s.lower() for s in (m.get("schedule") or []))
    ]
    if not meds:
        meds = [m for m in patient.get("medications", []) if not m.get("taken_today")][:3]
    med_list = ", ".join(f"{m['name']} ({m.get('dose', '')})".strip() for m in meds) if meds else "scheduled medicines"

    slot_labels = {
        "en": {"Morning": "Morning", "Afternoon": "Afternoon", "Night": "Night"},
        "kn": {"Morning": "ಬೆಳಿಗ್ಗೆ", "Afternoon": "ಮಧ್ಯಾಹ್ನ", "Night": "ರಾತ್ರಿ"},
        "hi": {"Morning": "सुबह", "Afternoon": "दोपहर", "Night": "रात"},
        "ta": {"Morning": "காலை", "Afternoon": "மதியம்", "Night": "இரவு"},
    }
    sl = slot_labels.get(lang, slot_labels["en"]).get(slot, slot)

    msg = {
        "en": f"💊 Medicine Time ({sl}) — {patient['name']}: Please take {med_list}. Tap SwasthyaSetu AI to mark taken!",
        "kn": f"💊 ಔಷಧ ಸಮಯ ({sl}) — {patient['name']}: ದಯವಿಟ್ಟು {med_list} ತೆಗೆದುಕೊಳ್ಳಿ. ತೆಗೆದುಕೊಂಡ ನಂತರ ಆಪ್‌ನಲ್ಲಿ ಗುರುತಿಸಿ!",
        "hi": f"💊 दवा का समय ({sl}) — {patient['name']}: कृपया {med_list} लें। लेने के बाद ऐप में चिह्नित करें!",
        "ta": f"💊 மருந்து நேரம் ({sl}) — {patient['name']}: தயவுசெய்து {med_list} எடுக்கவும்!",
    }.get(lang, f"Medicine Time ({slot}) — {patient['name']}: Please take {med_list}.")
    return msg, meds


def _send_whatsapp_auto(phone_digits: str, message: str) -> tuple[str, str]:
    """Dispatches an automatic WhatsApp message if an API provider is configured in .env."""
    if not phone_digits:
        return "in_app_alarm", "queued_no_phone"

    # 1. Meta WhatsApp Cloud API
    wa_token = os.getenv("WHATSAPP_TOKEN", "").strip()
    wa_phone_id = os.getenv("WHATSAPP_PHONE_ID", "").strip()
    if wa_token and wa_phone_id:
        try:
            r = requests.post(
                f"https://graph.facebook.com/v20.0/{wa_phone_id}/messages",
                headers={"Authorization": f"Bearer {wa_token}", "Content-Type": "application/json"},
                json={
                    "messaging_product": "whatsapp",
                    "to": phone_digits,
                    "type": "text",
                    "text": {"body": message},
                },
                timeout=10,
            )
            return "Meta WhatsApp Cloud API", ("sent" if 200 <= r.status_code < 300 else f"failed_{r.status_code}")
        except Exception as exc:
            return "Meta WhatsApp Cloud API", f"error: {str(exc)[:60]}"

    # 2. Twilio WhatsApp API
    sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
    tok = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    from_num = os.getenv("TWILIO_WHATSAPP_FROM", "").strip()
    if sid and tok and from_num:
        try:
            r = requests.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
                auth=(sid, tok),
                data={
                    "From": from_num if from_num.startswith("whatsapp:") else f"whatsapp:{from_num}",
                    "To": f"whatsapp:+{phone_digits}",
                    "Body": message,
                },
                timeout=10,
            )
            return "Twilio WhatsApp API", ("sent" if 200 <= r.status_code < 300 else f"failed_{r.status_code}")
        except Exception as exc:
            return "Twilio WhatsApp API", f"error: {str(exc)[:60]}"

    # 3. CallMeBot free WhatsApp gateway
    cmb_key = os.getenv("CALLMEBOT_APIKEY", "").strip()
    if cmb_key:
        try:
            url = (
                f"https://api.callmebot.com/whatsapp.php?phone={phone_digits}"
                f"&text={urllib.parse.quote(message)}&apikey={urllib.parse.quote(cmb_key)}"
            )
            r = requests.get(url, timeout=10)
            return "CallMeBot WhatsApp", ("sent" if 200 <= r.status_code < 300 else f"failed_{r.status_code}")
        except Exception as exc:
            return "CallMeBot WhatsApp", f"error: {str(exc)[:60]}"

    # Default offline/no-API mode: fires browser alarm + voice + notification and prepares wa.me link
    return "In-App Alarm + Voice + WA Link", "triggered_local"


def trigger_reminder_now(
    patient_id: str,
    slot: str = "Morning",
    lang: str | None = None,
    mark_sent_date: str | None = None,
    only_if_unsent_today: bool = False,
) -> dict[str, Any]:
    bundle = get_patient_bundle(patient_id)
    if not bundle:
        raise ValueError("Patient not found")
    patient = bundle["patient"]
    settings = get_reminder_settings(patient_id)
    resolved_lang = lang or settings["language"] or "en"
    message, meds = build_slot_reminder_message(patient, slot, resolved_lang)
    phone_digits = normalize_phone_digits(patient.get("caregiver_phone"))

    today = datetime.now().strftime("%Y-%m-%d")
    col = {"Morning": "last_sent_morning", "Afternoon": "last_sent_afternoon", "Night": "last_sent_night"}.get(slot)
    already_sent = False
    if only_if_unsent_today and col:
        conn_chk = get_conn()
        row = conn_chk.execute(f"SELECT {col} FROM reminder_settings WHERE patient_id = ?", (patient_id,)).fetchone()
        conn_chk.close()
        already_sent = bool(row and (row[0] or "") == today)

    now = datetime.now().isoformat(timespec="seconds")
    if already_sent:
        channel, status = "In-App Alarm (already dispatched)", "already_sent_today"
    else:
        channel, status = _send_whatsapp_auto(phone_digits, message)
        conn = get_conn()
        conn.execute(
            """
            INSERT INTO reminder_logs (patient_id, slot, channel, status, recipient, message, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (patient_id, slot, channel, status, patient.get("caregiver_phone") or "", message, now),
        )
        if mark_sent_date and col:
            conn.execute(f"UPDATE reminder_settings SET {col} = ? WHERE patient_id = ?", (mark_sent_date, patient_id))
        conn.commit()
        conn.close()
        add_audit_entry("PILL_REMINDER", f"{slot} reminder fired via {channel} ({status})", patient_id)

    wa_url = (
        f"https://wa.me/{phone_digits}?text={urllib.parse.quote(message)}"
        if phone_digits
        else f"https://wa.me/?text={urllib.parse.quote(message)}"
    )
    return {
        "patient_id": patient_id,
        "patient_name": patient["name"],
        "slot": slot,
        "language": resolved_lang,
        "message": message,
        "medications": [m["name"] for m in meds],
        "recipient": patient.get("caregiver_phone") or "",
        "channel": channel,
        "status": status,
        "whatsapp_url": wa_url,
        "triggered_at": now,
    }


def check_due_reminders(now_dt: datetime | None = None) -> list[dict[str, Any]]:
    """Checks all enabled patients and fires any reminder matching the current HH:MM (once per day per slot)."""
    now_dt = now_dt or datetime.now()
    hhmm = now_dt.strftime("%H:%M")
    today = now_dt.strftime("%Y-%m-%d")

    conn = get_conn()
    rows = conn.execute("SELECT * FROM reminder_settings WHERE enabled = 1").fetchall()
    conn.close()

    fired: list[dict[str, Any]] = []
    for r in rows:
        for slot, t_col, sent_col in (
            ("Morning", "morning_time", "last_sent_morning"),
            ("Afternoon", "afternoon_time", "last_sent_afternoon"),
            ("Night", "night_time", "last_sent_night"),
        ):
            if r[t_col] == hhmm and (r[sent_col] or "") != today:
                try:
                    fired.append(trigger_reminder_now(r["patient_id"], slot, r["language"], mark_sent_date=today))
                except Exception:
                    pass
    return fired


async def reminder_scheduler_loop(stop_event: asyncio.Event) -> None:
    """Background FastAPI loop checking due tablet reminders every 15 seconds."""
    while not stop_event.is_set():
        try:
            check_due_reminders()
        except Exception:
            pass
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=15.0)
        except asyncio.TimeoutError:
            continue
