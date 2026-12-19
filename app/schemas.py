from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class VitalCheckInCreate(BaseModel):
    timestamp: str | None = None
    day_number: int | None = None
    respiratory_rate: float = Field(..., ge=4, le=70)
    spo2: float = Field(..., ge=50, le=100)
    on_supplemental_o2: bool = False
    systolic_bp: float = Field(..., ge=40, le=280)
    diastolic_bp: float = Field(default=80, ge=25, le=180)
    heart_rate: float = Field(..., ge=20, le=240)
    temperature_c: float = Field(..., ge=32.0, le=43.5)
    consciousness: Literal["A", "C", "V", "P", "U"] = "A"
    pain_score: int = Field(default=0, ge=0, le=10)
    adherence_taken: int = Field(default=1, ge=0, le=20)
    adherence_total: int = Field(default=1, ge=1, le=20)
    symptoms: list[str] = Field(default_factory=list)
    notes: str = ""


class MedicationItem(BaseModel):
    name: str
    dose: str = ""
    frequency: str = ""
    schedule: list[str] = Field(default_factory=list)
    purpose: str = ""
    taken_today: bool = False


class PatientCreate(BaseModel):
    name: str
    age: int = Field(..., ge=0, le=120)
    sex: Literal["Female", "Male", "Other"] = "Female"
    language: Literal["en", "hi", "kn", "ta"] = "en"
    condition: str
    discharge_day: int = Field(default=1, ge=0, le=90)
    copd_scale2: bool = False
    caregiver_name: str = ""
    caregiver_phone: str = ""
    allergies: list[str] = Field(default_factory=list)
    comorbidities: list[str] = Field(default_factory=list)
    medications: list[MedicationItem] = Field(default_factory=list)
    labs: dict[str, float] = Field(default_factory=dict)


class SafetyCheckRequest(BaseModel):
    patient_id: str | None = None
    medications: list[str] = Field(default_factory=list)
    candidate_drug: str
    labs: dict[str, float] = Field(default_factory=dict)
    allergies: list[str] = Field(default_factory=list)
    comorbidities: list[str] = Field(default_factory=list)
    heart_rate: float | None = None


class FileUploadBase64Request(BaseModel):
    filename: str
    content_base64: str


class TextParseRequest(BaseModel):
    text: str
    patient_id: str | None = None
    apply_to_patient: bool = False


class AssistantQueryRequest(BaseModel):
    patient_id: str | None = None
    query: str
    language: Literal["en", "hi", "kn", "ta", "auto"] = "auto"


class GuidedTriageRequest(BaseModel):
    patient_id: str | None = None
    chief_symptom: str
    duration_days: int = Field(default=1, ge=0, le=90)
    severity: Literal["mild", "moderate", "severe"] = "moderate"
    fever_c: float | None = Field(default=None, ge=34.0, le=43.0)
    follow_ups: list[str] = Field(default_factory=list)
    language: Literal["en", "hi", "kn", "ta"] = "en"
    save_to_patient: bool = True


class LabSnapshotCreate(BaseModel):
    recorded_date: str | None = None
    label: str = "Uploaded Lab Report"
    labs: dict[str, float]


class AshaHouseholdCreate(BaseModel):
    name: str
    age: int = Field(..., ge=0, le=120)
    sex: Literal["Female", "Male", "Other"] = "Female"
    village: str
    phone: str = ""
    category: Literal["general", "pregnant", "child", "chronic"] = "general"
    language: Literal["en", "hi", "kn", "ta"] = "kn"
    due_note: str = ""
    pregnancy_weeks: int | None = Field(default=None, ge=1, le=44)
    vaccine_due: str = ""
    systolic_bp: float | None = Field(default=None, ge=50, le=260)
    diastolic_bp: float | None = Field(default=None, ge=30, le=160)
    blood_sugar: float | None = Field(default=None, ge=20, le=600)
    pregnancy_status: Literal["none", "pregnant", "postpartum"] = "none"
    symptoms: list[str] = Field(default_factory=list)
    notes: str = ""


