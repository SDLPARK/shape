/* SDLForge UI: the chart of candidates of the concept (design.json: functions, combinations, selection, morph).
 * For each function the workflow needs, the candidates that were looked at and how each stands; the combinations that were
 * examined and the one that is recommended, with a short reason; what is left to confirm. The grounds open on a click.
 * The person can take another combination or other candidates: that is one command (concept --select), which starts a
 * design session. Nothing here is scored or ranked. */
(function () {
  "use strict";
  const U = window.SDLFORGE_UI, A = U.app, h = A.h, S = A.S;
  // how a candidate stands (screen.status), and a combination (state.status): the word shown, and what it means
  const STANDS = { kept: ["Stands", "Nothing speaks against it."], open: ["Not decided", "Something is missing to decide it."],
    needs_person: ["Needs your agreement", "It changes the way the request writes a step: only the person can allow that."],
    dropped: ["Dropped", "It does not meet a requirement that must hold."] };
  const STATE = { feasible: ["Can be designed", "Its candidates stand and nothing conflicts."], open: ["Not decided", "A point of it is not settled."],
    needs_person: ["Needs your agreement", "A candidate of it changes the request: only the person can allow that."],
    infeasible: ["Cannot be designed", "A candidate of it is dropped, or two of them conflict."] };
  const VERDICT = { recommended: "Recommended", alternative: "Alternative", rejected: "Rejected" };
  const ASPECT = { requirements: "Requirements", order: "Order of the steps", handover: "Handover of the item", interface: "Interfaces", shared: "Shared parts" };
  const MEETS = { yes: ["meets", "pass"], no: ["does not meet", "fail"], open: ["not decided", "unknown"] };
  const LEFT = { candidate: "candidate", unknown: "open value", combination: "combination", depends: "would change it", confirm: "to confirm", person: "your agreement" };
  const when = (t) => String(t || "").slice(0, 16).replace("T", " ");
  const stChip = (map, s) => (s ? A.chip((map[s] || [s])[0], "st " + s, { title: (map[s] || [])[1] || null }) : null);
  const who = (by) => (by === "agent" ? "the agent" : by === "person" ? "the person" : by + " in the person's place");

  // opts: cite(id) (a source of the design as a node), toRequirement(id), onPick(module ids | null) (what a candidate is carried out by),
  //   cand, combo (ids that start open)
  function pane(opts) {
    opts = opts || {};
    const node = h("div", { class: "opts" });
    const open = {};
    let D = null, choice = null, note = ""; // choice: {combo: "K03"} or {picks: {F01: "F01-C"}}, what the person is about to take
    if (opts.cand) open[opts.cand] = true;
    if (opts.combo) open[opts.combo] = true;
    const cands = () => [].concat.apply([], (D.functions || []).map((f) => (f.candidates || []).map((c) => Object.assign({ fn: f.id }, c))));
    const cand = (id) => cands().filter((c) => c.id === id)[0] || null;
    const combo = (id) => (D.combinations || []).filter((k) => k.id === id)[0] || null;
    const picksNow = () => (D.morph || {}).picks || (combo((D.selection || {}).recommended) || {}).picks || {};
    const reqChip = (id) => h("button", { class: "chip id", type: "button", text: id, title: "Open this requirement",
      onclick: (e) => { e.stopPropagation(); if (opts.toRequirement) opts.toRequirement(id); } });
    const cite = (id) => (opts.cite ? opts.cite(id) : A.chip(id, "id"));
    const taken = () => (!choice ? {} : choice.combo ? (combo(choice.combo) || {}).picks || {} : choice.picks); // the person's pending picks, by function
    function toggle(id, modules) {
      open[id] = !open[id];
      draw();
      if (opts.onPick) opts.onPick(open[id] && modules ? modules : null);
    }
    function take(f, c) { // a candidate for its function (and for those it also does); taking the recommended one again drops the pick
      const mine = choice && choice.picks ? choice.picks : {}, now = picksNow();
      [f.id].concat(c.merges || []).forEach((F) => { if (now[F] === c.id) delete mine[F]; else mine[F] = c.id; });
      choice = Object.keys(mine).length ? { picks: mine } : null;
      draw();
    }
    function send() {
      const words = choice.combo ? [choice.combo] : Object.keys(choice.picks).map((F) => F + "=" + choice.picks[F]);
      A.confirmThen("This starts a design session: the agent examines your choice and, if nothing conflicts, designs the modules again for it. The concept shown now is replaced.",
        "Start", () => A.run("concept", null, ["--select"].concat(words, note.trim() ? ["--reply", note.trim()] : [])).then((ok) => { if (ok) { choice = null; note = ""; draw(); } }));
    }

    function refused(st, X) { // what the person asked for (--select) and the design does not follow: it was examined and not taken
      const asked = st.asked || null, now = picksNow(), off = asked ? Object.keys(asked).filter((F) => asked[F] !== now[F]) : [];
      if (!off.length || st.chosen_by === "person") return null;
      const ids = off.map((F) => asked[F]), k = (D.combinations || []).filter((c) => Object.keys(asked).every((F) => (c.picks || {})[F] === asked[F]))[0];
      const said = (X.confirm || []).filter((t) => ids.concat(k ? [k.id] : []).some((id) => String(t).indexOf(id) >= 0));
      return h("div", { class: "note bad refused" }, h("b", { text: "Your choice was not taken: " }), off.map((F) => F + " \u2192 " + ((cand(asked[F]) || {}).name || asked[F])).join(", ") + ".",
        (said.length ? said : (X.confirm || []).slice(-1)).map((t) => h("div", { text: t })));
    }
    function summary() {
      const M = D.morph || {}, X = D.selection || {}, st = A.stage("concept").selection || {}, rec = combo(M.recommended || X.recommended), left = M.remaining || [];
      return h("div", { class: "optsum" },
        h("div", { class: "row wrap" }, h("span", { class: "sub", text: "Recommended" }), rec ? [A.chip(rec.id, "id"), h("b", { text: rec.name || "" })] : h("b", { text: "no combination" }),
          h("span", { class: "grow" }),
          st.chosen_by ? A.chip("chosen by " + who(st.chosen_by), st.chosen_by === "agent" || st.chosen_by === "person" ? "" : "stale") : null,
          "accepted" in st ? A.chip(st.accepted ? "accepted by " + who(st.accepted.by) : "not accepted by a person yet", st.accepted && st.accepted.by === "person" ? "" : "stale",
            { title: st.accepted ? when(st.accepted.time) : "Accepting the concept takes this combination to the CAD." }) : null),
        X.why ? h("p", { text: X.why }) : null,
        refused(st, X),
        h("div", { class: "row wrap" }, Object.keys(picksNow()).map((F) => { const c = cand(picksNow()[F]); return A.chip(F + " → " + (c ? c.name : picksNow()[F]), "", { title: c ? c.principle || "" : "" }); })),
        M.procedure ? h("div", { class: "note" }, A.dot(M.procedure.status === "pass" ? "pass" : "unknown"), " Order of the work: " + (M.procedure.why || "")) : null,
        h("div", { class: "row wrap sub" }, A.join([(D.functions || []).length + " functions",
          cands().length + " candidates: " + ["kept", "open", "needs_person", "dropped"].filter((s) => cands().some((c) => (c.screen || {}).status === s))
            .map((s) => cands().filter((c) => (c.screen || {}).status === s).length + " " + { kept: "stand", open: "not decided", needs_person: "need your agreement", dropped: "dropped" }[s]).join(", "),
          M.examined != null ? M.examined + " combinations examined" + (M.possible != null ? " of " + M.possible + " that the candidates allow" : "") : ""]),
        left.length ? h("button", { class: "chip stale", type: "button", text: left.length + " left to confirm", onclick: () => { const x = node.querySelector(".leftover"); if (x) x.scrollIntoView({ block: "start" }); } }) : null));
    }
    function card(f, c) {
      const s = (c.screen || {}).status, on = !!open[c.id], now = picksNow()[f.id] === c.id, mine = taken()[f.id] === c.id, M = D.morph || {};
      const by = (M.realized_by || {})[c.id] || [], unknown = (id) => (D.unknowns || []).filter((u) => u.id === id)[0];
      const kv = (pairs) => h("dl", { class: "kv" }, pairs.filter((x) => x && x[1]).map(([k, v]) => [h("dt", { text: k }), h("dd", {}, v)]));
      const list = (rows) => (rows && rows.length ? h("ul", { class: "plain" }, rows.map((t) => h("li", {}, t))) : null);
      return h("div", { class: "cand" + (s ? " s-" + s : "") + (now ? " now" : "") + (mine && !now ? " mine" : "") + (on ? " shown" : ""), onclick: () => toggle(c.id, by) },
        h("div", { class: "row wrap" }, A.chip(c.id, "id"), h("b", { text: c.name || "" })),
        h("div", { class: "row wrap" }, stChip(STANDS, s), now ? A.chip("taken", "on", { title: "The recommended combination takes it." }) : null,
          mine && !now ? A.chip("your choice", "sel") : null,
          (c.merges || []).length ? A.chip("also does " + c.merges.join(", "), "", { title: "One device for these functions too" }) : null,
          (c.screen || {}).late ? A.chip("added later", "", { title: "Added after the combinations were first examined" }) : null),
        on ? h("div", { class: "more", onclick: (e) => e.stopPropagation() }, c.principle ? h("p", { text: c.principle }) : null,
          kv([s && s !== "kept" && ((c.screen || {}).why || []).length ? ["Why " + STANDS[s][0].toLowerCase(), list(c.screen.why)] : null,
            c.changes ? ["Changes the request", c.changes] : null,
            c.agreed || (c.screen || {}).agreed ? ["The person agreed", "“" + (c.agreed || c.screen.agreed) + "”"] : null,
            c.unused ? ["In no combination", c.unused] : null,
            (c.conditions || []).length ? ["Applies when", list(c.conditions)] : null,
            (c.unknowns || []).length ? ["Rests on", list(c.unknowns.map((id) => { const u = unknown(id); return [A.chip(id, "id"), " " + (u ? A.join([u.what, u.assumed ? "taken as: " + u.assumed : "nothing is assumed", u.decided_by ? u.decided_by + " decides" : ""]) : "")]; }))] : null,
            (c.evidence || []).length ? ["Sources", h("span", { class: "row wrap" }, c.evidence.map(cite))] : null,
            by.length ? ["Carried out by", h("span", { class: "row wrap" }, by.map((id) => A.chip(id, "id")))] : null]),
          (c.meets || []).length ? h("table", { class: "t tight meets" }, h("tbody", {}, c.meets.map((m) => h("tr", {},
            h("td", { style: "white-space:nowrap" }, A.dot((MEETS[m.status] || [0, ""])[1]), " " + (MEETS[m.status] || [m.status])[0]), h("td", {}, reqChip(m.requirement)),
            h("td", { text: m.why || "" }), h("td", { class: "proof" }, A.basis(m.basis), (m.evidence || []).map(cite)))))) : null,
          h("div", { class: "row" }, h("span", { class: "grow sub", text: s === "dropped" ? "A dropped candidate cannot be taken." : s === "needs_person" && !now ? "Taking it is your agreement to the change." : "" }),
            now && !mine ? null : h("button", { type: "button", text: mine ? "Do not take it" : "Take this candidate", disabled: s === "dropped" || A.busy(), onclick: () => take(f, c) }))) : null);
    }
    function combination(k) {
      const s = (k.state || {}).status, on = !!open[k.id], M = D.morph || {}, now = k.id === (M.recommended || (D.selection || {}).recommended), mine = !!choice && choice.combo === k.id;
      return h("li", { class: "pick combo" + (now ? " now" : "") + (mine ? " mine" : ""), onclick: () => toggle(k.id) },
        h("div", { class: "head req" }, A.chip(k.id, "id"), h("b", { class: "text", text: k.name || "" }),
          h("span", { class: "states" }, mine ? A.chip("your choice", "sel") : null, k.verdict ? A.chip(VERDICT[k.verdict] || k.verdict, "vd " + k.verdict) : null, stChip(STATE, s))),
        h("div", { class: "row wrap" }, Object.keys(k.picks || {}).map((F) => { const c = cand(k.picks[F]); return A.chip(F + " → " + (c ? c.name : k.picks[F]), c && (c.screen || {}).status === "dropped" ? "off" : ""); })),
        k.why ? h("div", { class: "note", text: k.why }) : null,
        on ? h("div", { class: "more", onclick: (e) => e.stopPropagation() },
          ((k.state || {}).why || []).length ? h("ul", { class: "plain" }, k.state.why.map((t) => h("li", { text: t }))) : null,
          (k.checks || []).length ? h("table", { class: "t tight meets" }, h("tbody", {}, k.checks.map((c) => h("tr", {},
            h("td", { style: "white-space:nowrap" }, A.dot(c.status === "ok" ? "pass" : c.status === "conflict" ? "fail" : "unknown"), " " + (c.status || "")),
            h("td", { style: "white-space:nowrap", text: ASPECT[c.on] || c.on || "" }), h("td", { text: c.why || "" }), h("td", { class: "proof" }, A.basis(c.basis), (c.evidence || []).map(cite))))))
            : h("div", { class: "sub", text: "It was not examined point by point." }),
          h("div", { class: "row" }, h("span", { class: "grow sub", text: s === "infeasible" ? "A combination that cannot be designed cannot be taken." : s === "needs_person" && !now ? "Taking it is your agreement to the change." : "" }),
            now ? null : h("button", { type: "button", text: mine ? "Do not take it" : "Take this combination", disabled: s === "infeasible" || A.busy(),
              onclick: () => { choice = mine ? null : { combo: k.id }; draw(); } }))) : null);
    }
    function comparison() { // the combinations side by side, criterion by criterion: words and numbers with units, no sum
      const X = D.selection || {}, crit = X.criteria || [], ks = (D.combinations || []).filter((k) => (k.compare || []).length);
      if (!crit.length || !ks.length) return null;
      const says = (k, id) => (k.compare || []).filter((c) => c.criterion === id)[0];
      return [h("h2", { text: "Comparison" }), h("table", { class: "t compare" }, h("thead", {}, h("tr", {}, h("th"), ks.map((k) => h("th", {}, A.chip(k.id, "id"), " " + (k.name || ""))))),
        h("tbody", {}, crit.map((c) => h("tr", {}, h("td", { title: c.why || null }, h("b", { text: c.name || c.id }), (c.from || []).map((r) => [" ", reqChip(r)]), c.why ? h("div", { class: "sub", text: c.why }) : null),
          ks.map((k) => { const x = says(k, c.id); return h("td", {}, x ? [x.says + " ", A.basis(x.basis), (x.evidence || []).map(cite)] : h("span", { class: "sub", text: "not compared" })); }))))),
      h("p", { class: "sub", text: "No score and no rank: the combinations are compared in words and numbers." })];
    }
    function bar() { // what the person is about to take, with words for the agent
      if (!choice) return null;
      const got = taken(), asks = Object.keys(got).map((F) => got[F]).filter((id, i, all) => all.indexOf(id) === i).map(cand) // one candidate may be taken for two functions
        .filter((c) => c && (c.screen || {}).status === "needs_person");
      const box = h("textarea", { rows: 2, placeholder: "Words for the agent (optional)", value: note, oninput: (e) => { note = e.target.value; } });
      return h("div", { class: "choice" }, h("div", { class: "row wrap" }, h("b", { text: "Your choice" }),
        choice.combo ? [A.chip(choice.combo, "id"), h("span", { text: (combo(choice.combo) || {}).name || "" })]
          : Object.keys(choice.picks).map((F) => A.chip(F + " → " + ((cand(choice.picks[F]) || {}).name || choice.picks[F]), "sel")),
        h("span", { class: "grow" }), h("button", { class: "ghost", type: "button", text: "Clear", onclick: () => { choice = null; draw(); } })),
      asks.map((c) => h("div", { class: "note", text: "Taking " + c.id + " is your agreement: " + ((c.screen || {}).why || []).join("; ") })), box,
      h("div", { class: "row" }, h("span", { class: "grow sub", text: A.waitNote() || "A design session examines it and designs the modules again for it." }),
        h("button", { class: "primary", type: "button", text: "Design with this choice", disabled: A.busy(), onclick: send })));
    }
    function draw() {
      node.textContent = "";
      if (!D) return;
      if (!(D.functions || []).length) { node.appendChild(h("div", { class: "empty", text: "This concept has no chart of functions and candidates." })); return; }
      const X = D.selection || {}, left = (D.morph || {}).remaining || [];
      node.appendChild(h("div", { class: "stack", style: "gap:10px" }, summary(),
        h("h2", { text: "Functions and candidates" }),
        D.functions.map((f) => h("div", { class: "fn" },
          h("div", { class: "row wrap" }, A.chip(f.id, "id"), h("b", { class: "text", text: f.text || "" }), h("span", { class: "states" }, (f.requirements || []).map(reqChip))),
          f.given ? h("div", { class: "note", text: "The request fixes the way: \u201c" + f.given + "\u201d" }) : null, f.single ? h("div", { class: "note", text: "One candidate: " + f.single }) : null,
          h("div", { class: "cands" }, (f.candidates || []).map((c) => card(f, c))))),
        (D.combinations || []).length ? [h("h2", { text: "Combinations" }), h("ul", { class: "list" }, D.combinations.map(combination))] : null,
        comparison(),
        (X.depends_on || []).length ? [h("h2", { text: "What would change the recommendation" }), h("ul", { class: "list" }, X.depends_on.map((x) => h("li", {},
          h("div", { class: "head" }, x.unknown ? A.chip(x.unknown, "id") : null, h("span", { class: "text", text: "If " + (x.if || "") }), h("span", { class: "grow" }),
            x.then ? [h("span", { class: "sub", text: "then" }), h("button", { class: "chip id", type: "button", text: x.then, onclick: () => { open[x.then] = true; draw(); } })] : h("span", { class: "sub", text: "no other combination" })))))] : null,
        left.length ? [h("h2", { class: "leftover", text: "Left to confirm " + left.length }), h("ul", { class: "list" }, left.map((x) => h("li", {},
          h("div", { class: "head", style: "align-items:baseline" }, A.chip(LEFT[x.kind] || x.kind, "scope"), x.id ? A.chip(x.id, "id") : null, h("span", { class: "text", text: x.text || "" })))))] : null));
      const b = bar();
      if (b) node.appendChild(b);
    }
    let told = false;
    return { node: node, show: (id) => { open[id] = true; if (D) draw(); },
      set: (d) => {
        D = d;
        if (choice && choice.combo && !combo(choice.combo)) choice = null;
        draw();
        const by = opts.cand && open[opts.cand] ? ((D.morph || {}).realized_by || {})[opts.cand] : null;
        if (!told && by && opts.onPick) { told = true; opts.onPick(by); }
      },
      reveal: () => { const x = node.querySelector(".cand.shown, .combo .more"); if (x && x.scrollIntoView) x.scrollIntoView({ block: "nearest" }); } };
  }

  U.options = { pane: pane, STANDS: STANDS };
})();
