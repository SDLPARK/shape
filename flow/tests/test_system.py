import os as _os; _os.environ.setdefault("SHAPE_REVIEW", "off"); _os.environ.setdefault("SHAPE_KEPT", "off")
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import run as FLOW  # noqa: E402
import system as SY  # noqa: E402

AF, RI = FLOW.AF, FLOW.RI
TMP = Path(tempfile.mkdtemp(prefix="cadtwin_system_")).resolve()
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


box, size = [[0.85, 0.465, 0.0], [1.15, 0.865, 0.2]], [0.3, 0.4, 0.25]
was, now = {"x": 1.0, "y": 0.665, "yaw_deg": 0}, {"x": 1.0, "y": 0.625, "yaw_deg": 0}
P = SY.moved(now, was, box, size)
check("system: a CAD drawn for one place stands at the new place, shifted by the change; without a record of where it was drawn it "
      "keeps the old rule; a quarter turn turns it about the vertical",
      SY.moved(was, was, box, size) == SY.I4 and [round(P[i][3], 6) for i in range(3)] == [0.0, -0.04, 0.0]
      and SY.moved(now, None, box, size) == SY.pose(now, box, size)
      and [round(v, 6) for v in (lambda M: [M[0][0], M[0][1], M[0][3], M[1][3]])(SY.moved({"x": 0.5, "y": 0.5, "yaw_deg": 90}, was, box, size))]
      == [0.0, -1.0, 1.165, -0.5], P)
reach_ = [[-0.2, 0.465, 0.0], [1.15, 0.865, 0.2]]  # a cable runs 1 m out of the module: the middle of the whole lies far from its place
check("system: a CAD drawn in its place stays there when a line reaches far out of the module; one drawn somewhere else is still brought there",
      SY.pose(was, reach_, size) == SY.I4 and SY.moved(was, was, reach_, size) == SY.I4 and round(SY.moved(now, was, reach_, size)[1][3], 6) == -0.04
      and round(SY.pose({"x": 3.0, "y": 0.665}, reach_, size)[0][3], 6) == round(3.0 - 0.475, 6) and SY.pose(was, [[-0.2, 0.0, 0.0], [0.2, 0.3, 0.2]], size) != SY.I4)

import numpy as np_  # noqa: E402

import arm as ARM_  # noqa: E402

md = TMP / "M01_box" / "opus"
(md / "work").mkdir(parents=True)
RI.write_json(md.parent / "module.json", {"envelope_mm": [300, 400, 250, 1000, 625], "seats": [{"id": "S1", "item": "I01", "at_mm": [932.5, 580, 141]}]})
none = AF.as_drawn(md, 0, 0), AF.envelope_drawn(md), AF.moved_words(md)
RI.write_json(md / "work" / "drawn_at.json", {"place": was})
check("stage 2: what the concept says in the coordinates of the space is taken to the place the CAD was drawn for before it is checked",
      none == ((0.0, 0.0), [300, 400, 250, 1000, 625], "") and AF.envelope_drawn(md) == [300, 400, 250, 1000, 665]
      and AF.seats_drawn(md)[0]["at_mm"] == [932.5, 620.0, 141] and "stood at x 1000 mm, y 665 mm and stands now at x 1000 mm, y 625 mm. " in AF.moved_words(md),
      (none, AF.seats_drawn(md), AF.moved_words(md)))
flat = {"schema": "x", "envelope_mm": [400, 300, 250, 2000, 1000], "yaw_deg": 90, "seats": [{"id": "S1", "item": "I01", "size_mm": [10, 20, 5], "at_mm": [2100, 1000, 141], "hand": {"closing": ["x"], "at_mm": [-42, 0]}}]}
RI.write_json(md.parent / "module.json", flat)
turned = AF.seats_drawn(md)[0], AF.envelope_drawn(md), AF.moved_words(md)
back = np_.asarray(SY.moved({"x": 2.0, "y": 1.0, "yaw_deg": 90}, was, box, size)) @ [*(v / 1000 for v in turned[0]["at_mm"]), 1.0]
check("stage 2: a module that was turned: its seats and its envelope are turned back into the frame of its CAD, the way the system stage turns the CAD, "
      "and the agent is told",
      turned[0]["at_mm"] == [1000.0, 565.0, 141] and turned[0]["size_mm"] == [20, 10, 5] and turned[0]["hand"] == {"closing": ["y"], "at_mm": [0.0, 42.0]} and turned[1] == [300, 400, 250, 1000.0, 665.0]
      and "turned 90 deg" in turned[2] and [round(v, 6) for v in back[:3]] == [2.1, 1.0, 0.141], (turned, back))
near_ = TMP / "near"
def beside_(mid, module, parts, place=None, **more):
    d = near_ / mid / "opus"
    d.mkdir(parents=True)
    RI.write_json(d.parent / "module.json", module)
    RI.write_json(d / "logs" / "session.json", {"step": f"{mid}.step"})
    (d / f"{mid}_revised.step").write_text(mid)
    RI.write_json(d / "work" / "trace.json", {"parts": [{"id": i, "name": n, "box_m": b} for i, n, b in parts], **more})
    if place:
        RI.write_json(d / "work" / "drawn_at.json", {"place": place})
    return d
a_ = beside_("M01_box", flat, [("P1", "wall", [[0.9, 0.6, 0.0], [1.0, 0.61, 0.2]])], was)  # drawn upright at (1, 0.665), stands turned at (2, 1) today
to_ = np_.asarray(SY.moved({"x": 2.0, "y": 1.0, "yaw_deg": 90}, was, box, size))
b_ = beside_("M02_stand", {"envelope_mm": [100, 100, 100, 2050, 950]}, [
    ("P1", "switch", [[*(to_ @ [0.95, 0.63, 0.1, 1])[:2], 0.1], [*((to_ @ [0.95, 0.63, 0.1, 1])[:2] + [0.01, 0.02]), 0.15]]), ("P2", "far post", [[5, 5, 0], [5.1, 5.1, 1]]),
    ("P3", "far socket", [[6, 5, 0], [6.1, 5.1, 1]]), ("P4", "room frame", [[-9, -9, -9], [9, 9, 9]])],
    routes=[{"name": "cable", "from": {"part": "P3"}, "to": {"module": "M01"}}])
AF.lay_around(a_)
got_ = RI.read_json(a_ / AF.AROUND / "parts.json")
sw_, cad_ = next((x for x in got_["parts"] if x["part"] == "switch"), {}), got_["modules"][0]
w_, corner_ = np_.radians(cad_["turn_deg"]), [v * 1000 for v in (to_ @ [0.95, 0.63, 0.1, 1])[:2]]
same_ = [np_.cos(w_) * corner_[0] - np_.sin(w_) * corner_[1] + cad_["shift_mm"][0], np_.sin(w_) * corner_[0] + np_.cos(w_) * corner_[1] + cad_["shift_mm"][1]]
check("stage 2: a session that changes a CAD is given what the other modules have drawn beside it, in the frame of its own CAD also when it was turned since, "
      "with the CAD of that module and the way it lies; what is far away is given only when a line or a request joins it, and a frame around everything is not near",
      [x["part"] for x in got_["parts"]] == ["far socket", "switch"] and sw_["box_mm"] == [[950.0, 620.0, 100.0], [970.0, 630.0, 150.0]] and sw_["gap_mm"] == 10.0
      and got_["parts"][0]["joined"] and np_.allclose(same_, [950, 630], atol=0.01) and (a_ / cad_["file"]).read_text() == "M02_stand", got_)
shutil.rmtree(b_.parent)
AF.lay_around(a_)
check("stage 2: when no other module has a CAD, nothing of an earlier one is left there", not (a_ / AF.AROUND).exists())
RI.write_json(md.parent / "module.json", {"envelope_mm": [300, 400, 250, 1000, 625], "seats": [{"id": "S1", "item": "I01", "at_mm": [932.5, 580, 141]}]})

OLD_ = """Purpose
holds a vial

Main components (a bought one is a candidate until the CAD stage fixes maker and part number)
- C01 riser: box 200 x 200 x 50 mm, the centre of its bottom at x 1000, y 665, z 900 mm in the space
- C02 post: cylinder diameter 30 x 40 mm, the centre of its bottom at x 1020, y 665, z 900 mm in the space

Neighbours (read only)
- M02 stand: envelope x 2771 to 3219 mm, 231 mm away on the -x side

Size and place
Envelope 300 x 400 x 250 mm. Solid of the room T1 (table): outline (0, 0) m

Assumptions
- none
"""
def told_(text, env):
    (md.parent / "text").mkdir(exist_ok=True)
    (md.parent / "text" / RI.TEXT_FILE).write_text(text, encoding="utf-8")
    RI.write_json(md.parent / "module.json", {"envelope_mm": env})
    return AF.changed_since(md.parent)
RI.write_json(md.parent / "text" / AF.DESCRIBED, {"text": OLD_, "envelope_mm": [300, 400, 250, 1000, 665]})
moved_ = OLD_.replace("x 1000,", "x 1060,").replace("x 1020,", "x 1080,").replace("231 mm", "171 mm").replace("outline (0, 0) m", "outline (0, 0) m, a leg").replace("- none", "- it was moved")
higher = moved_.replace("200 x 200 x 50", "200 x 200 x 350")
got_ = told_(OLD_, [300, 400, 250, 1000, 665]), told_(moved_, [300, 400, 250, 1060, 665]), told_(higher, [300, 400, 250, 1060, 665]), told_(moved_, [300, 400, 250, 1000, 665])
check("concept: of a changed description a CAD is told only the lines it is drawn from that say something new: not what stands around it, not the room, not "
      "its own places when the module moved as a whole",
      got_[0] == [] and got_[1] == [] and [x[:9] for x in got_[2]] == ["- - C01 r", "+ - C01 r"] and "350" in got_[2][1] and len(got_[3]) == 4
      and "smallest change" in AF.changed_words(md.parent), got_)
