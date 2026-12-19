from __future__ import annotations

from pathlib import Path
import pymupdf as fitz  # PyMuPDF


SAMPLE_DOCS = [
    {
        "filename": "discharge_cardiac_warfarin.pdf",
        "title": "CITY GENERAL HOSPITAL — DISCHARGE SUMMARY",
        "subtitle": "Department of Cardiology  |  Synthetic Demo Record",
        "body": """Patient Name: Ramesh Kulkarni | Age/Sex: 68 / Male
Diagnosis: Acute Decompensated Heart Failure & Atrial Fibrillation
Allergies: NKDA (No known drug allergies)

Discharge Vitals:
BP: 138/84 mmHg   HR: 88 bpm   RR: 18 /min   SpO2: 95%   Temp: 36.8 C

Discharge Laboratory Panel:
eGFR: 48 mL/min
Creatinine: 1.48 mg/dL
Potassium: 5.2 mmol/L
Sodium: 137 mmol/L
INR: 3.1
Hemoglobin: 11.8 g/dL

Discharge Medications:
1. Warfarin 5mg OD (0-0-1 Night) - anticoagulation for AF
2. Ramipril 5mg OD (Morning) - heart & BP protection
3. Spironolactone 25mg OD (Morning) - heart failure management
4. Furosemide 40mg OD (Morning) - fluid control
5. Ibuprofen 400mg PRN - knee discomfort (Patient reported taking OTC!)

Follow-up & Warning Instructions:
- Follow-up with Cardiology in 7 days with repeat Potassium, Creatinine, and INR.
- Avoid OTC NSAIDs such as ibuprofen or diclofenac while on warfarin and ramipril.
- Return immediately if chest pain, worsening shortness of breath, black stools, or rapid weight gain > 2 kg in 3 days.
- Limit sodium intake below 2g/day and monitor daily morning weight.""",
    },
    {
        "filename": "discharge_post_stent_diabetes.pdf",
        "title": "APOLLO METRO HEART & DIABETES INSTITUTE",
        "subtitle": "Discharge & Medication Reconciliation  |  Synthetic Demo Record",
        "body": """Patient Name: Meena Subramanian | Age/Sex: 61 / Female
Diagnosis: Post-PCI Drug-Eluting Stent (LAD) & Type 2 Diabetes Mellitus
Allergies: Penicillin

Discharge Vitals:
BP: 132/80 mmHg   HR: 72 bpm   RR: 16 /min   SpO2: 97%   Temp: 36.7 C

Key Labs:
HbA1c: 8.6 %
Fasting Glucose: 168 mg/dL
eGFR: 28 mL/min
Creatinine: 2.15 mg/dL
LDL: 112 mg/dL
Potassium: 4.5 mmol/L

Active Prescription:
1. Clopidogrel 75mg OD (Morning) - antiplatelet stent protection
2. Aspirin 75mg OD (Morning) - antiplatelet
3. Omeprazole 20mg OD (Morning) - stomach protection
4. Atorvastatin 80mg HS (0-0-1 Night) - cholesterol lowering
5. Metformin 1000mg BID (1-0-1) - diabetes control

Follow-up & Warning Instructions:
- Urgent renal review required before continuing Metformin at eGFR < 30.
- Verify gastroprotection choice with cardiology (Clopidogrel + Omeprazole interaction check).
- Return immediately for chest pressure, sweating, unusual bleeding, or fainting.
- Keep strict medication adherence; never skip dual antiplatelet therapy without cardiologist order.""",
    },
    {
        "filename": "discharge_pneumonia_recovery.pdf",
        "title": "NATIONAL RESPIRATORY CARE CENTRE",
        "subtitle": "Inpatient Discharge & Home Recovery Plan  |  Synthetic Demo Record",
        "body": """Patient Name: Aarav Deshmukh | Age/Sex: 54 / Male
Diagnosis: Community-Acquired Pneumonia Recovery
Allergies: None

Discharge Vitals:
BP: 124/78 mmHg   HR: 80 bpm   RR: 17 /min   SpO2: 96%   Temp: 37.0 C

Discharge Labs:
Creatinine: 0.92 mg/dL
eGFR: 86 mL/min
Potassium: 4.1 mmol/L
Hemoglobin: 13.6 g/dL

Discharge Prescription:
1. Amoxicillin 500mg TID (1-1-1) - complete 5 more days
2. Paracetamol 500mg PRN - fever/pain relief (max 4 doses/day)
3. Pantoprazole 40mg OD (Morning) - gastric support

Follow-up & Warning Instructions:
- Follow-up with Pulmonology in 7 days and repeat chest X-ray if cough persists.
- Monitor oxygen saturation twice daily; report any SpO2 drop below 94% or breathing rate above 21/min.
- Maintain good oral hydration and gentle short indoor walks daily.""",
    },
]


def generate_sample_pdfs(output_dir: Path | str = "sample_documents") -> list[str]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    created: list[str] = []

    for item in SAMPLE_DOCS:
        pdf_path = out / item["filename"]
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)  # A4

        # Header banner
        page.draw_rect(fitz.Rect(0, 0, 595, 88), color=None, fill=(0.05, 0.29, 0.43))
        page.insert_text((38, 40), item["title"], fontsize=14, fontname="helv", color=(1, 1, 1))
        page.insert_text((38, 62), item["subtitle"], fontsize=9.5, fontname="helv", color=(0.82, 0.92, 0.97))

        # Body text
        y = 118
        for line in item["body"].splitlines():
            stripped = line.strip()
            if not stripped:
                y += 10
                continue
            is_heading = stripped.endswith(":") and not stripped.startswith("-")
            if is_heading:
                page.draw_line((38, y + 3), (557, y + 3), color=(0.8, 0.87, 0.91), width=0.8)
                page.insert_text((38, y), stripped, fontsize=10.5, fontname="hebo", color=(0.06, 0.26, 0.38))
                y += 18
            else:
                page.insert_text((44, y), stripped, fontsize=9.8, fontname="helv", color=(0.13, 0.17, 0.22))
                y += 16

        # Footer disclaimer
        page.draw_line((38, 795), (557, 795), color=(0.85, 0.88, 0.92), width=0.6)
        page.insert_text(
            (38, 812),
            "SYNTHETIC HACKATHON DEMO DOCUMENT — Generated by SwasthyaSetu AI for RxLens PDF extraction testing.",
            fontsize=7.8,
            fontname="helv",
            color=(0.45, 0.52, 0.58),
        )

        doc.save(str(pdf_path))
        doc.close()
        created.append(str(pdf_path))
    return created


if __name__ == "__main__":
    files = generate_sample_pdfs()
    print(f"Generated {len(files)} sample PDFs:", files)
