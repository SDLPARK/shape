// The extensions installed beside SHAPE: those of the CAD stage are switched in the CAD view, the others in the System view, where they run. Nothing without one.
(function () {
  "use strict";
  const U = window.SHAPE_UI, A = U.app, h = A.h, S = A.S;

  const line = (kind, text) => h("li", {}, h("div", { class: "row", style: "align-items:baseline" }, A.dot(kind), h("span", { text: text })));
  function measures(report, open) {
    const slot = h("div", { class: "stack", style: "gap:8px" });
    A.readJson(report).then((r) => {
      const rows = r.measures || [], scenes = [...new Set(rows.map((x) => x.scene || ""))];
      const failed = (r.scenes || []).filter((x) => x.status === "failed"), lines = failed.map((x) => line("fail", (x.title || x.id) + ": " + (x.note || "failed")))
        .concat(open.filter((t) => !failed.some((x) => t.startsWith(x.id + ": "))).concat(r.warnings || []).map((t) => line("unknown", t)));
      if (lines.length) slot.appendChild(h("ul", { class: "list" }, lines));
      if (rows.length) slot.appendChild(h("details", { class: "explain", open: true }, h("summary", { text: "Measurements (" + rows.length + ")" }),
        h("div", { style: "max-height:360px;overflow:auto" }, h("table", { class: "t" }, h("tbody", {}, scenes.map((s) => [s ? h("tr", {}, h("th", { colspan: 2, text: s })) : null,
          rows.filter((x) => (x.scene || "") === s).map((x) => h("tr", {}, h("td", {}, x.name || "", x.note ? h("div", { class: "sub", text: x.note }) : null),
            h("td", { class: "num", style: "white-space:nowrap", text: A.none(x.value) ? "unknown" : x.value + (x.unit ? " " + x.unit : "") })))]))))));
    }).catch(() => slot.appendChild(h("p", { class: "sub", text: "The report cannot be read." })));
    return slot;
  }
  function state(x, look) {
    const st = A.stage("system"), ready = st.status === "done" && !st.stale;
    const go = (text, cls) => (look ? null : h("button", { class: cls || "", text: text, disabled: A.busy() || !ready, onclick: () => A.run("extension", x.id, ["run"]) }));
    const films = x.videos || (x.video ? [x.video] : []), paths = films.map((f) => f.split("/results/").pop().replace(/\.mp4$/i, "").split("/"));
    const named = (i) => (paths[i].length > 1 && new Set(paths.map((q) => q[q.length - 1])).size === 1 ? paths[i].slice(0, -1) : paths[i]).join("/");
    const wait = h("span", { class: "grow sub", text: ready ? A.waitNote() : "Finish the system first." });
    if (x.status === "running") return [h("div", { class: "row" }, h("span", { class: "spin" }), h("b", { text: "The extension is running." })), A.liveLine(null)];
    if (x.status === "failed") return [h("div", { class: "row" }, A.dot("fail"), h("b", { text: "The run failed" })), x.note ? h("p", { class: "sub", text: x.note }) : null, h("div", { class: "row" }, wait, go("Try again")), A.changeBar("extension", x.id)];
    if (x.status !== "done") return look ? [] : [h("div", { class: "row" }, wait, go("Run", "primary"))];
    return [h("div", { class: "row wrap" }, A.dot("pass"), h("b", { text: "Finished" }), A.staleChip(x), h("span", { class: "grow" }),
      x.report ? h("a", { href: A.fileUrl(x.report), target: "_blank", rel: "noopener", text: "report" }) : null),
    x.note ? h("p", { class: "sub", text: x.note }) : null, x.report ? measures(x.report, x.open || []) : (x.open || []).length ? h("ul", { class: "list" }, x.open.map((t) => line("unknown", t))) : null,
    films.length ? h("div", { class: "row wrap" }, films.map((f, i) => h("button", { class: films.length > 1 ? "" : "primary", text: films.length > 1 ? "Play " + named(i) : "Play the recording",
      onclick: () => U.helpers.showVideo(f, x.note || "Made by " + x.name) }))) : null,
    look ? null : h("div", { class: "row" }, wait, go("Run again", "ghost")), A.changeBar("extension", x.id)];
  }
  U.extensions = {
    // The box, hidden while there is nothing to show in it; `draw` writes it again.
    box: (cad) => {
      const node = h("section", { class: "box isaac extensions" });
      let how = null;  // the commands of a setup that is under way
      const here = (x) => (cad ? (x.stages || []).indexOf("cad") >= 0 : String(x.stages) !== "cad");
      node.draw = () => {
        const X = S.extensions || {}, look = !!(S.example || S.received), runs = {};
        ((S.P || {}).extensions || []).forEach((x) => { runs[x.id] = x; });
        const rows = (X.rows || []).filter((x) => here(x) && (!look || runs[x.id])), old = cad ? [] : A.modules().filter((m) => (m.sim || {}).extension_stale);
        node.textContent = "";
        node.hidden = !(rows.length || (!cad && !look && (X.errors || []).length));
        if (node.hidden) return;
        node.appendChild(h("div", { class: "body stack", style: "gap:8px" }, h("h2", { text: "Extensions" }), rows.map((x) => [
          h("label", { class: "row" }, h("span", { class: "grow" }, h("b", { text: x.name, translate: "no" }), h("div", { class: "sub", text: x.title })),
            look ? null : h("input", { type: "checkbox", role: "switch", "aria-label": x.name, checked: x.on, disabled: A.busy(), title: A.busy() ? A.waitNote() : null, onchange: (e) => set(x.id, e.target) })),
          how && !x.ready ? h("div", { class: "stack", style: "gap:6px" }, h("div", { class: "row" }, h("span", { class: "spin" }), h("span", { text: "In the Claude Code window, trust the folder and allow what it asks. This then switches on by itself." })),
            h("div", { class: "sub", text: "If no window opened, run these in a terminal." }), h("code", { translate: "no", style: "white-space:pre-wrap;overflow-wrap:anywhere", text: how.join("\n") })) : null,
          !cad && x.on && runs[x.id] ? state(runs[x.id], look) : null]),
        !look && old.length ? [h("div", { class: "row", style: "align-items:baseline" }, A.dot("waiting"),
          h("span", { text: "The simulation models are out of date (" + old.map((m) => m.id).join(", ") + ")." })),
        h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { class: "primary", text: "Build the simulation models again", disabled: A.busy(), onclick: () => A.run("sim") }))] : null,
        look || cad ? null : (X.errors || []).map((t) => h("div", { class: "row", style: "align-items:baseline" }, A.dot("fail"), h("span", { text: "An extension cannot be used. " + t })))));
      };
      async function set(id, input) {
        if (input.blur) { input.disabled = true; input.blur(); }
        try { S.extensions = (await A.api("PUT", "/api/p/" + encodeURIComponent(S.name) + "/extensions", { id: id, on: input.checked })).extensions; await A.refresh(); } catch (e) {
          if (e.needs) needs(id, e); else A.notify(e.message);
        }
        node.draw();
      }
      function needs(id, e) {
        const no = e.needs.filter((x) => x.ok === false), agent = no.some((x) => x.key === "agent"), dialog = document.getElementById("dialog");
        const go = (text, then) => h("button", { class: "primary", text: text, onclick: () => { dialog.close(); then(); } });
        dialog.textContent = "";
        dialog.className = "";
        dialog.appendChild(h("div", { class: "stack needs" }, h("b", { text: e.message }),
          h("ul", { class: "list" }, e.needs.map((x) => h("li", {}, h("div", { class: "row", style: "align-items:baseline" }, A.dot(x.ok ? "pass" : x.ok === false ? "fail" : "unknown"),
            h("span", { class: "grow" }, h("span", { text: x.text }), x.ok === false && x.how ? h("div", { class: "sub", translate: "no" }, x.how.map((t) => h("div", {}, /^https:/.test(t)
              ? h("a", { href: t, target: "_blank", rel: "noopener", text: t }) : h("code", { text: t })))) : null), x.ok ? null : h("span", { class: "sub", text: x.now || "unknown" }))))),
          no.length ? null : h("p", { class: "sub", text: "Claude Code opens once and brings 3D Builds from your account to this computer. This takes a few minutes." }),
          h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { text: "Close", onclick: () => dialog.close() }),
            agent ? go("Change the agent", U.chat.agent) : no.length ? null : go("Open Claude Code", () => setup(id)))));
        dialog.showModal();
      }
      async function setup(id) {
        const url = "/api/p/" + encodeURIComponent(S.name), name = S.name;
        try { how = (await A.api("POST", url + "/extensions", { id: id })).how; } catch (e) { return A.notify(e.message); }
        node.draw();
        const timer = setInterval(async () => {
          if (S.name !== name || !document.contains(node)) return clearInterval(timer);
          const X = (await A.api("GET", url).catch(() => ({}))).extensions;
          if (!X || !X.rows.some((x) => x.id === id && x.ready)) return;
          clearInterval(timer);
          how = null;
          set(id, { checked: true });
        }, 4000);
      }
      node.draw();
      return node;
    },
  };
})();
