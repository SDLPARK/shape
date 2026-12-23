import os as _os; _os.environ.setdefault("SHAPE_REVIEW", "off"); _os.environ.setdefault("SHAPE_KEPT", "off")
import base64
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import numpy as np  # noqa: E402
import trimesh  # noqa: E402

import run as FLOW  # noqa: E402
import system as SY  # noqa: E402

RI, TMP, ok = FLOW.RI, Path(tempfile.mkdtemp(prefix="cadtwin_own_hand_")).resolve(), []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def mesh(*shapes):
    m = trimesh.util.concatenate(shapes)
    m.apply_translation([-0.2, -0.15, 0])  # the CAD has its own origin in the middle of the module
    return {"p": base64.b64encode(m.vertices.astype("<f4").tobytes()).decode(), "i": base64.b64encode(m.faces.astype("<u2").tobytes()).decode(), "it": "u16", "n": len(m.faces)}


def box(lo, hi):
    return trimesh.creation.box(bounds=[lo, hi])


def rod(x, y, r, z0, z1):
    return trimesh.creation.cylinder(radius=r, segment=[[x, y, z0], [x, y, z1]], sections=48)


# One device whose CAD was given: a gantry with a gripper of its own, and a slide that takes a vial through a hole its size, with a clamp on it whose
# lips close round the neck. The vial is drawn in the CAD where it starts.
Z, A, B = 0.05, (0.1, 0.1), (0.3, 0.1)
JOINTS = [("x", "base", "truck", [1, 0, 0], [0, 0.2], None), ("z", "truck", "hand", [0, 0, 1], [-0.08, 0], None), ("grip", "hand", "jaw_l", [1, 0, 0], [0, 0.005], None),
          ("grip_r", "hand", "jaw_r", [-1, 0, 0], [0, 0.005], "grip"), ("feed", "base", "slide", [0, 1, 0], [0, 0.1], None),
          ("clamp", "slide", "pad_l", [0, 1, 0], [0, 0.005], None), ("clamp_r", "slide", "pad_r", [0, -1, 0], [0, 0.005], "clamp")]


def bodies(lip, floor):
    (ax, ay), (bx, by) = A, B
    hole = [box([bx - 0.03, by - 0.03, Z - 0.008], [bx - 0.0102, by + 0.03, Z]), box([bx + 0.0102, by - 0.03, Z - 0.008], [bx + 0.03, by + 0.03, Z]),
            *([box([bx - 0.03, by - 0.03, Z - floor - 0.002], [bx + 0.03, by + 0.03, Z - floor])] if floor else [])]
    pads = [[box([bx - 0.004, by + s * 0.013 - 0.0005 * (s < 0), Z + 0.005], [bx + 0.004, by + s * 0.013 + 0.0005 * (s > 0), Z + 0.03]),
             box([bx - 0.004, min(by + s * lip, by + s * 0.0135), Z + 0.05], [bx + 0.004, max(by + s * lip, by + s * 0.0135), Z + 0.055])] for s in (-1, 1)]
    jaws = [[box([min(ax + s * 0.012, ax + s * 0.016), ay - 0.004, Z + 0.09], [max(ax + s * 0.012, ax + s * 0.016), ay + 0.004, Z + 0.12])] for s in (-1, 1)]
    return {"pad_l": pads[0], "pad_r": pads[1], "jaw_l": jaws[0], "jaw_r": jaws[1], "slide": hole, "hand": [box([ax - 0.02, ay - 0.004, Z + 0.15], [ax + 0.02, ay + 0.004, Z + 0.16])],
            "truck": [box([ax - 0.02, ay - 0.02, 0.3], [ax + 0.02, ay + 0.02, 0.32])], "base": [box([ax - 0.02, ay - 0.02, 0], [ax + 0.02, ay + 0.02, Z])],
            "drawn_vial": [rod(ax, ay, 0.01, Z, Z + 0.045), rod(ax, ay, 0.006, Z + 0.045, Z + 0.06)]}


