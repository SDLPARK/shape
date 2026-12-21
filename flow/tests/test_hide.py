"""System view: a model is drawn as the parts of its CAD, so that each can be hidden, only when both files tell the same shape (needs node)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VIEW = (ROOT / "ui" / "web" / "views3d.js").read_text(encoding="utf-8")
CODE = VIEW[VIEW.index("  function asParts("):VIEW.index("  const hideButton = (")]
JS = r"""
const box = (lo, hi) => ({ lo: lo, hi: hi });
const page = { CADTWIN_KINEMATICS: { geometry: (T, v) => ({ boundingBox: new T.Box3(new T.Vector3(...v.lo), new T.Vector3(...v.hi)) }) } };
const asParts = new Function("window", "THREE", CODE + "\nreturn asParts;")(page, THREE);
const review = { joints: ["J"], bodies: [{ name: "base", default: true, visual: box([0, 0, 0], [2, 2, 2]) }, { name: "lid", detachable: true, visual: box([0, 0, 2], [2, 2, 3]) }, { name: "tcp" }] };
const part = (name, lo, hi) => ({ name: name, visual: box(lo, hi) });
const meshes = [part("Floor", [0, 0, 0], [2, 2, 1]), part("Wall", [0, 0, 1], [2, 1, 2]), part("Lid", [0, 0, 2], [2, 2, 3]), part("Bench", [-9, -9, -9], [9, 9, 9])];
const group = (base, lid) => ({ bodies: [{ name: "base", parts: base }, { name: "lid", parts: lid }], excluded: ["M01/Bench"] });
const told = (r) => r.bodies.map((b) => [b.name, b.part || null, b.support || null, !!(b.visual || b.geometry), !!b.detachable]);
const good = asParts(review, meshes, group(["M01/Floor", "M01/Wall"], ["M01/Lid"]));
console.log(JSON.stringify({ good: told(good), joints: good.joints, own: review.bodies[0].visual.hi,
  unnamed: told(asParts(review, meshes, group(["M01/Floor", "occ:0:1/0:1:2"], ["M01/Lid"]))),
  lost: asParts(review, meshes, group(["M01/Floor", "M01/Wall"], ["occ:0:1/0:1:3"])) === review,
  moved: asParts(review, meshes.map((p) => (p.name === "Lid" ? part("Lid", [0, 0, 5], [2, 2, 6]) : p)), group(["M01/Floor", "M01/Wall"], ["M01/Lid"])) === review }));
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
    "a moving body with a part that cannot be told leaves the model in its bodies": got["lost"],
    "a CAD that stands elsewhere than the model leaves the model in its bodies": got["moved"],
}
for name, ok in checks.items():
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  got {got}"))
print(json.dumps({"passed": sum(checks.values()), "total": len(checks)}))
sys.exit(sum(checks.values()) != len(checks))
