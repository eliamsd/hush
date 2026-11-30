"use strict";
/* hush app. Vanilla JS on purpose: no build step, works offline in the app window. */

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const icon = (n, cls = "") => `<svg class="i ${cls}" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const TOKEN = new URLSearchParams(location.search).get("t") || "";

let S = null;            // server state
let view = "home";
let status = { state: "idle", level: 0 };
let query = "";

async function api(path, body) {
  const r = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: { "Content-Type": "application/json", "X-Hush-Token": TOKEN },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) throw new Error(`${path} ${r.status}`);
  return r.json();
}

let toastTimer;
function toast(msg, ic = "check") {
  const t = $("#toast");
  t.innerHTML = `${icon(ic, "sm")}<span>${esc(msg)}</span>`;
  t.classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("on"), 1600);
}

async function save(patch, msg = "Saved") {
  const r = await api("/api/config", patch);
  S.config = r.config;
  if (msg) toast(msg);
  applyTheme();
}

/* ------------------------------------------------------------ keys */
const IS_MAC = () => S?.platform === "mac";
const KEY_FROM_CODE = {
  ControlLeft: "ctrl_l", ControlRight: "ctrl_r", AltLeft: "alt_l", AltRight: "alt_r",
  ShiftLeft: "shift", ShiftRight: "shift", MetaLeft: "cmd_l", MetaRight: "cmd_r",
  CapsLock: "caps_lock", Space: "space", Backquote: "`", Tab: "tab",
};
function keyName(e) {
  if (KEY_FROM_CODE[e.code]) return KEY_FROM_CODE[e.code];
  if (/^F\d{1,2}$/.test(e.code)) return e.code.toLowerCase();
  if (/^Key[A-Z]$/.test(e.code)) return e.code.slice(3).toLowerCase();
  if (/^Digit\d$/.test(e.code)) return e.code.slice(5);
  return null;
}
function keyLabel(k) {
  const mac = IS_MAC();
  const side = (k || "").endsWith("_r") ? "Right " : (k || "").endsWith("_l") ? "Left " : "";
  const base = (k || "").replace(/_[lr]$/, "");
  const names = mac
    ? { alt: "⌥ Option", option: "⌥ Option", ctrl: "⌃ Control", cmd: "⌘ Command", shift: "⇧ Shift", caps_lock: "Caps Lock", space: "Space", tab: "Tab" }
    : { alt: "Alt", option: "Alt", ctrl: "Ctrl", cmd: "Win", shift: "Shift", caps_lock: "Caps Lock", space: "Space", tab: "Tab" };
  const n = names[base] || base.toUpperCase();
  return side + n;
}
const comboKeys = (combo) => combo.split("+").map((p) => p.replace(/[<>]/g, "")).map((p) => `<span class="kbd">${esc(p.length === 1 ? p.toUpperCase() : keyLabel(p))}</span>`).join(" ");
const kbd = (k, cls = "") => `<span class="kbd ${cls}">${esc(keyLabel(k))}</span>`;

function captureKey(btn, { generic = false, onDone }) {
  const original = btn.innerHTML;
  btn.innerHTML = "Press a key…";
  btn.classList.add("primary");
  api("/api/hotkeys/pause", { paused: true }).catch(() => {});
  const finish = (name) => {
    window.removeEventListener("keydown", onKey, true);
    btn.classList.remove("primary");
    btn.innerHTML = original;
    api("/api/hotkeys/pause", { paused: false }).catch(() => {});
    if (name) onDone(name);
  };
  const onKey = (e) => {
    e.preventDefault(); e.stopPropagation();
    if (e.key === "Escape") return finish(null);
    let name = keyName(e);
    if (!name) return;
    if (generic) name = name.replace(/_[lr]$/, "");
    finish(name);
  };
  window.addEventListener("keydown", onKey, true);
}