def pick(op, there):
    return [("x", 0.0 if there else 0.2, op), ("z", -0.08, op), ("grip", 0.002, op), ("z", 0.0, op), ("x", 0.2 if there else 0.0, op), ("z", -0.08, op), ("grip", 0.0, op), ("z", 0.0, op)]


STEPS = [*pick("O01", True), ("clamp", 0.003, "O02"), ("feed", 0.1, "O03"), ("clamp", 0.0, "O04"), ("feed", 0.0, "O05"), *pick("O06", False)]


def seat(sid, at, **more):
    return {"id": sid, "name": sid, "item": "I01", "x": at[0], "y": at[1], "z": Z, "filled": False, **more}


def op(oid, kind, a, b=None):
    return {"id": oid, "step": int(oid[1:]), "kind": kind, "text": oid, "item": "I01", "from": a, "motions": list(dict.fromkeys(j for j, _, o in STEPS if o == oid)), **({"to": b, "by": "M01"} if b else {"module": "M01"})}


design = {"schema": "cadtwin.concept.v5", "goal": "twin", "requirements": [{"id": "R01", "text": "a vial is handled", "group": "workflow", "level": "must"}],
          "modules": [{"id": "M01", "name": "cell", "kind": "existing", "needs_cad": True, "requirements": ["R01"], "size_m": [0.4, 0.3, 0.4], "place": {"x": 0.2, "y": 0.15, "yaw_deg": 0},
                       "seats": [seat("S01", A, filled=True), seat("S02", B), seat("S03", (0.3, 0.2))], "motions": [{"name": j[0], "type": "prismatic"} for j in JOINTS]}],
          "items": [{"id": "I01", "name": "vial", "shape": "cylinder", "size_mm": [20, 60], "mass_g": 18, "count": 1}],
          "batch": {"item": "I01", "count": 1, "ends": [{"item": "I01", "seat": "S01"}]}, "links": [],
          "operations": [op("O01", "transfer", "S01", "S02"), op("O02", "act", "S02"), op("O03", "transfer", "S02", "S03"), op("O04", "act", "S03"), op("O05", "transfer", "S03", "S02"),
                         op("O06", "transfer", "S02", "S01")],
          "workflow": [{"n": i, "text": f"step {i}", "requirement": "R01", "module": "M01", "per": "sample"} for i in range(1, 7)],
          "space": {"outline_m": [[0, 0], [0.4, 0], [0.4, 0.3], [0, 0.3]], "height_m": 0.5, "blocked": []}}


DRAWN = design


