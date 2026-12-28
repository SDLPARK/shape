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

import run as FLOW  # noqa: E402
import system as SY  # noqa: E402

RI, C, TMP, ok = FLOW.RI, FLOW.concept_tool(), Path(tempfile.mkdtemp(prefix="cadtwin_gantry_")).resolve(), []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def boxes(*ends):
    V = np.array([[x, y, z] for lo, hi in ends for z in (lo[2], hi[2]) for y in (lo[1], hi[1]) for x in (lo[0], hi[0])], "<f4")
    F = np.array([[0, 2, 1], [1, 2, 3], [4, 5, 6], [5, 7, 6], [0, 1, 4], [1, 5, 4], [2, 6, 3], [3, 6, 7], [0, 4, 2], [2, 4, 6], [1, 3, 5], [3, 7, 5]], "<u2")
    F = np.concatenate([F + 8 * k for k in range(len(ends))]).astype("<u2")
    return {"p": base64.b64encode(V.tobytes()).decode(), "i": base64.b64encode(F.tobytes()).decode(), "it": "u16", "n": len(F)}


# A gantry (M01) over a tray of 3 x 2 places on each side (M02) and a station (M03). Its CAD explains the moves for the first place of each row.
COUNT, AXES = 6, {"x": ([1, 0, 0], [-0.36, 0.30]), "y": ([0, 1, 0], [-0.10, 0.10]), "z": ([0, 0, 1], [-0.22, 0.0])}


def module(mid, name, size, at, seats, **more):
    return {"id": mid, "name": name, "kind": "new", "needs_cad": True, "requirements": ["R01"], "purpose": name, "principle": name, "components": [{"name": name}], "sequence": ["it works"],
            "motions": [], "input_state": "vial", "output_state": "vial", "requires": [{"id": f"{mid}-R01", "text": name, "from": ["R01"]}], "size_m": size, "place": {**at, "yaw_deg": 0}, "power_w": 10,
            "cost": {"low": 1, "high": 2}, "seats": seats, **more}


grid = {"item": "I01", "y": 0.225, "z": 0.03, "grid": [3, 2], "pitch_mm": [50, 50]}
design = {"schema": "cadtwin.concept.v5", "requirements": [{"id": "R01", "text": "vials are moved", "group": "workflow", "level": "must"}],
          "modules": [module("M01", "gantry", [0.8, 0.5, 0.5], {"x": 0.4, "y": 0.25}, [], motions=[{"name": n, "type": "prismatic", "axis": n} for n in AXES],
                             over={"modules": ["M02", "M03"], "clear_m": 0.2}),
                      module("M02", "tray", [0.4, 0.2, 0.1], {"x": 0.2, "y": 0.25}, [{"id": "S01", "name": "in", "x": 0.06, **grid, "filled": True},
                                                                                   {"id": "S03", "name": "out", "x": 0.24, **grid}]),
                      module("M03", "scale", [0.1, 0.1, 0.1], {"x": 0.6, "y": 0.225}, [{"id": "S02", "name": "pan", "item": "I01", "x": 0.6, "y": 0.225, "z": 0.03}])],
          "items": [{"id": "I01", "name": "vial", "shape": "cylinder", "size_mm": [28, 57], "mass_g": 18, "count": COUNT}],
          "batch": {"item": "I01", "count": COUNT, "ends": [{"item": "I01", "seat": "S03"}]}, "links": [],
          "operations": [{"id": "O01", "step": 1, "kind": "transfer", "text": "To the scale.", "item": "I01", "from": "S01", "to": "S02", "by": "M01", "motions": list(AXES)},
                         {"id": "O02", "step": 1, "kind": "transfer", "text": "Back.", "item": "I01", "from": "S02", "to": "S03", "by": "M01", "motions": list(AXES)}],
          "workflow": [{"n": 1, "text": "weigh", "requirement": "R01", "module": "M01", "per": "sample"}],
          "space": {"outline_m": [[0, 0], [0.8, 0], [0.8, 0.5], [0, 0.5]], "height_m": 0.6, "blocked": []}}


def goes(op, a, b):
    down = -(0.3 - 0.087)
    return [{"joint": j, "to": round(v, 4), "operation": op} for j, v in (("x", a - 0.4), ("y", 0.225 - 0.25), ("z", down), ("z", 0.0), ("x", b - 0.4), ("z", down), ("z", 0.0))]