/* ------------------------------------------------------------ theme */
function applyTheme() {
  const pref = S?.config.theme || "system";
  const dark = pref === "dark" || (pref === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);

/* ------------------------------------------------------------ helpers */
const fmt = new Intl.NumberFormat();
function dayLabel(ts) {
  const d = new Date(ts * 1000), today = new Date();
  const start = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((start(today) - start(d)) / 86400000);
  if (diff === 0) return "Today";
  if (diff === 1) return "Yesterday";
  return d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
}
const timeLabel = (ts) => new Date(ts * 1000).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
function greeting() {
  const h = new Date().getHours();
  const part = h < 5 ? "Up late" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
  const name = (S.config.name || "").trim();
  return name ? `${part}, ${name}` : part;
}
const copy = async (text) => { await navigator.clipboard.writeText(text); toast("Copied"); };

/* ============================================================ HOME */
const IDLE_WAVE = [.18, .3, .45, .3, .6, .4, .75, .5, .62, .35, .48, .28, .38, .2];
function renderHome() {
  const st = S.stats, hk = S.config.hotkeys;
  const groups = [];
  for (const e of S.history) {
    const label = dayLabel(e.ts);
    if (!groups.length || groups[groups.length - 1].label !== label) groups.push({ label, items: [] });
    groups[groups.length - 1].items.push(e);
  }
  const statPills = [
    st.streak_days ? `<span class="stat">${icon("flame", "sm")}<b>${st.streak_days}</b>day streak</span>` : "",
    `<span class="stat">${icon("type", "sm")}<b>${fmt.format(st.words)}</b>words</span>`,
    st.wpm ? `<span class="stat">${icon("gauge", "sm")}<b>${st.wpm}</b>wpm</span>` : "",
    st.minutes_saved ? `<span class="stat">${icon("clock", "sm")}<b>${fmt.format(st.minutes_saved)}</b>min saved</span>` : "",
  ].join("");

  const entry = (e) => {
    const tag = e.error ? `<span class="tag danger">Failed</span>`
      : e.mode === "command" ? `<span class="tag accent">Edit</span>`
      : e.mode === "note" ? `<span class="tag">Note</span>` : "";
    const text = e.error ? `<span class="muted">${esc(e.raw || "No transcript")}</span>` : esc(e.final);
    return `<div class="list-row entry">
      <time datetime="${new Date(e.ts * 1000).toISOString()}">${timeLabel(e.ts)}</time>
      <div class="body"><div class="text">${text}</div>
        ${(tag || e.app) ? `<div class="meta">${tag}${e.app ? `<span>${esc(e.app)}</span>` : ""}${e.error ? `<span>${esc(e.error).slice(0, 120)}</span>` : ""}</div>` : ""}</div>
      <div class="actions">
        ${e.final ? `<button class="icon-btn" data-copy="${e.id}" aria-label="Copy">${icon("copy", "sm")}</button>` : ""}
        <button class="icon-btn danger" data-del="${e.id}" aria-label="Delete">${icon("trash-2", "sm")}</button>
      </div></div>`;
  };

  const empty = query
    ? `<div class="list"><div class="empty"><h3>Nothing matches “${esc(query)}”</h3>Try another word.</div></div>`
    : `<div class="list"><div class="empty"><h3>Your dictations land here</h3>Click into any text box, hold ${kbd(hk.dictate)} and talk. Let go and the text appears.</div></div>`;

  $("#main").innerHTML = `<section class="view">
    <div class="head"><div><h1>${esc(greeting())}</h1></div><div class="stats">${statPills}</div></div>
    <div class="card hero-card">
      <div>
        <p class="hero-title">Hold ${kbd(hk.dictate, "lg")} to dictate in any app</p>
        <p class="hero-sub">Double-tap it to keep listening hands-free. Hold it with ${kbd(hk.command_modifier)} to rewrite selected text by voice.</p>
      </div>
      <div class="wave" id="wave" aria-hidden="true">${IDLE_WAVE.map((v) => `<i style="height:${4 + v * .55 * 32}px"></i>`).join("")}</div>
    </div>
    <div class="section">
      <div class="section-head"><h2>History</h2>
        <div class="search-wrap"><label for="q">Search</label><div class="search" style="width:260px">${icon("search", "sm")}<input class="input" id="q" type="search" placeholder="Words, apps…" value="${esc(query)}"></div></div>
      </div>
      ${groups.length ? groups.map((g) => `<div class="day"><p class="day-label">${esc(g.label)}</p><div class="list">${g.items.map(entry).join("")}</div></div>`).join("") : empty}
    </div></section>`;

  let qt;
  $("#q").addEventListener("input", (e) => {
    clearTimeout(qt);
    qt = setTimeout(async () => { query = e.target.value.trim(); await refresh(); const q = $("#q"); q.focus(); q.setSelectionRange(q.value.length, q.value.length); }, 220);
  });
  $$("[data-copy]").forEach((b) => b.onclick = () => copy(S.history.find((x) => x.id == b.dataset.copy).final));
  $$("[data-del]").forEach((b) => b.onclick = async () => { await api("/api/history/delete", { id: +b.dataset.del }); await refresh(); toast("Deleted", "trash-2"); });
}

/* ============================================================ NOTES */
let noteId = null, noteTimer = null, recording = false;
function renderNotes() {
  const notes = S.notes;
  if (noteId && !notes.find((n) => n.id === noteId)) noteId = null;
  const cur = notes.find((n) => n.id === noteId);
  const title = (t) => (t || "").trim().split("\n")[0].slice(0, 60) || "Empty note";
  $("#main").innerHTML = `<div class="notes">
    <div class="notes-list">
      <div class="top"><h1>Notes</h1>
        <div class="row"><button class="btn grow" id="new-note">${icon("plus", "sm")}New note</button></div>
      </div>
      <div class="notes-items" role="list">
        ${notes.map((n) => `<button class="note-item" role="listitem" data-note="${n.id}" aria-current="${n.id === noteId}"><span class="t">${esc(title(n.text))}</span><span class="d">${dayLabel(n.updated)} · ${timeLabel(n.updated)}</span></button>`).join("") || `<p class="hint" style="padding:0 12px">No notes yet.</p>`}
      </div>
    </div>
    <div class="editor">
      <div class="editor-bar">
        <div class="row">
          <button class="btn rec ${recording ? "on" : ""}" id="rec">${icon(recording ? "square" : "mic", "sm")}${recording ? "Stop" : "Dictate"}</button>
          <span class="saved" id="saved"></span>
        </div>
        <div class="row">
          ${cur ? `<button class="icon-btn" id="copy-note" aria-label="Copy note">${icon("copy", "sm")}</button>
          <button class="icon-btn danger" id="del-note" aria-label="Delete note">${icon("trash-2", "sm")}</button>` : ""}
        </div>
      </div>
      <label for="note-text" class="sr">Note</label>
      <textarea id="note-text" placeholder="Type, or press Dictate and talk. Hush cleans up what you say and drops it here instead of pasting it.">${esc(cur?.text || "")}</textarea>
    </div></div>`;

  const ta = $("#note-text");
  const persist = async () => {
    const r = await api("/api/notes/save", { id: noteId, text: ta.value });
    noteId = r.note.id;
    const i = S.notes.findIndex((n) => n.id === noteId);
    if (i >= 0) S.notes[i] = r.note; else S.notes.unshift(r.note);
    $("#saved").textContent = "Saved " + timeLabel(r.note.updated);
    const item = $(`[data-note="${noteId}"] .t`);
    if (item) item.textContent = title(ta.value); else renderNotesKeepFocus();
  };
  ta.addEventListener("input", () => { clearTimeout(noteTimer); $("#saved").textContent = "Editing"; noteTimer = setTimeout(persist, 500); });
  $("#new-note").onclick = () => { noteId = null; renderNotes(); $("#note-text").focus(); };
  $$("[data-note]").forEach((b) => b.onclick = () => { noteId = +b.dataset.note; renderNotes(); });
  if (cur) {
    $("#copy-note").onclick = () => copy(ta.value);
    $("#del-note").onclick = async () => { await api("/api/notes/delete", { id: noteId }); noteId = null; await refresh(); toast("Note deleted", "trash-2"); };
  }
  $("#rec").onclick = async () => {
    if (!recording) {
      const r = await api("/api/note/record", { action: "start" });
      if (!r.ok) return toast(r.error || "Couldn't start", "triangle-alert");
      recording = true; renderNotesKeepFocus();
    } else {
      recording = false;
      const btn = $("#rec"); btn.disabled = true; btn.innerHTML = `${icon("audio-lines", "sm")}Writing…`;
      const r = await api("/api/note/record", { action: "stop" });
      if (!r.ok) { renderNotesKeepFocus(); return toast(r.error || "Couldn't transcribe", "triangle-alert"); }
      const ta2 = $("#note-text");
      ta2.value = (ta2.value.trim() ? ta2.value.replace(/\s*$/, "\n\n") : "") + r.text;
      await persist();
      renderNotesKeepFocus();
    }
  };
}
function renderNotesKeepFocus() {
  const ta = $("#note-text"); const pos = ta ? ta.selectionStart : null;
  renderNotes();
  if (pos !== null) { const t = $("#note-text"); t.focus(); t.setSelectionRange(pos, pos); }
}

/* ============================================================ DICTIONARY */
function renderDictionary() {
  const d = S.config.dictionary;
  const reps = Object.entries(d.replacements);
  $("#main").innerHTML = `<section class="view">
    <div class="head"><div><h1>Dictionary</h1><p class="lede">Names, slang and jargon you want spelled your way. Hush uses these when it listens and when it cleans up.</p></div></div>
    <form class="row" id="add-word" autocomplete="off">
      <label for="word" class="sr">New word</label>
      <input class="input grow" id="word" placeholder="Add a word, like Supabase or Kalani">
      <button class="btn primary">${icon("plus", "sm")}Add word</button>
    </form>
    <div class="row" style="flex-wrap:wrap;margin-top:16px;gap:8px" id="words">
      ${d.words.map((w, i) => `<span class="chip">${esc(w)}<button class="icon-btn" data-rm-word="${i}" aria-label="Remove ${esc(w)}">${icon("x", "sm")}</button></span>`).join("") || `<p class="hint">No words yet.</p>`}
    </div>
    <div class="section">
      <div class="section-head"><div><h2>Replacements</h2><p class="hint" style="margin:4px 0 0">When Hush hears the left side, it writes the right side.</p></div></div>
      <form class="row" id="add-rep" autocomplete="off">
        <label for="rep-a" class="sr">Heard as</label><input class="input grow" id="rep-a" placeholder="Heard as: nebula labs">
        <span class="muted">${icon("chevron-right", "sm")}</span>
        <label for="rep-b" class="sr">Write as</label><input class="input grow" id="rep-b" placeholder="Write as: Nebbia Labs">
        <button class="btn">${icon("plus", "sm")}Add</button>
      </form>
      ${reps.length ? `<div class="list" style="margin-top:16px">${reps.map(([a, b]) => `<div class="list-row"><span class="grow mono muted" style="flex:1">${esc(a)}</span>${icon("chevron-right", "sm")}<span style="flex:1">${esc(b)}</span><div class="actions"><button class="icon-btn danger" data-rm-rep="${esc(a)}" aria-label="Remove replacement">${icon("trash-2", "sm")}</button></div></div>`).join("")}</div>` : ""}
    </div></section>`;
  $("#add-word").onsubmit = async (e) => {
    e.preventDefault(); const v = $("#word").value.trim(); if (!v) return;
    if (d.words.some((w) => w.toLowerCase() === v.toLowerCase())) return toast("Already in your dictionary", "circle-help");
    await save({ dictionary: { words: [...d.words, v] } }, "Added"); renderDictionary(); $("#word").focus();
  };
  $$("[data-rm-word]").forEach((b) => b.onclick = async () => { const w = [...d.words]; w.splice(+b.dataset.rmWord, 1); await save({ dictionary: { words: w } }, "Removed"); renderDictionary(); });
  $("#add-rep").onsubmit = async (e) => {
    e.preventDefault(); const a = $("#rep-a").value.trim(), b = $("#rep-b").value.trim();
    if (!a || !b) return toast("Fill in both sides", "circle-help");
    await save({ dictionary: { replacements: { ...d.replacements, [a]: b } } }, "Added"); renderDictionary(); $("#rep-a").focus();
  };
  $$("[data-rm-rep]").forEach((b) => b.onclick = async () => { const r = { ...d.replacements }; delete r[b.dataset.rmRep]; await save({ dictionary: { replacements: r } }, "Removed"); renderDictionary(); });
}

/* ============================================================ SNIPPETS */
let editingCue = null;
function renderSnippets() {
  const sn = Object.entries(S.config.snippets);
  const editing = editingCue !== null;
  $("#main").innerHTML = `<section class="view">
    <div class="head"><div><h1>Snippets</h1><p class="lede">Say a short cue and get the full text. Say the cue on its own to paste it exactly, or mid-sentence to drop it in.</p></div>
      ${editing ? "" : `<button class="btn primary" id="new-sn">${icon("plus", "sm")}New snippet</button>`}</div>
    ${editing ? `<form class="card" id="sn-form" style="padding:24px;margin-bottom:32px;display:grid;gap:16px" autocomplete="off">
      <div class="field"><label for="cue">When you say</label><input class="input mono" id="cue" placeholder="my calendar link" value="${esc(editingCue)}" required></div>
      <div class="field"><label for="exp">Hush writes</label><textarea class="textarea" id="exp" rows="4" placeholder="https://cal.com/you/30min" required>${esc(S.config.snippets[editingCue] || "")}</textarea></div>
      <div class="row" style="justify-content:flex-end"><button type="button" class="btn ghost" id="cancel-sn">Cancel</button><button class="btn primary">Save snippet</button></div>
    </form>` : ""}
    ${sn.length ? `<div class="list">${sn.map(([cue, text]) => `<div class="list-row">
        <span class="mono" style="width:200px;flex:none;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(cue)}</span>
        <span class="muted" style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(text)}</span>
        <div class="actions"><button class="icon-btn" data-edit="${esc(cue)}" aria-label="Edit">${icon("pencil", "sm")}</button><button class="icon-btn danger" data-rm="${esc(cue)}" aria-label="Delete">${icon("trash-2", "sm")}</button></div>
      </div>`).join("")}</div>`
      : editing ? "" : `<div class="list"><div class="empty"><h3>No snippets yet</h3>Good first ones: your email, a scheduling link, your address, a sign-off.</div></div>`}
  </section>`;
  if (!editing) $("#new-sn").onclick = () => { editingCue = ""; renderSnippets(); $("#cue").focus(); };
  else {
    $("#cancel-sn").onclick = () => { editingCue = null; renderSnippets(); };
    $("#sn-form").onsubmit = async (e) => {
      e.preventDefault();
      const cue = $("#cue").value.trim(), exp = $("#exp").value;
      const next = { ...S.config.snippets }; if (editingCue && editingCue !== cue) delete next[editingCue];
      next[cue] = exp; editingCue = null; await save({ snippets: next }, "Snippet saved"); renderSnippets();
    };
  }
  $$("[data-edit]").forEach((b) => b.onclick = () => { editingCue = b.dataset.edit; renderSnippets(); $("#exp").focus(); });
  $$("[data-rm]").forEach((b) => b.onclick = async () => { const next = { ...S.config.snippets }; delete next[b.dataset.rm]; await save({ snippets: next }, "Deleted"); renderSnippets(); });
}

/* ============================================================ STYLE */
const CATS = { personal: "Personal messages", work: "Work messages", email: "Email", other: "Everything else" };
const STYLES = {
  formal: ["Formal", "Full caps and punctuation."],
  casual: ["Casual", "Natural, lighter punctuation."],
  very_casual: ["Very casual", "Lowercase, like a text."],
  excited: ["Excited", "More energy, an exclamation where it fits."],
};
const SAMPLE = {
  chat: {
    formal: "Hey, are you free for lunch tomorrow? Let's do 12 if that works for you.",
    casual: "Hey are you free for lunch tomorrow? Let's do 12 if that works for you",
    very_casual: "hey are you free for lunch tomorrow? let's do 12 if that works for you",
    excited: "Hey, are you free for lunch tomorrow? Let's do 12 if that works for you!",
  },
  email: {
    formal: "Hi,\n\nThanks for sending the deck. I'll go through it tonight and send notes by Friday.\n\nBest,",
    casual: "Hi,\n\nThanks for the deck. I'll go through it tonight and send notes by Friday\n\nThanks",
    very_casual: "hey, thanks for the deck. i'll go through it tonight and send notes by friday",
    excited: "Hi,\n\nThanks so much for the deck! I'll go through it tonight and send notes by Friday.\n\nBest,",
  },
};
let styleCat = "personal";
function renderStyle() {
  const c = S.config, cur = c.styles[styleCat];
  const sample = SAMPLE[styleCat === "email" ? "email" : "chat"];
  const apps = c.style_apps[styleCat] || [];
  $("#main").innerHTML = `<section class="view">
    <div class="head"><div><h1>Style</h1><p class="lede">Hush matches its tone to the app you're typing in. Pick how you sound in each.</p></div></div>
    <div class="seg" role="tablist" aria-label="App category">
      ${Object.entries(CATS).map(([k, v]) => `<button role="tab" aria-selected="${k === styleCat}" data-cat="${k}">${v}</button>`).join("")}
    </div>
    <div class="styles-grid" role="radiogroup" aria-label="Tone for ${esc(CATS[styleCat])}" style="margin-top:24px">
      ${Object.entries(STYLES).map(([k, [name, desc]]) => `<button class="style-opt" role="radio" aria-checked="${k === cur}" data-style="${k}">
        <span class="name">${name}<span class="radio"></span></span>
        <span class="bubble ${styleCat === "email" ? "mail" : ""}">${esc(sample[k])}</span>
        <span class="desc">${desc}</span></button>`).join("")}
    </div>
    ${styleCat !== "other" ? `<div class="section">
      <div class="section-head"><div><h2>Used in</h2><p class="hint" style="margin:4px 0 0">Matched against the app name and window title.</p></div></div>
      <div class="row" style="flex-wrap:wrap;gap:8px">
        ${apps.map((a, i) => `<span class="chip">${esc(a)}<button class="icon-btn" data-rm-app="${i}" aria-label="Remove ${esc(a)}">${icon("x", "sm")}</button></span>`).join("")}
        <form id="add-app" class="row" autocomplete="off"><label for="app-name" class="sr">Add app</label><input class="input" id="app-name" placeholder="Add an app" style="width:160px;min-height:30px;padding:4px 12px;border-radius:999px"></form>
      </div></div>` : `<p class="hint" style="margin-top:24px">Used for every app not listed under the other three.</p>`}
  </section>`;
  $$("[data-cat]").forEach((b) => b.onclick = () => { styleCat = b.dataset.cat; renderStyle(); $(`[data-cat="${styleCat}"]`).focus(); });
  $$("[data-style]").forEach((b) => b.onclick = async () => { await save({ styles: { [styleCat]: b.dataset.style } }, `${CATS[styleCat]}: ${STYLES[b.dataset.style][0]}`); renderStyle(); });
  if (styleCat !== "other") {
    $("#add-app").onsubmit = async (e) => { e.preventDefault(); const v = $("#app-name").value.trim().toLowerCase(); if (!v) return; await save({ style_apps: { [styleCat]: [...apps, v] } }, "Added"); renderStyle(); $("#app-name").focus(); };
    $$("[data-rm-app]").forEach((b) => b.onclick = async () => { const a = [...apps]; a.splice(+b.dataset.rmApp, 1); await save({ style_apps: { [styleCat]: a } }, "Removed"); renderStyle(); });
  }
}

/* ============================================================ SETTINGS */
const LANGS = { auto: "Detect automatically", en: "English", es: "Spanish", fr: "French", de: "German", it: "Italian", pt: "Portuguese", nl: "Dutch", ja: "Japanese", ko: "Korean", zh: "Chinese (Mandarin)", yue: "Cantonese", hi: "Hindi", ar: "Arabic", ru: "Russian", tl: "Tagalog", vi: "Vietnamese", pl: "Polish", tr: "Turkish", haw: "Hawaiian" };
const T_PROVIDERS = { groq: ["Groq", "Fastest. Free key."], openai: ["OpenAI", "GPT-4o transcribe."], local: ["On this computer", "Offline Whisper."] };
const C_PROVIDERS = { groq: ["Groq", "Llama 3.3 70B."], openai: ["OpenAI", "GPT-4o mini."], anthropic: ["Anthropic", "Claude Haiku."], ollama: ["Ollama", "Local model."], none: ["Off", "Basic cleanup only."] };
const KEY_LINKS = { groq: "https://console.groq.com/keys", openai: "https://platform.openai.com/api-keys", anthropic: "https://console.anthropic.com/settings/keys" };
let setTab = "general", devices = null;

function toggleRow(key, title, hint) {
  return `<div class="set-row"><div class="txt"><label class="label" for="sw-${key}">${title}</label><div class="hint">${hint}</div></div>
    <div class="ctl"><input type="checkbox" role="switch" class="switch" id="sw-${key}" data-toggle="${key}" ${S.config[key] ? "checked" : ""}></div></div>`;
}
function keyRow(p) {
  const v = S.config.api_keys[p] || "";
  return `<div class="set-row"><div class="txt"><label class="label" for="key-${p}">${T_PROVIDERS[p]?.[0] || C_PROVIDERS[p][0]} key</label>
      <div class="hint"><a class="link" href="${KEY_LINKS[p]}" target="_blank" rel="noopener">Get a key</a> <span class="key-status" id="ks-${p}"></span></div></div>
    <div class="ctl"><input class="input mono" id="key-${p}" type="password" value="${esc(v)}" placeholder="Paste key" autocomplete="off" spellcheck="false">
      <button class="btn" data-check="${p}">Test</button></div></div>`;
}

function settingsBody() {
  const c = S.config;
  if (setTab === "general") return `
    <div class="set-group"><h3>You</h3>
      <div class="set-row"><div class="txt"><label class="label" for="name">Name</label><div class="hint">Used for the greeting on Home.</div></div><div class="ctl"><input class="input" id="name" value="${esc(c.name)}" placeholder="Your first name"></div></div>
      <div class="set-row"><div class="txt"><span class="label">Appearance</span></div><div class="ctl"><div class="seg" role="group" aria-label="Appearance">
        ${["system", "light", "dark"].map((t) => `<button aria-pressed="${c.theme === t}" data-theme-set="${t}">${t[0].toUpperCase() + t.slice(1)}</button>`).join("")}</div></div></div>
    </div>
    <div class="set-group"><h3>Shortcuts</h3>
      <div class="set-row"><div class="txt"><span class="label">Dictate</span><div class="hint">Hold to talk. Double-tap for hands-free.</div></div><div class="ctl">${kbd(c.hotkeys.dictate)}<button class="btn" id="cap-dictate">Change</button></div></div>
      <div class="set-row"><div class="txt"><span class="label">Edit selected text</span><div class="hint">Hold together with the dictate key.</div></div><div class="ctl">${kbd(c.hotkeys.command_modifier)}<button class="btn" id="cap-cmd">Change</button></div></div>
      <div class="set-row"><div class="txt"><span class="label">Paste last dictation</span></div><div class="ctl">${comboKeys(c.hotkeys.paste_last)}</div></div>
    </div>
    <div class="set-group"><h3>Microphone</h3>
      <div class="set-row"><div class="txt"><label class="label" for="mic">Input</label><div class="hint">Speak and watch the bar.</div></div><div class="ctl" style="flex-direction:column;align-items:flex-end;gap:10px">
        <select class="select" id="mic"><option value="">System default</option>${(devices || []).map((d) => `<option ${c.input_device === d.id ? "selected" : ""} value="${esc(d.id)}">${esc(d.name)}</option>`).join("")}</select>
        <div class="meter" aria-hidden="true"><span id="meter"></span></div></div></div>
      <div class="set-row"><div class="txt"><label class="label" for="lang">Language</label><div class="hint">Auto-detect handles switching languages.</div></div><div class="ctl"><select class="select" id="lang">${Object.entries(LANGS).map(([k, v]) => `<option value="${k}" ${c.language === k ? "selected" : ""}>${v}</option>`).join("")}</select></div></div>
    </div>`;
  if (setTab === "dictation") return `
    <div class="set-group"><h3>Writing</h3>
      ${toggleRow("smart_formatting", "Smart formatting", "Removes filler words, applies your corrections, turns spoken lists into lists.")}
      ${toggleRow("voice_enter", "“Press enter” to send", "End with “press enter” and Hush hits Enter after pasting.")}
      ${toggleRow("whisper_mode", "Whisper mode", "Boosts quiet speech so you can talk softly.")}
    </div>
    <div class="set-group"><h3>Behavior</h3>
      ${toggleRow("restore_clipboard", "Keep my clipboard", "Puts back what you had copied after pasting.")}
      ${toggleRow("show_overlay", "Show the listening pill", "The small bar at the bottom of the screen while Hush listens.")}
      ${toggleRow("sounds", "Sounds", "A short tone when listening starts and stops.")}
    </div>`;
  if (setTab === "ai") return `
    <div class="set-group"><h3>Speech to text</h3>
      <div class="choice-grid" role="radiogroup" aria-label="Speech to text">${Object.entries(T_PROVIDERS).map(([k, [n, d]]) => `<button class="choice" role="radio" aria-checked="${c.transcription_provider === k}" data-tp="${k}"><b>${n}</b><span>${d}</span></button>`).join("")}</div>
      ${c.transcription_provider === "local" ? `<p class="hint" style="margin-top:12px">Needs <span class="mono">pip install "hush[local]"</span>. The model downloads once.</p>` : ""}
    </div>
    <div class="set-group"><h3>Formatting and edits</h3>
      <div class="choice-grid" role="radiogroup" aria-label="Formatting">${Object.entries(C_PROVIDERS).map(([k, [n, d]]) => `<button class="choice" role="radio" aria-checked="${c.cleanup_provider === k}" data-cp="${k}"><b>${n}</b><span>${d}</span></button>`).join("")}</div>
    </div>
    <div class="set-group"><h3>Keys</h3><p class="hint" style="margin:0 0 4px">Stored only on this computer, in ~/.hush/config.json.</p>
      ${[...new Set([c.transcription_provider, c.cleanup_provider])].filter((p) => KEY_LINKS[p]).map(keyRow).join("") || `<p class="hint">The providers you picked don't need a key.</p>`}
      ${c.cleanup_provider === "ollama" ? `<div class="set-row"><div class="txt"><label class="label" for="ollama">Ollama address</label></div><div class="ctl"><input class="input mono" id="ollama" value="${esc(c.ollama_url)}"><button class="btn" data-check="ollama">Test</button></div></div><span class="key-status" id="ks-ollama"></span>` : ""}
    </div>
    <details class="adv"><summary>Models</summary><div class="grid2" style="margin-top:12px">
      ${Object.entries(c.models).map(([k, v]) => `<div class="field"><label for="m-${k}" class="mono" style="font-size:12px;color:var(--muted)">${esc(k)}</label><input class="input mono" id="m-${k}" data-model="${esc(k)}" value="${esc(v)}"></div>`).join("")}
    </div></details>`;
  if (setTab === "data") return `
    <div class="set-group"><h3>History</h3>
      <div class="set-row"><div class="txt"><label class="label" for="keep">Keep history</label><div class="hint">Older entries are removed the next time Hush starts.</div></div><div class="ctl"><select class="select" id="keep">
        ${[[0, "Forever"], [90, "90 days"], [30, "30 days"], [7, "7 days"], [1, "1 day"]].map(([d, l]) => `<option value="${d}" ${+c.history_days === d ? "selected" : ""}>${l}</option>`).join("")}</select></div></div>
      <div class="set-row"><div class="txt"><span class="label">Export</span><div class="hint">Everything you've dictated, as JSON.</div></div><div class="ctl"><a class="btn" href="/api/history/export" download>${icon("download", "sm")}Export</a></div></div>
      <div class="set-row"><div class="txt"><span class="label">Clear history</span><div class="hint">Deletes every entry. Notes stay.</div></div><div class="ctl"><button class="btn danger" id="clear">Clear history</button></div></div>
    </div>
    <div class="set-group"><h3>Where your words go</h3>
      <p class="hint" style="margin:0;max-width:52ch">Audio is recorded only while you hold the shortcut. It goes to the speech-to-text provider you pick, or nowhere with “On this computer”. History, notes and settings live in ~/.hush on this computer. There's no account and no analytics.</p>
    </div>`;
  return `
    <div class="set-group"><h3>Hush ${esc(S.version)}</h3>
      <div class="set-row"><div class="txt"><span class="label">Source code</span><div class="hint">MIT licensed. Issues and pull requests welcome.</div></div><div class="ctl"><a class="btn" href="https://github.com/eliamsd/hush" target="_blank" rel="noopener">${icon("external-link", "sm")}GitHub</a></div></div>
      <div class="set-row"><div class="txt"><span class="label">Run setup again</span><div class="hint">Walk through the first-run steps.</div></div><div class="ctl"><button class="btn" id="rerun">Start setup</button></div></div>
      <div class="set-row"><div class="txt"><span class="label">Something not working?</span><div class="hint">Run <span class="mono">hush doctor</span> in a terminal to test your mic and key.</div></div></div>
    </div>`;
}

function openSettings(tab = setTab) {
  setTab = tab;
  const tabs = { general: ["General", "settings"], dictation: ["Dictation", "mic"], ai: ["AI providers", "key-round"], data: ["Data & privacy", "shield"], about: ["About", "circle-help"] };
  const prev = document.activeElement;
  $("#layer").innerHTML = `<div class="scrim" id="scrim"><div class="dialog" role="dialog" aria-modal="true" aria-labelledby="set-title">
    <nav class="dialog-nav" aria-label="Settings sections"><h2 id="set-title">Settings</h2>
      ${Object.entries(tabs).map(([k, [n, ic]]) => `<button class="nav-item" data-tab="${k}" ${k === setTab ? 'aria-current="page"' : ""}>${icon(ic)}${n}</button>`).join("")}</nav>
    <div class="dialog-body"><button class="icon-btn dialog-close" id="close-set" aria-label="Close settings">${icon("x")}</button><div id="set-body">${settingsBody()}</div></div>
  </div></div>`;
  const close = () => { api("/api/mic/monitor", { on: false }).catch(() => {}); $("#layer").innerHTML = ""; document.removeEventListener("keydown", onEsc); prev?.focus?.(); render(); };
  const onEsc = (e) => { if (e.key === "Escape" && !$(".btn.primary", $("#set-body"))?.textContent.startsWith("Press")) close(); };
  document.addEventListener("keydown", onEsc);
  $("#close-set").onclick = close;
  $("#scrim").onclick = (e) => { if (e.target.id === "scrim") close(); };
  $$("[data-tab]").forEach((b) => b.onclick = () => openSettings(b.dataset.tab));
  wireSettings();
  $(`[data-tab="${setTab}"]`).focus();
  api("/api/mic/monitor", { on: setTab === "general" }).catch(() => {});
  if (setTab === "general" && devices === null) api("/api/devices").then((r) => { devices = r.devices; if (setTab === "general" && $("#set-body")) openSettings("general"); });
}

function wireSettings() {
  const c = S.config, body = $("#set-body"), re = () => { body.innerHTML = settingsBody(); wireSettings(); };
  $$("[data-toggle]", body).forEach((el) => el.onchange = () => save({ [el.dataset.toggle]: el.checked }));
  $$("[data-theme-set]", body).forEach((b) => b.onclick = async () => { await save({ theme: b.dataset.themeSet }, null); re(); });
  const on = (id, ev, fn) => { const el = $(id, body); if (el) el[ev] = fn; };
  on("#name", "onchange", (e) => save({ name: e.target.value.trim() }));
  on("#mic", "onchange", async (e) => { await save({ input_device: e.target.value || null }); await api("/api/mic/monitor", { on: false }); await api("/api/mic/monitor", { on: true }); });
  on("#lang", "onchange", (e) => save({ language: e.target.value }));
  on("#cap-dictate", "onclick", (e) => captureKey(e.currentTarget, { onDone: async (k) => { await save({ hotkeys: { dictate: k } }, `Dictate is now ${keyLabel(k)}`); re(); } }));
  on("#cap-cmd", "onclick", (e) => captureKey(e.currentTarget, { generic: true, onDone: async (k) => { await save({ hotkeys: { command_modifier: k } }, `Edit modifier is now ${keyLabel(k)}`); re(); } }));
  $$("[data-tp]", body).forEach((b) => b.onclick = async () => { await save({ transcription_provider: b.dataset.tp }); re(); });
  $$("[data-cp]", body).forEach((b) => b.onclick = async () => { await save({ cleanup_provider: b.dataset.cp }); re(); });
  $$("[id^=key-]", body).forEach((el) => el.onchange = () => save({ api_keys: { [el.id.slice(4)]: el.value.trim() } }, "Key saved"));
  on("#ollama", "onchange", (e) => save({ ollama_url: e.target.value.trim() }));
  $$("[data-check]", body).forEach((b) => b.onclick = async () => {
    const p = b.dataset.check, out = $(`#ks-${p}`), input = $(`#key-${p}`);
    out.className = "key-status"; out.textContent = "Checking…";
    if (input) await save({ api_keys: { [p]: input.value.trim() } }, null);
    const r = await api("/api/check-key", { provider: p, key: input?.value.trim() });
    out.className = `key-status ${r.ok ? "ok" : "bad"}`;
    out.innerHTML = `${icon(r.ok ? "circle-check-big" : "triangle-alert", "sm")}${esc(r.message)}`;
  });
  $$("[data-model]", body).forEach((el) => el.onchange = () => save({ models: { [el.dataset.model]: el.value.trim() } }));
  on("#keep", "onchange", (e) => save({ history_days: +e.target.value }));
  on("#clear", "onclick", async (e) => {
    const b = e.currentTarget;
    if (!b.classList.contains("armed")) { b.classList.add("armed"); b.textContent = "Click again to delete"; setTimeout(() => { if (b.isConnected) { b.classList.remove("armed"); b.textContent = "Clear history"; } }, 3000); return; }
    await api("/api/history/clear", {}); await refresh(false); b.classList.remove("armed"); b.textContent = "Clear history"; toast("History cleared", "trash-2");
  });
  on("#rerun", "onclick", () => { $("#layer").innerHTML = ""; api("/api/mic/monitor", { on: false }); openOnboarding(); });
}

