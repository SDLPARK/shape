"""3D view: a line whose ends move apart bends between what holds it, and so do its solid and its jacket in the CAD; a door that hides what moves is
seen through (needs node)."""
import importlib.util
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
VIEW = (ROOT / "ui" / "web" / "scene3d.js").read_text(encoding="utf-8")
MATHS = VIEW[VIEW.index("  // The share w of a motion"):VIEW.index("  function meets(")]
COVERS = VIEW[VIEW.index("  function pieces("):VIEW.index("  class Stage3D")] + "class Look {\n" + VIEW[VIEW.index("    covers(mod, "):VIEW.index("    seeInside() {")] + "}\nreturn Look;"
WAYS = VIEW[VIEW.index("    // A line whose ends move apart bends"):VIEW.index("    selectRoute(id) {")]
POSES = VIEW[VIEW.index("    placed(mod) {"):VIEW.index("    addReach(")] + VIEW[VIEW.index("    poses(mod) {"):VIEW.index("    // The bodies of a module as they stand")]
JS = r"""
const Tie = new Function("THREE", "const jointMatrix = () => new THREE.Matrix4();\nreturn class {\n" + POSES + "}")(THREE);
const [share, between, View, measured, lies] = new Function("THREE", MATHS + "\nclass View { constructor() { this.bends = []; }\n" + WAYS + "}\nreturn [share, between, View, measured, lies];")(THREE);
const at = (m, p) => new THREE.Vector3(...p).applyMatrix4(m).toArray().map((x) => Math.round(x * 1e4) / 1e4);
const go = (x, y, z) => new THREE.Matrix4().makeTranslation(x, y, z), still = new THREE.Matrix4();
const turn = go(1, 0, 0).multiply(new THREE.Matrix4().makeRotationZ(Math.PI / 2)).multiply(go(-1, 0, 0));  // a quarter turn about x = 1
// a plate and a long thin box (the jacket) drawn as one body, and a line inside the jacket whose far end is on the slide
const merge = (gs) => { const pos = [], idx = []; gs.forEach((g) => { const n = pos.length / 3; pos.push(...g.attributes.position.array); idx.push(...Array.from(g.index.array, (i) => i + n)); });
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setIndex(idx); g.computeBoundingBox(); return g; };
const jacket = new THREE.BoxGeometry(1, 0.02, 0.02, 4, 1, 1); jacket.translate(0.5, 0, 0);
const next = new THREE.BoxGeometry(0.5, 0.02, 0.02); next.translate(-0.25, 0, 0);  // the line before it touches its end
const plate = new THREE.BoxGeometry(2, 2, 0.1); plate.translate(0, 0, -0.5);
const slide = new THREE.BoxGeometry(0.1, 0.1, 0.1);
slide.computeBoundingBox();
const base = merge([plate, jacket, next]), n = plate.attributes.position.count, mod = { id: "M01", bodies: { base: { mesh: { geometry: base } }, slide: { mesh: { geometry: slide } } } };
const pts = [new THREE.Vector3(0, 0, 0), new THREE.Vector3(1, 0, 0)], tube = new THREE.TubeGeometry(new THREE.LineCurve3(...pts), 10, 0.005, 8, false);
const ends = pts.map((p) => ({ userData: { home: p.clone(), at: p.clone() } })), view = new View();
view._follows(mod, { holds: [[0, null], [1, "slide"]], with: [["Jacket", null, [[0, -0.01, -0.01], [1, 0.01, 0.01]]]] }, { g: tube, at: (i) => Math.floor(i / 9) / 10, ends: ends }, pts);
const span = (g, from, to, keep) => { const p = g.attributes.position.array, out = []; for (let i = from; i < to; i++) if (keep(g.userData.rest[3 * i])) out.push(p[3 * i + 2] - g.userData.rest[3 * i + 2]); return [Math.min(...out), Math.max(...out)].map((x) => Math.round(x * 1e4) / 1e4); };
const told = () => ({ tube: [0, 0.5, 1].map((x) => span(tube, 0, 99, (r) => Math.abs(r - x) < 1e-4)), jacket: [0, 0.5, 1].map((x) => span(base, n, n + jacket.attributes.position.count, (r) => Math.abs(r - x) < 1e-4)),
  next: span(base, n, base.attributes.position.count, (r) => r < -0.4), plate: span(base, 0, n, () => true), ends: ends.map((e) => Math.round(e.userData.at.z * 1e4) / 1e4) });
view._bend({ M01: { base: still, slide: go(0, 0, 0.2) } });
const moved = told();
view._bend({ M01: { base: go(0, 0, 0.1), slide: go(0, 0, 0.1) } });  // the body carries its jacket itself: in its own frame nothing bends
const carried = told();
view._bend({ M01: { base: still, slide: still } });
// a door before a slide, and what rides on the door: rollers as wide as w
const Look = new Function("THREE", COVERS)(THREE), look = new Look();
look.camera = { position: new THREE.Vector3(0, -5, 0) };
look.loaded = new Set();
const hides = (w, owner) => {
  const box = (x, y, z, at) => { const g = new THREE.BoxGeometry(x, y, z); g.translate(...at); g.computeBoundingBox(); return g; };
  const group = (g, by) => ({ by: by, now: false, box: g.boundingBox, parts: [by[by.length - 1]], pose: new THREE.Matrix4() });
  const door = box(2, 0.02, 1, [0, -1, 0]), roller = box(w, w, w, [0, -1.1, 0.5]), slide = box(0.4, 0.4, 0.4, [0, 0, 0]), mover = group(slide, ["slide"]);
  mover.points = [0, 1, 2, 3, 4, 5, 6, 7].map((i) => new THREE.Vector3(i & 1 ? 0.1 : -0.1, i & 2 ? 0.1 : -0.1, i & 4 ? 0.1 : -0.1));
  const parts = { access: door, roll: roller, slide: slide }, bodies = Object.fromEntries(Object.entries(parts).map(([k, g]) => [k, { mesh: { geometry: g } }]));
  return look.covers({ id: "M05", owner: owner, local: new THREE.Box3(new THREE.Vector3(-1, -1.2, -0.5), new THREE.Vector3(1, 0.2, 0.5)), bodies: bodies },
    { access: group(door, ["access"]), roll: group(roller, ["access", "roll"]), slide: mover }, [mover]);
};
// a cap that is taken to another place, and the tube on it: a body of a module that stands elsewhere, and a part drawn on that body
const tie = new Tie(), cap = new THREE.Matrix4().multiplyMatrices(go(0.5, 0.2, 0.3), new THREE.Matrix4());
tie.items = { I01: { rest: cap, mesh: { matrix: cap.clone() } } };
const port = { id: "M01", pose: go(1, 0, 0).multiply(new THREE.Matrix4().makeRotationZ(Math.PI / 2)), values: {}, goesWith: { with_S01: "I01" },
  data: { joints: [{ name: "with_S01", type: "fixed", parent: "base", child: "with_S01" }], bodies: [{ name: "base" }, { name: "with_S01" }, { name: "tube", support: "with_S01" }] } };
const seen = () => Object.values(tie.poses(port)).map((m) => at(port.pose.clone().multiply(m).multiply(port.pose.clone().invert()), [0.5, 0.2, 0.4]));
const tied = [seen()];
tie.items.I01.mesh.matrix = go(0.7, 0.2, 0.35);
tied.push(seen());
const hose = measured(HOSE.path.map((p) => new THREE.Vector3(...p))), bow = lies(hose, [[0, still], [HOSE.long, go(...HOSE.move)]]);
console.log(JSON.stringify({ hose: HOSE.at.map((s) => bow(s).elements), tied: tied, hides: [hides(0.03, "M05"), hides(0.3, "M05"), hides(0.03, "M02")], slide: at(share(go(0.2, 0, 0), 0.25), [1, 1, 1]), half: at(share(turn, 0.5), [2, 0, 0]), whole: at(share(turn, 1), [2, 0, 3]), back: at(share(turn.clone().invert(), 0.5), [2, 0, 0]),
  first: at(between([[0, still], [0.2, still], [1, turn]], 0.1), [2, 0, 0]), last: at(between([[0, still], [0.2, still], [1, turn]], 1), [2, 0, 0]), past: at(between([[0, still], [1, turn]], 1.01), [2, 0, 0]),
  moved: moved, carried: carried, rest: told() }));
"""
node = shutil.which("node")
if not node:
    print("SKIP node is not on this computer")
    print(json.dumps({"passed": 0, "total": 0}))
    sys.exit(0)