def system(name, lip=0.0105, floor=None, design=design):
    p, own = TMP / name, bodies(lip, floor)
    if design is not DRAWN:
        own.pop("drawn_vial")
    (p / "M01" / "review").mkdir(parents=True)
    joints = [{"name": n, "type": "prismatic", "parent": a, "child": b, "axis": ax, "origin": [0, 0, 0], **({"mimic": {"joint": m, "multiplier": 1.0, "offset": 0.0}} if m else {})}
              for n, a, b, ax, _, m in JOINTS]
    (p / "M01" / "review" / "review_data.js").write_text("window.CADTWIN_REVIEW = " + json.dumps(
        {"bodies": [{"name": n, "visual": mesh(*v), **({"detachable": True} if n == "drawn_vial" else {})} for n, v in own.items()], "joints": joints}) + ";\n", encoding="utf-8")
    RI.write_json(p / "M01" / "report.json", {"joints": [{**j, "limits": {"lower": r[4][0], "upper": r[4][1], "velocity": 0.1}, "home": 0.0, "actuated": True}
                                                         for j, r in zip(joints, JOINTS, strict=True)], "counts": {}})
    arts = [("robot", [n for n in own if n != "drawn_vial"], True), *([("vial", ["drawn_vial"], False)] if "drawn_vial" in own else [])]
    RI.write_json(p / "M01" / "scene.json", {"up_axis": {"axis": "+Z"}, "motions": [{"joint": j, "to": to, "operation": o} for j, to, o in STEPS], "articulations": [
        {"name": n, "urdf": f"{n}.urdf", "fixed_base": fixed, "bodies": b, "pose_m": np.eye(4).tolist()} for n, b, fixed in arts]})
    for n, b, _ in arts:
        (p / "M01" / f"{n}.urdf").write_text(f'<robot name="{n}">' + "".join(f'<link name="{x}"/>' for x in b) + "".join(
            f'<joint name="{j}" type="prismatic"><parent link="{u}"/><child link="{c}"/><axis xyz="{" ".join(map(str, ax))}"/></joint>' for j, u, c, ax, _, _ in JOINTS if n == "robot") + "</robot>", encoding="utf-8")
    keep = FLOW.status, FLOW.design
    FLOW.status = lambda q: {"model": "gpt", "modules": [{"id": "M01", "name": "cell", "kind": "existing", "folder": None, "cad": None,
                                                          "sim": {"package": "M01", "review": "M01/review/review.html"}}]}
    FLOW.design = lambda q: json.loads(json.dumps(design))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            SY.run(p)
    finally:
        FLOW.status, FLOW.design = keep
    w, s = RI.read_json(p / "system" / "workflow.json"), RI.read_json(p / "system" / "scene.json")
    why = {c["id"]: c["reason"] for c in s["checks"]}
    return p, s, w, [(x["operation"], x["state"], why.get(x.get("check"), x.get("why"))) for x in w["steps"]]


p, s, w, rows = system("cell")
on = [(r["on"] or {}).get("body") for r in w["tracks"]["I01.1"]]
at = [[round(v[3], 4) for v in r["pose"][:3]] for r in w["tracks"]["I01.1"]]
if "-v" in sys.argv:
    print(*rows, *zip(on, at, strict=True), sep="\n")
check("a module's own gripper takes an item, sets it on a slide of the same module and takes it back: every step is carried out", len(rows) == 6 and all(r[1] == "shown" for r in rows), rows)
check("what was set down goes with the slide it stands in, not with the fingers that let go of it nor with the clamp that opens",
      [b for n, b in enumerate(on) if not n or b != on[n - 1]] == ["base", "jaw_l", "slide", "jaw_l", "base"] and at[-1] == [*A, Z]
      and all(abs(q[0] - B[0]) < 1e-6 for b, q in zip(on, at, strict=True) if b == "slide"), (on, at))
kind = s["item_types"][0]
drawn = json.loads((p / kind["review_data"]).read_text(encoding="utf-8").split("=", 1)[1].rstrip().rstrip(";")) if kind.get("review_data") else {"bodies": [{}]}
V = np.frombuffer(base64.b64decode(drawn["bodies"][0]["visual"]["p"]), "<f4").reshape(-1, 3) if kind.get("review_data") else np.zeros((1, 3))
check("an item the CAD draws where it starts is that item and not one more thing in the way: the batch shows it as it is drawn",
      s["modules"][0].get("as_items") == {"drawn_vial": ["I01.1"]} and np.allclose([V.min(0), V.max(0)], [[-0.01, -0.01, 0], [0.01, 0.01, 0.06]], atol=2e-4), (s["modules"][0].get("as_items"), kind))
_, _, _, tight = system("tight", lip=0.0085)
check("lips that close round the neck of an item are clear of it, and lips that reach into the neck are found", all(r[1] == "shown" for r in rows)
      and [r[0] for r in tight if r[1] == "collides"][:1] == ["O01"] and "of M01" in next(r[2] for r in tight if r[1] == "collides"), tight)
_, deep, _, _ = system("deep", floor=0.01)
low = [c for x in (s, deep) for c in x["checks"] if c["check"] == "seat_height"]
check("a seat given level with the rim of a pocket is found: the item stands on the floor of it", [(c["status"], c["reason"].endswith("lies 10 mm lower"), c["select"]["row"]) for c in low]
      == [("fail", True, 1)], low)