/* ============================================================ ONBOARDING */
let obStep = 0;
function openOnboarding() {
  obStep = 0;
  $("#layer").innerHTML = `<div class="onboard" role="dialog" aria-modal="true" aria-label="Set up Hush">
    <div class="onboard-top"><div class="brand" style="padding:0"><span class="brand-mark"><svg class="i"><use href="#i-audio-lines"/></svg></span>Hush</div><div class="dots" aria-hidden="true">${"<i></i>".repeat(4)}</div></div>
    <div id="ob-step" style="display:grid" aria-live="polite"></div>
    <div class="onboard-foot"><button class="btn ghost" id="ob-back">${icon("arrow-left", "sm")}Back</button><button class="btn primary lg" id="ob-next">Continue</button></div>
  </div>`;
  $("#ob-back").onclick = () => { if (obStep > 0) { obStep--; obRender(); } };
  $("#ob-next").onclick = obNext;
  obRender();
}
async function obNext() {
  if (obStep === 1) { const n = $("#ob-name").value.trim(); await save({ name: n, input_device: $("#ob-mic").value || null }, null); }
  if (obStep === 2) {
    const p = S.config.transcription_provider, k = $("#ob-key")?.value.trim();
    if (p !== "local") {
      if (!k && !S.config.api_keys[p]) return obMsg("Paste a key to continue, or pick On this computer.", false);
      if (k && !k.startsWith("•")) await save({ api_keys: { [p]: k } }, null);
    }
  }
  if (obStep === 3) {
    await save({ onboarded: true }, null);
    api("/api/mic/monitor", { on: false });
    $("#layer").innerHTML = ""; await refresh(); toast("You're set. Hold your key anywhere.");
    return;
  }
  obStep++; obRender();
}
const obMsg = (m, ok) => { const el = $("#ob-msg"); if (el) { el.className = `key-status ${ok ? "ok" : "bad"}`; el.innerHTML = `${icon(ok ? "circle-check-big" : "triangle-alert", "sm")}${esc(m)}`; } };
function obRender() {
  const c = S.config;
  $$(".dots i").forEach((d, i) => d.classList.toggle("on", i <= obStep));
  $("#ob-back").style.visibility = obStep ? "visible" : "hidden";
  $("#ob-next").textContent = obStep === 0 ? "Get started" : obStep === 3 ? "Finish" : "Continue";
  api("/api/mic/monitor", { on: obStep === 1 }).catch(() => {});
  const el = $("#ob-step");
  if (obStep === 0) el.innerHTML = `<div class="onboard-step">
    <h1>Talk instead of typing, in any app.</h1>
    <p class="lede">Hold a key, say what you mean, let go. Hush writes it out cleanly wherever your cursor is: Slack, email, your editor, anything.</p>
    <p class="lede">It only listens while you hold the key. Setup takes about a minute.</p></div>`;
  if (obStep === 1) {
    el.innerHTML = `<div class="onboard-step"><h1>Check your microphone</h1><p class="lede">Say a few words. The bar should move.</p>
      <div class="stack">
        <div class="field"><label for="ob-name">What should Hush call you?</label><input class="input" id="ob-name" value="${esc(c.name)}" placeholder="First name (optional)"></div>
        <div class="field"><label for="ob-mic">Microphone</label><select class="select" id="ob-mic"><option value="">System default</option></select></div>
        <div class="meter" style="width:100%;height:8px" aria-hidden="true"><span id="meter"></span></div>
      </div></div>`;
    api("/api/devices").then((r) => { devices = r.devices; const s = $("#ob-mic"); if (!s) return; s.innerHTML += r.devices.map((d) => `<option value="${esc(d.id)}" ${c.input_device === d.id ? "selected" : ""}>${esc(d.name)}</option>`).join(""); });
    $("#ob-mic").onchange = async (e) => { await save({ input_device: e.target.value || null }, null); await api("/api/mic/monitor", { on: false }); await api("/api/mic/monitor", { on: true }); };
  }
  if (obStep === 2) {
    const p = c.transcription_provider;
    el.innerHTML = `<div class="onboard-step"><h1>Pick how Hush hears you</h1><p class="lede">Groq is the fastest and its key is free. Offline mode keeps audio on this computer but is slower.</p>
      <div class="stack">
        <div class="choice-grid" role="radiogroup" aria-label="Speech to text">${Object.entries(T_PROVIDERS).map(([k, [n, d]]) => `<button class="choice" role="radio" aria-checked="${p === k}" data-obp="${k}"><b>${n}</b><span>${d}</span></button>`).join("")}</div>
        ${p !== "local" ? `<div class="field"><label for="ob-key">${T_PROVIDERS[p][0]} API key</label>
          <div class="row"><input class="input mono grow" id="ob-key" type="password" value="${esc(c.api_keys[p] || "")}" placeholder="Paste your key" autocomplete="off" spellcheck="false"><button class="btn" id="ob-test">Test</button></div>
          <div class="hint"><a class="link" href="${KEY_LINKS[p]}" target="_blank" rel="noopener">Get a ${T_PROVIDERS[p][0]} key</a> <span id="ob-msg"></span></div></div>` : `<p class="hint">Run <span class="mono">pip install "hush[local]"</span> once. The first dictation downloads the model.</p>`}
      </div></div>`;
    $$("[data-obp]").forEach((b) => b.onclick = async () => {
      const k = b.dataset.obp;
      await save({ transcription_provider: k, cleanup_provider: k === "local" ? "none" : k }, null); obRender();
    });
    const t = $("#ob-test");
    if (t) t.onclick = async () => { obMsg("Checking…", true); const k = $("#ob-key").value.trim(); const r = await api("/api/check-key", { provider: p, key: k }); if (r.ok && k && !k.startsWith("•")) await save({ api_keys: { [p]: k } }, null); obMsg(r.message, r.ok); };
  }
  if (obStep === 3) {
    el.innerHTML = `<div class="onboard-step"><h1>Try it</h1><p class="lede">Click into the box, hold your key and say something. Let go to see it typed.</p>
      <div class="stack">
        <div class="big-key"><div style="flex:1"><div class="label">Your dictate key</div><div class="hint">Most people use a key they never press otherwise.</div></div>${kbd(c.hotkeys.dictate, "lg")}<button class="btn" id="ob-cap">Change</button></div>
        <label for="ob-try" class="sr">Practice box</label><textarea class="textarea try" id="ob-try" placeholder="Hold ${esc(keyLabel(c.hotkeys.dictate))} and say: “Hey, are you free at 2? Actually, make it 3.”"></textarea>
      </div></div>`;
    $("#ob-cap").onclick = (e) => captureKey(e.currentTarget, { onDone: async (k) => { await save({ hotkeys: { dictate: k } }, null); obRender(); } });
  }
  const first = $("#ob-step input, #ob-step select, #ob-step textarea") || $("#ob-next");
  if (obStep > 0) first.focus();
}

