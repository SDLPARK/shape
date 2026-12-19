"use strict";
// A received project: the parts the sender could not pass on, drawn as placeholders. The person adds the maker's file on a part's row.
(function () {
  const U = window.SHAPE_UI, A = U.app, h = A.h, enc = encodeURIComponent;
  const STYLE = "dialog.placeholders td small{display:block;margin-top:2px}" +
    "dialog.placeholders input[type=file]{max-width:210px;font-size:12px}dialog.placeholders td .row{justify-content:flex-end;margin-top:4px}";
  const STATE = { placeholder: "Placeholder", box: "Box (could not draw a placeholder)", "left out": "Omitted from the file" };
  const DONE = { placed: "Your file, placed in the original position", fitted: "Your file, positioned by size" };

  function link(url) {
    let u = null;
    try { u = new URL(String(url || "")); } catch (e) { return null; }
    if (u.protocol !== "https:" && u.protocol !== "http:") return null;
    const a = document.createElement("a");
    a.textContent = "Manufacturer's page";
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.href = u.href;
    return a;
  }

  function show(name, onlyIfAny) {
    const dialog = document.getElementById("dialog");
    let changed = false, notice = null;
    return A.api("GET", "/api/p/" + enc(name) + "/placeholders").then((data) => {
      let parts = data.parts || [];
      if (!parts.length && onlyIfAny) return;
      if (dialog.open) {
        if (onlyIfAny) return;
        dialog.close();
      }
      const draw = () => {
        dialog.textContent = "";
        dialog.className = "get-list placeholders";
        const rows = parts.map((p) => {
          const said = h("small", { class: "sub" });
          if (notice && notice.key === p.key) { said.className = "get-ok"; said.textContent = notice.text; }
          const pick = h("input", { type: "file", accept: ".step,.stp", "aria-label": "Manufacturer's STEP file for " + p.name });
          const add = h("button", { type: "button", text: "Add", onclick: async () => {
            const file = pick.files[0];
            if (!file) { said.className = "err"; said.textContent = "Select the manufacturer's STEP file first."; return; }
            add.disabled = true;
            said.className = "sub";
            said.textContent = "Adding " + file.name;
            try {
              const r = await A.api("POST", "/api/p/" + enc(name) + "/placeholders?key=" + enc(p.key) + "&name=" + enc(file.name), file);
              changed = true;
              parts = r.parts || parts;
              notice = r.notice ? { key: p.key, text: r.notice } : null;
              draw();
            } catch (e) { add.disabled = false; said.className = "err"; said.textContent = e.message; }
          } });
          const page = link(p.url);
          return h("tr", {},
            h("td", {}, h("b", { text: p.name }), h("small", { class: "sub", text: [p.maker, p.product, p.part_number].filter(Boolean).join(", ") })),
            h("td", {}, page, p.file ? h("small", { class: "sub", text: "Sender's file: " + p.file }) : null),
            h("td", {}, h("div", { text: p.state !== "open" ? DONE[p.state] || p.state : STATE[p.as] || p.as }),
              p.put ? h("small", { class: "sub", text: p.put }) : null,
              p.as !== "left out" ? h("div", { class: "row" }, pick, add) : null, said));
        });
        dialog.appendChild(h("div", { class: "stack" }, h("h3", { text: "Parts shown as placeholders" }),
          h("p", { class: "sub", text: "The sender couldn't share these parts, so simple placeholders of the same size take their place. "
            + "To replace a placeholder, download the manufacturer's STEP file and add it in the corresponding row. The file stays on this computer." }),
          h("div", { class: "get-rows" }, parts.length ? h("table", {}, h("tbody", {}, rows)) : h("p", { class: "sub", text: "This project has no placeholders." })),
          h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { type: "button", class: "primary", text: "Close", onclick: () => dialog.close() }))));
      };
      dialog.onclose = () => { dialog.onclose = null; if (changed && A.S.name === name) A.mount(); };
      draw();
      if (!dialog.open) dialog.showModal();
    }).catch((e) => { if (!onlyIfAny) A.notify(e.message); });
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.head.appendChild(Object.assign(document.createElement("style"), { textContent: STYLE }));
    document.getElementById("example").addEventListener("click", () => { if (A.S.received && A.S.name) show(A.S.name, false); });
  });
  window.SHAPE_UI = Object.assign(window.SHAPE_UI || {}, { placeholders: { show: show } });
})();
