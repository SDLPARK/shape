import os as _os; _os.environ.setdefault("SHAPE_REVIEW", "off"); _os.environ.setdefault("SHAPE_KEPT", "off")
import contextlib
import copy
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import arm as ARM  # noqa: E402
import run as FLOW  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="cadtwin_concept_test_")).resolve()
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


@contextlib.contextmanager
def quiet():
    sys.stdout.flush()
    keep, null = os.dup(1), os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 1)
    try:
        yield
    finally:
        os.dup2(keep, 1)
        os.close(keep)
        os.close(null)


CT = FLOW.concept_tool()
BASE = {"schema": "cadtwin.concept.v5", "requirements": [{"id": "R01", "text": "treat every jar and soak them", "group": "workflow", "level": "must"}],
        "modules": [
            {"id": "M01", "name": "station", "kind": "new", "needs_cad": True, "requirements": ["R01"], "purpose": "Treats jars.",
             "principle": "A lift and a clamp.", "components": [{"id": "C01", "name": "plate", "role": "carries the jars", "source": "make"}],
             "sequence": ["the lift carries a jar"], "motions": [{"name": "lift", "type": "prismatic", "range": "0.1 m"}, {"name": "clamp", "type": "prismatic", "range": "5 mm"}],
             "input_state": "closed jar", "output_state": "closed jar", "requires": [{"id": "M01-R01", "text": "holds two jars", "from": ["R01"]}],
             "size_m": [0.4, 0.3, 0.3], "place": {"x": 0.2, "y": 0.15, "yaw_deg": 0}, "power_w": 40, "cost": {"low": 1, "high": 2},
             "seats": [{"id": "S01", "name": "tray", "item": "I01", "x": 0.05, "y": 0.05, "z": 0.02, "grid": [2, 1], "pitch_mm": [50, 0], "filled": True},
                       {"id": "S02", "name": "work place", "item": "I01", "x": 0.25, "y": 0.15, "z": 0.02},
                       {"id": "S03", "name": "lid holder", "item": "I02", "x": 0.25, "y": 0.15, "z": 0.15}]},
            {"id": "M02", "name": "arm", "kind": "existing", "needs_cad": False, "requirements": [], "size_m": [0.2, 0.2, 0.3],
             "place": {"x": 0.7, "y": 0.2, "yaw_deg": 0}, "power_w": 100, "cost": {"excluded": True}}],
        "items": [{"id": "I01", "name": "jar", "shape": "cylinder", "size_mm": [30, 50],
                   "seats": [{"id": "S20", "name": "lid on the jar", "item": "I02", "at_mm": [0, 0, 45], "filled": True}]},
                  {"id": "I02", "name": "lid", "shape": "cylinder", "size_mm": [32, 10]}],
        "batch": {"item": "I01", "count": 2, "ends": [{"item": "I01", "seat": "S01"}, {"item": "I02", "seat": "S20"}]},
        "links": [], "space": {"outline_m": [[0, 0], [1, 0], [1, 0.5], [0, 0.5]], "height_m": 0.5},
        "workflow": [{"n": 1, "text": "treat every jar", "requirement": "R01", "module": "M01", "per": "sample"},
                     {"n": 2, "text": "soak them until they are done", "requirement": "R01", "module": "M01", "per": "batch"}],
        "operations": [
            {"id": "O01", "step": 1, "kind": "transfer", "item": "I01", "from": "S01", "to": "S02", "by": "M01", "motions": ["lift"], "text": "to the work place"},
            {"id": "O02", "step": 1, "kind": "transfer", "item": "I02", "from": "S20", "to": "S03", "by": "M01", "motions": ["clamp"], "text": "the lid comes off"},
            {"id": "O03", "step": 1, "kind": "act", "module": "M01", "motions": [], "item": "I01", "from": "S02", "text": "it is treated for 30 s"},
            {"id": "O04", "step": 1, "kind": "transfer", "item": "I02", "from": "S03", "to": "S20", "by": "M01", "motions": ["clamp"], "text": "the lid goes back on"},
            {"id": "O05", "step": 1, "kind": "transfer", "item": "I01", "from": "S02", "to": "S01", "by": "M01", "motions": ["lift"], "text": "back to the tray"},
            {"id": "O06", "step": 2, "kind": "act", "module": "M01", "motions": ["lift"], "text": "they soak for 10 min"},
            {"id": "O07", "step": 2, "kind": "act", "module": "M01", "motions": [], "text": "after 60 s a camera looks; if one is not done, again, at most 4 times"}]}


def design(change=None, timed=True):
    d = copy.deepcopy(BASE)
    if timed:
        ops = {o["id"]: o for o in d["operations"]}
        ops["O03"].update(seconds=30, basis="estimate")
        ops["O06"].update(seconds=600, basis="source")
        ops["O07"].update(wait_s=60)
        d["repeats"] = [{"id": "X01", "operations": ["O06", "O07"], "until": "every jar is done", "decided_by": "O07", "max": 4, "expect": 2, "else": "fail"},
                        {"id": "X02", "operations": ["O03"], "until": "the jar weighs enough", "decided_by": "O03", "max": 3}]
        d["clearances"] = {"passing_mm": 3.0, "basis": "estimate", "why": "tolerance of the jar height"}
    if change:
        change(d)
    return CT.check(d)


def first(d):
    return d["checks"][0]["status"], d["checks"][0]["reason"]


d3 = design(timed=False)
r3 = d3["process"]["rows"]
check("a design without times and repeats: one row per operation and sample, no loop, no time; the checker adds the default "
      "clearance, the stated times (none) and the loops (none)",
      first(d3)[0] == "pass" and len(r3) == 12
      and [(r["n"], r["sample"], r["operation"]) for r in r3[:6]] == [(1, 1, "O01"), (2, 1, "O02"), (3, 1, "O03"), (4, 1, "O04"), (5, 1, "O05"), (6, 2, "O01")]
      and all(r["status"] == "pass" for r in r3) and not any(k in r for r in r3 for k in ("loop", "round", "decides", "seconds", "wait_s"))
      and d3["process"]["loops"] == [] and d3["process"]["stopped"] is None and all(e["ok"] for e in d3["process"]["end"])
      and d3["clearances"] == {"passing_mm": 2.0, "basis": "default"} and d3["totals"]["time_s"] == {"stated": 0, "worst": 0}
      and not any("repeat" in c["reason"] or "state a time" in c["reason"] for c in d3["checks"])
      and "wait (s)" not in CT.system(d3) and "Fixed duration" not in CT.description(d3, d3["modules"][0]), (first(d3), len(r3), d3["totals"]))

d4 = design()
r4, lp = d4["process"]["rows"], {x["id"]: x for x in d4["process"]["loops"]}
check("an operation carries its seconds and its wait into its rows; a repeat is played the rounds the design expects (1 when it names "
      "none), every row with its loop and round, the row that decides with the outcome, marked as assumed",
      first(d4)[0] == "pass" and len(r4) == 14 and [r["n"] for r in r4] == list(range(1, 15))
      and [(r["operation"], r["sample"], r.get("loop"), r.get("round"), r.get("seconds"), r.get("wait_s")) for r in r4[2:3] + r4[10:]] == [
          ("O03", 1, "X02", 1, 30, None), ("O06", None, "X01", 1, 600, None), ("O07", None, "X01", 1, None, 60),
          ("O06", None, "X01", 2, 600, None), ("O07", None, "X01", 2, None, 60)]
      and [(r["n"], r["decides"]) for r in r4 if r.get("decides") and r["loop"] == "X01"] == [
          (12, {"loop": "X01", "met": False, "assumed": True}), (14, {"loop": "X01", "met": True, "assumed": True})]
      and lp["X01"] == {"id": "X01", "operations": ["O06", "O07"], "until": "every jar is done", "decided_by": "O07", "max": 4, "expect": 2, "played": 2, "met": True}
      and lp["X02"]["expect"] == 1 and lp["X02"]["played"] == 1 and d4["process"]["stopped"] is None
      and all(r["status"] == "pass" for r in r4) and all(e["ok"] for e in d4["process"]["end"]), [(r["n"], r["operation"], r.get("loop"), r.get("round")) for r in r4])
w1, w3, wn, w9 = (CT.walk(d4, o) for o in ({"X01": 1}, {"X01": 3, "X02": 2}, {"X01": "never"}, {"X01": 9}))
check("walk with outcomes: the rounds until the condition is met, per repeat; row numbers stay consecutive; a repeat inside the steps "
      "done per sample is played for every sample",
      len(w1["rows"]) == 12 and w1["loops"][0]["played"] == 1 and len(w3["rows"]) == 10 + 2 + 6
      and [r["n"] for r in w3["rows"]] == list(range(1, 19)) and [(r["sample"], r["round"]) for r in w3["rows"] if r.get("loop") == "X02"] == [(1, 1), (1, 2), (2, 1), (2, 2)]
      and [r["decides"]["met"] for r in w3["rows"] if r.get("decides") and r["loop"] == "X01"] == [False, False, True]
      and w3["stopped"] is None and all(e["ok"] for e in w3["end"]), ([len(w["rows"]) for w in (w1, w3)], w3["loops"]))
check("walk: a condition that is never met, or not within the limit, is played up to the limit; the last round decides no, the batch "
      "stops there and no later row is written",
      all(len(w["rows"]) == 10 + 8 and w["stopped"] == {"loop": "X01", "row": 18, "why": "not met after 4 rounds: every jar is done"}
          and [r["decides"]["met"] for r in w["rows"] if r.get("decides") and r["loop"] == "X01"] == [False] * 4
          and w["loops"][0]["played"] == 4 and w["loops"][0]["met"] is False for w in (wn, w9)), (wn["stopped"], len(wn["rows"])))
ws = CT.walk(d4, {"X02": "never"})
check("walk: a repeat that fails for the first sample stops the batch before the second sample and before the later steps",
      len(ws["rows"]) == 2 + 3 and ws["stopped"]["loop"] == "X02" and ws["stopped"]["row"] == 5 and not all(e["ok"] for e in ws["end"])
      and [x["played"] for x in ws["loops"]] == [0, 3], ws["stopped"])
tm = [c for c in d4["checks"] if "state a time" in c["reason"]]
check("stage 1: the stated times are added up for a normal batch and for every repeat at its limit; only stated times, the moves are not timed",
      d4["totals"]["time_s"] == {"stated": 2 * 30 + 2 * 660, "worst": 2 * 3 * 30 + 4 * 660}
      and len(tm) == 1 and tm[0]["kind"] == "sum" and tm[0]["status"] == "pass" and "3 of 7 operations" in tm[0]["reason"], (d4["totals"], tm))
rp = [c for c in d4["checks"] if c["reason"].startswith("repeat X")]
dm = design(lambda d: d["repeats"].append({"id": "X03", "operations": ["O01"], "until": "it stands right", "decided_by": "O01", "max": 2}))
bad = [c for c in dm["checks"] if c["reason"].startswith("repeat X03")]
check("stage 1: every repeat has a check of kind process: each round up to the limit must start from where the round before ended (a "
      "move that does not come back cannot be done again)",
      [(c["kind"], c["status"]) for c in rp] == [("process", "pass")] * 2 and "at most 4 rounds, 2 expected" in rp[0]["reason"]
      and len(bad) == 1 and bad[0]["status"] == "fail" and "round 2 cannot be carried out" in bad[0]["reason"] and dm["status"] == "conditional", (rp, bad))