/* ============================================================ STATUS */
let lastSeen = null;
async function pollStatus() {
  try {
    status = await api("/api/status");
    const el = $("#status"), text = $("#status-text");
    const st = status.paused ? "paused" : status.state;
    el.dataset.state = st;
    const key = S ? keyLabel(S.config.hotkeys.dictate) : "";
    text.innerHTML = st === "listening" ? (status.mode === "command" ? "<b>Listening</b> · edit mode" : status.mode === "note" ? "<b>Recording note</b>" : status.mode === "monitor" ? "Mic check" : "<b>Listening</b>")
      : st === "processing" ? "<b>Writing</b>"
      : st === "error" ? "Last dictation failed"
      : st === "paused" ? "Shortcut paused"
      : `Ready · ${esc(key)}`;
    const m = $("#meter"); if (m) m.style.width = Math.min(100, status.level * 140) + "%";
    const w = $("#wave");
    if (w) {
      const live = status.state === "listening" && status.mode !== "monitor";
      w.classList.toggle("live", live);
      $$("i", w).forEach((bar, i) => { const idle = IDLE_WAVE[i] || .2;
        const v = live ? Math.max(.12, Math.min(1, status.level * (0.7 + Math.sin(Date.now() / 120 + i) * .3) * 1.6)) : idle * .55; bar.style.height = 4 + v * 32 + "px"; });
    }
    if (status.last && status.last.id !== lastSeen) {
      const first = lastSeen === null; lastSeen = status.last.id;
      if (!first && view === "home" && !$("#layer").innerHTML) refresh();
    }
  } catch { $("#status-text").textContent = "Hush isn't running"; $("#status").dataset.state = "error"; }
  const fast = $("#meter") || (status.state === "listening");
  setTimeout(pollStatus, fast ? 110 : 600);
}

