(function () {
  "use strict";
  const U = window.SHAPE_UI, A = U.app, h = A.h, S = A.S;
  const T = {
    title: "CAD library", search: "Search", use: "Use in this run", source: "Source",
    groups: [["all", "All"], ["motion", "Motion"], ["instruments", "Instruments"], ["process", "Process"], ["liquids", "Liquids"], ["other", "Other"], ["mine", "Mine"]],
    run: "This run", addStep: "Add STEP", runHint: "Preferred models in the request. Other equipment is designed to fit them.",
    fixed: "Concept design has started. Selections are fixed.", newOnly: "For new SDLs only", noProject: "Open a project first",
    from: "Project modules", afterSim: "Modules appear after simulation", notSim: "Not simulated", parts: "Parts", whole: "Whole module",
    name: "Name", add: "Save to library", saving: "Saving", remove: "Remove",
    thanks: "Thank you for using SHAPE",
    thanksText: "Please send feedback and validated modules to 13park@kaist.ac.kr (Seongmin PARK) to help improve SHAPE.",
    mail: "Email", folder: "Open folder", close: "Close", subject: "SHAPE module: {name}",
    block: "Preferred CAD models: use them where they fit. Design other equipment to work with them.",
    fromLibrary: "- {name} (library: {path})", attached: "- {name} (attached: {file})"
  };
  const MAIL = "13park@kaist.ac.kr";
  const FILES = /(?:^|\n)[ \t]*Files:[ \t]*([^\n]*)\s*$/;
  const fill = (s, v) => String(s).replace(/\{(\w+)\}/g, (m, k) => (k in v ? v[k] : m));
  let catalog = null, chain = Promise.resolve();
  const queue = (fn) => (chain = chain.then(fn, fn));

  function loadCatalog() {
    if (!catalog) catalog = fetch("/web/library/catalog.json").then((r) => (r.ok ? r.json() : [])).catch(() => []);
    return catalog;
  }
  function split(text) {
    let rest = String(text || ""), files = [];
    const m = FILES.exec(rest);
    if (m) { files = m[1].split(/,\s*/).filter(Boolean); rest = rest.slice(0, m.index); }
    const lines = rest.split("\n"), at = lines.findIndex((l) => l.trim() === T.block);
    let picks = [];
    if (at >= 0) {
      let end = at + 1;
      while (end < lines.length && /^- /.test(lines[end])) end++;
      picks = lines.slice(at + 1, end);
      lines.splice(at, end - at);
    }
    return { before: lines.join("\n").trim(), picks: picks, files: files };
  }
  function join(p) {
    return [p.before, p.picks.length ? [T.block].concat(p.picks).join("\n") : "", p.files.length ? "Files: " + p.files.join(", ") : ""]
      .filter(Boolean).join("\n\n");
  }
  function editable() {
    const st = A.stage("concept").status || "idle";
    return !!S.P && (S.P.entry || "workflow") === "workflow" && (st === "idle" || st === "failed");
  }
  async function saveOptional(p) {
    S.input = await A.api("PUT", "/api/p/" + S.name + "/input", Object.assign({}, S.input.fields, { optional: join(p) }));
  }

  A.views.library = function (host) {
    host.className = "cols v-library";
    let group = "all", query = "", mine = [], open = null, busy = false;
    const grid = h("div", { class: "lib-grid" }), chips = h("div", { class: "row wrap" });
    const find = h("input", { type: "text", placeholder: T.search, oninput: () => { query = find.value.trim().toLowerCase(); drawGrid(); } });
    const runBody = h("div", { class: "body stack" }), fromBody = h("div", { class: "body" });
    let design = null;

    function pickLine(item) {
      return item.path ? fill(T.fromLibrary, { name: item.name, path: item.path }) : fill(T.attached, { name: item.name, file: item.file });
    }
    function picked(item) {
      return !!(S.input && item.path && split(S.input.fields.optional).picks.indexOf(pickLine(item)) >= 0);
    }
    function addPick(item) { return queue(() => _addPick(item)); }
    async function _addPick(item) {
      if (!editable()) return A.notify(S.P ? T.fixed : T.noProject);
      try {
        const p = split(S.input.fields.optional);
        if (item.mine) {
          const blob = await fetch("/library/" + encodeURIComponent(item.id) + "/" + encodeURIComponent(item.id + ".step")).then((r) => r.blob());
          S.input = await A.api("POST", "/api/p/" + S.name + "/file?name=" + encodeURIComponent(item.id + ".step"), blob);
          item = { name: item.name, path: item.path, file: item.id + ".step" };
        }
        const line = pickLine(item);
        if (p.picks.indexOf(line) < 0) p.picks.push(line);
        if (item.file && p.files.indexOf(item.file) < 0) p.files.push(item.file);
        await saveOptional(p);
      } catch (e) { A.notify(e.message); }
      drawRun();
      drawGrid();
    }
    function addFiles(list) { return queue(() => _addFiles(list)); }
    async function _addFiles(list) {
      for (const f of list) {
        if (!/\.(step|stp)$/i.test(f.name)) continue;
        try {
          const item = Object.assign(await A.api("POST", "/api/library/upload?name=" + encodeURIComponent(f.name), f), { mine: true });
          mine = [item].concat(mine);
          await _addPick(item);
        } catch (e) { A.notify(e.message); }
      }
    }
    function dropPick(line) { return queue(() => _dropPick(line)); }
    async function _dropPick(line) {
      const p = split(S.input.fields.optional), m = /\((?:attached|library): (?:.*\/)?([^/)]+)\)$/.exec(line);
      p.picks = p.picks.filter((x) => x !== line);
      try {
        if (m && p.files.indexOf(m[1]) >= 0) {
          p.files = p.files.filter((x) => x !== m[1]);
          S.input = await A.api("DELETE", "/api/p/" + S.name + "/file?name=" + encodeURIComponent(m[1]));
        }
        await saveOptional(p);
      } catch (e) { A.notify(e.message); }
      drawRun();
      drawGrid();
    }

    function card(item) {
      const pic = item.mine ? (item.picture ? "/library/" + encodeURIComponent(item.id) + "/picture.png" : null) : "/web/library/" + item.id + ".jpg";
      return h("div", { class: "lib-card", title: item.name },
        h("div", { class: "lib-pic" }, pic ? h("img", { src: pic, alt: "", loading: "lazy", onerror: (e) => e.target.replaceWith(h("i", { text: "STEP" })) }) : h("i", { text: "STEP" })),
        h("b", { text: item.name }),
        h("span", { class: "sub", text: item.use || "" }),
        h("div", { class: "lib-foot" },
          item.source ? h("a", { href: item.source, target: "_blank", rel: "noopener", text: T.source }) : null,
          item.mine ? h("button", { class: "ghost", text: T.remove, onclick: () => A.confirmThen(item.name + "?", T.remove, async () => {
            mine = (await A.api("DELETE", "/api/library/" + encodeURIComponent(item.id))).mine.map((x) => Object.assign(x, { mine: true }));
            drawGrid();
          }) }) : null,
          h("span", { class: "grow" }),
          picked(item) ? h("button", { class: "lib-plus on", title: T.remove, "aria-label": T.remove + ": " + item.name, disabled: !editable(), onclick: () => dropPick(pickLine(item)) }, "\u2713")
            : h("button", { class: "lib-plus", title: T.use, "aria-label": T.use + ": " + item.name, disabled: !editable(), onclick: () => addPick(item) }, "+")));
    }
    async function drawGrid() {
      const all = (await loadCatalog()).concat(mine);
      chips.textContent = "";
      T.groups.forEach(([k, name]) => chips.appendChild(h("button", { class: "chip" + (group === k ? " on" : ""), text: name, onclick: () => { group = k; drawGrid(); } })));
      grid.textContent = "";
      all.filter((x) => (group === "all" || (group === "mine" ? x.mine : x.group === group)) &&
        (!query || (x.name + " " + (x.use || "")).toLowerCase().indexOf(query) >= 0)).forEach((x) => grid.appendChild(card(x)));
    }

    function drawRun() {
      runBody.textContent = "";
      if (!S.P) return runBody.appendChild(h("p", { class: "sub", text: T.noProject }));
      if ((S.P.entry || "workflow") !== "workflow") return runBody.appendChild(h("p", { class: "sub", text: T.newOnly }));
      const p = split(((S.input && S.input.fields) || {}).optional), can = editable();
      runBody.appendChild(h("ul", { class: "list" }, p.picks.map((line) => h("li", {}, h("div", { class: "head" },
        h("span", { class: "title grow", text: line.replace(/^- /, "").replace(/ \((library|attached): .*\)$/, "") }),
        can ? h("button", { class: "ghost", text: "×", "aria-label": T.remove, onclick: () => dropPick(line) }) : null)))));
      if (can) {
        const pick = h("input", { type: "file", multiple: true, accept: ".step,.stp", hidden: true, onchange: () => addFiles(pick.files) });
        const drop = h("button", { class: "attach", type: "button", onclick: () => pick.click() }, h("i", { text: "+" }), T.addStep);
        drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
        drop.addEventListener("dragleave", () => drop.classList.remove("over"));
        drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); addFiles(e.dataTransfer.files); });
        runBody.appendChild(h("div", { class: "files" }, drop, pick));
      }
      runBody.appendChild(h("p", { class: "sub", text: can ? T.runHint : T.fixed }));
    }

    function thanks(item) {
      const dialog = document.getElementById("dialog");
      dialog.textContent = "";
      dialog.className = "lib-thanks";
      dialog.appendChild(h("div", { class: "stack" }, h("h3", { text: T.thanks }), h("p", { text: T.thanksText }),
        h("div", { class: "row" }, h("span", { class: "grow" }),
          h("button", { text: T.folder, onclick: () => A.api("POST", "/api/library/" + encodeURIComponent(item.id)).catch((e) => A.notify(e.message)) }),
          h("a", { class: "button", href: "mailto:" + MAIL + "?subject=" + encodeURIComponent(fill(T.subject, { name: item.name })), text: T.mail }),
          h("button", { class: "primary", text: T.close, onclick: () => dialog.close() }))));
      dialog.showModal();
    }
    function titleOf(m) {
      const d = design && (design.modules || []).filter((x) => x.id === m.id)[0];
      return (d && d.title) || String(m.name || "").replace(/_/g, " ");
    }
    function drawFrom() {
      fromBody.textContent = "";
      if (!S.P) return fromBody.appendChild(h("p", { class: "sub", text: T.noProject }));
      const mods = A.modules().filter((m) => m.cad && m.cad.step);
      if (!mods.some((m) => (m.sim || {}).status === "done")) return fromBody.appendChild(h("p", { class: "sub", text: T.afterSim }));
      fromBody.appendChild(h("ul", { class: "list" }, mods.map((m) => {
        const ok = (m.sim || {}).status === "done", here = open && open.id === m.id;
        return h("li", { class: (ok ? "pick" : "") + (here ? " on" : ""), onclick: ok ? () => { open = here ? null : { id: m.id }; drawFrom(); } : null },
          h("div", { class: "head" }, A.chip(m.id, "id"), h("span", { class: "title grow", text: titleOf(m) }),
            ok ? null : h("span", { class: "sub", text: T.notSim })));
      })));
      if (!open) return;
      const m = A.moduleOf(open.id), list = h("div", { class: "lib-parts" }), name = h("input", { type: "text", placeholder: T.name, value: String(m.name || "").replace(/_/g, " ") });
      const whole = h("input", { type: "checkbox", checked: true }), save = h("button", { class: "primary", text: T.add });
      const boxes = [];
      const sync = () => { boxes.forEach((b) => { b.disabled = whole.checked; }); save.disabled = busy || (!whole.checked && !boxes.some((b) => b.checked)); };
      whole.addEventListener("change", sync);
      fromBody.appendChild(h("div", { class: "stack lib-pick" }, h("label", { class: "row" }, whole, T.whole), h("h2", { text: T.parts }), list,
        h("div", { class: "row" }, name, save)));
      A.readJson(m.cad.trace).then((t) => {
        (t.parts || []).forEach((p) => {
          const b = h("input", { type: "checkbox", value: p.name, onchange: sync });
          boxes.push(b);
          list.appendChild(h("label", { class: "row", title: p.function || "" }, b, h("span", { class: "grow one", text: p.name }), h("span", { class: "sub", text: p.source || "" })));
        });
        sync();
      }).catch((e) => list.appendChild(h("p", { class: "err", text: e.message })));
      save.addEventListener("click", async () => {
        if (!name.value.trim()) return name.focus();
        busy = true; save.textContent = T.saving; sync();
        try {
          const item = await A.api("POST", "/api/p/" + S.name + "/library", { module: m.id, name: name.value.trim(),
            parts: whole.checked ? [] : boxes.filter((b) => b.checked).map((b) => b.value), use: m.id + " " + titleOf(m) });
          mine = [Object.assign(item, { mine: true })].concat(mine);
          group = "mine";
          drawGrid();
          thanks(item);
        } catch (e) { A.notify(e.message); }
        busy = false; save.textContent = T.add; sync();
      });
    }

    host.appendChild(h("section", { class: "box lib-main" }, h("header", {}, h("h2", { text: T.title }), h("span", { class: "grow" }), find),
      h("div", { class: "body stack" }, chips, grid)));
    host.appendChild(h("section", { class: "box lib-run" }, h("header", {}, h("h2", { text: T.run })), runBody));
    host.appendChild(h("section", { class: "box lib-from" }, h("header", {}, h("h2", { text: T.from })), fromBody));
    const cs = S.P ? A.stage("concept") : {};
    if (cs && cs.design) A.readJson(cs.design).then((d) => { design = d; drawFrom(); }).catch(() => null);
    A.api("GET", "/api/library").then((r) => { mine = (r.mine || []).map((x) => Object.assign(x, { mine: true })); drawGrid(); }).catch(() => drawGrid());
    drawRun();
    drawFrom();
    A.ready();
    let shown = "", mods = "";
    const picksNow = () => (S.input ? split(S.input.fields.optional).picks.join("\n") : "");
    const modsNow = () => JSON.stringify(A.modules().map((m) => [m.id, (m.cad || {}).step, (m.sim || {}).status]));
    mods = modsNow(); shown = picksNow();
    return { update: () => {
      drawRun();
      if (modsNow() !== mods) { mods = modsNow(); drawFrom(); }
      if (picksNow() !== shown) { shown = picksNow(); drawGrid(); }
    } };
  };
})();
