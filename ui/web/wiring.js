(function () {
  "use strict";
  // The lines between the modules and what keeps people safe, as rows the person goes through after the layout: what needs them first,
  // what is in the CAD folded last. A row shows where it is (on the plan, in 3D), takes a tick and fills the change box.
  const U = window.SHAPE_UI, A = U.app, h = A.h, S = A.S;
  const STATUS = { fix: ["To fix", "fail"], open: ["Not settled", "unknown"], you: ["You check", "needs_check"], plan: ["On the plan only", "stated"], ok: ["In the CAD", "pass"] };
  const ORDER = ["fix", "open", "you", "plan", "ok"], NEEDS = ["fix", "open", "you"];
  const SAFE = { stop: "Emergency stop", guard: "Guard", interlock: "Interlock", electrical: "Electrical protection" };
  const LINE = { pass: "ok", fail: "fix", unknown: "open", plan: "plan" }, NOTE = { designed: "ok", person: "you", unanswered: "open", note: "plan" };
  const FACT = { pass: "pass", fail: "fail", plan: "stated" };
  const STATE = "State the safeguards of this design: how a person stops every motion, what keeps people away from what moves, what stops a machine when its door or cover is opened, and how the mains and a fault current are protected. Say for each one whether a part or a line of the design does it, whether I have to provide it, or whether it is not settled.";
  const dot = (status) => { const d = A.dot(status); d.removeAttribute("title"); return d; };  // the words stand beside it
  const uniq = (a) => a.filter((x, i) => x && a.indexOf(x) === i);

  function safeguard(g) {
    if (!g.text) return "open";  // the design says nothing about it
    if (g.state === "missing") return "fix";
    if (g.state === "person" || g.state === "none") return "you";
    if (g.state !== "designed" || !g.facts.length || g.facts.some((f) => f.status === "unknown")) return "open";
    return g.facts.every((f) => f.drawn === true || f.status === "pass") ? "ok" : "plan";
  }
  function rowsOf(d) {
    const ends = {};
    d.lines.forEach((w) => { ends[w.id] = [w.from.module, w.to.module]; });
    return d.safeguards.map((g) => {
      const wires = g.facts.map((f) => f.connection).filter(Boolean);
      return { id: g.id, sort: "safeguard", status: safeguard(g), raw: g, looked: g.looked, parts: g.parts, wires: wires,
        modules: uniq(g.modules.concat(g.facts.map((f) => f.module), [].concat.apply([], wires.map((w) => ends[w] || [])))) };
    }).concat(d.lines.map((w) => ({ id: w.id, sort: "line", status: LINE[w.status] || "open", raw: w, looked: w.looked, parts: w.parts, wires: [w.id], modules: uniq(ends[w.id]) })),
      d.notes.map((n) => ({ id: n.id, sort: "note", status: NOTE[n.state] || "open", raw: n, looked: n.looked, parts: n.parts, wires: [], modules: [n.module] })));
  }
  // What is wrong with a row that is to fix or not settled: under the row, and in the request for a fix.
  function gaps(r) {
    const x = r.raw;
    if (r.sort === "line") return [x.reason];
    if (r.sort === "note" || !x.text) return [];
    if (x.state === "designed" && !x.facts.length) return ["Called designed, but nothing in the design does it."];
    return x.facts.filter((f) => f.drawn === false || f.status === "fail" || f.status === "unknown")
      .map((f) => (f.connection ? f.connection + ": " + f.reason : (f.name || f.component) + " (" + f.module + " " + f.component + ") is not in the CAD."));
  }
  function sentence(r) {
    const x = r.raw, name = SAFE[x.kind] || x.kind;
    return U.words.ko(r.sort === "line" ? "Line " + x.id + " (" + x.kind + ", " + x.from.module + " to " + x.to.module + ") is not right yet: " + x.reason + ". Please fix it."
      : r.sort === "note" ? "The CAD does not answer the safety note " + x.id + ": " + x.text + " Please answer it."
        : !x.text ? "The design does not state the safeguard \"" + name + "\". Please state it."
          : r.status === "fix" ? "The safeguard \"" + name + "\" is not right yet: " + [x.text].concat(gaps(r)).join(" ") + " Please fix it."
            : "The safeguard \"" + name + "\" is not settled: " + [x.text].concat(gaps(r)).join(" ") + " Please settle it in the design.");
  }

  // The rows of the open project, read once for a state of it and shared by the views.
  let have = { name: null, stamp: null, data: null, rows: [] }, asking = null;
  function take(name, stamp, d) {
    if (S.name === name) have = { name: name, stamp: stamp, data: d, rows: d && d.lines ? rowsOf(d) : [] };
    return have;
  }
  function load(again) {
    const name = S.name, stamp = S.stamp;
    if (!again && have.name === name && have.stamp === stamp) return Promise.resolve(have);
    if (!again && asking && asking.name === name && asking.stamp === stamp) return asking.then;
    asking = { name: name, stamp: stamp, then: A.api("GET", "/api/p/" + encodeURIComponent(name) + "/wiring").then((d) => take(name, stamp, d)) };
    return asking.then;
  }
  // The person meets the rows once the concept is accepted (with a layout: once it is confirmed), not before.
  const shown = () => have.name === S.name && have.rows.length > 0 && A.stage("concept").status === "done";
  const needs = () => NEEDS.map((k) => have.rows.filter((r) => r.status === k && (k === "fix" || !r.looked)).length);
  const in3d = () => { const st = A.stage("system"); return st.scene && st.workflow ? "system" : ((have.data || {}).drawn || []).length ? "cad" : null; };
  const to = (view, id) => { S.query = id ? { tab: "wiring", row: id } : { tab: "wiring" }; A.go(view, null, true); };

  // Where a fix is asked for: the CAD that has to be done again for it, else the concept; null while neither takes a change.
  function place(r) {
    const m = r && r.raw.redo.filter((x) => A.canChange("cad", x))[0];
    return m ? { stage: "cad", module: m } : A.canChange("concept") ? { stage: "concept", module: null } : null;
  }
  // The sentence goes into the change box of that page and waits there: the person reads it and sends it.
  function ask(text, at, id) {
    const was = String(A.draft(at.stage, at.module, text) || "").trim();
    if (was) A.draft(at.stage, at.module, was.indexOf(text) >= 0 ? was : was + "\n" + text);
    if (!A.changeBox(at.stage, at.module)) { if (at.module) { S.query = {}; A.go(at.stage, at.module, true); } else to("concept", id); }
    const aim = (n) => {
      const box = A.changeBox(at.stage, at.module);
      if (!box) return n && setTimeout(() => aim(n - 1), 150);
      box.focus();
      box.setSelectionRange(box.value.length, box.value.length);
      box.scrollIntoView({ block: "nearest" });
    };
    aim(60);
  }

  // One line of what needs the person, with the way to the rows; nothing while nothing needs them.
  function strip(open) {
    const node = h("div", { class: "wr-strip row wrap", hidden: true });
    const fill = () => {
      const n = needs();
      node.hidden = !shown() || !n.some(Boolean);
      node.textContent = "";
      if (node.hidden) return;
      node.append(h("h2", { text: "Wiring and safety" }), ...NEEDS.filter((k, i) => n[i]).map((k) => h("span", { class: "row" }, dot(STATUS[k][1]), h("span", { text: STATUS[k][0] }),
        h("b", { class: "num", text: String(n[NEEDS.indexOf(k)]) }))), h("span", { class: "grow" }), open ? h("button", { type: "button", text: "Open", onclick: open }) : "");
    };
    fill();
    load().then(fill, () => {});
    return node;
  }

  // In a 3D view: the parts of a row lit, each as the body the view draws of it, or as its box where the view draws none.
  function light(st, traces, row) {
    if (!st || !st.modules) return;
    const focus = [];
    Object.keys(st.modules).forEach((id) => {
      const mod = st.modules[id], ids = (row && row.parts[id]) || [], boxes = [];
      ((traces[id] || {}).parts || []).filter((p) => ids.indexOf(p.id) >= 0).forEach((p) => {
        const names = Object.keys(mod.bodies).filter((k) => k === p.name || mod.bodies[k].part === p.name);
        names.forEach((k) => focus.push({ module: id, body: k }));
        if (!names.length && p.box_m) boxes.push(p.box_m);
      });
      st.showBoxes(id, boxes);
    });
    st.emphasise({ focus: focus.length ? focus : null, tint: row && !focus.length ? row.modules : null });
    // its routes stay as they are, the other routes fade (selectRoute of the stage takes one route only)
    const mine = [].concat.apply([], Object.keys(row ? traces : {}).map((id) => ((traces[id] || {}).routes || []).filter((r) => row.wires.indexOf(r.connection) >= 0).map((r) => id + "/" + r.id)));
    st.selectRoute(null);
    if (mine.length) st.routes.children.forEach((c) => { if (mine.indexOf(c.userData.route) < 0) { c.material.transparent = true; c.material.opacity = 0.18; c.material.needsUpdate = true; } });
  }

  // The rows as a list. `o.plan`: it stands beside the plan (else beside a 3D view); `o.onPick(row)` shows where the row is.
  function pane(o) {
    const node = h("div", { class: "wr stack" });
    let on = o.picked || null, unfolded = false, lit = false, first = S.query.tab === "wiring";
    const row = () => have.rows.filter((r) => r.id === on)[0] || null;
    const label = () => { const n = needs(), name = h("span", { class: "wr-tab", text: "Wiring" }); return o.plan ? name : [dot(n[0] ? "fail" : n[1] ? "unknown" : n[2] ? "needs_check" : "pass"), " ", name]; };
    function pick(id, quiet) {
      on = id || null;
      render();
      if (!quiet && o.onPick) { lit = !!on; o.onPick(row()); }
    }
    async function tick(r, box) {
      const name = S.name, stamp = S.stamp;
      box.disabled = true;
      try { take(name, stamp, await A.api("PUT", "/api/p/" + encodeURIComponent(name) + "/looked", { id: r.id, on: box.checked })); } catch (e) {
        A.notify(e.message);
        await load(true).catch(() => {});
      }
      render();
      if (o.redraw) o.redraw();
      const again = node.querySelector('input[data-id="' + r.id + '"]');
      if (again) again.focus();
    }
    const fact = (f) => (f.connection ? h("div", { class: "row" }, dot(FACT[f.status] || "unknown"), A.chip(f.connection, "id"), h("span", { text: f.reason }))
      : h("div", { class: "row" }, dot(f.drawn ? "pass" : f.drawn === false ? "fail" : "stated"), A.chip(f.module, "id"), h("span", { text: f.name || f.component }),
        h("span", { class: "sub", text: f.drawn ? "In the CAD" : f.drawn === false ? "Not drawn" : "No CAD yet" })));
    function more(r, look) {
      const x = r.raw, said = (text, cls) => (text ? h("div", { class: cls || "", text: text }) : null), drawn = Object.keys(r.parts).length > 0;
      const port = (name, e) => h("div", { class: "row" }, h("span", { class: "sub", text: name }), A.chip(e.module, "id"), h("span", { text: e.port || "" }));
      const at = !look && (r.status === "fix" || r.status === "open") ? place(r) : null, fix = at ? h("button", { type: "button", text: "Ask for a fix", onclick: () => ask(sentence(r), at, r.id) }) : null;
      const where = !o.plan ? h("button", { type: "button", text: "Show on the plan", onclick: () => to("concept", r.id) })
        : in3d() && drawn ? h("button", { type: "button", text: "Show in 3D", onclick: () => to(in3d(), r.id) }) : null;
      return h("div", { class: "more", onclick: (e) => e.stopPropagation() },
        r.sort === "line" ? [said(x.note), port("From", x.from), port("To", x.to),
          x.diameter_mm || x.moving ? h("div", { class: "sub" }, x.diameter_mm ? h("span", { text: "Thickness " + x.diameter_mm + " mm. " }) : null, x.moving ? h("span", { text: "Follows a moving part." }) : null) : null,
          r.status === "ok" ? said(x.reason, "sub") : null]
          : r.sort === "safeguard" ? [said(x.text), said(x.why, "sub"), x.facts.map(fact)]
            : [said(x.text), x.how ? h("div", {}, h("span", { class: "sub", text: "In the CAD: " }), h("span", { text: x.how })) : null],
        fix || where ? h("div", { class: "row wrap" }, fix, where) : null);
    }
    function item(r, look) {
      const x = r.raw, open = r.id === on, why = NEEDS.indexOf(r.status) >= 0 && !(open && r.sort === "safeguard" && x.facts.length) ? gaps(r) : [];
      const words = (text) => (open ? h("span", { class: "grow" }) : h("span", { class: "one grow", text: text || "" }));
      return h("li", { class: "pick" + (open ? " on" : "") + (r.looked ? " looked" : ""), onclick: () => pick(open ? null : r.id) },
        h("div", { class: "head" }, r.sort === "safeguard" ? [h("span", { class: "title", text: SAFE[x.kind] || x.kind, title: x.asks }), words(x.text)]
          : r.sort === "note" ? [A.chip(x.id, "id"), words(x.text)]
            : [A.chip(x.id, "id"), h("span", { class: "ends" }, A.chip(x.from.module, "id"), h("i", { class: "swatch", style: "background:" + (A.KINDS[x.kind] || "#6b7280") }), A.chip(x.to.module, "id")),
              h("span", { class: "sub", text: x.kind }), words(x.note),
              x.length_m == null ? null : h("span", { class: "num sub", text: x.basis === "estimate" ? "about " + x.length_m + " m" : x.length_m + " m" })],
        look || r.status === "fix" ? null : h("input", { type: "checkbox", checked: r.looked, "data-id": r.id, "aria-label": "Looked at", onclick: (e) => e.stopPropagation(), onchange: (e) => tick(r, e.target) })),
        why.map((t) => h("div", { class: "note", text: t })), open ? more(r, look) : null);
    }
    function render() {
      const d = have.data, look = !!(S.example || S.received), at = look ? null : place(null), mine = row();
      node.textContent = "";
      if (!shown()) return;
      node.appendChild(h("div", { class: "row wrap top" }, h("h2", { text: "Wiring and safety" }), h("span", { class: "sub grow", text: "Does not replace a risk assessment." }),
        look ? null : h("span", { class: "sub", text: "Looked at" })));
      if (!d.recorded) node.appendChild(h("div", { class: "wr-ask row" }, h("span", { class: "grow", text: "No safeguards recorded." }),
        at ? h("button", { type: "button", text: "Ask SHAPE to state them", onclick: () => ask(U.words.ko(STATE), at) }) : null));
      const list = h("ul", { class: "list" });
      ORDER.forEach((k) => {
        const rows = have.rows.filter((r) => r.status === k), items = rows.map((r) => item(r, look));
        const head = [dot(STATUS[k][1]), h("b", { text: STATUS[k][0] }), h("span", { class: "num sub", text: String(k === "ok" || k === "plan" ? rows.length : rows.filter((r) => !r.looked).length) })];
        if (!rows.length) return;
        if (k === "ok") list.appendChild(h("li", { class: "group" }, h("details", { open: unfolded || rows.indexOf(mine) >= 0, ontoggle: (e) => { unfolded = e.target.open; } },
          h("summary", { class: "wr-group" }, head), h("ul", { class: "list" }, items))));
        else list.append(h("li", { class: "wr-group" }, head), ...items);
      });
      node.appendChild(list);
    }
    render();
    return { node: node, has: shown, label: label, pick: pick, row: row,
      load: () => load().then(() => {
        render();
        if (o.redraw) o.redraw();
        if (first && node.isConnected) (node.querySelector("li.on") || node).scrollIntoView({ block: "nearest" });  // the page was opened at the rows
        first = false;
      }, () => {}),
      // the tab of the rows is opened or left: what the picked row lit is lit again, or put out
      show: (is) => { if (!o.onPick || (!is && !lit)) return; lit = is && !!row(); o.onPick(is ? row() : null); } };
  }

  U.wiring = { pane: pane, strip: strip, light: light, load: load, has: shown, needs: needs, open: () => to(in3d() || "concept") };
})();