/* ============================================================ ROUTER */
function render() {
  $$(".nav-item[data-view]").forEach((b) => b.setAttribute("aria-current", b.dataset.view === view ? "page" : "false"));
  ({ home: renderHome, notes: renderNotes, dictionary: renderDictionary, snippets: renderSnippets, style: renderStyle })[view]();
}
async function refresh(rerender = true) {
  S = await api("/api/state" + (query ? "?q=" + encodeURIComponent(query) : ""));
  applyTheme();
  if (rerender) render();
}
function go(v) {
  view = v; history.replaceState(null, "", `#${v}${location.search ? "" : ""}`); render(); $("#main").scrollTop = 0;
}

(async function init() {
  const sprite = await fetch("icons.svg").then((r) => r.text()).catch(() => "");
  $("#sprite").innerHTML = sprite;
  // drop the one-time token from the address bar; the cookie carries the session now
  if (TOKEN) history.replaceState(null, "", location.pathname + location.hash);
  $$(".nav-item[data-view]").forEach((b) => b.onclick = () => go(b.dataset.view));
  $("#open-settings").onclick = () => openSettings("general");
  document.addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === ",") { e.preventDefault(); openSettings("general"); }
  });
  const fromHash = location.hash.slice(1);
  if (["home", "notes", "dictionary", "snippets", "style"].includes(fromHash)) view = fromHash;
  await refresh();
  if (!S.config.onboarded) openOnboarding();
  pollStatus();
})();
