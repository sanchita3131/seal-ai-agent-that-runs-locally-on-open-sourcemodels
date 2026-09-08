/* SEAL — chat UI.
 * One clean chat window. The auto-selected on-prem model is shown live (header
 * pill + a tag under every reply). Knowledge base (with "add files") and the
 * air-gap monitor live in drawers off the same screen. No model/routing panels.
 */
(() => {
  "use strict";

  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const esc = (s) => String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

  /* ---------- tiny markdown renderer (safe: escape first) ---------- */
  function inlineFmt(t) {
    t = esc(t);
    t = t.replace(/`([^`]+)`/g, "<code>$1</code>");
    t = t.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    return t;
  }
  function md(src) {
    src = String(src || "");
    let out = "";
    const parts = src.split(/```/);
    for (let i = 0; i < parts.length; i++) {
      if (i % 2 === 1) {
        let code = parts[i].replace(/^[A-Za-z0-9_+-]*\n/, "").replace(/\n$/, "");
        out += '<pre class="code">' + esc(code) + "</pre>";
      } else {
        const lines = parts[i].split("\n");
        let list = null;
        const flush = () => { if (list) { out += "</ul>"; list = null; } };
        for (const raw of lines) {
          const u = raw.match(/^\s*[-*•]\s+(.*)/);
          const o = raw.match(/^\s*\d+[.)]\s+(.*)/);
          const h = raw.match(/^(#{2,3})\s+(.*)/);
          const blank = raw.trim() === "";
          if (u) { if (list !== "u") { flush(); out += "<ul>"; list = "u"; } out += "<li>" + inlineFmt(u[1]) + "</li>"; continue; }
          if (o) { if (list !== "o") { flush(); out += "<ul style='list-style:decimal'>"; list = "o"; } out += "<li>" + inlineFmt(o[1]) + "</li>"; continue; }
          flush();
          if (h) { const lvl = Math.min(3, h[1].length); out += "<h" + lvl + ">" + inlineFmt(h[2]) + "</h" + lvl + ">"; continue; }
          if (blank) continue;
          out += "<p>" + inlineFmt(raw) + "</p>";
        }
        flush();
      }
    }
    return out;
  }

  /* ---------- global ui helpers ---------- */
  const thread = $("#thread");
  let col = null;
  function ensureCol() {
    if (!col) { col = document.createElement("div"); col.className = "msgcol"; thread.appendChild(col); }
    return col;
  }
  function scrollBottom() { thread.scrollTop = thread.scrollHeight; }
  let toastT = null;
  function toast(msg, ms = 3200) {
    const t = $("#toast");
    t.textContent = msg; t.hidden = false;
    clearTimeout(toastT); toastT = setTimeout(() => (t.hidden = true), ms);
  }
  async function fetchJSON(url, method = "GET", body) {
    const opt = { method, headers: {} };
    if (body && !(body instanceof FormData)) {
      opt.headers["Content-Type"] = "application/json";
      opt.body = JSON.stringify(body);
    } else if (body) {
      opt.body = body; // FormData — browser sets the multipart boundary
    }
    const r = await fetch(url, opt);
    if (!r.ok) { let t = ""; try { t = await r.text(); } catch (e) {} throw new Error((t && t.slice(0, 140)) || ("HTTP " + r.status)); }
    try { return await r.json(); } catch (e) { return null; }
  }
  const enc = (p) => encodeURIComponent(p);

  /* ---------- theme ---------- */
  function applyTheme(t) {
    document.documentElement.setAttribute("data-theme", t);
    try { localStorage.setItem("seal-theme", t); } catch (e) {}
    $("#theme-label").textContent = t === "dark" ? "Light" : "Dark";
    $("#theme-ico").textContent = t === "dark" ? "☀" : "☾";
  }
  let theme = "dark";
  try { theme = localStorage.getItem("seal-theme") || "dark"; } catch (e) {}
  applyTheme(theme);
  $("#theme-toggle").addEventListener("click", () => applyTheme(theme = theme === "dark" ? "light" : "dark"));

  /* ---------- state ---------- */
  const state = {
    pending: null,      // {sid, body, top, holder, task, model, arts, finished}
    busy: false,
    lastModel: null,    // {key, model_id, task_type}
    attachments: [],    // {name, path}
    history: [],        // earlier turns so plain chat has memory
  };
  const seen = new Set();          // SSE event seqs (dedupe replay)
  const EXAMPLES = [];             // cached starter suggestions

  /* ---------- drawer management ---------- */
  function openDrawer(id) {
    $$(".drawer").forEach((d) => d.classList.toggle("open", d.id === id));
    $("#backdrop").hidden = false;
    if (id === "kb-drawer") { refreshKb(); }
    if (id === "net-drawer") { refreshNet(); loadFeed(); startNetPoll(); }
  }
  function closeDrawers() {
    $$(".drawer").forEach((d) => d.classList.remove("open"));
    $("#backdrop").hidden = true;
    stopNetPoll();
    setNavActive("chat");
  }
  function setNavActive(which) {
    $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.act === which));
  }
  $("#backdrop").addEventListener("click", closeDrawers);
  $$("[data-close]").forEach((b) => b.addEventListener("click", closeDrawers));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawers(); });
  $("#nav-kb").addEventListener("click", () => { closeDrawers(); openDrawer("kb-drawer"); setNavActive("kb"); });
  $("#nav-net").addEventListener("click", () => { closeDrawers(); openDrawer("net-drawer"); setNavActive("net"); });
  $("#air-pill").addEventListener("click", () => openDrawer("net-drawer"));
  $("#nav-chat").addEventListener("click", () => { closeDrawers(); });

  /* ---------- model indicator ---------- */
  const modelPillLabel = $("#model-pill-label");
  const modelDot = $("#model-dot");
  const segs = { code: $("#seg-code"), general: $("#seg-general"), chat: $("#seg-general"), vision: $("#seg-general"), document: $("#seg-general") };
  function applySeg(key) {
    $$(".seg").forEach((s) => s.classList.remove("active"));
    if (key && segs[key]) segs[key].classList.add("active");
  }
  function applyModel(m) {
    if (!m) return;
    state.lastModel = m;
    modelPillLabel.textContent = m.model_id;
    $("#side-model").textContent = m.task_type + " · " + m.model_id;
    applySeg(m.key);
  }
  function setBusyUI(b) {
    state.busy = b;
    $("#send-btn").disabled = b || !$("#task-input").value.trim();
    $("#send-btn").hidden = b;
    $("#stop-btn").hidden = !b;
    $("#clip").style.opacity = b ? 0.4 : 1;
    modelDot.classList.toggle("on", b);
    const act = $("#model-bar .seg.active");
    $$("#model-bar .seg").forEach((s) => s.classList.toggle("busy", b && s === act));
    $("#mb-state").textContent = b ? "running…" : (state.lastModel ? "auto per task" : "auto per task");
    if (b) $("#head-context").textContent = "working locally…";
    else $("#head-context").textContent = state.pending ? "stopped" : "all local · nothing leaves this machine";
  }

  /* ---------- messages ---------- */
  function newMsg(kind) {
    const m = document.createElement("div");
    m.className = "msg " + kind;
    m.innerHTML = kind === "user"
      ? '<div class="who"><div class="ava">ME</div></div><div class="body"></div>'
      : '<div class="who"><div class="ava">◈</div></div><div class="body"></div>';
    return m;
  }
  function addUser(text) {
    ensureCol();
    const empty = col.querySelector(".empty");
    if (empty) empty.remove();
    const m = newMsg("user");
    m.querySelector(".body").textContent = text;
    col.appendChild(m);
    scrollBottom();
  }
  function addError(text) {
    ensureCol();
    const m = document.createElement("div");
    m.className = "msg asst";
    m.innerHTML = '<div class="who"><div class="ava">◈</div></div><div class="body"><div class="err">' + esc(text) + "</div></div>";
    col.appendChild(m);
    scrollBottom();
  }

  function ensureWorking(sid, taskText) {
    if (state.pending && state.pending.sid === sid) return state.pending;
    ensureCol();
    const m = newMsg("asst");
    const body = m.querySelector(".body");
    body.innerHTML =
      '<div class="top"><span class="m-tag">SEAL</span>' +
      '<span class="st"><b>·</b><b>·</b><b>·</b></span>' +
      '<span class="act" data-act>starting…</span></div>' +
      '<div class="holder" data-holder></div>';
    const p = {
      sid, body, holder: body.querySelector("[data-holder]"),
      act: body.querySelector("[data-act]"), top: body.querySelector(".top"),
      model: null, arts: new Map(), finished: false,
    };
    state.pending = p;
    col.appendChild(m);
    // model may already be known from a router.decision that beat run.queued
    if (state.lastModel && p.model === null && state.lastModel) attachModelToPending(p, state.lastModel);
    scrollBottom();
    return p;
  }
  function attachModelToPending(p, m) {
    p.model = m;
    applyModel(m);
    if (!p.tagEl) {
      p.tagEl = document.createElement("span");
      p.tagEl.className = "m-tag";
      p.tagEl.style.marginLeft = "auto";
      p.top.appendChild(p.tagEl);
    }
    p.tagEl.textContent = m.model_id;
  }
  function setAct(p, txt) { if (p && !p.finished && p.act) p.act.innerHTML = txt; }

  /* artifact chip under a finished message */
  function artCard(a) {
    const c = document.createElement("div");
    c.className = "art";
    const label = { docx: "W", xlsx: "X", csv: "CSV", pdf: "PDF", png: "IMG", jpg: "IMG", jpeg: "IMG", txt: "TXT", json: "{}", py: "PY", cpp: "C++", c: "C", h: "H", hpp: "H++", sh: "SH", js: "JS", ts: "TS", html: "HTML", css: "CSS", md: "MD" }[a.ext] || a.ext.slice(0, 3).toUpperCase();
    c.innerHTML = '<span class="ic">' + esc(label) + '</span>' +
      '<span class="nm">' + esc(a.name) + '</span>' +
      '<span class="sz">' + fmtSize(a.size) + "</span>";
    c.addEventListener("click", () => openPreview(a));
    return c;
  }
  function fmtSize(n) {
    if (!n && n !== 0) return "";
    if (n < 1024) return n + " B";
    if (n < 1048576) return (n / 1024).toFixed(1) + " KB";
    return (n / 1048576).toFixed(1) + " MB";
  }

  function completePending(p, res) {
    // put the final markdown + artifacts into the working message
    if (!p || p.finished) return;
    p.finished = true;
    const st = p.body.querySelector(".st");
    if (st) st.remove();
    p.act && p.act.remove();
    if (p.holder) p.holder.classList.add("hidden");
    // model known from the live stream, or recover it from the run result
    if (res && res.decision) {
      attachModelToPending(p, { key: res.decision.model, model_id: res.decision.model_id, task_type: res.decision.task_type });
    } else if (p.model) {
      attachModelToPending(p, p.model);
    }

    const wrap = document.createElement("div");
    if (res && res.status === "error") {
      const e = document.createElement("div"); e.className = "err"; e.textContent = res.error || "SEAL hit an error.";
      wrap.appendChild(e);
    } else {
      const text = (res && res.final_answer && res.final_answer.trim())
        ? res.final_answer : "(SEAL finished with no text — the files above are the deliverable.)";
      const mdEl = document.createElement("div"); mdEl.className = "md"; mdEl.innerHTML = md(text);
      wrap.appendChild(mdEl);
      const arts = (res && res.artifacts) || [];
      arts.forEach((a) => p.arts.set(a.path, a));
      if (p.arts.size) {
        const artsEl = document.createElement("div"); artsEl.className = "arts";
        p.arts.forEach((a) => artsEl.appendChild(artCard(a)));
        wrap.appendChild(artsEl);
      }
    }
    const meta = document.createElement("div");
    meta.className = "meta";
    const mid = (p.model && p.model.model_id) || (state.lastModel && state.lastModel.model_id) || "local model";
    meta.innerHTML = "<span>◈ " + esc(mid) + "</span>" +
      (res && res.seconds ? "<span>" + (res.seconds > 60 ? (res.seconds / 60).toFixed(1) + " min" : res.seconds + " s") + "</span>" : "") +
      (res && res.status && res.status !== "ok" ? "<span>" + esc(res.status) + "</span>" : "");
    wrap.appendChild(meta);
    p.holder.after(wrap);
    // keep recent exchanges so a normal chat has context
    if (res && res.final_answer && res.final_answer.trim()) {
      state.history.push({ role: "assistant", text: res.final_answer });
      state.history = state.history.slice(-16);
    }
    scrollBottom();
  }

  async function pollResult(sid, attempts = 30) {
    for (let i = 0; i < attempts; i++) {
      const r = await fetchJSON("/api/run/" + sid).catch(() => null);
      if (r && r.status && r.status !== "running" && r.status !== "unknown") return r;
      await new Promise((res) => setTimeout(res, 250));
    }
    return null;
  }

  /* ---------- run lifecycle ---------- */
  const input = $("#task-input");
  function emptyInput() { input.value = ""; input.style.height = "auto"; updateSend(); }

  async function send(text, files) {
    const res = await fetchJSON("/api/run", "POST", { task: text, files: files || [] })
      .catch((e) => ({ __err: e.message }));
    return res;
  }

  async function doSend(text) {
    text = (text || "").trim();
    if (!text || state.busy) return;
    const files = state.attachments.map((a) => a.path);
    // remember this turn (but don't echo it back as prior context of itself)
    state.history.push({ role: "user", text });
    const priorHistory = state.history.slice(0, -1).slice(-8);
    setBusyUI(true);
    addUser(text);
    clearAttachments();
    emptyInput();
    try {
      const res = await fetchJSON("/api/run", "POST", { task: text, files, history: priorHistory });
      if (!res || !res.sid) {
        state.history.pop(); // nothing answered this — forget it
        addError(res && res.__err ? "SEAL is busy — " + res.__err : "SEAL could not start the task.");
        setBusyUI(false);
        return;
      }
      const p = ensureWorking(res.sid, text);
      p.task = text;
    } catch (e) {
      state.history.pop();
      addError("Could not reach the local SEAL server: " + e.message);
      setBusyUI(false);
    }
  }

  function stopRun() {
    fetchJSON("/api/cancel", "POST", {}).catch(() => {});
    if (state.pending) setAct(state.pending, "stopping…");
  }

  /* ---------- SSE event bus ---------- */
  function connect() {
    const es = new EventSource("/api/stream");
    es.onmessage = (e) => {
      let ev;
      try { ev = JSON.parse(e.data); } catch (err) { return; }
      if (ev.seq != null) { if (seen.has(ev.seq)) return; seen.add(ev.seq); }
      handle(ev);
    };
    es.onerror = () => { /* EventSource auto-reconnects */ };
  }
  function handle(ev) {
    const evt = ev.evt;
    const p = state.pending;

    // network monitor (always on)
    if (evt === "netguard.event") appendEgress(ev);
    if (evt === "kb.rebuilt" || evt === "kb.added") updateKbCounts();

    // run-scoped events — only react when this client actually started a run
    if (evt === "run.queued" && state.busy && !state.pending) {
      const q = ensureWorking(ev.sid, ev.task || "");
      if (q) q.task = ev.task;
    }
    if (evt === "run.started") {
      const q = state.pending && state.pending.sid === ev.sid
        ? state.pending
        : (state.busy && !state.pending ? ensureWorking(ev.sid, "") : null);
      if (q && ev.model_id) {
        attachModelToPending(q, { key: ev.model, model_id: ev.model_id, task_type: ev.task_type });
      } else if (q && q.model === null && state.lastModel) {
        attachModelToPending(q, state.lastModel);
      }
    }
    if (evt === "router.decision" && state.pending) {
      attachModelToPending(state.pending, { key: ev.model, model_id: ev.model_id, task_type: ev.task_type });
    }
    if (p && ev.sid && ev.sid !== p.sid) return; // events from other runs

    switch (evt) {
      case "agent.ponder":
        setAct(p, "thinking · " + esc(ev.note || "")); break;
      case "tool.started":
        setAct(p, "using <span class='toolc'>" + esc(ev.name) + "</span>…"); break;
      case "agent.observation":
        setAct(p, "<span class='toolc'>" + esc(ev.tool) + "</span> → " + (ev.ok ? "done" : "problem")); break;
      case "agent.recover":
        setAct(p, "adjusting · " + esc(ev.note || ev.why || "")); break;
      case "compose.started":
        setAct(p, "drafting the deliverable…"); break;
      case "compose.done":
        setAct(p, "draft ready"); break;
      case "artifact.created":
        if (p) p.arts.set(ev.path, { path: ev.path, name: (ev.path || "").split("/").pop(), size: 0, ext: (ev.path || "").split(".").pop() });
        if (p && ev.kind) setAct(p, "saved " + esc((ev.path || "").split("/").pop())); break;
      case "run.done":
        if (p && ev.sid === p.sid) (async () => {
          const res = await pollResult(p.sid);
          if (state.pending === p && !p.finished) {
            completePending(p, res);
            state.pending = null;
            setBusyUI(false);
            input.focus();
          }
        })();
        break;
      case "run.error":
        if (p && ev.sid === p.sid) {
          completePending(p, { status: "error", error: ev.error || "SEAL hit an error." });
          state.pending = null; setBusyUI(false);
        }
        break;
      case "run.cancelled":
        if (p && ev.sid === p.sid) {
          completePending(p, { status: "error", error: "Stopped by the user." });
          state.pending = null; setBusyUI(false);
        }
        break;
    }
  }

  /* ---------- composer ---------- */
  function updateSend() {
    const t = input.value.trim();
    const b = $("#send-btn");
    if (!state.busy) b.disabled = !t;
  }
  function autoGrow() {
    input.style.height = "auto";
    input.style.height = Math.min(180, input.scrollHeight) + "px";
    updateSend();
  }
  input.addEventListener("input", autoGrow);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); doSend(input.value); }
  });
  $("#send-btn").addEventListener("click", () => doSend(input.value));
  $("#stop-btn").addEventListener("click", stopRun);

  /* attachments */
  function clearAttachments() {
    state.attachments = [];
    $("#attach-row").innerHTML = "";
  }
  function addAttachmentChip(a) {
    state.attachments.push(a);
    const chip = document.createElement("div");
    chip.className = "att";
    chip.innerHTML = "<span>" + esc(a.name) + "</span><button title='remove'>✕</button>";
    chip.querySelector("button").addEventListener("click", () => {
      state.attachments = state.attachments.filter((x) => x.path !== a.path);
      chip.remove();
    });
    $("#attach-row").appendChild(chip);
  }
  $("#clip").addEventListener("click", () => $("#file-input").click());
  $("#file-input").addEventListener("change", async () => {
    const fi = $("#file-input");
    const picked = Array.from(fi.files || []);
    fi.value = "";
    if (!picked.length) return;
    for (const f of picked) {
      const fd = new FormData();
      fd.append("file", f);
      try {
        const r = await fetch("/api/upload", { method: "POST", body: fd });
        if (!r.ok) { toast("Upload failed: " + f.name); continue; }
        const j = await r.json();
        addAttachmentChip({ name: f.name, path: j.path });
      } catch (e) { toast("Upload failed: " + f.name); }
    }
  });

  /* ---------- empty state + suggestions ---------- */
  const SUGGEST_IDS = ["apn", "code", "kbq"];
  function renderEmpty() {
    ensureCol();
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.innerHTML = '<div class="logo" style="margin:0 auto">◈</div>' +
      "<h1>How can SEAL help?</h1>" +
      '<div class="tag">Meridian PetroFab · Kosiya · everything runs on this machine</div>' +
      '<div class="sugg"></div>';
    const sugg = empty.querySelector(".sugg");
    const ex = EXAMPLES.filter((x) => SUGGEST_IDS.includes(x.id));
    if (!ex.length) {
      const btn = document.createElement("button");
      btn.textContent = "Ask about a company procedure";
      btn.addEventListener("click", () => doSend("When may a vendor's welded spool be accepted where MPL specified seamless? Cite the SOP."));
      sugg.appendChild(btn);
    } else {
      ex.forEach((x) => {
        const b = document.createElement("button");
        b.textContent = x.title;
        b.title = x.task;
        b.addEventListener("click", () => {
          state.attachments = [];
          $("#attach-row").innerHTML = "";
          (x.files || []).forEach((f) => addAttachmentChip({ name: f.split("/").pop(), path: f }));
          doSend(x.task);
        });
        sugg.appendChild(b);
      });
    }
    col.appendChild(empty);
    scrollBottom();
  }
  function clearThread() {
    col = null;
    thread.innerHTML = "";
    state.attachments = [];
    $("#attach-row").innerHTML = "";
    renderEmpty();
  }
  function reset() {
    if (state.pending) return toast("Wait for the current run to finish, or stop it.");
    state.lastModel = null;
    state.history = [];
    modelPillLabel.textContent = "model auto";
    $("#side-model").textContent = "no model";
    applySeg(null);
    $("#mb-state").textContent = "auto per task";
    clearThread();
    setNavActive("chat");
  }
  $("#btn-new").addEventListener("click", reset);

  /* ---------- knowledge drawer ---------- */
  const kbDocs = $("#kb-docs");
  const kbDocCount = $("#kb-doc-count");
  const kbCounts = $("#kb-counts");
  async function refreshKb() {
    const r = await fetchJSON("/api/kb/docs").catch(() => null);
    updateKbCounts();
    if (!r || !r.docs) return;
    kbDocCount.textContent = "· " + r.docs.length;
    kbDocs.innerHTML = "";
    r.docs.forEach((d) => {
      const row = document.createElement("div");
      row.className = "kb-doc";
      row.innerHTML = '<span class="dd">' + esc(d) + "</span><span class='ni'>›</span>";
      row.addEventListener("click", async () => {
        kbDocs.querySelectorAll(".kb-doc").forEach((x) => x.classList.remove("active"));
        row.classList.add("active");
        const prev = $("#kb-doc-prev") || (() => { const p = document.createElement("div"); p.id = "kb-doc-prev"; p.className = "kb-doc-prev"; kbDocs.after(p); return p; })();
        prev.textContent = "loading…";
        const doc = await fetchJSON("/api/kb/doc?name=" + enc(d)).catch(() => null);
        prev.textContent = doc && doc.text ? doc.text : "(could not read this document)";
        prev.scrollIntoView({ block: "nearest" });
      });
      kbDocs.appendChild(row);
    });
  }
  async function updateKbCounts() {
    const r = await fetchJSON("/api/kb/docs").catch(() => null);
    if (r) kbCounts.textContent = (r.built ? "Indexed · " : "indexing… · ") + r.docs.length + " documents · " + r.chunks + " chunks · all local embeddings";
  }
  $("#kb-query").addEventListener("keydown", (e) => { if (e.key === "Enter") runKbSearch(); });
  $("#kb-search-btn").addEventListener("click", runKbSearch);
  async function runKbSearch() {
    const q = $("#kb-query").value.trim();
    const box = $("#kb-results");
    if (!q) { box.innerHTML = ""; return; }
    box.innerHTML = '<div class="nores">searching the local index…</div>';
    const r = await fetchJSON("/api/kb/search?q=" + enc(q) + "&k=4").catch(() => null);
    if (!r || !r.hits || !r.hits.length) { box.innerHTML = '<div class="nores">No passages found.</div>'; return; }
    box.innerHTML = "";
    r.hits.forEach((h) => {
      const hit = document.createElement("div");
      hit.className = "hit";
      hit.innerHTML = '<div class="h-src">' + esc(h.doc) + ' <span class="h-sc">' + h.score + "</span></div>" +
        '<div class="h-tx">' + esc(h.text.slice(0, 260)) + (h.text.length > 260 ? "…" : "") + "</div>";
      box.appendChild(hit);
    });
  }
  $("#kb-add-btn").addEventListener("click", () => $("#kb-add-input").click());
  $("#kb-rebuild-btn").addEventListener("click", async () => {
    const st = $("#kb-add-status");
    st.textContent = "Re-indexing with the local embedding model…";
    try {
      const r = await fetchJSON("/api/kb/rebuild", "POST", {});
      st.textContent = "Index rebuilt · " + (r.chunks || 0) + " chunks.";
      toast("Knowledge base re-indexed");
    } catch (e) { st.textContent = "Rebuild failed: " + e.message; }
    refreshKb();
  });
  $("#kb-add-input").addEventListener("change", async () => {
    const fi = $("#kb-add-input");
    const picked = Array.from(fi.files || []);
    fi.value = "";
    if (!picked.length) return;
    const fd = new FormData();
    picked.forEach((f) => fd.append("files", f));
    const st = $("#kb-add-status");
    st.textContent = "Adding " + picked.length + " file(s) and re-embedding the index… (a moment)";
    try {
      const r = await fetchJSON("/api/kb/add", "POST", fd);
      st.textContent = "Added " + (r.added || []).length + " file(s) · index now has " + (r.chunks || 0) + " chunks.";
      toast("Knowledge files added and indexed");
    } catch (e) {
      st.textContent = "Add failed: " + e.message;
    }
    refreshKb();
  });

  /* ---------- air-gap drawer ---------- */
  let netTimer = null;
  function startNetPoll() { stopNetPoll(); netTimer = setInterval(refreshNet, 5000); }
  function stopNetPoll() { if (netTimer) { clearInterval(netTimer); netTimer = null; } }
  async function refreshNet() {
    const r = await fetchJSON("/api/net/snapshot").catch(() => null);
    if (!r) return;
    const foreign = r.foreign || 0;
    $("#net-foreign").textContent = foreign;
    $("#net-total").textContent = r.total || 0;
    $("#net-verdict").textContent = foreign === 0 ? "SEAL is air-gapped · every connection is loopback" : "⚠ " + foreign + " foreign connection(s)!";
    $("#net-verdict").style.color = foreign === 0 ? "" : "#e06c6c";
    $("#side-foreign").textContent = foreign;
    $("#air-pill-label").innerHTML = "foreign&nbsp;" + foreign;
    $("#net-updated").textContent = "updated " + new Date().toLocaleTimeString();
    const box = $("#net-conns");
    box.innerHTML = "";
    (r.connections || []).forEach((c) => {
      const row = document.createElement("div");
      row.className = "conn";
      row.innerHTML = '<span class="' + (c.loopback ? "lo" : "fo") + '">' + (c.loopback ? "↺ loopback" : "↗ FOREIGN") + "</span>" +
        "<span>" + esc(c.cmd) + " " + c.pid + "</span>" +
        '<span class="rem">' + esc(c.remote || "") + (c.state ? " " + esc(c.state) : "") + "</span>";
      box.appendChild(row);
    });
    if (!r.connections || !r.connections.length) box.innerHTML = '<div class="nores">No live TCP connections in the SEAL tree.</div>';
  }
  $("#net-test-btn").addEventListener("click", async () => {
    const btn = $("#net-test-btn");
    btn.disabled = true; btn.textContent = "Testing…";
    const box = $("#net-test-results");
    box.innerHTML = '<div class="nores">Attempting external targets through the guarded path…</div>';
    try {
      const r = await fetchJSON("/api/net/test", "POST", {});
      box.innerHTML = "";
      (r.tests || []).forEach((t) => {
        const row = document.createElement("div");
        row.className = "tres";
        row.innerHTML = '<span class="' + (t.ok ? "ok" : "no") + '">' + (t.ok ? "✓ refused" : "✗ allowed") + "</span>" +
          "<span>" + esc(t.target) + "</span>" +
          '<span class="why">' + esc(t.why || "") + "</span>";
        box.appendChild(row);
      });
      toast(r.airgapped ? "Air-gap self-test passed — nothing left this machine." : "SELF-TEST FAILED — investigate immediately.");
    } catch (e) { box.innerHTML = '<div class="nores">Self-test error: ' + esc(e.message) + "</div>"; }
    btn.disabled = false; btn.textContent = "Run air-gap self-test ⇄";
    refreshNet();
  });
  const netFeed = $("#net-feed");
  async function loadFeed() {
    const r = await fetchJSON("/api/net/events").catch(() => null);
    const items = r || [];
    if (!items.length) { netFeed.innerHTML = '<div class="muted">No outbound attempts recorded. The guard has never had to block anything.</div>'; return; }
    netFeed.innerHTML = "";
    items.forEach((e) => netFeed.appendChild(egressRow(e)));
  }
  function egressRow(e) {
    const row = document.createElement("div");
    const blocked = e.kind === "blocked";
    row.className = "egress " + (blocked ? "blocked" : "local");
    row.innerHTML = '<span class="dot"></span><span>' + (blocked ? "blocked" : "local ok") + " · " + esc(e.source || "backend") + "</span>" +
      '<span class="tgt">' + esc(e.target || "") + "</span>";
    if (e.t) { const time = document.createElement("span"); time.className = "muted small"; time.textContent = e.t; row.appendChild(time); }
    return row;
  }
  function appendEgress(ev) {
    if (!$("#net-drawer").classList.contains("open")) return;
    if (netFeed.querySelector(".muted")) netFeed.innerHTML = "";
    netFeed.prepend(egressRow(ev));
    while (netFeed.children.length > 60) netFeed.lastChild.remove();
  }

  /* ---------- artifact preview ---------- */
  async function openPreview(a) {
    openDrawer("prev-drawer");
    $("#prev-title").textContent = a.name;
    const body = $("#prev-body");
    body.innerHTML = '<div class="nores">loading…</div>';
    const open = $("#prev-open");
    open.hidden = false;
    open.href = "/api/artifact/file?path=" + enc(a.path);
    const r = await fetchJSON("/api/artifact/preview?path=" + enc(a.path)).catch(() => null);
    if (!r) { body.innerHTML = '<div class="nores">Cannot preview this file.</div>'; return; }
    if (r.kind === "image") {
      body.innerHTML = '<img src="/api/artifact/file?path=' + enc(a.path) + '" alt="preview"/>';
    } else if (r.kind === "pdf") {
      const ifr = document.createElement("iframe");
      ifr.src = "/api/artifact/file?path=" + enc(a.path);
      ifr.style.width = "100%";
      ifr.style.height = "70vh";
      ifr.style.border = "none";
      ifr.style.borderRadius = "10px";
      body.innerHTML = "";
      body.appendChild(ifr);
    } else {
      const pre = document.createElement("pre");
      pre.textContent = r.text || "(empty preview)";
      body.innerHTML = "";
      body.appendChild(pre);
    }
  }

  /* ---------- boot ---------- */
  function boot() {
    renderEmpty();
    setBusyUI(false);
    refreshNet();                       // seed the air-gap pill
    connect();
    fetchJSON("/api/examples").then((r) => {
      if (r && Array.isArray(r.examples)) {
        EXAMPLES.push(...r.examples);
        // refresh empty-state suggestion chips (only if the thread is still empty)
        const hasMsg = thread.querySelector(".msg");
        if (!hasMsg) { col = null; thread.innerHTML = ""; renderEmpty(); }
      }
    }).catch(() => {});
    updateKbCounts();
  }
  boot();
})();
