# SwasthyaSetu AI — Rural & Connected Smart Health Companion

> **Connecting India's real care chain — `Patient → ASHA Worker → Doctor` — in one offline-ready, 4-language AI clinical decision-support platform.**

### 🚀 Live Demo & Presentation (Works on Mobile, Tablet & Desktop)
- **Web App:** **[https://swasthyasetu-ai-akr5.onrender.com](https://swasthyasetu-ai-akr5.onrender.com)**
- **Interactive API Docs (Swagger):** [https://swasthyasetu-ai-akr5.onrender.com/docs](https://swasthyasetu-ai-akr5.onrender.com/docs)
- **Presentation / Pitch Deck (10 Slides):** [View PDF](docs/SwasthyaSetu_AI_Presentation.pdf) · [Download PowerPoint (.pptx)](docs/SwasthyaSetu_AI_Presentation.pptx)
- *Hosted on Render's free tier — if sleeping after inactivity, the first load may take ~30–50 seconds to wake up. Demo logins are listed below.*

Built for national-level Smart Health hackathons, **SwasthyaSetu AI** brings together early risk detection, multilingual healthcare access, and coordinated rural-to-urban follow-up with **zero API keys**, **zero external CDNs**, and **one-command local startup**.

| Pillar | How SwasthyaSetu AI Solves It |
| :--- | :--- |
| **Identify Potential Health Risks** | RCP **NEWS2** (including **COPD Scale 2**), longitudinal baseline-drift detection, **SHAP-style explainability**, **RxLens** drug–drug / drug–lab / allergy rules, and ASHA pre-eclampsia & emergency screening |
| **Access Healthcare Information** | **English, ಕನ್ನಡ (Kannada), हिंदी (Hindi), தமிழ் (Tamil)** UI & Voice Care Guide powered by hybrid **BM25 + TF-IDF RAG** over WHO/ICMR/NHM guideline cards with citations, lab-aware Q&A, and plain-language report explanation |
| **Improve Patient Care** | Complete **Patient → ASHA Worker → Doctor** loop: Visual Pill-Box, auto tablet-time caregiver WhatsApp/SMS reminders, ABHA-ready scannable QR card, ASHA Top-3 visits & outbreak flags, live Village Hotspot Map, and printable **SOAP Physician Handoff Brief** |

> **Clinical & Prototype Disclaimer:** SwasthyaSetu AI is a **decision-support & risk-screening prototype** using synthetic demo cohorts, mock ABDM-ready ABHA IDs, and illustrative NHM-style incentive estimates. It is **not** a medical diagnosis tool and does not replace qualified clinicians.

---

## Architecture Overview

```mermaid
flowchart LR
    P["Patient Portal<br/>(EN / KN / HI / TA)"] -->|"Daily Vitals, Labs,<br/>Symptoms, Voice"| API["FastAPI Backend<br/>+ SQLite Store"]
    A["ASHA Worker Portal<br/>(Offline-Ready)"] -->|"Screenings, Top-3 Visits,<br/>Outbreak Flags"| API
    API --> RS["Clinical Risk Engine<br/>(NEWS2 + Drift + SHAP)"]
    API --> DS["RxLens & MedSafe<br/>(PyMuPDF + OpenCV + Rules)"]
    API --> RAG["Safe Multilingual RAG<br/>(Red-Flag Guardrail + BM25/TF-IDF)"]
    API --> RM["Reminder Scheduler<br/>(Voice / Chime / WhatsApp)"]
    RS --> D["Doctor Portal<br/>(Triage Queue, Hotspot Map,<br/>Patient Vitals, SOAP Brief)"]
    DS --> D
    RAG --> P
    RAG --> A
```

**Safety-First Chat Pipeline:**
`User Message (Text / Voice)` → `Language Detection (EN / KN / HI / TA)` → `Deterministic Emergency Guardrail (108 / 112 / Tele-MANAS 14416)` → `Hybrid BM25 + TF-IDF Guideline Retrieval + Lab Context` → `Structured Triage (Home Care / PHC / Emergency + Sources)`

---

## Three Role-Based Portals

On launch, users pick a portal (**Doctor**, **ASHA Worker**, or **Patient**), then **Sign In**, **Create Account**, or **Continue as Guest**. Every portal displays **only the features designed for that role**, with a **Logout** button and global language switcher (**EN / ಕನ್ನಡ / हिंदी / தமிழ்**).

### 1. Patient Portal (`My Recovery`)
- **Strict Account Privacy:** New signups get their own private patient record (`PT-*`) — never exposed to other patients — with an optional **Family Companion** toggle (`Me` + relatives).
- **Daily Wellness & Recovery:** Track water, walking, tablet goals, daily vitals check-in, and personal diary.
- **Visual Pill-Box Schedule:** 2×2 Morning / Afternoon / Night / As-Needed grid with **`+ Add Pill`**, multi-slot schedules, refill stock counters, delete controls, and drug-safety checks.
- **Caregiver WhatsApp & SMS Alert + Auto Reminders:** Editable caregiver mobile number, multilingual alert preview, one-tap `wa.me` / SMS links, and a background scheduler firing browser chime + voice + desktop alerts (plus optional silent WhatsApp via Meta Cloud API, Twilio, or CallMeBot).
- **Preventive "What-If" Risk Simulator:** Interactive lifestyle sliders projecting 90-day risk reduction.
- **Indian Diet & Recovery Coach:** Condition-, lab-, and Warfarin-aware dietary guidance in EN/KN/HI/TA.
- **Health Tools:** My Health Profile, Doctor Appointments, **Photo Wound / Symptom Tracker** (stored locally in browser), **Tele-Consult Smart Questions + eSanjeevani link**, printable **Visit Doctor Pack**, floating **SOS** button (`108 / 112 / 104 / 14416` + PHC locator), and **ABHA-ready scannable QR Card**.

### 2. ASHA Worker Portal
- **Quick Registration & Guided Screening:** Voice/text screening for symptoms, BP, blood sugar, and pregnancy/pre-eclampsia risk with automatic risk tier and action (*Home Care*, *Refer to PHC*, or *Emergency*).
- **Top-3 Priority Visit Queue:** Automatically highlights the 3 households to visit first today, with one-tap **`📞 Call`** buttons.
- **Offline-Ready Queue:** Local browser capture with sync status when connectivity returns.
- **One-Tap Referral Slip:** Printable & WhatsApp-ready PHC referral slip for high-risk cases.
- **ASHA Field Kit Stock Tracker:** Track `ORS`, `PCM`, `IFA`, `Zinc`, `UPT`, and bandages with `−`/`+` controls and automatic **`Refill!`** alerts.
- **Outbreak / Dengue & TB Quick Flag:** Reports village clusters directly into the Doctor's **Village Risk & Fever Hotspot Map**.
- **Monthly ASHA Report & Incentive Register:** Auto-tallied screenings, ANC, immunizations, and referrals with **printable view** and **CSV export**.

### 3. Doctor Portal
- **Prioritized Triage Queue & Village Hotspot Map:** Live risk-ranked patients synced with ASHA outbreak flags.
- **Patient Vitals (`Clinical Vitals & Risk Monitor`):** Focused clinical view only — Patient Banner, Longitudinal Vitals Trend & silent-drift alerts, **RCP NEWS2** breakdown (including **COPD Scale 2**), Vitals Entry / **Simulate Spike**, **SHAP-style Explainability**, and Medication Checklist. *(Patient-only personal/guide cards are hidden from Doctors.)*
- **RxLens & MedSafe:** Server-side **PyMuPDF** PDF/TXT extraction + **OpenCV** adaptive-threshold photo scan enhancement, 18+ drug–drug / drug–lab / allergy rules (e.g., *"Triple Whammy"*, Warfarin–NSAID, Metformin–eGFR), and multilingual plain-language lab explanations.
- **Doctor Handoff (SOAP Brief):** 1-page printable clinical summary ready for OPD or emergency transfer.
- **AI Lab & Benchmark:** Run the live **16-case synthetic clinical validation suite** and inspect the SQLite audit log.

---

## Demo Login Credentials

| Portal | Email | Password |
| :--- | :--- | :--- |
| **Doctor** | `doctor@swasthyasetu.in` | `demo123` |
| **ASHA Worker** | `asha@swasthyasetu.in` | `demo123` |
| **Patient** *(linked to `PT-101`)* | `patient@swasthyasetu.in` | `demo123` |

*You can also click **Continue as Guest** on any portal or create a new Patient account.*

---

## Quick Start (VS Code or Terminal)

### Requirements
- Python **3.10+** (tested on **3.11.9**)
- No Node.js or `npm install` required

### Install & Run
```bash
git clone https://github.com/shashankr632-cell/swasthyasetu-ai.git
cd swasthyasetu-ai
pip install -r requirements.txt
python run.py
```

- **In VS Code:** Open the project folder and press **`F5`** (`Run SwasthyaSetu AI (FastAPI)`).
- **On Windows (clean restart):** Run `restart_server.bat` if an old process is holding port `8000`.
- **App URL:** `http://127.0.0.1:8000`
- **API Docs (Swagger):** `http://127.0.0.1:8000/docs`

### Optional: Live LLM / Vision OCR & Silent Background WhatsApp
Copy `.env.example` to `.env` and fill in any provider you want:
- `ANTHROPIC_API_KEY` — optional live LLM phrasing & Vision OCR *(deterministic guardrails, NEWS2, drug rules, and citations stay active regardless)*
- **Any one** of `WHATSAPP_TOKEN` + `WHATSAPP_PHONE_ID` (Meta Cloud API), `TWILIO_ACCOUNT_SID` + `TWILIO_AUTH_TOKEN` + `TWILIO_WHATSAPP_FROM` (Twilio), or `CALLMEBOT_APIKEY` (CallMeBot) for silent background WhatsApp sends at tablet times

---

## Automated Verification

```bash
python -m unittest discover -s tests -v
```

Latest verified results:
- **Unit & API Test Suite:** **`15/15` tests passing** (`tests/test_clinical.py`) — NEWS2, COPD Scale 2, drift escalation, Triple Whammy & lab rules, PyMuPDF parsing, emergency & Tele-MANAS guardrails, multilingual RAG & explicit language requests, guided triage tiers, ASHA pre-eclampsia screening, end-to-end API flows, and **ISO 18004 QR Versions 1–10** verified byte-for-byte with OpenCV `QRCodeDetector`.
- **Clinical Benchmark Suite:** **`16/16` (100%)** on seeded synthetic validation cases (`app/benchmark.py`).

---

## Project Structure

```text
├── .vscode/
│   ├── launch.json               # Press F5 to run server or tests
│   ├── tasks.json                # One-click VS Code tasks
│   └── settings.json             # Unittest discovery config
├── app/
│   ├── main.py                   # FastAPI REST API + SPA server + no-cache middleware
│   ├── database.py               # SQLite schema, PBKDF2 auth & seeded demo data
│   ├── clinical_engine.py        # RCP NEWS2, COPD Scale 2, drift, SHAP, ASHA scoring & SOAP brief
│   ├── drug_safety.py            # PyMuPDF parser, OpenCV scan enhancer & 18+ safety rules
│   ├── rag_engine.py             # Emergency guardrail + hybrid BM25/TF-IDF RAG (EN/KN/HI/TA)
│   ├── patient_coach.py          # Indian Diet Coach & Tele-Consult smart questions
│   ├── qr_svg.py                 # Zero-dependency pure-Python ISO 18004 QR generator (V1–V10)
│   ├── reminder_service.py       # 15s background tablet-time reminder scheduler & WhatsApp adapters
│   ├── benchmark.py              # 16-case synthetic clinical validation suite
│   ├── generate_samples.py       # Generates sample hospital discharge PDFs
│   └── schemas.py                # Typed Pydantic v2 request/response schemas
├── static/
│   ├── index.html                # Role-scoped 3-portal SPA
│   ├── styles.css                # Offline design system & print stylesheet
│   ├── i18n.js                   # 4-language dictionary (English, Kannada, Hindi, Tamil)
│   └── app.js                    # State controller, SVG charts, Voice API, Pill-Box & reminders
├── sample_documents/             # 3 ready-to-upload hospital discharge PDFs
├── tests/
│   └── test_clinical.py          # 15 unit, clinical, QR & end-to-end API tests
├── .env.example                  # Optional LLM & WhatsApp configuration template
├── .gitignore
├── requirements.txt
├── restart_server.bat            # Clean Windows port-8000 restart helper
└── run.py                        # Single-command launcher (loads .env, auto-reload)
```

---

## 2.5-Minute Demo Walkthrough Script

1. **0:00–0:20 | Intro & Portals:** Show the 3-portal landing screen (`Doctor`, `ASHA Worker`, `Patient`) + language switcher (`English / ಕನ್ನಡ / हिंदी / தமிழ்`).
2. **0:20–0:55 | Patient Portal:** Open `My Recovery`, switch to Kannada or Hindi, add/toggle a pill in the Visual Pill-Box, show Caregiver WhatsApp & auto reminder schedules, and open the scannable **ABHA QR Card**.
3. **0:55–1:30 | Voice Guide & RxLens:** Run guided triage + **Emergency Red Flag** (`108 / 112 / 14416`), then upload a sample PDF from `sample_documents/` to display extracted meds, *"Triple Whammy"* conflict warning, and plain-language lab explanation.
4. **1:30–2:05 | ASHA Worker Portal:** Show **Top-3 Priority Visits**, guided pre-eclampsia/BP/sugar screening, **Referral Slip**, **Field Kit Stock**, **Outbreak Flag**, and **Monthly Report / CSV Export**.
5. **2:05–2:30 | Doctor Portal & Proof:** Show the **Village Hotspot Map** (with the outbreak flag live), **Patient Vitals** (`NEWS2` + drift + `SHAP`), printable **SOAP Handoff Brief**, and **`15/15` passing tests**.
