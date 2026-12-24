(function () {
  "use strict";
  // The short view of a stage: what it is, a few numbers, what the person has to look at (in red) and the next thing to press.
  // The full view is drawn as before and stays behind "Move to Detail"; which of the two is shown is kept for each stage.
  const U = window.SHAPE_UI, A = U.app, h = A.h, S = A.S, KEY = "shape.detail", root = document.documentElement;
  const VIEWS = ["input", "concept", "cad", "sim", "system"], MOST = 3;
  let open = {}, deep = false, now = null, view3 = null;
  try { open = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch (e) { open = {}; }
  const detailed = () => deep || !!open[S.view];
  const files = {};
  const read = (rel, key) => {
    const k = S.name + "|" + rel + "|" + (key || "");
    if (!rel) return null;
    if (!(k in files)) { files[k] = null; A.readJson(rel).then((d) => { files[k] = d; }, () => { files[k] = false; }).then(() => draw(true)); }
    return files[k] || null;
  };
  const amount = (v) => Number(v).toLocaleString("en-US");
  const first = (text, n) => {
    const t = U.words.ko(String(text || "").replace(/\s+/g, " ").trim()), one = (/^(.{20,}?[.!?;])(\s|$)/.exec(t) || [null, t])[1];
    if (t.length <= (n || 170)) return t;
    return one.endsWith(";") ? one.slice(0, -1) + "." : one.length > (n || 170) ? one.slice(0, (n || 170) - 1).replace(/[\s,;:]+\S*$/, "") + "…" : one;
  };
  const name = (m, D) => (((D || {}).modules || []).filter((x) => x.id === m.id)[0] || {}).title || String(m.title || m.name || "").replace(/_/g, " ");
  const does = (m, D) => (((D || {}).modules || []).filter((x) => x.id === m.id)[0] || {}).purpose;
  const plain = (t) => String(t || "").replace(/\s*\((?:concept|cad|sim|system|isaac|--)[^)]*\)/g, "").trim();
  const fact = (value, label, bad) => h("div", { class: "fact" + (bad ? " must" : "") }, h("b", { class: "num", text: value }), h("span", { text: label }));
  // What the person has to look at. Each row: the words, and where it is shown in full.
  const must = (rows) => {
    const all = rows.filter(Boolean);
    return all.length ? h("section", { class: "must-see" }, h("h3", { text: "Look at this" }), h("ul", {}, all.slice(0, MOST).map((r) => h("li", {}, h("span", { text: r.text }),
      r.go ? h("button", { type: "button", class: "ghost", text: "See it", onclick: r.go }) : null))),
    all.length > MOST ? h("button", { type: "button", class: "ghost", text: (all.length - MOST) + " more in Detail", onclick: () => toDetail() }) : null) : null;
  };
  const list = (rows) => h("ul", { class: "list short" }, rows.map((r) => h("li", { class: "pick", "data-module": r.id, onclick: r.pick }, h("div", { class: "head" }, A.dot(r.dot), A.chip(r.id, "id"),
    h("span", { class: "title", text: r.name }), h("span", { class: "grow" }), r.bad ? h("span", { class: "must", text: r.bad }) : null), r.text ? h("div", { class: "note one", text: r.text }) : null)));
  const link = (href, text, cls) => h("a", { class: "button " + (cls || ""), href: href, download: "", text: text });
  const see = (view, module, query) => () => { S.query = query || {}; deep = true; A.go(view, module || null, true); };

  function waiting(stage, module) {
    return A.todos().filter((t) => t.stage === stage && !A.held(t) && (!module || !t.module || t.module === module)).map((t) => ({
      text: t.kind === "proceed" ? { concept: (read(A.stage("concept").design, A.stage("concept").version || S.stamp.length) || {}).layout ? "Look at the layout check, then press Confirm layout." : "Read the concept, then press Accept.", cad: "Look at the CAD, then press Accept." }[stage] || "Look at the result, then press Accept."
        : t.kind === "checks" ? (t.failed || []).length + " checks failed." : t.kind === "answers" ? "The agent asks you about this model." : t.kind === "isaac" ? "Choose whether to test the assets in Isaac Sim."
          : first(plain(t.text), 150), go: t.module && !module ? () => A.go(stage, t.module) : null }));
  }
  const problems = () => (read(((S.P || {}).requirements || {}).file || (A.stage("system") || {}).verification, (A.stage("system") || {}).version) || {}).problems || [];
  function found(stage, module) {
    return problems().filter((p) => !stage || (p.back_to && p.back_to.stage === stage && (!module || !p.back_to.module || p.back_to.module === module)))
      .map((p) => ({ text: p.id + ": " + first(p.reason, 150), go: see("system", null, { tab: "problems", problem: p.key || p.id }) }));
  }

  const parts = {
    concept() {
      const st = A.stage("concept"), D = read(st.design, st.version || S.stamp.length);
      if (!D || !D.modules) return [h("p", { class: "sub", text: "Reading the concept." })];
      const m = D.modules.filter((x) => x.id === S.module)[0], t = D.totals || {}, c = t.cost, unit = (c || {}).unit || "";
      if (m) {
        return [back("All modules", () => view3 && view3.pick && view3.pick(null)), h("h3", { class: "what", text: m.title || m.name }), h("p", { text: first(m.purpose, 230) }),
          h("div", { class: "facts" }, m.cost && m.cost.high != null ? fact(amount(m.cost.low) + "–" + amount(m.cost.high), unit || "cost") : null, m.power_w != null ? fact(m.power_w + " W", "power") : null),
          must((m.open || []).map((x) => ({ text: first(x, 150) }))), view3 && view3.place && view3.place(), m.equipment && (m.equipment.maker || m.equipment.model) ? h("p", { class: "sub", text: [m.equipment.maker, m.equipment.model].filter(Boolean).join(" ") }) : null];
      }
      const fail = A.once(D.checks).map((g) => g[0]).filter((x) => x.status === "fail"), over = c && c.limit != null && c.high > c.limit, peak = t.peak_w != null ? t.peak_w : t.power_w;
      return [h("p", { class: "lead", text: "This is the layout the agent proposes. Press a module to see what it does" + (S.example || S.received ? "." : " or to move it.") }),
        h("div", { class: "facts" }, fact(String(D.modules.length), "modules"), c ? fact(amount(c.low) + "–" + amount(c.high), (unit || "cost") + (c.limit != null ? ", budget " + amount(c.limit) : ""), over) : null,
          t.time_s ? fact(Math.round(t.time_s.stated / 60) + " min", "one batch") : null,
          peak != null ? fact(amount(peak) + " W", t.power_limit_w != null ? "power, limit " + amount(t.power_limit_w) + " W" : "power", t.power_limit_w != null && peak > t.power_limit_w) : null),
        must(waiting("concept").concat(fail.map((x) => ({ text: first(x.reason, 150), go: see("concept", null, { tab: "checks", check: x.id }) })), found("concept"), (D.questions || []).map((q) => ({ text: first(q.text, 150) })))),
        list(D.modules.map((x) => ({ id: x.id, name: x.title || x.name, text: first(x.purpose, 110), pick: () => view3 && view3.pick && view3.pick(x.id) })))];
    },
    cad() {
      const st = A.stage("concept"), D = read(st.design, st.version), m = S.module && A.moduleOf(S.module);
      const bad = (x) => { const c = read((x.cad || {}).check, (x.cad || {}).version); return ((c || {}).problems || []); };
      if (m) {
        const cad = m.cad || {}, got = read(cad.trace, cad.version), T = got || {}, ex = T.explain || {}, look = (T.cautions || []).filter((c) => c.status === "needs_check");
        return [back("All modules", () => view3 && view3.pick && view3.pick(null)), h("h3", { class: "what", text: name(m, D) }),
          h("p", { text: cad.status === "running" ? "The agent is drawing the CAD." : ex.summary ? first(does(m, D) || ex.summary, 260) : cad.trace && !got ? "Reading the CAD." : !m.needs_cad ? "This module needs no new CAD." : cad.status === "failed" ? "The last step failed." : "No CAD yet." }),
          must(waiting("cad", m.id).concat(bad(m).map((p) => ({ text: first(p, 150), go: see("cad", m.id, { tab: "cautions" }) })), found("cad", m.id),
            look.map((c) => ({ text: first(c.problem, 150), go: see("cad", m.id, { tab: "cautions", caution: c.id }) })))),
          T.parts ? h("div", { class: "facts" }, fact(String(T.parts.length), "parts"), fact(String(T.parts.filter((p) => p.source && p.source !== "make").length), "to buy"), fact(String((ex.motions || []).length), "motions")) : null,
          h("div", { class: "row wrap" }, cad.bom ? link(A.bomUrl(m.id), "Parts list (Excel)", "bom") : null, cad.step ? link(A.fileUrl(cad.step), "CAD file (STEP)") : null,
            U.chat && U.chat.gets && U.chat.gets() ? h("button", { type: "button", class: "get", text: "Add a maker's CAD file", onclick: () => U.chat.files() }) : null), A.liveLine(m.id)];
      }
      const all = A.modules(), need = all.filter((x) => x.needs_cad), done = need.filter((x) => (x.cad || {}).status === "done").length;
      return [h("p", { class: "lead", text: "The agent draws each module. Press one to see it in 3D." }),
        h("div", { class: "facts" }, fact(done + "/" + need.length, "modules drawn", false)),
        must(waiting("cad").concat(all.reduce((rows, x) => rows.concat(bad(x).map((p) => ({ text: x.id + ": " + first(p, 140), go: () => A.go("cad", x.id) }))), []), found("cad"))),
        list(all.map((x) => ({ id: x.id, name: name(x, D), dot: A.waits("cad", x.id) ? "waiting" : (x.cad || {}).status, bad: (x.cad || {}).status === "failed" ? "failed" : A.waits("cad", x.id) ? "needs you" : bad(x).length ? bad(x).length + " to look at" : "",
          pick: () => view3 && view3.pick && view3.pick(x.id) }))),
        done ? h("div", { class: "row wrap" }, link(A.bomUrl(), "Parts list of every module (Excel)", "bom"), U.chat && U.chat.gets && U.chat.gets() ? h("button", { type: "button", class: "get", text: "Add a maker's CAD file", onclick: () => U.chat.files() }) : null) : null];
    },
    sim() {
      const m = A.moduleOf(S.module) || A.moduleOf((document.querySelector("#view .list>li.on .chip.id") || {}).textContent), sim = (m || {}).sim || {}, st = A.stage("concept");
      if (!m) return [h("p", { class: "sub", text: "No module yet." })];
      const D = read(st.design, st.version), R = read(sim.report, sim.version), c = (R || {}).counts || {}, T = read((m.cad || {}).trace, (m.cad || {}).version);
      const fails = R && Array.isArray(R.checks_failed) ? R.checks_failed : [];
      return [h("h3", { class: "what", text: name(m, D) }),
        h("p", { text: sim.status === "running" ? "The agent is reading the CAD and proposing bodies and joints." : sim.status === "done" ? "The simulation model is made. It moves as the real module would." : "The CAD becomes a model that moves. The agent asks you about what it cannot tell." }),
        R ? h("div", { class: "facts" }, fact(String(c.bodies), "bodies"), fact(String(c.moving_joints), "moving joints"), c.total_mass_kg != null ? fact(Number(c.total_mass_kg).toFixed(1) + " kg", "mass") : null) : null,
        must(waiting("sim", m.id).concat(fails.map((x) => ({ text: "This check of the model fails: " + x })), found("sim", m.id))), does(m, D) || (T && (T.explain || {}).summary) ? h("p", { class: "sub", text: first(does(m, D) || T.explain.summary, 260) }) : null];
    },
    system() {
      const st = A.stage("system"), W = read(st.workflow, st.version), V = read(st.scene, st.version), checks = ((W || {}).checks || []).concat((V || {}).checks || []), fail = checks.filter((c) => c.status === "fail");
      const total = (((W || {}).steps || []).slice(-1)[0] || {}).t1, probs = found(), n = (st.verdict || {}).checks || {};  // the same numbers as the box below
      return [h("p", { class: "lead", text: "The whole laboratory runs one batch. Press Play to watch it." }),
        h("div", { class: "facts" }, fact(String(A.modules().length), "modules"), total ? fact(Math.round(total / 60) + " min", "one batch") : null, 
          n.pass != null ? fact(String(n.pass - (n.released || 0)), "checks pass") : null, n.fail ? fact(String(n.fail), "checks fail", true) : null),
        must(waiting("system").concat(probs, probs.length ? [] : fail.map((c) => ({ text: c.id + ": " + first(c.reason, 150), go: see("system", null, { tab: "checks", check: c.id }) })))),
        U.problems.once(problems())];
    } };
  const back = (text, fn) => h("button", { type: "button", class: "ghost back-all", text: "‹ " + text, onclick: fn });

  // Where the short view stands: at the top of the panel beside the picture, whose other parts are then hidden (app.css).
  function slot(host) {
    if (!host.classList.contains("cols") || VIEWS.indexOf(S.view) < 0) return null;
    if (S.view === "sim") return host.children[2] || null;
    if (S.view === "system") return host.querySelector(":scope>.stack");
    return S.view === "input" ? null : host.children[1] || null;
  }
  function toDetail() { set(true); }
  function set(on) {
    deep = false;
    if (on) open[S.view] = 1; else delete open[S.view];
    localStorage.setItem(KEY, JSON.stringify(open));
    if (!on && Object.keys(S.query).some((k) => k !== "cam")) return A.go(S.view, S.module);
    draw();
    if (view3 && view3.shown) view3.shown();
  }
  const switcher = () => h("button", { type: "button", class: "to-detail", text: detailed() ? "‹ Back to the summary" : "Move to Detail", onclick: () => set(!detailed()) });
  let watch = null, busy = false;
  function draw(late) {
    const host = document.getElementById("view"), at = slot(host), on = !!at && !detailed();
    if (busy) return;
    busy = true;
    root.classList.toggle("brief", (at ? on : S.view === "input" || S.view === "library" ? !open[S.view] : true));
    if (at) {
      const asks = S.view === "sim" && !!at.querySelector(".q"), was = at.querySelector(":scope>.brief-view");
      const typing = was && was.contains(document.activeElement) && /^(TEXTAREA|INPUT)$/.test(document.activeElement.tagName);
      if (!(late && typing)) {
        const node = h("div", { class: "brief-view" + (on ? "" : " bar") }, h("header", {}, on ? h("h2", { text: asks ? "Interview" : "Summary" }) : null, h("span", { class: "grow" }), U.words ? U.words.button() : null, switcher()),
          on && !asks ? h("div", { class: "brief-body" }, parts[S.view]()) : null);
        if (was) was.replaceWith(node); else at.prepend(node);
        at.classList.toggle("asks", asks);
      }
      if (now !== at) {
        now = at;
        if (watch) watch.disconnect();
        watch = new MutationObserver(() => { if (now && !now.querySelector(":scope>.brief-view")) draw(); else if (S.view === "sim" && now && now.classList.contains("asks") !== !!now.querySelector(".q")) draw(); });
        watch.observe(at, { childList: true, subtree: S.view === "sim" });
      }
    }
    if (S.view === "input" && host.querySelector(".v-input,.field")) input(host);
    busy = false;
  }
  // The request: the five boxes that are needed. Parts, the optional box and the settings of Autopilot are in Detail unless they hold something.
  function input(host) {
    host.querySelectorAll(".field[data-key=parts],.field[data-key=optional]").forEach((f) => { f.dataset.later = f.querySelector("textarea").value.trim() ? "" : "1"; });
    const foot = host.querySelector(".box>footer"), was = host.querySelector(".to-detail");
    if (was) was.replaceWith(switcher()); else if (foot) foot.prepend(switcher());
  }
  VIEWS.forEach((k) => {
    const full = A.views[k];
    A.views[k] = (host) => {
      deep = Object.keys(S.query).some((q) => ["cam", "new", "labels", "bg", "zoom", "alone", "figure"].indexOf(q) < 0) || S.query.figure === "1";
      if (now) { now = null; if (watch) watch.disconnect(); }
      root.classList.toggle("brief", !detailed());
      view3 = full(host) || {};
      draw();
      return Object.assign({}, view3, { update: view3.update ? () => { const r = view3.update(); draw(true); return r; } : undefined, dispose: view3.dispose });
    };
  });
  new MutationObserver(() => draw(true)).observe(document.getElementById("view"), { childList: true });
  U.brief = { on: () => root.classList.contains("brief"), detail: detailed, set: set, draw: draw };
})();
