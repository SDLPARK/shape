(function () {
  "use strict";
  const U = window.SHAPE_UI, A = U.app, h = A.h, S = A.S;
  const FACTS = "Facts the person gave:";
  const STAGE = { requirements: "the requirements (stage 1)", concept: "the concept (stage 1)", plan: "the plan of the device (stage 1)", cad: "the CAD (stage 2)", sim: "the simulation model (stage 3)", motion: "the design's motion script" };
  const TOOL = { runner: "the runner of the simulator", physics: "the physics of the simulator", planner: "the planner of the arm", other: "a tool of the flow" };
  const GOES = { concept: "the concept", cad: "the CAD", sim: "the model" };
  let doc = null, at = "", answers = {}, typed = {}, words_ = {}, gone = {}, sent = {}, shown = null;
  const few = (n, one) => n + " " + one + (n === 1 ? "" : "s");
  const info = () => ((A.stage("system") || {}).isaac || {}).diagnosis || null;
  const live = () => !!doc && !!(info() || {}).current;
  const where = (c) => (c.origin === "design" ? (STAGE[c.stage] || c.stage) + (c.module ? " of " + c.module : "") : c.origin === "tool" ? TOOL[c.tool] || "the tools" : "not found");
  const goes = (r) => (GOES[r.stage] || r.stage) + (r.module ? " of " + r.module : "");
  const entry = (id) => (doc ? (doc.entries || []).filter((e) => e.id === id)[0] : null) || null;

  function load(redraw) {
    const i = info(), k = i ? [S.name, i.file, i.time].join("|") : "";
    if (k !== at) {
      at = k; doc = null; answers = {}; typed = {}; words_ = {}; gone = {}; sent = {}; shown = null;
      if (i) A.readJson(i.file).then((d) => { if (at !== k) return null; doc = d; return A.readJson(i.file.replace(/[^/]+$/, "answers.json")).catch(() => ({})); })
        .then((a) => { if (at !== k) return; ((a || {}).answers || []).forEach((x) => { answers[x.question] = x.text; }); redraw(); }).catch(() => {});
    }
    A.decisions().then((rows) => {
      if (!doc) return;
      const out = {}, went = {}, mine = (d) => d.diagnosis && d.diagnosis.of === (doc.of || {}).system && String(d.time) >= String(doc.time);
      rows.filter(mine).forEach((d) => {
        if (d.action === "diagnosis_dismiss") (d.diagnosis.entries || []).forEach((id) => { out[id] = d; });
        if (d.action === "reply" && d.result !== "failed") Object.keys(d.diagnosis.entries || {}).forEach((id) => { went[id] = d.diagnosis.entries[id]; });
      });
      if (JSON.stringify([out, went]) !== JSON.stringify([gone, sent])) { gone = out; sent = went; redraw(); }
    });
  }

  function show(rel) {
    const dialog = document.getElementById("dialog");
    dialog.textContent = "";
    dialog.className = "picture";
    dialog.appendChild(h("div", { class: "stack" }, h("img", { class: "full", src: A.fileUrl(rel), alt: rel }),
      h("div", { class: "row" }, h("span", { class: "grow sub", text: rel }), h("button", { text: "Close", onclick: () => dialog.close() }))));
    dialog.showModal();
  }

  function words(f, text) {
    const facts = ((entry(f.diagnosis) || {}).questions || []).filter((q) => (answers[q.id] || "").trim()).map((q) => "- " + q.text + " " + answers[q.id].trim());
    return facts.length && text.indexOf(FACTS) < 0 ? text + "\n\n" + FACTS + "\n" + facts.join("\n") : text;
  }
  const request = (e) => ({ stage: e.request.stage, module: e.request.module, args: e.request.args, text: e.request.text, paid: true, then: [], diagnosis: e.id, keys: e.problems || [] });

  function of(p) {
    if (!live() || !p.key) return null;
    const e = (doc.entries || []).filter((x) => (x.problems || []).indexOf(p.key) >= 0)[0];
    if (!e) return null;
    const lead = e.problems[0] === p.key;
    const why = gone[e.id] ? "You set this entry of the diagnosis aside." : e.cause.origin === "tool" ? "The diagnosis finds the cause in " + where(e.cause) + ": nothing is sent to a design agent."
      : !lead && e.request ? "Diagnosed together with another problem (" + e.id + "): the request there covers this one." : null;
    return { entry: e, lead: lead, why: why, fix: why ? null : e.request ? request(e) : undefined, to: gone[e.id] ? null : e.cause.origin === "tool" ? "tools" : e.request || null };
  }

  function aside(e) {
    A.confirmThen("Set " + e.id + " aside? Its request is not sent. This is recorded as your decision.", "Set aside",
      () => A.run("diagnose", null, ["--dismiss", e.id].concat((e.problems || []).length ? ["--problem", e.problems.join("+")] : [])));
  }

  function body(e) {
    const c = e.cause, w = e.what || {}, qs = e.questions || [], off = (e.trace || []).filter((t) => e.request && !t.agrees && t.stage);
    const boxes = qs.map((q) => { const b = h("input", { type: "text", "aria-label": q.text, placeholder: "Your answer", oninput: (ev) => { typed[q.id] = ev.target.value; } }); b.value = q.id in typed ? typed[q.id] : answers[q.id] || ""; return b; });
    const keep = () => {
      const map = {};
      qs.forEach((q, i) => { if (boxes[i].value.trim() && boxes[i].value.trim() !== (answers[q.id] || "")) map[q.id] = boxes[i].value.trim(); });
      if (Object.keys(map).length) A.run("diagnose", null, ["--reply", JSON.stringify(map)]).then((ok) => { if (ok) Object.assign(answers, map); });
    };
    return [h("div", { class: "sectn diag" }, h("h2", { text: "Diagnosis" }),
      h("div", { class: "row wrap" }, A.chip(e.id, "id"), h("b", { class: "grow", text: e.title || "" }), e.not_diagnosed ? A.chip("not diagnosed", "stale") : null,
        gone[e.id] ? A.chip("set aside", "stale") : sent[e.id] ? A.chip(sent[e.id] === "as_drafted" ? "sent as drafted" : "sent, changed", "stale") : null,
        gone[e.id] || e.not_diagnosed ? null : h("button", { class: "ghost", type: "button", text: "Set aside", disabled: A.busy(), onclick: (ev) => { ev.stopPropagation(); aside(e); } })),
      (w.sheets || []).map((f) => h("img", { class: "sheet", src: A.fileUrl(f), alt: "Frames of the run", title: "Show it large", onclick: (ev) => { ev.stopPropagation(); show(f); } })),
      w.text ? h("div", { text: w.text }) : null,
      (w.frames || []).some((f) => /\.(jpe?g|png)$/i.test(f)) ? h("div", { class: "row wrap" }, h("span", { class: "sub", text: "Frames it names" }),
        w.frames.filter((f) => /\.(jpe?g|png)$/i.test(f)).map((f) => h("button", { class: "chip", type: "button", text: f.split("/").pop(), onclick: (ev) => { ev.stopPropagation(); show(f); } }))) : null,
      e.reference ? [e.reference.text ? h("div", {}, h("span", { class: "sub", text: "The real device: " }), e.reference.text) : null,
        e.reference.differs ? h("div", {}, h("span", { class: "sub", text: "The model differs: " }), e.reference.differs) : null] : null),
    h("div", { class: "sectn diag" }, h("h2", { text: "Cause" }),
      h("div", { class: "row wrap" }, h("b", { text: c.origin === "unknown" ? "No cause was found" : "In " + where(c) }),
        c.origin === "unknown" ? null : A.chip(c.certainty, c.certainty === "confirmed" ? "back" : "stale",
          { title: c.certainty === "confirmed" ? "Files of the project show it" : "Concluded without a file that shows it: check it first" })),
      c.why ? h("div", { text: c.why }) : null,
      (c.evidence || []).length ? h("ul", { class: "plain" }, c.evidence.map((x) => h("li", {}, h("a", { href: A.fileUrl(x.file), target: "_blank", rel: "noopener", text: x.file, onclick: (ev) => ev.stopPropagation() }), ": " + x.says))) : null,
      off.length ? h("div", { class: "note", text: "The trace of " + off.map((t) => t.problem).join(", ") + " pointed to " + off.map((t) => A.join([t.stage, t.module]).replace(" · ", " ")).join(", ") + "; the diagnosis sends its request to " + goes(e.request) + "." }) : null),
    qs.length ? h("div", { class: "sectn diag" }, h("h2", { text: "Questions to you" }),
      qs.map((q, i) => h("div", { class: "stack", style: "gap:3px" }, h("div", {}, A.chip(q.id.split(".").pop(), "id"), " " + q.text), q.why ? h("div", { class: "sub", text: q.why }) : null, boxes[i])),
      h("div", { class: "row" }, h("span", { class: "grow sub", text: "Kept answers go with the request, and the next diagnosis reads them." }),
        h("button", { type: "button", text: "Keep my answers", disabled: A.busy(), onclick: (ev) => { ev.stopPropagation(); keep(); } }))) : null];
  }

  function section(d) {
    return d.lead ? body(d.entry) : h("div", { class: "sectn diag" }, h("h2", { text: "Diagnosis" }),
      h("div", { class: "row wrap" }, A.chip(d.entry.id, "id"), h("b", { text: d.entry.title || "" })), h("div", { class: "sub", text: "Cause: " + where(d.entry.cause) + ". It is shown at the first problem of this entry." }));
  }

  function bar() {
    const isaac = (A.stage("system") || {}).isaac || {}, i = info();
    if (["done", "failed"].indexOf(isaac.status) < 0 || isaac.stale) return null;
    const md = i ? i.file.replace(/\.json$/, ".md") : null;
    return h("div", { class: "sendall diag" },
      h("div", { class: "row wrap" }, h("b", { class: "grow", text: "Diagnosis of the Isaac Sim run" }),
        md ? h("a", { href: A.fileUrl(md), target: "_blank", rel: "noopener", text: "read it" }) : null,
        h("button", { type: "button", class: i && i.current ? "" : "primary", text: i ? "Diagnose again" : "Diagnose the run", disabled: A.busy(), title: A.waitNote() || null,
          onclick: () => A.confirmThen("This starts an agent session (at most 5 USD, no time limit): it reads the run, the frames of its video and the records of the design, and drafts the changes."
            + (Object.keys(answers).length ? " It reads the answers you kept." : ""), "Diagnose", () => A.run("diagnose", null, [])) })),
      h("div", { class: "sub", text: i ? A.join([few(i.entries, "cause"), few(i.requests, "request"), i.tools ? i.tools + " in the tools" : "", few(i.questions, "question"),
        i.cost_usd != null ? "$" + Number(i.cost_usd).toFixed(2) : "", String(i.time || "").slice(0, 16).replace("T", " ")]) : "The run has not been diagnosed yet." }),
      i && !i.current ? h("div", { class: "note bad", text: "This diagnosis is of an earlier report of the run: it is not shown at the problems. Diagnose the run again." }) : null,
      i && i.error ? h("div", { class: "note bad", text: "The session did not end well: " + i.error }) : null,
      doc && doc.note ? h("div", { class: "note", text: doc.note }) : null);
  }

  function card(e, redraw) {
    const on = shown === e.id, r = !gone[e.id] && e.cause.origin !== "tool" ? e.request : null;
    const box = r ? h("textarea", { rows: 7, "aria-label": "The fix to send", oninput: (ev) => { words_[e.id] = ev.target.value; } }) : null;
    if (box) box.value = e.id in words_ ? words_[e.id] : r.text;
    return h("li", { class: "pick prob" + (on ? " on" : ""), onclick: () => { shown = on ? null : e.id; redraw(); } },
      h("div", { class: "head req" }, h("span", { class: "dot fail" }), A.chip(e.id, "id"), h("span", { class: "text" + (on ? "" : " clamp"), text: e.title || "" }),
        h("span", { class: "states" }, sent[e.id] ? A.chip("fix sent", "stale") : null, A.chip("← " + where(e.cause), "back" + (e.cause.origin === "design" ? "" : " none")))),
      on ? h("div", { class: "reqdetail", onclick: (ev) => ev.stopPropagation() }, body(e),
        h("div", { class: "sectn" }, h("h2", { text: "Drafted request" }), r ? [h("div", { class: "sub", text: "Goes to " + goes(r) + "; it starts an agent session. Change the words, or send them as they are." }), box,
          h("div", { class: "row" }, h("span", { class: "grow sub", text: A.waitNote() }), h("button", { class: "primary", type: "button", text: "Send", disabled: A.busy(), onclick: () => {
            const text = box.value.trim();
            if (text) A.confirmThen("This starts an agent session: " + goes(r) + " takes these words as its change.", "Send", () => A.run(r.stage, r.module || null, r.args.concat([words({ diagnosis: e.id }, text), "--diagnosis", e.id])));
          } }))] : h("div", { class: "note", text: gone[e.id] ? "You set this entry aside." : e.no_request ? e.no_request.charAt(0).toUpperCase() + e.no_request.slice(1) + "." : "No request." }))) : null);
  }
  function extra(redraw) {
    if (!live()) return null;
    const loose = (doc.entries || []).filter((e) => !(e.problems || []).length), tools = (doc.entries || []).filter((e) => e.cause.origin === "tool");
    if (!loose.length && !tools.length) return null;
    return h("div", { class: "stack", style: "gap:8px" },
      loose.length ? [h("p", { class: "sub", text: few(loose.length, "finding") + " of the diagnosis outside the list above: " + (loose.length === 1 ? "it comes" : "they come") + " from the comparison with the real device, or from rows of the run the trace did not follow." }),
        h("ul", { class: "list" }, loose.map((e) => card(e, redraw)))] : null,
      tools.length ? h("div", { class: "sendall diag" }, h("b", { text: "Causes in the tools" }), h("div", { class: "sub", text: "Not sent to a design agent: the design is in order there, and a tool mishandles it." }),
        h("ul", { class: "plain" }, tools.map((e) => h("li", {}, A.chip(e.id, "id"), " " + (TOOL[e.cause.tool] || "a tool") + ": " + (e.title || "") + (e.cause.why ? " " + e.cause.why : ""))))) : null);
  }

  U.diagnosis = { load: load, of: of, section: section, bar: bar, extra: extra, words: words };
})();
