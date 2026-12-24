(function () {
  "use strict";
  const U = window.SHAPE_UI, A = U.app, h = A.h, S = A.S;
  const KIND = { requirement: "Requirement", function: "Function", candidate: "Way taken", module: "Module", need: "Module needs", part: "Part", body: "Body",
    joint: "Joint", step: "Process step", operation: "Operation", row: "Workflow row", seat: "Seat", item: "Item", check: "Check", cadsteps: "CAD steps", rows: "Replay rows" };
  const STAGE = { concept: "stage 1 (concept)", cad: "stage 2 (CAD)", sim: "stage 3 (simulation model)", motion: "the design's motion script", system: "the system", isaac: "the Isaac Sim run" };
  const SHORT = { concept: "Concept", cad: "CAD", sim: "Simulation", system: "System", isaac: "Isaac Sim" };
  const FOUND = { concept: "checks of the concept", cad: "CAD check", system: "checks of the system", isaac: "Isaac Sim run" };
  const STANDS = { open: "not decided", needs_person: "needs your agreement", dropped: "dropped" };
  const idOf = (p) => p.key || p.id;
  let logged = [];
  const together = (p) => logged.filter((d) => /\+/.test(String(d.problem || "")) && String(d.problem).split("+").indexOf(p.key) >= 0);
  const sentFor = (p) => { const now = (((A.stage("system") || {}).problems || {}).sent || {})[p.key]; return (now && now.length ? now : p.sent || []).concat(together(p)); };
  let madeAt = null;
  const freshFor = (p) => sentFor(p).filter((x) => !madeAt || new Date(x.time) > new Date(madeAt));
  const place = (x) => (x && x.stage ? (x.name || STAGE[x.stage] || x.stage) + (x.module ? " of " + x.module : "") : "");
  const few = (n, one, many) => n + " " + (n === 1 ? one : many || one + "s");
  const dgOf = (p) => (U.diagnosis ? U.diagnosis.of(p) : null);
  const fixOf = (p) => { const d = dgOf(p); return d && d.fix !== undefined ? d.fix : p.fix; };
  const toSend = (f, text) => (f.diagnosis ? U.diagnosis.words(f, text) : text);
  const keysOf = (f, p) => (f.keys && f.keys.length ? f.keys : p.key ? [p.key] : []);
  const rich = (text) => String(text || "").split("`").map((part, i) => (i % 2 ? h("code", { text: part }) : part));
  function said(command) {
    const w = String(command).split(/\s+/), mod = w.filter((x) => /^M\d+$/.test(x))[0], of = mod ? " of " + mod : "", go = w.indexOf("--proceed") >= 0;
    return w[0] === "concept" ? (go ? "accept the concept" : "the concept is made again") : w[0] === "cad" ? (go ? "accept the CAD" + of : "the CAD" + of + " is made again")
      : w[0] === "sim" ? "the model" + of + " is built again" : w[0] === "motion" ? "the design's motion script is written again" : w[0] === "system" ? "the system is made again" : w[0] === "isaac" ? "the Isaac Sim run" : command;
  }

  const ORDER = { concept: 0, sim: 1, cad: 2, motion: 3 };
  const ITEM = { waiting: "waiting", running: "running", accept: "waits for you to accept the concept", sent: "sent", failed: "failed", refused: "not started", skipped: "not sent" };
  let batch = null, redraw = () => {};
  const pause = (ms) => new Promise((done) => setTimeout(done, ms));
  const AFTER = "This change was written before the concept changed in this same round. Look first at what the concept gives this module now "
    + "(`tools/concept.json`: its motions, connections, operations and components; `tools/seats.json`: the items that stand in it; each where "
    + "it is there). Where what is asked here (a connection, a seat, an operation) is no longer in the concept, do not make it: take what "
    + "your record says of it out, and say so.\n\n";
  const sendable = (p) => { const f = fixOf(p); return !!f && f.paid !== false && f.stage in ORDER && !freshFor(p).length; };
  const conceptOpen = () => A.reopened() || ((A.stage("concept") || {}).status || "done") !== "done";
  async function sendAll(items) {
    batch = { project: S.name, items: items, active: true, stop: false, why: "" };
    redraw();
    for (const x of items) {
      while (A.busy() && !batch.stop) await pause(2000);
      if (batch.stop) break;
      if (S.name !== batch.project) { batch.why = "Another project was opened."; break; }
      if (x.stage !== "concept" && conceptOpen()) {
        x.state = "accept";
        redraw();
        while ((conceptOpen() || A.busy()) && !batch.stop && S.name === batch.project) await pause(3000);
        if (batch.stop) break;
        if (S.name !== batch.project) { batch.why = "Another project was opened."; break; }
      }
      x.state = "running";
      redraw();
      const after = x.stage !== "concept" && x.args[0] === "--reply" && items.some((y) => y.stage === "concept" && y.state === "sent");
      if (!(await A.run(x.stage, x.module, after ? ["--reply", AFTER + x.args[1]].concat(x.args.slice(2)) : x.args))) { x.state = "refused"; batch.why = "The change for " + x.ids.join(", ") + " was not started."; break; }
      await pause(1500);
      while (A.busy()) await pause(2000);
      const j = S.job || {};
      x.state = j.exit === 0 && !(j.result && j.result.ok === false) ? "sent" : "failed";
      redraw();
      if (x.state === "failed") { batch.why = "The change for " + x.ids.join(", ") + " did not end well: see its log."; break; }
    }
    items.forEach((x) => { if (x.state === "waiting") x.state = "skipped"; });
    if (batch.stop && !batch.why) batch.why = "Stopped by you.";
    batch.active = false;
    redraw();
  }

  const ASK = (text) => "Problem the person found: " + text + " Do not change anything yet and do not build or run anything: answer at once,"
    + " in at most six lines, with the fix you recommend (what to change, where, and why). The person will send the fix to make.";
  const FIX = (text, fix) => "Problem the person found: " + text + " Fix to make: " + fix + " Change only what this needs and keep everything else as it is.";
  const keyOf = () => "shape.added." + S.name;
  const loadAdded = () => { try { return JSON.parse(localStorage.getItem(keyOf()) || "[]"); } catch (e) { return []; } };
  const saveAdded = (rows) => { try { localStorage.setItem(keyOf(), JSON.stringify(rows)); } catch (e) { } };
  const lastLine = (text, pick) => text.split(/\r?\n/).filter(Boolean).map((l) => { try { return JSON.parse(l); } catch (e) { return null; } }).filter(pick).pop() || null;
  function answerOf(x) {
    if (x.stage === "cad" || x.stage === "sim") {
      const m = A.modules().filter((y) => y.id === x.module)[0] || {}, s = m[x.stage] || {}, c = m.cad || {};
      const L = c.trace ? c.trace.replace(/work\/trace\.json$/, "logs/") : s.log ? s.log.replace(/run\.log$/, "") : s.package ? s.package.replace(/result\/package$/, "logs/") : null;
      if (!L) return Promise.resolve(null);
      const pick = (t) => (lastLine(t, (r) => r && r.who === "agent" && new Date(r.time) >= new Date(x.asked)) || {}).text || null;
      const read = (name) => A.readText(L + name).then(pick, () => null);
      if (x.stage === "cad") return read("chat_round0.jsonl");
      const has = (k) => A.readText(L + "correct_c" + k + ".json").then(() => true, () => false);
      const last = async () => { let k = 0; while (k < 50 && await has(k + 1)) k++; return k; };
      return last().then((k) => (k ? read("chat_roundc" + k + ".jsonl") : null)).then((a) => a || read("chat_round2.jsonl"));
    }
    return A.readText("concept/logs/replies.jsonl").then((t) => { const r = lastLine(t, (y) => y && y.n != null); return r ? A.readText("concept/logs/reply_" + r.n + "_stream.jsonl") : ""; })
      .then((t) => (lastLine(t || "", (r) => r && r.type === "result") || {}).result || null);
  }
  function adder(refresh) {
    const rows = loadAdded(), node = h("div", { class: "stack" });
    const save = () => { saveAdded(rows); refresh(); };
    const where = (x) => (x.stage === "cad" ? "the CAD of " + x.module : x.stage === "sim" ? "the model of " + x.module : "the concept");
    const targets = (now) => h("select", { "aria-label": "Goes to" }, h("option", { value: "", text: "The concept (stage 1)" }),
      A.modules().filter((m) => m.needs_cad && m.cad && m.cad.status === "done").map((m) => h("option", { value: "cad " + m.id, text: "CAD of " + m.id + " " + String(m.name || "").replace(/_/g, " "), selected: now === "cad " + m.id })),
      A.modules().filter((m) => m.sim && (m.sim.status === "done" || (m.sim.status === "idle" && m.sim.kinematics))).map((m) => h("option", { value: "sim " + m.id, text: "Model of " + m.id + " " + String(m.name || "").replace(/_/g, " "), selected: now === "sim " + m.id })));
    const aim = (sel) => ({ stage: sel.value ? sel.value.split(" ")[0] : "concept", module: sel.value ? sel.value.split(" ")[1] : null });
    async function ask(x) {
      x.asked = new Date(Date.now() - 5000).toISOString(); x.state = "asking"; save();
      if (!(await A.run(x.stage, x.module, ["--reply", ASK(x.text)]))) { x.state = "new"; save(); return; }
      await pause(1500);
      while (A.busy()) await pause(2000);
      x.proposal = await answerOf(x).catch(() => null); x.state = "proposed"; save();
    }
    function form() {
      const text = h("textarea", { rows: 3, placeholder: "What goes wrong, and where" });
      const at = targets("");
      const go = h("button", { class: "primary", text: "Ask the agent for a fix", disabled: A.busy(), onclick: () => {
        if (!text.value.trim()) return;
        const x = Object.assign({ id: "H" + (rows.length + 1), text: text.value.trim().replace(/([^.!?])$/, "$1."), state: "new" }, aim(at));
        rows.push(x); save(); ask(x);
      } });
      return h("div", { class: "sendall" }, h("b", { text: "Add a problem" }), text, h("div", { class: "row wrap" }, h("span", { class: "sub", text: "Goes to" }), at, h("span", { class: "grow" }), go),
        h("div", { class: "sub", text: "The agent of that stage answers with the fix it recommends and changes nothing; you look at it and send the fix to make." }));
    }
    function one(x) {
      const box = h("textarea", { rows: 5, "aria-label": "Your fix" });
      const to = targets(x.to || (x.stage === "concept" ? "" : x.stage + " " + x.module));
      to.addEventListener("change", () => { x.to = to.value; saveAdded(rows); });
      box.value = x.final || x.proposal || "";
      box.addEventListener("input", () => { x.final = box.value; saveAdded(rows); });
      return h("li", { class: "prob" }, h("div", { class: "head req" }, h("span", { class: "dot fail" }), A.chip(x.id, "id"), h("span", { class: "text", text: x.text }),
        h("span", { class: "states" }, A.chip(x.state === "sent" ? "fix sent" : x.state === "asking" ? "agent is answering" : x.state === "proposed" ? "fix proposed" : "added", x.state === "sent" ? "stale" : ""),
          A.chip("← " + where(x), "back"))),
        x.state === "asking" ? h("div", { class: "row sub" }, h("span", { class: "spin" }), "The agent of " + where(x) + " is answering.") : null,
        x.state === "proposed" || x.state === "sent" ? h("div", { class: "reqdetail" },
          h("div", { class: "sectn" }, h("h2", { text: "Agent recommended fix" }), h("div", { class: "note", style: "white-space:pre-wrap", text: x.proposal || "No answer was found in the log of the stage." })),
          h("div", { class: "sectn" }, h("h2", { text: "Your fix" }), box, h("div", { class: "row wrap" }, h("span", { class: "sub", text: "Goes to" }), to, h("span", { class: "grow sub", text: A.waitNote() }),
            h("button", { class: "ghost", text: "Drop", onclick: () => { rows.splice(rows.indexOf(x), 1); save(); } }),
            h("button", { class: "primary", text: x.state === "sent" ? "Send again" : "Send the fix", disabled: A.busy(), onclick: () => {
              if (!box.value.trim()) return;
              const t = aim(to);
              A.confirmThen("This starts an agent session: " + where(t) + " takes your fix as its change.", "Send", () =>
                A.run(t.stage, t.module, ["--reply", FIX(x.text, box.value.trim())]).then((ok) => { if (ok) { x.final = box.value.trim(); x.to = to.value; x.state = "sent"; save(); } }));
            } })))) : x.state === "new" ? h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { text: "Ask the agent for a fix", disabled: A.busy(), onclick: () => ask(x) })) : null);
    }
    node.appendChild(form());
    if (rows.length) node.appendChild(h("ul", { class: "list" }, rows.map(one)));
    return node;
  }

  function follow(x, module, opts) {
    opts = opts || {};
    const go = (view, mod, query) => { S.query = query || {}; A.go(view, mod || null, true); };
    const mod = x.module || module;
    if (x.kind === "requirement") return opts.toRequirement ? opts.toRequirement(x.id) : go("concept", null, { tab: "requirements", req: x.id });
    if (x.kind === "function") return go("concept", null, { tab: "options" });
    if (x.kind === "candidate") return x.module ? go("cad", x.module, { way: x.id }) : go("concept", null, { tab: "options", cand: x.id });
    if (x.kind === "module") return go("cad", x.id);
    if (x.kind === "need") return go("cad", mod, { tab: "requirements", req: x.id });
    if (x.kind === "part") return go("cad", mod, { part: x.id });
    if (x.kind === "cadsteps") return go("cad", mod, { step: String(x.steps[0]) });
    if (x.kind === "body" || x.kind === "joint") return go("sim", mod);
    if (x.kind === "step" || x.kind === "operation") return go("concept", null, { tab: "workflow" });
    if (x.kind === "row") return opts.toRow ? opts.toRow(x.id) : go("system", null, { step: String(x.id) });
    if (x.kind === "check") return opts.toCheck ? opts.toCheck(x.id) : go("system", null, { tab: "checks", check: x.id });
    return null;
  }
  const leads = (x, module) => ["requirement", "function", "candidate", "module", "step", "operation", "row", "check"].indexOf(x.kind) >= 0
    || (["need", "part", "body", "joint", "cadsteps"].indexOf(x.kind) >= 0 && !!(x.module || module));

  function chain(rows, o) {
    o = o || {};
    let module = null;
    const list = h("ol", { class: "chainlist" + (o.tree ? " tree" : "") });
    const one = (x) => {
      if (x.kind === "module") module = x.id;
      const at = x.module || module, can = leads(x, at), indent = o.tree && x.depth ? "margin-left:" + x.depth * 14 + "px" : null;
      if (x.kind === "more") {
        const li = h("li", { class: "more", style: indent }, h("button", { class: "chip", type: "button", text: "+ " + x.label,
          onclick: (e) => { e.stopPropagation(); x.rows.map(one).forEach((n) => list.insertBefore(n, li)); li.remove(); } }));
        return li;
      }
      if (x.kind === "rows") return h("li", { class: "link", style: indent }, h("span", { class: "sub kind", text: KIND.rows }),
        x.rows.map((r) => h("button", { class: "chip id rowchip " + (r.state === "collides" ? "bad" : r.state === "missing" ? "lost" : ""), type: "button", text: String(r.n),
          title: A.join([r.sample != null ? "sample " + r.sample : "", { shown: "shown", collides: "runs into something", missing: "not shown" }[r.state] || r.state, r.why, r.check]),
          onclick: (e) => { e.stopPropagation(); follow({ kind: "row", id: r.n }, null, o.opts); } })));
      return h("li", { class: "link" + (can ? " pick" : "") + (x.kind === "none" ? " none" : ""), style: indent, title: can ? "Show it" : null, onclick: can ? (e) => { e.stopPropagation(); follow(x, at, o.opts); } : null },
        h("span", { class: "sub kind", text: x.name || KIND[x.kind] || "" }), x.id != null ? A.chip(String(x.id), "id") : null,
        x.tail ? h("span", { class: "sub state", text: x.tail }) : null,
        h("span", { class: "text", text: x.text || "", title: o.tree ? x.title || x.text || null : x.title || null }));
    };
    (rows || []).forEach((x) => list.appendChild(one(x)));
    return list;
  }

  function linkRows(L) {
    const fn = [], st = [], bh = [], count = { needs: 0, parts: 0, operations: 0, rows: 0 };
    (L.function || []).forEach((f) => {
      fn.push({ kind: "function", id: f.id, text: f.text, tail: (f.modules || []).length ? "→ " + f.modules.join(", ") : null, depth: 0 });
      const c = f.candidate;
      fn.push(c ? { kind: "candidate", id: c.id, text: [c.name, c.how].filter(Boolean).join(": "), tail: STANDS[c.stands] || null, depth: 1 } : { kind: "none", text: "No candidate is taken for it.", depth: 1 });
    });
    const parts = (list, module, depth) => {
      const rows = (list || []).map((p) => ({ kind: "part", id: p.id, module: module, text: [p.name, p.does].filter(Boolean).join(": "), tail: p.body ? "body " + p.body : null, depth: depth }));
      count.parts += rows.length;
      return rows.length > 4 ? rows.slice(0, 3).concat([{ kind: "more", label: few(rows.length - 3, "more part"), rows: rows.slice(3), depth: depth }]) : rows;
    };
    (L.structure || []).forEach((s) => {
      st.push({ kind: "module", id: s.module, text: s.title || s.name || "", title: s.how || null, depth: 0 });
      (s.ways || []).forEach((w) => st.push({ kind: "candidate", id: w.id, module: s.module, text: w.how || "", tail: few((w.parts || []).length, "part"), depth: 1 }));
      (s.needs || []).forEach((q) => {
        count.needs += 1;
        st.push({ kind: "need", id: q.id, module: s.module, text: q.text, depth: 1 });
        if ((q.parts || []).length) parts(q.parts, s.module, 2).forEach((r) => st.push(r));
        else st.push({ kind: "none", text: "No part yet: the CAD is not made, or no part of it names this.", depth: 2 });
      });
      parts(s.parts, s.module, 1).forEach((r) => st.push(r));
    });
    (L.behaviour || []).forEach((b) => {
      bh.push({ kind: "step", id: b.step != null ? b.step : b.n, text: b.text, depth: 0 });
      (b.operations || []).forEach((op) => {
        count.operations += 1;
        count.rows += (op.rows || []).length;
        bh.push({ kind: "operation", id: op.id, text: op.text, tail: A.join([op.by, op.from && op.to ? op.from + " → " + op.to : "", op.seconds != null ? op.seconds + " s" : ""]) || null, depth: 1 });
        (op.motions || []).forEach((m) => bh.push(m.joint || m.body ? { kind: "joint", id: m.joint || m.name, module: op.by, depth: 2,
          text: (m.name && m.name !== m.joint ? m.name + ": " : "") + (m.body ? "moves " + m.body : "") + ((m.parts || []).length ? " (" + few(m.parts.length, "part") + ")" : "") }
          : { kind: "none", name: "Motion", id: m.name, text: "of the CAD; the model of stage 3 is not made yet", depth: 2 }));
        if ((op.cad_steps || []).length) bh.push({ kind: "cadsteps", module: op.by, steps: op.cad_steps, depth: 2,
          text: op.cad_steps.length === 1 ? "step " + op.cad_steps[0] + " of the motion record" : "steps " + op.cad_steps[0] + " to " + op.cad_steps[op.cad_steps.length - 1] + " of the motion record" });
        bh.push((op.rows || []).length ? { kind: "rows", rows: op.rows, depth: 2 } : { kind: "none", text: "Not replayed yet: the system is not made.", depth: 2 });
      });
    });
    return { function: fn, structure: st, behaviour: bh, count: count };
  }

  function hint(list, stage, module) {
    const mine = (list || []).filter((p) => p.back_to && p.back_to.stage === stage && (!module || !p.back_to.module || p.back_to.module === module));
    if (!mine.length) return null;
    return h("div", { class: "probhint" }, h("div", { class: "sub", text: few(mine.length, "problem") + " of the verification " + (mine.length === 1 ? "goes" : "go") + " back to this stage" }),
      mine.map((p) => h("div", { class: "row wrap problem" }, h("span", { class: "dot " + (p.severity === "error" ? "error" : "fail") }),
        h("button", { class: "chip id", type: "button", text: p.id, title: "Where it comes from and the recommended fix", onclick: (e) => { e.stopPropagation(); S.query = { tab: "problems", problem: idOf(p) }; A.go("system", null, true); } }),
        h("span", { class: "text clamp", text: p.reason || "", title: p.reason || null }), freshFor(p).length ? A.chip("fix sent", "stale") : null)));
  }

  const ending = (p) => p.kind === "change_request" && p.fix && p.fix.stage === "concept" && freshFor(p).some((x) => x.stage === "concept") && !freshFor(p).some((x) => x.stage === "cad");
  const rebuilds = (p) => (fixOf(p) || {}).paid === false && !!fixOf(p).args && fixOf(p).stage in ORDER && !freshFor(p).length;
  function askOnce() {
    const dialog = document.getElementById("dialog"), a = S.auto || {};
    const go = h("button", { class: "primary", text: "Fix and check once", onclick: async () => { go.disabled = true; dialog.close(); await A.setAuto({ on: true, once: true }); redraw(); } });
    dialog.textContent = "";
    dialog.className = "";
    dialog.appendChild(h("div", { class: "stack" }, h("h3", { text: "Fix and check once" }),
      h("p", { text: "SHAPE sends the recommended fixes, accepts the results, rebuilds the changed models and checks the system again. Then it stops and shows any remaining problems." }),
      h("p", { class: "sub", text: "Each change costs one agent session." + (a.cap_usd ? " SHAPE stops at the cost cap of $" + a.cap_usd + "." : "") + " SHAPE does not run Isaac Sim. You can close this page while SHAPE works." }),
      h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { text: "Cancel", onclick: () => dialog.close() }), go)));
    dialog.showModal();
  }
  // The button that takes one round of the fixes of these problems, when there is something to send and nothing is under way.
  const onceButton = (list) => (S.auto && !S.auto.on && !(batch && batch.active) && (list || []).some((p) => (sendable(p) && fixOf(p).text) || ending(p) || rebuilds(p))
    ? h("button", { class: "primary", type: "button", text: "Fix and check once", disabled: A.busy(), title: A.waitNote() || "Send the fixes, rebuild and check the system once more",
      onclick: (e) => { e.stopPropagation(); askOnce(); } }) : null);

  function pane(opts) {
    opts = opts || {};
    const node = h("div", { class: "probs" }), words = {}, all = {};
    let list = null, open = opts.problem || null;
    const added = h("div", { class: "adder" });
    const again = () => { draw(); if (U.brief) U.brief.draw(true); };  // the short view has the button as well
    redraw = () => { if (node.isConnected) again(); };
    const shown = () => (list || []).filter((p) => idOf(p) === open || p.id === open)[0] || null;
    function send(p, text) {
      const f = fixOf(p), keys = keysOf(f, p);
      const extra = (f.args || []).concat([toSend(f, text)], keys.length ? ["--problem", keys.join("+")] : [], f.diagnosis ? ["--diagnosis", f.diagnosis] : []);
      A.confirmThen((f.paid === false ? "This is applied at once, without an agent session: " : "This starts an agent session: ") + place(f) + " takes these words as its change.",
        "Send", () => A.run(f.stage, f.module || null, extra).then((ok) => { if (ok) { delete words[idOf(p)]; draw(); } }));
    }
    function chips(p, name, ids, max, click, title) {
      if (!(ids || []).length) return null;
      const k = idOf(p) + name, cut = all[k] || ids.length <= max + 1 ? ids.length : max;
      return h("div", { class: "row wrap" }, h("span", { class: "sub", text: name }), ids.slice(0, cut).map((id) => (click ? h("button", { class: "chip id", type: "button", text: String(id), title: title,
        onclick: (e) => { e.stopPropagation(); click(id); } }) : A.chip(String(id), "id"))),
      cut < ids.length ? h("button", { class: "chip", type: "button", text: "+ " + (ids.length - cut) + " more", onclick: (e) => { e.stopPropagation(); all[k] = true; draw(); } }) : null);
    }
    function one(p) {
      const k = idOf(p), on = !!open && (open === k || open === p.id), back = p.back_to || {}, error = p.severity === "error", sent = sentFor(p);
      const dg = dgOf(p), f = fixOf(p), box = f ? h("textarea", { rows: 7, "aria-label": "The fix to send", oninput: (e) => { words[k] = e.target.value; state(); } }) : null;
      if (box) box.value = k in words ? words[k] : f.text || "";
      const button = f ? h("button", { class: "primary", type: "button", onclick: (e) => { e.stopPropagation(); if (box.value.trim()) send(p, box.value.trim()); } }) : null;
      const reset = f ? h("button", { class: "ghost", type: "button", text: "Recommended words", title: "Put the recommended fix back", onclick: (e) => { e.stopPropagation(); delete words[k]; box.value = f.text || ""; state(); } }) : null;
      function state() {
        if (!f) return;
        const own = box.value.trim() !== String(f.text || "").trim();
        button.textContent = own ? "Send my fix" : "Send this fix";
        button.disabled = A.busy() || !box.value.trim() || !!(batch && batch.active);
        reset.hidden = !own;
      }
      state();
      return h("li", { class: "pick prob" + (on ? " on" : ""), "data-id": k, onclick: () => { open = on ? null : k; draw(); reveal(); if (opts.onOpen) opts.onOpen(open ? p : null); } },
        h("div", { class: "head req" }, h("span", { class: "dot " + (error ? "error" : "fail"), title: error ? "A check or a run did not finish" : "A check failed" }),
          A.chip(p.id || "", "id"), h("span", { class: "text" + (on ? "" : " clamp"), text: p.reason || "" }),
          h("span", { class: "states" }, dg ? A.chip(dg.entry.id, "id", { title: "Diagnosed: " + (dg.entry.title || "") }) : null,
            freshFor(p).length ? A.chip("fix sent", "stale", { title: "A change was sent for it; it stays until the system is made again and no longer finds it" }) : null,
            dg && dg.to === "tools" ? A.chip("tools", "back none", { title: "The diagnosis finds the cause in the tools: nothing is sent to a design agent" })
              : dg && dg.to ? A.chip("← " + A.join([SHORT[dg.to.stage] || dg.to.stage, dg.to.module]), "back", { title: "The request of the diagnosis goes to " + place(dg.to) })
              : back.stage ? A.chip("← " + A.join([SHORT[back.stage] || back.stage, back.module]), "back", { title: "Go back to " + place(back) }) : A.chip("no stage", "back none", { title: "It is tied to no element of the design" }))),
        on ? h("div", { class: "reqdetail", onclick: (e) => e.stopPropagation() },
          h("div", { class: "sectn" }, h("h2", { text: "What is wrong" }), h("div", { class: "row wrap" }, A.chip(error ? "Run error" : "Fail", "rs " + (error ? "error" : "fail")),
            h("span", { class: "sub", text: A.join(["found by the " + (FOUND[p.found_at] || p.found_at || "checks"), p.kind ? String(p.kind).replace(/_/g, " ") : ""]) })),
          h("div", { text: p.reason || "" }),
          chips(p, "Checks", p.checks, 6, p.found_at === "system" && opts.toCheck ? opts.toCheck : null, "Show the check"),
          chips(p, "Replay rows", p.rows, 8, (n) => follow({ kind: "row", id: n }, null, opts), "Show the row in the replay"),
          chips(p, (p.requirements || []).length === 1 ? "Requirement" : "Requirements", p.requirements, 12, (id) => follow({ kind: "requirement", id: id }, null, opts), "Open the requirement")),
          (p.chain || []).length ? h("div", { class: "sectn" }, h("h2", { text: "From the requirement to the problem" }), chain(p.chain, { opts: opts })) : null,
          dg ? U.diagnosis.section(dg) : null,
          h("div", { class: "sectn" }, h("h2", { text: dg ? "Where the trace goes back" : "Where to go back" }), back.stage ? h("div", { class: "row wrap" }, h("b", { text: "Go back to " + place(back) }),
            h("button", { class: "chip", type: "button", text: "open it ›", onclick: (e) => { e.stopPropagation(); S.query = {}; A.go(back.stage, back.module || null, true); } }))
            : h("b", { text: "No stage to go back to" }),
          back.why ? h("div", { text: back.why }) : null),
          h("div", { class: "sectn" }, h("h2", { text: f && f.diagnosis ? "Request drafted by the diagnosis" : "Recommended fix" }),
            f ? [h("div", { class: "sub", text: "Goes to " + place(f) + (f.paid === false ? "; it is applied at once." : "; it starts an agent session.") + " Change the words, or send them as they are." }), box,
              (f.then || []).length ? h("div", { class: "note", title: f.then.join("  →  "), text: "Before the check runs again: " + f.then.map(said).join(" → ") + "." }) : null,
              h("div", { class: "row" }, h("span", { class: "grow sub", text: A.waitNote() }), reset, button)]
              : h("div", { class: "note" }, rich((dg && dg.why) || p.no_fix || "No change is recommended for it."))),
          (p.also || []).length ? h("div", { class: "sectn" }, h("h2", { text: "Other ways" }), h("ul", { class: "list" }, p.also.map((x) => h("li", { class: "pick", title: "Open that stage",
            onclick: (e) => { e.stopPropagation(); S.query = {}; A.go(x.stage, x.module || null, true); } },
          h("div", { class: "head" }, A.chip(A.join([SHORT[x.stage] || x.stage, x.module]), "back"), h("span", { class: "text", text: x.why || "" })),
          x.how ? h("div", { class: "note" }, rich(x.how)) : null)))) : null,
          sent.length ? h("div", { class: "sectn" }, h("h2", { text: "Sent for it" }), h("div", { class: "sub", text: "It stays in this list until the system is made again and no longer finds it." }),
            h("table", { class: "t tight" }, h("tbody", {}, sent.map((x) => h("tr", {},
            h("td", { class: "sub", style: "white-space:nowrap", text: A.when(x.time) }), h("td", { text: (x.by || "") + (x.by_model ? " (" + x.by_model + ")" : "") }), h("td", { text: A.join([SHORT[x.stage] || x.stage, x.module]) }), h("td", { text: x.action || "" })))))) : null) : null);
    }
    function reveal() { const x = node.querySelector("li.prob.on"); if (x && x.scrollIntoView) x.scrollIntoView({ block: "nearest" }); }
    const wordsOf = (p) => String(idOf(p) in words ? words[idOf(p)] : fixOf(p).text || "").trim();
    const endWords = (p, x) => "The concept changes in this same round for problem " + (p.id || idOf(p)) + ": " + String(p.reason || "").trim()
      + " When the concept gives the connection anew, draw the end of " + x.module + " as it stands there now; when the concept no longer has the connection, take the end of "
      + x.module + " and what its record says of the connection out. Change only what this needs and keep everything else as it is.";
    function plan(can, ends) {
      const groups = {}, order = [];
      const add = (stage, module, p, text, f) => {
        const k = stage + " " + (module || "");
        if (!groups[k]) { groups[k] = { stage: stage, module: module || null, parts: [], keys: [], entries: [] }; order.push(k); }
        if (!groups[k].parts.some((x) => x.id === (p.id || idOf(p)))) groups[k].parts.push({ id: p.id || idOf(p), text: text });
        keysOf(f || {}, p).forEach((key) => { if (groups[k].keys.indexOf(key) < 0) groups[k].keys.push(key); });
        if (f && f.diagnosis && groups[k].entries.indexOf(f.diagnosis) < 0) groups[k].entries.push(f.diagnosis);
      };
      can.forEach((p) => {
        const f = fixOf(p);
        add(f.stage, f.module, p, toSend(f, wordsOf(p)), f);
        if (f.stage === "concept" && p.kind === "change_request") (p.also || []).filter((x) => x.stage === "cad" && x.module).forEach((x) => add("cad", x.module, p, endWords(p, x)));
      });
      (ends || []).forEach((p) => (p.also || []).filter((x) => x.stage === "cad" && x.module).forEach((x) => add("cad", x.module, p, endWords(p, x))));
      const later = order.filter((k) => (groups[k].stage === "sim" && groups["cad " + groups[k].module])
        || (groups[k].stage === "motion" && order.some((j) => groups[j].stage === "cad" || groups[j].stage === "sim")));
      const items = order.filter((k) => later.indexOf(k) < 0).map((k) => groups[k]).sort((a, b) => ORDER[a.stage] - ORDER[b.stage]).map((g) => ({
        ids: g.parts.map((x) => x.id), keys: g.keys, entries: g.entries, stage: g.stage, module: g.module, state: "waiting",
        text: g.parts.length === 1 ? g.parts[0].text : "This change answers " + g.parts.length + " problems of the system check at once: make one change that settles all of them.\n\n"
          + g.parts.map((x, i) => (i + 1) + ". Problem " + x.id + ": " + x.text).join("\n\n") }));
      return { items: items, later: later.map((k) => groups[k]) };
    }
    function askAll(can, left, ends) {
      const P = plan(can, ends), items = P.items, dialog = document.getElementById("dialog");
      const boxes = items.map((x) => { const box = h("textarea", { rows: 6, "aria-label": "The change to send" }); box.value = x.text; return box; });
      const send = h("button", { class: "primary", text: "Send all", onclick: () => {
        items.forEach((x, i) => { x.text = boxes[i].value.trim(); x.args = ["--reply", x.text].concat(x.keys.length ? ["--problem", x.keys.join("+")] : [], x.entries.length ? ["--diagnosis", x.entries.join("+")] : []); });
        if (items.some((x) => !x.text)) return;
        dialog.close();
        sendAll(items);
      } });
      dialog.textContent = "";
      dialog.className = "sendplan";
      dialog.appendChild(h("div", { class: "stack" },
        h("p", { text: "One round of changes for " + few(can.length + (ends || []).length, "problem") + ": " + few(items.length, "change") + ", one for each stage and module, each " + (items.length === 1 ? "an agent session" : "its own agent session")
          + ". They go one after another, upstream first, and stop at the first that fails. Keep this page open: closing it stops what is not sent yet." }),
        items.some((x) => x.stage === "concept") && items.some((x) => x.stage !== "concept")
          ? h("div", { class: "note", text: "The concept goes first. When its change has ended, look at it and accept it (Concept): the other changes go on from there." }) : null,
        items.map((x, i) => h("div", { class: "stack" }, h("div", { class: "row wrap" }, h("b", { text: place(x) }), x.ids.map((id) => A.chip(id, "id"))), boxes[i])),
        P.later.length ? h("div", { class: "note", text: "Left for the next round: the change of " + P.later.map((g) => (g.stage === "motion" ? "the motion script" : "the model of " + g.module)).join(", ") + ", which reads what changes in this one." }) : null,
        left ? h("div", { class: "sub", text: few(left, "problem") + " already sent or without words to send " + (left === 1 ? "is" : "are") + " left out." }) : null,
        h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { text: "Cancel", onclick: () => dialog.close() }), send)));
      dialog.showModal();
    }
    function progress(b) {
      const ok = b.items.filter((x) => x.state === "sent").length, cads = b.items.filter((x) => x.stage === "cad" && x.state === "sent").map((x) => x.module);
      return h("div", { class: "sendall" },
        h("div", { class: "row wrap" }, h("b", { class: "grow", text: b.active ? "One round of changes: " + ok + " of " + b.items.length + " sent" : ok + " of " + b.items.length + " changes sent" }),
          b !== batch ? A.chip((S.auto || {}).once ? "One round" : "Autopilot", "by") : b.active ? h("button", { type: "button", text: b.stop ? "Stops after this one" : "Stop after this one", disabled: b.stop, onclick: () => { b.stop = true; redraw(); } })
            : h("button", { class: "ghost", type: "button", text: "Close", onclick: () => { batch = null; redraw(); } })),
        h("table", { class: "t tight" }, h("tbody", {}, b.items.map((x) => h("tr", {}, h("td", {}, x.ids.map((id) => A.chip(id, "id"))), h("td", { text: A.join([SHORT[x.stage] || x.stage, x.module]) }),
          h("td", {}, x.state === "running" ? h("span", { class: "row sub" }, h("span", { class: "spin" }), ITEM.running)
            : h("span", { class: "sub" + (x.state === "failed" || x.state === "refused" ? " bad" : x.state === "accept" ? " ask" : ""), text: ITEM[x.state] })))))),
        b.why ? h("div", { class: "note" + (b.active ? "" : " bad"), text: b.why }) : null,
        !b.active && ok ? h("div", { class: "sub", text: "Each problem stays in the list until the system is made again. Next, in this order: "
          + A.join([cads.length ? "accept the CAD of " + cads.join(", ") : "", cads.length ? "build their models again" : "", "make the system", "test it in Isaac Sim"]).replace(/ · /g, " → ") + "." }) : null);
    }
    function draw() {
      node.textContent = "";
      if (!list) return;
      if (U.diagnosis) U.diagnosis.load(redraw);
      const typing = node.contains(document.activeElement) && /^(TEXTAREA|INPUT|SELECT)$/.test(document.activeElement.tagName) && document.activeElement.closest(".adder");
      if (!typing) { added.textContent = ""; added.appendChild(adder(() => redraw())); }
      node.appendChild(added);
      const band = U.diagnosis ? U.diagnosis.bar() : null, more = U.diagnosis ? U.diagnosis.extra(redraw) : null;
      if (band) node.appendChild(band);
      if (!list.length) { node.appendChild(h("div", { class: "empty", text: "No problem was found by the checks of the system." })); if (more) node.appendChild(more); return; }
      const n = (s) => list.filter((p) => (p.severity || "fail") === s).length;
      node.appendChild(h("p", { class: "sub", text: A.join([n("fail") ? few(n("fail"), "finding") + " failed" : "", n("error") ? n("error") + " did not finish" : ""])
        + ". Each is followed back through the design to the stage where it can be changed." }));
      if ((A.stage("system") || {}).stale && !(A.S.example || A.S.received)) node.appendChild(h("div", { class: "note bad", text: "The system is out of date: these were found before the last change. They are judged again when the system is made again." }));
      A.decisions().then((rows) => { if (rows !== logged) { logged = rows; again(); } });
      const vf = (A.stage("system") || {}).verification;
      if (vf) A.readJson(vf).then((v) => { if (v && v.time && v.time !== madeAt) { madeAt = v.time; again(); } }).catch(() => null);
      const can = list.filter((p) => sendable(p) && wordsOf(p)), fixes = list.filter((p) => fixOf(p)).length;
      const ends = list.filter(ending), rebuilt = list.filter(rebuilds).length;
      const now = batch && batch.project === S.name ? batch : (S.auto || {}).batch;
      if (now && (now === batch || now.active)) node.appendChild(progress(now));
      else if (can.length + ends.length || rebuilt) node.appendChild(h("div", { class: "sendall row wrap" },
        h("span", { class: "grow sub", text: few(can.length + ends.length + rebuilt, "recommended fix", "recommended fixes") + " can go in one round of changes, one change for each stage and module." }),
        onceButton(list),
        can.length + ends.length < 2 ? null : h("button", { type: "button", text: "Send all fixes (" + (can.length + ends.length) + ")", disabled: A.busy(), title: A.waitNote() || null,
          onclick: (e) => { e.stopPropagation(); askAll(can, fixes - can.length - ends.length, ends); } })));
      node.appendChild(h("ul", { class: "list" }, list.map(one)));
      if (more) node.appendChild(more);
    }
    return { node: node, set: (rows) => { list = rows || null; if (open && list && !shown()) open = null; draw(); if (open && list && opts.onOpen) opts.onOpen(shown()); },
      open: (id) => { open = id; draw(); reveal(); if (opts.onOpen) opts.onOpen(shown()); }, reveal: reveal, shown: shown };
  }

  U.problems = { pane: pane, chain: chain, linkRows: linkRows, hint: hint, once: onceButton, SHORT: SHORT, idOf: idOf };
})();
