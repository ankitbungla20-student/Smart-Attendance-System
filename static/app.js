const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const today = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
let loads = 0, timers = [], charts = [], camPage = false;

async function api(url, opts = {}) {
  if (!opts.quiet) { loads++; $("#loader").classList.add("show"); }
  try {
    const o = { method: opts.method || "GET", headers: {} };
    if (opts.body !== undefined) { o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(opts.body); }
    const r = await fetch(url, o);
    if (r.status === 401) { location = "/login"; return; }
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { const e = new Error(j.error || "Request failed"); e.data = j; e.status = r.status; throw e; }
    return j;
  } finally { if (!opts.quiet && --loads === 0) $("#loader").classList.remove("show"); }
}
function toast(msg, type = "info", ms = 3500) {
  const t = document.createElement("div"); t.className = "toast " + type; t.textContent = msg;
  $("#toasts").appendChild(t); setTimeout(() => t.remove(), ms);
}
function openModal(html, wide) { $("#modal").className = wide ? "wide" : ""; $("#modal").innerHTML = html; $("#overlay").classList.remove("hidden"); }
function closeModal() { $("#overlay").classList.add("hidden"); $("#modal").innerHTML = ""; }
$("#overlay").addEventListener("mousedown", e => { if (e.target.id === "overlay") closeModal(); });
function ask(msg, okLabel = "Confirm", danger = true) {
  return new Promise(res => {
    openModal(`<h3>Please confirm</h3><p>${msg}</p><div class="mfoot"><button class="btn" id="c-no">Cancel</button><button class="btn ${danger ? "danger" : "primary"}" id="c-yes">${okLabel}</button></div>`);
    $("#c-no").onclick = () => { closeModal(); res(false); };
    $("#c-yes").onclick = () => { closeModal(); res(true); };
  });
}
const fail = e => toast(e.message, "error", 6000);
const badge = s => `<span class="badge ${s === "PRESENT" ? "b-good" : "b-bad"}">${s}</span>`;
const pctBadge = p => `<span class="badge ${p >= 75 ? "b-good" : p >= 60 ? "b-warn" : "b-bad"}">${p}%</span>`;
function table(cols, rows, empty = "Nothing to show yet.") {
  if (!rows.length) return `<div class="empty">${empty}</div>`;
  return `<div class="tbl-wrap"><table><thead><tr>${cols.map(c => `<th>${c}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function printHTML(title, html) {
  const w = window.open("", "_blank");
  w.document.write(`<html><head><title>${esc(title)}</title><style>body{font:13px Segoe UI,sans-serif;padding:20px}table{border-collapse:collapse;width:100%}th,td{border:1px solid #999;padding:5px 8px;text-align:left}th{background:#eee}</style></head><body><h2>${esc(title)}</h2>${html}</body></html>`);
  w.document.close(); w.focus(); setTimeout(() => w.print(), 300);
}
const clearTimers = () => { timers.forEach(clearInterval); timers = []; };
const killCharts = () => { charts.forEach(c => c.destroy()); charts = []; };
function chart(id, type, labels, data, label) {
  const el = document.getElementById(id);
  if (typeof Chart === "undefined") { el.outerHTML = `<div class="empty">Chart.js could not load. Connect to the internet once, or place chart.umd.min.js in static/vendor/.</div>`; return; }
  if (!labels.length) { el.outerHTML = `<div class="empty">No completed attendance sessions yet.</div>`; return; }
  charts.push(new Chart(el, { type, data: { labels, datasets: [{ label, data, backgroundColor: "#0f4c5c", borderColor: "#e36414", borderWidth: type === "line" ? 2 : 0, tension: .3 }] },
    options: { responsive: true, scales: { y: { min: 0, max: 100, title: { display: true, text: "Attendance %" } } }, plugins: { legend: { display: false } } } }));
}

const views = {};
const TITLES = { dashboard: "Dashboard", students: "Students", subjects: "Subjects", face: "Face Registration", attend: "Take Attendance", records: "Attendance Records", reports: "Reports", settings: "Settings" };

async function route() {
  const name = (location.hash || "#dashboard").slice(1).split("?")[0];
  const v = views[name] ? name : "dashboard";
  clearTimers(); killCharts();
  if (camPage && v !== "attend" && v !== "face") api("/api/camera/stop", { method: "POST", body: {}, quiet: true }).catch(() => {});
  if (camPage && (v === "attend" || v === "face")) api("/api/camera/stop", { method: "POST", body: {}, quiet: true }).catch(() => {});
  camPage = false;
  document.querySelectorAll(".nav a[data-v]").forEach(a => a.classList.toggle("active", a.dataset.v === v));
  $("#title").textContent = TITLES[v]; $("#side").classList.remove("open");
  $("#view").innerHTML = `<div class="empty">Loading...</div>`;
  try { await views[v](); } catch (e) { $("#view").innerHTML = `<div class="alert err">${esc(e.message)}</div>`; }
}
window.addEventListener("hashchange", route); window.addEventListener("load", route);
$("#menu").onclick = () => $("#side").classList.toggle("open");

// ---------------------------------------------------------------- dashboard
views.dashboard = async () => {
  const d = await api("/api/dashboard");
  $("#view").innerHTML = `
  <div class="grid g3">
    <div class="stat"><b>${d.students}</b><span>Registered students</span></div>
    <div class="stat s2"><b>${d.subjects}</b><span>Subjects</span></div>
    <div class="stat"><b>${d.sessions}</b><span>Attendance sessions</span></div>
    <div class="stat s3"><b>${d.present_today}</b><span>Present today</span></div>
    <div class="stat s4"><b>${d.absent_today}</b><span>Absent today</span></div>
    <div class="stat s2"><b>${d.overall}%</b><span>Overall attendance</span></div>
  </div>
  <div class="card"><h3>Quick actions</h3>
    <a class="btn primary" href="#attend">Take attendance</a> <a class="btn" href="#students">Add student</a>
    <a class="btn" href="#face">Register face</a> <a class="btn" href="#reports">View reports</a></div>
  <div class="grid g2">
    <div class="card"><h3>Subject-wise attendance</h3><canvas id="c1"></canvas></div>
    <div class="card"><h3>Monthly attendance</h3><canvas id="c2"></canvas></div>
  </div>
  <div class="card"><h3>Recent attendance sessions</h3>${table(["Date", "Subject", "Present", "Absent", "Finished"],
    d.recent.map(r => [r.date, esc(r.code + " - " + r.subject), r.present, r.absent, esc(r.ended_at || "")]), "No sessions yet. Take your first attendance.")}</div>`;
  chart("c1", "bar", d.by_subject.map(x => x.label), d.by_subject.map(x => x.pct), "Attendance %");
  chart("c2", "line", d.by_month.map(x => x.label), d.by_month.map(x => x.pct), "Attendance %");
};

// ---------------------------------------------------------------- students
views.students = async () => {
  $("#view").innerHTML = `
  <div class="toolbar"><input id="s-q" placeholder="Search name or roll no" style="width:230px">
    <select id="s-sem"><option value="">All semesters</option>${[1,2,3,4,5,6,7,8].map(i => `<option>${i}</option>`).join("")}</select>
    <input id="s-sec" placeholder="Section" style="width:100px"><span class="sp"></span>
    <button class="btn primary" id="s-add">Add student</button></div>
  <div class="card" id="s-list"></div>`;
  const load = async () => {
    const p = new URLSearchParams({ q: $("#s-q").value, semester: $("#s-sem").value, section: $("#s-sec").value.trim() });
    const rows = await api("/api/students?" + p);
    $("#s-list").innerHTML = table(["Roll No", "Name", "ERP", "Dept", "Sem", "Sec", "Subjects", "Face", "Actions"],
      rows.map(s => [esc(s.roll_no), esc(s.name), esc(s.erp_no), esc(s.department), esc(s.semester), esc(s.section), s.subjects,
        s.faces ? `<span class="badge b-good">${s.faces} samples</span>` : `<span class="badge b-warn">Not registered</span>`,
        `<button class="btn sm" data-a="view" data-id="${s.id}">View</button><button class="btn sm" data-a="edit" data-id="${s.id}">Edit</button><button class="btn sm" data-a="face" data-id="${s.id}">Face</button><button class="btn sm danger" data-a="del" data-id="${s.id}" data-n="${esc(s.name)}">Delete</button>`]),
      "No students found. Click Add student to create one.");
  };
  let tm; ["s-q", "s-sec"].forEach(i => $("#" + i).oninput = () => { clearTimeout(tm); tm = setTimeout(() => load().catch(fail), 250); });
  $("#s-sem").onchange = () => load().catch(fail);
  $("#s-add").onclick = () => studentForm();
  $("#s-list").onclick = async e => {
    const b = e.target.closest("button"); if (!b) return; const id = b.dataset.id;
    try {
      if (b.dataset.a === "edit") studentForm(id);
      else if (b.dataset.a === "view") studentView(id);
      else if (b.dataset.a === "face") location.hash = "#face?sid=" + id;
      else if (b.dataset.a === "del" && await ask(`Delete <b>${esc(b.dataset.n)}</b>? Their face data and attendance history will be removed permanently.`, "Delete student")) {
        await api("/api/students/" + id, { method: "DELETE" }); toast("Student deleted", "success"); await load();
      }
    } catch (x) { fail(x); }
  };
  await load();
};
async function studentForm(id) {
  const [subs, s] = await Promise.all([api("/api/subjects"), id ? api("/api/students/" + id) : Promise.resolve({ subject_ids: [] })]);
  const f = (k, l, t = "text") => `<label>${l}<input name="${k}" type="${t}" value="${esc(s[k])}"></label>`;
  openModal(`<h3>${id ? "Edit student" : "Add student"}</h3><div id="f-err"></div>
    <div class="row">${f("roll_no", "Roll number *")}${f("name", "Full name *")}${f("erp_no", "ERP number")}${f("email", "Email", "email")}
    ${f("department", "Department")}<label>Semester<select name="semester"><option value=""></option>${[1,2,3,4,5,6,7,8].map(i => `<option ${String(s.semester) === String(i) ? "selected" : ""}>${i}</option>`).join("")}</select></label>
    ${f("section", "Section")}${f("phone", "Phone number")}</div>
    <label>Enrolled subjects</label><div class="chk">${subs.length ? subs.map(x => `<label><input type="checkbox" name="sub" value="${x.id}" ${s.subject_ids.includes(x.id) ? "checked" : ""}>${esc(x.code + " - " + x.name)}</label>`).join("") : `<span class="muted">No subjects yet. Add subjects first.</span>`}</div>
    ${id ? "" : `<label style="margin-top:10px;display:flex;gap:8px;align-items:center"><input type="checkbox" id="f-face" checked style="width:auto;margin:0">Register face with webcam after saving</label>`}
    <div class="mfoot"><button class="btn" onclick="closeModal()">Cancel</button><button class="btn primary" id="f-save">Save student</button></div>`);
  $("#f-save").onclick = async () => {
    const body = { subject_ids: [...document.querySelectorAll("[name=sub]:checked")].map(c => c.value) };
    document.querySelectorAll("#modal input[name],#modal select[name]").forEach(el => { if (el.name !== "sub") body[el.name] = el.value; });
    try {
      const r = await api(id ? "/api/students/" + id : "/api/students", { method: id ? "PUT" : "POST", body });
      const goFace = !id && $("#f-face") && $("#f-face").checked;
      closeModal(); toast("Student saved", "success");
      if (goFace) location.hash = "#face?sid=" + r.id; else route();
    } catch (e) { $("#f-err").innerHTML = `<div class="alert err">${esc(e.message)}</div>`; }
  };
}
async function studentView(id) {
  const s = await api("/api/students/" + id);
  openModal(`<h3>${esc(s.name)} <span class="muted small">(${esc(s.roll_no)})</span></h3>
    <p class="muted">ERP: ${esc(s.erp_no) || "-"} | ${esc(s.email) || "-"} | ${esc(s.phone) || "-"}<br>${esc(s.department) || "-"} | Semester ${esc(s.semester) || "-"} | Section ${esc(s.section) || "-"} | Face samples: ${s.faces}</p>
    <h3 style="font-size:15px">Attendance by subject</h3>${table(["Subject", "Conducted", "Present", "Absent", "%"], s.summary.map(r => [esc(r[0]), r[1], r[2], r[3], pctBadge(r[4])]), "No attendance yet.")}
    <h3 style="font-size:15px;margin-top:14px">Attendance history</h3><div style="max-height:260px;overflow:auto">${table(["Date", "Subject", "Status", "Time"], s.history.map(h => [h.date, esc(h.code), badge(h.status), esc(h.recognized_at || "-")]), "No history yet.")}</div>
    <div class="mfoot"><button class="btn" onclick="closeModal()">Close</button></div>`, true);
}

// ---------------------------------------------------------------- subjects
views.subjects = async () => {
  $("#view").innerHTML = `<div class="toolbar"><input id="b-q" placeholder="Search subject, code or faculty" style="width:260px"><span class="sp"></span><button class="btn primary" id="b-add">Add subject</button></div><div class="card" id="b-list"></div>`;
  const load = async () => {
    const rows = await api("/api/subjects?q=" + encodeURIComponent($("#b-q").value));
    $("#b-list").innerHTML = table(["Code", "Name", "Semester", "Department", "Faculty", "Enrolled", "Actions"],
      rows.map(b => [esc(b.code), esc(b.name), esc(b.semester), esc(b.department), esc(b.faculty), b.enrolled,
        `<button class="btn sm" data-a="enrol" data-id="${b.id}" data-n="${esc(b.name)}">Enrol students</button><button class="btn sm" data-a="edit" data-id="${b.id}">Edit</button><button class="btn sm danger" data-a="del" data-id="${b.id}" data-n="${esc(b.name)}">Delete</button>`]),
      "No subjects yet. Click Add subject.");
    $("#b-list").dataset.rows = JSON.stringify(rows);
  };
  let tm; $("#b-q").oninput = () => { clearTimeout(tm); tm = setTimeout(() => load().catch(fail), 250); };
  $("#b-add").onclick = () => subjectForm({});
  $("#b-list").onclick = async e => {
    const b = e.target.closest("button"); if (!b) return; const id = +b.dataset.id;
    try {
      if (b.dataset.a === "edit") subjectForm(JSON.parse($("#b-list").dataset.rows).find(x => x.id === id));
      else if (b.dataset.a === "enrol") enrolForm(id, b.dataset.n);
      else if (b.dataset.a === "del" && await ask(`Delete subject <b>${esc(b.dataset.n)}</b>? All its attendance sessions and records will also be deleted.`, "Delete subject")) {
        await api("/api/subjects/" + id, { method: "DELETE" }); toast("Subject deleted", "success"); await load();
      }
    } catch (x) { fail(x); }
  };
  await load();
};
function subjectForm(s) {
  const f = (k, l) => `<label>${l}<input name="${k}" value="${esc(s[k])}"></label>`;
  openModal(`<h3>${s.id ? "Edit subject" : "Add subject"}</h3><div id="f-err"></div><div class="row">${f("code", "Subject code *")}${f("name", "Subject name *")}${f("semester", "Semester")}${f("department", "Department")}</div>${f("faculty", "Faculty name")}
    <div class="mfoot"><button class="btn" onclick="closeModal()">Cancel</button><button class="btn primary" id="f-save">Save subject</button></div>`);
  $("#f-save").onclick = async () => {
    const body = {}; document.querySelectorAll("#modal input[name]").forEach(i => body[i.name] = i.value);
    try { await api(s.id ? "/api/subjects/" + s.id : "/api/subjects", { method: s.id ? "PUT" : "POST", body }); closeModal(); toast("Subject saved", "success"); route(); }
    catch (e) { $("#f-err").innerHTML = `<div class="alert err">${esc(e.message)}</div>`; }
  };
}
async function enrolForm(id, name) {
  const rows = await api(`/api/subjects/${id}/students`);
  openModal(`<h3>Enrol students in ${esc(name)}</h3><div class="toolbar"><input id="e-q" placeholder="Filter" style="flex:1"><button class="btn sm" id="e-all">Select shown</button><button class="btn sm" id="e-none">Clear shown</button></div>
    <div class="chk" id="e-list" style="max-height:340px">${rows.map(r => `<label data-t="${esc((r.name + r.roll_no).toLowerCase())}"><input type="checkbox" value="${r.id}" ${r.enrolled ? "checked" : ""}>${esc(r.roll_no)} - ${esc(r.name)} <span class="muted small">Sem ${esc(r.semester)} ${esc(r.section)}</span></label>`).join("") || "<span class='muted'>Add students first.</span>"}</div>
    <div class="mfoot"><button class="btn" onclick="closeModal()">Cancel</button><button class="btn primary" id="e-save">Save enrolment</button></div>`, false);
  const shown = () => [...document.querySelectorAll("#e-list label")].filter(l => l.style.display !== "none");
  $("#e-q").oninput = () => { const t = $("#e-q").value.toLowerCase(); document.querySelectorAll("#e-list label").forEach(l => l.style.display = l.dataset.t.includes(t) ? "" : "none"); };
  $("#e-all").onclick = () => shown().forEach(l => l.querySelector("input").checked = true);
  $("#e-none").onclick = () => shown().forEach(l => l.querySelector("input").checked = false);
  $("#e-save").onclick = async () => {
    try { const r = await api(`/api/subjects/${id}/students`, { method: "PUT", body: { student_ids: [...document.querySelectorAll("#e-list input:checked")].map(i => i.value) } }); closeModal(); toast(r.enrolled + " students enrolled", "success"); route(); } catch (e) { fail(e); }
  };
}

// ---------------------------------------------------------------- face registration
views.face = async () => {
  camPage = true;
  const students = await api("/api/students");
  const sid0 = new URLSearchParams(location.hash.split("?")[1] || "").get("sid");
  $("#view").innerHTML = `<div class="split"><div class="card"><h3>Live camera</h3><div class="camwrap" id="cam"><span>Camera is off. Choose a student and click Start camera.</span></div>
    <div class="toolbar" style="margin-top:12px"><button class="btn primary" id="f-start">Start camera</button><button class="btn" id="f-cap" disabled>Capture sample</button>
    <button class="btn" id="f-auto" disabled>Auto-capture 5</button><button class="btn" id="f-stop" disabled>Stop camera</button></div><div id="f-msg" class="alert info">Capture 5 to 10 samples: face the camera, then turn slightly left, right, up and down, and vary your expression.</div></div>
    <div class="card"><h3>Student</h3><label>Select student<select id="f-stu"><option value="">Choose...</option>${students.map(s => `<option value="${s.id}" data-f="${s.faces}" ${String(s.id) === sid0 ? "selected" : ""}>${esc(s.roll_no)} - ${esc(s.name)}</option>`).join("")}</select></label>
    <p>Stored samples: <b id="f-count">0</b></p><button class="btn danger" id="f-clear">Clear samples (re-register)</button>
    <p class="muted small">Only face embeddings (numbers) are stored in the database, never photos.</p></div></div>`;
  const sel = $("#f-stu"), setCount = n => { $("#f-count").textContent = n; const o = sel.selectedOptions[0]; if (o) o.dataset.f = n; };
  const cur = () => sel.value || (toast("Select a student first", "error"), null);
  sel.onchange = () => setCount(sel.selectedOptions[0]?.dataset.f || 0); sel.onchange();
  const msg = (t, c = "info") => $("#f-msg").className = "alert " + c, say = (t, c = "info") => { $("#f-msg").className = "alert " + c; $("#f-msg").textContent = t; };
  const capture = async () => {
    const id = cur(); if (!id) return false;
    try { const r = await api("/api/face/capture", { method: "POST", body: { student_id: id }, quiet: true }); setCount(r.count); say(`Sample ${r.count} saved.`, "ok"); return true; }
    catch (e) { say(e.message, "err"); return false; }
  };
  $("#f-start").onclick = async () => {
    try {
      say("Starting camera..."); await api("/api/camera/start", { method: "POST", body: { mode: "register" } });
      $("#cam").innerHTML = `<img src="/video_feed?t=${Date.now()}" alt="Live camera">`;
      ["f-cap", "f-auto", "f-stop"].forEach(i => $("#" + i).disabled = false); $("#f-start").disabled = true; say("Camera running. Capture samples now.", "ok");
    } catch (e) { say(e.message, "err"); }
  };
  $("#f-stop").onclick = async () => { await api("/api/camera/stop", { method: "POST", body: {} }); $("#cam").innerHTML = "<span>Camera is off.</span>"; ["f-cap", "f-auto", "f-stop"].forEach(i => $("#" + i).disabled = true); $("#f-start").disabled = false; };
  $("#f-cap").onclick = capture;
  $("#f-auto").onclick = async () => {
    if (!cur()) return; $("#f-auto").disabled = true; $("#f-cap").disabled = true;
    const tips = ["Look straight at the camera", "Turn slightly left", "Turn slightly right", "Tilt up a little", "Smile or change expression"];
    for (let i = 0; i < 5; i++) { say(tips[i] + " ..."); await new Promise(r => setTimeout(r, 1800)); if (!(await capture())) { await new Promise(r => setTimeout(r, 1200)); i--; if (i < -3) break; } }
    $("#f-auto").disabled = false; $("#f-cap").disabled = false; say("Auto-capture finished.", "ok");
  };
  $("#f-clear").onclick = async () => { const id = cur(); if (id && await ask("Delete all face samples of this student? You will need to register again.", "Clear samples")) { await api("/api/face/" + id, { method: "DELETE" }); setCount(0); toast("Samples cleared", "success"); } };
};

// ---------------------------------------------------------------- take attendance
views.attend = async () => {
  const st = await api("/api/attendance/status");
  if (st.active) return attendLive(st);
  const subs = await api("/api/subjects");
  $("#view").innerHTML = `<div class="card" style="max-width:640px"><h3>Start a new attendance session</h3><div id="a-err"></div>
    <label>Step 1: Subject<select id="a-sub"><option value="">Choose a subject...</option>${subs.map(s => `<option value="${s.id}">${esc(s.code + " - " + s.name)} (${s.enrolled} enrolled)</option>`).join("")}</select></label>
    <label>Step 2: Date<input type="date" id="a-date" value="${today()}"></label>
    <label>Step 3: Scanning mode</label>
    <div style="margin-bottom:14px"><label class="pill"><input type="radio" name="am" value="multi" checked>Mode A: multiple students at once</label><label class="pill"><input type="radio" name="am" value="single">Mode B: one by one</label></div>
    <button class="btn primary" id="a-go">Start attendance</button>
    <p class="muted small">Students are marked PRESENT as they are recognised. Remaining enrolled students become ABSENT only when you click End attendance.</p></div>`;
  const start = async force => {
    try {
      const r = await api("/api/attendance/start", { method: "POST", body: { subject_id: $("#a-sub").value, date: $("#a-date").value, mode: document.querySelector("[name=am]:checked").value, force } });
      if (r.no_face) toast(`${r.no_face} enrolled student(s) have no registered face and cannot be recognised.`, "error", 7000);
      views.attend();
    } catch (e) {
      if (e.data && e.data.duplicate && await ask("A session for this subject and date already exists. Create another session anyway?", "Create another session", false)) return start(true);
      if (!(e.data && e.data.duplicate)) $("#a-err").innerHTML = `<div class="alert err">${esc(e.message)}</div>`;
    }
  };
  $("#a-go").onclick = () => start(false);
};
function attendLive(st) {
  camPage = true; let last = st.last_event || 0, errShown = false;
  $("#view").innerHTML = `<div class="split"><div class="card"><h3>${esc(st.subject)} <span class="muted small">${st.date}</span></h3>
    <div class="camwrap"><img src="/video_feed?t=${Date.now()}" alt="Live camera"></div>
    <div id="a-cerr"></div>
    <div class="toolbar" style="margin-top:12px"><label class="pill"><input type="radio" name="lm" value="multi" ${st.mode === "multi" ? "checked" : ""}>Mode A: multiple</label><label class="pill"><input type="radio" name="lm" value="single" ${st.mode === "single" ? "checked" : ""}>Mode B: one by one</label><span class="sp"></span>
    <button class="btn" id="a-cancel">Cancel session</button><button class="btn primary" id="a-end">End attendance</button></div></div>
    <div class="card"><h3>Live attendance</h3><div class="counts"><div><b id="n-en">0</b><span>Enrolled</span></div><div><b id="n-pr">0</b><span>Present</span></div><div><b id="n-re">0</b><span>Remaining</span></div><div><b id="n-ab">0</b><span>Absent</span></div></div>
    <p class="muted small">Absent is set when you end the session.</p><div class="livelist" id="a-list"></div></div></div>`;
  const poll = async () => {
    try {
      const s = await api("/api/attendance/status?since=" + last, { quiet: true });
      if (!s.active) return clearTimers();
      last = s.last_event; s.events.forEach(e => toast(e.msg, e.type === "success" ? "success" : "error"));
      $("#n-en").textContent = s.enrolled; $("#n-pr").textContent = s.present; $("#n-re").textContent = s.remaining; $("#n-ab").textContent = s.absent;
      $("#a-list").innerHTML = s.present_list.map(p => `<div><span><b>${esc(p.name)}</b> <span class="muted">${esc(p.roll)}</span></span><span class="badge b-good">${esc(p.time.slice(11))}</span></div>`).join("") || `<div class="empty">Waiting for students to face the camera...</div>`;
      if (s.camera_error && !errShown) { errShown = true; $("#a-cerr").innerHTML = `<div class="alert err">${esc(s.camera_error)} You can still end or cancel the session.</div>`; }
    } catch (e) { /* ignore transient errors */ }
  };
  poll(); timers.push(setInterval(poll, 1000));
  document.querySelectorAll("[name=lm]").forEach(r => r.onchange = () => api("/api/attendance/mode", { method: "POST", body: { mode: r.value }, quiet: true }));
  $("#a-cancel").onclick = async () => { if (await ask("Cancel this session? Nobody will be marked absent and recognised students will not be saved.", "Cancel session")) { try { await api("/api/attendance/cancel", { method: "POST", body: {} }); camPage = false; toast("Session cancelled", "success"); views.attend(); } catch (e) { fail(e); } } };
  $("#a-end").onclick = async () => {
    const left = $("#n-re").textContent;
    if (!(await ask(`End attendance? The <b>${left}</b> remaining enrolled student(s) will be marked <b>ABSENT</b>.`, "End and save", false))) return;
    try {
      clearTimers(); const r = await api("/api/attendance/end", { method: "POST", body: {} }); camPage = false;
      toast("Attendance saved", "success"); sheet(r); views.attend();
    } catch (e) { fail(e); }
  };
}
async function sheet(r) {
  const rows = await api("/api/records?session_id=" + r.session_id);
  const html = table(["Roll No", "Name", "Status", "Time"], rows.map(x => [esc(x.roll_no), esc(x.name), badge(x.status), esc(x.recognized_at || "-")]));
  openModal(`<h3>Final attendance sheet</h3><p>${esc(rows[0]?.subject || "")} | ${rows[0]?.date || ""}<br><b>Present ${r.present}</b> | <b>Absent ${r.absent}</b> | Total ${r.total}</p><div id="sheet-t" style="max-height:50vh;overflow:auto">${html}</div>
    <div class="mfoot"><button class="btn" id="sh-p">Print</button><button class="btn primary" onclick="closeModal()">Close</button></div>`, true);
  $("#sh-p").onclick = () => printHTML("Attendance sheet - " + (rows[0]?.subject || ""), html);
}

// ---------------------------------------------------------------- records
views.records = async () => {
  const subs = await api("/api/subjects");
  $("#view").innerHTML = `<div class="toolbar"><input id="r-q" placeholder="Search student / roll no" style="width:200px"><select id="r-sub"><option value="">All subjects</option>${subs.map(s => `<option value="${s.id}">${esc(s.code)}</option>`).join("")}</select>
    <input type="date" id="r-date"><select id="r-st"><option value="">All status</option><option>PRESENT</option><option>ABSENT</option></select><span class="sp"></span>
    <button class="btn" id="r-tab">View audit history</button></div><div class="card" id="r-list"></div>`;
  let audit = false;
  const load = async () => {
    if (audit) { const a = await api("/api/audit"); $("#r-list").innerHTML = table(["When", "Student", "Roll", "Subject", "Date", "Old", "New", "By"], a.map(x => [esc(x.changed_at), esc(x.student_name), esc(x.roll_no), esc(x.subject), x.date, esc(x.old_status), esc(x.new_status), esc(x.changed_by)]), "No manual corrections yet."); return; }
    const p = new URLSearchParams({ q: $("#r-q").value, subject_id: $("#r-sub").value, date: $("#r-date").value, status: $("#r-st").value });
    const rows = await api("/api/records?" + p);
    $("#r-list").innerHTML = table(["Student", "Roll No", "Subject", "Date", "Status", "Recognition time", "Action"],
      rows.map(r => [esc(r.name), esc(r.roll_no), esc(r.subject), r.date, badge(r.status), esc(r.recognized_at || "-"),
        `<button class="btn sm" data-a="flip" data-id="${r.id}" data-s="${r.status}">Mark ${r.status === "PRESENT" ? "ABSENT" : "PRESENT"}</button><button class="btn sm danger" data-a="del" data-id="${r.id}" data-n="${esc(r.name)}">Delete</button>`]),
      "No attendance records match. Finish a session to create records.");
  };
  let tm; ["r-q"].forEach(i => $("#" + i).oninput = () => { clearTimeout(tm); tm = setTimeout(() => load().catch(fail), 250); });
  ["r-sub", "r-date", "r-st"].forEach(i => $("#" + i).onchange = () => load().catch(fail));
  $("#r-tab").onclick = () => { audit = !audit; $("#r-tab").textContent = audit ? "Back to records" : "View audit history"; load().catch(fail); };
  $("#r-list").onclick = async e => {
    const b = e.target.closest("button"); if (!b) return;
    try {
      if (b.dataset.a === "flip") { const ns = b.dataset.s === "PRESENT" ? "ABSENT" : "PRESENT"; if (await ask(`Change status to <b>${ns}</b>? This will be saved in the audit history.`, "Change status", false)) { await api("/api/records/" + b.dataset.id, { method: "PUT", body: { status: ns } }); toast("Record updated", "success"); await load(); } }
      else if (b.dataset.a === "del" && await ask(`Delete this record for <b>${b.dataset.n}</b>? This is logged in the audit history.`, "Delete record")) { await api("/api/records/" + b.dataset.id, { method: "DELETE" }); toast("Record deleted", "success"); await load(); }
    } catch (x) { fail(x); }
  };
  await load();
};

// ---------------------------------------------------------------- reports
views.reports = async () => {
  const [subs, studs] = await Promise.all([api("/api/subjects"), api("/api/students")]);
  $("#view").innerHTML = `<div class="card noprint"><div class="toolbar">
    <select id="p-type"><option value="overall">Overall (student x subject)</option><option value="student">Individual student</option><option value="subject">Subject-wise</option><option value="date">Date-wise</option><option value="monthly">Monthly</option></select>
    <select id="p-stu" class="hidden">${studs.map(s => `<option value="${s.id}">${esc(s.roll_no)} - ${esc(s.name)}</option>`).join("")}</select>
    <select id="p-sub"><option value="">All subjects</option>${subs.map(s => `<option value="${s.id}">${esc(s.code + " - " + s.name)}</option>`).join("")}</select>
    <input type="date" id="p-date" class="hidden" value="${today()}"><input type="month" id="p-month" class="hidden" value="${today().slice(0, 7)}">
    <button class="btn primary" id="p-go">Generate report</button></div></div><div class="card" id="p-out"><div class="empty">Choose a report type and click Generate report.</div></div>`;
  const sync = () => { const t = $("#p-type").value; $("#p-stu").classList.toggle("hidden", t !== "student"); $("#p-sub").classList.toggle("hidden", t === "student"); $("#p-date").classList.toggle("hidden", t !== "date"); $("#p-month").classList.toggle("hidden", t !== "monthly"); };
  $("#p-type").onchange = sync; sync();
  const params = () => { const t = $("#p-type").value, p = { type: t }; if (t === "student") p.student_id = $("#p-stu").value; else p.subject_id = $("#p-sub").value; if (t === "date") p.date = $("#p-date").value; if (t === "monthly") p.month = $("#p-month").value; return new URLSearchParams(p).toString(); };
  $("#p-go").onclick = async () => {
    try {
      const qs = params(), r = await api("/api/report?" + qs), pc = r.columns.indexOf("Attendance %");
      const rows = r.rows.map(row => row.map((c, i) => i === pc ? pctBadge(c) : (r.type === "date" && i === 4 ? badge(c) : esc(c))));
      $("#p-out").innerHTML = `<h3>${esc(r.title)}</h3><p class="muted">${esc(r.summary)}</p>${table(r.columns, rows, "No completed attendance sessions match these filters.")}
        <div class="toolbar noprint" style="margin-top:14px"><a class="btn" href="/api/report/export?format=csv&${qs}">Export CSV</a><a class="btn" href="/api/report/export?format=pdf&${qs}">Download PDF</a><button class="btn" id="p-print">Print</button></div>`;
      $("#p-print").onclick = () => window.print();
    } catch (e) { fail(e); }
  };
};

// ---------------------------------------------------------------- settings
views.settings = async () => {
  const s = await api("/api/settings");
  $("#view").innerHTML = `<div class="grid g2"><div class="card"><h3>Recognition settings</h3>
    <label>Institution name<input id="t-inst" value="${esc(s.institution)}"></label>
    <label>Face matching threshold (0.10 - 0.90). Higher = stricter. Default 0.363<input id="t-thr" type="number" step="0.01" min="0.1" max="0.9" value="${esc(s.threshold)}"></label>
    <label>Confirmation frames before marking present<input id="t-conf" type="number" min="1" max="15" value="${esc(s.confirm_frames)}"></label>
    <label>Minimum face width in pixels<input id="t-min" type="number" min="40" max="300" value="${esc(s.min_face)}"></label>
    <label>Camera index (0 = built-in webcam, 1 = external)<input id="t-cam" type="number" min="0" max="5" value="${esc(s.camera_index)}"></label>
    <label class="pill"><input type="checkbox" id="t-live" ${s.liveness === "1" ? "checked" : ""}>Basic liveness (texture) check</label>
    <label>Liveness sharpness threshold<input id="t-sharp" type="number" step="1" min="0" value="${esc(s.min_sharp)}"></label>
    <button class="btn primary" id="t-save">Save settings</button><p class="muted small">Liveness is a basic photo-on-screen/print filter, not guaranteed spoof protection.</p></div>
    <div class="card"><h3>Change password</h3><div id="pw-msg"></div><label>Current password<input id="pw-old" type="password"></label><label>New password (min 6 characters)<input id="pw-new" type="password"></label><label>Confirm new password<input id="pw-cf" type="password"></label><button class="btn primary" id="pw-save">Change password</button></div></div>`;
  $("#t-save").onclick = async () => { try { await api("/api/settings", { method: "PUT", body: { institution: $("#t-inst").value, threshold: $("#t-thr").value, confirm_frames: $("#t-conf").value, min_face: $("#t-min").value, camera_index: $("#t-cam").value, liveness: $("#t-live").checked ? "1" : "0", min_sharp: $("#t-sharp").value } }); toast("Settings saved", "success"); } catch (e) { fail(e); } };
  $("#pw-save").onclick = async () => {
    if ($("#pw-new").value !== $("#pw-cf").value) return $("#pw-msg").innerHTML = `<div class="alert err">New passwords do not match.</div>`;
    try { await api("/api/change-password", { method: "POST", body: { old: $("#pw-old").value, new: $("#pw-new").value } }); $("#pw-msg").innerHTML = `<div class="alert ok">Password changed.</div>`; ["pw-old", "pw-new", "pw-cf"].forEach(i => $("#" + i).value = ""); }
    catch (e) { $("#pw-msg").innerHTML = `<div class="alert err">${esc(e.message)}</div>`; }
  };
};
