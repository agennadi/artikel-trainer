/* Artikel-Trainer frontend. Vanilla JS, no dependencies. */
"use strict";

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

const state = {
  meta: null, band: "B1", prefs: { session_size: 10 },
  session: null,      // {sid, card, t0, tier, limit}
  folders: [], openFolder: null,
};

const TIER_SECONDS = { relaxed: 0, standard: 30, challenge: 15 };
let timerInt = null;

function stopTimer() {
  if (timerInt) { clearInterval(timerInt); timerInt = null; }
  $("#timer-wrap").classList.add("hidden");
}

function startTimer(limitSec) {
  stopTimer();
  if (!limitSec) return;
  $("#timer-wrap").classList.remove("hidden");
  const t0 = Date.now();
  const tick = () => {
    const left = limitSec - (Date.now() - t0) / 1000;
    if (left <= 0) {
      stopTimer();
      onTimeout();
      return;
    }
    const pct = (left / limitSec) * 100;
    const bar = $("#timer-bar");
    bar.style.width = pct + "%";
    bar.style.background = pct > 50 ? "#2e9e5b" : pct > 25 ? "#e0a800" : "#d9534f";
    $("#timer-label").textContent = Math.ceil(left) + " s";
  };
  tick();
  timerInt = setInterval(tick, 100);
}

function onTimeout() {
  const s = state.session;
  if (!s || !s.card || s.answered) return;
  submitAnswer(null, true);
}

/* Anonymous per-device identity: a random UUID kept in localStorage,
   sent as X-User-Id on every request. No sign-up; data is per browser. */
function userId() {
  let id = localStorage.getItem("artikel-user-id");
  if (!id) {
    id = (crypto.randomUUID && crypto.randomUUID()) ||
      "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
        const r = (Math.random() * 16) | 0;
        return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
      });
    localStorage.setItem("artikel-user-id", id);
  }
  return id;
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    method: opts.method || "GET",
    headers: {
      "X-User-Id": userId(),
      ...(opts.body ? { "Content-Type": "application/json" } : {}),
    },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.error || ("HTTP " + res.status));
    err.data = data;
    throw err;
  }
  return data;
}

function toast(msg, ms = 2600) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.remove("hidden");
  clearTimeout(toast._h);
  toast._h = setTimeout(() => t.classList.add("hidden"), ms);
}

function genderBadge(gender) {
  const map = { m: ["der", "m"], f: ["die", "f"], n: ["das", "n"], amb: ["amb", "amb"] };
  const [label, cls] = map[gender] || [gender, "amb"];
  return `<span class="g ${cls}">${label}</span>`;
}

/* ------------------------------------------------------------------ tabs */
function showTab(name) {
  $$(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  $$(".tab-page").forEach((p) => p.classList.toggle("active", p.id === "tab-" + name));
  if (name === "stats") loadStats();
  if (name === "folders") loadFolders();
}
$$(".tab").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));

/* ---------------------------------------------------------------- trainer */
async function startSession(opts = {}) {
  stopTimer();
  const mode = opts.mode || $("#mode-select").value;
  const tier = mode === "timed" ? $("#tier-select").value : null;
  try {
    const r = await api("/api/sessions", {
      method: "POST",
      body: { mode, tier, folder_id: opts.folder_id || null, size: opts.size },
    });
    if (!r.session_id) { toast(r.message || "Keine Wörter"); return; }
    state.session = { sid: r.session_id, card: null, t0: 0,
                      tier, limit: TIER_SECONDS[tier] || 0 };
    $("#session-summary").classList.add("hidden");
    $("#trainer-start").classList.add("hidden");
    $("#trainer-run").classList.remove("hidden");
    loadNext();
  } catch (e) { toast("Fehler: " + e.message); }
}

$("#mode-select").addEventListener("change", (e) => {
  $("#tier-wrap").classList.toggle("hidden", e.target.value !== "timed");
});

function handleStaleSession(e) {
  if (!(e && e.data && e.data.stale)) return false;
  stopTimer();
  state.session = null;
  $("#trainer-run").classList.add("hidden");
  $("#trainer-start").classList.remove("hidden");
  toast("Diese Session ist nicht mehr verfügbar — starte bitte eine neue.", 4500);
  return true;
}

async function loadNext() {
  const s = state.session;
  let r;
  try {
    r = await api(`/api/sessions/${s.sid}/next`);
  } catch (e) {
    if (handleStaleSession(e)) return;
    toast("Fehler: " + e.message);
    return;
  }
  if (r.done) return finishSession();
  s.card = r;
  s.t0 = Date.now();
  $("#progress").textContent = `${r.pos + 1}/${r.total}`;
  $("#feedback").classList.add("hidden");
  $("#btn-next").classList.add("hidden");
  $("#btn-star").classList.remove("hidden");
  renderCard(r);
  startTimer(s.limit);
}

