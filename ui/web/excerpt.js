"use strict";
// Ask for help: the person picks modules and writes a question, and only these go into the file (ui/excerpt.py).
(function () {
  const A = window.SHAPE_UI.app, h = A.h, $ = (id) => document.getElementById(id);
  const KINDS = [["review", "Review my design"], ["solve", "Solve a problem"], ["support", "Help me build or use it"]];
  const TO = [["direct", "Send directly to a company or an individual", "We'll create a ZIP file with the parts lists and the original STEP files, including the manufacturers' CAD."],
    ["web", "Upload to SDLHub or another website", "We'll create a .shape file and show each manufacturer's part as a box."]];

  function ask() {
    const S = A.S, dialog = $("dialog"), at = "/api/p/" + encodeURIComponent(S.name);
    const rows = ((S.P || {}).modules || []).map((m) => ({ m: m, box: h("input", { type: "checkbox", disabled: (m.cad || {}).status !== "done" }) }));
    const kind = h("select", {}, KINDS.map((k) => h("option", { value: k[0], text: k[1] })));
    const title = h("input", { type: "text", maxlength: 120, required: true }), text = h("textarea", { rows: 4, maxlength: 4000, required: true });
    const words = h("input", { type: "text", placeholder: "e.g. a material, a partner" }), error = h("p", { class: "err" }), next = h("button", { type: "submit", class: "primary", text: "Next" });
    const to = TO.map((t) => h("input", { type: "radio", name: "to", value: t[0], required: true, onchange: () => { more.hidden = !to[1].checked; } }));
    const simple = h("input", { type: "checkbox", checked: true, onchange: () => { keep.hidden = !simple.checked; } }), kept = new Set(), list = h("div", { class: "stack parts-out" });
    const add = h("select", { "aria-label": "Add a part", onchange: () => { kept.add(add.value); draw(); } }), key = (p) => p.id + ":" + p.part;
    const keep = h("div", { class: "stack" }, h("span", { class: "sub", text: "Parts to keep in their original shape (optional)" }), list, add);
    const more = h("div", { class: "stack", hidden: true }, h("label", { class: "row" }, simple, h("span", { text: "Fill in holes and internal cavities in the other parts" })), keep);
    let id = null, parts = [];
    function draw() {
      const mine = parts.filter((p) => !p.auto && rows.some((r) => r.box.checked && r.m.id === p.id)), name = (p) => p.id + " · " + p.name;
      list.replaceChildren(...mine.filter((p) => kept.has(key(p))).map((p) => h("label", { class: "row" }, h("input", { type: "checkbox", checked: true, onchange: () => { kept.delete(key(p)); draw(); } }), h("span", { text: name(p) }))));
      add.replaceChildren(h("option", { value: "", text: "Add a part …" }), ...mine.filter((p) => !kept.has(key(p))).map((p) => h("option", { value: key(p), text: name(p) })));
    }
    rows.forEach((r) => r.box.addEventListener("change", draw));
    A.api("GET", at + "/parts").then((r) => { parts = r.parts || []; draw(); }).catch(() => {});
    draw();
    const form = h("form", {}, h("h3", { text: "Ask for help" }),
      h("p", { class: "sub", text: "We'll put only the modules you select in a new file. Everything else stays on this computer." }),
      h("fieldset", { class: "stack" }, h("legend", { text: "Modules to share" }), rows.map((r) => h("label", { class: "row" }, r.box, h("span", { text: r.m.id + ": " + String(r.m.title || r.m.name || "").replace(/_/g, " ") }), r.box.disabled ? h("span", { class: "sub", text: "no CAD yet" }) : null))),
      h("fieldset", { class: "stack" }, h("legend", { text: "Where will you send the file?" }), TO.map((t, n) => h("label", { class: "row" }, to[n], h("span", {}, h("span", { text: t[1] }), h("div", { class: "sub", text: t[2] })))), more),
      h("label", { class: "stack" }, "What you need", kind), h("label", { class: "stack" }, "Title", title), h("label", { class: "stack" }, "Your question", text),
      h("label", { class: "stack" }, "Additional words to hide, separated by commas (optional)", words), error,
      h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { type: "button", text: "Cancel", onclick: () => dialog.close() }), next));
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      next.disabled = true;
      next.textContent = "Preparing …";
      error.textContent = "";
      const slow = setTimeout(() => { next.textContent = "Preparing the file. This may take a few minutes."; }, 8000);
      try {
        const picked = rows.filter((r) => r.box.checked).map((r) => r.m.id);
        const r = await A.api("POST", at + "/excerpt", { modules: picked, kind: kind.value, title: title.value, ask: text.value, words: words.value,
          direct: to[0].checked, simple: to[1].checked && simple.checked, keep: [...kept] });
        id = r.id;
        if (!dialog.open) { A.api("POST", at + "/bundle", { id: id }).catch(() => {}); return; }
        form.replaceWith(result(r));
      } catch (e2) { error.textContent = e2.message; next.disabled = false; next.textContent = "Next"; } finally { clearTimeout(slow); }
    });
    function result(r) {
      const line = (t, sub) => h("p", { class: sub ? "sub" : "", text: t }), size = (r.size / 1e6).toFixed(1) + " MB";
      const body = h("div", { class: "stack" }, h("h3", { text: "This is all they'll see" }), line(r.modules.join(", ") + " and your question. " + r.files + " files, " + size + "."),
        h("details", {}, h("summary", { text: "Files" }), r.shown.map((f) => line(f[0], true))));
      const names = (l) => l.slice(0, 6).join(", ") + (l.length > 6 ? ", …" : ""), s = r.shapes;
      if (s.makers.length) body.appendChild(line("We've included the manufacturers' CAD files for these parts: " + names(s.makers) + ". Please share the file privately and don't post it online."));
      if (s.filled.length) body.appendChild(line("We filled in the holes and internal cavities of " + s.filled.length + (s.filled.length === 1 ? " part." : " parts.")));
      if (s.open.length) body.appendChild(line("We couldn't fill in all the holes in these parts: " + names(s.open) + "."));
      if (s.boxes.length) body.appendChild(line("We represented these parts as boxes: " + names(s.boxes) + "."));
      if (s.hidden.length) body.appendChild(line("We left out these parts because they aren't visible from the outside: " + names(s.hidden) + ". Other parts' descriptions may still mention them."));
      if (r.hid.length) body.appendChild(line("We hid these words: " + r.hid.map((x) => x[0] + " (" + x[1] + ")").join(", ") + "."));
      if (r.asked.length) body.appendChild(h("p", { class: "err", text: "Your question mentions something you're not sharing: " + r.asked.join(", ") + "." }));
      if (r.hints.length) body.appendChild(line("These words from your request are still in the parts list and may reveal what the system is for: " + r.hints.map((x) => x[0]).join(", ") + ". To hide any of them, please go back and add them to the list of words to hide."));
      if (r.told.length) body.appendChild(line("These names from other parts of your project also appear in the names of the modules you're sharing, so they'll stay in the file: " + r.told.join(", ") + "."));
      if (r.near.length) body.appendChild(line("These words are still in the file and are similar to the ones you hid: " + r.near.join(", ") + ". To hide any of them, please go back and add them to the list of words to hide."));
      if (r.sharing === "private_only") body.appendChild(h("p", { class: "err", text: "These modules contain files that the manufacturer hasn't licensed for sharing, so you can't send this file." }));
      const save = h("button", { class: "primary", text: "Save to Downloads", onclick: async () => {
        const was = id;
        id = null;
        try {
          const made = await A.api("POST", at + "/bundle", { id: was, save: true });
          body.textContent = "";
          body.append(line("Saved: " + made.file), line(r.direct ? "Please send the file directly to the recipient, for example by email." : "Please upload the file to SDLHub as a new project, then press Ask for help.", true),
            h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { class: "primary", text: "Done", onclick: () => dialog.close() })));
        } catch (e) { body.appendChild(h("p", { class: "err", text: e.message })); }
      } });
      const back = () => { A.api("POST", at + "/bundle", { id: id }).catch(() => {}); id = null; next.disabled = false; next.textContent = "Next"; body.replaceWith(form); };
      body.appendChild(h("div", { class: "row" }, h("button", { text: "Back", onclick: back }), h("span", { class: "grow" }), h("button", { text: "Cancel", onclick: () => dialog.close() }), save));
      return body;
    }
    dialog.textContent = "";
    dialog.className = "";
    dialog.onclose = () => { dialog.onclose = null; if (id) A.api("POST", at + "/bundle", { id: id }).catch(() => {}); };
    dialog.appendChild(form);
    dialog.showModal();
  }
  document.addEventListener("DOMContentLoaded", () => $("excerpt").addEventListener("click", ask));
})();
