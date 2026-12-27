(function () {
  "use strict";
  // The pages in Korean. The code writes its words in English; what comes onto the page is put into Korean here, from the words of the
  // viewer (ko_words.js) and, for what the agents wrote, from the translations kept with the project (/api/p/<name>/ko). A button keeps
  // its English word in data-en, for the code that looks for a button by its name.
  const root = document.documentElement, U = window.SHAPE_UI = window.SHAPE_UI || {}, HERE = "shape.lang";
  const local = () => { try { return JSON.parse(localStorage.getItem("shape.chat") || "{}"); } catch (e) { return {}; } };
  const guess = (navigator.language || "").slice(0, 2) === "ko" ? "ko" : "en";
  const lang = sessionStorage.getItem(HERE) || (root.hasAttribute("data-chosen") ? root.lang : local().lang) || guess;
  root.lang = lang;
  if (root.hasAttribute("data-chosen") && local().lang !== lang) localStorage.setItem("shape.chat", JSON.stringify(Object.assign(local(), { lang: lang })));
  const WORDS = window.SHAPE_KO || {}, SKIP = "#chat,#chat-toast,.lesson,#log-text,textarea,script,style,code,pre,.mono,.chip.id,#project,#lang,[translate=no]";
  const LETTERS = /[A-Za-z]{2}/, HANGUL = /[가-힣]/, ATTRS = ["title", "placeholder", "aria-label"];
  // A phrase with {} in it is a pattern. Beside a letter, {} does not go on inside the word.
  const lit = (t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const PATTERNS = Object.keys(WORDS).filter((k) => k.indexOf("{}") >= 0).sort((a, b) => b.length - a.length).map((k) => {
    const parts = k.split("{}");
    return [new RegExp("^" + parts.map((p, i) => lit(p) + (i === parts.length - 1 ? "" : /[A-Za-z]$/.test(p) ? "((?:[^A-Za-z].*?)?)" : i === parts.length - 2 && !parts[i + 1] ? "(.*)" : "(.+?)")).join("") + "$"), WORDS[k], k, parts];
  });
  // The words of a pattern are looked for in their order before it is tried: on a tooltip of thousands of letters a pattern of three {} takes minutes to fail.
  const may = (t, p) => { let at = 0; return t.startsWith(p[0]) && t.endsWith(p[p.length - 1]) && p.every((x) => { const i = t.indexOf(x, at); at = i + x.length; return i >= 0; }); };
  // The particle that fits the word before it: 이(가), 을(를), 은(는), 과(와), (으)로.
  function closed(c) {
    const n = c.charCodeAt(0) - 0xac00;
    return n >= 0 && n < 11172 ? n % 28 : /[013678LMNRlmnr]/.test(c) ? (/[178LlRr]/.test(c) ? 8 : 1) : 0;
  }
  const JOSA = { "이(가)": ["이", "가"], "을(를)": ["을", "를"], "은(는)": ["은", "는"], "과(와)": ["과", "와"], "(으)로": ["으로", "로"] };
  const josa = (t) => t.replace(/([^\s"”)])(["”)]?)(이\(가\)|을\(를\)|은\(는\)|과\(와\)|\(으\)로)/g, (x, c, q, k) => c + q + JOSA[k][closed(c) && !(k === "(으)로" && closed(c) === 8) ? 0 : 1]);
  let own = {}, can = false, name = null, busy = false;
  const cache = new Map();

  function set(to) {
    localStorage.setItem("shape.chat", JSON.stringify(Object.assign(local(), { lang: to })));
    return fetch("/api/bot", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ lang: to }) })
      .then((r) => { if (r.ok) sessionStorage.removeItem(HERE); else sessionStorage.setItem(HERE, to); }, () => sessionStorage.setItem(HERE, to)).then(() => location.reload());
  }
  // A long run of words fills a {} only after a colon: in the middle of a phrase it is a sentence of an agent that looks like one of ours.
  // Nor does it take in the end of one sentence and the next one.
  const fits = (x, k, i) => {
    const before = k.split("{}").slice(0, i + 1).join("{}");
    if (/[.!?] [A-Z]/.test(x || "") && !/[:(“".]\s*$/.test(before)) return false;
    return (x || "").split(" ").length < 9 || /[:(“"]\s*$/.test(before) || k.replace(/\{\}/g, "").trim().split(/\s+/).length > 4;
  };
  function one(t) {
    if (own[t]) return own[t];
    if (WORDS[t]) return WORDS[t];
    for (const [re, to, k, parts] of PATTERNS) {
      const m = may(t, parts) && re.exec(t);
      if (m && m.slice(1).every((x, i) => !/ · /.test(x || "") && fits(x, k, i))) return josa(to.replace(/\{(\d)\}/g, (x, n) => ko(m[n]) || m[n]));
    }
    const lead = /^([‹→←+✓] ?)(.+)$/.exec(t);
    if (lead) { const got = ko(lead[2]); return got && lead[1] + got; }
    const end = /^(.{2,}?)([:.,;…]|\s›|\s↗)$/.exec(t);
    return end && one(end[1]) ? one(end[1]) + end[2] : null;
  }
  const pieces = (t, cut, glue) => {
    const all = t.split(cut);
    if (all.length < 2) return null;
    const got = all.map((x) => (LETTERS.test(x) ? ko(x) : x));
    return got.every((x) => x !== null) ? got.join(glue) : null;
  };
  function ko(text) {
    const t = String(text).replace(/\s+/g, " ").trim();
    if (!LETTERS.test(t)) return null;
    if (!cache.has(t)) {
      cache.set(t, null);
      let got = one(t) || pieces(t, " · ", " · ") || pieces(t, /(?<=[.!?:;])\s+/, " ");
      if (!got && / · /.test(t)) { const some = t.split(" · ").map((x) => ko(x) || x); if (some.join(" · ") !== t) got = some.join(" · "); }
      cache.set(t, got);
    }
    return cache.get(t);
  }
  function text(node) {
    const p = node.parentElement;
    if (!p || !LETTERS.test(node.data) || p.closest(SKIP)) return;
    const got = ko(node.data);
    if (!got || got === node.data.trim()) return;
    const b = p.closest("button,summary,a");
    if (b) b.dataset.en = b.textContent.trim();
    node.data = /^\s*/.exec(node.data)[0] + got + /\s*$/.exec(node.data)[0];
  }
  function attrs(el) {
    if (el.closest(SKIP) && !el.matches("textarea")) return;
    ATTRS.forEach((k) => { const v = el.getAttribute(k), got = v && ko(v); if (got && got !== v) el.setAttribute(k, got); });
  }
  function walk(node) {
    if (node.nodeType === 3) return text(node);
    if (node.nodeType !== 1) return;
    attrs(node);
    const w = document.createTreeWalker(node, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    while (w.nextNode()) if (w.currentNode.nodeType === 3) text(w.currentNode); else attrs(w.currentNode);
  }

  // What the agents wrote and nobody has translated yet: the texts of the page that are still English sentences.
  const tried = new Set();
  function missing() {
    const out = new Set(), host = document.getElementById("view");
    if (!host) return [];
    const w = document.createTreeWalker(host, NodeFilter.SHOW_TEXT);
    while (w.nextNode()) {
      const p = w.currentNode.parentElement;
      if (!/[A-Za-z]{2,}[ ,]+[A-Za-z]{2,}/.test(w.currentNode.data) || p.closest(SKIP + ",option") || p.offsetParent === null) continue;
      w.currentNode.data.replace(/\s+/g, " ").split(" · ").map((t) => t.trim()).forEach((t) => {
        if (/[A-Za-z]{2,}[ ,]+[A-Za-z]{2,}/.test(t) && !HANGUL.test(t) && !(t in own) && !tried.has(t) && !ko(t)) out.add(t);
      });
    }
    return [...out];
  }
  async function load(project) {
    name = project; own = {}; can = false; tried.clear();
    if (lang !== "ko" || !project) return;
    try {
      const r = await fetch("/api/p/" + encodeURIComponent(project) + "/ko"), d = r.ok ? await r.json() : {};
      if (name === project) { own = d.rows || {}; can = !!d.can; cache.clear(); }
    } catch (e) { /* the page stays as the agents wrote it */ }
  }
  const auto = () => localStorage.getItem("shape.ko.auto." + name);
  async function translate() {
    const texts = missing().slice(0, 400), project = name, me = local();
    if (busy || !texts.length) return;
    busy = true;
    show();
    try {
      const d = await U.app.api("PUT", "/api/p/" + encodeURIComponent(project) + "/ko", { texts: texts, model: me.model || "claude-haiku-5-5" });
      texts.forEach((t) => tried.add(t));
      if (name === project) { Object.assign(own, d.rows || {}); cache.clear(); walk(document.getElementById("view")); }
      if (d.error || !Object.keys(d.rows || {}).length) { localStorage.removeItem("shape.ko.auto." + project); U.app.notify(d.error || "?"); }
    } catch (e) { localStorage.removeItem("shape.ko.auto." + project); U.app.notify(e.message); }
    busy = false;
    show();
  }
  function ask() {
    U.app.confirmThen("이 프로젝트의 영어 내용을 봇 모델이 한국어로 옮깁니다. 앞으로 여는 화면도 저절로 옮기고, 한 번 옮긴 글은 저장해 다시 씁니다. 모델 사용량이 조금 듭니다.", "번역하기", () => {
      localStorage.setItem("shape.ko.auto." + name, "1");
      translate();
    });
  }
  const buttons = () => document.querySelectorAll("button.translate");
  function show() {
    const n = can ? missing().length : 0;
    buttons().forEach((b) => { b.hidden = !n && !busy; b.disabled = busy; b.textContent = busy ? "번역하는 중" : "한국어로 번역"; });
    return n;
  }
  function button() {
    if (lang !== "ko") return null;
    const b = document.createElement("button");
    b.type = "button";
    b.className = "translate";
    b.hidden = true;
    b.title = "에이전트가 영어로 쓴 내용을 한국어로 옮깁니다";
    b.addEventListener("click", ask);
    return b;
  }
  if (lang === "ko") {
    new MutationObserver((rows) => rows.forEach((r) => {
      if (r.type === "childList") r.addedNodes.forEach(walk);
      else if (r.type === "characterData") text(r.target);
      else attrs(r.target);
    })).observe(root, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
    setInterval(() => { const n = document.hidden ? 0 : show(); if (n && !busy && auto() && document.documentElement.dataset.ready) translate(); }, 2500);
  }
  document.addEventListener("DOMContentLoaded", () => {
    if (lang === "ko") walk(document.body);
    document.querySelectorAll("#lang button").forEach((b) => { b.classList.toggle("on", b.dataset.lang === lang); b.addEventListener("click", () => { if (b.dataset.lang !== lang) set(b.dataset.lang); }); });
  });
  U.words = { lang: lang, set: set, ko: (t) => (lang === "ko" && ko(t)) || t, load: load, missing: missing, button: button, label: (b) => b.dataset.en || b.textContent.trim() };
})();