def wrong(change):
    d = design(change)
    return first(d)[0] == "fail" and first(d)[1]


check("stage 1: a repeat names operations that follow each other in one pass, the one of them that decides, and a limit; a time is a "
      "number of seconds; a clearance is a number with its basis; each is a format error otherwise, never a guess from the words",
      "must follow each other" in (wrong(lambda d: d["repeats"][0].update(operations=["O07", "O06"])) or "")
      and "must follow each other" in (wrong(lambda d: d["repeats"][0].update(operations=["O05", "O06"], decided_by="O06")) or "")
      and "repeat X01: needs" in (wrong(lambda d: d["repeats"][0].update(decided_by="O01")) or "")
      and "repeat X01: needs" in (wrong(lambda d: d["repeats"][0].update(expect=5)) or "")
      and "repeat X01: needs" in (wrong(lambda d: d["repeats"][0].update(max=0)) or "")
      and "one repeat only" in (wrong(lambda d: d["repeats"][1].update(operations=["O06"], decided_by="O06")) or "")
      and "seconds and wait_s" in (wrong(lambda d: d["operations"][5].update(seconds="10 min")) or "")
      and "drop_mm" in (wrong(lambda d: d["operations"][5].update(drop_mm=20)) or "") and "drop_mm" in (wrong(lambda d: d["operations"][0].update(drop_mm=0)) or "")
      and "drops 20 mm" in CT.system(design(lambda d: d["operations"][0].update(drop_mm=20)))
      and "clearances needs" in (wrong(lambda d: d.update(clearances={"passing_mm": "2 mm"})) or "")
      and first(design(lambda d: d["operations"][6].update(text="after 90 s the camera looks")))[0] == "pass")
t1, s4 = CT.description(d4, d4["modules"][0]), CT.system(d4)
check("stage 1 writes the times and the repeats into the description of the module and into system.md",
      "they soak for 10 min Fixed duration: 600 s. Part of repeat X01." in t1 and "Fixed wait before it acts: 60 s. Part of repeat X01." in t1
      and 'repeat X01: O06, O07 are done again, in this order, until "every jar is done" (O07 decides), at most 4 rounds in all.' in t1
      and "explain the steps of each of these operations once" in t1
      and "| wait (s) | takes (s) | repeat |" in s4 and "|  | 600 | X01 |" in s4 and "| 60 |  | X01 |" in s4
      and "at most 4 rounds, 2 expected; if it is still not met the batch stops as failed" in s4
      and "Stated times of one normal batch: 1380 s of fixed durations and waits, 2820 s with every repeat at its limit." in s4, t1[-1500:])

st = d4["process"]["seats"]
check("stage 1: a seat on whose item another item stands at some moment of the batch carries the height of both and what stands there; "
      "a seat the item only stands on alone does not",
      st["S01.1"]["stack_mm"] == 55.0 and st["S01.1"]["riders"] == [{"item": "I02", "shape": "cylinder", "size_mm": [32, 10], "at_mm": [0, 0, 45]}]
      and st["S02"]["stack_mm"] == 55.0 and "stack_mm" not in st["S03"] and "stack_mm" not in st["S20.1"]
      and "stack_mm" not in design(lambda d: d["items"][0]["seats"][0].update(filled=False), timed=False)["process"]["seats"]["S01.1"], st["S01.1"])
low = design(lambda d: (d["modules"][0].update(size_m=[0.4, 0.3, 0.072]), d["modules"][0]["seats"][2].update(z=0.05)))
flat = design(lambda d: (d["modules"][0].update(size_m=[0.4, 0.3, 0.072]), d["modules"][0]["seats"][2].update(z=0.05),
                         d["items"][0]["seats"][0].update(at_mm=[0, 0, 40])))
check("stage 1: the envelope of a module holds the item on a seat with what stands on it",
      any(c["status"] == "fail" and "the item with what stands on it stands from 0.02 to 0.075 m" in c["reason"] for c in low["checks"])
      and not any("out of the envelope" in c["reason"] for c in flat["checks"]), [c["reason"] for c in low["checks"] if c["kind"] == "geometry"])
check("stage 1 writes the clearance and the height of the stack into the description of a module with seats, and the clearance into system.md",
      "Clearance: a moving part that passes an item it does not hold, or what stands on that item, stays at least 3 mm from it." in t1
      and "at some moment of the batch I02 stands on it: together they are 55 mm high" in t1
      and "A moving part stays 3 mm from an item it passes and does not hold (estimate: tolerance of the jar height)." in s4
      and "Clearance:" not in CT.description(d4, d4["modules"][1])
      and "stays at least 2 mm from it" in CT.description(d3, d3["modules"][0]), t1[:200])
lk = design(lambda d: d["items"][0]["seats"][0].update(locked=True))
check("stage 1: `locked` on a seat of an item (what stands there is fastened to the item) is in the seat map and in the table of system.md, "
      "changes no check and no description of a module (no CAD starts again for it), and is true or false",
      CT.seats(lk)["S20.1"].get("locked") is True and "locked" not in CT.seats(d4)["S20.1"]
      and [(c["status"], c["reason"]) for c in lk["checks"]] == [(c["status"], c["reason"]) for c in d4["checks"]]
      and all(CT.description(lk, m) == CT.description(d4, m0) for m, m0 in zip(lk["modules"], d4["modules"]))
      and "mm from its bottom, locked on it" in CT.system(lk) and "locked on it" not in s4
      and "true or false" in (wrong(lambda d: d["items"][0]["seats"][0].update(locked="yes")) or ""),
      [k for k, v in CT.seats(lk).items() if v.get("locked")])
so, (op, loops) = FLOW.seats_of(d4, "M01"), FLOW.times_of(d4, "M01")
check("stage 2 gets them: every seat of the module with the clearance, and with the stack and what stands on the item where there is one; "
      "every operation with its times and its repeat, and the repeats",
      so[0] == {"id": "S01.1", "item": "I01", "shape": "cylinder", "size_mm": [30, 50], "at_mm": [50.0, 50.0, 20.0], "stack_mm": 55.0,
                "riders": [{"item": "I02", "shape": "cylinder", "size_mm": [32, 10], "at_mm": [0, 0, 45]}], "clearance_mm": 3.0, "fit_mm": 1.0}
      and so[3] == {"id": "S03", "item": "I02", "shape": "cylinder", "size_mm": [32, 10], "at_mm": [250.0, 150.0, 150.0], "clearance_mm": 3.0,
                    "fit_mm": 1.0}
      and [(o["id"], o.get("seconds"), o.get("wait_s"), o.get("repeat")) for o in op[2:3] + op[5:]] == [("O03", 30, None, "X02"), ("O06", 600, None, "X01"), ("O07", None, 60, "X01")]
      and "seconds" not in op[0] and "repeat" not in op[0]
      and loops == [{"id": "X01", "operations": ["O06", "O07"], "until": "every jar is done", "decided_by": "O07", "max": 4, "expect": 2},
                    {"id": "X02", "operations": ["O03"], "until": "the jar weighs enough", "decided_by": "O03", "max": 3, "expect": None}]
      and FLOW.times_of(d3, "M01")[1] == [] and "clearance_mm" in FLOW.seats_of(d3, "M01")[0] and "stack_mm" in FLOW.seats_of(d3, "M01")[0], (so[0], loops))
d5 = copy.deepcopy(d4)
d5["clearances"]["placing_mm"] = 1.5
check("the placing allowance: how far off an item may be when it is put into a place. Stated, it goes to the seats of stage 2 and into the "
      "description; not stated, 1 mm applies and the description stays as it was; it is never 0",
      CT.placing(d5) == 1.5 and CT.placing(d4) == CT.PLACING_MM == 1.0 and FLOW.seats_of(d5, "M01")[0]["fit_mm"] == 1.5
      and "Placing allowance: an item is put into its place up to 1.5 mm off." in CT.description(d5, d5["modules"][0])
      and "Placing allowance" not in t1
      and "placing_mm is a number of mm above 0" in (wrong(lambda d: d["clearances"].update(placing_mm=0)) or "")
      and first(design(lambda d: d["clearances"].update(placing_mm=0.5)))[0] == "pass", CT.description(d5, d5["modules"][0])[-600:])

home = TMP / "concept"
rb = home / "reference" / "robots" / "r1"
(rb / "m").mkdir(parents=True)
for name in ("l1.stl", "g.stl"):
    (rb / "m" / name).write_text("solid", encoding="utf-8")
(rb / "robot.json").write_text(json.dumps({
    "id": "r1", "files": {"usd": "Maker/r1.usd"}, "tools": [{"name": "Grip 1", "usd": "Maker/grip1.usd"}],
    "kinematics": {"base": "b", "joints": [{"name": "j1", "type": "revolute", "parent": "b", "child": "l1"}], "meshes": {"l1": {"file": "m/l1.stl"}},
                   "usd": {"links": {"l1": "l1", "g": "g"}},
                   "tool": {"name": "Grip 1", "mount": {"parent": "l1", "child": "g"}, "joints": [{"name": "drive", "type": "prismatic", "parent": "g", "child": "f"}],
                            "meshes": {"g": {"file": "m/g.stl"}}}}}), encoding="utf-8")
KNOWN = {"r1": {"name": "Maker Arm 1", "reach_mm": 900, "tools": []}}


def asset(change=None, folder=home):
    d = copy.deepcopy(BASE)
    d["modules"][1].update(asset={"robot": "r1", "at": {"x": 0.7, "y": 0.2, "z": 0.0}}, needs_cad=True, components=[
        {"id": "C01", "name": "arm", "source": "existing", "provided_by": {"robot": "r1", "part": "arm"}},
        {"id": "C02", "name": "gripper", "source": "existing", "provided_by": {"robot": "r1", "part": "tool", "tool": "Grip 1"}},
        {"id": "C03", "name": "base plate", "source": "make"}])
    if change:
        change(d["modules"][1])
    d = CT.check(d, KNOWN, folder)
    return d, next((c for c in d["checks"] if c["module"] == "M02" and c["reason"].startswith("C01 arm:")), None)


da, ca = asset()
check("stage 1: a component that names the robot asset of its module is looked up in that robot's files: the arm, and a tool with its "
      "joints, its meshes and its mount; the checker writes what it found and marks the component as verified",
      ca["kind"] == "record" and ca["status"] == "pass" and "C01 arm: the arm is part of r1: 1 joints and 1 link meshes in its kinematics, the mesh files are there" in ca["reason"]
      and "C02 gripper: the tool Grip 1 is part of r1: 1 joints and 1 link meshes in its kinematics, mounted on l1, the mesh files are there, the arm's USD "
          "names 1 of its 1 links, USD Maker/grip1.usd is not in this folder" in ca["reason"]
      and [c["provided_by"]["verified"] for c in da["modules"][1]["components"][:2]] == [True, True], ca)
