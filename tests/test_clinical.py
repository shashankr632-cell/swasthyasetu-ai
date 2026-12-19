from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from app.benchmark import run_synthetic_benchmark
from app.clinical_engine import compute_news2, evaluate_patient_risk, score_asha_screening
from app.drug_safety import analyze_labs_plain_language, check_medication_safety, parse_clinical_document
from app.generate_samples import generate_sample_pdfs
from app.main import app
from app.rag_engine import answer_health_query, check_emergency_guardrail, detect_language, run_guided_triage


class ClinicalEngineTests(unittest.TestCase):
    def test_news2_normal_baseline(self) -> None:
        res = compute_news2(
            {
                "respiratory_rate": 16,
                "spo2": 98,
                "on_supplemental_o2": False,
                "systolic_bp": 122,
                "heart_rate": 72,
                "temperature_c": 36.8,
                "consciousness": "A",
            }
        )
        self.assertEqual(res["total"], 0)
        self.assertEqual(res["tier"], "Baseline")

    def test_news2_critical_deterioration(self) -> None:
        res = compute_news2(
            {
                "respiratory_rate": 26,
                "spo2": 90,
                "on_supplemental_o2": True,
                "systolic_bp": 94,
                "heart_rate": 124,
                "temperature_c": 39.2,
                "consciousness": "C",
            }
        )
        self.assertGreaterEqual(res["total"], 7)
        self.assertEqual(res["tier"], "Critical")

    def test_copd_scale2_allows_target_spo2_90(self) -> None:
        res = compute_news2(
            {
                "respiratory_rate": 18,
                "spo2": 90,
                "on_supplemental_o2": False,
                "systolic_bp": 126,
                "heart_rate": 78,
                "temperature_c": 36.7,
                "consciousness": "A",
            },
            copd_scale2=True,
        )
        self.assertEqual(res["total"], 0)

    def test_drug_safety_detects_triple_whammy_and_labs(self) -> None:
        alerts = check_medication_safety(
            ["warfarin", "ramipril", "furosemide", "ibuprofen", "metformin"],
            labs={"egfr": 26, "potassium": 5.5, "inr": 3.8},
        )
        rule_ids = {a["rule_id"] for a in alerts}
        self.assertIn("DDI-001", rule_ids)
        self.assertIn("DDI-TW", rule_ids)
        self.assertIn("DLAB-001", rule_ids)
        self.assertIn("DLAB-004", rule_ids)
        self.assertIn("DLAB-005", rule_ids)

    def test_document_parser_extracts_structured_data(self) -> None:
        sample = """
        Diagnosis: Post-PCI Stent
        eGFR: 28 mL/min
        Potassium: 5.3 mmol/L
        1. Clopidogrel 75mg OD Morning
        2. Omeprazole 20mg OD Morning
        3. Metformin 1000mg BID
        """
        parsed = parse_clinical_document(sample)
        self.assertEqual(parsed["summary"]["meds_found"], 3)
        self.assertEqual(parsed["labs"]["egfr"], 28.0)
        self.assertGreaterEqual(parsed["summary"]["critical_or_high"], 2)

    def test_emergency_guardrail_triggers(self) -> None:
        g = check_emergency_guardrail("I have sudden chest pressure and sweating")
        self.assertTrue(g["triggered"])
        ans = answer_health_query("I have sudden chest pressure and sweating", language="en")
        self.assertEqual(ans["mode"], "Deterministic Emergency Override")

    def test_benchmark_100_percent_on_seeded_suite(self) -> None:
        bench = run_synthetic_benchmark()
        self.assertEqual(bench["passed_cases"], bench["total_cases"])
        self.assertEqual(bench["metrics"]["sensitivity"], 100.0)

    def test_api_end_to_end(self) -> None:
        generate_sample_pdfs("sample_documents")
        with TestClient(app) as client:
            self.assertEqual(client.get("/api/health").status_code, 200)
            self.assertEqual(client.get("/").status_code, 200)
            dash = client.get("/api/dashboard").json()
            self.assertGreaterEqual(dash["kpis"]["total_patients"], 4)

            pid = dash["patients"][0]["id"]
            handoff = client.get(f"/api/patients/{pid}/handoff")
            self.assertEqual(handoff.status_code, 200)
            self.assertIn("soap", handoff.json())

            cand = client.post(
                "/api/safety/check-candidate",
                json={"patient_id": "PT-101", "candidate_drug": "Ibuprofen"},
            )
            self.assertEqual(cand.status_code, 200)
            self.assertEqual(cand.json()["verdict"], "unsafe")

            pdf_res = client.post("/api/samples/discharge_post_stent_diabetes.pdf/parse")
            self.assertEqual(pdf_res.status_code, 200)
            self.assertGreaterEqual(pdf_res.json()["summary"]["meds_found"], 4)

            import base64
            from pathlib import Path
            raw_pdf = Path("sample_documents/discharge_cardiac_warfarin.pdf").read_bytes()
            up_res = client.post(
                "/api/rxlens/parse-file",
                json={
                    "filename": "discharge_cardiac_warfarin.pdf",
                    "content_base64": "data:application/pdf;base64," + base64.b64encode(raw_pdf).decode("ascii"),
                },
            )
            self.assertEqual(up_res.status_code, 200)
            self.assertGreaterEqual(up_res.json()["summary"]["critical_or_high"], 2)

            bench = client.get("/api/benchmark/run")
            self.assertEqual(bench.status_code, 200)
            self.assertEqual(bench.json()["metrics"]["accuracy"], 100.0)

            labs_res = client.get("/api/patients/PT-101/labs/analysis?lang=kn")
            self.assertEqual(labs_res.status_code, 200)
            self.assertGreaterEqual(len(labs_res.json()["history"]), 3)
            self.assertGreaterEqual(labs_res.json()["abnormal_count"], 2)

            gt_res = client.post(
                "/api/assistant/guided-triage",
                json={
                    "patient_id": "PT-103",
                    "chief_symptom": "Fever",
                    "duration_days": 4,
                    "severity": "moderate",
                    "fever_c": 38.7,
                    "follow_ups": ["persistent_vomiting"],
                    "language": "kn",
                    "save_to_patient": True,
                },
            )
            self.assertEqual(gt_res.status_code, 200)
            self.assertEqual(gt_res.json()["tier_code"], "phc")
            self.assertEqual(gt_res.json()["saved_to_patient"], "PT-103")

            asha_dash = client.get("/api/asha/dashboard")
            self.assertEqual(asha_dash.status_code, 200)
            self.assertEqual(len(asha_dash.json()["priority_top3"]), 3)
            self.assertGreaterEqual(asha_dash.json()["kpis"]["total_households"], 5)

            reg = client.post(
                "/api/asha/households",
                json={
                    "name": "Gowramma K",
                    "age": 27,
                    "sex": "Female",
                    "village": "Mandya West",
                    "category": "pregnant",
                    "language": "kn",
                    "pregnancy_status": "pregnant",
                    "pregnancy_weeks": 31,
                    "systolic_bp": 152,
                    "diastolic_bp": 96,
                    "symptoms": ["headache_vision"],
                },
            )
            self.assertEqual(reg.status_code, 200)
            self.assertEqual(reg.json()["screening"]["risk_level"], "High")
            hid = reg.json()["id"]

            ref = client.post(f"/api/asha/households/{hid}/refer-doctor")
            self.assertEqual(ref.status_code, 200)
            self.assertEqual(ref.json()["status"], "referred")
            new_pid = ref.json()["patient_id"]
            pt_bundle = client.get(f"/api/patients/{new_pid}")
            self.assertEqual(pt_bundle.status_code, 200)

            # New ASHA 4 features: Kit Stock, Outbreak Flag, Referral Slip, Monthly Report + CSV
            kit = client.get("/api/asha/kit").json()
            self.assertGreaterEqual(len(kit), 6)
            upd_kit = client.post("/api/asha/kit/KIT-ORS/update", json={"qty": 2})
            self.assertEqual(upd_kit.status_code, 200)
            ors = next(k for k in upd_kit.json() if k["id"] == "KIT-ORS")
            self.assertEqual(ors["qty"], 2)
            self.assertTrue(ors["low_stock"])

            slip = client.get(f"/api/asha/households/{hid}/referral-slip")
            self.assertEqual(slip.status_code, 200)
            self.assertIn("REFERRAL SLIP", slip.json()["slip_text"])
            self.assertIn("https://wa.me/", slip.json()["whatsapp_url"])

            ob = client.post(
                "/api/asha/outbreak-flag",
                json={"village": "Keregodi Hamlet", "flag_type": "fever_cluster", "cases_count": 3, "notes": "Suspected dengue"},
            )
            self.assertEqual(ob.status_code, 200)
            self.assertIn("Fever / Dengue", ob.json()["label"])

            rep = client.get("/api/asha/monthly-report")
            self.assertEqual(rep.status_code, 200)
            self.assertGreater(rep.json()["summary"]["estimated_incentive_inr"], 0)
            csv_res = client.get("/api/asha/monthly-report.csv")
            self.assertEqual(csv_res.status_code, 200)
            self.assertIn("TOTAL (DEMO ESTIMATE)", csv_res.text)

            # Auth login / invalid login / register (use fresh email per test run)
            from app.database import init_db
            init_db(reset=True)
            bad_login = client.post("/api/auth/login", json={"email": "doctor@swasthyasetu.in", "password": "wrong"})
            self.assertEqual(bad_login.status_code, 401)
            ok_login = client.post("/api/auth/login", json={"email": "asha@swasthyasetu.in", "password": "demo123", "role": "asha"})
            self.assertEqual(ok_login.status_code, 200)
            self.assertEqual(ok_login.json()["user"]["role"], "asha")
            reg_user = client.post(
                "/api/auth/register",
                json={"name": "Test Nurse", "email": "nurse.test@swasthyasetu.in", "password": "pass1234", "role": "asha", "language": "kn"},
            )
            self.assertEqual(reg_user.status_code, 200)
            self.assertEqual(reg_user.json()["user"]["language"], "kn")
            dup_user = client.post(
                "/api/auth/register",
                json={"name": "Dup Nurse", "email": "nurse.test@swasthyasetu.in", "password": "pass1234", "role": "asha", "language": "kn"},
            )
            self.assertEqual(dup_user.status_code, 400)

            # New patient account gets their OWN private record (not another patient's!)
            pat_reg = client.post(
                "/api/auth/register",
                json={"name": "Shashank R", "email": "shashank.private@example.com", "password": "pass1234", "role": "patient", "language": "kn"},
            )
            self.assertEqual(pat_reg.status_code, 200)
            own_pid = pat_reg.json()["user"]["patient_id"]
            self.assertTrue(own_pid.startswith("PT-"))
            self.assertNotEqual(own_pid, "PT-101")
            own_bundle = client.get(f"/api/patients/{own_pid}")
            self.assertEqual(own_bundle.status_code, 200)
            self.assertEqual(own_bundle.json()["patient"]["name"], "Shashank R")

            # Demo patient login links to PT-101
            demo_pat = client.post("/api/auth/login", json={"email": "patient@swasthyasetu.in", "password": "demo123", "role": "patient"})
            self.assertEqual(demo_pat.status_code, 200)
            self.assertEqual(demo_pat.json()["user"]["patient_id"], "PT-101")

            # Personal profile update & appointments CRUD
            prof = client.post(
                f"/api/patients/{own_pid}/profile",
                json={"age": 24, "sex": "Male", "condition": "Fitness & BP Monitoring", "allergies": ["Sulfa"], "comorbidities": []},
            )
            self.assertEqual(prof.status_code, 200)
            self.assertEqual(prof.json()["patient"]["age"], 24)
            self.assertEqual(prof.json()["patient"]["allergies"], ["Sulfa"])

            appt = client.post(
                f"/api/patients/{own_pid}/appointments",
                json={"doctor_name": "Dr. Ananya Sharma", "clinic": "Mandya PHC", "appt_date": "2026-12-25", "appt_time": "10:30", "reason": "Routine follow-up"},
            )
            self.assertEqual(appt.status_code, 200)
            aid = appt.json()["id"]
            self.assertEqual(len(appt.json()["appointments"]), 1)
            del_ap = client.delete(f"/api/appointments/{aid}")
            self.assertEqual(del_ap.status_code, 200)
            self.assertEqual(len(client.get(f"/api/patients/{own_pid}/appointments").json()), 0)

            # Visual Pill-Box add pill & schedule + delete + safety check trigger
            add_med = client.post(
                f"/api/patients/{own_pid}/medications",
                json={"name": "Vitamin D3", "dose": "60000 IU", "schedule": ["Morning", "Night"], "purpose": "Bone strength"},
            )
            self.assertEqual(add_med.status_code, 200)
            meds_list = add_med.json()["patient"]["medications"]
            self.assertEqual(len(meds_list), 1)
            self.assertEqual(meds_list[0]["name"], "Vitamin D3")
            self.assertEqual(meds_list[0]["schedule"], ["Morning", "Night"])
            self.assertEqual(meds_list[0]["frequency"], "BID")

            del_med = client.delete(f"/api/patients/{own_pid}/medications/0")
            self.assertEqual(del_med.status_code, 200)
            self.assertEqual(len(del_med.json()["patient"]["medications"]), 0)

            # Pill stock-out auto-decrement on toggle + restore on untoggle
            add_st = client.post(
                f"/api/patients/{own_pid}/medications",
                json={"name": "Metformin", "dose": "500 mg", "schedule": ["Morning"], "stock_left": 4},
            )
            self.assertEqual(add_st.status_code, 200)
            t1 = client.post(f"/api/patients/{own_pid}/medications/0/toggle", json={"taken_today": True})
            self.assertEqual(t1.json()["patient"]["medications"][0]["stock_left"], 3)
            t2 = client.post(f"/api/patients/{own_pid}/medications/0/toggle", json={"taken_today": False})
            self.assertEqual(t2.json()["patient"]["medications"][0]["stock_left"], 4)

            # Indian Diet Coach (multilingual) & Smart Doctor Questions
            diet_kn = client.get("/api/patients/PT-101/diet-plan?lang=kn")
            self.assertEqual(diet_kn.status_code, 200)
            self.assertGreaterEqual(len(diet_kn.json()["eat_more"]), 2)
            dq = client.get("/api/patients/PT-101/doctor-questions")
            self.assertEqual(dq.status_code, 200)
            self.assertGreaterEqual(len(dq.json()["questions"]), 2)
            self.assertIn("esanjeevani", dq.json()["esanjeevani_url"])

            # Family Member Companion toggle under same user login
            uid = pat_reg.json()["user"]["id"]
            add_fm = client.post(
                f"/api/users/{uid}/family",
                json={"name": "Amma", "relation": "Mother", "age": 56, "sex": "Female", "condition": "BP"},
            )
            self.assertEqual(add_fm.status_code, 200)
            fam = client.get(f"/api/users/{uid}/family?primary_patient_id={own_pid}").json()
            self.assertEqual(len(fam), 2)
            self.assertEqual(fam[0]["relation"], "Me")
            self.assertEqual(fam[1]["relation"], "Mother")

            # New 7-feature endpoints
            hc = client.get("/api/patients/PT-101/health-card")
            self.assertEqual(hc.status_code, 200)
            self.assertTrue(hc.json()["abha_id"].count("-") == 3)
            self.assertIn("<svg", hc.json()["qr_svg"])

            cg = client.get("/api/patients/PT-101/caregiver-alert?lang=kn")
            self.assertEqual(cg.status_code, 200)
            self.assertIn("https://wa.me/", cg.json()["whatsapp_url"])

            # Save custom caregiver WhatsApp number (10-digit -> +91 normalized)
            save_cg = client.post(
                "/api/patients/PT-101/caregiver",
                json={"caregiver_name": "Anita Kulkarni", "caregiver_phone": "9876543210"},
            )
            self.assertEqual(save_cg.status_code, 200)
            self.assertEqual(save_cg.json()["caregiver_phone"], "+91 98765 43210")
            cg2 = client.get("/api/patients/PT-101/caregiver-alert?lang=en")
            self.assertIn("https://wa.me/919876543210?text=", cg2.json()["whatsapp_url"])
            self.assertEqual(cg2.json()["caregiver_name"], "Anita Kulkarni")

            # Auto tablet-time reminder schedule + trigger + due-check test
            rem_save = client.post(
                "/api/patients/PT-101/reminders",
                json={
                    "enabled": True,
                    "morning_time": "08:30",
                    "afternoon_time": "14:00",
                    "night_time": "21:15",
                    "language": "kn",
                },
            )
            self.assertEqual(rem_save.status_code, 200)
            self.assertEqual(rem_save.json()["morning_time"], "08:30")

            rem_test = client.post(
                "/api/patients/PT-101/reminders/test",
                json={"slot": "Morning", "language": "kn"},
            )
            self.assertEqual(rem_test.status_code, 200)
            self.assertIn("https://wa.me/919876543210?text=", rem_test.json()["whatsapp_url"])
            self.assertGreaterEqual(len(rem_test.json()["settings"]["logs"]), 1)

            from datetime import datetime
            from app.reminder_service import check_due_reminders
            fired = check_due_reminders(datetime(2026, 12, 19, 8, 30))
            self.assertTrue(any(f["patient_id"] == "PT-101" and f["slot"] == "Morning" for f in fired))
            # Duplicate protection: same minute on same date does not double-send!
            fired_again = check_due_reminders(datetime(2026, 12, 19, 8, 30))
            self.assertFalse(any(f["patient_id"] == "PT-101" and f["slot"] == "Morning" for f in fired_again))

            em = client.get("/api/emergency/facilities?lat=12.52&lng=76.89")
            self.assertEqual(em.status_code, 200)
            self.assertGreaterEqual(len(em.json()["facilities"]), 3)
            self.assertIn("12.5200", em.json()["maps_url"])

            hs = client.get("/api/analytics/village-hotspots")
            self.assertEqual(hs.status_code, 200)
            self.assertGreaterEqual(hs.json()["total_villages"], 3)
            self.assertGreaterEqual(hs.json()["red_hotspots"], 1)

            # OpenCV enhance-scan endpoint with synthetic image
            import cv2, numpy as np
            blank = np.full((120, 200, 3), 240, dtype=np.uint8)
            cv2.putText(blank, "Hb 9.2", (15, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (20, 20, 20), 2)
            ok, buf = cv2.imencode(".png", blank)
            self.assertTrue(ok)
            enh = client.post(
                "/api/rxlens/enhance-scan",
                json={"filename": "test.png", "content_base64": "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode("ascii")},
            )
            self.assertEqual(enh.status_code, 200)
            self.assertTrue(enh.json()["enhanced_image"].startswith("data:image/png;base64,"))

    def test_kannada_detection_and_telemanas_guardrail(self) -> None:
        self.assertEqual(detect_language("ನನಗೆ ಜ್ವರ 3 ದಿನಗಳಿಂದ ಇದೆ"), "kn")
        self.assertEqual(detect_language("मुझे सीने में दर्द है"), "hi")
        self.assertEqual(detect_language("எனக்கு காய்ச்சல் உள்ளது"), "ta")
        g = check_emergency_guardrail("I feel suicidal and want to end my life")
        self.assertTrue(g["triggered"])
        self.assertIn("14416", g["hotline"])

    def test_guided_triage_structured_tiers(self) -> None:
        home = run_guided_triage("Fever", duration_days=1, severity="mild", fever_c=37.6, follow_ups=[], language="kn")
        self.assertEqual(home["tier_code"], "home")
        phc = run_guided_triage("Fever", duration_days=4, severity="moderate", fever_c=38.6, follow_ups=["persistent_vomiting"], language="en")
        self.assertEqual(phc["tier_code"], "phc")
        emg = run_guided_triage("Shortness of breath", duration_days=2, severity="severe", follow_ups=["breathing_difficulty"], language="hi")
        self.assertEqual(emg["tier_code"], "emergency")

    def test_lab_explainer_multilingual_and_connected_qa(self) -> None:
        rows = analyze_labs_plain_language({"hemoglobin": 9.2, "egfr": 28}, language="kn")
        hb = next(r for r in rows if r["key"] == "hemoglobin")
        self.assertEqual(hb["status"], "Low")
        self.assertIn("ಹಿಮೋಗ್ಲೋಬಿನ್", hb["explanation"])
        ans = answer_health_query(
            "Is my hemoglobin low?",
            language="en",
            patient={"name": "Test Pt", "age": 55, "condition": "Anemia", "labs": {"hemoglobin": 9.2}, "medications": [], "allergies": [], "comorbidities": []},
            evaluation={"news2": {"total": 0, "tier": "Baseline"}, "risk_score": 15, "risk_level": "Stable", "escalation_advice": "Follow up.", "latest_vitals": {"spo2": 98, "consciousness": "A", "heart_rate": 76}},
        )
        self.assertTrue(ans["lab_connected"])
        self.assertIn("9.2", ans["answer"])

    def test_asha_preeclampsia_and_low_risk_screening(self) -> None:
        high = score_asha_screening(
            systolic_bp=150,
            diastolic_bp=96,
            blood_sugar=148,
            pregnancy_status="pregnant",
            symptoms=["headache_vision", "swelling"],
            age=26,
            language="kn",
        )
        self.assertEqual(high["risk_level"], "High")
        self.assertEqual(high["action_code"], "emergency")
        self.assertIn("108", high["action"])

        low = score_asha_screening(
            systolic_bp=118,
            diastolic_bp=76,
            blood_sugar=102,
            pregnancy_status="none",
            symptoms=[],
            age=32,
            language="en",
        )
        self.assertEqual(low["risk_level"], "Low")
        self.assertEqual(low["action_code"], "home")

    def test_chatbot_explicit_language_request(self) -> None:
        pt = {"name": "Test Pt", "age": 55, "condition": "Anemia", "labs": {"hemoglobin": 9.1}, "medications": [], "allergies": [], "comorbidities": []}
        ev = {"news2": {"total": 0, "tier": "Baseline"}, "risk_score": 15, "risk_level": "Stable", "escalation_advice": "Follow up.", "latest_vitals": {"spo2": 98, "consciousness": "A", "heart_rate": 76}}
        kn = answer_health_query("Is my hemoglobin low? Explain in Kannada", language="en", patient=pt, evaluation=ev)
        self.assertEqual(kn["detected_language"], "kn")
        self.assertIn("ಹಿಮೋಗ್ಲೋಬಿನ್", kn["answer"])

        hi = answer_health_query("Is my hemoglobin low? Explain in Hindi", language="en", patient=pt, evaluation=ev)
        self.assertEqual(hi["detected_language"], "hi")
        self.assertIn("हीमोग्लोबिन", hi["answer"])

    def test_qr_versions_1_through_10_decode_with_opencv(self) -> None:
        import cv2, numpy as np
        from app.qr_svg import _build_matrix

        det = cv2.QRCodeDetector()
        for length in (10, 24, 42, 68, 95, 120, 145, 175, 210, 250):
            txt = ("ABHA:91-1234-5678-9012|" + "X" * length)[:length]
            grid = _build_matrix(txt)
            n = len(grid)
            q, s = 4, 6
            img = np.full(((n + q * 2) * s, (n + q * 2) * s), 255, dtype=np.uint8)
            for r in range(n):
                for c in range(n):
                    if grid[r][c]:
                        img[(r + q) * s : (r + q + 1) * s, (c + q) * s : (c + q + 1) * s] = 0
            dec, _, _ = det.detectAndDecode(img)
            self.assertEqual(dec, txt, f"Failed QR decode for len={length} (size={n})")

    def test_evaluate_risk_escalates_on_drift(self) -> None:
        checkins = [
            {"day_number": 1, "respiratory_rate": 16, "spo2": 98, "on_supplemental_o2": False, "systolic_bp": 122, "heart_rate": 72, "temperature_c": 36.7, "consciousness": "A", "adherence_taken": 4, "adherence_total": 4, "symptoms": []},
            {"day_number": 4, "respiratory_rate": 23, "spo2": 92, "on_supplemental_o2": False, "systolic_bp": 150, "heart_rate": 112, "temperature_c": 38.4, "consciousness": "A", "adherence_taken": 2, "adherence_total": 4, "symptoms": ["shortness_of_breath"]},
        ]
        ev = evaluate_patient_risk({"name": "Demo", "discharge_day": 4, "comorbidities": ["Heart Failure"], "labs": {}}, checkins, [])
        self.assertIn(ev["risk_level"], ("Elevated", "Critical"))
        self.assertGreaterEqual(len(ev["trends"]["signals"]), 3)


if __name__ == "__main__":
    unittest.main()
