/* SDLForge UI: the problems the verification found (system/verification.json `problems`), each followed back through the
 * design: from the requirement over the function, the way taken, the module, what it needs, the operation, the joint, the
 * body and the part, to the item. For each: which stage to go back to and why, the fix recommended as words the person can
 * change, and other ways. Sending is one command of the flow at that stage, marked with the key of the problem.
 * The same list form shows how a requirement is carried out (links.json): by function, by structure and by behaviour. */
(function () {
  "use strict";
  const U = window.SDLFORGE_UI, A = U.app, h = A.h, S = A.S;
  const KIND = { requirement: "Requirement", function: "Function", candidate: "Way taken", module: "Module", need: "Module needs", part: "Part", body: "Body",
    joint: "Joint", step: "Process step", operation: "Operation", row: "Workflow row", seat: "Seat", item: "Item", check: "Check", cadsteps: "CAD steps", rows: "Replay rows" };
  const STAGE = { concept: "stage 1 (concept)", cad: "stage 2 (CAD)", sim: "stage 3 (simulation model)", system: "the system", isaac: "the Isaac Sim run" };
  const SHORT = { concept: "Concept", cad: "CAD", sim: "Simulation", system: "System", isaac: "Isaac Sim" };
  const FOUND = { concept: "checks of the concept", cad: "CAD check", system: "checks of the system", isaac: "Isaac Sim run" };
  const STANDS = { open: "not decided", needs_person: "needs your agreement", dropped: "dropped" };
  const when = (t) => String(t || "").slice(0, 16).replace("T", " ");
  const idOf = (p) => p.key || p.id;
  const sentFor = (p) => { const now = (((A.stage("system") || {}).problems || {}).sent || {})[p.key]; return now && now.length ? now : p.sent || []; };
  const place = (x) => (x && x.stage ? (x.name || STAGE[x.stage] || x.stage) + (x.module ? " of " + x.module : "") : "");
  const few = (n, one, many) => n + " " + (n === 1 ? one : many || one + "s");
  // words with `commands` in them: the commands in the letters of code
  const rich = (text) => String(text || "").split("`").map((part, i) => (i % 2 ? h("code", { text: part }) : part));
  // a command of the flow as words: "cad M02 --proceed" → "accept the CAD of M02"
  function said(command) {
    const w = String(command).split(/\s+/), mod = w.filter((x) => /^M\d+$/.test(x))[0], of = mod ? " of " + mod : "", go = w.indexOf("--proceed") >= 0;
    return w[0] === "concept" ? (go ? "accept the concept" : "the concept is made again") : w[0] === "cad" ? (go ? "accept the CAD" + of : "the CAD" + of + " is made again")
      : w[0] === "sim" ? "the model" + of + " is built again" : w[0] === "system" ? "the system is made again" : w[0] === "isaac" ? "the Isaac Sim run" : command;
  }

  // Where a link of the chain is in the views. `module` is the module the chain passed last: parts and bodies are counted inside it.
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

  // The rows of a chain as a list. o: tree (the rows say how far in they stand: `depth`), opts (the places of the view)
  function chain(rows, o) {
    o = o || {};
    let module = null;
    const list = h("ol", { class: "chainlist" + (o.tree ? " tree" : "") });
    const one = (x) => {
      if (x.kind === "module") module = x.id;
      const at = x.module || module, can = leads(x, at), indent = o.tree && x.depth ? "margin-left:" + x.depth * 14 + "px" : null;
      if (x.kind === "more") { // the rest of a long run of rows, shown when asked for
        const li = h("li", { class: "more", style: indent }, h("button", { class: "chip", type: "button", text: "+ " + x.label,
          onclick: (e) => { e.stopPropagation(); x.rows.map(one).forEach((n) => list.insertBefore(n, li)); li.remove(); } }));
        return li;
      }
      if (x.kind === "rows") return h("li", { class: "link", style: indent }, h("span", { class: "sub kind", text: KIND.rows }), // the rows of the replay that play it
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

  // links.json, one requirement: its three chains as rows. function → way taken; module → what it needs → part (with its body); step → operation → joint, CAD steps, replay rows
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

  // The problems that go back to one stage (and module): a line each, with the way to the Problems tab. Shown at that stage.
  function hint(list, stage, module) {
    const mine = (list || []).filter((p) => p.back_to && p.back_to.stage === stage && (!module || !p.back_to.module || p.back_to.module === module));
    if (!mine.length) return null;
    return h("div", { class: "probhint" }, h("div", { class: "sub", text: few(mine.length, "problem") + " of the verification " + (mine.length === 1 ? "goes" : "go") + " back to this stage" }),
      mine.map((p) => h("div", { class: "row wrap problem" }, h("span", { class: "dot " + (p.severity === "error" ? "error" : "fail") }),
        h("button", { class: "chip id", type: "button", text: p.id, title: "Where it comes from and the recommended fix", onclick: (e) => { e.stopPropagation(); S.query = { tab: "problems", problem: idOf(p) }; A.go("system", null, true); } }),
        h("span", { class: "text clamp", text: p.reason || "", title: p.reason || null }), sentFor(p).length ? A.chip("fix sent", "stale") : null)));
  }

  // opts: toRequirement(id), toRow(n), toCheck(id) (places of this view), onOpen(problem | null) (what the view lights up), problem (a key or an id that starts open)
  function pane(opts) {
    opts = opts || {};
    const node = h("div", { class: "probs" }), words = {}, all = {}; // words: what the person wrote for a problem, by its key; all: the long lists that were opened
    let list = null, open = opts.problem || null;
    const shown = () => (list || []).filter((p) => idOf(p) === open || p.id === open)[0] || null;
    function send(p, text) {
      const f = p.fix, extra = (f.args || []).concat([text], p.key ? ["--problem", p.key] : []);
      A.confirmThen((f.paid === false ? "This is applied at once, without an agent session: " : "This starts an agent session: ") + place(f) + " takes these words as its change.",
        "Send", () => A.run(f.stage, f.module || null, extra).then((ok) => { if (ok) { delete words[idOf(p)]; draw(); } }));
    }
    // a run of ids as chips, the first ones shown and the rest on request
    function chips(p, name, ids, max, click, title) {
      if (!(ids || []).length) return null;
      const k = idOf(p) + name, cut = all[k] || ids.length <= max + 1 ? ids.length : max;
      return h("div", { class: "row wrap" }, h("span", { class: "sub", text: name }), ids.slice(0, cut).map((id) => (click ? h("button", { class: "chip id", type: "button", text: String(id), title: title,
        onclick: (e) => { e.stopPropagation(); click(id); } }) : A.chip(String(id), "id"))),
      cut < ids.length ? h("button", { class: "chip", type: "button", text: "+ " + (ids.length - cut) + " more", onclick: (e) => { e.stopPropagation(); all[k] = true; draw(); } }) : null);
    }
    function one(p) {
      const k = idOf(p), on = !!open && (open === k || open === p.id), back = p.back_to || {}, error = p.severity === "error", sent = sentFor(p);
      const f = p.fix, box = f ? h("textarea", { rows: 7, "aria-label": "The fix to send", oninput: (e) => { words[k] = e.target.value; state(); } }) : null;
      if (box) box.value = k in words ? words[k] : f.text || "";
      const button = f ? h("button", { class: "primary", type: "button", onclick: (e) => { e.stopPropagation(); if (box.value.trim()) send(p, box.value.trim()); } }) : null;
      const reset = f ? h("button", { class: "ghost", type: "button", text: "Recommended words", title: "Put the recommended fix back", onclick: (e) => { e.stopPropagation(); delete words[k]; box.value = f.text || ""; state(); } }) : null;
      function state() {
        if (!f) return;
        const own = box.value.trim() !== String(f.text || "").trim();
        button.textContent = own ? "Send my fix" : "Send this fix";
        button.disabled = A.busy() || !box.value.trim();
        reset.hidden = !own;
      }
      state();
      return h("li", { class: "pick prob" + (on ? " on" : ""), "data-id": k, onclick: () => { open = on ? null : k; draw(); reveal(); if (opts.onOpen) opts.onOpen(open ? p : null); } },
        h("div", { class: "head req" }, h("span", { class: "dot " + (error ? "error" : "fail"), title: error ? "A check or a run did not finish" : "A check failed" }),
          A.chip(p.id || "", "id"), h("span", { class: "text" + (on ? "" : " clamp"), text: p.reason || "" }),
          h("span", { class: "states" }, sent.length ? A.chip("fix sent", "stale", { title: "A change was sent for it; it stays until the system is made again and no longer finds it" }) : null,
            back.stage ? A.chip("← " + A.join([SHORT[back.stage] || back.stage, back.module]), "back", { title: "Go back to " + place(back) }) : A.chip("no stage", "back none", { title: "It is tied to no element of the design" }))),
        on ? h("div", { class: "reqdetail", onclick: (e) => e.stopPropagation() },
          h("div", { class: "sectn" }, h("h2", { text: "What is wrong" }), h("div", { class: "row wrap" }, A.chip(error ? "Run error" : "Fail", "rs " + (error ? "error" : "fail")),
            h("span", { class: "sub", text: A.join(["found by the " + (FOUND[p.found_at] || p.found_at || "checks"), p.kind ? String(p.kind).replace(/_/g, " ") : ""]) })),
          h("div", { text: p.reason || "" }),
          chips(p, "Checks", p.checks, 6, p.found_at === "system" && opts.toCheck ? opts.toCheck : null, "Show the check"),
          chips(p, "Replay rows", p.rows, 8, (n) => follow({ kind: "row", id: n }, null, opts), "Show the row in the replay"),
          chips(p, (p.requirements || []).length === 1 ? "Requirement" : "Requirements", p.requirements, 12, (id) => follow({ kind: "requirement", id: id }, null, opts), "Open the requirement")),
          (p.chain || []).length ? h("div", { class: "sectn" }, h("h2", { text: "From the requirement to the problem" }), chain(p.chain, { opts: opts })) : null,
          h("div", { class: "sectn" }, h("h2", { text: "Where to go back" }), back.stage ? h("div", { class: "row wrap" }, h("b", { text: "Go back to " + place(back) }),
            h("button", { class: "chip", type: "button", text: "open it ›", onclick: (e) => { e.stopPropagation(); S.query = {}; A.go(back.stage, back.module || null, true); } }))
            : h("b", { text: "No stage to go back to" }),
          back.why ? h("div", { text: back.why }) : null),
          h("div", { class: "sectn" }, h("h2", { text: "Recommended fix" }),
            f ? [h("div", { class: "sub", text: "Goes to " + place(f) + (f.paid === false ? "; it is applied at once." : "; it starts an agent session.") + " Change the words, or send them as they are." }), box,
              (f.then || []).length ? h("div", { class: "note", title: f.then.join("  →  "), text: "Before the check runs again: " + f.then.map(said).join(" → ") + "." }) : null,
              h("div", { class: "row" }, h("span", { class: "grow sub", text: A.waitNote() }), reset, button)]
              : h("div", { class: "note" }, rich(p.no_fix || "No change is recommended for it."))),
          (p.also || []).length ? h("div", { class: "sectn" }, h("h2", { text: "Other ways" }), h("ul", { class: "list" }, p.also.map((x) => h("li", { class: "pick", title: "Open that stage",
            onclick: (e) => { e.stopPropagation(); S.query = {}; A.go(x.stage, x.module || null, true); } },
          h("div", { class: "head" }, A.chip(A.join([SHORT[x.stage] || x.stage, x.module]), "back"), h("span", { class: "text", text: x.why || "" })),
          x.how ? h("div", { class: "note" }, rich(x.how)) : null)))) : null,
          sent.length ? h("div", { class: "sectn" }, h("h2", { text: "Sent for it" }), h("div", { class: "sub", text: "It stays in this list until the system is made again and no longer finds it." }),
            h("table", { class: "t tight" }, h("tbody", {}, sent.map((x) => h("tr", {},
            h("td", { class: "sub", style: "white-space:nowrap", text: when(x.time) }), h("td", { text: x.by || "" }), h("td", { text: A.join([SHORT[x.stage] || x.stage, x.module]) }), h("td", { text: x.action || "" })))))) : null) : null);
    }
    function reveal() { const x = node.querySelector("li.prob.on"); if (x && x.scrollIntoView) x.scrollIntoView({ block: "nearest" }); }
    function draw() {
      node.textContent = "";
      if (!list) return;
      if (!list.length) { node.appendChild(h("div", { class: "empty", text: "No problem was found by the checks of the system." })); return; }
      const n = (s) => list.filter((p) => (p.severity || "fail") === s).length;
      node.appendChild(h("p", { class: "sub", text: A.join([n("fail") ? few(n("fail"), "finding") + " failed" : "", n("error") ? n("error") + " did not finish" : ""])
        + ". Each is followed back through the design to the stage where it can be changed." }));
      if ((A.stage("system") || {}).stale) node.appendChild(h("div", { class: "note bad", text: "The system is out of date: these were found before the last change. They are judged again when the system is made again." }));
      node.appendChild(h("ul", { class: "list" }, list.map(one)));
    }
    return { node: node, set: (rows) => { list = rows || null; if (open && list && !shown()) open = null; draw(); if (open && list && opts.onOpen) opts.onOpen(shown()); },
      open: (id) => { open = id; draw(); reveal(); if (opts.onOpen) opts.onOpen(shown()); }, reveal: reveal, shown: shown };
  }

  U.problems = { pane: pane, follow: follow, chain: chain, linkRows: linkRows, hint: hint, SHORT: SHORT, idOf: idOf };
})();