check("stage 1: a tool the robot does not list, another robot than the module's asset, a mesh file that is missing or a robot without its "
      "file fail the check, and the component is not verified",
      all(c["status"] == "fail" and why in c["reason"] and d["modules"][1]["components"][1]["provided_by"]["verified"] is False for (d, c), why in (
          (asset(lambda m: m["components"][1]["provided_by"].update(tool="Grip 9")), "r1 lists no tool named Grip 9 (it lists: Grip 1)"),
          (asset(lambda m: m["components"][1]["provided_by"].update(robot="r2")), "it names r2, but the module's asset is r1"),
          (asset(folder=None), "robots/r1/robot.json is not here")))
      and (rb / "m" / "g.stl").unlink() is None and asset()[1]["status"] == "fail" and "1 of 1 mesh files of the tool Grip 1 are missing" in asset()[1]["reason"]
      and "provided_by needs robot" in first(asset(lambda m: m["components"][1].update(provided_by={"robot": "r1", "part": "hand"}))[0])[1])
(rb / "m" / "g.stl").write_text("solid", encoding="utf-8")
gl = rb.parent / "_tools"
(gl / "g2").mkdir(parents=True)
(gl / "g2.json").write_text(json.dumps({"id": "g2", "tool": {"name": "Grip 2"}, "kinematics": {"mount": {"parent": "l1"}, "joints": [{"name": "f"}],
                                                                                              "meshes": {"f": {"file": "f.stl"}, "p": {"file": "p.stl"}}}}), encoding="utf-8")
other = lambda m: (m["asset"].update(gripper="g2"), m["components"][1]["provided_by"].update(tool="Grip 2"))  # noqa: E731
far = asset(other)[1]
(gl / "g2" / "f.stl").write_text("solid", encoding="utf-8")
half = asset(other)[1]
check("stage 1: the files of a gripper of the list are fetched on their own: none here yet is no failure although the arm's are, one missing of them is",
      far["status"] == "pass" and "the tool Grip 2 is part of r1: 1 joints and 2 link meshes in its kinematics, mounted on l1, the mesh files are not looked at here" in far["reason"]
      and half["status"] == "fail" and "1 of 2 mesh files of the tool Grip 2 are missing" in half["reason"], (far, half))
dl, cl = asset(lambda m: m["components"].append({"id": "C04", "name": "camera", "source": "existing"}))
check("stage 1: an existing component of a module with a robot asset that names no link is listed (unknown: nothing is guessed from its "
      "name); a module without an asset is not asked",
      cl["status"] == "unknown" and "not linked to the asset r1: C04" in cl["reason"]
      and not any("not linked to the asset" in c["reason"] for c in design(lambda d: d["modules"][0]["components"].append({"id": "C09", "name": "old pump", "source": "existing"}))["checks"]), cl)
ta = CT.description(da, da["modules"][1])
check("stage 1 tells stage 2 which components come with the robot: they are not drawn",
      "C01 (arm) comes with it (the arm itself): no part of the CAD is drawn for it. C02 (gripper) comes with it (its tool Grip 1): no part of the CAD is drawn for it." in ta
      and "- C02 gripper:  [existing, part of r1, not drawn]" in ta and "- C03 base plate:  [make]" in ta, ta[:900])

KT = importlib.util.spec_from_file_location("cadkit", FLOW.REPO / "2_cad" / "cadkit.py")
kit = importlib.util.module_from_spec(KT)
KT.loader.exec_module(kit)
kit.Module("cell").add("frame", kit.box(100, 50, 10)).add("pump", kit.box(20, 20, 30, (40, 10, 10))).add("hose", kit.box(5, 5, 40, (60, 10, 10))) \
    .save(home / "input" / "files" / "cell.step")
said_g, twice_g = FLOW.given_lists(home), FLOW.given_lists(home, new=True)


def taken(parts, file="cell.step"):
    return asset(lambda m: m["components"].append({"id": "C04", "name": "pump", "source": "existing", "given": {"file": file, "parts": parts}}))[0]


dg, no_g = taken([2, 3]), [taken([7]), taken([1], "other.step")]
mod_g = TMP / "modules" / "M02_shaker"
with contextlib.redirect_stdout(io.StringIO()) as out_g:
    FLOW.cut_given(home, {mod_g: dg["modules"][1]}, {mod_g: {"I01": "cell.step", "I02": "gone.step"}})
    item_g = (mod_g / "given" / "I01.step").read_bytes() == (home / "input" / "files" / "cell.step").read_bytes() and not (mod_g / "given" / "I02.step").exists()
    at_g = (mod_g / "given" / "C04.step").stat().st_mtime_ns
    FLOW.cut_given(home, {mod_g: dg["modules"][1]})
again_g = (mod_g / "given" / "C04.step").stat().st_mtime_ns
got_g = [n for n, _, _ in kit.read_step(mod_g / "given" / "C04.step")]
(mod_g / "gpt").mkdir()
FLOW.AF.supplied(mod_g / "gpt")
handed_g = (mod_g / "gpt" / "input" / "given" / "C04.step").is_file()
FLOW.cut_given(home, {mod_g: BASE["modules"][1]})
FLOW.AF.supplied(mod_g / "gpt")
check("a STEP file of the person's: its parts are listed for stage 1; a component names those it is; they are cut out once, lie in the input of its CAD "
      "session and go when the concept no longer takes them; a number or a file that is not there fails the check; the drawing of an item lies there whole",
      item_g and not (mod_g / "given" / "I01.step").exists() and
      "cell.step has 3 parts, listed in `reference/given/cell.step.tsv`" in said_g and twice_g == ""
      and dg["modules"][1]["components"][3]["given"]["box_mm"] == [40, 10, 10, 65, 30, 50] and dg["checks"][0]["status"] == "pass"
      and "load `input/given/C04.step`, do not draw it (2 parts of cell.step, where they stand in the frame of that file: x 40 to 65, y 10 to 30, z 10 to 50 mm)"
      in CT.description(dg, dg["modules"][1])
      and [[c["reason"] for c in d["checks"] if c["status"] == "fail" and "C04" in c["reason"]] for d in no_g] == [
          ["C04 pump: cell.step has no part number 7"], ["C04 pump: other.step has no list of parts in reference/given/"]]
      and got_g == ["pump", "hose"] and at_g == again_g and handed_g and "1 of 1 components" in out_g.getvalue()
      and not (mod_g / "given" / "C04.step").exists() and not (mod_g / "gpt" / "input" / "given" / "C04.step").exists(),
      (said_g, no_g[0]["checks"][:3], got_g, handed_g, out_g.getvalue()))

CC = importlib.util.spec_from_file_location("check_cad", FLOW.REPO / "2_cad" / "check_cad.py")
cc = importlib.util.module_from_spec(CC)
CC.loader.exec_module(cc)
con = {"motions": ["shake"], "connections": [], "components": ["C03"],
       "components_from_asset": [{"id": "C02", "name": "gripper", "robot": "r1", "part": "tool", "tool": "Grip 1"}],
       "operations": [{"id": "O03", "kind": "act", "motions": [], "text": "treat", "seconds": 30},
                      {"id": "O06", "kind": "act", "motions": ["shake"], "text": "soak", "seconds": 600, "repeat": "X01"},
                      {"id": "O07", "kind": "act", "motions": [], "text": "look", "wait_s": 60, "repeat": "X01"}]}


def trace(steps, parts=({"id": "P01", "name": "plate", "component": "C03"},)):
    return {"parts": list(parts), "explain": {"summary": "It shakes.", "steps": steps, "motions": [{"name": "shake", "type": "orbit", "parts": ["P01"]}]}}


twice = cc.told(trace([{"n": 1, "operation": "O03", "seconds": 20}, {"n": 2, "operation": "O06", "motion": "shake", "seconds": 600},
                       {"n": 3, "operation": "O07", "seconds": 60}, {"n": 4, "operation": "O07"}, {"n": 5, "operation": "O06", "motion": "shake", "seconds": 600},
                       {"n": 6, "operation": "O07", "seconds": 60}]), ["plate"], con)
once = cc.told(trace([{"n": 1, "operation": "O03", "seconds": 30}, {"n": 2, "operation": "O06", "motion": "shake", "seconds": 600},
                      {"n": 3, "operation": "O07", "seconds": 60}, {"n": 4, "operation": "O07", "beside": 3, "seconds": 60}]), ["plate"], con)
check("stage 2 check: the steps of an operation state the time the concept fixes for it (its duration and its wait), and an operation of a "
      "repeat is explained once: a second round written as further steps is listed",
      twice["steps_time_mismatch"] == [{"operation": "O03", "concept_seconds": 30, "steps_seconds": 20}, {"operation": "O06", "concept_seconds": 600, "steps_seconds": 1200},
                                       {"operation": "O07", "concept_seconds": 60, "steps_seconds": 120}]
      and twice["steps_repeated"] == [{"repeat": "X01", "operation": "O06", "steps": [2, 5]}, {"repeat": "X01", "operation": "O07", "steps": [3, 4, 6]}]
      and once["steps_time_mismatch"] == [] and once["steps_repeated"] == [], (twice["steps_time_mismatch"], twice["steps_repeated"]))
jaw = [{"n": k + 1, "operation": "O06", "motion": "jaw", "to": v} for k, v in enumerate((5, 0, 5))]
check("stage 2 check: one pass that comes back to a place it was at (open, close, open) is not a second round; the same run of moves twice is",
      cc.rounds(jaw, con["operations"]) == [] and cc.rounds(jaw + [{"n": 4, "operation": "O06", "motion": "jaw", "to": 0}], con["operations"]) == [
          {"repeat": "X01", "operation": "O06", "steps": [1, 2, 3, 4]}] and cc.rounds(jaw[:1] * 2, con["operations"][:1]) == [])
check("stage 2 check: a component that comes with the robot asset is listed apart and is not missed; without that link it is",
      once["components_without_part"] == [] and once["components_from_asset"] == ["C02"]
      and cc.told(trace([]), ["plate"], {**con, "components": ["C02", "C03"], "components_from_asset": []})["components_without_part"] == ["C02"]
      and cc.told(trace([], parts=[{"id": "P01", "name": "plate"}]), ["plate"], con)["components_without_part"] == ["C03"], once)
check("stage 2 check: a component whose shape the person gave and that the CAD draws anew is listed",
      cc.told(trace([]), ["plate"], {**con, "given": ["C03"]})["given_not_used"] == ["C03"] and once["given_not_used"] == []
      and cc.told(trace([], parts=[{"id": "P01", "name": "plate", "component": "C03", "model": "supplied"}]), ["plate"], {**con, "given": ["C03"]})["given_not_used"] == [])

from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox  # noqa: E402
from OCP.gp import gp_Pnt  # noqa: E402
from OCP.STEPCAFControl import STEPCAFControl_Writer  # noqa: E402
from OCP.STEPControl import STEPControl_AsIs  # noqa: E402
from OCP.TCollection import TCollection_ExtendedString  # noqa: E402
from OCP.TDataStd import TDataStd_Name  # noqa: E402
from OCP.TDocStd import TDocStd_Document  # noqa: E402
from OCP.XCAFDoc import XCAFDoc_DocumentTool  # noqa: E402

cad = TMP / "cad"
cad.mkdir()
doc = TDocStd_Document(TCollection_ExtendedString("t"))
shapes = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
BOXES = {"base": (0, 0, 0, 200, 100, 10),
         "guard": (30, 30, 66, 40, 40, 5),
         "slide": (66, 40, 20, 20, 20, 20),
         "plate": (40, 40, 61, 20, 20, 3),
         "post": (166, 40, 10, 10, 20, 30)}
