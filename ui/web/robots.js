"use strict";
(function () {
  const STYLE = "dialog.robots{width:min(720px,calc(100vw - 32px))}" +
    "dialog.robots .warn{border-left:3px solid #c0392b;padding:2px 0 2px 10px}" +
    "dialog.robots table{width:100%;border-collapse:collapse;font-size:12.5px}" +
    "dialog.robots th,dialog.robots td{text-align:left;padding:3px 6px;border-bottom:1px solid var(--line)}" +
    "dialog.robots .list{max-height:42vh;overflow:auto}" +
    "dialog.robots code{font-size:12px}";
  let seen = "", robots = null;

  function rows(app, list, kind) {
    const h = app.h, mine = list.filter((r) => r.kind === kind);
    if (!mine.length) return null;
    const head = kind === "mobile" ? ["Mobile robot", "Size (mm)", "Payload", "Simulation"] : ["Robot arm", "Reach", "Payload", "Simulation"];
    return h("table", {}, h("tr", {}, head.map((t) => h("th", { text: t }))),
      mine.map((r) => h("tr", {},
        h("td", { text: [r.maker, r.model].filter(Boolean).join(" ") || r.id }),
        h("td", { text: kind === "mobile" ? (r.size_mm || []).join(" x ") : r.reach_mm ? r.reach_mm + " mm" : "" }),
        h("td", { text: r.payload_kg != null ? r.payload_kg + " kg" : "" }),
        h("td", { text: [r.motion ? "motion" : null, r.isaac ? "Isaac Sim" : null].filter(Boolean).join(", ") || "layout only" }))));
  }

  function show(app, asked, data) {
    const h = app.h, dialog = document.getElementById("dialog"), list = data.robots || [];
    dialog.textContent = "";
    dialog.className = "robots";
    dialog.appendChild(h("div", { class: "stack" },
      h("h3", { text: "Robot not in the list" }),
      h("p", { class: "warn", text: "The request names " + asked.map((x) => x.name + " (" + (x.kind === "mobile" ? "mobile robot" : "robot arm") + ")").join(", ") +
        ". SHAPE has no simulation assets for " + (asked.length > 1 ? "them" : "it") + ", so the concept stops here." }),
      h("p", { text: "Choose a robot from the list, or add the simulation assets of the one you want and run the concept again." }),
      h("div", { class: "list" }, rows(app, list, "arm"), rows(app, list, "mobile")),
      h("p", {}, "To add a robot, put its maker's URDF (and USD for Isaac Sim) in ", h("code", { text: "robots/<id>/" }),
        " and run ", h("code", { text: "robots/add_robot.py" }), ". Where each maker offers its files: ",
        h("a", { href: data.docs, target: "_blank", rel: "noopener", text: "Robots documentation" }), "."),
      h("div", { class: "row" }, h("span", { class: "grow" }),
        h("button", { text: "Close", onclick: () => dialog.close() }),
        h("button", { class: "primary", text: "Use a listed robot", onclick: () => { dialog.close();
          app.changeConcept("Use <robot of the list> instead of " + asked.map((x) => x.name).join(", ") + ".", "Name a robot of the list"); } }))));
    if (!dialog.open) dialog.showModal();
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
  window.SHAPE_UI = Object.assign(window.SHAPE_UI || {}, { robots: { show: (asked) => {
    const ui = window.SHAPE_UI.app;
    return ui.api("GET", "/api/robots").then((data) => show(ui, asked, data));
  } } });
})();
