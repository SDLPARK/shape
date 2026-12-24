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
    arm: ["이 로봇 팔은 사용할 수 있지만 이용 허가 조건상 나중에 공개할 수 없습니다.",
      "You can use this robot arm, but its licence does not allow you to share the project publicly later."],
    mobile: ["이 모바일 로봇은 사용할 수 있지만, 라이선스상 추후 공개는 불가능합니다.",
      "You can use this mobile robot, but its licence does not allow you to share the project publicly later."],
  };
  let seen = "", robots = null;

  function sim(r) {
    if (r.replay_only) return "Replay only (not yet in Isaac Sim)";
    return [r.motion ? "motion" : null, r.isaac ? "Isaac Sim" : null].filter(Boolean).join(", ") || "Layout only";
  }

  const title = (r) => [r.maker, r.model].filter(Boolean).join(" ") || r.id;

  // The form that adds an arm of the person's own: its URDF joins the list of this SHAPE. add() gives the id of the arm.
  function newArm(app) {
    const h = app.h, maker = h("input", { type: "text", placeholder: "e.g., igus" }), model = h("input", { type: "text", placeholder: "e.g., ReBeL 6DOF" });
    const file = h("input", { type: "file", accept: ".urdf,.xacro,.zip" });
    const box = h("div", { class: "stack own" },
      h("div", { class: "row" }, h("div", { class: "field grow" }, h("label", { text: "Maker" }), maker), h("div", { class: "field grow" }, h("label", { text: "Model" }), model)),
      h("div", { class: "field" }, h("label", { text: "URDF and mesh files (ZIP)" }), file),
      h("small", { class: "sub", text: "SHAPE reads the joints and shapes from the URDF and adds the arm to your list. Projects that use the arm stay private." }));
    return { box: box, add: async () => {
      if (!maker.value.trim() || !model.value.trim() || !file.files[0]) throw new Error("Enter the arm's maker and model and add its URDF.");
      robots = await app.api("POST", "/api/robots?" + new URLSearchParams({ name: file.files[0].name, maker: maker.value.trim(), model: model.value.trim() }), file.files[0]);
      return robots.id;
    } };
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
    const h = app.h, dialog = document.getElementById("dialog"), list = (data.robots || []).filter((r) => r.kind !== "arm" || r.motion);
    const arm = asked.some((x) => x.kind === "arm") ? newArm(app) : null, error = h("p", { class: "error" });
    const add = arm ? h("button", { text: "Add this arm", onclick: async () => {
      error.textContent = "";
      add.disabled = true;
      add.textContent = "Reading the URDF…";
      try {
        const id = await arm.add();
        dialog.close();
        app.changeConcept("The robot arm " + title(robots.robots.filter((r) => r.id === id)[0]) + " is now in the robot list as " + id + ". Use it.", "Continue with the added arm");
      } catch (e) { error.textContent = e.message; }
      add.disabled = false;
      add.textContent = "Add this arm";
    } }) : null;
    dialog.textContent = "";
    dialog.className = "robots";
    dialog.appendChild(h("div", { class: "stack" },
      h("h3", { text: "Robot not listed" }),
      h("p", { class: "warn", text: "The request names " + asked.map((x) => x.name + " (" + ({ mobile: "mobile robot", gripper: "gripper" }[x.kind] || "robot arm") + ")").join(", ") +
        ", but SHAPE has no simulation assets for " + (asked.length > 1 ? "them" : "it") + ". Concept design has paused." }),
      h("p", { text: "Choose a listed robot, or add simulation assets for your preferred robot and restart concept design." }),
      h("div", { class: "list" }, rows(app, list, "arm"), rows(app, list, "gripper"), rows(app, list, "mobile")),
      arm ? h("h4", { text: "Add your robot arm" }) : null, arm ? arm.box : null, error,
      h("p", {}, "Find manufacturer files in the ", h("a", { href: data.docs, target: "_blank", rel: "noopener", text: "Robots documentation" }), "."),
      h("div", { class: "row" }, h("span", { class: "grow" }), add,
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
      makers[m].map((r) => { const marks = [kind === "gripper" ? null : r.share ? "Shareable" : "Not shareable", !r.motion ? (kind === "arm" ? "No motion data" : "Layout only") : r.replay_only ? "Replay only" : null].filter(Boolean);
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

  const all = () => (robots ? Promise.resolve(robots) : window.SHAPE_UI.app.api("GET", "/api/robots").then((d) => (robots = d)));

  // One robot arm for the layout the person places before the concept: of the list, or their own by its URDF. Gives its row, or null.
  function pickArm(now) {
    const ui = window.SHAPE_UI.app, h = ui.h, dialog = document.getElementById("dialog");
    return all().then((data) => new Promise((done) => {
      const rowOf = (id) => robots.robots.filter((r) => r.id === id)[0] || null;
      const arm = select(ui, data.robots.filter((r) => r.motion), "arm", [["", "Choose a robot arm"], ["own", "Add your robot arm (URDF)"]], now);
      const mine = newArm(ui), line = h("div", { class: "facts" }), warn = h("div", { class: "warn", role: "alert" }, PRIVATE.arm.map((text) => h("div", { text: text }))), error = h("p", { class: "error" });
      let got = null;
      const place = h("button", { class: "primary", text: "Place it", onclick: async () => {
        error.textContent = "";
        place.disabled = true;
        try {
          if (arm.value === "own") place.textContent = "Reading the URDF…";
          got = rowOf(arm.value === "own" ? await mine.add() : arm.value);
          dialog.close();
        } catch (e) { error.textContent = e.message; }
        place.disabled = false;
        place.textContent = "Place it";
      } });
      const draw = () => {
        const r = rowOf(arm.value);
        line.textContent = facts(r);
        warn.hidden = !r || r.share;
        mine.box.hidden = arm.value !== "own";
        place.disabled = !arm.value;
      };
      arm.setAttribute("aria-label", "Robot arm");
      arm.addEventListener("change", draw);
      dialog.textContent = "";
      dialog.className = "robots pick";
      dialog.onclose = () => { dialog.onclose = null; done(got); };
      dialog.appendChild(h("div", { class: "stack" }, h("h3", { text: "Robot arm on the layout" }),
        h("div", { class: "field" }, arm, line, warn, mine.box), error,
        h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { text: "Cancel", onclick: () => dialog.close() }), place)));
      draw();
      if (!dialog.open) dialog.showModal();
    }));
  }

  function choose() {
    const ui = window.SHAPE_UI.app, h = ui.h, dialog = document.getElementById("dialog");
    return all().then((data) => new Promise((done) => {
      const list = data.robots || [], was = (ui.S.input && ui.S.input.robots) || {}, own = was.own || {};
      const byId = {}; list.forEach((r) => { byId[r.id] = r; });
      // equipment the person placed on the floor plan: its arm stands, and is changed there
      const laid = ((ui.S.input && ui.S.input.layout) || {}).devices || [], placed = laid.filter((d) => d.robot)[0] || null, word = laid.length ? "Design with this layout" : "Design the concept";
      const arm = select(ui, list, "arm", [["auto", "Based on request"], ["none", "No robot arm"], ["own", "Add your robot arm (URDF)"]], placed ? placed.robot : was.arm);
      arm.disabled = !!placed;
      const mine = newArm(ui), still = h("div", { class: "warn", role: "alert" });
      const mobile = select(ui, list, "mobile", [["none", "Not used"], ["auto", "Based on request"]], was.mobile);
      const grip = select(ui, list, "gripper", [["auto", "Based on request"], ["default", "Default"], ["own", "Custom gripper"]], was.gripper);
      const request = Object.values((ui.S.input && ui.S.input.fields) || {}).join("\n"), asked = { arm: named(list, "arm", request), mobile: named(list, "mobile", request) };
      const notice = (kind) => h("div", { class: "warn", role: "alert" }, h("div", { text: PRIVATE[kind][document.documentElement.lang === "ko" ? 0 : 1] }));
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
          line.textContent = r ? (kind === "arm" && placed ? "Placed on your layout. " : "") + facts(r) : names.length ? "Your request specifies " + names.map(label).join(", ") + "."
            : menu.value === "auto" ? "SHAPE uses " + one + " only if you request one. If you don't specify a model, SHAPE chooses one that can be shared publicly." : "";
          warn.hidden = r ? r.share : !names.length;
        });
        mine.box.hidden = arm.value !== "own";
        const stuck = a && !a.motion;
        still.hidden = !stuck;
        still.textContent = "";
        if (stuck) still.append(h("div", { text: "SHAPE has no motion data for this arm, so it will not move in the simulation. Choose a similar arm or add its URDF." }),
          h("div", { class: "row wrap" }, (a.like || []).map((id) => h("button", { type: "button", text: title(byId[id]), title: facts(byId[id]), onclick: () => { arm.value = id; draw(); } }))));
        start.disabled = !!stuck;
        grip.options[1].text = "Default" + (a && a.gripper ? ": " + a.gripper : arm.value === "none" ? "" : ": the arm's gripper");
        gripFacts.textContent = ["auto", "own", "default"].indexOf(grip.value) >= 0 ? "" : facts(byId[grip.value]);
        ownBox.hidden = grip.value !== "own";
      }
      [arm, mobile, grip].forEach((s) => s.addEventListener("change", draw));
      async function go() {
        error.textContent = "";
        try {
          if (arm.value === "own") {
            start.disabled = true;
            start.textContent = "Reading the URDF…";
            const id = await mine.add();
            arm.appendChild(h("option", { value: id, text: id }));
            arm.value = id;
          }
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
        start.disabled = false;
        start.textContent = word;
      }
      const start = h("button", { class: "primary", text: word, onclick: go });
      dialog.textContent = "";
      dialog.className = "robots pick";
      dialog.onclose = () => { dialog.onclose = null; done(false); };
      dialog.appendChild(h("div", { class: "stack" },
        h("h3", { text: "Robots for this design" }),
        h("p", { class: "sub", text: "The concept uses your selections. Listed robots include simulation assets." }),
        h("div", { class: "field" }, h("label", { text: "Robot arm" }), arm, armFacts, still, armPrivate, mine.box),
        h("div", { class: "field" }, h("label", { text: "Mobile robot (if used)" }), mobile, mobileFacts, mobilePrivate),
        h("div", { class: "field" }, h("label", { text: "Gripper" }), grip, gripFacts),
        ownBox, error,
        h("p", { class: "sub", text: "You don't need to select a Cartesian robot. SHAPE designs gantries and linear axes, including their motors, as part of a module." }),
        h("p", { class: "sub" }, "Not listed? Find manufacturer files in the ",
          h("a", { href: data.docs, target: "_blank", rel: "noopener", text: "Robots documentation" }), "."),
        h("div", { class: "row" }, h("span", { class: "grow" }),
          h("button", { text: "Cancel", onclick: () => dialog.close() }),
          start)));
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
  window.SHAPE_UI = Object.assign(window.SHAPE_UI || {}, { robots: { choose: choose, all: all, pickArm: pickArm, show: (asked) => {
    const ui = window.SHAPE_UI.app;
    return ui.api("GET", "/api/robots").then((data) => show(ui, asked, data));
  } } });
})();