for nm, (x, y, z, w, dp, h) in BOXES.items():
    TDataStd_Name.Set_s(shapes.AddShape(BRepPrimAPI_MakeBox(gp_Pnt(x, y, z), w, dp, h).Shape(), False), TCollection_ExtendedString(nm))
wr = STEPCAFControl_Writer()
with quiet():
    wr.Transfer(doc, STEPControl_AsIs)
    wr.Write(str(cad / "m.step"))
(cad / "trace.json").write_text(json.dumps({"schema": "cadtwin.trace.v3", "module": "M01", "parts": [
    {"id": f"P{k:02d}", "name": nm, "source": "make", "requirements": ["M01-R01"]} for k, nm in enumerate(BOXES, 1)],
    "explain": {"summary": "A slide passes the jar.", "steps": [{"n": 1, "text": "it slides", "motion": "slide", "to": 10}],
                "motions": [{"name": "slide", "type": "prismatic", "parts": ["P03"], "axis": [1, 0, 0], "range": [0, 10], "unit": "mm"}]}}), encoding="utf-8")
px = TMP / "shown"
(px / "modules" / "M01_box" / "cad").mkdir(parents=True)
shutil.copy2(cad / "m.step", px / "modules" / "M01_box" / "cad" / "m.step")
shown = [FLOW.plan_module(px, px / "modules" / "M01_box", "gpt")["shown"], (px / "concept" / "reference" / "cad" / "M01" / "parts.json").stat().st_mtime_ns]
again = [FLOW.plan_module(px, px / "modules" / "M01_box", "gpt")["shown"], (px / "concept" / "reference" / "cad" / "M01" / "parts.json").stat().st_mtime_ns]
sx, lx = shown[0], json.loads((px / "concept" / "reference" / "cad" / "M01" / "parts.json").read_text(encoding="utf-8"))
check("the plan of an existing device sees the CAD of a module that has no model: every part with its box, the box of the whole and pictures of it, read once for each file",
      sorted(lx["parts"]) == sorted(BOXES) and lx["parts"]["slide"] == [[[0.066, 0.04, 0.02], [0.086, 0.06, 0.04]]] and sx["box_m"] == [[0.0, 0.0, 0.0], [0.2, 0.1, 0.071]]
      and sx["place"] == {"x": 0.1, "y": 0.05, "yaw_deg": 0} and sx["size_m"] == [0.21, 0.11, 0.081]
      and len(sx["pictures"]) == 5 and all((px / "concept" / q).stat().st_size > 5000 for q in sx["pictures"]) and again == shown, (shown, again))
SEATS = [{"id": "S01", "item": "I01", "shape": "cylinder", "size_mm": [30, 50], "at_mm": [50, 50, 10], "stack_mm": 55.0,
          "riders": [{"item": "I02", "shape": "cylinder", "size_mm": [32, 10], "at_mm": [0, 0, 45]}], "clearance_mm": 2.0},
         {"id": "S02", "item": "I01", "shape": "cylinder", "size_mm": [30, 50], "at_mm": [150, 50, 10]}]
o1 = cc.check(cad / "m.step", cad / "trace.json", None, SEATS)
check("stage 2 check: an item stands on its seat with what stands on it: a part in the room of either is listed (with the item it is in the "
      "way of), and a part that stays, touches neither and is nearer than the clearance is listed; a part a motion moves is left to the "
      "system level, and a seat without a clearance is not looked at",
      o1["seats_blocked"] == [{"seat": "S01", "part": "plate", "volume_mm3": 1200.0, "rider": "I02"}] and o1["seats_unsupported"] == []
      and o1["seats_tight"] == [{"seat": "S01", "part": "guard", "gap_mm": 1.0, "clearance_mm": 2.0, "rider": "I02"}]
      and any("nearer to an item on its seat than the clearance" in p for p in o1["problems"]) and any("each seat:" in x for x in o1["scope"]),
      (o1.get("seats_blocked"), o1.get("seats_tight")))
o2 = cc.check(cad / "m.step", cad / "trace.json", None, SEATS, {"clearance_mm": 2.0, "motions": [], "connections": [], "components": [], "operations": []})
o3 = cc.check(cad / "m.step", None, None, SEATS)
check("stage 2 check: the clearance may come with the concept for every seat; without a trace nothing says which parts stay, and none is listed",
      [(x["seat"], x["part"], x["gap_mm"]) for x in o2["seats_tight"]] == [("S01", "guard", 1.0), ("S02", "post", 1.0)]
      and o3["seats_tight"] == [] and o3["seats_blocked"] == o1["seats_blocked"], (o2.get("seats_tight"), o3.get("seats_tight")))


def fitted(seats, fits=None):
    t = json.loads((cad / "trace.json").read_text(encoding="utf-8"))
    f = cad / "trace_fit.json"
    f.write_text(json.dumps({**t, **({"fits": fits} if fits is not None else {})}), encoding="utf-8")
    return cc.check(cad / "m.step", f, None, seats)


WIDE = [{**s, "fit_mm": 2.0} for s in SEATS]
o4 = fitted(WIDE)
o5 = fitted(WIDE, [{"seat": "S01", "parts": ["P01"], "closes": []}, {"seat": "S02", "parts": ["P01", "P05"], "closes": []}])
o6 = fitted(WIDE, [{"seat": "S01", "parts": ["P01", "P03"], "closes": ["slide"]}, {"seat": "S02", "parts": ["P01"]}])
check("stage 2 check: a place leaves its item the placing allowance on every side, from that far above its bottom: a part that stays "
      "nearer beside the item is listed, since nothing puts an item down exactly; what the item stands on is not; a seat the record says "
      "nothing about is listed",
      [(x["seat"], x["part"], x["fit_mm"]) for x in o4["seats_snug"]] == [("S02", "post", 2.0)] and o4["seats_without_fit"] == ["S01", "S02"]
      and any("less room beside it than the placing allowance" in p for p in o4["problems"])
      and [r for r in o4["criteria"] if r["id"] == "layout"][0]["found"].get("seats_snug") == 1, o4.get("seats_snug"))
check("stage 2 check: without a word of the record every part a motion moves may stand nearer; once `fits` names the motions that close on "
      "the item (jaws, a clamp), only their parts may: a part that moves with the item, or past it, leaves it its room like any other",
      [(x["seat"], x["part"]) for x in o5["seats_snug"]] == [("S01", "slide"), ("S02", "post")] and o5["seats_without_fit"] == []
      and [(x["seat"], x["part"]) for x in o6["seats_snug"]] == [("S02", "post")] and o6["seats_without_fit"] == [], (o5.get("seats_snug"), o6.get("seats_snug")))
OUT = [{"id": f"S0{n}", "item": "I03", "shape": "cylinder", "size_mm": [8, 5], "at_mm": [92, 50, z]} for n, z in ((3, 40), (4, 45))]
p1, p2, p3 = (fitted(OUT, [{"seat": "S03", "parts": ["P03"], **a}, {"seat": "S04", "parts": [], **b}])
              for a, b in (({}, {}), ({"pose": {"slide": 10}}, {"on": "S03"}), ({"pose": {"slide": 12}}, {"pose": {"slide": 10}})))
check("stage 2 check: a seat a motion brings its carrier to is looked at with that motion where the record says it stands then, within its range; an "
      "item may stand on the item of another seat",
      p1["seats_unsupported"] == p3["seats_unsupported"] == ["S03", "S04"] and p2["seats_unsupported"] == p2["seats_blocked"] == p2["seats_without_fit"] == [],
      [(p["seats_unsupported"], p["seats_blocked"]) for p in (p1, p2, p3)])
HAND = {"fingers": [99, 29, -33, 3], "body": [149, 78, 3, 143]}
h1, h2 = (fitted([SEATS[0], {**SEATS[1], "hand": {"closing": k, **HAND}}]) for k in (["x"], ["x", "y"]))
h3 = fitted([SEATS[0], {**SEATS[1], "hand": {"closing": ["x"], "at_mm": [0, 200], **HAND}}])
check("stage 2 check: the room of the fingers lies round the point the item is held at", h3["seats_no_hand"] == [], h3["seats_no_hand"])
check("stage 2 check: a part that stays in the room of the gripper's fingers at a seat is listed with how far it stands in it; where the gripper "
      "may close along either axis one free way is enough, and a seat no gripper serves is not looked at",
      h1["seats_no_hand"] == [{"seat": "S02", "part": "post", "closing": "x", "too_high_mm": 13.0}] and h2["seats_no_hand"] == [] and o1["seats_no_hand"] == []
      and any("in the room of the gripper" in p for p in h1["problems"]) and [r for r in h1["criteria"] if r["id"] == "layout"][0]["found"]["seats_no_hand"] == 1,
      (h1.get("seats_no_hand"), h2.get("seats_no_hand")))
check("stage 2 check: a seat that states no allowance gets 1 mm, the same number stage 1 takes when the design states none; a part exactly "
      "that far off is not listed, and without a trace nothing says which parts stay",
      cc.FIT_MM == CT.PLACING_MM and o1["seats_snug"] == [] and o1["seats_without_fit"] == ["S01", "S02"]
      and o3["seats_snug"] == [] and "seats_without_fit" not in o3
      and [(x["seat"], x["part"]) for x in fitted([{**s, "fit_mm": 1.5} for s in SEATS])["seats_snug"]] == [("S02", "post")], o1.get("seats_snug"))

def away(d, **more):
    m = d["modules"][1]
    m.pop("place")
    m.pop("size_m")
    m.update(outside="on the floor next to the bench", **more)


def space_check(d):
    return next((c["status"], c["reason"]) for c in d["checks"] if c["kind"] == "geometry")


lost = space_check(design(lambda d: [d["modules"][1].pop("place"), d["modules"][1].pop("size_m")]))
out = space_check(design(away))
check("stage 1: a module the request puts somewhere else says so (outside) and has no place: the checks of the space leave it out and "
      "say that; without that word a module without a place leaves them open; with a place or with a CAD to draw it is an error",
      lost == ("unknown", "M02 has no size_m or place") and out[0] == "pass" and out[1].endswith("M02 stands outside the space and is not checked here")
      and "outside says in words" in str(wrong(lambda d: d["modules"][1].update(outside="next to the bench")))
      and "outside says in words" in str(wrong(lambda d: away(d, needs_cad=True))), (lost, out))