TAG = [[[-0.145, -0.03, 0.087], [-0.135, -0.02, 0.12]]]  # on top of the first vial


def package(p, name, bodies, joints=(), motions=()):
    (p / name / "review").mkdir(parents=True)
    (p / name / "review" / "review_data.js").write_text("window.CADTWIN_REVIEW = " + json.dumps({
        "bodies": [{"name": n, "visual": boxes(*v)} for n, v in bodies.items()],
        "joints": [{"name": n, "type": "prismatic", "parent": a, "child": b, "axis": AXES[n][0], "origin": [0, 0, 0]} for n, a, b in joints]}) + ";\n", encoding="utf-8")
    RI.write_json(p / name / "report.json", {"joints": [{"name": n, "type": "prismatic", "limits": {"lower": AXES[n][1][0], "upper": AXES[n][1][1], "velocity": 0.5},
                                                         "home": 0.0, "actuated": True} for n, _, _ in joints], "counts": {}})
    RI.write_json(p / name / "scene.json", {"up_axis": {"axis": "+Z"}, "articulations": [
        {"name": "robot", "urdf": "robot.urdf", "fixed_base": True, "bodies": list(bodies), "pose_m": np.eye(4).tolist()}], "motions": list(motions)})
    (p / name / "robot.urdf").write_text('<robot name="robot">' + "".join(f'<link name="{n}"/>' for n in bodies) + "".join(
        f'<joint name="{n}" type="prismatic"><parent link="{a}"/><child link="{b}"/><axis xyz="{" ".join(map(str, AXES[n][0]))}"/></joint>' for n, a, b in joints) + "</robot>",
        encoding="utf-8")


def system(name, wall=(), design=design, moves=None, drawn=None, tool=([[-0.01, -0.01, 0.3], [0.01, 0.01, 0.6]],), tag=None, explain=None):
    p = TMP / name
    for mid, parts in (drawn or {}).items():
        (p / "modules" / f"{mid}_x" / "gpt" / "work").mkdir(parents=True)
        RI.write_json(p / "project.json", {"model": "gpt"})
        RI.write_json(p / "modules" / f"{mid}_x" / "gpt" / "work" / "trace.json", {"parts": [{"name": n, "box_m": b} for n, b in parts.items()]})
    legs = [[[x - 0.02, y - 0.02, 0], [x + 0.02, y + 0.02, 0.5]] for x in (-0.38, 0.38) for y in (-0.23, 0.23)]
    package(p, "M01", {"frame": legs, "beam": [[[-0.02, -0.2, 0.44], [0.02, 0.2, 0.48]]], "carriage": [[[-0.03, -0.03, 0.40], [0.03, 0.03, 0.43]]],
                       "tool": tool},
            [("x", "frame", "beam"), ("y", "beam", "carriage"), ("z", "carriage", "tool")], moves or goes("O01", 0.06, 0.6) + goes("O02", 0.6, 0.24))
    package(p, "M02", {"tray": [[[-0.2, -0.1, 0], [0.2, 0.1, 0.03]], *wall], **({"with_S01_1": TAG} if tag is not None else {})})
    if tag is not None:
        RI.write_json(p / "modules" / "M02_x" / "gpt" / "work" / "trace.json", {"parts": [{"name": "tray"}, {"name": "tag", **tag}]})
    if explain:
        RI.write_json(p / "modules" / "M03_x" / "gpt" / "work" / "trace.json", {"parts": [{"name": "pan"}], "explain": explain})
    package(p, "M03", {"pan": [[[-0.05, -0.05, 0], [0.05, 0.05, 0.03]]]})
    keep = FLOW.status, FLOW.design
    FLOW.status = lambda q: {"model": "gpt", "modules": [{"id": m["id"], "name": m["name"], "kind": "new", "cad": None,
                                                          "folder": f"modules/{m['id']}_x" if (p / "modules" / f"{m['id']}_x" / "gpt" / "work" / "trace.json").exists() and not drawn else None,
                                                          "sim": {"package": m["id"], "review": f"{m['id']}/review/review.html"}} for m in design["modules"]]}
    FLOW.design = lambda q: json.loads(json.dumps(design))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            SY.run(p)
    finally:
        FLOW.status, FLOW.design = keep
    w, s = RI.read_json(p / "system" / "workflow.json"), RI.read_json(p / "system" / "scene.json")
    why = {c["id"]: c["reason"] for c in s["checks"]}
    return w, [(x["n"], x["from_seat"], x["to_seat"], x["state"], why.get(x["check"], x["why"])) for x in w["steps"]]