(md.parent / "text" / AF.DESCRIBED).unlink()
grew = []
for parts_, size_ in (({"C01": [1.0, 0.6], "C02": [1.1, 0.6], "C03": [0.9, 0.6]}, [0.3, 0.4, 0.25]), ({"C01": [1.0, 0.6], "C02": [1.1, 0.6], "C03": [0.9, 0.6]}, [0.4, 0.4, 0.25])):
    RI.write_json(md / "work" / "drawn_at.json", {"place": {"x": 1.0, "y": 0.6, "yaw_deg": 0}, "size_m": [0.3, 0.4, 0.25], "parts": parts_})
    FLOW.grown(md, {"place": {"x": 1.05, "y": 0.6}, "size_m": size_, "components": [{"id": "C01", "at": {"x": 1.0, "y": 0.6}}, {"id": "C02", "at": {"x": 1.23, "y": 0.52}},
                                                                                     {"id": "C03", "at": {"x": 0.9, "y": 0.6}}]})
    grew.append(RI.read_json(md / "work" / "drawn_at.json")["place"]["x"])
check("concept: a module that only grew has not moved: its middle is another one and its parts stay where they are", grew == [1.0, 1.05], grew)
RI.write_json(md / "work" / "drawn_at.json", {"place": was})
RI.write_json(md.parent / "module.json", {"envelope_mm": [300, 400, 250, 1000, 625], "seats": [{"id": "S1", "item": "I01", "at_mm": [932.5, 580, 141]}]})

def led(axis, cad=None):
    RI.write_json(md / "work" / "trace.json", {"explain": {"motions": [{"name": "holder slide", "axis": axis, **({"cad": {"axis": cad}} if cad else {})}]}})
    return AF.record_turns(md)
RI.write_json(md / "work" / "contract.json", {"joints": [{"name": "holder_slide", "axis": [0, 1, 0]}]})
turns_ = led([0, 1, 0]), led([0, -1, 0]), led([-1, 0, 0]), led([0, 1, 0], [-1, 0, 0]), led("along y")
led([-1, 0, 0])
check("stage 3: when the changed CAD leads a motion along another line than the joint of the model, the model is made again; the same line, either way round, is kept",
      turns_[0] == turns_[1] == turns_[4] == [] and len(turns_[2]) == len(turns_[3]) == 1 and AF.carry_over(md, lambda x: None) is False, turns_)

def stood(at, now, before=None, ref=None, name="pump turn"):
    """The joint of a pump at `at` mm after a fix of the CAD whose record gives its motion the line through `now`, and through `before` until then."""
    mot = lambda p: {"explain": {"motions": [{"name": "pump turn", "axis": [0, 0, 1], "range": None, "cad": {"axis": [0, 0, 1], "point_mm": p, "range": None}}]}}  # noqa: E731
    RI.write_json(md / "work" / "contract.json", {"joints": [{"name": name, "type": "continuous", "axis": [0, 0, 1], "origin_m": [v / 1000 for v in at],
                                                              "evidence": [{"ref": ref}] if ref else []}, {"name": "lift", "type": "prismatic", "axis": [0, 0, 1]}]})
    RI.write_json(md / "work" / "trace.json", mot(now))
    RI.write_json(md / "logs" / "reopen_f1.json", {"round": "f1", "record": AF.viewed(mot(before)) if before else {"motions": {}}})
    said = []
    AF.follow_points(md, said.append)
    return [round(v * 1000, 3) for v in RI.read_json(md / "work" / "contract.json")["joints"][0]["origin_m"]], said
old_, new_ = [1108, 1953, 1183], [1159, 1964, 1183]
(md / "logs").mkdir(exist_ok=True)
stood_ = (stood(old_, new_, old_), stood(old_, new_), stood(old_, new_, old_, "pump turn", "rotor"), stood([1108, 1953, 1000], old_, old_), stood([1120, 1953, 1183], new_, old_))
check("stage 3: a joint turns about the line the fixed CAD gives its motion: it follows from the line it stood on, also under another name and from a record that did "
      "not keep the line yet; a point further along the same line is the same line, and a joint that was set apart from the record is left and named",
      [x[0] for x in stood_] == [new_, new_, new_, [1108, 1953, 1000], [1120, 1953, 1183]] and [len(x[1]) for x in stood_] == [1, 1, 1, 0, 1]
      and "by 52.2 mm" in stood_[0][1][0] and stood_[4][1][0].startswith("Note: not taken over"), stood_)
(md / "logs" / "reopen_f1.json").unlink()
(md / "logs").rmdir()
for f_ in ("contract.json", "trace.json"):
    (md / "work" / f_).unlink()

import reach as REACH_  # noqa: E402

arm6 = ARM_.load(json.loads((TOOL.parent / "robots" / "ufactory_xarm6" / "robot.json").read_text(encoding="utf-8")))
box6 = REACH_.link_boxes(TOOL.parent / "robots" / "ufactory_xarm6")
mv6 = {"item": "I01.1", "shape": "cylinder", "size_m": [0.028, 0.061], "grip": "top", "grip_below_top": 0.015, "from": [0.35, -0.2, 0.05], "to": [0.35, 0.2, 0.05]}
got6 = ARM_.plan(arm6, np_.eye(4), [mv6])
tip = max((np_.asarray(ARM_.fk(arm6, f[1:-1], f[-1])["tcp"], float)[:3, 3] for f in got6["frames"]), key=lambda x: -abs(x[1]))  # somewhere on the way across
bar = np_.array([[tip[0], tip[1], tip[2] + 0.08 + 0.002 * k] for k in range(10)])
cad_ = TMP / "touch" / "modules" / "M07_rail" / "opus" / "work"
cad_.mkdir(parents=True)
RI.write_json(TMP / "touch" / "project.json", {"model": "opus"})
RI.write_json(cad_ / "trace.json", {"parts": [{"name": "frame", "box_m": [[-1, -1, -1], [2, 2, 2]]}, {"name": "rail", "box_m": [(bar.min(axis=0) - 0.001).tolist(), (bar.max(axis=0) + 0.001).tolist()]}]})
mods_ = {"M07": {"pose": np_.eye(4).tolist(), "bodies": {"base": {"points": bar}}}}
meets_ = REACH_.touching([("M07 base", bar), ("far away", bar + 5.0)], box6)
met_ = SY.what_it_touches(TMP / "touch", mods_, meets_(arm6, np_.eye(4), got6["frames"][::4]), {})
check("system: of a motion that runs into something the smallest part it meets is named, where, how deep and by which link of the arm; nothing else is",
      len(met_) == 1 and met_[0]["module"] == "M07" and met_[0]["part"] == "rail" and 0 < met_[0]["deep_mm"] < 100 and met_[0]["from_mm"][0] == round(tip[0] * 1000)
      and SY.touch_words({"touches": met_}).startswith("The motion shown runs into rail of M07 by ")
      and REACH_.touching([("far away", bar + 5.0)], box6)(arm6, np_.eye(4), got6["frames"][::4]) == {}, met_)
post_ = np_.array([[0.35 + 0.035 * np_.cos(k), -0.2 + 0.035 * np_.sin(k), z] for k in np_.linspace(0, 6.28, 90) for z in (0.085, 0.09)])  # a ring round the item
near_ = REACH_.nearest(arm6, np_.eye(4), mv6, REACH_.touching([("M07 base", post_), ("M07 wall", post_ + [0.0, 0.4, 0.0])], box6))
check("system: of the ways that all run into something the one that does so least is found, with the turn of the tool",
      near_ is not None and (near_[0] in range(0, 360, 30) and max(float(d.max()) for _, d in near_[2].values())
                        == min(max(float(d.max()) for _, d in g.values()) for _, _, q in ARM_.ways(arm6, np_.eye(4), mv6)
                               if (g := REACH_.touching([("M07 base", post_), ("M07 wall", post_ + [0.0, 0.4, 0.0])], box6)(arm6, np_.eye(4), q)))), near_ and near_[:2])

vals = TMP / "set.json"
RI.write_json(vals, {"values": [{"rule": "limits", "joint": "lift", "answer": [0, 0.05], "text": "more stroke"}, {"rule": "mass", "body": "arm", "answer": 1.2},
                               {"rule": "motions", "answer": [{"joint": "lift", "to": 0.05, "start_s": 0}]}]})
(md / "logs").mkdir()
t1 = RI.read_json(FLOW.set_table(md.parent, "opus", argparse.Namespace(set=str(vals), by=None)))
t2 = RI.read_json(FLOW.set_table(md.parent, "opus", argparse.Namespace(set=str(vals), by="tester")))
t3 = RI.read_json(FLOW.set_table(md.parent, "opus", argparse.Namespace(set=None, by=None)))
try:
    RI.write_json(vals, {"values": [{"joint": "lift"}]})
    FLOW.set_table(md.parent, "opus", argparse.Namespace(set=str(vals), by=None))
    bad = None
