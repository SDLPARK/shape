"""System view: a model is drawn as the parts of its CAD, so that each can be hidden, only when both files tell the same shape (needs node)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VIEW = (ROOT / "ui" / "web" / "views3d.js").read_text(encoding="utf-8")
CODE = VIEW[VIEW.index("  const partsOfBodies = ("):VIEW.index("  const hideButton = (")]
JS = r"""
const box = (lo, hi) => ({ lo: lo, hi: hi });
const page = { CADTWIN_KINEMATICS: { geometry: (T, v) => ({ boundingBox: new T.Box3(new T.Vector3(...v.lo), new T.Vector3(...v.hi)) }) } };
const files = { "links.json": { index: { bodies: { M01: { base: ["P1", "P2"], lid: ["P3"] } } } }, "trace.json": { parts: [{ id: "P1", name: "Floor" }, { id: "P2", name: "Wall" }, { id: "P3", name: "Lid" }] } };
const A = { readJson: async (f) => { if (!files[f]) throw new Error("404"); return files[f]; } };
const [asParts, partsOfBodies] = new Function("window", "THREE", "A", CODE + "\nreturn [asParts, partsOfBodies];")(page, THREE, A);
const review = { joints: ["J"], bodies: [{ name: "base", default: true, visual: box([0, 0, 0], [2, 2, 2]) }, { name: "lid", detachable: true, visual: box([0, 0, 2], [2, 2, 3]) }, { name: "tcp" }] };
const part = (name, lo, hi) => ({ name: name, visual: box(lo, hi) });
const meshes = [part("Floor", [0, 0, 0], [2, 2, 1]), part("Wall", [0, 0, 1], [2, 1, 2]), part("Lid", [0, 0, 2], [2, 2, 3]), part("Bench", [-9, -9, -9], [9, 9, 9])];
const group = (base, lid) => ({ bodies: [{ name: "base", parts: base }, { name: "lid", parts: lid }], excluded: ["M01/Bench"] });
const told = (r) => r.bodies.map((b) => [b.name, b.part || null, b.support || null, !!(b.visual || b.geometry), !!b.detachable]);
const good = asParts(review, meshes, group(["M01/Floor", "M01/Wall"], ["M01/Lid"]));
partsOfBodies("M01", { trace: "trace.json" }, { package: "package" }).then((linked) => console.log(JSON.stringify({ good: told(good),
  linked: told(asParts(review, meshes.slice(0, 3), linked)), empty: asParts(review, meshes, group(["M01/Floor", "M01/Wall", "M01/Lid"], [])) === review,
  joints: good.joints, own: review.bodies[0].visual.hi,
  unnamed: told(asParts(review, meshes, group(["M01/Floor", "occ:0:1/0:1:2"], ["M01/Lid"]))),
  lost: asParts(review, meshes, group(["M01/Floor", "M01/Wall"], ["occ:0:1/0:1:3"])) === review,
  moved: asParts(review, meshes.map((p) => (p.name === "Lid" ? part("Lid", [0, 0, 5], [2, 2, 6]) : p)), group(["M01/Floor", "M01/Wall"], ["M01/Lid"])) === review,
  wire: told(asParts({ bodies: review.bodies.concat({ name: "lead", flexible: "wire", leaf_names: ["Lead"], visual: box([1, 1, 2], [1, 1, 4]) }) }, meshes.concat(part("Lead", [1, 1, 2], [1, 1, 4])),
    group(["M01/Floor", "M01/Wall"], ["M01/Lid"]))) })));
"""
node = shutil.which("node")
if not node:
    print("SKIP node is not on this computer")
    print(json.dumps({"passed": 0, "total": 0}))
    sys.exit(0)
three = ROOT / "3_sim" / "src" / "cadtwin" / "rigid" / "review_assets" / "three.min.js"
done = subprocess.run([node, "-"], input=f"globalThis.window = globalThis;\nconst THREE = require({json.dumps(str(three))}), CODE = {json.dumps(CODE)};\n{JS}", capture_output=True, text=True, encoding="utf-8", timeout=60)
if done.returncode:
    sys.exit(done.stderr[-2000:])
got = json.loads(done.stdout)
parts = [["base", None, None, False, False], ["base/Floor", "Floor", "base", True, False], ["base/Wall", "Wall", "base", True, False],
         ["lid", None, None, False, True], ["lid/Lid", "Lid", "lid", True, True], ["tcp", None, None, False, False]]
checks = {
    "each part is drawn on its own and moves with its body; a part left out of the model is not drawn": got["good"] == parts and got["joints"] == ["J"] and got["own"] == [2, 2, 2],
    "a part that no body names is of the default body": got["unnamed"] == parts,
    "without the grouping of the package the links of the project tell the parts of each body": got["linked"] == parts,
    "a body that no part is told of leaves the model in its bodies": got["empty"],
    "a moving body with a part that cannot be told leaves the model in its bodies": got["lost"],
    "a CAD that stands elsewhere than the model leaves the model in its bodies": got["moved"],
    "a part that bends is in no body and is drawn on its own": got["wire"] == parts + [["lead", None, None, False, False], ["lead/Lead", "Lead", "lead", True, False]],
}
for name, ok in checks.items():
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  got {got}"))
print(json.dumps({"passed": sum(checks.values()), "total": len(checks)}))
sys.exit(sum(checks.values()) != len(checks))