function renderCard(card) {
  const area = $("#prompt-area");
  if (card.prompt_type === "sentence_cloze") {
    area.innerHTML =
      `<div class="prompt-sentence">${renderBlank(card.prompt)}</div>` +
      `<div class="gloss">Welcher Artikel passt hier?</div>`;
  } else {
    area.innerHTML = `<div class="prompt-word">${escapeHtml(card.prompt)}</div>`;
  }
  $("#answer-area").innerHTML = `<div class="options">` + card.options.map((o, i) =>
    `<button class="opt ${o}" data-a="${o}">${o}<div class="small muted">${i + 1}</div></button>`).join("") + `</div>`;
  $$(".opt").forEach((b) => b.addEventListener("click", () => submitAnswer(b.dataset.a)));
}

function renderBlank(prompt) {
  return escapeHtml(prompt).replace("___", '<span class="blank">&nbsp;___&nbsp;</span>');
}
function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

async function submitAnswer(given, timedOut = false) {
  const s = state.session;
  if (!s || !s.card || s.answered) return;
  s.answered = true;
  stopTimer();
  const ms = timedOut ? s.limit * 1000 : Date.now() - s.t0;
  let r;
  try {
    r = await api(`/api/sessions/${s.sid}/answer`, {
      method: "POST", body: { word_id: s.card.word_id, given, ms, timed_out: timedOut },
    });
  } catch (e) {
    if (handleStaleSession(e)) return;
    toast("Fehler: " + e.message); s.answered = false; return;
  }
  const fb = $("#feedback");
  fb.classList.remove("hidden", "ok", "bad");
  fb.classList.add(r.correct ? "ok" : "bad");
  let html = `<div class="fb-verdict ${r.correct ? "ok" : "bad"}">${timedOut ? "⏱ Zeit um!" : r.correct ? "✓ Richtig" : "✗ Falsch"}</div>`;
  html += `<div class="fb-answer">${r.expected} ${escapeHtml(r.lemma)}</div>`;
  if (r.explanation) html += `<div class="fb-expl">📐 ${escapeHtml(r.explanation)}</div>`;
  if (r.full_sentence) html += `<div class="fb-sentence">${renderBlank2(r.full_sentence)} — ${escapeHtml(r.gloss_ru || "")}</div>`;
  fb.innerHTML = html;
  $("#progress").textContent = `${r.pos}/${r.total}`;
  // keep "☆ Ordner" (add-to-folder) available after the answer is shown
  const next = $("#btn-next");
  next.classList.remove("hidden");
  next.textContent = r.done ? "Session beenden" : "Weiter →";
  s.lastDone = r.done;
  s.answered = false; // allow next card
  s.card = null;
}

function renderBlank2(sentence) {
  // show the full sentence with the article filled in, highlighted
  return escapeHtml(sentence);
}

$("#btn-next").addEventListener("click", () => loadNext());
$("#btn-start").addEventListener("click", () => startSession());
$("#btn-finish").addEventListener("click", () => finishSession());

async function finishSession() {
  stopTimer();
  const s = state.session;
  state.session = null;
  $("#trainer-run").classList.add("hidden");
  $("#trainer-start").classList.remove("hidden");
  if (!s) return;
  try {
    const r = await api(`/api/sessions/${s.sid}/finish`, { method: "POST" });
    if (r.total) {
      const el = $("#session-summary");
      el.innerHTML = `Session beendet: <b>${r.right} von ${r.total} richtig</b>` +
        (r.timeouts ? `<div class="small muted" style="margin-top:6px">⏱ ${r.timeouts}× Zeit um.</div>` : "") +
        (r.wrong ? `<div class="small muted" style="margin-top:6px">${r.wrong} Fehler im Ordner «Fehler» — ` +
          `wird in der nächsten Session automatisch wiederholt.</div>` : "");
      el.classList.remove("hidden");
    }
    if (r.band_change) {
      toast(`Niveau geändert: ${r.band_change.from} → ${r.band_change.to} (Trefferquote ${Math.round(r.band_change.accuracy * 100)}%)`, 5000);
      await refreshMeta();
    }
  } catch (e) { /* ignore */ }
}

/* star -> add to folder (modal) */
$("#btn-star").addEventListener("click", openFolderModal);
$("#modal-close").addEventListener("click", () => $("#modal-backdrop").classList.add("hidden"));
$("#modal-backdrop").addEventListener("click", (e) => {
  if (e.target === $("#modal-backdrop")) $("#modal-backdrop").classList.add("hidden");
});