except SystemExit as e:
    bad = str(e)
check("sim --set: the person's values become the table the module runner applies by itself, one row per value with its rule and its joint "
      "or body; sent by someone else they are no person's; without a file nothing changes and the package is only built again",
      t1["schema"] == AF.MEASURE_SCHEMA and t1["module"] == "M01_box" and t1["reopen"] == ["limits", "mass", "motions"] and t1["change"] and not t3["change"]
      and [(r["rule"], r.get("joints"), r.get("bodies"), r["answered_by"]) for r in t1["answers"]]
      == [("limits", ["lift"], None, "person"), ("mass", None, ["arm"], "person"), ("motions", None, None, "person")]
      and {r["answered_by"] for r in t2["answers"]} == {"unattended"} and t3["answers"] == [] and t3["reopen"] == [] and bad and "rule" in bad, (t1, bad))

check("Isaac job: a drive target carries the limits of its model, how far each is to be trusted, and the joint it follows",
      SY.drive_of({"limits": {"effort": 42.0, "velocity": 0.05}, "mimic": {"joint": "jaws", "multiplier": 1.0, "offset": 0.0}},
                  {"effort": {"basis": "source"}, "velocity": {"basis": "calculated"}})
      == {"effort": 42.0, "velocity": 0.05, "basis": {"effort": "source", "velocity": "calculated"}, "mimic": {"joint": "jaws", "multiplier": 1.0, "offset": 0.0}}
      and SY.drive_of({}, {}) == {"effort": None, "velocity": None, "basis": {"effort": None, "velocity": None}})
check("Isaac job: a joint without an actuator is said to be passive, with the spring the model gives it; a passive step stays a step of its "
      "operation, said to be passive",
      SY.drive_of({"limits": {"effort": 0.0}, "actuated": False, "spring": {"stiffness": 0.3, "damping": 0.01}}, {})
      == {"effort": 0.0, "velocity": None, "basis": {"effort": None, "velocity": None}, "passive": True, "spring": {"stiffness": 0.3, "damping": 0.01}}
      and SY.sequence("O29", [{"joint": "lever", "to": 0.48, "start_s": 0.0, "operation": "O29", "passive": True}], {"lever": {}}, {})
      == [{"joint": "lever", "to": 0.48, "speed": None, "wait_s": 0.0, "passive": True}]
      and "nothing drives" in SY.blocked_words({"body": "lever", "module": "M12", "joint": "lever", "how": "passive", "operations": []}, "O29")
      and "nothing drives" not in SY.blocked_words({"body": "lever", "module": "M12", "joint": "lever", "how": "passive", "operations": ["O29"], "at": 0.0}, "O31"))

job = TMP / "job"
job.mkdir()
shutil.copy2(TOOL.parent / "3_sim" / "simulator" / "isaac_motion.py", job / "isaac_motion.py")
hold = [{"name": "jaws", "type": "prismatic", "target": 0.0, "effort": 42.0}, {"name": "jaws (right)", "type": "prismatic", "target": 0.0,
                                                                              "mimic": {"joint": "jaws", "multiplier": 1.0, "offset": 0.0}},
        {"name": "shake (u)", "type": "prismatic", "target": 0.0, "effort": 40.0}, {"name": "shake (v)", "type": "prismatic", "target": 0.0, "effort": 40.0}]
wave = {"urdf": "M01_base", "amplitude": 0.002, "frequency_hz": 25.0, "ramp_s": 0.5, "start_s": 4.0, "seconds": 10.0}
entry = {"name": "system", "urdfs": [{"name": "M01_base", "urdf": "x.urdf", "fixed_base": True, "drive_hold_targets": hold}], "seconds": 20.0,
         "items": [{"id": "I01.1", "shape": "cylinder", "size_m": [0.016, 0.1], "mass_kg": 0.02, "pose_m": SY.I4},
                   {"id": "I02.1", "shape": "cylinder", "size_m": [0.016, 0.01], "mass_kg": 0.002, "pose_m": SY.I4}],
         "moves": [{"urdf": "M01_base", "joint": "jaws", "from": 0.0, "to": 0.004, "start_s": 1.0, "seconds": 1.0}],
         "waves": [{**wave, "joint": "shake (u)", "phase_deg": 90}, {**wave, "joint": "shake (v)", "phase_deg": 0}],
         "attach": [{"item": "I02.1", "to": {"item": "I01.1"}, "t0": 0.0, "t1": None}, {"item": "I01.1", "to": {"urdf": "M01_base", "link": "finger"}, "t0": 2.0, "t1": 3.5}],
         "sets": [], "expect": [{"row": 2, "item": "I01.1", "t": 3.5, "pose": SY.I4}]}
RI.write_json(job / "job.json", {"name": "t", "drive_hold_gains": {}, "entries": [entry]})


def selftest():
    r = subprocess.run([sys.executable, "-I", str(job / "isaac_motion.py"), "--job", str(job / "job.json"), "--selftest"], capture_output=True, text=True)
    return r.returncode, (json.loads(r.stdout)["system"]["plan"] if r.stdout.strip().startswith("{") else r.stderr[-400:])


rc, plan = selftest()
entry["moves"].append({"urdf": "M01_base", "joint": "jaws (right)", "from": 0.0, "to": 0.004, "start_s": 1.0, "seconds": 1.0})
entry["attach"].append({"item": "I09.1", "to": {"item": "I01.1"}, "t0": 0.0, "t1": None})
RI.write_json(job / "job.json", {"name": "t", "drive_hold_gains": {}, "entries": [entry]})
rc2, plan2 = selftest()
check("Isaac job: the runner reads its own plan without Isaac Sim: the moves and waves name joints of the job, a wave reaches its amplitude, "
      "a follower is counted and is led, the items that go with something exist; a follower that is driven itself and an item that is not "
      "there are named as problems",
      rc == 0 and plan["problems"] == [] and (plan["moves"], plan["waves"], plan["followers"], plan["leaders_moved"], plan["model_limits"], plan["attach"],
                                              plan["expect"], plan["items"], plan["seconds"]) == (1, 2, 1, 1, 3, 2, 1, 2, 20.0)
      and rc2 == 1 and len(plan2["problems"]) == 2 and "must not be driven" in plan2["problems"][0] and "I09.1" in plan2["problems"][1], (rc, plan, rc2, plan2))

pk = TMP / "proj" / "pkg"
(pk / "meshes").mkdir(parents=True)


def box_obj(name, lo, hi, at=None):
    v = [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    f = [(1, 2, 4), (1, 4, 3), (5, 8, 6), (5, 7, 8), (1, 5, 6), (1, 6, 2), (3, 4, 8), (3, 8, 7), (1, 3, 7), (1, 7, 5), (2, 6, 8), (2, 8, 4)]
    ((at or pk) / "meshes" / name).write_text("".join(f"v {a} {b} {c}\n" for a, b, c in v) + "".join(f"f {a} {b} {c}\n" for a, b, c in f), encoding="utf-8")


box_obj("base_c000.obj", (-0.05, -0.05, 0.0), (0.05, 0.05, 0.01))
box_obj("base_c001.obj", (0.013, -0.05, 0.01), (0.05, 0.05, 0.02))
box_obj("base_c002.obj", (-0.05, -0.05, 0.01), (-0.0145, 0.05, 0.02))
(pk / "base.urdf").write_text('<robot name="x"><link name="base">' + "".join(
    f'<collision><origin xyz="0 0 0"/><geometry><mesh filename="meshes/base_c00{k}.obj"/></geometry></collision>' for k in range(3)) + "</link></robot>", encoding="utf-8")
import numpy as np  # noqa: E402

mod = {"pose": np.eye(4), "bodies": {"base": {"points": np.zeros((1, 3)), "support": None}}, "joints": {}, "home": {}, "zero": {}}
rep = {"bodies": {"base": {"frame_origin_world_m": [0.0, 0.0, 0.0]}}, "seats": [{"id": "S01", "passed": True}]}
spots = {"S01": {"on": None, "module": "M01", "item": "I01", "x": 0.0, "y": 0.0, "z": 0.01}}
kinds = {"I01": {"shape": "cylinder", "size_mm": [28, 60]}}
tight, looked = SY.seat_room(TMP / "proj", [{"id": "M01", "package": "pkg"}], {"M01": mod}, {"M01": rep}, spots, kinds, {})
check("system: a collision piece that reaches into the place of an item on its seat is found, with how deep and at which height; a piece "
      "that stays clear of it is not", looked == 1 and len(tight) == 1 and tight[0]["seat"] == "S01" and tight[0]["body"] == "base"
      and 0.9 <= tight[0]["depth_mm"] <= 1.1 and tight[0]["to_mm"] <= 10.0, tight)
check("system: a piece the item only comes within half a millimetre of does not keep it out",
      SY.seat_room(TMP / "proj", [{"id": "M01", "package": "pkg"}], {"M01": mod}, {"M01": rep}, {"S01": {**spots["S01"], "x": -0.0007}}, kinds, {})[0] == [])
check("system: the body that holds the item at its seat is left out only when it is a body of the seat's own module: a seat that lies on a "
      "body of another module with the same name is still looked at",
      SY.seat_room(TMP / "proj", [{"id": "M01", "package": "pkg"}], {"M01": mod}, {"M01": rep}, spots, kinds, {"S01": {"module": "M01", "body": "base", "holds": True}})[0] == []
      and [x["body"] for x in SY.seat_room(TMP / "proj", [{"id": "M01", "package": "pkg"}], {"M01": mod}, {"M01": rep}, spots, kinds,
                                           {"S01": {"module": "M02", "body": "base", "holds": True}})[0]] == ["base"])
old =SY.seat_room(TMP / "proj", [{"id": "M01", "package": "pkg"}], {"M01": mod}, {"M01": {"bodies": rep["bodies"]}}, {"S01": {**spots["S01"], "x": -0.0007}}, kinds, {})[0]
check("system: a package whose report does not say what its build did at the seats was built by a tool that did not keep them free: the "
      "module is listed with those seats, so that it is built again", [(x["module"], x["unkept"], x["body"]) for x in old] == [("M01", ["S01"], None)], old)

pbox = SY.package_box(pk, rep)
check("system: the box of a package comes from its visual meshes, else its collision pieces, each in the frame of its body; a package of "
      "which nothing can be placed gives none",
      pbox and [round(v, 4) for v in pbox[0]] == [-0.05, -0.05, 0.0] and [round(v, 4) for v in pbox[1]] == [0.05, 0.05, 0.02]
      and SY.package_box(pk, {"bodies": {"base": {"frame_origin_world_m": [1.0, 0.0, 0.0]}}})[1][0] == 1.05 and SY.package_box(pk, {}) is None, pbox)

pk2 = TMP / "proj" / "pkg2"
(pk2 / "meshes").mkdir(parents=True)
box_obj("post.obj", (-0.02, -0.02, 0.0), (0.02, 0.02, 0.03), pk2)
(pk2 / "base.urdf").write_text('<robot name="y"><link name="post"><collision><origin xyz="0 0 0"/><geometry><mesh filename="meshes/post.obj"/>'
                               "</geometry></collision></link></robot>", encoding="utf-8")


def corners(lo, hi):
    return np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])