class AshaScreeningRequest(BaseModel):
    household_id: str | None = None
    name: str = ""
    age: int = Field(default=30, ge=0, le=120)
    village: str = ""
    systolic_bp: float | None = Field(default=None, ge=50, le=260)
    diastolic_bp: float | None = Field(default=None, ge=30, le=160)
    blood_sugar: float | None = Field(default=None, ge=20, le=600)
    pregnancy_status: Literal["none", "pregnant", "postpartum"] = "none"
    pregnancy_weeks: int | None = Field(default=None, ge=1, le=44)
    symptoms: list[str] = Field(default_factory=list)
    language: Literal["en", "hi", "kn", "ta"] = "en"
    notes: str = ""


class AshaFollowupUpdate(BaseModel):
    followup_done: bool = True


class AuthRegisterRequest(BaseModel):
    name: str
    email: str
    password: str = Field(..., min_length=4, max_length=128)
    role: Literal["doctor", "asha", "patient"] = "patient"
    language: Literal["en", "hi", "kn", "ta"] = "en"


class AuthLoginRequest(BaseModel):
    email: str
    password: str
    role: Literal["doctor", "asha", "patient"] | None = None


class CaregiverUpdateRequest(BaseModel):
    caregiver_name: str = ""
    caregiver_phone: str = Field(..., min_length=6, max_length=24)


class ReminderScheduleUpdate(BaseModel):
    enabled: bool = True
    morning_time: str = Field(default="08:00", pattern=r"^\d{2}:\d{2}$")
    afternoon_time: str = Field(default="14:00", pattern=r"^\d{2}:\d{2}$")
    night_time: str = Field(default="21:00", pattern=r"^\d{2}:\d{2}$")
    language: Literal["en", "hi", "kn", "ta"] = "en"


class ReminderTriggerRequest(BaseModel):
    slot: Literal["Morning", "Afternoon", "Night"] = "Morning"
    language: Literal["en", "hi", "kn", "ta"] | None = None
    auto_due: bool = False


class PatientProfileUpdate(BaseModel):
    age: int = Field(..., ge=0, le=120)
    sex: Literal["Female", "Male", "Other"] = "Female"
    condition: str = Field(default="Personal Wellness & Monitoring", max_length=160)
    allergies: list[str] = Field(default_factory=list)
    comorbidities: list[str] = Field(default_factory=list)


class AppointmentCreate(BaseModel):
    doctor_name: str = Field(..., min_length=2, max_length=120)
    clinic: str = Field(default="PHC / Tele-Consult", max_length=160)
    appt_date: str
    appt_time: str = "10:00"
    reason: str = ""


class AlertAcknowledgeRequest(BaseModel):
    acknowledged_by: str = "On-Call Clinician"


class MedToggleRequest(BaseModel):
    taken_today: bool


class MedicationAddRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    dose: str = Field(default="1 tablet", max_length=60)
    frequency: str = Field(default="", max_length=60)
    schedule: list[str] = Field(default_factory=lambda: ["Morning"])
    purpose: str = Field(default="", max_length=160)
    stock_left: int | None = Field(default=None, ge=0, le=500)


class FamilyMemberCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    relation: str = Field(default="Family", max_length=40)
    age: int = Field(default=45, ge=0, le=120)
    sex: Literal["Female", "Male", "Other"] = "Female"
    condition: str = Field(default="Family Health Monitoring", max_length=160)
    language: Literal["en", "hi", "kn", "ta"] = "en"


class AshaKitUpdateRequest(BaseModel):
    qty: int = Field(..., ge=0, le=1000)


class AshaOutbreakFlagRequest(BaseModel):
    village: str = Field(..., min_length=2, max_length=120)
    flag_type: Literal["fever_cluster", "tb_cough"] = "fever_cluster"
    cases_count: int = Field(default=1, ge=1, le=50)
    patient_name: str = ""
    notes: str = ""


class GenericStatus(BaseModel):
    status: str
    detail: dict[str, Any] = Field(default_factory=dict)
