(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);

  function h(tag, attrs) {
    const node = document.createElementNS(/^(svg|g|rect|path|polygon|text|defs|marker|pattern|line|circle|title)$/.test(tag)
      ? "http://www.w3.org/2000/svg" : "http://www.w3.org/1999/xhtml", tag);
    Object.keys(attrs || {}).forEach((k) => {
      const v = attrs[k];
      if (v === undefined || v === null || v === false) return;
      if (k === "text") node.textContent = v;
      else if (k === "class") node.setAttribute("class", v);
      else if (k.slice(0, 2) === "on") node.addEventListener(k.slice(2), v);
      else if (k === "value" || k === "checked" || k === "disabled" || k === "hidden") node[k] = v;
      else if (k === "href" && !/^(https?:|mailto:|blob:|[/#])/i.test(String(v))) return;
      else node.setAttribute(k, v === true ? "" : v);
    });
    const add = (c) => {
      if (c === undefined || c === null || c === false) return;
      if (Array.isArray(c)) c.forEach(add);
      else node.appendChild(typeof c === "object" ? c : document.createTextNode(String(c)));
    };
    for (let i = 2; i < arguments.length; i++) add(arguments[i]);
    if (attrs && attrs.onclick && /^(li|tr|div)$/.test(tag)) {
      node.tabIndex = 0;
      node.addEventListener("keydown", (e) => { if (e.target === node && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); node.click(); } });
    }
    return node;
  }

  const STAGES = [["input", "Input"], ["concept", "Concept"], ["cad", "CAD"], ["sim", "Simulation"], ["system", "System"]];
  const REQUIRED = ["workflow", "space", "budget", "power", "safety"];
  const STATE_WORD = { idle: "", running: "running", waiting: "needs you", done: "done", failed: "failed", made: "made, not verified" };
  const KINDS = { power: "#e8590c", signal: "#7c3aed", air: "#0d9488", vacuum: "#64748b", liquid: "#0284c7", dust: "#a16207" };
  const BASIS = { source: "from a source", estimate: "estimated by the system", open: "not known yet",
    calculated: "worked out from other values", assumed: "assumed: no source and nothing to work it out from" };
  const secs = (v) => (v >= 3600 ? Math.floor(v / 3600) + " h " + Math.round(v % 3600 / 60) + " min" : v >= 120 ? Math.round(v / 6) / 10 + " min" : Math.round(v * 10) / 10 + " s");
  const S = { list: [], name: null, P: null, input: null, job: null, view: null, module: null, flow: true, stamp: "", query: {}, auto: null, parallel: 6,
    machine: null, live: null };
  const views = {};
  let mounted = null, timer = null, stale = false, polls = 0;

  async function api(method, url, body) {
    const init = { method: method };
    if (body instanceof Blob) init.body = body;
    else if (body !== undefined) { init.body = JSON.stringify(body); init.headers = { "Content-Type": "application/json" }; }
    const response = await fetch(url, init);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw Object.assign(new Error(data.error || response.status + " " + response.statusText), { need: data.need });
    return data;
  }
  function fileUrl(rel) { return "/f/" + S.name + "/" + String(rel).split("/").map(encodeURIComponent).join("/"); }
  async function readJson(rel) {
    const response = await fetch(fileUrl(rel));
    if (!response.ok) throw new Error(rel + ": " + response.status);
    return response.json();
  }
  async function readText(rel) {
    const response = await fetch(fileUrl(rel));
    if (!response.ok) throw new Error(rel + ": " + response.status);
    return response.text();
  }
  function fetched(path) {
    const base = String(path || "").replace(/work\/vendor\/fetched\.json$/, "");
    return !path ? Promise.resolve([]) : readJson(path).then((rows) => (rows || []).map((r) =>
      Object.assign({}, r, { file: r.file ? base + r.file : null, text: r.text ? base + r.text : null }))).catch(() => []);
  }
  const pdfOf = (rows, url) => (url && (rows || []).filter((r) => r.url === url || r.from === url)[0]) || null;
  function pdfLine(r) {
    const link = (rel, text) => h("a", { href: fileUrl(rel), target: "_blank", rel: "noopener", text: text, onclick: (e) => e.stopPropagation() });
    return h("div", { class: "note" }, "PDF read: " + (r.pages || "?") + (r.pages === 1 ? " page" : " pages") +
      (r.pages_without_text ? ", " + r.pages_without_text + " without text" : ""), r.file ? ["  ·  ", link(r.file, "copy")] : null,
      r.text ? ["  ·  ", link(r.text, "text")] : "  ·  " + (r.note || "no text taken from it"));
  }

  function span(seconds) {
    if (!seconds) return "";
    const m = Math.round(seconds / 60);
    return m < 1 ? Math.round(seconds) + " s" : m < 60 ? m + " min" : Math.floor(m / 60) + " h " + (m % 60) + " min";
  }
  const shown = (name) => ((S.list || []).filter((p) => p.name === name)[0] || {}).title || name;  // a project as the person named it
  function clock(epoch) { // the time of a day, with the date when it is not today
    const d = new Date(epoch * 1000), at = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
    return (d.toDateString() === new Date().toDateString() ? "" : (d.getMonth() + 1) + "/" + d.getDate() + " ") + at;
  }
  function money(usd) { return usd === null || usd === undefined ? "" : "$" + Number(usd).toFixed(2); }
  function cost(x) { return (x.cost_unknown || []).length ? (x.cost_usd ? money(x.cost_usd) + " + " : "") + "cost not known" : money(x.cost_usd); }
  function amount(v) { return v === null || v === undefined ? "?" : Number(v).toLocaleString("en-US"); }
  function join(parts) { return parts.filter(Boolean).join(" · "); }
  function chip(text, cls, attrs) { return h("span", Object.assign({ class: "chip " + (cls || ""), text: text }, attrs || {})); }
  function dot(status) { return h("span", { class: "dot " + (status || "idle"), title: status || "" }); }
  function basis(word) { return word ? h("span", { class: "basis " + word, text: word, title: BASIS[word] || null }) : null; }
  function short(version) { return version ? String(version).slice(0, 7) : ""; }
  const when = (t) => String(t || "").slice(0, 16).replace("T", " ");
  const none = (v) => v === null || v === undefined || v === "" || (Array.isArray(v) && !v.length);
  const who = (by) => (by === "agent" ? "the agent" : by === "person" ? "the person" : by + " in the person's place");
  function behind(x, moduleId) {
    const from = (x && x.from) || {}, m = moduleOf(moduleId) || {}, st = (S.P && S.P.stages) || {};
    const now = { input: ((S.P || {}).input || {}).version, concept: (moduleId && m.description_version) || (st.concept || {}).version, cad: (m.cad || {}).version,
      sim: (m.sim || {}).version, system: (st.system || {}).version };
    const names = { input: "request", concept: "concept", cad: "CAD", sim: "model", system: "scene" };
    return Object.keys(names).filter((k) => from[k] && now[k] && from[k] !== now[k]).map((k) => [names[k], short(from[k])]);
  }
  const MOVED = { tools: "the tools that make and judge it have changed", extensions: "an extension was switched on or off", system: "the system has changed",
    isaac: "the Isaac Sim result has changed", extension: "the extension has changed" };
  function staleChip(x, moduleId) {
    if (!x || !(x.stale || x.extension_stale)) return null;
    const why = behind(x, moduleId).map((b) => "the " + b[0] + " has changed (made from " + b[1] + ")").join("; ")
      || Object.keys(MOVED).filter((k) => (x.stale_why || []).concat(x.extension_stale ? ["extensions"] : []).includes(k)).map((k) => MOVED[k]).join("; ");
    return h("span", { class: "chip stale", text: "out of date", title: (why || "An earlier step has changed") + ": look at it again." });
  }
  const unverified = (x) => !!(x && x.verdict && x.verdict.made && !x.verdict.verified);
  function failedNote(st) {
    const said = st && st.status === "failed" ? st.said || [] : [];
    return said.length ? h("div", { class: "verdict" }, h("div", { class: "row wrap" }, dot("fail"), h("b", { text: "The last step failed" }),
      h("span", { class: "sub", text: "the last lines of its log:" })), h("ul", {}, said.map((t) => h("li", { text: t })))) : null;
  }
  function verdictNote(v) {
    if (!v) return null;
    const c = v.checks || {}, open = v.open || [], held = c.pass - (c.released || 0);
    return h("div", { class: "verdict" + (v.verified ? " ok" : "") },
      h("div", { class: "row wrap" }, dot(v.verified ? "pass" : c.fail ? "fail" : "made"), h("b", { text: v.verified ? "Verified" : v.made ? "Made, not verified" : "Not made" }),
        h("span", { class: "sub num", text: join([c.pass != null ? held + (held === 1 ? " check passes" : " checks pass") : "", c.released ? c.released + " flagged but dismissed by the review agent" : "", c.fail ? c.fail + " fail" : "",
          c.unknown ? c.unknown + " could not be told" : ""]) })),
      open.length > 4 ? h("details", {}, h("summary", { text: open.length + " points are open" }), h("ul", {}, open.map((t) => h("li", { text: t }))))
        : open.length ? h("ul", {}, open.map((t) => h("li", { text: t }))) : null);
  }
  // Checks that say the same of several requirements, together.
  const once = (checks) => [...(checks || []).reduce((m, c) => m.set(c.status + c.reason, (m.get(c.status + c.reason) || []).concat(c)), new Map()).values()];
  let decided = { key: "", rows: Promise.resolve([]) };
  function decisions() {
    const log = ((S.P || {}).decisions || {}).log, key = S.name + "|" + log + "|" + ((S.P || {}).updated || "");
    if (!log) return Promise.resolve([]);
    if (decided.key !== key) decided = { key: key, rows: readText(log).then((text) => text.split(/\r?\n/).filter(Boolean).map((line) => {
      try { return JSON.parse(line); } catch (e) { return null; } }).filter(Boolean)).catch(() => []) };
    return decided.rows;
  }
  const standIns = (rows, stageKey, moduleId, action) => {
    const out = [];
    (rows || []).forEach((d) => { if (d.stage === stageKey && (!moduleId || d.module === moduleId) && (!action || d.action === action) && d.by && d.by !== "person" && out.indexOf(d.by) < 0) out.push(d.by); });
    return out;
  };
  function standChip(stageKey, moduleId, actions) {
    const slot = h("span", {}), word = { accept: "accepted", fix: "fixed", submit: "sent", isaac_yes: "Isaac test asked for", isaac_no: "Isaac test declined" };
    decisions().then((rows) => {
      const d = rows.filter((x) => x.stage === stageKey && (x.module || null) === (moduleId || null) && (actions || ["accept", "fix", "submit"]).indexOf(x.action) >= 0).pop();
      if (d && d.by && d.by !== "person") slot.replaceWith(chip((word[d.action] || d.action) + " by " + d.by + (d.by_model ? " (" + d.by_model + ")" : "") + " in the person's place", "stale",
        { title: "No person did this. " + when(d.time) }));
    });
    return slot;
  }
  const agentChip = (x) => ((x || {}).agents || []).length ? chip(x.agents.join(" → "), "", { title: x.agents.length > 1 ? "The agent was changed during the work. Models are listed in the order they were used." : "Agent model used to create this" }) : null;
  function tally(rec) {
    const rows = ((rec && (rec.questions || (Array.isArray(rec) ? rec : []))) || []).filter((x) => x && typeof x === "object");
    const set = rows.filter((x) => x.changed || x.answered_by === "person"), looked = rows.filter((x) => set.indexOf(x) < 0 && x.seen);
    const alone = rows.filter((x) => set.indexOf(x) < 0 && !x.seen && x.answered_by === "unattended");
    const empty = rows.filter((x) => set.indexOf(x) < 0 && alone.indexOf(x) < 0 && (x.status === "skipped" || ("final" in x && none(x.final))));
    const unseen = rows.filter((x) => set.indexOf(x) < 0 && !x.seen && alone.indexOf(x) < 0 && empty.indexOf(x) < 0);
    return { rows: rows, set: set, looked: looked, alone: alone, unseen: unseen, empty: empty,
      unknown: rows.filter((x) => x.final === "unknown" || x.status === "unknown"), refused: rows.filter((x) => x.status === "rejected"),
      kept: rows.filter((x) => x.status === "kept"), demoted: (rec && rec.demoted) || [] };
  }
  async function openValues(sim) {
    if (sim.open) return ((await readJson(sim.open)) || {}).values || [];
    const get = (rel) => (rel ? readJson(rel).catch(() => null) : Promise.resolve(null)), out = [], last = {};
    const [never, rec, report] = await Promise.all([get(sim.never_asked || sim.deferred), get(sim.record), get(sim.report)]);
    tally(rec).rows.forEach((q) => { last[q.id] = q; });
    Object.keys(last).map((k) => last[k]).filter((q) => !q.changed && !q.seen && q.answered_by !== "person").forEach((q) => out.push({ what: q.id, value: q.final, question: q.id, text: q.question,
      state: q.final === "unknown" ? "unknown" : q.status === "rejected" ? "rejected" : q.status === "kept" ? "kept" : "unseen_proposal" }));
    ((never || {}).deferred || []).forEach((q) => out.push({ what: q.id, question: q.id, text: q.question, state: "never_asked" }));
    ((report || {}).pending || []).forEach((t) => {
      const m = /^joint (\S+): (.*)$/.exec(t), mine = m && out.filter((x) => x.used == null && x.what === "joints[" + m[1] + "].effort_velocity")[0];
      if (mine) mine.used = m[2];
      else if (!out.some((x) => x.what === t)) out.push(m ? { what: "joints[" + m[1] + "]", field: "force and speed", used: m[2], state: "unknown" } : { what: t, state: "unknown" });
    });
    ((report || {}).assumptions || []).forEach((t) => out.push({ what: t, state: "assumed" }));
    return out;
  }

  function notify(message) {
    const node = $("totals");
    node.textContent = message;
    node.classList.add("err");
    notify.until = Date.now() + 7000;
    clearTimeout(notify.t);
    notify.t = setTimeout(renderTop, 7050);
  }

  function settle(P) {
    const r = P && P.running, m = r && (P.modules || []).filter((x) => r.module ? x.id === r.module : (x[r.stage] || {}).status === "idle")[0];
    if (r && P.stages && P.stages[r.stage]) P.stages[r.stage].status = "running";
    if (m && m[r.stage]) m[r.stage].status = "running";
    return P;
  }
  function modules() { return (S.P && S.P.modules) || []; }
  function moduleOf(id) { return modules().filter((m) => m.id === id)[0] || null; }
  function stage(key) { return (S.P && S.P.stages && S.P.stages[key]) || { status: "idle" }; }
  function seatsOf(D) {
    const out = {};
    ((D && D.modules) || []).forEach((m) => (m.seats || []).forEach((s) => {
      const g = s.grid || [1, 1], p = s.pitch_mm || [0, 0];
      for (let j = 0; j < g[1]; j++) for (let i = 0; i < g[0]; i++) {
        out[g[0] * g[1] === 1 ? s.id : s.id + "." + ((s.first === "y" ? i * g[1] + j : j * g[0] + i) + 1)] = { module: m.id, seat: s.id, name: s.name, item: s.item,
          filled: !!s.filled, x: s.x + i * p[0] / 1000, y: s.y + j * p[1] / 1000, z: s.z };
      }
    }));
    return out;
  }
  function inputDone() { return !!S.input && REQUIRED.every((k) => (S.input.fields[k] || "").trim()); }
  function plans() {
    const P = S.P || {};
    return (P.entry === "cad" || P.entry === "photos") && (P.goal || "twin") === "twin";
  }
  function applies(key) {
    const entry = (S.P && S.P.entry) || "workflow";
    if (entry === "workflow") return true;
    if (key === "input") return false;
    if (key === "concept") return plans();
    if (key === "cad") return entry !== "cad" || modules().some((m) => m.cad && (m.cad.revise || m.cad.status !== "done"));
    return true;
  }
  function working() { return !!(S.job && S.job.running) || !!(S.P && S.P.running); }
  function busy() { return S.received ? true : working(); }
  function waitNote() {
    const r = S.job && S.job.running ? S.job : S.P && S.P.running;
    return r ? "Waits for " + join([r.stage, r.module]) + " to end" : "";
  }
  function todos() { return S.example || S.received ? [] : (S.P || {}).todos || []; }
  function todoFor(key, moduleId) {
    return todos().filter((t) => t.stage === key && (moduleId === undefined || !t.module || t.module === moduleId))[0] || null;
  }
  function waits(key, moduleId) { return todos().some((t) => t.stage === key && t.module === moduleId); }
  function held(t) {
    return !!t.request && t.stage === "concept" && ["cad", "sim"].some((k) => applies(k) && stage(k).status !== "done");
  }
  function plain(text) { return String(text || "").replace(/\s*\((?:(?:concept|cad|sim) [^)]*)?--[a-z-]+[^)]*\)/g, ""); }
  function spent() {
    let cost = 0;
    [stage("concept")].concat(modules().reduce((all, m) => all.concat([m.cad, m.sim]), [])).forEach((x) => { if (x && x.cost_usd != null) cost += x.cost_usd; });
    return cost;
  }
  function totals() {
    let seconds = 0, usd = null, unknown = [];
    const add = (x) => { if (!x) return; seconds += x.seconds || 0; unknown = unknown.concat(x.cost_unknown || []); if (x.cost_usd != null) usd = (usd || 0) + x.cost_usd; };
    add(stage("concept"));
    modules().forEach((m) => { add(m.cad); add(m.sim); });
    return join([span(seconds), cost({ cost_usd: usd, cost_unknown: unknown })]);
  }

  function reopened() {
    return !plans() && applies("concept") && stage("concept").status !== "done" && modules().some((m) => m.cad || m.sim);
  }
  async function run(stageKey, moduleId, args, more) {
    if (S.received) { notify("This project came in a file: it is for looking only."); return; }
    if (stageKey !== "concept" && reopened()) {
      notify("Stage 1 is open again: read the concept and accept it first.");
      return;
    }
    if ((stageKey === "system" || stageKey === "isaac") && plans() && stage("concept").status !== "done") {
      notify("The plan of the equipment (stage 1) is not accepted yet: the system reads it.");
      return;
    }
    if (stageKey === "system" && todos().some((t) => t.plan)) {
      notify("The motion steps of the plan are not in every model yet: see the " + (todos().some((t) => t.plan && t.kind !== "again") ? "note at stage 1." : "to-do of the module."));
      return;
    }
    if (stageKey === "concept" && !plans() && ["", "--retry"].indexOf((args || []).join(" ")) >= 0 && window.SHAPE_UI.robots && !(await window.SHAPE_UI.robots.choose())) return;
    if ((stageKey === "cad" || stageKey === "sim") && !moduleId && ["", "--retry"].indexOf((args || []).join(" ")) >= 0) {
      const n = stageKey === "cad" && !(args || []).length ? await askParallel() : parallelNow();
      if (!n) return;
      more = Object.assign({}, more || {}, { parallel: n });
    }
    try {
      S.job = await api("POST", "/api/p/" + S.name + "/run", Object.assign({ stage: stageKey, module: moduleId || null, args: args || [] }, more || {}));
      S.stamp = "";
      schedule(600);
      renderTop();
      return true;
    } catch (e) { notify(e.message); }
  }
  function parallelNow() {
    const n = Number(localStorage.getItem("shape.parallel"));
    return n >= 1 && n <= 16 ? n : S.parallel || 6;
  }
  function askParallel() {
    const dialog = $("dialog"), box = h("input", { type: "number", min: 1, max: 16, value: parallelNow(), "aria-label": "Modules at once" });
    return new Promise((done) => {
      const go = () => { const n = Math.round(Number(box.value)); if (!(n >= 1 && n <= 16)) return; localStorage.setItem("shape.parallel", String(n)); dialog.close(); done(n); };
      dialog.textContent = "";
      dialog.className = "";
      dialog.onclose = () => { dialog.onclose = null; done(null); };
      dialog.appendChild(h("div", { class: "stack" }, h("div", { class: "row" }, h("label", { class: "grow", text: "Modules at once" }), box),
        h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { text: "Cancel", onclick: () => dialog.close() }),
          h("button", { class: "primary", text: "Start", onclick: go }))));
      box.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
      dialog.showModal();
      box.select();
    });
  }
  const hours = (box) => Math.max(0, Math.min(168, Math.round(Number(box.value) || 0)));
  async function setAuto(change) {
    let helper = null;
    try { helper = JSON.parse(localStorage.getItem("shape.chat") || "{}").model || null; } catch (e) { helper = null; }
    if (change.on && helper && !change.model) change = Object.assign({}, change, { model: helper });
    const now = Object.assign({}, S.auto, change);
    if (now.on && now.cap_usd && S.agent && S.agent.priced === false && (change.on || change.cap_usd) && !(await sure("The price of " + S.agent.id + " is not known. Its cost is shown as \"cost not known\", so the cost limit cannot stop Autopilot. Go on?", "Go on"))) return renderTop();
    try {
      S.auto = await api("PUT", "/api/p/" + S.name + "/autopilot", Object.assign(change.on ? { parallel: parallelNow() } : {}, change));
      return true;
    } catch (e) { notify(e.message); } finally { renderTop(); }
  }
  function todoBar(key, moduleId, accept) {  // accept: what stands in the place of the Accept button
    const t = todoFor(key, moduleId);
    if (!t) return null;
    if (t.kind === "answers") {
      return h("div", { class: "row wrap" }, dot("waiting"), h("span", { class: "grow", text: plain(t.text) || "Review the proposed settings." }),
        S.view === "sim" ? null : h("button", { class: "primary", text: "Review", onclick: () => go("sim", t.module) }));
    }
    if (t.kind === "isaac") {
      return h("div", { class: "row wrap" }, dot("waiting"), h("span", { class: "grow", text: "The assets are made." }),
        S.view === "system" ? null : h("button", { class: "primary", text: "To the system", onclick: () => go("system") }));
    }
    if (t.kind === "checks") {
      return h("div", { class: "row wrap" }, dot("fail"), h("span", { class: "grow", text: plain(t.text) || "Some checks fail." }),
        (t.failed || []).length > 8 ? h("span", { class: "sub num", text: t.failed.length + " checks" }) : (t.failed || []).map((id) => chip(id, "id")),
        S.view === t.stage ? null : h("button", { text: "Look", onclick: () => { S.query = { tab: t.stage === "cad" ? "cautions" : "checks" }; go(t.stage, t.module, true); } }));
    }
    if (t.kind === "again") {
      return h("div", { class: "row wrap" }, dot("waiting"), h("span", { class: "grow", text: plain(t.text).replace(/\s*\(sim [^)]*\)\.?$/, ".") }),
        h("button", { class: "primary", text: "Try again", disabled: busy(), onclick: () => run("sim", t.module || moduleId) }));
    }
    if (t.kind === "takeback") {
      return h("div", { class: "row wrap" }, dot("fail"), h("span", { class: "grow", text: plain(t.text).replace(/\s*\(sim [^)]*\)/g, "") }),
        h("button", { text: "Start over", disabled: busy(), onclick: () => confirmThen(
          "Start the model of " + t.module + " over? What it made is moved aside; the answers of its sessions are given again.", "Start over",
          () => run("sim", t.module, ["--restart"])) }),
        h("button", { class: "primary", text: "Take back", disabled: busy(), title: "The model stands as it was before round " + (t.round || "") + "; send the words again after",
          onclick: () => run("sim", t.module || moduleId, ["--retry"]) }));
    }
    if (t.kind === "keep") {
      return h("div", { class: "row wrap" }, dot("waiting"), h("span", { class: "grow", text: plain(t.text).replace(/\s*\((concept|cad) [^)]*\)/g, "") }),
        h("button", { class: "primary", text: "Keep the CAD", disabled: busy(), title: "It comes back as it was and is checked against the concept as it is now",
          onclick: () => run("concept", null, ["--keep", t.module]) }));
    }
    if (t.kind === "revise") {
      return h("div", { class: "row wrap" }, dot("waiting"), h("span", { class: "grow", text: plain(t.text).replace(/\s*\(cad [^)]*\)/g, "") }),
        h("button", { text: "Take it as it is", disabled: busy(), onclick: () => run(key, t.module, ["--confirm"]) }),
        h("button", { class: "primary", text: "Revise", disabled: busy(), onclick: () => run(key, t.module) }));
    }
    if (t.kind === "resume") {
      return h("div", { class: "row wrap" }, dot("waiting"), h("span", { class: "grow", text: plain(t.text) }),
        moduleId || !t.module ? null : h("button", { text: "Start over", disabled: busy(), onclick: () => confirmThen(
          "Start " + t.module + " over from its beginning (its description, or the CAD that was given)? What the stopped session made is moved aside.", "Start over",
          () => run(key, t.module, ["--restart"])) }),
        h("button", { class: "primary", text: "Resume", disabled: busy(), onclick: () => run(key, t.module || moduleId, ["--retry"]) }));
    }
    const box = h("textarea", { rows: 2, placeholder: t.kind === "proceed" ? "Ask for a change (optional)" : t.kind === "review" ? "Ask for a change" : "Your reply",
      "data-change": asksChange(t) ? changeKey(key, t.module || moduleId) : null });
    const ask = asksChange(t) ? drafted(box, key, t.module || moduleId) : (text) => run(key, t.module || moduleId, ["--reply", text]);
    const send = () => typed(box, ask, asksChange(t) ? "writeFirst" : "replyFirst");
    return h("div", { class: "stack", style: "gap:8px;flex:1" },
      h("div", { class: "row" }, dot("waiting"), h("span", { text: (accept && accept.say) || plain(t.text) || (t.kind === "proceed" ? "Look at the result." : "The agent asks.") })),
      box,
      h("div", { class: "row" }, h("span", { class: "grow sub", text: waitNote() }),
        h("button", { text: asksChange(t) ? "Ask for the change" : "Send", disabled: busy(), onclick: send }),
        t.kind === "proceed" && key === "concept" && reopened() ? h("button", { text: "Accept, keep the CADs", disabled: busy(),
          title: "A module whose description changed keeps its CAD (the change does not touch what is drawn); its CAD is checked against the new concept",
          onclick: () => { forget(key, null); run(key, null, ["--proceed", "--keep", modules().filter((m) => m.cad).map((m) => m.id).join(",")]); } }) : null,
        t.kind === "proceed" ? accept || h("button", { class: "primary", text: "Accept", disabled: busy(),
          onclick: () => { forget(key, t.module || moduleId); run(key, t.module || moduleId, ["--proceed"]); } }) : null,
        t.kind === "review" && !t.request && !t.plan ? h("button", { class: "primary", text: "Accept as it is", disabled: busy(), title: "You looked at it again and accept it; no step runs",
          onclick: () => run(key, t.module || moduleId, ["--confirm"]) }) : null));
  }
  // A button that sends what is typed: while the box is empty, it says under the box what to write first.
  function typed(box, then, what) {
    const text = box.value.trim(), next = box.nextElementSibling;
    if (text) return then(text);
    if (!next || !next.classList.contains("write-first")) {
      const note = h("small", { class: "write-first", role: "alert", text: window.SHAPE_UI.chat.word(what || "writeFirst") });
      box.after(note);
      box.addEventListener("input", () => note.remove(), { once: true });
    }
    box.focus();
  }
  // A change can be asked for at any time, not only while a step waits: what was accepted opens again. The box stands on the page of
  // the stage (the concept, the CAD of a module, the finished model of a module) as long as the flow takes a change there.
  const CHANGE = { concept: "Stage 1 opens again. When you accept the new concept, the modules whose description changed are drawn again.",
    cad: "The CAD agent reopens and revises the CAD you accepted. Once you review and accept the changes, SHAPE updates or rebuilds the simulation model to match.",
    sim: "The agent that created this model starts a new round to revise and rebuild it.",
    extension: "An agent revises the scenes as you request, and the extension simulates them." };
  const changeKey = (key, moduleId) => key + (moduleId ? ":" + moduleId : "");
  // What was typed there stays when the page is drawn again (a step ends meanwhile), until it is sent.
  const drafts = JSON.parse(sessionStorage.getItem("shape.drafts") || "{}");
  window.addEventListener("pagehide", () => sessionStorage.setItem("shape.drafts", JSON.stringify(drafts)));
  function drafted(box, key, moduleId) {
    const k = S.name + "|" + changeKey(key, moduleId);
    const fit = () => { box.rows = Math.max(2, Math.min(8, box.value.split("\n").reduce((n, line) => n + Math.ceil((line.length || 1) / 80), 0))); };
    box.value = drafts[k] || "";
    fit();
    box.addEventListener("input", () => { drafts[k] = box.value; fit(); });
    return (text) => run(key, moduleId || null, (key === "extension" ? ["run"] : []).concat("--reply", text)).then((ok) => { if (ok) delete drafts[k]; return ok; });
  }
  const forget = (key, moduleId) => { delete drafts[S.name + "|" + changeKey(key, moduleId)]; };
  // Words written for the person into the change box of a page (the helper does this): they stand there when the page opens.
  function draft(key, moduleId, text) {
    const k = S.name + "|" + changeKey(key, moduleId), was = drafts[k] || "", box = changeBox(key, moduleId);
    drafts[k] = text;
    if (box) { box.value = text; box.dispatchEvent(new Event("input", { bubbles: true })); }
    return was;
  }
  const changeBox = (key, moduleId) => $("view").querySelector('textarea[data-change="' + changeKey(key, moduleId) + '"]');
  const bomUrl = (moduleId) => "/api/p/" + encodeURIComponent(S.name) + "/bom.xlsx?lang=" + document.documentElement.lang + (moduleId ? "&module=" + moduleId : "");
  // The reply to a step that waits to be accepted or looked at again is a change of it: its bar has the box.
  const asksChange = (t) => !!t && (t.kind === "proceed" || t.kind === "review");
  // "waits": the bar of the waiting step takes the change; "accepted": it is accepted and the flow opens it again for a change.
  function canChange(key, moduleId) {
    if (!S.P || S.example || S.received) return null;
    if (key === "extension") return stage("system").status === "done" && !stage("system").stale && (S.P.extensions || []).some((x) => x.id === moduleId && x.plan && ["done", "failed"].includes(x.status)) ? "accepted" : null;
    const t = todoFor(key, moduleId || undefined), m = moduleId ? moduleOf(moduleId) : null, x = moduleId ? (m || {})[key] : stage(key);
    if (asksChange(t)) return "waits";
    if ((t && t.kind === "reply") || !x || x.status !== "done") return null;
    if (key === "concept") return x.design ? "accepted" : null;
    if (key === "cad") return m.needs_cad && x.step && m.folder && x.step.indexOf(m.folder + "/cad/") !== 0 ? "accepted" : null;
    return key === "sim" && !(m.static && !(x.record || x.kinematics)) ? "accepted" : null;
  }
  function changes() {
    const out = canChange("concept") ? [{ stage: "concept", module: null }] : [];
    ["cad", "sim"].forEach((k) => modules().forEach((m) => { if (canChange(k, m.id)) out.push({ stage: k, module: m.id }); }));
    return out;
  }
  function changeBar(key, moduleId) {
    if (canChange(key, moduleId) !== "accepted") return null;
    const box = h("textarea", { rows: 2, placeholder: "Ask for a change", "data-change": changeKey(key, moduleId) });
    const ask = h("button", { text: "Ask for the change", disabled: busy(), title: busy() ? waitNote() : "", onclick: () => typed(box, send) });
    const send = drafted(box, key, moduleId);
    return h("div", { class: "stack change", style: "gap:6px;flex:1" }, box,
      h("div", { class: "row" }, h("span", { class: "grow sub", text: waitNote() || CHANGE[key] }), ask));
  }
  function changeConcept(start, title) {
    const dialog = $("dialog"), box = h("textarea", { rows: 4, placeholder: "What should change", value: typeof start === "string" ? start : "" });
    dialog.textContent = "";
    dialog.className = "";
    dialog.appendChild(h("div", { class: "stack" }, h("h3", { text: typeof title === "string" ? title : "Ask for a change of the concept" }),
      h("p", { class: "sub", text: "Stage 1 opens again. When you accept the new concept, the modules whose description changed are drawn again." }), box,
      h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { text: "Cancel", onclick: () => dialog.close() }),
        h("button", { class: "primary", text: "Ask", onclick: () => typed(box, (text) => { dialog.close(); run("concept", null, ["--reply", text]); }) }))));
    dialog.showModal();
  }
  function runButton(key, moduleId, status, label) {
    if (status === "running") return h("span", { class: "row sub" }, h("span", { class: "spin" }), "running");
    if (status === "failed" && moduleId && (todoFor(key, moduleId) || {}).kind === "resume") return null;
    if (status === "failed") return h("button", { text: "Retry", disabled: busy(), onclick: () => run(key, moduleId, ["--retry"]) });
    if (status === "idle" || !status) return h("button", { class: "primary", text: label, disabled: busy(), onclick: () => run(key, moduleId) });
    return null;
  }

  function renderTop() {
    const select = $("project");
    select.textContent = "";
    if (!S.list.length || !S.name) select.appendChild(h("option", { text: window.SHAPE_UI.words.ko(S.list.length ? "Pick a project" : "No project"), value: "" }));
    S.list.forEach((p) => select.appendChild(h("option", { value: p.name, text: (p.title || p.name) + (p.todo && !p.example && !p.received ? "  •" : "") })));
    select.value = S.name || "";
    const tag = $("example");
    tag.hidden = !(S.name && (S.example || S.received));
    tag.textContent = S.received ? "Received · look only" : "Example";
    tag.title = S.received ? join([S.received.title, S.received.file, S.received.opened ? "opened " + S.received.opened.slice(0, 16).replace("T", " ") : ""])
      + ". Nothing in it runs on this computer." + (S.received.summary ? "\n" + S.received.summary : "")
      + ((S.received.not_opened || []).length ? "\nLeft in the file, because agents or the desktop read them by themselves: " + S.received.not_opened.join(", ") : "")
      + "\nClick to see which parts use placeholders."
      : "A finished example: look around, or press New to start your own";
    tag.style.cursor = S.received ? "pointer" : "";
    $("open").hidden = !S.share;
    $("tutorial").hidden = !!window.SHAPE_UI.practice;
    $("share").hidden = !(S.share && S.name);
    $("excerpt").hidden = !(S.excerpt && S.name && !S.received);
    const ap = $("autopilot");
    const on = !!(S.auto && S.auto.on);
    ap.hidden = !(S.name && S.auto) || (!on && S.example);
    ap.classList.toggle("on", on);
    ap.title = on ? (S.auto.once ? "One round of fixes and checks is under way: click to stop it" : "The autopilot is on: click to turn it off") : "Let SHAPE take every step by itself, from where the work is now";
    ap.textContent = S.auto && S.auto.on ? (S.auto.once ? "One round of fixes" : "Autopilot " + (S.auto.used || 0) + "/" + S.auto.cycles) + (S.auto.until ? ", waits until " + clock(S.auto.until) : S.auto.cad_until ? ", waits for CAD files until " + clock(S.auto.cad_until) : "") : "Autopilot off";
    const job = $("job"), j = S.job || {}, r = S.P && S.P.running;
    const del = $("delete"), here = !!(r || (j.running && j.project === S.name));
    del.hidden = !(S.remove && S.name);
    del.disabled = here;
    del.title = here ? "A command is running in this project" : "Delete this project";
    const failed = !j.running && j.project === S.name && j.exit != null && (j.exit !== 0 || (j.result && j.result.ok === false));
    job.hidden = !(j.running || r || failed);
    job.textContent = "";
    if (j.running || r) {
      const what = j.running ? j : r;
      job.appendChild(h("span", { class: "spin" }));
      job.appendChild(document.createTextNode(join([j.running && j.project !== S.name ? shown(j.project) : "", what.stage, what.module, r && r.paused ? "paused" : ""])));
      job.classList.remove("err");
    } else if (failed) {
      const taken = (j.tail || []).some((line) => line.indexOf("Another run is in progress") >= 0);
      job.appendChild(document.createTextNode(taken ? "Another run is in progress: try again when it ends"
        : "failed: " + ((j.result && j.result.message) || j.stage)));
      job.classList.add("err");
    }
    const node = $("totals");
    if (!(Date.now() < notify.until)) {
      node.classList.remove("err");
      node.textContent = S.flow ? totals() : "flow/run.py not found";
    }
    drawMachine();
    document.querySelectorAll(".live-line").forEach(fillLive);
    if (!$("monitor").hidden) drawMonitor();
    if (!$("log").hidden) renderLog();
  }
  const ago = (s) => (s < 60 ? "just now" : span(s) + " ago");
  const low = (m) => m.low;
  function machineText(m, long) {
    return long ? "Memory " + m.used_gb + " of " + m.total_gb + " GB in use, " + m.free_gb + " GB free · CPU " + m.cpu + "%"
      : "Memory " + m.used_gb + "/" + m.total_gb + " GB · " + m.free_gb + " free · CPU " + m.cpu + "%";
  }
  function drawMachine() {
    const node = $("machine"), m = S.machine;
    node.hidden = !m;
    if (!m) return;
    node.textContent = machineText(m);
    node.classList.toggle("live-warn", low(m));
    node.title = "This computer: memory in use of the total, free memory and CPU load. A run starts once " + m.need_gb + " GB is free (it waits at most 30 min)"
      + (low(m) ? ": close other programs." : ".");
  }
  function phaseWords(x) { return x.what + (x.total ? " (" + (x.done || 0) + " of " + x.total + (x.unit ? " " + x.unit : "") + ")" : ""); }
  function sessionWords(s) {
    const L = S.live || {}, quiet = s.quiet_s || 0, busy = s.busy ? s.busy.what + ": " + s.busy.min + " min, CPU " + s.busy.cpu + "%" : null;
    return { line: join([span(s.elapsed_s) || "0 s", "last activity " + ago(quiet), (quiet >= 60 && busy) || (s.steps || []).slice(-1)[0]]),
      busy: busy, warn: quiet < (L.quiet_min || 15) * 60 ? null : busy ? "No new step for " + span(quiet) + "; a program it started is working, so the session goes on."
        : "No activity for " + span(quiet) + "; the session stops itself after " + (L.stall_min || 90) + " min." };
  }
  function liveOf(moduleId) {
    const rows = (S.live || {}).running || [];
    return rows.filter((x) => (moduleId ? x.module === moduleId : !x.module))[0] || (moduleId ? null : rows[0]) || null;
  }
  function liveLine(moduleId) {
    const node = h("div", { class: "live-line" });
    node.dataset.module = moduleId || "";
    fillLive(node);
    return node;
  }
  function fillLive(node) {
    const x = liveOf(node.dataset.module || null), said = x && x.session ? sessionWords(x.session) : null;
    node.textContent = "";
    if (!x) return;
    node.appendChild(h("div", { class: "row wrap" }, h("span", { text: said ? said.line : join([phaseWords(x), span(x.age_s)]) }),
      h("button", { class: "ghost", text: "Monitor", onclick: (e) => { e.stopPropagation(); showMonitor(true); } })));
    if (said && said.warn) node.appendChild(h("div", { class: "live-warn", text: said.warn }));
  }
  function showMonitor(on) {
    $("monitor").hidden = !on;
    localStorage.setItem("shape.monitor", on ? "1" : "");
    if (on) drawMonitor();
  }
  function drawMonitor() {
    const body = $("monitor-body"), rows = (S.live || {}).running || [], m = S.machine, j = S.job || {};
    body.textContent = "";
    if (m) body.appendChild(h("div", { class: "row wrap" + (low(m) ? " live-warn" : "") }, h("b", { text: "This computer" }), h("span", { class: "num", text: machineText(m, true) })));
    rows.forEach((x) => {
      const s = x.session, said = s ? sessionWords(s) : null;
      body.appendChild(h("div", { class: "mon-item" },
        h("div", { class: "row" }, h("span", { class: "spin" }), x.module ? chip(x.module, "id") : null, h("span", { class: "grow", text: phaseWords(x) }),
          h("span", { class: "sub num", text: span(x.age_s) })),
        x.usual ? h("div", { class: x.usual.ran_s > 2 * x.usual.seconds ? "live-warn num" : "sub num", title: x.usual.example ? "As in the example that comes with SHAPE" : "The median of " + x.usual.n + " finished on this computer",
          text: "Usually " + span(x.usual.seconds) + ", " + (span(x.usual.ran_s) || "0 s") + " so far" }) : null,
        s ? h("div", { class: "sub", text: "Agent session " + (s.tag || "") + ": " + join([span(s.elapsed_s) || "0 s", "last activity " + ago(s.quiet_s || 0)]) }) : null,
        said && said.busy ? h("div", { class: "sub", text: "Running " + said.busy }) : null,
        said && said.warn ? h("div", { class: "live-warn", text: said.warn }) : null,
        s && (s.steps || []).length ? h("ul", { class: "mon-steps" }, s.steps.slice().reverse().map((t) => h("li", { text: t }))) : null));
    });
    if (!rows.length) {
      const here = (j.running && j.project === S.name) || !!(S.P && S.P.running);
      const last = here ? (j.tail || []).filter((t) => t.trim() && t.trim()[0] !== "{").slice(-1)[0] : null;
      body.appendChild(h("p", { class: "sub", text: here ? "The flow is working" + (last ? ": " + last.trim() : ".") : S.name ? "Nothing runs in this project now." : "No project is open." }));
    }
  }
  let logFile = null;
  function showLog(rel) {
    logFile = rel || null;
    $("log").hidden = false;
    renderLog();
  }
  function confirmThen(text, label, then) {
    const dialog = $("dialog");
    dialog.textContent = "";
    dialog.className = "";
    dialog.appendChild(h("div", { class: "stack" }, h("p", { text: text }), h("div", { class: "row" }, h("span", { class: "grow" }),
      h("button", { text: "Cancel", onclick: () => dialog.close() }),
      h("button", { class: "primary", text: label, onclick: () => { dialog.close(); then(); } }))));
    dialog.showModal();
  }
  function sure(text, label) {
    return new Promise((done) => {
      confirmThen(text, label, () => done(true));
      $("dialog").addEventListener("close", () => done(false), { once: true });
    });
  }
  function removeProject() {
    const name = S.name;
    confirmThen("Delete " + shown(name) + "? Its folder moves to _deleted in the projects folder. Nothing is erased.", "Delete", async () => {
      try {
        await api("DELETE", "/api/p/" + name);
        S.name = null;
        await loadList();
        open((S.list[0] || {}).name || null);
      } catch (e) { notify(e.message); }
    });
  }
  async function renderLog() {
    const j = S.job || {}, r = S.P && S.P.running;
    let lines = j.tail || [];
    const file = logFile || (!j.running && r && r.log) || null;
    if (file) lines = (await api("GET", fileUrl(file) + "?tail=120").catch(() => ({ lines: [] }))).lines;
    $("log-title").textContent = file ? file.split("/").slice(-2).join("/") : "Log";
    const pre = $("log-text"), bottom = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 8;
    pre.textContent = lines.join("\n") || "Nothing yet.";
    if (bottom) pre.scrollTop = pre.scrollHeight;
    $("stop").hidden = !j.running || !!logFile;
    $("pause").hidden = !r || !!logFile;
    $("pause").textContent = r && r.paused ? "Resume" : "Pause";
    $("pause").title = r && r.paused ? "Paused since " + String(r.paused.asked || "").replace("T", " ").slice(0, 16) + ": go on from where it stopped"
      : "An agent session or a build stops within seconds and keeps what it made; another step ends first. The time until Resume is not counted";
  }
  function renderRail() {
    const rail = $("rail");
    rail.textContent = "";
    STAGES.forEach(([key, name], i) => {
      let status, count = "", note = "";
      if (!S.P || !applies(key)) status = "idle";
      else if (key === "input") status = inputDone() ? "done" : "idle";
      else {
        const st = stage(key);
        status = todos().some((t) => t.stage === key && !held(t)) ? "waiting" : st.status === "done" && unverified(st) ? "made" : st.status || "idle";
        const of = key === "cad" ? modules().filter((m) => m.needs_cad) : key === "sim" ? modules().filter((m) => m.sim) : [];
        const done = of.filter((m) => (m[key] || {}).status === "done").length;
        count = of.length ? done + "/" + of.length : "";
        note = join([span(st.seconds), cost(st)]);
      }
      rail.appendChild(h("button", { class: status + (S.view === key ? " on" : ""), disabled: !S.P || !applies(key),
        title: status === "made" || (status === "waiting" && unverified(stage(key))) ? "Made, not verified: " + ((stage(key).verdict.open || []).join("; ") || "a check did not pass") : null,
        "aria-current": S.view === key ? "step" : null, onclick: () => go(key) },
        h("span", { class: "n", text: status === "done" ? "✓" : String(i + 1) }),
        h("span", { class: "name", text: name }),
        h("span", { class: "state" }, join([STATE_WORD[status], count]) || "\u00a0", note ? h("span", { class: "note-more", text: " \u00b7 " + note }) : null)));
    });
  }
  function stageOptions() {
    const cam = (S.query.cam || "").split(",").map(parseFloat);
    const out = { labels: S.query.labels !== "0", alone: S.query.alone === "1", zoom: parseFloat(S.query.zoom) || 1 };
    if (cam.length === 2 && cam.every((v) => !Number.isNaN(v))) {
      const az = cam[0] * Math.PI / 180, el = cam[1] * Math.PI / 180;
      out.dir = [Math.cos(el) * Math.cos(az), Math.cos(el) * Math.sin(az), Math.sin(el)];
    }
    if (/^[0-9a-f]{6}$/i.test(S.query.bg || "")) out.background = parseInt(S.query.bg, 16);
    return out;
  }
  function ready() { document.documentElement.dataset.ready = S.view; }
  const unmet = () => !localStorage.getItem("shape.chat.seen");
  function mount() {
    if (mounted && mounted.dispose) mounted.dispose();
    mounted = null;
    stale = false;
    delete document.documentElement.dataset.ready;
    document.documentElement.classList.toggle("figure", S.query.figure === "1");
    const host = $("view");
    host.textContent = "";
    host.className = "";
    if (!S.P && S.view !== "library") {
      if (unmet()) { host.className = "blank"; return; }
      host.appendChild(h("div", { class: "empty" }, h("div", { class: "stack", style: "align-items:center;gap:16px" },
        h("p", { text: S.list.length ? "Pick a project above, or start a new one." : "What would you like to do?" }), startCards(newProject))));
      return ready();
    }
    mounted = (views[S.view] || views.input)(host) || {};
    if (!mounted.update) ready();
  }
  function suggest() {
    if (todos().length && todos()[0].stage) return todos()[0].stage;
    const order = ["system", "sim", "cad", "concept"];
    for (let i = 0; i < order.length; i++) if (applies(order[i]) && stage(order[i]).status !== "idle") return order[i];
    return applies("input") ? "input" : applies("concept") ? "concept" : applies("cad") ? "cad" : "sim";
  }
  function setHash() {
    const query = new URLSearchParams(S.query).toString();
    history.replaceState(null, "", "#/" + [S.name, S.view, S.module].filter(Boolean).join("/") + (query ? "?" + query : ""));
  }
  function go(view, moduleId, keep) {
    S.view = view;
    S.module = moduleId || null;
    if (!keep) S.query = {};
    setHash();
    renderRail();
    mount();
  }

  async function loadList() {
    const data = await api("GET", "/api/projects");
    S.list = data.projects;
    S.job = data.job;
    S.flow = data.flow;
    S.remove = data.remove;
    S.share = !!data.share;
    S.excerpt = !!data.excerpt;
    const brand = document.querySelector("#top .brand");
    if (data.hub && brand.tagName !== "A") brand.replaceWith(h("a", { class: "brand", href: data.hub, title: "All workspaces" }, "SHAPE", h("span", { class: "home", text: "Dashboard" })));
    S.hub = data.hub || null;
    S.parallel = data.parallel || 6;
    S.machine = data.machine || null;
  }
  async function refresh() {
    if (!S.name) { await loadList(); renderTop(); return; }
    let data;
    polls += 1;
    const fresh = working() || polls % 4 === 0 ? "?fresh" : "";
    try { data = await api("GET", "/api/p/" + S.name + fresh); } catch (e) { notify(e.message); return; }
    const was = S.job && S.job.running;
    S.P = settle(data.project);
    S.input = data.input;
    S.job = data.job;
    S.example = !!data.example;
    S.received = data.received || null;
    S.auto = data.autopilot || null;
    S.did = data.did || [];
    S.machine = data.machine || null;
    S.live = data.live || null;
    S.agent = data.agent || null;
    S.extensions = data.extensions || null;
    const stamp = stampOf();
    const changed = stamp !== S.stamp;
    S.stamp = stamp;
    renderTop();
    if (!changed) return;
    renderRail();
    if (was && !S.job.running) loadList().then(renderTop);
    const typing = document.activeElement && $("view").contains(document.activeElement) &&
      /^(TEXTAREA|INPUT)$/.test(document.activeElement.tagName);
    if (mounted && typing) stale = true;
    else if (mounted && mounted.update) mounted.update();
    else mount();
  }
  function stampOf() {
    return JSON.stringify([todos(), S.P.running, S.P.stages, modules().map((m) => [m.id, m.cad, m.sim]), S.job.running, S.job.exit, (S.P.requirements || {}).rows, S.extensions, S.P.extensions]);
  }
  function schedule(ms) {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      await refresh();
      schedule(working() ? 1500 : 8000);
    }, ms);
  }
  async function open(name, view, moduleId) {
    S.name = name;
    S.live = null;
    S.P = null;
    S.example = false;
    S.received = null;
    S.auto = null;
    S.did = [];
    S.stamp = "";
    if (name) {
      try {
        const data = await api("GET", "/api/p/" + name);  // as it was written last; the next look works the state out anew, which takes seconds
        polls = 3;
        S.P = settle(data.project); S.input = data.input; S.job = data.job; S.example = !!data.example; S.received = data.received || null; S.auto = data.autopilot || null; S.did = data.did || [];
        S.machine = data.machine || null; S.live = data.live || null; S.agent = data.agent || null; S.extensions = data.extensions || null;
        S.stamp = stampOf();
        await window.SHAPE_UI.words.load(name);
      } catch (e) { notify(e.message); S.name = null; }
    }
    renderTop();
    go(view && views[view] && applies(view) ? view : suggest(), moduleId, true);
    schedule(200);
  }

  function openShape() {
    const pick = h("input", { type: "file", accept: ".shape" });
    pick.addEventListener("change", () => {
      const file = pick.files[0];
      if (!file) return;
      const dialog = $("dialog"), said = h("p", { text: "Opening " + file.name + " …" }), call = new XMLHttpRequest();
      let done = false;
      dialog.textContent = "";
      dialog.className = "";
      dialog.onclose = () => { dialog.onclose = null; if (!done) call.abort(); };
      const ok = h("button", { text: "Cancel", onclick: () => dialog.close() });
      dialog.appendChild(h("div", { class: "stack" }, said, h("div", { class: "row" }, h("span", { class: "grow" }), ok)));
      call.upload.onprogress = (e) => { if (e.lengthComputable) said.textContent = e.loaded < e.total ? "Opening " + file.name + " … " + Math.round(100 * e.loaded / e.total) + " %" : "Checking every file …"; };
      call.onload = async () => {
        done = true;
        let data = {};
        try { data = JSON.parse(call.responseText); } catch (e) { data = {}; }
        if (call.status !== 200) { said.className = "err"; said.textContent = data.error || "The file could not be opened."; ok.textContent = "Close"; return; }
        dialog.close();
        await loadList();
        await open(data.name);
        if (window.SHAPE_UI.placeholders) window.SHAPE_UI.placeholders.show(data.name, true);
      };
      call.onerror = () => { done = true; said.className = "err"; said.textContent = "The file could not be opened."; ok.textContent = "Close"; };
      call.open("POST", "/api/open?name=" + encodeURIComponent(file.name));
      call.send(file);
      dialog.showModal();
    });
    pick.click();
  }
  function saveShape() {
    const dialog = $("dialog"), project = S.name, at = "/api/p/" + encodeURIComponent(project) + "/bundle", mb = (v) => (v >= 1e9 ? (v / 1e9).toFixed(2) + " GB" : (v / 1e6).toFixed(1) + " MB");
    const title = h("input", { type: "text", value: project, maxlength: 200 }), summary = h("textarea", { rows: 3, maxlength: 4000 });
    const words = h("input", { type: "text", placeholder: "e.g. your institute, a partner, a person" }), error = h("p", { class: "err" });
    const body = h("div", { class: "stack" }), costs = h("input", { type: "checkbox" }), emails = h("input", { type: "checkbox", checked: true });
    const outs = h("div", { class: "stack", hidden: true });
    let id = null, parts = null;
    api("GET", "/api/p/" + encodeURIComponent(project) + "/parts").then((r) => { // the parts that may not be shared, ticked; the person adds or takes away
      parts = (r.parts || []).map((p) => Object.assign({}, p, { on: !!p.auto, shown: !!p.auto }));
      const list = h("div", { class: "stack parts-out" }), add = h("select", { "aria-label": "Add a part" });
      const draw = () => {
        list.textContent = "";
        add.textContent = "";
        add.appendChild(h("option", { value: "", text: "Add a part …" }));
        const shown = parts.filter((p) => p.shown);
        if (!shown.length) list.appendChild(h("p", { class: "sub", text: "None: no part is marked as not for sharing." }));
        shown.forEach((p) => {
          const tick = h("input", { type: "checkbox", checked: p.on, onchange: () => { p.on = tick.checked; } });
          list.appendChild(h("label", { class: "row" }, tick, h("span", { class: "grow" }, h("span", { text: p.id + " · " + p.name }),
            h("div", { class: "sub", text: join([p.maker, p.why || "added by you"]) }))));
        });
        parts.forEach((p, n) => { if (!p.shown) add.appendChild(h("option", { value: String(n), text: p.id + " · " + p.name })); });
        add.hidden = !parts.some((p) => !p.shown);
      };
      add.addEventListener("change", () => { const p = parts[+add.value]; if (add.value && p) { p.shown = p.on = true; draw(); } });
      draw();
      outs.append(h("b", { text: "Parts left out" }), h("p", { class: "sub", text: "These parts stay on this computer. An agent draws a simple placeholder matching each part's dimensions, "
        + "so you can still see the layout and motion. If it can't draw a placeholder, SHAPE uses a box." }), list, add);
      outs.hidden = !parts.length;
    }).catch(() => {});
    dialog.textContent = "";
    dialog.className = "";
    dialog.onclose = () => { dialog.onclose = null; if (id) api("POST", at, { id: id }).catch(() => {}); };
    const check = h("button", { type: "submit", class: "primary", text: "Next" });
    const form = h("form", {}, h("h3", { text: "Save as .shape" }), h("label", { class: "stack" }, "Title", title), h("label", { class: "stack" }, "Summary (optional)", summary),
      h("label", { class: "stack" }, "Names to look for before you send it (optional)", words),
      h("label", { class: "row" }, emails, h("span", { text: "Hide email addresses" })),
      h("label", { class: "row" }, costs, h("span", { text: "Leave out what it cost to make (questions and answers stay)" })), outs, error,
      h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { type: "button", text: "Cancel", onclick: () => dialog.close() }), check));
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      check.disabled = true;
      check.textContent = "Packing …";
      error.textContent = "";
      const drawing = parts && parts.some((p) => p.on);
      const slow = setTimeout(() => { check.textContent = drawing ? "Drawing placeholders and preparing the file. This takes a few minutes." : "Packing … a large project takes a few minutes"; }, 8000);
      try {
        const r = await api("POST", at, { title: title.value, summary: summary.value, words: words.value, costs: !costs.checked, emails: emails.checked,
          private: parts ? parts.filter((p) => p.on).map((p) => ({ module: p.module, model: p.model, part: p.part })) : undefined });
        id = r.id;
        if (!dialog.open) { api("POST", at, { id: id }).catch(() => {}); return; }
        const word = { "made again or old": "folders that are old or made again", "third party": "folders with files that others made", "log or local setting": "logs and settings of this computer", link: "links", hidden: "hidden files", "read by agents or the desktop by itself": "files that agents or the desktop read by themselves",
          "holds a part that may not be shared": "files with parts that may not be shared", "holds a part that may not be shared, which could not be told apart in it": "pages in which such a part could not be replaced" };
        const out = Object.keys(r.left_out).map((k) => r.left_out[k] + " " + (word[k] || k));
        body.textContent = "";
        body.appendChild(h("h3", { text: "Save as .shape" }));
        body.appendChild(h("p", { text: r.files + " files, " + mb(r.raw) + ", " + mb(r.size) + " as one file." }));
        if (out.length) body.appendChild(h("p", { class: "sub", text: "Left out: " + out.join(", ") + "." }));
        const held = r.private || [], names = (list) => list.slice(0, 6).map((p) => p.name).join(", ") + (list.length > 6 ? ", …" : "");
        const drawn = held.filter((p) => p.as === "placeholder"), boxed = held.filter((p) => p.as === "box"), gone = held.filter((p) => p.as === "left out");
        if (drawn.length) body.appendChild(h("p", { text: (drawn.length === 1 ? "1 part is shown as a placeholder" : drawn.length + " parts are shown as placeholders") + " in the file (" + names(drawn) + ")." }));
        if (boxed.length) body.appendChild(h("p", { text: (boxed.length === 1 ? "The file uses a box for 1 part (" + names(boxed) + ") because SHAPE couldn't draw a placeholder for it."
          : "The file uses boxes for " + boxed.length + " parts (" + names(boxed) + ") because SHAPE couldn't draw placeholders for them.") }));
        if (boxed.length && (r.placeholders || {}).error) body.appendChild(h("p", { class: "sub", text: "Something went wrong. " + r.placeholders.error }));
        if (gone.length) body.appendChild(h("p", { text: "The file excludes " + (gone.length === 1 ? "1 part" : gone.length + " parts") + " (" + names(gone) + ") and the pages that show " + (gone.length === 1 ? "it" : "them") + "." }));
        const robots = (r.private_because || []).filter((x) => x.kind === "robot").map((x) => x.robot);
        if (robots.length) body.appendChild(h("p", { class: "err", text: "Keep this file private. The manufacturer's robot files (" + robots.join(", ")
          + ") come with no licence that permits public sharing, so you cannot share this project file publicly." }));
        const hid = Object.keys(r.hidden).map((k) => r.hidden[k] + " " + k).concat(r.accounts ? ["the names of " + r.accounts + " account" + (r.accounts > 1 ? "s" : "")] : []);
        if (hid.length) body.appendChild(h("p", { text: "Hidden in the file: " + hid.join(", ") + ". Your project stays as it is." }));
        body.appendChild(r.look.length ? h("div", { class: "stack" }, h("b", { text: "Look at these before you send it" }), r.look.map((x) => h("div", {},
          h("span", { class: /key|password/.test(x.what) ? "err" : "", text: x.what.replace(/^word /, "name ") + ": " + x.count + " in " + x.files + (x.files > 1 ? " files" : " file") }),
          h("div", { class: "sub", text: join([x.examples.join(", "), x.where.join(", ")]) }))))
          : h("p", { text: "Nothing is left to look at: no key, password, folder or account of a computer" + (words.value.trim() ? " and no name from your list" : "") + " was found." }));
        body.appendChild(h("p", { class: "sub", text: "Whoever gets the file can read everything in it, your answers too." }));
        body.appendChild(h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { text: "Cancel", onclick: () => dialog.close() }),
          h("button", { class: "primary", text: "Save to Downloads", onclick: async () => {
            const was = id;
            id = null;
            try {
              const made = await api("POST", at, { id: was, save: true });
              body.textContent = "";
              body.appendChild(h("p", { text: "Saved: " + made.file }));
              body.appendChild(h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { text: "Open the folder", onclick: () => api("POST", "/api/downloads").catch((e2) => notify(e2.message)) }),
                h("button", { class: "primary", text: "Done", onclick: () => dialog.close() })));
            } catch (e2) { body.appendChild(h("p", { class: "err", text: e2.message })); }
          } })));
        form.replaceWith(body);
      } catch (e2) { error.textContent = e2.message; check.disabled = false; check.textContent = "Next"; } finally { clearTimeout(slow); }
    });
    dialog.appendChild(form);
    dialog.showModal();
    title.select();
  }
  function startCards(pick) {
    const card = (goal, title, text, path) => h("button", { class: "start", type: "button", onclick: () => pick(goal) },
      h("b", { text: title }), h("span", { text: text }), h("small", { text: path }));
    return h("div", { class: "starts" },
      card("build", "Build a new SDL", "Design the hardware from an experimental workflow or an idea.",
        "Request → concept → detailed CAD → review → simulation assets"),
      card("twin", "Turn an existing SDL into simulation assets", "Prepare equipment you already have for use in a digital twin.",
        "Your CAD, or photos, sketches and a description → review → simulation assets"),
      S.share ? h("button", { class: "start", type: "button", onclick: () => { if ($("dialog").open) $("dialog").close(); openShape(); } }, h("b", { text: "Open a .shape file" }),
        h("span", { text: "Look at a project that someone sent you." }), h("small", { text: "File → a project for looking only" })) : null);
  }
  function newProject(goal) {
    const dialog = $("dialog");
    dialog.textContent = "";
    dialog.className = "wide";
    if (goal !== "build" && goal !== "twin") {
      dialog.appendChild(h("div", { class: "stack" }, h("h3", { text: "New project" }), startCards(newProject),
        h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { type: "button", text: "Cancel", onclick: () => dialog.close() }))));
      if (!dialog.open) dialog.showModal();
      return;
    }
    const twin = goal === "twin";
    const name = h("input", { type: "text", placeholder: "e.g. Slurry line 1", required: true, maxlength: 80 });
    const model = h("select", { "aria-label": "Agent" }, h("option", { value: "claude-opus-5-5", text: "Claude Opus 5.5" }));
    const modelNote = h("small", { class: "sub", text: "Larger models are more accurate but take longer and cost more. Choose a model that suits the size of your project." });
    api("GET", "/api/models").then((r) => {
      model.textContent = "";
      const makers = ["Anthropic", "OpenAI"].concat((r.models || []).filter((x) => x.local).map((x) => x.maker));
      makers.filter((m, i) => makers.indexOf(m) === i).forEach((maker) => {
        const rows = (r.models || []).filter((x) => x.maker === maker);
        if (!rows.length) return;
        const label = maker === "Anthropic" ? "Claude (Claude Code)" : maker === "OpenAI" ? "OpenAI (Codex)" : maker + " (Codex)";
        model.appendChild(h("optgroup", { label }, rows.map((x) =>
          h("option", { value: x.id, text: x.name + (x.recommended ? " (Recommended)" : "") + (x.local ? (x.elsewhere ? "  runs on another machine" : "")
            : x.price && x.price[0] != null ? "  $" + x.price[0] + " / $" + x.price[1] : "") }))));
      });
      model.value = "claude-opus-5-5";
    }).catch(() => {});
    const moduleName = h("input", { type: "text", placeholder: twin ? "name of the equipment, e.g. vial_inverter" : "module name, e.g. vial_inverter",
      pattern: "[A-Za-z0-9][A-Za-z0-9_\\-]{0,63}" });
    const pick = h("input", { type: "file", accept: twin ? ".step,.stp" : ".txt,.md" });
    const PICTURE = /\.(jpe?g|png|webp|gif)$/i;
    const photos = h("input", { type: "file", multiple: true, accept: ".jpg,.jpeg,.png,.webp,.gif" }), about = h("textarea", { rows: 3,
      placeholder: "What it is, what moves and how far, sizes you know." });
    const unread = h("p", { class: "sub" }), error = h("p", { class: "err" });
    photos.addEventListener("change", () => {
      const bad = [].filter.call(photos.files, (f) => !PICTURE.test(f.name)).map((f) => f.name);
      unread.textContent = bad.length ? bad.join(", ") + ": not a picture (jpg, png, webp or gif)" : "";
    });
    let way = twin ? "cad" : "workflow";
    const ways = twin ? [["cad", "I have CAD"], ["none", "No CAD"]] : [["workflow", "A workflow or an idea"], ["description", "One module, already described"]];
    const seg = h("div", { class: "seg" }), extra = h("div", { class: "stack", style: "gap:12px" });
    function draw() {
      seg.textContent = "";
      ways.forEach(([k, text]) => seg.appendChild(h("button", { type: "button", class: way === k ? "on" : "", text: text, onclick: () => { way = k; draw(); } })));
      extra.textContent = "";
      if (way === "cad") extra.appendChild(h("div", { class: "field" }, h("label", { text: "STEP file" }), pick));
      if (way === "description") extra.appendChild(h("div", { class: "field" }, h("label", { text: "Description of the module (.txt, .md)" }), pick));
      if (way === "none") {
        extra.appendChild(h("div", { class: "field" }, h("label", {}, "Photos and sketches"), photos, unread));
        extra.appendChild(h("div", { class: "field" }, h("label", {}, "Or a description"), about,
          h("small", { class: "sub", text: "The equipment is drawn again from these. You are asked only for sizes and structure that they do not show." })));
      }
      if (way !== "workflow") extra.appendChild(h("div", { class: "field" }, h("label", { text: "Name" + (twin ? " of the equipment" : " of the module") }), moduleName,
        h("small", { class: "sub", text: "Use only English letters, digits, _ and -." })));
    }
    draw();
    const form = h("form", { method: "dialog", onsubmit: async (e) => {
      e.preventDefault();
      error.textContent = "";
      const send = (f) => api("POST", "/api/incoming?name=" + encodeURIComponent(f.name), f).then((r) => r.file);
      try {
        const body = { name: name.value.trim(), model: model.value, goal: goal, entry: way };
        if (way !== "workflow" && !moduleName.value.trim()) throw new Error("Give it a name.");
        if (way === "cad" || way === "description") {
          if (!pick.files[0]) throw new Error("Pick a file.");
          body.file = await send(pick.files[0]);
        }
        if (way === "none") {
          body.text = about.value.trim();
          body.files = [];
          if (!photos.files.length && !body.text) throw new Error("Add photos or sketches, or describe the equipment.");
          if ([].some.call(photos.files, (f) => !PICTURE.test(f.name))) throw new Error("Only pictures can be sent: jpg, png, webp or gif.");
          if (photos.files.length && body.text) throw new Error("Photos and a description cannot be sent together yet: send one of them.");
          for (const f of photos.files) body.files.push(await send(f));
          body.entry = body.files.length ? "photos" : "description";
        }
        if (way !== "workflow") body.module_name = moduleName.value.trim();
        const made = await api("POST", "/api/projects", body);
        dialog.close();
        await loadList();
        open(made.name);
        if (window.SHAPE_UI.chat) window.SHAPE_UI.chat.made(made.name, body.entry);
      } catch (err) { error.textContent = err.message; }
    } },
      h("h3", { text: twin ? "Turn an existing SDL into simulation assets" : "Build a new SDL" }),
      h("div", { class: "field" }, h("label", { text: "Project name" }), name, h("small", { class: "sub", text: "Use any language and spaces. SHAPE names the folder with English letters and digits." })),
      h("div", { class: "field" }, h("label", { text: twin ? "What you have" : "Start from" }), seg),
      extra,
      h("div", { class: "field" }, h("label", { text: "Agent" }), model, modelNote),
      twin ? h("p", { class: "sub", text: "The result is a set of simulation assets for a digital twin. It is not connected to the live equipment." }) : null,
      error,
      h("div", { class: "row" }, h("button", { type: "button", class: "ghost", text: "‹ Back", onclick: () => newProject() }), h("span", { class: "grow" }),
        h("button", { type: "button", text: "Cancel", onclick: () => dialog.close() }),
        h("button", { class: "primary", text: "Create" })));
    dialog.appendChild(form);
    if (!dialog.open) dialog.showModal();
  }

  views.input = function (host) {
    host.className = "cols v-input";
    const F = S.input.fields, boxes = {};
    const saved = h("span", { class: "sub" });
    const start = h("button", { class: "primary", text: "Design the concept" });
    const LINE = /(?:^|\n)[ \t]*Files:[ \t]*([^\n]*)\s*$/, own = {}, draws = [];
    const lay = window.SHAPE_UI.layout.request(host, start, check, drawFiles);  // the equipment the person places on a floor plan first
    const field = (key, label, hint, rows, add) => {
      const m = add && key !== "space" ? LINE.exec(F[key] || "") : null;
      if (add && key !== "space") own[key] = m ? m[1].split(/,\s*/).filter((n) => S.input.files.indexOf(n) >= 0) : [];
      const rich = typeof hint !== "string";
      const area = h("textarea", { rows: rows, value: m ? F[key].slice(0, m.index).trimEnd() : F[key] || "", placeholder: rich ? " " : hint });
      const wrap = h("div", { class: "field" }, h("label", {}, label), area, rich ? h("div", { class: "ph" }, hint.map((t) => h("p", { text: t }))) : null, add ? fileRow(key, add) : null);
      boxes[key] = area;
      const fit = () => { if (key !== "workflow") { area.style.height = "auto"; area.style.height = Math.min(area.scrollHeight + 2, 190) + "px"; } };
      area.addEventListener("input", () => { check(); fit(); });
      setTimeout(fit);
      area.addEventListener("change", save);
      if (add) {
        area.addEventListener("dragover", (e) => { if (!area.readOnly) e.preventDefault(); });
        area.addEventListener("drop", (e) => { if (!area.readOnly && e.dataTransfer.files.length) { e.preventDefault(); upload(key, e.dataTransfer.files); } });
      }
      wrap.dataset.key = key;
      return wrap;
    };
    function check() {
      let ok = true;
      Object.keys(boxes).forEach((key) => {
        const need = REQUIRED.indexOf(key) >= 0, filled = !!boxes[key].value.trim();
        boxes[key].parentNode.className = "field" + (need ? (filled ? " ok" : " need") : "");
        if (need && !filled) ok = false;
      });
      const st = stage("concept").status || "idle", open = st === "idle" || st === "failed";
      Object.keys(boxes).forEach((key) => { boxes[key].readOnly = !open; });
      start.disabled = open && (!ok || busy());
      start.textContent = st === "idle" ? (lay.placed() ? "Design with this layout" : "Design the concept") : st === "failed" ? "Retry the concept" : "To the concept";
      saved.textContent = open ? saved.textContent : st === "running" ? "The agent is designing the concept." : "The concept was designed from this request.";
      return ok;
    }
    async function save() {
      if (boxes.workflow.readOnly) return;
      const fields = {};
      Object.keys(boxes).forEach((key) => {
        fields[key] = boxes[key].value.trimEnd() + ((own[key] || []).length ? "\n\nFiles: " + own[key].join(", ") : "");
      });
      try {
        S.input = await api("PUT", "/api/p/" + S.name + "/input", fields);
        saved.textContent = "Saved";
        renderRail();
      } catch (e) { notify(e.message); }
      if (stale) refresh();
    }
    function fileRow(key, label) {
      const node = h("div", { class: "files" });
      draws.push(() => {
        const open = !boxes.workflow.readOnly, taken = [].concat.apply([], Object.keys(own).map((k) => own[k]));
        const mine = S.input.files.filter((n) => own[key] ? own[key].indexOf(n) >= 0 : taken.indexOf(n) < 0);
        node.textContent = "";
        mine.forEach((name) => {
          const image = /\.(png|jpe?g|gif|webp)$/i.test(name);
          node.appendChild(h("div", { class: "thumb", title: name },
            h("a", { href: fileUrl("input/files/" + name), target: "_blank", rel: "noopener" },
              image ? h("img", { src: fileUrl("input/files/" + name), alt: name }) : [h("b", { text: (name.split(".").pop() || "").toUpperCase().slice(0, 5) }), h("span", { text: name })]),
            open ? h("button", { text: "×", "aria-label": "Remove " + name, onclick: async () => {
              S.input = await api("DELETE", "/api/p/" + S.name + "/file?name=" + encodeURIComponent(name));
              if (own[key]) { own[key] = own[key].filter((n) => n !== name); await save(); }
              drawFiles();
            } }) : null));
        });
        if (!open) return;
        const pick = h("input", { type: "file", multiple: true, hidden: true, onchange: () => upload(key, pick.files) });
        const drop = h("button", { class: "attach", type: "button", title: label, onclick: () => pick.click() }, h("i", { text: "+" }), mine.length ? "Add" : label);
        drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
        drop.addEventListener("dragleave", () => drop.classList.remove("over"));
        drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); upload(key, e.dataTransfer.files); });
        node.appendChild(drop);
        node.appendChild(pick);
      });
      return node;
    }
    function drawFiles() { draws.forEach((draw) => draw()); }
    async function upload(key, list) {
      try {
        for (let i = 0; i < list.length; i++) {
          S.input = await api("POST", "/api/p/" + S.name + "/file?name=" + encodeURIComponent(list[i].name), list[i]);
          if (own[key] && own[key].indexOf(list[i].name) < 0) own[key].push(list[i].name);
        }
      } catch (e) { notify(e.message); }
      if (own[key]) await save();
      drawFiles();
    }
    function autoBox() {
      const a = S.auto || { on: false, cycles: 3 };
      const on = h("input", { type: "checkbox", checked: !!a.on, onchange: async () => { on.checked = !!(await setAuto({ on: on.checked })) && S.auto.on; } });
      const rounds = h("input", { type: "number", min: 0, max: 20, value: a.cycles, "aria-label": "Fix rounds", onchange: () => setAuto({ cycles: Math.max(0, Math.min(20, Math.round(Number(rounds.value) || 0))) }) });
      const cap = h("input", { type: "number", min: 0, step: 10, value: a.cap_usd || "", placeholder: "none", style: "width:72px", "aria-label": "Cost cap in US dollars",
        onchange: () => setAuto({ cap_usd: Number(cap.value) > 0 ? Number(cap.value) : null }) });
      const files = h("input", { type: "number", min: 0, max: 168, value: a.cad_wait_h != null ? a.cad_wait_h : 12, "aria-label": "Hours to wait for CAD files", onchange: () => setAuto({ cad_wait_h: hours(files) }) });
      return h("span", { class: "autopilot", title: "Autopilot runs each step automatically and accepts the agents' proposals. It stops when it reaches the revision limit or the total project cost reaches the cap. It goes on while this page is closed or shows another project; only the viewer has to run." },
        h("label", {}, on, "Autopilot"), h("label", { class: "sub" }, rounds, "rounds"), h("label", { class: "sub" }, "cost cap $", cap),
        h("label", { class: "sub", title: "How long Autopilot waits for a manufacturer's CAD file that only you can download. After that it continues with the similar shape." }, "CAD file wait (h)", files));
    }
    start.addEventListener("click", async () => {
      const st = stage("concept").status || "idle";
      if (st !== "idle" && st !== "failed") return go("concept");
      await save();
      if (check() && await run("concept", null, st === "failed" ? ["--retry"] : [])) go("concept");
    });
    const workflow = field("workflow", "Workflow", ["What experiment would you like to perform?",
      "Describe your workflow step by step, with as much detail as possible.",
      "For each sample transfer between steps, specify your preferred automation system, for example, a robotic arm, Cartesian robot, or autonomous mobile robot (AMR). If you want automated transfers but have no preferred system, write “Automate sample transfers using any suitable system.”",
      "Sample transfers between modules are manual by default unless you request automation."], 12,
      "Attach any reference file (photos, sketches, data sheets, STEP, HTML, etc.)");
    workflow.style.flex = "1";
    workflow.style.minHeight = "220px";
    workflow.style.gridTemplateRows = "auto 1fr auto";
    boxes.workflow.style.height = "100%";
    boxes.workflow.style.resize = "none";
    host.appendChild(h("section", { class: "box" }, h("div", { class: "body stack" }, workflow,
      field("parts", "Parts", "The things that are moved (vials, racks, tips): name, shape and size, mass, how many.", 2, "Add a drawing or a STEP file"))));
    host.appendChild(h("section", { class: "box" },
      h("div", { class: "body stack" }, field("space", "Space", "Size and shape of the place; slopes, steps, things in the way.", 3, "Add a photo or sketch"),
        field("budget", "Budget", "Upper limit and what it covers.", 1),
        field("power", "Power", "Supply voltage and the most you can draw.", 1),
        field("safety", "Environment and safety", "Substances, ventilation, temperature, anything to watch.", 2),
        field("optional", "Optional", "Equipment you own, throughput, precision, how you like to build.", 2, "Add a file")),
      h("footer", {}, saved, h("span", { class: "grow" }), autoBox(), start)));
    draws.push(lay.draw);
    check();
    drawFiles();
    ready();
    return { update: () => { const was = boxes.workflow.readOnly; check(); if (was !== boxes.workflow.readOnly) drawFiles(); lay.update(); }, dispose: lay.dispose };
  };

  views.concept = function (host) {
    host.className = "cols v-concept";
    const st = stage("concept");
    let D = null, robots = {}, pdfs = [], tab = S.query.tab || "modules", zoom = S.query.near === "1", hidden = {};
    let picked = { module: S.module, requirement: S.query.req || null, check: S.query.check || null };
    let stored = null, moves = {}, trial = null, turnNo = 0, later = null; // modules the person puts elsewhere on the layout: the design as it is stored, and what was worked out for the new places
    const Q = window.SHAPE_UI.reqs, reqs = Q.pane({ mode: "plan", edit: true, picked: picked.requirement,
      onPick: (r) => { if ((picked.requirement || null) !== (r ? r.id : null) || picked.module) pick({ requirement: r ? r.id : null }); },
      toModule: (q) => { S.query = q.id ? { tab: "requirements", req: q.id } : {}; go("cad", q.module, true); } });
    if (!st.design) {
      host.className = "";
      host.appendChild(h("div", { class: "empty" }, h("div", { class: "stack", style: "align-items:center" },
        h("p", { text: st.status === "running" ? (plans() ? "The agent is planning what the equipment does." : "The agent is designing the concept.")
          : plans() ? "No plan yet: the agent reads the CAD, the video and the description, and plans what the equipment does." : inputDone() ? "No concept yet." : "Fill in the input first." }),
        st.status === "running" ? [h("span", { class: "spin" }), liveLine(null)] : plans() ? runButton("concept", null, st.status, "Plan the existing set-up")
          : inputDone() ? runButton("concept", null, st.status, "Design the concept") : h("button", { text: "Go to the input", onclick: () => go("input") }),
        todoBar("concept"))));
      return {};
    }
    const left = h("section", { class: "box" }), right = h("div", { class: "stack" });
    host.appendChild(left);
    host.appendChild(right);
    let spots = {}, kinds = {};
    const MODE = { automatic: "instrument, linked", automated_manual: "manual instrument, automated", custom: "built for this cell" };
    const owners = (req) => D.modules.filter((m) => (m.requirements || []).indexOf(req) >= 0).map((m) => m.id);
    const cites = (m) => {
      const out = [], add = (ids) => (ids || []).forEach((id) => { if (out.indexOf(id) < 0) out.push(id); });
      ((m.method || {}).conditions || []).concat((m.method || {}).quality || []).forEach((c) => add(c.evidence));
      add((m.equipment || {}).evidence);
      (m.components || []).forEach((c) => add(c.evidence));
      return out;
    };
    const lit = () => picked.modules ? picked.modules : picked.requirement ? owners(picked.requirement) : picked.module ? [picked.module]
      : picked.item ? D.modules.filter((m) => (m.seats || []).some((s) => s.item === picked.item)).map((m) => m.id)
        : picked.evidence ? D.modules.filter((m) => cites(m).indexOf(picked.evidence) >= 0).map((m) => m.id) : [];
    const sizeOf = (x) => x.shape + " " + (x.size_mm || []).join(" × ") + " mm";
    const rowState = (r) => {
      const all = [r.status, (r.motion || {}).status].filter((x) => x && x !== "pass");
      return all.indexOf("fail") >= 0 ? "fail" : all[0] || null;
    };
    const rowWhy = (r) => join([r.reason, (r.motion || {}).reason || ((r.motion || {}).meets ? "the arm meets " + r.motion.meets : "")]);
    const ways = () => {
      const seen = {};
      if (D.process) return (D.process.rows || []).filter((r) => (r.kind === "transfer" || r.kind === "present") && r.from && !seen[r.operation] && (seen[r.operation] = true))
        .map((r) => ({ id: r.operation, kind: String(r.item || "").split(".")[0], from_seat: r.from, to_seat: r.kind === "present" && r.at && r.at.seat ? r.at.seat : r.to, back: r.kind === "present",
          by: r.by, step: r.step, text: r.text, grip: r.grip, reason: rowWhy(r),
          status: (D.process.rows || []).filter((x) => x.operation === r.operation).map(rowState).filter(Boolean).sort((a, b) => (a === "fail" ? -1 : b === "fail" ? 1 : 0))[0] || null }));
      return (D.links || []).map((l) => ({ id: l.id, kind: l.moves, from: l.from, to: l.to, from_seat: l.from_seat, to_seat: l.to_seat, by: l.by, step: l.step, text: l.item }));
    };
    const KIND = { record: ["written down", "Only that it is written in the design was looked at; nothing was worked out."],
      sum: ["added up", "The costs or the power of the parts added up, against the limit."],
      geometry: ["computed", "Worked out from the sizes and places of the design."],
      process: ["items traced", "The place of each item followed from the first step to the last."],
      motion: ["arm path planned", "The way of the arm planned against the boxes of the modules."] };
    const cite = (id) => {
      const e = (D.evidence || []).filter((x) => x.id === id)[0];
      return h("button", { class: "chip id", type: "button", text: id, title: e ? e.title : "not in the list of sources",
        onclick: (ev) => { ev.stopPropagation(); tab = "evidence"; pick({ module: picked.module, evidence: id }); } });
    };
    const options = window.SHAPE_UI.options.pane({ cand: S.query.cand, combo: S.query.combo, cite: (id) => cite(id),
      toRequirement: (id) => { tab = "requirements"; pick({ requirement: id }); },
      onPick: (ids) => { picked = { module: null, requirement: null, modules: ids && ids.length ? ids : null }; S.module = null; zoom = false; replan(); } });
    function replan() {
      const body = left.querySelector(":scope > .body");
      if (body) { body.textContent = ""; body.appendChild(plan()); }
      if (D.layout) window.SHAPE_UI.layout.recheck(left, D, Object.keys(moves).length > 0);
    }
    function pick(change) {
      picked = Object.assign({ module: null, requirement: null }, change);
      S.module = picked.module;
      if (reqs.picked() !== (picked.requirement || null)) reqs.pick(picked.requirement, true);
      if (!picked.module) zoom = false;
      draw();
    }
    function plan() {
      const out = D.space && D.space.outline_m;
      if (!out || !out.length) return h("div", { class: "empty", text: "No layout in the concept." });
      const xs = out.map((p) => p[0]), ys = out.map((p) => p[1]);
      const x0 = Math.min.apply(null, xs), x1 = Math.max.apply(null, xs), y0 = Math.min.apply(null, ys), y1 = Math.max.apply(null, ys);
      const chosen = lit(), pad = 0.08 * Math.max(x1 - x0, y1 - y0);
      const on = chosen.concat(D.modules.filter((m) => chosen.indexOf((m.asset || {}).gripper) >= 0).map((m) => m.id));
      const Y = (y) => y0 + y1 - y;
      const poly = (pts) => pts.map((p) => p[0] + "," + Y(p[1])).join(" ");
      const centre = {}, corner = {}, half = {}, seated = Object.keys(spots).length > 0;
      D.modules.forEach((m) => {
        if (!m.place || !m.size_m) return;
        const a = (m.place.yaw_deg || 0) * Math.PI / 180, w = m.size_m[0], d = m.size_m[1];
        half[m.id] = [(Math.abs(Math.cos(a)) * w + Math.abs(Math.sin(a)) * d) / 2, (Math.abs(Math.sin(a)) * w + Math.abs(Math.cos(a)) * d) / 2];
        centre[m.id] = [m.place.x, Y(m.place.y)];
      });
      const near = zoom && centre[picked.module] ? picked.module : null;
      let view = [x0 - pad, y0 - pad, x1 - x0 + 2 * pad, y1 - y0 + 2 * pad];
      if (near) {
        const c = centre[near], mg = 0.3 * Math.max(half[near][0], half[near][1]);
        view = [c[0] - half[near][0] - mg, c[1] - half[near][1] - mg, 2 * (half[near][0] + mg), 2 * (half[near][1] + mg)];
      }
      const u = view[2] / 100;
      Object.keys(centre).forEach((id) => { corner[id] = [centre[id][0] - half[id][0] + 1.2 * u, centre[id][1] - half[id][1] + 2.6 * u]; });
      const svg = h("svg", { class: "plan" + (D.layout ? " owned" : ""), viewBox: view.join(" "), style: "--u:" + u, role: "img", "aria-label": "Layout of the modules" },
        h("defs", {}, h("marker", { id: "arrow", viewBox: "0 0 10 10", refX: 8, refY: 5, markerWidth: 5, markerHeight: 5, orient: "auto-start-reverse" },
          h("path", { d: "M0,0 L10,5 L0,10 z", fill: "#0891b2" }))),
        h("polygon", { class: "floor", points: poly(out) }),
        (D.space.blocked || []).map((b) => [h("polygon", { class: "blocked", points: poly(b.outline_m) }),
          h("text", { class: "small", x: b.outline_m.reduce((s, p) => s + p[0], 0) / b.outline_m.length,
            y: Y(b.outline_m.reduce((s, p) => s + p[1], 0) / b.outline_m.length), text: b.label || "" })]),
        near ? null : h("text", { class: "small", x: (x0 + x1) / 2, y: y1 + pad * 0.62, text: (x1 - x0).toFixed(2) + " m × " + (y1 - y0).toFixed(2) + " m" +
          (D.space.height_m ? " × " + D.space.height_m + " m high" : "") }));
      D.modules.forEach((m) => {
        const at = (m.asset || {}).at, r = robots[(m.asset || {}).robot];
        if (at && r && r.reach_mm) svg.appendChild(h("circle", { class: "reach", cx: at.x, cy: Y(at.y), r: r.reach_mm / 1000 },
          h("title", { text: (r.name || m.asset.robot) + ": reach " + r.reach_mm + " mm" })));
      });
      const wires = (D.connections || []).filter((w) => centre[w.from.module] && centre[w.to.module] && !hidden[w.kind]);
      wires.forEach((w, n) => {
        const a = centre[w.from.module], b = centre[w.to.module], off = (n - (wires.length - 1) / 2) * Math.min(1.3, 9 / wires.length) * u;
        const dim = on.length && on.indexOf(w.from.module) < 0 && on.indexOf(w.to.module) < 0;
        svg.appendChild(h("path", { class: "wire" + (dim ? " dim" : ""), stroke: KINDS[w.kind] || "#6b7280",
          d: "M" + a[0] + "," + (a[1] + off) + " L" + (b[0] + off) + "," + (a[1] + off) + " L" + (b[0] + off) + "," + b[1] },
          h("title", { text: join([w.id, w.kind, w.from.module + " " + w.from.port + " → " + w.to.module + " " + w.to.port, w.note]) })));
      });
      D.modules.forEach((m) => {
        if (!centre[m.id]) return;
        const w = m.size_m[0], d = m.size_m[1], cx = centre[m.id][0], cy = centre[m.id][1];
        svg.appendChild(h("g", { class: "mod " + m.kind + (m.device ? " placed" : "") + (near === m.id ? " near" : on.indexOf(m.id) >= 0 ? " on" : on.length ? " dim" : ""),
          transform: "rotate(" + -(m.place.yaw_deg || 0) + " " + cx + " " + cy + ")",
          onclick: () => { const same = picked.module === m.id; zoom = !same; pick({ module: same ? null : m.id }); } },
          h("rect", { x: cx - w / 2, y: cy - d / 2, width: w, height: d, rx: 0.8 * u }, h("title", { text: m.id + " " + (m.title || m.name) }))));
      });
      const shape = (c, at, cls, title) => {
        const s = c.size_mm, lying = c.shape === "cylinder" && (c.axis === "x" || c.axis === "y");
        if (c.shape === "cylinder" && !lying) return h("circle", { class: cls, cx: at.x, cy: Y(at.y), r: s[0] / 2000 }, title);
        const w = (lying ? (c.axis === "x" ? s[1] : s[0]) : s[0]) / 1000, d = (lying ? (c.axis === "x" ? s[0] : s[1]) : s[1]) / 1000;
        return h("rect", { class: cls, x: at.x - w / 2, y: Y(at.y) - d / 2, width: w, height: d,
          transform: at.yaw_deg ? "rotate(" + -at.yaw_deg + " " + at.x + " " + Y(at.y) + ")" : null }, title);
      };
      // the components of a gripper are placed from the flange of its arm, not in the space
      D.modules.filter((m) => m.role !== "tool").forEach((m) => (m.components || []).filter((c) => c.at && c.size_mm).slice().sort((a, b) => (a.at.z || 0) - (b.at.z || 0)).forEach((c) => {
        const cls = "comp " + (c.source || "") + (near === m.id ? "" : " far") + (on.length && on.indexOf(m.id) < 0 ? " dim" : "");
        if (c.end && near === m.id && Math.hypot(c.end.x - c.at.x, c.end.y - c.at.y) > 1e-3) {
          svg.appendChild(h("line", { class: "travel", x1: c.at.x, y1: Y(c.at.y), x2: c.end.x, y2: Y(c.end.y) }));
          svg.appendChild(shape(c, c.end, "comp end"));
        }
        if (c.sweep && c.sweep.at && c.sweep.size_mm && near === m.id) svg.appendChild(shape({ size_mm: c.sweep.size_mm }, c.sweep.at, "comp end",
          h("title", { text: join([c.id, c.name, "the room its motion takes"]) })));
        svg.appendChild(shape(c, c.at, cls, h("title", { text: join([c.id, c.kind, c.name, [c.maker, c.model].filter(Boolean).join(" "),
          c.candidate ? "candidate" : "", c.control ? "power or control" : "", c.motion ? "moves with " + c.motion : ""]) })));
      }));
      Object.keys(spots).forEach((id) => {
        const s = spots[id], k = kinds[s.item];
        if (!k || !k.size_mm) return;
        const cls = "seat" + (s.filled ? " filled" : "") + (picked.item ? (picked.item === s.item ? " on" : " dim") : "");
        const title = h("title", { text: join([id, s.name, k.title || k.name, s.filled ? "filled at the start" : "empty at the start"]) });
        svg.appendChild(k.shape === "cylinder" ? h("circle", { class: cls, cx: s.x, cy: Y(s.y), r: k.size_mm[0] / 2000 }, title)
          : h("rect", { class: cls, x: s.x - k.size_mm[0] / 2000, y: Y(s.y) - k.size_mm[1] / 2000, width: k.size_mm[0] / 1000, height: k.size_mm[1] / 1000 }, title));
      });
      const seatAt = (id) => { const s = spots[id] || spots[id + ".1"]; return s ? [s.x, Y(s.y)] : null; };
      ways().forEach((l) => {
        const from = l.from_seat && seatAt(l.from_seat), to = l.to_seat && seatAt(l.to_seat);
        const a = from || centre[l.from], b = to || centre[l.to];
        if (!a || !b || (picked.item && l.kind !== picked.item)) return;
        const dx = b[0] - a[0], dy = b[1] - a[1], len = Math.hypot(dx, dy) || 1, cut = Math.min(from && to ? 0.025 : 0.07, len / 3);
        svg.appendChild(h("path", { class: "link" + (l.back ? " back" : "") + (l.status ? " bad" : ""), d: "M" + (a[0] + dx / len * cut) + "," + (a[1] + dy / len * cut) + " L" +
          (b[0] - dx / len * cut) + "," + (b[1] - dy / len * cut) }, h("title", { text: join([l.id, l.text]) + (l.by ? " (by " + l.by + ")" : "") + (l.back ? ": held there and brought back" : "") + (l.status ? ": " + (l.status === "fail" ? "fails" : "not known") + (l.reason ? " \u2014 " + l.reason : "") : "") })));
      });
      D.modules.forEach((m) => {
        const dense = seated || (m.components || []).some((c) => c.at);
        if (centre[m.id]) svg.appendChild(h("text", { class: "lbl" + (dense ? " corner" : ""), x: (dense ? corner : centre)[m.id][0], y: (dense ? corner : centre)[m.id][1], text: m.id }));
      });
      if (D.layout) window.SHAPE_UI.layout.locks(svg, D, centre, half, u);
      if (near) {
        const fs = 1.9 * u, set = [];
        D.modules.filter((m) => m.id === near).forEach((m) => (m.components || []).filter((c) => c.at && c.size_mm && c.kind && c.source !== "make").forEach((c) => {
          const wide = c.kind.length * fs * 0.56, tall = fs * 1.25, x = c.at.x, y0c = Y(c.at.y);
          let y = y0c;
          while (set.some((p) => Math.abs(p[0] - x) < (p[2] + wide) / 2 && Math.abs(p[1] - y) < tall)) y += tall;
          set.push([x, y, wide]);
          if (y > y0c) svg.appendChild(h("line", { class: "leader", x1: x, y1: y0c, x2: x, y2: y - tall * 0.45 }));
          svg.appendChild(h("text", { class: "kind", x: x, y: y, text: c.kind }));
        }));
      }
      return svg;
    }
    const canMove = () => !S.example && !S.received && ["done", "waiting"].indexOf(stage("concept").status) >= 0 && D.status !== "questions";
    const trialBox = h("div", { class: "stack", style: "gap:6px" });
    function showTrial() {
      trialBox.textContent = "";
      if (!trial) return;
      const found = once(trial.changed).map((g) => g[0]), bad = found.filter((c) => c.status === "fail");
      const line = (c) => h("div", { class: "row", style: "align-items:baseline" }, dot(c.status), h("span", { text: c.reason }));
      const open = (D.checks || []).some((c) => c.kind === "motion" && c.status === "unknown");
      trialBox.appendChild(h("div", { class: "stack", style: "gap:6px" }, trial.error ? h("p", { class: "error", text: trial.error }) : null, bad.map(line),
        found.filter((c) => c.status === "pass" && c.kind === "geometry" && c.module).map(line),
        trial.working ? h("span", { class: "row sub" }, h("span", { class: "spin" }), trial.changed ? "Planning arm paths…" : "Checking reach and overlaps…")
          : trial.error ? null : h("div", { class: "sub", text: bad.length ? (trial.paths ? "" : "SHAPE plans arm paths once this is resolved.") : open ? "All seats are within reach and no modules overlap." : "All seats are within reach, no modules overlap and all arm paths are clear." }),
        h("div", { class: "row" }, h("span", { class: "grow sub", text: "The CAD moves with the module without being redrawn. SHAPE then checks the actual shapes, clearance and arm paths." }),
          h("button", { type: "button", text: "Undo", onclick: undoMoves }),
          h("button", { class: "primary", type: "button", text: "Move " + Object.keys(moves).sort().join(", "), disabled: !!trial.error || !trial.changed || busy(), title: waitNote() || null, onclick: applyMoves }))));
    }
    function undoMoves() { moves = {}; trial = null; turnNo += 1; if (stored) D = stored; draw(); }
    async function tryMoves() {
      const n = turnNo += 1, places = Object.keys(moves).map((id) => Object.assign({ id: id }, moves[id]));
      trial = { working: true };
      showTrial();
      for (const paths of [false, true]) {
        let r;
        try { r = await api("POST", "/api/p/" + S.name + "/move", { places: places, paths: paths }); } catch (e) { r = { error: e.message }; }
        if (n !== turnNo) return;
        const stop = r.error || paths || r.changed.some((c) => c.status === "fail");
        trial = { error: r.error, changed: r.changed, paths: paths, working: !stop };
        if (r.design) { D = r.design; spots = seatsOf(D); replan(); }
        showTrial();
        if (stop) return;
      }
    }
    async function applyMoves() {
      const places = Object.keys(moves).map((id) => Object.assign({ id: id }, moves[id])), name = S.name, again = stage("system").status !== "idle";
      if (!(await run("concept", null, ["--edit"], { edit: { places: places } }))) return;
      moves = {}; trial = null; turnNo += 1;
      draw();
      const pause = (ms) => new Promise((done) => setTimeout(done, ms));
      await pause(1500);
      while (busy()) await pause(1000);
      if (again && S.name === name && (S.job || {}).exit === 0 && await run("system")) go("system");
    }
    function mover(m) {
      if (!m.place || !canMove()) return null;
      const at = moves[m.id] || { x: m.place.x, y: m.place.y, yaw_deg: m.place.yaw_deg || 0 };
      const box = (key, label, step) => h("label", { class: "row" }, h("span", { class: "sub", text: label }), h("input", { type: "number", step: step, style: "width:84px", value: at[key],
        "aria-label": label + " of " + m.id, oninput: (e) => {
          const v = parseFloat(e.target.value);
          if (!isFinite(v)) return;
          if (!Object.keys(moves).length) stored = D;
          zoom = false;
          moves[m.id] = at;
          at[key] = v;
          clearTimeout(later);
          later = setTimeout(tryMoves, 400);
        } }));
      showTrial();
      return h("div", { class: "stack", style: "gap:8px" }, h("div", { class: "row wrap" }, h("b", { text: "Place" }), box("x", "x (m)", 0.01), box("y", "y (m)", 0.01), box("yaw_deg", "turn (°)", 90)), trialBox);
    }
    function detail() {
      const m = D.modules.filter((x) => x.id === picked.module)[0];
      if (!m) return null;
      const lines = (title, items) => items && items.length ? [h("dt", { text: title }), h("dd", {}, items.length === 1 ? items[0]
        : h("ol", { style: "margin:0;padding-left:18px" }, items.map((t) => h("li", { text: t }))))] : null;
      const table = (title, rows) => rows && rows.length ? [h("dt", { text: title }), h("dd", {}, h("table", { class: "t tight" }, h("tbody", {}, rows)))] : null;
      const proof = (x) => h("td", { class: "proof" }, basis(x.basis), (x.evidence || []).map(cite));
      const method = m.method || {}, eq = m.equipment;
      const wires = (D.connections || []).filter((w) => w.from.module === m.id || w.to.module === m.id);
      return h("div", { class: "stack", style: "gap:10px" },
        h("div", { class: "row wrap" }, chip(m.id, "id"), h("b", { text: m.title || m.name }), m.role ? chip(m.role) : chip(m.kind),
          m.device ? chip("placed by you") : null, m.static ? chip("nothing moves") : null, m.needs_cad ? null : chip("no CAD needed"), m.asset && m.asset.robot ? chip("robot " + m.asset.robot) : null,
          m.outside ? chip("outside the space", "", { title: "Existing equipment that stands outside the space: not drawn, and not in the checks of the space" }) : null,
          h("span", { class: "grow" }),
          m.cost && (m.cost.low != null || m.cost.high != null) ? h("span", { class: "sub num", title: m.cost.basis || null,
            text: amount(m.cost.low) + "–" + amount(m.cost.high) + " " + (((D.totals || {}).cost || {}).unit || "") }) : null,
          m.power_w != null ? h("span", { class: "sub num", text: m.power_w + " W" }) : null),
        mover(m),
        h("dl", { class: "kv" },
          lines("Stands", [m.outside].filter(Boolean)), lines("Purpose", [m.purpose].filter(Boolean)), lines("Principle", [m.principle].filter(Boolean)),
          method.summary ? [h("dt", { text: "Method" }), h("dd", { text: method.summary })] : null,
          table("Conditions", (method.conditions || []).map((c) => h("tr", {}, h("td", { text: c.name }), h("td", { text: c.value }), proof(c)))),
          table("Quality", (method.quality || []).map((c) => h("tr", {}, h("td", { text: c.name }),
            h("td", {}, c.target, c.check ? h("div", { class: "note sub", text: "Checked by: " + c.check }) : null), proof(c)))),
          eq ? [h("dt", { text: "Equipment" }), h("dd", {}, h("div", { class: "row wrap" }, h("b", { text: [eq.maker, eq.model].filter(Boolean).join(" ") }),
            eq.mode ? chip(MODE[eq.mode] || eq.mode) : null, (eq.evidence || []).map(cite)), eq.why ? h("div", { text: eq.why }) : null,
            (eq.automation || []).length ? h("div", { class: "note sub", text: "Added to run it without a person: " + eq.automation.join("; ") }) : null)] : null,
          lines("Sequence", m.sequence),
          lines("Motion", (m.motions || []).map((x) => join([x.name, x.type, x.axis, x.range, x.note]))),
          lines("In", [m.input_state].filter(Boolean)), lines("Out", [m.output_state].filter(Boolean)),
          (m.components || []).some((c) => c.kind) ? table("Parts", m.components.map((c) => h("tr", {}, h("td", {}, chip(c.id || "", "id")),
            h("td", {}, c.kind || "", c.control ? [" ", chip("control", "", { title: "A power or control part" })] : null,
              h("div", { class: "note sub", text: join([[c.maker, c.model].filter(Boolean).join(" "), c.name]) }),
              c.why_here ? h("div", { class: "note sub", text: "Outside the cabinet: " + c.why_here }) : null,
              c.provided_by ? h("div", { class: "note sub", text: "Comes with the robot asset: " + join([c.provided_by.robot, c.provided_by.part, c.provided_by.tool,
                c.provided_by.verified === true ? "found in the asset" : c.provided_by.verified === false ? "not found in the asset" : ""]) }) : null),
            h("td", { class: "proof" }, c.candidate ? chip("candidate", "", { title: "The exact product is chosen in the detailed CAD." }) : c.source ? chip(c.source) : null,
              c.source === "make" ? null : basis(c.basis), (c.evidence || []).map(cite)))))
            : lines("Parts", (m.components || []).map((c) => join([c.name, c.role, c.source]))),
          lines("Seats", (m.seats || []).map((s) => {
            const room = (D.rooms || {})[s.id] || (D.rooms || {})[s.id + ".1"];
            return join([s.id, s.name, (kinds[s.item] || {}).title || s.item, s.grid ? s.grid[0] + " × " + s.grid[1] : "", s.filled ? "filled at the start" : "",
              room ? (room.closing || []).length ? "gripper closes along " + room.closing.join(" or ") : "no room for the gripper" : ""]);
          })),
          lines("Connections", wires.map((w) => join([w.id, w.kind, w.from.module + " " + w.from.port + " → " + w.to.module + " " + w.to.port, w.note]))),
          lines("Requires", (m.requires || []).map((r) => r.id + "  " + r.text)),
          lines("Safety", m.safety), lines("Assumed", m.assumptions),
          lines("Open", (m.open || []).concat((eq && eq.open) || []).filter((t, i, all) => all.indexOf(t) === i)), lines("Sources", m.sources)));
    }
    function listing() {
      if (tab === "options") return options.node;
      if (tab === "modules") return h("ul", { class: "list" }, D.modules.map((m) =>
        h("li", { class: "pick" + (picked.module === m.id ? " on" : ""), onclick: () => { const same = picked.module === m.id; zoom = !same; pick({ module: same ? null : m.id }); } },
          h("div", { class: "head" }, chip(m.id, "id"), h("span", { class: "title", text: m.title || m.name }), h("span", { class: "grow" }),
            m.outside ? chip("outside the space", "", { title: m.outside }) : null,
            m.role && m.role !== "process" ? chip(m.role) : m.kind === "new" ? null : chip(m.kind)),
          h("div", { class: "row wrap" }, (m.requirements || []).map((r) => chip(r, "id"))))));
      if (tab === "workflow") {
        const B = D.batch, rows = (D.process || {}).rows || [];
        const bad = (op) => {
          const all = rows.filter((r) => r.operation === op.id && rowState(r));
          return all.length ? { status: all.some((r) => rowState(r) === "fail") ? "fail" : rowState(all[0]), reason: join([rowWhy(all[0]), all.length > 1 ? "and " + (all.length - 1) + " more" : ""]) } : null;
        };
        const steps = D.workflow || [], one = B ? ((D.items || []).filter((x) => x.id === B.item)[0] || {}).name || "sample" : "";
        const run = (i) => {
          const w = steps[i], p = steps[i - 1], same = (x) => x && x.per === "sample" && (x.block || null) === (w.block || null);
          if (!B || w.per !== "sample" || same(p)) return null;
          let j = i;
          while (same(steps[j + 1])) j++;
          return join([w.block, j > i ? "steps " + w.n + "–" + steps[j].n : "step " + w.n]) + ": one " + one + " goes through " + (j > i ? "them" : "it") + ", then the next";
        };
        const loopOf = (o) => (D.repeats || []).filter((x) => (x.operations || []).indexOf(o.id) >= 0)[0];
        const went = (x) => ((D.process || {}).loops || []).filter((l) => l.id === x.id)[0];
        const T = (D.totals || {}).time_s, C = D.clearances;
        return h("div", { class: "stack", style: "gap:8px" },
          B ? h("p", { class: "sub", text: "One batch: " + B.count + " × " + B.item + ". The steps marked each sample repeat for every one of them." }) : null,
          T ? h("p", { class: "sub", text: join(["One batch takes " + secs(T.stated) + " as expected",
            T.worst != null && T.worst !== T.stated ? "up to " + secs(T.worst) + " when every repeat runs to its maximum" : ""]) }) : null,
          (D.repeats || []).map((x) => { const l = went(x), n = l ? l.played : null; return h("div", { class: "note repeat" }, chip(x.id, "id"), " ",
            join([(x.operations || []).join(", ") + " repeat until " + x.until, x.decided_by ? "decided by " + x.decided_by : "",
              x.max != null ? "at most " + x.max + " times" : "no maximum", x.expect != null ? "expected " + x.expect : "",
              x.else ? "if never met: " + (x.else === "fail" ? "the batch fails" : x.else) : ""]), " ", basis(x.basis),
            l ? h("div", { class: "sub", title: "The design cannot measure the condition: the trace of the batch plays the rounds it expects" }, dot(l.met ? "unknown" : "fail"), " ",
              join([n != null ? "traced with " + n + (n === 1 ? " round" : " rounds") : "", l.met ? "condition taken as met" : "condition not met"])) : null); }),
          C ? h("div", { class: "note" }, "A passing body leaves at least " + C.passing_mm + " mm to an item ", basis(C.basis),
            C.why ? h("div", { class: "sub", text: C.why }) : null) : null,
          h("ol", { class: "list" }, steps.map((w, i) => [run(i) ? h("li", { class: "group", text: run(i) }) : null,
            h("li", { class: "pick" + (picked.module === w.module ? " on" : ""), onclick: () => pick({ module: w.module }) },
              h("div", { class: "head" }, h("b", { class: "sub num", text: w.n + "." }), h("span", { text: w.text }), h("span", { class: "grow" }),
                w.per ? chip(w.per === "batch" ? "once a batch" : "each sample") : null, w.requirement ? chip(w.requirement, "id") : null, w.module ? chip(w.module, "id") : null),
              (D.operations || []).filter((o) => o.step === w.n).map((o) => { const b = bad(o); return h("div", { class: "note op", title: o.text || null }, b ? [dot(b.status), " "] : null, chip(o.id, "id"), " ",
                join([o.kind === "act" ? "the module works" : o.kind === "present" ? "held and brought back" : "moved", o.item, o.from && o.to && o.kind !== "act" ? o.from + " → " + (o.kind === "present" && o.at && o.at.seat ? "over " + o.at.seat + " → " : "") + [].concat(o.to).join(" or ") : "",
                  o.by && o.kind !== "act" ? "by " + o.by : "", o.drop_mm ? "drops " + o.drop_mm + " mm onto its seat" : "", o.grip === "side" ? "held from the side" : "", (o.motions || []).join(", "),
                  o.seconds != null ? secs(o.seconds) : "", o.wait_s ? "waits " + secs(o.wait_s) + " first" : ""]),
                loopOf(o) ? [" ", chip("repeats · " + loopOf(o).id, "", { title: "Part of a repeat: " + loopOf(o).until })] : null,
                loopOf(o) && loopOf(o).decided_by === o.id ? [" ", chip("decides", "", { title: "This operation decides whether the repeat goes on." })] : null,
                b && b.reason ? h("div", { class: b.status === "fail" ? "bad" : "sub", text: b.reason }) : null); }))])));
      }
      if (tab === "items") {
        const ends = ((D.process || {}).end || []).filter((e) => !e.ok);
        return h("div", { class: "stack", style: "gap:8px" },
          D.batch ? h("p", { class: "sub", text: "A batch ends with " + (D.batch.ends || []).map((e) => e.item + " on " + [].concat(e.seat).join(" or ")).join(", ") + "." }) : null,
          ends.map((e) => h("div", { class: "row" }, dot("fail"), h("span", { text: e.item + " ends on " + e.at + ", wanted on " + e.wanted }))),
          h("ul", { class: "list" }, (D.items || []).map((x) => {
            const by = {};
            Object.keys(spots).forEach((id) => { if (spots[id].item === x.id) by[spots[id].module] = (by[spots[id].module] || 0) + 1; });
            return h("li", { class: "pick" + (picked.item === x.id ? " on" : ""), onclick: () => pick({ item: picked.item === x.id ? null : x.id }) },
              h("div", { class: "head" }, chip(x.id, "id"), h("span", { class: "title", text: x.title || x.name }), h("span", { class: "grow" }),
                h("span", { class: "sub num", text: join([sizeOf(x), x.mass_g != null ? x.mass_g + " g" : "", x.count != null ? "× " + x.count : ""]) })),
              picked.item === x.id ? [x.basis ? h("div", { class: "note", text: x.basis }) : null,
                x.file ? h("div", { class: "note" }, h("a", { href: fileUrl(x.file), target: "_blank", rel: "noopener", text: x.file.split("/").pop(), onclick: (e) => e.stopPropagation() })) : null,
                h("div", { class: "row wrap" }, h("span", { class: "sub", text: "seats" }), Object.keys(by).map((m) => chip(m + " · " + by[m], "id")),
                  (D.items || []).filter((o) => (o.seats || []).some((s) => s.item === x.id)).map((o) => chip("on " + o.id, "id", { title: "It sits on this item" }))),
                (x.seats || []).map((s) => h("div", { class: "note", text: "Carries " + join([s.id, s.name, s.item]) })),
                ways().filter((l) => l.kind === x.id).map((l) => h("div", { class: "note", text: join([l.id,
                  join([l.from, l.from_seat]).replace(" · ", " ") + " → " + (l.back ? "over " : "") + join([l.to, l.to_seat]).replace(" · ", " ") + (l.back ? " and back" : ""),
                  l.step != null ? "for step " + l.step : "", l.by ? "by " + l.by : ""]) }))] : null);
          })));
      }
      if (tab === "evidence") return h("ul", { class: "list" }, (D.evidence || []).map((e) => {
        const open = picked.evidence === e.id, pdf = pdfOf(pdfs, e.url);
        return h("li", { class: "pick" + (open ? " on" : ""), onclick: () => pick({ module: picked.module, evidence: open ? null : e.id }) },
          h("div", { class: "head" }, chip(e.id, "id"), chip(e.kind), pdf ? chip("PDF", "", { title: "Fetched and read as a PDF" }) : null,
            h("span", { class: open ? "" : "one", text: e.title }), h("span", { class: "grow" }),
            e.read ? h("span", { class: "sub", style: "white-space:nowrap", title: "How much of it was read", text: e.read }) : null),
          open ? [e.note ? h("div", { class: "note", text: "Taken from it: " + e.note }) : null,
            h("div", { class: "note" }, e.url ? h("a", { href: e.url, target: "_blank", rel: "noopener", text: e.doi ? "doi:" + e.doi : e.url, onclick: (ev) => ev.stopPropagation() }) : null,
              e.checked ? "  ·  checked " + e.checked : ""), pdf ? pdfLine(pdf) : null,
            h("div", { class: "row wrap" }, D.modules.filter((m) => cites(m).indexOf(e.id) >= 0).map((m) => chip(m.id, "id")))] : null);
      }));
      const rank = (c) => ["fail", "unknown"].indexOf(c.status) + 1 || 3;
      if (tab === "checks") {
        const kinds = Object.keys(KIND).filter((k) => (D.checks || []).some((c) => c.kind === k));
        const told = once(D.checks);
        return h("div", { class: "stack", style: "gap:8px" }, verdictNote(st.verdict),
          kinds.length ? h("table", { class: "t tight scopes" }, h("tbody", {}, kinds.map((k) => {
            const mine = told.map((g) => g[0]).filter((c) => c.kind === k), n = (s) => mine.filter((c) => c.status === s).length;
            return h("tr", { title: KIND[k][1] }, h("td", {}, chip(KIND[k][0], "scope " + k)), h("td", { class: "num" }, n("pass") ? [dot("pass"), " " + n("pass")] : ""),
              h("td", { class: "num" }, n("fail") ? [dot("fail"), " " + n("fail")] : ""), h("td", { class: "num sub" }, n("unknown") ? [dot("unknown"), " " + n("unknown") + " not told"] : ""));
          }))) : null,
          h("ul", { class: "list" }, told.sort((a, b) => rank(a[0]) - rank(b[0])).map((g) => {
            const c = g[0], on = g.some((x) => x.id === picked.check);
            return h("li", { class: "pick" + (on ? " on" : ""), onclick: () => pick({ check: on ? null : c.id, requirement: c.requirement, module: c.module }) },
              h("div", { class: "head" }, dot(c.status), chip(c.id, "id", { title: g.map((x) => x.id).join(", ") }), c.kind ? chip((KIND[c.kind] || [c.kind])[0], "scope " + c.kind, { title: (KIND[c.kind] || [])[1] || null }) : null,
                h("span", { class: on ? "" : "one", text: c.reason }),
                h("span", { class: "grow" }), g.map((x) => x.requirement ? chip(x.requirement, "id") : null), c.module ? chip(c.module, "id") : null));
          })));
      }
      return reqs.node;
    }
    function draw() {
      spots = seatsOf(D);
      kinds = {};
      (D.items || []).forEach((x) => { kinds[x.id] = x; });
      if (D.status === "infeasible") {
        const box = h("textarea", { rows: 3, placeholder: "Change the request: what should be different" });
        host.className = "";
        host.textContent = "";
        host.appendChild(h("div", { class: "empty" }, h("div", { class: "stack infeasible" },
          h("div", { class: "row" }, dot("fail"), h("b", { text: "No design is proposed" })),
          h("p", { text: D.infeasible || st.infeasible || "The request cannot be met." }), box,
          h("div", { class: "row" }, h("span", { class: "grow sub", text: waitNote() }),
            st.log ? h("button", { class: "ghost", text: "log", onclick: () => showLog(st.log) }) : null,
            h("button", { class: "primary", text: "Send", disabled: busy(), onclick: () => typed(box, (text) => run("concept", null, ["--reply", text])) })))));
        return;
      }
      if (!left.parentNode) { host.className = "cols v-concept"; host.textContent = ""; host.appendChild(left); host.appendChild(right); }
      host.classList.toggle("wide", tab === "options");
      left.textContent = "";
      right.textContent = "";
      right.appendChild(backBox);
      const t = D.totals || {}, fails = once(D.checks).filter((g) => g[0].status === "fail").length,
        unknown = once(D.checks).filter((g) => g[0].status === "unknown").length;
      const near = zoom && D.modules.filter((m) => m.id === picked.module)[0];
      left.appendChild(h("header", { class: "wrap" }, near ? h("div", { class: "crumbs" }, h("button", { class: "ghost", text: "Layout", onclick: () => { zoom = false; draw(); } }),
        h("span", { class: "sub", text: "›" }), h("span", { text: near.id + " " + (near.title || near.name) })) : h("h2", { text: "Layout" }),
        staleChip(st), near || st.status !== "done" ? null : standChip("concept"), near ? null : agentChip(st), h("span", { class: "grow" }),
        t.cost ? chip(amount(t.cost.low) + "–" + amount(t.cost.high) + (t.cost.limit != null ? " / " + amount(t.cost.limit) : "") +
          (t.cost.unit ? " " + t.cost.unit : ""), "num", { title: "cost, low to high" + (t.cost.limit != null ? ", of the budget" : "") }) : null,
        t.cost && (t.cost.unpriced || []).length ? chip(t.cost.unpriced.length + " unpriced", "", { title: t.cost.unpriced.join(", ") }) : null,
        t.time_s ? chip(Math.round(t.time_s.stated / 60) + (t.time_s.worst != null && t.time_s.worst !== t.time_s.stated ? "–" + Math.round(t.time_s.worst / 60) : "") + " min", "num",
          { title: "time of one batch: as expected" + (t.time_s.worst != null && t.time_s.worst !== t.time_s.stated ? ", and when every repeat runs to its maximum" : "") }) : null,
        t.power_w != null || t.peak_w != null ? chip(amount(t.peak_w != null ? t.peak_w : t.power_w) +
          (t.power_limit_w != null ? " / " + amount(t.power_limit_w) : "") + " W", "num", { title: "power at once" }) : null,
        (D.checks || []).length ? h("button", { class: "chip", onclick: () => { tab = "checks"; draw(); } },
          fails ? [dot("fail"), fails + " failed"] : null, unknown ? [dot("unknown"), unknown + " unknown"] : null,
          !fails && !unknown ? [dot("pass"), "checks pass"] : null) : null));
      left.appendChild(h("div", { class: "body" }, plan()));
      const used = [];
      (D.connections || []).forEach((w) => { if (used.indexOf(w.kind) < 0) used.push(w.kind); });
      const laid = D.layout ? window.SHAPE_UI.layout : null, waiting = stage("concept").status === "waiting", trying = Object.keys(moves).length > 0;
      if ((used.length || laid) && !near) left.appendChild(h("div", { class: "legend" }, laid ? laid.legend() : null, used.length ? [h("span", { class: "sub", text: "Connections" }), used.map((k) =>
        h("button", { class: "chip" + (hidden[k] ? " off" : ""), type: "button", onclick: () => { hidden[k] = !hidden[k]; draw(); } },
          h("i", { class: "swatch", style: "background:" + (KINDS[k] || "#6b7280") }), k))] : null,
      ways().length ? h("span", { class: "chip" }, h("i", { class: "swatch", style: "background:#0891b2" }), "item moved") : null));
      const bar = todoBar("concept", undefined, laid && waiting ? laid.actions(trying && stored ? stored : D) : null), change = changeBar("concept");
      const checked = laid ? laid.check(D, waiting && !!bar, trying) : null;
      const next = !todos().some((t) => t.stage === "concept" && t.kind === "proceed") && modules().some((m) => m.needs_cad && (m.cad || {}).status === "idle") && !busy()
        ? h("button", { class: "primary", text: "Design the CAD", onclick: () => { run("cad"); go("cad"); } }) : null;
      const questions = (D.questions || []).length ? h("ol", { style: "margin:0;padding-left:18px" },
        D.questions.map((q) => h("li", { title: q.why || null, text: q.text }))) : null;
      if (bar || next || questions || change || checked) left.appendChild(h("footer", { style: "align-items:flex-end" },
        h("div", { class: "stack grow", style: "gap:8px" }, questions, checked, bar, change), next));
      const seg = h("div", { class: "seg" }, [["modules", "Modules"], ["requirements", "Requirements"], ["options", "Options"], ["workflow", "Workflow"],
        (D.items || []).length ? ["items", "Items " + D.items.length] : null, (D.evidence || []).length ? ["evidence", "Sources " + D.evidence.length] : null,
        ["checks", "Checks"]].filter(Boolean).map(([k, name]) =>
        h("button", { class: tab === k ? "on" : "", text: name, onclick: () => { tab = k; draw(); } })));
      right.appendChild(h("section", { class: "box", style: "flex:1" }, h("header", {}, seg, h("span", { class: "grow" }),
        stage("concept").status === "done" ? h("button", { class: "ghost", text: "Change", disabled: busy(), onclick: changeConcept }) : null,
        st.log ? h("button", { class: "ghost", text: "log", onclick: () => showLog(st.log) }) : null,
        st.system ? h("a", { href: fileUrl(st.system), target: "_blank", rel: "noopener", text: "system.md" }) : null),
        h("div", { class: "body" }, listing())));
      const about = detail();
      if (about) right.appendChild(h("section", { class: "box", style: "flex:1.6" }, h("div", { class: "body" }, about)));
      const lit = right.querySelector(".list > li.on");
      if (lit && lit.scrollIntoView) lit.scrollIntoView({ block: "nearest" });
    }
    const backBox = h("div", { hidden: true });
    const judge = () => { options.set(D); if (tab === "options") options.reveal(); return Q.load(D).then((m) => {
      reqs.set(m);
      const back = window.SHAPE_UI.problems.hint(m.problems, "concept");
      backBox.textContent = "";
      backBox.hidden = !back;
      if (back) backBox.appendChild(back);
    }).catch(() => {}); };
    readJson("concept/reference/robots.json").catch(() => ({})).then((r) => { robots = r || {}; return readJson(st.design); }).then((d) => { D = d; draw(); return judge(); }).then(ready).catch((e) => {
      host.className = "";
      host.appendChild(h("div", { class: "empty err", text: e.message }));
    });
    fetched(st.fetched).then((rows) => { pdfs = rows; if (D && rows.length) draw(); });
    return { pick: (id) => { if (!D) return; zoom = !!id; pick({ module: id }); }, shown: () => { if (D) draw(); },
      place: () => { const m = D && D.modules.filter((x) => x.id === picked.module)[0]; return m ? mover(m) : null; },
      update: () => readJson(st.design).then((d) => { if (Object.keys(moves).length) { stored = d; return showTrial(); } D = d; draw(); return judge(); }).catch(() => {}) };
  };

  window.SHAPE_UI = Object.assign(window.SHAPE_UI || {}, { app: { S: S, h: h, views: views, api: api, fileUrl: fileUrl,
    readJson: readJson, readText: readText, fetched: fetched, pdfOf: pdfOf, pdfLine: pdfLine, chip: chip, dot: dot, basis: basis, short: short, when: when, none: none, who: who, staleChip: staleChip, KINDS: KINDS,
    join: join, span: span, money: money, cost: cost, spent: spent, notify: notify, unverified: unverified, verdictNote: verdictNote, failedNote: failedNote, decisions: decisions, standIns: standIns, standChip: standChip, agentChip: agentChip, tally: tally, openValues: openValues,
    once: once, modules: modules, moduleOf: moduleOf, stage: stage, busy: busy, working: working, todos: todos, held: held, applies: applies, plans: plans, setAuto: setAuto, renderTop: renderTop, waitNote: waitNote, reopened: reopened, seatsOf: seatsOf, todoFor: todoFor, waits: waits, todoBar: todoBar, runButton: runButton,
    changeBar: changeBar, canChange: canChange, changes: changes, changeBox: changeBox, bomUrl: bomUrl, draft: draft, typed: typed, shown: shown,
    run: run, go: go, mount: mount, refresh: refresh, setHash: setHash, changeConcept: changeConcept, showLog: showLog, confirmThen: confirmThen, stageOptions: stageOptions, ready: ready,
    liveLine: liveLine, showMonitor: showMonitor } });

  document.addEventListener("DOMContentLoaded", async () => {
    $("tutorial").addEventListener("click", () => { location.href = "/?practice=1"; });
    $("more").addEventListener("click", (e) => { if (e.target.closest(".menu button")) $("more").open = false; });
    document.addEventListener("click", (e) => { if (!e.target.closest("#more")) $("more").open = false; });
    $("project").addEventListener("change", (e) => open(e.target.value));
    $("autopilot").addEventListener("click", () => !S.auto.on ? window.SHAPE_UI.chat.auto() : confirmThen("Turn the autopilot off? What runs now ends; nothing more starts by itself.", "Turn off", () => setAuto({ on: false })));
    $("new").addEventListener("click", newProject);
    $("open").addEventListener("click", openShape);
    $("share").addEventListener("click", saveShape);
    $("delete").addEventListener("click", removeProject);
    $("library").addEventListener("click", () => go(S.view === "library" ? suggest() : "library", null));
    $("job").addEventListener("click", () => { logFile = null; $("log").hidden = !$("log").hidden; renderLog(); });
    $("log-close").addEventListener("click", () => { $("log").hidden = true; logFile = null; });
    $("monitor-open").addEventListener("click", () => showMonitor($("monitor").hidden));
    $("monitor-close").addEventListener("click", () => showMonitor(false));
    if (localStorage.getItem("shape.monitor")) $("monitor").hidden = false;
    $("stop").addEventListener("click", () => api("POST", "/api/stop").then(refresh));
    $("pause").addEventListener("click", () => api("POST", "/api/p/" + encodeURIComponent(S.name) + "/" + (S.P && S.P.running && S.P.running.paused ? "resume" : "pause"))
      .then(refresh).catch((e) => notify(e.message)));
    document.addEventListener("focusout", () => { if (stale) setTimeout(() => { if (stale) refresh().then(() => { if (stale) mount(); }); }, 150); });
    window.addEventListener("hashchange", () => location.reload());
    try { await loadList(); } catch (e) { notify(e.message); }
    const hash = location.hash.replace(/^#\/?/, "").split("?");
    const parts = hash[0].split("/").filter(Boolean).map(decodeURIComponent);
    new URLSearchParams(hash[1] || "").forEach((v, k) => { S.query[k] = v; });
    const first = S.list.some((p) => p.name === parts[0]) ? parts[0] : !parts[0] && unmet() ? null : (S.list[0] || {}).name || null;
    open(first, parts[1], parts[2]);
    if (S.query.new) newProject(S.query.new);
    if (new URLSearchParams(location.search).has("new")) { history.replaceState(null, "", "/" + location.hash); newProject("build"); }
  });
})();
