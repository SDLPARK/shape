(function () {
  "use strict";
  // Draws a 3D view again with materials, light and shadows, and saves it as a picture or as a turn of 10 s. It works on copies in a
  // renderer of its own, so the view itself stays as it is.
  const THREE = window.THREE, U = (window.SHAPE_UI = window.SHAPE_UI || {});
  const A = () => U.app;
  const SHOWN = [1280, 720], FILM = [1920, 1080], WIDE = [2400, 1350], TURN = 10, FPS = 30;
  const STEEL = ["metal", 0xa9adb3, 0.26];
  // The words for a material, with what it looks like: metal, plastic or glass, its colour and its roughness.
  const WORDS = [
    [/\b(aluminium|aluminum|anodi[sz]ed|EN AW)\b/, "metal", 0xd0d3d8, 0.3],
    [/\b(stainless|steel|chrome|nickel|titanium|[Zz]inc|[Ii]ron)\b/].concat(STEEL),
    [/\b(brass|bronze)\b/, "metal", 0xd9ab55, 0.3],
    [/\bcopper\b(?!.*\b(PVC|PUR|PU|PE|rubber|silicone|insulat\w*)\b)/, "metal", 0xd48a63, 0.3],
    [/\b(glass(?!.?(fib|fill|reinf))|borosilicate|quartz|silica|sapphire|duran|pyrex)\b/, "glass", 0xf3fbf9, 0.02],
    [/\b(acrylic|plexiglas\w*|polycarbonate|PMMA|PC)\b/, "glass", 0xe9f3f8, 0.08],
    [/\b(teflon|PTFE|PFA|FEP|PVDF)\b/, "plastic", 0xf4f4f0, 0.45],
    [/\b(delrin|acetal|POM|polypropylene|polyethylene|HDPE|PP|PE)\b/, "plastic", 0xeeeeea, 0.4],
    [/\bsilicone\b/, "plastic", 0xd9dedf, 0.6],
    [/\b(rubber|EPDM|NBR|FKM|viton|neoprene|nitrile)\b/, "plastic", 0x26282c, 0.8],
    [/\b(PEEK)\b/, "plastic", 0xb89d78, 0.5],
    [/\b(FR-?4|PCB)\b/, "plastic", 0x1f6b45, 0.45],
    [/\b(polyurethane|TPU|PUR|PU|PVC|nylon|polyamide|PA\d*|cable)\b/, "plastic", 0x2d3035, 0.5],
    [/\b(carbon|PETG|PET|PLA|ABS|ASA|plastic|resin|printed)\b/, "plastic", 0x474c54, 0.5],
  ];
  const plain = (text) => String(text || "").replace(/[A-Za-z]{5,}/g, (w) => w.toLowerCase());

  // The material as it is written, else the name, else by size: a small thing is taken as a steel fastener, the rest as plastic in the colour of the view.
  function lookOf(material, name, size, colour) {
    for (const text of [plain(material), plain(name).replace(/\b[A-Z]{2}\b/g, "")]) {
      const found = WORDS.map((w) => [text.search(w[0]), w]).filter((x) => x[0] >= 0).sort((a, b) => a[0] - b[0])[0];
      if (found) return found[1].slice(1);
    }
    return size < 0.025 ? STEEL : ["plastic", colour, 0.5];
  }

  // The corners of a geometry with normals that are smooth across flat angles and sharp at edges, and its connected pieces.
  function shell(g) {
    const pos = g.attributes.position.array, rest = g.userData.rest || pos, idx = g.index ? g.index.array : Uint32Array.from({ length: pos.length / 3 }, (_, i) => i);
    const n = idx.length, ids = new Map(), weld = new Uint32Array(n), face = new Float32Array(n), unit = new Float32Array(n), normal = new Float32Array(3 * n);
    for (let c = 0; c < n; c++) {
      const i = 3 * idx[c], k = Math.round(pos[i] * 1e5) + "," + Math.round(pos[i + 1] * 1e5) + "," + Math.round(pos[i + 2] * 1e5);
      let w = ids.get(k);
      if (w === undefined) ids.set(k, w = ids.size);
      weld[c] = w;
    }
    const a = new THREE.Vector3(), b = new THREE.Vector3(), d = new THREE.Vector3();
    for (let t = 0; t < n; t += 3) {
      a.fromArray(pos, 3 * idx[t]);
      b.fromArray(pos, 3 * idx[t + 1]).sub(a);
      d.fromArray(pos, 3 * idx[t + 2]).sub(a);
      b.cross(d).toArray(face, t);
      b.normalize().toArray(unit, t);
    }
    const first = new Uint32Array(ids.size + 1), at = new Uint32Array(n), up = Uint32Array.from({ length: ids.size }, (_, i) => i);
    const root = (i) => { while (up[i] !== i) i = up[i] = up[up[i]]; return i; };
    for (let c = 0; c < n; c++) first[weld[c] + 1]++;
    for (let i = 0; i < ids.size; i++) first[i + 1] += first[i];
    const next = first.slice();
    for (let c = 0; c < n; c++) { at[next[weld[c]]++] = c; up[root(weld[c])] = root(weld[c - c % 3]); }
    for (let c = 0; c < n; c++) {
      const t = c - c % 3;
      a.set(0, 0, 0);
      for (let k = first[weld[c]]; k < first[weld[c] + 1]; k++) {
        const s = at[k] - at[k] % 3;
        const along = unit[s] * unit[t] + unit[s + 1] * unit[t + 1] + unit[s + 2] * unit[t + 2];
        if (Math.abs(along) > 0.8) a.addScaledVector(d.fromArray(face, s), Math.sign(along));
      }
      a.normalize().toArray(normal, 3 * c);
    }
    const pieces = new Map();
    for (let c = 0; c < n; c++) {
      const r = root(weld[c]);
      let p = pieces.get(r);
      if (!p) pieces.set(r, p = { corners: [], box: new THREE.Box3() });
      p.corners.push(c);
      p.box.expandByPoint(a.fromArray(rest, 3 * idx[c]));
    }
    return { pos: pos, rest: rest, idx: idx, normal: normal, pieces: Array.from(pieces.values()) };
  }

  const reach = (box) => { const s = box.getSize(new THREE.Vector3()); return Math.max(s.x, s.y, s.z); };
  const room = (box) => { const s = box.getSize(new THREE.Vector3()); return Math.max(s.x, 1e-4) * Math.max(s.y, 1e-4) * Math.max(s.z, 1e-4); };
  // The corners of a merged body by the part of the CAD they belong to: the smallest part whose box holds the piece, or each triangle when
  // the piece is several parts in one. `parts` are sorted by size.
  function split(s, parts) {
    const out = new Map(), at = (box) => parts.find((p) => p.box.containsBox(box)), box = new THREE.Box3(), v = new THREE.Vector3();
    const put = (p, corners) => { if (!out.has(p)) out.set(p, []); corners.forEach((c) => out.get(p).push(c)); };
    s.pieces.forEach((piece) => {
      const p = at(piece.box);
      if (!parts.length || (p && room(piece.box) > 0.5 * room(p.box))) return put(p, piece.corners);
      for (let i = 0; i < piece.corners.length; i += 3) {
        const three = piece.corners.slice(i, i + 3);
        box.makeEmpty();
        three.forEach((c) => box.expandByPoint(v.fromArray(s.rest, 3 * s.idx[c])));
        put(at(box), three);
      }
    });
    return out;
  }

  // What the view shows now, as one mesh for each look, with the corners of its parts.
  async function copy(st) {
    const sets = new Map(), points = [], v = new THREE.Vector3(), on = st.state.active;
    const add = (look, s, corners, matrix) => {
      const key = look.join(), turn = new THREE.Matrix3().getNormalMatrix(matrix), box = new THREE.Box3();
      if (!sets.has(key)) sets.set(key, { look: look, pos: [], normal: [] });
      const set = sets.get(key);
      corners.forEach((c) => {
        v.fromArray(s.pos, 3 * s.idx[c]).applyMatrix4(matrix);
        box.expandByPoint(v);
        set.pos.push(v.x, v.y, v.z);
        v.fromArray(s.normal, 3 * c).applyMatrix3(turn).normalize();
        set.normal.push(v.x, v.y, v.z);
      });
      [box.min, box.max].forEach((x) => [box.min, box.max].forEach((y) => [box.min, box.max].forEach((z) => points.push(new THREE.Vector3(x.x, y.y, z.z)))));
    };
    const whole = (mesh, look) => { const s = shell(mesh.geometry); s.pieces.forEach((p) => add(look, s, p.corners, mesh.matrixWorld)); };
    for (const mod of Object.values(st.modules)) {
      if (on && on !== mod.owner) continue;
      const cad = (A().moduleOf(mod.id) || {}).cad, trace = cad && cad.trace ? await A().readJson(cad.trace).catch(() => ({})) : {};
      const parts = (trace.parts || []).filter((p) => p.box_m).map((p) => ({ name: p.name, material: p.material, box: new THREE.Box3().setFromArray(p.box_m.flat()).expandByScalar(1e-3) }))
        .sort((x, y) => room(x.box) - room(y.box));
      Object.keys(mod.bodies).forEach((name) => {
        const b = mod.bodies[name], own = parts.find((p) => p.name === (b.part || name));
        if (!b.group.visible || b.standin || b.ghost) return;
        const s = shell(b.mesh.geometry), colour = st.options.palette ? b.tone : 0xd9dbde;
        split(s, own ? [] : parts).forEach((corners, p) => {
          const q = own || p || {}, size = reach(q.box || b.mesh.geometry.boundingBox);
          add(lookOf(q.material, q.name || name, size, colour), s, corners, b.mesh.matrixWorld);
        });
      });
    }
    Object.values(st.items).forEach((it) => {
      if (it.mesh.visible && !it.ghost) whole(it.mesh, lookOf(it.type.material, it.type.title || it.type.name, 1, it.material.color.getHex()));
    });
    if (st.routes.visible) st.routes.children.forEach((r) => { if (!r.userData.end && r.material.opacity === 1) whole(r, ["plastic", r.material.color.getHex(), 0.5]); });
    if (st.floor.visible) st.floor.children.forEach((f) => { if (f.userData.solid) whole(f, ["plastic", f.material.color.getHex(), 0.8]); });
    const meshes = Array.from(sets.values()).map((set) => {
      const [kind, colour, roughness] = set.look, g = new THREE.BufferGeometry(), clear = kind === "glass";
      g.setAttribute("position", new THREE.Float32BufferAttribute(set.pos, 3));
      g.setAttribute("normal", new THREE.Float32BufferAttribute(set.normal, 3));
      const m = new THREE.MeshPhysicalMaterial({ color: new THREE.Color(colour).convertSRGBToLinear(), roughness: roughness, metalness: kind === "metal" ? 1 : 0, side: THREE.DoubleSide,
        envMapIntensity: kind === "plastic" ? 0.5 : 1 });
      if (clear) Object.assign(m, { transmission: 1, thickness: 0.002, ior: 1.5 });
      const mesh = new THREE.Mesh(g, m);
      mesh.castShadow = !clear;
      mesh.receiveShadow = true;
      return mesh;
    });
    return { points: points, box: new THREE.Box3().setFromPoints(points), meshes: meshes };
  }

  // A room with bright panels, for what the metal and the glass reflect.
  function studio(renderer) {
    const scene = new THREE.Scene(), glow = (v, side) => new THREE.MeshBasicMaterial({ color: new THREE.Color(v, v, v), side: side || THREE.DoubleSide });
    const panel = (w, hh, v, x, y, z) => {
      const m = new THREE.Mesh(new THREE.PlaneGeometry(w, hh), glow(v));
      m.position.set(x, y, z);
      m.up.set(0, 0, 1);
      m.lookAt(0, 0, 0);
      scene.add(m);
    };
    scene.add(new THREE.Mesh(new THREE.BoxGeometry(12, 12, 8), glow(0.2, THREE.BackSide)));
    panel(4, 4, 4, 0, 0, 3.8);
    panel(10, 10, 0.5, 0, 0, -3.8);
    [[-2.1, 2, 2], [-0.7, 1.2, 1.6], [0.6, 1.8, 2], [1.8, 1, 1.6], [3.1, 1.4, 1.6]].forEach(([a, w, v]) => panel(w, 7, v, 5 * Math.cos(a), 5 * Math.sin(a), 0));
    const maker = new THREE.PMREMGenerator(renderer), map = maker.fromScene(scene, 0.02).texture;
    maker.dispose();
    return map;
  }

  function ground(box, R) {
    const c = document.createElement("canvas"), g = c.getContext("2d"), fade = g.createRadialGradient(256, 256, 0, 256, 256, 256);
    c.width = c.height = 512;
    fade.addColorStop(0, "#fff");
    fade.addColorStop(0.35, "#fff");
    fade.addColorStop(1, "#000");
    g.fillStyle = fade;
    g.fillRect(0, 0, 512, 512);
    const mesh = new THREE.Mesh(new THREE.CircleGeometry(R * 5, 64), new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.9, envMapIntensity: 0.3, alphaMap: new THREE.CanvasTexture(c), transparent: true }));
    mesh.position.set((box.min.x + box.max.x) / 2, (box.min.y + box.max.y) / 2, box.min.z - R * 0.001);
    mesh.receiveShadow = true;
    return mesh;
  }

  // The main light comes from a few places close together and the rest from all around, so that the shadows are soft.
  function lights(scene, middle, R) {
    const put = (az, el, power, px) => {
      const l = new THREE.DirectionalLight(0xffffff, power), s = l.shadow;
      l.position.set(Math.cos(el) * Math.cos(az), Math.cos(el) * Math.sin(az), Math.sin(el)).multiplyScalar(R * 3).add(middle);
      l.target.position.copy(middle);
      l.castShadow = true;
      s.mapSize.set(px, px);
      Object.assign(s.camera, { left: -R * 1.3, right: R * 1.3, top: R * 1.3, bottom: -R * 1.3, near: R * 1.5, far: R * 4.5 });
      s.bias = -0.003;
      scene.add(l, l.target);
    };
    [[0, 0.025], [0.025, -0.015], [-0.025, -0.015]].forEach(([a, e]) => put(-2.1 + a, 0.95 + e, 0.35, 2048));
    for (let i = 0; i < 5; i++) put(i * Math.PI * 0.4, i % 2 ? 0.5 : 1.1, 0.1, 1024);
  }

  async function open(st) {
    if (!st.renderer) return A().notify("The 3D view is not ready yet.", "bad");
    const h = A().h, dialog = document.getElementById("dialog"), note = h("span", { class: "sub grow", role: "status", text: "Preparing the materials and the light." });
    const picture = h("button", { text: "Save picture", disabled: true, onclick: () => shoot() }), film = h("button", { class: "primary", text: "Save 10 s video", disabled: true, onclick: () => turn() });
    const view = h("div", { class: "studio" }), idle = "Drag to turn it, scroll to zoom.";
    const m = A().moduleOf(A().S.module), what = m ? "_" + m.id : "";
    let renderer = null, controls = null, rec = null, queued = 0, over = false;
    dialog.textContent = "";
    dialog.className = "render";
    dialog.appendChild(h("div", { class: "stack" }, h("h2", { text: "Render" }), view, h("div", { class: "row" }, note, h("button", { text: "Close", onclick: () => dialog.close() }), picture, film)));
    dialog.addEventListener("close", () => {
      over = true;
      cancelAnimationFrame(queued);
      if (rec) rec.stop();
      if (controls) controls.dispose();
      if (renderer) { renderer.dispose(); renderer.forceContextLoss(); }
      dialog.textContent = "";
    }, { once: true });
    dialog.showModal();
    await new Promise((done) => setTimeout(done, 50));
    const got = await copy(st);
    if (over) return;
    if (!got.meshes.length) { note.textContent = "There is nothing to render in this view yet."; return; }
    renderer = new THREE.WebGLRenderer({ antialias: true });
    Object.assign(renderer, { outputEncoding: THREE.sRGBEncoding, toneMapping: THREE.ACESFilmicToneMapping, toneMappingExposure: 0.75 });
    Object.assign(renderer.shadowMap, { enabled: true, type: THREE.PCFSoftShadowMap, autoUpdate: false, needsUpdate: true });
    renderer.setClearColor(0xf3f5f7);
    view.appendChild(renderer.domElement);
    const scene = new THREE.Scene(), middle = got.box.getCenter(new THREE.Vector3()), R = got.box.getSize(new THREE.Vector3()).length() / 2;
    const wide = Math.max(1, st.camera.aspect / (16 / 9)), camera = new THREE.PerspectiveCamera(Math.atan(Math.tan(st.camera.fov * Math.PI / 360) * wide) * 360 / Math.PI, 16 / 9, R / 100, R * 60);
    scene.environment = studio(renderer);
    scene.add(ground(got.box, R));
    scene.add.apply(scene, got.meshes);
    lights(scene, middle, R);
    camera.up.set(0, 0, 1);
    const views = (from, n) => Array.from({ length: n }, (_, i) => from.clone().applyAxisAngle(camera.up, 2 * Math.PI * i / n));
    const start = st.camera.position.clone().sub(st.controls.target).normalize(), first = fit([start]);
    camera.position.copy(st.held ? st.camera.position : first.at.clone().addScaledVector(start, first.far));
    controls = new THREE.OrbitControls(camera, renderer.domElement);
    controls.enableDamping = false;
    controls.target.copy(st.held ? st.controls.target : first.at);
    const draw = () => renderer.render(scene, camera), size = (s) => renderer.setSize(s[0], s[1], false);
    const busy = (on) => { picture.disabled = film.disabled = on; controls.enabled = !on; if (!on) note.textContent = idle; };
    size(SHOWN);
    controls.update();
    draw();
    controls.addEventListener("change", () => { if (!queued) queued = requestAnimationFrame(() => { queued = 0; draw(); }); });
    busy(false);

    function shoot() {
      const c = h("canvas", { width: WIDE[0], height: WIDE[1] });
      size(WIDE);
      draw();
      U.film.frame(c.getContext("2d"), WIDE[0], WIDE[1], renderer.domElement, "", "");
      size(SHOWN);
      draw();
      c.toBlob((blob) => U.film.save(blob, what + "_render", "png"), "image/png");
    }

    // Where to look, on the axis of the turn, and from how far, to have the whole thing in the picture from each of these directions.
    function fit(from) {
      const tan = Math.tan(camera.fov * Math.PI / 360), p = new THREE.Vector3(), side = new THREE.Vector3(), up = new THREE.Vector3();
      return [0, 1, 2, 3, 4, 5, 6, 7, 8].map((k) => {
        const at = new THREE.Vector3(middle.x, middle.y, got.box.min.z + (got.box.max.z - got.box.min.z) * k / 8);
        let far = 0;
        from.forEach((v) => {
          side.crossVectors(camera.up, v).normalize();
          up.crossVectors(v, side);
          got.points.forEach((q) => { p.subVectors(q, at); far = Math.max(far, Math.max(Math.abs(p.dot(side)) / camera.aspect, Math.abs(p.dot(up))) / tan + p.dot(v)); });
        });
        return { at: at, far: far * 1.08 };
      }).sort((a, b) => a.far - b.far)[0];
    }

    function turn() {
      const mime = U.film.mime();
      if (!mime) return A().notify("This browser can't record video. Use a recent version of Chrome or Edge.", "bad");
      const c = h("canvas", { width: FILM[0], height: FILM[1] }), g = c.getContext("2d"), parts = [], keep = [camera.position.clone(), controls.target.clone()];
      const from = keep[0].clone().sub(keep[1]).normalize(), round = views(from, TURN * FPS), whole = fit(views(from, 36));
      const show = (n) => {
        camera.position.copy(whole.at).addScaledVector(round[n], whole.far);
        camera.lookAt(whole.at);
        draw();
        U.film.frame(g, FILM[0], FILM[1], renderer.domElement, "", "");
      };
      busy(true);
      size(FILM);
      show(0);
      rec = new MediaRecorder(c.captureStream(FPS), { mimeType: mime, videoBitsPerSecond: 12e6 });
      rec.ondataavailable = (e) => { if (e.data && e.data.size) parts.push(e.data); };
      rec.onstop = () => {
        rec = null;
        if (over) return;
        if (parts.length) U.film.save(new Blob(parts, { type: mime.split(";")[0] }), what + "_turn", mime.indexOf("mp4") >= 0 ? "mp4" : "webm");
        else A().notify("No video was recorded.", "bad");
        camera.position.copy(keep[0]);
        controls.target.copy(keep[1]);
        size(SHOWN);
        controls.update();
        draw();
        busy(false);
      };
      rec.start(1000);
      let since = 0, last = 0;
      const tick = (now) => {
        queued = 0;
        if (over) return;
        since = since || now;
        const n = Math.floor((now - since) / 1000 * FPS + 0.25);
        if (n >= TURN * FPS) return rec.stop();
        if (n !== last) show(last = n);
        note.textContent = "Recording " + Math.ceil((n + 1) / FPS) + " of " + TURN + " s. Keep this tab active.";
        queued = requestAnimationFrame(tick);
      };
      queued = requestAnimationFrame(tick);
    }
  }

  U.render = { open: open };
})();
