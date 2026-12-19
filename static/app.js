(() => {
  "use strict";

  const TAB_META = {
    triage: ["Clinician Triage Queue", "Post-discharge deterioration monitoring & ASHA referrals prioritized by risk"],
    asha: ["ASHA Worker Field View", "Rural household registration, voice-guided screening, ANC/vaccine follow-ups & offline sync"],
    patient: ["Patient Recovery Companion", "Daily 60-second check-in, trend drift detection & explainable risk scoring"],
    rxlens: ["RxLens & Medication Safety", "PDF discharge summary extraction, drug–drug/lab alerts & OTC safety screening"],
    assistant: ["Multilingual Voice Care Guide", "Safety-gated health information grounded in verified clinical guidelines"],
    handoff: ["1-Page Physician Handoff Brief", "Structured SOAP clinical summary ready for OPD, tele-consult, or ER visit"],
    lab: ["AI Architecture & Validation Lab", "Hybrid deterministic + RAG pipeline, synthetic clinical benchmarks & audit log"],
  };

  const SYMPTOM_OPTIONS = [
    ["shortness_of_breath", "Shortness of breath"],
    ["chest_pain", "Chest pain / pressure"],
    ["leg_swelling", "Leg / ankle swelling"],
    ["dizziness", "Dizziness"],
    ["high_fever", "High fever"],
    ["wound_redness", "Wound redness / pus"],
    ["confusion", "New confusion"],
    ["severe_bleeding", "Unusual bleeding"],
    ["low_urine", "Low urine output"],
    ["nausea", "Persistent nausea"],
    ["fatigue", "Severe fatigue"],
    ["stroke_signs", "Face droop / slurred speech"],
  ];

  const FOLLOW_UP_OPTIONS = [
    ["breathing_difficulty", "Breathing difficulty"],
    ["chest_pain", "Chest pain / pressure"],
    ["severe_bleeding", "Unusual bleeding"],
    ["confusion", "Confusion / drowsy"],
    ["persistent_vomiting", "Persistent vomiting"],
    ["reduced_urine", "Reduced urine"],
    ["dizzy_standing", "Dizzy when standing"],
    ["wound_pus", "Wound pus / spreading redness"],
    ["worsening_swelling", "Leg / ankle swelling"],
    ["rash_bleeding_spots", "Rash / bleeding spots"],
    ["unable_to_drink", "Unable to keep fluids"],
    ["blood_in_stool", "Blood in stool"],
  ];

  const ASHA_SYMPTOMS = [
    ["headache_vision", "Headache / blurred vision"],
    ["swelling", "Face / leg swelling"],
    ["heavy_bleeding", "Heavy / vaginal bleeding"],
    ["breathing_difficulty", "Breathing difficulty"],
    ["chest_pain", "Chest pain"],
    ["high_fever", "Fever > 2 days"],
    ["severe_weakness", "Weakness / pale eyes"],
    ["diarrhea", "Diarrhea / vomiting"],
    ["reduced_fetal_movement", "Low baby movement"],
    ["convulsions", "Fits / convulsions"],
    ["cough", "Cough > 2 weeks"],
    ["confusion", "Confusion"],
  ];

  const ASHA_OFFLINE_KEY = "swasthyasetu_asha_offline_queue";

  const state = {
    dashboard: null,
    activePatientId: null,
    activeBundle: null,
    activeTab: "triage",
    activeRole: "doctor",
    riskFilter: "all",
    chartMetric: "spo2",
    selectedSymptoms: new Set(),
    gtFollowUps: new Set(),
    ashaSymptoms: new Set(),
    ashaData: null,
    ashaFilter: "all",
    ashaOffline: false,
    lastParsedRx: null,
    language: "en",
    labLang: "en",
    labData: null,
    labTrendKey: "",
    chatHistory: [],
    samples: [],
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function toast(message, type = "") {
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    $("#toastContainer").appendChild(el);
    setTimeout(() => el.remove(), 3400);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, opts);
    if (!res.ok) {
      let msg = `Request failed (${res.status})`;
      try {
        const err = await res.json();
        msg = err.detail || msg;
      } catch (_) {}
      if (res.status === 404 && String(msg).toLowerCase() === "not found" && String(url).startsWith("/api/")) {
        msg = "Older server is still running on port 8000 (missing new API route). Stop the old terminal (Ctrl+C), run python run.py again, and refresh.";
      }
      throw new Error(msg);
    }
    return res.json();
  }

  function badgeClass(level) {
    const l = String(level || "").toLowerCase();
    if (l === "critical" || l === "red") return "badge-red";
    if (l === "elevated" || l === "high" || l === "moderate" || l === "amber") return "badge-amber";
    return "badge-green";
  }

  const ROLE_TABS = {
    doctor: ["triage", "patient", "rxlens", "handoff", "lab"],
    asha: ["asha", "rxlens", "assistant"],
    patient: ["patient", "rxlens", "assistant"],
  };

  const ROLE_DEFAULT_TAB = {
    doctor: "triage",
    asha: "asha",
    patient: "patient",
  };

  const SESSION_KEY = "swasthyasetu_session";
  const LANG_KEY = "swasthyasetu_lang";

  function t(key, fallback = "") {
    const dict = (window.I18N && window.I18N[state.language]) || (window.I18N && window.I18N.en) || {};
    return dict[key] || (window.I18N?.en?.[key]) || fallback || key;
  }

  function applyLanguage(lang, announce = false) {
    if (!["en", "kn", "hi", "ta"].includes(lang)) lang = "en";
    state.language = lang;
    state.labLang = lang;
    localStorage.setItem(LANG_KEY, lang);
    document.documentElement.lang = lang;

    $$("[data-i18n]").forEach((el) => {
      const val = t(el.dataset.i18n);
      if (val) el.textContent = val;
    });
    $$("[data-i18n-placeholder]").forEach((el) => {
      const val = t(el.dataset.i18nPlaceholder);
      if (val) el.setAttribute("placeholder", val);
    });

    if ($("#globalLangSelect")) $("#globalLangSelect").value = lang;
    if ($("#authLangSelect")) $("#authLangSelect").value = lang;
    if ($("#ashaLangSelect")) $("#ashaLangSelect").value = lang;
    $$("#langSwitch .pill").forEach((b) => b.classList.toggle("active", b.dataset.lang === lang));
    $$("#labLangSwitch .pill").forEach((b) => b.classList.toggle("active", b.dataset.llang === lang));

    // Update page title/subtitle in current language
    const isDocPatientTab = state.activeTab === "patient" && state.activeRole === "doctor";
    const titleKey = isDocPatientTab ? "tab_patient_doc_title" : `tab_${state.activeTab}_title`;
    const subKey = isDocPatientTab ? "tab_patient_doc_sub" : `tab_${state.activeTab}_sub`;
    if (t(titleKey, "") !== titleKey) $("#pageTitle").textContent = t(titleKey);
    if (t(subKey, "") !== subKey) $("#pageSubtitle").textContent = t(subKey);
    const patNavSpan = $('.nav-item[data-tab="patient"] span');
    if (patNavSpan) {
      patNavSpan.textContent = state.activeRole === "doctor" ? t("nav_patient_doc", "Patient Vitals") : t("nav_patient", "My Recovery");
    }

    // Update dynamic user badge role text
    if (state.user) updateUserBadge(state.user);
    if ($("#sidebarPortalLabel")) {
      const r = state.activeRole || "doctor";
      $("#sidebarPortalLabel").textContent =
        r === "asha" ? t("role_asha_full") : r === "patient" ? t("role_patient") : t("role_doctor");
    }
    if ($("#selectedPortalBadge")) {
      const r = state.authRole || "doctor";
      $("#selectedPortalBadge").textContent =
        r === "asha" ? t("role_asha_full") : r === "patient" ? t("role_patient") : t("role_doctor");
    }

    // Refresh auth submit label based on mode
    const authSubmit = $("#authSubmitBtn");
    if (authSubmit) {
      authSubmit.textContent = state.authMode === "register" ? t("auth_signup_btn") : t("auth_signin_btn");
    }

    // Re-sync offline label
    if ($("#ashaNetLabel")) {
      $("#ashaNetLabel").textContent = state.ashaOffline ? t("asha_offline") : t("asha_online");
    }

    if (state.activePatientId) {
      loadLabAnalysis();
      loadCaregiverAlert();
      loadIndianDietPlan();
    }
    if (state.activeTab === "triage") loadVillageHotspots();
    if (state.activeTab === "assistant") loadEmergencyFacilities();
    if (!$("#chatMessages")?.querySelector(".msg.user")) {
      addWelcomeMessage();
    }
    if (announce) {
      const label = { en: "English", kn: "ಕನ್ನಡ", hi: "हिंदी", ta: "தமிழ்" }[lang] || lang;
      toast(`Language switched to ${label}`);
    }
  }

  function applyRoleScoping(role) {
    const allowed = ROLE_TABS[role] || ROLE_TABS.doctor;
    $$(".nav-item").forEach((btn) => {
      const show = allowed.includes(btn.dataset.tab);
      btn.classList.toggle("role-hidden", !show);
    });
    // Strict role scoping for ALL elements marked with data-roles (including patient-only cards inside Doctor view)
    $$("[data-roles]").forEach((el) => {
      if (el.classList.contains("nav-item")) return;
      const roles = (el.dataset.roles || "").split(",").map((s) => s.trim());
      el.classList.toggle("role-hidden", !roles.includes(role));
    });
    // Rename shared tab nav item cleanly: "Patient Vitals" for Doctor, "My Recovery" for Patient
    const patNavSpan = $('.nav-item[data-tab="patient"] span');
    if (patNavSpan) {
      patNavSpan.textContent = role === "doctor" ? t("nav_patient_doc", "Patient Vitals") : t("nav_patient", "My Recovery");
    }
    // Strict privacy: Patient & ASHA never see the multi-patient selector dropdown
    const apWrap = $("#activePatientWrap");
    if (apWrap) apWrap.classList.toggle("role-hidden", role !== "doctor");
    const myChip = $("#myPatientChip");
    if (myChip) myChip.classList.toggle("role-hidden", role !== "patient");
  }

  function updateUserBadge(user) {
    const roleLabel = user.role === "asha" ? t("role_asha_full") : user.role === "patient" ? t("role_patient") : t("role_doctor");
    if ($("#userName")) $("#userName").textContent = user.is_guest ? t("guest_badge") : user.name;
    if ($("#userRoleSub")) $("#userRoleSub").textContent = roleLabel;
    if ($("#userAvatar")) $("#userAvatar").textContent = (user.name || roleLabel || "U").charAt(0).toUpperCase();
  }

  function showPortalStep1() {
    $("#portalSelectStep").style.display = "block";
    $("#authCredentialsStep").style.display = "none";
    $("#authError").style.display = "none";
  }

  function showAuthStep2(role) {
    state.authRole = role;
    state.authMode = "login";
    const roleLabel = role === "asha" ? t("role_asha_full") : role === "patient" ? t("role_patient") : t("role_doctor");
    const email = `${role}@swasthyasetu.in`;
    $("#selectedPortalBadge").textContent = roleLabel;
    $("#authPortalHeading").textContent = `${roleLabel} — ${t("auth_tab_signin")}`;
    $("#authEmail").value = email;
    $("#authPassword").value = "demo123";
    $("#authNameWrap").style.display = "none";
    $("#authName").required = false;
    $("#authSubmitBtn").textContent = t("auth_signin_btn");
    $("#authError").style.display = "none";
    $$(".auth-tab").forEach((x) => x.classList.toggle("active", x.dataset.authMode === "login"));
    const hint = $("#demoCredHint");
    if (hint) hint.innerHTML = `Demo: <strong>${esc(email)}</strong> / <strong>demo123</strong>`;
    $("#portalSelectStep").style.display = "none";
    $("#authCredentialsStep").style.display = "block";
  }

  async function enterPortal(user) {
    state.user = user;
    updateUserBadge(user);
    $("#authGate")?.classList.add("hidden");
    $("#appShell")?.classList.remove("portal-locked");

    // Lock Patient Portal strictly to this patient's own private record (+ their own family members)
    if (user.role === "patient") {
      const ownPid = user.patient_id || "PT-101";
      state.activePatientId = ownPid;
      state.primaryPatientId = ownPid;
      setRole("patient");
      await loadFamilyMembers(ownPid);
      await loadActivePatient(ownPid);
    } else {
      setRole(user.role || "doctor");
      if ($("#activePatientSelect") && state.activePatientId) {
        $("#activePatientSelect").value = state.activePatientId;
      }
    }

    if ($("#sidebarPortalLabel")) {
      const r = user.role || "doctor";
      $("#sidebarPortalLabel").textContent =
        r === "asha" ? t("role_asha_full") : r === "patient" ? t("role_patient") : t("role_doctor");
    }
  }

  function logoutToPortals() {
    localStorage.removeItem(SESSION_KEY);
    state.user = null;
    $("#appShell")?.classList.add("portal-locked");
    showPortalStep1();
    $("#authGate")?.classList.remove("hidden");
  }

  function openAuthGate() {
    logoutToPortals();
  }

  /* Navigation */
  function switchTab(tab) {
    state.activeTab = tab;
    $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    $$(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));

    const isDocPatientTab = tab === "patient" && state.activeRole === "doctor";
    const titleKey = isDocPatientTab ? "tab_patient_doc_title" : `tab_${tab}_title`;
    const subKey = isDocPatientTab ? "tab_patient_doc_sub" : `tab_${tab}_sub`;
    const [fbTitle, fbSub] = TAB_META[tab] || ["SwasthyaSetu AI", ""];
    $("#pageTitle").textContent = t(titleKey, fbTitle);
    $("#pageSubtitle").textContent = t(subKey, fbSub);

    const apWrap = $("#activePatientWrap");
    if (apWrap) apWrap.classList.toggle("role-hidden", state.activeRole !== "doctor");

    if (tab === "triage") loadVillageHotspots();
    if (tab === "asha") loadAshaDashboard();
    if (tab === "patient") {
      renderPillBox();
      renderWellnessGoals();
      renderMyProfileForm();
      renderMyDiary();
      loadMyAppointments();
      loadIndianDietPlan();
      loadDoctorQuestions();
      renderSymptomPhotos();
      loadCaregiverAlert();
      updateRiskSimulator();
    }
    if (tab === "assistant") loadEmergencyFacilities();
    if (tab === "handoff" && state.activePatientId) loadHandoff();
    if (tab === "lab") loadAudit();
  }

  function setRole(role) {
    state.activeRole = role;
    $$(".role-btn").forEach((b) => b.classList.toggle("active", b.dataset.role === role));
    if (state.user) {
      state.user.role = role;
      updateUserBadge(state.user);
      localStorage.setItem(SESSION_KEY, JSON.stringify(state.user));
    }
    applyRoleScoping(role);
    switchTab(ROLE_DEFAULT_TAB[role] || "triage");
  }

  function getOfflineQueue() {
    try {
      return JSON.parse(localStorage.getItem(ASHA_OFFLINE_KEY) || "[]");
    } catch (_) {
      return [];
    }
  }

  function setOfflineQueue(items) {
    localStorage.setItem(ASHA_OFFLINE_KEY, JSON.stringify(items));
    updateOfflineBadge();
  }

  function updateOfflineBadge() {
    const q = getOfflineQueue();
    const btn = $("#ashaSyncBtn");
    const cnt = $("#ashaPendingCount");
    if (!btn || !cnt) return;
    cnt.textContent = String(q.length);
    btn.style.display = q.length > 0 ? "inline-flex" : "none";
  }

  function renderAshaSymptomChips() {
    const box = $("#ashaSymptomChips");
    if (!box) return;
    box.innerHTML = ASHA_SYMPTOMS.map(
      ([k, label]) => `<button type="button" class="sym-chip" data-asym="${k}">${esc(label)}</button>`
    ).join("");
    $$("[data-asym]").forEach((btn) =>
      btn.addEventListener("click", () => {
        const s = btn.dataset.asym;
        if (state.ashaSymptoms.has(s)) {
          state.ashaSymptoms.delete(s);
          btn.classList.remove("selected");
        } else {
          state.ashaSymptoms.add(s);
          btn.classList.add("selected");
        }
      })
    );
  }

  async function loadAshaDashboard() {
    try {
      const data = await api("/api/asha/dashboard");
      state.ashaData = data;
      renderAshaDashboard();
    } catch (e) {
      toast(e.message, "error");
    }
    updateOfflineBadge();
    loadAshaKit();
    loadAshaMonthlyReport();
  }

  async function loadAshaKit() {
    const grid = $("#ashaKitGrid");
    if (!grid) return;
    try {
      const items = await api("/api/asha/kit");
      const lowCount = items.filter((i) => i.low_stock).length;
      const badge = $("#ashaKitLowBadge");
      if (badge) {
        badge.textContent = `${lowCount} Low Stock`;
        badge.className = `badge ${lowCount > 0 ? "badge-red" : "badge-green"}`;
      }
      grid.innerHTML = items
        .map(
          (i) => `
          <div class="kit-item ${i.low_stock ? "low" : ""}">
            <div class="kit-top">
              <strong>${esc(i.name)}</strong>
              ${i.low_stock ? `<span class="badge badge-amber" style="font-size:10px;padding:2px 6px;">Refill!</span>` : `<span class="badge badge-green" style="font-size:10px;padding:2px 6px;">OK</span>`}
            </div>
            <div class="kit-ctrls">
              <button type="button" class="kit-btn" data-kit-id="${esc(i.id)}" data-kit-next="${Math.max(0, i.qty - 1)}">−</button>
              <span style="font-size:12.5px;font-weight:700;">${i.qty} <span class="muted">${esc(i.unit)}</span></span>
              <button type="button" class="kit-btn" data-kit-id="${esc(i.id)}" data-kit-next="${i.qty + 1}">+</button>
            </div>
          </div>`
        )
        .join("");

      $$("[data-kit-id]").forEach((btn) =>
        btn.addEventListener("click", async () => {
          await api(`/api/asha/kit/${encodeURIComponent(btn.dataset.kitId)}/update`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ qty: Number(btn.dataset.kitNext) }),
          });
          await loadAshaKit();
          await loadAshaMonthlyReport();
        })
      );
    } catch (_) {}
  }

  async function loadAshaMonthlyReport() {
    const box = $("#ashaMonthlyReportBox");
    if (!box) return;
    try {
      const r = await api("/api/asha/monthly-report");
      const meta = $("#ashaReportMeta");
      if (meta) meta.textContent = `${r.month} • Auto-tallied for PHC / ANM submission`;
      const s = r.summary;
      box.innerHTML = `
        <div class="kpi-grid compact">
          <div class="kpi-card"><div class="kpi-label">Screenings</div><div class="kpi-value">${s.total_screenings}</div><div class="kpi-sub">${s.visits_completed} visits done</div></div>
          <div class="kpi-card"><div class="kpi-label">ANC / Vaccines</div><div class="kpi-value amber">${s.anc_tracked} / ${s.vaccines_tracked}</div><div class="kpi-sub">Maternal &amp; child care</div></div>
          <div class="kpi-card"><div class="kpi-label">Referrals / Alerts</div><div class="kpi-value red">${s.referrals_sent} / ${s.outbreak_flags}</div><div class="kpi-sub">${s.high_risk_identified} high-risk found</div></div>
          <div class="kpi-card"><div class="kpi-label">Est. Incentive</div><div class="kpi-value green">₹${s.estimated_incentive_inr}</div><div class="kpi-sub">Demo NHM-style tally</div></div>
        </div>
        <table class="soap-table">
          <thead><tr><th>Task Category</th><th>Count</th><th>Est. Rate</th><th>Est. Amount</th></tr></thead>
          <tbody>
            ${r.incentives
              .map(
                (i) => `<tr><td>${esc(i.task)}</td><td>${i.count}</td><td>₹${i.rate_inr}</td><td><strong>₹${i.amount_inr}</strong></td></tr>`
              )
              .join("")}
            <tr style="background:var(--primary-soft);"><td><strong>Total Estimated Monthly Incentive</strong></td><td></td><td></td><td><strong>₹${s.estimated_incentive_inr}</strong></td></tr>
          </tbody>
        </table>
        <p class="muted" style="margin-top:8px;font-size:11.5px;">${esc(r.note)}</p>
      `;
    } catch (_) {}
  }

  async function openReferralSlip(householdId) {
    try {
      const s = await api(`/api/asha/households/${encodeURIComponent(householdId)}/referral-slip?lang=${encodeURIComponent(state.language)}`);
      $("#referralSlipBody").innerHTML = `
        <div class="wa-preview" style="margin-bottom:12px;">${esc(s.slip_text)}</div>
        <div class="btn-row end no-print">
          <a class="btn btn-call btn-sm" href="${esc(s.call_url)}">📞 Call Family</a>
          <a class="btn btn-whatsapp btn-sm" href="${esc(s.whatsapp_url)}" target="_blank" rel="noopener">Send Slip on WhatsApp ↗</a>
          <button type="button" class="btn btn-primary btn-sm" id="printRefSlipBtn">🖨 Print Slip</button>
        </div>
      `;
      $("#printRefSlipBtn")?.addEventListener("click", () => {
        document.body.classList.add("printing-ref-slip");
        window.print();
        setTimeout(() => document.body.classList.remove("printing-ref-slip"), 500);
      });
      $("#referralSlipModal")?.classList.remove("hidden");
    } catch (e) {
      toast(e.message, "error");
    }
  }

  function renderAshaDashboard() {
    const d = state.ashaData;
    if (!d) return;
    $("#ashaKpiGrid").innerHTML = `
      <div class="kpi-card"><div class="kpi-label">Households</div><div class="kpi-value">${d.kpis.total_households}</div><div class="kpi-sub">Active village register</div></div>
      <div class="kpi-card"><div class="kpi-label">High-Risk Pending</div><div class="kpi-value red">${d.kpis.high_risk}</div><div class="kpi-sub">Revisit / refer immediately</div></div>
      <div class="kpi-card"><div class="kpi-label">Pregnant (ANC) Due</div><div class="kpi-value amber">${d.kpis.pregnant_due}</div><div class="kpi-sub">Maternal checkups pending</div></div>
      <div class="kpi-card"><div class="kpi-label">Vaccines Due</div><div class="kpi-value green">${d.kpis.vaccines_due}</div><div class="kpi-sub">${d.kpis.referred_to_doctor} referred to Doctor</div></div>
    `;

    const top3 = d.priority_top3 || [];
    $("#ashaPriorityTop3").innerHTML = top3.length
      ? top3
          .map(
            (h, i) => `
          <div class="prio-tile ${esc(h.risk_level)}">
            <div class="prio-num">Priority #${i + 1} • Visit First</div>
            <div class="prio-name">${esc(h.name)} (${h.age}y)</div>
            <div class="prio-village">${esc(h.village)} • ${esc(h.due_note)}</div>
            <div><span class="badge ${h.risk_level === "High" ? "badge-red" : h.risk_level === "Medium" ? "badge-amber" : "badge-green"}">${esc(h.risk_level)} Risk</span></div>
            <div style="font-size:12px;font-weight:600;">${esc(h.action_text)}</div>
            <div class="btn-row" style="margin-top:auto;">
              <button class="btn btn-primary btn-sm" data-refer="${esc(h.id)}">${h.sent_to_doctor ? "✓ Sent" : "Send to Doctor"}</button>
              <button class="btn btn-soft btn-sm" data-slip="${esc(h.id)}">📄 Slip</button>
              <a class="btn btn-call btn-sm" href="tel:${esc((h.phone || "108").replace(/[^\d+]/g, ""))}">📞 Call</a>
              <button class="btn btn-soft btn-sm" data-visit="${esc(h.id)}" data-next="true">Visited</button>
            </div>
          </div>`
          )
          .join("")
      : `<div class="signal-item ok">All priority households visited for today!</div>`;

    const list = d.households || [];
    const filtered = list.filter((h) => {
      if (state.ashaFilter === "high") return h.risk_level === "High";
      if (state.ashaFilter === "pregnant") return h.category === "pregnant";
      if (state.ashaFilter === "child") return h.category === "child" || Boolean(h.vaccine_due);
      return true;
    });

    $("#ashaFollowupList").innerHTML = filtered.length
      ? filtered
          .map(
            (h) => `
          <div class="queue-card ${h.risk_level === "High" ? "red" : h.risk_level === "Medium" ? "amber" : "green"}" style="${h.followup_done ? "opacity:0.62;" : ""}">
            <div>
              <div class="qc-name">
                <span>${esc(h.name)}</span>
                <span class="badge ${h.risk_level === "High" ? "badge-red" : h.risk_level === "Medium" ? "badge-amber" : "badge-green"}">${esc(h.risk_level)}</span>
                ${h.pregnancy_weeks ? `<span class="chip-neutral">ANC Wk ${h.pregnancy_weeks}</span>` : ""}
                ${h.vaccine_due ? `<span class="chip-neutral">💉 ${esc(h.vaccine_due)}</span>` : ""}
              </div>
              <div class="qc-cond">${h.age}y • ${esc(h.village)} • ${esc(h.due_note)}</div>
              <div class="qc-vitals">
                ${h.systolic_bp ? `<span>BP: <strong>${h.systolic_bp}/${h.diastolic_bp || 80}</strong></span>` : ""}
                ${h.blood_sugar ? `<span>Sugar: <strong>${h.blood_sugar}</strong></span>` : ""}
                <span><strong>${esc(h.action_text)}</strong></span>
              </div>
              <div class="btn-row" style="margin-top:8px;">
                <button class="btn btn-primary btn-sm" data-refer="${esc(h.id)}">${h.sent_to_doctor ? "✓ Re-Send to Doctor" : "Send to Doctor"}</button>
                <button class="btn btn-soft btn-sm" data-slip="${esc(h.id)}">📄 Referral Slip</button>
                <a class="btn btn-call btn-sm" href="tel:${esc((h.phone || "108").replace(/[^\d+]/g, ""))}">📞 Call</a>
                <button class="btn btn-soft btn-sm" data-visit="${esc(h.id)}" data-next="${!h.followup_done}">${h.followup_done ? "Reopen" : "Mark Visited"}</button>
              </div>
            </div>
            <div class="risk-ring">
              <div class="risk-num ${h.risk_level === "High" ? "red" : h.risk_level === "Medium" ? "amber" : "green"}">${h.risk_score}</div>
              <div class="risk-lbl">Risk</div>
            </div>
          </div>`
          )
          .join("")
      : `<p class="muted">No households match this filter.</p>`;

    $$("[data-slip]").forEach((btn) =>
      btn.addEventListener("click", () => openReferralSlip(btn.dataset.slip))
    );
    $$("[data-refer]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        try {
          const res = await api(`/api/asha/households/${encodeURIComponent(btn.dataset.refer)}/refer-doctor`, { method: "POST" });
          state.ashaData = res.dashboard;
          renderAshaDashboard();
          await loadAshaMonthlyReport();
          await refreshDashboard();
          toast("Referral sent to Doctor Triage Queue & Alerts!", "success");
        } catch (e) {
          toast(e.message, "error");
        }
      })
    );
    $$("[data-visit]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        try {
          const dash = await api(`/api/asha/households/${encodeURIComponent(btn.dataset.visit)}/followup`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ followup_done: btn.dataset.next === "true" }),
          });
          state.ashaData = dash;
          renderAshaDashboard();
          await loadAshaMonthlyReport();
          toast("Follow-up updated", "success");
        } catch (e) {
          toast(e.message, "error");
        }
      })
    );
  }

  function showAshaResult(ev, name, offlineSaved = false) {
    const out = $("#ashaScreenResult");
    out.style.display = "block";
    out.className = `triage-output ${ev.action_code}`;
    out.innerHTML = `
      <div class="triage-head">
        <div>
          <div class="triage-tier">${esc(ev.action)}</div>
          <div class="muted">${esc(name)} ${offlineSaved ? "• <strong>Saved offline (localStorage) — click Sync Now when online</strong>" : "• Saved to live register"}</div>
        </div>
        <span class="badge ${ev.risk_level === "High" ? "badge-red" : ev.risk_level === "Medium" ? "badge-amber" : "badge-green"}">${esc(ev.risk_level)} Risk (${ev.risk_score}/100)</span>
      </div>
      <ul style="margin:6px 0 0;padding-left:18px;font-size:12.8px;">
        ${ev.reasons.map((r) => `<li>${esc(r)}</li>`).join("")}
      </ul>
    `;
  }

  /* Loaders */
  async function init() {
    state.authRole = "doctor";
    state.authMode = "login";
    state.user = null;

    const savedLang = localStorage.getItem(LANG_KEY) || "en";
    state.language = savedLang;
    state.labLang = savedLang;

    renderSymptomChips();
    renderFollowUpChips();
    renderAshaSymptomChips();
    updateOfflineBadge();
    bindEvents();
    applyLanguage(savedLang, false);

    // Always open on the 3-Portal selector screen first!
    showPortalStep1();
    $("#appShell")?.classList.add("portal-locked");
    $("#authGate")?.classList.remove("hidden");

    try {
      const health = await api("/api/health");
      $("#engineStatus span:last-child").textContent =
        health.llm_mode.includes("Hybrid") ? t("engine_hybrid") : t("engine_offline");
      if (!health.features || !health.features.includes("auth")) {
        toast("Old server detected on port 8000! Press Ctrl+C in terminal & run python run.py again.", "error");
      }
    } catch (_) {}

    await loadSamples();
    await refreshDashboard(true);
    addWelcomeMessage();
  }

  function renderFollowUpChips() {
    const box = $("#gtFollowUps");
    if (!box) return;
    box.innerHTML = FOLLOW_UP_OPTIONS.map(
      ([k, label]) => `<button type="button" class="sym-chip" data-gt="${k}">${esc(label)}</button>`
    ).join("");
    $$("[data-gt]").forEach((btn) =>
      btn.addEventListener("click", () => {
        const key = btn.dataset.gt;
        if (state.gtFollowUps.has(key)) {
          state.gtFollowUps.delete(key);
          btn.classList.remove("selected");
        } else {
          state.gtFollowUps.add(key);
          btn.classList.add("selected");
        }
      })
    );
  }

  async function refreshDashboard(selectFirst = false) {
    // In Patient Portal, NEVER fetch/show the list of other patients — reload only their own record!
    if (state.activeRole === "patient" && state.user) {
      const ownPid = state.user.patient_id || state.activePatientId || "PT-101";
      state.activePatientId = ownPid;
      await loadActivePatient(ownPid);
      return;
    }

    const dash = await api("/api/dashboard");
    state.dashboard = dash;

    const select = $("#activePatientSelect");
    const prev = state.activePatientId;
    select.innerHTML = dash.patients
      .map((p) => `<option value="${esc(p.id)}">${esc(p.name)} — ${esc(p.risk_level)} (${p.risk_score})</option>`)
      .join("");

    if (selectFirst && !prev && dash.patients.length) {
      state.activePatientId = dash.patients[0].id;
    } else if (prev && dash.patients.some((p) => p.id === prev)) {
      state.activePatientId = prev;
    } else if (dash.patients.length) {
      state.activePatientId = dash.patients[0].id;
    }
    select.value = state.activePatientId || "";

    renderTriage();
    if (state.activePatientId) {
      await loadActivePatient(state.activePatientId);
    }
    if (state.activeTab === "lab") loadAudit();
  }

  async function loadActivePatient(id) {
    if (state.activeRole === "patient" && state.user?.patient_id && id !== state.user.patient_id) {
      id = state.user.patient_id;
    }
    state.activePatientId = id;
    if (state.activeRole === "doctor" && $("#activePatientSelect")) {
      $("#activePatientSelect").value = id;
    }
    const bundle = await api(`/api/patients/${encodeURIComponent(id)}`);
    state.activeBundle = bundle;
    if (state.activeRole === "patient" && $("#familyMemberSelect")) {
      $("#familyMemberSelect").value = id;
    }
    renderPatientView();
    renderActivePatientRxAlerts();
    renderPillBox();
    renderWellnessGoals();
    renderMyProfileForm();
    renderMyDiary();
    loadMyAppointments();
    loadIndianDietPlan();
    loadDoctorQuestions();
    renderSymptomPhotos();
    updateRiskSimulator();
    await loadCaregiverAlert();
    await loadLabAnalysis();
    if (state.activeTab === "handoff") await loadHandoff();
    if (state.activeTab === "triage") {
      renderQueueOnly();
      loadVillageHotspots();
    }
  }

  /* PERSONAL PATIENT FEATURES (PRIVATE TO SIGNED-IN PATIENT ONLY) */
  function _wellnessStorageKey() {
    const today = new Date().toISOString().slice(0, 10);
    return `swasthyasetu_wellness_${state.activePatientId || "guest"}_${today}`;
  }

  function _getWellness() {
    try {
      return JSON.parse(localStorage.getItem(_wellnessStorageKey()) || '{"water":0,"walk":0}');
    } catch (_) {
      return { water: 0, walk: 0 };
    }
  }

  function _saveWellness(data) {
    localStorage.setItem(_wellnessStorageKey(), JSON.stringify(data));
    renderWellnessGoals();
  }

  function renderWellnessGoals() {
    if (!$("#waterCount") || !state.activeBundle) return;
    const w = _getWellness();
    const waterPct = Math.min(100, Math.round((w.water / 8) * 100));
    const walkPct = Math.min(100, Math.round((w.walk / 30) * 100));

    $("#waterCount").textContent = `${w.water} / 8`;
    $("#waterBar").style.width = `${waterPct}%`;
    $("#walkCount").textContent = `${w.walk} / 30 min`;
    $("#walkBar").style.width = `${walkPct}%`;

    const meds = state.activeBundle.patient.medications || [];
    const taken = meds.filter((m) => m.taken_today).length;
    const medPct = meds.length ? Math.round((taken / meds.length) * 100) : 100;
    $("#medGoalCount").textContent = `${taken} / ${meds.length}`;
    $("#medGoalBar").style.width = `${medPct}%`;
    if ($("#medGoalHint")) {
      $("#medGoalHint").textContent = meds.length
        ? (taken === meds.length ? "All tablets taken today! 🎉" : "Tap pills below to mark taken")
        : "Upload a prescription in Reports & MedSafe";
    }

    const entries = (state.activeBundle.checkins || []).length;
    if ($("#diaryCountBadge")) $("#diaryCountBadge").textContent = `${entries} ${entries === 1 ? "entry" : "entries"}`;

    const totalPct = Math.round((waterPct + walkPct + medPct) / 3);
    if ($("#wellnessPctBadge")) $("#wellnessPctBadge").textContent = `${totalPct}% Today`;
  }

  function renderMyProfileForm() {
    if (!$("#myProfileForm") || !state.activeBundle) return;
    const p = state.activeBundle.patient;
    $("#mpAge").value = p.age ?? 30;
    $("#mpSex").value = p.sex || "Female";
    $("#mpCondition").value = p.condition || "";
    $("#mpAllergies").value = (p.allergies || []).join(", ");
    $("#mpComorb").value = (p.comorbidities || []).join(", ");
  }

  function renderMyDiary() {
    const list = $("#myDiaryList");
    if (!list || !state.activeBundle) return;
    const cis = [...(state.activeBundle.checkins || [])].sort((a, b) => (b.day_number - a.day_number) || String(b.timestamp).localeCompare(String(a.timestamp)));
    if (!cis.length) {
      list.innerHTML = `<p class="muted">No check-ins recorded yet. Use the 60-Second Check-In form above!</p>`;
      return;
    }
    list.innerHTML = cis
      .map(
        (c) => `
        <div class="audit-row">
          <div class="audit-top">
            <span>Day ${c.day_number}</span>
            <span class="muted">${esc(String(c.timestamp || "").slice(0, 10))}</span>
          </div>
          <div>SpO₂ <strong>${c.spo2}%</strong> • BP <strong>${c.systolic_bp}/${c.diastolic_bp || 80}</strong> • HR <strong>${c.heart_rate}</strong> • Temp <strong>${c.temperature_c}°C</strong></div>
          ${c.notes ? `<div class="muted" style="margin-top:2px;">"${esc(c.notes)}"</div>` : ""}
        </div>`
      )
      .join("");
  }

  async function loadMyAppointments() {
    const list = $("#myAppointmentsList");
    if (!list || !state.activePatientId) return;
    try {
      const items = await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/appointments`);
      if (!items.length) {
        list.innerHTML = `<p class="muted">No upcoming appointments saved yet.</p>`;
        return;
      }
      list.innerHTML = items
        .map(
          (a) => `
          <div class="appt-row">
            <div>
              <strong>${esc(a.doctor_name)}</strong>
              <div class="muted">📅 ${esc(a.appt_date)} • ⏰ ${esc(a.appt_time)}</div>
              ${a.reason || a.clinic ? `<div style="font-size:11.6px;margin-top:2px;">${esc(a.reason || a.clinic)}</div>` : ""}
            </div>
            <button type="button" class="icon-close" data-del-appt="${esc(a.id)}" title="Delete appointment" style="font-size:14px;">✕</button>
          </div>`
        )
        .join("");
      $$("[data-del-appt]").forEach((btn) =>
        btn.addEventListener("click", async () => {
          await api(`/api/appointments/${encodeURIComponent(btn.dataset.delAppt)}`, { method: "DELETE" });
          await loadMyAppointments();
          toast("Appointment removed");
        })
      );
    } catch (_) {
      list.innerHTML = `<p class="muted">No upcoming appointments saved yet.</p>`;
    }
  }

  /* FAMILY / CAREGIVER COMPANION TOGGLE (ONLY OWN + ADDED FAMILY MEMBERS) */
  async function loadFamilyMembers(selectPid = null) {
    const sel = $("#familyMemberSelect");
    if (!sel || !state.user) return;
    const primaryPid = state.primaryPatientId || state.user.patient_id || "PT-101";
    try {
      const members = await api(
        `/api/users/${encodeURIComponent(state.user.id)}/family?primary_patient_id=${encodeURIComponent(primaryPid)}`
      );
      if (!members.length) {
        sel.innerHTML = `<option value="${esc(primaryPid)}">${esc(state.user.name || "Me")}</option>`;
      } else {
        sel.innerHTML = members
          .map((m) => `<option value="${esc(m.patient_id)}">${esc(m.name)} (${esc(m.relation)})</option>`)
          .join("");
      }
      const target = selectPid || state.activePatientId || primaryPid;
      sel.value = target;
    } catch (_) {
      sel.innerHTML = `<option value="${esc(primaryPid)}">${esc(state.user.name || "Me")}</option>`;
    }
  }

  /* CONDITION-SPECIFIC INDIAN DIET & RECOVERY COACH */
  async function loadIndianDietPlan() {
    const box = $("#indianDietBox");
    if (!box || !state.activePatientId) return;
    try {
      const d = await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/diet-plan?lang=${encodeURIComponent(state.language)}`);
      const tags = $("#dietFocusTags");
      if (tags) tags.innerHTML = (d.focus_tags || []).map((tg) => `<span class="badge badge-green">${esc(tg)}</span>`).join("");
      const titles = {
        en: ["✅ Eat More", "⚠️ Limit", "🚫 Avoid"],
        kn: ["✅ ಹೆಚ್ಚು ಸೇವಿಸಿ", "⚠️ ಮಿತಿಗೊಳಿಸಿ", "🚫 ತಪ್ಪಿಸಿ"],
        hi: ["✅ अधिक खाएं", "⚠️ सीमित रखें", "🚫 बचें"],
        ta: ["✅ அதிகம் உண்ணவும்", "⚠️ குறைக்கவும்", "🚫 தவிர்க்கவும்"],
      }[state.language] || ["✅ Eat More", "⚠️ Limit", "🚫 Avoid"];
      box.innerHTML = `
        <div class="diet-col eat"><strong>${titles[0]}</strong><ul>${(d.eat_more || []).map((i) => `<li>${esc(i)}</li>`).join("")}</ul></div>
        <div class="diet-col limit"><strong>${titles[1]}</strong><ul>${(d.limit || []).map((i) => `<li>${esc(i)}</li>`).join("")}</ul></div>
        <div class="diet-col avoid"><strong>${titles[2]}</strong><ul>${(d.avoid || []).map((i) => `<li>${esc(i)}</li>`).join("")}</ul></div>
      `;
      if ($("#dietNoteLine")) $("#dietNoteLine").textContent = d.note || "";
    } catch (_) {}
  }

  /* SMART TELE-CONSULT QUESTIONS & ESANJEEVANI CHECKLIST */
  async function loadDoctorQuestions() {
    const list = $("#smartQuestionsList");
    if (!list || !state.activePatientId) return;
    try {
      const d = await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/doctor-questions`);
      list.innerHTML = (d.questions || []).map((q) => `<li>${esc(q)}</li>`).join("");
      if ($("#teleChecklistBox")) {
        $("#teleChecklistBox").innerHTML = `<strong>Prep Checklist:</strong> ${(d.checklist || []).map(esc).join(" • ")}`;
      }
    } catch (_) {}
  }

  /* PHOTO WOUND / SYMPTOM TRACKER (LOCALSTORAGE PER PATIENT) */
  function _photoStorageKey() {
    return `swasthyasetu_photos_${state.activePatientId || "guest"}`;
  }
  function _getPhotos() {
    try { return JSON.parse(localStorage.getItem(_photoStorageKey()) || "[]"); } catch (_) { return []; }
  }
  function renderSymptomPhotos() {
    const grid = $("#symptomPhotoGrid");
    if (!grid) return;
    const photos = _getPhotos();
    if (!photos.length) {
      grid.innerHTML = `<p class="muted" style="grid-column:1/-1;">No photos saved yet. Tap "+ Add Photo" to track healing day by day.</p>`;
      return;
    }
    grid.innerHTML = photos
      .map(
        (ph, idx) => `
        <div class="photo-tile">
          <img src="${ph.dataUrl}" alt="Symptom photo ${esc(ph.date)}" />
          <div class="photo-tile-meta">
            <span>Day ${idx + 1} • ${esc(ph.date)}</span>
            <button type="button" class="pill-del" data-del-photo="${idx}" title="Delete photo">×</button>
          </div>
        </div>`
      )
      .join("");
    $$("[data-del-photo]").forEach((btn) =>
      btn.addEventListener("click", () => {
        const list = _getPhotos();
        list.splice(Number(btn.dataset.delPhoto), 1);
        localStorage.setItem(_photoStorageKey(), JSON.stringify(list));
        renderSymptomPhotos();
      })
    );
  }

  /* ONE-TAP SOS PANIC MODAL (108 + GPS + WHATSAPP ALERT) */
  function openSosModal() {
    const body = $("#sosBody");
    if (!body) return;
    const p = state.activeBundle?.patient;
    const ev = state.activeBundle?.evaluation;
    const lv = ev?.latest_vitals;
    const rawPhone = String(p?.caregiver_phone || "").replace(/\D/g, "");
    const waPhone = rawPhone.length === 10 ? `91${rawPhone}` : rawPhone;

    const buildSosText = (gpsLine = "") => {
      const name = p?.name || state.user?.name || "Patient";
      const alg = (p?.allergies || []).length ? p.allergies.join(", ") : "NKDA";
      const vitals = lv ? `SpO2 ${lv.spo2}%, BP ${Math.round(lv.systolic_bp)}/${Math.round(lv.diastolic_bp || 80)}, HR ${Math.round(lv.heart_rate)}` : "";
      return `🆘 EMERGENCY SOS from ${name}! Need immediate help.${vitals ? " Latest: " + vitals + "." : ""} Allergies: ${alg}.${gpsLine ? " Location: " + gpsLine : ""}`;
    };

    const renderSos = (gpsLine = "") => {
      const msg = buildSosText(gpsLine);
      const waHref = waPhone ? `https://wa.me/${waPhone}?text=${encodeURIComponent(msg)}` : `https://wa.me/?text=${encodeURIComponent(msg)}`;
      body.innerHTML = `
        <div class="signal-item high" style="margin-bottom:12px;">
          <strong>Immediate Help:</strong> If this is a life-threatening emergency, call <strong>108</strong> now.
        </div>
        <div class="hotline-row" style="grid-template-columns:repeat(2,1fr);margin-bottom:12px;">
          <a class="hotline-btn" href="tel:108"><span class="hotline-num">📞 108</span><span class="hotline-lbl">Call Ambulance</span></a>
          <a class="hotline-btn" href="tel:112"><span class="hotline-num">📞 112</span><span class="hotline-lbl">National Emergency</span></a>
        </div>
        <div class="wa-preview" style="margin-bottom:10px;">${esc(msg)}</div>
        <div class="btn-row end">
          <a class="btn btn-whatsapp btn-sm" href="${esc(waHref)}" target="_blank" rel="noopener">🚨 Send SOS on WhatsApp ↗</a>
          <a class="btn btn-soft btn-sm" href="sms:${waPhone ? "+" + waPhone : ""}?body=${encodeURIComponent(msg)}">Send SOS SMS</a>
        </div>
      `;
    };

    renderSos("");
    $("#sosModal")?.classList.remove("hidden");
    if (navigator.geolocation) {
      navigator.geolocation.getCurrentPosition(
        (pos) => renderSos(`https://maps.google.com/?q=${pos.coords.latitude.toFixed(5)},${pos.coords.longitude.toFixed(5)}`),
        () => {}
      );
    }
  }

  /* PRINTABLE PERSONAL "VISIT DOCTOR PACK" PDF SUMMARY */
  async function openVisitDoctorPack() {
    if (!state.activePatientId || !state.activeBundle) return;
    const p = state.activeBundle.patient;
    const ev = state.activeBundle.evaluation;
    const lv = ev.latest_vitals;
    let qs = [];
    try {
      const dq = await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/doctor-questions`);
      qs = dq.questions || [];
    } catch (_) {}
    let appts = [];
    try {
      appts = await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/appointments`);
    } catch (_) {}

    $("#visitPackBody").innerHTML = `
      <div class="soap-header">
        <div>
          <h2 style="margin:0;color:var(--primary);">My Doctor Visit Summary</h2>
          <div class="muted"><strong>${esc(p.name)}</strong> • ${p.age}y ${esc(p.sex)} • ${esc(p.condition)}</div>
          <div class="muted">Allergies: <strong>${esc((p.allergies || []).length ? p.allergies.join(", ") : "NKDA")}</strong> • Caregiver: ${esc(p.caregiver_name || "—")} ${esc(p.caregiver_phone || "")}</div>
        </div>
        <span class="badge ${badgeClass(ev.risk_level)}">${esc(ev.risk_level)} (${ev.risk_score}/100)</span>
      </div>
      <div class="soap-block"><h4>Latest Vitals</h4><p style="margin:0;">SpO₂ <strong>${lv.spo2}%</strong> | BP <strong>${Math.round(lv.systolic_bp)}/${Math.round(lv.diastolic_bp || 80)} mmHg</strong> | HR <strong>${Math.round(lv.heart_rate)} bpm</strong> | Temp <strong>${lv.temperature_c}°C</strong></p></div>
      <div class="soap-block"><h4>My Current Medicines</h4>
        <table class="soap-table"><thead><tr><th>Medicine</th><th>Dose</th><th>Schedule</th><th>Stock Left</th></tr></thead>
        <tbody>${(p.medications || []).map((m) => `<tr><td><strong>${esc(m.name)}</strong></td><td>${esc(m.dose)}</td><td>${esc((m.schedule || []).join(", "))}</td><td>${m.stock_left != null ? m.stock_left + " tabs" : "—"}</td></tr>`).join("") || `<tr><td colspan="4">No medicines added</td></tr>`}</tbody></table>
      </div>
      <div class="soap-block"><h4>My Key Lab Values</h4><div class="chip-row">${Object.entries(p.labs || {}).map(([k, v]) => `<span class="chip-neutral">${esc(k.toUpperCase())}: <strong>${esc(v)}</strong></span>`).join("") || `<span class="muted">No labs uploaded yet</span>`}</div></div>
      <div class="soap-block"><h4>Questions to Ask My Doctor</h4><ul>${qs.map((q) => `<li>${esc(q)}</li>`).join("")}</ul></div>
      ${appts.length ? `<div class="soap-block"><h4>Upcoming Appointments</h4><ul>${appts.map((a) => `<li><strong>${esc(a.doctor_name)}</strong> — ${esc(a.appt_date)} ${esc(a.appt_time)} (${esc(a.reason || a.clinic)})</li>`).join("")}</ul></div>` : ""}
      <div class="muted" style="font-size:11px;border-top:1px solid var(--border);padding-top:8px;">Generated by SwasthyaSetu AI — Personal patient summary for doctor consultation.</div>
    `;
    document.body.classList.add("printing-visit-pack");
    $("#visitPackModal")?.classList.remove("hidden");
  }

  /* FEATURE 7: Village Risk & Fever Hotspot Heatmap */
  async function loadVillageHotspots() {
    const grid = $("#villageHotspotGrid");
    if (!grid) return;
    try {
      const data = await api("/api/analytics/village-hotspots");
      const badge = $("#hotspotSummaryBadge");
      if (badge) badge.textContent = `${data.red_hotspots} Red Hotspot(s) • ${data.total_villages} Villages`;
      const banner = $("#clusterAlertBanner");
      if (banner) {
        banner.innerHTML = (data.cluster_alerts || [])
          .map((msg) => `<div class="signal-item high">⚠️ <strong>Outbreak / Risk Alert:</strong> ${esc(msg)}</div>`)
          .join("");
      }
      grid.innerHTML = (data.villages || [])
        .map(
          (v) => `
          <div class="hotspot-card ${esc(v.hotspot_level)}">
            <div class="fac-head">
              <div class="hs-name">${esc(v.village)}</div>
              <span class="badge ${v.hotspot_level === "Red" ? "badge-red" : v.hotspot_level === "Amber" ? "badge-amber" : "badge-green"}">${esc(v.hotspot_level)}</span>
            </div>
            <div class="hs-metrics">
              <span>Total: <strong>${v.total}</strong></span>
              <span>High Risk: <strong>${v.high_risk}</strong></span>
              <span>Fever/GI: <strong>${v.fever_cases}</strong></span>
              <span>ANC Due: <strong>${v.pregnant_pending}</strong></span>
              <span>Vaccines: <strong>${v.vaccines_due}</strong></span>
              <span>Avg Risk: <strong>${v.avg_risk}</strong></span>
            </div>
            <div class="muted" style="margin-top:6px;">Residents: ${esc(v.households.join(", "))}</div>
          </div>`
        )
        .join("");
    } catch (_) {}
  }

  /* FEATURE 2A: Visual Morning / Afternoon / Night Pill-Box Schedule (with interactive pill icons) */
  function renderPillBox() {
    const grid = $("#pillBoxGrid");
    if (!grid || !state.activeBundle) return;
    const pid = state.activeBundle.patient.id;
    const meds = state.activeBundle.patient.medications || [];
    const slots = [
      { key: "Morning", icon: "☀️", label: { en: "Morning", kn: "ಬೆಳಿಗ್ಗೆ", hi: "सुबह", ta: "காலை" }[state.language] || "Morning" },
      { key: "Afternoon", icon: "🌤️", label: { en: "Afternoon", kn: "ಮಧ್ಯಾಹ್ನ", hi: "दोपहर", ta: "மதியம்" }[state.language] || "Afternoon" },
      { key: "Night", icon: "🌙", label: { en: "Night", kn: "ರಾತ್ರಿ", hi: "रात", ta: "இரவு" }[state.language] || "Night" },
      { key: "As needed", icon: "🩺", label: { en: "As Needed", kn: "ಅಗತ್ಯವಿದ್ದಾಗ", hi: "ज़रूरत पर", ta: "தேவைப்பட்டால்" }[state.language] || "As Needed" },
    ];
    grid.innerHTML = slots
      .map((s) => {
        const items = meds
          .map((m, idx) => ({ m, idx }))
          .filter(({ m }) => (m.schedule || []).some((sc) => sc.toLowerCase().includes(s.key.toLowerCase())));
        const takenCount = items.filter(({ m }) => m.taken_today).length;
        return `
          <div class="pill-slot">
            <div class="pill-slot-head" style="justify-content:space-between;">
              <span style="display:flex;align-items:center;gap:5px;"><span>${s.icon}</span><span>${esc(s.label)}</span></span>
              ${items.length ? `<span class="chip-neutral" style="padding:1px 7px;font-size:10.5px;">${takenCount}/${items.length}</span>` : ""}
            </div>
            ${
              items.length
                ? items
                    .map(
                      ({ m, idx }) => `
                  <div class="pill-chip ${m.taken_today ? "done" : ""}" data-pill-idx="${idx}" data-pill-next="${!m.taken_today}" title="Tap to toggle taken status">
                    <span class="pill-ico">${m.taken_today ? "✅" : "💊"}</span>
                    <div class="pill-info">
                      <strong>${esc(m.name)}</strong><br/>
                      <span class="muted">${esc(m.dose)}</span>
                      ${m.stock_left != null ? `<br/><span class="stock-badge ${Number(m.stock_left) <= 3 ? "low" : ""}">${Number(m.stock_left) <= 3 ? "⚠️ Refill Soon: " : ""}${m.stock_left} left</span>` : ""}
                    </div>
                    <span class="pill-status">${m.taken_today ? "Taken" : "Take"}</span>
                    <button type="button" class="pill-del" data-pill-del="${idx}" title="Remove pill">×</button>
                  </div>`
                    )
                    .join("")
                : `<span class="muted">—</span>`
            }
          </div>`;
      })
      .join("");

    $$("[data-pill-del]").forEach((btn) =>
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        try {
          await api(`/api/patients/${encodeURIComponent(pid)}/medications/${btn.dataset.pillDel}`, {
            method: "DELETE",
          });
          await loadActivePatient(pid);
          toast("Pill removed from schedule");
        } catch (err) {
          toast(err.message, "error");
        }
      })
    );

    $$("[data-pill-idx]").forEach((el) =>
      el.addEventListener("click", async () => {
        await api(`/api/patients/${encodeURIComponent(pid)}/medications/${el.dataset.pillIdx}/toggle`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ taken_today: el.dataset.pillNext === "true" }),
        });
        await loadActivePatient(pid);
        toast("Pill dose updated!", "success");
      })
    );
  }

  /* FEATURE 2B: Multilingual Caregiver WhatsApp & SMS Alert (always-rendered static form + live sync) */
  function buildLocalCaregiverMessage() {
    if (!state.activeBundle) return "";
    const p = state.activeBundle.patient;
    const ev = state.activeBundle.evaluation;
    const lv = ev.latest_vitals;
    const missed = (p.medications || []).filter((m) => !m.taken_today).map((m) => m.name).slice(0, 3);
    if (state.language === "kn") {
      return `ಸ್ವಾಸ್ಥ್ಯಸೇತು ಎಚ್ಚರಿಕೆ (${p.name}): ಅಪಾಯ ಮಟ್ಟ ${ev.risk_level} (${ev.risk_score}/100, NEWS2 ${ev.news2.total}). SpO2 ${lv.spo2}%, BP ${Math.round(lv.systolic_bp)}/${Math.round(lv.diastolic_bp || 80)}.${missed.length ? " ಬಾಕಿ ಔಷಧಿಗಳು: " + missed.join(", ") + "." : ""} ದಯವಿಟ್ಟು ತಕ್ಷಣ ವೈದ್ಯರನ್ನು/108 ಸಂಪರ್ಕಿಸಿ.`;
    }
    if (state.language === "hi") {
      return `स्वास्थ्यसेतु अलर्ट (${p.name}): जोखिम स्तर ${ev.risk_level} (${ev.risk_score}/100, NEWS2 ${ev.news2.total}). SpO2 ${lv.spo2}%, BP ${Math.round(lv.systolic_bp)}/${Math.round(lv.diastolic_bp || 80)}.${missed.length ? " बाकी दवाएं: " + missed.join(", ") + "." : ""} कृपया तुरंत डॉक्टर या 108 से संपर्क करें।`;
    }
    if (state.language === "ta") {
      return `ஸ்வாஸ்த்யசேது எச்சரிக்கை (${p.name}): ஆபத்து நிலை ${ev.risk_level} (${ev.risk_score}/100). SpO2 ${lv.spo2}%, BP ${Math.round(lv.systolic_bp)}/${Math.round(lv.diastolic_bp || 80)}. உடனே மருத்துவரை அல்லது 108-ஐ தொடர்பு கொள்ளவும்.`;
    }
    return `SwasthyaSetu Alert for ${p.name}: Risk is ${ev.risk_level.toUpperCase()} (${ev.risk_score}/100, NEWS2 ${ev.news2.total}). SpO2 ${lv.spo2}%, BP ${Math.round(lv.systolic_bp)}/${Math.round(lv.diastolic_bp || 80)}, HR ${Math.round(lv.heart_rate)}.${missed.length ? " Pending meds: " + missed.join(", ") + "." : ""} Action: ${ev.escalation_advice}`;
  }

  function updateWaLinksLive(rawNum, msgText) {
    let digits = String(rawNum || "").replace(/\D/g, "");
    if (digits.length === 10) digits = `91${digits}`;
    const msg = msgText || ($("#waPreviewText")?.textContent || "").trim();
    const enc = encodeURIComponent(msg);
    if ($("#waSendLink")) {
      $("#waSendLink").href = digits ? `https://wa.me/${digits}?text=${enc}` : `https://wa.me/?text=${enc}`;
    }
    if ($("#smsSendLink")) {
      $("#smsSendLink").href = digits ? `sms:+${digits}?body=${enc}` : `sms:?body=${enc}`;
    }
  }

  async function loadCaregiverAlert() {
    if (!state.activePatientId || !$("#caregiverAlertBox")) return;
    // Immediately populate from activeBundle so box is NEVER blank!
    if (state.activeBundle?.patient) {
      const p = state.activeBundle.patient;
      const savedLocal = localStorage.getItem(`swasthyasetu_wa_${p.id}`);
      const localObj = savedLocal ? JSON.parse(savedLocal) : null;
      const nameVal = localObj?.name || p.caregiver_name || "";
      const phoneVal = localObj?.phone || p.caregiver_phone || "";
      if ($("#waNameInput")) $("#waNameInput").value = nameVal;
      if ($("#waPhoneInput")) $("#waPhoneInput").value = phoneVal;
      const localMsg = buildLocalCaregiverMessage();
      if ($("#waPreviewText")) $("#waPreviewText").textContent = localMsg;
      updateWaLinksLive(phoneVal, localMsg);
    }

    try {
      const a = await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/caregiver-alert?lang=${encodeURIComponent(state.language)}`);
      if ($("#waNameInput") && !$("#waNameInput").value.trim()) $("#waNameInput").value = a.caregiver_name || "";
      if ($("#waPhoneInput") && !$("#waPhoneInput").value.trim()) $("#waPhoneInput").value = a.caregiver_phone || "";
      if ($("#waPreviewText")) $("#waPreviewText").textContent = a.message;
      updateWaLinksLive($("#waPhoneInput")?.value || a.caregiver_phone, a.message);
    } catch (_) {
      // Fallback already populated from local patient bundle!
    }
    await loadReminderSettings();
  }

  function playReminderChime() {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      [523.25, 659.25, 783.99].forEach((freq, i) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.value = freq;
        gain.gain.setValueAtTime(0.001, ctx.currentTime + i * 0.16);
        gain.gain.exponentialRampToValueAtTime(0.18, ctx.currentTime + i * 0.16 + 0.03);
        gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + i * 0.16 + 0.35);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(ctx.currentTime + i * 0.16);
        osc.stop(ctx.currentTime + i * 0.16 + 0.38);
      });
    } catch (_) {}
  }

  function showAlarmPopup(rem) {
    playReminderChime();
    speakText(rem.message, rem.language || state.language);
    if ("Notification" in window && Notification.permission === "granted") {
      try {
        new Notification(`💊 ${rem.slot} Medicine Time`, { body: rem.message });
      } catch (_) {}
    }
    const body = $("#alarmBody");
    if (!body) return;
    body.innerHTML = `
      <div class="wa-preview" style="margin-bottom:10px;">${esc(rem.message)}</div>
      <div class="muted" style="margin-bottom:10px;">
        Channel: <strong>${esc(rem.channel)}</strong> • Status: <strong>${esc(rem.status)}</strong>
        ${rem.recipient ? `<br/>Recipient: <strong>${esc(rem.recipient)}</strong>` : ""}
      </div>
      <div class="btn-row end">
        <a class="btn btn-whatsapp btn-sm" href="${esc(rem.whatsapp_url)}" target="_blank" rel="noopener">Open WhatsApp ↗</a>
        <button type="button" class="btn btn-primary btn-sm" id="dismissAlarmBtn">OK, Got It</button>
      </div>
    `;
    $("#dismissAlarmBtn")?.addEventListener("click", () => $("#alarmModal")?.classList.add("hidden"));
    $("#alarmModal")?.classList.remove("hidden");
  }

  function renderReminderLogs(logs) {
    const box = $("#reminderLogList");
    if (!box) return;
    if (!logs || !logs.length) {
      box.innerHTML = `<div class="muted" style="font-size:11.3px;">No reminders sent yet — click "Test Due Now" to preview!</div>`;
      return;
    }
    box.innerHTML = logs
      .slice(0, 5)
      .map(
        (l) => `
        <div class="rem-log-row">
          <span><strong>${esc(l.slot)}</strong> • ${esc(l.channel)}</span>
          <span class="badge ${String(l.status).includes("sent") ? "badge-green" : "badge-amber"}" style="font-size:10px;">${esc(l.status)}</span>
        </div>`
      )
      .join("");
  }

  async function loadReminderSettings() {
    if (!state.activePatientId || !$("#reminderScheduleForm")) return;
    try {
      const s = await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/reminders`);
      state.reminderSettings = s;
      if ($("#remMorning")) $("#remMorning").value = s.morning_time;
      if ($("#remAfternoon")) $("#remAfternoon").value = s.afternoon_time;
      if ($("#remNight")) $("#remNight").value = s.night_time;
      if ($("#remEnabled")) $("#remEnabled").checked = Boolean(s.enabled);
      const badge = $("#remProviderBadge");
      if (badge) {
        badge.textContent = s.providers?.active_provider || "Local Alarm";
        badge.className = s.providers?.auto_whatsapp_ready ? "badge badge-green" : "chip-neutral";
      }
      renderReminderLogs(s.logs);
    } catch (_) {}
  }

  // Client-side clock watcher so the alarm, voice & popup fire right on the exact minute!
  setInterval(async () => {
    const s = state.reminderSettings;
    if (!s || !s.enabled || !state.activePatientId) return;
    const now = new Date();
    const hhmm = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
    const today = now.toISOString().slice(0, 10);
    const pairs = [
      ["Morning", s.morning_time],
      ["Afternoon", s.afternoon_time],
      ["Night", s.night_time],
    ];
    for (const [slot, tStr] of pairs) {
      if (tStr === hhmm) {
        const key = `swasthyasetu_fired_${state.activePatientId}_${slot}_${today}`;
        if (!localStorage.getItem(key)) {
          localStorage.setItem(key, "1");
          try {
            const res = await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/reminders/test`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ slot, language: state.language, auto_due: true }),
            });
            showAlarmPopup(res);
            renderReminderLogs(res.settings?.logs);
          } catch (_) {}
        }
      }
    }
  }, 15000);

  /* FEATURE 5: Preventive "What-If" Chronic Risk Simulator */
  function updateRiskSimulator() {
    const chartBox = $("#simChartBox");
    if (!chartBox || !state.activeBundle || !$("#simWalk")) return;
    const baseRisk = Math.max(18, Math.min(92, state.activeBundle.evaluation.risk_score || 55));
    const walk = Number($("#simWalk").value);
    const salt = Number($("#simSalt").value);
    const adh = Number($("#simAdh").value);
    const wt = Number($("#simWt").value);

    $("#simWalkVal").textContent = String(walk);
    $("#simSaltVal").textContent = String(salt);
    $("#simAdhVal").textContent = String(adh);
    $("#simWtVal").textContent = (wt > 0 ? `+${wt}` : `${wt}`);

    const walkDelta = -((walk - 15) * 0.25);
    const saltDelta = (salt - 5.0) * 2.2;
    const adhDelta = -((adh - 70) * 0.35);
    const wtDelta = wt * 1.9;
    const projected90 = Math.round(Math.max(8, Math.min(98, baseRisk + walkDelta + saltDelta + adhDelta + wtDelta)));
    const netDelta = projected90 - baseRisk;

    const badge = $("#simDeltaBadge");
    badge.className = `badge ${netDelta <= -5 ? "badge-green" : netDelta >= 5 ? "badge-red" : "badge-amber"}`;
    badge.textContent = `${netDelta <= 0 ? "Projected Drop" : "Projected Rise"}: ${netDelta > 0 ? "+" : ""}${netDelta} pts`;

    const tip = $("#simTipBox");
    const msg =
      netDelta <= -10
        ? "Great improvement! Daily walking + low salt (<5g/day WHO/ICMR target) + strong adherence lowers 90-day readmission risk sharply."
        : netDelta > 3
        ? "Warning: Higher salt or missed doses push projected risk upward. Try dragging adherence to 90% and walking to 30 min/day."
        : "Drag sliders (e.g., Walking 30+ min, Salt < 4g, Adherence 95%) to preview preventive risk reduction.";
    tip.textContent = msg;
    tip.className = `signal-item ${netDelta <= -5 ? "ok" : netDelta > 3 ? "high" : ""}`;

    // Render dual curve SVG (Current vs Projected)
    const days = [0, 30, 60, 90];
    const baselinePts = days.map((d) => Math.min(98, Math.round(baseRisk + (d / 90) * 4)));
    const projPts = days.map((d) => Math.round(baseRisk + (projected90 - baseRisk) * (d / 90)));

    const W = 520, H = 195, padL = 42, padR = 22, padT = 20, padB = 34;
    const x = (i) => padL + (i / 3) * (W - padL - padR);
    const y = (v) => padT + ((100 - v) / 100) * (H - padT - padB);
    const bLine = baselinePts.map((v, i) => `${x(i)},${y(v)}`).join(" ");
    const pLine = projPts.map((v, i) => `${x(i)},${y(v)}`).join(" ");

    chartBox.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;">
        ${[25, 50, 75].map((t) => `<line x1="${padL}" y1="${y(t)}" x2="${W - padR}" y2="${y(t)}" stroke="#e2e8f0" stroke-width="1"/><text x="${padL - 8}" y="${y(t) + 4}" text-anchor="end" font-size="10.5" fill="#64748b">${t}</text>`).join("")}
        <polyline points="${bLine}" fill="none" stroke="#94a3b8" stroke-width="2.2" stroke-dasharray="6 4"/>
        <polyline points="${pLine}" fill="none" stroke="#0d9488" stroke-width="3" stroke-linecap="round"/>
        ${projPts.map((v, i) => `<circle cx="${x(i)}" cy="${y(v)}" r="4.5" fill="#fff" stroke="#0d9488" stroke-width="2.5"/><text x="${x(i)}" y="${y(v) - 9}" text-anchor="middle" font-size="10.5" font-weight="700" fill="#0e4d64">${v}</text><text x="${x(i)}" y="${H - 12}" text-anchor="middle" font-size="11" fill="#64748b">Day ${days[i]}</text>`).join("")}
      </svg>
      <div class="muted" style="text-align:center;">Dashed = current path (${baseRisk} → ${baselinePts[3]}) • Teal = with lifestyle changes (${baseRisk} → ${projected90})</div>`;
  }

  /* FEATURE 3: 108 Emergency & Nearby PHC Locator */
  async function loadEmergencyFacilities(lat = null, lng = null) {
    const hlBox = $("#emergencyHotlines");
    const facBox = $("#nearbyFacilities");
    if (!hlBox || !facBox) return;
    try {
      const qs = lat !== null && lng !== null ? `?lat=${lat}&lng=${lng}` : "";
      const data = await api(`/api/emergency/facilities${qs}`);
      hlBox.innerHTML = data.hotlines
        .map(
          (h) => `
          <a class="hotline-btn" href="${esc(h.tel)}">
            <span class="hotline-num">📞 ${esc(h.number)}</span>
            <span class="hotline-lbl">${esc(h.label)}</span>
          </a>`
        )
        .join("");
      facBox.innerHTML = data.facilities
        .map(
          (f) => `
          <div class="facility-card">
            <div class="fac-head">
              <div class="fac-name">${esc(f.name)}</div>
              <span class="chip-neutral">${f.distance_km} km</span>
            </div>
            <div class="muted">${esc(f.tier)} • ${esc(f.hours)} • 📞 ${esc(f.phone)}</div>
            <div style="margin-top:6px;font-size:11.8px;">${esc(f.services.join(" · "))}</div>
          </div>`
        )
        .join("");
      const links = $("#gpsLinksBox");
      if (links) {
        links.innerHTML = `
          <a class="btn btn-primary btn-sm" href="${esc(data.maps_url)}" target="_blank" rel="noopener">Open Google Maps (Nearby PHC) ↗</a>
          <a class="btn btn-soft btn-sm" href="${esc(data.osm_url)}" target="_blank" rel="noopener">OpenStreetMap ↗</a>
          <span class="muted">${esc(data.source)}</span>
        `;
      }
    } catch (_) {}
  }

  /* FEATURE 4: ABHA-Ready Scannable QR Health Card */
  async function openQrHealthCard() {
    try {
      if (!state.activePatientId) {
        await refreshDashboard(true);
      }
      if (!state.activePatientId) {
        toast("No patient profile available yet. Enroll a patient first.", "error");
        return;
      }
      const c = await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/health-card`);
      $("#qrCardContent").innerHTML = `
        <div class="abha-card">
          <div class="abha-head">
            <div>
              <div style="font-size:11px;opacity:0.85;letter-spacing:0.06em;">SWASTHYASETU AI • ${esc(c.abha_status.toUpperCase())}</div>
              <div style="font-size:18px;font-weight:800;margin-top:2px;">${esc(c.name)}</div>
              <div style="font-size:12px;opacity:0.9;">ABHA ID: <strong>${esc(c.abha_id)}</strong></div>
            </div>
            <span class="badge" style="background:rgba(255,255,255,0.2);color:#fff;">${esc(c.risk_level)} (${c.risk_score})</span>
          </div>
          <div class="abha-body">
            <div class="qr-wrap">${c.qr_svg}</div>
            <div style="font-size:12.6px;display:flex;flex-direction:column;gap:5px;">
              <div><strong>Patient ID:</strong> ${esc(c.patient_id)} (${esc(c.age_sex)})</div>
              <div><strong>Condition:</strong> ${esc(c.condition)}</div>
              <div><strong>NEWS2 Score:</strong> ${c.news2_total}</div>
              <div><strong>Allergies:</strong> ${esc(c.allergies.length ? c.allergies.join(", ") : "NKDA")}</div>
              <div><strong>Active Meds:</strong> ${esc(c.medications.slice(0, 4).join(", ") || "None")}</div>
              <div><strong>Emergency Contact:</strong> ${esc(c.caregiver_name || "—")} ${esc(c.caregiver_phone || "")}</div>
            </div>
          </div>
        </div>
        <p class="muted" style="margin:10px 0;">${esc(t("qr_note"))}</p>
        <div class="btn-row end">
          <button type="button" class="btn btn-soft btn-sm" id="copyQrPayloadBtn">Copy QR Data</button>
          <button type="button" class="btn btn-primary btn-sm" onclick="window.print()">Print Health Card</button>
        </div>
      `;
      $("#copyQrPayloadBtn")?.addEventListener("click", () => {
        navigator.clipboard?.writeText(c.qr_payload);
        toast("QR summary copied!", "success");
      });
      $("#qrModal").classList.remove("hidden");
    } catch (e) {
      toast(`Could not load ABHA QR card: ${e.message}`, "error");
    }
  }

  /* FEATURE 6: Hands-Free 3-Question Voice Check-In */
  const VOICE_QUESTIONS = {
    en: [
      { q: "Question 1 of 3. What is your main problem? Say fever, breathing, dizziness, vomiting, or chest pain.", opts: [["Fever", "Fever"], ["Shortness of breath / Cough", "Breathing / Cough"], ["Dizziness / Weakness", "Dizzy / Weak"], ["Chest pain / pressure", "Chest Pain"]] },
      { q: "Question 2 of 3. How many days have you had this? Say 1 day, 3 days, or 5 days.", opts: [["1", "1 day"], ["3", "3 days"], ["5", "5+ days"]] },
      { q: "Question 3 of 3. Do you have any danger signs like trouble breathing, bleeding, or confusion? Say yes or no.", opts: [["yes", "Yes — Danger Sign"], ["no", "No"]] },
    ],
    kn: [
      { q: "ಪ್ರಶ್ನೆ 1. ನಿಮ್ಮ ಮುಖ್ಯ ತೊಂದರೆ ಏನು? ಜ್ವರ, ಉಸಿರಾಟ, ತಲೆಸುತ್ತು ಅಥವಾ ಎದೆ ನೋವು?", opts: [["Fever", "ಜ್ವರ"], ["Shortness of breath / Cough", "ಉಸಿರಾಟ / ಕೆಮ್ಮು"], ["Dizziness / Weakness", "ತಲೆಸುತ್ತು"], ["Chest pain / pressure", "ಎದೆ ನೋವು"]] },
      { q: "ಪ್ರಶ್ನೆ 2. ಎಷ್ಟು ದಿನಗಳಿಂದ ಇದೆ? 1, 3 ಅಥವಾ 5 ದಿನಗಳು?", opts: [["1", "1 ದಿನ"], ["3", "3 ದಿನ"], ["5", "5+ ದಿನ"]] },
      { q: "ಪ್ರಶ್ನೆ 3. ಉಸಿರಾಟದ ತೊಂದರೆ, ರಕ್ತಸ್ರಾವ ಅಥವಾ ಗೊಂದಲ ಇದೆಯೇ? ಹೌದು ಅಥವಾ ಇಲ್ಲ ಎಂದು ಹೇಳಿ.", opts: [["yes", "ಹೌದು"], ["no", "ಇಲ್ಲ"]] },
    ],
    hi: [
      { q: "प्रश्न 1. आपकी मुख्य समस्या क्या है? बुखार, सांस, चक्कर या सीने में दर्द?", opts: [["Fever", "बुखार"], ["Shortness of breath / Cough", "सांस / खांसी"], ["Dizziness / Weakness", "चक्कर / कमजोरी"], ["Chest pain / pressure", "सीने में दर्द"]] },
      { q: "प्रश्न 2. यह कितने दिनों से है? 1, 3 या 5 दिन?", opts: [["1", "1 दिन"], ["3", "3 दिन"], ["5", "5+ दिन"]] },
      { q: "प्रश्न 3. क्या सांस फूलना, रक्तस्राव या भ्रम जैसे खतरे के लक्षण हैं? हाँ या नहीं बोलें।", opts: [["yes", "हाँ"], ["no", "नहीं"]] },
    ],
    ta: [
      { q: "கேள்வி 1. உங்கள் முக்கிய பிரச்சனை என்ன? காய்ச்சல், மூச்சு, தலைசுற்றல் அல்லது நெஞ்சு வலி?", opts: [["Fever", "காய்ச்சல்"], ["Shortness of breath / Cough", "மூச்சு / இருமல்"], ["Dizziness / Weakness", "தலைசுற்றல்"], ["Chest pain / pressure", "நெஞ்சு வலி"]] },
      { q: "கேள்வி 2. எத்தனை நாட்களாக உள்ளது? 1, 3 அல்லது 5 நாட்கள்?", opts: [["1", "1 நாள்"], ["3", "3 நாட்கள்"], ["5", "5+ நாட்கள்"]] },
      { q: "கேள்வி 3. மூச்சுத்திணறல் அல்லது இரத்தப்போக்கு உள்ளதா? ஆம் அல்லது இல்லை.", opts: [["yes", "ஆம்"], ["no", "இல்லை"]] },
    ],
  };

  function runVoiceCheckinWizard() {
    const lang = state.language || "en";
    const steps = VOICE_QUESTIONS[lang] || VOICE_QUESTIONS.en;
    const answers = { symptom: "Fever", days: 1, danger: false };
    const status = $("#voiceWizardStatus");
    const optBox = $("#voiceWizardOptions");
    const btn = $("#startVoiceCheckinBtn");
    let stepIdx = 0;

    async function finish() {
      btn.classList.remove("listening");
      optBox.style.display = "none";
      status.textContent = "Computing clinical risk tier...";
      const res = await api("/api/assistant/guided-triage", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          patient_id: state.activePatientId,
          chief_symptom: answers.symptom,
          duration_days: answers.days,
          severity: answers.danger ? "severe" : (answers.days >= 3 ? "moderate" : "mild"),
          follow_ups: answers.danger ? ["breathing_difficulty"] : [],
          language: lang,
          save_to_patient: true,
        }),
      });
      const summary = `${res.care_tier}. ${res.when_to_see_doctor}`;
      status.textContent = `✅ ${summary} (${res.risk_level} — ${res.risk_score}/100)`;
      speakText(summary, lang);
      await refreshDashboard();
      toast(`Voice triage saved: ${res.care_tier}`, res.tier_code === "emergency" ? "error" : "success");
    }

    function handleChoice(val) {
      if (stepIdx === 0) {
        const v = val.toLowerCase();
        if (/(chest|ಎದೆ|सीने|நெஞ்சு)/.test(v)) answers.symptom = "Chest pain / pressure";
        else if (/(breath|cough|ಉಸಿರು|सांस|மூச்சு)/.test(v)) answers.symptom = "Shortness of breath / Cough";
        else if (/(dizz|weak|ತಲೆ|चक्कर|தலை)/.test(v)) answers.symptom = "Dizziness / Weakness";
        else answers.symptom = val.includes(" ") ? val : "Fever";
      } else if (stepIdx === 1) {
        const m = val.match(/(\d+)/);
        answers.days = m ? Math.min(30, Number(m[1])) : (/5/.test(val) ? 5 : (/3/.test(val) ? 3 : 1));
      } else {
        answers.danger = /(yes|ಹೌದು|हाँ|ஆம்|danger)/i.test(val);
      }
      stepIdx += 1;
      if (stepIdx < steps.length) askStep();
      else finish();
    }

    function askStep() {
      const s = steps[stepIdx];
      btn.classList.add("listening");
      status.textContent = s.q;
      optBox.style.display = "flex";
      optBox.innerHTML = s.opts.map(([val, lbl]) => `<button type="button" class="pill" data-vw="${esc(val)}">${esc(lbl)}</button>`).join("");
      $$("[data-vw]").forEach((b) => b.addEventListener("click", () => handleChoice(b.dataset.vw)));
      speakText(s.q, lang);

      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (SR) {
        try {
          const rec = new SR();
          rec.lang = lang === "hi" ? "hi-IN" : lang === "kn" ? "kn-IN" : lang === "ta" ? "ta-IN" : "en-IN";
          rec.interimResults = false;
          rec.onresult = (ev) => handleChoice(ev.results[0][0].transcript);
          setTimeout(() => { try { rec.start(); } catch (_) {} }, 900);
        } catch (_) {}
      }
    }

    askStep();
  }

  async function loadLabAnalysis() {
    if (!state.activePatientId || !$("#labExplainerList")) return;
    try {
      const data = await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/labs/analysis?lang=${encodeURIComponent(state.labLang)}`);
      state.labData = data;
      const list = $("#labExplainerList");
      if (!data.analysis.length) {
        list.innerHTML = `<p class="muted">No lab markers recorded yet. Upload a lab report PDF above.</p>`;
      } else {
        list.innerHTML = data.analysis
          .map(
            (l) => `
            <div class="lab-row ${esc(l.severity)}">
              <div class="lab-row-top">
                <div><strong>${esc(l.label)}:</strong> ${esc(l.value)} ${esc(l.unit)} <span class="muted">(ref ${esc(l.range)})</span></div>
                <span class="badge ${l.severity === "critical" ? "badge-red" : l.severity === "abnormal" ? "badge-amber" : "badge-green"}">${esc(l.status)}</span>
              </div>
              <div class="lab-row-exp">${esc(l.explanation)}</div>
            </div>`
          )
          .join("");
      }

      // Populate trend marker dropdown
      const keys = new Set();
      (data.history || []).forEach((h) => Object.keys(h.labs || {}).forEach((k) => keys.add(k)));
      const keyArr = Array.from(keys);
      const sel = $("#labTrendSelect");
      if (!keyArr.length) {
        sel.innerHTML = `<option>No history</option>`;
        $("#labTrendChart").innerHTML = `<p class="muted">Apply an uploaded report to start longitudinal lab tracking.</p>`;
        return;
      }
      if (!state.labTrendKey || !keyArr.includes(state.labTrendKey)) {
        state.labTrendKey = keyArr[0];
      }
      sel.innerHTML = keyArr.map((k) => `<option value="${esc(k)}">${esc(k.replace("_", " ").toUpperCase())}</option>`).join("");
      sel.value = state.labTrendKey;
      renderLabTrendChart(data.history, state.labTrendKey);
    } catch (_) {}
  }

  function renderLabTrendChart(history, key) {
    const box = $("#labTrendChart");
    const points = (history || [])
      .filter((h) => h.labs && h.labs[key] !== undefined)
      .map((h) => ({ date: h.recorded_date, label: h.label, value: Number(h.labs[key]) }));
    if (!points.length) {
      box.innerHTML = `<p class="muted">No trend data for ${esc(key)}.</p>`;
      return;
    }
    const W = 520, H = 205, padL = 46, padR = 26, padT = 22, padB = 38;
    const vals = points.map((p) => p.value);
    const minV = Math.min(...vals) * 0.9;
    const maxV = Math.max(...vals) * 1.1 + 0.01;
    const x = (i) => (points.length === 1 ? W / 2 : padL + (i / (points.length - 1)) * (W - padL - padR));
    const y = (v) => padT + ((maxV - v) / Math.max(0.01, maxV - minV)) * (H - padT - padB);
    const pts = points.map((p, i) => `${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ");
    const area = `${x(0).toFixed(1)},${H - padB} ${pts} ${x(points.length - 1).toFixed(1)},${H - padB}`;

    let yTicks = "";
    for (let t = 0; t <= 3; t++) {
      const val = minV + ((maxV - minV) * t) / 3;
      const py = y(val);
      yTicks += `<line x1="${padL}" y1="${py}" x2="${W - padR}" y2="${py}" stroke="#e2e8f0" stroke-width="1"/>
                 <text x="${padL - 8}" y="${py + 4}" text-anchor="end" font-size="10.5" fill="#64748b">${val.toFixed(val < 10 ? 1 : 0)}</text>`;
    }

    const dots = points
      .map((p, i) => {
        const cx = x(i), cy = y(p.value);
        return `
          <g>
            <circle cx="${cx}" cy="${cy}" r="5.5" fill="#fff" stroke="#0d9488" stroke-width="2.6">
              <title>${esc(p.date)} (${esc(p.label)}): ${p.value}</title>
            </circle>
            <text x="${cx}" y="${cy - 10}" text-anchor="middle" font-size="10.5" font-weight="700" fill="#0e4d64">${p.value}</text>
            <text x="${cx}" y="${H - 16}" text-anchor="middle" font-size="10" fill="#64748b">${esc(p.date.slice(5))}</text>
          </g>`;
      })
      .join("");

    box.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;">
        ${yTicks}
        <polygon points="${area}" fill="#0d9488" opacity="0.1"/>
        <polyline points="${pts}" fill="none" stroke="#0d9488" stroke-width="2.8" stroke-linejoin="round" stroke-linecap="round"/>
        ${dots}
      </svg>`;
  }

  /* Tab 1: Triage Queue */
  function renderTriage() {
    const { kpis, alerts } = state.dashboard;
    $("#kpiGrid").innerHTML = `
      <div class="kpi-card">
        <div class="kpi-label">Monitored Cohort</div>
        <div class="kpi-value">${kpis.total_patients}</div>
        <div class="kpi-sub">Active post-discharge patients</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Critical Escalation</div>
        <div class="kpi-value red">${kpis.critical_count}</div>
        <div class="kpi-sub">Immediate clinician review</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Active Safety Alerts</div>
        <div class="kpi-value amber">${kpis.active_alerts}</div>
        <div class="kpi-sub">Unacknowledged clinical flags</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Avg. Med Adherence</div>
        <div class="kpi-value green">${kpis.avg_adherence_pct}%</div>
        <div class="kpi-sub">Last 3 check-in window</div>
      </div>
    `;
    renderQueueOnly();

    if (!alerts.length) {
      $("#alertsFeed").innerHTML = `<p class="muted">No clinical alerts active.</p>`;
    } else {
      $("#alertsFeed").innerHTML = alerts
        .map(
          (a) => `
          <div class="alert-item ${a.acknowledged ? "ack" : esc(a.severity)}">
            <div class="alert-top">
              <div>
                <div class="alert-title">${esc(a.title)}</div>
                <div class="alert-meta">${esc(a.patient_name)} • ${esc(a.category.toUpperCase())} • ${esc(a.created_at.replace("T", " "))}</div>
              </div>
              <span class="badge ${badgeClass(a.severity)}">${esc(a.severity)}</span>
            </div>
            <div class="alert-detail">${esc(a.detail)}</div>
            <div class="btn-row" style="margin-top:8px;">
              <button class="btn btn-soft btn-sm" data-open-pt="${esc(a.patient_id)}">Inspect Patient</button>
              ${
                a.acknowledged
                  ? `<span class="muted">✓ Ack by ${esc(a.acknowledged_by)}</span>`
                  : `<button class="btn btn-primary btn-sm" data-ack="${esc(a.id)}">Acknowledge</button>`
              }
            </div>
          </div>`
        )
        .join("");

      $$("[data-ack]").forEach((btn) =>
        btn.addEventListener("click", async () => {
          await api(`/api/alerts/${encodeURIComponent(btn.dataset.ack)}/ack`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ acknowledged_by: "Dr. On-Call" }),
          });
          toast("Alert acknowledged & logged", "success");
          await refreshDashboard();
        })
      );
      $$("[data-open-pt]").forEach((btn) =>
        btn.addEventListener("click", async () => {
          await loadActivePatient(btn.dataset.openPt);
          switchTab("patient");
        })
      );
    }
  }

  function renderQueueOnly() {
    const patients = state.dashboard?.patients || [];
    const filtered = state.riskFilter === "all" ? patients : patients.filter((p) => p.risk_level === state.riskFilter);
    if (!filtered.length) {
      $("#patientQueue").innerHTML = `<p class="muted">No patients in the "${esc(state.riskFilter)}" tier.</p>`;
      return;
    }
    $("#patientQueue").innerHTML = filtered
      .map(
        (p) => `
        <div class="queue-card ${esc(p.badge_color)} ${p.id === state.activePatientId ? "selected" : ""}" data-select-pt="${esc(p.id)}">
          <div>
            <div class="qc-name">
              <span>${esc(p.name)}</span>
              <span class="badge ${badgeClass(p.risk_level)}">${esc(p.risk_level)}</span>
              <span class="chip-neutral">NEWS2: ${p.news2_total}</span>
              ${p.drug_alert_count ? `<span class="badge badge-amber">${p.drug_alert_count} Rx Flag${p.drug_alert_count > 1 ? "s" : ""}</span>` : ""}
            </div>
            <div class="qc-cond">${p.age}y ${esc(p.sex)} • ${esc(p.condition)} • Post-Discharge Day ${p.discharge_day}</div>
            <div class="qc-vitals">
              <span>SpO₂: <strong>${p.latest_spo2}%</strong></span>
              <span>HR: <strong>${p.latest_hr} bpm</strong></span>
              <span>BP: <strong>${esc(p.latest_bp)}</strong></span>
              <span>Adherence: <strong>${p.avg_adherence_pct}%</strong></span>
            </div>
          </div>
          <div class="risk-ring">
            <div class="risk-num ${esc(p.badge_color)}">${p.risk_score}</div>
            <div class="risk-lbl">Risk / 100</div>
          </div>
        </div>`
      )
      .join("");

    $$("[data-select-pt]").forEach((el) =>
      el.addEventListener("click", async () => {
        await loadActivePatient(el.dataset.selectPt);
        switchTab("patient");
      })
    );
  }

  /* Tab 2: Patient Recovery */
  function renderSymptomChips() {
    $("#symptomChips").innerHTML = SYMPTOM_OPTIONS.map(
      ([k, label]) => `<button type="button" class="sym-chip" data-sym="${k}">${esc(label)}</button>`
    ).join("");
    $$("[data-sym]").forEach((btn) =>
      btn.addEventListener("click", () => {
        const s = btn.dataset.sym;
        if (state.selectedSymptoms.has(s)) {
          state.selectedSymptoms.delete(s);
          btn.classList.remove("selected");
        } else {
          state.selectedSymptoms.add(s);
          btn.classList.add("selected");
        }
      })
    );
  }

  function renderPatientView() {
    const b = state.activeBundle;
    if (!b) return;
    const { patient, evaluation, checkins } = b;
    const lvlClass = evaluation.risk_level.toLowerCase();

    $("#patientBanner").innerHTML = `
      <div class="patient-banner ${esc(lvlClass)}">
        <div>
          <div class="pb-title">
            <span>${esc(patient.name)}</span>
            <span class="badge" style="background:rgba(255,255,255,0.2);color:#fff;border-color:rgba(255,255,255,0.35);">${esc(evaluation.risk_level)} Risk</span>
            ${patient.copd_scale2 ? `<span class="badge" style="background:rgba(255,255,255,0.2);color:#fff;">COPD Scale 2</span>` : ""}
          </div>
          <div class="pb-sub">${patient.age}y ${esc(patient.sex)} • ${esc(patient.condition)} • Post-Discharge Day ${evaluation.latest_vitals.day_number} • Caregiver: ${esc(patient.caregiver_name || "Not listed")}</div>
          <div class="pb-action"><strong>Recommended Action:</strong> ${esc(evaluation.escalation_advice)}</div>
        </div>
        <div class="pb-score-box">
          <div class="pb-score-big">${evaluation.risk_score}</div>
          <div class="pb-score-lbl">Composite Risk / 100</div>
          <div style="font-size:11.5px;margin-top:4px;opacity:0.9;">NEWS2: ${evaluation.news2.total} (${esc(evaluation.news2.tier)})</div>
        </div>
      </div>
    `;

    // Prefill check-in form with latest values for quick editing
    const lv = evaluation.latest_vitals;
    $("#ciSpo2").value = lv.spo2;
    $("#ciHr").value = lv.heart_rate;
    $("#ciRr").value = lv.respiratory_rate;
    $("#ciSbp").value = lv.systolic_bp;
    $("#ciDbp").value = lv.diastolic_bp || 80;
    $("#ciTemp").value = lv.temperature_c;
    $("#ciAcvpu").value = lv.consciousness || "A";
    $("#ciO2").checked = Boolean(lv.on_supplemental_o2);
    $("#ciPain").value = lv.pain_score || 0;
    $("#ciAdhTaken").value = lv.adherence_taken ?? Math.max(0, patient.medications.length - 1);
    $("#ciAdhTotal").value = lv.adherence_total ?? Math.max(1, patient.medications.length);

    // Trend chart & signals
    renderTrendChart(checkins, state.chartMetric);
    const sigs = evaluation.trends.signals || [];
    $("#trendSignals").innerHTML = sigs.length
      ? sigs
          .map((s) => `<div class="signal-item ${s.severity === "high" ? "high" : ""}"><strong>${esc(s.metric)}:</strong> ${esc(s.message)}</div>`)
          .join("")
      : `<div class="signal-item ok">No significant negative trajectory drift detected relative to Day 1 baseline.</div>`;

    // NEWS2 breakdown
    const n2 = evaluation.news2;
    $("#news2Meta").textContent = `${n2.scale} • ${n2.recommended_action}`;
    $("#news2TotalBadge").innerHTML = `<span class="badge ${badgeClass(n2.color)}">Score ${n2.total} — ${esc(n2.tier)}</span>`;
    $("#news2Bars").innerHTML = n2.parameters
      .map((p) => {
        const pct = Math.max(8, (p.score / p.max) * 100);
        return `
          <div class="bar-row">
            <div class="bar-label">${esc(p.name)}</div>
            <div class="bar-track"><div class="bar-fill s${p.score}" style="width:${pct}%"></div></div>
            <div class="bar-val">${esc(p.value)} (+${p.score})</div>
          </div>`;
      })
      .join("");

    // SHAP-style explainability bars
    $("#confidenceBadge").textContent = `Confidence ${Math.round(evaluation.confidence * 100)}%`;
    const maxPts = Math.max(10, ...evaluation.contributions.map((c) => c.points));
    $("#contributionBars").innerHTML = evaluation.contributions
      .map((c) => {
        const pct = Math.max(6, (c.points / maxPts) * 100);
        const cls = c.points >= 20 ? "s3" : c.points >= 12 ? "s2" : c.points >= 6 ? "s1" : "s0";
        return `
          <div class="contrib-row">
            <div class="contrib-top">
              <strong>${esc(c.factor)}</strong>
              <span style="font-weight:700;">+${c.points} pts</span>
            </div>
            <div class="bar-track"><div class="bar-fill ${cls}" style="width:${pct}%"></div></div>
            <div class="contrib-sub">${esc(c.detail)}</div>
          </div>`;
      })
      .join("");

    // Medication checklist
    if (!patient.medications.length) {
      $("#patientMedsList").innerHTML = `<p class="muted">No active medications listed. Upload a discharge PDF in RxLens.</p>`;
    } else {
      $("#patientMedsList").innerHTML = patient.medications
        .map(
          (m, idx) => `
          <div class="med-row ${m.taken_today ? "taken" : ""}">
            <div>
              <div class="med-name">${esc(m.name)} <span class="muted">${esc(m.dose)}</span></div>
              <div class="med-meta">${esc((m.schedule || []).join(" · "))} • ${esc(m.purpose || m.frequency)}</div>
            </div>
            <button class="btn btn-sm ${m.taken_today ? "btn-soft" : "btn-primary"}" data-med-idx="${idx}" data-med-next="${!m.taken_today}">
              ${m.taken_today ? "✓ Taken" : "Mark Taken"}
            </button>
          </div>`
        )
        .join("");

      $$("[data-med-idx]").forEach((btn) =>
        btn.addEventListener("click", async () => {
          await api(`/api/patients/${encodeURIComponent(patient.id)}/medications/${btn.dataset.medIdx}/toggle`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ taken_today: btn.dataset.medNext === "true" }),
          });
          await loadActivePatient(patient.id);
          toast("Medication status updated", "success");
        })
      );
    }
  }

  function renderTrendChart(checkins, metric) {
    const box = $("#trendChart");
    if (!checkins || !checkins.length) {
      box.innerHTML = `<p class="muted">No check-ins recorded yet.</p>`;
      return;
    }
    const cfg = {
      spo2: { label: "SpO₂ %", color: "#0e4d64", unit: "%", thresh: 93, minPad: 86, maxPad: 100 },
      heart_rate: { label: "Heart Rate", color: "#be123c", unit: " bpm", thresh: 100, minPad: 55, maxPad: 135 },
      systolic_bp: { label: "Systolic BP", color: "#b45309", unit: " mmHg", thresh: 145, minPad: 85, maxPad: 175 },
      respiratory_rate: { label: "Resp Rate", color: "#0d9488", unit: "/min", thresh: 21, minPad: 10, maxPad: 30 },
    }[metric];

    const W = 640, H = 220, padL = 48, padR = 24, padT = 22, padB = 34;
    const vals = checkins.map((c) => Number(c[metric]));
    const minV = Math.min(cfg.minPad, ...vals) - 1;
    const maxV = Math.max(cfg.maxPad, ...vals) + 1;

    const x = (i) => (checkins.length === 1 ? W / 2 : padL + (i / (checkins.length - 1)) * (W - padL - padR));
    const y = (v) => padT + ((maxV - v) / Math.max(1, maxV - minV)) * (H - padT - padB);

    const pts = checkins.map((c, i) => `${x(i).toFixed(1)},${y(Number(c[metric])).toFixed(1)}`).join(" ");
    const areaPts = `${x(0).toFixed(1)},${H - padB} ${pts} ${x(checkins.length - 1).toFixed(1)},${H - padB}`;

    let yTicks = "";
    for (let t = 0; t <= 4; t++) {
      const val = minV + ((maxV - minV) * t) / 4;
      const py = y(val);
      yTicks += `<line x1="${padL}" y1="${py}" x2="${W - padR}" y2="${py}" stroke="#e2e8f0" stroke-width="1"/>
                 <text x="${padL - 8}" y="${py + 4}" text-anchor="end" font-size="11" fill="#64748b">${Math.round(val)}</text>`;
    }

    const threshY = y(cfg.thresh);
    const threshLine =
      cfg.thresh >= minV && cfg.thresh <= maxV
        ? `<line x1="${padL}" y1="${threshY}" x2="${W - padR}" y2="${threshY}" stroke="#be123c" stroke-width="1.2" stroke-dasharray="5 4" opacity="0.7"/>
           <text x="${W - padR}" y="${threshY - 5}" text-anchor="end" font-size="10" fill="#be123c" font-weight="600">Alert threshold ${cfg.thresh}${cfg.unit}</text>`
        : "";

    const circles = checkins
      .map((c, i) => {
        const cx = x(i);
        const cy = y(Number(c[metric]));
        return `
          <g>
            <circle cx="${cx}" cy="${cy}" r="5.5" fill="#fff" stroke="${cfg.color}" stroke-width="2.5">
              <title>Day ${c.day_number}: ${c[metric]}${cfg.unit}</title>
            </circle>
            <text x="${cx}" y="${cy - 10}" text-anchor="middle" font-size="10.5" font-weight="700" fill="${cfg.color}">${c[metric]}</text>
            <text x="${cx}" y="${H - 12}" text-anchor="middle" font-size="11" fill="#64748b">Day ${c.day_number}</text>
          </g>`;
      })
      .join("");

    box.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;">
        ${yTicks}
        ${threshLine}
        <polygon points="${areaPts}" fill="${cfg.color}" opacity="0.09"/>
        <polyline points="${pts}" fill="none" stroke="${cfg.color}" stroke-width="2.8" stroke-linejoin="round" stroke-linecap="round"/>
        ${circles}
      </svg>`;
  }

  /* Tab 3: RxLens */
  async function loadSamples() {
    try {
      state.samples = await api("/api/samples");
      $("#samplePdfButtons").innerHTML = state.samples
        .map(
          (s) =>
            `<button class="pill" data-sample="${esc(s.filename)}">📄 ${esc(s.label.replace("Discharge ", ""))}</button>`
        )
        .join("");
      $$("[data-sample]").forEach((btn) =>
        btn.addEventListener("click", async () => {
          try {
            const parsed = await api(`/api/samples/${encodeURIComponent(btn.dataset.sample)}/parse`, { method: "POST" });
            renderRxResults(parsed);
            toast(`Parsed real PDF: ${btn.dataset.sample}`, "success");
          } catch (e) {
            toast(e.message, "error");
          }
        })
      );
    } catch (_) {}
  }

  function renderActivePatientRxAlerts() {
    const b = state.activeBundle;
    if (!b) return;
    const alerts = b.drug_alerts || [];
    if (!alerts.length) {
      $("#activePatientDrugAlerts").innerHTML = `<div class="signal-item ok">No medication or lab conflicts detected for ${esc(b.patient.name)}.</div>`;
      return;
    }
    $("#activePatientDrugAlerts").innerHTML = alerts
      .map(
        (a) => `
        <div class="alert-item ${esc(a.severity)}">
          <div class="alert-top">
            <div class="alert-title">${esc(a.title)}</div>
            <span class="badge ${badgeClass(a.severity)}">${esc(a.severity)}</span>
          </div>
          <div class="alert-detail">${esc(a.recommendation)}</div>
          <div class="alert-meta">${esc(a.source)}</div>
        </div>`
      )
      .join("");
  }

  function renderRxResults(parsed) {
    state.lastParsedRx = parsed;
    $("#rxResultsCard").style.display = "block";
    $("#applyToPatientBtn").disabled = false;
    $("#rxResultTitle").textContent = parsed.filename ? `Extracted from ${parsed.filename}` : "Extracted Clinical Summary";
    $("#rxResultMeta").textContent = parsed.diagnosis ? `Diagnosis: ${parsed.diagnosis}` : "Structured extraction complete via RxLens rule engine";

    const s = parsed.summary;
    $("#rxSummaryChips").innerHTML = `
      <span class="chip-neutral">${s.meds_found} Medications</span>
      <span class="chip-neutral">${s.labs_found} Labs</span>
      <span class="badge ${s.critical_or_high ? "badge-red" : "badge-green"}">${s.alerts_found} Safety Flag${s.alerts_found === 1 ? "" : "s"}</span>
    `;

    $("#rxExtractedMeds").innerHTML = parsed.medications.length
      ? parsed.medications
          .map(
            (m) => `
            <div class="med-row">
              <div>
                <div class="med-name">${esc(m.name)} <span class="muted">${esc(m.dose)}</span></div>
                <div class="med-meta">${esc(m.frequency)} • ${esc((m.schedule || []).join(" · "))} — ${esc(m.purpose)}</div>
              </div>
            </div>`
          )
          .join("")
      : `<p class="muted">No recognized medications found.</p>`;

    const kvItems = [
      ...Object.entries(parsed.labs || {}).map(([k, v]) => [k.replace("_", " "), v]),
      ...Object.entries(parsed.vitals || {}).map(([k, v]) => [k.replace("_", " "), v]),
    ];
    $("#rxExtractedLabs").innerHTML = kvItems.length
      ? kvItems.map(([k, v]) => `<div class="kv-box"><div class="kv-k">${esc(k)}</div><div class="kv-v">${esc(v)}</div></div>`).join("")
      : `<p class="muted">No lab values detected.</p>`;

    $("#rxExtractedAlerts").innerHTML = parsed.safety_alerts.length
      ? parsed.safety_alerts
          .map(
            (a) => `
            <div class="alert-item ${esc(a.severity)}">
              <div class="alert-top">
                <div class="alert-title">${esc(a.title)}</div>
                <span class="badge ${badgeClass(a.severity)}">${esc(a.severity)}</span>
              </div>
              <div class="alert-detail">${esc(a.mechanism)}</div>
              <div class="alert-detail"><strong>Action:</strong> ${esc(a.recommendation)}</div>
            </div>`
          )
          .join("")
      : `<div class="signal-item ok">No rule-based interaction alerts found in this document.</div>`;
  }

  async function runCandidateCheck(drugName) {
    if (!drugName.trim()) return;
    $("#candidateDrugInput").value = drugName;
    const res = await api("/api/safety/check-candidate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ patient_id: state.activePatientId, candidate_drug: drugName.trim() }),
    });
    const box = $("#candidateResult");
    const cls = res.verdict === "unsafe" ? "unsafe" : res.verdict === "caution" ? "caution" : "safe";
    const headline =
      res.verdict === "unsafe"
        ? `⛔ High-Risk Conflict: ${res.candidate}`
        : res.verdict === "caution"
        ? `⚠️ Caution: ${res.candidate}`
        : `✅ No Rule-Based Conflict: ${res.candidate}`;
    box.className = `checker-result ${cls}`;
    box.innerHTML = `
      <strong>${esc(headline)}</strong>
      <p style="margin:5px 0 0;font-size:12.6px;">${esc(res.message)}</p>
      ${res.alerts
        .map(
          (a) => `<div style="margin-top:8px;padding-top:8px;border-top:1px solid rgba(0,0,0,0.08);font-size:12.2px;">
            <strong>[${esc(a.severity.toUpperCase())}] ${esc(a.title)}</strong><br/>${esc(a.recommendation)}
          </div>`
        )
        .join("")}
    `;
  }

  /* Tab 4: Voice & Grounded Care Assistant */
  function addWelcomeMessage() {
    const welcomeByLang = {
      en: "Hello! I am SwasthyaSetu AI's grounded health & recovery guide. Ask about symptoms, your lab report, recovery diet, or medicines (e.g., \"Can I take ibuprofen?\"). You can also ask in English and say \"explain in Kannada\" or \"in Hindi\".",
      kn: "ನಮಸ್ಕಾರ! ನಾನು ಸ್ವಾಸ್ಥ್ಯಸೇತು AI ಆರೋಗ್ಯ ಮಾರ್ಗದರ್ಶಿ. ನಿಮ್ಮ ಲಕ್ಷಣಗಳು, ಲ್ಯಾಬ್ ವರದಿ (ಉದಾ: ಹಿಮೋಗ್ಲೋಬಿನ್), ಆಹಾರ ಅಥವಾ ಔಷಧಿಗಳ ಬಗ್ಗೆ ಕನ್ನಡದಲ್ಲಿ ಕೇಳಿ ಅಥವಾ ಮಾತನಾಡಿ. ತುರ್ತು ಲಕ್ಷಣಗಳಿಗೆ ತಕ್ಷಣ 108 ಸೂಚನೆ ನೀಡಲಾಗುತ್ತದೆ.",
      hi: "नमस्ते! मैं स्वास्थ्यसेतु AI का स्वास्थ्य और रिकवरी गाइड हूँ। लक्षण, अपनी लैब रिपोर्ट (जैसे हीमोग्लोबिन/किडनी), आहार या दवाओं के बारे में हिंदी में पूछें या बोलें। आपातकालीन संकेतों पर तुरंत 108 चेतावनी मिलेगी।",
      ta: "வணக்கம்! நான் ஸ்வாஸ்த்யசேது AI ஆரோக்கிய வழிகாட்டி. அறிகுறிகள், ஆய்வக அறிக்கை, உணவு அல்லது மருந்துகள் குறித்து தமிழில் கேளுங்கள் அல்லது பேசுங்கள்.",
    };
    const box = $("#chatMessages");
    if (!box) return;
    box.innerHTML = "";
    appendChatMessage("bot", welcomeByLang[state.language] || welcomeByLang.en, {
      mode: t("engine_offline"),
      emergency: false,
    });
  }

  function appendChatMessage(role, text, meta = {}) {
    const div = document.createElement("div");
    div.className = `msg ${role} ${meta.emergency ? "emergency" : ""}`;
    div.innerHTML = `${esc(text)}`;
    if (role === "bot") {
      const m = document.createElement("div");
      m.className = "msg-meta";
      m.innerHTML = `<span>${esc(meta.mode || "SwasthyaSetu AI")}</span>`;
      const spk = document.createElement("button");
      spk.className = "speak-btn";
      spk.textContent = t("listen_btn", "🔊 Listen");
      spk.addEventListener("click", () => speakText(text, meta.lang || state.language));
      m.appendChild(spk);
      div.appendChild(m);
    }
    $("#chatMessages").appendChild(div);
    $("#chatMessages").scrollTop = $("#chatMessages").scrollHeight;
  }

  function speakText(text, lang) {
    if (!("speechSynthesis" in window)) {
      toast("Speech synthesis is not supported in this browser.", "error");
      return;
    }
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text.replace(/[🚨⚠️✅⛔]/g, ""));
    u.lang = lang === "hi" ? "hi-IN" : lang === "kn" ? "kn-IN" : lang === "ta" ? "ta-IN" : "en-IN";
    u.rate = 0.94;
    window.speechSynthesis.speak(u);
  }

  async function sendAssistantQuery(q) {
    if (!q.trim()) return;
    appendChatMessage("user", q);
    $("#assistantInput").value = "";
    try {
      const res = await api("/api/assistant/query", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ patient_id: state.activePatientId, query: q, language: state.language }),
      });
      const langBadge = res.detected_language ? ` • ${res.detected_language.toUpperCase()}` : "";
      const labBadge = res.lab_connected ? " • Lab-Linked" : "";
      appendChatMessage("bot", res.answer, { mode: `${res.mode}${langBadge}${labBadge}`, emergency: res.guardrail.triggered, lang: res.detected_language || state.language });

      const gb = $("#guardrailBox");
      if (res.guardrail.triggered) {
        gb.className = "guardrail-box triggered";
        gb.innerHTML = `<strong>🚨 Emergency Guardrail Intercepted (${esc(res.guardrail.hotline || "108 / 112")})</strong><p>${esc(res.guardrail.reasons.join("; "))}</p><p style="margin-top:6px;">${esc(res.guardrail.action)}</p>`;
      } else {
        gb.className = "guardrail-box safe";
        gb.innerHTML = `<strong>✓ Guardrail Clear — Grounded Response</strong><p>Mode: ${esc(res.mode)}${labBadge}</p>`;
      }

      $("#citationsBox").innerHTML = res.citations
        .map(
          (c) => `
          <div class="cite-card">
            <div class="cite-title">[${esc(c.id)}] ${esc(c.title)}</div>
            <div class="cite-src">${esc(c.source)} • Vector Sim ${c.vector_sim ?? "—"} • Hybrid ${c.relevance}</div>
            <div class="cite-excerpt">${esc(c.excerpt)}</div>
          </div>`
        )
        .join("");
    } catch (e) {
      toast(e.message, "error");
    }
  }

  /* Tab 5: Handoff SOAP Brief */
  async function loadHandoff() {
    if (!state.activePatientId) return;
    const h = await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/handoff`);
    const labsHtml = Object.entries(h.soap.O.labs || {})
      .map(([k, v]) => `<span class="chip-neutral">${esc(k.toUpperCase())}: <strong>${esc(v)}</strong></span>`)
      .join(" ");

    $("#handoffSheet").innerHTML = `
      <div class="soap-header">
        <div>
          <h2 style="font-size:20px;color:var(--primary);margin:0;">SwasthyaSetu AI — Clinical Handoff Brief (SOAP)</h2>
          <p class="muted" style="margin-top:3px;"><strong>${esc(h.patient_name)}</strong> (${esc(h.patient_id)}) • ${esc(h.age_sex)} • ${esc(h.condition)}</p>
          <p class="muted">Allergies: <strong>${esc(h.allergies.length ? h.allergies.join(", ") : "NKDA")}</strong> • Comorbidities: ${esc(h.comorbidities.join(", ") || "None listed")}</p>
        </div>
        <div style="text-align:right;">
          <span class="badge ${badgeClass(h.risk_level)}" style="font-size:13px;padding:5px 12px;">${esc(h.risk_level)} • ${h.risk_score}/100</span>
          <div class="muted" style="margin-top:6px;">NEWS2: <strong>${h.news2_total} (${esc(h.news2_tier)})</strong></div>
        </div>
      </div>

      <div class="soap-block">
        <h4>S — Subjective</h4>
        <p style="margin:0;">${esc(h.soap.S)}</p>
      </div>

      <div class="soap-block">
        <h4>O — Objective (Latest Vitals &amp; Labs)</h4>
        <p style="margin:0 0 8px;font-weight:600;">${esc(h.soap.O.vitals_summary)}</p>
        <div class="chip-row">${labsHtml || `<span class="muted">No labs recorded</span>`}</div>
      </div>

      <div class="soap-block">
        <h4>A — Assessment &amp; Automated Risk Signals</h4>
        <ul>${h.soap.A.map((line) => `<li>${esc(line)}</li>`).join("")}</ul>
      </div>

      <div class="soap-block">
        <h4>P — Plan &amp; Escalation</h4>
        <ul>${h.soap.P.map((line) => `<li>${esc(line)}</li>`).join("")}</ul>
      </div>

      <div class="soap-block">
        <h4>Active Medication Reconciliation</h4>
        <table class="soap-table">
          <thead><tr><th>Medication</th><th>Dose</th><th>Frequency</th><th>Schedule</th><th>Today</th><th>Purpose</th></tr></thead>
          <tbody>
            ${h.medications
              .map(
                (m) => `<tr>
                  <td><strong>${esc(m.name)}</strong></td>
                  <td>${esc(m.dose)}</td>
                  <td>${esc(m.frequency)}</td>
                  <td>${esc((m.schedule || []).join(" · "))}</td>
                  <td>${m.taken_today ? "✓ Taken" : "Pending"}</td>
                  <td>${esc(m.purpose)}</td>
                </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>

      <div style="margin-top:18px;padding-top:10px;border-top:1px solid var(--border);font-size:11.5px;color:var(--text-muted);">
        ${esc(h.disclaimer)}
      </div>
    `;
  }

  /* Tab 6: AI Lab & Benchmark */
  async function loadAudit() {
    const logs = await api("/api/audit");
    $("#auditLogList").innerHTML = logs
      .map(
        (l) => `
        <div class="audit-row">
          <div class="audit-top"><span>${esc(l.event_type)}</span><span class="muted">${esc(l.timestamp.replace("T", " "))}</span></div>
          <div>${esc(l.summary)}</div>
        </div>`
      )
      .join("");
  }

  async function executeBenchmark() {
    const res = await api("/api/benchmark/run");
    const m = res.metrics;
    $("#benchmarkMetrics").innerHTML = `
      <div class="kpi-card"><div class="kpi-label">Cases Passed</div><div class="kpi-value green">${res.passed_cases}/${res.total_cases}</div><div class="kpi-sub">Accuracy ${m.accuracy}%</div></div>
      <div class="kpi-card"><div class="kpi-label">Sensitivity</div><div class="kpi-value green">${m.sensitivity}%</div><div class="kpi-sub">Red-flag recall</div></div>
      <div class="kpi-card"><div class="kpi-label">Specificity</div><div class="kpi-value">${m.specificity}%</div><div class="kpi-sub">Low false alarms</div></div>
      <div class="kpi-card"><div class="kpi-label">F1 Score</div><div class="kpi-value">${m.f1_score}%</div><div class="kpi-sub">Precision ${m.precision}%</div></div>
    `;
    $("#benchmarkTable").innerHTML = `
      <table class="soap-table">
        <thead><tr><th>ID</th><th>Category</th><th>Synthetic Test Case</th><th>Engine Output</th><th>Status</th></tr></thead>
        <tbody>
          ${res.results
            .map(
              (r) => `<tr>
                <td><strong>${esc(r.id)}</strong></td>
                <td>${esc(r.category)}</td>
                <td>${esc(r.label)}</td>
                <td>${esc(r.detail)}</td>
                <td><span class="badge ${r.passed ? "badge-green" : "badge-red"}">${r.passed ? "PASS" : "FAIL"}</span></td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>
      <p class="muted" style="margin-top:8px;">${esc(res.note)}</p>
    `;
    toast(`Benchmark finished: ${res.passed_cases}/${res.total_cases} passed`, "success");
    await loadAudit();
    // Also load village hotspots when triage renders
    if (state.activeTab === "triage") loadVillageHotspots();
    if (state.activeTab === "assistant") loadEmergencyFacilities();
  }

  /* Event Bindings */
  function bindEvents() {
    // Visual Pill-Box: Add Pill & Schedule Form
    // Floating SOS Panic Button
    $("#floatingSosBtn")?.addEventListener("click", openSosModal);
    $("#closeSosBtn")?.addEventListener("click", () => $("#sosModal")?.classList.add("hidden"));

    // Visit Doctor Pack PDF Modal
    $("#visitDoctorPackBtn")?.addEventListener("click", openVisitDoctorPack);
    $("#closeVisitPackBtn")?.addEventListener("click", () => {
      $("#visitPackModal")?.classList.add("hidden");
      document.body.classList.remove("printing-visit-pack");
    });

    // Family Member Switcher & Modal
    $("#familyMemberSelect")?.addEventListener("change", async (e) => {
      const targetPid = e.target.value;
      if (targetPid) {
        if (state.user) state.user.patient_id = targetPid;
        await loadActivePatient(targetPid);
        toast("Switched family member profile");
      }
    });
    $("#openFamilyModalBtn")?.addEventListener("click", () => $("#familyModal")?.classList.remove("hidden"));
    $("#closeFamilyBtn")?.addEventListener("click", () => $("#familyModal")?.classList.add("hidden"));
    $("#cancelFamilyBtn")?.addEventListener("click", () => $("#familyModal")?.classList.add("hidden"));
    $("#familyForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!state.user) return;
      try {
        const added = await api(`/api/users/${encodeURIComponent(state.user.id)}/family`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: $("#fmName").value.trim(),
            relation: $("#fmRelation").value,
            age: Number($("#fmAge").value),
            sex: $("#fmSex").value,
            condition: $("#fmCondition").value.trim() || "Family Health Monitoring",
            language: state.language,
          }),
        });
        $("#familyForm").reset();
        $("#familyModal")?.classList.add("hidden");
        state.user.patient_id = added.patient_id;
        await loadFamilyMembers(added.patient_id);
        await loadActivePatient(added.patient_id);
        toast(`Added ${added.name} (${added.relation})!`, "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Photo Wound / Symptom Tracker upload
    $("#symptomPhotoInput")?.addEventListener("change", (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        const img = new Image();
        img.onload = () => {
          const canvas = document.createElement("canvas");
          const maxW = 480;
          const scale = Math.min(1, maxW / img.width);
          canvas.width = Math.round(img.width * scale);
          canvas.height = Math.round(img.height * scale);
          canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
          const list = _getPhotos();
          list.push({ date: new Date().toISOString().slice(0, 10), dataUrl: canvas.toDataURL("image/jpeg", 0.72) });
          localStorage.setItem(_photoStorageKey(), JSON.stringify(list.slice(-8)));
          renderSymptomPhotos();
          toast("Symptom photo saved privately!", "success");
        };
        img.src = String(reader.result || "");
      };
      reader.readAsDataURL(file);
      e.target.value = "";
    });
    $("#toggleAddPillBtn")?.addEventListener("click", () => {
      const form = $("#addPillForm");
      if (!form) return;
      const open = form.style.display === "none" || !form.style.display;
      form.style.display = open ? "block" : "none";
      if (open) $("#newPillName")?.focus();
    });
    $("#cancelAddPillBtn")?.addEventListener("click", () => {
      if ($("#addPillForm")) $("#addPillForm").style.display = "none";
    });
    $$("#newPillScheduleChips .sym-chip").forEach((chip) =>
      chip.addEventListener("click", () => chip.classList.toggle("selected"))
    );
    $("#addPillForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!state.activePatientId) return;
      const name = $("#newPillName").value.trim();
      const dose = $("#newPillDose").value.trim() || "1 tablet";
      const purpose = $("#newPillPurpose").value.trim();
      const stockRaw = $("#newPillStock")?.value?.trim();
      const stock_left = stockRaw ? Math.max(0, Number(stockRaw)) : null;
      const schedule = $$("#newPillScheduleChips .sym-chip.selected").map((c) => c.dataset.pslot);
      if (!name) {
        toast("Please enter a pill / medicine name.", "error");
        return;
      }
      if (!schedule.length) {
        toast("Select at least one schedule time (Morning / Afternoon / Night / As needed).", "error");
        return;
      }
      try {
        const updated = await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/medications`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name, dose, schedule, purpose, stock_left }),
        });
        state.activeBundle = updated;
        $("#addPillForm").reset();
        $("#newPillDose").value = "500 mg";
        $$("#newPillScheduleChips .sym-chip").forEach((c) => c.classList.toggle("selected", c.dataset.pslot === "Morning"));
        $("#addPillForm").style.display = "none";
        await loadActivePatient(state.activePatientId);
        const flagCount = (updated.drug_alerts || []).filter((a) => a.drugs.some((d) => d.toLowerCase().includes(name.toLowerCase()))).length;
        if (flagCount > 0) {
          toast(`Added ${name} — ⚠️ ${flagCount} safety alert(s) detected! Check Reports & MedSafe.`, "error");
        } else {
          toast(`Added ${name} (${schedule.join(", ")}) to Visual Pill-Box!`, "success");
        }
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Personal Daily Wellness Goal Buttons
    $("#addWaterBtn")?.addEventListener("click", () => {
      const w = _getWellness();
      w.water = Math.min(12, (w.water || 0) + 1);
      _saveWellness(w);
      toast(`Water logged: ${w.water} / 8 glasses`, "success");
    });
    $("#resetWaterBtn")?.addEventListener("click", () => {
      const w = _getWellness();
      w.water = 0;
      _saveWellness(w);
    });
    $("#addWalkBtn")?.addEventListener("click", () => {
      const w = _getWellness();
      w.walk = Math.min(120, (w.walk || 0) + 10);
      _saveWellness(w);
      toast(`Walking logged: ${w.walk} / 30 min`, "success");
    });
    $("#resetWalkBtn")?.addEventListener("click", () => {
      const w = _getWellness();
      w.walk = 0;
      _saveWellness(w);
    });

    // My Health Profile Save
    $("#myProfileForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!state.activePatientId) return;
      const splitList = (v) => v.split(",").map((s) => s.trim()).filter(Boolean);
      try {
        await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/profile`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            age: Number($("#mpAge").value),
            sex: $("#mpSex").value,
            condition: $("#mpCondition").value.trim(),
            allergies: splitList($("#mpAllergies").value),
            comorbidities: splitList($("#mpComorb").value),
          }),
        });
        await loadActivePatient(state.activePatientId);
        toast("Your health profile has been saved!", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // My Doctor Appointments Save
    $("#apptForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!state.activePatientId) return;
      try {
        await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/appointments`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            doctor_name: $("#apDoctor").value.trim(),
            appt_date: $("#apDate").value,
            appt_time: $("#apTime").value || "10:00",
            clinic: "PHC / Tele-Consult",
            reason: $("#apReason").value.trim(),
          }),
        });
        $("#apptForm").reset();
        $("#apTime").value = "10:30";
        await loadMyAppointments();
        toast("Appointment saved!", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Caregiver WhatsApp & SMS Alert (live link update + save to SQLite & localStorage fallback)
    $("#waPhoneInput")?.addEventListener("input", (e) => updateWaLinksLive(e.target.value));
    $("#caregiverContactForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const phone = $("#waPhoneInput").value.trim();
      const name = $("#waNameInput").value.trim() || "Family Caregiver";
      const digits = phone.replace(/\D/g, "");
      if (digits.length < 10) {
        toast("Please enter a valid 10-digit WhatsApp mobile number.", "error");
        $("#waPhoneInput").focus();
        return;
      }
      const formatted = digits.length === 10 ? `+91 ${digits.slice(0, 5)} ${digits.slice(5)}` : `+${digits}`;
      if (state.activePatientId) {
        localStorage.setItem(`swasthyasetu_wa_${state.activePatientId}`, JSON.stringify({ name, phone: formatted }));
      }
      updateWaLinksLive(formatted);
      try {
        if (state.activePatientId) {
          const saved = await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/caregiver`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ caregiver_name: name, caregiver_phone: formatted }),
          });
          if (state.activeBundle?.patient) {
            state.activeBundle.patient.caregiver_name = saved.caregiver_name;
            state.activeBundle.patient.caregiver_phone = saved.caregiver_phone;
          }
          $("#waPhoneInput").value = saved.caregiver_phone;
          updateWaLinksLive(saved.caregiver_phone);
          $("#waHintLine").textContent = `✓ Saved to database: ${saved.caregiver_name} (${saved.caregiver_phone})`;
        }
        toast(`WhatsApp number saved (${formatted})!`, "success");
      } catch (_) {
        $("#waPhoneInput").value = formatted;
        $("#waHintLine").textContent = `✓ Saved locally for WhatsApp: ${name} (${formatted})`;
        toast(`WhatsApp number ready (${formatted})!`, "success");
      }
    });
    $("#copyCaregiverBtn")?.addEventListener("click", () => {
      navigator.clipboard?.writeText($("#waPreviewText")?.textContent || "");
      toast("Caregiver alert copied!", "success");
    });

    // Automatic Tablet-Time Reminder controls
    $("#closeAlarmBtn")?.addEventListener("click", () => $("#alarmModal")?.classList.add("hidden"));
    $("#reminderScheduleForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!state.activePatientId) return;
      if ("Notification" in window && Notification.permission === "default") {
        try { await Notification.requestPermission(); } catch (_) {}
      }
      try {
        const s = await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/reminders`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            enabled: $("#remEnabled").checked,
            morning_time: $("#remMorning").value,
            afternoon_time: $("#remAfternoon").value,
            night_time: $("#remNight").value,
            language: state.language,
          }),
        });
        state.reminderSettings = s;
        renderReminderLogs(s.logs);
        toast(`Auto-reminders saved (${s.morning_time}, ${s.afternoon_time}, ${s.night_time})!`, "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    $("#testReminderNowBtn")?.addEventListener("click", async () => {
      if (!state.activePatientId) return;
      const hour = new Date().getHours();
      const slot = hour < 12 ? "Morning" : hour < 18 ? "Afternoon" : "Night";
      try {
        const res = await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/reminders/test`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ slot, language: state.language }),
        });
        showAlarmPopup(res);
        renderReminderLogs(res.settings?.logs);
        toast(`${slot} reminder fired via ${res.channel}!`, "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Feature 4: ABHA QR Health Card Modal
    $("#openQrCardBtn")?.addEventListener("click", openQrHealthCard);
    $("#closeQrBtn")?.addEventListener("click", () => $("#qrModal")?.classList.add("hidden"));

    // Feature 5: Preventive What-If Risk Simulator sliders
    ["#simWalk", "#simSalt", "#simAdh", "#simWt"].forEach((id) =>
      $(id)?.addEventListener("input", updateRiskSimulator)
    );

    // Feature 6: Hands-Free 3-Question Voice Check-In
    $("#startVoiceCheckinBtn")?.addEventListener("click", runVoiceCheckinWizard);

    // Feature 3: GPS Nearby PHC Locator
    $("#locateGpsBtn")?.addEventListener("click", () => {
      if (!navigator.geolocation) {
        toast("GPS unavailable — showing offline village directory", "error");
        loadEmergencyFacilities();
        return;
      }
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          loadEmergencyFacilities(pos.coords.latitude, pos.coords.longitude);
          toast("Location detected — updated Google Maps & OpenStreetMap PHC links!", "success");
        },
        () => {
          toast("Location permission denied — showing offline directory");
          loadEmergencyFacilities();
        }
      );
    });

    // Feature 1: Live Camera Capture + OpenCV Scan Enhancement
    let camStream = null;
    function stopCam() {
      if (camStream) {
        camStream.getTracks().forEach((tr) => tr.stop());
        camStream = null;
      }
      if ($("#cameraPanel")) $("#cameraPanel").style.display = "none";
    }
    $("#openCameraBtn")?.addEventListener("click", async () => {
      const panel = $("#cameraPanel");
      const video = $("#cameraVideo");
      panel.style.display = "block";
      $("#cameraScanResult").innerHTML = "";
      if (!navigator.mediaDevices?.getUserMedia) {
        $("#cameraScanResult").innerHTML = `<div class="signal-item">Camera API unavailable in this browser. Upload a photo/PDF above instead.</div>`;
        return;
      }
      try {
        camStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
        video.srcObject = camStream;
      } catch (err) {
        $("#cameraScanResult").innerHTML = `<div class="signal-item">Could not open camera (${esc(err.message)}). You can upload an image or click a Sample PDF.</div>`;
      }
    });
    $("#closeCameraBtn")?.addEventListener("click", stopCam);
    $("#captureSnapBtn")?.addEventListener("click", async () => {
      const video = $("#cameraVideo");
      const canvas = $("#cameraCanvas");
      if (!video || !video.videoWidth) {
        toast("Camera preview not ready yet — wait 1 second or upload a photo.", "error");
        return;
      }
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      canvas.getContext("2d").drawImage(video, 0, 0);
      const dataUrl = canvas.toDataURL("image/png");
      try {
        const res = await api("/api/rxlens/enhance-scan", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ filename: "camera_scan.png", content_base64: dataUrl }),
        });
        $("#cameraScanResult").innerHTML = `
          <div class="signal-item ok">${esc(res.note)} (${esc(res.dimensions)})</div>
          ${res.enhanced_image ? `<img src="${res.enhanced_image}" alt="Enhanced scan preview" style="max-width:100%;max-height:180px;border-radius:8px;margin-top:8px;border:1px solid var(--border);"/>` : ""}
        `;
        if (res.parsed) renderRxResults(res.parsed);
        toast("Camera scan enhanced with OpenCV!", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Global Language Switchers (Topbar + Auth Gate)
    $("#globalLangSelect")?.addEventListener("change", (e) => applyLanguage(e.target.value, true));
    $("#authLangSelect")?.addEventListener("change", (e) => applyLanguage(e.target.value, false));

    // Auth Gate Step 1: Pick one of the 3 Portals → open Step 2
    $$(".auth-role-card").forEach((card) =>
      card.addEventListener("click", () => showAuthStep2(card.dataset.authRole))
    );

    $("#backToPortalsBtn")?.addEventListener("click", () => showPortalStep1());

    $$(".auth-tab").forEach((tab) =>
      tab.addEventListener("click", () => {
        state.authMode = tab.dataset.authMode;
        $$(".auth-tab").forEach((x) => x.classList.toggle("active", x === tab));
        const isReg = state.authMode === "register";
        const roleLabel = state.authRole === "asha" ? t("role_asha_full") : state.authRole === "patient" ? t("role_patient") : t("role_doctor");
        $("#authPortalHeading").textContent = `${roleLabel} — ${isReg ? t("auth_tab_signup") : t("auth_tab_signin")}`;
        $("#authNameWrap").style.display = isReg ? "flex" : "none";
        $("#authName").required = isReg;
        const curEmail = $("#authEmail").value.trim().toLowerCase();
        const isDemoEmail = ["doctor@swasthyasetu.in", "asha@swasthyasetu.in", "patient@swasthyasetu.in"].includes(curEmail);
        if (isReg) {
          if (isDemoEmail) $("#authEmail").value = "";
          if ($("#authPassword").value === "demo123") $("#authPassword").value = "";
          $("#authPassword").setAttribute("autocomplete", "new-password");
          $("#authName").focus();
        } else {
          if (!curEmail) $("#authEmail").value = `${state.authRole}@swasthyasetu.in`;
          if (!$("#authPassword").value) $("#authPassword").value = "demo123";
          $("#authPassword").setAttribute("autocomplete", "current-password");
        }
        $("#authSubmitBtn").textContent = isReg ? t("auth_signup_btn") : t("auth_signin_btn");
        $("#authError").style.display = "none";
      })
    );

    $("#authForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = $("#authError");
      const submitBtn = $("#authSubmitBtn");
      errBox.style.display = "none";

      const isReg = state.authMode === "register";
      const name = $("#authName").value.trim();
      const email = $("#authEmail").value.trim();
      const password = $("#authPassword").value;

      if (isReg && !name) {
        errBox.textContent = "Please enter your full name.";
        errBox.style.display = "block";
        $("#authName").focus();
        return;
      }
      if (!email || !email.includes("@")) {
        errBox.textContent = "Please enter a valid email address.";
        errBox.style.display = "block";
        $("#authEmail").focus();
        return;
      }
      if (password.length < 4) {
        errBox.textContent = "Password must be at least 4 characters.";
        errBox.style.display = "block";
        $("#authPassword").focus();
        return;
      }

      const prevText = submitBtn.textContent;
      submitBtn.disabled = true;
      submitBtn.textContent = isReg ? "Creating account..." : "Signing in...";

      try {
        const endpoint = isReg ? "/api/auth/register" : "/api/auth/login";
        const payload = isReg
          ? { name, email, password, role: state.authRole, language: state.language }
          : { email, password, role: state.authRole };
        const res = await api(endpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        await enterPortal(res.user);
        toast(isReg ? `Account created! Welcome, ${res.user.name}!` : `Welcome, ${res.user.name}!`, "success");
      } catch (err) {
        errBox.textContent = err.message || "Authentication failed. Make sure the server is running.";
        errBox.style.display = "block";
      } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = prevText;
      }
    });

    $("#continueGuestBtn")?.addEventListener("click", async () => {
      const role = state.authRole || "doctor";
      await enterPortal({
        id: `GUEST-${role.toUpperCase()}`,
        name: "Guest",
        email: "",
        role,
        patient_id: role === "patient" ? "PT-101" : "",
        language: state.language,
        is_guest: true,
      });
      toast(`Entered ${role.toUpperCase()} portal as Guest`);
    });

    $("#openAuthBtn")?.addEventListener("click", () => {
      logoutToPortals();
      toast("Logged out");
    });
    $("#signOutBtn")?.addEventListener("click", () => {
      logoutToPortals();
      toast("Logged out");
    });

    $$(".role-btn").forEach((b) => b.addEventListener("click", () => setRole(b.dataset.role)));
    $$(".nav-item").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));

    // ASHA Referral Slip modal, Print Monthly Report & Outbreak/TB Quick Flag
    $("#closeRefSlipBtn")?.addEventListener("click", () => {
      $("#referralSlipModal")?.classList.add("hidden");
      document.body.classList.remove("printing-ref-slip");
    });
    $("#printAshaReportBtn")?.addEventListener("click", () => {
      document.body.classList.add("printing-asha-report");
      window.print();
      setTimeout(() => document.body.classList.remove("printing-asha-report"), 500);
    });
    $("#ashaOutbreakForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/asha/outbreak-flag", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            village: $("#obVillage").value.trim(),
            flag_type: $("#obType").value,
            cases_count: Number($("#obCount").value) || 1,
            notes: $("#obNotes").value.trim(),
          }),
        });
        state.ashaData = res.dashboard;
        renderAshaDashboard();
        await loadAshaMonthlyReport();
        $("#obNotes").value = "";
        toast(`Reported to PHC / Doctor Hotspot Map: ${res.label}`, "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // ASHA Offline Mode & Sync
    $("#ashaOfflineToggle").addEventListener("change", (e) => {
      state.ashaOffline = e.target.checked;
      const lbl = $("#ashaNetLabel");
      const wrap = e.target.closest(".offline-toggle");
      lbl.textContent = state.ashaOffline ? t("asha_offline") : t("asha_online");
      wrap.classList.toggle("offline", state.ashaOffline);
      toast(state.ashaOffline ? "Offline mode enabled — screenings save locally" : "Back online — ready to sync!");
    });

    $("#ashaSyncBtn").addEventListener("click", async () => {
      const queue = getOfflineQueue();
      if (!queue.length) return;
      let synced = 0;
      const remaining = [];
      for (const item of queue) {
        try {
          await api("/api/asha/households", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(item),
          });
          synced += 1;
        } catch (_) {
          remaining.push(item);
        }
      }
      setOfflineQueue(remaining);
      await loadAshaDashboard();
      toast(`Synced ${synced} offline household record(s) to server!`, "success");
    });

    $$("#ashaFilterPills .pill").forEach((btn) =>
      btn.addEventListener("click", () => {
        $$("#ashaFilterPills .pill").forEach((x) => x.classList.remove("active"));
        btn.classList.add("active");
        state.ashaFilter = btn.dataset.af;
        renderAshaDashboard();
      })
    );

    $("#ashaVoiceBtn").addEventListener("click", () => {
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SR) return toast("Voice recognition requires Chrome/Edge.", "error");
      const lang = $("#ashaLangSelect").value;
      const rec = new SR();
      rec.lang = lang === "hi" ? "hi-IN" : lang === "kn" ? "kn-IN" : lang === "ta" ? "ta-IN" : "en-IN";
      rec.interimResults = false;
      $("#ashaVoiceBtn").classList.add("recording");
      rec.onresult = (e) => {
        const text = e.results[0][0].transcript;
        $("#asNotes").value = ($("#asNotes").value ? $("#asNotes").value + " " : "") + text;
        const tl = text.toLowerCase();
        if (/(fever|बुखार|ಜ್ವರ|காய்ச்சல்)/.test(tl)) state.ashaSymptoms.add("high_fever");
        if (/(bleed|खून|ರಕ್ತ|இரத்தம்)/.test(tl)) state.ashaSymptoms.add("heavy_bleeding");
        if (/(breath|सांस|ಉಸಿರು|மூச்சு)/.test(tl)) state.ashaSymptoms.add("breathing_difficulty");
        if (/(swell|सूजन|ಊತ|வீக்கம்)/.test(tl)) state.ashaSymptoms.add("swelling");
        if (/(headache|vision|सिरदर्द|ತಲೆನೋವು)/.test(tl)) state.ashaSymptoms.add("headache_vision");
        if (/(chest|सीने|ಎದೆ|நெஞ்சு)/.test(tl)) state.ashaSymptoms.add("chest_pain");
        $$("[data-asym]").forEach((b) => b.classList.toggle("selected", state.ashaSymptoms.has(b.dataset.asym)));
        toast("Voice transcript captured!");
      };
      rec.onerror = () => toast("Could not capture voice", "error");
      rec.onend = () => $("#ashaVoiceBtn").classList.remove("recording");
      rec.start();
    });

    $("#ashaForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const numOrNull = (id) => ($(id).value.trim() ? Number($(id).value) : null);
      const payload = {
        name: $("#asName").value.trim(),
        village: $("#asVillage").value.trim(),
        age: Number($("#asAge").value),
        sex: $("#asPregStatus").value !== "none" || $("#asCategory").value === "pregnant" ? "Female" : $("#asSex").value,
        category: $("#asCategory").value,
        language: $("#ashaLangSelect").value,
        pregnancy_status: $("#asPregStatus").value,
        pregnancy_weeks: numOrNull("#asPregWeeks"),
        systolic_bp: numOrNull("#asSbp"),
        diastolic_bp: numOrNull("#asDbp"),
        blood_sugar: numOrNull("#asSugar"),
        vaccine_due: $("#asVaccine").value.trim(),
        symptoms: Array.from(state.ashaSymptoms),
        notes: $("#asNotes").value.trim(),
      };

      if (state.ashaOffline) {
        const q = getOfflineQueue();
        q.push(payload);
        setOfflineQueue(q);
        const sbp = payload.systolic_bp || 120;
        const localHigh = sbp >= 140 || (payload.blood_sugar || 0) >= 200 || payload.symptoms.some((s) => ["heavy_bleeding", "chest_pain", "breathing_difficulty", "convulsions"].includes(s));
        showAshaResult({
          risk_level: localHigh ? "High" : "Low",
          risk_score: localHigh ? 75 : 15,
          action_code: localHigh ? "emergency" : "home",
          action: localHigh ? "Emergency / Urgent Referral (Queued Offline)" : "Advise Home Care (Queued Offline)",
          reasons: ["Saved locally in browser offline queue — full server clinical screening runs on Sync Now."],
        }, payload.name, true);
        toast("Saved offline! Click Sync Now when back online.", "success");
      } else {
        try {
          const res = await api("/api/asha/households", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          });
          state.ashaData = res.dashboard;
          renderAshaDashboard();
          showAshaResult(res.screening, payload.name, false);
          toast(`Screened ${payload.name}: ${res.screening.risk_level} Risk`, res.screening.risk_level === "High" ? "error" : "success");
        } catch (err) {
          toast(err.message, "error");
        }
      }
      $("#ashaForm").reset();
      state.ashaSymptoms.clear();
      $$("[data-asym]").forEach((b) => b.classList.remove("selected"));
    });

    $("#activePatientSelect").addEventListener("change", (e) => loadActivePatient(e.target.value));

    $$("#riskFilterPills .pill").forEach((btn) =>
      btn.addEventListener("click", () => {
        $$("#riskFilterPills .pill").forEach((x) => x.classList.remove("active"));
        btn.classList.add("active");
        state.riskFilter = btn.dataset.filter;
        renderQueueOnly();
      })
    );

    $$("#chartMetricTabs .pill").forEach((btn) =>
      btn.addEventListener("click", () => {
        $$("#chartMetricTabs .pill").forEach((x) => x.classList.remove("active"));
        btn.classList.add("active");
        state.chartMetric = btn.dataset.metric;
        if (state.activeBundle) renderTrendChart(state.activeBundle.checkins, state.chartMetric);
      })
    );

    $("#simulateDeteriorationBtn").addEventListener("click", () => {
      $("#ciSpo2").value = 90;
      $("#ciHr").value = 122;
      $("#ciRr").value = 25;
      $("#ciSbp").value = 96;
      $("#ciTemp").value = 38.7;
      $("#ciAcvpu").value = "C";
      $("#ciAdhTaken").value = 1;
      $("#ciNotes").value = "Simulated rapid deterioration alert for live hackathon demo.";
      state.selectedSymptoms.add("shortness_of_breath");
      state.selectedSymptoms.add("confusion");
      $$("[data-sym]").forEach((b) => b.classList.toggle("selected", state.selectedSymptoms.has(b.dataset.sym)));
      toast("Spike values populated — click 'Log Check-In' to trigger escalation");
    });

    $("#checkinForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!state.activePatientId) return;
      const payload = {
        spo2: Number($("#ciSpo2").value),
        heart_rate: Number($("#ciHr").value),
        respiratory_rate: Number($("#ciRr").value),
        systolic_bp: Number($("#ciSbp").value),
        diastolic_bp: Number($("#ciDbp").value),
        temperature_c: Number($("#ciTemp").value),
        consciousness: $("#ciAcvpu").value,
        on_supplemental_o2: $("#ciO2").checked,
        pain_score: Number($("#ciPain").value),
        adherence_taken: Number($("#ciAdhTaken").value),
        adherence_total: Number($("#ciAdhTotal").value),
        symptoms: Array.from(state.selectedSymptoms),
        notes: $("#ciNotes").value.trim(),
      };
      try {
        await api(`/api/patients/${encodeURIComponent(state.activePatientId)}/checkins`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        state.selectedSymptoms.clear();
        $$("[data-sym]").forEach((b) => b.classList.remove("selected"));
        $("#ciNotes").value = "";
        await refreshDashboard();
        toast("Check-in saved & risk score recomputed live!", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // RxLens Drag & Drop
    const dz = $("#dropZone");
    const fi = $("#rxFileInput");
    dz.addEventListener("click", () => fi.click());
    dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
    dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
    dz.addEventListener("drop", (e) => {
      e.preventDefault();
      dz.classList.remove("dragover");
      if (e.dataTransfer.files[0]) uploadRxFile(e.dataTransfer.files[0]);
    });
    fi.addEventListener("change", () => { if (fi.files[0]) uploadRxFile(fi.files[0]); });

    async function uploadRxFile(file) {
      try {
        const b64 = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(String(reader.result || ""));
          reader.onerror = () => reject(new Error("Could not read selected file"));
          reader.readAsDataURL(file);
        });
        const parsed = await api("/api/rxlens/parse-file", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ filename: file.name, content_base64: b64 }),
        });
        renderRxResults(parsed);
        toast(`Extracted ${parsed.summary.meds_found} meds & ${parsed.summary.alerts_found} flags`, "success");
      } catch (e) {
        toast(e.message, "error");
      }
    }

    $("#parseTextBtn").addEventListener("click", async () => {
      const text = $("#rxTextArea").value.trim();
      if (!text) return toast("Paste prescription or discharge text first", "error");
      const parsed = await api("/api/rxlens/parse-text", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      renderRxResults(parsed);
      toast("Text analyzed successfully", "success");
    });

    $("#applyToPatientBtn").addEventListener("click", async () => {
      if (!state.lastParsedRx || !state.activePatientId) return;
      const text = state.lastParsedRx.raw_preview || $("#rxTextArea").value;
      await api("/api/rxlens/parse-text", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, patient_id: state.activePatientId, apply_to_patient: true }),
      });
      await refreshDashboard();
      toast("Extracted Rx & labs applied to active patient!", "success");
    });

    $("#candidateCheckForm").addEventListener("submit", (e) => {
      e.preventDefault();
      runCandidateCheck($("#candidateDrugInput").value);
    });
    $$(".quick-drugs .pill").forEach((b) => b.addEventListener("click", () => runCandidateCheck(b.dataset.drug)));

    // Lab Explainer language switch & trend marker select
    $$("#labLangSwitch .pill").forEach((b) =>
      b.addEventListener("click", async () => {
        $$("#labLangSwitch .pill").forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        state.labLang = b.dataset.llang;
        await loadLabAnalysis();
      })
    );
    $("#labTrendSelect").addEventListener("change", (e) => {
      state.labTrendKey = e.target.value;
      if (state.labData) renderLabTrendChart(state.labData.history, state.labTrendKey);
    });

    // Guided Doctor-Style Symptom Triage
    $("#guidedTriageForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const tempVal = $("#gtTemp").value.trim();
        const res = await api("/api/assistant/guided-triage", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            patient_id: state.activePatientId,
            chief_symptom: $("#gtSymptom").value,
            duration_days: Number($("#gtDuration").value),
            severity: $("#gtSeverity").value,
            fever_c: tempVal ? Number(tempVal) : null,
            follow_ups: Array.from(state.gtFollowUps),
            language: state.language,
            save_to_patient: true,
          }),
        });
        const out = $("#guidedTriageResult");
        out.style.display = "block";
        out.className = `triage-output ${esc(res.tier_code)}`;
        out.innerHTML = `
          <div class="triage-head">
            <div>
              <div class="triage-tier">${esc(res.care_tier)}</div>
              <div class="muted">When to see a doctor: <strong>${esc(res.when_to_see_doctor)}</strong></div>
            </div>
            <span class="badge ${res.tier_code === "emergency" ? "badge-red" : res.tier_code === "phc" ? "badge-amber" : "badge-green"}">Risk: ${esc(res.risk_level)} (${res.risk_score}/100)</span>
          </div>
          <div class="triage-cols">
            <div>
              <strong>Possible Causes (NOT a diagnosis)</strong>
              <ul>${res.possible_causes.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>
            </div>
            <div>
              <strong>Recommended Next Steps</strong>
              <ul>${res.next_steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>
            </div>
          </div>
          <div class="muted" style="margin-top:10px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;">
            <span>Sources: ${res.citations.map((c) => `[${esc(c.id)}] ${esc(c.source)}`).join(" • ")}</span>
            <span>${res.saved_to_patient ? "✓ Saved to patient risk model & Doctor Handoff Brief" : ""}</span>
          </div>
        `;
        await refreshDashboard();
        toast(`Triage saved: ${res.care_tier}`, res.tier_code === "emergency" ? "error" : "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Voice & Assistant language switch (also syncs app language)
    $$("#langSwitch .pill").forEach((b) =>
      b.addEventListener("click", () => applyLanguage(b.dataset.lang, true))
    );
    $$(".prompt-chips .pill").forEach((b) => b.addEventListener("click", () => sendAssistantQuery(b.dataset.q)));
    $("#assistantForm").addEventListener("submit", (e) => {
      e.preventDefault();
      sendAssistantQuery($("#assistantInput").value);
    });

    const micBtn = $("#voiceMicBtn");
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    micBtn.addEventListener("click", () => {
      if (!SR) return toast("Voice recognition requires Chrome/Edge.", "error");
      const rec = new SR();
      rec.lang = state.language === "hi" ? "hi-IN" : state.language === "kn" ? "kn-IN" : state.language === "ta" ? "ta-IN" : "en-IN";
      rec.interimResults = false;
      micBtn.classList.add("recording");
      rec.onresult = (e) => {
        const transcript = e.results[0][0].transcript;
        $("#assistantInput").value = transcript;
        sendAssistantQuery(transcript);
      };
      rec.onerror = () => toast("Could not capture voice input", "error");
      rec.onend = () => micBtn.classList.remove("recording");
      rec.start();
    });

    $("#refreshHandoffBtn").addEventListener("click", loadHandoff);
    $("#runBenchmarkBtn").addEventListener("click", executeBenchmark);

    $("#resetDemoBtn").addEventListener("click", async () => {
      await api("/api/demo/reset", { method: "POST" });
      state.activePatientId = null;
      await refreshDashboard(true);
      toast("Demo cohort restored to initial state", "success");
    });

    // Enroll modal
    const modal = $("#enrollModal");
    $("#newPatientBtn").addEventListener("click", () => modal.classList.remove("hidden"));
    $("#closeEnrollBtn").addEventListener("click", () => modal.classList.add("hidden"));
    $("#cancelEnrollBtn").addEventListener("click", () => modal.classList.add("hidden"));
    $("#enrollForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const splitList = (v) => v.split(",").map((s) => s.trim()).filter(Boolean);
      const bundle = await api("/api/patients", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: $("#enName").value.trim(),
          age: Number($("#enAge").value),
          sex: $("#enSex").value,
          language: $("#enLang").value,
          condition: $("#enCondition").value.trim(),
          discharge_day: Number($("#enDay").value),
          allergies: splitList($("#enAllergies").value),
          comorbidities: splitList($("#enComorb").value),
        }),
      });
      modal.classList.add("hidden");
      $("#enrollForm").reset();
      state.activePatientId = bundle.patient.id;
      await refreshDashboard();
      switchTab("patient");
      toast(`Enrolled ${bundle.patient.name}`, "success");
    });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