d = C.check(json.loads(json.dumps(design)))
bad = [c["reason"] for c in d["checks"] if c["status"] == "fail"]
check("a module's own mechanism moves items between the seats of other modules, no robot and no arm named, and may stand over them", not bad and len(d["process"]["rows"]) == 12, bad)
said = C.description(d, d["modules"][0])
check("the CAD session of the mechanism gets every seat it goes to with its place, and the ones it stands over",
      all(x in said for x in ("seat S01.6 of M02 (in): this module goes there with x, y, z", "x 160 mm, y 275 mm, z 30 mm in the space", "seat S02 of M03",
                              "stands under the frame of this module, which leaves 200 mm", "What carries the items is the one exception")), said)
low = json.loads(json.dumps(design))
low["modules"][0]["over"]["clear_m"] = 0.08
check("a module higher than the room under the frame fails", any("whose frame provides only 0.08 m of clearance" in c["reason"] for c in C.check(low)["checks"] if c["status"] == "fail"))
w, rows = system("grid")
if "-v" in sys.argv:
    print(*rows, sep="\n")
check("places that lie apart along two slides: each slide goes its share, also the one the first place needs no move of between taking and setting down",
      all(r[3] == "shown" for r in rows) and all(e["ok"] for e in w["end_state"]) and len(rows) == 12, rows)
w, rows = system("wall", [[[-0.02, -0.1, 0], [0.02, 0.1, 0.35]]], drawn={
    "M01": {"frame": [[-0.4, -0.25, 0], [0.4, 0.25, 0.5]], "ram": [[-0.01, -0.01, 0.3], [0.01, 0.01, 0.6]]},
    "M02": {"tray": [[-0.2, -0.1, 0], [0.2, 0.1, 0.03]], "wall": [[-0.02, -0.1, 0], [0.02, 0.1, 0.35]]}})
check("what the mechanism runs into in another module is found, with the parts that meet and where the moving one is then",
      rows[0][3] == "collides" and "tool of M01 runs into tray of M02" in rows[0][4] and "; there ram (from x " in rows[0][4]
      and " mm in the space while they meet) of M01 meets wall of M02" in rows[0][4], rows[:2])
capped, posts = json.loads(json.dumps(design)), [[[x - 0.002, -0.004, 0.3], [x + 0.002, 0.004, 0.6]] for x in (-0.014, 0.014)]
capped["items"] += [{"id": "I02", "name": "cap", "shape": "cylinder", "size_mm": [20, 12], "mass_g": 2, "count": COUNT}]
capped["clearances"] = {"passing_mm": 3, "placing_mm": 0, "basis": "assumption", "why": "test"}
seen = {}
for locked in (True, False):
    capped["items"][0]["seats"] = [{"id": "T1", "name": "neck", "item": "I02", "at_mm": [0, 0, 57], "filled": True, "locked": locked}]
    states = {r[3] for r in system(f"cap_{locked}", design=capped, tool=posts)[1]}
    seen[locked] = states, [c["reason"] for c in RI.read_json(TMP / f"cap_{locked}" / "system" / "scene.json")["checks"] if c["check"] == "clearance" and c["status"] == "fail"]
check("what is locked on the item a mechanism holds is part of it: the grip may come nearer to it than the clearance; what only stands on it is passed",
      all(s == {"shown"} for s, _ in seen.values()) and not seen[True][1] and "tool of M01 passes I02.1 at 2.0 mm" in str(seen[False][1]), seen)
worn = {k: (system(f"tag_{k}", tag=t)[1], RI.read_json(TMP / f"tag_{k}" / "system" / "scene.json")["modules"][1].get("goes_with")) for k, t in (("stays", {}), ("goes", {"goes_with": "S01.1"}))}
check("what the CAD record says is fastened to an item goes with it: it is no obstacle over the item, and the scene names the item it follows",
      worn["stays"][0][0][3] == "collides" and "with_S01_1 of M02" in worn["stays"][0][0][4] and worn["stays"][1] is None
      and all(r[3] == "shown" for r in worn["goes"][0]) and worn["goes"][1] == {"with_S01_1": "I01.1"}, (worn["stays"][0][:1], worn["goes"][0][:1], worn["goes"][1]))
