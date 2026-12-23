"use strict";
(function () {
  const STYLE = "dialog.robots{width:min(720px,calc(100vw - 32px))}" +
    "dialog.robots .warn{border-left:3px solid #c0392b;padding:2px 0 2px 10px}" +
    "dialog.robots table{width:100%;border-collapse:collapse;font-size:12.5px}" +
    "dialog.robots th,dialog.robots td{text-align:left;padding:3px 6px;border-bottom:1px solid var(--line)}" +
    "dialog.robots .list{max-height:42vh;overflow:auto}" +
    "dialog.robots code{font-size:12px}" +
    "dialog.pick{width:min(640px,calc(100vw - 32px))}dialog.pick select,dialog.pick input[type=text],dialog.pick textarea{width:100%}" +
    "dialog.pick .own{border-left:2px solid var(--line);padding-left:12px}dialog.pick .facts{font-size:12px;color:var(--sub,#666);min-height:1.2em}";
  const PRIVATE = {
    arm: ["이 로봇팔은 사용할 수 있지만, 라이선스상 추후 공개는 불가능합니다.",
      "You can use this robot arm, but its licence does not allow you to share the project publicly later."],
    mobile: ["이 모바일 로봇은 사용할 수 있지만, 라이선스상 추후 공개는 불가능합니다.",
      "You can use this mobile robot, but its licence does not allow you to share the project publicly later."],
  };
  let seen = "", robots = null;

  function sim(r) {
    if (r.replay_only) return "Replay only (not yet in Isaac Sim)";
    return [r.motion ? "motion" : null, r.isaac ? "Isaac Sim" : null].filter(Boolean).join(", ") || "Layout only";
  }

  function rows(app, list, kind) {
    const h = app.h, mine = list.filter((r) => r.kind === kind);
    if (!mine.length) return null;
    const head = kind === "mobile" ? ["Mobile robot", "Size (mm)", "Payload", "Public sharing allowed", "Simulation"] : kind === "gripper" ? ["Gripper", "Opening", "Force", "Simulation"]
      : ["Robot arm", "Reach", "Payload", "Public sharing allowed", "Simulation"];
    return h("table", {}, h("tr", {}, head.map((t) => h("th", { text: t }))),
      mine.map((r) => h("tr", {},
        h("td", { text: [r.maker, r.model].filter(Boolean).join(" ") || r.id }),
        h("td", { text: kind === "mobile" ? (r.size_mm || []).join(" x ") : kind === "gripper" ? (r.opening_mm || []).join(" to ") + " mm" : r.reach_mm ? r.reach_mm + " mm" : "" }),
        h("td", { text: kind === "gripper" ? (r.grip_force_n != null ? r.grip_force_n + " N" : "") : r.payload_kg != null ? r.payload_kg + " kg" : "" }),
        kind === "gripper" ? null : h("td", { text: r.share ? "Yes" : "No" }),
        h("td", { text: sim(r) }))));
  }

  function show(app, asked, data) {
    const h = app.h, dialog = document.getElementById("dialog"), list = data.robots || [];
    dialog.textContent = "";
    dialog.className = "robots";
    dialog.appendChild(h("div", { class: "stack" },
      h("h3", { text: "Robot not listed" }),
      h("p", { class: "warn", text: "The request names " + asked.map((x) => x.name + " (" + ({ mobile: "mobile robot", gripper: "gripper" }[x.kind] || "robot arm") + ")").join(", ") +
        ", but SHAPE has no simulation assets for " + (asked.length > 1 ? "them" : "it") + ". Concept design has paused." }),
      h("p", { text: "Choose a listed robot, or add simulation assets for your preferred robot and restart concept design." }),
      h("div", { class: "list" }, rows(app, list, "arm"), rows(app, list, "gripper"), rows(app, list, "mobile")),
      h("p", {}, "To add a robot, put the manufacturer's URDF (and USD for Isaac Sim) in ", h("code", { text: "robots/<id>/" }),
        " and run ", h("code", { text: "robots/add_robot.py" }), ". Find manufacturer files in the ",
        h("a", { href: data.docs, target: "_blank", rel: "noopener", text: "Robots documentation" }), "."),
      h("div", { class: "row" }, h("span", { class: "grow" }),
        h("button", { text: "Close", onclick: () => dialog.close() }),
        h("button", { class: "primary", text: "Use a listed robot", onclick: () => { dialog.close();
          app.changeConcept("Use <robot of the list> instead of " + asked.map((x) => x.name).join(", ") + ".", "Name a robot of the list"); } }))));
    if (!dialog.open) dialog.showModal();
  }

  function label(r) {
    const name = [r.maker, r.model].filter(Boolean).join(" ") || r.id;
    if (r.kind === "gripper") return r.model || r.id;
    return r.model || name;
  }

  function facts(r) {
    if (!r) return "";
    const n = (v, u) => (v != null && v !== "" ? v + u : null);
    const bits = r.kind === "arm" ? [n(r.reach_mm, " mm reach"), n(r.payload_kg, " kg payload"), r.gripper ? "gripper " + r.gripper : null, r.share ? "can be shared publicly" : null]
      : r.kind === "mobile" ? [(r.size_mm || []).length ? r.size_mm.join(" x ") + " mm" : null, n(r.payload_kg, " kg payload"), r.share ? "can be shared publicly" : null]
      : [Array.isArray(r.opening_mm) ? "opens " + r.opening_mm.join(" to ") + " mm" : null, n(r.grip_force_n, " N")];
    return [r.maker].concat(bits, [sim(r)]).filter(Boolean).join(", ");
  }

  function select(app, list, kind, first, value) {
    const h = app.h, s = h("select", {});
    first.forEach(([v, t]) => s.appendChild(h("option", { value: v, text: t })));
    const makers = {};
    list.filter((r) => r.kind === kind).forEach((r) => { (makers[r.maker || "Other"] = makers[r.maker || "Other"] || []).push(r); });
    Object.keys(makers).sort().forEach((m) => s.appendChild(h("optgroup", { label: m },
      makers[m].map((r) => { const marks = [kind === "gripper" ? null : r.share ? "Shareable" : "Not shareable", !r.motion ? "Layout only" : r.replay_only ? "Replay only" : null].filter(Boolean);
        return h("option", { value: r.id, text: label(r) + (marks.length ? " (" + marks.join(", ") + ")" : "") }); }))));
    s.value = value && [].some.call(s.options, (o) => o.value === value) ? value : first[0][0];
    return s;
  }

  // the robots of a kind the request names that cannot be shared publicly; a short model name counts only next to its maker's
  function named(list, kind, text) {
    const has = (words) => new RegExp("(^|[^a-z0-9])" + (String(words || "").toLowerCase().match(/[a-z]+|[0-9]+/g) || ["$^"]).join("[^a-z0-9]*") + "(?![a-z0-9])", "i").test(text);
    return list.filter((r) => { if (r.kind !== kind || r.share) return false;
      const maker = String(r.maker || "").split(" ")[0], model = String(r.model || "").split(" ").filter((w) => w.toLowerCase() !== maker.toLowerCase()).join(" ");
      return has(model) && (model.replace(/[^a-z0-9]/gi, "").length > 3 || has(maker)); });
  }

  function choose() {
    const ui = window.SHAPE_UI.app, h = ui.h, dialog = document.getElementById("dialog");
    return (robots ? Promise.resolve(robots) : ui.api("GET", "/api/robots").then((d) => (robots = d))).then((data) => new Promise((done) => {
      const list = data.robots || [], was = (ui.S.input && ui.S.input.robots) || {}, own = was.own || {};
      const byId = {}; list.forEach((r) => { byId[r.id] = r; });
      const arm = select(ui, list, "arm", [["auto", "Based on request"], ["none", "No robot arm"]], was.arm);
      const mobile = select(ui, list, "mobile", [["none", "Not used"], ["auto", "Based on request"]], was.mobile);
      const grip = select(ui, list, "gripper", [["auto", "Based on request"], ["default", "Default"], ["own", "Custom gripper"]], was.gripper);
      const request = Object.values((ui.S.input && ui.S.input.fields) || {}).join("\n"), asked = { arm: named(list, "arm", request), mobile: named(list, "mobile", request) };
      const notice = (kind) => h("div", { class: "warn", role: "alert" }, PRIVATE[kind].map((text) => h("div", { text: text })));
      const armFacts = h("div", { class: "facts" }), armPrivate = notice("arm"), mobileFacts = h("div", { class: "facts" }), mobilePrivate = notice("mobile"), gripFacts = h("div", { class: "facts" });
      const name = h("input", { type: "text", value: own.name || "", placeholder: "e.g., two-finger gripper with silicone pads" });
      const step = h("input", { type: "file", accept: ".step,.stp" }), urdf = h("input", { type: "file", accept: ".urdf,.xacro,.zip" });
      const text = h("textarea", { rows: 3, value: own.text || "", placeholder: "Describe how it is built and opens, including fingers, stroke, size, and mounting." });
      const had = (k) => (own[k] ? h("small", { class: "sub", text: "Uploaded: " + own[k] + " (choose a file to replace it)" }) : null);
      const ownBox = h("div", { class: "stack own" },
        h("div", { class: "field" }, h("label", { text: "Name" }), name),
        h("div", { class: "field" }, h("label", { text: "STEP file" }), step, had("step")),
        h("div", { class: "field" }, h("label", { text: "URDF (optional ZIP with mesh files)" }), urdf, had("urdf")),
        h("div", { class: "field" }, h("label", { text: "Or describe it" }), text),
        h("small", { class: "sub", text: "Without a URDF, the CAD stage creates the gripper model or uses your STEP file. The simulation stage adds finger joints." }));
      const error = h("p", { class: "error" });
      function draw() {
        const a = byId[arm.value];
        [["arm", "an arm", arm, armFacts, armPrivate], ["mobile", "a mobile robot", mobile, mobileFacts, mobilePrivate]].forEach(([kind, one, menu, line, warn]) => {
          const r = byId[menu.value], names = menu.value === "auto" ? asked[kind] : [];
          line.textContent = r ? facts(r) : names.length ? "Your request specifies " + names.map(label).join(", ") + "."
            : menu.value === "auto" ? "SHAPE uses " + one + " only if you request one. If you don't specify a model, SHAPE chooses one that can be shared publicly." : "";
          warn.hidden = r ? r.share : !names.length;
        });
        grip.options[1].text = "Default" + (a && a.gripper ? ": " + a.gripper : arm.value === "none" ? "" : ": the arm's gripper");
        gripFacts.textContent = ["auto", "own", "default"].indexOf(grip.value) >= 0 ? "" : facts(byId[grip.value]);
        ownBox.hidden = grip.value !== "own";
      }
      [arm, mobile, grip].forEach((s) => s.addEventListener("change", draw));
      async function go() {
        error.textContent = "";
        try {
          const body = { arm: arm.value, mobile: mobile.value, gripper: grip.value };
          if (grip.value === "own") {
            body.own = { name: name.value.trim(), text: text.value.trim(), step: own.step || null, urdf: own.urdf || null };
            for (const [k, input] of [["step", step], ["urdf", urdf]]) {
              const f = input.files[0];
              if (!f) continue;
              ui.S.input = await ui.api("POST", "/api/p/" + ui.S.name + "/robotfile?name=" + encodeURIComponent(f.name), f);
              body.own[k] = f.name;
            }
          }
          ui.S.input = await ui.api("PUT", "/api/p/" + ui.S.name + "/robots", body);
          dialog.close();
          done(true);
        } catch (e) { error.textContent = e.message; }
      }
      dialog.textContent = "";
      dialog.className = "robots pick";
      dialog.onclose = () => { dialog.onclose = null; done(false); };
      dialog.appendChild(h("div", { class: "stack" },
        h("h3", { text: "Robots for this design" }),
        h("p", { class: "sub", text: "The concept uses your selections. Listed robots include simulation assets." }),
        h("div", { class: "field" }, h("label", { text: "Robot arm" }), arm, armFacts, armPrivate),
        h("div", { class: "field" }, h("label", { text: "Mobile robot (if used)" }), mobile, mobileFacts, mobilePrivate),
        h("div", { class: "field" }, h("label", { text: "Gripper" }), grip, gripFacts),
        ownBox, error,
        h("p", { class: "sub", text: "You don't need to select a Cartesian robot. SHAPE designs gantries and linear axes, including their motors, as part of a module." }),
        h("p", { class: "sub" }, "Not listed? Find manufacturer files in the ",
          h("a", { href: data.docs, target: "_blank", rel: "noopener", text: "Robots documentation" }), "."),
        h("div", { class: "row" }, h("span", { class: "grow" }),
          h("button", { text: "Cancel", onclick: () => dialog.close() }),
          h("button", { class: "primary", text: "Design the concept", onclick: go }))));
      draw();
      if (!dialog.open) dialog.showModal();
    }));
  }

  async function tick() {
    const ui = window.SHAPE_UI && window.SHAPE_UI.app;
    const c = ui && ui.S.P && ui.S.P.stages && ui.S.P.stages.concept;
    const asked = (c && c.unlisted_robots) || [];
    const key = asked.length ? ui.S.name + "|" + (c.version || "") + "|" + asked.map((x) => x.name).join(",") : "";
    if (!key || key === seen) return;
    seen = key;
    if (sessionStorage.getItem("robots:" + key)) return;
    sessionStorage.setItem("robots:" + key, "1");
    try { robots = robots || await ui.api("GET", "/api/robots"); } catch (e) { ui.notify(e.message); return; }
    const d = document.getElementById("dialog");
    if (d.open) { seen = ""; sessionStorage.removeItem("robots:" + key); return; }
    show(ui, asked, robots);
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.head.appendChild(Object.assign(document.createElement("style"), { textContent: STYLE }));
    setInterval(tick, 1500);
  });
  window.SHAPE_UI = Object.assign(window.SHAPE_UI || {}, { robots: { choose: choose, show: (asked) => {
    const ui = window.SHAPE_UI.app;
    return ui.api("GET", "/api/robots").then((data) => show(ui, asked, data));
  } } });
})();
