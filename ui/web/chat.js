(function () {
  "use strict";
  // The SHAPE helper: a chat at the top right. Questions about where the work stands are answered from the page itself; free
  // questions, help with the request and the reason of a failure go to a model (flow/chat.py). What needs the person (a step
  // waits, fails or stalls, memory runs low, autopilot stops) comes as an alert. Each alert is its own short conversation; what is
  // said in one is passed on to the others, and a related alert shows it, so every conversation knows what was decided elsewhere.
  const U = window.SHAPE_UI, KEY = "shape.chat", SEEN = "shape.chat.seen", NEWS = "shape.chat.news.", MAIN = "main";
  const W = window.SHAPE_CHAT_WORDS;
  const ST = ["concept", "cad", "sim", "system"];
  const LINE = /(?:^|\n)[ \t]*Files:[ \t]*([^\n]*)\s*$/;
  const LABELS = { proceed: ["Accept"], reply: ["Send"], review: ["Accept as it is", "Send"], resume: ["Resume"], again: ["Try again"], takeback: ["Take back"],
    keep: ["Keep the CAD"], revise: ["Revise"], answers: ["Submit", "Review"], checks: ["Send", "Look"], isaac: ["Yes, test", "Test in Isaac Sim"] };
  const KEPT = ["who", "text", "items", "note", "detail", "warn", "cost", "acts", "slot", "alert", "sent"];
  const GUESS = (navigator.language || "").slice(0, 2) === "ko" ? "ko" : "en";
  let cfg = read(), models = null, panel = null, gear = null, tabs = null, list = null, boxes = null, box = null, btn = null, bang = null, toast = null;
  let mode = "ask", asking = false, view = "talk", setupOn = false, toastTimer = 0, fresh = 0;
  let talk = { id: MAIN, msgs: [] }, news = { name: null, threads: [], notes: [], said: {} };
  let was = {}, low = 0, estimate = null, estimateAt = 0;

  function read() { try { return JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { return {}; } }
  function keep() { localStorage.setItem(KEY, JSON.stringify(cfg)); }
  function w(k, v) {
    const s = (W[cfg.lang || GUESS] || W.en)[k] || W.en[k] || k;
    const say = (n) => { const t = v[n] != null ? String(v[n]) : ""; return n === "why" ? t.charAt(0).toUpperCase() + t.slice(1) : t; };
    return v ? s.replace(/\{(\w+)\}/g, (m, n) => say(n)) : s;
  }
  const A = () => U.app, S = () => U.app.S, h = (...a) => U.app.h(...a);
  const plain = (t) => String(t || "").replace(/\s*\((?:concept|cad|sim|system|isaac)[^)]*\)/g, "").replace(/`/g, "").trim();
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
    panel = h("section", { id: "chat", hidden: true, "aria-label": w("name") },
      h("header", {}, cubie("small"), h("b", { class: "grow", text: w("name") }), gear,
        h("button", { class: "ghost", "aria-label": w("close"), text: "×", onclick: () => toggle(false) })),
      tabs, list, boxes,
      h("footer", {}, box, h("button", { class: "primary", text: w("send"), onclick: send })));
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
    box.placeholder = here() === MAIN ? w("placeholder") : w("threadHint");
    panel.querySelector("header b").textContent = w("name");
    panel.querySelector("footer .primary").textContent = w("send");
  }
  function toggle(on, to) {
    panel.hidden = !on;
    hideToast();
    if (!on) return redraw();
    localStorage.setItem(SEEN, "1");
    drawBang();
    if (!cfg.lang || !cfg.model) return first();
    if (!talk.msgs.length) hello();
    const lit = news.threads.filter((t) => t.unread);
    show(to || (lit.length === 1 ? lit[0].id : lit.length ? "news" : view));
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
  function drawBang() {
    const unmet = !localStorage.getItem(SEEN);
    bang.hidden = !(unread() || unmet);
    bang.classList.toggle("first", unmet);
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
      h("span", { class: "news-text" }, h("b", { text: t.title }), h("small", { text: t.done ? w("resolved") : t.sub || "" })),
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
    else body.appendChild(h("p", { text: m.text }));
    if (m.items && m.items.length) body.appendChild(h("ol", { class: "pts" }, m.items.slice(0, MOST).map((r) => h("li", {}, r))));
    if (m.items && m.items.length > MOST) body.appendChild(h("small", { class: "sub", text: w("andMore", { n: m.items.length - MOST }) }));
    if (m.note) body.appendChild(h("small", { class: "sub", text: m.note }));
    if (m.sent) body.appendChild(h("details", { class: "sent" }, h("summary", { text: w("sent") }), h("p", { text: m.sent })));
    if (m.rows) body.appendChild(h("ul", {}, m.rows.map((r) => h("li", {}, r))));
    const acts = (m.actions || []).concat((m.acts || []).map((a) => act(a, tid))).filter(Boolean)
      .concat(m.detail ? [{ label: w("more"), once: true, fn: () => explain(m.detail, tid) }] : []);
    if (acts.length) body.appendChild(h("div", { class: "acts" }, acts.map((a) =>
      h("button", { class: a.primary ? "primary" : "", text: a.label, onclick: (e) => { if (a.once) e.target.disabled = true; a.fn(); } }))));
    if (m.cost) body.appendChild(h("small", { class: "sub", text: w("cost", { usd: usd(m.cost) }) }));
    n.appendChild(body);
    return (m.node = n);
  }
  // Buttons of an alert are kept as words, so they come back after the page is opened again.
  function act(a, tid) {
    if (a.do === "show") { const t = A().todos().filter((x) => todoKey(x) === a.todo)[0]; return t ? { label: w("showMe"), primary: true, fn: () => point(t) } : null; }
    if (a.do === "go") return { label: w("showMe"), fn: () => point({ stage: a.stage, module: a.module }) };
    if (a.do === "failed") return { label: w("q_failed"), fn: () => { you(w("q_failed"), tid); helper(w("q_failed"), "failed", tid); } };
    if (a.do === "open") return byId(a.id) ? { label: w("openNews"), fn: () => show(a.id) } : null;
    if (a.do === "update") return { label: w("q_update"), fn: () => { show("talk"); you(w("q_update")); ask.update(); } };
    return null;
  }
  function you(text, tid) { return say(text, { who: "person", thread: tid }); }
  const more = () => [{ label: w("tourOpen"), fn: () => tour() }, { label: w("q_library"), fn: () => A().go("library", null) }];
  function hello(ready) {
    say(w(ready ? "ready" : "hello") + "\n\n" + w("intro4"), { thread: MAIN, actions: more() });
  }

  // ---- the introduction: a large window, one page for each stage with a picture of the viewer ----
  const TOUR = [["0_lab"], ["1_request", "Input"], ["2_concept", "Concept"], ["3_cad", "CAD"], ["4_sim", "Simulation"], ["5_system", "System"], ["6_helper"]];
  function tour() {
    const old = document.getElementById("shape-tour"), end = TOUR.length - 1;
    if (old) old.dispatchEvent(new Event("leave"));
    return new Promise((done) => {
      let at = 0;
      const src = (i) => "/web/intro/" + TOUR[i][0] + (i === end ? "_" + (cfg.lang || GUESS) : "") + ".jpg";
      const img = h("img", { alt: "" }), text = h("div", { class: "tour-text" }), count = h("span", { class: "sub count" });
      const page = h("div", { class: "tour-page" }, h("figure", {}, img), text);
      const dots = h("nav", { class: "tour-nav" }, TOUR.map((p, i) => h("button", { type: "button", onclick: () => go(i) },
        i && i < end ? h("i", { text: i }) : null, h("span", { text: w("tour" + i + (i && i < end ? "t" : "s")) }))));
      const skip = h("button", { type: "button", class: "ghost", text: w("tourSkip"), onclick: () => leave() });
      const prev = h("button", { type: "button", text: w("tourPrev"), onclick: () => go(at - 1) });
      const next = h("button", { type: "button", class: "primary", onclick: () => (at === end ? leave() : go(at + 1)) });
      const pane = h("div", { id: "shape-tour", role: "dialog", "aria-modal": "true", "aria-label": w("tourTitle") },
        h("div", { class: "tour-card" },
          h("header", {}, cubie(), h("b", { text: w("tourTitle") }), count, h("span", { class: "grow" }),
            h("button", { type: "button", class: "ghost", "aria-label": w("close"), text: "×", onclick: () => leave() })),
          page, h("footer", {}, skip, dots, prev, next)));
      const key = (e) => { if (e.key === "Escape") leave(); else if (e.key === "ArrowRight") go(at + 1); else if (e.key === "ArrowLeft") go(at - 1); };
      function leave() { pane.remove(); document.removeEventListener("keydown", key); done(); }
      function go(i) {
        at = Math.max(0, Math.min(end, i));
        const stage = at > 0 && at < end;
        img.src = src(at);
        img.alt = w("tour" + at + "t");
        text.textContent = "";
        text.appendChild(h("div", { class: "tour-kick" }, h("span", { text: stage ? w("tourStep", { n: at }) : w("tour" + at + "s") }),
          stage ? h("span", { class: "tour-tab", text: w("tourTab", { tab: TOUR[at][1] }) }) : null));
        text.appendChild(h("h2", { text: w("tour" + at + "t") }));
        text.appendChild(h("p", { text: w("tour" + at + "a") }));
        text.appendChild(stage ? h("div", { class: "tour-do" }, h("b", { text: w("tourDo") }), h("p", { text: w("tour" + at + "b") })) : h("p", { text: w("tour" + at + "b") }));
        count.textContent = at + 1 + " / " + TOUR.length;
        dots.querySelectorAll("button").forEach((b, n) => { b.classList.toggle("on", n === at); b.classList.toggle("seen", n < at); });
        prev.hidden = at === 0;
        skip.hidden = at === end;
        next.textContent = w(at === end ? "tourGo" : "tourNext");
        page.classList.remove("swap");
        void page.offsetWidth;
        page.classList.add("swap");
      }
      TOUR.forEach((p, i) => { new Image().src = src(i); });
      pane.addEventListener("leave", leave);
      pane.addEventListener("click", (e) => { if (e.target === pane) leave(); });
      document.addEventListener("keydown", key);
      document.body.appendChild(pane);
      go(0);
      next.focus();
    });
  }

  // ---- first use: one question at a time (language, whether SHAPE is new, model, desktop notice) ----
  const bubble = (who, kids) => { list.appendChild(h("div", { class: "msg " + who }, who === "bot" ? cubie("tiny") : null, h("div", { class: "bubble" }, kids))); scroll(); };
  function question(step, text, extra, choices) {
    return new Promise((done) => {
      const tail = h("div", { class: "stack" }, extra, h("div", { class: "choices" }, choices.map(([label, value, primary]) => h("button", { type: "button", class: primary ? "primary" : "", text: label,
        onclick: () => { const v = typeof value === "function" ? value() : { label: label, value: value }; tail.remove(); bubble("person", h("p", { text: v.label })); done(v.value); } }))));
      bubble("bot", [h("small", { class: "sub step", text: step + " / 4" }), lines(text), tail]);
    });
  }
  let firstRun = 0;
  async function first() {
    const run = ++firstRun;
    if (!models) models = await A().api("GET", "/api/models").catch(() => ({ models: [] }));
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
      if (S().auto && S().auto.on) A().setAuto({ model: cfg.model });
    }
    if (cfg.notify == null) {
      cfg.notify = await question(4, w("firstNotify"), null, [[w("notifyYes"), true, true], [w("notifyNo"), false]]);
      keep();
      if (cfg.notify && window.Notification && Notification.permission === "default") Notification.requestPermission().catch(() => {});
    }
    talk.msgs = [];
    hello(true);
    show("talk");
    box.focus();
    redraw();
  }

  // ---- settings: language, model, desktop notice ----
  function settings() {
    if (!cfg.lang || !cfg.model) return first();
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
    const row = (name, ctl, hint) => h("div", { class: "set-row" }, h("b", { text: name }), ctl, hint ? h("small", { text: hint }) : null);
    list.appendChild(h("div", { class: "chat-set" },
      row(w("setLang"), langs),
      row(w("setModel"), pick, w("modelNote")),
      h("label", { class: "set-row line" }, h("span", {}, h("b", { text: w("setNotify") }), h("small", { text: w("setNotifyNote") })), note),
      h("button", { type: "button", class: "set-row line set-link", onclick: () => tour() }, h("b", { text: w("tourOpen") }), h("span", { class: "sub", text: "›" })),
      h("div", { class: "set-acts" }, h("button", { type: "button", text: w("cancel"), onclick: () => show(view) }),
        h("button", { type: "button", class: "primary", text: w("save"), onclick: () => {
          const changed = lang !== cfg.lang || pick.value !== cfg.model;
          cfg.lang = lang;
          cfg.model = pick.value;
          cfg.notify = note.checked;
          keep();
          relabel();
          if (cfg.notify && window.Notification && Notification.permission === "default") Notification.requestPermission().catch(() => {});
          if (S().auto && S().auto.on) A().setAuto({ model: cfg.model });
          news.threads.forEach((t) => t.msgs.forEach((m) => { delete m.node; }));
          show("talk");
          if (changed) say(w("saved", { model: nameOf(cfg.model) }), { thread: MAIN });
        } }))));
  }
  function modelSelect(value, only) {
    const rows = (models && models.models || []).filter((r) => !only || only(r)), pick = h("select", { "aria-label": w("pickModel") });
    ["Anthropic", "OpenAI"].forEach((maker) => {
      const of = rows.filter((r) => r.maker === maker);
      if (!of.length) return;
      const g = h("optgroup", { label: maker === "Anthropic" ? "Claude (Claude Code)" : "OpenAI (Codex)" });
      of.forEach((r) => g.appendChild(h("option", { value: r.id, text: r.name + (r.recommended ? " (" + w("recommended") + ")" : "")
        + (r.price && r.price[0] != null ? "  $" + r.price[0] + " / $" + r.price[1] : "") })));
      pick.appendChild(g);
    });
    pick.value = value || ((rows.filter((r) => r.recommended && r.family === "claude-sonnet")[0] || rows[0] || {}).id || "");
    return pick;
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
      mine && ["agent", ask.agent], has && ["summary", ask.summary], has && A().stage("system").status === "done" && ["video", ask.video], has && ["picture", ask.picture], ["find", ask.find], ["check", ask.check], ["update", ask.update], mine && ["report", ask.report]].filter(Boolean);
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
    if (["revise", "resume", "answers", "takeback", "keep", "again", "isaac"].indexOf(t.kind) >= 0) return two(t.kind);
    return [short(plain(t.text)), ""];
  }
  function card(t, more) {
    const others = A().todos().filter((x) => x !== t && !A().held(x)).length;
    return Object.assign({ items: brief(t).filter(Boolean), detail: where(t) + ": " + plain(t.text), note: others ? w("otherTodos", { n: others }) : null,
      actions: [{ label: w("showMe"), primary: true, fn: () => point(t) }] }, more || {});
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
      if (c.r && c.live) {
        const per = (e.steps[c.r.stage] || {}).seconds;
        if (per) out.push(w("timeStep", { ran: hm(c.live.age_s), typical: hm(per), left: hm(Math.max(per - (c.live.age_s || 0), 60)) }));
      }
      if (left.seconds) out.push(w("timeRest", { rest: hm(left.seconds), n: e.projects }));
      if (left.seconds && left.early) out.push(w("guessModules", { n: left.early }));
      if (left.seconds && left.missing) out.push(w("notCounted"));
      if (!out.length) out.push(s.P && left.none ? w("timeDone") : w("timeUnknown"));
      say(out.join(" "));
    },
    async cost() {
      const e = await est(), s = S();
      const spent = ST.reduce((a, k) => a + (A().stage(k).cost_usd || 0), 0);
      const out = [spent ? w("costSoFar", { spent: usd(spent) }) : w("costNone")];
      const left = e ? remaining(e) : null;
      if (left && left.usd) out.push(w("costRest", { rest: usd(left.usd), n: e.projects }));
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
    auto() {
      const s = S(), a = s.auto || {}, rounds = h("input", { type: "number", min: 0, max: 20, value: a.cycles != null ? a.cycles : 3, style: "width:64px" });
      const cap = h("input", { type: "number", min: 0, step: 10, value: a.cap_usd || "", placeholder: w("noCap"), style: "width:80px" });
      if (a.on) return say(w("autoOn", { model: nameOf(a.model || cfg.model), cycles: a.cycles }) + (a.cap_usd ? " " + w("capSet", { cap: "$" + a.cap_usd }) : ""), { actions: [{ label: w("turnOff"), fn: () => A().setAuto({ on: false }).then(() => say(w("autoTurnedOff"), { thread: MAIN })) }] });
      const m = say(w("autoOff"), { actions: [{ label: w("turnOn"), primary: true, once: true, fn: () =>
        A().setAuto({ on: true, used: 0, cycles: Math.max(0, Math.min(20, Math.round(Number(rounds.value) || 0))), model: cfg.model, cap_usd: Number(cap.value) > 0 ? Number(cap.value) : null })
          .then(() => say(w("autoTurnedOn", { model: nameOf(cfg.model) }), { thread: MAIN })) }] });
      m.node.querySelector(".acts").prepend(h("label", { class: "row sub" }, w("rounds"), rounds), h("label", { class: "row sub" }, w("cap"), cap));
    },
    async agent() {
      const s = S(), now = (s.agent || {}).id;
      if (!models) models = await A().api("GET", "/api/models").catch(() => ({ models: [] }));
      const pick = modelSelect(now);
      const m = say(w("agentNow", { model: nameOf(now) }) + "\n\n" + w("agentHow"), { thread: MAIN, actions: [{ label: w("agentChange"), primary: true, fn: () => {
        if (!pick.value || pick.value === now) return;
        A().confirmThen(w("agentWarn", { model: nameOf(pick.value) }), w("agentChange"), async () => {
          try {
            s.agent = await A().api("PUT", "/api/p/" + encodeURIComponent(s.name) + "/agent", { model: pick.value });
            say(w("agentDone", { model: nameOf(s.agent.id) }), { thread: MAIN });
          } catch (e) { say(w("error", { why: e.message }), { thread: MAIN, warn: true }); }
        });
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
      say(w("updateSome", { n: r.behind }), { thread: MAIN, rows: [h("code", { text: r.how.join("\n") })].concat((r.new || []).map((x) => h("span", { class: "sub", text: x }))) });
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
    return estimate && estimate.projects ? estimate : null;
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
      modules: A().modules().map((m) => ({ id: m.id, name: m.name, cad: (m.cad || {}).status, sim: (m.sim || {}).status })),
      todos: A().todos().map((t) => ({ stage: t.stage, module: t.module, kind: t.kind, text: plain(t.text).slice(0, 400) })),
      running: s.P.running || null, job: { stage: j.stage, module: j.module, running: j.running, exit: j.exit, tail: (j.tail || []).slice(-40) },
      autopilot: s.auto, memory: s.machine, problems: problems().map((p) => p.detail) };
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
  async function helper(text, kind, tid) {
    const s = S(), t = byId(tid || here()) || talk;
    if (!cfg.model) return first();
    if (asking) return;
    asking = true;
    const how = kind || (t === talk ? mode : "ask");
    const wait = say(w("thinking"), { thread: t.id, temp: true });
    wait.node.querySelector(".bubble").prepend(h("span", { class: "spin" }));
    try {
      const at = s.P && !s.example && !s.received ? "/api/p/" + encodeURIComponent(s.name) + "/chat" : "/api/chat", td = how === "ask" && at !== "/api/chat" ? todoOf(t) : null;
      const r = await A().api("POST", at, { text: text, lang: cfg.lang, model: cfg.model, mode: how, log: logOf(), state: state(),
        fields: how === "interview" ? (s.input || {}).fields : undefined,
        history: t.msgs.filter((m) => m.text && !m.alert && !m.temp && m.slot !== "related").slice(-10).map((m) => ({ who: m.who, text: m.text })),
        topic: t === talk ? undefined : topicOf(t), notes: notesFor(t),
        todo: td ? { kind: td.kind, stage: td.stage, module: td.module, request: td.request, plan: td.plan, text: td.text } : undefined });
      unsay(wait, t);
      if (r.error) return say(w("error", { why: r.error }), { thread: t.id, warn: true });
      if (r.do) {
        say(r.answer, { thread: t.id, cost: r.cost_usd, sent: r.do.say || null });
        remember(t, text, r.answer);
        if (!(await A().run(r.do.stage, r.do.module, r.do.args))) say(w("actFailed"), { thread: t.id, warn: true });
        return;
      }
      const take_ = r.fields && Object.keys(r.fields).length ? [{ label: w("take"), primary: true, once: true, fn: () => take(r.fields) }] : [];
      say(r.answer, { thread: t.id, actions: take_, acts: r.go ? [{ do: "go", stage: r.go.view, module: r.go.module }] : [], cost: r.cost_usd,
        detail: how === "explain" || how === "interview" ? null : r.answer });
      if (how !== "interview" && text) remember(t, how === "explain" ? w("moreAsk") : text, r.answer);
    } catch (e) {
      unsay(wait, t);
      say(w("error", { why: e.message }), { thread: t.id, warn: true });
    } finally { asking = false; }
  }
  async function take(fields) {
    const s = S();
    if (!editable()) return say(w("writeClosed"), { thread: MAIN });
    const now = Object.assign({}, (s.input || {}).fields || {});
    Object.keys(fields).forEach((k) => {
      const m = LINE.exec(now[k] || "");
      now[k] = fields[k].trimEnd() + (m ? "\n\nFiles: " + m[1] : "");
    });
    try {
      s.input = await A().api("PUT", "/api/p/" + encodeURIComponent(s.name) + "/input", now);
      A().go("input");
      say(w("taken"), { thread: MAIN });
    } catch (e) { say(w("error", { why: e.message }), { thread: MAIN, warn: true }); }
  }
  function send() {
    const text = box.value.trim();
    if (!text) return;
    box.value = "";
    box.style.height = "";
    if (view === "news") show("talk");
    you(text);
    helper(text, here() === MAIN ? mode : "ask");
  }

  // ---- show the next button ----
  function point(t) {
    const s = S(), view_ = t.stage === "isaac" ? "system" : t.stage || "input";
    if (t.kind === "checks") s.query = { tab: t.stage === "cad" ? "cautions" : "checks" };
    if (s.view !== view_ || (t.module && s.module !== t.module)) A().go(view_, t.module || null, t.kind === "checks");
    let tries = 0;
    const find = () => {
      const host = document.getElementById("view"), names = LABELS[t.kind] || [];
      const all = [].slice.call(host.querySelectorAll("button")).filter((b) => !b.disabled && b.offsetParent);
      let el = names.map((n) => all.filter((b) => b.textContent.trim() === n)[0]).filter(Boolean)[0];
      if (!el && (t.kind === "reply" || t.kind === "proceed")) el = host.querySelector("textarea:not([readonly])");
      if (!el && view_ === "input") el = [].slice.call(host.querySelectorAll(".field.need textarea"))[0] || null;
      el = el || all.filter((b) => b.classList.contains("primary"))[0];
      if (!el) { if (++tries < 12) return setTimeout(find, 300); return say(w("noButton")); }
      el.scrollIntoView({ block: "center", behavior: "smooth" });
      setTimeout(() => glide(el), 350);
    };
    setTimeout(find, 300);
  }
  function glide(el) {
    const r = el.getBoundingClientRect(), from = btn.getBoundingClientRect(), hand = cubie("hand");
    hand.style.left = from.left + "px";
    hand.style.top = from.top + "px";
    document.body.appendChild(hand);
    requestAnimationFrame(() => { hand.style.left = (r.left + r.width / 2 - 14) + "px"; hand.style.top = (r.bottom - 6) + "px"; });
    el.classList.add("chat-point");
    if (el.tagName === "TEXTAREA") setTimeout(() => el.focus(), 700);
    setTimeout(() => { el.classList.remove("chat-point"); hand.remove(); }, 6000);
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
  function resolve(t) {
    if (t.done) return;
    t.done = true;
    t.unread = false;
    if (t.kind === "todo") delete news.said[t.said];
    say(w("resolved"), { thread: t.id, slot: "end" });
    remember(t, "", w("resolved"));
    if (!panel.hidden && !setupOn && view === "news") show("news");
    else if (!panel.hidden && !setupOn) drawTabs();
    drawBadge();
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
  function showToast(t) {
    toast.textContent = "";
    toast.className = t.warn ? "warn" : "";
    toast.append(cubie("tiny"), h("button", { type: "button", class: "toast-body", onclick: () => toggle(true, t.id) }, h("b", { text: t.title }), h("small", { text: t.sub || "" })),
      h("button", { type: "button", class: "ghost", "aria-label": w("close"), text: "×", onclick: hideToast }));
    toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(hideToast, 9000);
  }
  function hideToast() { if (toast) toast.hidden = true; }
  function watch() {
    const s = S();
    if (!s || !panel || !cfg.lang || !cfg.model) return;
    if (!s.P) { was = {}; return; }
    if (news.name !== s.name) { load(s.name); if (!panel.hidden && !setupOn) show(view); drawBadge(); }
    if (was.project !== s.name) { was = { project: s.name, st: {} }; ST.forEach((k) => { was.st[k] = A().stage(k).status; }); return; }
    if (s.example || s.received) return;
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
        text: w("alertNeeds", { what: where(t) }), items: b.filter(Boolean), detail: where(t) + ": " + plain(t.text), acts: [{ do: "show", todo: k }] });
    });
    if (idle) {
      const now = todos.map((t) => "todo:" + todoKey(t));
      news.threads.filter((t) => t.kind === "todo" && !t.done && now.indexOf(t.key) < 0).forEach(resolve);
    }
    if (!a.on && a.why && a.time) notify({ said: "auto:" + a.time, key: "auto", kind: "auto", warn: true, title: w("autoTitle"), sub: short(a.why, 70),
      text: w("alertAutoStop", { why: short(a.why, 70) }), detail: a.why, acts: todos[0] ? [{ do: "show", todo: todoKey(todos[0]) }] : [] });
    if (a.on) news.threads.filter((t) => t.kind === "auto" && !t.done).forEach(resolve);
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
    news.threads.filter((t) => t.kind === "quiet" && !t.done && !quiet[t.key]).forEach(resolve);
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
    setInterval(watch, 3000);
    setTimeout(daily, 20000);
  });
  U.chat = { say: say, point: point, open: (to) => toggle(true, to), ask: ask, notify: notify, alerts: () => news.threads, tour: tour };
})();
