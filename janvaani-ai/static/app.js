(() => {
"use strict";
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const ICONS = {
  electricity: "M13 2 4 14h7l-1 8 9-12h-7z",
  water: "M12 2s7 7.5 7 12a7 7 0 0 1-14 0c0-4.5 7-12 7-12z",
  roads: "M4 21 9 3M20 21 15 3M12 6v3M12 12v3M12 18v3",
  sanitation: "M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11v6M14 11v6",
  drainage: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM6.5 12h11M8 8h8M8 16h8",
  transport: "M5 4h14a1 1 0 0 1 1 1v11H4V5a1 1 0 0 1 1-1zM4 11h16M7 20v-4M17 20v-4",
  health: "M9 3h6v6h6v6h-6v6H9v-6H3V9h6z",
  safety: "M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z",
};
const icon = (k, size = 26) => `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${ICONS[k] || ICONS.roads}"/></svg>`;
const LANG_NAMES = { en: "English", hi: "Hindi", te: "Telugu", ta: "Tamil", kn: "Kannada", mr: "Marathi", bn: "Bengali", ml: "Malayalam", gu: "Gujarati", pa: "Punjabi", ur: "Urdu" };
const SPEECH_LANG = { "": "en-IN", en: "en-IN", hi: "hi-IN", te: "te-IN", ta: "ta-IN", kn: "kn-IN", mr: "mr-IN", bn: "bn-IN" };
const PRIORITY_COLORS = { low: "#6C8FB8", medium: "#E0A93B", high: "#E0704A", critical: "#C8372D" };

const S = { meta: null, health: null, lang: "", eng: "", detected: "en", source: "text", last: null, filter: "" };
let mediaRec = null, chunks = [], audioCtx = null, analyser = null, raf = 0, stream = null, recog = null;

async function api(path, opts) {
  const r = await fetch(path, opts);
  let data = {}; try { data = await r.json(); } catch (_) {}
  if (!r.ok) throw Object.assign(new Error(data.error || `Request failed (${r.status})`), { status: r.status });
  return data;
}

/* ---------------- routing between views ---------------- */
function showView() {
  const v = (location.hash || "#speak").slice(1);
  const name = ["speak", "track", "insights"].includes(v) ? v : "speak";
  $$(".view").forEach(el => el.hidden = el.id !== "view-" + name);
  $$(".tabs a").forEach(a => a.classList.toggle("on", a.dataset.view === name));
  if (name === "track") loadTrack();
  if (name === "insights") loadStats();
  window.scrollTo({ top: 0 });
}
window.addEventListener("hashchange", showView);

/* ---------------- system status ---------------- */
async function loadHealth() {
  try {
    S.health = await api("/api/health");
  } catch (_) { S.health = null; }
  const h = S.health;
  const set = (k, ok, tip) => { const el = $(`.dot[data-k=${k}]`); el.classList.toggle("ok", !!ok); el.classList.toggle("off", !ok); if (tip) el.title = tip; };
  set("whisper", h?.whisper.ok, h?.whisper.ok ? `Whisper (${h.whisper.model}) ready` : "Whisper not installed: using browser speech or typing");
  set("classifier", h?.classifier.ok, h ? h.classifier.engine : "");
  set("ollama", h?.ollama.ok, h?.ollama.ok ? `Ollama (${h.ollama.model}) ready` : "Ollama not running: using built-in drafting");
  $(".dot[data-k=classifier]").lastChild.textContent = h && /BERT/.test(h.classifier.engine) ? "BERT" : "Lite model";
}

/* ---------------- language pills ---------------- */
$("#langs").addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  $$("#langs button").forEach(x => x.setAttribute("aria-checked", x === b));
  S.lang = b.dataset.lang;
});

/* ---------------- waveform ring ---------------- */
const cv = $("#wave"), cx = cv.getContext("2d");
function drawRing(levels) {
  const w = cv.width, c = w / 2, r0 = 78, n = 72;
  cx.clearRect(0, 0, w, w);
  for (let i = 0; i < n; i++) {
    const a = (i / n) * Math.PI * 2 - Math.PI / 2;
    const lvl = levels ? levels[i % levels.length] / 255 : 0;
    const len = 5 + lvl * 52;
    cx.strokeStyle = levels ? `rgba(120,190,240,${.45 + lvl * .55})` : "rgba(255,255,255,.18)";
    cx.lineWidth = 3; cx.lineCap = "round";
    cx.beginPath();
    cx.moveTo(c + Math.cos(a) * r0, c + Math.sin(a) * r0);
    cx.lineTo(c + Math.cos(a) * (r0 + len), c + Math.sin(a) * (r0 + len));
    cx.stroke();
  }
}
function loop() {
  const data = new Uint8Array(analyser.frequencyBinCount);
  analyser.getByteFrequencyData(data);
  drawRing(data.slice(2, 40));
  raf = requestAnimationFrame(loop);
}
drawRing(null);