PLAN = {"schema": "cadtwin.concept.v5", "status": "complete", "requirements": [], "unknowns": [], "evidence": [],
        "plan": {"of": "existing", "sources": ["cad", "video", "description"], "assumptions": ["the lid opens to its end: the video shows it reaching the stop"],
                 "open": []},
        "modules": [{"id": "M01", "name": "station", "kind": "existing", "needs_cad": True, "requirements": [], "purpose": "Treats jars.",
                     "size_m": [0.4, 0.3, 0.3], "place": {"x": 0.2, "y": 0.15, "yaw_deg": 0},
                     "motions": [{"name": "lid", "type": "revolute"}],
                     "seats": [{"id": "S01", "name": "work place", "item": "I01", "x": 0.25, "y": 0.15, "z": 0.02, "filled": True}],
                     "steps": [{"joint": "lid", "to": 1.2, "start_s": 0.0, "operation": "O01", "basis": "source", "evidence": [{"kind": "video", "t_s": [3, 5]}]},
                               {"joint": "lid", "to": 0.0, "after": 0, "wait_s": 0.5, "operation": "O01", "basis": "open",
                                "evidence": [{"kind": "assumption", "text": "it closes again; the video ends before"}]}]},
                    {"id": "M02", "name": "stand", "kind": "existing", "needs_cad": True, "requirements": [], "purpose": "Holds a jar.",
                     "size_m": [0.2, 0.2, 0.1], "place": {"x": 0.3, "y": 0.2, "yaw_deg": 0}, "motions": [], "seats": []}],
        "items": [{"id": "I01", "name": "jar", "shape": "cylinder", "size_mm": [30, 50]}],
        "batch": {"item": "I01", "count": 1, "ends": [{"item": "I01", "seat": "S01"}]},
        "links": [], "space": {"outline_m": [[0, 0], [1, 0], [1, 0.5], [0, 0.5]], "height_m": 0.5},
        "workflow": [{"n": 1, "text": "the lid opens and closes", "requirement": None, "module": "M01", "per": "sample"},
                     {"n": 2, "text": "the camera looks", "requirement": None, "module": "M02", "per": "sample"}],
        "operations": [{"id": "O01", "step": 1, "kind": "act", "module": "M01", "motions": ["lid"], "item": "I01", "from": "S01", "text": "the lid opens and closes",
                        "basis": "source", "evidence": [{"kind": "video", "t_s": [3, 6]}, {"kind": "description", "text": "The lid opens.", "ref": "notes.md:3"}]},
                       {"id": "O02", "step": 2, "kind": "act", "module": "M02", "motions": [], "text": "the camera looks", "basis": "open",
                        "evidence": [{"kind": "assumption", "text": "a look takes 2 s"}], "seconds": 2}]}


def plan(change=None, folder=None):
    d = copy.deepcopy(PLAN)
    if change:
        change(d)
    return CT.check(d, {}, folder)


def kinds(d):
    return [(c["status"], c.get("module"), c["reason"][:60]) for c in d["checks"]]


p1 = plan()
check("a plan of an existing device: the chart, the links between steps, the description fields for CAD, method, equipment, the placed components and the "
      "overlap of footprints are not asked; the plan, the evidence of every operation and the motion steps are; an operation on an assumption alone is unknown",
      first(p1)[0] == "pass" and CT.twin(p1) and p1["status"] == "conditional"
      and not any(c["kind"] == "selection" or "no link hands" in c["reason"] or "description lacks" in c["reason"] or "no method" in c["reason"]
                  or "no component is placed" in c["reason"] or "overlap" in c["reason"] for c in p1["checks"])
      and any(c["status"] == "pass" and c["reason"].startswith("a plan of an existing device from cad, video, description; 1 assumptions") for c in p1["checks"])
      and any(c["status"] == "unknown" and "1 of 2 operations rest on an assumption only (O02)" in c["reason"] for c in p1["checks"])
      and any(c["status"] == "pass" and c["module"] == "M01" and c["reason"].startswith("2 motion steps for 1 operations, the model is not there yet") for c in p1["checks"])
      and p1["operations"][0]["evidence"][1]["ref"] == "notes.md:3" and p1["modules"][0]["steps"][1]["evidence"][0]["kind"] == "assumption", kinds(p1))
p2 = plan(lambda d: (d["operations"][0].pop("evidence"), d["modules"][0]["steps"].append({"joint": "lid", "to": 0.5, "after": 0, "operation": "O02"})))
check("a plan: an operation without evidence fails, a step for an operation of another module fails",
      any(c["status"] == "fail" and "no evidence for O01" in c["reason"] for c in p2["checks"])
      and any(c["status"] == "fail" and c["module"] == "M01" and "step 2: O02 is not an operation of M01" in c["reason"] for c in p2["checks"]), kinds(p2))
ref = TMP / "plan_ref"
(ref / "reference").mkdir(parents=True)
(ref / "reference" / "modules.json").write_text(json.dumps({"modules": [{"id": "M01", "model": {"joints": [
    {"name": "lid", "type": "revolute", "lower": 0.0, "upper": 1.0}, {"name": "lid2", "type": "revolute", "mimic": {"joint": "lid"}}, {"name": "base", "type": "fixed"}]}}]}),
    encoding="utf-8")
p3 = plan(folder=ref)
p4 = plan(lambda d: d["modules"][0]["steps"].__setitem__(0, {**d["modules"][0]["steps"][0], "joint": "door"}), folder=ref)
check("a plan with the model's joints at hand (reference/modules.json): a target outside the limits fails, a joint the model does not have fails, a follower "
      "is not a joint to name",
      any(c["status"] == "fail" and c["module"] == "M01" and "lid to 1.2 lies outside its limits [0, 1]" in c["reason"] for c in p3["checks"])
      and any(c["status"] == "fail" and "no moving joint door (it has: lid)" in c["reason"] for c in p4["checks"]), (kinds(p3), kinds(p4)))
p5 = plan(lambda d: d.update(status="questions", questions=[{"id": "Q01", "text": "How far does the lid open?"}]))
check("a plan does not stop for questions: they become open points of the plan, the status follows the checks, and one check says so",
      p5["status"] == "conditional" and p5["questions"] == [] and p5["plan"]["open"] == ["Q01: How far does the lid open?"]
      and any(c["status"] == "unknown" and c["reason"].startswith("the plan asked questions") for c in p5["checks"]), (p5["status"], p5["plan"]))
bad_ev = str(wrong(lambda d: d.update(plan=PLAN["plan"], operations=[{**d["operations"][0], "evidence": [{"kind": "video"}]}])))
bad_step = str(wrong(lambda d: d["modules"][0].update(steps=[{"joint": "lift", "to": 0.1, "start_s": 0.0, "after": 0, "operation": "O01"}])))
bad_plan = str(wrong(lambda d: d.update(plan={"of": "new", "sources": ["cad"]})))
check("the format: a video evidence needs t_s, a step gives start_s or after and names an operation, plan says of existing with known sources",
      "a video evidence needs t_s" in bad_ev and "step 0: needs joint, to" in bad_step and 'plan needs of "existing"' in bad_plan, (bad_ev, bad_step, bad_plan))
page = CT.system(p1)
check("the page of a plan: its sources, assumptions and open points, the evidence of every operation and the table of motion steps",
      page.startswith("# Plan of the existing device") and "made from: cad, video, description" in page and "the lid opens to its end" in page
      and "video 3-6 s; description: \"The lid opens.\" (notes.md:3)" in page and "Motion steps planned for the modules" in page
      and "| M01 | 1 | lid | 0.0 | after step 0 | 0.5 |" in page and "assumed: \"it closes again; the video ends before\"" in page, page[:400])
d_plain = design()
check("a design without `plan` is checked as before: no plan check, the chart asked for, the descriptions for CAD asked for",
      not CT.twin(d_plain) and not any("a plan of an existing device" in c["reason"] for c in d_plain["checks"]), kinds(d_plain)[:4])

MOBILE = {"schema": CT.SCHEMA, "requirements": [{"id": "R01", "text": "take the jar away on the mobile robot", "group": "workflow", "level": "must"}],
          "modules": [
              {"id": "M01", "name": "rack", "kind": "new", "needs_cad": True, "requirements": ["R01"], "size_m": [0.3, 0.3, 0.85],
               "place": {"x": 1.2, "y": 0.2, "yaw_deg": 0}, "seats": [{"id": "S01", "name": "slot", "item": "I01", "x": 1.2, "y": 0.2, "z": 0.75, "filled": True}]},
              {"id": "M02", "name": "mobile", "kind": "existing", "needs_cad": True, "requirements": ["R01"], "size_m": [0.8, 0.58, 0.4],
               "place": {"x": 0.6, "y": 1.5, "yaw_deg": 0},
               "asset": {"robot": "mob1", "at": {"x": 0.6, "y": 1.5, "yaw_deg": 0},
                         "stops": [{"name": "A", "x": 0.6, "y": 0.6, "yaw_deg": 0}, {"name": "B", "x": 2.0, "y": 1.0, "yaw_deg": 90}]},
               "seats": [{"id": "S02", "name": "tray on its top", "item": "I01", "x": 0.6, "y": 1.5, "z": 0.32}]},
              {"id": "M03", "name": "arm", "kind": "existing", "needs_cad": False, "requirements": [], "size_m": [0.2, 0.2, 0.75],
               "place": {"x": 0.6, "y": 0.15, "yaw_deg": 0}, "asset": {"robot": "arm1", "at": {"x": 0.6, "y": 0.15, "z": 0.75}}}],
          "items": [{"id": "I01", "name": "jar", "shape": "cylinder", "size_mm": [30, 50]}],
          "batch": {"item": "I01", "count": 1, "ends": [{"item": "I01", "seat": "S02"}]},
          "links": [{"id": "L01", "from": "M01", "to": "M02", "item": "jar", "by": "M03"}],
          "space": {"outline_m": [[0, 0], [2.5, 0], [2.5, 2.0], [0, 2.0]], "height_m": 2.0},
          "workflow": [{"n": 1, "text": "take the jar away", "requirement": "R01", "module": "M02", "per": "sample"}],
          "operations": [
              {"id": "O01", "step": 1, "kind": "act", "module": "M02", "motions": ["to A"], "text": "the mobile robot drives to the arm"},
              {"id": "O02", "step": 1, "kind": "transfer", "item": "I01", "from": "S01", "to": "S02", "by": "M03", "text": "the arm sets the jar on it"},
              {"id": "O03", "step": 1, "kind": "act", "module": "M02", "motions": ["to B"], "item": "I01", "from": "S02", "text": "it drives the jar away"}]}
KNOWN = {"arm1": {"name": "Arm 1", "reach_mm": 700}, "mob1": {"name": "Mob 1", "kind": "mobile", "size_mm": [800, 580, 300]}}


def mobile(change=None):
    d = json.loads(json.dumps(MOBILE))
    if change:
        change(d)
    return CT.check(d, KNOWN)


def about(d, mid):
    return [(c["status"], c["reason"]) for c in d["checks"] if c["module"] == mid and c["kind"] == "geometry"]


mb = mobile()
rm = mb["process"]["rows"]
check("a mobile robot is an asset with stops: it drives to a stop with an act \"to <stop>\", the seat on it goes along, the arm takes and sets "
      "items there where it stands at that time, its footprint lies in the space where it waits and at every stop, and it counts as a carrier",
      first(mb)[0] == "pass" and [(r["operation"], r["status"], r.get("stop")) for r in rm] == [("O01", "pass", "A"), ("O02", "pass", None), ("O03", "pass", "B")]
      and about(mb, "M02") == [("pass", "Mob 1 (800 x 580 mm) stands inside the space and off the blocked areas where it waits and at its 2 stops (A, B)")]
      and about(mb, "M03")[0][0] == "pass" and "S02 0.59" in about(mb, "M03")[0][1] and mb["modules"][1]["role"] == "carrier"
      and [round(v, 6) for v in CT.walk(mb)["geo"][0]["to"]] == [0.6, 0.6, 0.32] and CT.walk(mb)["geo"][0]["moved"] == {"M02": [0.6, 1.5, 0, 0.6, 0.6, 0]}
      and "drives to its stops: A at x 600 mm, y 600 mm, facing 0 deg; B at x 2000 mm" in CT.description(mb, mb["modules"][1])
      and "stops: A (x 0.6, y 0.6, 0 deg), B (x 2, y 1, 90 deg)" in CT.system(mb), (first(mb), rm, about(mb, "M02"), about(mb, "M03")))
