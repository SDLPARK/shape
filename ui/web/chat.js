(function () {
  "use strict";
  // The SHAPE helper: a chat at the top right. Questions about where the work stands are answered from the page itself; free
  // questions, help with the request and the reason of a failure go to a model (flow/chat.py). What needs the person (a step
  // waits, fails or stalls, memory runs low, autopilot stops) comes as an alert. Each alert is its own short conversation; what is
  // said in one is passed on to the others, and a related alert shows it, so every conversation knows what was decided elsewhere.
  const U = window.SHAPE_UI, KEY = "shape.chat", SEEN = "shape.chat.seen", MADE = "shape.chat.made", GREET = "shape.chat.greet", NEXT = "shape.chat.next", NEWS = "shape.chat.news.", MAIN = "main";
  const FIELD = { workflow: "Workflow", parts: "Parts", space: "Space", budget: "Budget", power: "Power", safety: "Environment and safety", optional: "Optional" };
  const FILM = "/media/shape.mp4", FILM_WEB = "https://shape-docs.shape-docs.workers.dev/media/shape.mp4";
  const W = window.SHAPE_CHAT_WORDS;
  const ST = ["concept", "cad", "sim", "system"];
  const LINE = /(?:^|\n)[ \t]*Files:[ \t]*([^\n]*)\s*$/;
  const LABELS = { proceed: ["Accept"], reply: ["Send"], review: ["Accept as it is", "Ask for the change", "Send"], resume: ["Resume"], again: ["Try again"], takeback: ["Take back"],
    keep: ["Keep the CAD"], revise: ["Revise"], answers: ["Submit", "Review"], checks: ["Send", "Look"], isaac: ["Yes, test", "Test in Isaac Sim"] };
  const KEPT = ["who", "text", "items", "note", "detail", "warn", "cost", "acts", "slot", "alert", "sent", "pics"];
  const GUESS = (navigator.language || "").slice(0, 2) === "ko" ? "ko" : "en";
  let cfg = read(), models = null, panel = null, gear = null, clip = null, tabs = null, list = null, boxes = null, box = null, btn = null, bang = null, toast = null;
  let mode = "ask", asking = false, view = "talk", setupOn = false, toastTimer = 0, fresh = 0;
  let talk = { id: MAIN, msgs: [] }, news = { name: null, threads: [], notes: [], said: {} };
  let was = {}, low = 0, estimate = null, estimateAt = 0, shelf = null;
  let gets = { name: "", sig: "", at: 0, parts: [], rows: [], tries: {}, asked: {} }, getting = null, sending = false;
  let tray = null, shots = [];  // the pictures that wait to go with the next message
  const SHOT = "/api/chat/picture", SHOTS = 4, SHOT_MAX = 10 * 1024 * 1024, isShot = (f) => /^image\/(png|jpeg|gif|webp)$/.test(f.type);
  const enc = encodeURIComponent;

  function read() { try { return JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { return {}; } }
  // What the person chose is kept once for this computer (GET and PUT /api/bot), so a viewer at another address does not ask again.
  const SHARED = ["lang", "used", "model", "effort", "notify", "icon"];
  let shared = {}, known = null, noIcon = false;
  function keep() {
    localStorage.setItem(KEY, JSON.stringify(cfg));
    const change = {};
    SHARED.forEach((k) => { if (cfg[k] != null && cfg[k] !== shared[k]) change[k] = cfg[k]; });
    if (Object.keys(change).length) A().api("PUT", "/api/bot", change).then((r) => { shared = r; }).catch(() => {});
  }
  function settle() {
    return A().api("GET", "/api/bot").then((r) => {
      const lang = cfg.lang;
      noIcon = !!r.no_icon;
      shared = r;
      SHARED.forEach((k) => { if (r[k] != null) cfg[k] = r[k]; });
      keep();
      if (cfg.lang !== lang) relabel();
    }).catch(() => {});
  }
  function w(k, v) {
    const s = (W[cfg.lang || GUESS] || W.en)[k] || W.en[k] || k;
    const say = (n) => { const t = v[n] != null ? String(v[n]) : ""; return n === "why" ? t.charAt(0).toUpperCase() + t.slice(1) : t; };
    return v ? s.replace(/\{(\w+)\}/g, (m, n) => say(n)) : s;
  }
  const A = () => U.app, S = () => U.app.S, h = (...a) => U.app.h(...a);
  const plain = (t) => String(t || "").replace(/\s*\((?:concept|cad|sim|system|isaac)[^)]*\)/g, "").replace(/`/g, "").trim();
  // The time of a day as it is said, with the date when it is not today.
  const saidAt = (epoch) => {
    const d = new Date(epoch * 1000), ko = cfg.lang === "ko", today = d.toDateString() === new Date().toDateString(), hour = d.getHours() % 12 || 12, min = d.getMinutes();
    return ko ? (today ? "" : (d.getMonth() + 1) + "월 " + d.getDate() + "일 ") + (d.getHours() < 12 ? "오전 " : "오후 ") + hour + "시" + (min ? " " + min + "분" : "")
      : (today ? "" : d.toLocaleDateString("en-US", { month: "long", day: "numeric" }) + ", ") + d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  };
  const brain = () => ({ model: cfg.model, effort: cfg.effort });
  const nameOf = (id) => { const m = (models && models.models || []).filter((r) => r.id === id)[0]; return m ? m.name : id || ""; };
  const stageWord = (k) => w("st_" + k) || k;
  const hm = (s) => { s = Math.max(0, Math.round(s || 0)); return s >= 3600 ? w("hours", { h: Math.floor(s / 3600), m: Math.round(s % 3600 / 60) }) : w("minutes", { m: Math.max(1, Math.round(s / 60)) }); };
  const usd = (v) => "$" + (v >= 10 ? Math.round(v) : (Math.round(v * 100) / 100).toFixed(2));
  const clock = (ms) => { const d = new Date(ms || 0), now = new Date(); return d.toDateString() === now.toDateString() ? d.toTimeString().slice(0, 5) : (d.getMonth() + 1) + "/" + d.getDate(); };

  const CUBIE = '<svg viewBox="0 0 128 128" aria-hidden="true"><g stroke-linejoin="round" stroke-width="7">'
    + '<path d="M64 20 L102 39 L64 58 L26 39 Z" fill="#4C8DFF" stroke="#4C8DFF"/><path d="M26 39 L64 58 L64 106 L26 87 Z" fill="#2563EB" stroke="#2563EB"/>'
    + '<path d="M64 58 L102 39 L102 87 L64 106 Z" fill="#1E3A8A" stroke="#1E3A8A"/></g>'
    + '<path d="M64 58 L64 106" stroke="#fff" stroke-width="2.5" opacity=".9"/><path d="M26 39 L64 58 L102 39" stroke="#fff" stroke-width="2.5" fill="none" stroke-linejoin="round" opacity=".9"/>'
    + '<g transform="matrix(1,0.5,0,1,0,0)"><ellipse cx="38" cy="50" rx="3.6" ry="5" fill="#fff"/><ellipse cx="52" cy="50" rx="3.6" ry="5" fill="#fff"/>'
    + '<path d="M40.5 60 Q45 64.5 49.5 60" stroke="#fff" stroke-width="2.8" fill="none" stroke-linecap="round"/>'
    + '<ellipse cx="33" cy="58" rx="3.2" ry="2" fill="#FF8FA8" opacity=".8"/><ellipse cx="57" cy="58" rx="3.2" ry="2" fill="#FF8FA8" opacity=".8"/></g>'
    + '<path d="M108 14 l2.2 5.8 5.8 2.2 -5.8 2.2 -2.2 5.8 -2.2 -5.8 -5.8 -2.2 5.8 -2.2 z" fill="#FFC53D"/></svg>';
  function cubie(cls) { const s = document.createElement("span"); s.className = "cubie " + (cls || ""); s.innerHTML = CUBIE; return s; }

  // ---- the page ----
  function build() {
    btn = h("button", { id: "chat-btn", type: "button", title: w("open"), "aria-label": w("open"),
      onclick: () => toggle(panel.hidden) });
    btn.appendChild(cubie());
    bang = h("span", { class: "chat-alert", hidden: true, text: "!", "aria-hidden": "true" });
    btn.appendChild(bang);
    tabs = h("nav", { class: "chat-tabs", hidden: true });
    list = h("div", { class: "chat-list", role: "log", "aria-live": "polite" });
    boxes = h("div", { class: "chat-boxes" });
    box = h("textarea", { rows: 1, placeholder: w("placeholder"), "aria-label": w("placeholder") });
    box.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
    box.addEventListener("input", () => { box.style.height = "auto"; box.style.height = Math.min(box.scrollHeight + 2, 120) + "px"; });
    gear = h("button", { class: "ghost", title: w("settings"), "aria-label": w("settings"), text: "⚙", onclick: () => (setupOn ? show(view) : settings()) });
    const stepPick = h("input", { type: "file", multiple: true, hidden: true, onchange: () => { steps(stepPick.files); stepPick.value = ""; } });
    clip = h("button", { type: "button", class: "ghost clip", title: w("attach"), "aria-label": w("attach"), text: "+", onclick: () => stepPick.click() });
    tray = h("div", { class: "chat-tray", hidden: true });
    panel = h("section", { id: "chat", hidden: true, "aria-label": w("name") },
      h("header", {}, cubie("small"), h("b", { class: "grow", text: w("name") }), gear,
        h("button", { class: "ghost", "aria-label": w("close"), text: "×", onclick: () => toggle(false) })),
      tabs, list, boxes, tray,
      h("footer", {}, clip, stepPick, box, h("button", { class: "primary", text: w("send"), onclick: send })),
      grip("w"), grip("s"), grip("sw"));
    size();
    // A picture on the clipboard (a screenshot) goes with the next message. Copied text that comes with a picture of itself stays text.
    document.addEventListener("paste", (e) => {
      const data = e.clipboardData, to = e.target, typing = to && to.closest && to.closest("input, textarea, [contenteditable]");
      const got = data ? [].slice.call(data.files || []).filter(isShot) : [];
      if (!got.length || panel.hidden || setupOn || (typing && !panel.contains(to)) || (data.getData("text/plain") || "").trim()) return;
      e.preventDefault();
      addShots(got);
    });
    panel.addEventListener("dragover", (e) => { if ([].indexOf.call(e.dataTransfer.types || [], "Files") >= 0) { e.preventDefault(); panel.classList.add("over"); } });
    panel.addEventListener("dragleave", (e) => { if (!panel.contains(e.relatedTarget)) panel.classList.remove("over"); });
    panel.addEventListener("drop", (e) => { e.preventDefault(); panel.classList.remove("over"); if (!setupOn) steps(e.dataTransfer.files); });
    toast = h("div", { id: "chat-toast", hidden: true, role: "status" });
    document.body.appendChild(panel);
    document.body.appendChild(toast);
    document.getElementById("top").appendChild(btn);
    drawBang();
    if (!localStorage.getItem(SEEN)) flash();
  }
  function relabel() {
    btn.title = btn.ariaLabel = w("open");
    gear.title = gear.ariaLabel = w("settings");
    clip.title = clip.ariaLabel = w("attach");
    panel.querySelectorAll(".chat-grip").forEach((g) => { g.title = w("resize"); });
    drawTray();
    box.placeholder = here() === MAIN ? w("placeholder") : w("threadHint");
    panel.querySelector("header b").textContent = w("name");
    panel.querySelector("footer .primary").textContent = w("send");
  }
  // The person drags the left edge, the bottom edge or the corner between them; the size stays for the next visit.
  function size() {
    ["w", "h"].forEach((k) => (cfg[k] ? panel.style.setProperty("--chat-" + k, cfg[k] + "px") : panel.style.removeProperty("--chat-" + k)));
  }
  function grip(side) {
    const g = h("span", { class: "chat-grip " + side, title: w("resize") });
    g.addEventListener("pointerdown", (e) => {
      const r = panel.getBoundingClientRect(), x = e.clientX, y = e.clientY;
      const move = (v) => {
        if (side !== "s") cfg.w = Math.round(Math.max(320, Math.min(window.innerWidth - 32, r.width + x - v.clientX)));
        if (side !== "w") cfg.h = Math.round(Math.max(380, Math.min(window.innerHeight - 70, r.height + v.clientY - y)));
        size();
      };
      const end = () => { g.removeEventListener("pointermove", move); panel.classList.remove("sizing"); keep(); scroll(); };
      e.preventDefault();
      g.setPointerCapture(e.pointerId);
      panel.classList.add("sizing");
      g.addEventListener("pointermove", move);
      g.addEventListener("pointerup", end, { once: true });
      g.addEventListener("pointercancel", end, { once: true });
    });
    g.addEventListener("dblclick", () => { delete cfg.w; delete cfg.h; size(); keep(); });
    return g;
  }
  function shot(name) {
    const a = h("a", { href: SHOT + "/" + name, target: "_blank", rel: "noopener" }, h("img", { src: SHOT + "/" + name, alt: w("picture"), loading: "lazy" }));
    a.firstChild.addEventListener("error", () => a.replaceWith(h("small", { class: "sub", text: w("pictureGone") })));
    return a;
  }
  function drawTray() {
    tray.replaceChildren(...shots.map((it) => h("span", { class: "shot" + (it.name ? "" : " busy") }, h("img", { src: it.url, alt: w("picture") }),
      h("button", { type: "button", title: w("pictureRemove"), "aria-label": w("pictureRemove"), text: "×", onclick: () => dropShot(it) }))));
    tray.hidden = !shots.length;
  }
  function dropShot(it) {
    shots = shots.filter((x) => x !== it);
    URL.revokeObjectURL(it.url);
    drawTray();
  }
  async function addShots(files) {
    for (const f of files) {
      if (shots.length >= SHOTS) { say(w("pictureMany", { n: SHOTS }), { warn: true, temp: true }); break; }
      if (f.size > SHOT_MAX) { say(w("pictureBig"), { warn: true, temp: true }); continue; }
      const it = { name: null, url: URL.createObjectURL(f) };
      shots.push(it);
      drawTray();
      try {
        it.name = (await A().api("POST", SHOT, f)).picture;
        drawTray();
      } catch (e) {
        dropShot(it);
        say(w("error", { why: e.message }), { warn: true, temp: true });
      }
    }
    box.focus();
  }
  function toggle(on, to) {
    panel.hidden = !on;
    hideToast();
    if (!on) return redraw();
    localStorage.setItem(SEEN, "1");
    drawBang();
    if (!cfg.lang || !cfg.model) return first();
    if (cfg.notify && window.Notification && Notification.permission === "default") Notification.requestPermission().catch(() => {});  // each address asks for its own
    const greeted = greet();
    if (!talk.msgs.length) hello();
    if (!greeted) askIcon();
    const lit = news.threads.filter((t) => t.unread);
    show(greeted ? "talk" : to || (lit.length === 1 ? lit[0].id : lit.length ? "news" : view));
    box.focus();
  }
  function scroll() { list.scrollTop = list.scrollHeight; }

  // ---- the views: the main chat, the list of alerts, one alert ----
  const byId = (id) => id === MAIN ? talk : news.threads.filter((t) => t.id === id)[0] || null;
  const here = () => view === "talk" || view === "news" ? MAIN : view;
  const showing = (id) => !panel.hidden && !setupOn && (id === MAIN ? view === "talk" : view === id);
  const unread = () => news.threads.filter((t) => t.unread).length;
  function show(v) {
    if (v !== "talk" && v !== "news" && !byId(v)) v = "talk";
    view = v;
    setupOn = false;
    panel.classList.remove("setup");
    gear.hidden = false;
    tabs.hidden = false;
    list.textContent = "";
    if (v === "news") drawNews();
    else {
      const t = byId(here());
      if (t !== talk && t.unread && !panel.hidden) { t.unread = false; save(); }
      t.msgs.forEach((m) => list.appendChild(node(m, t.id)));
    }
    boxes.hidden = v !== "talk";
    if (v === "talk") drawBoxes();
    box.placeholder = here() === MAIN ? w("placeholder") : w("threadHint");
    drawTabs();
    drawBang();
    scroll();
  }
  function drawTabs() {
    tabs.textContent = "";
    const n = unread();
    if (here() === MAIN) {
      tabs.appendChild(h("div", { class: "seg" },
        h("button", { type: "button", class: view === "talk" ? "on" : "", text: w("tabTalk"), onclick: () => show("talk") }),
        h("button", { type: "button", class: view === "news" ? "on" : "", onclick: () => show("news") }, w("tabNews") + (n ? " " + n : ""), n ? mark() : null)));
    } else {
      const t = byId(view);
      tabs.appendChild(h("button", { type: "button", class: "ghost", onclick: () => show("news") }, "← " + w("back") + (n ? " " + n : ""), n ? mark() : null));
      tabs.appendChild(h("b", { class: "ell", text: t ? t.title : "" }));
    }
  }
  // The "!" beside the helper: it blinks about ten times when an alert comes, then stays until every alert has been opened.
  // Before the helper has ever been opened it blinks on, and a viewer with no project open stays blank.
  // The first project made here brings it back the same way, and a file only the person can get turns it red until they decide.
  const due = () => { const v = localStorage.getItem(NEXT) || ""; return v.indexOf("due:") === 0 ? v.slice(4) : null; };
  function drawBang() {
    const unmet = !localStorage.getItem(SEEN) || !!localStorage.getItem(GREET) || due() !== null, red = news.threads.some((t) => t.kind === "get" && !t.done) || (gets.name === (S() || {}).name && getHeld().length > 0);
    bang.hidden = !(unread() || unmet || red);
    bang.classList.toggle("first", unmet);
    bang.classList.toggle("red", red);
  }
  const redraw = () => { const a = A(); if (!a.S.P && a.S.view !== "library") a.mount(); };
  function flash() {
    fresh = Date.now();
    bang.classList.remove("new");
    void bang.offsetWidth;
    bang.classList.add("new");
  }
  const mark = () => h("span", { class: "chat-alert inline" + (Date.now() - fresh < 6000 ? " new" : ""), style: "animation-delay:-" + (Date.now() - fresh) + "ms", text: "!", "aria-hidden": "true" });
  function drawNews() {
    if (!news.threads.length) return list.appendChild(h("p", { class: "sub news-none", text: w("newsNone") }));
    if (unread()) list.appendChild(h("div", { class: "news-top" }, h("button", { type: "button", class: "ghost", text: w("readAll"),
      onclick: () => { news.threads.forEach((t) => { t.unread = false; }); save(); show("news"); } })));
    news.threads.forEach((t) => list.appendChild(h("button", { type: "button", class: "news" + (t.unread ? " unread" : "") + (t.done ? " done" : "") + (t.warn ? " warn" : ""),
      onclick: () => show(t.id) }, t.unread ? mark() : h("span", { class: "dot" }),
      h("span", { class: "news-text" }, h("b", {}, t.title, t.by ? h("i", { class: "by", text: w("autoTitle") }) : null), h("small", { text: t.by ? t.sub : t.done ? w("resolved") : t.sub || "" })),
      h("small", { class: "sub", text: clock(t.time) }))));
  }

  // ---- messages ----
  // A message is short: one line, at most a few numbered points, buttons. What is longer stays behind "Explain more".
  const MOST = 3;
  function lines(text) {
    const out = [];
    let ol = null;
    String(text || "").replace(/([.!?。:])[ \t]+(?=\d{1,2}[.)][ \t])/g, "$1\n").split(/\n+/).map((l) => l.trim()).filter(Boolean).forEach((l) => {
      const n = /^\d+[.)]\s+(.*)$/.exec(l);
      if (n) { if (!ol) out.push(ol = h("ol", { class: "pts" })); ol.appendChild(h("li", { text: n[1] })); } else { ol = null; out.push(h("p", { text: l })); }
    });
    return out;
  }
  function short(t, n) {
    t = String(t || "").replace(/\s+/g, " ").trim();
    const one = (/^(.{12,}?[.!?。])(\s|$)/.exec(t) || [null, t])[1];
    return one.length > (n || 90) ? one.slice(0, (n || 90) - 1).replace(/[\s,;:]+\S*$/, "") + "…" : one;
  }
  // more.thread names the conversation (the open one when left out); more.slot keeps one place in it, a newer message takes it.
  function say(text, more) {
    const m = Object.assign({ who: "bot", text: text }, more || {}), t = byId(m.thread || here()) || talk;
    delete m.thread;
    const old = m.slot ? t.msgs.filter((x) => x.slot === m.slot)[0] : null;
    if (old) unsay(old, t);
    t.msgs.push(m);
    node(m, t.id);
    if (showing(t.id)) { list.appendChild(m.node); scroll(); }
    if (t !== talk && !m.temp) save();
    return m;
  }
  function unsay(m, t) {
    t = t || talk;
    if (m.node) m.node.remove();
    t.msgs = t.msgs.filter((x) => x !== m);
  }
  function node(m, tid) {
    if (m.node) return m.node;
    const n = h("div", { class: "msg " + m.who + (m.warn ? " warn" : "") });
    if (m.who === "bot") n.appendChild(cubie("tiny"));
    const body = h("div", { class: "bubble" });
    if (m.who === "bot") lines(m.text).forEach((x) => body.appendChild(x));
    else {
      if (m.pics && m.pics.length) body.appendChild(h("div", { class: "pics" }, m.pics.map(shot)));
      if (m.text) body.appendChild(h("p", { text: m.text }));
    }
    if (m.items && m.items.length) body.appendChild(h("ol", { class: "pts" }, m.items.slice(0, MOST).map((r) => h("li", {}, r))));
    if (m.items && m.items.length > MOST) body.appendChild(h("small", { class: "sub", text: w("andMore", { n: m.items.length - MOST }) }));
    if (m.note) body.appendChild(h("small", { class: "sub", text: m.note }));
    if (m.sent) body.appendChild(h("details", { class: "sent" }, h("summary", { text: w("sent") }), h("p", { text: m.sent })));
    if (m.rows) body.appendChild(h("ul", {}, m.rows.map((r) => h("li", {}, r))));
    const acts = (m.actions || []).concat((m.acts || []).map((a) => act(a, tid))).filter(Boolean)
      .concat(m.detail ? [{ label: w("more"), once: true, fn: () => explain(m.detail, tid) }] : []);
    if (acts.length) body.appendChild(h("div", { class: "acts" }, acts.map((a) =>
      h("button", { class: (a.primary ? "primary" : "") + (a.idle ? " idle" : ""), disabled: !!a.idle && A().working(), title: a.idle ? w("idleOnly") : "", text: a.label, onclick: (e) => { if (a.once) e.target.disabled = true; a.fn(); } }))));
    if (m.cost) body.appendChild(h("small", { class: "sub", text: w("cost", { usd: usd(m.cost) }) }));
    n.appendChild(body);
    return (m.node = n);
  }
  // Buttons of an alert are kept as words, so they come back after the page is opened again.
  function act(a, tid) {
    if (a.do === "show") { const t = A().todos().filter((x) => todoKey(x) === a.todo)[0]; return t ? { label: w("showMe"), primary: !limitActs(t).length, fn: () => point(t) } : null; }
    if (a.do === "later" || a.do === "swap") return limitAct(a, tid);
    if (a.do === "go") return { label: w("showMe"), fn: () => point({ stage: a.stage, module: a.module }) };
    if (a.do === "failed") return { label: w("q_failed"), fn: () => { you(w("q_failed"), tid); helper(w("q_failed"), "failed", tid); } };
    if (a.do === "open") return byId(a.id) ? { label: w("openNews"), fn: () => show(a.id) } : null;
    if (a.do === "update") return { label: w("q_update"), fn: () => { show("talk"); you(w("q_update")); ask.update(); } };
    if (a.do === "monitor") return { label: w("openMonitor"), primary: true, fn: () => A().showMonitor(true) };
    if (a.do === "gets") return { label: w("getOpen"), primary: true, fn: () => getDialog() };
    if (a.do === "getgo" || a.do === "similar") return { label: w(getOpen().some((r) => r.file) ? "getGo" : "getSkip"), fn: () => getDecide() };
    return null;
  }
  function you(text, tid, pics) { return say(text, { who: "person", thread: tid, pics: pics && pics.length ? pics : undefined }); }
  const more = () => [{ label: w("tourOpen"), fn: () => tour() }, { label: w("q_library"), fn: () => A().go("library", null) }];
  function hello(ready) {
    say(w(ready ? "ready" : "hello") + "\n\n" + w("intro4"), { thread: MAIN, actions: more() });
  }

  // ---- the tutorial: a large window, one page for each step with a picture of the viewer; the first page plays the overview video ----
  const TOUR = [["intro"], ["new"], ["request", 1], ["library"], ["concept"], ["cad"], ["sim"], ["system"], ["auto", 1], ["save"], ["helper", 1]];
  const has = (k) => !!((W[cfg.lang || GUESS] || {})[k] || W.en[k]);
  // [New] in a phrase is a button or a tab of the viewer.
  const rich = (text) => String(text).split(/\[([^\]]+)\]/).map((x, i) => (i % 2 ? h("b", { class: "ui", text: x }) : x));
  function tour() {
    const old = document.getElementById("shape-tour"), end = TOUR.length - 1;
    if (old) old.dispatchEvent(new Event("leave"));
    return new Promise((done) => {
      let at = 0;
      const src = (i) => "/web/intro/" + TOUR[i][0] + (TOUR[i][1] ? "_" + (cfg.lang || GUESS) : "") + ".jpg";
      const img = h("img", { alt: "" }), film = h("video", { controls: true, playsinline: true, preload: "metadata", poster: "/media/shape_thumb.jpg", src: FILM });
      film.addEventListener("error", () => { if (film.getAttribute("src") !== FILM_WEB) film.src = FILM_WEB; });
      const fig = h("figure", {}), text = h("div", { class: "tour-text" }), count = h("span", { class: "sub count" });
      const page = h("div", { class: "tour-page" }, fig, text);
      const dots = h("nav", { class: "tour-nav" }, TOUR.map((p, i) => h("button", { type: "button", onclick: () => go(i) },
        i && i < end ? h("i", { text: i }) : null, h("span", { text: w("tu_" + p[0] + "_s") }))));
      const skip = h("button", { type: "button", class: "ghost", text: w("tourSkip"), onclick: () => leave() });
      const prev = h("button", { type: "button", text: w("tourPrev"), onclick: () => go(at - 1) });
      const next = h("button", { type: "button", class: "primary", onclick: () => (at === end ? leave() : go(at + 1)) });
      const pane = h("div", { id: "shape-tour", role: "dialog", "aria-modal": "true", "aria-label": w("tourTitle") },
        h("div", { class: "tour-card" },
          h("header", {}, cubie(), h("b", { text: w("tourTitle") }), count, h("span", { class: "grow" }),
            h("button", { type: "button", class: "ghost", "aria-label": w("close"), text: "×", onclick: () => leave() })),
          page, h("footer", {}, skip, dots, prev, next)));
      const key = (e) => { if (e.key === "Escape") leave(); else if (e.key === "ArrowRight") go(at + 1); else if (e.key === "ArrowLeft") go(at - 1); };
      function leave() { film.pause(); pane.remove(); document.removeEventListener("keydown", key); done(); }
      function go(i) {
        at = Math.max(0, Math.min(end, i));
        const p = "tu_" + TOUR[at][0] + "_", inner = h("div", { class: "tour-in" });
        if (at) film.pause();
        if ((at ? img : film).parentNode !== fig) { fig.textContent = ""; fig.appendChild(at ? img : film); }
        if (at) { img.src = src(at); img.alt = w(p + "t"); } else film.play().catch(() => { film.muted = true; film.play().catch(() => {}); });
        if (at && at < end || has(p + "w")) inner.appendChild(h("div", { class: "tour-kick" }, at && at < end ? h("span", { text: w("tourStep", { n: at, of: end - 1 }) }) : null,
          has(p + "w") ? h("span", { class: "tour-tab", text: w(p + "w") }) : null));
        inner.appendChild(h("h2", { text: w(p + "t") }));
        inner.appendChild(h("p", {}, rich(w(p + "a"))));
        if (has(p + "b")) inner.appendChild(h("p", {}, rich(w(p + "b"))));
        const steps_ = [1, 2, 3, 4, 5].filter((n) => has(p + n));
        if (steps_.length) inner.appendChild(h("ol", { class: "tour-steps" }, steps_.map((n) => h("li", {}, h("span", {}, rich(w(p + n)))))));
        if (has(p + "tip")) inner.appendChild(h("div", { class: "tour-tip" }, cubie(), h("div", {}, h("b", { text: w(p + "tipt") }), h("p", {}, rich(w(p + "tip"))))));
        text.textContent = "";
        text.appendChild(inner);
        text.scrollTop = 0;
        count.textContent = at + 1 + " / " + TOUR.length;
        dots.querySelectorAll("button").forEach((b, n) => { b.classList.toggle("on", n === at); b.classList.toggle("seen", n < at); });
        prev.hidden = at === 0;
        skip.hidden = at === end;
        next.textContent = w(at === end ? "tourGo" : "tourNext");
        page.classList.remove("swap");
        void page.offsetWidth;
        page.classList.add("swap");
      }
      TOUR.forEach((p, i) => { if (i) new Image().src = src(i); });
      pane.addEventListener("leave", leave);
      pane.addEventListener("click", (e) => { if (e.target === pane) leave(); });
      document.addEventListener("keydown", key);
      document.body.appendChild(pane);
      go(0);
      next.focus();
    });
  }

  // ---- the first project made in this browser: the "!" blinks on again, and the helper says what to write and how it can do it with the person ----
  function made(name, entry) {
    if (localStorage.getItem(MADE)) return;
    localStorage.setItem(MADE, "1");
    localStorage.setItem(GREET, JSON.stringify({ name: name, entry: entry || "workflow" }));
    drawBang();
    if (!panel.hidden && !setupOn) return void (greet() && show("talk"));
    if (panel.hidden) showToast({ id: "talk", title: w("welTitle"), sub: w("welSub") }, 20000);
  }
  function greet() {
    let g = null;
    try { g = JSON.parse(localStorage.getItem(GREET) || "null"); } catch (e) { g = null; }
    if (!cfg.lang || !cfg.model) return false;
    if (due() !== null && due() === S().name) {  // the request is written already: the welcome about writing it is not said
      localStorage.setItem(NEXT, "1");
      localStorage.removeItem(GREET);
      whatNext();
      return true;
    }
    if (!g) return false;
    localStorage.removeItem(GREET);
    const pts = (k, n) => w(k, { name: A().shown(g.name) }) + "\n" + Array.from({ length: n }, (x, i) => (i + 1) + ". " + w(k + (i + 1))).join("\n");
    if (g.entry !== "workflow") say(pts("welTwin", 3), { thread: MAIN });
    else {
      say(pts("welHi", 3), { thread: MAIN, actions: [{ label: w("showMe"), fn: () => A().go("input") }] });
      say(w("welLib"), { thread: MAIN, actions: [{ label: w("q_library"), fn: () => A().go("library", null) }] });
      say(w("welOffer"), { thread: MAIN, actions: [{ label: w("welWrite"), primary: true, once: true, fn: () => { you(w("q_write"), MAIN); ask.write(); } }, { label: w("tourOpen"), fn: () => tour() }] });
    }
    return true;
  }
  // Once the request is written, and before the concept: the "!" blinks again, and the helper says what the three steps ahead do and
  // that autopilot can take them for the person.
  function nextDue() {
    const s = S(), a = A();
    if (!s.P || s.example || s.received) return;
    if (due() !== null && due() !== s.name) localStorage.removeItem(NEXT);  // it was due in another project: this one is looked at afresh
    if (localStorage.getItem(NEXT)) return;
    const f = (s.input || {}).fields || {}, bare = (k) => String(f[k] || "").replace(LINE, "").trim();
    const written = (s.P.entry || "workflow") === "workflow" && (a.stage("concept").status || "idle") === "idle" && ["workflow", "space", "budget", "power", "safety"].every(bare);
    if (!written && !s.P.running && !(s.job || {}).running) return;
    localStorage.setItem(NEXT, "due:" + s.name);
    if (!panel.hidden && !setupOn && view === "talk") greet();
    else if (panel.hidden) showToast({ id: "talk", title: w("nextTitle"), sub: w("nextSub") }, 20000);
    drawBang();
  }
  function whatNext() {
    say(w("next") + "\n" + [1, 2, 3].map((n) => n + ". " + w("next" + n)).join("\n"), { thread: MAIN });
    say(w("nextAuto"), { thread: MAIN, actions: [{ label: w("q_auto"), primary: true, fn: () => { you(w("q_auto"), MAIN); ask.auto(); } },
      { label: w("showMe"), fn: () => { A().go("input"); setTimeout(() => { const el = document.querySelector("#view .autopilot"); if (el) glide(el); }, 500); } }] });
  }

  // ---- first use: one question at a time (language, whether SHAPE is new, model, desktop notice) ----
  const bubble = (who, kids) => { list.appendChild(h("div", { class: "msg " + who }, who === "bot" ? cubie("tiny") : null, h("div", { class: "bubble" }, kids))); scroll(); };
  function question(step, text, extra, choices) {
    return new Promise((done) => {
      const tail = h("div", { class: "stack" }, extra, h("div", { class: "choices" }, choices.map(([label, value, primary]) => h("button", { type: "button", class: primary ? "primary" : "", text: label,
        onclick: () => { const v = typeof value === "function" ? value() : { label: label, value: value }; tail.remove(); bubble("person", h("p", { text: v.label })); done(v.value); } }))));
      bubble("bot", [h("small", { class: "sub step", text: step + (noIcon ? " / 5" : " / 4") }), lines(text), tail]);
    });
  }
  let firstRun = 0, afterFirst = null;
  async function first() {
    const run = ++firstRun;
    if (!models) models = await A().api("GET", "/api/models").catch(() => ({ models: [] }));
    await known;
    if (run !== firstRun) return;
    setupOn = true;
    panel.classList.add("setup");
    gear.hidden = true;
    tabs.hidden = true;
    list.textContent = "";
    boxes.textContent = "";
    if (!cfg.lang) {
      const two = GUESS === "ko" ? ["ko", "en"] : ["en", "ko"], names = { ko: "한국어", en: "English" };
      cfg.lang = await question(1, two.map((k) => W[k].firstLang).join("\n"), null, two.map((k) => [names[k], k]));
      keep();
      relabel();
    }
    if (cfg.used == null) {
      cfg.used = await question(2, w("usedAsk"), null, [[w("usedYes"), true], [w("usedNo"), false]]);
      keep();
      if (!cfg.used) {
        bubble("bot", lines(w("tourOffer")));
        await new Promise((r) => setTimeout(r, 600));
        await tour();
      }
    }
    if (!cfg.model) {
      const pick = modelSelect(null);
      cfg.model = await question(3, w("pickModel"), [pick, h("small", { class: "sub", text: w("firstModelNote") })],
        [[w("useModel"), () => ({ label: nameOf(pick.value), value: pick.value }), true]]);
      keep();
      if (S().auto && S().auto.on) A().setAuto(brain());
    }
    if (cfg.notify == null) {
      cfg.notify = await question(4, w("firstNotify"), null, [[w("notifyYes"), true, true], [w("notifyNo"), false]]);
      keep();
      if (cfg.notify && window.Notification && Notification.permission === "default") Notification.requestPermission().catch(() => {});
    }
    const icon = noIcon && cfg.icon == null ? await question(5, w("iconAsk"), [h("small", { class: "sub", text: w("iconNote") })], [[w("iconYes"), true, true], [w("iconNo"), false]]) : null;
    talk.msgs = [];
    if (!greet()) hello(true);
    show("talk");
    box.focus();
    redraw();
    if (icon != null) setIcon(icon);
    if (afterFirst) afterFirst();
    afterFirst = null;
  }
  // The icon on the desktop that opens the first screen (shape install). Asked once for this computer, while there is none.
  async function setIcon(yes) {
    cfg.icon = yes;
    noIcon = false;
    keep();
    if (!yes) return say(w("iconLater"), { thread: MAIN });
    try { const r = await A().api("POST", "/api/install"); say(w(r.icon ? "iconDone" : "iconFail"), { thread: MAIN, warn: !r.icon, detail: r.made.join("\n") }); }
    catch (e) { cfg.icon = null; say(w("error", { why: e.message }), { thread: MAIN, warn: true }); }
  }
  function askIcon() {
    if (!noIcon || cfg.icon != null || talk.msgs.some((m) => m.slot === "icon")) return;
    say(w("iconAsk"), { thread: MAIN, slot: "icon", note: w("iconNote"), actions: [{ label: w("iconYes"), primary: true, once: true, fn: () => setIcon(true) }, { label: w("iconNo"), once: true, fn: () => setIcon(false) }] });
  }
  // The button at the top of the page: the same window as the helper's own question, after its first setup when that is still to be done.
  function openAuto() {
    const ready = cfg.lang && cfg.model;
    if (!ready) afterFirst = () => ask.auto();
    toggle(true, "talk");
    if (ready) { show("talk"); ask.auto(); }
  }

  // ---- settings: language, model and its effort, desktop notice ----
  async function settings() {
    if (!cfg.lang || !cfg.model) return first();
    if (!models) models = await A().api("GET", "/api/models").catch(() => null);
    setupOn = true;
    panel.classList.add("setup");
    list.textContent = "";
    boxes.textContent = "";
    tabs.hidden = false;
    tabs.textContent = "";
    tabs.appendChild(h("button", { type: "button", class: "ghost", text: "← " + w("tabTalk"), onclick: () => show("talk") }));
    tabs.appendChild(h("b", { class: "ell", text: w("settings") }));
    let lang = cfg.lang;
    const langs = h("div", { class: "seg" }, [["ko", "한국어"], ["en", "English"]].map(([k, t]) => h("button", { type: "button", class: k === lang ? "on" : "", text: t,
      onclick: (e) => { lang = k; langs.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === e.currentTarget)); } })));
    const pick = modelSelect(cfg.model), note = h("input", { type: "checkbox", role: "switch", checked: !!cfg.notify });
    const level = h("select", { "aria-label": w("setEffort") }, ["default"].concat((models || {}).efforts || []).map((k) => h("option", { value: k, text: k === "default" ? w("effortDefault") : k })));
    level.value = cfg.effort || "default";
    const row = (name, ctl, hint) => h("div", { class: "set-row" }, h("b", { text: name }), ctl, hint ? h("small", { text: hint }) : null);
    list.appendChild(h("div", { class: "chat-set" },
      row(w("setLang"), langs),
      row(w("setModel"), pick, w("modelNote")),
      row(w("setEffort"), level, w("effortNote")),
      h("label", { class: "set-row line" }, h("span", {}, h("b", { text: w("setNotify") }), h("small", { text: w("setNotifyNote") })), note),
      h("button", { type: "button", class: "set-row line set-link", onclick: () => tour() }, h("b", { text: w("tourOpen") }), h("span", { class: "sub", text: "›" })),
      h("div", { class: "set-acts" }, h("button", { type: "button", text: w("cancel"), onclick: () => show(view) }),
        h("button", { type: "button", class: "primary", text: w("save"), onclick: () => {
          const changed = lang !== cfg.lang || pick.value !== cfg.model || level.value !== (cfg.effort || "default");
          cfg.lang = lang;
          cfg.model = pick.value || cfg.model;
          cfg.effort = level.value || cfg.effort;
          cfg.notify = note.checked;
          keep();
          relabel();
          if (cfg.notify && window.Notification && Notification.permission === "default") Notification.requestPermission().catch(() => {});
          if (S().auto && S().auto.on) A().setAuto(brain());
          news.threads.forEach((t) => t.msgs.forEach((m) => { delete m.node; }));
          show("talk");
          if (changed) say(w("saved", { model: nameOf(cfg.model) + (cfg.effort === "default" ? "" : " (" + cfg.effort + ")") }), { thread: MAIN });
        } }))));
  }
  function modelSelect(value, local) {
    const rows = (models && models.models || []).filter((r) => local || !r.local), pick = h("select", { "aria-label": w("pickModel") });
    ["Anthropic", "OpenAI", "local"].forEach((maker) => {
      const of = rows.filter((r) => (r.local ? "local" : r.maker) === maker);
      if (!of.length) return;
      const g = h("optgroup", { label: maker === "Anthropic" ? "Claude (Claude Code)" : maker === "OpenAI" ? "OpenAI (Codex)" : w("localModels") });
      of.forEach((r) => g.appendChild(h("option", { value: r.id, text: r.name + (r.recommended ? " (" + w("recommended") + ")" : "")
        + (r.local ? (r.elsewhere ? ", " + w("elsewhere") : "") : r.price && r.price[0] != null ? "  $" + r.price[0] + " / $" + r.price[1] : "") })));
      pick.appendChild(g);
    });
    pick.value = value || ((rows.filter((r) => r.recommended && r.family === "claude-sonnet")[0] || rows[0] || {}).id || "");
    return pick;
  }

  // The new version is fetched and the viewer starts again; this page waits for it and loads again.
  async function updateNow(how) {
    if (A().working()) return say(w("updateBusy"), { thread: MAIN });
    const was = await A().api("GET", "/api/where").catch(() => ({})), wait = say(w("updating"), { thread: MAIN, temp: true });
    let r;
    try { r = await A().api("POST", "/api/update"); } catch (e) { r = { why: e.message }; }
    if (!r.updated) {
      unsay(wait);
      if (r.same) return say(w("updateNone"), { thread: MAIN });
      if (r.busy) return say(w("updateBusy"), { thread: MAIN });
      return say(w((r.files || []).length ? "updateEdited" : "updateStopped", { why: r.why }), { thread: MAIN, warn: true, items: r.files, rows: [h("code", { text: how.join("\n") })] });
    }
    for (let i = 0; i < 120; i++) {
      await new Promise((go) => setTimeout(go, 1000));
      const now = await A().api("GET", "/api/where").catch(() => null);
      if (now && now.started !== was.started) return location.reload();
    }
    unsay(wait);
    say(w("updateGone"), { thread: MAIN, warn: true });
  }

  // ---- the boxes: questions that need no typing ----
  function failedNow() {
    const s = S(), j = s.job || {};
    return (!j.running && j.project === s.name && j.exit != null && (j.exit !== 0 || (j.result && j.result.ok === false))) ||
      ST.some((k) => s.P && A().stage(k).status === "failed");
  }
  function editable() {
    const s = S();
    return !!(s.P && s.input && !s.example && !s.received && ["idle", "failed", undefined].indexOf(A().stage("concept").status) >= 0);
  }
  function drawBoxes() {
    const s = S(), has = !!s.P, mine = has && !s.example && !s.received;
    const rows = [["what", ask.what], has && ["where", ask.where], has && ["todo", ask.todo], has && ["time", ask.time], has && ["wrong", ask.wrong],
      mine && editable() && ["write", ask.write], mine && failedNow() && ["failed", ask.failed], has && ["cost", ask.cost], mine && ["auto", ask.auto],
      mine && ["agent", ask.agent], mine && getAll().length && ["gets", () => getDialog()], has && ["summary", ask.summary], has && A().stage("system").status === "done" && ["video", ask.video], has && ["picture", ask.picture], ["find", ask.find], ["check", ask.check], ["update", ask.update], mine && ["report", ask.report]].filter(Boolean);
    boxes.textContent = "";
    rows.forEach(([k, fn]) => boxes.appendChild(h("button", { type: "button", class: "qbox", text: w("q_" + k), onclick: () => { you(w("q_" + k)); fn(); } })));
  }

  // ---- answers from the page ----
  function current() {
    const s = S(), r = s.P && s.P.running, live = ((s.live || {}).running || [])[0];
    return { r: r, live: live };
  }
  function todoNow() { return A().todos().filter((t) => !A().held(t))[0] || null; }
  const where = (t) => stageWord(t.stage || "") + (t.module ? " " + t.module : "");
  const todoKey = (t) => [t.kind, t.stage, t.module, t.request].join("|");
  // What a to-do of the flow comes to, in two short points: what happened and what to do. The flow's own words are the detail.
  function brief(t) {
    const two = (k, v) => { v = Object.assign({ m: t.module || "" }, v || {}); return [w("t_" + k, v), w("d_" + k, v)]; };
    if (t.request) return two("request", { from: t.from || String(t.request).split(":")[0], of: t.of || "?", key: t.request });
    if (t.kind === "reply") return two(/^No design is proposed/.test(t.text || "") ? "infeasible" : "questions");
    if (t.kind === "proceed" && ["concept", "cad", "sim"].indexOf(t.stage) >= 0) return two("ready_" + t.stage);
    if (t.kind === "checks") return two(t.stage === "system" ? "checks_system" : "checks_cad");
    if (t.kind === "review") return t.plan ? two("plan", { ids: t.plan.join(", ") }) : two("review_" + (t.stage === "sim" ? "sim" : "cad"));
    if (t.kind === "resume" && t.limit === "usage") return [w("t_limit", { what: where(t) }), t.resets * 1000 > Date.now() ? w("d_limit", { time: saidAt(t.resets) }) : w("d_limitOver")];
    if (["revise", "resume", "answers", "takeback", "keep", "again", "isaac"].indexOf(t.kind) >= 0) return two(t.kind);
    return [short(plain(t.text)), ""];
  }
  // What to do about a step the usage limit of a plan stopped: go on when the limit is over, or now with an agent of the other maker.
  const limitActs = (t) => (t.kind !== "resume" || t.limit !== "usage" ? [] : [t.resets * 1000 > Date.now() ? { do: "later", stage: t.stage, module: t.module, until: t.resets } : null,
    { do: "swap", stage: t.stage, module: t.module, harness: t.harness }].filter(Boolean));
  function limitAct(a, tid) {
    const s = S(), name = s.name, step = { stage: a.stage, module: a.module };
    const put = (body) => A().api("PUT", "/api/p/" + enc(name) + "/later", body).then((r) => { if (s.name === name) s.auto = r; }).catch((e) => say(w("error", { why: e.message }), { thread: tid, warn: true }));
    if (a.do === "later") return { label: w("laterGo"), primary: true, fn: () => put(Object.assign({ until: a.until }, step)).then(() =>
      say(w("laterSet", { time: saidAt(a.until) }), { thread: tid, temp: true, actions: [{ label: w("laterStop"), fn: () => put(step).then(() => say(w("laterStopped"), { thread: tid })) }] })) };
    return { label: w(a.harness === "codex" ? "swapClaude" : "swapGpt"), fn: async () => {
      if (!models) models = await A().api("GET", "/api/models").catch(() => null);
      const pick = ((models || {}).models || []).filter((r) => r.recommended && !r.local && r.harness !== (a.harness || "claude"))[0];
      if (!pick) return say(w("swapNone"), { thread: tid, warn: true });
      swapAgent(pick, tid, async () => {
        if (s.name !== name) return;
        if ((s.auto || {}).on) await A().setAuto({ model: pick.id });
        else if (a.stage) { await put(step); await A().run(a.stage, a.module, ["--retry"]); }
      });
    } };
  }
  // Another agent for the project, once the program it runs on is installed and logged in; else the helper says what is missing.
  function swapAgent(pick, tid, then) {
    const s = S(), name = s.name;
    A().confirmThen(w("agentWarn", { model: pick.name }), w("agentChange"), async () => {
      const wait = say(w("agentLook", { model: pick.name }), { thread: tid, temp: true });
      try {
        const now = await A().api("PUT", "/api/p/" + enc(name) + "/agent", { model: pick.id });
        if (s.name === name) s.agent = now;
        say(w("agentDone", { model: pick.name }), { thread: tid });
        if (then) await then();
      } catch (e) {
        if (!e.need) return say(w("error", { why: e.message }), { thread: tid, warn: true });
        say(w(e.need.need === "install" ? "agentInstall" : "agentLogin", { model: pick.name, program: e.need.program }),
          { thread: tid, warn: true, rows: [h("code", { text: e.need.how.join("\n") })], actions: [{ label: w("agentAgain"), primary: true, once: true, fn: () => swapAgent(pick, tid, then) }] });
      } finally { unsay(wait, byId(tid) || talk); }
    });
  }
  function card(t, more) {
    const others = A().todos().filter((x) => x !== t && !A().held(x)).length;
    return Object.assign({ items: brief(t).filter(Boolean), detail: where(t) + ": " + plain(t.text), note: others ? w("otherTodos", { n: others }) : null,
      actions: limitActs(t).map((a) => limitAct(a, MAIN)).concat([{ label: w("showMe"), primary: !limitActs(t).length, fn: () => point(t) }]) }, more || {});
  }
  function explain(detail, tid) {
    you(w("moreAsk"), tid);
    helper(detail, "explain", tid);
  }
  const ask = {
    what: () => { tour(); say(w("intro1"), { actions: more() }); },
    where() {
      const s = S();
      if (!s.P) return say(w("noProject"));
      const c = current(), t = todoNow(), out = [];
      if (c.r) out.push(w("working", { what: stageWord(c.r.stage) + (c.r.module ? " " + c.r.module : "") }) + (c.live && c.live.what ? " " + w("rightNow", { what: c.live.what }) : ""));
      else if (t) out.push(w("waiting", { what: stageWord(t.stage) + (t.module ? " " + t.module : "") }));
      const rows = ST.filter((k) => A().applies(k)).map((k) => {
        const st = A().stage(k), of = k === "cad" ? A().modules().filter((m) => m.needs_cad) : k === "sim" ? A().modules().filter((m) => m.sim) : [];
        const done = of.filter((m) => (m[k] || {}).status === "done").length;
        return stageWord(k) + ": " + w("status_" + (st.status || "idle")) + (of.length ? " (" + done + "/" + of.length + ")" : "");
      });
      say(out.join(" ") || w("nothingRuns"), { rows: rows });
    },
    todo() {
      const s = S(), t = todoNow(), c = current();
      if (!s.P) return say(w("noProject"), { actions: [{ label: w("newProject"), fn: () => document.getElementById("new").click(), primary: true }] });
      if (s.example || s.received) return say(w("lookOnly"));
      if (t) return say(w("waiting", { what: where(t) }), card(t));
      if (c.r || (s.job && s.job.running)) return say(w("nothingToDo"));
      const next = nextStart();
      return say(next.text, next.view ? { actions: [{ label: w("showMe"), fn: () => point({ stage: next.view }), primary: true }] } : null);
    },
    async time() {
      const e = await est(), c = current(), s = S();
      if (!e) return say(w("timeUnknown"));
      const left = remaining(e);
      const out = [];
      const u = c.r && c.live && c.live.usual;
      if (u) out.push(w(u.example ? "timeStepExample" : "timeStep", { ran: hm(u.ran_s), typical: hm(u.seconds), left: hm(Math.max(u.seconds - u.ran_s, 60)) }));
      if (left.seconds) out.push(w(e.projects ? "timeRest" : "timeRestExample", { rest: hm(left.seconds), n: e.projects }));
      if (left.seconds && left.early) out.push(w("guessModules", { n: left.early }));
      if (left.seconds && left.missing) out.push(w("notCounted"));
      if (!out.length) out.push(s.P && left.none ? w("timeDone") : w("timeUnknown"));
      say(out.join(" "));
    },
    async cost() {
      const e = await est(), s = S();
      const spent = ST.reduce((a, k) => a + (A().stage(k).cost_usd || 0), 0);
      const unknown = [...new Set([].concat(...ST.map((k) => A().stage(k).cost_unknown || [])))];
      const out = [spent ? w("costSoFar", { spent: usd(spent) }) : unknown.length ? "" : w("costNone"), unknown.length ? w("costUnknown", { model: unknown.map(nameOf).join(", ") }) : ""].filter(Boolean);
      const left = e ? remaining(e) : null;
      if (left && left.usd) out.push(w(e.projects ? "costRest" : "costRestExample", { rest: usd(left.usd), n: e.projects }));
      if (left && left.usd && left.early) out.push(w("guessModules", { n: left.early }));
      if (s.P) out.push(w("costNote"));
      say(out.join(" "));
    },
    wrong() {
      const out = problems(), open = news.threads.some((t) => !t.done);
      const go = open ? [{ label: w("tabNews"), fn: () => show("news") }] : [];
      if (!out.length) return say(w("wrongNone"), { actions: go });
      say(w("wrongSome", { n: out.length }), { items: out.map((p) => p.text), detail: out.map((p) => p.detail).join("\n"),
        actions: out.map((p) => p.action).filter(Boolean).slice(0, 2).concat(go) });
    },
    write() {
      if (!editable()) return say(w("writeClosed"));
      mode = "interview";
      say(w("writeStart"), { actions: [{ label: w("writeStop"), fn: () => { mode = "ask"; say(w("writeStopped"), { thread: MAIN }); } }] });
      helper("", "interview", MAIN);
    },
    failed() { helper(w("q_failed"), "failed", MAIN); },
    async auto() {
      await getLoad();
      const s = S(), a = s.auto || {}, rounds = h("input", { type: "number", min: 0, max: 20, value: a.cycles != null ? a.cycles : 3, style: "width:64px" });
      const cap = h("input", { type: "number", min: 0, step: 10, value: a.cap_usd || "", placeholder: w("noCap"), style: "width:80px" });
      const files = h("input", { type: "number", min: 0, max: 168, value: a.cad_wait_h != null ? a.cad_wait_h : 12, style: "width:64px" });
      if (a.on) return say((a.until ? w("autoWaits", { time: saidAt(a.until) }) + " " : a.cad_until ? w("cadWaits", { time: saidAt(a.cad_until) }) + " " : "") + w("autoOn", { model: nameOf(a.model || cfg.model), cycles: a.cycles }) + (a.cap_usd ? " " + w("capSet", { cap: "$" + a.cap_usd }) : ""), { actions: [{ label: w("turnOff"), fn: () => A().setAuto({ on: false }).then(() => say(w("autoTurnedOff"), { thread: MAIN })) }] });
      const miss = getHeld().filter((r) => !r.file).length;
      const m = say(w("autoOff") + (miss ? "\n\n" + w("getOnNow", { n: miss }) : ""), { actions: [{ label: w("turnOn"), primary: true, fn: () =>
        A().setAuto({ on: true, used: 0, cycles: Math.max(0, Math.min(20, Math.round(Number(rounds.value) || 0))), model: cfg.model, effort: cfg.effort, cap_usd: Number(cap.value) > 0 ? Number(cap.value) : null,
          cad_wait_h: Math.max(0, Math.min(168, Math.round(Number(files.value) || 0))) })
          .then((ok) => ok && say(w("autoTurnedOn", { model: nameOf(cfg.model) }) + (A().applies("input") && A().stage("concept").status === "idle" ? "\n\n" + w("autoFirst") : ""), { thread: MAIN })) }] });
      m.node.querySelector(".acts").prepend(h("label", { class: "row sub" }, w("rounds"), rounds), h("label", { class: "row sub" }, w("cap"), cap), h("label", { class: "row sub" }, w("cadWait"), files));
    },
    async agent() {
      const s = S(), now = (s.agent || {}).id;
      if (!models) models = await A().api("GET", "/api/models").catch(() => ({ models: [] }));
      const pick = modelSelect(now, true);
      const m = say(w("agentNow", { model: nameOf(now) }) + "\n\n" + w("agentHow"), { thread: MAIN, actions: [{ label: w("agentChange"), primary: true, fn: () => {
        if (!pick.value || pick.value === now) return;
        swapAgent({ id: pick.value, name: nameOf(pick.value) }, MAIN);
      } }] });
      m.node.querySelector(".acts").prepend(pick);
    },
    find() {
      const q = h("input", { type: "text", placeholder: w("findHint"), style: "flex:1" });
      const go = async () => {
        if (!q.value.trim()) return;
        you(q.value.trim(), MAIN);
        const r = await A().api("GET", "/api/find?q=" + encodeURIComponent(q.value.trim())).catch(() => ({ parts: [] }));
        if (!r.parts.length) return say(w("findNone", { q: q.value.trim() }), Object.assign({ thread: MAIN }, cfg.model ? { actions: [{ label: w("findAsk"), fn: () => helper(w("findAskText", { q: q.value.trim() }), "ask", MAIN) }] } : {}));
        say(w("findSome", { n: r.parts.length }), { thread: MAIN, rows: r.parts.map((p) => [h("b", { text: p.name }), " ", h("span", { class: "sub", text: [p.what, p.size_mm ? p.size_mm + " mm" : ""].filter(Boolean).join(", ") })]),
          actions: [{ label: w("q_library"), fn: () => A().go("library", null) }] });
      };
      q.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) go(); });
      const m = say(w("findWhat"), { actions: [{ label: w("findGo"), primary: true, fn: go }] });
      m.node.querySelector(".acts").prepend(q);
      q.focus();
    },
    async check() {
      const wait = say(w("checking"), { thread: MAIN, temp: true });
      const r = await A().api("GET", "/api/doctor").catch((e) => ({ checks: [{ ok: false, said: e.message }] }));
      unsay(wait);
      const bad = r.checks.filter((c) => c.ok === false), maybe = r.checks.filter((c) => c.ok == null);
      say(bad.length ? w("checkFix") : w("checkOk"), { thread: MAIN, rows: r.checks.map((c) => [h("span", { class: "dot " + (c.ok ? "pass" : c.ok === false ? "fail" : "unknown") }), " ",
        h("span", { text: c.said }), c.fix && c.ok !== true ? h("div", { class: "sub", text: c.fix }) : null]), warn: !!bad.length });
      return { bad: bad, maybe: maybe };
    },
    async update(quiet) {
      const r = await A().api("POST", "/api/version").catch((e) => ({ checked: false, said: e.message }));
      if (quiet) {
        if (r.checked && r.behind) notify({ said: "update:" + r.behind + ":" + ((r.new || [])[0] || ""), key: "update", kind: "update", title: w("updateTitle"),
          sub: w("updateSome", { n: r.behind }), text: w("updateSome", { n: r.behind }), items: (r.new || []).slice(0, MOST), acts: [{ do: "update" }] });
        return;
      }
      if (!r.checked) return say(w("updateFail", { why: r.said }), { thread: MAIN });
      if (!r.behind) return say(w("updateNone"), { thread: MAIN });
      say(w("updateSome", { n: r.behind }), { thread: MAIN, note: w("updateHow"), rows: (r.new || []).map((x) => h("span", { class: "sub", text: x })),
        actions: [{ label: w("updateGo"), primary: true, idle: true, fn: () => updateNow(r.how) }] });
    },
    summary() {
      say(w("summaryNote"), { actions: [{ label: w("summaryOpen"), primary: true, fn: () => window.open("/api/p/" + encodeURIComponent(S().name) + "/summary", "_blank", "noopener") }] });
    },
    video() {
      if (S().view !== "system") A().go("system", null);
      const look = (n) => {
        const b = [...document.querySelectorAll(".player button")].find((x) => x.textContent === "Save video");
        if (!b) return n ? setTimeout(() => look(n - 1), 400) : say(w("videoNone"), { thread: MAIN });
        say(w("videoNote"), { thread: MAIN, actions: [{ label: w("videoGo"), primary: true, fn: () => b.click() }] });
      };
      look(10);
    },
    picture() {
      const b = document.querySelector(".stage3d .shot3d");
      if (!b) return say(w("pictureNone"), { thread: MAIN });
      b.click();
      say(w("pictureDone"), { thread: MAIN });
    },
    report() {
      const tick = h("input", { type: "checkbox" });
      const m = say(w("reportAsk"), { actions: [{ label: w("reportSave"), primary: true, once: true, fn: async () => {
        try {
          const r = await A().api("POST", "/api/p/" + encodeURIComponent(S().name) + "/report", { request: tick.checked, state: state() });
          say(w("reportDone", { file: r.file }), { thread: MAIN, actions: [{ label: w("openFolder"), fn: () => A().api("POST", "/api/downloads").catch(() => {}) }] });
        } catch (e) { say(w("error", { why: e.message }), { thread: MAIN, warn: true }); }
      } }] });
      m.node.querySelector(".acts").prepend(h("label", { class: "row sub" }, tick, w("reportRequest")));
    }
  };
  function nextStart() {
    const s = S(), st = (k) => A().stage(k).status || "idle";
    if (A().applies("input") && editable() && st("concept") === "idle") return { text: w("nextInput"), view: "input" };
    for (const k of ST) if (A().applies(k) && st(k) !== "done") return { text: w("nextRun", { what: stageWord(k) }), view: k };
    return { text: s.P ? w("allDone") : w("noProject"), view: s.P ? "system" : null };
  }
  async function est() {
    if (!estimate || Date.now() - estimateAt > 600000) {
      estimate = await A().api("GET", "/api/estimate").catch(() => null);
      estimateAt = Date.now();
    }
    return estimate && ST.some((k) => (estimate.steps[k] || {}).seconds) ? estimate : null;
  }
  function remaining(e) {
    const s = S(), mods = A().modules(), par = Math.max(1, Math.min(s.parallel || e.parallel || 4, 16));
    let sec = 0, cost = 0, none = true, missing = false;
    const add = (k, n) => {
      const x = e.steps[k] || {};
      if (!n) return;
      none = false;
      if (!x.seconds) missing = true;
      if (x.seconds) sec += x.seconds * (k === "cad" || k === "sim" ? Math.ceil(n / par) : 1);
      if (x.cost_usd) cost += x.cost_usd * n;
    };
    if (A().applies("concept") && A().stage("concept").status !== "done") add("concept", 1);
    const early = !mods.length, typical = e.modules || {};
    add("cad", early ? (A().applies("cad") ? typical.cad || 0 : 0) : mods.filter((m) => m.needs_cad && (m.cad || {}).status !== "done").length);
    add("sim", early ? typical.sim || 0 : mods.filter((m) => (m.sim || {}).status !== "done").length);
    if (A().stage("system").status !== "done") add("system", 1);
    return { seconds: sec, usd: cost, none: none, missing: missing, early: early && (typical.sim || 0) };
  }
  function problems() {
    const s = S(), out = [], j = s.job || {}, m = s.machine, a = s.auto || {};
    const add = (full, brief, action) => out.push({ text: brief || short(full), detail: full, action: action });
    if (failedNow()) {
      const what = stageWord(j.stage || "") + (j.module ? " " + j.module : ""), why = (j.result && j.result.message) || w("seeLog");
      add(w("wrongFailed", { what: what, why: why }), w("wrongFailed", { what: what, why: short(why, 70) }), { label: w("q_failed"), fn: () => helper(w("q_failed"), "failed", MAIN) });
    }
    ((s.live || {}).running || []).forEach((x) => {
      const q = x.session && x.session.quiet_s, L = s.live || {};
      if (q && q >= (L.quiet_min || 15) * 60 && !(x.session.busy)) add(w("wrongQuiet", { who: x.module || stageWord(x.stage || ""), quiet: hm(q), stop: L.stall_min || 90 }));
    });
    if (m && m.free_gb < m.need_gb) add(w("wrongMemory", { free: m.free_gb, need: m.need_gb }));
    if (!a.on && a.why && a.time) add(w("wrongAuto", { why: a.why }), w("wrongAuto", { why: short(a.why, 70) }), todoNow() ? { label: w("showMe"), fn: () => point(todoNow()) } : null);
    return out;
  }

  // ---- the helper model ----
  function state() {
    const s = S(), j = s.job || {};
    if (!s.P) return { project: null, view: s.view };
    return { project: s.name, view: s.view, module: s.module, agent: (s.agent || {}).id,
      stages: Object.fromEntries(ST.map((k) => [k, A().stage(k).status || "idle"])),
      modules: A().modules().map((m) => ({ id: m.id, name: m.name, cad: (m.cad || {}).status, sim: (m.sim || {}).status, files: m.id === s.module ? filesOf(m) : undefined })),
      todos: A().todos().map((t) => ({ stage: t.stage, module: t.module, kind: t.kind, text: plain(t.text).slice(0, 400) })),
      running: s.P.running || null, job: { stage: j.stage, module: j.module, running: j.running, exit: j.exit, tail: (j.tail || []).slice(-40) },
      extensions: s.extensions ? (s.extensions.rows || []).map((x) => Object.assign({}, x, (s.P.extensions || []).filter((r) => r.id === x.id)[0])) : undefined,
      autopilot: s.auto, memory: s.machine, problems: problems().map((p) => p.detail) };
  }
  // The files of a module that say what its CAD and its model are: the helper reads them when the person asks about the design.
  function filesOf(m) {
    const c = m.cad || {}, x = m.sim || {}, out = { folder: m.folder, description: m.description, cad_step: c.step, cad_record: c.trace, cad_check: c.check, cad_parts_list: c.bom,
      cad_page: c.review, model_page: x.review, model_record: x.record, model_joints: x.kinematics };
    Object.keys(out).forEach((k) => { if (!out[k]) delete out[k]; });
    return out;
  }
  // What the helper sees of the page: the page as text, and a picture of its 3D view (kept by the viewer, opened by the helper).
  async function lookNow() {
    const out = { page: "", screen: null };
    if (!U.look) return out;
    try { out.page = U.look.page(); } catch (e) { out.page = ""; }
    try { out.screen = await U.look.picture(); } catch (e) { out.screen = null; }
    return out;
  }
  function logOf() {
    const s = S(), j = s.job || {}, k = j.stage || ST.filter((x) => A().stage(x).status === "failed")[0];
    if (!k) return "logs/";
    if (j.module && (k === "cad" || k === "sim")) { const m = A().moduleOf ? A().moduleOf(j.module) : null; return ((m || {})[k] || {}).log || "modules/"; }
    return A().stage(k).log || "logs/";
  }
  // What one alert is about, for the model: its title, its short card and the flow's own words.
  function topicOf(t) {
    const c = t.msgs.filter((m) => m.slot === "card").pop();
    return t.title + "\n" + (c ? (c.detail || [c.text].concat(c.items || []).join("\n")) : t.sub || "") + (t.done ? "\n(" + w("resolved") + ")" : "");
  }
  // What was said in the other conversations, the related ones first.
  function notesFor(t) {
    const others = news.notes.filter((n) => n.id !== t.id).reverse();
    const near = t === talk ? [] : others.filter((n) => related(n, t));
    return near.concat(others.filter((n) => near.indexOf(n) < 0)).slice(0, 8).map((n) => n.title + ": " + (n.q ? "Q: " + n.q + " A: " : "") + n.a);
  }
  // The step an alert is about, or in the main chat the one step that waits: the helper may do it when the person says so.
  function todoOf(t) {
    const all = A().todos().filter((x) => !A().held(x));
    if (t === talk) return all.length === 1 ? all[0] : null;
    return all.filter((x) => "todo:" + todoKey(x) === t.key)[0] || null;
  }
  async function helper(text, kind, tid, pics) {
    const s = S(), t = byId(tid || here()) || talk;
    if (!cfg.model) return first();
    if (asking) return;
    asking = true;
    const how = kind || (t === talk ? mode : "ask");
    const wait = say(w("thinking"), { thread: t.id, temp: true });
    wait.node.querySelector(".bubble").prepend(h("span", { class: "spin" }));
    try {
      const at = s.P && !s.example && !s.received ? "/api/p/" + encodeURIComponent(s.name) + "/chat" : "/api/chat", td = how === "ask" && at !== "/api/chat" ? todoOf(t) : null;
      const write = at !== "/api/chat" && (how === "ask" || how === "interview") && editable() && !!U.library;
      const models_ = write && U.library.editable() ? await (shelf = shelf || U.library.items().catch(() => [])) : [];
      const bare = {}, typed = at !== "/api/chat" && how === "ask" ? pageBoxes() : [], eye = how === "ask" ? await lookNow() : { page: "", screen: null };
      const places = at !== "/api/chat" && how === "ask" && t === talk && A().changes ? A().changes() : [], sees = (pics || []).concat(eye.screen ? [eye.screen] : []);
      if (write) Object.keys(FIELD).forEach((k) => { bare[k] = U.library.rest(((s.input || {}).fields || {})[k]); });
      const r = await A().api("POST", at, { text: text, lang: cfg.lang, model: cfg.model, effort: cfg.effort, mode: how, log: logOf(), state: state(),
        fields: write ? bare : how === "interview" ? (s.input || {}).fields : undefined, write: write || undefined,
        library: models_.length ? models_.map((x) => ({ id: x.id, name: x.name, use: x.use || "" })) : undefined, chosen: models_.length ? U.library.picks() : undefined,
        boxes: typed.length ? typed.map((b) => ({ id: b.id, label: b.label, near: b.near, text: b.text })) : undefined,
        history: t.msgs.filter((m) => (m.text || m.pics) && !m.alert && !m.temp && m.slot !== "related").slice(-10).map((m) => ({ who: m.who, text: m.text, pics: m.pics })),
        pictures: sees.length ? sees : undefined,
        page: eye.page || undefined, screen: eye.screen || undefined, changes: places.length ? places : undefined,
        topic: t === talk ? undefined : topicOf(t), notes: notesFor(t),
        todo: td ? { kind: td.kind, stage: td.stage, module: td.module, request: td.request, plan: td.plan, text: td.text } : undefined });
      unsay(wait, t);
      if (r.error) return say(w("error", { why: r.error }), { thread: t.id, warn: true });
      if (r.do) {
        say(r.answer, { thread: t.id, cost: r.cost_usd, sent: r.do.say || null });
        remember(t, text, r.answer);
        if (!(await A().run(r.do.stage, r.do.module, r.do.args))) say(w("actFailed"), { thread: t.id, warn: true });
        else if (r.do.args[0] === "--reply" && A().draft) A().draft(r.do.stage, r.do.module || null, "");
        return;
      }
      if (r.files && s.input) { s.input = Object.assign({}, s.input, { files: r.files }); if (s.view === "input") A().mount(); }
      const wrote = write && ((r.fields && Object.keys(r.fields).length) || (r.library || []).length) ? await fill(r.fields || {}, r.library || [], models_) : null;
      const added = write && (r.steps || []).length ? await shelve(r.steps) : null;
      const put = r.boxes && Object.keys(r.boxes).length ? type(r.boxes, typed) : r.draft ? drafted(r.draft) : null, did_ = [wrote, added, put].filter((x) => x && !x.warn);
      say(r.answer, { thread: t.id, note: did_.map((x) => x.text).join(" ") || undefined, actions: [].concat.apply([], did_.map((x) => x.actions || [])),
        acts: r.go && !did_.length ? [{ do: "go", stage: r.go.view, module: r.go.module }] : [], cost: r.cost_usd, detail: how === "explain" || how === "interview" ? null : r.answer });
      [wrote, added].forEach((x) => { if (x && x.warn) say(x.text, { thread: t.id, warn: true }); });
      if (how !== "interview" && text) remember(t, how === "explain" ? w("moreAsk") : text, r.answer);
    } catch (e) {
      unsay(wait, t);
      say(w("error", { why: e.message }), { thread: t.id, warn: true });
    } finally { asking = false; }
  }
  // The boxes of the page that a person types into (a reply to an agent, a fix, an answer): the helper writes into them for the person,
  // who reads the text there and presses the button of the page. The request and the library have their own way above.
  function pageBoxes() {
    const s = S(), host = document.getElementById("view");
    if (!s.P || s.example || s.received || s.view === "input" || s.view === "library") return [];
    return [].filter.call(host.querySelectorAll("textarea, input[type=text]"), (el) => !el.readOnly && !el.disabled && el.offsetParent).slice(0, 30).map((el, i) => {
      const near = el.closest("li, tr, .field, .card, form, .stack") || el.parentNode;
      return { id: "b" + (i + 1), el: el, label: (el.getAttribute("aria-label") || el.placeholder || "").slice(0, 120),
        near: near.textContent.replace(/\s+/g, " ").trim().slice(0, 240), text: el.value.slice(0, 3000) };
    });
  }
  // A change request the helper wrote for a stage that is accepted: it goes into the change box of that page, the page opens, and
  // the person reads it there and presses the button.
  function drafted(d) {
    const was = A().draft(d.stage, d.module || null, d.text);
    const show = () => point({ stage: d.stage, module: d.module || null, kind: "change" });
    show();
    return { text: w("typed"), actions: [{ label: w("showMe"), fn: show },
      { label: w("undo"), once: true, fn: () => { A().draft(d.stage, d.module || null, was); say(w("typedUndone"), { thread: here() }); } }] };
  }
  function setBox(el, text) {
    el.value = text;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }
  function type(texts, asked) {
    const now = pageBoxes(), done = [];
    asked.forEach((b) => {
      const el = b.el.isConnected ? b.el : (now.filter((x) => x.id === b.id && x.label === b.label)[0] || {}).el;
      if (typeof texts[b.id] !== "string" || !el || el.readOnly || el.disabled) return;
      done.push({ el: el, before: el.value });
      setBox(el, texts[b.id]);
    });
    if (!done.length) return { text: w("typedGone") };
    const show = () => {
      done[0].el.scrollIntoView({ block: "center", behavior: "smooth" });
      done.forEach((d) => { d.el.classList.add("chat-point"); setTimeout(() => d.el.classList.remove("chat-point"), 6000); });
    };
    show();
    return { text: w("typed"), actions: [{ label: w("showMe"), fn: show },
      { label: w("undo"), once: true, fn: () => { done.forEach((d) => { if (d.el.isConnected) setBox(d.el, d.before); }); say(w("typedUndone"), { thread: here() }); } }] };
  }
  // What the helper wrote goes into the request at once, and the models it chose into the models of this project; one press puts the request back.
  async function fill(fields, ids, items) {
    const s = S(), before = Object.assign({}, (s.input || {}).fields || {}), now = Object.assign({}, before), done = [], long = [], names = [];
    const had = ((s.input || {}).files || []).slice();
    if (!editable()) return { text: w("writeClosed") };
    Object.keys(fields).filter((k) => FIELD[k]).forEach((k) => {
      if ((before[k] || "").length > 11000) return long.push(k);
      const next = U.library.keep(before[k] || "", fields[k]);
      if (next !== (before[k] || "")) { now[k] = next; done.push(k); }
    });
    try {
      if (done.length) s.input = await A().api("PUT", "/api/p/" + enc(s.name) + "/input", now);
      for (const id of ids) {
        const item = items.filter((x) => x.id === id)[0];
        if (!item || !U.library.editable() || U.library.picks().indexOf(item.name) >= 0) continue;
        await U.library.pick(item);
        names.push(item.name);
      }
    } catch (e) { return { text: w("error", { why: e.message }), warn: true }; }
    if (!done.length && !names.length && !long.length) return null;
    if (s.view === "input" || s.view === "library") A().mount();
    const what = (keys) => keys.map((k) => FIELD[k]).join(", ");
    return { text: [done.length ? w("filled", { what: what(done) }) : "", names.length ? w("picked", { names: names.join(", ") }) : "", long.length ? w("filledLong", { what: what(long) }) : ""].filter(Boolean).join(" "),
      actions: done.length || names.length ? [{ label: w("showMe"), fn: () => A().go(done.length ? "input" : "library", null) }, { label: w("undo"), once: true, fn: () => undo(before, had) }] : [] };
  }
  async function undo(before, had) {
    const s = S();
    if (!editable()) return say(w("writeClosed"), { thread: MAIN });
    try {
      s.input = await A().api("PUT", "/api/p/" + enc(s.name) + "/input", before);
      for (const name of (s.input.files || []).filter((n) => had.indexOf(n) < 0)) s.input = await A().api("DELETE", "/api/p/" + enc(s.name) + "/file?name=" + enc(name));
      if (s.view === "input" || s.view === "library") A().mount();
      say(w("undone"), { thread: MAIN });
    } catch (e) { say(w("error", { why: e.message }), { thread: MAIN, warn: true }); }
  }
  // A STEP file among the files of the request that is a model to use as it is: the helper moves it into the CAD library and the models of this project.
  async function shelve(names) {
    const s = S(), done = [];
    if (!editable() || !U.library.editable()) return null;
    try {
      for (const name of names) {
        const got = await fetch(A().fileUrl("input/files/" + name));
        if (!got.ok) continue;
        const item = await U.library.upload(new File([await got.blob()], name));
        shelf = null;
        await U.library.pick(item);
        if (name !== item.id + ".step") s.input = await A().api("DELETE", "/api/p/" + enc(s.name) + "/file?name=" + enc(name));
        done.push(item.name);
      }
    } catch (e) { return { text: w("error", { why: e.message }), warn: true }; }
    if (!done.length) return null;
    if (s.view === "input" || s.view === "library") A().mount();
    return { text: done.map((n) => w("stepAdded", { name: n })).join(" "), actions: [{ label: w("q_library"), fn: () => A().go("library", null) }] };
  }
  // Any other file given to the helper is a file of the request while the request can still be changed: the helper reads it and fills the request in from it.
  async function attach(files) {
    const s = S(), names = files.map((f) => f.name).join(", ");
    you(names, MAIN);
    if (!s.P || s.example || s.received) return say(w("fileNoProject"), { thread: MAIN });
    if (!editable()) return say(w("fileLate"), { thread: MAIN });
    const wait = say(w("stepAdding", { file: names }), { thread: MAIN, temp: true });
    wait.node.querySelector(".bubble").prepend(h("span", { class: "spin" }));
    try {
      for (const f of files) s.input = await A().api("POST", "/api/p/" + enc(s.name) + "/file?name=" + enc(f.name), f);
      unsay(wait);
      if (s.view === "input") A().mount();
      say(w("fileAdded", { file: names }), { thread: MAIN, actions: [{ label: w("fileRead"), once: true, fn: () => { you(w("fileReadAsk"), MAIN); helper(w("fileReadAsk"), "ask"); } }] });
    } catch (e) {
      unsay(wait);
      say(w("error", { why: e.message }), { thread: MAIN, warn: true });
    }
  }
  // A STEP file given to the helper is a model of the person's own: it goes into the CAD library and, while the request can still be changed, into the models of this project.
  async function steps(files) {
    const all = [].slice.call(files || []), list = all.filter((f) => /\.(step|stp)$/i.test(f.name)), rest = all.filter((f) => list.indexOf(f) < 0);
    if (!cfg.lang || !cfg.model || !U.library) return;
    // While the request can still be changed a picture is a file of the request. After that it is something to show the helper.
    const seen = editable() ? [] : rest.filter(isShot), other = rest.filter((f) => seen.indexOf(f) < 0);
    if (seen.length) addShots(seen);
    if (!other.length && !list.length) return;
    if (view !== "talk" || setupOn) show("talk");
    if (other.length) await attach(other);
    for (const f of list) {
      if (!editable() && getAll().length) getOffer(f);
      else await shelve1(f);
    }
  }
  async function shelve1(f, said) {
    if (!said) you(f.name, MAIN);
    const wait = say(w("stepAdding", { file: f.name }), { thread: MAIN, temp: true });
    wait.node.querySelector(".bubble").prepend(h("span", { class: "spin" }));
    try {
      const item = await U.library.upload(f), use = editable() && U.library.editable();
      shelf = null;
      if (use) await U.library.pick(item);
      unsay(wait);
      if (S().view === "input" || S().view === "library") A().mount();
      say(w(use ? "stepAdded" : S().P && !S().example && !S().received ? "stepKept" : "stepShelf", { name: item.name }), { thread: MAIN,
        actions: [{ label: w("q_library"), fn: () => A().go("library", null) }].concat(!use && getOpen().length ? [{ label: w("getOpen"), fn: () => getDialog() }] : []) });
    } catch (e) {
      unsay(wait);
      say(w("error", { why: e.message }), { thread: MAIN, warn: true });
    }
  }
  function send() {
    const text = box.value.trim(), pics = shots.map((x) => x.name);
    if ((!text && !pics.length) || asking || pics.indexOf(null) >= 0) return;
    box.value = "";
    box.style.height = "";
    shots.forEach((x) => URL.revokeObjectURL(x.url));
    shots = [];
    drawTray();
    if (view === "news") show("talk");
    you(text, undefined, pics);
    helper(text, here() === MAIN ? mode : "ask", undefined, pics);
  }

  // ---- show the next button ----
  // A page draws itself again while its files arrive and when a step ends. So what to press is looked for until the page is drawn and it
  // stays, and once more when the page is drawn again while the hand points at it.
  let pointed = 0, stopGlide = () => {};
  function point(t) {
    const s = S(), view_ = ["isaac", "extension"].indexOf(t.stage) >= 0 ? "system" : t.stage || "input", mine = ++pointed, since = Date.now();
    if (t.kind === "checks") s.query = { tab: t.stage === "cad" ? "cautions" : "checks" };
    if (s.view !== view_ || (t.module && s.module !== t.module)) A().go(view_, t.module || null, t.kind === "checks");
    let tries = 0, last = null;
    const again = () => { if (Date.now() - since < 20000) { tries = 0; find(); } };
    const find = () => {
      if (mine !== pointed || s.view !== view_ || (t.module && s.module !== t.module)) return;
      const host = document.getElementById("view"), names = LABELS[t.kind] || [], drawn = !!document.documentElement.dataset.ready;
      const all = [].slice.call(host.querySelectorAll("button")).filter((b) => !b.disabled && b.offsetParent);
      let el = t.kind === "change" ? A().changeBox(t.stage, t.module || null) : names.map((n) => all.filter((b) => b.textContent.trim() === n)[0]).filter(Boolean)[0];
      if (!el && t.kind !== "change" && (drawn || !t.kind || tries > 40)) {
        if (t.kind === "reply" || t.kind === "proceed" || t.kind === "review") el = host.querySelector("textarea:not([readonly])");
        if (!el && view_ === "input") el = [].slice.call(host.querySelectorAll(".field.need textarea"))[0] || null;
        el = el || all.filter((b) => b.classList.contains("primary"))[0];
      }
      if ((!el || el !== last) && ++tries < (drawn ? 12 : 60)) { last = el; return setTimeout(find, 300); }
      if (!el) return say(w(t.kind === "change" ? "typedGone" : "noButton"));
      // Where the step takes words, the box comes first, and the button once something is typed.
      const text = t.kind === "reply" || (t.kind === "review" && el.textContent !== LABELS.review[0]) ? host.querySelector("textarea:not([readonly])") : null;
      const first = text && text !== el && !text.value.trim() ? text : el;
      first.scrollIntoView({ block: "center", behavior: "smooth" });
      setTimeout(() => first.isConnected ? glide(first, null, again) : again(), 350);
      if (first !== el) afterTyping(text, el);
    };
    setTimeout(find, 300);
  }
  function afterTyping(text, el) {
    let pause = 0;
    const look = () => {
      clearTimeout(pause);
      pause = setTimeout(() => {
        if (!text.value.trim()) return;
        text.removeEventListener("input", look);
        if (el.isConnected) glide(el, text);
      }, 1200);
    };
    text.addEventListener("input", look);
  }
  function glide(el, start, again) {
    const r = el.getBoundingClientRect(), from = (start || btn).getBoundingClientRect(), hand = cubie("hand");
    stopGlide();
    document.querySelectorAll(".chat-point").forEach((x) => x.classList.remove("chat-point"));
    document.querySelectorAll(".cubie.hand").forEach((x) => x.remove());
    hand.style.left = from.left + "px";
    hand.style.top = from.top + "px";
    document.body.appendChild(hand);
    requestAnimationFrame(() => { hand.style.left = (r.left + r.width / 2 - 14) + "px"; hand.style.top = (r.bottom - 6) + "px"; });
    el.classList.add("chat-point");
    if (el.tagName === "TEXTAREA") setTimeout(() => el.focus(), 700);
    const end = () => { clearInterval(watched); clearTimeout(over); el.classList.remove("chat-point"); hand.remove(); };
    const watched = setInterval(() => { if (!el.isConnected) { end(); if (again) again(); } }, 300), over = setTimeout(end, 6000);
    stopGlide = end;
  }

  // ---- the maker's CAD files that only a person can download ----
  // Once the CAD of a module is done the helper asks for them, the "!" turns red, and autopilot waits before the simulation models:
  // the person adds the files they want and says to go on. A file goes to the CAD agent of its modules; what has none keeps its drawn shape.
  // The list has one row for each bought product: its file is for every piece a CAD agent drew of it, in every module. The helper asks
  // only for a product that moves with a motion of its module (`core`); for the others a file can be added, and nothing waits for one.
  // Each row leads to the page where the maker's CAD of the product is downloaded (`page`, `link`): an agent looks it up on the web, for
  // the products the helper asks for as soon as they are listed, for the others when the person says so. Where none was found the row says so.
  function getRows(parts) {
    const at = {}, rows = [];
    parts.filter((p) => p.state !== "sent").forEach((p) => {
      const r = at[p.group] || (rows[rows.length] = at[p.group] = { id: p.group, maker: p.maker, number: p.number, product: p.product, url: p.url, page: p.page, link: p.link, note: p.note, unseen: p.unseen, why: p.why, core: p.core, file: p.file, parts: [] });
      r.parts.push(p);
    });
    rows.forEach((r) => {
      const has = (s) => r.parts.some((p) => p.state === s), units = {};
      r.state = has("queued") ? "queued" : has("added") ? "added" : has("open") ? "open" : "similar";
      r.now = r.parts.some((p) => !p.late && p.state !== "similar");
      r.late = r.parts.every((p) => p.late);
      r.keys = r.parts.map((p) => p.key);
      r.parts.forEach((p) => { (units[p.module] = units[p.module] || {})[p.unit] = 1; });
      r.where = Object.keys(units).map((m) => m + " \u00d7 " + Object.keys(units[m]).length).join(", ");
      r.title = [r.maker, r.number || r.product].filter(Boolean).join(" ") || r.parts[0].name;
    });
    return rows;
  }
  // Every product a maker's file can still be given for: also one whose module is past the CAD, and one whose drawn shape was kept. The person
  // may get a file late, so these stay in the list.
  const getAll = () => (gets.name === S().name ? gets.rows : []);
  const getOpen = () => getAll().filter((r) => r.now);
  // What autopilot waits for: a product that moves and has no word yet, and a file that was added and waits for the word or for the CAD agent.
  // A product no maker's CAD was found for is not waited for: there is nothing the person can get.
  const getHeld = () => getOpen().filter((r) => (r.core && r.page !== "none") || r.file);
  const getBlind = (rows) => rows.filter((r) => !r.page || r.page === "failed");
  const runNow = () => { const s = S(), r = s.job && s.job.running ? s.job : s.P && s.P.running; return r || null; };
  const getThread = () => news.threads.filter((t) => t.kind === "get" && !t.done)[0] || null;
  function setGets(r, sig) {
    const parts = (r && r.parts) || [];
    gets = { name: S().name, sig: sig || gets.sig, at: Date.now(), parts: parts, rows: getRows(parts), tries: gets.name === S().name ? gets.tries : {},
      asked: gets.name === S().name ? gets.asked : {} };
  }
  function getLoad() {
    const s = S(), a = A(), name = s.name;
    if (!s.P || s.example || s.received) return Promise.resolve();
    const sig = name + "|" + a.modules().map((m) => [m.id, (m.cad || {}).status, (m.cad || {}).seconds].join(":")).join(",");
    if (gets.name === name && gets.sig === sig && (!getOpen().length || Date.now() - gets.at < (getAll().some((r) => r.page === "finding") ? 4000 : 30000))) return Promise.resolve();
    if (!a.modules().some((m) => (m.cad || {}).status === "done")) { setGets(null, sig); return Promise.resolve(); }
    if (!getting) getting = a.api("GET", "/api/p/" + enc(name) + "/get").then((r) => { if (S().name === name) setGets(r, sig); }, () => null).then(() => { getting = null; });
    return getting;
  }
  async function getFind(rows) {
    const name = S().name;
    rows.forEach((r) => { gets.asked[r.id] = 1; });
    try { const r = await A().api("POST", "/api/p/" + enc(name) + "/pages", { groups: rows.map((r) => r.id), lang: cfg.lang || GUESS }); if (S().name === name) setGets(r); }
    catch (e) { /* the rows keep the pages they have */ }
  }
  function getWatch() {
    getLoad().then(() => {
      const s = S(), todo = getHeld().filter((r) => r.state !== "queued"), t = getThread(), on = !!(s.auto || {}).on;
      if (!s.P || gets.name !== s.name) return;
      const blind = todo.filter((r) => r.core && !r.page && !r.file && !gets.asked[r.id]);
      if (blind.length) getFind(blind);
      if (todo.length) notify({ said: "get:" + (on ? "on:" : "") + todo.map((r) => r.id).join(","), key: "get", kind: "get", warn: true, title: w("getTitle"), sub: w("getSub", { n: todo.length }),
        stage: "cad", mods: todo.reduce((all, r) => all.concat(r.parts.map((p) => p.module)), []).filter((x, i, all) => all.indexOf(x) === i), text: w("getText", { n: todo.length }),
        items: [w("getDo1"), w("getDo2")].concat(on ? [w("getWait", { hours: s.auto.cad_wait_h })] : []), acts: [{ do: "gets" }, { do: "getgo" }] });
      else if (t && !getHeld().length) resolve(t);
      // Autopilot turned on while the helper still asks: that is the person's word to go on with the files that are there.
      if (on && was.asks && todo.length) getDecide();
      was.asks = !on && todo.length > 0;
      drawBang();
      getSend();
    });
  }
  // The product a downloaded file is for: the one whose number the file name carries, in the longest run of its pieces ("N 84.3 DC-B"
  // in "N84.3_MI.step"). Two that fit as well as each other leave it open.
  function getMatch(file, rows) {
    const name = file.replace(/\.[a-z]+$/i, "").toLowerCase().replace(/[^a-z0-9]+/g, "");
    const fit = (r) => {
      const t = String(r.number || r.product).toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
      let most = 0;
      for (let i = 0; i < t.length; i++) for (let j = i + 1; j <= t.length; j++) {
        const x = t.slice(i, j).join("");
        if (x.length >= 4 && /\d/.test(x) && (name.indexOf(x) >= 0 || (name.length >= 4 && x.indexOf(name) >= 0))) most = Math.max(most, Math.min(x.length, name.length));
      }
      return most;
    };
    const best = rows.map((r) => [fit(r), r]).filter((x) => x[0]).sort((a, b) => b[0] - a[0]);
    return best.length && (best.length === 1 || best[0][0] > best[1][0]) ? best[0][1] : null;
  }
  // With `give` (a file the person handed over in the chat) the list is for choosing the product that file is for.
  function getDialog(give) {
    const dialog = document.getElementById("dialog"), name = S().name, MOST_ROWS = 40, took = {};
    let q = "", wait = null, since = 0, folder = null, loose = "", more = false, busy = false, shut = false;
    // `f` is a file the person picked or dropped, or the name of one in their Downloads folder.
    const put = async (r, f) => {
      try {
        setGets(await A().api("POST", "/api/p/" + enc(name) + "/vendor?key=" + enc(r.keys[0]) + "&name=" + enc(f.name || f) + (f.name ? "" : "&from=downloads"), f.name ? f : undefined));
        wait = wait === r.id ? null : wait;
      } catch (e) { A().notify(e.message); }
    };
    // Several files at once: each goes to the product whose number its name carries, else to the one whose page the person opened last.
    const place = async (files) => {
      for (const f of files) {
        const rows = getAll().filter((r) => r.state !== "queued"), r = getMatch(f.name || f, rows) || rows.filter((x) => x.id === wait)[0];
        if (r) await put(r, f); else loose = f.name || f;
      }
      draw();
    };
    const row = (r) => {
      const opened = () => { wait = r.id; setTimeout(draw, 0); };
      const to = (href, k) => h("a", { href: href, target: "_blank", rel: "noopener noreferrer", text: w(k) + " \u2197", onclick: opened, onauxclick: opened });
      const pick = h("input", { type: "file", accept: ".step,.stp,.zip", hidden: true, onchange: async () => { if (pick.files[0]) { await put(r, pick.files[0]); draw(); } } });
      const mark = wait === r.id ? w("getWaiting") : r.state === "similar" ? w("getKeptRow") : r.late ? w("getLateRow") : "";
      return h("tr", { title: r.why || null }, h("td", {}, h("b", { text: r.number || r.product || r.parts[0].name }), r.core ? h("span", { class: "get-core", text: w("getCore") }) : null,
          r.number && r.product ? h("div", { text: r.product }) : null, h("small", { class: "sub", text: r.where })),
        h("td", {}, r.link ? to(r.link, r.page === "maker" ? "getCad" : "get3d") : null, r.page === "none" ? h("b", { class: "get-none", text: w("getNoCad") }) : null,
          r.page === "finding" ? h("small", { class: "sub", text: w("getFinding") }) : null, r.note ? h("small", { class: "sub", text: r.note }) : null, r.unseen ? h("small", { class: "sub", text: w("getUnseen") }) : null,
          r.url && !r.link ? to(r.url, "getPage") : null, mark ? h("small", { class: "sub", text: mark }) : null),
        h("td", {}, r.file ? h("small", { class: "get-ok", text: r.file }) : null,
          give ? h("button", { type: "button", class: "primary", text: w("getPick"), onclick: () => { dialog.close(); getGive(r, give); } })
            : h("button", { type: "button", text: w(r.file ? "getChange" : "getAdd"), onclick: () => pick.click() }), pick));
    };
    // The products of one maker stand together under its name: one site to visit for all of them.
    const table = (rows) => h("table", {}, h("tbody", {}, rows.map((r) => r.maker).filter((m, i, all) => all.indexOf(m) === i).map((m) =>
      [h("tr", { class: "get-maker" }, h("th", { colspan: 3, text: m || w("getNoMaker") }))].concat(rows.filter((r) => r.maker === m).map(row)))));
    const finder = (rows) => (give || !getBlind(rows).length ? null : h("button", { type: "button", class: "get-pages", text: w("getFind", { n: getBlind(rows).length }),
      onclick: async () => { await getFind(getBlind(rows)); draw(); } }));
    const draw = () => {
      if (shut) return;
      const all = getAll().filter((r) => r.state !== "queued").sort((a, b) => (b.now - a.now) || (b.core - a.core)), open = all.filter((r) => r.now);
      const hit = all.filter((r) => !q || [r.maker, r.number, r.product, r.where].concat(r.parts.map((p) => p.name)).join(" ").toLowerCase().indexOf(q) >= 0);
      const shown = hit.slice(0, MOST_ROWS), top = shown.filter((r) => r.core), rest = shown.filter((r) => !r.core), files = all.filter((r) => r.file).length;
      const find = all.length > 8 ? h("input", { type: "search", class: "get-find", placeholder: w("getSearch"), "aria-label": w("getSearch"), value: q,
        oninput: (e) => { q = e.target.value.trim().toLowerCase(); draw(); const box = dialog.querySelector(".get-find"); box.focus(); box.setSelectionRange(box.value.length, box.value.length); } }) : null;
      dialog.textContent = "";
      dialog.className = "get-list";
      dialog.appendChild(h("div", { class: "stack" }, h("h3", { text: give ? w("getPickTitle", { file: give.name }) : w("getTitle") }), give ? null : h("p", { class: "sub", text: w("getNote") }),
        give ? null : h("p", { class: "get-drop" }, w("getDrop"), folder ? " " + w("getFolder", { folder: folder }) : "", loose ? h("b", { text: " " + w("getLoose", { file: loose }) }) : null), find,
        h("div", { class: "get-rows" }, !hit.length ? h("p", { class: "sub", text: w("getNone") }) : null,
          top.length ? h("p", { class: "get-part" }, h("b", { text: w("getCore") + " " + top.length }), h("small", { class: "sub", text: w("getCoreNote") })) : null, finder(top), top.length ? table(top) : null,
          rest.length ? h("details", { class: "get-more", open: more || !!q || !!give || !top.length, ontoggle: (e) => { more = e.target.open; } },
            h("summary", {}, h("b", { text: w("getOptional") + " " + rest.length }), h("small", { class: "sub", text: w("getOptionalNote") })), finder(rest), table(rest)) : null),
        hit.length > MOST_ROWS ? h("small", { class: "sub", text: w("getMoreRows", { n: hit.length - MOST_ROWS }) }) : null,
        h("div", { class: "row" }, h("button", { type: "button", text: w("close"), onclick: () => dialog.close() }),
          h("small", { class: "sub grow get-plan", text: give || !(open.length || files) ? "" : files ? w("getPlan", { n: files }) : w("getPlanNone") }),
          give || !(open.length || files) ? null : h("button", { type: "button", class: "primary", text: w(!open.length ? "getUse" : files ? "getGo" : "getSkip"), onclick: () => { dialog.close(); getDecide(); } }))));
    };
    // While the list is open, a maker's file that comes into the person's Downloads folder is taken from there.
    const poll = async () => {
      if (busy || give) return;
      busy = true;
      try {
        const r = await A().api("GET", "/api/downloads?since=" + since), fresh = r.files.filter((f) => !took[f.name + f.at]);
        fresh.forEach((f) => { took[f.name + f.at] = 1; });
        if (!since) { since = r.now; folder = r.folder; draw(); }
        if (fresh.length && dialog.open) await place(fresh.map((f) => f.name));
        if (getAll().some((x) => x.page === "finding")) { const was = gets.at; await getLoad(); if (gets.at !== was) draw(); }
      } catch (e) { /* the list works without the folder */ } finally { busy = false; }
    };
    const over = (e) => { if (!give && [].indexOf.call(e.dataTransfer.types || [], "Files") >= 0) e.preventDefault(); };
    const drop = (e) => { if (!give && e.dataTransfer.files.length) { e.preventDefault(); place([].slice.call(e.dataTransfer.files)); } };
    const timer = setInterval(poll, 2000);
    dialog.addEventListener("dragover", over);
    dialog.addEventListener("drop", drop);
    dialog.addEventListener("close", () => { shut = true; clearInterval(timer); const t = getThread(); if (t) t.msgs.forEach((m) => { m.node = null; }); if (t && view === t.id) show(view); dialog.removeEventListener("dragover", over); dialog.removeEventListener("drop", drop); }, { once: true });
    draw();
    poll();
    if (!dialog.open) dialog.showModal();
  }
  // The person's word to go on: a product that has a file uses it, the others keep their drawn shapes.
  // `only` names the products to use (a file given in the chat); `sure` is set once the person said to stop the run for it.
  async function getDecide(only, sure) {
    const name = S().name, pool = getAll().filter((r) => r.state !== "queued"), r = runNow();
    const mine = pool.filter((x) => x.file && (!only || only.indexOf(x.id) >= 0));
    const rest = only ? [] : pool.filter((x) => mine.indexOf(x) < 0 && x.now), keys = (rows) => rows.reduce((all, x) => all.concat(x.keys), []);
    if (!mine.length && !rest.length) return;
    // A stage after the CAD is running: the CAD agent cannot start until that run stops, and what the run makes would be of the old CAD.
    if (mine.length && r && ["concept", "cad"].indexOf(r.stage) < 0 && !sure) return getAsk(only || null, r);
    try { setGets(await A().api("PUT", "/api/p/" + enc(name) + "/get", { use: keys(mine), similar: keys(rest) })); }
    catch (e) { return say(w("error", { why: e.message }), { thread: MAIN, warn: true }); }
    const t = getThread() || talk;
    say([mine.length ? w("getQueued", { n: mine.length }) : "", rest.length ? w("getKept", { n: rest.length }) : ""].filter(Boolean).join(" "), { thread: only ? MAIN : t.id });
    if (!getHeld().length && t !== talk) resolve(t);
    drawBang();
    getSend();
  }
  function getAsk(only, r) {
    const t = getThread() || talk, stage = { sim: w("stageSim"), system: w("stageSystem") }[r.stage] || r.stage;
    const off = () => m.node.querySelectorAll(".acts button").forEach((b) => { b.disabled = true; });
    const m = say(w("getStopAsk", { stage: stage }), { thread: t.id, temp: true, actions: [
      { label: w("getStopYes"), primary: true, fn: async () => {
        off();
        const s = S(), auto = !!(s.auto || {}).on;
        // A run that was started elsewhere (a terminal, another viewer) is not this viewer's to stop: the file waits until that run ends.
        if (!(s.job && s.job.running && s.job.project === s.name)) { say(w("getStopNot"), { thread: t.id, warn: true }); return getDecide(only, true); }
        try {
          if (auto) await A().setAuto({ on: false, why: "stopped to redo the CAD with the maker's file" });
          await A().api("POST", "/api/stop");
        } catch (e) { return say(w("error", { why: e.message }), { thread: t.id, warn: true }); }
        say(w("getStopping") + (auto ? " " + w("getAutoOff") : ""), { thread: t.id });
        getDecide(only, true);
      } },
      { label: w("getStopNo"), fn: () => { off(); say(w("getHeldBack"), { thread: t.id }); } }] });
  }
  // A STEP file given in the chat once the request is settled may be the maker's file of a bought product: the helper asks before it treats
  // the file as a model of the person's own. The products whose maker, number or name the file name carries are offered first.
  function getOffer(f) {
    const low = f.name.toLowerCase(), hits = (r) => [r.number, r.product, r.maker].join(" ").toLowerCase().split(/[^a-z0-9]+/).filter((x) => x.length >= 4 && low.indexOf(x) >= 0).length;
    const near = getAll().map((r) => [hits(r), r]).filter((x) => x[0] > 0).sort((a, b) => b[0] - a[0]).slice(0, 4).map((x) => x[1]);
    const off = () => m.node.querySelectorAll(".acts button").forEach((b) => { b.disabled = true; });
    you(f.name, MAIN);
    const m = say(w(near.length ? "getFor" : "getForAny", { file: f.name }), { thread: MAIN, temp: true,
      actions: near.map((r) => ({ label: r.title, fn: () => { off(); getGive(r, f); } })).concat([
        { label: w("getOther"), fn: () => { off(); getDialog(f); } }, { label: w("getToLibrary"), fn: () => { off(); shelve1(f, true); } }]) });
  }
  async function getGive(r, f) {
    try { setGets(await A().api("POST", "/api/p/" + enc(S().name) + "/vendor?key=" + enc(r.keys[0]) + "&name=" + enc(f.name), f)); }
    catch (e) { return say(w("error", { why: e.message }), { thread: MAIN, warn: true }); }
    say(w("getStored", { file: f.name, part: r.title }), { thread: MAIN });
    getDecide([r.id]);
  }
  // The files the person said to use go to the CAD agent of their module, one module at a time, when nothing else runs.
  async function getSend() {
    const a = A(), name = S().name, queued = gets.name === name ? gets.parts.filter((p) => p.state === "queued") : [];
    if (sending || !queued.length || a.busy() || (S().P && S().P.running) || (S().auto || {}).on) return; // Autopilot sends them itself
    const mod = queued[0].module, mine = queued.filter((p) => p.module === mod), rows = getRows(mine);
    if ((gets.tries[mod] || 0) >= 3) return;
    sending = true;
    try {
      const words = "The maker's CAD files for these bought products are now in input/vendor/: " + rows.map((r) => r.title + " (drawn as " + r.parts.map((p) => p.part).join(", ")
        + "): " + r.file).join("; ") + ". Use each file as it is as the model of that product, in place of the parts drawn for it.";
      if (await a.run("cad", mod, ["--reply", words])) {
        const r = await a.api("PUT", "/api/p/" + enc(name) + "/get", { sent: mine.map((p) => p.key) });
        if (S().name === name) setGets(r);
        say(w("getSent", { n: rows.length, m: mod }), { thread: (getThread() || talk).id });
      } else if ((gets.tries[mod] = (gets.tries[mod] || 0) + 1) === 3) say(w("getFailed", { m: mod }), { thread: (getThread() || talk).id, warn: true });
    } catch (e) { gets.tries[mod] = 3; say(w("error", { why: e.message }), { thread: MAIN, warn: true }); } finally { sending = false; }
  }

  // ---- alerts: one conversation each, kept per project in this browser ----
  function load(name) {
    let d = {};
    try { d = JSON.parse(localStorage.getItem(NEWS + name) || "{}"); } catch (e) { d = {}; }
    news = { name: name, threads: Array.isArray(d.threads) ? d.threads : [], notes: Array.isArray(d.notes) ? d.notes : [], said: {} };
    (d.said || []).forEach((k) => { news.said[k] = 1; });
    if (here() !== MAIN && !byId(view)) view = "talk";
  }
  function save() {
    if (!news.name) return;
    const threads = news.threads.slice(0, 20).map((t) => Object.assign({}, t, { msgs: t.msgs.filter((m) => !m.temp).slice(-40).map((m) => {
      const o = {};
      KEPT.forEach((k) => { if (m[k] != null) o[k] = m[k]; });
      return o;
    }) }));
    try { localStorage.setItem(NEWS + news.name, JSON.stringify({ threads: threads, notes: news.notes.slice(-30), said: Object.keys(news.said).slice(-300) })); } catch (e) { /* full: the alerts stay for this visit */ }
  }
  const related = (a, b) => (a.mods || []).some((x) => (b.mods || []).indexOf(x) >= 0) ||
    (!!a.stage && a.stage === b.stage && !((a.mods || []).length && (b.mods || []).length));
  // A new alert: its own conversation at the top of the list, marked with "!" until the person opens it.
  function notify(s) {
    if (news.said[s.said]) return;
    news.said[s.said] = 1;
    let t = news.threads.filter((x) => x.key === s.key && !x.done)[0];
    if (!t) t = { id: "n" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6), key: s.key, kind: s.kind, msgs: [] };
    news.threads = [t].concat(news.threads.filter((x) => x !== t));
    Object.assign(t, { said: s.said, title: s.title, sub: s.sub, stage: s.stage || null, mods: s.mods || [], time: Date.now(), warn: !!s.warn, unread: !showing(t.id) });
    say(s.text, { thread: t.id, slot: "card", items: s.items, detail: s.detail, warn: s.warn, acts: s.acts, alert: true });
    while (news.threads.length > 20) {
      const gone = news.threads.filter((x) => x.done).pop() || news.threads[news.threads.length - 1];
      news.threads = news.threads.filter((x) => x !== gone);
    }
    save();
    ring(t);
  }
  function ring(t) {
    flash();
    if (panel.hidden) showToast(t);
    else if (!setupOn) { if (view === "news") show("news"); else drawTabs(); }
    drawBang();
    if (cfg.notify && document.hidden && window.Notification && Notification.permission === "granted") {
      try { new Notification("SHAPE", { body: t.title + ": " + (t.sub || "") }); } catch (e) { /* the page goes on without it */ }
    }
  }
  // What autopilot did for the person is kept among the alerts as settled: opening one shows what waited and how autopilot settled it.
  const DID = { "--proceed": "proceed", "--confirm": "confirm", "--retry": "retry", "--submit": "submit", "--keep": "keep", "--yes": "yes", "--no": "no" };
  function did(x) {
    const s = S(), t0 = x.todo, args = x.args || [], words = args[0] === "--reply" ? String(args[1] || "") : "";
    if (!cfg.lang || !cfg.model || !s.P || news.name !== s.name) return;
    if (x.wait) {
      if (x.wait * 1000 > Date.now()) notify({ said: "wait:" + x.wait, key: "wait", kind: "wait", title: w("autoTitle"), sub: w("autoWaits", { time: saidAt(x.wait) }),
        text: w(x.known ? "autoWaitsText" : "autoWaitsTry", { time: saidAt(x.wait) }), acts: [{ do: "swap", harness: x.harness }] });
      return;
    }
    if (x.similar != null) { gets.at = 0; getWatch(); }
    if (x.similar != null) return notify({ said: "similar:" + x.time, key: "similar:" + x.time, kind: "similar", stage: "cad", title: w("getTitle"), sub: w("getKept", { n: x.similar }),
      text: w("getTimeUp", { hours: x.hours, n: x.similar }) + (x.files ? " " + w("getQueued", { n: x.files }) : ""), acts: [{ do: "gets" }] });
    const how = x.fixes ? w("didFixes", { n: x.fixes, round: x.round, of: x.of })
      : w("did_" + (words ? "reply" : t0 && ["revise", "again", "takeback"].indexOf(t0.kind) >= 0 ? (t0.kind === "revise" ? "revise" : "again") : DID[args[0]] || "run"));
    const stage = x.fixes ? "system" : (t0 ? t0.stage : x.stage) || null, module = t0 ? t0.module : x.module;
    const title = stageWord(stage || "") + (module ? " " + module : ""), key = t0 ? "todo:" + todoKey(t0) : null;
    let t = news.threads.filter((y) => !y.done && (key ? y.key === key : !x.fixes && y.kind === "failed" && y.stage === stage && (!module || !(y.mods || []).length || y.mods.indexOf(module) >= 0)))[0];
    if (!t) {
      t = { id: "n" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6), key: "did:" + Date.now().toString(36), kind: "did", msgs: [], said: "", title: title,
        stage: stage, mods: t0 ? [t0.module, t0.from, t0.of].filter((m, i, all) => m && all.indexOf(m) === i) : module ? [module] : [], warn: false };
      news.threads = [t].concat(news.threads);
      say(x.fixes ? w("didWasFixes", { n: x.fixes }) : t0 ? w("didWas", { what: title }) : w("alertFailed", { what: title }),
        { thread: t.id, slot: "card", items: t0 ? brief(t0).filter(Boolean) : [], detail: t0 ? title + ": " + plain(t0.text) : null, alert: true });
    }
    Object.assign(t, { by: "autopilot", sub: how, time: Date.parse(x.time) || Date.now(), done: true, unread: false });
    if (t.kind === "todo") delete news.said[t.said];
    say(how, { thread: t.id, slot: "end", sent: words || undefined });
    while (news.threads.length > 20) {
      const gone = news.threads.filter((y) => y.done).pop() || news.threads[news.threads.length - 1];
      news.threads = news.threads.filter((y) => y !== gone);
    }
    save();
    if (!panel.hidden && !setupOn) { if (view === "news") show("news"); else drawTabs(); }
    drawBang();
  }
  function resolve(t) {
    if (t.done) return;
    t.done = true;
    t.unread = false;
    if (t.kind === "todo") delete news.said[t.said];
    say(w("resolved"), { thread: t.id, slot: "end" });
    remember(t, "", w("resolved"));
    if (!panel.hidden && !setupOn && view === "news") show("news");
    else if (!panel.hidden && !setupOn) drawTabs();
    drawBang();
  }
  // What was said in one conversation goes to all of them: the model reads it, and a related alert shows it in one line.
  function remember(t, q, a) {
    const n = { id: t.id, title: t === talk ? w("tabTalk") : t.title, mods: t.mods || [], stage: t.stage || null,
      q: q ? short(q, 140) : "", a: String(a || "").replace(/\s+/g, " ").trim().slice(0, 400), time: Date.now() };
    news.notes = news.notes.concat([n]).slice(-30);
    if (t !== talk) news.threads.filter((x) => x !== t && !x.done && related(x, t)).forEach((x) =>
      say(w("relatedNews", { title: t.title }) + "\n" + short(n.a, 120), { thread: x.id, slot: "related", acts: [{ do: "open", id: t.id }] }));
    save();
  }
  function showToast(t, ms) {
    toast.textContent = "";
    toast.className = t.warn ? "warn" : "";
    toast.append(cubie("tiny"), h("button", { type: "button", class: "toast-body", onclick: () => toggle(true, t.id) }, h("b", { text: t.title }), h("small", { text: t.sub || "" })),
      h("button", { type: "button", class: "ghost", "aria-label": w("close"), text: "×", onclick: hideToast }));
    toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(hideToast, ms || 9000);
  }
  function hideToast() { if (toast) toast.hidden = true; }
  function watch() {
    const s = S();
    if (!s || !panel || !cfg.lang || !cfg.model) return;
    if (!s.P) { was = {}; return; }
    if (news.name !== s.name) { load(s.name); if (!panel.hidden && !setupOn) show(view); drawBang(); }
    if (was.project !== s.name) { was = { project: s.name, st: {} }; ST.forEach((k) => { was.st[k] = A().stage(k).status; }); return; }
    if (s.example || s.received) return;
    nextDue();
    getWatch();
    const past = "shape.chat.did." + s.name, last = localStorage.getItem(past) || "", fresh = (s.did || []).filter((x) => x.time > last);
    if (fresh.length) { fresh.forEach(did); localStorage.setItem(past, fresh[fresh.length - 1].time); }
    const a = s.auto || {}, j = s.job || {}, idle = !a.on && !(s.P.running) && !j.running;
    const todos = idle ? A().todos().filter((t) => !A().held(t)) : [];
    ST.forEach((k) => {
      const now = A().stage(k).status, what = stageWord(k);
      if (now !== was.st[k] && now === "done") notify({ said: "done:" + k + ":" + A().stage(k).version, key: "done:" + k, kind: "done", title: what,
        sub: w("alertDone", { what: what }), stage: k, text: w("alertDone", { what: what }) });
      if (now !== was.st[k] && now === "failed") notify({ said: "failed:" + k + ":" + (j.since || ""), key: "failed:" + k, kind: "failed", warn: true, title: what,
        sub: w("alertFailed", { what: what }), stage: k, text: w("alertFailed", { what: what }), acts: [{ do: "failed" }] });
      was.st[k] = now;
    });
    if (!j.running && j.project === s.name && j.exit && j.since) {
      const what = stageWord(j.stage) + (j.module ? " " + j.module : ""), why = j.result && j.result.message;
      notify({ said: "job:" + j.since, key: "failed:" + j.stage + (j.module || ""), kind: "failed", warn: true, title: what, sub: w("alertFailed", { what: what }),
        stage: j.stage, mods: j.module ? [j.module] : [], text: w("alertFailed", { what: what }), detail: why ? what + ": " + why : null, acts: [{ do: "failed" }] });
    }
    news.threads.filter((t) => t.kind === "failed" && !t.done && t.stage && ["done", "running"].indexOf(A().stage(t.stage).status) >= 0).forEach(resolve);
    todos.forEach((t) => {
      const k = todoKey(t), b = brief(t);
      notify({ said: "todo:" + k, key: "todo:" + k, kind: "todo", title: where(t), sub: b[0], stage: t.stage, mods: [t.module, t.from, t.of].filter((x, i, all) => x && all.indexOf(x) === i),
        text: w("alertNeeds", { what: where(t) }), items: b.filter(Boolean), detail: where(t) + ": " + plain(t.text), acts: limitActs(t).concat([{ do: "show", todo: k }]) });
    });
    if (idle) {
      const now = todos.map((t) => "todo:" + todoKey(t));
      news.threads.filter((t) => t.kind === "todo" && !t.done && now.indexOf(t.key) < 0).forEach(resolve);
    }
    if (!a.on && a.why && a.time) notify({ said: "auto:" + a.time, key: "auto", kind: "auto", warn: true, title: w("autoTitle"), sub: short(a.why, 70),
      text: w("alertAutoStop", { why: short(a.why, 70) }), detail: a.why, acts: todos[0] ? [{ do: "show", todo: todoKey(todos[0]) }] : [] });
    if (a.on) news.threads.filter((t) => t.kind === "auto" && !t.done).forEach(resolve);
    if (!a.until) news.threads.filter((t) => t.kind === "wait" && !t.done).forEach(resolve);
    const m = s.machine;
    low = m && m.free_gb < m.need_gb ? low + 1 : 0;
    if (low === 3) {
      const said_ = w("wrongMemory", { free: m.free_gb, need: m.need_gb });
      notify({ said: "mem:" + Math.floor(Date.now() / 1800000), key: "mem", kind: "mem", warn: true, title: w("memTitle"), sub: short(said_, 70), text: said_ });
    }
    if (m && !low) news.threads.filter((t) => t.kind === "mem" && !t.done).forEach(resolve);
    const L = s.live || {}, quiet = {};
    (L.running || []).forEach((x) => {
      const q = x.session && x.session.quiet_s, k = "quiet:" + (x.module || x.stage);
      if (!(q && q >= (L.quiet_min || 15) * 60 && !x.session.busy)) return;
      const said_ = w("wrongQuiet", { who: x.module || stageWord(x.stage || ""), quiet: hm(q), stop: L.stall_min || 90 });
      quiet[k] = 1;
      notify({ said: k + ":" + Math.floor(q / 1800), key: k, kind: "quiet", warn: true, title: x.module || stageWord(x.stage || ""), sub: short(said_, 70),
        stage: x.stage, mods: x.module ? [x.module] : [], text: said_ });
    });
    (L.running || []).forEach((x) => {
      const u = x.usual;
      if (!u || u.ran_s < 2 * u.seconds || (s.P.running || {}).paused) return;
      const k = "long:" + (x.module || u.stage), what = stageWord(u.stage) + (x.module ? " " + x.module : "");
      quiet[k] = 1;
      notify({ said: k + ":" + u.stage + ":" + x.started, key: k, kind: "long", warn: true, title: what, sub: w("longSub", { ran: hm(u.ran_s) }), stage: u.stage, mods: x.module ? [x.module] : [],
        text: w(u.example ? "longTextExample" : "longText", { what: what, typical: hm(u.seconds), ran: hm(u.ran_s) }), acts: [{ do: "monitor" }] });
    });
    news.threads.filter((t) => (t.kind === "quiet" || t.kind === "long") && !t.done && !quiet[t.key]).forEach(resolve);
    panel.querySelectorAll(".acts .idle").forEach((b) => { b.disabled = A().working(); });
    drawBoxesSoon();
  }
  let boxTimer = 0, boxSig = "";
  function drawBoxesSoon() {
    const s = S(), sig = [s.name, editable(), failedNow(), !!s.P].join("|");
    if (sig === boxSig || panel.hidden || view !== "talk" || setupOn) return;
    boxSig = sig;
    clearTimeout(boxTimer);
    boxTimer = setTimeout(drawBoxes, 100);
  }
  function daily() {
    const today = new Date().toISOString().slice(0, 10);
    if (!cfg.lang || localStorage.getItem("shape.chat.version") === today) return;
    localStorage.setItem("shape.chat.version", today);
    ask.update(true);
  }

  document.addEventListener("DOMContentLoaded", () => {
    build();
    known = settle();
    window.addEventListener("focus", () => { if (!setupOn) settle(); });
    setInterval(watch, 3000);
    setTimeout(daily, 20000);
  });
  U.chat = { say: say, point: point, open: (to) => toggle(true, to), ask: ask, notify: notify, alerts: () => news.threads, tour: tour, auto: openAuto, word: w, made: made, files: getDialog };
})();
