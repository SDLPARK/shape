/* SDLForge UI: the 3D stage of the CAD, simulation and system views (three.js r147).
 * A module's geometry is review data (the shape of window.CADTWIN_REVIEW): one mesh per body in the package
 * coordinates of the zero pose (+Z up, metres). One 4x4 pose puts a module into the space. */
(function () {
  "use strict";
  const THREE = window.THREE;
  const BODY = 0xc6ccd5, BLUE = 0x2563eb, SAMPLE = 0x0891b2, FLOOR = 0xeef0f4, BLOCKED = 0xd5d9e0, EDGE = 0x8b9099, JOINT = 0xea580c;
  const TONES = [0xc6ccd5, 0x8fb3e8, 0xe8c27a, 0x9fd3a8, 0xd4a5d9, 0xe8a79a, 0x8fd1d1, 0xcfcf80]; // one per rigid body (options.palette)
  const AXES = [["X", [1, 0, 0], "#E0202A"], ["Y", [0, 1, 0], "#16a34a"], ["Z", [0, 0, 1], "#2563eb"]];
  const VIEW_DIR = [1.1, -1.4, 0.9];
  const svg = (tag, attrs) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.keys(attrs || {}).forEach((k) => node.setAttribute(k, attrs[k]));
    return node;
  };
  const still = window.matchMedia("(prefers-reduced-motion: reduce)");

  function decode(text, kind) {
    const bin = atob(text), bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return kind === "f32" ? new Float32Array(bytes.buffer) : kind === "u16" ? new Uint16Array(bytes.buffer)
      : new Uint32Array(bytes.buffer);
  }
  function geometry(data) {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(decode(data.p, "f32"), 3));
    g.setIndex(new THREE.BufferAttribute(decode(data.i, data.it), 1));
    g.computeBoundingBox();
    return g;
  }
  function jointMatrix(joint, q) {
    const m = new THREE.Matrix4();
    if (!q) return m;
    const a = joint.axis;
    if (joint.type === "prismatic") return m.makeTranslation(a[0] * q, a[1] * q, a[2] * q);
    if (joint.type === "revolute" || joint.type === "continuous") {
      const o = joint.origin, axis = new THREE.Vector3(a[0], a[1], a[2]).normalize();
      m.makeTranslation(o[0], o[1], o[2]).multiply(new THREE.Matrix4().makeRotationAxis(axis, q));
      return m.multiply(new THREE.Matrix4().makeTranslation(-o[0], -o[1], -o[2]));
    }
    return m;
  }
  function fromRows(m) {
    return new THREE.Matrix4().set(m[0][0], m[0][1], m[0][2], m[0][3], m[1][0], m[1][1], m[1][2], m[1][3],
      m[2][0], m[2][1], m[2][2], m[2][3], m[3][0], m[3][1], m[3][2], m[3][3]);
  }
  async function loadReview(url) {
    const response = await fetch(url);
    if (!response.ok) throw new Error(url + ": " + response.status);
    const text = await response.text();
    return JSON.parse(text.slice(text.indexOf("{")).replace(/;\s*$/, ""));
  }
  function ease(x) { x = Math.min(Math.max(x, 0), 1); return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; }
  // The connected pieces of a mesh (corners that lie on one spot are one corner): the index is put in their order, so that each
  // piece is one run of it, with its box. A body of a package is one mesh of many parts; a housing is one piece of it.
  function pieces(g) {
    const pos = g.attributes.position.array, idx = g.index.array, weld = new Uint32Array(pos.length / 3), ids = new Map();
    for (let i = 0; i < weld.length; i++) {
      const k = Math.round(pos[3 * i] * 1e5) + "," + Math.round(pos[3 * i + 1] * 1e5) + "," + Math.round(pos[3 * i + 2] * 1e5);
      let w = ids.get(k);
      if (w === undefined) ids.set(k, w = ids.size);
      weld[i] = w;
    }
    const up = new Uint32Array(ids.size);
    for (let i = 0; i < up.length; i++) up[i] = i;
    const root = (a) => { while (up[a] !== a) a = up[a] = up[up[a]]; return a; };
    for (let t = 0; t < idx.length; t += 3) {
      const a = root(weld[idx[t]]);
      up[root(weld[idx[t + 1]])] = a;
      up[root(weld[idx[t + 2]])] = a;
    }
    const by = new Map(), out = [], p = new THREE.Vector3();
    for (let t = 0; t < idx.length; t += 3) {
      const r = root(weld[idx[t]]);
      if (!by.has(r)) by.set(r, []);
      by.get(r).push(idx[t], idx[t + 1], idx[t + 2]);
    }
    let at = 0;
    by.forEach((corners) => {
      const box = new THREE.Box3();
      corners.forEach((v) => box.expandByPoint(p.fromArray(pos, 3 * v)));
      idx.set(corners, at);
      out.push({ start: at, count: corners.length, box: box });
      at += corners.length;
    });
    g.index.needsUpdate = true;
    return out;
  }
  // Whether a ray from o along d meets a triangle of one piece within `far` (all in the frame of the mesh).
  function meets(g, piece, o, d, far) {
    const pos = g.attributes.position.array, idx = g.index.array;
    for (let t = piece.start, end = piece.start + piece.count; t < end; t += 3) {
      const i = 3 * idx[t], j = 3 * idx[t + 1], k = 3 * idx[t + 2], ax = pos[i], ay = pos[i + 1], az = pos[i + 2];
      const ux = pos[j] - ax, uy = pos[j + 1] - ay, uz = pos[j + 2] - az, vx = pos[k] - ax, vy = pos[k + 1] - ay, vz = pos[k + 2] - az;
      const px = d.y * vz - d.z * vy, py = d.z * vx - d.x * vz, pz = d.x * vy - d.y * vx, det = ux * px + uy * py + uz * pz;
      if (det > -1e-12 && det < 1e-12) continue;
      const tx = o.x - ax, ty = o.y - ay, tz = o.z - az, a = (tx * px + ty * py + tz * pz) / det;
      if (a < 0 || a > 1) continue;
      const qx = ty * uz - tz * uy, qy = tz * ux - tx * uz, qz = tx * uy - ty * ux, b = (d.x * qx + d.y * qy + d.z * qz) / det;
      if (b < 0 || a + b > 1) continue;
      const s = (vx * qx + vy * qy + vz * qz) / det;
      if (s > 1e-6 && s < far) return true;
    }
    return false;
  }

  class Stage3D {
    // options: onPick(hit | null), onHover(same), samples (colour detachable bodies), palette (a tone per body),
    // dir (view direction), background, axes: false (no X/Y/Z mark in the corner)
    constructor(host, options) {
      this.host = host;
      this.options = options || {};
      this.modules = {};
      this.items = {};
      this.state = { focus: null, active: null, tint: null, warn: null, hover: null, show: null, hide: null, bad: null, items: null };
      this.markers = [];
      this.tags = [];
      this.dirty = true;
      this.onFrame = null;
      host.classList.add("stage3d");
      try {
        this.renderer = new THREE.WebGLRenderer({ antialias: true });
      } catch (e) {
        host.textContent = "3D view unavailable (no WebGL).";
        return;
      }
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 3));
      this.renderer.setClearColor(this.options.background != null ? this.options.background : 0xf5f6f8);
      host.appendChild(this.renderer.domElement);
      this.overlay = document.createElement("div");
      this.overlay.className = "overlay";
      host.appendChild(this.overlay);
      this.scene = new THREE.Scene();
      this.camera = new THREE.PerspectiveCamera(36, 1, 0.001, 1000);
      this.camera.up.set(0, 0, 1);
      this.scene.add(new THREE.HemisphereLight(0xffffff, 0x8a94a3, 0.8));
      const sun = new THREE.DirectionalLight(0xffffff, 0.6);
      sun.position.set(0.4, 0.6, 1);
      this.camera.add(sun);
      this.scene.add(this.camera);
      this.floor = new THREE.Group();
      this.reach = new THREE.Group();
      this.routes = new THREE.Group();
      this.axisMark = new THREE.Group();
      this.axisMark.matrixAutoUpdate = false;
      this.scene.add(this.floor, this.reach, this.routes, this.axisMark);
      if (this.options.axes !== false) { // the axes of the space, which are those of the assets: they turn with the camera
        this.axes = svg("svg", { class: "axes3d", viewBox: "-40 -40 80 80", role: "img", "aria-label": "Axes X, Y, Z" });
        this.axes.appendChild(svg("title")).textContent = "Axes of the space (the same as in the assets)";
        this.axisNodes = AXES.map(([name, , colour]) => {
          const g = svg("g"), line = g.appendChild(svg("line", { x1: 0, y1: 0, stroke: colour, "stroke-width": 2.2, "stroke-linecap": "round" }));
          const text = g.appendChild(svg("text", { fill: colour, "text-anchor": "middle", "dominant-baseline": "central" }));
          text.textContent = name;
          return { g: g, line: line, text: text };
        });
        host.appendChild(this.axes);
      }
      this.controls = new THREE.OrbitControls(this.camera, this.renderer.domElement);
      this.controls.enableDamping = false;
      this.controls.addEventListener("change", () => { this.flight = null; this.dirty = true; });
      this.controls.addEventListener("start", () => { this.held = true; }); // the person took the view: a new size no longer frames it anew
      this.raycaster = new THREE.Raycaster();
      this._listen();
      this._resize();
      this.observer = new ResizeObserver(() => this._resize());
      this.observer.observe(host);
      const loop = (now) => {
        if (!this.renderer) return;
        if (this.onFrame && this.onFrame(now)) this.dirty = true;
        if (this.flight) this._fly(now);
        if (this.dirty) this._render();
        this.raf = requestAnimationFrame(loop);
      };
      this.raf = requestAnimationFrame(loop);
    }

    dispose() {
      if (!this.renderer) return;
      cancelAnimationFrame(this.raf);
      clearTimeout(this.lookLater);
      this.observer.disconnect();
      this.clear();
      this.controls.dispose();
      this.renderer.dispose();
      this.renderer.forceContextLoss();
      this.renderer = null;
      this.host.textContent = "";
    }

    clear() {
      Object.values(this.modules).forEach((mod) => {
        this.showBoxes(mod.id, []);
        this.scene.remove(mod.marks);
        Object.values(mod.bodies).forEach((b) => {
          this.scene.remove(b.group);
          b.mesh.geometry.dispose();
          b.material.dispose();
          if (b.clear) b.clear.dispose();
          if (b.hull) { b.hull.geometry.dispose(); b.hull.material.dispose(); }
        });
      });
      Object.values(this.items).forEach((it) => { this.scene.remove(it.mesh); it.mesh.geometry.dispose(); it.material.dispose(); });
      this.modules = {};
      this.items = {};
      this.openKey = "";
      this.markers = [];
      this.tags = [];
      this.setRoutes([]);
      this.showAxis(null);
      this.showTransfers([]);
      while (this.floor.children.length) this.floor.remove(this.floor.children[0]);
      while (this.reach.children.length) this.reach.remove(this.reach.children[0]);
      if (this.overlay) this.overlay.textContent = "";
      this.dirty = true;
    }

    // ---- content ----
    setSpace(space) {
      while (this.floor.children.length) this.floor.remove(this.floor.children[0]);
      if (!space || !space.outline_m) return;
      const plate = (outline, colour, z) => {
        const shape = new THREE.Shape(outline.map((p) => new THREE.Vector2(p[0], p[1])));
        const mesh = new THREE.Mesh(new THREE.ShapeGeometry(shape), new THREE.MeshBasicMaterial({ color: colour }));
        mesh.position.z = z;
        this.floor.add(mesh);
        const ring = outline.concat([outline[0]]).map((p) => new THREE.Vector3(p[0], p[1], z + 0.0005));
        this.floor.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(ring), new THREE.LineBasicMaterial({ color: EDGE })));
      };
      plate(space.outline_m, FLOOR, -0.002);
      (space.blocked || []).forEach((b) => plate(b.outline_m, BLOCKED, -0.001));
      this.dirty = true;
    }

    // where: {pose: 4x4 rows}, or {place: {x, y, yaw_deg}, size: [w, d, h]} placed by the rule of flow/system.py, or nothing;
    // where.owner: the module this one belongs to (the arm of a robot module), which then has no label of its own
    addModule(id, data, where, label) {
      const mod = { id: id, owner: (where && where.owner) || id, data: data, label: label || id, pose: new THREE.Matrix4(), bodies: {}, values: {},
        local: new THREE.Box3(), box: new THREE.Box3(), marks: new THREE.Group() };
      data.joints.forEach((j) => { mod.values[j.name] = 0; });
      data.bodies.forEach((b, n) => {
        const g = b.visual ? geometry(b.visual) : b.geometry;
        if (!g) return;
        const material = new THREE.MeshStandardMaterial({ color: BODY, flatShading: true, roughness: 0.85,
          metalness: 0.05, side: THREE.DoubleSide });
        const mesh = new THREE.Mesh(g, material);
        const group = new THREE.Group();
        group.matrixAutoUpdate = false;
        group.add(mesh);
        mesh.userData = { module: id, body: b.name };
        this.scene.add(group);
        // standin: a box that stands for a part while a motion is tried (shown only while state.show is one of its `only`)
        const body = mod.bodies[b.name] = { group: group, mesh: mesh, material: material, sample: !!b.detachable, ghost: !!b.ghost,
          tone: TONES[n % TONES.length], standin: !!b.standin, only: b.only || null };
        if (b.collision) { // the collision shape of the body, as lines over it
          body.hull = new THREE.LineSegments(new THREE.WireframeGeometry(geometry(b.collision)), new THREE.LineBasicMaterial({ color: JOINT }));
          body.hull.visible = false;
          group.add(body.hull);
        }
        if (!b.standin) mod.local.union(g.boundingBox);
      });
      if (where && where.pose) mod.pose = fromRows(where.pose);
      else if (where && where.place && !mod.local.isEmpty()) {
        const c = mod.local.getCenter(new THREE.Vector3()), p = where.place, s = where.size, a = (p.yaw_deg || 0) * Math.PI / 180;
        const dx = c.x - p.x, dy = c.y - p.y, cos = Math.cos(a), sin = Math.sin(a);
        // a CAD drawn in the coordinates of the space (its middle lies inside the declared footprint) keeps them;
        // any other stands with the middle of its box on the place and its lowest point on the floor
        if (!(s && Math.abs(cos * dx + sin * dy) <= s[0] / 2 && Math.abs(cos * dy - sin * dx) <= s[1] / 2))
          mod.pose.makeTranslation(p.x, p.y, 0).multiply(new THREE.Matrix4().makeRotationZ(a))
            .multiply(new THREE.Matrix4().makeTranslation(-c.x, -c.y, -mod.local.min.z));
      }
      mod.box.copy(mod.local).applyMatrix4(mod.pose);
      mod.marks.matrixAutoUpdate = false;
      mod.marks.matrix.copy(mod.pose);
      this.scene.add(mod.marks);
      this.modules[id] = mod;
      this._paint();
      return mod;
    }
    // A module without CAD yet: its envelope from the concept, as a box.
    addPlaceholder(id, size, place, label) {
      const g = new THREE.BoxGeometry(size[0], size[1], size[2]);
      g.translate(0, 0, size[2] / 2);
      g.computeBoundingBox();
      return this.addModule(id, { joints: [], bodies: [{ name: "envelope", geometry: g, ghost: true }] }, { place: place }, label);
    }
    // A thing the system handles, at a 4x4 pose of the space; its origin is the middle of its bottom face.
    // type: {shape: "cylinder" | "box", size_mm} or {visual} (review data of one body); opts: {module, ghost, warn}
    addItem(id, type, pose, opts) {
      const s = (type.size_mm || []).map((v) => v / 1000);
      let g = type.visual ? geometry(type.visual) : null;
      if (!g && type.shape === "cylinder") { g = new THREE.CylinderGeometry(s[0] / 2, s[0] / 2, s[1], 24); g.rotateX(Math.PI / 2); g.translate(0, 0, s[1] / 2); }
      if (!g) { g = new THREE.BoxGeometry(s[0] || 0.02, s[1] || 0.02, s[2] || 0.02); g.translate(0, 0, (s[2] || 0.02) / 2); }
      const material = new THREE.MeshStandardMaterial({ color: SAMPLE, roughness: 0.7, metalness: 0.05 });
      const mesh = new THREE.Mesh(g, material);
      mesh.matrixAutoUpdate = false;
      mesh.matrix.copy(fromRows(pose));
      this.scene.add(mesh);
      g.computeBoundingBox();
      this.items[id] = Object.assign({ mesh: mesh, material: material, rest: mesh.matrix.clone(), middle: g.boundingBox.getCenter(new THREE.Vector3()) }, opts);
      this._paint();
    }
    setItem(id, matrix) { // where an item is now; nothing puts it back where it stood at the start
      const it = this.items[id];
      if (!it) return;
      it.mesh.matrix.copy(matrix || it.rest);
      it.mesh.matrixWorldNeedsUpdate = true;
      this.dirty = true;
    }
    bodyMatrix(id, name) { // where a body of a module stands in the space with the joint values of now
      const mod = this.modules[id];
      return mod ? new THREE.Matrix4().multiplyMatrices(mod.pose, this.poses(mod)[name] || new THREE.Matrix4()) : null;
    }
    // The reach of a robot: a dashed ring of that radius around its base (pose: 4x4 rows), at the height of the base.
    addReach(pose, radius) {
      const pts = [];
      for (let i = 0; i <= 96; i++) pts.push(new THREE.Vector3(radius * Math.cos(i * Math.PI / 48), radius * Math.sin(i * Math.PI / 48), 0));
      const ring = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineDashedMaterial({ color: 0x0891b2, dashSize: 0.03, gapSize: 0.02 }));
      ring.computeLineDistances();
      ring.applyMatrix4(fromRows(pose));
      this.reach.add(ring);
      this.dirty = true;
    }
    // Wires, hoses and pipes: [{id, points: [[x, y, z], ...] in the space, diameter_mm, color, moving}], each a tube along its points.
    setRoutes(list) {
      while (this.routes.children.length) {
        const child = this.routes.children[0];
        this.routes.remove(child);
        child.geometry.dispose();
        child.material.dispose();
      }
      (list || []).forEach((r) => {
        const pose = r.module && this.modules[r.module] ? this.modules[r.module].pose : null; // points of a module are in its frame
        const pts = (r.points || []).map((p) => (pose ? new THREE.Vector3(p[0], p[1], p[2]).applyMatrix4(pose) : new THREE.Vector3(p[0], p[1], p[2])));
        if (pts.length < 2) return;
        const path = new THREE.CurvePath();
        for (let i = 1; i < pts.length; i++) path.add(new THREE.LineCurve3(pts[i - 1], pts[i]));
        const radius = Math.max((r.diameter_mm || 4) / 2000, 0.0022);
        const material = new THREE.MeshStandardMaterial({ color: r.color, roughness: 0.6, metalness: 0 });
        const mesh = new THREE.Mesh(new THREE.TubeGeometry(path, Math.max(pts.length * 12, 24), radius, 8, false), material);
        mesh.userData = { route: r.id, color: r.color };
        this.routes.add(mesh);
        [pts[0], pts[pts.length - 1]].forEach((p) => { // its two ends: the ports
          const end = new THREE.Mesh(new THREE.SphereGeometry(Math.min(radius * 1.7, radius + 0.004), 12, 8), material.clone());
          end.position.copy(p);
          end.userData = { route: r.id, color: r.color, end: true };
          this.routes.add(end);
        });
      });
      this.routeOn = null;
      this.dirty = true;
    }
    selectRoute(id) { // the picked one stays, the others fade
      this.routeOn = id || null;
      this.routes.children.forEach((c) => {
        const on = !id || c.userData.route === id;
        c.material.transparent = !on;
        c.material.opacity = on ? 1 : 0.18;
        c.material.emissive.setHex(id && on ? 0x202020 : 0x000000);
        c.scale.setScalar(c.userData.end && id && on ? 1.6 : 1);
      });
      this.dirty = true;
    }
    showRoutes(on) { this.routes.visible = !!on; this.dirty = true; }
    // The axis of a joint, to tell from the X/Y/Z of the space: an orange dashed line through `origin` along `axis`
    // (both in the module's frame) with an arrow at its positive end; null clears it.
    showAxis(mark) {
      while (this.axisMark.children.length) {
        const child = this.axisMark.children[0];
        this.axisMark.remove(child);
        child.geometry.dispose();
        child.material.dispose();
      }
      const mod = mark && this.modules[mark.module];
      if (mod) {
        const o = new THREE.Vector3().fromArray(mark.origin), a = new THREE.Vector3().fromArray(mark.axis).normalize();
        const half = mark.length || 0.5 * Math.max(mod.local.getSize(new THREE.Vector3()).length(), 0.05);
        const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints([o.clone().addScaledVector(a, -half), o.clone().addScaledVector(a, half)]),
          new THREE.LineDashedMaterial({ color: JOINT, dashSize: half / 14, gapSize: half / 22, depthTest: false }));
        line.computeLineDistances();
        const tip = new THREE.Mesh(new THREE.ConeGeometry(half / 22, half / 7, 16), new THREE.MeshBasicMaterial({ color: JOINT, depthTest: false }));
        tip.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), a);
        tip.position.copy(o).addScaledVector(a, half);
        line.renderOrder = tip.renderOrder = 5;
        this.axisMark.add(line, tip);
        this.axisMark.matrix.copy(mod.pose);
      }
      this.dirty = true;
    }
    showCollision(on) {
      Object.values(this.modules).forEach((mod) => Object.values(mod.bodies).forEach((b) => { if (b.hull) b.hull.visible = !!on; }));
      this.dirty = true;
    }
    // Boxes in a module's frame ([[min], [max]] in metres), drawn over its CAD; an empty list clears them.
    showBoxes(id, boxes) {
      const mod = this.modules[id];
      if (!mod) return;
      while (mod.marks.children.length) {
        const child = mod.marks.children[0];
        mod.marks.remove(child);
        child.geometry.dispose();
        child.material.dispose();
      }
      (boxes || []).forEach((b) => {
        const size = [b[1][0] - b[0][0], b[1][1] - b[0][1], b[1][2] - b[0][2]].map((v) => Math.max(v, 1e-4) + 0.0016);
        const g = new THREE.BoxGeometry(size[0], size[1], size[2]);
        g.translate((b[0][0] + b[1][0]) / 2, (b[0][1] + b[1][1]) / 2, (b[0][2] + b[1][2]) / 2);
        mod.marks.add(new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: BLUE, transparent: true, opacity: 0.22, depthWrite: false })));
        mod.marks.add(new THREE.LineSegments(new THREE.EdgesGeometry(g), new THREE.LineBasicMaterial({ color: BLUE })));
      });
      mod.boxed = !!(boxes && boxes.length);
      this._paint();
    }

    setValues(id, values) {
      const mod = this.modules[id];
      if (!mod) return;
      Object.keys(values).forEach((k) => { if (k in mod.values) mod.values[k] = values[k]; });
      this.dirty = true;
    }
    resetValues() {
      Object.values(this.modules).forEach((mod) => { Object.keys(mod.values).forEach((k) => { mod.values[k] = 0; }); mod.shifts = null; });
      this.dirty = true;
    }
    // Bodies moved aside without a joint: {body: [dx, dy, dz]} in the module's frame (an orbit the asset has no joint for); what hangs on them goes along.
    setShifts(id, shifts) {
      if (this.modules[id]) this.modules[id].shifts = shifts || null;
      this.dirty = true;
    }
    joint(id, name) { return (this.modules[id] ? this.modules[id].data.joints : []).filter((j) => j.name === name)[0]; }

    // Pose of every body of a module in its own package frame.
    poses(mod) {
      const byChild = {}, body = {}, out = {};
      mod.data.joints.forEach((j) => { byChild[j.child] = j; });
      mod.data.bodies.forEach((b) => { body[b.name] = b; });
      const visit = (name, depth) => {
        if (out[name]) return out[name];
        if (depth > 256) throw new Error("joint loop at " + name);
        const j = byChild[name], b = body[name] || {};
        const k = j && j.mimic, q = !j ? 0 : k ? (mod.values[k.joint] || 0) * (k.multiplier == null ? 1 : k.multiplier) + (k.offset || 0) : mod.values[j.name] || 0;
        out[name] = j ? new THREE.Matrix4().multiplyMatrices(visit(j.parent, depth + 1), jointMatrix(j, q))
          : b.support && body[b.support] ? visit(b.support, depth + 1).clone() : new THREE.Matrix4();
        const s = mod.shifts && mod.shifts[name];
        if (s) out[name] = new THREE.Matrix4().makeTranslation(s[0], s[1], s[2]).multiply(out[name]);
        return out[name];
      };
      mod.data.bodies.forEach((b) => visit(b.name, 0));
      return out;
    }
    // Hand-overs under way: [{from, to, phase}] between module ids; a dashed arc and a dot on it.
    showTransfers(list) {
      if (!this.transfers) { this.transfers = new THREE.Group(); this.scene.add(this.transfers); }
      const top = (id) => { const m = this.modules[id]; return m ? new THREE.Vector3((m.box.min.x + m.box.max.x) / 2, (m.box.min.y + m.box.max.y) / 2, m.box.max.z) : null; };
      const arcs = list.map((c) => ({ a: top(c.from), b: top(c.to), phase: c.phase })).filter((c) => c.a && c.b);
      const key = arcs.map((c) => c.a.toArray().concat(c.b.toArray()).join(",")).join("|");
      if (key !== this.transferKey) {
        while (this.transfers.children.length) {
          const child = this.transfers.children[0];
          this.transfers.remove(child);
          child.geometry.dispose();
          child.material.dispose();
        }
        arcs.forEach((c) => {
          const d = c.a.distanceTo(c.b), mid = c.a.clone().add(c.b).multiplyScalar(0.5);
          mid.z = Math.max(c.a.z, c.b.z) + 0.25 * d + 0.05;
          const curve = new THREE.QuadraticBezierCurve3(c.a, mid, c.b);
          const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(curve.getPoints(32)),
            new THREE.LineDashedMaterial({ color: SAMPLE, dashSize: 0.02, gapSize: 0.012 }));
          line.computeLineDistances();
          const dot = new THREE.Mesh(new THREE.SphereGeometry(0.014, 16, 12), new THREE.MeshBasicMaterial({ color: SAMPLE }));
          dot.userData.curve = curve;
          this.transfers.add(line);
          this.transfers.add(dot);
        });
        this.transferKey = key;
      }
      arcs.forEach((c, i) => {
        const dot = this.transfers.children[2 * i + 1];
        dot.position.copy(dot.userData.curve.getPoint(c.phase));
      });
      this.dirty = true;
    }

    // ---- seeing into a housing ----
    // An item inside a housing cannot be seen. A piece of a body that is over an item and on at least three of its four sides
    // (one connected piece: a box around a place, not the fingers or a cup that hold the item) is drawn see-through for as long
    // as the item is in there. Called after the joints and the items are set; it looks every 120 ms at most, and once after the last call.
    seeInside() {
      if (!this.renderer) return;
      const now = performance.now();
      if (now - (this.looked || 0) < 120) {
        if (!this.lookLater) this.lookLater = setTimeout(() => { this.lookLater = null; this.seeInside(); }, 130);
        return;
      }
      this.looked = now;
      const open = new Set(), o = new THREE.Vector3(), d = new THREE.Vector3(), inv = new THREE.Matrix4();
      const points = Object.values(this.items).filter((it) => it.mesh.visible).map((it) => it.middle.clone().applyMatrix4(it.mesh.matrix));
      Object.values(this.modules).forEach((mod) => {
        const near = points.filter((p) => mod.box.distanceToPoint(p) < 0.1);
        if (!near.length) return;
        const poses = this.poses(mod);
        Object.keys(mod.bodies).forEach((name) => {
          const b = mod.bodies[name], g = b.mesh.geometry;
          if (b.standin || b.ghost || !g.index || !b.group.visible) return;
          inv.multiplyMatrices(mod.pose, poses[name] || new THREE.Matrix4()).invert();
          near.forEach((p) => {
            if (!g.boundingBox.containsPoint(o.copy(p).applyMatrix4(inv))) return;
            if (!b.pieces) b.pieces = pieces(g);
            const to = (x, y, z, piece) => meets(g, piece, o, d.set(x, y, z).transformDirection(inv), 2);
            b.pieces.forEach((piece, n) => {
              if (open.has(mod.id + "/" + name + "/" + n) || !piece.box.containsPoint(o) || !to(0, 0, 1, piece)) return;
              if ([to(1, 0, 0, piece), to(-1, 0, 0, piece), to(0, 1, 0, piece), to(0, -1, 0, piece)].filter(Boolean).length >= 3) open.add(mod.id + "/" + name + "/" + n);
            });
          });
        });
      });
      const key = Array.from(open).sort().join(" ");
      if (key === (this.openKey || "")) return;
      this.openKey = key;
      Object.values(this.modules).forEach((mod) => Object.keys(mod.bodies).forEach((name) => {
        const b = mod.bodies[name], g = b.mesh.geometry;
        if (!b.pieces) return;
        const clear = b.pieces.map((_, n) => open.has(mod.id + "/" + name + "/" + n));
        g.clearGroups();
        if (!clear.some(Boolean)) { b.mesh.material = b.material; return; }
        if (!b.clear) { b.clear = b.material.clone(); b.clear.transparent = true; b.clear.depthWrite = false; }
        b.pieces.forEach((piece, n) => { // one run of the index for each stretch of pieces drawn alike
          const last = g.groups[g.groups.length - 1], which = clear[n] ? 1 : 0;
          if (last && last.materialIndex === which && last.start + last.count === piece.start) last.count += piece.count;
          else g.addGroup(piece.start, piece.count, which);
        });
        b.mesh.material = [b.material, b.clear];
      }));
      this._paint();
    }

    // ---- emphasis ----
    // focus: [{module, body}] drawn blue, the rest dimmed (no body: the whole module); active: module id, the other modules dimmed;
    // tint: module ids drawn light blue; warn: module ids drawn light red; hover: {module, body};
    // hide: [{module, body}] not drawn at all (and not picked), so that what stands behind them shows;
    // bad: [{module, body}] drawn red and never dimmed, the rest see-through (what a failed check points at); items: item ids drawn red
    // (with a red item, a red body is see-through too: the item may stand inside it)
    emphasise(change) {
      Object.assign(this.state, change);
      this._paint();
    }
    _paint() {
      const s = this.state;
      const keys = (list) => (list && list.length ? new Set(list.map((f) => f.module + "/" + (f.body || "*"))) : null);
      const among = (set, mod, name) => !!set && (set.has(mod.id + "/" + name) || set.has(mod.id + "/*"));
      const focus = keys(s.focus), bad = keys(s.bad), marked = s.items && s.items.length ? s.items : null;
      const has = (ids, id) => [].concat(ids || []).indexOf(id) >= 0;
      const MARK = s.mark === "unknown" ? 0xe8590c : s.mark === "pass" ? 0x2f9e44 : 0xe0202a; // what `bad` and `items` are painted in: red unless the check they belong to did not fail
      const gone = s.hide && s.hide.length ? new Set(s.hide.map((f) => f.module + "/" + f.body)) : null;
      Object.values(this.modules).forEach((mod) => Object.keys(mod.bodies).forEach((name) => {
        const b = mod.bodies[name], m = b.material, key = mod.id + "/" + name;
        const red = among(bad, mod, name), on = among(focus, mod, name) || b.standin;
        const away = s.active && s.active !== mod.owner;
        const dim = !red && (((focus || bad || marked) && !on) || away || mod.boxed || b.ghost || b.standin);
        b.group.visible = !(away && this.options.alone) && !(b.standin && (b.only || []).indexOf(s.show) < 0) && !(gone && gone.has(key));
        m.color.setHex(red ? MARK : on ? BLUE : b.sample && this.options.samples ? SAMPLE : has(s.warn, mod.owner) ? 0xf2a3a7 : has(s.tint, mod.owner) ? 0x9db8f2
          : this.options.palette ? b.tone : BODY);
        m.transparent = !!dim || (red && !!marked);
        m.opacity = red && marked ? 0.45 : !dim ? 1 : away ? 0.12 : b.standin ? 0.45 : b.ghost ? 0.35 : mod.boxed ? 0.3 : 0.22;
        m.depthWrite = !dim && !(red && marked);
        const hover = s.hover && s.hover.module === mod.id && (!s.hover.body || s.hover.body === name);
        m.emissive.setHex(hover ? 0x1c2430 : 0x000000);
        m.needsUpdate = true;
        if (b.clear) { // the pieces of it that an item stands inside
          b.clear.color.copy(m.color);
          b.clear.emissive.copy(m.emissive);
          b.clear.opacity = Math.min(m.opacity, 0.1);
        }
      }));
      Object.keys(this.items).forEach((id) => { // an item belongs to the module of its seat
        const it = this.items[id], hot = !!marked && marked.indexOf(id) >= 0;
        const away = s.active && it.module && s.active !== it.module, dim = !hot && (away || it.ghost || !!marked || !!bad);
        it.mesh.visible = !(s.active && this.options.alone && it.module !== s.active);
        it.material.color.setHex(it.warn ? 0xe0202a : hot ? MARK : SAMPLE);
        it.material.transparent = !!dim;
        it.material.opacity = !dim ? 1 : away ? 0.12 : it.ghost ? 0.5 : 0.3;
        it.material.depthWrite = !dim;
        it.material.needsUpdate = true;
      });
      this.floor.visible = this.reach.visible = !(s.active && this.options.alone);
      this.dirty = true;
    }

    // ---- overlay: module labels, part tags and caution markers ----
    // tags: [{id, module, position: [x, y, z] in the module's frame, text, title}]: a short word on a part that is a plain box
    setTags(tags, onClick) {
      this.tags = tags || [];
      this.onTag = onClick;
      this._overlay();
    }
    setLabels(on) {
      this.labels = !!on && this.options.labels !== false;
      this._overlay();
    }
    // markers: [{id, module, position: [x, y, z] in the module's package frame, status, title}]
    setMarkers(markers, onClick) {
      this.markers = markers || [];
      this.onMarker = onClick;
      this._overlay();
    }
    selectMarker(id) {
      this.markerOn = id;
      this.overlay.querySelectorAll(".marker").forEach((n) => n.classList.toggle("on", n.dataset.id === id));
    }
    _overlay() {
      if (!this.overlay) return;
      this.overlay.textContent = "";
      this.pins = [];
      if (this.labels) Object.values(this.modules).forEach((mod) => {
        if (mod.owner !== mod.id) return;
        const node = document.createElement("button");
        node.className = "tag3d";
        node.textContent = mod.label;
        node.addEventListener("click", () => this.options.onPick && this.options.onPick({ module: mod.id, body: null }));
        this.overlay.appendChild(node);
        const box = mod.box.clone(); // with what belongs to it: the label of a robot module stands over its arm
        Object.values(this.modules).forEach((x) => { if (x.owner === mod.id) box.union(x.box); });
        const c = box.getCenter(new THREE.Vector3());
        this.pins.push({ node: node, at: new THREE.Vector3(c.x, c.y, box.max.z) });
      });
      this.tags.forEach((tag) => {
        const mod = this.modules[tag.module];
        if (!mod) return;
        const node = document.createElement("button");
        node.className = "tag3d part";
        node.textContent = tag.text;
        node.title = tag.title || tag.text;
        node.addEventListener("click", () => this.onTag && this.onTag(tag));
        this.overlay.appendChild(node);
        this.pins.push({ node: node, part: true, at: new THREE.Vector3(tag.position[0], tag.position[1], tag.position[2]).applyMatrix4(mod.pose) });
      });
      this.markers.forEach((mk) => { // a marker without a module stands at a point of the space
        const mod = this.modules[mk.module];
        if (mk.module && !mod) return;
        const node = document.createElement("button");
        node.className = "marker " + (mk.status || "") + (this.markerOn === mk.id ? " on" : "");
        node.dataset.id = mk.id;
        node.title = mk.title || mk.id;
        node.textContent = "!";
        node.addEventListener("click", () => this.onMarker && this.onMarker(mk));
        this.overlay.appendChild(node);
        const at = new THREE.Vector3(mk.position[0], mk.position[1], mk.position[2]);
        this.pins.push({ node: node, at: mod ? at.applyMatrix4(mod.pose) : at });
      });
      this.dirty = true;
    }

    // ---- camera ----
    // Frames a module (id), or everything (null). The move is short; with reduced motion it jumps.
    frame(id, jump) {
      this.framedId = id || null;
      this.held = false;
      const box = new THREE.Box3();
      if (id && this.modules[id]) Object.values(this.modules).forEach((mod) => { if (mod.owner === id) box.union(mod.box); }); // with its arm
      else {
        Object.values(this.modules).forEach((mod) => box.union(mod.box));
        this.floor.children.forEach((c) => box.expandByObject(c));
      }
      this._frameBox(box, jump);
    }
    // Goes near a point: of the space ([x, y, z]), or of a module's frame (module given); `reach` is how far around it stays in view.
    focusOn(point, reach, module) {
      const mod = module && this.modules[module], at = new THREE.Vector3(point[0], point[1], point[2]);
      if (mod) at.applyMatrix4(mod.pose);
      this.held = true; // a new size of the view does not frame everything again
      this._frameBox(new THREE.Box3().setFromCenterAndSize(at, new THREE.Vector3(1, 1, 1).multiplyScalar(2 * (reach || 0.15))), false, true);
    }
    _frameBox(box, jump, near) {
      if (box.isEmpty()) return;
      const centre = box.getCenter(new THREE.Vector3());
      const size = Math.max(box.getSize(new THREE.Vector3()).length(), 1e-3);
      // the nearest distance along the viewing direction at which all eight corners are inside the view
      const dir = this.options.dir || VIEW_DIR;
      const back = new THREE.Vector3(dir[0], dir[1], dir[2]).normalize(), forward = back.clone().negate();
      const side = new THREE.Vector3().crossVectors(forward, this.camera.up).normalize(), up = new THREE.Vector3().crossVectors(side, forward);
      const tanV = Math.tan(this.camera.fov * Math.PI / 360), tanH = tanV * this.camera.aspect;
      let distance = 0;
      for (let i = 0; i < 8; i++) {
        const r = new THREE.Vector3(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z).sub(centre);
        distance = Math.max(distance, Math.abs(r.dot(side)) / tanH - r.dot(forward), Math.abs(r.dot(up)) / tanV - r.dot(forward));
      }
      const position = centre.clone().addScaledVector(back, distance * 1.12 / (this.options.zoom || 1));
      if (!near) { // the planes of the whole view stay when the camera goes near one spot
        this.camera.near = size / 400;
        this.camera.far = size * 60 + 20;
        this.camera.updateProjectionMatrix();
      }
      if (jump || still.matches || !this.framed) {
        this.camera.position.copy(position);
        this.controls.target.copy(centre);
        this.controls.update();
        this.flight = null;
      } else {
        this.flight = { t0: performance.now(), p0: this.camera.position.clone(), p1: position,
          c0: this.controls.target.clone(), c1: centre };
      }
      this.framed = true;
      this.dirty = true;
    }
    _fly(now) {
      const f = this.flight, x = ease((now - f.t0) / 280);
      this.camera.position.lerpVectors(f.p0, f.p1, x);
      this.controls.target.lerpVectors(f.c0, f.c1, x);
      this.camera.lookAt(this.controls.target);
      if (x >= 1) { this.flight = null; this.controls.update(); }
      this.dirty = true;
    }

    // ---- frame ----
    _render() {
      Object.values(this.modules).forEach((mod) => {
        const poses = this.poses(mod);
        Object.keys(mod.bodies).forEach((name) => {
          const g = mod.bodies[name].group;
          g.matrix.multiplyMatrices(mod.pose, poses[name] || new THREE.Matrix4());
          g.matrixWorldNeedsUpdate = true;
        });
      });
      this.renderer.render(this.scene, this.camera);
      const w = this.host.clientWidth, h = this.host.clientHeight;
      const taken = []; // part tags give way to one another: of two that overlap, the first of the list stays
      (this.pins || []).forEach((pin) => {
        const p = pin.at.clone().project(this.camera), x = (p.x + 1) / 2 * w, y = (1 - p.y) / 2 * h - 6;
        let show = p.z < 1 && Math.abs(p.x) < 1.05 && Math.abs(p.y) < 1.05;
        if (show && pin.part) {
          if (!pin.w) { pin.node.style.display = ""; pin.w = pin.node.offsetWidth; pin.h = pin.node.offsetHeight; }
          const r = [x - pin.w / 2, y - pin.h, x + pin.w / 2, y];
          show = !taken.some((o) => r[0] < o[2] && r[2] > o[0] && r[1] < o[3] && r[3] > o[1]);
          if (show) taken.push(r);
        }
        pin.node.style.display = show ? "" : "none";
        if (show) pin.node.style.transform = "translate(-50%,-100%) translate(" + x.toFixed(1) + "px," + y.toFixed(1) + "px)";
      });
      if (this.axes) { // X, Y, Z as the camera sees them; the one that points at the viewer is drawn last
        const seen = AXES.map(([, dir], k) => ({ k: k, v: new THREE.Vector3(dir[0], dir[1], dir[2]).transformDirection(this.camera.matrixWorldInverse) }));
        seen.sort((a, b) => a.v.z - b.v.z).forEach((s) => {
          const n = this.axisNodes[s.k];
          n.line.setAttribute("x2", (s.v.x * 24).toFixed(1));
          n.line.setAttribute("y2", (-s.v.y * 24).toFixed(1));
          n.text.setAttribute("x", (s.v.x * 33).toFixed(1));
          n.text.setAttribute("y", (-s.v.y * 33).toFixed(1));
          n.g.setAttribute("opacity", s.v.z < -0.3 ? 0.55 : 1);
          this.axes.appendChild(n.g);
        });
      }
      this.dirty = false;
    }
    _resize() {
      if (!this.renderer) return;
      const w = this.host.clientWidth, h = this.host.clientHeight;
      if (!w || !h) return;
      const first = !this.sized;
      this.sized = true;
      this.renderer.setSize(w, h, false);
      this.camera.aspect = w / h;
      this.camera.updateProjectionMatrix();
      this.dirty = true;
      if ((first || !this.held) && this.framedId !== undefined) this.frame(this.framedId, true); // framed before the view had this size
    }
    _hit(e) {
      const rect = this.renderer.domElement.getBoundingClientRect();
      this.raycaster.setFromCamera(new THREE.Vector2(((e.clientX - rect.left) / rect.width) * 2 - 1,
        -((e.clientY - rect.top) / rect.height) * 2 + 1), this.camera);
      const meshes = this.routes.visible ? this.routes.children.slice() : [];
      Object.values(this.modules).forEach((mod) => Object.values(mod.bodies).forEach((b) => {
        if (b.group.visible && !b.standin && (!b.material.transparent || b.material.opacity > 0.15)) meshes.push(b.mesh);
      }));
      const hit = this.raycaster.intersectObjects(meshes, false)[0];
      if (!hit) return null;
      if (hit.object.userData.route) return { route: hit.object.userData.route };
      const mod = this.modules[hit.object.userData.module];
      const local = hit.point.clone().applyMatrix4(mod.pose.clone().invert()); // in the module's frame (zero pose)
      return { module: mod.id, body: hit.object.userData.body, point: [local.x, local.y, local.z] };
    }
    _listen() {
      const el = this.renderer.domElement;
      let down = null, queued = false;
      el.addEventListener("pointerdown", (e) => { down = [e.clientX, e.clientY]; });
      el.addEventListener("pointerup", (e) => {
        if (!down || Math.abs(e.clientX - down[0]) + Math.abs(e.clientY - down[1]) > 4) return;
        if (this.options.onPick) this.options.onPick(this._hit(e));
      });
      el.addEventListener("pointermove", (e) => {
        if (e.buttons || queued || !this.options.onHover) return;
        queued = true;
        requestAnimationFrame(() => { queued = false; if (this.renderer) this.options.onHover(this._hit(e)); });
      });
      el.addEventListener("pointerleave", () => { if (this.options.onHover) this.options.onHover(null); });
    }
  }

  /* Replay of system/workflow.json. A move runs from step.start_s + move.start_s for move.seconds. With `arm` the
   * joints of the arm follow its frames ([t, q...], straight lines between them) and an item goes with the body that
   * holds it from t0 to t1, then stands at the hold's pose. A transfer step without a hold (an operator, a carrier
   * without joints) takes the item from its seat to the next along an arc. A carry (something without a named item)
   * is a dot travelling between two modules. seats: {id: [x, y, z]} in the space.
   * An item that stands on a seat goes with the body the seat sits on: more.start {item: seat} says where each item
   * stands at first, more.rides {seat: {module, body}} (scene.seats) which body carries a seat.
   * workflow v2: `tracks` alone says where each item is. {item: [{t, on, pose}]}: from t the item keeps the pose it has
   * at t (`pose`, in the space) relative to `on`: the space ({world}), a body of a module ({module, body}), a body of the
   * arm ({arm, body}) or another item ({item}). A move may be a `wave` (the joint swings around its value) or an `orbit`
   * (a body goes round a small circle without turning; the asset has no joint for it). */
  class Replay {
    constructor(stage, workflow, seats, more) {
      this.stage = stage;
      this.start = (more || {}).start || {};
      this.rides = (more || {}).rides || {};
      this.tracks = workflow.tracks || null;
      const arm = workflow.arm;
      this.arm = arm && (arm.frames || []).length ? Object.assign({ id: arm.module + "/arm" }, arm) : null;
      this.holds = (workflow.holds || []).slice().sort((a, b) => a.t0 - b.t0);
      this.grips = (workflow.carries || []).slice().sort((a, b) => a.t0 - b.t0); // v3: every taking and setting down, with what held the item
      this.seats = seats || {};
      let t = 0;
      this.steps = (workflow.steps || []).map((s) => {
        const t0 = typeof s.start_s === "number" ? s.start_s : t;
        t = t0 + (s.seconds || 0);
        return Object.assign({}, s, { t0: t0, t1: t });
      });
      this.total = workflow.seconds || t;
      this.moves = [];
      this.carries = [];
      this.steps.forEach((s) => {
        (s.moves || []).forEach((m) => this.moves.push(Object.assign({}, m,
          { t0: s.t0 + (m.start_s || 0), dt: m.seconds || s.seconds || 1 })));
        (s.carry || []).forEach((c) => this.carries.push(Object.assign({}, c, { t0: s.t0 + (c.start_s || 0), dt: c.seconds || 3 })));
      });
      this.moves.sort((x, y) => x.t0 - y.t0);
      const held = (s) => this.holds.some((h) => h.item === s.item && h.t0 < s.t1 && h.t1 > s.t0);
      this.hops = this.steps.filter((s) => s.kind === "transfer" && this.seats[s.from_seat] && this.seats[s.to_seat] && !held(s));
    }
    heldAt(t) { // what holds which item at time t (workflow.carries): [{item, by, t0, t1, ...}]
      return this.grips.filter((c) => t >= c.t0 && (c.t1 == null || t < c.t1));
    }
    armAt(t) { // the joints of the arm at time t
      const f = this.arm.frames, out = {};
      let lo = 0, hi = f.length - 1;
      while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (f[mid][0] <= t) lo = mid; else hi = mid; }
      const a = f[lo], b = f[hi], x = b[0] > a[0] ? Math.min(Math.max((t - a[0]) / (b[0] - a[0]), 0), 1) : 0;
      this.arm.joints.forEach((name, k) => { out[name] = a[k + 1] + (b[k + 1] - a[k + 1]) * x; });
      return out;
    }
    jointsAt(t) { // the joint values of the modules at time t: {module: {joint: value}}
      const out = {}, seen = {};
      this.moves.forEach((m) => {
        const mod = this.stage.modules[m.module], key = m.module + "/" + m.joint;
        if (!mod || !(m.joint in mod.values)) return;
        const mine = out[m.module] = out[m.module] || {};
        if (m.wave) { // swings around the value it has: amplitude · env · sin(2π f τ + phase), env rising and falling over ramp_s
          const tau = t - m.t0, ramp = m.wave.ramp_s || 0, env = ramp > 0 ? Math.min(1, tau / ramp, (m.dt - tau) / ramp) : 1;
          if (tau > 0 && tau < m.dt) mine[m.joint] = (mine[m.joint] || 0) + (m.wave.amplitude || 0) * env
            * Math.sin(2 * Math.PI * (m.wave.frequency_hz || 1) * tau + (m.wave.phase_deg || 0) * Math.PI / 180);
          return;
        }
        const from = typeof m.from === "number" ? m.from : mine[m.joint] || 0;
        if (!seen[key]) mine[m.joint] = from; // a joint rests at the start of its first move
        seen[key] = true;
        const x = ease((t - m.t0) / m.dt);
        if (x > 0) mine[m.joint] = from + (m.to - from) * x;
      });
      return out;
    }
    shiftsAt(t) { // the bodies an orbit carries at time t: {module: {body: [dx, dy, dz]}}; the circle starts and ends where the body stands
      const out = {};
      this.moves.forEach((m) => {
        if (!m.orbit || !m.body || !(t > m.t0 && t < m.t0 + m.dt)) return;
        const n = new THREE.Vector3().fromArray(m.orbit.normal || [0, 0, 1]).normalize(), r = m.orbit.radius_m || 0;
        const u = new THREE.Vector3(1, 0, 0).cross(n).lengthSq() > 1e-6 ? new THREE.Vector3(1, 0, 0).cross(n).normalize().cross(n).negate() : new THREE.Vector3(0, 1, 0);
        const v = new THREE.Vector3().crossVectors(n, u), a = 2 * Math.PI * (m.orbit.frequency_hz || 1) * (t - m.t0);
        (out[m.module] = out[m.module] || {})[m.body] = u.multiplyScalar(r * (Math.cos(a) - 1)).addScaledVector(v, r * Math.sin(a)).toArray();
      });
      return out;
    }
    at(t) { // joints and shifts at time t, kept for the items that ask for the same time
      if (!this.now || this.now.t !== t) this.now = { t: t, joints: this.jointsAt(t), shifts: this.shiftsAt(t) };
      return this.now;
    }
    frameOf(on, t) { // where what carries an item stands at time t, whatever the stage shows now
      const stage = this.stage, arm = on.arm !== undefined, id = arm ? (this.arm || {}).id : on.module, mod = stage.modules[id];
      if (on.item) return this.itemAt(on.item, t, (on.depth || 0) + 1);
      if (!mod) return new THREE.Matrix4();
      const keep = [mod.values, mod.shifts], zero = {};
      Object.keys(keep[0]).forEach((k) => { zero[k] = 0; });
      mod.values = Object.assign(zero, arm ? this.armAt(t) : this.at(t).joints[id] || {});
      mod.shifts = arm ? null : this.at(t).shifts[id] || null;
      const m = stage.bodyMatrix(id, on.body);
      mod.values = keep[0];
      mod.shifts = keep[1];
      return m;
    }
    itemAt(id, t, depth) { // an item of `tracks` at time t
      const rows = this.tracks[id], it = this.stage.items[id];
      if (!rows || !rows.length || depth > 8) return it ? it.rest.clone() : new THREE.Matrix4();
      let e = rows[0];
      rows.forEach((r) => { if (r.t <= t) e = r; });
      const on = Object.assign({ depth: depth || 0 }, e.on || {});
      if (!e.inv) e.inv = this.frameOf(on, e.t).invert().multiply(fromRows(e.pose)); // the item as its carrier sees it from e.t on
      return this.frameOf(on, Math.max(t, e.t)).multiply(e.inv);
    }
    ride(seat, t) { // how far the body under a seat has moved at time t from where it was drawn (all joints at zero)
      const r = this.rides[seat], mod = r && this.stage.modules[r.module];
      if (!mod) return null;
      const keep = mod.values, zero = {};
      Object.keys(keep).forEach((k) => { zero[k] = 0; });
      mod.values = zero;
      const drawn = this.stage.bodyMatrix(r.module, r.body);
      mod.values = Object.assign({}, zero, this.jointsAt(t)[r.module] || {});
      const there = this.stage.bodyMatrix(r.module, r.body);
      mod.values = keep;
      return there.multiply(drawn.invert());
    }
    place(t) { // every item where it is at time t
      if (this.tracks) {
        Object.keys(this.stage.items).forEach((id) => this.stage.setItem(id, this.tracks[id] ? this.itemAt(id, t, 0) : null));
        if (this.arm) this.stage.setValues(this.arm.id, this.armAt(t));
        return;
      }
      const stage = this.stage, now = {}, seat = {}; // seat: where an item stands (none while it is carried)
      Object.keys(stage.items).forEach((id) => { seat[id] = this.start[id] || null; });
      const grip = (h, at) => { stage.setValues(this.arm.id, this.armAt(at)); return stage.bodyMatrix(this.arm.id, h.body); };
      const events = this.holds.map((h) => ({ t0: h.t0, hold: h })).concat(this.hops.map((s) => ({ t0: s.t0, hop: s }))).sort((a, b) => a.t0 - b.t0);
      events.forEach((e) => {
        const h = e.hold, s = e.hop, id = (h || s).item, it = stage.items[id];
        if (!it || t < e.t0) return;
        const moved = seat[id] && this.ride(seat[id], e.t0); // the body under it may have moved by the time it is taken
        const before = moved ? moved.multiply(now[id] || it.rest) : now[id] || it.rest;
        const step = h ? this.steps.filter((x) => x.kind === "transfer" && x.item === h.item && h.t0 < x.t1 && h.t1 > x.t0)[0] : s;
        seat[id] = t >= (h ? h.t1 : s.t1) ? (step && step.to_seat) || null : null;
        if (h) {
          const a = this.arm && grip(h, h.t0), b = a && grip(h, Math.min(t, h.t1));
          now[id] = t >= h.t1 && h.pose ? fromRows(h.pose) : a && b ? b.multiply(a.invert()).multiply(before) : before;
        } else {
          const p = this.seats[s.from_seat], q = this.seats[s.to_seat], x = ease((t - s.t0) / (s.t1 - s.t0));
          const lift = Math.sin(Math.PI * x) * (0.25 * Math.hypot(q[0] - p[0], q[1] - p[1]) + 0.05);
          now[id] = new THREE.Matrix4().makeTranslation(p[0] + (q[0] - p[0]) * x, p[1] + (q[1] - p[1]) * x, p[2] + (q[2] - p[2]) * x + lift);
        }
      });
      Object.keys(stage.items).forEach((id) => {
        const moved = seat[id] && this.ride(seat[id], t);
        stage.setItem(id, moved ? moved.multiply(now[id] || stage.items[id].rest) : now[id]);
      });
      if (this.arm) stage.setValues(this.arm.id, this.armAt(t));
    }
    stepAt(t) {
      for (let i = 0; i < this.steps.length; i++) if (t < this.steps[i].t1) return i;
      for (let i = this.steps.length - 1; i >= 0; i--) if (this.steps[i].t1 > this.steps[i].t0) return i; // at the end: the last step that took time
      return this.steps.length - 1;
    }
    // Sets the joints for time t and returns the carries under way.
    apply(t) {
      const stage = this.stage, values = this.at(t).joints, shifts = this.at(t).shifts;
      stage.resetValues();
      Object.keys(values).forEach((id) => stage.setValues(id, values[id]));
      Object.keys(shifts).forEach((id) => stage.setShifts(id, shifts[id]));
      this.place(t);
      stage.seeInside();
      const under = this.carries.filter((c) => t >= c.t0 && t < c.t0 + c.dt);
      stage.showTransfers(under.map((c) => ({ from: c.from, to: c.to, phase: ease((t - c.t0) / c.dt) })));
      stage.dirty = true;
      return under;
    }
  }

  window.SDLFORGE_UI = { Stage3D: Stage3D, Replay: Replay, loadReview: loadReview, available: !!(THREE && THREE.OrbitControls) };
})();