m1 = {**mod, "bodies": {"base": {"points": np.vstack([corners((-0.05, -0.05, 0.0), (0.05, 0.05, 0.01)), [[0.0, 0.0, 0.005]]]), "support": None}}}
C = FLOW.concept_tool()


def pair(dx):
    T = np.eye(4)
    T[0, 3] = dx
    m2 = {**mod, "pose": T, "bodies": {"post": {"points": corners((-0.02, -0.02, 0.0), (0.02, 0.02, 0.03)), "support": None}}}
    rows_ = [{"id": "M01", "size_m": [0.1, 0.1, 0.02], "box_m": [[-0.05, -0.05, 0.0], [0.05, 0.05, 0.02]], "pose": SY.I4, "package": "pkg"},
             {"id": "M02", "size_m": [0.04, 0.04, 0.03], "box_m": [[-0.02, -0.02, 0.0], [0.02, 0.02, 0.03]], "pose": T.tolist(), "package": "pkg2"}]
    cs = [{**c, "select": None, "at_m": None} for c in SY.box_checks({}, rows_, C) if c["check"] == "clear_of_each_other"]
    SY.shape_checks(TMP / "proj", rows_, {"M01": m1, "M02": m2}, {"M01": rep, "M02": {"bodies": {"post": {"frame_origin_world_m": [0.0, 0.0, 0.0]}}}}, cs)
    return cs[0]


hit, clear = pair(0.0), pair(0.06)
check("system: two modules whose boxes overlap are judged by their placed shapes: a body that reaches into a collision piece of the other fails "
      "the pair with the depth and the place; shapes that stay clear pass although the boxes overlap",
      hit["status"] == "fail" and "reaches 5.0 mm into post of M02" in hit["reason"] and hit["select"] == {"module": "M01", "body": "base"}
      and hit["at_m"] == [0.0, 0.0, 0.005] and clear["status"] == "pass" and "do not reach into each other" in clear["reason"]
      and "overlap by about" in clear["reason"], (hit, clear))

import math  # noqa: E402

share, sec = SY.move_time(112.0, 1.047, 1.047, True)
check("replay: a move takes the time its joint needs at its speed limit when it is eased in and out; a turn without ends that needs longer "
      "than LONG_S is shown at that speed (its peak is the limit, not over it) for LONG_S and less than one turn more, only full turns are left "
      "out, and the row keeps what share of it was shown",
      SY.LONG_S <= sec < SY.LONG_S + math.pi / 2 * math.tau / 1.047 and abs(math.remainder(112.0 * (1 - share), math.tau)) < 1e-9 and abs(math.pi / 2 * 112.0 * share / sec - 1.047) < 1e-9
      and SY.move_time(0.3, 0.3, 0.3, False) == (1.0, math.pi / 2) and SY.move_time(0.001, 0.3, 0.3, False) == (1.0, 0.5)
      and SY.move_time(0.03, 0.3, None, False, least=0.01) == (1.0, 0.03 / 0.3)
      and SY.move_time(1.0, None, None, True) == (1.0, SY.MOVE_S), (share, sec))
fan = SY.move_time(1047.2, 333.3, 523.6, True, 360.0)[1]
check("replay: a fan is brought to its speed no faster than its motor can", abs(math.pi ** 2 / 2 * 1047.2 / fan ** 2 - 360.0) < 1e-6, fan)
grip = SY.ARM.robot_of(Path(SY.__file__).resolve().parents[1] / "robots", {"robot": "ufactory_xarm6"})["kinematics"]["tool"]["opening_mm"]
check("arm: a gripper closes as far as its maker says, also when the faces of its meshes stay apart", grip == {"at_open": 87.3, "at_closed": 0.0}, grip)
check("replay: the speed limit of a joint is the one its model states, also a high one (a spinner); only the value the model writer puts "
      "where nothing gives the speed counts as no limit",
      SY.speed_limit({"velocity": 0.3}) == 0.3 and SY.speed_limit({"velocity": 125.0}) == 125.0 and SY.speed_limit({"velocity": 999.0}) == 999.0
      and SY.speed_limit({"velocity": 1000.0}) is None and SY.speed_limit({"velocity": None}) is None and SY.speed_limit({}) is None)

import numpy as np  # noqa: E402
import reach as REACH  # noqa: E402

disc, tall = [0.016, 0.001], [0.028, 0.061]
mid, faces = np.array([[0.0, 0.0, 0.0005]]), np.array([[0.0, 0.0, 0.0], [0.0, 0.0, 0.001], [0.0079, 0.0, 0.0005]])
grip = {"tcp": np.eye(4)}
in_item = lambda P, T, size, slim=0.001, **kind: (SY.off_item(P, T, SY.form_of({"size_mm": [1000 * v for v in size], **kind}), slim) < 0)  # noqa: E731
check("an item keeps an inside however thin it is: the margins at its bottom and its top (what only touches it is not inside) are as they were "
      "from 6 mm of height on, and below they shrink together to half of the height; the same in the test of the bodies of a module, of "
      "what stands in the way of the item in the gripper and of the arm's own links",
      REACH.inner_height(0.061) == (0.002, 0.061 - 0.001) and REACH.inner_height(0.006) == (0.002, 0.006 - 0.001)
      and [round(v, 6) for v in REACH.inner_height(0.003)] == [0.001, 0.0025] and [round(v, 6) for v in REACH.inner_height(0.001)] == [0.000333, 0.000833]
      and in_item(mid, np.eye(4), disc).tolist() == [True] and in_item(faces, np.eye(4), disc).tolist() == [False, False, False]
      and in_item(np.array([[0.0, 0.0, 0.03], [0.0, 0.0, 0.0015], [0.0, 0.0, 0.0605]]), np.eye(4), tall).tolist() == [True, False, False]
      and REACH.tester([("M01 pin", mid)], {})(grip, np.eye(4), {"size_m": disc}) == "M01 pin"
      and REACH.tester([("M01 pin", faces)], {})(grip, np.eye(4), {"size_m": disc}) is None
      and [REACH.tester([], {k: [(np.full(3, -0.0002), np.full(3, 0.0002))] for k in ("tool", "upper")}, depth={"tool": 6, "upper": 0})(
          {"tool": np.array(SY.spot(0.0, 0.0, 0.5)), "upper": np.array(SY.spot(0.0, 0.0, z))}, np.eye(4), {"size_m": disc}) for z in (0.0005, 0.0012)]
      == ["the arm's own upper", None],
      (REACH.inner_height(0.001), in_item(mid, np.eye(4), disc).tolist()))

sheet, walls = [0.001, 0.025, 0.075], np.array([[x, y, 0.02] for x in (-0.00075, 0.00075) for y in (-0.01, 0.0, 0.01)])
check("a sheet is tested at its own thickness: 1 mm glass goes down a slot of 1.5 mm, and what is in the glass is still found, in the hand and in the scene",
      [round(REACH.inner_half(v), 6) for v in (0.025, 0.004, 0.001)] == [0.0115, 0.001, 0.00025]
      and REACH.tester([("M01 slot", walls)], {})(grip, np.eye(4), {"size_m": sheet}) is None
      and not in_item(walls, np.eye(4), sheet).any()
      and REACH.tester([("M01 pin", walls * [0, 1, 1])], {})(grip, np.eye(4), {"size_m": sheet}) == "M01 pin"
      and in_item(walls * [0, 1, 1], np.eye(4), sheet).all())

