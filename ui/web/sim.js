/* SDLForma UI: the Simulation view, a review of the model the system proposes.
 * How the CAD works is said first. Every question then comes with the proposed answer, where that answer is from
 * (a source, an estimate, or nothing yet), and for a joint a slider that moves it in the view. The person changes
 * what is wrong; a changed value shows in the view at once; approving sends the answers as they stand. */
(function () {
  "use strict";
  const U = window.SDLFORMA_UI, A = U.app, h = A.h, S = A.S, H = U.helpers;
  const CONV = { m: { mm: 1e-3, cm: 1e-2, m: 1 }, rad: { deg: Math.PI / 180, rad: 1 }, kg: { kg: 1, g: 1e-3 },
    "kg/m^3": { "kg/m^3": 1, "g/cm^3": 1000 }, N: { N: 1 }, "N*m": { "N*m": 1 }, "m/s": { "mm/s": 1e-3, "m/s": 1 },
    "rad/s": { "deg/s": Math.PI / 180, "rad/s": 1 } };
  let openFirst = false; // the order of the questions on the page, kept from module to module
  const empty = (a) => a === null || a === undefined || (typeof a === "string" && !a.trim()) || (Array.isArray(a) && !a.length);
  const answered = (q) => !empty(q.answer) || (q.kind === "text" && !!String(q.text || "").trim());
  const tidy = (v) => { const r = Math.round(v * 1e10) / 1e10; return Object.is(r, -0) ? 0 : r; };
  const same = (a, b) => { // an answer against the proposed one
    if (Array.isArray(a) || Array.isArray(b)) return Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((v, i) => same(v, b[i]));
    if (typeof a === "number" && typeof b === "number") return Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(a), Math.abs(b));
    if (a && b && typeof a === "object" && typeof b === "object") return Object.keys(Object.assign({}, a, b)).every((k) => same(a[k], b[k])); // a row of moves
    return (empty(a) && empty(b)) || a === b;
  };
  const unitsOf = (q) => {
    const fields = q.kind === "numbers" ? q.fields || [] : [""];
    let units = String(q.unit || "").split(",").map((u) => u.trim());
    if (units.length === 1) units = fields.map(() => units[0]);
    return units;
  };
  function words(q, value) { // a value as a person reads it: 0.06 m is 60 mm
    if (empty(value)) return "";
    if (typeof value === "string") return value;
    if (Array.isArray(value) && value.some((v) => v && typeof v === "object")) return value.length + (value.length === 1 ? " move" : " moves");
    const units = unitsOf(q), one = (v, k) => {
      const table = CONV[units[k]] || {}, shown = Object.keys(table)[0] || units[k] || "";
      return v === null ? "?" : tidy(v / (table[shown] || 1)) + (shown ? " " + shown : "");
    };
    return Array.isArray(value) ? value.map(one).join(q.rule === "limits" ? " to " : ", ") : typeof value === "number" ? one(value, 0) : JSON.stringify(value);
  }

  // A value of the model that no person confirmed, by how it came to be open: the worst first. The last two are closed at first.
  const OPEN = [["rejected", "not applied", "The answer was sent and the tool did not take it into the model."],
    ["never_asked", "never asked", "The question was written and put to nobody."],
    ["unknown", "no value given", "Asked, and nobody gave a value: left empty or answered unknown."],
    ["assumed", "assumed by the tool", "Not asked: a default of the tool."],
    ["kept", "estimate, not looked at", "A proposed body or joint that no person looked at: it stays an estimate."],
    ["unseen_proposal", "proposal, not looked at", "A proposed value that went into the model without a look."]];
  const FIELD = { velocity: "top speed", effort: "force or torque", acceleration: "acceleration", effort_velocity: "force and speed", mass_kg: "mass",
    actuated: "driven or pushed", limits: "range", home: "start position", density_kg_m3: "density of the material", motions: "order of the motions",
    up_axis: "which way is up", default_body: "the fixed body", joint: "the joint as proposed", body: "one rigid body", lower: "lower limit", upper: "upper limit",
    mass: "mass", velocity_limit: "top speed", effort_limit: "force or torque", question: "question of the agent" };
  function openTarget(x) { // the joint or the body an open value belongs to, and what of it is open
    const m = /^(joints|bodies)\[(.+?)\]\.?(.*)$/.exec(x.what || ""), joint = x.joint || (m && m[1] === "joints" ? m[2] : null);
    const field = x.field || (m ? m[3] : x.what || ""), last = String(field).split(".").pop();
    return { joint: joint, body: x.body || (m && m[1] === "bodies" ? m[2] : null),
      field: last === "status" ? (joint ? "is a joint" : "moves as one body") : FIELD[last] || field };
  }

  // The questions of one module (kinematics.json and dynamics.json) as a form; an answer is written to its file at once.
  // model: what the view offers (joint(name), look(bodies, joint), value(name), move(name, value), play(name, range, turns, each)).
  function questionnaire(sim, model, onState) {
    const node = h("div", {}), items = [], pending = {};
    let timer = null, opened = null;
    const changed = (q) => !!q.proposed && !same(q.answer, q.proposed.answer);
    const jointOf = (q) => q.joint || (typeof q.target === "string" && model.joint(q.target) ? q.target : null);
    const lead = (joint) => { const k = joint && (model.joint(joint) || {}).mimic; return k && model.joint(k.joint) ? k.joint : null; }; // the joint it follows, if it follows one
    const driven = (q) => { const j = jointOf(q); return lead(j) || j; };
    async function flush(all) {
      clearTimeout(timer);
      if (all) items.forEach((it) => { pending[it.file + "#" + it.q.id] = it; });
      const files = {};
      Object.keys(pending).forEach((k) => {
        const it = pending[k], row = { id: it.q.id, answer: it.q.answer, text: it.q.text, seen: !!it.q.seen };
        if (it.q.proposed && (changed(it.q) || !empty(it.q.proposed.answer))) row.answered_by = it.q.answered_by = changed(it.q) ? "person" : "proposal";
        (files[it.file] = files[it.file] || []).push(row);
        delete pending[k];
      });
      if (Object.keys(files).length) await A.api("PUT", "/api/p/" + S.name + "/answers", { files: files });
    }
    function keep(it) {
      pending[it.file + "#" + it.q.id] = it;
      clearTimeout(timer);
      timer = setTimeout(() => flush().catch((e) => A.notify(e.message)), 500);
      state();
    }
    function state() {
      const need = items.filter((it) => it.part === "kinematics");
      onState({ total: items.length, required: need.length, left: need.filter((it) => !answered(it.q) || it.error).length,
        open: items.filter((it) => !answered(it.q)).length, errors: items.filter((it) => it.error).length,
        changed: items.filter((it) => changed(it.q) && answered(it.q) && !empty(it.q.proposed.answer)).length, // a proposal that was changed
        filled: items.filter((it) => changed(it.q) && answered(it.q) && empty(it.q.proposed.answer)).length, // an answer where nothing was proposed
        seen: items.filter((it) => it.q.seen).length,
        bare: items.filter((it) => it.q.proposed && empty(it.q.proposed.answer)), // asked without a proposed answer
        proposed: items.filter((it) => it.q.proposed).length, flush: flush });
      items.forEach((it) => {
        if (!it.node) return;
        it.node.classList.toggle("filled", answered(it.q) && !it.error);
        it.node.classList.toggle("seen", !!it.q.seen);
        if (it.mark) it.mark();
      });
    }
    function range(joint) { // the limits answered here for a joint, else those of the model as it stands
      const j = model.joint(joint) || {}, it = items.filter((x) => x.q.rule === "limits" && jointOf(x.q) === joint)[0];
      const a = it && it.q.answer;
      if (Array.isArray(a) && a.length === 2 && a.every((v) => typeof v === "number") && a[0] < a[1]) return a;
      return j.type === "continuous" ? [-Math.PI, Math.PI] : typeof j.lower === "number" && typeof j.upper === "number" && j.lower < j.upper ? [j.lower, j.upper] : null;
    }
    function look(it) { // the bodies and the joint of a question in the view; looking at a question counts as having seen it
      opened = it;
      items.forEach((x) => x.node.classList.toggle("on", x === it));
      const q = it.q, joint = jointOf(q);
      model.look([].concat(q.targets || (typeof q.target === "string" ? [q.target] : [])), joint);
      if (!q.seen) { q.seen = true; keep(it); }
    }
    function follow(it) { // an answer that changed: the view follows it
      const q = it.q, joint = jointOf(q), r = joint && range(joint);
      if (!joint || !r || lead(joint)) return;
      if (q.rule === "limits") items.forEach((x) => { if (x.slide && driven(x.q) === joint) x.slide.range(r[0], r[1]); });
      const v = q.rule === "home" && typeof q.answer === "number" ? q.answer : Math.min(Math.max(model.value(joint), r[0]), r[1]);
      model.move(joint, v);
      items.forEach((x) => { if (x.slide && driven(x.q) === joint) x.slide.show(v); });
    }
    function row(it, n) {
      const q = it.q, kind = q.kind, p = q.proposed || null, joint = jointOf(q), error = h("div", { class: "bad" });
      const ans = h("div", { class: "ans" });
      const note = kind === "text" ? null : h("input", { type: "text", class: "note", placeholder: "note (optional)", value: q.text || "" });
      const unknown = h("button", { class: "chip" + (q.answer === "unknown" ? " on" : ""), type: "button", text: "unknown" });
      function set(value, message) {
        it.error = message || null;
        error.textContent = message || "";
        if (!message) {
          q.answer = value;
          q.text = kind === "text" ? (value === "unknown" ? q.text || "" : value) : note.value.trim();
          keep(it);
          follow(it);
        } else state();
        unknown.classList.toggle("on", q.answer === "unknown");
      }
      if (kind === "choice" || kind === "confirm") {
        const options = q.options || ["yes", "no"];
        const asIs = (o) => q.patches && Array.isArray(q.patches[o]) && !q.patches[o].length; // this answer changes nothing in the model
        const buttons = options.map((o) => h("button", { type: "button", class: (q.answer === o ? "on" : "") + (asIs(o) ? " asis" : ""), text: o, title: asIs(o) ? "Leaves the model as it is now" : null, onclick: () => {
          buttons.forEach((b) => b.classList.toggle("on", b.textContent === o));
          set(o);
        } }));
        ans.appendChild(options.join("").length + 11 * options.filter(asIs).length > 42 ? h("div", { class: "row wrap" }, buttons.map((b) => { b.classList.add("chip"); return b; }))
          : h("div", { class: "seg" }, buttons));
        unknown.addEventListener("click", () => { buttons.forEach((b) => b.classList.remove("on")); set("unknown"); });
      } else if (kind === "number" || kind === "numbers") {
        const fields = kind === "numbers" ? q.fields || [] : [""], units = unitsOf(q);
        const current = kind === "numbers" ? (Array.isArray(q.answer) ? q.answer : []) : [q.answer];
        const inputs = fields.map((name, k) => {
          const table = CONV[units[k]] || {}, shown = Object.keys(table)[0] || units[k];
          const unit = Object.keys(table).length > 1 ? h("select", {}, Object.keys(table).map((u) => h("option", { value: u, text: u })))
            : h("span", { class: "sub", text: units[k] || "" });
          const has = typeof current[k] === "number";
          const input = h("input", { type: "text", inputmode: "decimal", placeholder: name || "value", "aria-label": name || "value",
            value: has ? String(tidy(current[k] / (table[shown] || 1))) : "" });
          return { input: input, unit: unit, factor: () => table[unit.value || shown] || 1, name: name };
        });
        const read = () => {
          if (inputs.every((x) => !x.input.value.trim())) return set(kind === "numbers" ? [] : "", null);
          const values = inputs.map((x) => (/^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(x.input.value.trim()) ? tidy(parseFloat(x.input.value) * x.factor()) : NaN));
          if (values.some((v) => Number.isNaN(v))) return set(null, fields.length > 1 ? fields.length + " numbers are needed." : "A number is needed.");
          if (["mass", "density", "acceleration"].indexOf(q.rule) >= 0 && values[0] <= 0) return set(null, "The value must be greater than 0.");
          if (q.rule === "limits" && !(values[0] < values[1])) return set(null, fields[0] + " must be smaller than " + fields[1] + ".");
          if (q.rule === "effort_velocity" && Math.min.apply(null, values) <= 0) return set(null, "Both values must be greater than 0, or choose unknown.");
          const lim = q.rule === "home" && joint ? range(joint) : null;
          if (lim && !(lim[0] <= values[0] && values[0] <= lim[1])) return set(null, "The home position must lie inside the limits answered above.");
          set(kind === "numbers" ? values : values[0]);
        };
        inputs.forEach((x) => {
          ans.appendChild(h("label", { class: "row", style: "gap:4px" }, x.name ? h("span", { class: "sub", text: x.name }) : null, x.input, x.unit));
          x.input.addEventListener("change", read);
          if (x.unit.tagName === "SELECT") x.unit.addEventListener("change", read);
        });
        unknown.addEventListener("click", () => { inputs.forEach((x) => { x.input.value = ""; }); set("unknown"); });
      } else if (kind === "steps") { // the order of the motions: a row is one move (joint, where to, when, how fast); what the form does not show stays in its row
        const offered = (q.context || {}).joints || [], names = offered.filter((x) => !lead(x)), tiedTo = offered.filter((x) => lead(x));
        let rows = Array.isArray(q.answer) ? q.answer.filter((r) => r && typeof r === "object").map((r) => Object.assign({}, r)) : [];
        const table = h("div", { class: "steps" });
        const unit = (joint) => ((model.joint(joint) || {}).type === "prismatic" ? ["mm", 1e-3] : ["deg", Math.PI / 180]);
        const num = (text) => (/^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(String(text).trim()) ? parseFloat(text) : NaN);
        const wrong = () => { // the first thing that is wrong with the rows
          for (let i = 0; i < rows.length; i++) {
            const r = rows[i], lim = r.joint ? range(r.joint) : null, u = unit(r.joint), at = "Move " + (i + 1);
            if (!r.joint) return at + " needs a joint.";
            if (lead(r.joint)) return at + ": " + r.joint + " moves with " + lead(r.joint) + " and takes no move of its own. Take the move out, or give it to " + lead(r.joint) + ".";
            if (!r.wave && typeof r.to !== "number") return at + " needs a position.";
            if (!r.wave && lim && (r.to < lim[0] - 1e-9 || r.to > lim[1] + 1e-9)) return at + ": " + r.joint + " goes from " + tidy(lim[0] / u[1]) + " to " + tidy(lim[1] / u[1]) + " " + u[0] + ".";
            if ((r.start_s == null) === (r.after == null)) return at + " starts at a time or after an earlier move, one of the two.";
            if (r.start_s != null && !(r.start_s >= 0)) return at + " needs a start time of 0 s or later.";
            if (r.after != null && !(Number.isInteger(r.after) && r.after >= 0 && r.after < i)) return at + " can only follow an earlier move.";
            if (r.wait_s != null && !(r.wait_s >= 0)) return at + " needs a wait of 0 s or longer.";
            if (r.speed != null && !(r.speed > 0)) return at + " needs a speed greater than 0, or none.";
          }
          return null;
        };
        const save = () => { const bad = wrong(); if (bad) set(null, bad); else set(rows.length ? rows.map((r) => Object.assign({}, r)) : ""); };
        const field = (value, hint, onValue, width) => {
          const x = h("input", { type: "text", inputmode: "decimal", placeholder: hint, "aria-label": hint, value: value == null || Number.isNaN(value) ? "" : String(Math.round(value * 1e4) / 1e4), style: "width:" + (width || 56) + "px" });
          x.addEventListener("change", () => { onValue(x.value.trim() ? num(x.value) : null); save(); });
          return x;
        };
        const show = (r) => { // the joint of a row in the view, where the row leaves it
          if (!r.joint || !model.joint(r.joint)) return;
          model.look([], r.joint);
          if (!r.wave && typeof r.to === "number") model.move(r.joint, r.to);
        };
        const drop = (i) => { // what followed the row taken out follows what that row followed
          const gone = rows[i];
          rows.splice(i, 1);
          rows.forEach((r) => {
            if (r.after == null) return;
            if (r.after === i) { delete r.after; if (gone.after != null) r.after = gone.after; else r.start_s = gone.start_s || 0; } else if (r.after > i) r.after -= 1;
          });
        };
        const draw = () => {
          table.textContent = "";
          rows.forEach((r, i) => {
            const u = unit(r.joint), w = r.wave || null;
            const joint = h("select", { "aria-label": "joint" }, names.concat(r.joint && names.indexOf(r.joint) < 0 ? [r.joint] : []).map((x) => h("option", { value: x, text: x, selected: x === r.joint })));
            joint.addEventListener("change", () => { r.joint = joint.value; draw(); save(); show(r); });
            const when = h("select", { "aria-label": "starts" }, [h("option", { value: "at", text: "at", selected: r.after == null })].concat(i ? [h("option", { value: "after", text: "after", selected: r.after != null })] : []));
            when.addEventListener("change", () => {
              if (when.value === "at") { delete r.after; delete r.wait_s; r.start_s = 0; } else { delete r.start_s; r.after = i - 1; }
              draw();
              save();
            });
            const prev = r.after != null ? h("select", { "aria-label": "the move it follows" }, rows.slice(0, i).map((x, k) => h("option", { value: String(k), text: "move " + (k + 1), selected: k === r.after }))) : null;
            if (prev) prev.addEventListener("change", () => { r.after = Number(prev.value); save(); });
            table.appendChild(h("div", { class: "move", onclick: (e) => { if (["BUTTON", "SELECT", "INPUT"].indexOf(e.target.tagName) < 0) show(r); } },
              h("b", { class: "sub num", text: (i + 1) + "." }), joint,
              lead(r.joint) ? h("span", { class: "bad", text: "moves with " + lead(r.joint) }) : null,
              w ? h("span", { class: "sub", title: "The joint shakes around where it stands; the form leaves it as it is", text: A.join(["shakes \u00b1" + Math.round((w.amplitude || 0) / u[1] * 1e3) / 1e3 + " " + u[0],
                w.frequency_hz != null ? w.frequency_hz + " Hz" : "", w.seconds != null ? w.seconds + " s" : ""]) })
                : [h("span", { class: "sub", text: "to" }), field(typeof r.to === "number" ? r.to / u[1] : null, "position", (v) => { r.to = v === null || Number.isNaN(v) ? null : tidy(v * u[1]); show(r); }),
                  h("span", { class: "sub", text: u[0] })],
              when,
              r.after == null ? [field(r.start_s, "time", (v) => { r.start_s = v; }, 44), h("span", { class: "sub", text: "s" })]
                : [prev, h("span", { class: "sub", text: "+" }), field(r.wait_s, "wait", (v) => { if (v === null) delete r.wait_s; else r.wait_s = v; }, 40), h("span", { class: "sub", text: "s" })],
              w ? null : [field(r.speed != null ? r.speed / u[1] : null, "speed", (v) => { if (v === null) delete r.speed; else r.speed = Number.isNaN(v) ? NaN : tidy(v * u[1]); }, 48),
                h("span", { class: "sub", text: u[0] + "/s" })],
              r.operation ? A.chip(r.operation, "id", { title: "The operation of the concept this move belongs to" }) : null,
              h("button", { class: "ghost", type: "button", text: "\u2715", title: "Take this move out", "aria-label": "Take move " + (i + 1) + " out", onclick: () => { drop(i); draw(); save(); } })));
          });
          table.appendChild(h("button", { class: "chip", type: "button", text: "+ move", onclick: () => {
            rows.push(Object.assign({ joint: names[0] || "", to: 0 }, rows.length ? { after: rows.length - 1 } : { start_s: 0 }));
            draw();
            save();
          } }));
        };
        draw();
        ans.appendChild(table);
        if (tiedTo.length) ans.appendChild(h("div", { class: "sub", text: "Not in the list, they move with another joint: " + tiedTo.map((x) => x + " (with " + lead(x) + ")").join(", ") + "." }));
        ans.style.display = "grid";
        unknown.style.justifySelf = "start";
        unknown.addEventListener("click", () => { rows = []; draw(); set("unknown"); });
      } else {
        const area = h("textarea", { rows: 2, value: q.answer && q.answer !== "unknown" ? q.answer : q.text || "", placeholder: "in your own words" });
        area.addEventListener("change", () => set(area.value.trim()));
        ans.appendChild(area);
        ans.style.display = "grid";
        unknown.style.justifySelf = "start";
        unknown.addEventListener("click", () => { area.value = ""; set("unknown"); });
      }
      ans.appendChild(unknown);
      if (note) { note.addEventListener("change", () => { if (answered(q)) { q.text = note.value.trim(); keep(it); } }); ans.appendChild(note); }
      // where the answer in the form comes from: the proposal with its basis and sources, or (an older questionnaire) the present value
      let from = null;
      if (p) {
        from = h("div", { class: "why" + (p.basis === "assumed" ? " assumed" : "") }, p.basis === "open" ? "No proposal: the sources do not say. "
          : ({ assumed: "Assumed, no source: ", calculated: "Worked out: " }[p.basis] || "Proposed: ") + (words(q, p.answer) || "none") + ". ",
          p.text ? h("span", { class: "said", text: p.text + " " }) : null, // the words that came with the proposal: a note field is too short to read them
          p.from ? h("span", { text: "From " + p.from + ". " }) : null,
          (p.evidence || []).map((e, k) => [k ? " · " : null, e.url ? h("a", { href: e.url, target: "_blank", rel: "noopener", title: e.title || null, text: A.join([e.id || "source", e.page]) })
            : A.join([e.id || e.title, e.page])]));
      } else {
        const value = q.current ? q.current.value : null;
        const known = value !== null && value !== undefined && !(Array.isArray(value) && value.every((v) => v === null));
        if (known) from = h("div", { class: "why", text: "now: " + (typeof value === "object" ? JSON.stringify(value) : value) +
          (q.current.status && q.current.status !== value ? " (" + q.current.status + ")" : "") });
      }
      const was = q.asked_before ? q.before || {} : null;
      const again = was ? h("div", { class: "why again" + (q.asked_before === "rejected" ? " bad" : "") }, "Asked before: " + (empty(was.answer) ? "no answer" : "the answer " + words(q, was.answer)) +
        ({ rejected: " was not applied", kept: " was not looked at and stayed an estimate", unknown: " was unknown" }[q.asked_before] || " (" + q.asked_before + ")") + (was.why ? ". " + was.why : ".")) : null;
      const marks = h("span", { class: "marks" });
      it.mark = () => {
        marks.textContent = "";
        if (p && answered(q) && changed(q)) {
          marks.appendChild(A.chip("changed", "on", { title: "Your value; the proposal was " + (words(q, p.answer) || "empty") }));
          marks.appendChild(h("button", { class: "chip", type: "button", text: "reset", title: "Back to the proposal", onclick: (e) => {
            e.stopPropagation();
            q.answer = empty(p.answer) ? "" : p.answer;
            q.text = p.text || "";
            it.error = null;
            const old = it.node;
            old.replaceWith(row(it, n));
            keep(it);
            follow(it);
            look(it);
          } }));
        } else if (p) marks.appendChild(A.basis(p.basis));
      };
      const leader = lead(joint), drive = leader || joint, r = drive && range(drive);
      it.slide = r ? H.motionControl({ name: drive, unit: (model.joint(drive) || {}).type === "prismatic" ? "m" : "rad", range: r }, model.value(drive), (v) => {
        if (opened !== it) look(it);
        const now = range(drive) || r;
        if (v === null) model.play(drive, now, (model.joint(drive) || {}).type === "continuous", (x) => items.forEach((o) => { if (o.slide && driven(o.q) === drive) o.slide.show(x); }));
        else { model.move(drive, v); items.forEach((o) => { if (o !== it && o.slide && driven(o.q) === drive) o.slide.show(v); }); }
      }) : null;
      const tied = leader ? h("div", { class: "why tied", text: "Moves with " + leader + ": it has no drive of its own. The slider moves " + leader + "." }) : null;
      const out = h("div", { class: "q" + (opened === it ? " on" : "") }, h("div", { class: "ask", title: q.why || null, onclick: () => look(it) },
        h("b", { text: n + "." }), h("span", { class: "grow", text: q.question || "" }), marks),
        from, again, ans, tied, it.slide, error);
      out.addEventListener("focusin", () => { if (opened !== it) look(it); });
      it.node = out;
      it.mark();
      return out;
    }
    (async function load() {
      try {
        for (const part of ["kinematics", "dynamics"]) {
          if (!sim[part]) continue;
          const doc = await A.readJson(sim[part]);
          (doc.questions || []).forEach((q) => items.push({ part: part, file: sim[part], q: q }));
        }
      } catch (e) { node.appendChild(h("p", { class: "err", text: e.message })); return; }
      items.forEach((it, k) => { it.n = k + 1; });
      const rank = (it) => { const pr = it.q.proposed; return !pr || pr.basis === "open" || empty(pr.answer) ? 0 : it.q.asked_before ? 1 : pr.basis === "estimate" ? 2 : 3; };
      const mixed = items.some((it) => rank(it) !== rank(items[0]));
      const list = () => { // as asked, or what needs a person first: no proposal, asked before, estimate, source (the numbers stay)
        node.textContent = "";
        if (mixed) node.appendChild(h("div", { class: "row", style: "gap:6px" }, h("span", { class: "sub", text: "Order" }), h("div", { class: "seg" }, [[false, "as asked"], [true, "open first"]].map(([v, name]) =>
          h("button", { type: "button", class: openFirst === v ? "on" : "", text: name, title: v ? "Without a proposal, then asked before, then estimates, then values from a source" : null, onclick: () => { openFirst = v; list(); } })))));
        ["kinematics", "dynamics"].forEach((part) => {
          const mine = items.filter((it) => it.part === part);
          if (!mine.length) return;
          node.appendChild(h("h2", { style: "margin:4px 0", text: part === "kinematics" ? "Kinematics" : "Dynamics · optional" }));
          (openFirst ? mine.slice().sort((a, b) => rank(a) - rank(b) || a.n - b.n) : mine).forEach((it) => node.appendChild(row(it, it.n)));
        });
        state();
      };
      list();
    })();
    return node;
  }

  A.views.sim = function (host) {
    const mods = () => A.modules().filter((m) => m.sim); // equipment that gets no CAD has no model either
    const first = () => {
      const t = A.todoFor("sim");
      return (t && t.module) || (mods().filter((m) => m.sim.status !== "done")[0] || mods()[0] || {}).id || null;
    };
    let active = S.module && A.moduleOf(S.module) ? S.module : first(), design = null, stage3d = null, play = null, review = null, shown = null, turn = 0;
    let sources = {}, collision = S.query.collision === "1";
    const traces = {}, notes = {};
    host.className = "cols v-sim";
    const list = h("section", { class: "box" }), page = h("section", { class: "box" }), side = h("section", { class: "box" });
    const head = h("header", {}), view = h("div"), caption = h("div", { class: "caption3d" }), blank = h("div", { class: "empty" });
    const holder = h("div", { class: "body", style: "display:flex;padding:8px" }, view);
    page.appendChild(head);
    page.appendChild(holder);
    page.appendChild(blank);
    host.appendChild(list);
    host.appendChild(page);
    host.appendChild(side);
    const stateOf = (m) => (A.waits("sim", m.id) ? "waiting" : (m.sim || {}).status || "idle");
    const still = (m) => !!m.static && !((m.sim || {}).record || (m.sim || {}).kinematics); // the concept said nothing moves, and stage 3 asked nothing
    const model = { // what the questions use of the 3D view
      joint: (name) => ((review || {}).joints || []).filter((j) => j.name === name)[0] || null,
      body: (name) => ((review || {}).bodies || []).filter((b) => b.name === name)[0] || null,
      value: (name) => (stage3d && stage3d.modules[active] ? stage3d.modules[active].values[name] || 0 : 0),
      move: (name, v) => { if (stage3d) { play.stop(); stage3d.setValues(active, { [name]: v }); } },
      play: (name, range, turns, each) => { if (stage3d) play.play(active, name, range, turns, each); },
      look: (bodies, joint) => { // lights up bodies; for a joint, the body it moves and its axis
        if (!stage3d || !review) return;
        const j = joint && model.joint(joint), names = (bodies || []).filter((n) => model.body(n));
        if (j && names.indexOf(j.child) < 0 && model.body(j.child)) names.push(j.child);
        stage3d.emphasise({ focus: names.length ? names.map((n) => ({ module: active, body: n })) : null });
        stage3d.showAxis(j && j.axis && j.origin ? { module: active, origin: j.origin, axis: j.axis } : null);
        caption.textContent = A.join([j ? "joint " + j.name + ", " + j.type + ", along the orange axis" : "", names.join(", ")]);
      },
    };
    if (U.available) {
      stage3d = new U.Stage3D(view, Object.assign(A.stageOptions(), { palette: true, onPick: (hit) => {
        const b = hit && hit.module === active && model.body(hit.body);
        model.look(b ? [b.name] : [], null);
        if (b) caption.textContent = b.name + ((b.leaf_names || []).length ? ": " + b.leaf_names.slice(0, 6).join(", ") + (b.leaf_names.length > 6 ? ", …" : "") : "");
      } }));
      play = H.player(stage3d);
      view.appendChild(caption);
    } else view.replaceWith(H.no3d());

    async function stage(m, sim) { // the model of the module in the view: the newest page of stage 3, else its CAD
      const rel = sim.review || (m.cad || {}).review, key = [m.id, rel, sim.status].join("|");
      holder.hidden = !rel;
      blank.hidden = !!rel;
      if (!rel) {
        shown = review = null;
        blank.textContent = "";
        blank.appendChild(h("div", { class: "stack", style: "align-items:center" },
          h("p", { text: sim.status === "running" ? "The agent is reading the CAD and proposing bodies and joints." : "No simulation model yet." }),
          A.runButton("sim", m.id, sim.status, "Convert to simulation")));
        return;
      }
      if (shown === key || !stage3d) return;
      shown = key;
      try {
        const data = await U.loadReview(A.fileUrl(H.dataOf(rel)));
        if (shown !== key || !stage3d.renderer) return;
        review = data;
        play.stop();
        stage3d.clear();
        stage3d.emphasise({ focus: null, active: null });
        stage3d.addModule(m.id, data, null, m.id);
        stage3d.setLabels(false);
        stage3d.showCollision(collision);
        stage3d.frame(m.id, true);
        caption.textContent = "";
      } catch (e) { A.notify(e.message); }
    }
    function explain(m, closed) { // how the CAD works, before anything is asked about it; closed once the model is made
      const ex = (traces[m.id] || {}).explain, parts = (traces[m.id] || {}).parts || [];
      if (!ex) return null;
      const bodies = (ids) => { // the bodies that hold the parts of a step
        const names = parts.filter((p) => (ids || []).indexOf(p.id) >= 0).map((p) => p.name);
        return ((review || {}).bodies || []).filter((b) => (b.leaf_names || []).some((n) => names.indexOf(n) >= 0)).map((b) => b.name);
      };
      return h("details", { class: "explain", open: !closed }, h("summary", { text: "How it works" }),
        ex.summary ? h("p", { text: ex.summary }) : null,
        (ex.steps || []).length ? h("ol", {}, ex.steps.map((s) => h("li", {}, h("button", { type: "button", onclick: () => {
          const own = s.motion && model.joint(s.motion), j = own && own.mimic && model.joint(own.mimic.joint) ? model.joint(own.mimic.joint) : own;
          model.look(bodies(s.parts), own ? own.name : null);
          if (j) model.play(j.name, j.type === "continuous" ? [0, 0] : [j.lower, j.upper], j.type === "continuous");
        } }, s.text, s.motion ? A.chip("moves") : null)))) : null);
    }
    function checks() { // what the tool's own checks found in the model in the view: the functional spaces that are not free
      const r = review || {}, names = r.checks_passed === false ? r.checks_failed || [] : [];
      if (!names.length) return null;
      const rows = names.map((n) => (r.spaces || []).filter((s) => s.name === n)[0] || { name: n });
      const at = (s) => [0, 1, 2].map((k) => s.bad_points.reduce((a, p) => a + p[k], 0) / s.bad_points.length);
      const pick = (s) => {
        if (stage3d) stage3d.selectMarker(s.name);
        caption.textContent = s.name + (s.basis ? ": " + s.basis : "");
        list.querySelectorAll("li").forEach((n) => n.classList.toggle("on", n.dataset.id === s.name));
      };
      const list = h("ul", { class: "list" }, rows.map((s) => h("li", { class: "pick", "data-id": s.name, title: s.basis || "", onclick: () => pick(s) },
        h("span", { class: "mono", text: s.name }), s.probes ? h("span", { class: "sub", text: " · " + s.failed_probes + " of " + s.probes + " points " + (s.kind === "void" ? "not free" : "fail") }) : null)));
      if (stage3d) stage3d.setMarkers(rows.filter((s) => (s.bad_points || []).length).map((s) => ({ id: s.name, module: active, position: at(s), status: "needs_change", title: s.name })), pick);
      return h("details", { class: "explain", style: "margin-top:8px" }, h("summary", {}, A.dot("fail"), " " + names.length + (names.length === 1 ? " check" : " checks") + " of this model fail"), list);
    }
    function seek(x) { // an open value or a question in the view: its joint with the body it moves, or its bodies
      const t = openTarget(x), bodies = (t.body ? [t.body] : []).concat((x.targets || []).filter((n) => typeof n === "string"));
      if (!t.joint && !bodies.length) return false;
      model.look(bodies, t.joint);
      return true;
    }
    // What no person confirmed, in one place: each value with the joint or body it belongs to and what the model holds for it.
    // live: the questions of the form that have no proposal, while the review is open (a click goes to the question).
    function openBlock(rows, live) {
      const box = h("div", { class: "openvals" }), n = rows.length + (live || []).length;
      const line = (x, more) => {
        const t = openTarget(x), aim = !!(t.joint || t.body);
        const li = h("li", { class: "pick", title: A.join([x.text, aim ? x.what : ""]) || null, onclick: () => {
          box.querySelectorAll("li.on").forEach((o) => o.classList.remove("on"));
          li.classList.add("on");
          seek(x);
          if (more) more();
        } }, h("div", { class: "head" }, aim ? A.chip(t.joint || t.body, "id", { title: t.joint ? "joint" : "body" }) : null,
          h("span", { class: aim ? "what" : "what long", text: t.field }), h("span", { class: "grow" }),
          x.used != null && x.used !== "" ? h("span", { class: "used", title: "What the model holds in its place", text: x.used }) : null));
        return li;
      };
      const grouped = (list) => { // the values of one joint or body stand together under its name
        const out = [];
        list.map((x) => ({ x: x, t: openTarget(x) })).sort((a, b) => (a.t.joint || a.t.body || "~").localeCompare(b.t.joint || b.t.body || "~")).forEach((r) => {
          const key = r.t.joint ? "joint " + r.t.joint : r.t.body ? "body " + r.t.body : null, last = out[out.length - 1];
          if (key && last && last.key === key) last.rows.push(r); else out.push({ key: key, rows: [r] });
        });
        return out.map((g) => {
          if (!g.key) return line(g.rows[0].x);
          const t = g.rows[0].t, li = h("li", { class: "pick", onclick: () => {
            box.querySelectorAll("li.on").forEach((o) => o.classList.remove("on"));
            li.classList.add("on");
            seek(g.rows[0].x);
          } }, h("div", { class: "head" }, A.chip(t.joint || t.body, "id"), h("span", { class: "sub", text: t.joint ? "joint" : "body" })),
            h("dl", { class: "kv vals" }, g.rows.map((r) => [h("dt", { title: A.join([r.x.text, r.x.what]) || null, text: r.t.field || "as proposed" }),
              h("dd", { class: "used", title: "What the model holds in its place" }, r.x.used != null && r.x.used !== "" ? r.x.used : "",
                r.x.why ? h("div", { class: "why", text: r.x.why }) : null)])));
          return li;
        });
      };
      box.appendChild(h("h2", { style: "margin:14px 0 2px", text: "Open values " + n }));
      box.appendChild(h("p", { class: "sub", text: n ? "What no person confirmed, and what the model holds in its place. A line shows its joint or body in the view."
        : "Nothing is open: every value was set or looked at by a person." }));
      if ((live || []).length) box.appendChild(h("details", { class: "explain", open: true, style: "margin-top:6px" },
        h("summary", { title: "A question of this review without a proposed answer" }, "no proposal ", h("span", { class: "sub num", text: live.length })),
        h("ul", { class: "list" }, live.map((it) => line({ what: it.q.id, targets: it.q.targets || [it.q.target], text: it.q.question,
          used: it.q.answer === "unknown" ? "answered unknown" : answered(it.q) ? "answered" : "" }, () => { if (it.node) it.node.scrollIntoView({ block: "center" }); })))));
      OPEN.concat(rows.map((x) => x.state).filter((k, i, all) => all.indexOf(k) === i && !OPEN.some((o) => o[0] === k)).map((k) => [k, String(k).replace(/_/g, " "), ""]))
        .forEach(([k, name, hint]) => {
          const mine = rows.filter((x) => x.state === k);
          if (mine.length) box.appendChild(h("details", { class: "explain", open: k !== "kept" && k !== "unseen_proposal", style: "margin-top:6px" },
            h("summary", { title: hint || null }, k === "rejected" ? [A.dot("fail"), " "] : null, name + " ", h("span", { class: "sub num", text: mine.length })),
            h("ul", { class: "list" }, grouped(mine))));
        });
      return box;
    }
    // Who answered: a person, or nobody. An answer sent in the person's place is not a person's review.
    function reviewBlock(rec, by) {
      const T = A.tally(rec), all = T.rows.length, box = h("div", { class: "tally" }), lists = h("div");
      const word = (v) => (v === undefined ? "" : typeof v === "string" ? v : JSON.stringify(v));
      const show = (rows, why) => { // the questions behind a number
        lists.textContent = "";
        lists.appendChild(h("ul", { class: "list", style: "margin:4px 0 0" }, rows.map((x) => {
          const li = h("li", { class: "pick", title: x.id || x.row || "", onclick: () => { lists.querySelectorAll("li.on").forEach((o) => o.classList.remove("on")); li.classList.add("on"); seek({ what: x.id || x.row, targets: x.targets }); } },
            h("div", { class: "note" }, x.question || x.row || x.id, x.final !== undefined ? h("span", { class: "mono" }, "  → " + word(x.final)) : null),
            why && (x.why || x.reason) ? h("div", { class: "note", text: x.why || x.reason }) : null);
          return li;
        })));
      };
      const row = (rows, text, hint, bad) => { // a number with what it counts; a click lists its questions
        const li = h("li", { class: (rows.length ? "pick" : "none") + (bad && rows.length ? " bad" : ""), title: hint, onclick: rows.length ? () => {
          const on = li.classList.contains("on");
          box.querySelectorAll("li.on").forEach((o) => o.classList.remove("on"));
          lists.textContent = "";
          if (!on) { li.classList.add("on"); show(rows, bad); }
        } : null }, h("b", { class: "num", text: rows.length }), h("span", { text: text }));
        return li;
      };
      const nobody = !T.set.length && !T.looked.length;
      box.appendChild(h("h2", { style: "margin:14px 0 4px", text: "Review" }));
      if ((by || []).length || (nobody && all)) box.appendChild(h("div", { class: "flag" }, A.dot("unknown"),
        h("span", { text: ((by || []).length ? "Sent by " + by.join(", ") + " in the person's place. " : "") + (nobody ? "No person looked at any of the " + all + " answers." : "") })));
      box.appendChild(h("ul", { class: "list counts" },
        h("li", { class: "head2" }, h("span", { text: "By a person" }), h("span", { class: "sub num", text: T.set.length + T.looked.length + " of " + all })),
        row(T.set, "set or changed by a person", "A value the person wrote or changed"),
        row(T.looked, "looked at and left as proposed", "The person opened the question and left the proposal"),
        h("li", { class: "head2" }, h("span", { text: "Without a person" }), h("span", { class: "sub num", text: T.unseen.length + T.alone.length + T.empty.filter((x) => !x.seen).length + " of " + all })),
        row(T.unseen, "sent without a look", "A proposal (or an answer) that went in while nobody had opened the question"),
        T.alone.length ? row(T.alone, "filled in with no person there", "Filled in by the run itself, for example as unknown") : null,
        T.empty.length ? row(T.empty, "left empty: no proposal, no answer", "Asked without a proposed answer and not answered: the model holds a stand-in value or none") : null,
        h("li", { class: "head2" }, h("span", { text: "What came of them" })),
        row(T.refused, "not applied by the tool", "Sent, and not taken into the model: these need another go", true),
        row(T.unknown, "answered unknown", "A stand-in value is in the model"),
        row(T.kept, "stay estimates", "A proposed body or joint nobody looked at is not marked as confirmed"),
        T.demoted.length ? row(T.demoted, "turned back to an estimate", "Written as confirmed while no person had looked: the tool set it back", true) : null));
      box.appendChild(lists);
      return box;
    }
    function physical(d, joints) { // mass, force, speed and acceleration of the model, each with where it is from: a result on force or weight is as good as these
      const KINDS = ["assumed", "calculated", "estimate", "source"], rows = [], type = {};
      (Array.isArray(joints) ? joints : []).forEach((j) => { if (j && j.name) type[j.name] = j.type; }); // the report names the type of each joint; the view may not have loaded yet
      Object.keys(d.bodies || {}).forEach((name) => { const x = d.bodies[name]; rows.push({ body: name, what: "mass", value: x.mass_kg, used: x.used, unit: " kg", basis: x.basis, from: x.from }); });
      Object.keys(d.joints || {}).forEach((name) => {
        const t = type[name] || (model.joint(name) || {}).type, lin = t === "prismatic", turn = t === "revolute" || t === "continuous"; // no unit rather than a wrong one
        const unit = { effort: lin ? " N" : turn ? " N m" : "", velocity: lin ? " m/s" : turn ? " rad/s" : "", acceleration: lin ? " m/s\u00b2" : turn ? " rad/s\u00b2" : "" };
        ["effort", "velocity", "acceleration"].forEach((k) => { const x = d.joints[name][k]; if (x) rows.push({ joint: name, what: FIELD[k], value: x.value, used: x.used, unit: unit[k], basis: x.basis, from: x.from }); });
      });
      const n = (k) => rows.filter((x) => x.basis === k).length, num = (v, unit) => (typeof v === "number" ? String(Math.round(v * 1e4) / 1e4) + unit : v == null ? "none" : String(v));
      let only = null;
      const table = h("div"), chips = h("span", { class: "row wrap", style: "display:inline-flex;gap:4px;margin-left:6px" });
      const draw = () => {
        chips.textContent = "";
        KINDS.filter(n).forEach((k) => chips.appendChild(h("button", { class: "chip" + (only === k ? " on" : ""), type: "button", title: "Show only these",
          onclick: (e) => { e.preventDefault(); only = only === k ? null : k; box.open = true; draw(); } }, A.basis(k), " " + n(k))));
        table.textContent = "";
        table.appendChild(h("table", { class: "t tight phys" }, h("tbody", {}, rows.filter((x) => !only || x.basis === only)
          .sort((a, b) => KINDS.indexOf(a.basis) - KINDS.indexOf(b.basis)).map((x) => h("tr", { class: "pick", onclick: () => model.look(x.body ? [x.body] : [], x.joint || null) },
            h("td", {}, x.joint || x.body, h("div", { class: "sub", text: x.what })),
            h("td", { class: "num" }, num(x.value, x.unit), x.used != null && x.used !== x.value ? h("div", { class: "sub", text: "in the model: " + num(x.used, x.unit) }) : null),
            h("td", {}, A.basis(x.basis), x.from ? h("div", { class: "sub", text: x.from }) : null))))));
      };
      const box = h("details", { class: "explain phys", style: "margin-top:10px" }, h("summary", {}, "Physical values", chips),
        n("assumed") ? h("p", { class: "sub", text: n("assumed") + " of " + rows.length + " are assumed: nothing states them and nothing gives them. A test with force and weight rests on them; a test of the motion alone does not." }) : null,
        table);
      draw();
      return box;
    }
    function summary(body, sim, m) { // the model that was made, and how its values came about
      const mine = turn;
      if (sim.report) A.readJson(sim.report).then((r) => {
        const c = r.counts || {}, bad = Array.isArray(r.checks_failed) ? r.checks_failed : []; // a list of names, or only their number
        body.appendChild(h("dl", { class: "kv" },
          h("dt", { text: "Checks" }), h("dd", {}, A.dot(r.checks_passed ? "pass" : "fail"), " ", h("span", { title: bad.join(", ") || null, text: r.checks_passed ? "passed" : bad.length && bad.length < 3 ? bad.join(", ") : ((bad.length || r.checks_failed || "") + " fail").trim() })),
          h("dt", { text: "Bodies" }), h("dd", { class: "num", text: c.bodies }),
          h("dt", { text: "Moving joints" }), h("dd", { class: "num", text: c.moving_joints }),
          c.locked_pending_joints ? [h("dt", { text: "Joints left fixed" }), h("dd", { class: "num", text: c.locked_pending_joints })] : null,
          h("dt", { text: "Mass" }), h("dd", { class: "num", text: c.total_mass_kg != null ? Number(c.total_mass_kg).toFixed(2) + " kg" : "?" }),
          h("dt", { text: "Isaac Sim" }), h("dd", { text: r.isaac_runtime_tested ? "loaded and run" : "not run yet" }),
          h("dt", { text: "Package" }), h("dd", { class: "mono", text: sim.package || "" })));
        if (r.dynamics) body.appendChild(physical(r.dynamics, r.joints));
      }).catch(() => {}).then(record);
      else if (sim.record || sim.open) record();
      else body.appendChild(h("div", { class: "empty", text: still(m) ? "" : sim.status === "running" ? "The questions appear here." : "Bodies, joints and what is still open appear here." }));
      function record() { // who answered, then every value that no person confirmed
        Promise.all([sim.record ? A.readJson(sim.record).catch(() => null) : null, A.decisions(), A.openValues(sim).catch(() => [])]).then(([rec, said, open]) => {
          if (mine !== turn) return;
          const sent = ((rec || {}).submitted || []).map((x) => x.by).filter((by, i, all) => by && by !== "person" && all.indexOf(by) === i); // who sent each round
          if (rec) body.appendChild(reviewBlock(rec, sent.length ? sent : A.standIns(said, "sim", m.id, "submit")));
          if (open.length || rec) body.appendChild(openBlock(open));
        });
      }
    }
    let problems = null; // read once, when the system says that some go back to a stage
    const found = ((A.stage("system") || {}).problems || {}).count, record = ((S.P || {}).requirements || {}).file;
    if (found && record) A.readJson(record).then((v) => { problems = (v || {}).problems || null; if (problems) draw(); }).catch(() => {});
    function draw() {
      list.textContent = "";
      list.appendChild(h("header", {}, h("h2", { text: "Modules" })));
      list.appendChild(h("div", { class: "body" }, h("ul", { class: "list" }, mods().map((m) =>
        h("li", { class: "pick" + (m.id === active ? " on" : ""), onclick: () => { active = m.id; S.module = m.id; S.query = {}; H.setHash(); draw(); } },
          h("div", { class: "head" }, A.dot(stateOf(m) === "done" && A.unverified(m.sim) ? "made" : stateOf(m)), A.chip(m.id, "id"), h("span", { class: "title", text: H.titleOf(m, design) })),
          stateOf(m) === "waiting" ? h("div", { class: "note", style: "color:var(--orange)", text: "needs you" })
            : still(m) ? h("div", { class: "note", text: "nothing moves" })
              : stateOf(m) === "done" && A.unverified(m.sim) ? h("div", { class: "note", title: (m.sim.verdict.open || []).join("\n"), text: "made, not verified" }) : null,
          (m.sim || {}).stale ? h("div", {}, A.staleChip(m.sim, m.id)) : null)))));
      const idle = mods().filter((m) => m.sim.status === "idle" || !m.sim.status);
      const alldone = mods().length && mods().every((m) => m.sim.status === "done");
      list.appendChild(h("footer", {}, idle.length > 1 ? h("button", { text: "Convert all", disabled: A.busy(), onclick: () => A.run("sim") }) : null,
        alldone ? h("button", { class: "primary", text: "To the system", onclick: () => A.go("system") }) : null));

      const m = A.moduleOf(active);
      head.textContent = "";
      side.textContent = "";
      const mine = ++turn;
      if (!m) { holder.hidden = true; blank.hidden = false; blank.textContent = "No module yet."; return; }
      const back = U.problems.hint(problems, "sim", m.id); // the problems of the verification that go back to this model
      if (back) side.appendChild(h("div", { class: "hintwrap" }, back));
      const todo = A.todoFor("sim", m.id), st = stateOf(m);
      const made = st === "done" && A.unverified(m.sim); // the package is there; its checks or open values are not settled
      // the questionnaire that is waiting is named by the request itself
      const sim = Object.assign({}, m.sim || {}, todo && todo.kind === "answers" ? todo.files || {} : {});
      head.appendChild(h("b", { text: m.id + " " + H.titleOf(m, design) }));
      if (sim.round) head.appendChild(A.chip("round " + sim.round));
      [A.staleChip(sim, m.id), h("span", { class: "grow" }), h("span", { class: "sub num", text: A.join([A.span(sim.seconds), A.money(sim.cost_usd)]) }),
        sim.log ? h("button", { class: "ghost", text: "log", onclick: () => A.showLog(sim.log) }) : null,
        stage3d ? h("button", { class: "chip" + (collision ? " on" : ""), type: "button", text: "Collision", "aria-pressed": String(collision), title: "The collision shapes, as orange lines",
          onclick: () => { collision = !collision; stage3d.showCollision(collision); draw(); } }) : null,
        sim.video ? h("button", { text: "Isaac Sim video", onclick: () => H.showVideo(sim.video) }) : null,
        sim.review ? h("a", { href: A.fileUrl(sim.review), target: "_blank", rel: "noopener", title: "The page of the tool, with the functional spaces", text: "full page" }) : null]
        .forEach((n) => { if (n) head.appendChild(n); });
      const drawn = stage(m, sim);
      const failing = () => { // the checks of the model in the view, once it has loaded
        const slot = h("div");
        drawn.then(() => { const node = mine === turn && checks(); if (node) slot.appendChild(node); });
        return slot;
      };
      if (still(m) && !(todo && todo.kind === "answers")) { // nothing moves: one fixed body, nothing to ask
        side.appendChild(h("header", {}, h("h2", { text: "Model" }), h("span", { class: "grow" }), A.dot(made ? "made" : st), h("span", { class: "sub", text: made ? "made, not verified" : st })));
        const body = h("div", { class: "body" }, A.verdictNote(sim.verdict), h("p", { text: "Nothing in this module moves. It becomes one fixed body, so there are no questions." }), explain(m, sim.status === "done"), failing());
        side.appendChild(body);
        summary(body, sim, m);
        if (st === "idle" && sim.status !== "running") side.appendChild(h("footer", {}, h("span", { class: "grow" }), A.runButton("sim", m.id, sim.status, "Convert to simulation")));
      } else if (st === "waiting" && sim.kinematics && (!todo || todo.kind === "answers")) {
        const count = h("span", { class: "sub num" }), submit = h("button", { class: "primary", text: "Approve", disabled: true,
          title: "Sends the answers as they stand: your changes, and the proposals you left" });
        let flush = null;
        side.appendChild(h("header", {}, h("h2", { text: "Review" }), h("span", { class: "grow" }), count));
        if (A.reopened()) side.appendChild(h("div", { class: "row", style: "padding:6px 12px 0;align-items:baseline" }, A.dot("waiting"),
          h("span", { class: "sub", text: "Stage 1 is open again: if the description of this module changes, its CAD and these questions are made anew." })));
        const lead = h("p", { class: "sub", style: "margin:8px 0" }), body = h("div", { class: "body" }, explain(m), failing(), lead);
        side.appendChild(body);
        const openSlot = h("div");
        let held = [], openKey = null; // what is open before the review ends: the questions without a proposal, and those not asked here
        const openNow = (bare) => {
          const key = JSON.stringify([held.length, bare.map((it) => [it.q.id, it.q.answer === "unknown" ? 2 : answered(it.q) ? 1 : 0])]);
          if (key === openKey) return;
          openKey = key;
          openSlot.textContent = "";
          if (held.length || bare.length) openSlot.appendChild(openBlock(held, bare));
        };
        if (sim.deferred) A.readJson(sim.deferred).then((d) => {
          held = ((d || {}).deferred || []).map((q) => ({ what: q.id, text: q.question, state: "never_asked", used: "not asked in this review" }));
          openNow([]);
        }).catch(() => {});
        drawn.then(() => { // the questions need the joints of the model that the view has loaded
          if (mine === turn) body.appendChild(openSlot);
          if (mine === turn) body.insertBefore(questionnaire(sim, model, (s) => {
            flush = s.flush;
            openNow(s.bare);
            lead.textContent = s.proposed ? "Each answer is filled in as proposed. Move a joint to see it, change what is wrong, then approve."
              : "Answer what you know and mark the rest unknown, then approve.";
            count.textContent = A.join([s.open ? s.open + " to answer" : "", s.changed ? s.changed + " changed" : "", s.filled ? s.filled + " answered" : "", s.seen + "/" + s.total + " looked at", A.waitNote()]);
            submit.disabled = s.left > 0 || s.errors > 0 || A.busy();
          }), body.lastChild);
        });
        const memo = h("input", { type: "text", class: "grow", placeholder: "A note with the answers (optional)", value: notes[m.id] || "",
          oninput: () => { notes[m.id] = memo.value; } });
        submit.addEventListener("click", async () => {
          submit.disabled = true;
          try { if (flush) await flush(true); await A.run("sim", m.id, ["--submit"].concat(memo.value.trim() ? ["--note", memo.value.trim()] : [])); } catch (e) { A.notify(e.message); }
          submit.disabled = A.busy(); // a command that did not start leaves the button to press again
        });
        side.appendChild(h("footer", {}, memo, submit));
      } else if (todo) {
        side.appendChild(h("header", {}, h("h2", { text: "Your turn" })));
        side.appendChild(h("div", { class: "body" }, A.todoBar("sim", m.id)));
      } else {
        side.appendChild(h("header", {}, h("h2", { text: "Model" }), h("span", { class: "grow" }), A.dot(made ? "made" : st), h("span", { class: "sub", text: made ? "made, not verified" : st })));
        const body = h("div", { class: "body" }, A.verdictNote(sim.verdict), explain(m, true), failing());
        side.appendChild(body);
        summary(body, sim, m);
      }
    }
    const cs = A.stage("concept");
    Promise.all([cs.design ? A.readJson(cs.design).catch(() => null) : null].concat(mods().filter((m) => (m.cad || {}).trace).map((m) =>
      A.readJson(m.cad.trace).then((t) => { traces[m.id] = t; }).catch(() => {})))).then((got) => {
      design = got[0];
      sources = H.sourcesOf(design, traces);
      draw();
      A.ready();
    });
    return { update: draw, dispose: () => { if (stage3d) stage3d.dispose(); } };
  };
})();
