"use strict";
// The equipment the person places before the concept: a floor plan on the request page, and the layout they confirm on the concept page.
(function () {
  const U = window.SHAPE_UI, A = U.app, h = A.h, S = A.S;
  const SNAP = 0.01, BASE = 0.2;  // metres: the step a drag snaps to, and the side of the base an arm is drawn with
  const SAMPLE = { space: { size_m: [1.5, 1] }, devices: [{ size_m: [0.45, 0.3], place: { x: 0.4, y: 0.62 } }, { size_m: [0.3, 0.42], place: { x: 1.08, y: 0.42 } }] };
  const rad = (deg) => (deg || 0) * Math.PI / 180;
  const mm = (v) => Math.round(v * 1000) / 1000;
  const m2 = (v) => Number(v).toFixed(2);
  const metres = (v) => (v == null ? "" : mm(v).toFixed(3).replace(/0$/, ""));
  const degrees = (v) => String(Math.round((v || 0) * 10) / 10);
  const beside = (v, ref) => (ref != null && Math.abs(v - ref) < 0.01 ? v.toFixed(3) : v.toFixed(2));  // to the millimetre where the two are that close
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const title = (r) => [r.maker, r.model].filter(Boolean).join(" ") || r.id;
  const sizeText = (s) => s.map(m2).join(" × ") + " m";

  // a point of a device's own frame on the plan, and a point of the plan in that frame
  function onPlan(d, p) {
    const a = rad(d.place.yaw_deg), c = Math.cos(a), s = Math.sin(a);
    return [d.place.x + p.x * c - p.y * s, d.place.y + p.x * s + p.y * c];
  }
  function onDevice(d, x, y) {
    const a = rad(d.place.yaw_deg), c = Math.cos(a), s = Math.sin(a), dx = x - d.place.x, dy = y - d.place.y;
    return { x: dx * c + dy * s, y: dy * c - dx * s };
  }
  const corners = (d) => [[-1, -1], [1, -1], [1, 1], [-1, 1]].map((k) => onPlan(d, { x: k[0] * d.size_m[0] / 2, y: k[1] * d.size_m[1] / 2 }));
  // what two convex outlines share (both counter-clockwise)
  function common(a, b) {
    let out = a;
    b.forEach((p, i) => {
      const q = b[(i + 1) % b.length], side = (r) => (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]), was = out;
      out = [];
      was.forEach((r, k) => {
        const t = was[(k + 1) % was.length], sr = side(r), st = side(t);
        if (sr >= 0) out.push(r);
        if ((sr >= 0) !== (st >= 0)) out.push([r[0] + (t[0] - r[0]) * sr / (sr - st), r[1] + (t[1] - r[1]) * sr / (sr - st)]);
      });
    });
    return out;
  }
  const areaOf = (poly) => Math.abs(poly.reduce((s, p, i) => { const q = poly[(i + 1) % poly.length]; return s + p[0] * q[1] - q[0] * p[1]; }, 0)) / 2;
  const overlap = (a, b) => { const part = common(corners(a), corners(b)); return part.length > 2 && areaOf(part) > 1e-6 ? part : null; };

  // What the page works out while the person places: the way from the arm to each point, what overlaps, and what leaves the work area.
  function judge(L, reachOf) {
    const W = L.space.size_m[0], D = L.space.size_m[1], arm = L.devices.filter((d) => d.robot)[0] || null, reach = arm ? reachOf(arm.robot) : null, by = {}, clashes = [];
    L.devices.forEach((d) => {
      const out = Math.max.apply(null, corners(d).map((p) => Math.max(-p[0], p[0] - W, -p[1], p[1] - D)));
      by[d.id] = { out: out > 5e-4 ? out : 0, hits: [], first: [], points: d.robot ? [] : d.points.map((p) => {
        const at = onPlan(d, p), need = arm ? Math.hypot(at[0] - arm.place.x, at[1] - arm.place.y) : null;
        return { at: at, need: need, ok: need == null || reach == null ? null : need <= reach + 1e-6 };
      }) };
    });
    L.devices.forEach((a, i) => L.devices.slice(i + 1).forEach((b) => {
      const part = overlap(a, b);
      if (part) { clashes.push(part); by[a.id].hits.push(b); by[a.id].first.push(b); by[b.id].hits.push(a); }
    }));
    return { arm: arm, reach: reach, by: by, clashes: clashes };
  }
  const needs = (s, J) => "needs " + beside(s.need, J.reach) + " m, the arm reaches " + m2(J.reach) + " m";
  const reachSay = (s, J) => (s.need == null ? "No robot arm on the layout" : s.ok == null ? "Robot arm reach unknown" : (s.ok ? "Within reach: " : "Out of reach: ") + needs(s, J));
  const cap = (t) => t.replace(/^is /, "").replace(/^./, (c) => c.toUpperCase());
  // What is wrong with a device, as it reads after its name; once: an overlap is told of one of the two only, and without the distances.
  function faults(d, J, once) {
    const x = J.by[d.id], hits = once ? x.first : x.hits, out = [];
    x.points.forEach((s, i) => { if (s.ok === false) out.push("is out of reach" + (d.points.length > 1 ? " at point " + (i + 1) : "") + (once ? "" : ": " + needs(s, J))); });
    if (hits.length) out.push("overlaps " + hits.map((o) => o.name).join(" and "));
    if (x.out) out.push("leaves the work area by " + (x.out < 0.01 ? Math.round(x.out * 1000) + " mm" : m2(x.out) + " m"));
    return out;
  }

  // The work area as the Space text gives it ("a bench of 1.6 x 0.8 m"), to start from.
  function guess(text) {
    const m = /(\d+(?:\.\d+)?)\s*(mm|cm|m)?\s*[x×]\s*(\d+(?:\.\d+)?)\s*(mm|cm|m)\b/i.exec(text || ""), k = { mm: 0.001, cm: 0.01, m: 1 };
    const w = m ? m[1] * k[(m[2] || m[4]).toLowerCase()] : 0, d = m ? m[3] * k[m[4].toLowerCase()] : 0;
    return w >= 0.1 && d >= 0.1 && w <= 100 && d <= 100 ? [mm(w), mm(d), null] : [2, 1, null];
  }

  function mini(L) {
    const W = L.space.size_m[0], D = L.space.size_m[1], t = D / 22;
    return h("svg", { class: "lay-mini", viewBox: [-t, -t, W + 2 * t, D + 2 * t].join(" "), "aria-hidden": "true" },
      h("rect", { class: "floor", x: 0, y: 0, width: W, height: D, "stroke-width": t }),
      L.devices.map((d) => h("polygon", { class: d.robot ? "arm" : "dev", "stroke-width": t,
        points: corners(d).map((p) => p[0] + "," + (D - p[1])).join(" ") })));
  }

  // The request page: one small way in under Space, and the floor plan that takes the place of the text while the person places.
  function request(host, start, check, files) {
    const devices = () => ((S.input && S.input.layout) || {}).devices || [];
    const locked = () => !!S.example || !!S.received || ["idle", "failed"].indexOf(A.stage("concept").status || "idle") < 0;
    const entry = h("button", { type: "button", class: "lay-entry", onclick: () => open() });
    let ed = null, asked = S.query.layout === "1";
    function open() {
      if (ed) return;
      [].forEach.call(host.children, (n) => { n.hidden = true; });
      host.className = "cols v-layout";
      ed = editor({ host: host, start: start, check: check, files: files, locked: locked, leave: close });
      host.append(ed.left, ed.right);
      S.query.layout = "1";
      A.setHash();
      ed.shown();
    }
    async function close(again) {
      const was = ed;
      if (!was) return;
      await was.flush();
      if (ed !== was) return;
      ed = null;
      was.dispose();
      [].forEach.call(host.children, (n) => { n.hidden = false; });
      host.className = "cols v-input";
      delete S.query.layout;
      A.setHash();
      if (again === true) return open();
      files();
      check();
      entry.focus();
    }
    function draw() {
      const n = devices().length, row = host.querySelector('.field[data-key="space"] .files');
      entry.textContent = "";
      entry.append(mini(n ? S.input.layout : SAMPLE), n ? "Equipment layout" : "Place your equipment", n ? h("span", { class: "sub", text: n + " placed" }) : "");
      entry.title = n ? "Equipment you placed on the floor plan" : "Place your equipment and robot arm on the floor plan. SHAPE designs the rest around them.";
      entry.hidden = !n && locked();
      if (row) row.appendChild(entry);
      if (asked && !entry.hidden) open();
      asked = false;
    }
    return { draw: draw, placed: () => (ed ? ed.count() : devices().length) > 0,
      update: () => { if (!ed) draw(); else if (ed.stale()) close(true); else ed.update(); },
      dispose: () => { if (ed) { ed.flush(); ed.dispose(); } } };
  }

  function editor(o) {
    const ro = o.locked(), was = S.input.layout;
    const L = was ? JSON.parse(JSON.stringify(was)) : { space: { size_m: guess(S.input.fields.space) }, devices: [] };
    const robots = {}, past = [], future = [], inputs = [], live = [], failed = {};
    let sel = "area", J = null, drag = null, aim = false, later = null, mark = {}, reading = null, chain = Promise.resolve();
    L.devices.forEach((d) => { d.points = d.points || []; });
    const dev = (id) => L.devices.filter((d) => d.id === id)[0] || null;
    const reachOf = (id) => (robots[id] && robots[id].reach_mm ? robots[id].reach_mm / 1000 : null);
    const snap = () => JSON.stringify(L);
    const body = () => (L.devices.length ? { space: L.space, devices: L.devices.map((d) => Object.assign({}, d, { file: (S.input.files || []).indexOf(d.file) >= 0 ? d.file : null })) } : null);
    let sent = JSON.stringify(body());

    const svg = h("svg", { class: "plan lay" + (ro ? " ro" : ""), tabindex: 0, role: "group",
      "aria-label": "Floor plan of the work area." + (ro ? "" : " The arrow keys move the selected equipment.") });
    const note = h("span", { class: "sub", role: "status" }), list = h("ul", { class: "list" }), about = h("div", { class: "stack", style: "gap:12px" });
    const says = h("div", { class: "stack grow lay-says" }), need = h("span", { class: "sub" }), hint = h("span", { class: "hint" });
    const undoB = h("button", { class: "ghost", type: "button", text: "Undo", disabled: true, title: "Ctrl+Z", onclick: () => undo() });
    const go = h("button", { class: "primary", type: "button", onclick: async () => { await flush(); o.start.click(); } });
    const addB = h("button", { type: "button", text: "Add equipment", onclick: () => add(null) });
    const armB = h("button", { type: "button", text: "Add robot arm", onclick: () => arm(null) });
    const key = (cls, text) => h("span", { class: "chip" }, h("i", { class: "lay-key " + cls }), text);
    const plan = h("div", { class: "body lay-plan" }, svg);
    const left = h("section", { class: "box" },
      h("header", { class: "wrap" }, h("div", { class: "crumbs" }, h("button", { class: "ghost", type: "button", text: "Request", title: "Back to your request", onclick: () => o.leave() }),
        h("span", { class: "sub", text: "›" }), h("span", { text: "Equipment layout" })), h("span", { class: "grow" }), note, ro ? null : undoB),
      plan, h("div", { class: "legend" }, key("point", "in-out point"), key("reach", "arm reach"), h("span", { class: "grow" }), hint),
      h("footer", {}, says, need, go));
    const right = h("div", { class: "stack" },
      h("section", { class: "box", style: "flex:1" }, h("header", {}, h("h2", { text: "Equipment" }), h("span", { class: "grow" }), ro ? null : [addB, armB]), h("div", { class: "body" }, list)),
      h("section", { class: "box", style: "flex:1.25" }, h("div", { class: "body" }, about)));

    function touch(what) {  // before a change: what stood before it can come back (one step for what is typed or nudged in one go)
      const now = Date.now();
      if (!what || what !== mark.what || now - mark.at > 1500) { past.push(snap()); future.length = 0; }
      mark = { what: what, at: now };
    }
    function step(from, to) {
      if (ro || !from.length) return;
      to.push(snap());
      const x = JSON.parse(from.pop());
      L.space = x.space;
      L.devices = x.devices;
      if (!dev(sel)) sel = "area";
      mark = {};
      aim = false;
      changed(true);
    }
    const undo = () => step(past, future), redo = () => step(future, past);
    function save() {
      clearTimeout(later);
      later = null;
      const data = body(), text = JSON.stringify(data), name = S.name;
      if (ro || text === sent) return chain;
      return (chain = chain.then(async () => {
        try {
          const got = await A.api("PUT", "/api/p/" + name + "/layout", data);
          if (S.name === name) S.input = got;
          sent = text;
          note.textContent = later || JSON.stringify(body()) !== text ? "" : "Saved";
        } catch (e) { note.textContent = "Not saved"; A.notify(e.message); }
      }));
    }
    const flush = () => (later ? save() : chain);
    function changed(all) {
      refresh(all);
      note.textContent = "";
      clearTimeout(later);
      later = setTimeout(save, 400);
    }
    function refresh(all) {
      J = judge(L, reachOf);
      drawPlan();
      drawList();
      if (all) drawAbout();
      inputs.forEach((x) => { if (document.activeElement !== x[0]) x[0].value = x[2](x[1]()); });
      live.forEach((f) => f());
      drawFoot();
      undoB.disabled = !past.length;
      armB.disabled = !!J.arm;
      armB.title = J.arm ? "One robot arm on the layout" : "";
      o.check();
      update();
    }
    function update() {
      go.textContent = o.start.textContent;
      go.disabled = o.start.disabled;
      go.title = A.waitNote();
      need.textContent = !ro && o.start.disabled && !A.busy() && o.host.querySelector(".field.need") ? "Your request is incomplete." : "";
    }
    function select(id, row) {
      if (sel === id && !aim) return;
      sel = id;
      aim = false;
      refresh(true);
      const li = list.querySelector('[data-row="' + id + '"]');
      if (li) li.scrollIntoView({ block: "nearest" });
      if (li && row) li.focus();
    }

    function free(s) {  // the place nearest the middle where nothing stands yet
      const W = L.space.size_m[0], D = L.space.size_m[1], t = { size_m: s, place: { x: 0, y: 0, yaw_deg: 0 } };
      let best = null;
      for (let x = s[0] / 2; x <= W - s[0] / 2 + 1e-9; x += 0.05) for (let y = s[1] / 2; y <= D - s[1] / 2 + 1e-9; y += 0.05) {
        const far = Math.hypot(x - W / 2, y - D / 2);
        t.place.x = x;
        t.place.y = y;
        if ((!best || far < best[0]) && !L.devices.some((d) => overlap(t, d))) best = [far, x, y];
      }
      return best ? { x: mm(best[1]), y: mm(best[2]) } : { x: mm(W / 2), y: mm(D / 2) };
    }
    function add(robot, at) {
      let n = 1;
      const idOf = (k) => "D" + String(k).padStart(2, "0");
      while (dev(idOf(n))) n += 1;
      if (n > 99) return null;
      touch();
      const side = robot ? BASE : Math.min(0.3, L.space.size_m[0], L.space.size_m[1]), s = [side, side, robot ? BASE : 0.3];
      const d = { id: idOf(n), name: robot ? title(robot) : "Device " + n, size_m: s, place: Object.assign(at || free(s), { yaw_deg: 0 }), points: [], file: null, robot: robot ? robot.id : null };
      L.devices.push(d);
      sel = d.id;
      aim = false;
      changed(true);
      const box = about.querySelector(".lay-name");
      if (box && !robot) { box.focus(); box.select(); }
      return d;
    }
    function remove(d) {
      touch();
      L.devices.splice(L.devices.indexOf(d), 1);
      sel = "area";
      aim = false;
      changed(true);
      svg.focus({ preventScroll: true });
    }
    async function arm(d) {
      const r = await U.robots.pickArm(d ? d.robot : null), now = d && dev(d.id);
      if (!r || (d && !now)) return;
      robots[r.id] = r;
      if (!d) return add(r);
      touch();
      if (robots[now.robot] && now.name === title(robots[now.robot])) now.name = title(r);
      now.robot = r.id;
      changed(true);
    }
    async function fromStep(id, file) {
      reading = id;
      delete failed[id];
      refresh(true);
      let size = null;
      try {
        S.input = await A.api("POST", "/api/p/" + S.name + "/file?name=" + encodeURIComponent(file.name), file);
        o.files();
        size = (await A.api("POST", "/api/p/" + S.name + "/size?name=" + encodeURIComponent(file.name))).size_m;
      } catch (e) { failed[id] = "Could not read the size: " + e.message; }
      const d = dev(id);
      reading = null;
      if (!d || !size) return refresh(true);
      touch();
      d.size_m = size.map(mm);
      d.file = file.name;
      d.points.forEach((p) => { p.x = clamp(p.x, -d.size_m[0] / 2, d.size_m[0] / 2); p.y = clamp(p.y, -d.size_m[1] / 2, d.size_m[1] / 2); });
      if (/^Device \d+$/.test(d.name)) d.name = file.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").trim() || d.name;
      changed(true);
    }
    function point(d, p) {
      touch();
      d.points.push(p);
      aim = false;
      changed(true);
    }

    // A number of the layout: what is typed goes into the layout as soon as it can stand there.
    function num(label, tip, get, set, opt) {
      opt = opt || {};
      const fmt = opt.fmt || metres, lo = () => (opt.lo ? opt.lo() : opt.min), hi = () => (opt.hi ? opt.hi() : opt.max);
      const box = h("input", { type: "number", step: opt.step || 0.01, min: lo(), max: hi(), value: fmt(get()), disabled: ro, "aria-label": tip, placeholder: opt.empty ? "any" : null });
      box.addEventListener("input", () => {
        const v = box.value.trim() === "" ? null : parseFloat(box.value);
        const ok = v === null ? !!opt.empty : isFinite(v) && (lo() == null || v >= lo() - 1e-9) && (hi() == null || v <= hi() + 1e-9);
        box.setAttribute("aria-invalid", ok ? "false" : "true");
        if (!ok) return;
        touch(tip + sel);
        set(v === null ? null : mm(v));
        changed();
      });
      box.addEventListener("blur", () => { box.value = fmt(get()); box.removeAttribute("aria-invalid"); });
      inputs.push([box, get, fmt]);
      return h("label", { class: "lay-num", title: tip }, h("span", { class: "sub", text: label }), box);
    }
    function stepRow(d) {
      if (reading === d.id) return h("span", { class: "row sub" }, h("span", { class: "spin" }), "Reading the size…");
      const file = h("input", { type: "file", accept: ".step,.stp", hidden: true, onchange: () => { if (file.files[0]) fromStep(d.id, file.files[0]); } });
      return [d.file ? A.chip(d.file, "file", { title: d.file + ": its size was read from this file" }) : null,
        ro ? null : h("button", { type: "button", text: d.file ? "Choose another file" : "Read the size from a STEP file", onclick: () => file.click() }), file,
        d.file && !ro ? h("button", { class: "ghost", type: "button", text: "×", "aria-label": "Take " + d.file + " off " + d.name, title: "Remove file",
          onclick: () => { touch(); d.file = null; changed(true); } }) : null,
        failed[d.id] ? h("small", { class: "err", role: "alert", style: "flex-basis:100%", text: failed[d.id] }) : null];
    }
    function drawAbout() {
      const d = dev(sel), S3 = L.space.size_m;
      inputs.length = 0;
      live.length = 0;
      about.textContent = "";
      if (!d) {
        about.append(h("div", { class: "row" }, h("b", { class: "grow", text: "Work area" }),
          ro || !L.devices.length ? null : h("button", { class: "ghost", type: "button", text: "Clear layout", onclick: () => A.confirmThen("Clear the layout? SHAPE will design the concept using only your written request.", "Remove", () => {
            touch(); L.devices = []; aim = false; changed(true); }) })),
          h("div", { class: "lay-form" }, h("b", { text: "Size" }),
            num("W (m)", "Work area width (meters)", () => S3[0], (v) => { L.space.size_m[0] = v; }, { min: 0.1, max: 100 }),
            num("D (m)", "Work area depth (meters)", () => S3[1], (v) => { L.space.size_m[1] = v; }, { min: 0.1, max: 100 }),
            num("H (m)", "Clearance above the work area (meters). Leave blank if there is no height limit.", () => S3[2], (v) => { L.space.size_m[2] = v; }, { min: 0.1, max: 100, empty: true })),
          ro ? "" : h("p", { class: "sub", text: "x and y are measured from the lower left corner." }));
        return;
      }
      const name = h("input", { type: "text", class: "lay-name", value: d.name, disabled: ro, maxlength: 80, "aria-label": "Name of " + d.id });
      name.addEventListener("input", () => {
        const text = name.value.replace(/\s+/g, " ").trim();
        name.setAttribute("aria-invalid", text ? "false" : "true");
        if (!text) return;
        touch("name" + d.id);
        d.name = text;
        changed();
      });
      name.addEventListener("blur", () => { if (!name.value.trim()) { name.value = d.name; name.removeAttribute("aria-invalid"); } });
      const fit = (k) => { d.points.forEach((p) => { p[k ? "y" : "x"] = clamp(p[k ? "y" : "x"], -d.size_m[k] / 2, d.size_m[k] / 2); }); };
      const r = robots[d.robot], W = S3[0], D = S3[1], also = h("div", { class: "lay-says" });
      live.push(() => {
        also.textContent = "";
        also.append.apply(also, faults(d, J).filter((t) => !/^is /.test(t)).map((t) => h("div", { class: "row" }, A.dot("fail"), h("span", { class: "bad", text: cap(t) }))));
      });
      about.append(h("div", { class: "row" }, A.chip(d.id, "id"), name, ro ? null : h("button", { class: "ghost", type: "button", text: "Remove", title: "Delete", onclick: () => remove(d) })),
        h("div", { class: "lay-form" },
          d.robot ? [h("b", { text: "Arm" }), h("div", { class: "wide row" }, h("span", { class: "grow", text: r ? [r.reach_mm ? "reach " + m2(r.reach_mm / 1000) + " m" : "reach not known", r.payload_kg != null ? "payload " + r.payload_kg + " kg" : ""].filter(Boolean).join(", ") : d.robot }),
            ro ? null : h("button", { type: "button", text: "Other robot arm", onclick: () => arm(d) }))]
            : [h("b", { text: "Size" }),
              num("W (m)", "Width (meters)", () => d.size_m[0], (v) => { d.size_m[0] = v; fit(0); }, { min: 0.001, max: 100 }),
              num("D (m)", "Depth (meters)", () => d.size_m[1], (v) => { d.size_m[1] = v; fit(1); }, { min: 0.001, max: 100 }),
              num("H (m)", "Height (meters)", () => d.size_m[2], (v) => { d.size_m[2] = v; }, { min: 0.001, max: 100 }),
              h("span"), h("div", { class: "wide row wrap" }, stepRow(d))],
          h("b", { text: "Place" }),
          num("x (m)", (d.robot ? "Base" : "Center") + " from the left edge of the work area, in metres", () => d.place.x, (v) => { d.place.x = v; }, { min: 0, max: W }),
          num("y (m)", (d.robot ? "Base" : "Center") + " from the lower edge of the work area, in metres", () => d.place.y, (v) => { d.place.y = v; }, { min: 0, max: D }),
          num("turn (°)", "Counterclockwise rotation (degrees)", () => d.place.yaw_deg, (v) => { d.place.yaw_deg = ((v % 360) + 360) % 360; }, { step: 15, min: -360, max: 360, fmt: degrees })),
        d.robot ? "" : h("div", { class: "lay-points" },
          h("div", { class: "row" }, h("b", { text: "In and out" }), h("span", { class: "grow sub", text: aim ? "Click it on the floor plan." : d.points.length ? "" : "Where items go in and out of the device." }),
            ro ? null : aim ? [h("button", { type: "button", text: "At the center", onclick: () => point(d, { x: 0, y: 0 }) }), h("button", { class: "ghost", type: "button", text: "Cancel", onclick: () => { aim = false; refresh(true); } })]
              : h("button", { type: "button", text: "Add a point", onclick: () => { aim = true; refresh(true); } })),
          d.points.map((p, i) => {
            const mark = A.dot(""), say = h("span", { class: "say" });
            live.push(() => {
              const s = J.by[d.id].points[i];
              mark.className = "dot " + (s.ok ? "pass" : s.ok === false ? "fail" : "");
              say.className = "say" + (s.ok === false ? " bad" : "");
              say.textContent = reachSay(s, J);
            });
            return h("div", { class: "lay-point" }, h("span", { class: "n" }, mark, String(i + 1)),
              num("x (m)", "Point " + (i + 1) + ": from its middle along its width, in metres", () => d.points[i].x, (v) => { d.points[i].x = v; }, { lo: () => -d.size_m[0] / 2, hi: () => d.size_m[0] / 2 }),
              num("y (m)", "Point " + (i + 1) + ": from its middle along its depth, in metres", () => d.points[i].y, (v) => { d.points[i].y = v; }, { lo: () => -d.size_m[1] / 2, hi: () => d.size_m[1] / 2 }),
              ro ? h("span") : h("button", { class: "ghost", type: "button", text: "×", "aria-label": "Remove point " + (i + 1), onclick: () => { touch(); d.points.splice(i, 1); changed(true); } }),
              h("span"), say);
          })), also);
    }
    function drawList() {
      const s = L.space.size_m;
      const row = (id, head, notes) => h("li", { class: "pick" + (sel === id ? " on" : ""), "data-row": id, "aria-current": sel === id ? "true" : null, tabindex: 0, onclick: () => select(id, true),
        onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); select(id, true); } } },
        h("div", { class: "head" }, head), notes);
      list.textContent = "";
      list.appendChild(row("area", [h("span", { class: "title", text: "Work area" }), h("span", { class: "grow" }),
        h("span", { class: "sub num size", text: sizeText(s.slice(0, 2)) + (s[2] ? ", " + m2(s[2]) + " m high" : "") })]));
      L.devices.forEach((d) => {
        const bad = faults(d, J), reach = reachOf(d.robot);
        list.appendChild(row(d.id, [A.chip(d.id, "id"), h("span", { class: "title", text: d.name }), h("span", { class: "grow" }), bad.length ? A.dot("fail") : null,
          h("span", { class: "sub num size", text: d.robot ? "robot arm" + (reach ? ", reach " + m2(reach) + " m" : "") : sizeText(d.size_m) })],
          bad.map((t) => h("div", { class: "note" }, h("span", { class: "bad", text: cap(t) })))));
      });
    }
    function drawFoot() {
      const rows = [], st = A.stage("concept").status, points = L.devices.reduce((n, d) => n + J.by[d.id].points.length, 0);  // one line, so that the plan keeps its size while a device is dragged
      L.devices.forEach((d) => faults(d, J, true).forEach((t) => rows.push([d, " " + t])));
      says.textContent = "";
      hint.textContent = ro ? "" : aim ? "Click where items go in and out of the equipment. Press Esc to cancel." : "Use the arrow keys to move 10 mm. Hold Shift to move 100 mm. Hold Alt while dragging to turn off snapping.";
      if (ro) return says.appendChild(h("span", { class: "sub", text: st === "running" ? "SHAPE is designing the concept using this layout." : S.example || S.received ? "" : "SHAPE used this layout to design the concept." }));
      if (rows.length) says.appendChild(h("button", { type: "button", class: "row lay-fault", onclick: () => select(rows[0][0].id) }, A.dot("fail"),
        h("span", { class: "one" }, h("b", { text: rows[0][0].name }), rows[0][1] + (rows.length > 1 ? ", and " + (rows.length - 1) + " more in the list" : ""))));
      else if (!L.devices.length) says.appendChild(h("span", { class: "sub", text: "The layout is empty: SHAPE uses only your written request to design the concept." }));
      else if (!J.arm) says.appendChild(h("span", { class: "sub", text: "No robot arm on the layout: SHAPE chooses a robot arm and places it." }));
      else if (!points) says.appendChild(h("span", { class: "sub", text: "Add in and out points to see which ones the robot arm can reach." }));
      else if (!rows.length) says.appendChild(h("div", { class: "row" }, A.dot("pass"), h("span", { text: J.reach == null ? "Nothing overlaps." : "All points are within reach and nothing overlaps." })));
    }

    function drawPlan() {
      const W = L.space.size_m[0], D = L.space.size_m[1], Y = (y) => D - y, all = [[0, 0], [W, D]].concat(L.devices.map((d) => [d.place.x, d.place.y]));  // a middle stays in the work area, so the view stands still while a device is dragged
      const lo = (k) => Math.min.apply(null, all.map((p) => p[k])), hi = (k) => Math.max.apply(null, all.map((p) => p[k]));
      const pad = 0.08 * Math.max(hi(0) - lo(0), hi(1) - lo(1));
      const view = [lo(0) - pad, Y(hi(1)) - pad, hi(0) - lo(0) + 2 * pad, hi(1) - lo(1) + 2 * pad], box = svg.getBoundingClientRect();
      const scale = Math.min(box.width / view[2], box.height / view[3]), u = scale > 0 ? 3.9 / scale : view[2] / 200;  // u: 3.9 px of the screen, so type and lines keep their size
      const grid = [0.1, 0.5, 1, 5].filter((g) => g * scale >= 22)[0] || 10, pts = (poly) => poly.map((p) => p[0] + "," + Y(p[1])).join(" ");
      let lines = "";
      for (let x = grid; x < W - 1e-9; x += grid) lines += "M" + mm(x) + ",0V" + D;
      for (let y = grid; y < D - 1e-9; y += grid) lines += "M0," + mm(Y(y)) + "H" + W;
      const kids = [h("defs", {}, h("pattern", { id: "lay-hatch", width: 1.5 * u, height: 1.5 * u, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" },
        h("line", { x1: 0, y1: 0, x2: 0, y2: 1.5 * u, stroke: "#E0202A", "stroke-width": 0.5 * u }))),
        h("rect", { class: "floor", x: 0, y: 0, width: W, height: D }), h("path", { class: "grid", d: lines }),
        h("text", { class: "at dim", x: W / 2, y: D + 4.2 * u, text: m2(W) + " m × " + m2(D) + " m" + (L.space.size_m[2] ? " × " + m2(L.space.size_m[2]) + " m high" : "") + ", grid " + grid + " m" })];
      const a = 1.7 * u, n = 6 * u, tip = 0.9 * u;  // where x and y start, and which way they run
      kids.push(h("path", { class: "axis", d: "M0," + (D + a) + "H" + n + "m" + -tip + "," + -tip / 2 + "l" + tip + "," + tip / 2 + "l" + -tip + "," + tip / 2 + "M" + -a + "," + D + "V" + (D - n) + "m" + -tip / 2 + "," + tip + "l" + tip / 2 + "," + -tip + "l" + tip / 2 + "," + tip }),
        h("text", { class: "at dim", x: n + 1.6 * u, y: D + a + u, text: "x" }), h("text", { class: "at dim", x: -a, y: D - n - 1.1 * u, text: "y" }));
      if (J.arm && J.reach) kids.push(h("circle", { class: "reach", cx: J.arm.place.x, cy: Y(J.arm.place.y), r: J.reach }));
      L.devices.forEach((d) => {
        const cx = d.place.x, cy = Y(d.place.y), w = d.size_m[0], k = d.size_m[1];
        kids.push(h("g", { class: "mod" + (d.robot ? " arm" : "") + (sel === d.id ? " on" : ""), "data-id": d.id, transform: "rotate(" + -(d.place.yaw_deg || 0) + " " + cx + " " + cy + ")" },
          h("rect", { x: cx - w / 2, y: cy - k / 2, width: w, height: k, rx: Math.min(0.8 * u, w / 4, k / 4) }),
          d.robot ? [h("circle", { cx: cx, cy: cy, r: Math.min(w, k) * 0.34 }), h("circle", { class: "hub", cx: cx, cy: cy, r: Math.min(0.6 * u, w / 8) })] : null));
      });
      J.clashes.forEach((part) => kids.push(h("polygon", { class: "clash", points: pts(part) })));
      const B = 1e3, beyond = [[[-B, -B], [0, -B], [0, B], [-B, B]], [[W, -B], [B, -B], [B, B], [W, B]], [[-B, -B], [B, -B], [B, 0], [-B, 0]], [[-B, D], [B, D], [B, B], [-B, B]]];
      L.devices.forEach((d) => { if (J.by[d.id].out) beyond.forEach((side) => { const part = common(corners(d), side); if (part.length > 2) kids.push(h("polygon", { class: "clash", points: pts(part) })); }); });
      L.devices.forEach((d) => {
        const c = corners(d), hx = (Math.max.apply(null, c.map((p) => p[0])) - Math.min.apply(null, c.map((p) => p[0]))) / 2, hy = (Math.max.apply(null, c.map((p) => p[1])) - Math.min.apply(null, c.map((p) => p[1]))) / 2;
        const room = Math.floor(2 * hx / (1.75 * u)), straight = (d.place.yaw_deg || 0) % 90 === 0 && hy > 3.4 * u, cy = Y(d.place.y);
        const text = d.robot || d.name.length <= room ? d.name : room > 3 ? d.name.slice(0, room - 1).trimEnd() + "…" : d.id;
        let y = d.robot ? cy + hy + 2.6 * u : straight ? cy - hy + 2.5 * u : cy;
        if (J.by[d.id].points.some((s) => Math.abs(Y(s.at[1]) - y) < 2.9 * u && Math.abs(s.at[0] - d.place.x) < text.length * 0.9 * u + 1.5 * u)) y += 3.6 * u;  // beside its point, not on it
        kids.push(h("text", { class: "name", x: d.place.x, y: y, text: text }));
        if (drag && drag.d === d && drag.i == null && drag.moved) kids.push(h("text", { class: "at", x: d.place.x, y: cy - hy - 1.8 * u, text: "x " + metres(d.place.x) + "  y " + metres(d.place.y) }));
      });
      L.devices.forEach((d) => J.by[d.id].points.forEach((s, i) => {
        const x = s.at[0], y = Y(s.at[1]), bad = s.ok === false, t = 0.75 * u;
        if (J.arm) kids.push(h("line", { class: "ray" + (bad ? " bad" : s.ok == null ? " none" : ""), x1: J.arm.place.x, y1: Y(J.arm.place.y), x2: x, y2: y }),
          h("text", { class: "dist" + (bad ? " bad" : ""), x: J.arm.place.x + (x - J.arm.place.x) * 0.56, y: Y(J.arm.place.y) + (y - Y(J.arm.place.y)) * 0.56, text: beside(s.need, J.reach) }));
        kids.push(h("g", { class: "pt " + (bad ? "bad" : s.ok ? "ok" : "idle") + (sel === d.id && !ro ? " mine" : ""), "data-id": d.id, "data-pt": i },
          h("circle", { class: "hit", cx: x, cy: y, r: 3 * u }), h("circle", { class: "mark", cx: x, cy: y, r: 1.3 * u }),
          bad ? h("path", { d: "M" + (x - t) + "," + (y - t) + "L" + (x + t) + "," + (y + t) + "M" + (x - t) + "," + (y + t) + "L" + (x + t) + "," + (y - t) }) : null,
          h("title", { text: d.name + ", point " + (i + 1) + ". " + reachSay(s, J) })));
      }));
      if (!L.devices.length && !ro) kids.push(h("text", { class: "empty", x: W / 2, y: D / 2, text: "Add your equipment, then drag it into place" }));
      svg.setAttribute("viewBox", view.join(" "));
      svg.style.setProperty("--u", u);
      svg.classList.toggle("aim", aim);
      svg.classList.toggle("held", !!drag);
      svg.replaceChildren(h("g", {}, kids));
    }

    const spot = (e) => { const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse()); return [p.x, L.space.size_m[1] - p.y]; };
    svg.addEventListener("pointerdown", (e) => {
      if (e.button) return;
      const g = e.target.closest("[data-id]"), d = g && dev(g.dataset.id), at = spot(e), now = dev(sel);
      svg.focus({ preventScroll: true });
      e.preventDefault();
      if (aim && now) {
        const p = onDevice(now, at[0], at[1]), grid = (v) => (e.altKey ? mm(v) : mm(Math.round(v / SNAP) * SNAP));
        if (Math.abs(p.x) <= now.size_m[0] / 2 && Math.abs(p.y) <= now.size_m[1] / 2) point(now, { x: grid(p.x), y: grid(p.y) });
        return;
      }
      if (!d) return select("area");
      const pt = g.dataset.pt != null && sel === d.id ? Number(g.dataset.pt) : null;
      select(d.id);
      if (ro) return;
      drag = { d: d, i: pt, dx: at[0] - d.place.x, dy: at[1] - d.place.y, from: [e.clientX, e.clientY], before: snap() };
      svg.classList.add("held");
      svg.setPointerCapture(e.pointerId);
    });
    svg.addEventListener("pointermove", (e) => {
      if (!drag || (!drag.moved && Math.hypot(e.clientX - drag.from[0], e.clientY - drag.from[1]) < 3)) return;
      const at = spot(e), d = drag.d, grid = (v) => (e.altKey ? mm(v) : mm(Math.round(v / SNAP) * SNAP));
      if (drag.i != null) {
        const p = onDevice(d, at[0], at[1]);
        d.points[drag.i] = { x: clamp(grid(p.x), -d.size_m[0] / 2, d.size_m[0] / 2), y: clamp(grid(p.y), -d.size_m[1] / 2, d.size_m[1] / 2) };
      } else {
        d.place.x = clamp(grid(at[0] - drag.dx), 0, L.space.size_m[0]);
        d.place.y = clamp(grid(at[1] - drag.dy), 0, L.space.size_m[1]);
      }
      drag.moved = true;
      refresh(false);
    });
    const drop = () => {
      const was = drag;
      if (!was) return;
      drag = null;
      if (!was.moved) return svg.classList.remove("held");
      past.push(was.before);
      future.length = 0;
      mark = {};
      changed(false);
    };
    svg.addEventListener("pointerup", drop);
    svg.addEventListener("pointercancel", drop);
    plan.addEventListener("dragover", (e) => { if (!ro) e.preventDefault(); });
    plan.addEventListener("drop", (e) => {
      const file = [].filter.call(e.dataTransfer.files, (f) => /\.(step|stp)$/i.test(f.name))[0];
      if (ro) return;
      e.preventDefault();
      if (!file) return A.notify("Drop a STEP file here to add equipment.");
      const at = spot(e), d = add(null, { x: mm(clamp(at[0], 0, L.space.size_m[0])), y: mm(clamp(at[1], 0, L.space.size_m[1])) });
      if (d) fromStep(d.id, file);
    });
    function keys(e) {
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName), d = dev(sel), k = String(e.key || "").toLowerCase();
      if (ro || document.getElementById("dialog").open) return;
      if ((e.ctrlKey || e.metaKey) && !typing && (k === "z" || k === "y")) { e.preventDefault(); return k === "y" || e.shiftKey ? redo() : undo(); }
      if (e.key === "Escape" && aim) { aim = false; return refresh(true); }
      if (e.target !== svg) return;
      const by = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[e.key], far = e.shiftKey ? 0.1 : SNAP;
      if (e.key === "Escape") return select("area");
      if (!d) return;
      if (by) {
        e.preventDefault();
        touch("nudge" + d.id);
        d.place.x = mm(clamp(d.place.x + by[0] * far, 0, L.space.size_m[0]));
        d.place.y = mm(clamp(d.place.y + by[1] * far, 0, L.space.size_m[1]));
        changed();
      } else if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); remove(d); }
    }
    document.addEventListener("keydown", keys);
    const sized = new ResizeObserver(() => { if (!drag) drawPlan(); });
    sized.observe(svg);
    U.robots.all().then((data) => { data.robots.forEach((r) => { robots[r.id] = r; }); refresh(!!(dev(sel) || {}).robot); }).catch((e) => A.notify(e.message));  // not the box a name is being typed in
    refresh(true);
    return { left: left, right: right, flush: flush, update: update, count: () => L.devices.length, stale: () => o.locked() !== ro, shown: () => drawPlan(),
      dispose: () => { clearTimeout(later); document.removeEventListener("keydown", keys); sized.disconnect(); left.remove(); right.remove(); } };
  }

  // ---- the concept page of a design that kept the placed layout ----
  const ROWS = { placed: ["Your equipment is in place", "Your equipment was moved", "Positions not checked"],
    reach: ["Everything is within reach", "Some points are out of reach", "Reach not checked"],
    overlap: ["Nothing overlaps", "Equipment overlaps", "Overlaps not checked"],
    paths: ["Arm paths are clear", "An arm path is blocked", "Arm paths not checked"] };
  const word = (r) => ROWS[r.key][["pass", "fail"].indexOf(r.status) < 0 ? 2 : r.status === "fail" ? 1 : 0];
  const rowsOf = (D) => Object.keys(ROWS).map((k) => (((D || {}).layout || {}).rows || []).filter((r) => r.key === k)[0]).filter(Boolean);
  const said = {};  // the reason the person left open, by project, as long as the rows say the same
  const glyph = () => [h("path", { d: "M2.7 6V3.8a2.3 2.3 0 0 1 4.6 0V6", fill: "none", stroke: "#101418", "stroke-width": 1.5 }), h("rect", { x: 1, y: 5.6, width: 8, height: 6, rx: 1.2, fill: "#101418", stroke: "none" })];

  function locks(svg, D, centre, half, u) {
    D.modules.forEach((m) => {
      const c = centre[m.id], k = half[m.id];
      if (m.device && c) svg.appendChild(h("g", { class: "lock", transform: "translate(" + (c[0] + k[0] - 3.7 * u) + " " + (c[1] - k[1] + 1.1 * u) + ") scale(" + 0.26 * u + ")" },
        h("title", { text: "Placed by you: SHAPE keeps it in place" }), glyph()));
    });
  }
  function legend() {
    return [h("span", { class: "chip" }, h("svg", { class: "lay-key placed", viewBox: "-2 0 14 12", "aria-hidden": "true" }, glyph()), "placed by you, fixed"),
      h("span", { class: "chip" }, h("i", { class: "lay-key made" }), "designed by SHAPE")];
  }
  function check(D, waiting, tried) {
    const rows = rowsOf(D), sig = S.name + "|" + rows.map((r) => r.key + r.status).join(",");
    if (!rows.length) return null;
    const why = h("div", { class: "why", role: "status" });
    const heads = rows.map((r) => (r.reason ? h("button", { type: "button", class: r.status, title: "Why", onclick: () => show(said[sig] === r.key ? "" : r.key) }, A.dot(r.status), word(r))
      : h("span", { class: r.status }, A.dot(r.status), word(r))));
    function show(key) {
      const r = rows.filter((x) => x.key === key && x.reason)[0], parts = r ? r.reason.replace(/the person placed/g, "you placed").replace("they put it", "you put it").split("; ") : [];
      said[sig] = r ? key : "";
      heads.forEach((b, i) => { if (rows[i].reason) b.setAttribute("aria-expanded", rows[i] === r ? "true" : "false"); });
      why.hidden = !r;
      why.className = "why" + (r && r.status === "fail" ? " fail" : "");
      why.textContent = "";
      if (r) why.append(h("b", { text: word(r) }), parts.length > 1 ? h("ul", {}, parts.map((t) => h("li", { text: t }))) : ": " + parts[0]);
    }
    show(said[sig] || "");
    return h("div", { class: "lay-check", "data-waiting": waiting ? "1" : null }, h("div", { class: "row wrap" }, h("h2", { text: "Layout check" }), h("span", { class: "grow" }),
      tried ? h("span", { class: "sub", text: "Preview of this move" }) : waiting ? h("span", { class: "sub", text: "SHAPE creates the CAD model only after you confirm the layout." }) : null),
      why, h("div", { class: "rows" }, heads));  // the reason above the rows: the footer grows upward, and the row that was clicked stays under the pointer
  }
  // While a move is tried the plan alone is drawn again: the rows follow it.
  function recheck(left, D, tried) {
    const was = left.querySelector(".lay-check"), now = was && check(D, was.dataset.waiting === "1", tried);
    if (now) was.replaceWith(now);
  }
  // What stands where the concept is accepted: the layout is confirmed there, and a failed row is sent back to be fixed first.
  function actions(D) {
    const bad = rowsOf(D).filter((r) => r.status === "fail"), busy = A.busy();
    const out = [bad.length ? h("button", { class: "primary", type: "button", text: "Fix and check again", disabled: busy, title: A.waitNote() || "SHAPE revises its design and checks the layout again",
      onclick: () => A.run("concept", null, ["--reply", "Fix the layout to pass these checks, then run them again. Keep my equipment in place.\n"
        + bad.map((r) => "- " + (r.reason || ROWS[r.key][1])).join("\n")]) }) : null,
      h("button", { class: bad.length ? "" : "primary", type: "button", text: "Confirm layout", disabled: busy, title: A.waitNote() || (bad.length ? "Accept the current layout even if some checks failed" : "SHAPE creates the CAD model from this layout"),
        onclick: () => { A.draft("concept", null, ""); A.run("concept", null, ["--proceed"]); } })];
    out.say = bad.length ? "Some checks failed: ask SHAPE to fix the layout or confirm it as is." : "Review the layout: request changes or confirm it.";
    return out;
  }

  U.layout = { request: request, locks: locks, legend: legend, check: check, recheck: recheck, actions: actions };
})();