mo = mobile(lambda d: d["modules"][1]["asset"]["stops"][1].update(x=2.4))
mu = mobile(lambda d: d["operations"][2].update(motions=["to C"]))
check("a mobile robot: a stop where its footprint reaches out of the space fails; a drive to a stop it does not have is a format error that names its stops",
      about(mo, "M02")[0][0] == "fail" and "stop B: its footprint reaches out of the space" in about(mo, "M02")[0][1]
      and first(mu)[0] == "fail" and "operation O03: M02 has no stop named C (its stops: A, B)" in first(mu)[1], (about(mo, "M02"), first(mu)))

def set_out(d):
    d["modules"][0]["components"] = [{"id": "C01", "at": {"x": 1.3, "y": 0.2, "z": 0}, "end": {"x": 1.3, "y": 0.3, "z": 0}, "sweep": {"size_mm": [9, 9, 9], "at": {"x": 1.1, "y": 0.2, "z": 0}}}]
    d["modules"][0]["seats"][0].update(grid=[3, 2], pitch_mm=[50, 40])
    d["operations"].append({"id": "O04", "at": {"seat": "S01.2", "path_mm": [[-20, 0], [20, 0, 5]]}})
    return d


def where(d, sid):
    return {k: (round(s["x"], 6), round(s["y"], 6)) for k, s in CT.seats(d).items() if s["seat"] == sid}


base_ = set_out(json.loads(json.dumps(MOBILE)))
quarter = CT.relocate(base_, [{"id": "M01", "x": 1.0, "y": 0.5, "yaw_deg": 90}])
m1, around = quarter["modules"][0], base_
for k in (90, 180, 270, 360):
    around = CT.relocate(around, [{"id": "M01", "x": 1.2, "y": 0.2, "yaw_deg": k}])
turn = lambda x, y: (round(1.0 - (y - 0.2), 6), round(0.5 + (x - 1.2), 6))  # noqa: E731
check("a module the person puts elsewhere on the layout takes its parts, their far ends, its seats and the movements over them along, each seat of a grid "
      "keeps its number, and four quarter turns end where it began",
      [m1["place"], m1["moved_from"]] == [{"x": 1.0, "y": 0.5, "yaw_deg": 90}, {"x": 1.2, "y": 0.2, "yaw_deg": 0}] and base_["modules"][0]["place"]["x"] == 1.2
      and [(v["x"], v["y"], v["yaw_deg"]) for v in (m1["components"][0]["at"], m1["components"][0]["end"], m1["components"][0]["sweep"]["at"])] == [(1.0, 0.6, 90), (0.9, 0.6, 90), (1.0, 0.4, 90)]
      and where(quarter, "S01") == {k: turn(*v) for k, v in where(base_, "S01").items()} and quarter["operations"][-1]["at"]["path_mm"] == [[0, -20], [0, 20, 5]]
      and where(around, "S01") == where(base_, "S01") and "first" not in around["modules"][0]["seats"][0], (m1, where(quarter, "S01"), quarter["operations"][-1]))
ridden = json.loads(json.dumps(MOBILE))
ridden["modules"][2]["asset"]["at"]["on"] = "M02"
ridden["modules"][2].pop("place")
ridden = CT.relocate(ridden, [{"id": "M02", "x": 0.7, "y": 1.5}])["modules"]


def refused(places, change=None):
    d = json.loads(json.dumps(MOBILE))
    if change:
        change(d)
    try:
        return CT.relocate(d, places) and None
    except ValueError as e:
        return str(e)


plate = lambda d: d["items"][0].update(shape="box", size_mm=[128, 86, 14])  # noqa: E731
check("an arm on a mobile robot goes with the place it waits at, and the stops stay; a module whose items stand along x and y is turned only so that they still do",
      [ridden[1]["asset"]["at"]["x"], ridden[1]["seats"][0]["x"], ridden[2]["asset"]["at"]["x"]] == [0.7, 0.7, 0.7] and ridden[1]["asset"]["stops"] == MOBILE["modules"][1]["asset"]["stops"]
      and "in 180° steps" in refused([{"id": "M01", "x": 1, "y": 1, "yaw_deg": 90}], plate) and refused([{"id": "M01", "x": 1, "y": 1, "yaw_deg": 180}], plate) is None
      and refused([{"id": "M01", "x": 1, "y": 1, "yaw_deg": 30}]) is None and "no place" in refused([{"id": "M09", "x": 1, "y": 1}]), ridden)


def laid(change=None, own=None):
    """MOBILE as the person's own layout, M01 a device with a point at its seat and M03 the arm; `change` alters the design, `own` what the person placed."""
    d = json.loads(json.dumps(MOBILE))
    m1, m3 = d["modules"][0], d["modules"][2]
    m1.update(device="D01", kind="existing")
    m3.update(device="D02", kind="existing")
    s, at = CT.seats(d)["S01"], CT.stands(m3)
    c = {"space": {"size_m": [*map(max, zip(*d["space"]["outline_m"])), None]},
         "devices": [{"id": "D01", "name": "Balance", "size_m": list(m1["size_m"]), "place": dict(m1["place"]), "points": [{"x": s["x"] - m1["place"]["x"], "y": s["y"] - m1["place"]["y"]}]},
                     {"id": "D02", "name": "Arm", "size_m": [0.2, 0.2, 0.3], "place": at, "robot": m3["asset"]["robot"]}]}
    if own:
        own(c)
    if change:
        change(d["modules"])
    return CT.layout_check(d, c), d, c


kept = laid()[0]
check("equipment the person placed passes where they put it, and the design fails when it is moved, turned, resized, left out, taken for new or has no seat at its point",
      [r[0] for r in kept] == ["pass"] and all(want in "; ".join(r[1] for r in rows if r[0] == "fail") for want, rows in (
          ("M01 (Balance) stands at", laid(lambda m: m[0]["place"].update(x=0.9))[0]), ("turned 90 degrees, the person placed it at", laid(lambda m: m[0]["place"].update(yaw_deg=90))[0]),
          ("the person gave", laid(lambda m: m[0].update(size_m=[0.1, 0.1, 0.1]))[0]), ("is in no module", laid(lambda m: m[0].pop("device"))[0]),
          ("is of kind new", laid(lambda m: m[0].update(kind="new"))[0]), ("the person placed", laid(lambda m: m[2]["asset"].update(robot="other_arm"))[0]),
          ("M03 (Arm) stands at", laid(lambda m: m[2]["asset"]["at"].update(y=0.9))[0]), ("has no seat within 50 mm", laid(own=lambda c: c["devices"][0]["points"].append({"x": 0.3, "y": 0.3}))[0]),
          ("not the work area", laid(own=lambda c: c["space"].update(size_m=[9, 9, None]))[0]))), kept)
went, own_ = CT.relocate(laid()[1], [{"id": "M01", "x": 1.0, "y": 0.5, "yaw_deg": 0}]), laid()[2]
check("only the person moves what they placed: their layout goes along with the module they moved, and with no other",
      [r[0] for r in CT.layout_check(went, CT.relaid(own_, went, {"M01"}))] == ["pass"] and [r[0] for r in CT.layout_check(went, CT.relaid(own_, went, {"M03"}))] == ["fail"]
      and own_["devices"][0]["place"]["x"] == MOBILE["modules"][0]["place"]["x"] and CT.relaid(None, went, {"M01"}) is None)
said = CT.check(laid()[1], KNOWN, None, laid()[2])
check("a design made on the person's layout answers the questions the layout is confirmed on; one without a layout has none",
      [r["key"] for r in said["layout"]["rows"]] == ["placed", "reach", "overlap", "paths"]
      and "layout" not in CT.check(laid()[1]) and CT.core_hash(said) == CT.core_hash({k: v for k, v in said.items() if k != "layout"}), said.get("layout"))


def folds(d):
    d["modules"][2].update(needs_cad=False, motions=[{"name": "fold", "type": "other"}])


check("the arm of the list has no motions of its own: the way back to its rest pose belongs to its transfer",
      first(mobile(folds))[0] == "fail" and "module M03: a robot arm works only through `transfer` and `present`" in first(mobile(folds))[1], first(mobile(folds)))
mn = mobile(lambda d: d["operations"].pop(0))
mt = mobile(lambda d: d["operations"].insert(2, {"id": "O09", "step": 1, "kind": "transfer", "item": "I01", "from": "S02", "to": "S01", "by": "M02", "text": "x"}))
check("an arm reaches a seat on a mobile robot only where the robot was driven to: without the drive to stop A the seat stays where the robot "
      "waits and is out of reach; a transfer by the mobile robot itself is no way to move an item",
      about(mn, "M03")[0][0] == "fail" and "out of reach: S02" in about(mn, "M03")[0][1] and "S02 1.40" in about(mn, "M03")[0][1]
      and any("M02 is a mobile robot: what stands on its seats goes with it" in (r["reason"] or "") for r in mt["process"]["rows"]),
      (about(mn, "M03"), [r["reason"] for r in mt["process"]["rows"]]))


def riding(d):
    d["modules"][2]["asset"]["at"] = {"x": 0.6, "y": 1.3, "z": 0.4, "on": "M02"}
    d["modules"][2].update(place={"x": 0.6, "y": 1.3}, size_m=[0.2, 0.2, 0.3])
    d["modules"][0].update(place={"x": 0.6, "y": 0.05}, size_m=[0.3, 0.1, 0.85])
    d["modules"][0]["seats"][0].update(x=0.6, y=0.05)


mr = mobile(riding)
check("an arm that stands on a mobile robot goes with it: its base is where the robot stands when it works, and its reach is checked from there; "
      "at.on must name another module",
      first(mr)[0] == "pass" and not any("the footprints of" in c["reason"] for c in mr["checks"]) and [round(v, 6) for v in (lambda b: [b["x"], b["y"], b["z"]])(CT.walk(mr)["geo"][0]["base"])] == [0.6, 0.4, 0.4]
      and about(mr, "M03")[0][0] == "pass"
      and "at.on is the id of the module of the mobile robot" in first(mobile(lambda d: d["modules"][2]["asset"]["at"].update(on="M09")))[1],
      (CT.walk(mr)["geo"], about(mr, "M03")))

ask = {"schema": CT.SCHEMA, "status": "questions", "requirements": [], "modules": [], "links": [], "workflow": [],
       "questions": [{"id": "Q01", "text": "Maker Arm 9 is not in the robot list.", "why": "the request names it"}],
       "unlisted_robots": [{"name": "Maker Arm 9", "kind": "arm", "quote": "a Maker Arm 9 moves the plates"}]}
