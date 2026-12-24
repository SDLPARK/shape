"use strict";
// Ask for help: the person picks modules and writes a question, and only these go into the file (ui/excerpt.py).
(function () {
  const A = window.SHAPE_UI.app, h = A.h, $ = (id) => document.getElementById(id);
  const KINDS = [["review", "Review my design"], ["solve", "Solve a problem"], ["support", "Help me build or use it"]];

  function ask() {
    const S = A.S, dialog = $("dialog"), at = "/api/p/" + encodeURIComponent(S.name);
    const rows = ((S.P || {}).modules || []).map((m) => ({ m: m, box: h("input", { type: "checkbox", disabled: (m.cad || {}).status !== "done" }) }));
    const kind = h("select", {}, KINDS.map((k) => h("option", { value: k[0], text: k[1] })));
    const title = h("input", { type: "text", maxlength: 120, required: true }), text = h("textarea", { rows: 4, maxlength: 4000, required: true });
    const words = h("input", { type: "text", placeholder: "e.g. a material, a partner" }), error = h("p", { class: "err" }), next = h("button", { type: "submit", class: "primary", text: "Next" });
    let id = null;
    const form = h("form", {}, h("h3", { text: "Ask for help" }),
      h("p", { class: "sub", text: "We'll put only the modules you select in a new file. Everything else stays on this computer." }),
      h("fieldset", { class: "stack" }, h("legend", { text: "Modules to share" }), rows.map((r) => h("label", { class: "row" }, r.box, h("span", { text: r.m.id + ": " + String(r.m.title || r.m.name || "").replace(/_/g, " ") }), r.box.disabled ? h("span", { class: "sub", text: "no CAD yet" }) : null))),
      h("label", { class: "stack" }, "What you need", kind), h("label", { class: "stack" }, "Title", title), h("label", { class: "stack" }, "Your question", text),
      h("label", { class: "stack" }, "Additional words to hide, separated by commas (optional)", words), error,
      h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { type: "button", text: "Cancel", onclick: () => dialog.close() }), next));
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      next.disabled = true;
      next.textContent = "Preparing …";
      error.textContent = "";
      try {
        const picked = rows.filter((r) => r.box.checked).map((r) => r.m.id);
        const r = await A.api("POST", at + "/excerpt", { modules: picked, kind: kind.value, title: title.value, ask: text.value, words: words.value });
        id = r.id;
        if (!dialog.open) { A.api("POST", at + "/bundle", { id: id }).catch(() => {}); return; }
        form.replaceWith(result(r));
      } catch (e2) { error.textContent = e2.message; next.disabled = false; next.textContent = "Next"; }
    });
    function result(r) {
      const line = (t, sub) => h("p", { class: sub ? "sub" : "", text: t }), size = (r.size / 1e6).toFixed(1) + " MB";
      const body = h("div", { class: "stack" }, h("h3", { text: "This is all they'll see" }), line(r.modules.join(", ") + " and your question. " + r.files + " files, " + size + "."),
        h("details", {}, h("summary", { text: "Files" }), r.shown.map((f) => line(f[0], true))));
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
          body.append(line("Saved: " + made.file), line("Please upload the file to SDLHub as a new project, then press Ask for help.", true),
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