pumped = json.loads(json.dumps(design))
pumped["modules"][2]["motions"] = [{"name": "Pump", "type": "other", "note": "a membrane inside"}]
pumped["operations"].insert(1, {"id": "O03", "step": 1, "kind": "act", "text": "Draw it off.", "by": "M03", "motions": ["Pump"]})
hum = {kind: system(f"pump_{kind}", design=pumped, explain={"motions": [{"name": "Pump", "type": kind}],
                                                              "steps": [{"n": 1, "motion": "Pump", "operation": "O03", "seconds": 40}]}) for kind in ("other", "prismatic")}
acts = {kind: next(x for x in w["steps"] if x["operation"] == "O03") for kind, (w, _) in hum.items()}
check("an operation that only makes a part shake in its place needs no joint: it is shown for the time its step states; one that slides a part still needs it",
      (acts["other"]["state"], acts["other"]["seconds"]) == ("shown", 40) and "the model holds it still" in acts["other"]["why"]
      and acts["prismatic"]["state"] == "missing", {k: (x["state"], x["seconds"], x["why"]) for k, x in acts.items()})
apart = json.loads(json.dumps(design))
places = [{"id": f"S{3 + n:02d}", "name": f"out {n}", "item": "I01", "x": 0.24 + 0.05 * (n % 3), "y": 0.225 + 0.05 * (n // 3), "z": 0.03} for n in range(COUNT)]
apart["modules"][1]["seats"][1:] = places
apart["operations"][1]["to"] = apart["batch"]["ends"][0]["seat"] = [x["id"] for x in places]
both = [{**m, **({"start_s": 0.0} if not n else {"after": max(0, n - 1) if n != 5 else 3})} for n, m in enumerate(goes("O01", 0.06, 0.6))]
both += [{**m, "after": 6 + n} for n, m in enumerate(goes("O02", 0.6, 0.24))]
w, rows = system("apart", design=apart, moves=both)
check("places written one by one are served like a grid: the CAD explains the way to the first of them, the others follow along the slides",
      len(rows) == 12 and {r[2] for r in rows if r[2] != "S02"} == set(apart["operations"][1]["to"]) and all(r[3] == "shown" for r in rows) and all(e["ok"] for e in w["end_state"]), rows)
# A rack (M01) whose two drawers are pulled one by one by a hook that goes to their height. Its CAD explains the upper one, and says for each seat where the motions stand.
AXES |= {"high": ([0, -1, 0], [0.0, 0.2]), "low": ([0, -1, 0], [0.0, 0.2]), "pick": ([0, 0, 1], [0.0, 0.1])}
rack = json.loads(json.dumps(design))
shelf = {"item": "I01", "x": 0.2}
rack["modules"] = [module("M01", "rack", [0.2, 0.2, 0.3], {"x": 0.2, "y": 0.35}, [
    {"id": "S10", "name": "upper, out", **shelf, "y": 0.15, "z": 0.13}, {"id": "S11", "name": "lower, out", **shelf, "y": 0.15, "z": 0.03},
    {"id": "S20", "name": "upper, in", **shelf, "y": 0.35, "z": 0.13}, {"id": "S21", "name": "lower, in", **shelf, "y": 0.35, "z": 0.03}],
    motions=[{"name": "high", "type": "prismatic", "axis": "y"}, {"name": "pick", "type": "prismatic", "axis": "z"}]),
    module("M02", "tray", [0.2, 0.1, 0.1], {"x": 0.55, "y": 0.1}, [{"id": "S01", "name": "in", "item": "I01", "x": 0.5, "y": 0.1, "z": 0.03, "grid": [2, 1], "pitch_mm": [100, 0], "filled": True}])]
rack["items"][0]["count"] = 2
rack["batch"] = {"item": "I01", "count": 2, "ends": [{"item": "I01", "seat": ["S20", "S21"]}]}
rack["operations"] = [{"id": "O00", "step": 1, "kind": "act", "text": "Go to its height.", "module": "M01", "motions": ["pick"]},
                      {"id": "O01", "step": 1, "kind": "act", "text": "Pull the next drawer.", "module": "M01", "motions": ["high"]},
                      {"id": "O02", "step": 1, "kind": "transfer", "text": "Set it in.", "item": "I01", "from": "S01", "to": ["S10", "S11"], "by": "operator"},
                      {"id": "O03", "step": 1, "kind": "transfer", "text": "Push it home.", "item": "I01", "from": ["S10", "S11"], "to": ["S20", "S21"], "by": "M01", "motions": ["high"]},
                      {"id": "O04", "step": 1, "kind": "act", "text": "Park.", "module": "M01", "motions": ["pick"]}]
pulls = [{"joint": j, "to": to, "operation": op} for op, j, to in (("O00", "pick", 0.1), ("O01", "high", 0.2), ("O03", "high", 0.0), ("O04", "pick", 0.0))]
stood = [{"seat": s, "parts": ["P01"], "pose": at} for s, at in (("S10", {"high": 200, "pick": 100}), ("S11", {"low": 200, "pick": 40}), ("S20", {"pick": 100}), ("S21", {"pick": 40}))]


def drawers(name, fits, pulls=pulls):
    p = TMP / name
    package(p, "M01", {"case": [[[-0.1, -0.1, 0], [-0.09, 0.1, 0.3]]], "upper": [[[-0.08, -0.08, 0.11], [0.08, 0.08, 0.13]]], "lower": [[[-0.08, -0.08, 0.01], [0.08, 0.08, 0.03]]],
                       "hook": [[[0.085, -0.1, 0.0], [0.095, -0.09, 0.02]]]}, [("high", "case", "upper"), ("low", "case", "lower"), ("pick", "case", "hook")], pulls)
    package(p, "M02", {"tray": [[[-0.1, -0.05, 0], [0.1, 0.05, 0.03]]]})
    RI.write_json(p / "m1" / "gpt" / "work" / "trace.json", {"parts": [{"id": "P01", "name": "upper"}], "fits": fits, "explain": {"motions": [], "steps": []}})
    keep = FLOW.status, FLOW.design
    FLOW.status = lambda q: {"model": "gpt", "modules": [{"id": i, "name": i, "kind": "new", "folder": f, "cad": None, "sim": {"package": i, "review": f"{i}/review/review.html"}}
                                                         for i, f in (("M01", "m1"), ("M02", None))]}
    FLOW.design = lambda q: json.loads(json.dumps(rack))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            SY.run(p)
    finally:
        FLOW.status, FLOW.design = keep
    w = RI.read_json(p / "system" / "workflow.json")
    return [(x["operation"], x["to_seat"], x["state"], [(m["joint"], m["to"]) for m in x["moves"]], x.get("for_seat")) for x in w["steps"]]


said, silent = drawers("drawers", stood), drawers("drawers_silent", [])
every = drawers("drawers_every", [{**f, "pose": {"high": 0, "low": 0, **f["pose"]}} for f in stood],
                [m for p in pulls for m in (p, *([{**p, "joint": "low", "to": 0.0}] if p["joint"] == "high" else []))])
check("places of a row that are each served by a motion of their own: the record says where the motions stand at each seat, and the moves explained for the first one are played with those of the next",
      [r[2] for r in said] == ["shown"] * 10 and [r[3] for r in said] == [
          [("pick", 0.1)], [("high", 0.2)], [], [("high", 0.0)], [("pick", 0.0)], [("pick", 0.04)], [("low", 0.2)], [], [("low", 0.0)], [("pick", 0.0)]]
      and [r[3] for r in every] == [r[3] for r in said] and [r[4] for r in said[5:7]] == ["pick to 0.04 at seat S11", "low in place of high at seat S11"]
      and said[0][4] is None and [r[2] for r in silent] == ["shown"] * 8 + ["missing", "shown"], (said, silent, every))
places = {"S06.1": {"travel": 0.045}, "S06.2": {}, "S10.1": {"travel": 0.135}}
goes_to = lambda now, seat, plays=(): [(m["joint"], m["to"]) for m in SY.to_seat("O11", list(plays), now, seat, ["S06.1", "S06.2"], places)]  # noqa: E731
check("a module takes an item from one of several places: it goes to that place first when it stands elsewhere and no step of the operation takes it there",
      goes_to({}, "S06.1") == [("travel", 0.045)] and goes_to({}, "S06.2") == [] and goes_to({"travel": 0.045}, "S06.1") == [] and goes_to({"travel": 0.09}, "S06.2") == [("travel", 0.0)]
      and goes_to({}, "S06.1", [{"operation": "O11", "joint": "travel", "to": 0.045}]) == [])
K = FLOW.AF.check_cad_module()
drives = {"x": {"part": "P01"}, "y": {}, "z": {"part": "P09"}}
rows, _ = K.review({}, {"parts": [{"id": "P01", "name": "X servo motor"}], "explain": {"motions": [
    {"name": n, "type": "prismatic", "parts": ["P01"], "drive": {**v, "force_n": 50, "speed": 100, "basis": "source"}} for n, v in drives.items()]}})
row = next(r for r in rows if r["id"] == "drive")
check("a motion whose drive names no part of the CAD (its motor) is listed", row["status"] == "unknown" and row["note"].endswith("(`drive.part`): y, z"), row)
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox  # noqa: E402
from OCP.gp import gp_Pnt  # noqa: E402

ends = {"rail": (0, 0, 0, 100, 10, 10), "slide": (0, 0, 40, 10, 10, 50), "ram": (2, -8, 30, 8, -2, 60), "arm": (2, 12, 50, 6, 32, 54), "post": (60, -10, 10, 70, 10, 25), "wall": (78, 10, 50, 88, 20, 54)}
solids = [(n, BRepPrimAPI_MakeBox(gp_Pnt(*b[:3]), gp_Pnt(*b[3:])).Shape(), b, float(np.prod(np.subtract(b[3:], b[:3]))), None) for n, b in ends.items()]
trace = {"parts": [{"id": n, "name": n} for n in ends], "explain": {"motions": [
    {"name": "x", "type": "prismatic", "parts": ["slide", "ram", "arm"], "axis": [1, 0, 0], "range": [0, 60], "unit": "mm"},
    {"name": "z", "type": "prismatic", "parts": ["ram"], "axis": [0, 0, 1], "range": [-20, 0], "unit": "mm"},
    {"name": "turn", "type": "revolute", "parts": ["arm"], "axis": [0, 0, 1], "point_mm": [4, 14, 50], "range": [-90, 0], "unit": "deg"}]}}


def met(*steps):
    trace["explain"]["steps"] = [{"n": i, "motion": m, "to": to} for i, (m, to) in enumerate(steps, 1)]
    return [(o["step"], o["motion"], {o["a"], o["b"]}) for o in K.played(solids, trace, set())]


check("axes that meet nothing one by one are looked at together, as the steps leave them: the ram down at the far end, an arm turned on the slide",
      not K.moved(solids, trace, None, None, "+Z")[0] and met(("x", 60), ("z", -20)) == [(2, "z", {"ram", "post"})] and met(("x", 60), ("turn", -90)) == [(2, "turn", {"arm", "wall"})]
      and met(("z", -20), ("z", 0), ("x", 60), ("x", 0), ("turn", -90)) == [], (met(("x", 60), ("z", -20)), met(("x", 60), ("turn", -90))))
ends = {"ear": (20, 0, 0, 32, 10, 10), "hook": (-16, 0, -20, -12, 10, -10)}
solids = [(n, BRepPrimAPI_MakeBox(gp_Pnt(*b[:3]), gp_Pnt(*b[3:])).Shape(), b, float(np.prod(np.subtract(b[3:], b[:3]))), None) for n, b in ends.items()]
trace = {"parts": [{"id": n, "name": n} for n in ends], "explain": {"motions": [
    {"name": n, "type": "prismatic", "parts": [part], "axis": axis, "range": rng, "unit": "mm"}
    for n, part, axis, rng in (("reach", "hook", [1, 0, 0], [0, 50]), ("lift", "hook", [0, 0, 1], [0, 20]), ("drawer", "ear", [-1, 0, 0], [0, 30]))]}}
alone = met(("reach", 50), ("lift", 20), ("reach", 20), ("drawer", 30))
trace["explain"]["steps"][3]["beside"] = 3
check("a hook and the drawer it pulls go at the same time (`beside`) and do not meet; one after the other the hook goes through the drawer's ear",
      alone == [(3, "reach", {"ear", "hook"})] and K.played(solids, trace, set()) == [], alone)
print(f"\n{sum(ok)}/{len(ok)} passed   (fixture: {TMP})")
sys.exit(0 if all(ok) else 1)