u1 = CT.check(json.loads(json.dumps(ask)), {"r1": {"name": "Maker Arm 1"}})
u2 = CT.check({**json.loads(json.dumps(ask)), "status": "complete", "questions": []}, {"r1": {"name": "Maker Arm 1"}})
u3 = CT.check({**json.loads(json.dumps(ask)), "unlisted_robots": [{"name": "maker  arm 1", "kind": "arm"}]}, {"r1": {"name": "Maker Arm 1"}})
check("a robot the request names that the list does not have: the concept stops with its question and the checker names the robot; a design "
      "that goes on without asking, or that calls a listed robot unlisted, fails",
      u1["status"] == "questions" and any(c["status"] == "unknown" and "Maker Arm 9 (arm)" in c["reason"] for c in u1["checks"])
      and u2["status"] == "conditional" and "stops with status \"questions\"" in u2["checks"][0]["reason"]
      and any(c["status"] == "fail" and "is in the list as r1" in c["reason"] for c in u3["checks"]), [u1["checks"][:2], u3["checks"][:2]])
u4 = CT.check({**json.loads(json.dumps(ask)), "unlisted_robots": [{"name": "Maker Grip 2", "kind": "gripper", "quote": "with a Maker Grip 2"}]}, {"r1": {"name": "Maker Arm 1"}})
check("a gripper is a kind of robot the request may name: the form takes it, and the checker names it as it names an arm",
      u4["status"] == "questions" and "unlisted_robots" not in u4["checks"][0]["reason"] and any(c["status"] == "unknown" and "Maker Grip 2 (gripper)" in c["reason"] for c in u4["checks"]),
      u4["checks"][:2])

NEAR = {"slow": {"name": "Slow", "dof": 6, "reach_mm": 850, "payload_kg": 5, "kinematics": False, "share": True},
        "same": {"name": "Same", "dof": 6, "reach_mm": 855, "payload_kg": 5, "kinematics": True, "share": True},
        "kept": {"name": "Kept", "dof": 6, "reach_mm": 850, "payload_kg": 5, "kinematics": True, "share": False},
        "long": {"name": "Long", "dof": 6, "reach_mm": 2500, "payload_kg": 40, "kinematics": True, "share": True},
        "cart": {"name": "Cart", "kind": "mobile", "kinematics": True}, "grip": {"name": "Grip", "kind": "gripper", "kinematics": True}}
u5 = CT.check({**json.loads(json.dumps(ask)), "unlisted_robots": [{"name": "Slow", "kind": "arm"}]}, NEAR)
still = CT.check(mobile(), {k: {**v, **({"kinematics": False} if k == "arm1" else {})} for k, v in KNOWN.items()})
check("an arm without motion data: the nearest arms that move are named, a shareable one first; a design that takes it fails, and a request "
      "that names it may stop with a question",
      CT.alike(NEAR, "slow") == ["same", "kept", "long"] and not any("is in the list as" in c["reason"] for c in u5["checks"])
      and any(c["status"] == "fail" and "M03 is arm1" in c["reason"] and "no motion data" in c["reason"] for c in still["checks"])
      and not any("no motion data" in c["reason"] for c in mobile()["checks"]), (CT.alike(NEAR, "slow"), u5["checks"][:3]))

def chose(c, change=None):
    f = Path(tempfile.mkdtemp(prefix="choice_", dir=TMP))
    (f / "input").mkdir(parents=True, exist_ok=True)
    if c is not None:
        (f / "input" / "robots.json").write_text(json.dumps(c), encoding="utf-8")
    d = json.loads(json.dumps(MOBILE))
    if change:
        change(d)
    d = CT.check(d, KNOWN, f)
    return d, next((x for x in d["checks"] if "input/robots.json" in x["reason"]), None)


_, c1 = chose({"arm": "arm1", "mobile": "mob1", "gripper": "default"})
_, c2 = chose({"arm": "arm2", "mobile": "none", "gripper": "g1"})
c3, c4 = chose(None)
check("input/robots.json: a design that uses the robot arm, the mobile robot and the gripper the person chose passes; one that uses others "
      "fails and names each; without the file the checks are the same as before, word for word",
      c1["status"] == "pass" and "arm arm1, mobile robot mob1, gripper default" in c1["reason"]
      and c2["status"] == "fail" and "M03 is arm1, the person chose arm2" in c2["reason"] and "the person chose no mobile robot, the design has M02 mob1" in c2["reason"]
      and "ask the person" in c2["reason"] and "M03 carries its own gripper, the person chose g1" in c2["reason"]
      and c4 is None and c3["checks"] == mobile()["checks"], (c1, c2))

KEPT = {k: {**v, "share": k != "arm1"} for k, v in KNOWN.items()}


def shared(request="", quote=None, pick=None, reply=None, before=None, attached=False, kind="new", robot="arm1", mobile="auto", known=KEPT):
    f = Path(tempfile.mkdtemp(prefix="share_", dir=TMP))
    (f / "input" / "files").mkdir(parents=True) if attached else (f / "input").mkdir()
    (f / "logs").mkdir()
    (f / "input" / "workflow.md").write_text(request, encoding="utf-8")
    if pick:
        (f / "input" / "robots.json").write_text(json.dumps({"arm": pick, "mobile": mobile, "gripper": "auto"}), encoding="utf-8")
    if reply:
        (f / "logs" / "replies.jsonl").write_text(json.dumps({"n": 1, "text": reply, "by": "person"}) + "\n", encoding="utf-8")
    d = json.loads(json.dumps(MOBILE))
    d["modules"][1]["kind"], d["modules"][2]["kind"] = "new", kind
    d["modules"][2]["asset"].update(robot=robot, **({"quote": quote} if quote else {}))
    if before is not None:
        (f / "logs" / "design_before_reply_1.json").write_text(json.dumps({**d, "checks": [{"reason": before}]}, indent=1), encoding="utf-8")
    d = CT.check(d, known, f)
    return next((x["status"], x["reason"]) for x in d["checks"] + [{"status": None, "reason": "public sharing"}] if "public sharing" in x["reason"])


ASKS = "Move the jars with a robot arm."
got = [shared(ASKS), shared(ASKS, pick="auto"), shared(ASKS, "Maker Arm 1 robot"), shared(ASKS, before="M03 is arm1, and the person did not ask for it: take")]
check("an arm the list marks `share: no` that nobody asked for fails, also when the choice is left open, when its words are not the person's, "
      "or when the design before the reply had failed for it", all(s == "fail" and "`share: yes`" in r for s, r in got), got)
got = [shared(ASKS, pick="arm1"), shared("Move the jars with  a Maker Arm 1.", "a maker arm 1"), shared(ASKS, "use Maker Arm 1", reply="Please use Maker Arm 1."),
       shared(ASKS, before="ok"), shared(ASKS, "Maker Arm 1", attached=True), shared(ASKS, kind="existing"), shared(ASKS, robot="arm2")]
check("such an arm is used when the person chose it, named it in the request or a reply, or had it before the reply; words that may stand in an "
      "attached file stay open; an arm that is there already and one marked `share: yes` have no such check",
      [s for s, _ in got] == ["pass"] * 4 + ["unknown", None, None], got)
MOB = {k: {**v, "share": k != "mob1"} for k, v in KNOWN.items()}
got = [shared(ASKS, known=MOB), shared(ASKS, pick="arm1", known=MOB), shared(ASKS, pick="auto", mobile="mob1", known=MOB)]
check("the same holds for a mobile robot, whose own choice counts and not that of the arm",
      [s for s, _ in got] == ["fail", "fail", "pass"] and all("M02 is mob1" in r for _, r in got), got)


def own_tool(urdf="g.urdf", step=None, needs_cad=False, **tool):
    def change(d):
        d["modules"][2]["asset"]["gripper"] = "M04"
        d["modules"].append({"id": "M04", "name": "my_gripper", "kind": "new", "needs_cad": needs_cad, "role": "tool", "requirements": ["R01"],
                             "purpose": "Holds the jar.", "principle": "Two fingers close on it.", "size_m": [0.08, 0.05, 0.1],
                             "components": [{"id": "C01", "name": "finger", "source": "make"}], "sequence": ["it closes"],
                             "requires": [{"id": "M04-R01", "text": "holds the jar", "from": ["R01"]}],
                             "motions": [{"name": "fingers", "type": "prismatic", "range": "0 to 20 mm"}],
                             "tool": {"opening_mm": [10, 50], "grasp_mm": 90, "closes": "fingers", "step": step, "urdf": urdf, **tool}})
    return change


g1, gc = chose({"arm": "auto", "mobile": "auto", "gripper": "own", "own": {"name": "my gripper", "urdf": "g.urdf"}}, own_tool())
gt = next((x for x in g1["checks"] if x["module"] == "M04"), {})
g2, _ = chose({"arm": "auto", "mobile": "auto", "gripper": "own", "own": {"name": "my gripper", "urdf": "g.urdf"}}, own_tool(grasp_mm=None, opening_mm=None))


def roll(**item):
    d, _ = chose({"arm": "auto", "mobile": "auto", "gripper": "default"}, lambda d: d["items"].append({"id": "I09", "name": "roll", "shape": "box", **item}))
    return next((c["reason"] for c in d["checks"] if "I09" in str(c.get("reason")) and "round about a lying axis" in str(c["reason"])), None)


got = [roll(size_mm=[250, 100, 100], round="x"), roll(size_mm=[100, 250, 100], round="y"), roll(size_mm=[100, 250, 100], round="x"), roll(size_mm=[250, 100, 100], round="z"),
       roll(shape="cylinder", size_mm=[100, 250], axis="x")]
check("an item that is round about a lying axis is a box with `round`, whose other two sizes are its diameter; anything else is told so",
      got[:2] == [None, None] and all(got[2:]) and "diameter 100 mm, length 250 mm" in CT.item_text({"id": "I09", "shape": "box", "size_mm": [250, 100, 100], "round": "x"}), got)


def needs(source):
    d = design(lambda d: d["modules"][0].update(requires=[{"id": f"{d['modules'][0]['id']}-R01", "text": "34 mm clear for the fingers", "from": ["R01", source]}]))
    return [c["reason"] for c in d["checks"] if "names unknown requirement" in str(c["reason"])]


check("requires: an entry may come from a request of another module of the design besides the requirements; any other name is an error",
      needs("M02:Q01") == [] and needs("M77:Q01") and needs("R99"), (needs("M02:Q01"), needs("M77:Q01"), needs("R99")))


def strip(made_by):
    d, _ = chose({"arm": "auto", "mobile": "auto", "gripper": "default"},
                 lambda d: d["items"].append({"id": "I09", "name": "strip", "shape": "box", "size_mm": [90, 20, 1], "made_by": made_by}))
    return next((c["reason"] for c in d["checks"] if "made_by must be" in str(c["reason"])), None), next(o for o in d["operations"] if o["kind"] == "act")["id"]


act = strip(None)[1]
got = [strip(None)[0], strip(act)[0], strip("O99")[0]]
check("an item that is made during the batch names the act that makes it; anything else is told so", got[:2] == [None, None] and got[2]
      and "unavailable until O04 makes it" in CT.item_text({"id": "I09", "shape": "box", "size_mm": [90, 20, 1], "made_by": "O04"}), got)