/* ---------------- recording ---------------- */
const mic = $("#mic"), micState = $("#micState");
const setState = t => micState.textContent = t;

async function startRecording() {
  hideErr();
  const useBrowserSpeech = S.health && !S.health.whisper.ok;
  if (useBrowserSpeech) return startBrowserSpeech();
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  } catch (_) { return showErr("Microphone access was blocked. Allow the microphone in your browser, or type your complaint."); }
  audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  analyser = audioCtx.createAnalyser(); analyser.fftSize = 256;
  audioCtx.createMediaStreamSource(stream).connect(analyser);
  const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg", "audio/mp4"].find(m => window.MediaRecorder && MediaRecorder.isTypeSupported(m)) || "";
  mediaRec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
  chunks = [];
  mediaRec.ondataavailable = e => e.data.size && chunks.push(e.data);
  mediaRec.onstop = onRecorded;
  mediaRec.start();
  mic.setAttribute("aria-pressed", "true"); mic.setAttribute("aria-label", "Stop recording");
  setState("Listening… tap again when you finish");
  loop();
}
function stopRecording() {
  if (recog) { recog.stop(); return; }
  if (mediaRec && mediaRec.state !== "inactive") mediaRec.stop();
  cancelAnimationFrame(raf); drawRing(null);
  stream && stream.getTracks().forEach(t => t.stop());
  audioCtx && audioCtx.close();
  mic.setAttribute("aria-pressed", "false"); mic.setAttribute("aria-label", "Start recording");
}
async function onRecorded() {
  const blob = new Blob(chunks, { type: mediaRec.mimeType || "audio/webm" });
  if (blob.size < 1200) { setState("That was too short. Tap and try again."); return; }
  mic.classList.add("busy"); mic.disabled = true;
  setState("Transcribing with Whisper…");
  const fd = new FormData();
  fd.append("audio", blob, "complaint." + (blob.type.includes("ogg") ? "ogg" : blob.type.includes("mp4") ? "m4a" : "webm"));
  if (S.lang) fd.append("language", S.lang);
  try {
    const r = await api("/api/transcribe", { method: "POST", body: fd });
    if (!r.text) { setState("We could not hear any speech. Please try again."); return; }
    $("#text").value = r.text;
    S.source = "voice"; S.detected = r.language || "en";
    S.eng = r.language && r.language !== "en" ? r.english : "";
    showEngNote();
    setState(`Heard in ${LANG_NAMES[S.detected] || S.detected}. Check the text, then register.`);
    onTextChange();
  } catch (e) {
    setState("Transcription failed."); showErr(e.message);
  } finally { mic.classList.remove("busy"); mic.disabled = false; }
}
function startBrowserSpeech() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) return showErr("Voice input is not available here. Install Whisper (see README) or type your complaint.");
  recog = new SR(); recog.lang = SPEECH_LANG[S.lang] || "en-IN"; recog.interimResults = true; recog.continuous = true;
  let final = "";
  recog.onresult = e => {
    let interim = "";
    for (let i = e.resultIndex; i < e.results.length; i++) (e.results[i].isFinal ? (final += e.results[i][0].transcript + " ") : (interim += e.results[i][0].transcript));
    $("#text").value = (final + interim).trim(); S.source = "voice"; S.eng = ""; showEngNote(); onTextChange();
  };
  recog.onend = () => { recog = null; mic.setAttribute("aria-pressed", "false"); mic.setAttribute("aria-label", "Start recording"); setState("Done. Check the text, then register."); };
  recog.onerror = e => showErr("Browser speech error: " + e.error);
  recog.start();
  mic.setAttribute("aria-pressed", "true"); mic.setAttribute("aria-label", "Stop recording");
  setState("Listening (browser speech)… tap again to stop");
}
mic.addEventListener("click", () => mic.getAttribute("aria-pressed") === "true" ? stopRecording() : startRecording());

/* ---------------- text, live routing ---------------- */
let timer;
function showEngNote() {
  const n = $("#engNote");
  n.hidden = !S.eng;
  if (S.eng) n.textContent = "English translation used for routing: " + S.eng;
}
function onTextChange() {
  const v = $("#text").value.trim();
  $("#submit").disabled = v.length < 8;
  clearTimeout(timer);
  timer = setTimeout(() => preview(S.eng || v), 280);
}
$("#text").addEventListener("input", () => { S.eng = ""; S.source = S.source === "voice" ? "voice" : "text"; showEngNote(); onTextChange(); });