capped = json.loads(json.dumps(design))
capped["items"].append({"id": "I02", "name": "cap", "shape": "cylinder", "size_mm": [14, 15], "mass_g": 2, "count": 1})
bare = json.loads(json.dumps(capped))
capped["items"][0]["seats"] = [{"id": "S09", "name": "on the neck", "item": "I02", "at_mm": [0, 0, 48], "filled": True}]
got = {n: [(r[0], r[1]) for r in system(n, design=d)[3]] for n, d in (("capped", capped), ("bare", bare))}
check("under a cap that comes down over it a vial is a neck: lips that close round the cap do not meet the vial, which is a plain cylinder without the cap",
      [x[1] for x in got["capped"]] == ["shown"] * 6 and ("O02", "collides") in got["bare"], got)
necked = json.loads(json.dumps(bare))
necked["items"][0]["neck"] = {"d_mm": 12, "from_mm": 45}
check("a vial whose neck is given by numbers is met as one that is drawn: lips that close round the neck are clear of it",
      [(r[0], r[1]) for r in system("necked", design=necked)[3]] == got["capped"], got)
J = {"slide": {"type": "prismatic", "home": 0.0}, "screw": {"type": "revolute", "home": 0.0}, "lift": {"type": "prismatic", "home": 0.0}}
told = {"explain": {"motions": [{"name": "slide", "type": "prismatic"}, {"name": "screw", "type": "revolute", "with": "slide"}]}}
seq = [{"joint": "slide", "to": 0.1, "start_s": 0.0, "operation": "O01"}, {"joint": "screw", "to": 50.0, "after": 0, "operation": "O01"}, {"joint": "slide", "to": 0.0, "after": 1, "operation": "O02"},
       {"joint": "lift", "to": 0.2, "after": 1, "operation": "O02"}, {"joint": "screw", "to": 0.0, "after": 2, "operation": "O02"}, {"joint": "lift", "to": 0.0, "after": 4, "operation": "O02"}]
got = [[(m["joint"], [b["joint"] for b in m.get("beside", [])]) for m in SY.sequence(o, seq, J, told)] for o in ("O01", "O02")]
check("a screw turns while its slide goes, also when the model gives it a step after it, and axes that start together go together",
      got == [[("slide", ["screw"])], [("slide", ["lift", "screw"]), ("lift", [])]] and SY.geared(seq, J, told) == {"screw": ("slide", 500.0, 0.0)}
      and [[(m["joint"], m.get("beside")) for m in SY.sequence("O01", [{**x, "after": None, "start_s": n} for n, x in enumerate(seq)], J, {})]] == [[("slide", None), ("screw", None)]], got)

probs = [SY.problems(p, design, s["checks"] + [{"id": "S90", "check": "operation", "status": "fail", "reason": "row 1 (O01): I01.1 would be met by jaw_l of M01", "modules": ["M01"],
                                                "select": {"row": 1, "module": "M01", "body": "jaw_l", "item": "I01.1"}}],
                     w["steps"], {"index": {"rows": {}, "bodies": {}, "joints": {}}, "requirements": []}, {}, {}, [], SY.REQ.digest, asis) for asis in ((), {"M01"})]
mine = [next(q for q in x if q["kind"] == "collides") for x in probs]
check("what fails on a module whose CAD was given goes to the plan and then to the model, never to stage 2, which takes no change for it",
      mine[0]["fix"]["stage"] == "cad" and mine[1]["fix"]["stage"] == "concept" and mine[1]["fix"]["module"] is None and "was given and stays as it is" in mine[1]["fix"]["text"]
      and [(x["stage"], x["module"]) for x in mine[1]["also"]] == [("sim", "M01")], mine[1])
print(f"\n{sum(ok)}/{len(ok)} passed   (fixture: {TMP})")
sys.exit(0 if all(ok) else 1)