cup = SY.form_of({"size_mm": [46, 75], "hollow": {"wall_mm": 3, "floor_mm": 4}})
into = SY.off_item(np.array([[0.0, 0.0, 0.03], [0.0, 0.0, 0.004], [0.0, 0.0, 0.003], [0.019, 0.0, 0.03], [0.0215, 0.0, 0.03], [0.019, 0.0, 0.083]]), np.eye(4), cup)
bottle = SY.form_of({"size_mm": [46, 75], "neck": {"d_mm": 20, "from_mm": 60}})
by = SY.off_item(np.array([[0.02, 0.0, 0.05], [0.02, 0.0, 0.0602], [0.013, 0.0, 0.07], [0.02, 0.0, 0.065], [0.005, 0.0, 0.07], [0.0, 0.0, 0.08]]), np.eye(4), bottle)
check("a cup is empty inside: what hangs in its bore is measured to its wall and its floor, what is in them is outside the bore, and what "
      "is over its mouth is measured to its rim; what stands beside a neck is measured to the neck or to the shoulder under it, whichever is nearer",
      np.allclose(into, [0.02, 0.0, -1, 0.001, -1, np.hypot(0.001, 0.008)]) and np.allclose(by, [-1, 0.0002, 0.003, 0.005, -1, 0.005]), (into.tolist(), by.tolist()))

import trimesh  # noqa: E402

pieces_dir = Path(tempfile.mkdtemp(prefix="shape_pieces_"))
_os.environ["CADTWIN_COACD_CACHE"] = str(pieces_dir)
sys.path.insert(0, str(SY.SIM / "src"))
block = lambda lo, hi: trimesh.creation.box(bounds=[lo, hi])
trimesh.util.concatenate([block([0, 0, 0], [90, 30, 40]), block([0, 25, 0], [30, 60, 40]), block([60, 25, 0], [90, 60, 40])]).export(pieces_dir / "arch.stl")
block([0, 0, 0], [4, 5, 6]).export(pieces_dir / "box.stl")
bits = [trimesh.load(f, force="mesh") for f in SY.convex_pieces(pieces_dir / "arch.stl")]
filled = [any(trimesh.proximity.signed_distance(b.convex_hull, [p])[0] > 0 for b in bits) for p in ([15, 50, 20], [75, 50, 20], [45, 10, 20], [45, 50, 20])]
check("a collision mesh with a hollow goes to Isaac Sim as convex pieces that leave the hollow free and stay within its hull; a convex one stays as it is",
      len(bits) > 1 and filled == [True, True, True, False] and all((b.bounds[0] > -0.01).all() and (b.bounds[1] < [90.01, 60.01, 40.01]).all() for b in bits)
      and SY.convex_pieces(pieces_dir / "box.stl") == [], (filled, [b.bounds.tolist() for b in bits]))
_os.environ.pop("CADTWIN_COACD_CACHE")

slow = SY.move_time(10.0, 0.1, 0.1, False)
check("replay: a long slide, or a long turn of a joint with ends, is not cut and not squeezed: it takes the time it needs",
      slow[0] == 1.0 and abs(slow[1] - math.pi / 2 * 100.0) < 1e-9 and SY.move_time(40.0, 1.0, None, False) == (1.0, 40.0), slow)

sys.path.insert(0, str(TOOL.parent / "2_cad"))
import cadkit as CK  # noqa: E402

tp = TMP / "together"


def module(folder, parts, routes=None):
    md = tp / folder / "gpt"
    (md / "logs").mkdir(parents=True)
    (md / "work").mkdir()
    RI.write_json(md / "logs" / "session.json", {"step": f"{folder}.step"})
    m = CK.Module(folder)
    for name, shape in parts:
        m.add(name, shape)
    m.save(md / f"{folder}_revised.step")
    if routes is not None:
        RI.write_json(md / "work" / "trace.json", {"routes": routes})
    return md


module("M01_a", [("plate", CK.box(200, 200, 10)), ("post", CK.box(20, 20, 100, at=(180, 90, 10)))], [{"connection": "C01", "kind": "power"}])
module("M02_b", [("plate", CK.box(200, 200, 10)), ("arm", CK.box(120, 20, 20, at=(-100, 90, 50)))], [])
docT = {"model": "gpt", "modules": [{"id": "M01", "folder": "M01_a"}, {"id": "M02", "folder": "M02_b"}, {"id": "M03", "folder": None}]}
dT = {"connections": [{"id": "C01", "kind": "power", "from": {"module": "M01", "port": "out"}, "to": {"module": "M02", "port": "in"}}]}


def together(x2):
    rows = [{"id": "M01", "pose": SY.spot(0.0, 0.0, 0.0)}, {"id": "M02", "pose": SY.spot(x2, 0.0, 0.0)}, {"id": "M03", "pose": SY.spot(1.0, 0.0, 0.0)}]
    checks = [{"id": "S01", "check": "other"}]
    SY.together_checks(tp, dT, docT, rows, {"M01": "+Z", "M02": "+Z"}, checks)
    return {c["check"]: c for c in checks[1:]}, checks


(tp / "system").mkdir()
near, all_near = together(0.25)
far, _ = together(0.40)
check("system: the CADs of the modules are set together at their places: a solid of one module that shares volume with a solid of another is "
      "found with the two parts and the module to look at; a connection of the concept that one of its two modules does not draw is found with "
      "that module; the checks are numbered on after the ones before them",
      near["solids_clear"]["status"] == "fail" and near["solids_clear"]["modules"] == ["M01", "M02"] and near["solids_clear"]["select"] == {"module": "M01"}
      and {near["solids_clear"]["overlaps"][0][k] for k in ("a", "b")} == {"post", "arm"}
      and near["connection_ends"]["status"] == "fail" and near["connection_ends"]["redo"] == ["M02"] and near["connection_ends"]["select"] == {"module": "M02"}
      and near["connection_ends"]["connection"] == "C01" and [c["id"] for c in all_near[1:]] == ["S02", "S03"]
      and RI.read_json(tp / "system" / "integration.json")["schema"] == "cadtwin.integration.v1", near)
check("system: moved apart the same two CADs are clear; a module without a CAD of its own is left out",
      far["solids_clear"]["status"] == "pass" and far["solids_clear"]["checked"] and far["solids_clear"]["select"] is None
      and [m["id"] for m in RI.read_json(tp / "system" / "integration_spec.json")["modules"]] == ["M01", "M02"], far)

mw = module("M04_w", [("plate", CK.box(300, 200, 10)), ("rail", CK.box(200, 10, 50, at=(60, 95, 10))), ("slide", CK.box(40, 40, 20, at=(100, 80, 60))),
                      ("wire", CK.tube([(30, 50, 10), (30, 50, 120), (120, 90, 120), (120, 90, 80)], 3))],
            [{"id": "W1", "kind": "signal", "from": {"part": "P1"}, "to": {"part": "P3"}, "part": "P4", "diameter_mm": 3,
              "path_mm": [[30, 50, 10], [30, 50, 120], [120, 90, 120], [120, 90, 80]], "path_m": [[0.03, 0.05, 0.01], [0.12, 0.09, 0.08]]}])
tw = {**RI.read_json(mw / "work" / "trace.json"), "parts": [{"id": f"P{i + 1}", "name": n, "box_m": [[0, 0, 0], [1, 1, i]]} for i, n in enumerate(("plate", "rail", "slide", "wire"))],
      "explain": {"motions": [{"name": "go", "type": "prismatic", "parts": ["P3"], "axis": [1, 0, 0], "range": [0, 60], "unit": "mm"}]}}
RI.write_json(mw / "work" / "trace.json", tw)
RI.write_json(tp / "pkg" / "grouping.json", {"bodies": [{"name": "base", "parts": ["M04_w/plate", "M04_w/rail"]}, {"name": "carriage", "parts": ["M04_w/slide", "M04_w/wire"]}]})
rw = SY.routes_of(tp, {"model": "gpt", "modules": [{"id": "M04", "folder": "M04_w"}]}, [{"id": "M04", "pose": SY.spot(1.0, 0.0, 0.0), "package": "pkg"}])
AF.to_view(tw, AF.UP["+Z"], None, AF.line_holds(mw))
check("system: a line between a part that stays and one that moves says what it follows, by the bodies of the model; the record of the CAD says it by parts; "
      "a CAD checked before that was looked at is looked at once, and not again",
      [h[1] for h in rw[0]["follow"]["holds"]][0] == "base" and rw[0]["follow"]["holds"][-1] == [0.2485, "carriage"] and rw[0]["follow"]["with"] == [["wire", None, [[0, 0, 0], [1, 1, 3]]]]
      and tw["routes"][0]["follow"]["holds"][-1] == [0.2485, "slide"] and (mw / "work" / "cad_lines.json").is_file() and rw[0]["path_m"][0] == [1.03, 0.05, 0.01], (rw, tw["routes"]))

import numpy as np  # noqa: E402

C = FLOW.concept_tool()
ROOM = {"outline_m": [[0, 0], [3, 0], [3, 2], [0, 2]], "height_m": 2.3, "solids": [
    {"id": "T1", "name": "table", "outline_m": [[0, 0], [1, 0], [1, 1], [0.5, 1.5], [0, 1]], "top_m": 0.9, "depth_m": 0.04},
    {"id": "B1", "name": "beam", "size_m": [2.0, 0.07], "at": {"x": 1.5, "y": 1.0}, "top_m": 2.27, "depth_m": 0.07},
    {"id": "T2", "name": "block", "outline_m": [[2, 0], [3, 0], [3, 0.5]], "top_m": 0.5}]}
