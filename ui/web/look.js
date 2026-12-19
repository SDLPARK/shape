(function () {
  "use strict";
  // What the person sees, for the helper: the page as text (what is open, its tabs, buttons, boxes and lists, in the order of the
  // page) and a picture of the 3D view as it stands now. The helper gets both with each question.
  const U = (window.SHAPE_UI = window.SHAPE_UI || {});
  const A = () => U.app;
  const SKIP = { SCRIPT: 1, STYLE: 1, TEMPLATE: 1, NOSCRIPT: 1, CANVAS: 1, VIDEO: 1, IFRAME: 1 };
  const CONTROL = /^(BUTTON|TEXTAREA|INPUT|SELECT|IMG)$/, HOLDS = "textarea,input,select";
  const WIDE = 1280, HEAD = 3600, TAIL = 1800;
  const cut = (t, n) => (t.length > n ? t.slice(0, n - 1) + "…" : t);
  const one = (s, n) => cut(String(s || "").replace(/\s+/g, " ").trim(), n);
  // The words of an element as they read on the page: the pieces of its parts apart, not run together.
  function words(el, n) {
    const out = [], it = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let t = it.nextNode(); t; t = it.nextNode()) { const s = t.textContent.replace(/\s+/g, " ").trim(); if (s) out.push(s); }
    return cut(out.join(" "), n);
  }
  const shows = (el) => !el.hidden && (el.offsetParent !== null || el.tagName === "DIALOG" || getComputedStyle(el).position === "fixed");
  const on = (el) => /(^|\s)(on|active|sel|selected|current)(\s|$)/.test(typeof el.className === "string" ? el.className : "")
    || ["aria-pressed", "aria-selected", "aria-current"].some((k) => el.getAttribute(k) === "true");
  const flat = (el) => [].every.call(el.children, (c) => !SKIP[c.tagName] && !/^(BUTTON|TEXTAREA|INPUT|SELECT|IMG|UL|OL|TABLE|svg)$/.test(c.tagName)
    && getComputedStyle(c).display.indexOf("inline") === 0 && !c.querySelector("button,textarea,input,select,img"));
  const kind = (el) => el.tagName + "." + (typeof el.className === "string" ? el.className.split(/\s+/).filter((c) => !/^(on|active|sel|selected|current|open|need)$/.test(c))[0] || "" : "");

  function labelOf(el) {
    const lab = el.closest("label") || (el.id && document.querySelector('label[for="' + el.id + '"]'));
    return one(el.getAttribute("aria-label") || el.placeholder || (lab ? lab.textContent : "") || el.title, 100);
  }
  function fileOf(src) {
    const name = (A().S || {}).name, lead = name ? "/f/" + encodeURIComponent(name) + "/" : null, at = src.replace(/^https?:\/\/[^/]+/, "").split("?")[0];
    try { return lead && at.indexOf(lead) === 0 ? decodeURIComponent(at.slice(lead.length)) : null; } catch (e) { return null; }
  }
  function control(el) {
    const tag = el.tagName, off = el.disabled ? " (cannot be pressed now" + (el.title ? ": " + one(el.title, 90) : "") + ")" : "";
    if (tag === "BUTTON") return "[button] " + (words(el, 70) || one(el.getAttribute("aria-label") || el.title, 70) || "?") + (on(el) ? " (on)" : "") + off;
    if (tag === "TEXTAREA" || (tag === "INPUT" && /^(text|number|search|)$/.test(el.type))) {
      return "[box] " + (labelOf(el) || "no label") + (el.dataset.change ? " (the change box of this page)" : "") + ": "
        + (el.value.trim() ? '"' + one(el.value, 300) + '"' : "empty") + (el.readOnly || el.disabled ? " (cannot be typed into now)" : "");
    }
    if (tag === "INPUT" && /^(checkbox|radio)$/.test(el.type)) return "[" + el.type + "] " + (labelOf(el) || "?") + (el.checked ? " (on)" : " (off)") + off;
    if (tag === "SELECT") return "[choice] " + (labelOf(el) || "?") + ": " + one((el.selectedOptions[0] || {}).textContent, 80) + off;
    if (tag === "IMG") { const f = fileOf(el.currentSrc || el.src || ""); return "[picture] " + (one(el.alt || el.title, 80) || "no caption") + (f ? " (file " + f + ")" : ""); }
    return null;
  }

  function outline(root, rows, wide) {
    const out = [];
    const say = (line) => { if (line && out[out.length - 1] !== line) out.push(line); };
    // Many parts of one kind (the rows of a list, the cards of a panel): one line each, the first ones and the chosen one. The
    // other parts among them are read as they are.
    const listed = (kids, same) => {
      const keep = same.slice(0, rows).concat(same.filter((k, i) => i >= rows && on(k)).slice(0, 2));
      let told = false;
      kids.forEach((k) => {
        if (same.indexOf(k) < 0) return walk(k);
        if (keep.indexOf(k) >= 0) return k.querySelector(HOLDS) ? walk(k) : say("- " + words(k, wide) + (on(k) ? " (selected)" : ""));
        if (!told) { told = true; say("  (" + (same.length - keep.length) + " more like these)"); }
      });
    };
    const walk = (el) => {
      if (SKIP[el.tagName] || !shows(el)) return;
      const tag = el.tagName;
      if (CONTROL.test(tag)) return say(control(el));
      if (el.classList.contains("stage3d")) {
        const tags = [].map.call(el.querySelectorAll(".overlay > *"), (t) => words(t, 40)).filter(Boolean);
        say("[3D view]" + (tags.length ? " with the labels: " + cut(tags.join(", "), 700) : ""));
        return [].forEach.call(el.querySelectorAll("button"), (b) => { if (!b.closest(".overlay")) walk(b); });
      }
      if (tag === "svg") {
        const texts = [].map.call(el.querySelectorAll("text"), (t) => one(t.textContent, 40)).filter(Boolean);
        const name = one(el.getAttribute("aria-label") || (el.querySelector("title") || {}).textContent, 80);
        if (name || texts.length > 1) say("[drawing] " + [name, cut(texts.join(", "), 500)].filter(Boolean).join(": "));
        return;
      }
      if (/^H[1-6]$/.test(tag)) return say("# " + words(el, 120));
      if (tag === "A" && el.getAttribute("href")) return say("[link] " + words(el, 80));
      const kids = [].filter.call(el.children, shows);
      if (tag === "UL" || tag === "OL" || tag === "TBODY" || tag === "DL") return listed(kids, kids);
      const count = {};
      kids.forEach((k) => { if (!CONTROL.test(k.tagName)) count[kind(k)] = (count[kind(k)] || 0) + 1; });
      const most = Object.keys(count).sort((a, b) => count[b] - count[a])[0];
      if (most && count[most] >= 4) return listed(kids, kids.filter((k) => !CONTROL.test(k.tagName) && kind(k) === most));
      if (!el.children.length || flat(el)) return say(words(el, 320));
      [].forEach.call(el.childNodes, (n) => {
        if (n.nodeType === 3) say(one(n.textContent, 320));
        else if (n.nodeType === 1) walk(n);
      });
    };
    walk(root);
    // Buttons that stand side by side read as one line.
    return out.reduce((all, line) => {
      const last = all[all.length - 1] || "";
      if (line.indexOf("[button] ") === 0 && /^\[buttons?\] /.test(last)) all[all.length - 1] = "[buttons] " + last.replace(/^\[buttons?\] /, "") + " | " + line.slice(9);
      else all.push(line);
      return all;
    }, []);
  }

  // The page as text, short enough to read at once. A long page keeps its top and its foot, where the boxes and the buttons of
  // the step are.
  function page() {
    const S = A().S || {}, id = (x) => document.getElementById(x), parts = [];
    const part = (title, el, rows, wide, most) => {
      const text = el && shows(el) ? outline(el, rows, wide).join("\n") : "";
      if (text) parts.push(title + "\n" + (most && text.length > most ? cut(text, most) : text));
    };
    const dialog = id("dialog"), log = id("log"), view = id("view");
    if (dialog && dialog.open) part("A window is open on top of the page:", dialog, 12, 180, 2500);
    part("The top bar:", id("top"), 12, 80, 500);
    part("The stages (the open one is on):", id("rail"), 12, 80, 600);
    let body = view && shows(view) ? outline(view, 10, 170).join("\n") : "";
    if (body.length > HEAD + TAIL) body = outline(view, 5, 110).join("\n");
    if (body.length > HEAD + TAIL) {
      const head = body.slice(0, HEAD), tail = body.slice(-TAIL);
      body = head.slice(0, head.lastIndexOf("\n")) + "\n(the middle of the page is left out)" + tail.slice(tail.indexOf("\n"));
    }
    if (body) parts.push("The page (" + (S.view || "?") + (S.module ? ", module " + S.module : "") + "), from its top to its foot:\n" + body);
    if (log && !log.hidden) {
      parts.push("The log panel is open (" + one((id("log-title") || {}).textContent, 80) + "); its last lines:\n"
        + String((id("log-text") || {}).textContent || "").trim().split("\n").slice(-12).map((x) => one(x, 200)).join("\n"));
    }
    part("The monitor panel is open:", id("monitor"), 6, 120, 1200);
    return parts.join("\n\n");
  }

  // A picture of the 3D view of the page as it stands now, kept by the viewer for the helper to open; null when the page has none.
  async function picture() {
    const st = U.film && U.film.stage(), c = st ? U.film.grab(st, WIDE) : null;
    if (!c) return null;
    const blob = await new Promise((done) => c.toBlob(done, "image/jpeg", 0.86));
    return blob ? (await A().api("POST", "/api/chat/picture", blob)).picture || null : null;
  }

  U.look = { page: page, picture: picture };
})();
