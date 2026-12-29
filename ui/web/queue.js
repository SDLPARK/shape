(function () {
  "use strict";
  // The queue of changes, beside the pages: what the person wants changed is written down while the agents work, and goes together when the
  // running step ends (ui/changes.py). The person can also stop the running step so that the queue goes first.
  const U = window.SHAPE_UI, A = U.app, S = A.S, h = A.h, $ = (id) => document.getElementById(id), KEY = "shape.queue";
  const NAMES = { concept: "Concept", cad: "CAD", sim: "Simulation", system: "System", isaac: "Isaac Sim", extension: "Extension" };
  const WAITS = { concept: "Waits until the concept is accepted", asks: "Waits for your answer to the agent", made: "Waits until it is made", failed: "Waits: this step failed",
    limit: "Waits for the usage limit", given: "This is not changed here", gone: "This module is no longer there" };
  const label = (x) => A.join([NAMES[x.stage] || x.stage, x.module]);
  let project = null, edit = null, at = "", picked = false, drawn = "", showDone = false;

  const target = h("select", { "aria-label": "What to change", onchange: () => { picked = true; } });
  const words = h("textarea", { rows: 3, placeholder: "What should change", onkeydown: (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) write(); } });
  const list = h("div", { class: "queue-list" }), top = h("div", { class: "queue-top" });

  async function put(body) {
    try {
      S.queue = await A.api("PUT", "/api/p/" + encodeURIComponent(S.name) + "/queue", body);
      draw();
      A.schedule(1500);
      return true;
    } catch (e) { A.notify(e.message); }
  }
  async function add(stage, module, text) {
    const ok = await put({ add: { stage: stage, module: module || null }, text: text });
    if (ok) show(true);
    return ok;
  }
  function write() {
    if (!target.value) return target.focus();
    A.typed(words, async (text) => {
      const to = target.value.split(":");
      if (await add(to[0], to[1], text)) { words.value = ""; picked = false; draw(); }
    });
  }
  function targets() {
    const out = A.applies("concept") ? [["concept", "Concept"]] : [];
    A.modules().forEach((m) => {
      if (m.needs_cad) out.push(["cad:" + m.id, A.join(["CAD", m.id, m.name])]);
      if (!m.static || (m.sim || {}).record || (m.sim || {}).kinematics) out.push(["sim:" + m.id, A.join(["Simulation", m.id, m.name])]);
    });
    return out;
  }
  // The composer follows the page that is open, until the person picks something else.
  function aim() {
    const all = targets(), page = A.join([S.view, S.module]), was = target.value;
    if (page !== at) { at = page; picked = false; }
    const want = picked ? was : S.view === "cad" || S.view === "sim" ? S.view + ":" + S.module : "concept";
    if (JSON.stringify(all) !== target.dataset.all) {
      target.dataset.all = JSON.stringify(all);
      target.textContent = "";
      target.appendChild(h("option", { value: "", text: "Pick what to change" }));
      all.forEach(([v, t]) => target.appendChild(h("option", { value: v, text: t })));
    }
    target.value = all.some((x) => x[0] === want) ? want : "";
  }

  function item(x) {
    const open = h("button", { class: "ghost queue-at", text: label(x), onclick: () => A.go(x.stage, x.module) });
    if (edit === x.id) {
      const box = h("textarea", { rows: 3 }), end = () => { edit = null; draw(); };
      box.value = x.text;
      setTimeout(() => box.focus(), 0);
      return h("div", { class: "queue-item" }, h("div", { class: "row" }, open), box, h("div", { class: "row" }, h("span", { class: "grow" }),
        h("button", { text: "Cancel", onclick: end }),
        h("button", { class: "primary", text: "Save", onclick: () => A.typed(box, (text) => { edit = null; put({ id: x.id, text: text }); }) })));
    }
    const say = x.state === "running" ? h("span", { class: "row sub" }, h("span", { class: "spin" }), "Being applied") : x.state === "failed" ? h("span", { class: "err", text: x.why || "It did not end well" })
      : x.same ? h("span", { class: "sub", text: x.answer || "Nothing had to change" }) : x.wait ? h("span", { class: "sub", text: WAITS[x.wait] }) : null;
    return h("div", { class: "queue-item " + x.state }, h("div", { class: "row" }, open, h("span", { class: "grow" }),
      x.state === "failed" ? h("button", { class: "ghost", text: "Try again", onclick: () => put({ id: x.id, text: x.text }) }) : null,
      x.state === "waiting" || x.state === "failed" ? h("button", { class: "ghost", text: "Edit", onclick: () => { edit = x.id; draw(); } }) : null,
      x.state === "running" ? null : h("button", { class: "ghost", "aria-label": "Remove", title: "Remove", text: "×", onclick: () => put({ id: x.id, remove: true }) })),
      h("p", { text: x.text, translate: "no" }), say);
  }
  function head(q, waiting) {
    const r = S.job && S.job.running ? S.job : S.P && S.P.running, out = [];
    if (r) out.push(h("div", { class: "row" }, h("span", { class: "spin" }), h("span", { class: "grow", text: A.join([r.project && r.project !== S.name ? A.shown(r.project) : "", label(r)]) })));
    if (q.until && q.until * 1000 > Date.now()) out.push(h("div", { class: "sub", text: "Usage limit: goes on at " + new Date(q.until * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) }));
    if (waiting && r && q.first) out.push(h("button", { class: "primary", text: "Stop this step, apply these first", onclick: (e) => { e.target.disabled = true; put({ first: true }); } }));
    if ((waiting || q.stopped) && !r && (!q.go || q.until)) out.push(h("button", { class: "primary", text: "Apply now", onclick: () => put({ go: true }) }));
    if (q.stopped) out.push(h("div", { class: "row queue-stopped" }, h("b", { text: label(q.stopped) }), h("span", { class: "grow", text: "goes on after these" }),
      h("button", { class: "ghost", text: "×", title: "Do not go on with it", "aria-label": "Do not go on with it", onclick: () => put({ drop: true }) })));
    return out;
  }
  function draw() {
    const q = S.queue, rows = q ? q.items : [], open = rows.filter((x) => x.state !== "done"), done = rows.filter((x) => x.state === "done").reverse(), button = $("queue"), panel = $("changes");
    if (project !== S.name) { project = S.name; edit = null; words.value = ""; }
    const on = !!q && localStorage.getItem(KEY) === "1", now = JSON.stringify([S.name, q, on, edit, showDone, S.job && [S.job.running, S.job.stage, S.job.module, S.job.project], S.P && S.P.running]);
    button.hidden = !q;
    panel.hidden = !on;
    document.body.classList.toggle("queued", on);
    if (q) aim();
    if (now === drawn || (edit !== null && document.activeElement.tagName === "TEXTAREA" && list.contains(document.activeElement))) return;
    drawn = now;
    button.textContent = "";
    button.append(h("span", { text: "Changes" }), open.length ? h("b", { class: "count", text: String(open.length) }) : "");
    button.classList.toggle("on", on);
    if (!q) return;
    top.textContent = "";
    top.append(...head(q, open.some((x) => x.state === "waiting")));
    list.textContent = "";
    list.append(...open.map(item));
    if (done.length) {
      const more = h("details", { class: "queue-done", ontoggle: () => { showDone = more.open; } }, h("summary", {}, h("span", { text: "Done" }), " " + done.length), done.map(item),
        h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { class: "ghost", text: "Clear", onclick: () => put({ clear: true }) })));
      more.open = showDone;
      list.append(more);
    }
  }
  function show(on) {
    localStorage.setItem(KEY, on ? "1" : "");
    draw();
  }
  $("changes").append(h("header", {}, h("b", { text: "Changes" }), h("span", { class: "grow" }), h("button", { class: "ghost", text: "×", "aria-label": "Close", onclick: () => show(false) })),
    top, list, h("footer", {}, target, words, h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { text: "Add", onclick: write }))));
  $("queue").addEventListener("click", () => show($("changes").hidden));
  U.queue = { draw: draw, add: add, show: show };
})();
