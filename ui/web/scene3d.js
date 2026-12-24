(function () {
  "use strict";
  const THREE = window.THREE;
  const BODY = 0xc6ccd5, BLUE = 0x2563eb, SAMPLE = 0x0891b2, FLOOR = 0xeef0f4, BLOCKED = 0xd5d9e0, EDGE = 0x8b9099, JOINT = 0xea580c;
  const SOLID = 0xb8ad99;
  const TONES = [0xc6ccd5, 0x8fb3e8, 0xe8c27a, 0x9fd3a8, 0xd4a5d9, 0xe8a79a, 0x8fd1d1, 0xcfcf80];
  const AXES = [["X", [1, 0, 0], "#E0202A"], ["Y", [0, 1, 0], "#16a34a"], ["Z", [0, 0, 1], "#2563eb"]];
  const VIEW_DIR = [1.1, -1.4, 0.9];
  const svg = (tag, attrs) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.keys(attrs || {}).forEach((k) => node.setAttribute(k, attrs[k]));
    return node;
  };
  const still = window.matchMedia("(prefers-reduced-motion: reduce)");
  const K = window.CADTWIN_KINEMATICS;

  function geometry(data) { return K.geometry(THREE, data); }
  function jointMatrix(joint, q) { return K.jointMatrix(THREE, joint, q); }
  function zeros(values) {
    const out = {};
    Object.keys(values).forEach((k) => { out[k] = 0; });
    return out;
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
  // The share w of a motion: that part of its turn about its own axis and of its way along it.
  function share(m, w) {
    const t = new THREE.Vector3(), q = new THREE.Quaternion(), out = new THREE.Matrix4(), to = (v) => new THREE.Matrix4().makeTranslation(v.x, v.y, v.z);
    m.decompose(t, q, new THREE.Vector3());
    const half = Math.acos(Math.min(Math.abs(q.w), 1));
    if (half < 1e-5) return to(t.multiplyScalar(w));
    const n = new THREE.Vector3(q.x, q.y, q.z).multiplyScalar(q.w < 0 ? -1 : 1).normalize(), along = n.clone().multiplyScalar(t.dot(n)), flat = t.sub(along);
    const c = flat.clone().addScaledVector(n.clone().cross(flat), 1 / Math.tan(half)).multiplyScalar(0.5);
    return out.makeRotationAxis(n, 2 * half * w).premultiply(to(along.multiplyScalar(w).add(c))).multiply(to(c.negate()));
  }
  // The points of the pieces that fill a box, of the faces in it: a line that touches the next one is one piece with it in the mesh.
  function filling(pos, idx, box) {
    const wide = box.clone().expandByScalar(0.0002), p = new THREE.Vector3(), from = [], at = [];
    const inside = (v) => wide.containsPoint(p.fromArray(pos, 3 * v));
    for (let t = 0; t < idx.length; t += 3) if (inside(idx[t]) && inside(idx[t + 1]) && inside(idx[t + 2])) from.push(idx[t], idx[t + 1], idx[t + 2]);
    from.forEach((v) => at.push(pos[3 * v], pos[3 * v + 1], pos[3 * v + 2]));
    const order = Uint32Array.from(from.keys());
    return pieces({ attributes: { position: { array: at } }, index: { array: order } }).filter((c) => room(c.box) > 0.5 * room(box))
      .map((c) => Array.from(order.subarray(c.start, c.start + c.count), (i) => from[i]));
  }
  // Where a line goes at length s of it: with the hold before and the hold after, the nearer the more. `holds` are [length, motion].
  function between(holds, s) {
    const i = holds.findIndex((h) => h[0] >= s), b = holds[i < 0 ? holds.length - 1 : i], a = i > 0 ? holds[i - 1] : b;
    if (a[1].equals(b[1]) || b[0] <= a[0]) return b[1].clone();
    const w = (s - a[0]) / (b[0] - a[0]);
    return share(a[1].clone().invert().multiply(b[1]), w).premultiply(a[1]);
  }
  // A line as points that know their length on it (`s`); `long`: the length of the last one.
  function measured(pts) { let s = 0; pts.forEach((p, i) => { p.s = s += i ? p.distanceTo(pts[i - 1]) : 0; }); return pts; }
  const long = (line) => line[line.length - 1].s;
  function along(line, s) {
    const i = Math.max(1, line.findIndex((p) => p.s >= s)), a = line[i - 1], b = line[i];
    return s >= long(line) ? line[line.length - 1].clone() : a.clone().lerp(b, b.s > a.s ? Math.max(s - a.s, 0) / (b.s - a.s) : 0);
  }
  // The length of a line at which it passes nearest to a point, and how near.
  function lengthAt(line, p) {
    const seg = new THREE.Line3(), at = new THREE.Vector3();
    let best = Infinity, out = 0;
    for (let i = 1; i < line.length; i++) {
      const k = seg.set(line[i - 1], line[i]).closestPointToPointParameter(p, true), d = seg.at(k, at).distanceToSquared(p);
      if (d < best) { best = d; out = line[i - 1].s + k * (line[i].s - line[i - 1].s); }
    }
    return [out, Math.sqrt(best)];
  }
  // The line with its corners as round as they are drawn: the one of these that keeps nearest to all of the points.
  function rounded(line, points) {
    const end = long(line), n = Math.ceil(end / 0.004), some = points.filter((_, i) => i % Math.ceil(points.length / 80) === 0);
    const tries = [0, 0.01, 0.02, 0.03, 0.045, 0.06, 0.08].map((reach) => Array.from({ length: n + 1 }, (_, i) => {
      const s = end * i / n, h = Math.min(reach, s, end - s), p = new THREE.Vector3();
      for (let k = -4; k <= 4; k++) p.add(along(line, s + h * k / 4));
      return Object.assign(p.divideScalar(9), { s: s });
    }));
    const far = tries.map((t) => Math.max(...some.map((p) => lengthAt(t, p)[1])));
    return tries[far.indexOf(Math.min(...far))];
  }
  // Where each length of a line goes: with its hold, and between two that move apart its share of the way, eased into a bow that keeps the length of the
  // line and bends as little as it can. One that lies mostly along the way it is pulled (a cable carrier in its trough) rolls and needs no easing.
  function lies(line, holds) {
    const N = 24, e = 0.008, old = (s) => along(line, s), to = (s) => old(s).applyMatrix4(between(holds, s));
    const dir = (at, s) => at(Math.min(s + e, long(line))).sub(at(Math.max(s - e, 0))).normalize();
    const free = holds.map((b, i) => {
      const a = holds[i - 1], L = a ? b[0] - a[0] : 0;
      if (L <= 1e-6 || a[1].equals(b[1])) return null;
      const q = old(b[0]), far = q.clone().applyMatrix4(b[1]).sub(q.applyMatrix4(a[1])), S = Array.from({ length: N + 1 }, (_, k) => a[0] + L * k / N);
      const way = far.clone().normalize(), led = S.filter((s, k) => k && Math.abs(old(s).sub(old(S[k - 1])).transformDirection(a[1]).dot(way)) > 0.95);
      if (led.length > N / 2) return null;
      const X = S.map((s, k) => (k < 2 ? old(s).applyMatrix4(a[1]) : k > N - 2 ? old(s).applyMatrix4(b[1]) : to(s))), fixed = (k) => k < 2 || k > N - 2;
      const size = S.map((s, k) => (k ? old(s).distanceTo(old(S[k - 1])) : 0)), soft = Math.min(1, far.length() / (0.2 * L)) / 2, v = new THREE.Vector3();
      for (let n = 0; n < 300; n++) {
        for (let c = 2; c < 5; c++) for (let k = c; k < N - 1; k += 3) X[k].addScaledVector(v.copy(X[k - 1]).add(X[k + 1]).multiplyScalar(4).sub(X[k - 2]).sub(X[k + 2]).divideScalar(6).sub(X[k]), soft);
        for (let c = 1; c < 3; c++) for (let k = c; k <= N; k += 2) {
          const w = [fixed(k - 1) ? 0 : 1, fixed(k) ? 0 : 1], d = v.copy(X[k]).sub(X[k - 1]).length();
          if (!(w[0] + w[1]) || !d) continue;
          v.multiplyScalar((d - size[k]) / d / (w[0] + w[1]));
          X[k - 1].addScaledVector(v, w[0]);
          X[k].addScaledVector(v, -w[1]);
        }
      }
      return { a: a[0], L: L, more: X.map((x, k) => x.sub(to(S[k]))) };
    });
    const part = (s) => free[holds.findIndex((h) => h[0] >= s)];
    const now = (s) => {
      const f = part(s), x = f ? (s - f.a) / f.L * N : 0, k = Math.min(Math.floor(x), N - 1);
      return f ? to(s).add(f.more[k].clone().lerp(f.more[k + 1], x - k)) : to(s);
    };
    return (s) => {
      const M = between(holds, s);
      if (!part(s)) return M;
      const p = old(s), R = M.clone().setPosition(0, 0, 0), q = new THREE.Quaternion().setFromUnitVectors(dir(old, s).applyMatrix4(R), dir(now, s));
      return new THREE.Matrix4().makeRotationFromQuaternion(q).setPosition(now(s)).multiply(R).multiply(new THREE.Matrix4().makeTranslation(-p.x, -p.y, -p.z));
    };
  }
  const room = (box) => { const s = box.getSize(new THREE.Vector3()); return Math.max(s.x, 1e-4) * Math.max(s.y, 1e-4) * Math.max(s.z, 1e-4); };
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
    constructor(host, options) {
      this.host = host;
      this.options = options || {};
      this.modules = {};
      this.items = {};
      this.state = { focus: null, active: null, tint: null, warn: null, hover: null, show: null, hide: null, bad: null, items: null };
      this.markers = [];
      this.tags = [];
      this.bends = [];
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
      if (window.SHAPE_UI && window.SHAPE_UI.film && window.SHAPE_UI.app) host.appendChild(window.SHAPE_UI.film.shot(this));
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
      this.axes = svg("svg", { class: "axes3d", viewBox: "-40 -40 80 80", role: "img", "aria-label": "Axes X, Y, Z" });
      this.axes.appendChild(svg("title")).textContent = "Axes of the space (the same as in the assets)";
      this.axisNodes = AXES.map(([name, , colour]) => {
        const g = svg("g"), line = g.appendChild(svg("line", { x1: 0, y1: 0, stroke: colour, "stroke-width": 2.2, "stroke-linecap": "round" }));
        const text = g.appendChild(svg("text", { fill: colour, "text-anchor": "middle", "dominant-baseline": "central" }));
        text.textContent = name;
        return { g: g, line: line, text: text };
      });
      host.appendChild(this.axes);
      this.controls = new THREE.OrbitControls(this.camera, this.renderer.domElement);
      this.controls.enableDamping = false;
      this.controls.addEventListener("change", () => { this.flight = null; this.dirty = true; if (this.moving) this.seeInside(); });
      this.controls.addEventListener("start", () => { this.held = true; });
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
      this.openKey = ""; this.from = "";
      this.markers = [];
      this.tags = [];
      this.setRoutes([]);
      this.showAxis(null);
      while (this.floor.children.length) this.floor.remove(this.floor.children[0]);
      while (this.reach.children.length) this.reach.remove(this.reach.children[0]);
      if (this.overlay) this.overlay.textContent = "";
      this.dirty = true;
    }

    setSpace(space) {
      const around = (size, at) => { // the outline of a thing given by its size about a place, as a leg or a post is in design.json
        if (!size || !at) return null;
        const w = (at.yaw_deg || 0) * Math.PI / 180, c = Math.cos(w), n = Math.sin(w), x = size[0] / 2, y = size[1] / 2;
        return [[-x, -y], [x, -y], [x, y], [-x, y]].map((p) => [at.x + p[0] * c - p[1] * n, at.y + p[0] * n + p[1] * c]);
      };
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
      (space.solids || []).forEach((s) => {  // the fixed things of the room (a table, a beam), from z_m[0] up to z_m[1]
        const z = s.z_m || (typeof s.top_m === "number" ? [s.depth_m ? s.top_m - s.depth_m : 0, s.top_m] : null);
        const ring = s.outline_m || around(s.size_m, s.at);
        if (!ring || !z) return;
        const shape = new THREE.Shape(ring.map((p) => new THREE.Vector2(p[0], p[1])));
        const geo = new THREE.ExtrudeGeometry(shape, { depth: z[1] - z[0], bevelEnabled: false });
        const mesh = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: SOLID, roughness: 0.9, metalness: 0.0, transparent: true, opacity: 0.55 }));
        mesh.position.z = z[0];
        mesh.userData = { solid: s.id, name: s.name };
        this.floor.add(mesh);
        const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: EDGE }));
        edges.position.z = z[0];
        this.floor.add(edges);
      });
      this.dirty = true;
    }

    addModule(id, data, where, label) {
      const mod = { id: id, owner: (where && where.owner) || id, data: data, label: label || id, pose: new THREE.Matrix4(), bodies: {}, values: {},
        local: new THREE.Box3(), box: new THREE.Box3(), marks: new THREE.Group() };
      data.joints.forEach((j) => { mod.values[j.name] = 0; });
      if (where && where.floor) {
        mod.floor = where.floor;
        ["floor_x", "floor_y", "floor_yaw"].forEach((k) => { mod.values[k] = 0; });
      }
      mod.goesWith = where && where.goesWith;
      if (where && where.follow) mod.follow = where.follow; // a mobile robot's base or an arm on it: moved with that module's floor joints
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
        const body = mod.bodies[b.name] = { group: group, mesh: mesh, material: material, sample: !!b.detachable, ghost: !!b.ghost,
          tone: TONES[n % TONES.length], standin: !!b.standin, only: b.only || null, part: b.part || null, of: b.part ? b.support : null };
        if (b.collision) {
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
    addPlaceholder(id, size, place, label) {
      const g = new THREE.BoxGeometry(size[0], size[1], size[2]);
      g.translate(0, 0, size[2] / 2);
      g.computeBoundingBox();
      return this.addModule(id, { joints: [], bodies: [{ name: "envelope", geometry: g, ghost: true }] }, { place: place }, label);
    }
    addItem(id, type, pose, opts) {
      const s = (type.size_mm || []).map((v) => v / 1000);
      let g = type.visual ? geometry(type.visual) : null;
      if (!g && type.shape === "cylinder" && (type.hollow || type.neck)) {
        const R = s[0] / 2, H = s[1], n = type.neck, cup = type.hollow;
        const side = n ? [[R, 0], [R, n.from_mm / 1000], [n.d_mm / 2000, n.from_mm / 1000], [n.d_mm / 2000, H]] : [[R, 0], [R, H]];
        const inside = cup ? side.map((p, i) => [Math.max(p[0] - cup.wall_mm / 1000, 0.0005), i ? p[1] : cup.floor_mm / 1000]).reverse() : [];
        g = new THREE.LatheGeometry([[0, 0], ...side, ...inside, [0, cup ? cup.floor_mm / 1000 : H]].map((p) => new THREE.Vector2(p[0], p[1])), 32);
        g.rotateX(Math.PI / 2);
      }
      if (!g && type.shape === "cylinder") { g = new THREE.CylinderGeometry(s[0] / 2, s[0] / 2, s[1], 24); g.rotateX(Math.PI / 2); g.translate(0, 0, s[1] / 2); }
      if (!g && type.round) {
        const x = type.round === "x";
        g = new THREE.CylinderGeometry(s[2] / 2, s[2] / 2, x ? s[0] : s[1], 32);
        if (x) g.rotateZ(Math.PI / 2);
        g.translate(0, 0, s[2] / 2);
      }
      if (!g) { g = new THREE.BoxGeometry(s[0] || 0.02, s[1] || 0.02, s[2] || 0.02); g.translate(0, 0, (s[2] || 0.02) / 2); }
      const material = new THREE.MeshStandardMaterial({ color: SAMPLE, flatShading: !!type.visual, roughness: 0.7, metalness: 0.05, side: type.hollow ? THREE.DoubleSide : THREE.FrontSide,
        polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -8 });  // a sheet of foil shows on the face it lies on
      const mesh = new THREE.Mesh(g, material);
      mesh.matrixAutoUpdate = false;
      mesh.matrix.copy(fromRows(pose));
      this.scene.add(mesh);
      g.computeBoundingBox();
      this.items[id] = Object.assign({ mesh: mesh, material: material, type: type, rest: mesh.matrix.clone(), middle: g.boundingBox.getCenter(new THREE.Vector3()) }, opts);
      this._paint();
    }
    setItem(id, matrix, absent) {
      const it = this.items[id];
      if (!it) return;
      it.absent = !!absent;
      it.mesh.visible = this._shown(it);
      it.mesh.matrix.copy(matrix || it.rest);
      it.mesh.matrixWorldNeedsUpdate = true;
      this.dirty = true;
    }
    bodyMatrix(id, name) {
      const mod = this.modules[id];
      return mod ? new THREE.Matrix4().multiplyMatrices(this.placed(mod), this.poses(mod)[name] || new THREE.Matrix4()) : null;
    }
    placed(mod) {
      if (!mod.floor) return mod.pose;
      const v = mod.values, c = mod.floor.centre;
      return new THREE.Matrix4().makeTranslation(c[0] + (v.floor_x || 0), c[1] + (v.floor_y || 0), 0)
        .multiply(new THREE.Matrix4().makeRotationZ(v.floor_yaw || 0)).multiply(new THREE.Matrix4().makeTranslation(-c[0], -c[1], 0)).multiply(mod.pose);
    }
    addReach(pose, radius) {
      const pts = [];
      for (let i = 0; i <= 96; i++) pts.push(new THREE.Vector3(radius * Math.cos(i * Math.PI / 48), radius * Math.sin(i * Math.PI / 48), 0));
      const ring = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineDashedMaterial({ color: 0x0891b2, dashSize: 0.03, gapSize: 0.02 }));
      ring.computeLineDistances();
      ring.applyMatrix4(fromRows(pose));
      this.reach.add(ring);
      this.dirty = true;
    }
    setRoutes(list) {
      this.bends.forEach((b) => { if (b.body) { b.g.attributes.position.array.set(b.g.userData.rest); b.g.attributes.position.needsUpdate = true; } });
      this.bends = [];
      while (this.routes.children.length) {
        const child = this.routes.children[0];
        this.routes.remove(child);
        child.geometry.dispose();
        child.material.dispose();
      }
      (list || []).forEach((r) => {
        const mod = this.modules[r.module || r.rides], home = mod && !r.module ? mod.pose.clone().invert() : new THREE.Matrix4(); // drawn in the frame of its module
        const pts = (r.points || []).map((p) => new THREE.Vector3(p[0], p[1], p[2]).applyMatrix4(home));
        if (pts.length < 2) return;
        const path = new THREE.CurvePath();
        for (let i = 1; i < pts.length; i++) path.add(new THREE.LineCurve3(pts[i - 1], pts[i]));
        const radius = Math.max((r.diameter_mm || 4) / 2000, 0.0022);
        const material = new THREE.MeshStandardMaterial({ color: r.color, roughness: 0.6, metalness: 0 });
        const rings = Math.max(pts.length * 12, 24), mesh = new THREE.Mesh(new THREE.TubeGeometry(path, rings, radius, 8, false), material);
        mesh.userData = { route: r.id, color: r.color, mod: mod };
        this.routes.add(mesh);
        const long = path.getLength(), ends = [];
        [pts[0], pts[pts.length - 1]].forEach((p) => {
          const end = new THREE.Mesh(new THREE.SphereGeometry(Math.min(radius * 1.7, radius + 0.004), 12, 8), material.clone());
          end.position.copy(p);
          end.userData = { route: r.id, color: r.color, end: true, mod: mod, home: p.clone(), at: p.clone() };
          this.routes.add(end);
          ends.push(end);
        });
        if (mod && r.follow) this._follows(mod, r.follow, { g: mesh.geometry, at: (i) => Math.floor(i / 9) / rings * long, ends: ends }, pts);
      });
      this.routeOn = null;
      this.dirty = true;
    }
    // A line whose ends move apart bends between what holds it, and so does what lies along it in the CAD (its solid, a jacket, a carrier).
    _follows(mod, follow, tube, pts) {
      const drawn = Object.keys(mod.bodies).filter((k) => !mod.bodies[k].standin && !mod.bodies[k].ghost && mod.bodies[k].mesh.geometry.index), p = new THREE.Vector3();
      const named = (name) => drawn.filter((k) => k === name || mod.bodies[k].part === name)[0];
      const holds = follow.holds.map((h) => [h[0], named(h[1]) || h[1]]);
      measured(pts);
      const add = (g, body, verts, at, line) => {
        const pos = g.attributes.position.array;
        if (!g.userData.rest) g.userData.rest = pos.slice();
        this.bends.push({ mod: mod, line: line || pts, holds: holds, g: g, body: body, verts: verts, at: verts.map((v) => Math.round(at(v) * 1000) / 1000), ends: body ? null : tube.ends });
      };
      add(tube.g, null, Array.from({ length: tube.g.attributes.position.count }, (_, i) => i), tube.at);
      follow.with.forEach((x) => {
        const own = named(x[0]), box = x[2] && new THREE.Box3().setFromArray(x[2].flat());
        (own ? [own] : box ? drawn : []).forEach((k) => {
          const b = mod.bodies[k], g = b.mesh.geometry, idx = g.index.array;
          if (!own && !g.boundingBox.intersectsBox(box)) return;
          const taken = new Set(this.bends.filter((o) => o.body === k && o.mod === mod).flatMap((o) => o.verts));
          const verts = Array.from(new Set(own ? idx : filling(g.userData.rest || g.attributes.position.array, idx, box).flat())).filter((v) => !taken.has(v));
          if (!verts.length) return;
          const rest = g.userData.rest || g.attributes.position.array, line = x[1] == null && rounded(pts, verts.map((v) => new THREE.Vector3().fromArray(rest, 3 * v)));
          add(g, k, verts, (v) => (line ? lengthAt(line, p.fromArray(rest, 3 * v))[0] : x[1]), line);
          b.mesh.frustumCulled = false;
        });
      });
    }
    _bend(poses) {
      const v = new THREE.Vector3(), still = new THREE.Matrix4();
      this.bends.forEach((b) => {
        const pose = poses[b.mod.id], holds = b.holds.map((h) => [h[0], pose[h[1]] || still]), own = b.body ? (pose[b.body] || still).clone().invert() : still;
        const key = holds.map((h) => h[1].elements.join()).join() + own.elements.join();
        if (key === b.key) return;
        b.key = key;
        const at = new Map(), pos = b.g.attributes.position, to = lies(b.line, holds);
        b.verts.forEach((i, n) => {
          const s = b.at[n];
          if (!at.has(s)) at.set(s, to(s).premultiply(own));
          v.fromArray(b.g.userData.rest, 3 * i).applyMatrix4(at.get(s)).toArray(pos.array, 3 * i);
        });
        pos.needsUpdate = true;
        if (b.ends) {
          b.g.boundingSphere = null;
          b.ends.forEach((e, n) => e.userData.at.copy(e.userData.home).applyMatrix4(holds[n ? holds.length - 1 : 0][1]));
        }
      });
    }
    selectRoute(id) {
      this.routeOn = id || null;
      this.routes.children.forEach((c) => {
        const on = !id || c.userData.route === id;
        c.material.transparent = !on;
        c.material.needsUpdate = true;  // the shader is another one for a material that lets light through
        c.material.opacity = on ? 1 : 0.18;
        c.material.emissive.setHex(id && on ? 0x202020 : 0x000000);
        c.scale.setScalar(c.userData.end && id && on ? 1.6 : 1);
      });
      this.dirty = true;
    }
    showRoutes(on) { this.routes.visible = !!on; this.dirty = true; }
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
        const half = 0.5 * Math.max(mod.local.getSize(new THREE.Vector3()).length(), 0.05);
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
    setShifts(id, shifts) {
      if (this.modules[id]) this.modules[id].shifts = shifts || null;
      this.dirty = true;
    }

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
        const it = mod.goesWith && this.items[mod.goesWith[name]];  // fastened to an item: it goes where the item goes
        if (it) out[name] = this.placed(mod).clone().invert().multiply(it.mesh.matrix).multiply(it.rest.clone().invert()).multiply(this.placed(mod)).multiply(out[name]);
        return out[name];
      };
      mod.data.bodies.forEach((b) => visit(b.name, 0));
      return out;
    }

    // The bodies of a module as they stand, each with the joints that move it, and those of them that move.
    standing(mod, poses) {
      const moves = this.moving[mod.id] || {}, groups = {}, at = this.placed(mod), o = new THREE.Vector3();
      const rides = {};  // by body: the joints that move it, from the frame up, and whether one of them moves now
      const chain = (name) => {
        if (rides[name]) return rides[name];
        const r = rides[name] = { by: [], now: false }, j = mod.data.joints.filter((x) => x.child === name)[0];
        if (!j) return r;
        const up = chain(j.parent), mine = [j.name, (j.mimic || {}).joint].filter((n) => n in moves);
        r.by = mine.length ? up.by.concat(j.name) : up.by;
        r.now = up.now || mine.some((n) => moves[n]);
        return r;
      };
      const drawn = Object.keys(mod.bodies).filter((name) => { const b = mod.bodies[name]; return b.group.visible && !b.standin && !b.ghost && !b.sample && b.mesh.geometry.index; });
      drawn.forEach((name) => {
        const own = mod.bodies[name].of || name, g = groups[own] = groups[own] || Object.assign({ box: new THREE.Box3(), parts: [] }, chain(own));
        g.box.union(mod.bodies[name].mesh.geometry.boundingBox);
        g.parts.push(name);
        if (g.now) this.going.add(mod.id + "/" + name);
        g.pose = g.pose || at.clone().multiply(poses[name] || new THREE.Matrix4());
      });
      const large = mod.local.getSize(o).length() / 10, movers = Object.values(groups).filter((g) => g.by.length && g.box.getSize(o).length() > large);
      movers.forEach((g) => {
        g.points = [0, 1, 2, 3, 4, 5, 6, 7].map((i) => new THREE.Vector3(i & 1 ? 0.75 : 0.25, i & 2 ? 0.75 : 0.25, i & 4 ? 0.75 : 0.25)
          .multiply(g.box.getSize(o)).add(g.box.min).applyMatrix4(g.pose));
      });
      return { mod: mod, groups: groups, movers: movers };
    }
    // The covers of a module: from where it is looked at, the wide pieces (a panel, a hood; not a beam or a motor) that hide half of something
    // that moves, in it or behind it. A door or a guard, on which nothing rides but its own rollers and latches (less than a tenth as wide), is one
    // too and stays solid while it moves itself. A robot is none.
    covers(mod, groups, movers) {
      if (mod.owner !== mod.id) return [];
      const out = [], all = Object.values(groups), o = new THREE.Vector3(), eye = new THREE.Vector3();
      const sides = (box) => box.getSize(o).toArray().sort((a, b) => b - a), face = (box) => sides(box)[0] * sides(box)[1], wide = face(mod.local) / 10;
      Object.keys(groups).forEach((own) => {
        const g = groups[own], last = g.by[g.by.length - 1];
        if (g.now || (last && (this.loaded.has(mod.id + "/" + own) || all.some((x) => x.by.length > g.by.length && x.by.indexOf(last) >= 0 && sides(x.box)[1] > sides(g.box)[1] / 10)))) return;
        const inv = g.pose.clone().invert();
        eye.copy(this.camera.position).applyMatrix4(inv);
        movers.filter((m) => m !== g).forEach((m) => {
          const seen = m.points.map((p) => { const from = p.clone().applyMatrix4(inv), to = eye.clone().sub(from); return { from: from, to: to, ray: new THREE.Ray(from, to.clone().normalize()) }; });
          g.parts.forEach((name) => {
            const b = mod.bodies[name], geo = b.mesh.geometry, hidden = [];
            if (face(geo.boundingBox) < wide || seen.filter((x) => x.ray.intersectsBox(geo.boundingBox)).length < 4) return;
            if (!b.pieces) b.pieces = pieces(geo);
            seen.forEach((x) => b.pieces.forEach((piece, n) => {
              if (face(piece.box) > wide && x.ray.intersectsBox(piece.box) && meets(geo, piece, x.from, x.to, 1)) hidden[n] = (hidden[n] || 0) + 1;
            }));
            hidden.forEach((k, n) => { if (k >= 4) out.push(mod.id + "/" + name + "/" + n); });
          });
        });
      });
      return out;
    }
    seeInside() {
      if (!this.renderer) return;
      const now = performance.now();
      if (now - (this.looked || 0) < 120) {
        if (!this.lookLater) this.lookLater = setTimeout(() => { this.lookLater = null; this.seeInside(); }, 130);
        return;
      }
      this.looked = now;
      this.going = new Set();  // what moves now
      const open = new Set(), o = new THREE.Vector3(), d = new THREE.Vector3(), inv = new THREE.Matrix4();
      const points = Object.values(this.items).filter((it) => it.mesh.visible).map((it) => it.middle.clone().applyMatrix4(it.mesh.matrix));
      const poses_ = {}, stood = Object.values(this.modules).map((mod) => { poses_[mod.id] = this.poses(mod); return this.moving ? this.standing(mod, poses_[mod.id]) : null; }).filter(Boolean);
      const movers = [].concat(...stood.map((x) => x.movers));
      const from = this.camera.position.toArray().map((x) => x.toFixed(3)).join();
      if (from !== this.from) { this.from = from; this.kept = new Set(); }  // a cover once seen through stays so until it is looked at from elsewhere
      stood.forEach((x) => this.covers(x.mod, x.groups, movers).forEach((k) => this.kept.add(k)));
      this.kept.forEach((k) => { if (!this.going.has(k.slice(0, k.lastIndexOf("/")))) open.add(k); });
      Object.values(this.modules).forEach((mod) => {
        const near = points.filter((p) => mod.box.distanceToPoint(p) < 0.1), poses = poses_[mod.id];
        if (!near.length) return;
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
      const key = Array.from(open).sort().join(" ") + "|" + Array.from(this.going).sort().join(" ");
      if (key === (this.openKey || "")) return;
      this.openKey = key;
      Object.values(this.modules).forEach((mod) => Object.keys(mod.bodies).forEach((name) => {
        const b = mod.bodies[name], g = b.mesh.geometry;
        if (!b.pieces) return;
        const clear = b.pieces.map((_, n) => open.has(mod.id + "/" + name + "/" + n));
        g.clearGroups();
        if (!clear.some(Boolean)) { b.mesh.material = b.material; return; }
        if (!b.clear) { b.clear = b.material.clone(); b.clear.transparent = true; b.clear.depthWrite = false; }
        b.pieces.forEach((piece, n) => {
          const last = g.groups[g.groups.length - 1], which = clear[n] ? 1 : 0;
          if (last && last.materialIndex === which && last.start + last.count === piece.start) last.count += piece.count;
          else g.addGroup(piece.start, piece.count, which);
        });
        b.mesh.material = [b.material, b.clear];
      }));
      this._paint();
    }

    emphasise(change) {
      Object.assign(this.state, change);
      this._paint();
    }
    _shown(it) { return !it.absent && !(this.state.active && this.options.alone && it.module !== this.state.active); }
    _paint() {
      const s = this.state;
      const keys = (list) => (list && list.length ? new Set(list.map((f) => f.module + "/" + (f.body || "*"))) : null);
      const among = (set, mod, name) => !!set && [name, mod.bodies[name].of, "*"].some((k) => set.has(mod.id + "/" + k));
      const drives = keys(s.drives), focus = keys(s.focus) || (s.bad || s.items ? null : drives), bad = keys(s.bad), marked = s.items && s.items.length ? s.items : null;
      const has = (ids, id) => [].concat(ids || []).indexOf(id) >= 0;
      const MARK = s.mark === "unknown" ? 0xe8590c : s.mark === "pass" ? 0x2f9e44 : 0xe0202a;
      const gone = s.hide && s.hide.length ? new Set(s.hide.map((f) => f.module + "/" + f.body)) : null;
      Object.values(this.modules).forEach((mod) => Object.keys(mod.bodies).forEach((name) => {
        const b = mod.bodies[name], m = b.material, key = mod.id + "/" + name;
        const red = among(bad, mod, name), on = among(focus, mod, name) || b.standin;
        const away = s.active && s.active !== mod.owner, picked = s.pick && s.pick.module === mod.id && s.pick.body === name;
        const dim = !red && (((focus || bad || marked) && !on) || away || mod.boxed || b.ghost || b.standin);
        b.group.visible = !(away && this.options.alone) && !(b.standin && (b.only || []).indexOf(s.show) < 0 && !among(drives, mod, name)) && !(gone && gone.has(key));
        const goes = !focus && !bad && !marked && this.going && this.going.has(key);
        m.color.setHex(red ? MARK : on || picked || goes ? BLUE : b.sample && this.options.samples ? SAMPLE : has(s.warn, mod.owner) ? 0xf2a3a7 : has(s.tint, mod.owner) ? 0x9db8f2
          : this.options.palette ? b.tone : BODY);
        m.transparent = !!dim || (red && !!marked);
        m.opacity = red && marked ? 0.45 : !dim ? 1 : away ? 0.12 : b.standin ? 0.45 : b.ghost ? 0.35 : mod.boxed ? 0.3 : 0.22;
        m.depthWrite = !dim && !(red && marked);
        const hover = s.hover && s.hover.module === mod.id && (!s.hover.body || s.hover.body === name);
        m.emissive.setHex(hover ? 0x1c2430 : 0x000000);
        m.needsUpdate = true;
        if (b.clear) {
          b.clear.color.copy(m.color);
          b.clear.emissive.copy(m.emissive);
          b.clear.opacity = Math.min(m.opacity, 0.1);
        }
      }));
      Object.keys(this.items).forEach((id) => {
        const it = this.items[id], hot = !!marked && marked.indexOf(id) >= 0;
        const away = s.active && it.module && s.active !== it.module, dim = !hot && (away || it.ghost || !!marked || !!bad);
        it.mesh.visible = this._shown(it);
        it.material.color.setHex(it.warn ? 0xe0202a : hot ? MARK : SAMPLE);
        it.material.transparent = !!dim;
        it.material.opacity = !dim ? 1 : away ? 0.12 : it.ghost ? 0.5 : 0.3;
        it.material.depthWrite = !dim;
        it.material.needsUpdate = true;
      });
      this.floor.visible = this.reach.visible = !(s.active && this.options.alone);
      this.dirty = true;
    }

    setTags(tags, onClick) {
      this.tags = tags || [];
      this.onTag = onClick;
      this._overlay();
    }
    setLabels(on) {
      this.labels = !!on && this.options.labels !== false;
      this._overlay();
    }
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
        const box = mod.box.clone();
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
        const body = mod.bodies[tag.body], box = body && body.mesh.geometry.boundingBox, c = box && box.getCenter(new THREE.Vector3());
        this.pins.push(box ? { node: node, part: true, rides: body.group, at: c.setZ(box.max.z) }
          : { node: node, part: true, at: new THREE.Vector3(tag.position[0], tag.position[1], tag.position[2]).applyMatrix4(mod.pose) });
      });
      this.markers.forEach((mk) => {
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

    frame(id, jump) {
      this.framedId = id || null;
      this.held = false;
      const box = new THREE.Box3();
      if (id && this.modules[id]) Object.values(this.modules).forEach((mod) => { if (mod.owner === id) box.union(mod.box); });
      else {
        Object.values(this.modules).forEach((mod) => box.union(mod.box));
        this.floor.children.forEach((c) => box.expandByObject(c));
      }
      this._frameBox(box, jump, false, id && this.modules[id] ? id : null);
    }
    _side(id) {  // of the four corners to look from, the one from which the room and the other modules hide the least of what is shown; what moves counts twice
      const solids = this.floor.children.filter((c) => "solid" in c.userData).map((c) => new THREE.Box3().setFromObject(c));
      const mods = Object.values(this.modules), shown = mods.filter((m) => (!id || m.owner === id) && !m.box.isEmpty());
      const counts = (m) => (m.data.joints.some((j) => j.type !== "fixed") ? 2 : 1);
      const hidden = (dir) => shown.reduce((n, m) => {
        const others = solids.concat(mods.filter((o) => o.owner !== m.owner).map((o) => o.box)), way = new THREE.Vector3(...dir).normalize();
        for (let i = 0; i < 27; i++) {
          const at = new THREE.Vector3(i % 3, Math.floor(i / 3) % 3, Math.floor(i / 9)).multiplyScalar(0.4).addScalar(0.1);
          const ray = new THREE.Ray(m.box.getSize(new THREE.Vector3()).multiply(at).add(m.box.min), way);
          if (others.some((b) => ray.intersectsBox(b))) n += counts(m);
        }
        return n;
      }, 0);
      let least = hidden(VIEW_DIR) - 2.7 * shown.reduce((n, m) => n + counts(m), 0), best = VIEW_DIR; // the usual side stays unless another shows a tenth more
      [[-1, 1], [1, -1], [-1, -1]].forEach(([x, y]) => {
        const dir = [VIEW_DIR[0] * x, VIEW_DIR[1] * y, VIEW_DIR[2]], n = hidden(dir);
        if (n < least) { least = n; best = dir; }
      });
      return best;
    }
    focusOn(point, reach, module) {
      const mod = module && this.modules[module], at = new THREE.Vector3(point[0], point[1], point[2]);
      if (mod) at.applyMatrix4(mod.pose);
      this.held = true;
      this._frameBox(new THREE.Box3().setFromCenterAndSize(at, new THREE.Vector3(1, 1, 1).multiplyScalar(2 * (reach || 0.15))), false, true, mod ? mod.owner : null);
    }
    _frameBox(box, jump, near, id) {
      if (box.isEmpty()) return;
      const centre = box.getCenter(new THREE.Vector3());
      const size = Math.max(box.getSize(new THREE.Vector3()).length(), 1e-3);
      const dir = this.options.dir || this._side(id);
      const back = new THREE.Vector3(dir[0], dir[1], dir[2]).normalize(), forward = back.clone().negate();
      const side = new THREE.Vector3().crossVectors(forward, this.camera.up).normalize(), up = new THREE.Vector3().crossVectors(side, forward);
      const tanV = Math.tan(this.camera.fov * Math.PI / 360), tanH = tanV * this.camera.aspect;
      let distance = 0;
      for (let i = 0; i < 8; i++) {
        const r = new THREE.Vector3(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z).sub(centre);
        distance = Math.max(distance, Math.abs(r.dot(side)) / tanH - r.dot(forward), Math.abs(r.dot(up)) / tanV - r.dot(forward));
      }
      const position = centre.clone().addScaledVector(back, distance * 1.12 / (this.options.zoom || 1));
      if (!near) {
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

    _render() {
      const stood = {};
      Object.values(this.modules).forEach((mod) => {
        const poses = stood[mod.id] = this.poses(mod), at = this.placed(mod);
        Object.keys(mod.bodies).forEach((name) => {
          const g = mod.bodies[name].group;
          g.matrix.multiplyMatrices(at, poses[name] || new THREE.Matrix4());
          g.matrixWorldNeedsUpdate = true;
        });
      });
      this._bend(stood);
      this.routes.children.forEach((c) => {
        if (!c.userData.mod) return;
        const m = this.placed(c.userData.mod);
        c.position.setFromMatrixPosition(m);
        if (c.userData.end) c.position.copy(c.userData.at).applyMatrix4(m);
        else c.quaternion.setFromRotationMatrix(m);
      });
      this.renderer.render(this.scene, this.camera);
      if (this.afterRender) this.afterRender();
      const w = this.host.clientWidth, h = this.host.clientHeight;
      const taken = [];
      (this.pins || []).forEach((pin) => {
        const p = (pin.rides ? pin.at.clone().applyMatrix4(pin.rides.matrix) : pin.at.clone()).project(this.camera), x = (p.x + 1) / 2 * w, y = (1 - p.y) / 2 * h - 6;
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
      if ((first || !this.held) && this.framedId !== undefined) this.frame(this.framedId, true);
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
      const local = hit.point.clone().applyMatrix4(mod.pose.clone().invert());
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
      // A drag that starts on a label or a mark turns the view as well; a press stays with the label.
      let held = null;
      if (this.overlay) {
        this.overlay.addEventListener("pointerdown", (e) => { held = e.button === 0 ? e : null; });
        this.overlay.addEventListener("pointermove", (e) => {
          if (!held || !e.buttons || Math.abs(e.clientX - held.clientX) + Math.abs(e.clientY - held.clientY) <= 4) return;
          const from = held;
          held = null;
          el.dispatchEvent(new PointerEvent("pointerdown", from));
        });
      }
    }
  }

  class Replay {
    constructor(stage, workflow) {
      this.stage = stage;
      this.tracks = workflow.tracks || {};
      this.made = workflow.made || {};
      this.arms = {};
      (workflow.arms || (workflow.arm ? [workflow.arm] : [])).forEach((arm) => {
        if ((arm.frames || []).length) this.arms[arm.module] = Object.assign({ id: arm.module + "/arm" }, arm);
      });
      this.grips = (workflow.carries || []).slice().sort((a, b) => a.t0 - b.t0);
      let t = 0;
      this.steps = (workflow.steps || []).map((s) => {
        const t0 = typeof s.start_s === "number" ? s.start_s : t;
        t = t0 + (s.seconds || 0);
        return Object.assign({}, s, { t0: t0, t1: t });
      });
      this.total = workflow.seconds || t;
      this.moves = [];
      this.steps.forEach((s) => {
        (s.moves || []).forEach((m) => this.moves.push(Object.assign({}, m,
          { t0: s.t0 + (m.start_s || 0), dt: m.seconds || s.seconds || 1 })));
      });
      this.moves.sort((x, y) => x.t0 - y.t0);
      stage.loaded = new Set([].concat(...Object.values(this.tracks)).map((r) => (r.on || {}).module + "/" + (r.on || {}).body));
    }
    heldAt(t) {
      return this.grips.filter((c) => t >= c.t0 && (c.t1 == null || t < c.t1));
    }
    armAt(t, arm) {
      const f = arm.frames, out = {};
      let lo = 0, hi = f.length - 1;
      while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (f[mid][0] <= t) lo = mid; else hi = mid; }
      const a = f[lo], b = f[hi], x = b[0] > a[0] ? Math.min(Math.max((t - a[0]) / (b[0] - a[0]), 0), 1) : 0;
      arm.joints.forEach((name, k) => { out[name] = a[k + 1] + (b[k + 1] - a[k + 1]) * x; });
      return out;
    }
    jointsAt(t) {
      const out = {}, seen = {};
      this.moves.forEach((m) => {
        const mod = this.stage.modules[m.module], key = m.module + "/" + m.joint;
        if (!mod || !(m.joint in mod.values)) return;
        const mine = out[m.module] = out[m.module] || {};
        if (m.wave) {
          const tau = t - m.t0, ramp = m.wave.ramp_s || 0, env = ramp > 0 ? Math.min(1, tau / ramp, (m.dt - tau) / ramp) : 1;
          if (tau > 0 && tau < m.dt) mine[m.joint] = (mine[m.joint] || 0) + (m.wave.amplitude || 0) * env
            * Math.sin(2 * Math.PI * (m.wave.frequency_hz || 1) * tau + (m.wave.phase_deg || 0) * Math.PI / 180);
          return;
        }
        const from = typeof m.from === "number" ? m.from : mine[m.joint] || 0;
        if (!seen[key]) mine[m.joint] = from;
        seen[key] = true;
        const x = ease((t - m.t0) / m.dt);
        if (x > 0) mine[m.joint] = from + (m.to - from) * x;
      });
      Object.values(this.stage.modules).forEach((mod) => {
        const lead = mod.follow && out[mod.follow];
        if (lead) ["floor_x", "floor_y", "floor_yaw"].forEach((k) => { if (k in lead) (out[mod.id] = out[mod.id] || {})[k] = lead[k]; });
      });
      return out;
    }
    shiftsAt(t) {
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
    at(t) {
      if (!this.now || this.now.t !== t) this.now = { t: t, joints: this.jointsAt(t), shifts: this.shiftsAt(t) };
      return this.now;
    }
    frameOf(on, t) {
      const stage = this.stage, arm = on.arm !== undefined ? this.arms[on.arm] || Object.values(this.arms)[0] || {} : null;
      const id = arm ? arm.id : on.module, mod = stage.modules[id];
      if (on.item) return this.itemAt(on.item, t, (on.depth || 0) + 1);
      if (!mod) return new THREE.Matrix4();
      const keep = [mod.values, mod.shifts];
      mod.values = Object.assign(zeros(keep[0]), this.at(t).joints[id] || {}, arm ? this.armAt(t, arm) : {});
      mod.shifts = arm ? null : this.at(t).shifts[id] || null;
      const m = stage.bodyMatrix(id, on.body);
      mod.values = keep[0];
      mod.shifts = keep[1];
      return m;
    }
    itemAt(id, t, depth) {
      const rows = this.tracks[id], it = this.stage.items[id];
      if (!rows || !rows.length || depth > 8) return it ? it.rest.clone() : new THREE.Matrix4();
      let e = rows[0];
      rows.forEach((r) => { if (r.t <= t) e = r; });
      const on = Object.assign({ depth: depth || 0 }, e.on || {});
      if (!e.inv) e.inv = this.frameOf(on, e.t).invert().multiply(fromRows(e.pose));
      return this.frameOf(on, Math.max(t, e.t)).multiply(e.inv);
    }
    place(t) {
      Object.keys(this.stage.items).forEach((id) => this.stage.setItem(id, this.tracks[id] ? this.itemAt(id, t, 0) : null, t < this.made[id]));
      Object.values(this.arms).forEach((arm) => this.stage.setValues(arm.id, this.armAt(t, arm)));
    }
    quiet(min) {
      const busy = [], arms = Object.values(this.arms);
      this.moves.forEach((m) => busy.push([m.t0, m.t0 + m.dt]));
      arms.forEach((a) => a.frames.forEach((f, i) => {
        const g = a.frames[i + 1];
        if (g && f.some((v, k) => k > 0 && Math.abs(v - g[k]) > 1e-6)) busy.push([f[0], g[0]]);
      }));
      Object.values(this.tracks).forEach((rows) => rows.forEach((r) => busy.push([r.t, r.t])));
      this.grips.forEach((c) => [c.t0, c.t1].forEach((x) => { if (typeof x === "number") busy.push([x, x]); }));
      busy.sort((a, b) => a[0] - b[0]);
      const out = [];
      let end = 0;
      busy.forEach((b) => { if (b[0] - end >= min) out.push([end, b[0]]); end = Math.max(end, b[1]); });
      if (this.total - end >= min) out.push([end, this.total]);
      return out;
    }
    stepAt(t) {
      for (let i = 0; i < this.steps.length; i++) if (t < this.steps[i].t1) return i;
      for (let i = this.steps.length - 1; i >= 0; i--) if (this.steps[i].t1 > this.steps[i].t0) return i;
      return this.steps.length - 1;
    }
    apply(t) {
      const stage = this.stage, values = this.at(t).joints, shifts = this.at(t).shifts;
      stage.resetValues();
      Object.keys(values).forEach((id) => stage.setValues(id, values[id]));
      Object.keys(shifts).forEach((id) => stage.setShifts(id, shifts[id]));
      this.place(t);
      stage.moving = {};
      this.moves.forEach((m) => {
        const now = t >= m.t0 && t < m.t0 + m.dt, mine = stage.moving[m.module] = stage.moving[m.module] || {};
        if (m.joint) mine[m.joint] = mine[m.joint] || now;
      });
      Object.values(this.arms).forEach((arm) => { stage.moving[arm.id] = Object.fromEntries(arm.joints.map((name) => [name, false])); });  // an arm moves too, in its own colour
      stage.seeInside();
      stage.dirty = true;
    }
  }

  window.SHAPE_UI = { Stage3D: Stage3D, Replay: Replay, loadReview: loadReview, available: !!(THREE && THREE.OrbitControls) };
})();
