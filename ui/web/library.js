(function () {
  "use strict";
  const U = window.SHAPE_UI, A = U.app, h = A.h, S = A.S;
  const T = {
    title: "CAD library", search: "Search",
    find3d: "3Dfindit", find3dTitle: "Search 3Dfindit.com in a new tab", find3dMiss: 'No library models match "{q}".',
    find3dLink: 'Search 3Dfindit for "{q}"', find3dNote: 'Add 3Dfindit files with "Add STEP" for your own designs. Do not share these files, including in the SHAPE community.', use: "Use in this run", source: "Source",
    groups: [["all", "All"], ["motion", "Motion"], ["instruments", "Instruments"], ["process", "Process"], ["liquids", "Liquids"], ["other", "Other"], ["community", "Community"]],
    run: "This run", addStep: "Add STEP", runHint: "Preferred models in the request. Other equipment is designed to fit them.",
    fixed: "Concept design has started. Selections are fixed.", newOnly: "For new SDLs only", noProject: "Open a project first",
    from: "Project modules", afterSim: "Modules appear after simulation", notSim: "Not simulated", parts: "Parts", whole: "Whole module",
    name: "Name", add: "Save to library", saving: "Saving", remove: "Remove",
    thanks: "Thank you for using SHAPE",
    thanksText: "Please send feedback and validated modules to 13park@kaist.ac.kr (Seongmin PARK) to help improve SHAPE.",
    mail: "Email", folder: "Open folder", close: "Close", subject: "SHAPE module: {name}",
    nick: "Nickname", address: "Email address", share: "Share this module in the SHAPE community",
    star: "If SHAPE is useful to you,", starLink: "star it on GitHub", repo: "https://github.com/SDLPARK/shape",
    mailHint: "Send this message from your mail and attach the STEP file from the folder.", copy: "Copy", copied: "Copied", mailApp: "Mail app",
    body: "Nickname: {by}\nEmail: {email}\nShare in the SHAPE community: {share}\nModule: {name} ({from}).\n\nPlease attach {file} from {folder}.\n",
    block: "Preferred CAD models: use them where they fit. Design other equipment to work with them.",
    fromLibrary: "- {name} (library: {path})", attached: "- {name} (attached: {file})", usePh: "Optional: module and intended use"
  };
  const MAIL = "13park@kaist.ac.kr";
  const FILES = /(?:^|\n)[ \t]*Files:[ \t]*([^\n]*)\s*$/;
  const fill = (s, v) => String(s).replace(/\{(\w+)\}/g, (m, k) => (k in v ? v[k] : m));
  let catalog = null, chain = Promise.resolve();
  const STAR = "12,2.8 14.8,8.6 21.2,9.4 16.5,13.8 17.7,20.2 12,17.1 6.3,20.2 7.5,13.8 2.8,9.4 9.2,8.6";
  const COLS = "shape.library.cols";
  const stored = (k) => { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch (e) { return null; } };
  const queue = (fn) => (chain = chain.then(fn, fn));
  const REF = /^(- .*?\((?:library|attached): [^)]*\))(?::\s*(.*))?$/;
  const core = (line) => (REF.exec(line) || [line, line])[1];
  const noteOf = (line) => ((REF.exec(line) || [])[2] || "").trim();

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
  function pickLine(item) {
    return item.path ? fill(T.fromLibrary, { name: item.name, path: item.path }) : fill(T.attached, { name: item.name, file: item.file });
  }
  // One model into the request of the open project: its line among the preferred models, and the STEP of a model of your own among the files.
  async function pick(item) {
    const p = split(S.input.fields.optional);
    if (item.mine) {
      const blob = await fetch("/library/" + encodeURIComponent(item.id) + "/" + encodeURIComponent(item.id + ".step")).then((r) => r.blob());
      S.input = await A.api("POST", "/api/p/" + S.name + "/file?name=" + encodeURIComponent(item.id + ".step"), blob);
      item = { name: item.name, path: item.path, file: item.id + ".step" };
    }
    const line = pickLine(item);
    if (!p.picks.some((l) => core(l) === line)) p.picks.push(line);
    if (item.file && p.files.indexOf(item.file) < 0) p.files.push(item.file);
    await saveOptional(p);
  }
  const named = (line) => core(line).replace(/^- /, "").replace(/ \((library|attached): .*\)$/, "");
  // What the helper uses: the models there are, the ones of this run, one more of them, a STEP of the person's own.
  U.library = {
    editable: editable,
    picks: () => (S.input ? split(S.input.fields.optional).picks.map(named) : []),
    items: async () => {
      const r = await A.api("GET", "/api/library").catch(() => ({}));
      return (await loadCatalog()).concat((r.mine || []).map((x) => Object.assign(x, { mine: true })), (r.community || []).map((x) => Object.assign(x, { community: true })));
    },
    pick: (item) => queue(() => pick(item)),
    upload: (file) => A.api("POST", "/api/library/upload?name=" + encodeURIComponent(file.name), file).then((x) => Object.assign(x, { mine: true })),
    rest: (text) => split(text).before,
    keep: (old, text) => { const p = split(old); p.before = String(text || "").trim(); return join(p); }
  };

  A.views.library = function (host) {
    host.className = "cols v-library";
    let group = "all", query = "", mine = [], community = [], open = null, busy = false;
    const grid = h("div", { class: "lib-grid" }), chips = h("div", { class: "row wrap" });
    const web3d = (q) => "https://www.3dfindit.com/en/" + (q ? "search?q=" + encodeURIComponent(q) : "");
    const find3d = h("a", { class: "button lib-3d", href: web3d(""), target: "_blank", rel: "noopener noreferrer", title: T.find3dTitle }, T.find3d, " \u2197");
    const find = h("input", { type: "text", placeholder: T.search, oninput: () => { query = find.value.trim().toLowerCase(); find3d.href = web3d(find.value.trim()); drawGrid(); } });
    const runBody = h("div", { class: "body stack" }), fromBody = h("div", { class: "body" });
    let design = null;

    function picked(item) {
      return !!(S.input && item.path && split(S.input.fields.optional).picks.some((l) => core(l) === pickLine(item)));
    }
    function addPick(item) { return queue(() => _addPick(item)); }
    async function _addPick(item) {
      if (!editable()) return A.notify(S.P ? T.fixed : T.noProject);
      try { await pick(item); } catch (e) { A.notify(e.message); }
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
      const p = split(S.input.fields.optional), m = /\((?:attached|library): (?:.*\/)?([^/)]+)\)$/.exec(core(line));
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

    function setNote(ref, text) { return queue(() => _setNote(ref, text)); }
    async function _setNote(ref, text) {
      const p = split(S.input.fields.optional), v = text.replace(/\s+/g, " ").trim();
      p.picks = p.picks.map((l) => (core(l) === ref ? ref + (v ? ": " + v : "") : l));
      try { await saveOptional(p); } catch (e) { A.notify(e.message); }
    }

    function card(item) {
      const own = item.mine || item.community, sign = [item.by, item.email].filter(Boolean).join(" \u00b7 ");
      const pic = own ? (item.picture ? (item.mine ? "/library/" : "/community/") + encodeURIComponent(item.id) + "/picture.png" : null) : "/web/library/" + item.id + ".jpg";
      return h("div", { class: "lib-card", title: item.name },
        h("div", { class: "lib-pic" }, pic ? h("img", { src: pic, alt: "", loading: "lazy", onerror: (e) => e.target.replaceWith(h("i", { text: "STEP" })) }) : h("i", { text: "STEP" })),
        h("b", { text: item.name }),
        h("span", { class: "sub", text: item.use || "" }),
        h("div", { class: "lib-foot" },
          item.source ? h("a", { href: item.source, target: "_blank", rel: "noopener", text: T.source }) : null,
          own && sign ? h("a", { class: "lib-by", href: item.email ? "mailto:" + item.email : null, title: sign },
            item.by ? h("b", { class: "one", text: item.by }) : null, item.email ? h("span", { class: "one", text: item.email }) : null) : null,
          item.mine ? h("button", { class: "ghost", text: T.remove, onclick: () => A.confirmThen(item.name + "?", T.remove, async () => {
            mine = (await A.api("DELETE", "/api/library/" + encodeURIComponent(item.id))).mine.map((x) => Object.assign(x, { mine: true }));
            drawGrid();
          }) }) : null,
          h("span", { class: "grow" }),
          picked(item) ? h("button", { class: "lib-plus on", title: T.remove, "aria-label": T.remove + ": " + item.name, disabled: !editable(), onclick: () => dropPick(pickLine(item)) }, "\u2713")
            : h("button", { class: "lib-plus", title: T.use, "aria-label": T.use + ": " + item.name, disabled: !editable(), onclick: () => addPick(item) }, "+")));
    }
    async function drawGrid() {
      const all = (await loadCatalog()).concat(mine, community);
      chips.textContent = "";
      T.groups.forEach(([k, name]) => chips.appendChild(h("button", { class: "chip" + (group === k ? " on" : ""), text: name, onclick: () => { group = k; drawGrid(); } })));
      grid.textContent = "";
      const shown = all.filter((x) => (group === "all" || (group === "community" ? x.mine || x.community : x.group === group)) &&
        (!query || (x.name + " " + (x.use || "")).toLowerCase().indexOf(query) >= 0));
      shown.forEach((x) => grid.appendChild(card(x)));
      if (!shown.length && query) {
        const q = find.value.trim();
        grid.appendChild(h("div", { class: "lib-miss stack" }, h("p", { text: fill(T.find3dMiss, { q: q }) }),
          h("a", { href: web3d(q), target: "_blank", rel: "noopener noreferrer", text: fill(T.find3dLink, { q: q }) + " \u2197" })));
      }
    }

    function drawRun() {
      runBody.textContent = "";
      if (!S.P) return runBody.appendChild(h("p", { class: "sub", text: T.noProject }));
      if ((S.P.entry || "workflow") !== "workflow") return runBody.appendChild(h("p", { class: "sub", text: T.newOnly }));
      const p = split(((S.input && S.input.fields) || {}).optional), can = editable();
      runBody.appendChild(h("ul", { class: "list lib-picks" }, p.picks.map((line) => h("li", {}, h("div", { class: "head" },
        h("span", { class: "title grow", text: named(line) }),
        can ? h("button", { class: "ghost", text: "×", "aria-label": T.remove, onclick: () => dropPick(line) }) : null),
        can ? h("input", { type: "text", class: "lib-use", placeholder: T.usePh, "aria-label": T.usePh, value: noteOf(line),
          onchange: (e) => setNote(core(line), e.target.value) })
          : noteOf(line) ? h("p", { class: "sub", text: noteOf(line) }) : null))));
      if (can) {
        const pick = h("input", { type: "file", multiple: true, accept: ".step,.stp", hidden: true, onchange: () => addFiles(pick.files) });
        const drop = h("button", { class: "attach", type: "button", onclick: () => pick.click() }, h("i", { text: "+" }), T.addStep);
        drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
        drop.addEventListener("dragleave", () => drop.classList.remove("over"));
        drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); addFiles(e.dataTransfer.files); });
        runBody.appendChild(h("div", { class: "files" }, drop, pick));
      }
      runBody.appendChild(h("p", { class: "sub", text: can ? T.runHint : T.fixed }));
      if (can) runBody.appendChild(h("p", { class: "sub lib-note", text: T.find3dNote }));
    }

    function thanks(item) {
      const dialog = document.getElementById("dialog");
      dialog.textContent = "";
      dialog.className = "lib-thanks";
      const by = h("input", { type: "text", autocomplete: "off", placeholder: T.nick });
      const email = h("input", { type: "text", inputmode: "email", autocomplete: "off", placeholder: T.address });
      const share = h("input", { type: "checkbox", checked: item.share !== false });
      const sign = async () => {
        const v = { by: by.value.trim(), email: email.value.trim(), share: share.checked };
        try { mine = (await A.api("PUT", "/api/library/" + encodeURIComponent(item.id), v)).mine.map((x) => Object.assign(x, { mine: true })); drawGrid(); }
        catch (e) { A.notify(e.message); }
        return v;
      };
      const letter = h("div", { class: "stack lib-mail", hidden: true });
      const draw = () => {
        const v = { by: by.value.trim(), email: email.value.trim(), share: share.checked }, f = item.from || {}, subject = fill(T.subject, { name: item.name });
        const body = fill(T.body, { by: v.by, email: v.email, share: v.share ? "yes" : "no", name: item.name,
          from: [f.project, f.module].filter(Boolean).join(" "), file: item.id + ".step", folder: folderOf(item) });
        const q = (to, su, bo) => "?" + to + "=" + encodeURIComponent(MAIL) + "&" + su + "=" + encodeURIComponent(subject) + "&" + bo + "=" + encodeURIComponent(body);
        const text = h("textarea", { readonly: true, rows: 7, value: "To: " + MAIL + "\nSubject: " + subject + "\n\n" + body });
        const copy = h("button", { text: T.copy, onclick: () => {
          text.select();
          (navigator.clipboard ? navigator.clipboard.writeText(text.value) : Promise.reject()).catch(() => document.execCommand("copy"))
            .finally(() => { copy.textContent = T.copied; });
        } });
        const web = (href, label) => h("a", { class: "button", href: href, target: "_blank", rel: "noopener", text: label });
        letter.textContent = "";
        letter.appendChild(h("p", { class: "sub", text: T.mailHint }));
        letter.appendChild(text);
        letter.appendChild(h("div", { class: "row wrap" }, copy, h("span", { class: "grow" }),
          web("https://mail.google.com/mail/?view=cm&fs=1&" + q("to", "su", "body").slice(1), "Gmail"),
          web("https://outlook.office.com/mail/deeplink/compose" + q("to", "subject", "body"), "Outlook"),
          h("a", { class: "button", href: "mailto:" + MAIL + "?subject=" + encodeURIComponent(subject) + "&body=" + encodeURIComponent(body), text: T.mailApp })));
        letter.hidden = false;
      };
      const send = async () => { await sign(); draw(); };
      [by, email, share].forEach((x) => x.addEventListener("input", () => { if (!letter.hidden) draw(); }));
      const star = h("svg", { class: "lib-star-icon", viewBox: "0 0 24 24", "aria-hidden": "true" },
        h("polygon", { class: "o", points: STAR }), h("polygon", { class: "f", points: STAR }));
      dialog.appendChild(h("div", { class: "stack" }, h("h3", { text: T.thanks }), h("p", { text: T.thanksText }),
        h("p", { class: "lib-star" }, star, h("span", {}, T.star + " ", h("a", { href: T.repo, target: "_blank", rel: "noopener", text: T.starLink }), ".")),
        h("div", { class: "row" }, by, email), h("label", { class: "row" }, share, T.share), letter,
        h("div", { class: "row" }, h("span", { class: "grow" }),
          h("button", { text: T.folder, onclick: () => A.api("POST", "/api/library/" + encodeURIComponent(item.id)).catch((e) => A.notify(e.message)) }),
          h("button", { text: T.mail, onclick: send }),
          h("button", { class: "primary", text: T.close, onclick: async () => { await sign(); dialog.close(); } }))));
      dialog.showModal();
    }
    let folder = "";
    function folderOf(item) { return folder ? folder.replace(/[\\/]+$/, "") + (folder.indexOf("\\") >= 0 ? "\\" : "/") + item.id : item.id; }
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
          h("div", { class: "head" }, A.chip(m.id, "id"), h("span", { class: "title grow one", text: titleOf(m), title: titleOf(m) }),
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
          group = "community";
          drawGrid();
          thanks(item);
        } catch (e) { A.notify(e.message); }
        busy = false; save.textContent = T.add; sync();
      });
    }

    const cols = stored(COLS) || [260, 320];
    const setCols = () => { host.style.setProperty("--lib-run", cols[0] + "px"); host.style.setProperty("--lib-from", cols[1] + "px"); };
    function splitter(which) {
      const bar = h("div", { class: "lib-split", role: "separator", "aria-orientation": "vertical" });
      bar.addEventListener("pointerdown", (e) => {
        e.preventDefault();
        try { bar.setPointerCapture(e.pointerId); } catch (err) { /* synthetic pointer */ }
        bar.classList.add("on");
        const x0 = e.clientX, start = cols.slice(), room = host.clientWidth - 360 - 40;
        const move = (ev) => {
          const dx = ev.clientX - x0;
          if (which === 0) cols[0] = Math.max(200, Math.min(room - start[1], start[0] - dx));
          else { const run = Math.max(200, Math.min(start[0] + start[1] - 240, start[0] + dx)); cols[1] = start[1] - (run - start[0]); cols[0] = run; }
          setCols();
        };
        const up = () => { bar.classList.remove("on"); bar.removeEventListener("pointermove", move); localStorage.setItem(COLS, JSON.stringify(cols)); };
        bar.addEventListener("pointermove", move);
        bar.addEventListener("pointerup", up, { once: true });
        bar.addEventListener("pointercancel", up, { once: true });
      });
      return bar;
    }
    setCols();
    host.appendChild(h("section", { class: "box lib-main" }, h("header", {}, h("h2", { text: T.title }), h("span", { class: "grow" }), find, find3d),
      h("div", { class: "body stack" }, chips, grid)));
    host.appendChild(splitter(0));
    host.appendChild(h("section", { class: "box lib-run" }, h("header", {}, h("h2", { text: T.run })), runBody));
    host.appendChild(splitter(1));
    host.appendChild(h("section", { class: "box lib-from" }, h("header", {}, h("h2", { text: T.from })), fromBody));
    const cs = S.P ? A.stage("concept") : {};
    if (cs && cs.design) A.readJson(cs.design).then((d) => { design = d; drawFrom(); }).catch(() => null);
    A.api("GET", "/api/library").then((r) => {
      mine = (r.mine || []).map((x) => Object.assign(x, { mine: true }));
      community = (r.community || []).map((x) => Object.assign(x, { community: true }));
      folder = r.folder || "";
      drawGrid();
    }).catch(() => drawGrid());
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