three = ROOT / "3_sim" / "src" / "cadtwin" / "rigid" / "review_assets" / "three.min.js"
spec = importlib.util.spec_from_file_location("isaac_motion", ROOT / "3_sim" / "simulator" / "isaac_motion.py")
film = importlib.util.module_from_spec(spec)
spec.loader.exec_module(film)
path = [[0.05 * (1 - math.cos(a)), 0.02 * a, 0.05 * a + 0.03 * math.sin(a)] for a in (0.1 * i for i in range(32))]
line = film.measured(np.array(path))
HOSE = {"path": path, "long": float(line[0][-1]), "move": [-0.06, 0.02, -0.05], "at": [0.0, 0.03, 0.08, 0.12, 0.15]}
end = np.eye(4)
end[:3, 3] = HOSE["move"]
bow = film.lies(line, [(0.0, np.eye(4)), (HOSE["long"], end)])
done = subprocess.run([node, "-"], input=f"const HOSE = {json.dumps(HOSE)};\nglobalThis.window = globalThis;\nconst THREE = require({json.dumps(str(three))}), MATHS = {json.dumps(MATHS)}, COVERS = {json.dumps(COVERS)}, WAYS = {json.dumps(WAYS)}, POSES = {json.dumps(POSES)};\n{JS}",
                      capture_output=True, text=True, encoding="utf-8")