async function preview(text) {
  if (text.length < 4) { $("#liveDept").textContent = "Waiting for your complaint"; $("#liveBars").innerHTML = ""; return; }
  try {
    const r = await api("/api/classify", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
    $("#liveDept").textContent = r.department || "Waiting for your complaint";
    $("#liveBars").innerHTML = r.scores.slice(0, 3).map((s, i) => {
      const label = S.meta?.departments[s.label]?.label || s.label;
      return `<div class="bar-row ${i === 0 ? "top" : ""}"><span>${esc(label)}</span><div class="track"><b style="width:${Math.round(s.score * 100)}%"></b></div><span class="pct">${Math.round(s.score * 100)}%</span></div>`;
    }).join("");
  } catch (_) {}
}
$$(".chip").forEach(b => b.addEventListener("click", () => {
  $("#text").value = b.dataset.s; S.eng = ""; S.source = "text"; showEngNote(); hideErr(); onTextChange(); setState("Sample loaded. Press Register complaint.");
}));
$("#clear").addEventListener("click", () => {
  $("#text").value = ""; S.eng = ""; S.source = "text"; showEngNote(); onTextChange(); hideErr(); setState("Tap the microphone and speak");
  $("#resultWrap").hidden = true;
});
function showErr(m) { const e = $("#err"); e.textContent = m; e.hidden = false; }
function hideErr() { $("#err").hidden = true; }

/* ---------------- submit + result ---------------- */
$("#submit").addEventListener("click", async () => {
  hideErr();
  const btn = $("#submit"); btn.disabled = true; btn.textContent = "Routing…";
  try {
    const rec = await api("/api/complaint", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: $("#text").value.trim(), english_text: S.eng || undefined, language: S.detected, source: S.source })
    });
    S.last = rec; renderResult(rec);
  } catch (e) { showErr(e.message); }
  finally { btn.textContent = "Register complaint"; btn.disabled = $("#text").value.trim().length < 8; }
});

function cap(s) { return s ? s[0].toUpperCase() + s.slice(1) : s; }
function renderResult(r) {
  const meta = S.meta?.departments[r.category] || {};
  $("#resultWrap").hidden = false;
  $("#slipIco").innerHTML = icon(r.category, 28);
  $("#slipRef").textContent = r.ref;
  $("#slipDept").textContent = r.department;
  const p = $("#slipPri"); p.className = "pill " + r.priority; p.textContent = cap(r.priority) + " priority";
  $("#slipSum").textContent = r.summary;
  $("#slipLoc").textContent = r.location || "Not mentioned";
  $("#slipSla").textContent = r.sla_hours >= 24 ? `${Math.round(r.sla_hours / 24)} day${r.sla_hours >= 48 ? "s" : ""}` : `${r.sla_hours} hours`;
  $("#slipConf").textContent = Math.round(r.confidence * 100) + "% match";
  $("#slipLang").textContent = LANG_NAMES[r.language] || r.language;
  $("#steps").innerHTML = (S.meta?.statuses || []).map((s, i) => `<li class="${i <= (S.meta.statuses.indexOf(r.status)) ? "done" : ""}">${esc(s)}</li>`).join("");
  $("#slipFoot").textContent = `Summary and letter by ${r.enrich_source === "ollama" ? "Ollama (local LLM)" : "built-in drafting"} · intent by ${r.engine}`;
  $("#letterBody").textContent = r.letter;
  $("#n2t").textContent = meta.label || "Intent";
  $("#n3t").textContent = (r.department || "").replace(/ \(.*\)/, "").slice(0, 34);
  animateRoute();
  $("#resultWrap").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
}
function animateRoute() {
  const f = $("#routeFill"), nodes = ["#n1", "#n2", "#n3"].map(s => $(s));
  nodes.forEach(n => n.classList.remove("on"));
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  f.style.transition = "none"; f.style.strokeDashoffset = 640; f.getBoundingClientRect();
  if (reduce) { f.style.strokeDashoffset = 0; nodes.forEach(n => n.classList.add("on")); return; }
  f.style.transition = "stroke-dashoffset 1.2s cubic-bezier(.6,.05,.2,1)"; f.style.strokeDashoffset = 0;
  nodes[0].classList.add("on"); setTimeout(() => nodes[1].classList.add("on"), 560); setTimeout(() => nodes[2].classList.add("on"), 1150);
}
$("#copy").addEventListener("click", async e => {
  try { await navigator.clipboard.writeText($("#letterBody").textContent); e.target.textContent = "Copied"; setTimeout(() => e.target.textContent = "Copy", 1500); } catch (_) { showErr("Copy is blocked by the browser. Select the text and copy it."); }
});
$("#dl").addEventListener("click", () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([$("#letterBody").textContent], { type: "text/plain" }));
  a.download = (S.last?.ref || "complaint") + ".txt"; a.click(); URL.revokeObjectURL(a.href);
});
$("#print").addEventListener("click", () => window.print());

