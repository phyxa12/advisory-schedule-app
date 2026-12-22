(() => {
  "use strict";

  const state = {
    advisors: [],
    slots: [],
    appointments: [],
    filterQ: "",
    filterStatus: "",
    activeRole: "student",
    pendingConfirm: null,
  };

  const el = (id) => document.getElementById(id);

  function showToast(message, type = "info") {
    const region = el("toast-region");
    const box = document.createElement("div");
    box.className = `toast toast-${type}`;
    box.textContent = message;
    region.replaceChildren(box);
    window.setTimeout(() => {
      if (region.firstChild === box) {
        region.replaceChildren();
      }
    }, 5000);
  }

  function updateLbTelemetry(res, payload) {
    const cid = res.headers.get("X-Handled-By") || (payload && payload.served_by_container_id) || "-";
    const upstream = res.headers.get("X-Upstream-Addr") || "-";
    const ver = res.headers.get("X-App-Version") || (payload && payload.app_version) || "1.0.0";
    el("lb-container-id").textContent = cid;
    el("lb-upstream-addr").textContent = upstream;
    el("app-version-badge").textContent = `v${ver}`;
    return cid;
  }

  async function apiFetch(path, options = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    let payload = null;
    try {
      payload = await res.json();
    } catch {
      payload = null;
    }
    updateLbTelemetry(res, payload);
    if (!res.ok) {
      const msg = (payload && payload.error) || `Permintaan gagal (HTTP ${res.status})`;
      throw new Error(msg);
    }
    return payload;
  }

  function statusBadge(status) {
    const span = document.createElement("span");
    const map = {
      Available: "badge-available",
      Booked: "badge-booked",
      Pending: "badge-pending",
      Approved: "badge-approved",
      "Revision Requested": "badge-revision",
      Completed: "badge-completed",
    };
    span.className = `badge ${map[status] || "badge-completed"}`;
    span.textContent = status;
    return span;
  }

  function safeLink(url, label) {
    try {
      const parsed = new URL(url);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") {
        const a = document.createElement("a");
        a.href = parsed.href;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = label;
        return a;
      }
    } catch {
      // Fallback to plain text
    }
    const span = document.createElement("span");
    span.textContent = url || "-";
    return span;
  }

  function cell(text, subText = "") {
    const td = document.createElement("td");
    td.textContent = text;
    if (subText) {
      const s = document.createElement("span");
      s.className = "sub-meta";
      s.textContent = subText;
      td.appendChild(s);
    }
    return td;
  }

  async function refreshAll() {
    try {
      const qParams = new URLSearchParams();
      if (state.filterQ) qParams.set("q", state.filterQ);
      if (state.filterStatus) qParams.set("status", state.filterStatus);
      const apptQuery = qParams.toString() ? `?${qParams.toString()}` : "";

      const [statsRes, advisorsRes, slotsRes, apptsRes] = await Promise.all([
        apiFetch("/api/stats"),
        apiFetch("/api/advisors"),
        apiFetch("/api/slots"),
        apiFetch(`/api/appointments${apptQuery}`),
      ]);

      const st = statsRes.stats;
      el("stat-advisors").textContent = String(st.advisors);
      el("stat-available").textContent = String(st.available_slots);
      el("stat-pending").textContent = String(st.pending);
      el("stat-revision").textContent = String(st.revision_requested);
      el("stat-done").textContent = String((st.approved || 0) + (st.completed || 0));

      state.advisors = advisorsRes.advisors || [];
      state.slots = slotsRes.slots || [];
      state.appointments = apptsRes.appointments || [];

      renderAdvisorSelect();
      renderSlotSelect();
      renderStudentSlots();
      renderAdvisorSlots();
      renderAppointments("student-appts-body", false);
      renderAppointments("advisor-appts-body", true);
    } catch (err) {
      showToast(err.message, "err");
    }
  }

  function renderAdvisorSelect() {
    const sel = el("slot-advisor");
    const prev = sel.value;
    sel.replaceChildren();
    for (const adv of state.advisors) {
      const opt = document.createElement("option");
      opt.value = String(adv.id);
      opt.textContent = `${adv.name} (${adv.expertise})`;
      sel.appendChild(opt);
    }
    if (prev) sel.value = prev;
  }

  function renderSlotSelect() {
    const sel = el("book-slot");
    const prev = sel.value;
    sel.replaceChildren();
    const avail = state.slots.filter((s) => s.status === "Available");
    if (avail.length === 0) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "Tidak ada slot tersedia — minta dosen membuka slot baru";
      sel.appendChild(opt);
      return;
    }
    for (const s of avail) {
      const opt = document.createElement("option");
      opt.value = String(s.id);
      opt.textContent = `[#${s.id}] ${s.slot_date} ${s.start_time}–${s.end_time} | ${s.advisor_name} (${s.mode})`;
      sel.appendChild(opt);
    }
    if (prev && avail.some((s) => String(s.id) === prev)) sel.value = prev;
  }

  function renderStudentSlots() {
    const tbody = el("student-slots-body");
    tbody.replaceChildren();
    if (state.slots.length === 0) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 4;
      td.textContent = "Belum ada slot jadwal dosen.";
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }
    for (const s of state.slots) {
      const tr = document.createElement("tr");
      tr.appendChild(cell(s.advisor_name, s.advisor_expertise));
      tr.appendChild(cell(s.slot_date, `${s.start_time}–${s.end_time}`));
      tr.appendChild(cell(s.mode, s.location));
      const tdStatus = document.createElement("td");
      tdStatus.appendChild(statusBadge(s.status));
      if (s.booked_by) {
        const sub = document.createElement("span");
        sub.className = "sub-meta";
        sub.textContent = `Oleh: ${s.booked_by}`;
        tdStatus.appendChild(sub);
      }
      tr.appendChild(tdStatus);
      tbody.appendChild(tr);
    }
  }

  function renderAdvisorSlots() {
    const tbody = el("advisor-slots-body");
    tbody.replaceChildren();
    for (const s of state.slots) {
      const tr = document.createElement("tr");
      tr.appendChild(cell(`#${s.id}`));
      tr.appendChild(cell(s.advisor_name, `${s.slot_date} ${s.start_time}–${s.end_time} (${s.mode})`));
      const tdStatus = document.createElement("td");
      tdStatus.appendChild(statusBadge(s.status));
      tr.appendChild(tdStatus);
      const tdAct = document.createElement("td");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-sm btn-danger";
      btn.textContent = "Hapus";
      btn.addEventListener("click", () => {
        openConfirmDialog(
          `Hapus slot #${s.id} (${s.slot_date} ${s.start_time}–${s.end_time}) milik ${s.advisor_name}?`,
          async () => {
            await apiFetch(`/api/slots/${s.id}`, { method: "DELETE" });
            showToast(`Slot #${s.id} berhasil dihapus.`, "ok");
            await refreshAll();
          }
        );
      });
      tdAct.appendChild(btn);
      tr.appendChild(tdAct);
      tbody.appendChild(tr);
    }
  }

  function renderAppointments(tbodyId, isAdvisorMode) {
    const tbody = el(tbodyId);
    tbody.replaceChildren();
    if (state.appointments.length === 0) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 6;
      td.textContent = "Belum ada pengajuan bimbingan yang cocok.";
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }

    for (const ap of state.appointments) {
      const tr = document.createElement("tr");
      tr.appendChild(cell(`#${ap.id}`));
      tr.appendChild(cell(ap.student_name, `NIM: ${ap.student_nim}`));

      const tdTitle = document.createElement("td");
      const titleDiv = document.createElement("div");
      titleDiv.textContent = ap.thesis_title;
      tdTitle.appendChild(titleDiv);
      const meta = document.createElement("span");
      meta.className = "sub-meta";
      meta.textContent = `${ap.chapter} · `;
      meta.appendChild(safeLink(ap.draft_url, "Lihat Draf"));
      tdTitle.appendChild(meta);
      if (ap.advisor_feedback) {
        const fb = document.createElement("span");
        fb.className = "sub-meta";
        fb.textContent = `Catatan Dosen: ${ap.advisor_feedback}`;
        tdTitle.appendChild(fb);
      }
      tr.appendChild(tdTitle);

      tr.appendChild(cell(ap.advisor_name, `${ap.slot_date} ${ap.start_time}–${ap.end_time} (${ap.mode})`));

      const tdSt = document.createElement("td");
      tdSt.appendChild(statusBadge(ap.status));
      tr.appendChild(tdSt);

      const tdAct = document.createElement("td");
      const wrap = document.createElement("div");
      wrap.className = "actions-cell";

      const btnDetail = document.createElement("button");
      btnDetail.type = "button";
      btnDetail.className = isAdvisorMode ? "btn btn-sm btn-primary" : "btn btn-sm btn-ghost";
      btnDetail.textContent = isAdvisorMode ? "Beri Feedback" : "Riwayat";
      btnDetail.addEventListener("click", () => openFeedbackDialog(ap.id, isAdvisorMode));
      wrap.appendChild(btnDetail);

      if (!isAdvisorMode) {
        const btnDel = document.createElement("button");
        btnDel.type = "button";
        btnDel.className = "btn btn-sm btn-danger";
        btnDel.textContent = "Batalkan";
        btnDel.addEventListener("click", () => {
          openConfirmDialog(
            `Batalkan pengajuan #${ap.id} milik ${ap.student_name}? Slot akan kembali Available.`,
            async () => {
              await apiFetch(`/api/appointments/${ap.id}`, { method: "DELETE" });
              showToast(`Pengajuan #${ap.id} dibatalkan dan slot kembali tersedia.`, "ok");
              await refreshAll();
            }
          );
        });
        wrap.appendChild(btnDel);
      }

      tdAct.appendChild(wrap);
      tr.appendChild(tdAct);
      tbody.appendChild(tr);
    }
  }

  async function openFeedbackDialog(apptId, editable) {
    try {
      const data = await apiFetch(`/api/appointments/${apptId}`);
      const ap = data.appointment;
      el("fb-appt-id").value = String(ap.id);

      const summary = el("feedback-summary");
      summary.replaceChildren();
      const line1 = document.createElement("div");
      line1.textContent = `${ap.student_name} (${ap.student_nim}) — ${ap.chapter}`;
      const line2 = document.createElement("div");
      line2.className = "sub-meta";
      line2.textContent = `${ap.thesis_title} | Status saat ini: ${ap.status}`;
      summary.append(line1, line2);

      const form = el("form-feedback");
      form.hidden = !editable || ap.status === "Completed";
      el("fb-note").value = "";
      el("fb-status").value = ap.status === "Approved" ? "Completed" : "Approved";

      const list = el("feedback-history-list");
      list.replaceChildren();
      const logs = ap.feedback_logs || [];
      if (logs.length === 0) {
        const li = document.createElement("li");
        li.className = "history-item";
        li.textContent = "Belum ada riwayat feedback dosen.";
        list.appendChild(li);
      } else {
        for (const l of logs) {
          const li = document.createElement("li");
          li.className = "history-item";
          const head = document.createElement("strong");
          head.textContent = `${l.prev_status} → ${l.new_status}`;
          const meta = document.createElement("span");
          meta.className = "sub-meta";
          meta.textContent = `${l.created_at} · ${l.note}`;
          li.append(head, meta);
          list.appendChild(li);
        }
      }

      el("dialog-feedback").showModal();
    } catch (err) {
      showToast(err.message, "err");
    }
  }

  function openConfirmDialog(message, onConfirm) {
    el("confirm-message").textContent = message;
    state.pendingConfirm = onConfirm;
    el("dialog-confirm").showModal();
  }

  function switchRole(role) {
    state.activeRole = role;
    const isStudent = role === "student";
    el("panel-student").hidden = !isStudent;
    el("panel-advisor").hidden = isStudent;
    el("tab-student").classList.toggle("active", isStudent);
    el("tab-student").setAttribute("aria-pressed", String(isStudent));
    el("tab-advisor").classList.toggle("active", !isStudent);
    el("tab-advisor").setAttribute("aria-pressed", String(!isStudent));
  }

  async function runRoundRobinTest() {
    const btn = el("btn-test-rr");
    const chips = el("rr-chips");
    btn.disabled = true;
    chips.replaceChildren();
    const seen = new Set();
    try {
      for (let i = 1; i <= 6; i++) {
        const res = await fetch(`/api/health?probe=${i}`, { cache: "no-store" });
        const payload = await res.json();
        const cid = updateLbTelemetry(res, payload);
        seen.add(cid);
        const chip = document.createElement("span");
        chip.className = "rr-chip";
        chip.textContent = `#${i}: ${cid.slice(0, 12)}`;
        chips.appendChild(chip);
      }
      showToast(`Uji Round Robin selesai: ${seen.size} kontainer unik melayani 6 permintaan.`, "info");
    } catch (err) {
      showToast(`Gagal menguji Round Robin: ${err.message}`, "err");
    } finally {
      btn.disabled = false;
    }
  }

  function bindEvents() {
    el("tab-student").addEventListener("click", () => switchRole("student"));
    el("tab-advisor").addEventListener("click", () => switchRole("advisor"));
    el("btn-test-rr").addEventListener("click", runRoundRobinTest);
    el("btn-refresh-all").addEventListener("click", refreshAll);

    el("form-search").addEventListener("submit", (e) => {
      e.preventDefault();
      state.filterQ = el("search-q").value.trim();
      state.filterStatus = el("filter-status").value;
      refreshAll();
    });

    el("form-booking").addEventListener("submit", async (e) => {
      e.preventDefault();
      const form = e.currentTarget;
      const btn = el("btn-submit-booking");
      const slotId = Number(el("book-slot").value);
      if (!slotId) {
        showToast("Pilih slot jadwal yang tersedia terlebih dahulu.", "err");
        el("book-slot").focus();
        return;
      }
      if (!form.reportValidity()) return;

      btn.disabled = true;
      try {
        await apiFetch("/api/appointments", {
          method: "POST",
          body: JSON.stringify({
            slot_id: slotId,
            student_name: el("book-name").value.trim(),
            student_nim: el("book-nim").value.trim(),
            thesis_title: el("book-title").value.trim(),
            chapter: el("book-chapter").value,
            draft_url: el("book-url").value.trim(),
            student_notes: el("book-notes").value.trim(),
          }),
        });
        form.reset();
        showToast("Jadwal bimbingan berhasil diajukan!", "ok");
        await refreshAll();
      } catch (err) {
        showToast(err.message, "err");
        await refreshAll();
      } finally {
        btn.disabled = false;
      }
    });

    el("form-slot").addEventListener("submit", async (e) => {
      e.preventDefault();
      const form = e.currentTarget;
      if (!form.reportValidity()) return;
      const btn = el("btn-submit-slot");
      btn.disabled = true;
      try {
        await apiFetch("/api/slots", {
          method: "POST",
          body: JSON.stringify({
            advisor_id: Number(el("slot-advisor").value),
            slot_date: el("slot-date").value,
            start_time: el("slot-start").value,
            end_time: el("slot-end").value,
            mode: el("slot-mode").value,
            location: el("slot-location").value.trim(),
          }),
        });
        el("slot-location").value = "";
        showToast("Slot jadwal dosen berhasil ditambahkan.", "ok");
        await refreshAll();
      } catch (err) {
        showToast(err.message, "err");
      } finally {
        btn.disabled = false;
      }
    });

    el("btn-cancel-fb").addEventListener("click", () => {
      el("dialog-feedback").close("cancel");
    });

    el("form-feedback").addEventListener("submit", async (e) => {
      e.preventDefault();
      const apptId = Number(el("fb-appt-id").value);
      const status = el("fb-status").value;
      const note = el("fb-note").value.trim();
      if (status === "Revision Requested" && !note) {
        showToast("Catatan revisi wajib diisi saat memilih Revision Requested.", "err");
        el("fb-note").focus();
        return;
      }
      const btn = el("btn-save-fb");
      btn.disabled = true;
      try {
        await apiFetch(`/api/appointments/${apptId}/feedback`, {
          method: "PUT",
          body: JSON.stringify({ status, advisor_feedback: note }),
        });
        el("dialog-feedback").close("saved");
        showToast("Status dan feedback dosen berhasil diperbarui.", "ok");
        await refreshAll();
      } catch (err) {
        showToast(err.message, "err");
      } finally {
        btn.disabled = false;
      }
    });

    el("dialog-feedback").addEventListener("close", (e) => {
      e.currentTarget.returnValue = "";
    });

    el("dialog-confirm").addEventListener("close", async (e) => {
      const choice = e.currentTarget.returnValue;
      e.currentTarget.returnValue = "";
      const action = state.pendingConfirm;
      state.pendingConfirm = null;
      if (choice === "confirm" && action) {
        try {
          await action();
        } catch (err) {
          showToast(err.message, "err");
          await refreshAll();
        }
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindEvents();
    refreshAll();
  });
})();