TOP = {"id": "T1", "name": "table", "size_m": [1.0, 0.8], "at": {"x": 1.0, "y": 1.0}, "top_m": 0.9, "depth_m": 0.04}
LEG = {"id": "L1", "name": "leg", "size_m": [0.06, 0.06], "at": {"x": 0.6, "y": 0.7}, "top_m": 0.86}
POST = {"id": "F1", "name": "post", "size_m": [0.05, 0.05], "at": {"x": 1.4, "y": 1.3}, "top_m": 1.8, "depth_m": 0.9}
BEAM = {"id": "F2", "name": "beam", "size_m": [0.8, 0.05], "at": {"x": 1.03, "y": 1.3}, "top_m": 1.85, "depth_m": 0.05}
def frame_of(z):  # a module that stands on the floor, or on the table, with a plate whose top is at z
    return {"id": "M01", "components": [{"shape": "box", "size_mm": [40, 40, 100], "at": {"x": 1.0, "y": 1.0, "z": 0.0 if z < 0.9 else 0.9}},
                                        {"shape": "box", "size_mm": [400, 400, 10], "at": {"x": 1.0, "y": 1.0, "z": z - 0.01}}]}
hung = [[x["id"] for x in C.unheld_solids({"space": {"solids": v}, "modules": m})] for v, m in (
    ([TOP, POST, BEAM], []), ([TOP, LEG, POST, BEAM], []), ([{**TOP, "fixed_to": "the back wall"}], []),
    ([TOP], [frame_of(0.86)]), ([TOP], [frame_of(1.2)]), ([LEG], []))]
check("concept: nothing of the room hangs in the air: a table top without legs and the frame on it are named, and none when a leg reaches the "
      "floor, when the design says what carries it or when a module that stands on the floor is under it; a module on the table does not carry it",
      hung == [["T1", "F1", "F2"], [], [], [], ["T1"], []], hung)
def over(solids, at, **arm):
    return C.bending({"space": {"solids": solids}, "modules": [{"id": "M01", "asset": {"robot": "a", "at": at}, "components": []}]},
                     {"a": {"kind": "arm", "mass_kg": 30, "payload_kg": 10, **arm}})
TUBE = {"what": "80 x 80 x 5 mm steel tube", "i_cm4": 141, "e_gpa": 210}
TABLE = [{**TOP, "section": {"what": "25 mm plate", "i_cm4": 104, "e_gpa": 70}}, *({**LEG, "id": f"L{i}", "at": {"x": x, "y": y}}
                                                                                     for i, (x, y) in enumerate(((0.55, 0.65), (1.45, 0.65), (0.55, 1.35), (1.45, 1.35))))]
GATE = [{"id": i, "name": i, "size_m": [0.08, 0.08], "at": {"x": x, "y": 1.3}, "top_m": 1.8, "depth_m": 0.9} for i, x in (("P1", 0.6), ("P2", 1.4))]
BAR = {"id": "B", "name": "bar", "size_m": [0.9, 0.08], "at": {"x": 1.0, "y": 1.3}, "top_m": 1.88, "depth_m": 0.08, "section": TUBE}
ARMS = [{**BAR, "id": i, "size_m": [0.08, 0.6], "at": {"x": x, "y": 1.0}} for i, x in (("A1", 0.6), ("A2", 1.4))]
under, out_ = {"x": 1.0, "y": 1.3, "z": 1.8, "roll_deg": 180}, {"x": 1.0, "y": 0.7, "z": 1.8, "roll_deg": 180}
FRONT = {**BAR, "id": "B2", "at": {"x": 1.0, "y": 0.7}}
mid, hung_out = over([*TABLE, *GATE, BAR], under), over([*TABLE, *GATE, *ARMS, BAR, FRONT], out_)
two = over([*TABLE, *GATE, *({**g, "id": g["id"] + "f", "at": {**g["at"], "y": 0.7}} for g in GATE), *ARMS, BAR, FRONT], out_)
check("concept: how far what carries an arm bends: between its posts as a beam on two supports, outside them with the posts behind it; posts on "
      "both sides make it stiff again; an arm on a table rests on its legs; nothing is said without a section, of what the building carries and "
      "of a block that stands on the floor",
      [(r["solid"], r["feet"]) for r in mid + hung_out] == [("B", ["P1", "P2"]), ("B2", ["P1", "P2"])] and mid[0]["free_m"] == 0
      and abs(hung_out[0]["free_m"] - 0.56) < 1e-6 and abs(hung_out[0]["mm"] - 1000 * 784.8 * 0.56 ** 2 * (0.56 / 3 + 0.9) / (2.1e11 * 1.41e-6 * 2)) < 1e-6
      and abs(mid[0]["mm"] - 1000 * 784.8 * 0.88 ** 3 / (48 * 2.1e11 * 1.41e-6)) < 1e-6 and two[0]["free_m"] == 0 and two[0]["mm"] < 0.2 * hung_out[0]["mm"]
      and over(TABLE, {"x": 1.0, "y": 1.0, "z": 0.95})[0]["feet"] == ["L0", "L1", "L2", "L3"] and "mm" not in over([*TABLE, *GATE, {**BAR, "section": None}], under)[0]
      and over([{**BAR, "fixed_to": "the ceiling"}], under) == [] and over([{**TOP, "depth_m": None}], {"x": 1.0, "y": 1.0, "z": 0.9}) == [], (mid, hung_out, two))
plain_ = {"schema": "system_design.v1", "requirements": [], "evidence": [], "links": [], "operations": [], "connections": [], "workflow": [], "items": [], "functions": [],
          "space": {"outline_m": [[0, 0], [4, 0], [4, 2], [0, 2]], "height_m": 2.3, "solids": [TOP, {**LEG, "id": "FAR", "name": "a leg far away", "at": {"x": 3.8, "y": 1.9}}]},
          "modules": [{"id": i, "name": "m", "title": "a module", "kind": "automated", "role": "station", "needs_cad": True, "components": [], "motions": [], "seats": [],
                       "size_m": [0.3, 0.3, 0.2], "place": {"x": x, "y": 1.0, "yaw_deg": 0}} for i, x in (("M01", 1.0), ("M02", 1.4))]}
said_ = C.description(plain_, plain_["modules"][0])
check("concept: the description of a module names the fixed things of the room that stand near it, not every one of the room, and its neighbours",
      "Solid of the room T1 (table)" in said_ and "FAR" not in said_ and "M02 a module: envelope x 1250 to 1550 mm" in said_, said_[-1500:])
sol = SY.room_solids(ROOM, C)
V, F = (np.asarray(sol[0]["mesh"][k]) for k in ("vertices", "faces"))
edges = {}
for tri in F.tolist():
    for a_, b_ in zip(tri, tri[1:] + tri[:1], strict=True):
        edges[tuple(sorted((a_, b_)))] = edges.get(tuple(sorted((a_, b_))), 0) + 1
check("system: the fixed things of the room the concept gives (`space.solids`: an outline or a size about a place, a top and a depth, to the "
      "floor when none) become solids with a closed mesh (a cap of a concave outline cut into ears) and points on their faces; a point is "
      "inside one only within its outline and its heights; a solid without its top or with a line for an outline is refused",
      [(x["id"], x["z_m"]) for x in sol] == [("T1", [0.86, 0.9]), ("B1", [2.2, 2.27]), ("T2", [0.0, 0.5])]
      and np.allclose(sol[1]["outline_m"], [[0.5, 0.965], [2.5, 0.965], [2.5, 1.035], [0.5, 1.035]])
      and len(F) == 2 * 3 + 2 * 5 and set(edges.values()) == {2}
      and SY.in_solid([[0.5, 1.2, 0.88], [0.9, 1.3, 0.88], [0.5, 0.5, 0.95], [0.5, 0.5, 0.80]], sol[0]).tolist() == [True, False, False, False]
      and len(sol[0]["points"]) > 10000 and C.solid_errors({"id": "X", "outline_m": [[0, 0], [1, 0]], "top_m": 1}) != []
      and C.solid_errors({"id": "X", "size_m": [1, 1], "at": {"x": 0, "y": 0}, "depth_m": 0.1}) != [] and C.solid_errors(ROOM["solids"][1]) == [],
      [(x["id"], x["z_m"], x["outline_m"]) for x in sol])


def slab(lo, hi, n=0.003):  # points on the faces of a box, as solid() samples a body
    import reach as REACH
    return REACH.box_points(np.subtract(hi, lo), {"x": (lo[0] + hi[0]) / 2, "y": (lo[1] + hi[1]) / 2, "z": lo[2]}, n)


def module(bodies, moving=()):
    return {"pose": np.eye(4), "bodies": {k: {"points": v, "support": None} for k, v in bodies.items()}, "home": {}, "zero": {},
            "joints": {k: {"name": f"j_{k}", "type": "prismatic", "parent": "base", "child": k, "axis": [0, 0, 1], "origin": [0, 0, 0]} for k in moving}}


hang = np.diag([1.0, -1.0, -1.0, 1.0])
hang[:3, 3] = [1.5, 1.0, 2.18]
mods = {"M01": module({"base": slab([0.1, 0.1, 0.9], [0.4, 0.4, 1.2]), "shelf": slab([0.1, 0.1, 1.2], [0.4, 0.4, 1.25]),
                       "lamp": slab([0.1, 0.1, 1.40], [0.2, 0.2, 1.45]), "slide": slab([0.5, 0.5, 1.5], [0.6, 0.6, 1.6])}, moving=["slide"]),
        "M02": module({"base": slab([1.2, 0.2, 0.0], [1.4, 0.4, 0.3])}),
        "M03": module({"plate": slab([1.4, 0.9, 2.18], [1.6, 1.1, 2.2])})}