/* ---------------- track ---------------- */
async function loadTrack() {
  const f = $("#filters"), statuses = S.meta?.statuses || [];
  f.innerHTML = ["", ...statuses].map(s => `<button aria-pressed="${S.filter === s}" data-s="${esc(s)}">${s || "All"}</button>`).join("");
  const { items } = await api("/api/complaints" + (S.filter ? "?status=" + encodeURIComponent(S.filter) : ""));
  $("#empty").hidden = items.length > 0;
  $("#rows").innerHTML = items.map(c => `
    <tr>
      <td class="ref">${esc(c.ref)}<div class="sub">${new Date(c.created * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" })}</div></td>
      <td>${esc(c.summary || c.transcript)}<div class="sub">${esc(c.location || "")}</div></td>
      <td>${esc(S.meta?.departments[c.category]?.label || c.category)}<div class="sub">${Math.round(c.confidence * 100)}% match</div></td>
      <td><span class="pill ${esc(c.priority)}">${esc(cap(c.priority))}</span></td>
      <td><select data-id="${c.id}" aria-label="Status for ${esc(c.ref)}">${statuses.map(s => `<option ${s === c.status ? "selected" : ""}>${esc(s)}</option>`).join("")}</select></td>
    </tr>`).join("");
}
$("#filters").addEventListener("click", e => { const b = e.target.closest("button"); if (b) { S.filter = b.dataset.s; loadTrack(); } });
$("#rows").addEventListener("change", async e => {
  const sel = e.target.closest("select"); if (!sel) return;
  try { await api("/api/complaints/" + sel.dataset.id, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status: sel.value }) }); } catch (err) { alert(err.message); }
});

/* ---------------- insights ---------------- */
async function loadStats() {
  const s = await api("/api/stats");
  const resolved = s.by_status["Resolved"] || 0, high = (s.by_priority.high || 0) + (s.by_priority.critical || 0);
  const top = Object.entries(s.by_category).sort((a, b) => b[1] - a[1])[0];
  $("#kpis").innerHTML = [
    [s.total, "Complaints registered"],
    [s.total ? Math.round(resolved / s.total * 100) + "%" : "0%", "Resolved"],
    [high, "High or critical"],
    [top ? (S.meta?.departments[top[0]]?.label || top[0]) : "None yet", "Most reported issue"],
  ].map(([n, l]) => `<div class="kpi"><b>${esc(n)}</b><span>${l}</span></div>`).join("");
  const labels = S.meta?.labels || [], max = Math.max(1, ...Object.values(s.by_category));
  $("#byCat").innerHTML = labels.map(k => {
    const n = s.by_category[k] || 0;
    return `<div class="hrow"><span style="display:flex;gap:8px;align-items:center;color:#1E4E8C">${icon(k, 18)}<span style="color:#0B1F3A">${esc(S.meta.departments[k].label)}</span></span><div class="t"><b style="width:${n / max * 100}%"></b></div><span class="n">${n}</span></div>`;
  }).join("");
  const order = ["critical", "high", "medium", "low"], tot = Math.max(1, s.total);
  $("#byPri").innerHTML = `<div class="stack">${order.map(k => `<i style="width:${(s.by_priority[k] || 0) / tot * 100}%;background:${PRIORITY_COLORS[k]}"></i>`).join("")}</div>
    <div class="legend">${order.map(k => `<em style="--c:${PRIORITY_COLORS[k]}">${cap(k)} ${s.by_priority[k] || 0}</em>`).join("")}</div>`;
  const langs = Object.entries(s.by_language);
  $("#byLang").innerHTML = langs.length ? langs.map(([k, n]) => `<span>${esc(LANG_NAMES[k] || k)}<b>${n}</b></span>`).join("") : '<span>None yet</span>';
}

/* ---------------- boot ---------------- */
(async function init() {
  try { S.meta = await api("/api/meta"); } catch (_) { S.meta = { departments: {}, labels: [], statuses: [] }; }
  showView(); loadHealth(); onTextChange();
})();
})();