if done.returncode:
    sys.exit(done.stderr[-2000:])
got = json.loads(done.stdout)
half = 1 + 0.5 ** 0.5
flat = {"tube": [[0, 0]] * 3, "jacket": [[0, 0]] * 3, "next": [0, 0], "plate": [0, 0], "ends": [0, 0]}
near = lambda a, b: all(np.allclose(a[k], b[k], atol=1e-3) for k in b)  # noqa: E731  # a section of the line turns a little with it
checks = {
    "a hose lies in the view as it does in the Isaac film": np.allclose([np.reshape(m, (4, 4)).T for m in got["hose"]], [bow(s) for s in HOSE["at"]], atol=2e-3)
    and not np.allclose(bow(0.08)[:3, 3], film.between([(0.0, np.eye(4)), (HOSE["long"], end)], 0.08)[:3, 3], atol=2e-3),
    "a share of a slide is that part of the way": got["slide"] == [1.05, 1, 1],
    "a share of a turn is that part of the angle about its own axis, either way round": got["half"] == [round(half, 4), round(half - 1, 4), 0] and got["whole"] == [1, 1, 3]
    and got["back"] == [round(half, 4), round(1 - half, 4), 0],
    "a line stays where both holds stay and goes with the last hold at its end": got["first"] == [2, 0, 0] and got["last"] == got["past"] == [1, 1, 0],
    "the line and its jacket stay at the end that stays, go with the slide at the other and half the way between; the plate and the next line of the same body stay":
    near(got["moved"], {"tube": [[0, 0], [0.1, 0.1], [0.2, 0.2]], "jacket": [[0, 0], [0.1, 0.1], [0.2, 0.2]], "next": [0, 0], "plate": [0, 0], "ends": [0, 0.2]}),
    "a jacket on a body that moves is bent in the frame of that body": near(got["carried"], {"jacket": [[-0.1, -0.1], [-0.05, -0.05], [0, 0]], "plate": [0, 0]}),
    "back at rest everything is as drawn": got["rest"] == flat,
    "what is fastened to an item, and the parts drawn on that body, go where the item goes; the module stays": got["tied"] == [
        [[0.5, 0.2, 0.4]] * 3, [[0.5, 0.2, 0.4], [0.7, 0.2, 0.45], [0.7, 0.2, 0.45]]],
    "a door with its own rollers is seen through where it hides what moves; one that carries something wide, and a robot, are not": got["hides"] == [["M05/access/0"], [], []],
}
for name, good in checks.items():
    print("ok  " if good else "FAIL", name)
print(json.dumps({"passed": sum(checks.values()), "total": len(checks)}))
if not all(checks.values()):
    sys.exit(json.dumps(got))
