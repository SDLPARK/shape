(function () {
  "use strict";
  // Records the workflow replay of the system view as a video with the SHAPE logo, and saves a 3D view as a picture with it.
  const U = (window.SHAPE_UI = window.SHAPE_UI || {});
  const A = () => U.app;
  const SIZES = { "720p": [1280, 720], "1080p": [1920, 1080] }, CARD = 2200, FPS = 30;
  const TYPES = ["video/mp4;codecs=avc1.42E01E", "video/mp4", "video/webm;codecs=vp9", "video/webm"];

  function cube(g, x, y, s) {
    const r = s * 0.5, k = s * 0.29, faces = [["#3d8bff", [[x, y - k], [x + r, y], [x, y + k], [x - r, y]]],
      ["#1f5fd0", [[x - r, y], [x, y + k], [x, y + k + s * 0.62], [x - r, y + s * 0.62]]],
      ["#0f3a8a", [[x + r, y], [x, y + k], [x, y + k + s * 0.62], [x + r, y + s * 0.62]]]];
    faces.forEach(([fill, pts]) => {
      g.beginPath();
      pts.forEach((p, i) => (i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])));
      g.closePath();
      g.fillStyle = fill;
      g.fill();
      g.strokeStyle = "#ffffff";
      g.lineWidth = Math.max(1, s * 0.035);
      g.lineJoin = "round";
      g.stroke();
    });
  }

  function mark(g, x, y, s, light) {
    cube(g, x + s * 0.5, y + s * 0.3, s);
    g.font = "800 " + Math.round(s * 0.92) + "px Inter, 'Segoe UI', Arial, sans-serif";
    g.textBaseline = "middle";
    g.fillStyle = light ? "#ffffff" : "#0b1220";
    g.fillText("SHAPE", x + s * 1.25, y + s * 0.62);
    return s * 1.25 + g.measureText("SHAPE").width;
  }

  function card(g, W, H, title, sub) {
    g.fillStyle = "#f5f8fb";
    g.fillRect(0, 0, W, H);
    const s = H * 0.16;
    g.font = "800 " + Math.round(s * 0.92) + "px Inter, 'Segoe UI', Arial, sans-serif";
    const wide = s * 1.25 + g.measureText("SHAPE").width;
    mark(g, (W - wide) / 2, H * 0.3, s);
    g.textAlign = "center";
    g.fillStyle = "#334155";
    g.font = "500 " + Math.round(H * 0.042) + "px Inter, 'Segoe UI', Arial, sans-serif";
    g.fillText(title, W / 2, H * 0.62);
    if (sub) {
      g.fillStyle = "#2563eb";
      g.font = "500 " + Math.round(H * 0.03) + "px Consolas, 'Courier New', monospace";
      g.fillText(sub, W / 2, H * 0.71);
    }
    g.textAlign = "left";
  }

  function frame(g, W, H, src, text, clock, under) {
    g.fillStyle = "#f5f6f8";
    g.fillRect(0, 0, W, H);
    g.drawImage(src, 0, 0, src.width, src.height, 0, 0, W, H);
    if (under) under();
    const s = H * 0.045, pad = H * 0.03;
    g.fillStyle = "rgba(255,255,255,0.86)";
    g.font = "800 " + Math.round(s * 0.92) + "px Inter, 'Segoe UI', Arial, sans-serif";
    const wide = s * 1.25 + g.measureText("SHAPE").width;
    g.beginPath();
    g.roundRect(pad - s * 0.35, pad - s * 0.3, wide + s * 0.7, s * 1.55, s * 0.3);
    g.fill();
    mark(g, pad, pad, s);
    if (!text && !clock) return;
    const fs = Math.round(H * 0.026), line = text.length > 120 ? text.slice(0, 117) + "..." : text;
    g.font = "500 " + fs + "px Inter, 'Segoe UI', Arial, sans-serif";
    const tw = Math.min(W - 2 * pad, g.measureText(line).width + fs * 1.6);
    g.fillStyle = "rgba(11,18,32,0.72)";
    g.beginPath();
    g.roundRect((W - tw) / 2, H - pad - fs * 2, tw, fs * 2, fs * 0.4);
    g.fill();
    g.fillStyle = "#ffffff";
    g.textBaseline = "middle";
    g.textAlign = "center";
    g.fillText(line, W / 2, H - pad - fs, W - 2 * pad - fs);
    g.textAlign = "right";
    g.font = "600 " + Math.round(fs * 0.9) + "px Consolas, 'Courier New', monospace";
    g.fillStyle = "rgba(11,18,32,0.7)";
    g.fillText(clock, W - pad, pad + s * 0.45);
    g.textAlign = "left";
  }

  const mimeOf = () => TYPES.find((t) => window.MediaRecorder && MediaRecorder.isTypeSupported(t));
  function save(blob, what, ext) {
    const name = "SHAPE_" + A().S.name + what + "_" + new Date().toISOString().slice(0, 16).replace(/[-:T]/g, "") + "." + ext;
    if (!blob) return A().notify("The picture could not be made.", "bad");
    const a = h("a", { href: URL.createObjectURL(blob), download: name });
    document.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 4000);
    A().notify("Saved " + name + " to your downloads.");
  }

  function record(o, opt) {
    const st = o.stage(), mime = mimeOf();
    if (!st || !st.renderer || !mime) return A().notify("This browser can't record video. Use a recent version of Chrome or Edge.", "bad");
    const [W, H] = SIZES[opt.size], c = document.createElement("canvas"), g = c.getContext("2d");
    c.width = W;
    c.height = H;
    const ratio = st.renderer.getPixelRatio(), parts = [], rec = new MediaRecorder(c.captureStream(FPS), { mimeType: mime, videoBitsPerSecond: opt.size === "1080p" ? 10e6 : 6e6 });
    rec.ondataavailable = (e) => { if (e.data && e.data.size) parts.push(e.data); };
    st.renderer.setPixelRatio(1);
    st.renderer.setSize(W, H, false);
    st.camera.aspect = W / H;
    st.camera.updateProjectionMatrix();
    const keep = { at: st.camera.position.clone(), to: st.controls.target.clone(), framed: st.framedId, held: st.held };
    if (st.framedId !== undefined) {
      st.frame(st.framedId, true);
      st.camera.position.lerp(st.controls.target, 0.14);
      st.controls.update();
    }
    let phase = "intro", since = performance.now(), stopped = false, raf = 0;
    const left = h("span", { class: "sub" }), stop = h("button", { text: "Stop", onclick: () => finish(true) });
    const bar = h("div", { class: "film-bar", role: "status" }, h("span", { class: "dot rec" }), h("b", { text: "Recording the video" }), left,
      h("span", { class: "sub", text: "Keep this tab active." }), stop);
    document.body.appendChild(bar);
    st.afterRender = () => {
      if (phase === "intro") card(g, W, H, o.title(), "Designed with SHAPE");
      else if (phase === "outro") card(g, W, H, o.title(), "github.com/SDLPARK/shape");
      else frame(g, W, H, st.renderer.domElement, o.caption(), o.clock());
    };
    function tick(now) {
      if (stopped) return;
      st.dirty = true;
      if (phase === "intro" && now - since > CARD) { phase = "play"; o.seek(0); o.play(); }
      else if (phase === "play") {
        const idle = opt.skip && o.idle();
        if (idle) o.jump(idle[1] - 0.3);
        if (!o.playing()) { phase = "outro"; since = now; }
      } else if (phase === "outro" && now - since > CARD) return finish(false);
      left.textContent = phase === "play" ? o.clock() : "";
      raf = requestAnimationFrame(tick);
    }
    function finish(early) {
      if (stopped) return;
      stopped = true;
      cancelAnimationFrame(raf);
      if (early) o.pause();
      rec.onstop = () => {
        st.afterRender = null;
        st.renderer.setPixelRatio(ratio);
        st.camera.position.copy(keep.at);
        st.controls.target.copy(keep.to);
        st.controls.update();
        st.framedId = keep.framed;
        st.held = true;
        st._resize();
        st.held = keep.held;
        bar.remove();
        if (!parts.length) return A().notify("No video was recorded.", "bad");
        save(new Blob(parts, { type: mime.split(";")[0] }), "", mime.indexOf("mp4") >= 0 ? "mp4" : "webm");
      };
      rec.stop();
    }
    rec.start(1000);
    raf = requestAnimationFrame(tick);
  }

  function ask(o) {
    const dialog = document.getElementById("dialog");
    if (!o.total()) return A().notify("The replay is not ready yet.", "bad");
    const pick = (name, values, on) => {
      let value = on;
      const seg = h("div", { class: "seg" }, values.map((v) => h("button", { type: "button", class: v === on ? "on" : "", text: v,
        onclick: (e) => { value = v; seg.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === e.currentTarget)); } })));
      return { node: h("div", { class: "row" }, h("span", { style: "min-width:120px", text: name }), seg), value: () => value };
    };
    const size = pick("Size", Object.keys(SIZES), "1080p"), skip = h("input", { type: "checkbox", checked: true });
    const secs = Math.round(o.total() / Math.max(o.rate(), 0.5));
    dialog.textContent = "";
    dialog.className = "";
    dialog.appendChild(h("div", { class: "stack" }, h("h2", { text: "Save the replay as a video" }),
      h("p", { text: "SHAPE records the workflow as it plays at the speed set below the viewer (" + o.rate() + "×). Recording takes about " + A().span(secs + 4) + ". The video includes the SHAPE logo, a title card and an end card." }),
      size.node, h("label", { class: "row" }, skip, " Skip periods with no movement"),
      h("div", { class: "row" }, h("span", { class: "grow" }), h("button", { text: "Cancel", onclick: () => dialog.close() }),
        h("button", { class: "primary", text: "Record", onclick: () => { dialog.close(); record(o, { size: size.value(), skip: skip.checked }); } }))));
    dialog.showModal();
  }

  // The labels and marks over the 3D view, drawn where they are on the screen.
  function tags(g, st, k) {
    const box = st.host.getBoundingClientRect();
    [].forEach.call(st.overlay.children, (n) => {
      const r = n.getBoundingClientRect(), cs = getComputedStyle(n);
      if (!r.width || !r.height || cs.display === "none" || cs.visibility === "hidden" || r.right < box.left || r.left > box.right || r.bottom < box.top || r.top > box.bottom) return;
      const x = (r.left - box.left) * k, y = (r.top - box.top) * k, w = r.width * k, hh = r.height * k;
      g.beginPath();
      g.roundRect(x, y, w, hh, (parseFloat(cs.borderTopLeftRadius) || 0) * k);
      g.fillStyle = cs.backgroundColor;
      g.fill();
      if (parseFloat(cs.borderTopWidth)) { g.lineWidth = parseFloat(cs.borderTopWidth) * k; g.strokeStyle = cs.borderTopColor; g.stroke(); }
      const text = (n.innerText || "").trim();
      if (!text) return;
      g.font = cs.fontWeight + " " + parseFloat(cs.fontSize) * k + "px " + cs.fontFamily;
      g.fillStyle = cs.color;
      g.textAlign = "center";
      g.textBaseline = "middle";
      g.fillText(text, x + w / 2, y + hh / 2, w - (parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight)) * k);
      g.textAlign = "left";
    });
  }

  // The 3D view as it is now, about 2400 px wide, with its labels, the SHAPE logo and the project's name.
  function take(st) {
    const w = st.host.clientWidth, hh = st.host.clientHeight;
    if (!st.renderer || !w || !hh) return A().notify("The 3D view is not ready yet.", "bad");
    const W = 2400, H = Math.round(W * hh / w), ratio = st.renderer.getPixelRatio(), held = st.held, c = document.createElement("canvas"), g = c.getContext("2d");
    const S = A().S, m = S.module && A().moduleOf(S.module), title = A().shown(S.name) + (m ? ": " + m.id + (U.helpers ? " " + U.helpers.titleOf(m) : "") : "");
    c.width = W;
    c.height = H;
    st.renderer.setPixelRatio(1);
    st.renderer.setSize(W, H, false);
    st.renderer.render(st.scene, st.camera);
    frame(g, W, H, st.renderer.domElement, title, "", () => tags(g, st, W / w));
    st.renderer.setPixelRatio(ratio);
    st.held = true;
    st._resize();
    st.held = held;
    st.dirty = true;
    c.toBlob((blob) => save(blob, m ? "_" + m.id : "", "png"), "image/png");
  }

  // The 3D view as the person sees it now, for the helper to look at: `wide` pixels across, with its labels and its title. The view
  // itself stays as it is.
  const titleOf = () => { const S = A().S, m = S.module && A().moduleOf(S.module); return A().shown(S.name) + (m ? ": " + m.id + (U.helpers ? " " + U.helpers.titleOf(m) : "") : ""); };
  function grab(st, wide) {
    const w = st.host.clientWidth, hh = st.host.clientHeight;
    if (!st.renderer || !w || !hh) return null;
    const W = wide, H = Math.round(W * hh / w), c = document.createElement("canvas"), g = c.getContext("2d");
    c.width = W;
    c.height = H;
    st.renderer.render(st.scene, st.camera);
    frame(g, W, H, st.renderer.domElement, titleOf(), "", () => tags(g, st, W / w));
    return c;
  }
  let stages = [];
  const live = (st) => !!st.renderer && st.host.isConnected;

  function h() { return A().h.apply(null, arguments); }

  U.film = { button: (o) => h("button", { text: "Save video", title: "Record the replay as a video with the SHAPE logo", onclick: () => ask(o) }),
    shot: (st) => { stages = stages.filter(live).concat([st]); return h("div", { class: "shots3d" },
      h("button", { class: "chip shot3d", type: "button", text: "Save picture", title: "Save this view as a picture with the SHAPE logo", onclick: () => take(st) }),
      h("button", { class: "chip", type: "button", text: "Render", title: "Show it with materials and light, and save a picture or a video that turns once around it", onclick: () => U.render.open(st) })); },
    stage: () => stages.filter((st) => live(st) && st.host.clientWidth > 0).pop() || null, grab: grab, frame: frame, save: save, mime: mimeOf };
})();
