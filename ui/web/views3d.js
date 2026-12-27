(function () {
  "use strict";
  const U = window.SHAPE_UI, A = U.app, h = A.h, S = A.S, THREE = window.THREE;
  const dataOf = (review) => review.replace(/review\.html$/, "review_data.js");
  const beforeOf = (review) => review.replace(/review\/review\.html$/, "review_before/review_data.js");
  const lastFix = (trace) => A.readText(trace.replace(/work\/trace\.json$/, "logs/chat_round0.jsonl")).then((text) => {
    const rows = text.split(/\r?\n/).filter(Boolean).map((line) => { try { return JSON.parse(line); } catch (e) { return {}; } });
    const at = rows.map((r) => String(r.tag || "").indexOf("chat0fix") === 0).lastIndexOf(true);
    const asked = rows.slice(0, Math.max(at, 0)).filter((r) => r.via === "--fix").pop();
    return at < 0 || !asked ? null : { items: asked.items || [], lines: String(rows[at].text || "").split(/\r?\n/).filter(Boolean) };
  }).catch(() => null);
  const exists = (rel) => fetch(A.fileUrl(rel), { headers: { Range: "bytes=0-0" } }).then((r) => r.ok).catch(() => false);
  const titleOf = (m, design) => {
    const d = design && (design.modules || []).filter((x) => x.id === m.id)[0];
    return (d && d.title) || m.name;
  };
  const no3d = () => h("div", { class: "empty", text: "three.js was not found: start the UI with --assets <folder of three.min.js>." });
  const hex = (kind) => parseInt((A.KINDS[kind] || "#6b7280").slice(1), 16);
  const MODEL = { official: ["maker's CAD", "The maker's own CAD file, used as it is."],
    supplied: ["person's file", "A CAD file the person put into input/vendor/ for this part, used as it is."],
    generated: ["drawn after the product", "An unofficial model drawn after the product page, as close to the product as its sizes, drawings and photos show."],
    library: ["CAD library", "A model of the reference CAD library."], designed: ["designed here", "A part designed for this module."] };
  const SEEN = "Problem the person saw in the simulation: ", ASKED = " Fix asked for by the person: ";
  const LEFT = " How to fix it is left to you: make the change that removes it.";
  const canReport = () => ((S.P || {}).entry || "workflow") === "workflow" && A.stage("concept").status === "done";
  const fromCad = () => (S.P || {}).entry === "cad";
  function reportBox(sent, cancel) {
    const drawn = A.modules().filter((m) => m.needs_cad && m.cad && (m.cad.status === "done" || m.cad.status === "waiting"));
    const field = (label, node) => h("label", { class: "field" }, h("span", { class: "sub", text: label }), node);
    const stop = (text) => (/[.!?]$/.test(text) ? text : text + ".");
    const saw = h("textarea", { rows: 3, placeholder: "What goes wrong, and at which step" });
    const where = h("select", {}, h("option", { value: "", text: "The concept (stage 1): steps, requirements, modules" }),
      drawn.map((m) => h("option", { value: m.id, text: "CAD of " + m.id + " " + String(m.name || "").replace(/_/g, " ") })));
    const how = h("textarea", { rows: 2, placeholder: "What to change and how. Leave it empty to let the agent propose the fix." });
    const words = h("p", { class: "sub", style: "margin:0" }), ask = h("button", { text: "Let the agent propose a fix" }), mine = h("button", { class: "primary", text: "Send my fix" });
    const text = () => SEEN + stop(saw.value.trim()) + (how.value.trim() ? ASKED + stop(how.value.trim()) : LEFT);
    const state = () => {
      const ok = !!saw.value.trim() && !A.busy(), own = !!how.value.trim();
      ask.disabled = !ok || own;
      mine.disabled = !ok || !own;
      words.textContent = saw.value.trim() ? "Sent to " + (where.value ? "the CAD of " + where.value : "stage 1") + " as: “" + text() + "”"
        : "This starts an agent session.";
    };
    const send = () => {
      const id = where.value || null, stage = id ? "cad" : "concept", reply = text();
      sent();
      A.run(stage, id, ["--reply", reply]).then((ok) => { if (ok) A.go(stage, id); });
    };
    [saw, how].forEach((x) => x.addEventListener("input", state));
    where.addEventListener("change", state);
    [ask, mine].forEach((b) => b.addEventListener("click", send));
    state();
    return h("div", { class: "stack", style: "gap:8px" }, field("Problem", saw), field("Fix where", where), field("Fix how (optional)", how), words,
      h("div", { class: "row wrap" }, h("span", { class: "grow sub", text: A.waitNote() }), h("button", { text: "Cancel", onclick: cancel }), ask, mine));
  }
  function reportProblem() {
    const dialog = document.getElementById("dialog"), close = () => dialog.close();
    dialog.textContent = "";
    dialog.className = "wide";
    dialog.appendChild(h("div", { class: "stack" }, h("h3", { text: "Report a problem" }), reportBox(close, close)));
    dialog.showModal();
  }
  function showVideo(rel, note, report) {
    const dialog = document.getElementById("dialog"), clip = h("video", { class: "clip", controls: true, autoplay: true, src: A.fileUrl(rel) });
    const more = h("div", { hidden: true }), fold = () => { more.hidden = true; clip.style.maxHeight = ""; };
    const unfold = () => {
      more.textContent = "";
      more.appendChild(reportBox(() => dialog.close(), fold));
      more.hidden = false;
      clip.style.maxHeight = "34vh";
      more.querySelector("textarea").focus();
    };
    dialog.textContent = "";
    dialog.className = "";
    dialog.appendChild(h("div", { class: "stack" }, clip,
      h("div", { class: "row" }, h("span", { class: "sub grow", text: note || "Recorded in Isaac Sim" }),
        report && canReport() ? h("button", { text: "Report a problem", onclick: unfold }) : null,
        h("a", { href: A.fileUrl(rel), download: "", text: "Download" }), h("button", { text: "Close", onclick: () => dialog.close() })), more));
    dialog.addEventListener("close", () => clip.pause(), { once: true });
    dialog.showModal();
  }
  function sourcesOf(design, traces) {
    const out = {};
    ((design || {}).evidence || []).forEach((e) => { out[e.id] = e; });
    Object.keys(traces || {}).forEach((k) => ((traces[k] || {}).evidence || []).forEach((e) => { out[e.id] = e; }));
    return out;
  }
  function sourceChip(sources, id) {
    const e = sources[id];
    return e && e.url ? h("a", { class: "chip id", href: e.url, target: "_blank", rel: "noopener", text: id, title: A.join([e.title, e.read ? "read: " + e.read : ""]),
      onclick: (ev) => ev.stopPropagation() }) : A.chip(id, "id", { title: e ? e.title : "not in the list of sources" });
  }
  function motionsIn(trace) {
    const box = {};
    ((trace || {}).parts || []).forEach((p) => { box[p.id] = p.box_m; });
    const middle = (m) => {
      const b = m.parts.map((id) => box[id]).filter(Boolean);
      return b.length ? [0, 1, 2].map((k) => (Math.min.apply(null, b.map((x) => x[0][k])) + Math.max.apply(null, b.map((x) => x[1][k]))) / 2) : [0, 0, 0];
    };
    const all = (((trace || {}).explain || {}).motions || []).filter((m) => (m.parts || []).length && m.axis && (m.point_m || m.type === "prismatic")
      && (m.range || m.type === "continuous"));
    const leads = (m) => all.some((o) => o !== m && o.name === m.with && !o.with);
    return all.map((m) => Object.assign({}, m, { lead: leads(m) ? m.with : null, point_m: m.point_m || middle(m) }, m.range ? {} : { range: [0, 2 * Math.PI], free: true }));
  }
  const boxOf = (b) => {
    const g = new THREE.BoxGeometry(b[1][0] - b[0][0], b[1][1] - b[0][1], b[1][2] - b[0][2]);
    g.translate((b[0][0] + b[1][0]) / 2, (b[0][1] + b[1][1]) / 2, (b[0][2] + b[1][2]) / 2);
    g.computeBoundingBox();
    return g;
  };
  function cadData(review, trace, meshes) {
    const motions = motionsIn(trace);
    const byId = {}, hung = {}, whole = !!(meshes && meshes.length);
    (trace.parts || []).forEach((p) => { byId[p.id] = p; });
    const bodies = whole ? meshes.map((p) => ({ name: p.name, visual: p.visual })) : (review.bodies || []).slice();
    const joints = whole ? [] : (review.joints || []).slice();
    const moved = {};
    motions.forEach((m) => {
      const outer = motions.filter((o) => o !== m && o.parts.length > m.parts.length && m.parts.every((id) => o.parts.indexOf(id) >= 0))
        .sort((a, b) => a.parts.length - b.parts.length)[0];
      joints.push({ name: m.name, type: m.type, parent: outer ? "@" + outer.name : "@", child: "@" + m.name, axis: m.axis, origin: m.point_m });
      m.parts.forEach((id) => { (moved[id] = moved[id] || []).push(m); });
    });
    Object.keys(moved).forEach((id) => {
      const p = byId[id], inner = moved[id].slice().sort((a, b) => a.parts.length - b.parts.length)[0];
      if (!p) return;
      let name = p.name;
      if (!whole) {
        if (!p.box_m || !THREE) return;
        name = "~" + p.name;
        bodies.push({ name: name, geometry: boxOf(p.box_m), standin: true, only: moved[id].map((m) => m.name).concat(moved[id].map((m) => m.lead).filter(Boolean)) });
      }
      if (hung[name]) return;
      hung[name] = true;
      joints.push({ name: "@" + id, type: "fixed", parent: "@" + inner.name, child: name });
    });
    return { bodies: bodies, joints: joints, whole: whole };
  }
  // The parts of each body: grouping.json of the package, or the links of the project when the package came without it.
  const partsOfBodies = (id, cad, sim) => A.readJson(sim.package + "/grouping.json").catch(async () => {
    const [links, trace] = await Promise.all([A.readJson("links.json"), A.readJson(cad.trace)]), by = links.index.bodies[id], name = {};
    trace.parts.forEach((p) => { name[p.id] = p.name; });
    return { bodies: Object.keys(by).map((b) => ({ name: b, parts: by[b].map((i) => id + "/" + name[i]) })) };
  });
  // The bodies of a simulation model drawn as the parts of the CAD, each moved with its body. A part that no body names is of the default body.
  // The model is left in its bodies when the two files do not tell the same shape.
  function asParts(review, meshes, grouping) {
    const main = (review.bodies.filter((b) => b.default)[0] || {}).name, name = (x) => x.slice(x.indexOf("/") + 1), home = {}, drawn = {};
    const shape = (v) => window.CADTWIN_KINEMATICS.geometry(THREE, v);
    meshes.forEach((p) => { drawn[p.name] = true; });
    if (grouping.bodies.some((g) => g.name !== main && g.parts.some((x) => !drawn[name(x)]))) return review;
    (grouping.excluded || []).forEach((x) => { home[name(x)] = "-"; });
    grouping.bodies.forEach((g) => g.parts.forEach((x) => { home[name(x)] = g.name; }));
    review.bodies.filter((b) => b.flexible).forEach((b) => b.leaf_names.forEach((n) => { home[n] = b.name; }));
    const bodies = [];
    for (const b of review.bodies) {
      if (!b.visual) { bodies.push(b); continue; }
      const mine = meshes.filter((p) => (home[p.name] || main) === b.name).map((p) =>
        ({ name: b.name + "/" + p.name, part: p.name, support: b.name, detachable: b.detachable, geometry: shape(p.visual) }));
      const box = mine.reduce((u, p) => u.union(p.geometry.boundingBox), new THREE.Box3()), own = shape(b.visual).boundingBox;
      if (!mine.length || Math.max(own.min.distanceTo(box.min), own.max.distanceTo(box.max)) > 0.005) return review;
      bodies.push(Object.assign({}, b, { visual: null }), ...mine);
    }
    return Object.assign({}, review, { bodies: bodies });
  }
  const hideButton = (name, off, flip) => h("button", { class: "hide" + (off ? " on" : ""), type: "button", text: off ? "+" : "\u2212",
    title: off ? "Show" : "Hide", "aria-label": (off ? "Show " : "Hide ") + name,
    onclick: (e) => { e.stopPropagation(); flip(); } });
  const showAllChip = (n, show) => h("button", { class: "chip stale", type: "button", text: n + " hidden \u00b7 Show all", onclick: show });
  const showChip = (name, on, flip) => h("button", { class: "chip" + (on ? " on" : ""), type: "button", text: name, "aria-pressed": String(on), onclick: flip });
  // What the CAD draws of the batch itself is drawn as the items of the batch.
  const asItems = (data, own) => (own ? Object.assign({}, data, { bodies: data.bodies.filter((b) => !(b.name in own || b.support in own)) }) : data);
  // The motors a simulation model names for its joints: a box where each one sits, on the body that carries it, shown with the motors.
  function withDrivers(data) {
    const js = data.joints.filter((j) => (j.driver || {}).body), name = (j) => "driver of " + j.name;
    return Object.assign({}, data, { bodies: data.bodies.concat(js.map((j) => ({ name: name(j), geometry: boxOf(j.driver.box_m), standin: true }))),
      joints: data.joints.concat(js.map((j) => ({ name: name(j), type: "fixed", parent: j.driver.body, child: name(j) }))) });
  }
  function motorsOf(id, trace, mod) {  // the parts that drive a motion, as tags that ride on them
    const by = {}, bodies = (mod && mod.bodies) || {};
    (((trace || {}).explain || {}).motions || []).forEach((m) => { const p = (m.drive || {}).part; if (p) (by[p] = by[p] || []).push(m.name); });
    return (trace && trace.parts || []).filter((p) => by[p.id]).map((p) => ({ id: p.id, module: id, motion: by[p.id][0],
      body: Object.keys(bodies).filter((k) => k === p.name || bodies[k].part === p.name)[0], text: by[p.id].join(", ") + ": " + (p.part_number || p.product || p.name),
      title: A.join([p.id + " " + p.name, p.maker, p.part_number || p.product]) })).filter((x) => x.body)
      .concat((mod ? mod.data.joints : []).filter((j) => bodies["driver of " + j.name] && ![].concat(...Object.values(by)).includes(j.name))
        .map((j) => ({ id: j.name, module: id, motion: j.name, body: "driver of " + j.name, text: j.name + ": " + j.driver.part, title: j.driver.part })));
  }
  function motionControl(m, value, set) {
    const deg = m.unit === "rad", k = deg ? 180 / Math.PI : 1000, lo = m.range[0], hi = m.range[1];
    const word = (v) => (v * k).toFixed(deg ? 0 : 1) + (deg ? "°" : " mm");
    const read = h("span", { class: "num sub", style: "min-width:58px;text-align:right" });
    const slider = h("input", { type: "range", min: lo, max: hi, step: (hi - lo) / 200 || 0.001, value: Math.min(Math.max(value || 0, lo), hi), "aria-label": m.name });
    const node = h("div", { class: "row slide" }, h("button", { type: "button", text: "Play", title: "Move it through its range", onclick: () => set(null) }), slider, read);
    node.show = (v) => { slider.value = String(v); read.textContent = word(v); };
    node.range = (a, b) => { slider.min = a; slider.max = b; slider.step = (b - a) / 200 || 0.001; };
    slider.addEventListener("input", () => { read.textContent = word(parseFloat(slider.value)); set(parseFloat(slider.value)); });
    read.textContent = word(parseFloat(slider.value));
    return node;
  }
  function player(stage) {
    let run = null;
    stage.onFrame = (now) => {
      if (!run) return false;
      if (!run.t0) run.t0 = now;
      const end = run.back ? 2 : 1, x = Math.min((now - run.t0) / 1500, end), k = x <= 1 ? x : 2 - x, e = k * k * (3 - 2 * k);
      const v = run.from + (run.to - run.from) * e;
      stage.setValues(run.module, { [run.joint]: v });
      if (run.each) run.each(v);
      if (x >= end) run = null;
      return true;
    };
    return {
      play: (module, joint, range, turns, each) => { run = { module: module, joint: joint, from: turns ? 0 : range[0], to: turns ? 2 * Math.PI : range[1], back: !turns, each: each, t0: 0 }; },
      stop: () => { run = null; },
    };
  }
  U.helpers = { dataOf: dataOf, titleOf: titleOf, no3d: no3d, showVideo: showVideo, sourceChip: sourceChip, motionControl: motionControl, player: player };

  A.views.cad = function (host) {
    host.className = "cols v-cad";
    const mods = A.modules();
    const sig = () => JSON.stringify(A.modules().map((m) => [m.id, m.cad && [m.cad.review, m.cad.trace, m.cad.check, m.cad.status, m.cad.seconds, m.cad.version, m.cad.stale], m.sim && m.sim.review]));
    const loaded = sig();
    let design = null, scene = null, stage3d = null, play = null, tab = "requirements", sel = {}, sources = {}, nearby = false;
    let active = S.module && A.moduleOf(S.module) ? S.module : null;
    let M = null, otab = !active && ["requirements", "wiring"].indexOf(S.query.tab) >= 0 ? S.query.tab : "modules";
    const reqs = U.reqs.pane({ mode: "cad", edit: true, picked: !active ? S.query.req || null : null, onPick: (r) => litAll(r),
      toModule: (q) => { setActive(q.module); if (q.id && (traces[q.module] || {}).parts) { tab = "requirements"; choose({ requirement: q.id }); } } });
    const traces = {}, texts = {}, checks = {}, fixes = {}, fixlogs = {}, picks = {}, had = {}, whole = {}, slides = {}, pdfs = {}, revised = {};
    const wires = U.wiring.pane({ picked: S.query.row || null, redraw: () => { if (!active) panel(); }, onPick: (r) => { if (!active) { caption.textContent = ""; U.wiring.light(stage3d, traces, r); } } });
    const show = { labels: S.query.labels !== "0", routes: S.query.routes !== "0", motors: S.query.motors === "1" };
    const hidden = {};
    let spots = {};
    const crumbs = h("div", { class: "crumbs" }), tools = h("div", { class: "row" }), view = h("div"), caption = h("div", { class: "caption3d" });
    const left = h("section", { class: "box" }, h("header", {}, crumbs, h("span", { class: "grow" }), tools), h("div", { class: "body", style: "display:flex;padding:8px" }, view));
    const right = h("section", { class: "box" });
    host.appendChild(left);
    host.appendChild(right);
    const partsOf = (id) => (traces[id] || {}).parts || [];
    const motionsOf = (id) => motionsIn(traces[id]);
    const endName = (e) => (!e ? "" : e.module ? e.module + (e.port ? " " + e.port : "") : A.join([e.part, e.port]).replace(" · ", " "));
    const spaceRoutes = () => (((scene || {}).routes || []).length ? scene.routes.map((r) => Object.assign({}, r, { key: A.join([r.module, r.id]).replace(" · ", "/"), pose: null }))
      : [].concat.apply([], Object.keys(traces).map((id) => ((traces[id] || {}).routes || []).map((r) => Object.assign({}, r, { key: id + "/" + r.id, module: id, pose: id })))));
    if (!U.available) { view.replaceWith(no3d()); }
    else {
      stage3d = new U.Stage3D(view, Object.assign(A.stageOptions(), {
        onPick: (hit) => {
          if (hit && hit.route) {
            if (active) { tab = "routes"; choose({ route: hit.route }); return; }
            const r = spaceRoutes().filter((x) => x.key === hit.route)[0];
            stage3d.selectRoute(stage3d.routeOn === hit.route ? null : hit.route);
            caption.textContent = r && stage3d.routeOn ? A.join([A.join([r.module, r.id]).replace(" · ", " ") + " " + r.kind, endName(r.from) + " → " + endName(r.to)]) : "";
            return;
          }
          if (!active) { if (hit) setActive(stage3d.modules[hit.module].owner); return; }
          if (!hit || hit.module !== active) return;
          let part = whole[active] ? partsOf(active).filter((p) => p.name === hit.body)[0] : null;
          if (!part) {
            const volume = (p) => [0, 1, 2].reduce((s, k) => s * Math.max(p.box_m[1][k] - p.box_m[0][k], 1e-4), 1);
            part = partsOf(active).filter((p) => p.box_m && hit.point.every((v, k) => v >= p.box_m[0][k] - 0.002 && v <= p.box_m[1][k] + 0.002))
              .sort((a, b) => volume(a) - volume(b))[0];
          }
          if (part) { tab = "parts"; choose({ part: part.id }); }
        },
        onHover: (hit) => { if (!active) stage3d.emphasise({ hover: hit && hit.module ? { module: hit.module } : null }); },
      }));
      play = U.helpers.player(stage3d);
      view.appendChild(caption);
    }

    const requiresOf = (id) => {
      const d = design && (design.modules || []).filter((x) => x.id === id)[0];
      if (d && d.requires && d.requires.length) return d.requires;
      const seen = [];
      partsOf(id).forEach((p) => (p.requirements || []).forEach((r) => { if (seen.indexOf(r) < 0) seen.push(r); }));
      return seen.map((r) => ({ id: r, text: "" }));
    };
    const off = (p, id) => !!(hidden[id || active] || {})[p.name];
    const hiddenIn = (id) => Object.keys(hidden[id] || {}).length;
    function veil() {
      if (stage3d) stage3d.emphasise({ hide: [].concat.apply([], Object.keys(hidden).map((id) => Object.keys(hidden[id]).map((n) => ({ module: id, body: n })))) });
    }
    function hide(p, on) {
      const mine = hidden[active] = hidden[active] || {};
      if (on) mine[p.name] = true; else delete mine[p.name];
      veil();
      dress();
      mark();
      panel();
    }
    function showAll(id) {
      Object.keys(hidden).forEach((k) => { if (!id || k === id) delete hidden[k]; });
      veil();
      dress();
      mark();
      panel();
    }
    const partButton = (p) => (whole[active] ? hideButton(p.name, off(p), () => hide(p, !off(p))) : null);
    function litAll(row) {
      if (!stage3d || active) return;
      const focus = [], told = [], by = {};
      (row ? row.derived : []).forEach((q) => { (by[q.module] = by[q.module] || []).push(q); });
      Object.keys(stage3d.modules).forEach((k) => stage3d.showBoxes(k, []));
      Object.keys(traces).forEach((id) => {
        const ways = !row ? [] : [].concat.apply([], (row.functions || []).filter((f) => f.chosen).map((f) =>
          ((traces[id] || {}).ways || []).filter((w) => w.id === f.chosen.id).map((w) => w.parts || [])));
        const mine = !row ? [] : partsOf(id).filter((p) => (p.requirements || []).indexOf(row.id) >= 0 || [].concat.apply([], ways).indexOf(p.id) >= 0
          || (by[id] || []).some((q) => (q.parts ? q.parts.indexOf(p.id) >= 0 : (p.requirements || []).indexOf(q.id) >= 0)));
        if (!mine.length) return;
        told.push(id + " " + mine.length + (mine.length === 1 ? " part" : " parts"));
        if (whole[id]) mine.forEach((p) => focus.push({ module: id, body: p.name }));
        else stage3d.showBoxes(id, mine.map((p) => p.box_m).filter(Boolean));
      });
      stage3d.emphasise({ focus: focus.length ? focus : null, tint: row && !focus.length ? row.modules : null });
      caption.textContent = !row ? "" : told.length ? row.id + " \u2192 " + told.join(", ") : row.id + ": no part of a CAD carries it";
    }
    function lit() {
      const t = traces[active] || {}, parts = t.parts || [];
      const named = (list) => parts.filter((p) => (list || []).indexOf(p.id) >= 0 || (list || []).indexOf(p.name) >= 0);
      if (sel.part) return parts.filter((p) => p.id === sel.part);
      if (sel.opening) return named(((checks[active] || {}).openings_blocked || []).filter((o) => o.opening === sel.opening).map((o) => o.part));
      if (sel.names) return named(sel.names);
      if (sel.way) return named((((t.ways || []).filter((w) => w.id === sel.way)[0]) || {}).parts);
      if (sel.requirement) return parts.filter((p) => (p.requirements || []).indexOf(sel.requirement) >= 0);
      if (sel.source) return parts.filter((p) => (p.evidence || []).indexOf(sel.source) >= 0);
      if (sel.caution) {
        const c = (t.cautions || []).filter((x) => x.id === sel.caution)[0];
        return parts.filter((p) => c && p.id === c.part);
      }
      if (sel.route) {
        const r = (t.routes || []).filter((x) => x.id === sel.route)[0];
        return r ? named([r.from.part, r.to.part].concat(r.parts || [r.part])) : [];
      }
      if (sel.step) return named((((t.explain || {}).steps || []).filter((x) => String(x.n) === String(sel.step))[0] || {}).parts);
      if (sel.motion) return named([].concat.apply([], ((t.explain || {}).motions || []).filter((x) => x.name === sel.motion || x.with === sel.motion).map((x) => x.parts || [])));
      return [];
    }
    function mark() {
      if (!stage3d || !active) return;
      const parts = lit(), r = sel.route && ((traces[active] || {}).routes || []).filter((x) => x.id === sel.route)[0];
      if (whole[active]) stage3d.emphasise({ focus: parts.length ? parts.map((p) => ({ module: active, body: p.name })) : null });
      else stage3d.showBoxes(active, parts.map((p) => p.box_m).filter(Boolean));
      stage3d.selectMarker(sel.caution || sel.opening || null);
      stage3d.selectRoute(sel.route || (sel.opening && ((traces[active] || {}).openings || []).some((o) => o.id === sel.opening && o.from_m && o.to_m) ? "opening " + sel.opening : null));
      caption.textContent = r ? A.join([r.id + " " + r.kind, endName(r.from) + " → " + endName(r.to)])
        : sel.requirement || sel.way ? (sel.requirement || sel.way) + " → " + (parts.map((p) => p.id).join(", ") || "no part")
          : parts.length > 4 ? parts.length + " parts" : parts.map((p) => p.id + " " + p.name).join(", ");
      if (sel.part && parts.length === 1 && whole[active]) {
        caption.appendChild(document.createTextNode(off(parts[0]) ? " (hidden) " : " "));
        caption.appendChild(partButton(parts[0]));
      }
    }
    function near(point, reach) {
      if (!stage3d) return;
      if (point) stage3d.focusOn(point, reach, active);
      else if (nearby) stage3d.frame(active);
      nearby = !!point;
    }
    function choose(change) {
      const same = Object.keys(change).every((k) => String(sel[k]) === String(change[k])), was = sel.opening || null;
      sel = same ? {} : change;
      if (!sel.motion && !sel.step) move(null);
      near(null);
      if (was !== (sel.opening || null)) dress();
      mark();
      panel();
    }
    function toOpening(o) {
      tab = "cautions";
      choose({ opening: o.opening });
      if (sel.opening) near(o.at_m, 0.05);
    }
    function move(name, value) {
      if (!stage3d || !active) return;
      const m = name && motionsOf(active).filter((x) => x.name === name)[0];
      play.stop();
      if (!m || stage3d.state.show !== m.name) {
        stage3d.resetValues();
        Object.keys(slides).forEach((k) => { if (slides[k].isConnected) slides[k].show(0); });
        stage3d.emphasise({ show: m ? m.name : null });
        stage3d.showAxis(m ? { module: active, origin: m.point_m, axis: m.axis } : null);
      }
      if (!m) return;
      const set = (v) => {
        const k = m.range[1] === m.range[0] ? 0 : (v - m.range[0]) / (m.range[1] - m.range[0]), values = { [m.name]: v };
        motionsOf(active).forEach((o) => { if (o.lead === m.name) values[o.name] = o.range[0] + k * (o.range[1] - o.range[0]); });
        stage3d.setValues(active, values);
        if (slides[m.name] && slides[m.name].isConnected) slides[m.name].show(v);
      };
      const home = Math.min(Math.max(0, m.range[0]), m.range[1]), far = Math.abs(m.range[1] - home) >= Math.abs(m.range[0] - home) ? m.range[1] : m.range[0];
      if (value === null || value === undefined) play.play(active, m.name, [home, far], m.type === "continuous", set);
      else set(value);
    }
    function dress() {
      if (!stage3d) return;
      const t = traces[active] || {}, spot = (c) => {
        const p = (t.parts || []).filter((x) => x.id === c.part)[0];
        return c.position_m || (p && p.box_m ? p.box_m[0].map((v, i) => (v + p.box_m[1][i]) / 2) : null);
      };
      stage3d.setLabels(!active && show.labels);
      const motors = active ? motorsOf(active, t, stage3d.modules[active]).filter((x) => !((hidden[active] || {})[x.body])) : [], driven = show.motors ? motors : [];
      stage3d.emphasise({ drives: driven });
      stage3d.setTags(driven.length ? driven : active && show.labels ? (t.parts || []).filter((p) => p.label && p.box_m && !off(p)).map((p) => ({ id: p.id, module: active, text: p.label,
        title: A.join([p.id + " " + p.name, p.function]), position: [(p.box_m[0][0] + p.box_m[1][0]) / 2, (p.box_m[0][1] + p.box_m[1][1]) / 2, p.box_m[1][2]] })) : [],
      (tag) => { if (!tag.motion) { tab = "parts"; return choose({ part: tag.id }); } tab = "explain"; sel = { motion: tag.motion }; mark(); panel(); move(tag.motion, null); });
      const shut = active ? ((checks[active] || {}).openings_blocked || []).filter((o) => o.at_m) : [];
      const way = active && sel.opening ? (t.openings || []).filter((o) => o.id === sel.opening && o.from_m && o.to_m) : [];
      stage3d.setMarkers(active && !driven.length ? (t.cautions || []).map((c) =>
        ({ id: c.id, module: active, position: spot(c), status: c.status, title: c.id + " " + c.problem })).filter((m) => m.position)
        .concat(shut.map((o) => ({ id: o.opening, module: active, position: o.at_m, status: "needs_change", title: o.opening + " is closed here" }))) : [],
      (mk) => { const o = shut.filter((x) => x.opening === mk.id)[0]; if (o) toOpening(o); else { tab = "cautions"; choose({ caution: mk.id }); } });
      const box = {};
      (t.parts || []).forEach((p) => { box[p.name] = p.box_m; });
      const follow = (r) => r.follow && { holds: r.follow.holds, with: r.follow.with.map((x) => [x[0], x[1], box[x[0]]]) };
      stage3d.setRoutes(active ? (t.routes || []).map((r) => ({ id: r.id, module: active, points: r.path_m, diameter_mm: r.diameter_mm, color: hex(r.kind), follow: follow(r) }))
        .concat(way.map((o) => ({ id: "opening " + o.id, module: active, points: [o.from_m, o.to_m], diameter_mm: 3, color: "#dc2626" })))
        : spaceRoutes().map((r) => ({ id: r.key, module: r.pose, rides: r.module, points: r.path_m, diameter_mm: r.diameter_mm, color: hex(r.kind) })));
      stage3d.showRoutes(show.routes);
      tools.textContent = "";
      [["labels", "Labels"], ["routes", "Wires and hoses"]].concat(motors.length ? [["motors", "Motors"]] : []).forEach(([k, name]) => tools.appendChild(showChip(name, show[k], () => { show[k] = !show[k]; dress(); mark(); })));
      const n = active ? hiddenIn(active) : Object.keys(hidden).reduce((s, id) => s + hiddenIn(id), 0);
      if (n) tools.insertBefore(showAllChip(n, () => showAll(active)), tools.firstChild);
    }
    const firstTab = () => ((traces[active] || {}).explain ? "explain" : partsOf(active).length ? (requiresOf(active).length ? "requirements" : "parts") : ((revised[active] || {}).changes || []).length ? "parts" : "description");
    function setActive(id, keep) {
      active = id || null;
      S.module = active;
      if (!keep) S.query = {};
      A.setHash();
      sel = {};
      if (!keep || !traces[active]) tab = firstTab();
      if (stage3d) {
        Object.keys(stage3d.modules).forEach((k) => stage3d.showBoxes(k, []));
        play.stop();
        stage3d.resetValues();
        stage3d.showAxis(null);
        stage3d.emphasise({ active: active, hover: null, focus: null, show: null, tint: null });
        dress();
        stage3d.frame(active, !!keep);
        caption.textContent = "";
      }
      panel();
    }

    function panel() {
      crumbs.textContent = "";
      crumbs.appendChild(active ? h("button", { class: "ghost", text: "Space", onclick: () => setActive(null) }) : h("span", { text: "Space" }));
      right.textContent = "";
      if (!active) return overview();
      const m = A.moduleOf(active), cad = m.cad || {}, trace = traces[active] || {}, ex = trace.explain;
      const source = (id) => U.helpers.sourceChip(sources, id);
      crumbs.appendChild(h("span", { class: "sub", text: "›" }));
      crumbs.appendChild(h("span", { text: m.id + " " + titleOf(m, design) }));
      if (cad.stale) crumbs.appendChild(A.staleChip(cad, m.id));
      if (cad.status === "done") crumbs.appendChild(A.standChip("cad", m.id));
      if (had[active]) crumbs.appendChild(h("div", { class: "seg", style: "margin-left:8px;font-weight:400;flex:none;flex-wrap:nowrap;white-space:nowrap" }, [["", "After the fix"], ["1", "Before"]].map(([v, name]) =>
        h("button", { class: (S.query.before || "") === v ? "on" : "", text: name, onclick: () => {
          S.query = Object.assign({}, S.query, { before: v });
          if (!v) delete S.query.before;
          A.go("cad", active, true);
        } }))));
      const fixable = cad.status === "waiting" && !!trace.parts, mine = picks[active] = picks[active] || {};
      const tick = (key) => h("input", { type: "checkbox", checked: key in mine, title: "Pick it for a fix", onclick: (e) => e.stopPropagation(),
        onchange: (e) => { if (e.target.checked) mine[key] = mine[key] || ""; else delete mine[key]; panel(); } });
      const how = (key, hint) => key in mine ? h("input", { type: "text", class: "how", placeholder: hint, value: mine[key],
        onclick: (e) => e.stopPropagation(), oninput: (e) => { mine[key] = e.target.value; fixState(); } }) : null;
      const fixButton = fixable ? h("button", { onclick: () => {
        const items = Object.keys(mine).map((k) => !k.indexOf("part:") ? { part: k.slice(5), how: mine[k].trim() }
          : !k.indexOf("check:") ? Object.assign({ check: k.slice(6) }, mine[k].trim() ? { how: mine[k].trim() } : {}) : { caution: k, how: mine[k].trim() });
        A.run("cad", m.id, [], { fix: items }).then((started) => { if (started) { picks[m.id] = {}; panel(); } });
      } }) : null;
      const fixState = () => {
        if (!fixButton) return;
        const keys = Object.keys(mine);
        fixButton.textContent = "Fix selected" + (keys.length ? " · " + keys.length : "");
        fixButton.disabled = !keys.length || A.busy() || keys.some((k) => !k.indexOf("part:") && !mine[k].trim());
      };
      fixState();
      const cautions = trace.cautions || [], parts = trace.parts || [], routes = trace.routes || [], check = checks[active];
      if (texts[active] === undefined && m.description) {
        texts[active] = null;
        A.readText(m.description).then((t) => { texts[m.id] = t; if (active === m.id) panel(); }).catch(() => {});
      }
      const tabs = [ex ? ["explain", "How it works"] : null, ["description", "Description"], ["requirements", "Requirements"], ["parts", "Parts " + parts.length],
        routes.length ? ["routes", "Routes " + routes.length] : null, (trace.evidence || pdfs[active] || []).length ? ["sources", "Sources " + (trace.evidence || pdfs[active]).length] : null,
        ["cautions", "Cautions " + (cautions.length + ((check || {}).problems || []).length)]].filter(Boolean);
      right.appendChild(h("header", { class: "wrap" }, h("div", { class: "seg" }, tabs.map(([k, name]) =>
        h("button", { class: tab === k ? "on" : "", text: name, onclick: () => { tab = k; sel = {}; choose({}); } }))),
        h("span", { class: "grow" }), h("span", { class: "row extra" },
          A.agentChip(cad), h("span", { class: "sub num", text: A.join([A.span(cad.seconds), A.cost(cad)]) }),
          cad.log ? h("button", { class: "ghost", text: "log", onclick: () => A.showLog(cad.log) }) : null,
          cad.review ? h("a", { href: A.fileUrl(cad.review), target: "_blank", rel: "noopener", text: "page" }) : null,
          cad.bom ? h("a", { href: A.bomUrl(m.id), download: "", text: "BOM" }) : null,
          cad.step ? h("a", { href: A.fileUrl(cad.step), download: "", text: "STEP" }) : null)));
      const back = M ? U.problems.hint(M.problems, "cad", active) : null;
      if (back) right.appendChild(h("div", { class: "hintwrap" }, back));
      const body = h("div", { class: "body" });
      right.appendChild(body);
      const why = A.failedNote(cad);
      if (why) body.appendChild(why);
      const openReq = {};
      (trace.unresolved || []).forEach((u) => { openReq[u.requirement] = u.why; });
      const found = (id) => (!trace.parts ? null : parts.some((p) => (p.requirements || []).indexOf(id) >= 0) ? "linked" : openReq[id] ? "unresolved" : "not_linked");
      const states = (id) => U.reqs.needChips(M, id, found(id), openReq[id]);
      const described = () => {
        const known = requiresOf(active).map((r) => r.id);
        return texts[active] ? h("div", {}, texts[active].split(/\r?\n/).map((line) => {
          const id = (line.match(/\bM\d+-R\d+\b/g) || []).filter((x) => known.indexOf(x) >= 0)[0];
          return h("div", { class: "line" + (id ? " pick" : "") + (id && sel.requirement === id ? " on" : ""),
            onclick: id ? () => choose({ requirement: id }) : null }, line || " ", id ? h("span", { class: "states" }, states(id)) : null);
        })) : h("div", { class: "empty", text: m.description ? "" : "This module has no description file." });
      };
      if (tab === "explain" && ex) {
        const ms = motionsOf(active), now = stage3d ? (stage3d.modules[active] || { values: {} }).values : {};
        const told = (ex.motions || []).filter((x) => !ms.some((o) => o.name === x.name));
        const drive = (x) => {
          const d = x.drive, per = x.unit === "rad" ? " deg/s" : " mm/s";
          const by = d && parts.filter((p) => p.id === d.part)[0];
          return d ? h("div", { class: "note sub" }, "Drive: ", by ? h("button", { class: "chip", type: "button", text: A.join([by.name, by.maker, by.part_number || by.product]),
            onclick: (e) => { e.stopPropagation(); choose({ part: by.id }); } }) : null, by ? " " : "", (A.join([d.force_n != null ? d.force_n + " N" : "", d.torque_nm != null ? d.torque_nm + " N m" : "", d.speed != null ? d.speed + per : ""]) || "not known") + " ",
            A.basis(d.basis), (d.evidence || []).map(source)) : null;
        };
        body.appendChild(h("div", { class: "stack", style: "gap:12px" },
          ex.summary ? h("p", { class: "lead", text: ex.summary }) : null,
          (ex.steps || []).length ? h("ol", { class: "list" }, ex.steps.map((s) => {
            const on = String(sel.step) === String(s.n);
            return h("li", { class: "pick" + (on ? " on" : ""), onclick: () => { choose({ step: s.n }); if (!on && s.motion) move(s.motion, typeof s.to === "number" ? s.to : null); } },
              h("div", { class: "head" }, h("b", { class: "sub num", text: s.n + "." }), h("span", { text: s.text }), h("span", { class: "grow" }),
                s.operation ? A.chip(s.operation, "id", { title: "The operation of the concept that this step carries out" }) : null,
                s.motion ? A.chip("moves", "", { title: s.motion + (told.some((x) => x.name === s.motion) ? ": a click shows its parts" : ": a click plays it in the view") }) : null));
          })) : null,
          h("h2", { text: "What moves" }),
          ms.length ? ms.filter((mo) => !mo.lead).map((mo) => {
            const k = mo.unit === "rad" ? 180 / Math.PI : 1000, unit = mo.unit === "rad" ? "°" : " mm", more = ms.filter((o) => o.lead === mo.name);
            slides[mo.name] = U.helpers.motionControl(mo, now[mo.name], (v) => { if (sel.motion !== mo.name) { sel = { motion: mo.name }; mark(); } move(mo.name, v); });
            return h("div", { class: "motion" }, h("div", { class: "row wrap" }, h("b", { text: mo.name }), A.chip(mo.type), more.length ? A.chip("+" + more.length, "", { title: "Moves together with it: " + more.map((o) => o.name).join(", ") }) : null,
              A.basis(mo.basis), (mo.evidence || []).map(source),
              h("span", { class: "grow" }), h("span", { class: "sub num", text: mo.type === "continuous" ? "turns freely" : Math.round(mo.range[0] * k) + " to " + Math.round(mo.range[1] * k) + unit })),
            slides[mo.name], drive(mo), mo.note ? h("div", { class: "note sub", text: mo.note }) : null);
          }) : told.length ? null : h("p", { class: "sub", text: "Nothing in this module moves." }),
          told.map((x) => h("div", { class: "motion pick" + (sel.motion === x.name ? " on" : ""), onclick: () => choose({ motion: x.name }) },
            h("div", { class: "row wrap" }, h("b", { text: x.name }), A.chip(x.type), A.basis(x.basis), (x.evidence || []).map(source), h("span", { class: "grow" }),
              h("span", { class: "sub num", text: A.join([x.radius_mm != null ? "radius " + x.radius_mm + " mm" : "", x.frequency_hz != null ? x.frequency_hz + " Hz" : "",
                x.wave ? "swings ±" + x.wave.amplitude + " at " + x.wave.frequency_hz + " Hz" : ""]) })),
            drive(x), x.note ? h("div", { class: "note sub", text: x.note }) : null))));
      } else if (tab === "description" || tab === "explain") {
        body.appendChild(described());
      } else if (tab === "sources") {
        const read = pdfs[active] || [], cited = {};
        body.appendChild(h("ul", { class: "list" }, (trace.evidence || []).map((e) => {
          const open = sel.source === e.id, pdf = A.pdfOf(read, e.url);
          if (pdf) cited[pdf.file] = true;
          return h("li", { class: "pick" + (open ? " on" : ""), onclick: () => choose({ source: e.id }) },
            h("div", { class: "head" }, A.chip(e.id, "id"), e.kind ? A.chip(e.kind) : null, pdf ? A.chip("PDF", "", { title: "Fetched and read as a PDF" }) : null,
              h("span", { class: open ? "" : "one", text: e.title }), h("span", { class: "grow" }),
              e.read ? h("span", { class: "sub", style: "white-space:nowrap", title: "How much of it was read", text: e.read }) : null),
            open ? [e.note ? h("div", { class: "note", text: "Taken from it: " + e.note }) : null,
              h("div", { class: "note" }, e.url ? h("a", { href: e.url, target: "_blank", rel: "noopener", text: e.url, onclick: (ev) => ev.stopPropagation() }) : null,
                e.checked ? "  ·  checked " + e.checked : ""), pdf ? A.pdfLine(pdf) : null] : null);
        })));
        const rest = read.filter((r) => !cited[r.file]);
        if (rest.length) body.appendChild(h("div", { class: "stack", style: "gap:2px;margin-top:10px" }, h("h2", { text: (trace.evidence || []).length ? "Read as PDF, named by no source" : "Read as PDF so far" }),
          rest.map((r) => h("div", {}, h("div", { class: "one", title: r.url, text: String(r.file).split("/").pop() }), A.pdfLine(r)))));
      } else if (!trace.parts && !(tab === "cautions" && check)) {
        const changes = tab === "parts" ? (revised[active] || {}).changes || [] : [];
        const button = m.needs_cad ? A.runButton("cad", m.id, cad.status, cad.revise ? "Revise the CAD" : "Design the CAD") : null;
        if (changes.length) body.appendChild(h("div", { class: "stack", style: "gap:8px" },
          h("p", { class: "sub", text: "The CAD came as a file: its parts are not listed with their sources. What the revision changed in it:" }),
          h("ul", { class: "list" }, changes.map((c) => h("li", {},
            h("div", { class: "head" }, h("b", { text: c.name || "" }), c.change ? A.chip(c.change) : null, h("span", { class: "grow" }),
              (c.parts || []).length > 1 ? h("span", { class: "sub num", text: c.parts.length + " parts" }) : null),
            c.note ? h("div", { class: "note", text: c.note }) : null, c.estimate ? h("div", { class: "note", text: "Estimated: " + c.estimate }) : null)))));
        else body.appendChild(h("div", { class: "empty" }, h("div", { class: "stack", style: "align-items:center" },
          h("p", { text: !m.needs_cad ? "This module needs no new CAD." : cad.status === "running" ? "The agent is drawing the CAD."
            : cad.revise && cad.status === "idle" ? "The CAD came as a file. It can be revised from " + [(cad.revise.photos || []).length
              ? "the photos of the module (" + cad.revise.photos.length + ")" : "", cad.revise.video ? "the video of the set-up" : ""].filter(Boolean).join(" and ") + "."
              : cad.revise && cad.step ? "The CAD came as a file: its parts are not listed with their sources."
                : cad.trace && !traces[active] ? "Loading the CAD model."
                  : cad.status === "done" ? "No trace file for this CAD." : "No CAD yet." }), button, A.liveLine(m.id))));
      } else if (tab === "requirements") {
        const open = openReq;
        const named = {};
        ((design || {}).functions || []).forEach((f) => (f.candidates || []).forEach((c) => { named[c.id] = Object.assign({ of: f }, c); }));
        const ways = trace.ways || [];
        const silent = (check || {}).ways_not_answered || [];
        if (ways.length || silent.length) body.appendChild(h("div", { class: "stack ways", style: "gap:4px;margin-bottom:10px" }, h("h2", { text: "Chosen way of working" }),
          h("ul", { class: "list" }, ways.map((w) => { const c = named[w.id] || {}, none = !(w.parts || []).length || silent.indexOf(w.id) >= 0;
            return h("li", { class: "pick" + (sel.way === w.id ? " on" : ""), onclick: () => choose({ way: w.id }) },
              h("div", { class: "head req" }, none ? A.dot("fail") : null, A.chip(w.id, "id"), h("b", { class: "text", text: c.name || "" }),
                h("span", { class: "states" }, h("span", { class: "sub num", text: none ? "no part carries it out" : w.parts.length + (w.parts.length === 1 ? " part" : " parts") }),
                  h("button", { class: "chip", type: "button", text: "candidates ›", title: "The candidates of this function, in the concept",
                    onclick: (e) => { e.stopPropagation(); S.query = { tab: "options", cand: w.id }; A.go("concept", null, true); } }))),
              c.of ? h("div", { class: "note", text: c.of.id + "  " + (c.of.text || "") }) : null, w.how ? h("div", { text: w.how }) : null);
          }).concat(silent.filter((id) => !ways.some((w) => w.id === id)).map((id) => h("li", {}, h("div", { class: "head" }, A.dot("fail"), A.chip(id, "id"),
            h("span", { class: "text", text: ((named[id] || {}).name || "") + ": the record of the CAD does not say which parts carry it out" }))))))));
        body.appendChild(h("ul", { class: "list" }, requiresOf(active).map((r) => {
          const own = parts.filter((p) => (p.requirements || []).indexOf(r.id) >= 0), v = r.verify || {};
          const from = M ? (r.from || []).map((id) => M.row(id)).filter(Boolean) : [];
          return h("li", { class: "pick" + (sel.requirement === r.id ? " on" : ""), onclick: () => choose({ requirement: r.id }) },
            h("div", { class: "head req" }, A.chip(r.id, "id"), h("span", { class: "sub num", text: own.length + (own.length === 1 ? " part" : " parts") }),
              h("span", { class: "states" }, states(r.id))),
            r.text ? h("div", { text: r.text }) : null,
            open[r.id] ? h("div", { class: "note", text: "Not in the CAD yet: " + open[r.id] }) : null,
            sel.requirement === r.id ? [h("div", { class: "row wrap" }, own.map((p) =>
              h("button", { class: "chip", text: p.id + " " + p.name, onclick: (e) => { e.stopPropagation(); tab = "parts"; choose({ part: p.id }); } }))),
            r.accept || r.rationale || v.by || v.method ? h("dl", { class: "kv", style: "margin-top:4px" },
              r.rationale ? [h("dt", { text: "Rationale" }), h("dd", { text: r.rationale })] : null, r.accept ? [h("dt", { text: "Acceptance" }), h("dd", { text: r.accept })] : null,
              U.reqs.planned(v) ? [h("dt", { text: "Verified by" }), h("dd", { text: U.reqs.planned(v) })] : null,
              v.conditions ? [h("dt", { text: "Conditions" }), h("dd", { text: v.conditions })] : null, v.method ? [h("dt", { text: "Method" }), h("dd", { text: v.method })] : null) : null,
            M && M.needs[r.id] ? h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { type: "button", text: "Edit plan", disabled: A.busy(),
              onclick: (e) => { e.stopPropagation(); U.reqs.editPlan(M, M.needs[r.id], true); } })) : null,
            from.length ? h("div", { class: "stack from", style: "gap:4px;margin-top:4px" }, h("span", { class: "sub", text: "Comes from" }), from.map((p) =>
              h("div", { class: "row wrap", style: "align-items:baseline;gap:6px" }, h("button", { class: "chip id", type: "button", text: p.id,
                onclick: (e) => { e.stopPropagation(); S.query = { tab: "requirements", req: p.id }; A.go("concept", null, true); } }),
              U.reqs.linkChip(M, p.link), U.reqs.resultChips(M, p), h("div", { class: "sub", style: "flex-basis:100%", text: p.text })))) : null] : null);
        })));
        const rest = (trace.unresolved || []).filter((u) => !requiresOf(active).some((r) => r.id === u.requirement));
        if (rest.length) body.appendChild(h("div", { class: "stack", style: "gap:6px;margin-top:10px" }, h("h2", { text: "Not in the CAD yet" }),
          rest.map((u) => h("div", { class: "row", style: "align-items:baseline" }, A.dot("unknown"), A.chip(u.requirement, "id"), h("span", { class: "sub", text: u.why })))));
      } else if (tab === "parts") {
        const list = (title, items, word) => items && items.length ? [h("dt", { text: title }), h("dd", {}, A.basis(word), " ", items.join("; "))] : null;
        body.appendChild(h("table", { class: "t" }, h("thead", {}, h("tr", {}, ["", "Part", "From", "Product or method"].map((t) => h("th", { text: t })))),
          h("tbody", {}, parts.map((p) => {
            const model = MODEL[p.model];
            return [h("tr", { class: "pick" + (sel.part === p.id ? " on" : "") + (off(p) ? " off" : ""), onclick: () => choose({ part: p.id }) },
              h("td", { style: "white-space:nowrap" }, fixable ? tick("part:" + p.name) : null, partButton(p), " ", A.chip(p.id, "id")),
              h("td", {}, p.name, p.simplified ? [" ", A.chip("simplified", "stale", { title: "Not drawn: " + p.simplified })] : null,
                p.get ? [" ", A.chip("similar shape", "stale", { title: "Drawn by the agent. Add the manufacturer's CAD file to replace it." })] : null),
              h("td", { style: "white-space:nowrap" }, A.chip(p.source), model && p.source !== "make" ? A.chip(model[0], "", { title: model[1] }) : null),
              h("td", { text: [p.maker, p.part_number].filter(Boolean).join(" ") || p.method || "" })),
            "part:" + p.name in mine ? h("tr", {}, h("td"), h("td", { colspan: 3 }, how("part:" + p.name, "What to change (needed)"))) : null,
            sel.part === p.id ? h("tr", { class: "on" }, h("td"), h("td", { colspan: 3 }, h("dl", { class: "kv" },
              p.function || p.reason ? [h("dt", { text: "Does" }), h("dd", { text: p.function || p.reason })] : null,
              p.product ? [h("dt", { text: "Product" }), h("dd", {}, [p.maker, p.product, p.part_number].filter(Boolean).join(" · "), " ",
                p.url ? h("a", { href: p.url, target: "_blank", rel: "noopener", text: "source" }) : null, p.checked ? h("span", { class: "sub", text: "  checked " + p.checked }) : null)] : null,
              p.method ? [h("dt", { text: "Made by" }), h("dd", { text: p.method })] : null,
              p.simplified ? [h("dt", { text: "Not drawn" }), h("dd", { text: p.simplified })] : null,
              p.mass_g != null ? [h("dt", { text: "Mass" }), h("dd", { class: "num", text: p.mass_g + " g" })] : null,
              model ? [h("dt", { text: "Model" }), h("dd", {}, model[1], p.terms ? h("div", { class: "note sub", text: p.terms }) : null,
                p.share === false ? h("div", { class: "note sub", text: "Not for sharing: its terms do not let the file be passed on." }) : null,
                p.shared_as ? h("div", { class: "note sub", text: p.shared_as === "box" ? "In this copy a box of its outer size stands in for it." : "Left out of this copy." }) : null)] : null,
              p.get && p.get.url ? [h("dt", { text: "To get" }), h("dd", {}, h("a", { href: p.get.url, target: "_blank", rel: "noopener", text: "maker's CAD" }),
                h("div", { class: "note sub", text: (p.get.why ? p.get.why + " " : "") + "Download it into input/vendor/ of the project; the next CAD round uses it." }))] : null,
              list("Sizes", p.confirmed, "source"), list("Guessed", p.estimated, "estimate"),
              (p.evidence || []).length ? [h("dt", { text: "Sources" }), h("dd", { class: "row wrap" }, p.evidence.map(source))] : null,
              p.reference ? [h("dt", { text: "Looked at" }), h("dd", { text: p.reference })] : null,
              p.function && p.reason && p.reason !== p.function ? [h("dt", { text: "Why" }), h("dd", { text: p.reason })] : null),
            h("div", { class: "row wrap", style: "margin-top:4px" }, p.component ? A.chip("concept " + p.component, "id", { title: "The part of the concept it stands for" }) : null,
              (p.requirements || []).map((r) =>
                h("button", { class: "chip id", text: r, onclick: (e) => { e.stopPropagation(); tab = "requirements"; choose({ requirement: r }); } }))))) : null];
          }))));
      } else if (tab === "routes") {
        body.appendChild(h("ul", { class: "list" }, routes.map((r) =>
          h("li", { class: "pick" + (sel.route === r.id ? " on" : ""), onclick: () => choose({ route: r.id }) },
            h("div", { class: "head" }, h("i", { class: "swatch", style: "background:" + (A.KINDS[r.kind] || "#6b7280") }), A.chip(r.id, "id"), h("span", { text: r.kind }),
              h("span", { class: "one", text: endName(r.from) + " → " + endName(r.to) }), h("span", { class: "grow" }),
              r.moving ? A.chip("moves", "", { title: "One end moves: it needs slack" }) : null,
              r.diameter_mm ? h("span", { class: "sub num", text: r.diameter_mm + " mm" }) : null),
            sel.route === r.id ? h("dl", { class: "kv", style: "margin-top:4px" },
              h("dt", { text: "From" }), h("dd", { text: endName(r.from) }), h("dt", { text: "To" }), h("dd", { text: endName(r.to) }),
              r.slack ? [h("dt", { text: "Slack" }), h("dd", { text: r.slack })] : null, r.note ? [h("dt", { text: "Note" }), h("dd", { text: r.note })] : null,
              (r.parts || [r.part]).filter(Boolean).length ? [h("dt", { text: "Runs in" }), h("dd", { text: (r.parts || [r.part]).filter(Boolean)
                .map((id) => id + " " + ((parts.filter((p) => p.id === id)[0] || {}).name || "")).join(", ") })] : null,
              r.connection ? [h("dt", { text: "Concept" }), h("dd", { text: "connection " + r.connection })] : null) : null))));
      } else {
        const note = A.verdictNote(cad.verdict);
        if (note) body.appendChild(note);
        if (check) {
          const name = (n) => h("button", { class: "chip" + (sel.names && sel.names.indexOf(n) >= 0 ? " on" : ""), text: n,
            onclick: () => choose({ names: [n] }) });
          const seats = Object.keys(spots).filter((k) => spots[k].module === active).length;
          const problems = check.problems || [], out = {};
          const far = (by) => (by && typeof by === "object" ? Object.keys(by).map((k) => ({ "-z": "below", "+z": "above" }[k] || k) + " " + by[k] + " mm").join(", ") : by + " mm");
          (check.outside_envelope || []).forEach((o) => { const by = far(o.by_mm || {}); (out[by] = out[by] || []).push(o.part); });
          const place = (o) => {
            const mo = motionsOf(active).filter((x) => x.name === o.motion)[0], turn = mo && mo.unit === "rad", lo = mo ? mo.range[0] : 0, hi = mo ? mo.range[1] : 0;
            let at = Number(o.at) || 0;
            if (!mo) return { at: at, text: "at " + at + ((((ex || {}).motions || []).filter((x) => x.name === o.motion)[0] || {}).type === "orbit" ? "° of its circle" : "") };
            const was = mo && mo.cad && Array.isArray(mo.cad.range) && mo.cad.range.length === 2 && mo.cad.range[1] !== mo.cad.range[0] ? mo.cad.range : null;
            if (was) at = lo + (at - was[0]) / (was[1] - was[0]) * (hi - lo);
            else if (mo && (mo.free || at < Math.min(lo, hi) - 1e-9 || at > Math.max(lo, hi) + 1e-9)) at = turn ? at * Math.PI / 180 : at / 1000;
            return { at: at, text: "at " + Math.round(at * (turn ? 180 / Math.PI : 1000)) + (turn ? "\u00b0" : " mm") };
          };
          const stand = (o) => {
            move(null);
            const values = {};
            Object.keys(o.pose).forEach((m) => { values[m] = place({ motion: m, at: o.pose[m] }).at; });
            if (stage3d) stage3d.setValues(active, values);
          };
          const ids = (title, rows, hint, parts, list) => ((rows || []).length ? [h("div", { class: "row wrap", title: hint }, h("span", { class: "sub", text: title }),
            rows.map((x) => [list ? pick(key(list, x)) : null, parts && typeof x === "string" ? name(x) : A.chip(typeof x === "string" ? x : x.id || x.name || x.part || JSON.stringify(x), "id")])),
          list ? rows.map((x) => ask(key(list, x), "How to solve it (empty: the agent decides)")) : null] : null);
          const meets = {};
          (check.motion_overlaps || []).forEach((o) => (meets[o.motion] = meets[o.motion] || []).push(o));
          const moved = check.motion_checks || [], still = moved.filter((x) => x.status !== "checked");
          const key = (list, x) => {
            const id = typeof x === "string" ? x : x.opening || x.requirement || x.motion || x.seat || x.operation || x.part || x.a;
            return id ? "check:" + list + ":" + id : null;
          };
          const pick = (k) => (fixable && k ? tick(k) : null), ask = (k, hint) => (fixable && k ? how(k, hint) : null);
          const partOf = (id) => (parts.filter((p) => p.id === id || p.name === id)[0] || {}).name || id;
          const scope = [].concat(check.scope || []);
          const CRIT = { function: "Function", motion: "Motion", layout: "Layout", interfaces: "Interfaces", drive: "Drive", safety: "Safety", access: "Access", simplification: "Simplification" };
          const CRIT_WORD = { pass: "pass", fail: "fail", unknown: "not known", stated: "stated only" };
          const CRIT_SAID = { stated: "Written in the files; the check did not test it.", unknown: "The check could not tell." };
          const crit = Array.isArray(check.criteria) ? check.criteria.filter((c) => c && typeof c === "object") : [];
          const grade = (s) => crit.filter((c) => c.status === s).length;
          const depth = typeof check.detail_scope === "string" ? { note: check.detail_scope } : check.detail_scope && typeof check.detail_scope === "object" ? check.detail_scope : null;
          body.appendChild(h("div", { class: "stack", style: "gap:6px;margin-bottom:10px" },
            h("div", { class: "row" }, A.dot(problems.length || grade("fail") ? "fail" : still.length || grade("unknown") ? "unknown" : "pass"), h("b", { text: "CAD check" }),
              scope.length ? null : h("span", { class: "sub", text: check.motion_overlaps ? "drawn pose, and each motion at its ends" : "drawn pose only" })),
            problems.length ? h("ul", { style: "margin:0;padding-left:18px" }, problems.map((t) => h("li", { text: t })))
              : grade("fail") ? null : h("span", { class: "sub", text: "No problem found" + (still.length ? " in what was looked at." : ".") }),
            crit.length ? h("table", { class: "t tight crit" }, h("tbody", {}, crit.map((c) => h("tr", { class: c.status || "" },
              h("td", { style: "white-space:nowrap", title: CRIT_SAID[c.status] || null }, h("span", { class: "dot " + (c.status || "") }), " " + (CRIT_WORD[c.status] || c.status || "")),
              h("td", {}, h("b", { text: CRIT[c.id] || c.id || "" }), c.asks ? h("div", { class: "sub", text: c.asks }) : null,
                c.found && typeof c.found === "object" && Object.keys(c.found).length ? h("div", { class: "num", text: "Found: " + Object.keys(c.found).map((k) => k.replace(/_/g, " ") + " " + c.found[k]).join(" \u00b7 ") }) : null,
                c.note || c.reason ? h("div", { text: c.note || c.reason }) : null))))) : null,
            depth ? h("details", { class: "explain" }, h("summary", { text: "How far the CAD is drawn" }), depth.note ? h("p", { text: depth.note }) : null,
              [["Drawn", depth.covered], ["Not drawn", depth.not_covered]].map(([name, rows]) => ([].concat(rows || []).length ? [h("p", { class: "sub", style: "margin-bottom:2px", text: name }),
                h("ul", { style: "margin:0;padding-left:18px" }, [].concat(rows).map((t) => h("li", { text: t })))] : null))) : null,
            scope.length ? h("details", { class: "explain" }, h("summary", { text: "What the check looked at" }), h("ul", { style: "margin:4px 0 0;padding-left:18px" }, scope.map((t) => h("li", { class: "sub", text: t })))) : null,
            moved.length ? h("div", { class: "row wrap", title: "A motion is moved to a few places of its range and the parts are tested there; a motion that was not moved has not passed" },
              A.dot(still.length ? "unknown" : "pass"), h("span", { class: "sub", text: (moved.length - still.length) + " of " + moved.length + " motions moved by the check" }),
              still.map((x) => [pick(key("motions_not_checked", x)), h("button", { class: "chip", title: x.why || "not moved", text: x.motion + ": not moved", onclick: () => { tab = "explain"; choose({ motion: x.motion }); } })])) : null,
            still.map((x) => ask(key("motions_not_checked", x), "How to make it checkable (empty: the agent decides)")),
            check.openings && !(check.openings_blocked || []).length ? h("div", { class: "row wrap" }, A.dot("pass"),
              h("span", { class: "sub", text: check.openings + (check.openings === 1 ? " opening is" : " openings are") + " free along " + (check.openings === 1 ? "its" : "their") + " line" })) : null,
            check.margins && !(check.margins_short || []).length ? h("div", { class: "row wrap" }, A.dot("pass"),
              h("span", { class: "sub", text: check.margins + (check.margins === 1 ? " number reaches" : " numbers reach") + " what the requirement needs (as the trace states them)" })) : null,
            (check.openings_blocked || []).map((o) => {
              const op = (trace.openings || []).filter((x) => x.id === o.opening)[0] || {};
              return [h("div", { class: "row wrap" }, pick(key("openings_blocked", o)), A.dot("fail"), h("span", { class: "sub", text: "opening closed" }),
                h("button", { class: "chip" + (sel.opening === o.opening ? " on" : ""), text: A.join([o.opening, op.what]), title: op.diameter_mm ? op.diameter_mm + " mm across" : "", onclick: () => toOpening(o) }),
                h("span", { class: "sub", text: "solid in" }), name(partOf(o.part))), ask(key("openings_blocked", o), "How to open it (empty: the agent decides)")];
            }),
            (check.margins_short || []).map((x) => {
              const k = key("margins_short", x);
              return [h("div", { class: "row wrap", title: "A number the requirement needs, against what the design has" }, pick(k), A.dot("fail"),
                h("span", { class: "sub", text: "falls short" }), x.requirement ? h("button", { class: "chip id", text: x.requirement, onclick: () => { tab = "requirements"; choose({ requirement: x.requirement }); } }) : null,
                h("span", { text: x.what }), h("span", { class: "num", text: "has " + x.has + ", needs " + (x.sense === "at_most" ? "at most " : "at least ") + x.needs + " " + (x.unit || "") }), A.basis(x.basis)),
              ask(k, "How to reach it (empty: the agent decides)")];
            }),
            (check.made_parts_simplified || []).length ? [h("div", { class: "row wrap", title: "A made part with something left out of its shape: the Parts tab says what" },
              A.dot("unknown"), h("span", { class: "sub", text: "made, drawn simplified" }), check.made_parts_simplified.map((id) => [pick(key("made_parts_simplified", id)), name(partOf(id))])),
            check.made_parts_simplified.map((id) => ask(key("made_parts_simplified", id), "What to draw in full (empty: the agent decides)"))] : null,
            (trace.unresolved || []).length ? [h("div", { class: "row wrap", title: "A requirement the CAD does not show yet: the Requirements tab says why" },
              A.dot("unknown"), h("span", { class: "sub", text: "not in the CAD yet" }), trace.unresolved.map((u) => [pick(key("unresolved_requirements", u)), h("button", { class: "chip id", text: u.requirement,
                title: u.why, onclick: () => { tab = "requirements"; choose({ requirement: u.requirement }); } })])),
            trace.unresolved.map((u) => ask(key("unresolved_requirements", u), "How to meet it (empty: the agent decides)"))] : null,
            (check.overlaps || []).map((o) => h("div", { class: "row wrap" }, h("span", { class: "sub", text: "overlap" }), name(o.a), name(o.b),
              h("span", { class: "sub num", text: o.volume_mm3 != null ? Number(o.volume_mm3).toFixed(1) + " mm³" : "" }))),
            Object.keys(meets).map((mo) => {
              const rows = meets[mo], k = key("motion_overlaps", rows[0]), at = {};
              rows.forEach((o) => { const p = place(o); (at[p.text] = at[p.text] || { p: p, rows: [] }).rows.push(o); });
              const spots = Object.keys(at).map((t) => at[t]);
              const line = (s) => {
                const both = [].concat.apply([], s.rows.map((o) => o.parts || [o.a, o.b].filter(Boolean))).filter((x, i, all) => all.indexOf(x) === i);
                const vol = s.rows.reduce((sum, o) => sum + (Number(o.volume_mm3) || 0), 0), spot = (s.rows.filter((o) => o.at_m)[0] || {}).at_m;
                return h("div", { class: "row wrap" }, h("button", { class: "chip" + (sel.motion === mo && sel.at === s.p.at ? " on" : ""), text: s.p.text,
                  onclick: () => { sel = { names: both, motion: mo, at: s.p.at }; near(spot, 0.08); mark(); move(mo, s.p.at); panel(); } }),
                s.rows.length > 1 ? h("span", { class: "sub", text: s.rows.length + " pairs" }) : null, both.map(name),
                vol ? h("span", { class: "sub num", text: vol.toFixed(0) + " mm³" }) : null);
              };
              return [h("div", { class: "row wrap" }, pick(k), A.dot("fail"), h("span", { class: "sub", text: "meet while moving" }), h("b", { text: mo }),
                rows.length > 1 ? h("span", { class: "sub", text: rows.length + " pairs of parts at " + spots.length + (spots.length === 1 ? " place" : " places") + " of its range" }) : null),
              spots.length > 3 ? h("details", { class: "explain", open: sel.motion === mo }, h("summary", { text: "The " + spots.length + " places" }), spots.map(line)) : spots.map(line),
              ask(k, "How to clear it (empty: the agent decides)")];
            }),
            (check.pose_overlaps || []).map((o, i, all) => {
              const k = all.findIndex((x) => x.motion === o.motion) === i ? key("pose_overlaps", o) : null, on = sel.pose === o;
              return h("div", { class: "row wrap" }, pick(k), A.dot("fail"), h("span", { class: "sub", text: "meet in step " + o.step }),
                h("button", { class: "chip" + (on ? " on" : ""), text: Object.keys(o.pose).map((m) => m + " " + place({ motion: m, at: o.pose[m] }).text).join(", "),
                  onclick: () => { sel = { names: [o.a, o.b], pose: o }; near(o.at_m, 0.08); mark(); stand(o); panel(); } }),
                name(o.a), name(o.b), h("span", { class: "sub num", text: Number(o.volume_mm3).toFixed(0) + " mm\u00b3" }), ask(k, "How to clear it (empty: the agent decides)"));
            }),
            (check.motion_outside_envelope || []).map((o) => {
              const p = place(o);
              return h("div", { class: "row wrap" }, h("span", { class: "sub", text: "leaves its place while moving" }),
                h("button", { class: "chip" + (sel.motion === o.motion && sel.at === p.at ? " on" : ""), text: o.motion + " " + p.text,
                  onclick: () => { sel = { names: [o.part], motion: o.motion, at: p.at }; mark(); move(o.motion, p.at); panel(); } }),
                name(o.part), h("span", { class: "sub num", text: o.by_mm != null ? far(o.by_mm) : "" }));
            }),
            ids("bought, no source", check.bought_without_source, "A bought part without maker, part number, page or the kind of its model", true),
            ids("maker's model, no terms", check.official_without_terms, "A maker's CAD model used without its terms named", true),
            ids("drawn from a data sheet, no size taken", check.generated_without_confirmed_size, "A model drawn after the product without the sizes taken from its page", true),
            ids("route with an open end", check.routes_with_unknown_end, "A wire or hose that names a part the CAD does not have, or no port"),
            [["lines_in_the_air", "hangs in the air", "No plate, frame, duct or clip holds this stretch of wire or hose.", (o) => o.free_mm],
              ["lines_off_their_port", "end away from its part", "An end hangs in the air, away from the part it should connect to.", (o) => o.gap_mm],
              ["lines_too_short", "too short at end of motion", "At one end of the motion, the distance between the two ends exceeds the length of the wire or hose.", (o) => o.apart_mm - o.length_mm]]
              .map(([k, text, hint, far]) => (check[k] || []).map((o) => [h("div", { class: "row wrap", title: hint }, pick(key(k, o)), h("span", { class: "sub", text: text }), name(o.part),
                h("span", { class: "sub num", text: Number(far(o)).toFixed(0) + " mm" })), ask(key(k, o), "How to hold it (empty: the agent decides)")])),
            ids("motion without parts", check.motions_with_unknown_part, "A motion of the explanation that names no part of the CAD"),
            ids("motion not explained", check.motions_not_explained, "A motion of the description that How it works leaves out"),
            ids("connection without a route", check.connections_without_route, "A connection of the concept that no wire or hose of the CAD carries"),
            ids("chosen way without a part", check.ways_not_answered, "A way of working taken in the concept that no part of the CAD is said to carry out"),
            ids("operation without a step", check.operations_without_step, "An operation of the concept that no step of How it works carries out", false, "operations_without_step"),
            ids("concept part without a part", check.components_without_part, "A part of the concept that no part of the CAD stands for", false, "components_without_part"),
            ids("opening the check could not read", check.openings_unreadable, "An opening without two points and a diameter: it was not tested"),
            ids("number the check could not read", check.margins_unreadable, "A margin without two numbers and a sense: it was not compared"),
            ids("name used twice", check.names_used_twice, "", true), ids("not in the parts list", check.parts_missing_in_trace, "", true),
            ids("listed, not in the CAD", check.trace_parts_not_in_cad, ""),
            (check.touching_nothing || []).length ? h("div", { class: "row wrap" }, h("span", { class: "sub", text: "touches nothing" }),
              check.touching_nothing.map(name)) : null,
            Object.keys(out).map((by) => [h("div", { class: "row wrap" }, h("span", { class: "sub", text: "outside its place" }),
              h("span", { class: "sub num", text: by }), out[by].map((n) => [pick(key("outside_envelope", n)), name(n)])),
            out[by].map((n) => ask(key("outside_envelope", n), "How to bring it in (empty: the agent decides)"))]),
            (check.seats_blocked || []).map((o) => [h("div", { class: "row wrap" }, pick(key("seats_blocked", o)), h("span", { class: "sub", text: "in the room of an item" }),
              A.chip(o.seat, "id"), name(o.part), h("span", { class: "sub num", text: o.volume_mm3 != null ? Number(o.volume_mm3).toFixed(0) + " mm³" : "" })),
            ask(key("seats_blocked", o), "How to free it (empty: the agent decides)")]),
            (check.seats_unsupported || []).length ? h("div", { class: "row wrap" }, h("span", { class: "sub", text: "nothing carries the item" }),
              check.seats_unsupported.map((id) => A.chip(id, "id"))) : null,
            ids("on top of an item that must leave", (check.seats_covered || []).map((o) => o.part), "A part that remains in place on top of an item that must leave its seat"),
            seats ? h("div", { class: "sub", text: seats + (seats === 1 ? " seat" : " seats") + ": the items stand on them in cyan and are not part of the CAD." }) : null));
        }
        const fix = fixes[active], log = ((fixlogs[active] || {}).fixes || []).slice().reverse();
        if (log.length) body.appendChild(h("div", { class: "stack", style: "gap:6px;margin-bottom:10px" }, h("h2", { text: "Fixes " + log.length }), log.map((f, k) => {
          const b = (f.check_before || {}).problems, a = (f.check_after || {}).problems, left = (f.check_after || {}).list || [];
          const fresh = ((f.check_after || {}).new || []).filter((x) => !/^(box_mm|envelope_mm):/.test(x));
          const state = (x) => ({ resolved: "pass", needs_check: "unknown" }[x] || "fail");
          const word = { sim: "model", system: "scene", cad: "CAD", isaac: "Isaac run" };
          const found = { openings_blocked: "opening closed", margins_short: "falls short", motion_overlaps: "meet while moving", pose_overlaps: "meet in a step", seats_blocked: "in the room of an item",
            lines_in_the_air: "hangs in the air", lines_off_their_port: "end away from its part", lines_too_short: "too short at end of motion",
            operations_without_step: "operation without a step", components_without_part: "concept part without a part", made_parts_simplified: "drawn simplified",
            motions_not_checked: "not moved by the check", unresolved_requirements: "not in the CAD yet", outside_envelope: "outside its place" };
          const told = (it) => {
            const c = String(it.check || ""), cut = c.indexOf(":");
            return it.check ? { id: cut > 0 ? c.slice(cut + 1) : c, kind: cut > 0 ? found[c.slice(0, cut)] || c.slice(0, cut).replace(/_/g, " ") : "CAD check" } : { id: it.caution || it.part, kind: "" };
          };
          const ids = (f.items || []).map((it) => told(it).id);
          return h("details", { class: "explain fix", open: k === 0 }, h("summary", {}, ids.slice(0, 2).join(", ") + (ids.length > 2 ? " and " + (ids.length - 2) + " more" : ""),
            h("span", { class: "sub", text: "  " + A.join([A.when(f.time), f.by && f.by !== "person" ? "by " + f.by + " in the person's place" : ""]) })),
          h("table", { class: "t tight" }, h("tbody", {}, (f.items || []).map((it) => {
            const id = it.caution || it.part || it.check, r = (f.result || []).filter((x) => (x.caution || x.part || x.check) === id)[0] || {};
            return h("tr", {}, h("td", {}, A.chip(told(it).id, "id"), told(it).kind ? h("div", { class: "sub", text: told(it).kind }) : null), h("td", {}, h("div", { class: "sub", text: it.how ? "Asked: " + it.how : "Left to the agent" }),
              r.text ? h("div", { text: r.text }) : null), h("td", { style: "white-space:nowrap" }, r.status ? [A.dot(state(r.status)), " " + String(r.status).replace("_", " ")] : ""));
          }))),
          b != null && a != null ? h("div", { class: "row wrap" }, A.dot(a > b || fresh.length ? "fail" : a ? "unknown" : "pass"),
            h("span", { text: "Checked again: " + b + (b === 1 ? " problem" : " problems") + " before, " + a + " after" + (fresh.length ? ", new: " + fresh.join("; ") : "") }),
            left.length ? h("div", { class: "sub", style: "flex-basis:100%", text: "Left: " + left.join("; ") }) : null) : null,
          h("div", { class: "row wrap" }, had[active] ? h("button", { class: "chip", text: (S.query.before === "1" ? "Show the CAD after the fix" : "Show the CAD before the fix"), onclick: () => {
            S.query = Object.assign({}, S.query, { before: S.query.before === "1" ? "" : "1", tab: "cautions" });
            if (!S.query.before) delete S.query.before;
            A.go("cad", active, true);
          } }) : null, (f.stale || []).length && k === 0 ? [h("span", { class: "sub", text: "made from the CAD before it:" }),
            f.stale.map((s) => {
              const now = s === "sim" ? ((A.moduleOf(active) || {}).sim || {}).stale : s === "isaac" ? ((A.stage("system") || {}).isaac || {}).stale : (A.stage(s) || {}).stale;
              return now === false ? h("span", { class: "chip", title: "It was out of date after this fix and has been made again since", text: (word[s] || s) + " made again since" })
                : h("button", { class: "chip stale", title: "Out of date: it was made from the CAD before this fix", text: (word[s] || s) + " out of date",
                  onclick: () => A.go(s === "system" || s === "isaac" ? "system" : s, s === "sim" ? active : null) });
            })] : null));
        })));
        else if (fix) body.appendChild(h("details", { style: "margin-bottom:10px" },
          h("summary", { style: "cursor:pointer;font-weight:600", text: "Last fix · " + fix.items.map((it) => it.caution || it.part).join(", ") }),
          fix.lines.map((t) => h("div", { class: "sub", style: "margin-top:4px", text: t.replace(/\*\*/g, "") }))));
        body.appendChild(cautions.length ? h("ul", { class: "list" }, cautions.map((c) =>
          h("li", { class: "pick" + (sel.caution === c.id ? " on" : ""), onclick: () => choose({ caution: c.id }) },
            h("div", { class: "head" }, fixable ? tick(c.id) : null, A.dot(c.status), A.chip(c.id, "id"), A.chip(c.kind), h("span", { class: "title", text: c.problem })),
            fixable ? how(c.id, "How to solve it (empty: the agent decides)") : null,
            sel.caution === c.id ? h("dl", { class: "kv", style: "margin-top:4px" },
              c.resolution ? [h("dt", { text: "Fix" }), h("dd", { text: c.resolution })] : null,
              h("dt", { text: "When" }), h("dd", { text: c.condition || "" }), h("dt", { text: "Problem" }), h("dd", { text: c.problem || "" }),
              h("dt", { text: "Action" }), h("dd", { text: c.action || "" }), h("dt", { text: "Basis" }), h("dd", { text: c.basis || "" }),
              h("dt", { text: "State" }), h("dd", { text: (c.status || "").replace("_", " ") + (c.part ? " · " + c.part : "") })) : null)))
          : h("div", { class: "empty", text: "No caution was marked." }));
      }
      const bar = A.todoBar("cad", m.id) || A.changeBar("cad", m.id), button = m.needs_cad ? A.runButton("cad", m.id, cad.status, cad.revise ? "Revise the CAD" : "Design the CAD") : null;
      const again = m.needs_cad && (cad.status === "done" || cad.status === "failed" || cad.status === "waiting")
        ? h("button", { class: "ghost later", text: "Start over", disabled: A.busy(), onclick: () => A.confirmThen(
          "Start " + m.id + " over from its beginning (its description, or the CAD that was given)? What was made so far is moved aside.", "Start over",
          () => A.run("cad", m.id, ["--restart"])) }) : null;
      const first = !!cad.revise && cad.status === "idle";
      if (bar || again || (button && (trace.parts || first))) right.appendChild(h("footer", { style: "align-items:flex-end" },
        bar || h("span", { class: "grow", text: first ? "The CAD came as a file; round 0 can revise it from the photos of the module and the video of the set-up." : "" }),
        fixButton, again, bar ? null : trace.parts || cad.status === "failed" || first ? button : null));
    }
    function overview() {
      const rows = A.modules().map((m) => {
        const cad = m.cad || {}, trace = traces[m.id] || {}, c = trace.cautions || [];
        const open = c.filter((x) => x.status === "unreviewed").length, check = c.filter((x) => x.status === "needs_check").length;
        const failing = cad.criteria && typeof cad.criteria === "object" ? Object.keys(cad.criteria).filter((k) => cad.criteria[k] === "fail") : [];
        return h("li", { class: "pick", onclick: () => setActive(m.id),
          onmouseenter: () => stage3d && stage3d.emphasise({ hover: { module: m.id } }), onmouseleave: () => stage3d && stage3d.emphasise({ hover: null }) },
          h("div", { class: "head" }, A.dot(A.waits("cad", m.id) ? "waiting" : m.needs_cad ? (cad.status === "done" && A.unverified(cad) ? ((cad.verdict.checks || {}).fail ? "fail" : "made") : cad.status) : ""),
            A.chip(m.id, "id"), h("span", { class: "title", text: titleOf(m, design) }), h("span", { class: "grow" }),
            m.needs_cad ? null : A.chip(m.kind), m.role && m.role !== "process" ? A.chip(m.role) : null, A.staleChip(cad, m.id),
            failing.length ? h("span", { class: "chip", title: "Criteria of the CAD check that fail: " + failing.join(", ") }, A.dot("fail"), failing.length) : null,
            open ? h("span", { class: "chip" }, A.dot("unreviewed"), open) : null, check ? h("span", { class: "chip" }, A.dot("needs_check"), check) : null,
            trace.parts ? h("span", { class: "sub num", text: trace.parts.length + " parts" }) : null,
            (cad.extensions || []).map((id) => h("span", { class: "chip", text: id, title: "The agent used this extension to create this CAD model." })),
            cad.status === "running" ? h("span", { class: "spin" }) : null), A.liveLine(m.id));
      });
      const judged = !!M && M.rows.length > 0, all = judged && otab === "requirements", wired = wires.has() && otab === "wiring";
      right.appendChild(h("header", {}, judged || wires.has() ? h("div", { class: "seg" }, [["modules", "Modules"], judged ? ["requirements", "Requirements " + M.rows.length] : null,
        wires.has() ? ["wiring", wires.label()] : null].filter(Boolean).map(([k, name]) =>
        h("button", { class: otab === k ? "on" : "", onclick: () => { otab = k; if (k !== "requirements") litAll(null); panel(); } }, name))) : h("h2", { text: "Modules" })));
      right.appendChild(h("div", { class: "body" }, all ? reqs.node : wired ? wires.node : rows.length ? h("ul", { class: "list" }, rows) : h("div", { class: "empty", text: "No module yet." }),
        all || wired ? null : U.extensions.box(true)));
      if (all) { reqs.reveal(); litAll(reqs.row()); }
      wires.show(wired);
      const idle = A.modules().some((m) => m.needs_cad && (!m.cad || m.cad.status === "idle"));
      const failed = A.modules().some((m) => m.needs_cad && m.cad && m.cad.status === "failed");
      const ready = A.modules().some((m) => (m.cad || {}).status === "done" || (!m.needs_cad && m.sim));
      right.appendChild(h("footer", {}, h("div", { class: "grow" }, A.todoBar("cad")),
        idle ? h("button", { class: "primary", text: A.modules().some((m) => m.cad && m.cad.revise && m.cad.status === "idle") ? "Revise the CAD" : "Design the CAD",
          disabled: A.busy(), onclick: () => A.run("cad") }) : null,
        failed ? h("button", { text: "Retry", disabled: A.busy(), onclick: () => A.run("cad", null, ["--retry"]) }) : null,
        !idle && ready ? h("button", { class: "primary", text: "To the simulation", onclick: () => A.go("sim") }) : null));
    }

    (async function load() {
      const st = A.stage("concept");
      if (st.design) design = await A.readJson(st.design).catch(() => null);
      if (stage3d && design && design.space) stage3d.setSpace(design.space);
      M = await U.reqs.load(design).catch(() => null);
      if (M) reqs.set(M);
      panel();
      const sys = A.stage("system"), placed = {};
      if (sys.scene) scene = await A.readJson(sys.scene).catch(() => null);
      ((scene || {}).modules || []).forEach((r) => {
        placed[r.id] = r;
        if (stage3d && r.asset && r.asset.pose && r.asset.reach_m) stage3d.addReach(r.asset.pose, r.asset.reach_m);
      });
      if (!scene && stage3d && design) {
        const robots = await A.readJson("concept/reference/robots.json").catch(() => ({}));
        (design.modules || []).forEach((d) => {
          const at = (d.asset || {}).at, r = robots[(d.asset || {}).robot];
          if (at && r && r.reach_mm) stage3d.addReach([[1, 0, 0, at.x], [0, 1, 0, at.y], [0, 0, 1, at.z || 0], [0, 0, 0, 1]], r.reach_mm / 1000);
        });
      }
      const arms = {}, times = (A, B) => A.map((r) => [0, 1, 2, 3].map((k) => r.reduce((s, v, n) => s + v * B[n][k], 0)));
      for (const d of (stage3d && design && design.modules) || []) {
        const robot = (placed[d.id] || {}).asset || {}, file = robot.review_data || "system/arm/" + d.id + "_review_data.js";
        if (!(d.asset || {}).robot || (!robot.review_data && !(await exists(file)))) continue;
        const data = await U.loadReview(A.fileUrl(file)).catch(() => null), own = d.asset.gripper + "_";
        if (data && (robot.pose || data.pose)) // a gripper of the person's own is drawn as the module it is
          arms[d.id] = { pose: robot.pose || data.pose, flange: data.flange, name: robot.name || robot.robot || d.asset.robot,
            data: mods.some((m) => m.id === d.asset.gripper) ? Object.assign({}, data, { bodies: data.bodies.filter((b) => b.name.indexOf(own) !== 0) }) : data };
      }
      let x = 0;
      for (const m of mods.slice().sort((a, b) => (b.id === active) - (a.id === active))) {
        const d = design && (design.modules || []).filter((q) => q.id === m.id)[0], label = m.id + " " + titleOf(m, design);
        const rel = (m.cad && m.cad.review) || (m.sim && m.sim.review), alone = !rel && m.cad && m.cad.status === "done" && m.cad.parts; // a file for somebody who helps has the parts only
        if (m.cad && m.cad.trace) traces[m.id] = await A.readJson(m.cad.trace).catch(() => ({}));
        if (m.id === active) tab = firstTab();
        if (m.cad && m.cad.trace) fixes[m.id] = await lastFix(m.cad.trace);
        if (m.cad && m.cad.check) checks[m.id] = await A.readJson(m.cad.check).catch(() => null);
        if (m.cad && m.cad.check && m.cad.revise && !(traces[m.id] || {}).parts)
          revised[m.id] = await A.readJson(m.cad.check.replace(/cad_check\.json$/, "cad_revisions.json")).catch(() => null);
        if (m.cad && m.cad.fix_log) fixlogs[m.id] = await A.readJson(m.cad.fix_log).catch(() => null);
        if (m.cad && m.cad.fetched) pdfs[m.id] = await A.fetched(m.cad.fetched);
        sources = sourcesOf(design, traces);
        if (!stage3d) continue;
        try {
          if (rel || alone) {
            if (m.cad && m.cad.review) had[m.id] = await exists(beforeOf(m.cad.review));
            const review = alone ? { bodies: [], joints: [] } : await U.loadReview(A.fileUrl(had[m.id] && S.query.before === "1" && m.id === active ? beforeOf(m.cad.review) : dataOf(rel)));
            const before = had[m.id] && S.query.before === "1" && m.id === active;
            const meshes = m.cad && m.cad.parts && !before ? ((await U.loadReview(A.fileUrl(m.cad.parts)).catch(() => ({}))).parts || []).filter((p) => p && p.visual) : review.parts;
            const data = m.cad && (m.cad.review || alone) && (traces[m.id] || {}).parts ? cadData(review, traces[m.id], meshes) : review;
            whole[m.id] = !!data.whole;
            const row = placed[m.id], on = d && d.role === "tool" && arms[((design.modules || []).filter((q) => (q.asset || {}).gripper === m.id && (arms[q.id] || {}).flange)[0] || {}).id];
            const mod = stage3d.addModule(m.id, data, row && row.pose && row.box_m ? { pose: row.pose } : on ? { pose: times(on.pose, on.flange) }
              : d && d.place ? { place: d.place, size: d.size_m } : { place: { x: x, y: 0 } }, label);
            if (!on) x += mod.local.max.x - mod.local.min.x + 0.08;
          } else if (d && d.place && d.size_m) stage3d.addPlaceholder(m.id, d.size_m, d.place, label);
          const arm = arms[m.id];
          if (arm) stage3d.addModule(stage3d.modules[m.id] ? m.id + "/arm" : m.id, arm.data, { pose: arm.pose, owner: m.id }, label + " · " + arm.name);
        } catch (e) { A.notify(e.message); }
        if (!stage3d.renderer) return;
        stage3d.setLabels(!active && show.labels);
        stage3d.frame(active && stage3d.modules[active] ? active : null, true);
        panel();
      }
      if (stage3d && design) {
        const kinds = {}, bad = {};
        (design.items || []).forEach((k) => { kinds[k.id] = k; });
        ((scene || {}).item_types || []).forEach((k) => { if (k.round && kinds[k.id]) kinds[k.id] = Object.assign({}, kinds[k.id], { round: k.round }); });
        Object.keys(checks).forEach((id) => ((checks[id] || {}).seats_blocked || []).map((o) => o.seat)
          .concat((checks[id] || {}).seats_unsupported || []).forEach((seat) => { bad[seat] = true; }));
        spots = A.seatsOf(design);
        Object.keys(spots).forEach((id) => {
          const s = spots[id];
          if (kinds[s.item] && stage3d.modules[s.module]) stage3d.addItem(id, kinds[s.item], [[1, 0, 0, s.x], [0, 1, 0, s.y], [0, 0, 1, s.z], [0, 0, 0, 1]],
            { module: s.module, ghost: true, warn: !!(bad[id] || bad[s.seat]) });
        });
      }
      const q = Object.assign({}, S.query);
      if (active && q.hide) {
        const names = String(q.hide).split(",").map((x) => x.trim());
        partsOf(active).forEach((p) => { if (names.indexOf(p.id) >= 0 || names.indexOf(p.name) >= 0) (hidden[active] = hidden[active] || {})[p.name] = true; });
        veil();
      }
      if (active) setActive(active, true); else { dress(); panel(); }
      if (active && (q.req || q.part || q.caution || q.route || q.source || q.step || q.motion || q.tab || q.way)) {
        tab = q.tab || (q.caution ? "cautions" : q.part ? "parts" : q.route ? "routes" : q.source ? "sources" : q.step || q.motion ? "explain" : q.way ? "requirements" : "description");
        choose(q.way ? { way: q.way } : q.req ? { requirement: q.req } : q.part ? { part: q.part } : q.caution ? { caution: q.caution } : q.route ? { route: q.route }
          : q.source ? { source: q.source } : q.step ? { step: q.step } : q.motion ? { motion: q.motion } : {});
        const mo = q.motion && motionsOf(active).filter((m) => m.name === q.motion)[0];
        if (mo) move(mo.name, mo.range[0] + (mo.range[1] - mo.range[0]) * Math.min(Math.max(parseFloat(q.at === undefined ? 1 : q.at), 0), 1));
      }
      const shut = active && q.opening ? ((checks[active] || {}).openings_blocked || []).filter((o) => o.opening === q.opening)[0] : null;
      if (shut) toOpening(shut);
      if (active && had[active] && q.before === "1") caption.textContent = "Before the last fix";
      wires.load();
      A.ready();
    })();

    return {
      update: () => {
        if (sig() === loaded) return U.reqs.load().then((m) => { M = m; design = m.design || design; reqs.set(m); panel(); }).catch(() => panel());
        if (active) S.query = Object.assign({}, S.query, { tab: tab });
        A.go("cad", active, true);
      },
      pick: (id) => setActive(id),
      dispose: () => { if (stage3d) stage3d.dispose(); },
    };
  };

  A.views.system = function (host) {
    const st = A.stage("system"), own = U.extensions.box();
    if (!st.scene || !st.workflow) {
      const need = A.modules().filter((m) => m.needs_cad !== false), have = need.filter((m) => (m.sim || {}).status === "done").length;
      const ready = have > 0;
      const box = h("div", { class: "stack", style: "align-items:center" },
        h("p", { text: st.status === "running" ? "Placing the modules and timing the workflow."
          : st.scene ? "The scene is a draft: " + have + " of " + need.length + " modules have their simulation model."
            : ready ? "No workflow replay yet." : "Finish the simulation model of a module first." }),
        st.status === "running" ? A.liveLine(null) : null,
        st.scene ? h("a", { href: "#/" + S.name + "/cad", text: "CAD view" }) : null);
      if (!own.hidden) box.appendChild(own);
      box.appendChild(U.wiring.strip(U.wiring.open));
      host.appendChild(h("div", { class: "empty" }, box));
      if (st.scene) A.readJson(st.scene).then((scene) => {
        const all = (scene || {}).checks || [], open = all.filter((c) => c.status !== "pass");
        if (!all.length || !box.isConnected) return;
        box.appendChild(h("p", { class: "sub" }, A.dot(open.some((c) => c.status === "fail") ? "fail" : open.length ? "unknown" : "pass"),
          " Checks of the draft: " + (all.length - open.length) + " of " + all.length + " pass."));
        open.forEach((c) => box.appendChild(h("p", { class: "sub", text: A.join([c.id + " " + String(c.check).replace(/_/g, " "), (c.modules || []).join(", "), c.reason]) })));
      }).catch(() => {});
      return {};
    }
    if (!U.available) { host.appendChild(no3d()); return {}; }
    host.className = "cols v-system";
    const sig = () => { const s = A.stage("system"); return JSON.stringify([s.scene, s.workflow, s.status, s.version, s.assets, s.isaac, s.video]); };
    const loaded = sig(), isaac = st.isaac;
    const view = h("div"), caption = h("div", { class: "caption3d" });
    const play = h("button", { class: "primary", text: "Play", style: "min-width:72px" });
    const slider = h("input", { type: "range", min: 0, max: 1, step: 0.01, value: 0, "aria-label": "Time" });
    const clock = h("span", { class: "time" }), steps = h("ol", { class: "list" }), tabs = h("div", { class: "seg" }), list = h("div", { class: "body" });
    const levels = h("div", { class: "levels" });
    let rate = 1;
    const speed = h("div", { class: "seg", title: "Playback speed", style: "flex:none;flex-wrap:nowrap" }, [0.5, 1, 2, 4, 8, 16, 32].map((r) => h("button", { type: "button", class: r === rate ? "on" : "", text: r + "×",
      onclick: (e) => { rate = r; speed.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === e.currentTarget)); } })));
    let idle = [];
    const idleAt = () => idle.find((s) => s[0] <= t && t < s[1] - 0.5);
    const skip = h("button", { type: "button", style: "display:none", text: ">>",
      onclick: () => { const s = idleAt(); if (s) { pinned = null; t = s[1] - 0.3; last = 0; show(); } } });
    const tools = h("div", { class: "row" }), picked = h("div", { class: "row" }), hidden = {};
    const traces = {};
    let pick = null, labels = S.query.labels !== "0", motors = S.query.motors === "1";
    const left = h("section", { class: "box" }, h("header", {}, picked, h("span", { class: "grow" }), tools), h("div", { class: "body", style: "display:flex;padding:8px" }, view),
      h("div", { class: "player" }, play, slider, clock, speed, skip, U.film ? U.film.button({ stage: () => stage3d, total: () => replay && replay.total, rate: () => rate,
        title: () => S.name, caption: () => caption.textContent.split("  ·  ")[0], clock: () => clock.textContent, idle: () => idleAt(), playing: () => playing,
        seek: (x) => { setPlaying(false); pinned = null; t = x; show(); }, jump: (x) => { t = x; last = 0; }, play: () => setPlaying(true), pause: () => setPlaying(false) }) : null,
        canReport() && !S.example && !S.received ? h("button", { text: "Move a module", onclick: () => A.go("concept") }) : null,
        canReport() ? h("button", { text: "Report a problem", onclick: reportProblem }) : null));
    let replay = null, t = 0, playing = false, last = 0, at = -1, checks = [], tab = S.query.tab || "workflow", check = S.query.check || null;
    let wf = {}, pinned = null;
    let M = null;
    const probs = U.problems.pane({ problem: S.query.problem || null,
      toRequirement: (id) => { tab = "requirements"; check = null; reqs.pick(id, true); side(); },
      toRow: (n) => { const i = rowAt(n); tab = "workflow"; check = null; side(); if (i >= 0) toRow(i); },
      toCheck: (id) => { if (checks.some((c) => c.id === id)) { tab = "checks"; check = id; side(); } },
      onOpen: (p) => {
        if (tab !== "problems" || !replay) return;
        const e = (p || {}).elements || {}, i = ((p || {}).rows || []).length ? rowAt(p.rows[0]) : -1;
        if (i >= 0) toRow(i);
        stage3d.emphasise({ items: null, focus: null, warn: null, mark: "fail", bad: e.module && e.body ? [{ module: e.module, body: e.body }] : null, tint: e.module && !e.body ? [e.module] : null });
      } });
    const wires = U.wiring.pane({ picked: S.query.row || null, redraw: () => { if (tab === "wiring" && !wires.has()) tab = "workflow"; side(); }, onPick: (r) => U.wiring.light(stage3d, traces, r) });
    const reqs = U.reqs.pane({ mode: "result", picked: S.query.req || null,
      toProblem: (p) => { tab = "problems"; check = null; side(); probs.open(U.problems.idOf(p)); },
      toRow: (n) => { const i = rowAt(n); if (i >= 0) toRow(i); },
      onPick: (r) => { if (tab === "requirements") stage3d.emphasise({ bad: null, items: null, focus: null, warn: null, tint: r ? r.modules : null }); },
      toEvidence: (e, row) => {
        if (e.stage === "system" && checks.some((c) => c.id === e.check)) { tab = "checks"; check = e.check; side(); }
        else if (e.stage === "system") { tab = "workflow"; check = null; side(); }
        else U.reqs.toEvidence(e, row);
      },
      head: (m) => {
        const v = (m.record || {}).validation, s = (m.record || {}).selection;
        return v || s ? h("div", { class: "note valid" }, v ? [A.dot(v.validated ? "pass" : "unknown"), h("b", { text: " Validation: " }), v.validated ? "accepted by a person" : "not judged by a person",
          v.note ? h("div", { class: "sub", text: v.note }) : null] : null,
        s && s.recommended ? h("div", { class: "row wrap", style: "margin-top:4px" }, h("span", { class: "sub", text: "The assets follow combination" }),
          h("button", { class: "chip id", type: "button", text: s.recommended, title: "Open the candidates in the concept", onclick: () => { S.query = { tab: "options", combo: s.recommended }; A.go("concept", null, true); } }),
          s.chosen_by ? A.chip("chosen by " + A.who(s.chosen_by), s.chosen_by === "agent" || s.chosen_by === "person" ? "" : "stale") : null,
          A.chip(s.accepted ? "accepted by " + A.who(s.accepted.by) : "not accepted by a person yet", s.accepted && s.accepted.by === "person" ? "" : "stale"),
          s.remaining ? A.chip(s.remaining + " left to confirm", "stale") : null) : null) : null;
      } });
    let clearance = null, fullRun = false;
    const runs = st.scenarios || [], run = runs.filter((x) => x.tag === S.query.scenario)[0] || null;
    const LEVEL = { kinematic: ["motion only", "Paths, poses and shapes. No force, torque, friction or weight was looked at."],
      dynamic: ["with force and weight", "Run with contact, gravity, friction and the drives of the joints."] };
    const who = (by) => (!by ? "" : by.arm !== undefined ? A.join(["the arm", by.body]).replace(" · ", " ") : by.item ? by.item : A.join([by.module, by.body]).replace(" · ", " "));
    const right = h("div", { class: "stack" }, assets(), own, h("section", { class: "box", style: "flex:1" }, h("header", {}, tabs), list));
    host.appendChild(levels);
    host.appendChild(left);
    host.appendChild(right);
    const stage3d = new U.Stage3D(view, Object.assign(A.stageOptions(), { samples: true, labels: true,
      onPick: (hit) => { if (hit && !hit.body) return; pick = hit && { module: hit.module, body: hit.body }; dress(); } }));
    function dress() {
      const n = Object.keys(hidden).length, key = pick && pick.module + "/" + pick.body, mod = pick && stage3d.modules[pick.module];
      const name = pick && mod.owner + " " + (mod.bodies[pick.body].part || pick.body);
      const all = [].concat.apply([], Object.keys(stage3d.modules).map((id) => motorsOf(id, traces[id], stage3d.modules[id]))), driven = motors ? all.filter((x) => !hidden[x.module + "/" + x.body]) : [];
      stage3d.emphasise({ pick: pick, hide: Object.values(hidden), drives: driven });
      stage3d.setLabels(labels && !driven.length);
      stage3d.setTags(driven, (tag) => { pick = { module: tag.module, body: tag.body }; dress(); });
      picked.replaceChildren(...(pick ? [h("span", { text: name + (hidden[key] ? " (hidden)" : "") }),
        hideButton(name, !!hidden[key], () => { if (hidden[key]) delete hidden[key]; else hidden[key] = pick; dress(); })] : []));
      tools.replaceChildren(...(n ? [showAllChip(n, () => { Object.keys(hidden).forEach((k) => delete hidden[k]); dress(); })] : []),
        showChip("Labels", labels, () => { labels = !labels; dress(); }), ...(all.length ? [showChip("Motors", motors, () => { motors = !motors; dress(); })] : []));
    }
    view.appendChild(caption);
    const arms = {};
    const fmt = (s) => Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0");
    const told = (c) => (c.checked === 0 && c.status === "pass" ? "unknown" : c.status);
    const rank = (c) => ["fail", "unknown"].indexOf(told(c)) + 1 || 3;
    const SCOPE = { record: ["written down", "Only that it is written in the files was looked at; nothing was measured or moved."],
      static: ["shapes at rest", "The shapes as they are drawn; nothing moves."],
      poses: ["some poses", "Each motion at a few places of its range, not all the way through."],
      path: ["planned path", "The way of the arm as it was planned, against the shapes."] };
    const scopeChip = (c) => (c.scope ? A.chip((SCOPE[c.scope] || [c.scope])[0], "scope " + c.scope, { title: (SCOPE[c.scope] || [])[1] || null }) : null);
    function ranAt() {
      const slot = h("div");
      if (/\.json$/i.test(isaac.report || "")) A.readJson(isaac.report).then((r) => {
        const kinds = ["ran", "failed", "skipped"], by = {};
        kinds.forEach((k) => (r[k] || []).forEach((x) => { const L = x.level || ""; (by[L] = by[L] || { ran: [], failed: [], skipped: [] })[k].push(x); }));
        if (!Object.keys(by).some(Boolean)) return;
        const names = Object.keys(by).sort((a, b) => (a === "kinematic" ? -1 : b === "kinematic" ? 1 : a.localeCompare(b)));
        slot.appendChild(h("table", { class: "t tight scopes" }, h("tbody", {}, names.map((L) => h("tr", { title: (LEVEL[L] || [])[1] || null },
          h("td", {}, A.chip(L ? L + " · " + ((LEVEL[L] || [""])[0] || L) : "no level", "scope")),
          h("td", { class: "num" }, by[L].ran.length ? [A.dot("pass"), " " + by[L].ran.length + " ran"] : ""),
          h("td", { class: "num" }, by[L].failed.length ? [A.dot("fail"), " " + by[L].failed.length + " failed"] : ""),
          h("td", { class: "num sub" }, by[L].skipped.length ? by[L].skipped.length + " skipped" : ""))))));
        const rest = [].concat.apply([], names.map((L) => by[L].failed.map((x) => [L, "failed", x]).concat(by[L].skipped.map((x) => [L, "skipped", x]))));
        if (rest.length) slot.appendChild(h("details", { class: "explain" }, h("summary", { text: "What failed or was left out" }),
          h("ul", { class: "list" }, rest.map(([L, k, x]) => h("li", {}, h("div", { class: "head" }, A.dot(k === "failed" ? "fail" : ""), h("span", { text: x.what || "" }), h("span", { class: "grow" }), L ? A.chip(L, "scope") : null),
            h("div", { class: "note", text: A.join([k, x.why || x.result]) }))))));
      }).catch(() => {});
      return slot;
    }
    function assets() {
      const s = isaac.status || "idle", made = st.status === "done", wait = A.busy();
      const physics = h("div", { class: "seg", style: "flex:none;flex-wrap:nowrap" }, [["Default", false, "Skip the stretches where nothing moves once every body rests (faster)"],
        ["Full replay", true, "Step the physics through every second, the waits too"]].map(([text, on, title]) => h("button", { type: "button", class: on === fullRun ? "on" : "", text: text, title: title,
        disabled: wait, onclick: (e) => { fullRun = on; physics.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === e.currentTarget)); } })));
      const yes = (text, cls) => [physics, h("button", { class: cls || "", text: text, disabled: wait, onclick: () => A.run("isaac", null, fullRun ? ["--yes", "--full-replay"] : ["--yes"]) })];
      const film = isaac.video ? [h("button", { class: "primary", text: "Play the recording", onclick: () => showVideo(isaac.video, isaac.note, true) }),
        h("a", { href: A.fileUrl(isaac.video), download: "", text: "Download the video" })] : null;
      const rows = s === "running" ? [h("div", { class: "row" }, h("span", { class: "spin" }), h("b", { text: "Isaac Sim is running the assets." }))]
        : s === "done" ? [h("div", { class: "row wrap" }, A.dot("pass"), h("b", { text: "Tested in Isaac Sim" }), A.staleChip(isaac), h("span", { class: "grow" }),
          isaac.report ? h("a", { href: A.fileUrl(isaac.report), target: "_blank", rel: "noopener", text: "report" }) : null),
        isaac.note ? h("p", { class: "sub", text: isaac.note }) : null, h("div", { class: "row wrap" }, film, h("span", { class: "grow" }), yes("Run again", "ghost"))]
          : s === "failed" ? [h("div", { class: "row" }, A.dot("fail"), h("b", { text: "The Isaac Sim test failed" })), isaac.note ? h("p", { class: "sub", text: isaac.note }) : null,
            h("div", { class: "row wrap" }, h("span", { class: "grow sub", text: "The assets are complete without it." }), yes("Try again"))]
            : s === "unavailable" ? [h("div", { class: "row" }, A.dot(""), h("b", { text: "Isaac Sim is not set up here" })),
              h("p", { class: "sub", text: (isaac.note ? isaac.note + " " : "") + "The assets are complete without it." })]
              : s === "declined" ? [h("div", { class: "row wrap" }, h("span", { class: "grow", text: "Assets only: not tested in Isaac Sim." }), yes("Test in Isaac Sim"))]
                : made && !(A.S.example || A.S.received) ? [h("b", { text: "Test the generated assets in Isaac Sim?" }),
                  null,
                  h("div", { class: "row" }, h("span", { class: "grow sub", text: A.waitNote() }),
                    h("button", { text: "No, assets only", disabled: wait, onclick: () => A.run("isaac", null, ["--no"]) }), yes("Yes, test", "primary"))]
                  : A.S.example || A.S.received ? [] : [h("p", { class: "sub", text: "Make every asset first." })];
      const todo = A.todoFor("system");
      return h("section", { class: "box isaac" }, h("div", { class: "body stack", style: "gap:8px" }, A.verdictNote(st.verdict),
        st.stale && !(A.S.example || A.S.received) ? h("div", { class: "row wrap" }, A.dot("waiting"), h("span", { class: "grow", text: "The system is out of date: a stage changed since it was made." }),
          h("button", { class: "primary", text: "Make the system again", disabled: wait, onclick: () => A.run("system") })) : null,
        todo && todo.kind === "checks" ? h("div", { class: "stack", style: "gap:4px" }, h("div", { class: "row", style: "align-items:baseline" }, A.dot("fail"), h("span", { text: todo.text })),
          (todo.failed || []).length > 8 ? h("div", {}, h("button", { class: "chip", type: "button", text: "Show the " + todo.failed.length + " checks", onclick: () => { tab = "checks"; check = null; side(); } }))
            : h("div", { class: "row wrap" }, (todo.failed || []).map((id) => h("button", { class: "chip id", type: "button", text: id, onclick: () => { tab = "checks"; check = id; side(); } })))) : null,
        rows, ranAt(), A.standChip("system", null, ["isaac_yes", "isaac_no"]),
        h("div", { class: "row wrap", style: "border-top:1px solid var(--line);padding-top:8px" },
          h("span", { class: "grow sub", text: st.assets ? "" : "Make every package first." }),
          st.assets ? h("a", { class: "button", href: A.fileUrl(st.assets), download: "", text: "Download the assets (.zip)" }) : null)));
    }
    function band(design, cads, records, said) {
      const conds = [].concat.apply([], ((design || {}).modules || []).map((m) => ((m.method || {}).conditions || []).concat((m.method || {}).quality || [])));
      const count = (b) => conds.filter((c) => c.basis === b).length, cited = ((design || {}).evidence || []).length;
      const problems = cads.reduce((s, c) => s + ((c || {}).problems || []).length, 0), bad = checks.filter((c) => told(c) === "fail").length;
      const dark = checks.filter((c) => told(c) === "unknown").length, freed = checks.filter((c) => told(c) === "pass" && c.released).length, gaps = (wf.missing || []).length;
      const tallies = records.map((r) => A.tally(r)), answers = tallies.reduce((n, T) => n + T.rows.length, 0);
      const byPerson = tallies.reduce((n, T) => n + T.set.length + T.looked.length, 0), names = A.standIns(said, "sim", null, "submit");
      const s = isaac.status;
      const cells = [
        ["Literature basis", !cited && !conds.length ? "" : count("open") ? "unknown" : "pass", !cited && !conds.length ? "No source is recorded for this project."
          : A.join([cited + (cited === 1 ? " source" : " sources"), conds.length ? "conditions: " + count("source") + " from a source, " + count("estimate") + " estimated, " + count("open") + " open" : ""])],
        ["CAD and kinematic review", problems || bad ? "fail" : dark || gaps || (answers && byPerson < answers) ? "unknown" : "pass",
          A.join([cads.length ? (problems ? problems + (problems === 1 ? " CAD problem" : " CAD problems") : "CAD checks pass") : "",
            checks.length ? "scene checks" + (run && wf.checks ? " of the run " + run.tag : "") + ": " + (checks.length - bad - dark - freed) + " of " + checks.length + " pass" + (freed ? ", " + freed + " flagged but dismissed by the review agent" : "") + (bad ? ", " + bad + " fail" : "") + (dark ? ", " + dark + " could not be told" : "") : "",
            gaps ? gaps + " of " + ((wf.steps || []).length) + " rows of the workflow are not shown" : "",
            answers ? byPerson + " of " + answers + " answers set or looked at by a person" + (names.length ? " (sent by " + names.join(", ") + " in the person's place)" : "") : ""])],
        ["Isaac run", s === "done" ? (isaac.stale ? "unknown" : "pass") : s === "failed" ? "fail" : s === "running" ? "running" : "",
          s === "done" ? isaac.note || "Run and recorded." : s === "failed" ? isaac.note || "The run failed." : s === "running" ? "Running."
            : s === "unavailable" ? "Not run: no Isaac Sim on this machine." : "Not run."],
        ["Real experiment", "", "Not done. Motion and layout are checked on this page; the result of the experiment is not."]];
      levels.textContent = "";
      cells.forEach(([name, state, text]) => levels.appendChild(h("div", { class: "level" }, h("h2", {}, A.dot(state), name), h("p", { text: text }))));
    }
    function versions() {
      const P = S.P, row = (name, x, id) => x && x.version ? h("tr", {}, h("td", { text: name }), h("td", { class: "mono", text: A.short(x.version) }),
        h("td", { class: "sub", text: Object.keys(x.from || {}).map((k) => k + " " + A.short(x.from[k])).join(", ") }),
        h("td", {}, x.stale ? A.staleChip(x, id) : h("span", { class: "sub", text: "current" }))) : null;
      return h("table", { class: "t" }, h("thead", {}, h("tr", {}, ["Result", "Version", "Made from", ""].map((x) => h("th", { text: x })))), h("tbody", {},
        (P.input || {}).version ? h("tr", {}, h("td", { text: "Request" }), h("td", { class: "mono", text: A.short(P.input.version) }), h("td"), h("td")) : null,
        row("Concept", A.stage("concept")), A.modules().map((m) => [row(m.id + " CAD", m.cad, m.id), row(m.id + " model", m.sim, m.id)]),
        row("Scene", st), row("Isaac Sim run", isaac)));
    }
    function rowAt(n) { return replay ? replay.steps.map((s) => String(s.n)).indexOf(String(n)) : -1; }
    function toRow(i, time) {
      const s = replay.steps[i];
      setPlaying(false);
      pinned = i;
      t = Math.min(Math.max(typeof time === "number" ? time : s.t0 + 1e-3, 0), replay.total);
      at = -1;
      show();
    }
    function look(c) {
      const sel = (c && c.select) || null;
      stage3d.setMarkers(c && c.at_m ? [{ id: c.id, position: c.at_m, status: told(c) === "fail" ? "needs_change" : "", title: c.id + " " + c.reason }] : []);
      if (!c) return stage3d.emphasise({ bad: null, items: null, focus: null, warn: tab === "checks" ? [].concat.apply([], checks.filter((x) => told(x) === "fail" && !x.select).map((x) => x.modules || [])) : null });
      if (!sel && !c.at_m) return stage3d.emphasise(Object.assign({ bad: null, items: null, focus: null }, told(c) === "fail" ? { warn: c.modules, tint: null } : { warn: null, tint: c.modules }));
      const i = sel && sel.row != null ? rowAt(sel.row) : -1;
      if (sel && (i >= 0 || typeof sel.t === "number")) toRow(i >= 0 ? i : replay.stepAt(sel.t), typeof sel.t === "number" ? sel.t : undefined);
      const arm = sel && sel.item && (!sel.module || arms[sel.module]) && Object.keys(arms).map((k) => arms[k])[0];
      stage3d.emphasise({ warn: null, tint: null, items: sel && sel.item ? [sel.item] : null, mark: told(c),
        bad: sel && sel.module ? [{ module: sel.module, body: sel.body || null }].concat(arms[sel.module] && arms[sel.module] !== sel.module ? [{ module: arms[sel.module], body: sel.body || null }] : []) : null,
        focus: arm ? [{ module: arm, body: null }] : null });
      if (c.at_m) stage3d.focusOn(c.at_m, 0.22);
      else if (sel && sel.module && stage3d.modules[sel.module]) stage3d.frame(sel.module);
    }
    function gaps() {
      const by = {}, order = [];
      (wf.missing || []).forEach((m) => {
        const i = rowAt(m.row), s = replay.steps[i] || {}, key = (m.operation || m.row) + "|" + (m.why || "");
        if (!by[key]) { by[key] = { m: m, i: i, who: [] }; order.push(key); }
        by[key].who.push(s.label ? s.label.split(" · ")[0] : "row " + m.row);
      });
      const ends = wf.end_state || [], off = ends.filter((e) => !e.ok);
      return h("div", { class: "stack", style: "gap:8px" },
        h("p", { class: "sub", text: "A row marked not shown does not count as done." }),
        order.length ? h("ul", { class: "list" }, order.map((key) => {
          const g = by[key];
          return h("li", { class: "pick", onclick: () => { tab = "workflow"; check = null; side(); if (g.i >= 0) toRow(g.i); } },
            h("div", { class: "head" }, g.m.operation ? A.chip(g.m.operation, "id") : null, h("span", { text: g.m.what || "" })),
            h("div", { class: "note", text: g.who.join(", ") + (g.m.why ? ": " + g.m.why : "") }));
        })) : h("p", { class: "sub", text: "Every row is shown." }),
        ends.length ? [h("h2", { style: "margin-top:4px" }, "End of the batch " + (ends.length - off.length) + "/" + ends.length),
          h("ul", { class: "list" }, off.concat(ends.filter((e) => e.ok)).map((e) => h("li", { class: "pick", onclick: () => stage3d.emphasise({ items: [e.item], bad: null, focus: null }) },
            h("div", { class: "head" }, A.dot(e.ok ? "pass" : "fail"), A.chip(e.item, "id"), h("span", { text: e.ok ? "on " + (e.at || e.wanted) : "is on " + e.at + ", wanted on " + e.wanted }),
              e.ok && e.at && e.at !== e.wanted ? h("span", { class: "sub", text: "wanted " + e.wanted }) : null))))] : null);
    }
    function side() {
      host.classList.toggle("wide", tab === "problems");
      const bad = checks.filter((c) => told(c) === "fail"), picked = checks.filter((c) => c.id === check)[0];
      const lost = (wf.missing || []).length, off = (wf.end_state || []).filter((e) => !e.ok).length;
      tabs.textContent = "";
      const rq = M ? M.rows : [], has = (k) => rq.some((r) => r.result === k);
      [["workflow", "Workflow"], lost || (wf.end_state || []).length ? ["gaps", lost ? "Not shown " + lost : "End state"] : null, ["checks", "Checks"],
        (M && M.problems) || fromCad() ? ["problems", "Problems" + ((M && M.problems || []).length ? " " + M.problems.length : "")] : null,
        rq.length ? ["requirements", "Requirements"] : null, wires.has() ? ["wiring", wires.label()] : null,
        st.version ? ["versions", "Versions"] : null].filter(Boolean).forEach(([k, name]) => tabs.appendChild(h("button", { class: tab === k ? "on" : "",
        onclick: () => { tab = k; check = null; side(); } }, k === "checks" && checks.length
        ? [A.dot(bad.length ? "fail" : checks.some((c) => told(c) === "unknown") ? "unknown" : "pass"), " "] : k === "gaps" ? [A.dot(lost || off ? "fail" : "pass"), " "]
          : k === "problems" ? [A.dot((M && M.problems || []).length ? "fail" : "pass"), " "]
          : k === "requirements" && M.judged ? [A.dot(has("fail") ? "fail" : has("error") || has("inconclusive") || rq.some((r) => r.stale) ? "unknown" : has("not_run") ? "" : "pass"), " "] : null, name)));
      list.textContent = "";
      const scopes = Object.keys(SCOPE).filter((k) => checks.some((c) => c.scope === k));
      list.appendChild(tab === "workflow" ? steps : tab === "wiring" ? wires.node : tab === "versions" ? versions() : tab === "gaps" ? gaps() : tab === "requirements" ? reqs.node : tab === "problems" ? probs.node : h("div", { class: "stack", style: "gap:8px" },
        scopes.length ? null : h("p", { class: "sub", text: "Boxes only: reach and motion are not checked." }),
        run && wf.checks ? h("div", { class: "row", style: "gap:6px" }, A.chip("run " + run.tag), h("span", { class: "sub", text: "The checks of this run, not of the run as expected." })) : null,
        (() => {
          const lv = checks.map((c) => c.level).filter((x, i, all) => x && all.indexOf(x) === i), one = lv.length === 1 ? LEVEL[lv[0]] || [lv[0], ""] : null;
          const note = (wf.verification || {}).note, vals = (wf.verification || {}).values || {};
          const mods = Object.keys(vals).filter((k) => Object.keys(vals[k] || {}).some((b) => vals[k][b]));
          return lv.length || clearance != null ? h("div", { class: "sub" }, h("span", { title: one ? one[1] : null, text: A.join([one ? "Level: " + lv[0] + " (" + one[0] + ")" : lv.length ? "Levels: " + lv.join(", ") : "",
            clearance != null ? "a passing body must leave " + clearance + " mm to an item" : ""]) }),
            one && (note || one[1]) ? h("details", {}, h("summary", { style: "cursor:pointer", text: "What this level covers" }), h("p", { style: "margin:4px 0", text: note || one[1] }),
              mods.length ? [h("p", { style: "margin:4px 0", text: "A run with force and weight would rest on these physical values:" }),
                h("table", { class: "t tight" }, h("tbody", {}, mods.map((k) => h("tr", {}, h("td", {}, A.chip(k, "id")),
                  h("td", {}, ["assumed", "calculated", "estimate", "source"].filter((b) => vals[k][b]).map((b) => [A.basis(b), " " + vals[k][b] + "  "]))))))] : null) : null) : null;
        })(),
        scopes.length ? h("table", { class: "t tight scopes" }, h("tbody", {}, scopes.map((k) => {
          const mine = checks.filter((c) => c.scope === k), n = (s) => mine.filter((c) => told(c) === s).length;
          return h("tr", { title: SCOPE[k][1] }, h("td", {}, A.chip(SCOPE[k][0], "scope " + k)), h("td", { class: "num" }, n("pass") ? [A.dot("pass"), " " + n("pass")] : ""),
            h("td", { class: "num" }, n("fail") ? [A.dot("fail"), " " + n("fail")] : ""), h("td", { class: "num sub" }, n("unknown") ? [A.dot("unknown"), " " + n("unknown") + " not told"] : ""));
        }))) : null,
        h("ul", { class: "list" }, checks.slice().sort((a, b) => rank(a) - rank(b)).map((c) =>
          h("li", { class: "pick" + (check === c.id ? " on" : ""), onclick: () => { check = check === c.id ? null : c.id; if (!check) stage3d.frame(null); side(); } },
            h("div", { class: "head" }, A.dot(told(c)), A.chip(c.id, "id"), h("span", { text: String(c.check).replace(/_/g, " ") }), scopeChip(c),
              c.level && checks.some((x) => x.level && x.level !== c.level) ? A.chip(c.level, "scope", { title: (LEVEL[c.level] || [])[1] || null }) : null,
              h("span", { class: "grow" }), (c.modules || []).map((id) => A.chip(id, "id"))),
            h("div", { class: "note" + (check === c.id ? "" : " one"), text: c.reason }),
            c.checked != null && (check === c.id || c.checked === 0) ? h("div", { class: "note" + (c.checked === 0 ? " bad" : ""),
              text: c.checked === 0 ? "Nothing was checked." : "Looked at: " + c.checked + (c.select && check === c.id ? "  ·  shown at its place" : "") }) : null)))));
      at = -1;
      show();
      const lit = tab === "checks" && picked && list.querySelector(".list > .on");
      if (lit && lit.scrollIntoView) lit.scrollIntoView({ block: "nearest" });
      look(picked || null);
      if (tab === "requirements") { reqs.reveal(); if (reqs.row()) stage3d.emphasise({ tint: reqs.row().modules }); }
      if (tab === "problems") probs.reveal();
      wires.show(tab === "wiring");
    }
    function show() {
      if (!replay) return;
      replay.apply(t);
      slider.value = String(t);
      clock.textContent = fmt(t) + " / " + fmt(replay.total);
      const still = idleAt();
      skip.style.display = still ? "" : "none";
      if (still) skip.title = "Nothing moves here: skip the wait to " + fmt(still[1]);
      const i = pinned !== null ? pinned : replay.stepAt(t), step = replay.steps[i], lost = !!step && step.state === "missing";
      const hold = {};  // by what holds it: the items of a kind it holds, named when they are few
      replay.heldAt(t).filter((c) => !(c.by && c.by.set)).forEach((c) => { const k = who(c.by), kind = c.item.split(".")[0]; ((hold[k] = hold[k] || {})[kind] = hold[k][kind] || []).push(c.item); });
      const held = Object.keys(hold).map((k) => Object.keys(hold[k]).map((n) => (hold[k][n].length > 2 ? hold[k][n].length + " × " + n : hold[k][n].join(", "))).join(", ") + " held by " + k).join(" · ");
      caption.textContent = step ? (step.label ? step.label + ": " : step.n + ". ") + step.text + (step.kind === "transfer" && step.from_seat && step.to_seat ? "  ·  " + step.from_seat + " → " + step.to_seat : "")
        + (held ? "  ·  " + held : "") + (step.meets ? "  ·  meets " + step.meets : "")
        + (lost ? "  ·  not shown" + (step.why ? ": " + step.why : "") : "") : "";
      caption.classList.toggle("bad", !!(step && (step.meets || step.state === "collides" || lost)));
      if (i === at) return;
      at = i;
      if (!check && !(tab === "requirements" && reqs.row()) && !(tab === "problems" && probs.shown())) stage3d.emphasise({ tint: step && !lost ? step.module : null });
      steps.querySelectorAll("li[data-i]").forEach((li) => li.classList.toggle("on", li.dataset.i === String(i)));
      const row = steps.querySelector('li[data-i="' + i + '"]');
      if (row && row.parentNode.parentNode.tagName === "DETAILS" && (playing || pinned !== null)) row.parentNode.parentNode.open = true;
      if (row && playing) row.scrollIntoView({ block: "nearest" });
    }
    function setPlaying(on) {
      if (on && replay && t >= replay.total - 1e-6) t = 0;
      if (on) pinned = null;
      playing = !!on && !!replay;
      last = 0;
      play.textContent = playing ? "Pause" : "Play";
    }
    stage3d.onFrame = (now) => {
      if (!playing) return false;
      if (last) t = Math.min(t + rate * (now - last) / 1000, replay.total);
      last = now;
      show();
      if (t >= replay.total) setPlaying(false);
      return true;
    };
    play.addEventListener("click", () => setPlaying(!playing));
    slider.addEventListener("input", () => { setPlaying(false); pinned = null; t = parseFloat(slider.value); show(); });
    (async function load() {
      try {
        const [scene, workflow, design] = await Promise.all([A.readJson(st.scene), A.readJson(run ? run.workflow : st.workflow),
          A.stage("concept").design ? A.readJson(A.stage("concept").design).catch(() => null) : null]);
        checks = (run && workflow.checks) || scene.checks || [];
        clearance = scene.clearance_mm != null ? scene.clearance_mm : null;
        wf = workflow;
        band(design, [], [], []);
        Promise.all([Promise.all(A.modules().filter((m) => (m.cad || {}).check).map((m) => A.readJson(m.cad.check).catch(() => null))),
          Promise.all(A.modules().filter((m) => (m.sim || {}).record).map((m) => A.readJson(m.sim.record).catch(() => null))), A.decisions()])
          .then(([cads, records, said]) => band(design, cads, records, said));
        stage3d.setSpace(scene.space);
        stage3d.options.samples = !(scene.items || []).length;
        const lost = [];
        for (const mod of scene.modules || []) {
          const robot = mod.asset || {};
          const label = mod.id + " " + titleOf(A.moduleOf(mod.id) || { id: mod.id, name: mod.name || mod.id }, design) + (robot.robot ? " · " + (robot.name || robot.robot) : "");
          if (robot.pose && robot.reach_m) stage3d.addReach(robot.pose, robot.reach_m);
          if (mod.review_data) {
            const own = A.moduleOf(mod.id) || {}, cad = own.cad || {}, sim = own.sim || {}, apart = cad.parts && sim.package && !sim.stale;
            const [data, meshes, grouping] = await Promise.all([U.loadReview(A.fileUrl(mod.review_data)), apart ? U.loadReview(A.fileUrl(cad.parts)) : null,
              apart ? partsOfBodies(mod.id, cad, sim) : null].map((x) => Promise.resolve(x).catch(() => null)));
            if (!stage3d.renderer) return;
            if (data) stage3d.addModule(mod.id, withDrivers(asItems(meshes && grouping ? asParts(data, meshes.parts.filter((p) => p.visual), grouping) : data, mod.as_items)), { pose: mod.pose, floor: mod.floor, goesWith: mod.goes_with }, label);
            else lost.push(mod.id);
          } else if (mod.size_m && mod.place && !robot.review_data) stage3d.addPlaceholder(mod.id, mod.size_m, mod.place, label);
          if (robot.review_data && robot.pose && robot.kind === "mobile") { // the maker's model of a mobile robot, moved with its module's floor joints
            const data = await U.loadReview(A.fileUrl(robot.review_data));
            if (!stage3d.renderer) return;
            stage3d.addModule(mod.review_data ? mod.id + "/base" : mod.id, data,
              { pose: robot.pose, owner: mod.id, floor: mod.floor, follow: mod.review_data ? mod.id : null }, label);
          } else if (robot.review_data && robot.pose) {
            const data = await U.loadReview(A.fileUrl(robot.review_data)), ride = robot.on && (scene.modules || []).find((x) => x.id === robot.on);
            if (!stage3d.renderer) return;
            stage3d.addModule(mod.review_data ? mod.id + "/arm" : mod.id, data,
              Object.assign({ pose: robot.pose, owner: mod.id }, ride && ride.floor ? { floor: ride.floor, follow: ride.id } : {}), label);
            arms[mod.id] = mod.review_data ? mod.id + "/arm" : mod.id;
          }
          stage3d.frame(null, true);
        }
        const kinds = {}, shapes = {};
        (scene.item_types || []).forEach((k) => { kinds[k.id] = k; });
        if (!Object.values(kinds).some((k) => k.hollow)) {
          const design = await A.readJson("concept/design.json").catch(() => ({}));
          (design.items || []).forEach((x) => { if (x.hollow && kinds[x.id]) kinds[x.id] = Object.assign({}, kinds[x.id], { hollow: x.hollow }); });
        }
        for (const it of scene.items || []) {
          const k = kinds[it.type];
          if (!k || !it.pose) continue;
          if (k.review_data && !shapes[k.id]) shapes[k.id] = ((await U.loadReview(A.fileUrl(k.review_data)).catch(() => ({}))).bodies || [])[0] || {};
          if (!stage3d.renderer) return;
          stage3d.addItem(it.id, (shapes[k.id] || {}).visual ? { visual: shapes[k.id].visual } : k, it.pose);
        }
        stage3d.setRoutes((scene.routes || []).map((r) => ({ id: A.join([r.module, r.id]).replace(" · ", "/"), rides: r.module, points: r.path_m, diameter_mm: r.diameter_mm, color: hex(r.kind), follow: r.follow })));
        stage3d.showRoutes(S.query.routes !== "0");
        dress();
        Promise.all(A.modules().filter((m) => (m.cad || {}).trace).map((m) => A.readJson(m.cad.trace).then((x) => { traces[m.id] = x; }).catch(() => {})))
          .then(() => { if (stage3d.renderer) dress(); });
        if (workflow.arms) workflow.arms = workflow.arms.map((x) => (arms[x.module] ? Object.assign({}, x, { id: arms[x.module] }) : x));
        if (workflow.arm && arms[workflow.arm.module]) workflow.arm = Object.assign({}, workflow.arm, { id: arms[workflow.arm.module] });
        replay = new U.Replay(stage3d, workflow);
        idle = replay.quiet(3);
        slider.max = String(replay.total);
        slider.step = String(Math.max(replay.total / 1000, 0.01));
        const secs = (v) => (v >= 120 ? fmt(v) + " min" : Math.round(v * 10) / 10 + " s");
        const TIMED = { stated: ["time as designed", "The design says how long this takes."], moves: ["time of its moves", "As long as its moves take."],
          default: ["no time given", "No time is stated and nothing moves: a stand-in time."] };
        const toCheck = (c) => h("button", { class: "chip id", type: "button", text: c.id, onclick: (e) => { e.stopPropagation(); tab = "checks"; check = c.id; side(); } });
        const near = (s, status) => checks.filter((c) => c.check === "clearance" && c.status === status && String((c.select || {}).row) === String(s.n));
        const rowOf = (s, i) => h("li", { class: "pick" + (s.state === "missing" ? " lost" : ""), "data-i": i, onclick: () => toRow(i) },
          h("div", { class: "head" }, h("b", { class: "sub num", text: s.n + "." }), h("span", { text: s.text }), h("span", { class: "grow" }),
            s.loop ? A.chip(s.loop + (s.round ? " · round " + s.round : ""), "", { title: "A row of the repeat " + s.loop }) : null,
            s.operation ? A.chip(s.operation, "id") : null, s.module ? A.chip(s.module, "id") : null),
          s.timed || s.wait_s ? h("div", { class: "note", title: (TIMED[s.timed] || [])[1] || null,
            text: A.join([s.seconds != null ? secs(s.seconds) : "", (TIMED[s.timed] || [s.timed || ""])[0], s.wait_s ? "waits " + secs(s.wait_s) + " first" : ""]) }) : null,
          s.decides ? h("div", { class: "note" + (s.decides.met ? "" : " bad"), title: s.decides.assumed ? "The replay does not measure this: the run assumes the answer" : null },
            A.dot(!s.decides.met ? "fail" : s.decides.assumed ? "unknown" : "pass"), " decides " + s.decides.loop + ": " + (s.decides.met ? "met" : "not met") + (s.decides.assumed ? " (assumed)" : "")) : null,
          s.tight ? h("div", { class: "note bad", title: "A body passes an item closer than the clearance" + (clearance != null ? " of " + clearance + " mm" : "") }, h("span", { class: "tagx", text: "tight" }),
            " less room than the clearance" + (clearance != null ? " (" + clearance + " mm)" : ""), near(s, "fail").map((c) => [" ", toCheck(c)])) : null,
          near(s, "unknown").length ? h("div", { class: "note", title: "A body works close to an item taken as its simple shape: only the drawn shape of the item can decide" }, A.dot("unknown"),
            " close to an item, not decided", near(s, "unknown").map((c) => [" ", toCheck(c)])) : null,
          replay.grips.filter((c) => String(c.row) === String(s.n)).map((c) => h("div", { class: "note", title: "What held the item, from when to when, and where it was set down" },
            h("button", { class: "chip", type: "button", text: fmt(c.t0), onclick: (e) => { e.stopPropagation(); toRow(i, c.t0 + 1e-3); } }),
            " " + c.item + (c.by && c.by.set ? " set down" : " held by " + who(c.by)) + (c.t1 != null ? " until " + fmt(c.t1) : " to the end") + (c.to_seat ? ", then on " + c.to_seat : ""))),
          s.meets || s.state === "collides" ? h("div", { class: "note bad", title: s.why || "No way without a collision was found; the motion shown is the first one tried" }, A.dot("fail"),
            " meets " + (s.meets || "something"), s.check ? [" ", h("button", { class: "chip id", type: "button", text: s.check, onclick: (e) => { e.stopPropagation(); tab = "checks"; check = s.check; side(); } })] : null) : null,
          s.state === "missing" ? h("div", { class: "note" }, h("span", { class: "tagx", text: "not shown" }), " " + (s.why || "")) : s.state === "shown" && s.why ? h("div", { class: "note", text: s.why }) : null,
          s.arm && (s.arm.approach || s.arm.grip === "side") ? h("div", { class: "note", text: "arm: " + A.join([s.arm.path, s.arm.approach ? "comes " + s.arm.approach : "", s.arm.grip === "side" ? "holds it from the side" : ""]) }) : null,
          s.nearest ? h("div", { class: "note", title: "Not a failure: a body that only passes came within 10 mm of an item. A click shows that moment." },
            h("button", { class: "chip", type: "button", text: "passes at " + s.nearest.mm + " mm", onclick: (e) => { e.stopPropagation(); toRow(i, s.nearest.t); } }),
            " " + A.join([s.nearest.item, A.join([s.nearest.module, s.nearest.body]).replace(" · ", " ")])) : null);
        const groups = [];
        replay.steps.forEach((s, i) => {
          const key = s.sample === undefined ? "" : s.sample === null ? "batch" : "sample " + s.sample, last = groups[groups.length - 1];
          if (last && last.key === key) last.rows.push([s, i]);
          else groups.push({ key: key, title: s.sample === null ? "whole batch" : s.label ? String(s.label).split(" · ")[0] : key, rows: [[s, i]] });
        });
        steps.textContent = "";
        if (lost.length) steps.appendChild(h("li", { class: "sum" }, h("div", { class: "note bad" }, A.dot("fail"), " " + lost.join(", ") + (lost.length === 1 ? " is" : " are")
          + " not drawn: the model this system was made from is no longer there (it is being made again). The rows and checks below are those of the system as it was made.")));
        if (runs.length) steps.appendChild(h("li", { class: "sum" }, h("label", { class: "row", style: "gap:6px" }, h("span", { class: "sub", text: "Run" }),
          h("select", { "aria-label": "Run", style: "min-width:130px", onchange: (e) => { if (e.target.value) S.query.scenario = e.target.value; else delete S.query.scenario; delete S.query.t; delete S.query.step; delete S.query.check; A.go("system", null, true); } },
            [h("option", { value: "", text: "as expected", selected: !run })].concat(runs.map((x) => h("option", { value: x.tag, text: x.tag, selected: x === run })))),
          run && !wf.checks ? h("span", { class: "sub", text: "The checks of the page belong to the run as expected." }) : null)));
        if (wf.stopped) steps.appendChild(h("li", { class: "sum" }, h("div", { class: "note bad" }, A.dot("fail"), " Stopped at row " + wf.stopped.row + ": " + (wf.stopped.why || ""))));
        (wf.loops || []).forEach((x) => {
          const guess = replay.steps.some((s) => s.decides && s.decides.loop === x.id && s.decides.assumed), as = (wf.scenario || {})[x.id];
          steps.appendChild(h("li", { class: "sum" }, h("div", { class: "note" + (x.met ? "" : " bad"), title: guess ? "The replay does not measure the condition: this run assumes when it is met" : null },
            A.dot(!x.met ? "fail" : guess ? "unknown" : "pass"), " ", A.chip(x.id, "id"), " " + A.join([(x.operations || []).join(", ") + " repeat until " + (x.until || "?"),
              x.decided_by ? "decided by " + x.decided_by : "", x.max != null ? "at most " + x.max + " times" : "", x.expect != null ? x.expect + " expected" : "",
              "played " + x.played + (x.played === 1 ? " time" : " times") + (x.met ? ", met" : ", not met") + (!guess ? "" : as != null ? " (assumed: " + (as === "never" ? "never met" : "met in round " + as) + ")" : " (assumed)")]))));
        });
        if (replay.steps.some((s) => s.state)) {
          const n = (state) => replay.steps.filter((s) => s.state === state).length;
          const tight = replay.steps.filter((s) => s.tight).length;
          steps.appendChild(h("li", { class: "sum" }, A.dot(n("missing") || n("collides") || tight ? "fail" : "pass"),
            " " + n("shown") + " of " + replay.steps.length + " rows are shown" + (n("collides") ? " · " + n("collides") + " collides" : "") + (n("missing") ? " · " + n("missing") + " are not shown" : "")
            + (tight ? " · " + tight + " tight" : "")));
        }
        groups.forEach((g) => {
          if (!g.key) return g.rows.forEach(([s, i]) => steps.appendChild(rowOf(s, i)));
          const lost = g.rows.filter(([s]) => s.state === "missing").length, hit = g.rows.filter(([s]) => s.state === "collides").length;
          steps.appendChild(h("li", { class: "group" }, h("details", { open: lost < g.rows.length },
            h("summary", {}, h("b", { text: g.title }), h("span", { class: "sub", text: "  " + g.rows.length + " rows" + (hit ? " · " + hit + " collides" : "")
              + (lost ? " · " + (lost === g.rows.length ? "none shown" : lost + " not shown") : "") })),
            h("ol", { class: "list" }, g.rows.map(([s, i]) => rowOf(s, i))))));
        });
        if (!replay.steps.length) steps.appendChild(h("li", { class: "sub", text: "The workflow has no step." }));
        const q = S.query, named = replay.steps.filter((s) => String(s.n) === q.step)[0];
        if (q.t) t = Math.min(Math.max(parseFloat(q.t) || 0, 0), replay.total);
        else if (named) t = named.t0 + (named.t1 - named.t0) * Math.min(Math.max(q.at ? parseFloat(q.at) : 1, 0), 1) - 1e-3;
        if (named && named.t1 === named.t0) pinned = replay.steps.indexOf(named);
        if (check) tab = "checks";
        M = await U.reqs.load(design).catch(() => null);
        if (M) reqs.set(M);
        if (tab === "requirements" && !(M && M.rows.length)) tab = "workflow";
        if (tab === "problems" && !(M && M.problems) && !fromCad()) tab = "workflow";
        side();
        wires.load();
        if ((M && M.problems) || fromCad()) probs.set((M && M.problems) || []);
        A.ready();
      } catch (e) { A.notify(e.message); }
    })();
    return {
      update: () => {
        if (sig() !== loaded) return A.go("system", null, true);
        own.draw();
        U.reqs.load().then((m) => { M = m; reqs.set(m); probs.set(m.problems); side(); }).catch(() => {});
      },
      dispose: () => stage3d.dispose(),
    };
  };
})();