up = np.eye(4)
up[:3, 3] = [1.3, 0.3, 0.33]
loose, looked = SY.held_up(mods, sol, {"M03": hang, "M02": up}, 0.005)
fixed = SY.fixed_bodies(mods["M01"])
check("system: what holds up each body that no joint moves: a body on the top of a given table, one on a body that stands there, one on the "
      "floor and a plate under the beam are held; a lamp drawn in the air fails with the nearest thing under it and the gap; an arm's base hung "
      "under the plate is held, one 30 mm over its pedestal fails with that gap; a body that a joint moves is not looked at",
      fixed == ["base", "shelf", "lamp"] and looked == 7
      and [(x["module"], x.get("body"), x.get("arm", False), x["gap_mm"], x["on"], x["below"]) for x in loose] == [
          ("M01", "lamp", False, 150.0, "shelf of M01", True), ("M02", None, True, 30.0, "base of M02", True)], loose)
on_slide = [np.eye(4) for _ in range(2)]
on_slide[0][:3, 3], on_slide[1][:3, 3] = [0.55, 0.55, 1.6], [0.55, 0.55, 1.65]
ridden = [[(x["gap_mm"], x["on"]) for x in SY.held_up(mods, sol, {"M01": b}, 0.005)[0] if x.get("arm")] for b in on_slide]
check("system: an arm may stand on what a joint carries, as the slide of a rail; 50 mm over it, it stands on nothing", ridden == [[], [(50.0, "slide of M01")]], ridden)
loose2, _ = SY.held_up(mods, [], {"M03": hang}, 0.005)
loose3, _ = SY.held_up({"M04": module({"tool": slab([2.0, 1.0, 1.0], [2.1, 1.1, 1.1])})}, [], {}, 0.005,
                       {"the arm of M04 (link6)": slab([2.0, 1.0, 1.1], [2.1, 1.1, 1.3])})
check("system: without the given table and beam the same module floats (its base 900 mm over the floor) and the plate under the beam has "
      "nothing over it; a tool drawn at the flange of an arm rests on the arm",
      {(x["module"], x.get("body"), x["gap_mm"], x["on"]) for x in loose2} >= {("M01", "base", 900.0, "the floor"), ("M03", "plate", 2180.0, "the floor")}
      and loose3 == [], (loose2, loose3))
pad_, foot_ = module({"base": slab([2.0, 1.0, 0.5], [2.1, 1.1, 0.52])}), np.eye(4)
foot_[:3, 3] = [2.0, 1.0, 0.52]
loose4 = [SY.held_up({"M04": m}, [], {"M04": foot_}, 0.005, {"the arm of M04 (link1)": slab([2.0, 1.0, 0.52], [2.1, 1.1, 0.7])})[0]
          for m in (pad_, module({"base": slab([2.0, 1.0, 0.0], [2.1, 1.1, 0.52])}))]
check("system: a plate in the air does not hang from the arm that stands on it; the same arm on a pedestal that reaches the floor is held",
      [(x["body"], x["gap_mm"], x["on"]) for x in loose4[0]] == [("base", 500.0, "the floor")] and loose4[1] == [], loose4)
wide = module({"base": np.array([[0.0, 0.0, 0.3], [1.0, 0.0, 0.3], [0.0, 1.0, 0.3], [1.0, 1.0, 0.0]])})
wide["bodies"]["base"]["faces"] = np.array([[[0.0, 0.0, 0.3], [1.0, 0.0, 0.3], [0.0, 1.0, 0.3]]])
on_ = [np.eye(4) for _ in range(2)]
on_[0][:3, 3], on_[1][:3, 3] = [0.3, 0.3, 0.3], [0.3, 0.3, 0.33]
flat = [[(x["gap_mm"], x["on"]) for x in SY.held_up({"M06": wide}, [], {"M06": b}, 0.005)[0] if x.get("arm")] for b in on_]
check("system: an arm in the middle of a wide plate stands on it, however far apart the points of the plate lie; 30 mm over it, it does not",
      flat == [[], [(30.0, "base of M06")]], flat)
deep = SY.solids_clear({**mods, "M05": module({"top": slab([0.2, 0.2, 0.85], [0.6, 0.6, 0.9])})}, sol)
check("system: a module that draws a part where the room already has a solid (its own table top inside the given one) is named with the solid "
      "and how deep it goes; one that stands on it is not",
      [(x["module"], x["body"], x["solid"]) for x in deep] == [("M05", "top", "T1 (table)")] and 18 < deep[0]["depth_mm"] <= 20, deep)
bolt_ = {"M05": module({"top": slab([0.3, 0.3, 0.85], [0.31, 0.31, 0.9])})}
named_ = [("anchor", np_.array([0.3, 0.3, 0.85]), np_.array([0.31, 0.31, 0.9]), True)]
check("system: the screw that holds a module on a solid of the room may stand in it; a larger part may not",
      SY.solids_clear(bolt_, sol, lambda m: named_) == [] and len(SY.solids_clear(bolt_, sol, lambda m: [(*named_[0][:3], False)])) == 1 and len(SY.solids_clear(bolt_, sol)) == 1)


import arm as ARM  # noqa: E402

# the shape files of a robot in the Isaac job: the parts of a Collada file stand where the URDF puts them, however the reader scales
DAE = """<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1"><asset><unit name="meter" meter="1"/><up_axis>Z_UP</up_axis></asset>
<library_geometries><geometry id="g"><mesh><source id="p"><float_array id="pa" count="9">0 0 0 100 0 0 0 100 0</float_array></source><source id="n"><float_array
 id="na" count="3">0 0 1</float_array></source><vertices id="v"><input semantic="POSITION" source="#p"/></vertices></mesh></geometry></library_geometries>
<library_visual_scenes><visual_scene id="s"><node id="a"><matrix>1 0 0 %s 0 1 0 0 0 0 1 400 0 0 0 1</matrix><instance_geometry url="#g"/></node></visual_scene>
</library_visual_scenes></COLLADA>"""


def mesh_of(shift, scale, name="m.dae"):
    import xml.etree.ElementTree as ET
    src, m = TMP / name, ET.fromstring(f'<mesh filename="x" {scale}/>')
    src.write_text(DAE.replace("400", "0") % 0 if shift is None else DAE % shift, encoding="utf-8")
    out = TMP / "job_mesh" / name
    out = out.with_name(SY.job_mesh(m, src, out))
    R = ET.parse(out).getroot()
    q = lambda t: [float(x) for x in next(e for e in R.iter() if e.tag.endswith(t[0]) and e.get("id") == t[1]).text.split()]  # noqa: E731
    return out.read_bytes() == src.read_bytes(), m.get("scale"), q(("float_array", "pa")), q(("float_array", "na")), q(("matrix", None))


MM = 'scale="0.001 0.001 0.001"'
check("isaac job: a Collada file in millimetres whose parts are shifted in it is written in metres with scale 1, the shifts with the points and not "
      "the normals; one without a shift, one the URDF does not scale and one scaled unevenly are copied as they are",
      mesh_of(50, MM) == (False, "1 1 1", [0, 0, 0, 0.1, 0, 0, 0, 0.1, 0], [0, 0, 1], [1, 0, 0, 0.05, 0, 1, 0, 0, 0, 0, 1, 0.4, 0, 0, 0, 1])
      and mesh_of(None, MM)[:2] == (True, "0.001 0.001 0.001") and mesh_of(50, "")[:2] == (True, None) and mesh_of(50, 'scale="1 1 2"')[:2] == (True, "1 1 2"),
      [mesh_of(50, MM), mesh_of(None, MM)[:2], mesh_of(50, "")[:2]])

up_, hung_ = np.asarray(ARM.base_pose({"x": 1.0, "y": 2.0, "z": 0.5, "yaw_deg": 90})), np.asarray(ARM.base_pose({"x": 1.0, "y": 2.0, "z": 2.2, "yaw_deg": 90, "roll_deg": 180}))
asset_ = SY.asset_of({"asset": {"robot": "x", "at": {"x": 1.0, "y": 2.0, "z": 2.2, "yaw_deg": 0, "roll_deg": 180}}}, {})
check("an arm's base from `at`: turned about the vertical by yaw_deg; with roll_deg 180 it hangs from the face at z (its z axis down); "
      "the asset of a module carries that pose",
      np.allclose(up_[:3, :3], [[0, -1, 0], [1, 0, 0], [0, 0, 1]]) and np.allclose(hung_[:3, 2], [0, 0, -1]) and np.allclose(hung_[:3, 3], [1, 2, 2.2])
      and np.allclose(np.asarray(asset_["pose"])[:3, 2], [0, 0, -1]), (up_.tolist(), hung_.tolist(), asset_["pose"]))

