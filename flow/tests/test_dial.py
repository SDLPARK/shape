import os as _os; _os.environ.setdefault("SHAPE_REVIEW", "off"); _os.environ.setdefault("SHAPE_KEPT", "off")
import base64
import contextlib
import io
import json
import math
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import numpy as np  # noqa: E402

import run as FLOW  # noqa: E402
import system as SY  # noqa: E402

RI, TMP, ok = FLOW.RI, Path(tempfile.mkdtemp(prefix="cadtwin_dial_")).resolve(), []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def boxes(*ends):
    V = np.array([[x, y, z] for lo, hi in ends for z in (lo[2], hi[2]) for y in (lo[1], hi[1]) for x in (lo[0], hi[0])], "<f4")
    F = np.array([[0, 2, 1], [1, 2, 3], [4, 5, 6], [5, 7, 6], [0, 1, 4], [1, 5, 4], [2, 6, 3], [3, 6, 7], [0, 4, 2], [2, 4, 6], [1, 3, 5], [3, 7, 5]], "<u2")
    F = np.concatenate([F + 8 * k for k in range(len(ends))]).astype("<u2")
    return {"p": base64.b64encode(V.tobytes()).decode(), "i": base64.b64encode(F.tobytes()).decode(), "it": "u16", "n": len(F)}


# A table with a plate of four pockets that turns: load (front), fill (left), close (back), out (right). Clockwise from above.
STATIONS = {"S02": (0.3, 0.2), "S03": (0.2, 0.3), "S04": (0.3, 0.4), "S05": (0.4, 0.3)}
OPS, TURN = [], []


def carry(a, b, by, motions=(), seconds=0, text="It goes on."):
    OPS.append({"id": f"O{len(OPS) + 1:02d}", "step": 1, "kind": "transfer", "text": text, "item": "I01", "from": a, "to": b, "by": by,
                "motions": list(motions), **({} if by == "operator" else {"seconds": seconds})})
    return OPS[-1]["id"]


NEXT, COUNT, where = {"S02": "S03", "S03": "S04", "S04": "S05"}, 3, {}
for k in range(1, COUNT + 4):
    if k <= COUNT:
        carry(f"S01.{k}", "S02", "operator")
        where[k] = "S02"
    lead = None
    for v in sorted(where):
        op = carry(where[v], NEXT[where[v]], "M01", ["index"], 0 if lead else 3)
        lead, where[v] = lead or op, NEXT[where[v]]
    TURN.append((lead, -math.pi / 2 * k)) if lead else None
    for v in [v for v in where if where[v] == "S05"]:
        carry("S05", f"S06.{v}", "operator")
        del where[v]
OPS.append({"id": f"O{len(OPS) + 1:02d}", "step": 1, "kind": "act", "text": "The plate goes to its last station.", "module": "M01", "motions": ["index"], "seconds": 2})
TURN.append((OPS[-1]["id"], TURN[-1][1]))
design = {"schema": "cadtwin.concept.v5", "requirements": [{"id": "R01", "text": "vials go round", "group": "workflow", "level": "must"}],
          "modules": [{"id": "M01", "name": "dial", "kind": "new", "needs_cad": True, "requirements": ["R01"], "purpose": "Turns.", "principle": "A plate.",
                       "components": [], "sequence": [], "motions": [{"name": "index", "type": "continuous"}], "input_state": "", "output_state": "",
                       "requires": [], "size_m": [0.6, 0.6, 0.2], "place": {"x": 0.3, "y": 0.3, "yaw_deg": 0}, "power_w": 10, "cost": {"low": 1, "high": 2},
                       "seats": [{"id": "S01", "name": "tray", "item": "I01", "x": 0.05, "y": 0.55, "z": 0.04, "grid": [3, 1], "pitch_mm": [50, 50], "filled": True},
                                 *({"id": s, "name": s, "item": "I01", "x": x, "y": y, "z": 0.07} for s, (x, y) in STATIONS.items()),
                                 {"id": "S06", "name": "out", "item": "I01", "x": 0.40, "y": 0.55, "z": 0.04, "grid": [3, 1], "pitch_mm": [50, 50]}]}],
          "items": [{"id": "I01", "name": "vial", "shape": "cylinder", "size_mm": [28, 57], "mass_g": 18, "count": COUNT}],
          "batch": {"item": "I01", "count": COUNT, "ends": [{"item": "I01", "seat": "S06"}]}, "operations": OPS, "links": [],
          "workflow": [{"n": 1, "text": "round", "requirement": "R01", "module": "M01", "per": "batch"}],
          "space": {"outline_m": [[0, 0], [0.6, 0], [0.6, 0.6], [0, 0.6]], "height_m": 0.5, "blocked": []}}