async function openFolderModal() {
  const card = state.session && state.session.card;
  if (!card) return;
  $("#modal-word").textContent = card.lemma;
  $("#modal-backdrop").dataset.wordId = card.word_id;
  await renderModalFolders();
  $("#modal-backdrop").classList.remove("hidden");
}

async function renderModalFolders() {
  state.folders = await api("/api/folders");
  const ul = $("#modal-folders");
  ul.innerHTML = state.folders.length ? "" : `<li class="muted small">Noch keine Ordner — unten anlegen</li>`;
  state.folders.forEach((f) => {
    const li = document.createElement("li");
    li.innerHTML = `<span class="name">${escapeHtml(f.name)}</span><span class="muted small">${f.n}</span>`;
    li.querySelector(".name").addEventListener("click", async () => {
      await api(`/api/folders/${f.id}/words`, { method: "POST", body: { word_id: Number($("#modal-backdrop").dataset.wordId) } });
      toast(`Zu «${f.name}» hinzugefügt`);
      $("#modal-backdrop").classList.add("hidden");
    });
    ul.appendChild(li);
  });
}

$("#modal-create-folder").addEventListener("click", async () => {
  const name = $("#modal-new-folder").value.trim();
  if (!name) return;
  const f = await api("/api/folders", { method: "POST", body: { name } });
  await api(`/api/folders/${f.id}/words`, { method: "POST", body: { word_id: Number($("#modal-backdrop").dataset.wordId) } });
  $("#modal-new-folder").value = "";
  toast(`Ordner «${name}» angelegt, Wort hinzugefügt`);
  $("#modal-backdrop").classList.add("hidden");
});

/* ---------------------------------------------------------------- folders */
async function loadFolders() {
  state.folders = await api("/api/folders");
  const ul = $("#folder-list");
  ul.innerHTML = state.folders.length ? "" : `<li class="muted small">Noch keine Ordner</li>`;
  state.folders.forEach((f) => {
    const li = document.createElement("li");
    li.innerHTML =
      `<span class="name">${escapeHtml(f.name)}</span>` +
      (f.system ? ` <span class="badge">automatisch</span>` : "") +
      `<span class="muted small">${f.n} Wörter</span>` +
      `<button class="ghost small btn-del">löschen</button>`;
    li.querySelector(".name").addEventListener("click", () => openFolder(f));
    li.querySelector(".btn-del").addEventListener("click", async () => {
      await api(`/api/folders/${f.id}`, { method: "DELETE" });
      loadFolders();
    });
    ul.appendChild(li);
  });
}

$("#btn-folder-create").addEventListener("click", async () => {
  const name = $("#folder-name").value.trim();
  if (!name) return;
  await api("/api/folders", { method: "POST", body: { name } });
  $("#folder-name").value = "";
  loadFolders();
});

async function openFolder(f) {
  state.openFolder = f;
  $("#folder-view").classList.remove("hidden");
  $("#folder-title").textContent = `Ordner: ${f.name}`;
  await renderFolderWords();
}

async function renderFolderWords() {
  const f = state.openFolder;
  if (!f) return;
  const words = await api(`/api/words?folder_id=${f.id}&limit=200`);
  const tb = $("#folder-words tbody");
  tb.innerHTML = words.map((w) =>
    `<tr><td>${escapeHtml(w.lemma)}${w.amb ? ' <span class="badge">amb</span>' : ""}${w.conflict ? ' <span class="badge">Geschlecht unklar</span>' : ""}</td>` +
    `<td>${genderBadge(w.gender)}</td><td>${w.freq_rank ?? "—"}</td><td>${w.cefr ?? "—"}</td>` +
    `<td>${w.rules}</td><td><button class="ghost small" data-id="${w.id}">×</button></td></tr>`).join("");
  tb.querySelectorAll("button").forEach((b) => b.addEventListener("click", async () => {
    await api(`/api/folders/${f.id}/words/${b.dataset.id}`, { method: "DELETE" });
    renderFolderWords();
  }));
}

$("#btn-folder-back").addEventListener("click", () => {
  state.openFolder = null;
  $("#folder-view").classList.add("hidden");
  $("#search-results").innerHTML = "";
  $("#word-search").value = "";
});

$("#btn-folder-drill").addEventListener("click", () => {
  if (!state.openFolder) return;
  showTab("trainer");
  startSession({ mode: "drill", folder_id: state.openFolder.id });
});

$("#btn-word-search").addEventListener("click", doWordSearch);
$("#word-search").addEventListener("keydown", (e) => { if (e.key === "Enter") doWordSearch(); });