def drawn_arm(coupling):
    """An arm whose last link ends 11 mm before its gripper, with or without a coupling between them."""
    import trimesh
    top = TMP / "drawn_arm"
    top.mkdir(exist_ok=True)
    for name, z0, z1 in (("wrist", -0.1, 0.0), ("palm", 0.0, 0.05), ("coupling", 0.0, 0.0115)):
        b = trimesh.creation.box((0.06, 0.06, z1 - z0))
        b.apply_translation((0, 0, (z0 + z1) / 2))
        b.export(top / f"{name}.stl")
    row = lambda f, z=0.0: {"file": f"{f}.stl", "xyz": [0.0, 0.0, z], "rpy": [0.0] * 3, "scale": [1.0] * 3}  # noqa: E731
    fixed_ = {"type": "fixed", "rpy": [0.0] * 3}
    arm = {"id": "a", "kinematics": {"base": "base", "flange": "flange", "meshes": {"wrist": row("wrist")}, "joints": [
        {"name": "j1", "type": "revolute", "parent": "base", "child": "wrist", "xyz": [0.0, 0.0, 0.5], "rpy": [0.3, 0.0, 0.0], "axis": [0.0, 0.0, 1.0], "lower": -3.0, "upper": 3.0},
        {"name": "end", "parent": "wrist", "child": "flange", "xyz": [0.0] * 3, **fixed_}]}}
    palm = {**row("palm"), **({"more": [row("coupling", -0.011)]} if coupling else {})}
    g = {"id": "g", "folder": "", "tool": {"name": "g"}, "kinematics": {"mount": {"child": "palm", "xyz": [0.0, 0.0, 0.011], "rpy": [0.0] * 3}, "joints": [],
                                                                       "meshes": {"palm": palm}, "tcp": {"parent": "palm", "xyz": [0.0, 0.0, 0.1], "rpy": [0.0] * 3}}}
    return top, ARM.with_tool(arm, g)


gaps_ = []
for coupling_ in (False, True):
    top_, arm_ = drawn_arm(coupling_)
    gaps_.append(SY.tool_gap(arm_, ARM.load(arm_), top_))
none_ = [SY.tool_gap(arm_, ARM.load(arm_), TMP / "nowhere")]
(top_ / "coupling.stl").rename(top_ / "away.stl")
none_.append(SY.tool_gap(arm_, ARM.load(arm_), top_))
(top_ / "away.stl").rename(top_ / "coupling.stl")
check("system: the gap between an arm and its gripper is read from what is drawn: 11 mm without the coupling, none with it; while a mesh of "
      "the two is not here (the coupling, or all of them) nothing is said", abs(gaps_[0] - 0.011) < 1e-4 and gaps_[1] < SY.TOOL_GAP_M / 4 and none_ == [None, None], (gaps_, none_))


def reach_flange(f):
    """Where the boxes of a gripper of the list begin on the axis of the flange it is mounted on, in mm."""
    g = RI.read_json(f)
    k, off = g["kinematics"], RI.read_json(f.with_name(f"{f.stem}.boxes.json"))["links"]
    P = ARM.fk((m := ARM.load(ARM.with_tool({"id": "a", "kinematics": {"base": "base", "flange": "flange", "joints": [
        {"name": "j", "type": "revolute", "parent": "base", "child": "flange", "xyz": [0.0] * 3, "rpy": [0.0] * 3, "axis": [0.0, 0.0, 1.0], "lower": -1.0, "upper": 1.0}]}},
        {**g, "id": f.stem, "folder": "", "tool": {"name": f.stem}, "kinematics": k}))), m["home"], m["open"])
    return min(float((np.asarray(P[n]) @ [x, y, z, 1.0])[2]) for n, bs in off.items() if n in P for lo, hi in bs
               for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])) * 1000


starts_ = {f.stem: round(reach_flange(f), 1) for f in sorted((TOOL.parent / "robots" / "_tools").glob("*.json")) if not f.name.endswith(".boxes.json")
           and f.with_name(f"{f.stem}.boxes.json").is_file()}
check("robot list: every gripper is drawn from the flange on, with the coupling its maker puts between the two (its boxes are 1 mm larger than it)",
      len(starts_) > 25 and max(starts_.values()) <= 0.0, {k: v for k, v in starts_.items() if v > 0.0})


def coupling_in_job():
    import xml.etree.ElementTree as ET
    top, _ = drawn_arm(True)
    (top / "g.urdf").write_text("<robot name='g'><link name='palm'><visual><geometry><mesh filename='palm.stl'/></geometry></visual></link></robot>", encoding="utf-8")
    drawn = {"palm": {"file": "palm.stl", "xyz": [0.0] * 3, "rpy": [0.0] * 3, "scale": [1.0] * 3,
                      "more": [{"file": "coupling.stl", "xyz": [0.0, 0.0, -0.011], "rpy": [0.0] * 3, "scale": [1.0] * 3}]}}
    out = []
    for n, x in enumerate((None, drawn)):
        job = TMP / f"coupling_job{n}"
        R = ET.parse(job / SY.job_urdf(top, {"files": {"urdf": "g.urdf"}}, job, job / "tools" / "g" / "g.urdf", top, "palm", {"palm"}, x)).getroot()
        out.append([(v.find("geometry/mesh").get("filename"), v.find("origin").get("xyz") if v.find("origin") is not None else None,
                     (job / "tools" / "g" / v.find("geometry/mesh").get("filename")).is_file()) for v in R.iter("visual")])
    return out


job_ = coupling_in_job()
check("isaac job: a coupling that the kinematics of a gripper draw and its URDF does not is drawn on the same link, once, with its file",
      job_ == [[("palm.stl", None, True)], [("palm.stl", None, True), ("coupling.stl", "0 0 -0.011", True)]], job_)


def fetched():
    AR = SY.add_robot()
    home, was = TMP / "fetch" / "robots", (AR.ROBOTS, AR.TOOLS, AR.checkout)
    old = home / "_tools" / "g"
    old.mkdir(parents=True)
    (old / "palm.stl").write_text("old", encoding="utf-8")
    (old / ".fetched").write_text("c1\n", encoding="utf-8")
    RI.write_json(home / "_tools" / "g.json", {"sources": [{"what": "description files", "url": "https://x/y", "commit": "c1"}],
                                               "kinematics": {"meshes": {"palm": {"file": "palm.stl"}}}})

    def broken(s, dst):
        dst.mkdir(parents=True)
        raise OSError("no network")

    def whole(s, dst):
        dst.mkdir(parents=True)
        for n in ("palm", "coupling"):
            (dst / f"{n}.stl").write_text("new", encoding="utf-8")
    try:
        AR.ROBOTS, AR.TOOLS, AR.checkout = home, home / "_tools", broken
        said = [AR.fetch("g")]
        RI.write_json(home / "_tools" / "g.json", {**RI.read_json(home / "_tools" / "g.json"),
                                                   "kinematics": {"meshes": {"palm": {"file": "palm.stl", "more": [{"file": "coupling.stl"}]}}}})
        try:
            AR.fetch("g")
        except OSError as e:
            said.append(str(e))
        kept = sorted(x.name for x in old.iterdir()), sorted(x.name for x in old.parent.iterdir())
        AR.checkout = whole
        said += [AR.fetch("g"), AR.fetch("g")]
        return said, kept, sorted(x.name for x in old.iterdir()), (old / "palm.stl").read_text(encoding="utf-8")
    finally:
        AR.ROBOTS, AR.TOOLS, AR.checkout = was


said_, kept_, now_, palm_ = fetched()
check("add_robot fetch: files that lack a mesh the kinematics name are fetched again at the same commit; what was here stays until the new files are",
      "up to date" in said_[0] and said_[1] == "no network" and kept_ == ([".fetched", "palm.stl"], ["g", "g.json"]) and "up to date" not in said_[2]
      and "up to date" in said_[3] and now_ == [".fetched", "coupling.stl", "palm.stl"] and palm_ == "new", (said_, kept_, now_, palm_))

import base64 as b64_  # noqa: E402


def drawn_as(name, sides):
    pts = np_.array([[x * sides[0], y * sides[1], z * sides[2]] for x in (0, 1) for y in (0, 1) for z in (0, 1)], "<f4") / 1000
    (TMP / name).write_text("window.CADTWIN_REVIEW = " + json.dumps({"bodies": [{"visual": {"p": b64_.b64encode(pts.tobytes()).decode()}}]}) + ";\n", encoding="utf-8")
    return name


kinds_ = {i: {"id": i, "shape": "box", "size_mm": [20, 20, 5], **x} for i, x in (("I01", {"file": "a.step"}), ("I02", {"file": "b.step"}), ("I03", {}), ("I04", {}))}
pages_ = {"I01": drawn_as("i1.js", (200, 200, 50)), "I02": drawn_as("i2.js", (20, 20, 5)), "I03": drawn_as("i3.js", (20, 20, 7)), "I04": drawn_as("i4.js", (200, 200, 5))}
sized_ = SY.item_sizes(TMP, {}, [{"id": "M02", "as_items": {"plate": ["I03.1"], "wafer": ["I04.1"]}}], kinds_, pages_, FLOW.concept_tool())
check("system: an item whose file or whose drawing in a CAD is of another size than the design fails and is shown in the size of the design; "
      "a CAD that leaves a cap off does not fail",
      [(c["status"], c["modules"]) for c in sized_] == [("fail", []), ("pass", []), ("pass", ["M02"]), ("fail", ["M02"])] and list(pages_) == ["I02", "I03"], sized_)

print(json.dumps({"passed": sum(ok), "total": len(ok)}))
if all(ok):
    shutil.rmtree(TMP, ignore_errors=True)
else:
    print(f"fixture kept: {TMP}")
sys.exit(0 if all(ok) else 1)