def system(name, turns):
    p = TMP / name
    (p / "pkg" / "review").mkdir(parents=True)
    (p / "pkg" / "meshes").mkdir()
    (p / "pkg" / "review" / "review_data.js").write_text("window.CADTWIN_REVIEW = " + json.dumps({
        "bodies": [{"name": "base", "visual": boxes([[-0.3, -0.3, 0], [0.3, 0.3, 0.04]])},
                   {"name": "plate", "visual": boxes([[-0.13, -0.13, 0.06], [0.13, 0.13, 0.068]], *([[x - 0.306, y - 0.306, 0.06], [x - 0.294, y - 0.294, 0.07]]
                                                                                                    for x, y in STATIONS.values()))}],
        "joints": [{"name": "index", "type": "continuous", "parent": "base", "child": "plate", "axis": [0, 0, 1], "origin": [0, 0, 0]}]}) + ";\n", encoding="utf-8")
    RI.write_json(p / "pkg" / "report.json", {"joints": [{"name": "index", "type": "continuous", "limits": {"velocity": 2.0}, "home": 0.0, "actuated": True}], "counts": {}})
    RI.write_json(p / "pkg" / "scene.json", {"up_axis": {"axis": "+Z"}, "articulations": [
        {"name": "robot", "urdf": "robot.urdf", "fixed_base": True, "bodies": ["base", "plate"], "pose_m": np.eye(4).tolist()}],
        "motions": [{"joint": "index", "to": x, "operation": op} for op, x in turns]})
    (p / "pkg" / "robot.urdf").write_text('<robot name="robot"><link name="base"/><link name="plate"/><joint name="index" type="continuous"><parent link="base"/>'
                                          '<child link="plate"/><axis xyz="0 0 1"/></joint></robot>', encoding="utf-8")
    keep = FLOW.status, FLOW.design
    FLOW.status = lambda q: {"model": "gpt", "modules": [{"id": "M01", "name": "dial", "kind": "new", "folder": None, "cad": None,
                                                          "sim": {"package": "pkg", "review": "pkg/review/review.html"}}]}
    FLOW.design = lambda q: json.loads(json.dumps(design))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            SY.run(p)
    finally:
        FLOW.status, FLOW.design = keep
    return RI.read_json(p / "system" / "workflow.json"), RI.read_json(p / "system" / "scene.json")


w, s = system("dial", TURN)
why = {c["id"]: c["reason"] for c in s["checks"]}
rows = [(x["n"], x["operation"], x["item"], x["from_seat"], x["to_seat"], x["state"], x["seconds"], why.get(x["check"], x["why"])) for x in w["steps"]]
if "-v" in sys.argv:
    print(*rows, sep="\n")
    print(w["end_state"], w["tracks"]["I01.1"], sep="\n")
put = [r for r in w["tracks"]["I01.1"] if r["on"].get("body") == "plate"]
check("a turntable: the vials go from station to station with the plate, the ones that ride along in rows without a motion of their own; a vial set down "
      "after the plate has turned stands at the station, not at the pocket that was there at first",
      all(x["state"] == "shown" for x in w["steps"]) and all(e["ok"] for e in w["end_state"])
      and [np.round([r["pose"][0][3], r["pose"][1][3]], 4).tolist() for r in w["tracks"]["I01.3"] if r["on"].get("body") == "plate"][0] == [0.3, 0.2], rows)
C = FLOW.concept_tool()
both = C.shared(OPS)
check("the transfers one movement makes together are told apart from the first, and the CAD session is told to give them no step of their own",
      both == {"O05": "O04", "O08": "O07", "O09": "O07", "O12": "O11"} and [x["why"] for x in w["steps"] if x["operation"] in both]
      == ["moved here with another item by the motion in an earlier row"] * 4, both)
check("an operation whose joints already stand where it leaves them says so and has no check, not one that looked at nothing",
      [(x["state"], x["check"], x["why"]) for x in w["steps"] if x["operation"] == OPS[-1]["id"]]
      == [("shown", None, "nothing moves because the joints are already in their final positions")], rows[-1])
print(f"\n{sum(ok)}/{len(ok)} passed   (fixture: {TMP})")
sys.exit(0 if all(ok) else 1)