g5, _ = chose({"arm": "auto", "mobile": "auto", "gripper": "own", "own": {"name": "my gripper", "urdf": "g.urdf"}}, own_tool(suction=True, opening_mm=None, closes=None))
cup_ = [x for x in g5["checks"] if "my_gripper (M04, the person's own)" in x["reason"]]
check("a gripper that holds with a vacuum cup has no opening to ask for and no fingers that need room", any(x["status"] == "pass" and "from above with its vacuum cup" in x["reason"] for x in cup_)
      and not any("the opening of" in x["reason"] or "no outer size for the gripper" in x["reason"] for x in g5["checks"]), cup_)
g3, gc3 = chose({"arm": "auto", "mobile": "auto", "gripper": "own", "own": {"name": "my gripper", "text": "two fingers"}}, own_tool())
g4, _ = chose({"arm": "auto", "mobile": "auto", "gripper": "own", "own": {"name": "my gripper", "text": "two fingers"}}, own_tool(urdf=None, needs_cad=True))
gd = CT.description(g4, g4["modules"][3])
check("a gripper of the person's own is a module of role tool: it has no place, the arm names it as its gripper, the check gives its opening, its grasp "
      "line and the motion that closes it; a value the person did not give is left to the system stage, which measures it (unknown); a text-only gripper with a URDF named fails the choice, "
      "and its description tells the CAD stage how to draw it",
      gc["status"] == "pass" and first(g1)[0] == "pass" and gt.get("status") == "pass" and "rides on the flange of M03" in gt["reason"]
      and "opens 10 to 50 mm, grasps 90 mm from its mounting face and closes with fingers" in gt["reason"] and g1["modules"][3]["role"] == "tool"
      and any(x["module"] == "M04" and x["status"] == "unknown" and "not given: its opening range, the distance from its mounting face to its grasp line: the system stage measures them" in x["reason"] for x in g2["checks"])
      and any("the opening of my_gripper (M04, the person's own), the gripper of" in x["reason"] for x in g2["checks"])
      and gc3["status"] == "fail" and "the CAD stage draws it" in gc3["reason"]
      and "A gripper of the person's own" in gd and "on the plane z = 0" in gd and "closed by: fingers" in gd
      and "a gripper of the person's own (role tool) rides on an arm" in first(chose(None, own_tool(urdf="g.urdf", needs_cad=True))[0])[1],
      (gc, gt, [x for x in g1["checks"] if x["status"] != "pass"][:4], gc3))

AUTO = {"arm": "auto", "mobile": "auto", "gripper": "auto"}
_, a1 = chose(AUTO)
_, a2 = chose(AUTO, lambda d: d["modules"][2]["asset"].update(gripper="g1"))
_, a3 = chose(AUTO, own_tool(urdf=None, needs_cad=True))
_, a4 = chose(AUTO, own_tool())
check('the gripper chosen as "auto" is the one the request asks for: the arm\'s own, one of the list, or one drawn from the words of the request all '
      "follow the choice; one with a file the person did not give does not",
      a1 and a2 and a3 and a4 and a1["status"] == a2["status"] == a3["status"] == "pass" and "gripper auto" in a1["reason"] and "gripper auto (M04)" in a3["reason"]
      and a4["status"] == "fail" and "the CAD stage draws it" in a4["reason"], (a1, a2, a3, a4))

gs = TMP / "grip_step"
(gs / "concept" / "input" / "robots").mkdir(parents=True)
(gs / "concept" / "input" / "robots" / "grip.step").write_text("ISO-10303-21;", encoding="utf-8")
gm = gs / "modules" / "M04_my_gripper"
(gm / "text").mkdir(parents=True)
(gm / "module.json").write_text(json.dumps({"create_from": "text", "module_id": "M04"}), encoding="utf-8")
FLOW.tool_step(gs / "concept", gm, {"role": "tool", "tool": {"step": "grip.step"}})
FLOW.tool_step(gs / "concept", gs / "modules" / "M05_x", {"role": "process", "tool": {"step": "grip.step"}})
gj = json.loads((gm / "module.json").read_text(encoding="utf-8"))
check("a gripper of the person's own given as a STEP goes the way of a given CAD: the file lands in the module's cad/ with its name and hash, "
      "so stage 2 takes it as it is; another module is left alone",
      (gm / "cad" / "grip.step").is_file() and FLOW.given_cad(gm) and "create_from" not in gj and gj["step_file"] == "grip.step"
      and gj["module_id"] == "M04" and len(gj["step_sha256"]) == 64 and not (gs / "modules" / "M05_x").exists(), gj)

print(json.dumps({"passed": sum(ok), "total": len(ok)}))
GRIP = {"at_mm": [-20, 0], "wide_mm": 15, "along": "y"}
handle = mobile(lambda d: d["items"][0].update(shape="box", size_mm=[60, 40, 30], grip_at=GRIP, file="input/files/jar.step"))
no_grip = [CT.format_errors({**json.loads(json.dumps(MOBILE)), "items": [{**MOBILE["items"][0], "grip_at": g}]}) for g in (
    {"at_mm": [-20], "wide_mm": 15, "along": "y"}, {"at_mm": [-20, 0], "wide_mm": 0, "along": "y"}, {"at_mm": [-20, 0], "wide_mm": 15, "along": "z"}, GRIP)]
told_h = [CT.description(handle, m) for m in handle["modules"]]
drawn_h = [CT.items_at(handle, m["id"]) for m in handle["modules"]]
check("an item says which part of it a gripper holds (`grip_at`): the arm is told where and how wide, the room kept for its fingers lies round that point and is "
      "as wide as that part needs, and the CAD of its module is told both and where the drawing of the item lies",
      CT.walk(handle)["geo"][0]["grip_at"] == {"at": [-0.02, 0.0], "wide": 0.015, "along": "y"} and [any("grip_at" in e for e in x) for x in no_grip] == [True, True, True, False]
      and CT.grip_width(handle["items"][0]) == 15 and CT.grip_width(MOBILE["items"][0]) == min(MOBILE["items"][0]["size_mm"][:-1])
      and all(("held by a part 15 mm wide along y, its middle -20, 0 mm from the middle of the item, drawing `input/given/I01.step`" in t) == ("I01" in i) for t, i in zip(told_h, drawn_h))
      and any("I01" in i for i in drawn_h) and [CT.item_drawing({"file": f}) for f in ("input\\files\\a.STEP", "b.png", None)] == ["a.STEP", None, None], (no_grip, drawn_h))


def grasps(size, below, rider=None):
    """Where the fingers take an item of this height, in mm above its foot: alone, or with something standing on it."""
    def change(d):
        d["items"][0].update(shape="box", size_mm=[60, 40, size], **({"grip_below_top_mm": below} if below else {}),
                             **({"seats": [{"id": "S09", "name": "on it", "item": "I02", "at_mm": [0, 0, size], "filled": True}]} if rider else {}))
        if rider:
            d["items"].append({"id": "I02", "name": "vial", "shape": "cylinder", "size_mm": [20, rider]})
    g = CT.walk(mobile(change))["geo"][0]
    return round(ARM.grasp_height(g) * 1000, 6)


check("the height of a grip goes by the item itself, whatever stands on it: so far below its own top, the middle of an item too low for that",
      [grasps(50, 12), grasps(50, 12, 33), grasps(24, 12), grasps(24, 12, 44), grasps(20, None), grasps(20, None, 44)] == [38, 38, 12, 12, 10, 10],
      [grasps(50, 12), grasps(50, 12, 33), grasps(24, 12), grasps(24, 12, 44), grasps(20, None), grasps(20, None, 44)])

check("the lengths of a text come out in mm: an area written side by side is two lengths, an area or a volume in one number is none",
      [CT.lengths(s) for s in ("2x2 cm² glass, 0.7 mm thick", "2 cm x 3 cm", "4 cm² of foil in 20 mL at 5 m/s", "1,200 mm", "20 × 20 (mm)", "50 µm")]
      == [[20, 20, 0.7], [20, 30], [], [1200], [20, 20], [0.05]])
sized = TMP / "sized"
(sized / "input").mkdir(parents=True)
(sized / "reference" / "given").mkdir(parents=True)
(sized / "input" / "workflow.md").write_text("The arm moves four 2x2 cm² glass plates, 0.7 mm thick.", encoding="utf-8")
(sized / "reference" / "given" / "a.step.tsv").write_text("n\tassembly\tname\tx0\ty0\tz0\tx1\ty1\tz1\n1\t\tglass\t0\t0\t0\t200\t200\t7\n", encoding="utf-8")


def sizes(size, file=None, quote=None):
    return CT.size_checks({"items": [{"id": "I01", "title": "Glass", "shape": "box", "size_mm": size, "file": file, "quote": quote}]}, sized)


told, wrong, cad, both, free, none = (sizes([20, 20, 0.7], quote="2x2 cm² glass plates, 0.7 mm"), sizes([200, 200, 0.7], quote="2x2 cm² glass"),
                                      sizes([20, 20, 0.7], "input/files/a.step"), sizes([200, 200, 7], "input/files/a.step"),
                                      sizes([20, 20, 0.7], quote="3x3 cm glass"), sizes([5, 5, 5]))
check("an item is of the size the request gives and of the size of its file; ten times off fails and says it looks like a wrong unit",
      [[s for s, _ in x] for x in (told, wrong, cad, both, free, none)] == [["pass"], ["fail"], ["fail"], ["pass"], ["unknown"], []]
      and all("10 times larger: a wrong unit?" in x[0][1] for x in (wrong, cad)), (told, wrong, cad, both, free))

def guarded(rows):
    """The checks about what keeps people safe of a design with these safeguards, by the kind they speak of."""
    ends = [{"module": m["id"], "port": "24 V"} for m in MOBILE["modules"][:2]]
    d = mobile(lambda d: d.update(safeguards=rows, connections=[{"id": "W01", "kind": "signal", "from": ends[0], "to": ends[1]}]))
    return {k: [c["status"] for c in d["checks"] if c["reason"].startswith(what)] for k, what in CT.SAFEGUARDS.items()}


safe = guarded([{"id": "G01", "kind": "stop", "state": "designed", "text": "a button", "connections": ["W01"]},
                {"id": "G02", "kind": "guard", "state": "designed", "text": "a fence"}, {"id": "G03", "kind": "interlock", "state": "none", "text": "no door", "why": "nothing opens"}])
misfit = [CT.format_errors({**json.loads(json.dumps(MOBILE)), "safeguards": [{"id": "G01", "text": "x", **g}]}) for g in (
    {"kind": "fence", "state": "designed"}, {"kind": "guard", "state": "open", "components": ["C01"]})]
silent = [c["status"] for c in mobile()["checks"] if "`safeguards`" in c["reason"]]
check("the design says how it is stopped, guarded and wired: nothing said, not settled or called designed without a part of the design stays open",
      list(safe.values()) == [["pass"], ["unknown"], ["pass"], ["unknown"]] and silent == ["unknown"]
      and all(any(x.startswith(want) for x in got) for want, got in zip(("safeguard G01: needs", "safeguard G01: components"), misfit)), (safe, silent, misfit))

if all(ok):
    shutil.rmtree(TMP, ignore_errors=True)
else:
    print(f"fixture kept: {TMP}")
sys.exit(0 if all(ok) else 1)