async function doWordSearch() {
  const q = $("#word-search").value.trim();
  if (!q) return;
  const words = await api(`/api/words?q=${encodeURIComponent(q)}&limit=30`);
  const ul = $("#search-results");
  ul.innerHTML = words.length ? "" : `<li class="muted small">Nichts gefunden</li>`;
  words.forEach((w) => {
    const li = document.createElement("li");
    li.innerHTML =
      `<span class="w">${escapeHtml(w.lemma)} ${genderBadge(w.gender)} ` +
      `<span class="muted small">Rang ${w.freq_rank ?? "—"}, ${w.cefr ?? "—"}` +
      `${w.status !== "ok" ? ", <span class='badge'>ausgeschlossen: " + escapeHtml(w.status) + "</span>" : ""}</span></span>` +
      `<button class="ghost small">Hinzufügen</button>`;
    li.querySelector("button").addEventListener("click", async () => {
      if (!state.openFolder) { toast("Zuerst einen Ordner öffnen"); return; }
      await api(`/api/folders/${state.openFolder.id}/words`, { method: "POST", body: { word_id: w.id } });
      toast(`«${w.lemma}» zu «${state.openFolder.name}» hinzugefügt`);
      renderFolderWords();
    });
    ul.appendChild(li);
  });
}

/* ---------------------------------------------------------------- stats */
async function loadStats() {
  try {
    const [sum, conf, rules] = await Promise.all([
      api("/api/stats/summary"), api("/api/stats/confusion"), api("/api/stats/rules"),
    ]);
    const pct = (x) => (x == null ? "—" : Math.round(x * 100) + "%");
    $("#stats-cards").innerHTML =
      statCard(sum.total, "Antworten gesamt") +
      statCard(pct(sum.accuracy), "Trefferquote") +
      statCard(pct(sum.accuracy_last30), "Trefferquote (30)") +
      statCard(sum.learned_cards, "Gelernte Karten") +
      statCard(sum.band, "Niveau") +
      statCard(sum.bank_size, "Wörter im Wortschatz");
    const arts = ["der", "die", "das"];
    let html = `<table class="conf"><tr><th></th>${arts.map((a) => `<th>${a}</th>`).join("")}</tr>`;
    arts.forEach((e) => {
      html += `<tr><th>${e}</th>`;
      arts.forEach((g) => {
        const n = (conf.find((c) => c.expected === e && c.given === g) || {}).n || 0;
        html += `<td>${n || "·"}</td>`;
      });
      html += `</tr>`;
    });
    html += `</table>`;
    $("#confusion").innerHTML = html;
    $("#rules-progress").innerHTML = rules.map((r) => {
      const p = r.answers ? Math.round((100 * (r.ok || 0)) / r.answers) : 0;
      const short = r.explanation.split(":")[0];
      return `<li><div>${escapeHtml(short)} <span class="muted small">— ${r.total} Wörter, Trefferquote ${p}% (${r.ok || 0}/${r.answers || 0})</span></div>` +
        `<div class="bar"><i style="width:${p}%"></i></div></li>`;
    }).join("");
  } catch (e) { /* stats may be empty on first run */ }
}
function statCard(v, k) { return `<div class="stat"><div class="v">${v}</div><div class="k">${k}</div></div>`; }

/* ---------------------------------------------------------------- settings */
async function refreshMeta() {
  state.meta = await api("/api/meta");
  state.band = state.meta.band;
  state.prefs = state.meta.prefs || state.prefs;
  $("#band-label").textContent = state.band;
  const sel = $("#set-band");
  sel.innerHTML = state.meta.bands.map((b) => `<option ${b === state.band ? "selected" : ""}>${b}</option>`).join("");
  $("#set-size").value = state.prefs.session_size || 10;
}

$("#btn-save-settings").addEventListener("click", async () => {
  await api("/api/user/state", {
    method: "PUT",
    body: {
      band: $("#set-band").value,
      prefs: { session_size: Number($("#set-size").value) || 10 },
    },
  });
  $("#settings-saved").classList.remove("hidden");
  setTimeout(() => $("#settings-saved").classList.add("hidden"), 1800);
  await refreshMeta();
  toast("Einstellungen gespeichert");
});

/* keyboard shortcuts in trainer */
document.addEventListener("keydown", (e) => {
  if (!$("#tab-trainer").classList.contains("active")) return;
  if (state.session && state.session.card) {
    const idx = ["1", "2", "3"].indexOf(e.key);
    if (idx >= 0) {
      const opts = state.session.card.options;
      if (opts && opts[idx]) submitAnswer(opts[idx]);
    }
  }
});

/* ---------------------------------------------------------------- init */
refreshMeta().catch((e) => toast("Backend nicht erreichbar: " + e.message));