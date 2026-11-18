/* SDLForge UI: the requirement record, shared by the Concept, CAD and System views.
 * A requirement is one row of the design (what it says, where it comes from, why, how it is verified), one row of
 * project.json `requirements` (where it is in the CAD, whether it is shown to be met, whether that must be judged again) and
 * one row of the verification file (the links part by part, the result with its evidence and the versions it was judged on).
 * Where it is in the CAD and whether it is met are two things: a linked requirement has not passed. */
(function () {
  "use strict";
  const U = window.SDLFORGE_UI, A = U.app, h = A.h, S = A.S;
  // where a requirement is in the CAD
  const LINK = { linked: ["Linked", "every thing its modules need for it is carried by parts of their CAD"],
    partly_linked: ["Partly linked", "some of what its modules need for it is carried by parts of their CAD, some is not yet"],
    not_linked: ["Not linked", "no part of a CAD names it, or the CAD is not made yet"],
    no_cad: ["No CAD", "no module that needs a CAD carries it"] };
  // whether it is shown to be met: not run, failed and a run that did not finish are three things
  const RESULT = { pass: ["Pass", "every check that speaks to it passed, or a person accepted it"], fail: ["Fail", "a check that speaks to it failed"],
    error: ["Run error", "a check or a run that speaks to it did not finish: it says nothing either way"],
    not_run: ["Not run", "nothing has looked at it yet"], inconclusive: ["Inconclusive", "it was looked at and could not be decided"] };
  const NEED = { linked: ["Linked", "parts of the CAD carry it"], not_linked: ["Not linked", "no part of the CAD names it"], unresolved: ["Left open", "the CAD leaves it open"] };
  const BY = { check: "Check by the tool", replay: "Replay of the workflow", simulation: "Run in the simulator", person: "Review by a person", test: "Test on the real device" };
  const AT = { concept: "Concept", cad: "CAD", sim: "Simulation model", system: "System", isaac: "Isaac Sim", device: "Real device" };
  const KIND = { record: "written down", sum: "added up", geometry: "computed", cad: "measured in the CAD", replay: "workflow replayed", process: "items traced",
    motion: "arm path planned", run: "simulator run", person: "accepted by a person" };
  const CHECKED = { records: "statements and sums", positions: "geometry and the replay of the batch, without forces", forces: "a run in the simulator, with forces" };
  const BINDING = { as_written: ["As written", "The step must be done the way the request writes it (its order, its tool, its condition)."],
    result: ["Result only", "Only the outcome of the step is asked; the way is the system's to choose."] };
  const STATE = { pass: "passes", fail: "fails", unknown: "could not be told", stated: "stated, not checked", error: "did not finish" };
  const word = (map, k) => (map[k] ? [].concat(map[k])[0] : String(k || "").replace(/_/g, " "));
  const none = (v) => v === null || v === undefined || v === "" || (Array.isArray(v) && !v.length);
  const when = (t) => String(t || "").slice(0, 16).replace("T", " ");
  const cap = (t) => (t ? t.charAt(0).toUpperCase() + t.slice(1) : "");
  const planned = (v) => (v && (v.by || v.at) ? A.join([word(BY, v.by), v.at ? "at: " + word(AT, v.at) : ""]) : ""); // how a requirement is verified, and at which stage

  // The requirements of the project as the views use them. `design` may be handed in by a view that has read it already.
  async function load(design) {
    const P = S.P || {}, R = P.requirements || null, st = A.stage("concept");
    const lf = R && typeof R.links === "string" ? R.links : null; // links.json: every requirement through the stages
    const [D, V, L] = await Promise.all([design || (st.design ? A.readJson(st.design).catch(() => null) : null), R && R.file ? A.readJson(R.file).catch(() => null) : null,
      lf ? A.readJson(lf).catch(() => null) : null]);
    const links = {};
    ((L || {}).requirements || []).forEach((r) => { if (r && r.id) links[r.id] = r; });
    const byD = {}, byP = {}, byV = {}, ids = [], needs = {};
    const add = (list, into) => (list || []).forEach((r) => { if (r && r.id) { into[r.id] = r; if (ids.indexOf(r.id) < 0) ids.push(r.id); } });
    add((D || {}).requirements, byD);
    add((R || {}).rows, byP);
    add((V || {}).requirements, byV);
    ((D || {}).modules || []).forEach((m) => (m.requires || []).forEach((q) => { needs[q.id] = Object.assign({}, q, { module: m.id }); })); // what a module needs for a requirement (M01-R2)
    const rows = ids.map((id) => {
      const d = byD[id] || {}, p = byP[id] || {}, v = byV[id] || {}, of = (k) => (d[k] != null ? d[k] : v[k] != null ? v[k] : p[k] != null ? p[k] : null);
      const owners = ((D || {}).modules || []).filter((m) => (m.requirements || []).indexOf(id) >= 0).map((m) => m.id);
      const derived = v.link ? (v.link.derived || []).map((q) => Object.assign({}, needs[q.id] || {}, q))
        : Object.keys(needs).filter((k) => (needs[k].from || []).indexOf(id) >= 0).map((k) => Object.assign({ parts: null, status: null }, needs[k]));
      return { id: id, text: of("text") || "", group: of("group") || "", level: of("level"), limit: d.limit, unit: d.unit, source: d.source, parent: d.parent, rationale: d.rationale,
        assumptions: d.assumptions || [], accept: of("accept"), verify: of("verify"), binding: of("binding"), rev: of("rev"), history: d.history || [],
        link: p.link || (v.link || {}).status || null, modules: (v.link || {}).modules || owners, owners: owners, derived: derived,
        result: p.result || v.result || null, stale: !!p.stale, stale_why: p.stale_why || null,
        how: v.how, checked: v.checked, outside: v.outside, why: v.why, judged: v.judged, written: !!byD[id],
        functions: v.functions || ((D || {}).functions || []).filter((f) => (f.requirements || []).indexOf(id) >= 0).map((f) => { // the function it asks for, and the candidate taken
          const rec = ((D || {}).combinations || []).filter((k) => k.id === ((D || {}).selection || {}).recommended)[0];
          const got = (((D || {}).morph || {}).picks || (rec || {}).picks || {})[f.id], c = (f.candidates || []).filter((x) => x.id === got)[0];
          return { id: f.id, text: f.text, candidates: (f.candidates || []).length, chosen: c ? { id: c.id, name: c.name, stands: (c.screen || {}).status } : null,
            modules: (((D || {}).morph || {}).realized_by || {})[got] || [], parts: null };
        }),
        evidence: v.evidence || ((D || {}).checks || []).filter((c) => c.requirement === id).map((c) => ({ stage: "concept", check: c.id, kind: c.kind, status: c.status, reason: c.reason })) };
    });
    const linkOf = {}; // a module requirement in the CAD: its state there, and the requirements it comes from
    rows.forEach((r) => r.derived.forEach((q) => {
      const x = linkOf[q.id] = linkOf[q.id] || { status: q.status, why: q.why, parts: q.parts, parents: [] };
      if (x.parents.indexOf(r) < 0) x.parents.push(r);
    }));
    return { judged: !!(R && R.rows), rows: rows, row: (id) => rows.filter((r) => r.id === id)[0] || null, needs: needs, linkOf: linkOf, design: D, record: V,
      problems: Array.isArray((V || {}).problems) ? V.problems : null, // what the verification found, each followed back to a stage
      links: L ? links : null, index: (L || {}).index || null, // by requirement: {function, structure, behaviour}; index: from a row, a body or a joint back to them
      said: { link: (V || {}).links || {}, result: (V || {}).results || {} } };
  }

  // ---- the two states of a requirement, as chips ----
  function linkChip(M, status) {
    return status ? A.chip(word(LINK, status), "lk " + status, { title: "In the CAD: " + (((M || {}).said || {}).link || {})[status] || "In the CAD: " + (LINK[status] || [0, ""])[1] }) : null;
  }
  // The result; before it, a notice when it was judged on something that has changed since (the old result stays, dimmed).
  function resultChips(M, row, id) {
    if (!row || !row.result) return null;
    const said = ((M || {}).said || {}).result || {}, pre = id ? row.id + " " : "";
    const chip = A.chip(pre + word(RESULT, row.result), "rs " + row.result + (row.stale ? " old" : ""),
      { title: (id ? row.id + ": " + row.text + "\n" : "") + (row.stale ? "The result as it was judged before the change. " : "") + "Verification: " + (said[row.result] || (RESULT[row.result] || [0, ""])[1]) });
    const again = A.chip(pre + "Re-verification needed", "stale", { title: (id ? row.id + ": " + row.text + "\n" : "") + (row.stale_why || "What this result was judged on has changed since.")
      + (id ? "\nJudged before the change: " + word(RESULT, row.result) : "") });
    return row.stale ? (id ? again : [again, chip]) : chip;
  }
  // A module requirement (M01-R2): its place in the CAD, and apart from it the result of each requirement it comes from.
  // found, why: its state in the CAD as the view reads it from the trace that is there now (it goes before the record)
  function needChips(M, id, found, why) {
    const x = (M && M.linkOf[id]) || null, status = found || (x && x.status) || null, parents = x ? x.parents.filter((r) => r.result) : [];
    return [status ? A.chip(word(NEED, status), "lk " + (status === "unresolved" ? "partly_linked" : status),
      { title: "In the CAD: " + (why || (!found && x && x.why) || (NEED[status] || [0, ""])[1]) }) : null,
    parents.slice(0, 3).map((r) => resultChips(M, r, true)),
    parents.length > 3 ? A.chip("+" + (parents.length - 3), "", { title: parents.slice(3).map((r) => r.id + " " + word(RESULT, r.result)).join(", ") }) : null];
  }

  // ---- where a piece of evidence is in the views ----
  function toEvidence(e) {
    if (e.stage === "concept") { S.query = /^C\d+/.test(e.check || "") ? { tab: "checks", check: e.check } : { tab: "requirements" }; A.go("concept", null, true); }
    else if (e.stage === "cad" && e.module) { S.query = { tab: e.check === "parts" || e.check === "unresolved" ? "requirements" : "cautions" }; A.go("cad", e.module, true); }
    else if (e.stage === "sim" && e.module) A.go("sim", e.module);
    else if (e.stage === "system" || e.stage === "isaac") { S.query = /^S\d+/.test(e.check || "") ? { tab: "checks", check: e.check } : {}; A.go("system", null, true); }
  }
  const reachable = (e) => e.stage === "concept" || e.stage === "system" || e.stage === "isaac" || ((e.stage === "cad" || e.stage === "sim") && !!e.module && !!A.moduleOf(e.module));

  // ---- one requirement in full ----
  // opts: mode "plan" (written and planned: Concept) | "cad" (where it is in the design, before the simulation) | "result" (after the run),
  //   edit (the plan can be changed here), pick(id) (another requirement), toModule(q) (a module requirement in its CAD), toEvidence(e)
  // How the requirement is carried out, as the tool recorded it when a stage ended: by function, by structure and by behaviour.
  // Every row is an id with what it does; a click shows it where it lives.
  function carried(M, row, mode, opts) {
    const L = (M.links || {})[row.id];
    if (!L) return null;
    const R = U.problems.linkRows(L), n = R.count, few = (k, one) => k + " " + one + (k === 1 ? "" : "s");
    const groups = [["function", "By function", "what must happen for it, and the way taken", few((L.function || []).length, "function")],
      ["structure", "By structure", "the modules, what each needs for it, the parts that provide that and the body of the model each part is in", A.join([few(n.needs, "need"), few(n.parts, "part")])],
      ["behaviour", "By behaviour", "the process step, its operations, the joints that carry each out, the steps of the CAD record and the rows of the replay",
        A.join([few(n.operations, "operation"), few(n.rows, "row")])]].filter((g) => R[g[0]].length);
    if (!groups.length) return h("span", { class: "sub", text: "Nothing is recorded yet on how it is carried out." });
    return h("div", { class: "carried" }, h("div", { class: "sub", text: "How it is carried out" }), groups.map((g) => h("details", { class: "sect", open: (g[0] === "behaviour" && mode === "result") || groups.length === 1 },
      h("summary", { title: g[2] }, g[1], h("span", { class: "sub num", text: "  " + g[3] })),
      U.problems.chain(R[g[0]], { tree: true, opts: { toRow: opts.toRow, toCheck: opts.toCheck, toRequirement: opts.toRequirement } }))));
  }

  function detail(M, row, opts) {
    opts = opts || {};
    const mode = opts.mode || "plan", blank = (text) => h("span", { class: "sub", text: text || "not recorded" });
    const kv = (pairs) => { const rows = pairs.filter((x) => x && x[1] !== null && x[1] !== undefined); return rows.length ? h("dl", { class: "kv" }, rows.map(([k, v]) => [h("dt", { text: k }), h("dd", {}, v)])) : null; };
    const sect = (title, open, body) => h("details", { class: "sect", open: !!open }, h("summary", {}, title), h("div", { class: "stack", style: "gap:6px" }, body));
    const other = (id) => { const r = M.row(id); return h("button", { class: "chip id", type: "button", text: id, title: r ? r.text : "not among the requirements",
      onclick: (e) => { e.stopPropagation(); if (r && opts.pick) opts.pick(id); } }); };
    const v = row.verify || {}, kids = M.rows.filter((r) => r.parent === row.id), j = row.judged;

    // 3, 4: where it comes from and why
    const source = sect("Source and rationale", mode === "plan", kv([
      ["Source", none(row.source) ? blank() : row.source],
      row.parent ? ["Parent", [other(row.parent), " ", h("span", { class: "sub", text: (M.row(row.parent) || {}).text || "" })]] : null,
      kids.length ? ["Refined by", h("span", { class: "row wrap" }, kids.map((r) => other(r.id)))] : null,
      ["Rationale", none(row.rationale) ? blank() : row.rationale],
      row.assumptions.length ? ["Assumptions", h("ul", { class: "plain" }, row.assumptions.map((t) => h("li", { text: t })))] : null,
      row.limit != null ? ["Limit", A.join([String(row.limit), row.unit]).replace(" · ", " ")] : null,
      row.binding ? ["Binding", [word(BINDING, row.binding), (BINDING[row.binding] || [])[1] ? h("div", { class: "sub", text: BINDING[row.binding][1] }) : null]] : null,
      row.level ? ["Level", row.level] : null]));

    // 5: how it is verified, and what counts as met
    const canEdit = !!opts.edit && row.written;
    const plan = sect("Verification plan", mode !== "result" || row.result === "not_run", [kv([
      ["Acceptance", none(row.accept) ? blank() : row.accept],
      ["Verified by", planned(v) || blank()],
      ["Conditions", none(v.conditions) ? blank() : v.conditions],
      ["Method", none(v.method) ? blank() : v.method]]),
    canEdit ? h("div", { class: "row wrap" }, h("span", { class: "grow sub", text: A.waitNote() }),
      h("button", { type: "button", text: "Edit plan", disabled: A.busy(), title: "Source, rationale, acceptance and how it is verified: saved at once, nothing is designed again",
        onclick: (e) => { e.stopPropagation(); editPlan(M, row); } }),
      h("button", { class: "ghost", type: "button", text: "Change the statement", disabled: A.busy(), title: "The wording, the level or the limit: the concept is opened again for it",
        onclick: (e) => { e.stopPropagation(); A.changeConcept(row.id + ": ", "Change the statement of " + row.id); } })) : null]);

    // where the design carries it
    const need = (q) => h("li", { class: opts.toModule && q.module ? "pick" : "", onclick: opts.toModule && q.module ? (e) => { e.stopPropagation(); opts.toModule(q); } : null },
      h("div", { class: "head" }, A.chip(q.id, "id"), q.status ? A.chip(word(NEED, q.status), "lk " + (q.status === "unresolved" ? "partly_linked" : q.status)) : null,
        h("span", { class: "grow" }), q.parts ? h("span", { class: "sub num", text: q.parts.length + (q.parts.length === 1 ? " part" : " parts") }) : null,
        opts.toModule && q.module ? h("span", { class: "sub", text: "in " + q.module + " ›" }) : null),
      q.text ? h("div", { class: "note", text: q.text }) : null, q.why ? h("div", { class: "note", text: "Why not: " + q.why }) : null,
      !none(q.accept) ? h("div", { class: "note", text: "Acceptance: " + q.accept }) : null);
    const toFunction = opts.toFunction || ((f) => { S.query = Object.assign({ tab: "options" }, f.chosen ? { cand: f.chosen.id } : {}); A.go("concept", null, true); });
    const STANDS = (U.options || {}).STANDS || {};
    const chain = (f) => h("li", { class: "pick", title: "Open the candidates of this function", onclick: (e) => { e.stopPropagation(); toFunction(f); } }, // function, candidate taken, modules, parts
      h("div", { class: "head" }, A.chip(f.id, "id"), h("span", { class: "text", text: f.text || "" }), h("span", { class: "grow" }),
        h("span", { class: "sub", style: "white-space:nowrap", text: f.candidates != null ? f.candidates + (f.candidates === 1 ? " candidate ›" : " candidates ›") : "" })),
      f.chosen ? h("div", { class: "row wrap chain" }, h("span", { class: "sub", text: "taken" }), A.chip(f.chosen.id, "id"), h("b", { text: f.chosen.name || "" }),
        f.chosen.stands ? A.chip((STANDS[f.chosen.stands] || [f.chosen.stands])[0], "st " + f.chosen.stands) : null,
        (f.modules || []).length ? [h("span", { class: "sub", text: "→" }), f.modules.map((id) => A.chip(id, "id"))] : h("span", { class: "sub", text: "→ no module carries it out" }),
        f.parts ? h("span", { class: "sub num", text: "→ " + f.parts.length + (f.parts.length === 1 ? " part" : " parts") }) : null)
        : h("div", { class: "note", text: "No candidate is taken for it." }));
    const design = sect("In the design", mode === "cad" || mode === "plan", [
      row.functions.length ? h("ul", { class: "list needs" }, row.functions.map(chain)) : null,
      row.link ? h("div", { class: "row wrap" }, linkChip(M, row.link), h("span", { class: "sub", text: cap(M.said.link[row.link] || (LINK[row.link] || [0, ""])[1]) + "." })) : null,
      row.modules.length ? h("div", { class: "row wrap" }, h("span", { class: "sub", text: "Carried by" }),
        row.modules.map((id) => h("button", { class: "chip id", type: "button", text: id, title: ((A.moduleOf(id) || {}).name || "") + ": open its CAD",
          onclick: (e) => { e.stopPropagation(); if (opts.toModule) opts.toModule({ module: id }); else A.go("cad", id); } }))) : h("span", { class: "sub", text: "No module carries it." }),
      row.derived.length ? h("ul", { class: "list needs" }, row.derived.map(need))
        : row.modules.length ? h("span", { class: "sub", text: "No module states what it needs for it." }) : null,
      carried(M, row, mode, opts)]);

    // 6: what came of it, with the evidence
    const ev = row.evidence, worst = (e) => ["fail", "error", "unknown", "stated"].indexOf(e.status) + 1 || 9;
    const line = (e) => h("li", {}, h("div", { class: "head" }, h("span", { class: "dot " + (e.status || ""), title: STATE[e.status] || e.status || "" }),
      A.chip(A.join([word(AT, e.stage), e.module]), "scope", { title: e.version ? "Made from version " + A.short(e.version) : null }),
      e.check ? ((opts.toEvidence || toEvidence) && reachable(e) ? h("button", { class: "chip id", type: "button", text: e.check, title: "Show it where it was checked",
        onclick: (x) => { x.stopPropagation(); (opts.toEvidence || toEvidence)(e, row); } }) : A.chip(e.check, "id")) : null,
      e.kind ? h("span", { class: "sub", text: word(KIND, e.kind) }) : null, h("span", { class: "grow" }),
      e.file ? h("a", { href: A.fileUrl(e.file), target: "_blank", rel: "noopener", text: "file", title: e.file, onclick: (x) => x.stopPropagation() }) : null),
    h("div", { class: "note" + (e.status === "fail" || e.status === "error" ? " bad" : ""), text: e.reason || (e.has != null ? "has " + e.has + ", needs " + e.needs + " " + (e.unit || "") : STATE[e.status] || "") }));
    const sorted = ev.slice().sort((a, b) => worst(a) - worst(b)), first = sorted.filter((e, i) => worst(e) < 9 || i < 4), rest = sorted.filter((e) => first.indexOf(e) < 0);
    const versions = j ? A.join([j.rev != null ? "requirement rev " + j.rev : j.requirement ? "requirement " + A.short(j.requirement) : "", j.design ? "design " + A.short(j.design) : "",
      Object.keys(j.cad || {}).map((k) => "CAD " + k + " " + A.short(j.cad[k])).join(", "), Object.keys(j.sim || {}).map((k) => "model " + k + " " + A.short(j.sim[k])).join(", "),
      j.system ? "system " + A.short(j.system) : "", j.isaac ? "Isaac run " + A.short(j.isaac) : ""]) : "";
    const result = sect("Verification result", mode === "result" || row.result === "fail" || row.result === "error" || row.stale, [
      row.result ? h("div", { class: "row wrap" }, resultChips(M, row), h("span", { text: row.why || "" }))
        : h("span", { class: "sub", text: ev.length ? "No result is recorded for it. The checks of the concept that name it:" : "Nothing has judged it yet." }),
      row.stale ? h("div", { class: "note bad", text: "Re-verification needed: " + (row.stale_why || "what it was judged on has changed since") }) : null,
      (M.problems || []).some((p) => (p.requirements || []).indexOf(row.id) >= 0) ? h("div", { class: "sub", text: "Related problems",
        title: "What the checks found on the elements this requirement is linked to. It does not by itself say that the requirement fails." }) : null,
      (M.problems || []).filter((p) => (p.requirements || []).indexOf(row.id) >= 0).map((p) => h("div", { class: "row wrap problem" },
        h("span", { class: "dot " + (p.severity === "error" ? "error" : "fail") }), h("button", { class: "chip id", type: "button", text: p.id, title: "Where it comes from, where to go back and the recommended fix",
          onclick: (e) => { e.stopPropagation(); if (opts.toProblem) opts.toProblem(p); else { S.query = { tab: "problems", problem: U.problems.idOf(p) }; A.go("system", null, true); } } }),
        h("span", { class: "text clamp", text: p.reason || "", title: p.reason || null }),
        (p.back_to || {}).stage ? A.chip("\u2190 " + A.join([U.problems.SHORT[p.back_to.stage] || p.back_to.stage, p.back_to.module]), "back", { title: "The stage to go back to" }) : null)),
      row.outside ? h("div", { class: "note", text: "It is shown by a test on the real device, which this project does not carry out." }) : null,
      kv([row.how ? ["Judged by", A.join([row.how === "tool" ? "the tool" : row.how === "person" ? "a person" : row.how, row.checked ? "looked at " + word(CHECKED, row.checked) : ""])] : null,
        versions ? ["Judged on", h("span", { class: "mono", text: versions })] : null]),
      ev.length ? [h("ul", { class: "list ev" }, first.map(line)),
        rest.length ? h("details", { class: "more" }, h("summary", { text: rest.length + " more that pass" }), h("ul", { class: "list ev" }, rest.map(line))) : null]
        : row.result && row.result !== "not_run" ? h("span", { class: "sub", text: "No evidence is recorded." }) : null]);

    // 7: its revisions
    const record = sect("Record", false, [h("div", { class: "sub", text: row.rev != null ? "Revision " + row.rev : "No revision is recorded for it." }),
      row.history.length ? h("table", { class: "t tight" }, h("tbody", {}, row.history.slice().reverse().map((x) => h("tr", {}, h("td", { class: "num", text: "rev " + x.rev }),
        h("td", { class: "sub", style: "white-space:nowrap", text: when(x.time) }), h("td", { text: x.by || "" }), h("td", { text: x.change || "" }))))) : null]);

    const order = { plan: [source, plan, design, result, record], cad: [design, plan, result, source, record], result: [result, plan, design, source, record] }[mode];
    return h("div", { class: "reqdetail", onclick: (e) => e.stopPropagation() }, order);
  }

  // ---- the plan of a requirement, changed in place (concept --edit): no agent session, nothing is designed again ----
  // need: the row is what a module needs for a requirement (M01-R2), which has a rationale, an acceptance and a way to verify only
  function editPlan(M, row, need) {
    const dialog = document.getElementById("dialog"), v = row.verify || {}, assumed = row.assumptions || [];
    const area = (value, rows) => h("textarea", { rows: rows || 2, value: value || "" }), text = (value) => h("input", { type: "text", value: value || "" });
    const select = (map, value, empty) => h("select", {}, [h("option", { value: "", text: empty || "not set", selected: !value })]
      .concat(Object.keys(map).map((k) => h("option", { value: k, text: [].concat(map[k])[0], selected: k === value }))));
    const others = {};
    M.rows.filter((r) => r.id !== row.id).forEach((r) => { others[r.id] = r.id + "  " + (r.text.length > 60 ? r.text.slice(0, 57) + "..." : r.text); });
    const f = { accept: area(row.accept), by: select(BY, v.by), at: select(AT, v.at), conditions: area(v.conditions), method: area(v.method), rationale: area(row.rationale),
      assumptions: area(assumed.join("\n"), 3), source: text(row.source), parent: select(others, row.parent, "none"),
      binding: select(BINDING, row.binding) };
    const field = (label, node, hint) => h("label", { class: "field" }, h("span", { class: "sub", text: label }), node, hint ? h("span", { class: "sub hint", text: hint }) : null);
    const send = () => { // only what changed is sent
      const out = { id: row.id }, same = (a, b) => (a || "") === (b || ""), val = (k) => f[k].value.trim();
      if (!same(val("accept"), row.accept)) out.accept = val("accept");
      if (!same(val("by"), v.by) || !same(val("at"), v.at) || !same(val("conditions"), v.conditions) || !same(val("method"), v.method)) {
        out.verify = Object.assign({}, v, { by: val("by") || null, at: val("at") || null, conditions: val("conditions"), method: val("method") });
      }
      if (!same(val("rationale"), row.rationale)) out.rationale = val("rationale");
      const lines = val("assumptions").split(/\r?\n/).map((t) => t.trim()).filter(Boolean);
      if (!need && lines.join("\n") !== assumed.join("\n")) out.assumptions = lines;
      if (!need && !same(val("source"), row.source)) out.source = val("source");
      if (!need && !same(val("parent"), row.parent)) out.parent = val("parent") || null;
      if (!need && !same(val("binding"), row.binding) && val("binding")) out.binding = val("binding");
      dialog.close();
      if (Object.keys(out).length > 1) A.run("concept", null, ["--edit"], { edit: { requirements: [out] } }); // a server from before this refuses the option
    };
    dialog.textContent = "";
    dialog.className = "wide";
    dialog.appendChild(h("div", { class: "stack", style: "gap:10px" }, h("h3", { text: "Edit the plan of " + row.id }),
      h("p", { class: "sub", text: row.text }),
      h("p", { class: "sub", text: "Saved at once as a new revision; nothing is designed again. " + (need ? "The wording is not changed here: ask for a change of the concept for that."
        : "The wording, the level and the limit are not changed here: use Change the statement for those.") }),
      field("Acceptance: what counts as met", f.accept),
      h("div", { class: "row", style: "gap:10px;align-items:flex-start" }, field("Verified by", f.by), field("At", f.at)),
      field("Conditions under which it is verified", f.conditions), field("Method", f.method),
      field("Rationale: why it is required", f.rationale), need ? null : field("Assumptions", f.assumptions, "one on a line"),
      need ? null : h("div", { class: "row", style: "gap:10px;align-items:flex-start" }, field("Source", f.source), field("Parent", f.parent), field("Binding", f.binding)),
      h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { type: "button", text: "Cancel", onclick: () => dialog.close() }),
        h("button", { class: "primary", type: "button", text: "Save", onclick: send }))));
    dialog.showModal();
  }

  // ---- the list: id, sentence and the two states; the picked sentence opens in full under its row ----
  // opts: those of detail(), and picked (an id to start with), onPick(row | null), head(M) (a node above the list)
  function pane(opts) {
    opts = opts || {};
    const node = h("div", { class: "reqs" });
    let M = null, picked = opts.picked || null;
    const only = { link: null, result: null };
    function pick(id, quiet) {
      picked = id && M && M.row(id) ? id : null;
      if (picked) { const r = M.row(picked); if (only.link && r.link !== only.link) only.link = null; if (only.result && !(only.result === "stale" ? r.stale : r.result === only.result)) only.result = null; }
      draw();
      reveal();
      if (!quiet && opts.onPick) opts.onPick(picked ? M.row(picked) : null);
    }
    function reveal() { const on = node.querySelector(".list > li.on"); if (on && on.scrollIntoView) on.scrollIntoView({ block: "nearest" }); }
    function draw() {
      node.textContent = "";
      if (!M) return;
      if (!M.rows.length) { node.appendChild(h("div", { class: "empty", text: "No requirement is written yet." })); return; }
      const count = (k, v) => M.rows.filter((r) => (v === "stale" ? r.stale : r[k] === v)).length;
      const filter = (k, v, text, cls) => (count(k, v) ? h("button", { class: "chip " + cls + (only[k] === v ? " sel" : ""), type: "button", "aria-pressed": String(only[k] === v),
        title: "Show only these", onclick: () => { only[k] = only[k] === v ? null : v; draw(); } }, text, h("b", { class: "num", text: count(k, v) })) : null);
      const top = opts.head ? opts.head(M) : null;
      if (top) node.appendChild(top);
      node.appendChild(M.judged ? h("div", { class: "reqsum" },
        h("span", { class: "sub", text: "In the CAD" }), h("div", { class: "row wrap" }, Object.keys(LINK).map((k) => filter("link", k, LINK[k][0], "lk " + k))),
        h("span", { class: "sub", text: "Verification" }), h("div", { class: "row wrap" }, Object.keys(RESULT).map((k) => filter("result", k, RESULT[k][0], "rs " + k)),
          filter("result", "stale", "Re-verification needed", "stale")))
        : h("p", { class: "sub", text: "This project has no record yet of where each requirement is in the CAD or whether it is met: the requirements are shown as written." }));
      const rows = M.rows.filter((r) => (!only.link || r.link === only.link) && (!only.result || (only.result === "stale" ? r.stale : r.result === only.result)));
      const groups = [];
      rows.forEach((r) => { if (groups.indexOf(r.group) < 0) groups.push(r.group); });
      if (!rows.length) node.appendChild(h("p", { class: "sub", text: "No requirement is in this state." }));
      groups.forEach((g) => {
        if (g) node.appendChild(h("h2", { text: g }));
        node.appendChild(h("ul", { class: "list" }, rows.filter((r) => r.group === g).map((r) => h("li", { class: "pick" + (picked === r.id ? " on" : ""), "data-id": r.id,
          onclick: () => pick(picked === r.id ? null : r.id) },
        h("div", { class: "head req" }, A.chip(r.id, "id"), h("span", { class: "text", text: r.text }),
          h("span", { class: "states" }, r.level && r.level !== "must" ? A.chip(r.level) : null, linkChip(M, r.link), resultChips(M, r))),
        picked === r.id ? detail(M, r, Object.assign({}, opts, { pick: (id) => pick(id) })) : null))));
      });
    }
    return { node: node, set: (m) => { M = m; if (picked && !M.row(picked)) picked = null; draw(); reveal(); if (picked && opts.onPick) opts.onPick(M.row(picked)); },
      pick: pick, reveal: reveal, picked: () => picked, row: () => (M && picked ? M.row(picked) : null), model: () => M };
  }

  U.reqs = { load: load, pane: pane, detail: detail, editPlan: editPlan, linkChip: linkChip, resultChips: resultChips, needChips: needChips, toEvidence: toEvidence,
    planned: planned, LINK: LINK, RESULT: RESULT };
})();
