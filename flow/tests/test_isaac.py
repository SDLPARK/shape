import os as _os; _os.environ.setdefault("SHAPE_REVIEW", "off"); _os.environ.setdefault("SHAPE_KEPT", "off")
import importlib.util
import json
import math
import random
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

RUNNER = Path(__file__).resolve().parents[2] / "3_sim" / "simulator" / "isaac_motion.py"
spec = importlib.util.spec_from_file_location("isaac_motion", RUNNER)
IM = importlib.util.module_from_spec(spec)
spec.loader.exec_module(IM)
TMP = Path(tempfile.mkdtemp(prefix="cadtwin_isaac_test_")).resolve()
FPS = 30
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def at(x=0.0, y=0.0, z=0.0, yaw=0.0, roll=0.0):
    c, s, cr, sr = (f(math.radians(a)) for a in (yaw, roll) for f in (math.cos, math.sin))
    M = np.eye(4)
    M[:3, :3] = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]) @ np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]])
    M[:3, 3] = x, y, z
    return M


def ease(tp, start, sec, a, b):
    return np.array([a + (b - a) * IM.smooth((u - start) / sec) for u in tp])


def joint_poses(q, axis, turning):
    a, out = np.asarray(axis, float), []
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    for v in q:
        M = np.eye(4)
        if turning:
            M[:3, :3] += math.sin(v) * K + (1 - math.cos(v)) * K @ K
        else:
            M[:3, 3] = a * v
        out.append((at(0.1, -0.2, 0.3, yaw=30) @ M).round(6).tolist())
    return out


def run(joints, paths, moves=(), waves=(), swings=None, seconds=6.0, lost=()):
    t = np.round(np.arange(0.0, seconds + IM.REST, 1 / FPS), 4)
    key = "U/{}".format
    rec = {"t": t.tolist(), "poses": {}, "attach": [], "swings": swings or {}, "not_found": list(lost),
           "rel": {key(n): joint_poses(p(t - IM.REST), joints[n]["axis"], joints[n]["type"] != "prismatic") for n, p in paths.items()},
           "moving": [{"name": n, "urdf": "U", "type": j["type"], "home": 0.0, "lower": -1.0, "upper": 1.0, "limit": j.get("limit", "model")}
                      for n, j in joints.items() if not j.get("mimic") and j.get("range", True)],
           "joints": {key(n): {"type": j["type"], "parent": j.get("parent", "base"), "child": j.get("child", n), "axis": j["axis"],
                               "velocity": j.get("velocity"), "mimic": j.get("mimic")} for n, j in joints.items()},
           "followers": [{"urdf": "U", "joint": n, "leader": j["mimic"]["joint"], "multiplier": j["mimic"]["multiplier"], "by": "job"}
                         for n, j in joints.items() if j.get("mimic")]}
    entry = {"name": "system", "urdfs": [{"name": "U", "urdf": "u.urdf", "drive_hold_targets": [{"name": n, "type": j["type"]} for n, j in joints.items()]}],
             "moves": list(moves), "waves": list(waves)}
    return entry, rec


def move(joint, a, b, sec=2.0, start=0.5):
    return {"urdf": "U", "joint": joint, "from": a, "to": b, "start_s": start, "seconds": sec}


SLIDE, SPIN = {"type": "prismatic", "axis": [0, 1, 0], "velocity": 1.0}, {"type": "continuous", "axis": [0, 0, 1], "velocity": 20.0}
TWO = 4 * math.pi


def moved(joint, a, b, path):
    return IM.judge(*run({"j": joint}, {"j": path}, moves=[move("j", a, b)]))["drives"]["moves"][0]


r = moved(SLIDE, 0.0, -0.24, lambda tp: ease(tp, 0.5, 2.0, 0.0, -0.24))
check("move: a slide that goes where it is sent is reached, with its signed travel", r["reached"] and r["ok"] and r["travel"] == -0.24 and r["error"] == 0.0 and "why" not in r, r)
r = moved(SPIN, 0.0, TWO, lambda tp: ease(tp, 0.5, 2.0, 0.0, TWO))
check("move: a joint sent two turns that makes two turns is reached", r["reached"] and abs(r["travel"] - TWO) < 1e-3, r)
r = moved(SPIN, 0.0, TWO, lambda tp: np.radians(np.interp(tp, [0.5, 1.3, 1.6, 2.5], [0, 240, 160, 360])))
check("move: sent two turns, it goes forth, back and forth again and ends one turn on: an event with the turns it made, though it stands as at its target",
      r["reached"] is False and r["ok"] is None and r["event"] is True and abs(r["travel"] - 2 * math.pi) < 1e-3 and "+1.00 turns for +2.00" in r["why"]
      and abs(r["shortfall"] - 2 * math.pi) < 1e-3, r)
r = moved(SPIN, 0.0, TWO, lambda tp: 0 * tp)
check("move: a joint that does not move is an event, also when its target is whole turns away", r["reached"] is False and r["ok"] is None and r["event"]
      and r["why"].startswith("it did not move"), r)
r = moved(SLIDE, 0.0, 0.05, lambda tp: ease(tp, 0.5, 2.0, 0.0, -0.05))
check("move: a joint that goes the wrong way is an event", r["ok"] is None and r["event"] and r["travel"] == -0.05 and r["why"].startswith("it went the wrong way"), r)
r, r2 = (moved(SLIDE, 0.0, 0.24, lambda tp, far=far: ease(tp, 0.5, 2.0, 0.0, far)) for far in (0.2388, 0.2395))
check("move: 1.2 mm short of 240 mm is an event with its shortfall; 0.5 mm short lies within the simulator's noise (NOISE_M, the one number) and is reached",
      r["reached"] is False and r["ok"] is None and r["shortfall"] == 0.0012 and abs(r["error"] - 0.0012) < 1e-5 and r2["reached"] and r2["ok"] is True
      and IM.NOISE_M == 0.001 and "event" not in r2, (r, r2))
r = moved(SPIN, 0.0, 84.0, lambda tp: 84.0 * np.clip(tp - 0.5, 0.0, 1.0))
check("move: a joint that turns 2.8 rad from one sample to the next cannot be followed turn by turn: not judged, no event",
      r["reached"] is False and r["ok"] is None and "event" not in r and r["why"].startswith("not judged") and "cannot be counted" in r["why"], r)
e, rec = run({"j": SLIDE}, {"j": lambda tp: ease(tp, 0.5, 2.0, 0.0, 0.008)}, moves=[move("j", 0.0, 0.02)])
rec["contacts"] = {"pairs": [{"a": "U/j", "b": "item:vial", "first": 1.6, "last": 2.9, "min_sep": -0.0002, "min_sep_t": 2.0, "max_force_n": 12.5, "rest": False},
                             {"a": "U/j", "b": "item:far", "first": 5.0, "last": 6.0, "min_sep": -0.0002, "min_sep_t": 5.5, "max_force_n": 1.0, "rest": False}]}
r = IM.judge(e, rec)["drives"]["moves"][0]
check("move: a joint that stops short on an item is an event like any other, with what its body touched meanwhile as a fact (depth, force); no "
      "'pressed' pass", r["ok"] is None and r["event"] and r["touched"] == [{"body": "item:vial", "penetration_mm": 0.2, "force_n": 12.5}]
      and "its body touched item:vial (0.2 mm, 12.5 N)" in r["why"] and "pressed" not in r and r["shortfall"] == 0.012, r)
e, rec = run({"j": SLIDE}, {"j": lambda tp: ease(tp, 0.5, 1.0, 0.0, 0.1) + ease(tp, 1.5, 1.0, 0.0, 0.1)}, moves=[move("j", 0.0, 0.1, 1.0), move("j", 0.1, 0.2, 1.0, 1.5)])
check("move: a move is read until the next move of its joint starts", [m["reached"] for m in IM.judge(e, rec)["drives"]["moves"]] == [True, True])

joints = {"j": SLIDE, "stuck": {**SLIDE, "range": False}, "gone": {**SLIDE, "range": False}, "f": {**SLIDE, "mimic": {"joint": "j", "multiplier": 1.0}}}
e, rec = run(joints, {"j": lambda tp: ease(tp, 0.5, 2.0, 0.0, 0.1), "f": lambda tp: ease(tp, 0.5, 2.0, 0.0, 0.1)}, lost=["U/gone"],
             moves=[move("j", 0.0, 0.1), move("stuck", 0.0, 0.1), move("gone", 0.0, 0.1), move("f", 0.0, 0.1), move("ghost", 0.0, 0.1), move("j", 0.1, 0.2, 0.0, 3.0)],
             waves=[{"urdf": "U", "joint": "stuck", "amplitude": 0.01, "frequency_hz": 1.0, "start_s": 3.0, "seconds": 2.0}])
D = IM.judge(e, rec)["drives"]
check("not run: a move or wave of a joint without a range, without a joint in the stage, of a follower, of no joint of the job or of 0 s is a row "
      "that was not run, with the reason; it is not reached",
      [m.get("ran", True) for m in D["moves"]] == [True, False, False, False, False, False] and all(m["reached"] is False and m["ok"] is False for m in D["moves"][1:])
      and [m["why"].split(": ", 1)[1][:22] for m in D["moves"][1:]] == ["its model gives it no ", "the stage has no joint", "it follows j and has n", "the job has no such jo", "it is given 0 s"]
      and D["waves"][0]["ran"] is False and D["waves"][0]["ok"] is False and D["waves"][0]["why"].startswith("not run: "), D)
T = IM.tally({"drives": D})
check("not run: such rows are failures of the run (no event, no review): they count in failed_rows", T["verdicts"]["move"] == {"passed": 1, "failed": 5}
      and T["verdicts"]["wave"] == {"passed": 0, "failed": 1} and T["failed_rows"] == 7 and T["verdicts"]["joint"] == {"passed": 0, "failed": 1} and T["events"] == 0, T)

JAWS = {"jaw": {"type": "prismatic", "axis": [-1, 0, 0]}, "jaw2": {"type": "prismatic", "axis": [1, 0, 0], "mimic": {"joint": "jaw", "multiplier": 1.0}}}


def followed(sign, multiplier=1.0):
    j = {**JAWS, "jaw2": {**JAWS["jaw2"], "mimic": {"joint": "jaw", "multiplier": multiplier}}}
    paths = {"jaw": lambda tp: ease(tp, 0.5, 2.0, 0.0, 0.005), "jaw2": lambda tp: ease(tp, 0.5, 2.0, 0.0, sign * 0.005)}
    return IM.judge(*run(j, paths, moves=[move("jaw", 0.0, 0.005)]))["drives"]["mimic"][0]


r, r2 = followed(1), followed(-1)
check("mimic: a follower that goes along is ok; one that goes the other way is an event", r["ok"] and (r["expected"], r["moved"]) == (0.005, 0.005)
      and r2["ok"] is None and r2["event"] and r2["moved"] == -0.005 and r2["why"].startswith("it went the wrong way"), (r, r2))
r, r2 = followed(-1, -1.0), followed(1, -1.0)
check("mimic: with a negative multiplier the other way is the right one", r["ok"] and r["expected"] == -0.005 and r2["ok"] is None and r2["event"], (r, r2))

e, rec = run({"a": SLIDE, "b": {**SLIDE, "limit": "test"}}, {n: lambda tp: ease(tp, 0.5, 2.0, 0.0, 0.1) for n in "ab"}, moves=[move("a", 0.0, 0.1), move("b", 0.0, 0.1)])
D = IM.judge(e, rec)["drives"]
check("level: a joint without an effort limit makes its own rows kinematic, not those of the others",
      [m["level"] for m in D["moves"]] == ["dynamic", "kinematic"] and D["limits"] == {"model": 1, "test": 1} and D["level"] == "kinematic", D)

e, rec = run({"j": SLIDE}, {"j": lambda tp: ease(tp, 0.5, 1.0, 0.0, 1.0) - ease(tp, 2.0, 1.6, 0.0, 1.0)}, moves=[move("j", 0.0, 1.0, 1.0), move("j", 1.0, 0.0, 1.6, 2.0)],
             waves=[{"urdf": "U", "joint": "j", "amplitude": 0.04, "frequency_hz": 5.0, "start_s": 4.0, "seconds": 1.0}])
D = IM.judge(e, rec)["drives"]
check("command: a move whose peak speed (pi/2 times its mean) or a wave whose peak speed (2 pi f amplitude) is over the velocity limit of its joint is "
      "listed as infeasible, an event; one below it is not",
      [(x["kind"], x["start_s"], x["peak_speed"], x["velocity_limit"], x["ok"], x["event"]) for x in D["infeasible"]]
      == [("move", 0.5, 1.5708, 1.0, None, True), ("wave", 4.0, 1.25664, 1.0, None, True)]
      and IM.tally({"drives": D})["verdicts"]["command"] == {"passed": 0, "failed": 0, "events": 2}, D["infeasible"])
check("command: the plan test names them before a run", len(IM.plantest({**e, "urdfs": [{"name": "U", "drive_hold_targets": [{"name": "j", "type": "prismatic", "velocity": 1.0}]}]})["over_speed"]) == 2)

WU = {"urdf": "U", "joint": "u", "amplitude": 0.002, "frequency_hz": 5.0, "phase_deg": 90, "ramp_s": 0.5, "start_s": 1.0, "seconds": 6.0}
WV = {**WU, "joint": "v", "phase_deg": 0}
PAIR = {"u": {"type": "prismatic", "axis": [1, 0, 0], "parent": "base", "child": "mid"}, "v": {"type": "prismatic", "axis": [0, 1, 0], "parent": "mid", "child": "top"}}
TAU = np.arange(0.0, 6.0 + 1e-9, 1 / 16 / 5.0)


def cmd(w, f=None):
    return np.array([IM.wave_at({**w, "frequency_hz": f or w["frequency_hz"]}, u) for u in TAU])


def waved(x, y=None, joints=PAIR, wu=WU):
    probe = {str(n): {"t0": 1.0, "dt": 1 / 80, "x": v.tolist()} for n, v in enumerate([x] if y is None else [x, y])}
    return IM.judge(*run(joints, {}, waves=[wu] if y is None else [wu, WV], swings=probe, seconds=8.0))["drives"]["waves"]


a, b = waved(0.96 * cmd(WU), 0.96 * cmd(WV))
check("orbit: two slides that draw the circle they are sent are ok, with its radius, its roundness and its turns over the whole time",
      a["ok"] and b["ok"] and a["orbit"]["ok"] and a["orbit"]["with"] == "v" and b["orbit"]["with"] == "u" and abs(a["orbit"]["radius"] - 0.00192) < 1e-6
      and a["orbit"]["out_of_round"] < 0.01 and abs(a["orbit"]["turns"] - a["orbit"]["turns_expected"]) < 0.2 and 29 < a["orbit"]["turns"] <= 30
      and a["achieved"] == 0.00192 and a["achieved_hz"] == 5.0 and a["cycles"] == a["cycles_expected"] and a["judged_s"] == 6.0 and a["level"] == "dynamic", (a, b))
a, b = waved(cmd(WU), cmd(WU))
check("orbit: a line instead of a circle is an event, though each slide swings as it should", a["ok"] is None and a["event"] and b["ok"] is None and a["orbit"]["ok"] is None
      and "it is no circle" in a["why"] and a["achieved"] == 0.002 and a["cycles"] == a["cycles_expected"] and a["orbit"]["out_of_round_mm"] > 1.0, a)
a, b = waved(cmd(WU), -cmd(WV))
check("orbit: a circle the wrong way round is an event", a["ok"] is None and a["event"] and abs(a["orbit"]["turns"] + a["orbit"]["turns_expected"]) < 0.2 and a["orbit"]["turns"] < -29
      and "it goes round the wrong way" in a["why"] and a["orbit"]["out_of_round"] < 0.01, a)
a, b = waved(cmd(WU, 2.5), cmd(WV, 2.5))
check("orbit: half the revolutions are an event", a["ok"] is None and a["event"] and abs(a["orbit"]["turns"] - a["orbit"]["turns_expected"] / 2) < 0.6 and abs(a["achieved_hz"] - 2.5) < 0.1
      and "cycles for" in a["why"] and "turns for" in a["why"], a)
a, b = waved(cmd(WU) * (TAU < 3.0), cmd(WV) * (TAU < 3.0))
check("orbit: a circle that stops half way is an event", a["ok"] is None and a["event"] and a["orbit"]["turns"] < 0.55 * a["orbit"]["turns_expected"], a)
a, b = waved(0.4 * cmd(WU), 0.4 * cmd(WV))
check("orbit: a circle 1.2 mm short of its 2 mm radius is an event (the noise is 1 mm); the row says the radius and the swing it made",
      a["ok"] is None and a["event"] and "its radius is 0.0008 for 0.002" in a["why"] and "it swings 0.0008 for 0.002" in a["why"], a)
a, b = waved(0.7 * cmd(WU), 0.7 * cmd(WV))
check("orbit: a circle 0.6 mm short of its radius lies within the noise: no event", a["ok"] is True and b["ok"] is True and a["orbit"]["ok"] is True, (a, b))
a, b = waved(cmd(WU), cmd(WV), {**PAIR, "v": {**PAIR["v"], "axis": [1, 0, 0]}})
check("orbit: two slides along the same line are no circle to judge: each is a wave of its own", a["ok"] and b["ok"] and "orbit" not in a and "orbit" not in b, (a, b))
(a,), (b,), (c,) = waved(0.96 * cmd(WU)), waved(cmd(WU, 2.5)), waved(0 * TAU)
check("wave: one wave is read on its amplitude and its cycles over the whole time: as sent ok, half the cycles and a joint that stands still are events",
      a["ok"] and "orbit" not in a and a["cycles"] == a["cycles_expected"] and b["ok"] is None and b["event"] and b["cycles"] < 0.55 * b["cycles_expected"]
      and c["ok"] is None and c["event"] and c["achieved"] == 0.0 and c["cycles"] == 0, (a, b, c))
(a,) = waved(cmd(WU), wu={**WU, "planned_s": 600.0})
check("wave: of a wave the job cut from a longer plan the row says how much was run and judged; the rest is not called passed",
      a["ok"] and (a["planned_s"], a["judged_s"], a["not_run_s"]) == (600.0, 6.0, 594.0), a)
slow = {"urdf": "U", "joint": "u", "amplitude": 0.01, "frequency_hz": 1.0, "ramp_s": 0.5, "start_s": 1.0, "seconds": 4.0}
(a,) = IM.judge(*run({"u": PAIR["u"]}, {"u": lambda tp: np.array([IM.wave_at(slow, x - 1.0) for x in tp])}, waves=[slow]))["drives"]["waves"]
fast = {**slow, "frequency_hz": 25.0}
(b,) = IM.judge(*run({"u": PAIR["u"]}, {"u": lambda tp: np.array([IM.wave_at(fast, x - 1.0) for x in tp])}, waves=[fast]))["drives"]["waves"]
check("wave: without the runner's probe a wave is read from the samples of the recording when they are 8 a period; when they are fewer it is not "
      "judged (no event), and the row says so", a["ok"] and a["achieved_hz"] == 1.0 and b["ok"] is None and "event" not in b and "cannot be counted" in b["why"], (a, b))

tp = np.round(np.arange(-1.0, 12.0, 1 / FPS), 4)
LINK = [at(float(np.interp(u, [4, 6], [0.0, 0.3])), 0.0, 0.3 + float(np.interp(u, [3, 4, 6, 7], [0.0, 0.1, 0.1, 0.0]))) for u in tp]
IN_HAND, START, GOAL = at(0.0, 0.0, -0.1), at(0.0, 0.0, 0.2), at(0.3, 0.0, 0.2)
ITEMS = [{"id": "item", "shape": "cylinder", "size_m": [0.02, 0.05], "pose_m": START.tolist()}, {"id": "box", "shape": "box", "size_m": [0.04, 0.02, 0.03], "pose_m": START.tolist()}]


def held(in_hand=lambda u: IN_HAND, goal=GOAL, after=lambda u, P: P, gripped=True):
    item, last = [], START
    for u, L in zip(tp, LINK, strict=True):
        last = L @ in_hand(u) if gripped and 2.0 <= u <= 7.2 else last
        item.append(after(u, last) if u > 7.2 else last)
    entry = {"items": ITEMS[:1], "holds": [{"item": "item", "link": "hand", "t0": 2.0, "t1": 7.2, "pose": goal.tolist()}]}
    return IM.transfer_report(entry, tp, {"arm:hand": LINK, "item:item": item})["holds"][0]


h = held()
check("hold: an item that goes with the link and is set down where the plan sets it down is carried",
      h["result"] == "carried" and h["ok"] and h["gripped"] and (h["slip_mm"], h["turn_deg"], h["set_down_error_mm"]) == (0.0, 0.0, 0.0) and h["at_rest"] and h["set_down_ok"], h)
h = held(lambda u: at(0.0, float(np.interp(u, [4, 5], [0.0, 0.005])), -0.1))
check("hold: an item that slides 5 mm sideways in the grip has slipped (an event), though its distance from the link changes by a tenth of a millimetre",
      h["result"] == "slipped" and h["ok"] is None and h["event"] and h["slip_mm"] == 5.0 and math.hypot(0.1, 0.005) - 0.1 < 0.00013 and "shifted 5.0 mm" in h["why"], h)
h = held(lambda u: at(0.0, 0.0, -0.1, yaw=float(np.interp(u, [4, 5], [0.0, 20.0]))))
check("hold: an item that turns 20 degrees in the grip has slipped, though it does not shift", h["result"] == "slipped" and h["slip_mm"] == 0.0 and h["turn_deg"] == 20.0
      and h["set_down_ok"], h)
h = held(goal=at(0.3, 0.0, 0.19))
check("hold: an item the arm leaves 10 mm above where the plan sets it down is an event of the set-down, with the numbers",
      h["result"] == "not set down in its place" and h["ok"] is None and h["event"] and h["set_down_ok"] is None and h["set_down_error_mm"] == 10.0 and h["slip_mm"] == 0.0
      and h["why"] == "set down 10.0 mm from its place" and h["gripped"] and h["link_moved_mm"] > 300, h)
h = held(goal=at(0.3, 0.0, 0.2, roll=8.0))
check("hold: an item set down tilted 8 deg is an event: an angle counts by what it moves at the item's extent (50 mm: 1 mm is 1.15 deg)",
      h["result"] == "not set down in its place" and h["tilt_deg"] == 8.0 and abs(math.degrees(IM.noise_rad(IM.extent(ITEMS[0]))) - 1.146) < 0.01, h)
h = held(after=lambda u, P: at(0.3 + 0.02 * (min(u, 7.7) - 7.2), 0.0, 0.2), goal=at(0.31, 0.0, 0.2))
check("hold: an item that is still moving when its set-down is read is an event, though it is at its place then", h["set_down_error_mm"] == 0.0 and h["at_rest"] is False
      and h["ok"] is None and h["event"] and "still moving" in h["why"], h)
h = held(gripped=False)
check("hold: an item that stays behind is not gripped: an event with how far each went", h["result"] == "not gripped" and h["gripped"] is False and h["ok"] is None
      and h["event"] and h["item_moved_mm"] == 0.0 and "while the link went" in h["why"], h)
check("hold: a hold of a link the run does not have is a failed row (no event)", IM.transfer_report({"items": ITEMS[:1], "holds": [{"item": "item", "link": "none", "t0": 2.0, "t1": 7.2, "pose": GOAL.tolist()}]},
                                                                                           tp, {"item:item": [START] * len(tp)})["holds"][0]["ok"] is False)

FINGER = {"urdf": "U", "link": "finger"}
LYING = at(0.3, 0.13, 0.21, roll=90.0)


def fixed(pose, planned=None, log=None, more=()):
    row = {"item": "item", "to": FINGER, "t0": 3.0, "t1": 5.0, **({"at": planned.tolist()} if planned is not None else {})}
    poses = {"item:item": [pose(u) if callable(pose) else pose for u in tp]}
    return IM.attach_rows({"items": ITEMS, "attach": [*more, row]}, tp, poses, log)[-1]


x = fixed(GOAL @ at(0.0005), GOAL)
LOCK = [{"item": "I04.1", "to": {"item": "I03.1", "locked": True}, "t0": 0.0, "t1": 40.0}, {"item": "I04.1", "to": {"urdf": "M02_base", "link": "chuck"}, "t0": 40.0, "t1": 60.0},
        {"item": "I04.1", "to": {"item": "I03.1"}, "t0": 60.0, "t1": None}]
check("attach: an item is locked on the one under it while its row says so (`to.locked`), not while a module holds it, it only lies on the item "
      "or it stands loose; the gripper's bodies are its pads, their carriers and the links of the arm",
      [IM.locked_on(IM.fixed_to(LOCK, "I04.1", t)) for t in (0.0, 39.9, 40.0, 60.0)] == [True, True, False, False] and not IM.locked_on(None)
      and not IM.locked_on({"urdf": "M02_base", "link": "chuck", "locked": True}) and IM.hand_bodies(None) == []
      and IM.hand_bodies({"pads": {"a": "/World/Grip/a_pad"}, "jaws": {"a": "/World/Grip/a_jaw"}, "links": {"l6": "/World/arm/l6"}})
      == ["/World/Grip/a_jaw", "/World/Grip/a_pad", "/World/arm/l6"])
HW = IM.hold_windows({"holds": [{"item": "I01.1", "link": "l6", "t0": 10.0, "t1": 20.0}, {"item": "I01.1", "link": "l6", "t0": 50.0, "t1": 55.0},
                                {"item": "I02.1", "link": "l6", "t0": None, "t1": 3.0}]})
check("depenetration: an item is in the gripper from a second before each of its holds to a second after it (then it leaves a body it was "
      "pushed into as slowly as GRASP says); at every other time, and an item without holds, it leaves it as fast as a module's body (REAL)",
      HW == {"I01.1": [(9.0, 21.0), (49.0, 56.0)]} and [IM.in_hand(HW, "I01.1", t) for t in (8.9, 9.0, 15.0, 21.0, 21.1, 30.0, 49.5, 56.5)]
      == [False, True, True, True, False, False, True, False] and not IM.in_hand(HW, "I02.1", 2.0) and not IM.in_hand(HW, "I09.1", 15.0)
      and IM.hold_windows({}) == {} and IM.GRASP["max_depenetration_m_s"] < IM.REAL["max_depenetration_m_s"], HW)
check("attach: an item that is where the plan has it when it is taken is attached", x["result"] == "attached" and x["ok"] and x["against"] == "plan" and x["off_mm"] == 0.5 and "note" not in x, x)
x = fixed(LYING, GOAL)
check("attach: an item that lies on its side 130 mm from where the plan has it is an event with the numbers", x["result"] == "not where the plan has it" and x["ok"] is None
      and x["event"] and x["off_mm"] > 130 and x["tilt_deg"] == 90.0 and "mm from where the plan has it; tilted 90.00 deg" in x["why"], x)
x, x2, x3 = fixed(START), fixed(LYING), fixed(lambda u: at(0.01 * u, 0.0, 0.2))
check("attach: a plan that does not say where the item is can only ask that it stands as at its start and rests; the row says that the place was not given",
      x["ok"] and x["result"] == "attached" and x["against"] == "start" and "does not say where" in x["note"] and x2["ok"] is None and x2["result"] == "not as it stood at its start"
      and "tilted 90.00 deg" in x2["why"] and x3["ok"] is None and x3["event"] and x3["why"] == "still moving", (x, x2, x3))
x = fixed(lambda u: at(0.01 * u, 0.0, 0.2), more=[{"item": "item", "to": {"item": "box"}, "t0": 0.0, "t1": 3.0}])
check("attach: an item that something else carried until then is not asked to rest", x["ok"], x)
x = fixed(GOAL, log=[{"item": "item", "to": FINGER, "t0": 3.0, "t1": 5.0, "result": "attached", "at": GOAL.tolist(), "pose": LYING.tolist()},
                     {"item": "item", "to": FINGER, "t0": 6.0, "result": "no such body"}])
x4 = IM.attach_rows({"items": ITEMS, "attach": []}, tp, {"item:item": [GOAL] * len(tp)}, [{"item": "item", "to": FINGER, "t0": 3.0, "at": GOAL.tolist(), "off_mm": 87.6,
                                                                                         "result": "missed", "why": "not taken: 87.6 mm from where the plan has the cup take it"}])[0]
check("attach: the pose the runner noted at the step it fixed the item is what is read; a body the run does not have is a failed row; a result of the "
      "runner's own at that step (an item it did not take) is an event with the runner's words",
      x["result"] == "no such body" and x["ok"] is False
      and IM.attach_rows({"items": ITEMS, "attach": []}, tp, {"item:item": [GOAL] * len(tp)}, [{"item": "item", "to": FINGER, "t0": 3.0, "t1": 5.0, "at": GOAL.tolist(),
                                                                                             "pose": LYING.tolist()}])[0]["result"] == "not where the plan has it"
      and x4["ok"] is None and x4["event"] and x4["result"] == "missed" and "not taken" in x4["why"], (x, x4))
PLAN2 = [{"item": "item", "to": FINGER, "t0": 3.0, "t1": 5.0}, {"item": "item", "to": FINGER, "t0": 7.0, "t1": 9.0}, {"item": "box", "to": FINGER, "t0": 8.0, "t1": None},
         {"item": "item", "to": FINGER, "t0": 30.0, "t1": None}]
x5 = IM.attach_rows({"items": ITEMS, "attach": PLAN2}, tp, {"item:item": [GOAL] * len(tp), "item:box": [GOAL] * len(tp)},
                    [{"item": "item", "to": FINGER, "t0": 3.004, "t1": 5.0, "result": "attached", "pose": START.tolist()}])
check("attach: an attach of the plan that the runner's notes do not have is a row of its own: a failure when the run went past its time (the item was never "
      "fixed), not judged when the run ended before it; the notes of the runner stand for the attaches of an item in the order of the plan",
      [(r["item"], r["t0"], r["result"], r["ok"]) for r in x5[1:]] == [("item", 7.0, "not fixed", False), ("box", 8.0, "not fixed", False), ("item", 30.0, "not reached", None)]
      and "event" not in x5[3] and x5[3]["why"].startswith("not judged") and "never" not in x5[0].get("why", "") and len(x5) == 4, x5)

def expected(pose, item="item", attach=(), goal=GOAL):
    entry = {"items": ITEMS, "attach": list(attach), "expect": [{"row": 7, "item": item, "t": 3.0, "pose": goal.tolist()}]}
    return IM.expect_rows(entry, tp, {f"item:{i['id']}": [pose(u) if callable(pose) else pose for u in tp] for i in ITEMS})[0]


x = expected(GOAL @ at(0.0005, 0.0, 0.0002))
check("expect: an item that rests within the noise of its place is ok", x["ok"] and x["row"] == 7 and x["error_mm"] == 0.54 and x["tilt_deg"] == 0.0 and x["at_rest"]
      and x["moved_mm"] == 0.0 and "held" not in x and "event" not in x, x)
x, x2 = expected(GOAL @ at(0.0, 0.0, 0.004)), expected(GOAL @ at(0.0, 0.0, 0.01))
check("expect: an item that stands 4 mm or 10 mm above its place is an event with the number", x["ok"] is None and x["event"] and x["error_mm"] == 4.0 and x2["ok"] is None
      and x2["why"] == "10.0 mm from its place", (x, x2))
x = expected(GOAL @ at(roll=5.0))
check("expect: an item that leans 5 degrees is an event", x["ok"] is None and x["event"] and x["tilt_deg"] == 5.0, x)
x = expected(lambda u: at(0.3 + 0.02 * (u - 3.5), 0.0, 0.2))
check("expect: an item that still moves when it is read is an event, though it is at its place at that moment", x["ok"] is None and x["event"] and x["error_mm"] == 0.0
      and x["at_rest"] is False and x["why"].startswith("still moving"), x)
x = expected(GOAL, item="nothing")
check("expect: a row for an item the run does not have is a failed row (no event)", x["ok"] is False and "event" not in x and x["why"] == "the run has no such item" and x["item"] == "nothing", x)
x = expected(lambda u: at(0.3 + 0.02 * (u - 3.5), 0.0, 0.2), attach=[{"item": "item", "to": FINGER, "t0": 2.0, "t1": 9.0}])
check("expect: a row read while the item is fixed to a body is marked held (its place is that body's) and is not asked to rest", x["held"] is True and x["ok"] and "at_rest" not in x, x)
x, x2, x3 = expected(GOAL @ at(yaw=30.0), "box"), expected(GOAL @ at(yaw=180.0), "box"), expected(GOAL @ at(yaw=30.0))
check("expect: a box that stands turned about its upright is an event, half a turn round it stands as planned; a cylinder has no such turn",
      x["ok"] is None and x["event"] and x["yaw_deg"] == 30.0 and x2["ok"] and x2["yaw_deg"] == 0.0 and x3["ok"] and "yaw_deg" not in x3, (x, x2, x3))

CONTACT = {"name": "system", "owners": {"U": "M01", "V": "M02"}, "urdfs": [{"name": "U"}, {"name": "V"}], "items": [{"id": "vial", "shape": "cylinder", "size_m": [0.02, 0.05]}],
           "moves": [{"urdf": "V", "joint": "press", "from": 0.0, "to": 0.01, "start_s": 4.0, "seconds": 2.0, "row": 3, "operation": "O02", "module": "M02"}],
           "attach": [{"item": "vial", "to": {"urdf": "U", "link": "jaw"}, "t0": 2.0, "t1": 8.0}, {"item": "cap", "to": {"item": "vial"}, "t0": 0.0, "t1": None}],
           "holds": [{"item": "vial", "link": "hand", "t0": 10.0, "t1": 12.0, "pose": GOAL.tolist()}]}


def pair(a, b, sep, t=5.0, first=1.5, last=8.0, force=3.0, rest=False, rest_sep=None):
    return {"a": a, "b": b, "first": first, "last": last, "min_sep": sep, "min_sep_t": t, "max_force_n": force, "rest": rest, "rest_min_sep": rest_sep, "steps": 10}


REC = {"rest": 1.0, "attach": [{"item": "vial", "to": {"urdf": "U", "link": "jaw"}, "t0": 2.0, "t1": 8.0, "result": "attached"}],
       "contacts": {"pairs": [pair("U/base", "V/press_head", -0.0004), pair("U/base", "V/press_head", -0.0025, t=6.0, force=40.0),
                              pair("U/jaw", "item:vial", -0.006), pair("item:cap", "item:vial", -0.004), pair("pad:left", "item:vial", -0.004, t=12.0, first=11.0, last=13.0),
                              pair("V/press_head", "item:vial", -0.003, t=6.0), pair("V/press_head", "arm:link6", -0.012, t=20.0, first=19.0, last=21.0, force=500.0),
                              pair("U/rail", "U/slide", -0.0028, rest=True, rest_sep=-0.0025), pair("U/rail", "U/cover", -0.0021, rest=True, rest_sep=-0.0005)],
                    "steps": 100, "filtered": 1, "arm": {"status": "on", "links": {"link1": {"max_mm": 0.3, "t": 5.0}, "link6": {"max_mm": 12.4, "t": 21.0}, "link5": {"max_mm": 4.0, "t": 20.5}}}}}
C = IM.collision_rows(CONTACT, REC)
rows = {(x["a"], x["b"]): x for x in C["rows"]}
press = rows[("U/base", "V/press_head")]
check("contact: a pair that goes deeper than the noise is an event with who, what, how deep, how hard, when and the plan row then; one within the noise is a touch",
      C["noise_mm"] == 1.0 and C["touches"] == 1 and press["ok"] is None and press["event"] and press["kind"] == "contact" and press["kinds"] == ["link", "link"]
      and (press["penetration_mm"], press["force_n"], press["first_s"], press["last_s"], press["deepest_s"]) == (2.5, 40.0, 0.5, 7.0, 5.0)
      and (press["row"], press["operation"], press["module"]) == (3, "O02", "M02") and "2.50 mm into each other; 40.0 N at most" in press["why"] and "(row 3, O02)" in press["why"], press)
check("contact: an item and what carries it (the body it is fixed to, the pads of the gripper that holds it) and two stacked items make no row",
      not any(k in rows for k in (("U/jaw", "item:vial"), ("item:cap", "item:vial"), ("pad:left", "item:vial"))), list(rows))
carry, arm = rows[("V/press_head", "item:vial")], rows[("V/press_head", "arm:link6")]
check("contact: an item that meets something while it is carried says so and by what (the bodies of what carries it make no row); the arm meeting a module "
      "is a contact like any other, no kind of its own",
      carry["carried"] == {"item": "vial", "by": "U/jaw"} and "while vial was carried by U/jaw" in carry["why"] and carry["module"] == "M02" and carry["row"] == 3
      and arm["kinds"] == ["link", "arm"] and arm["penetration_mm"] == 12.0 and arm["module"] == "M02" and "row" not in arm, (carry, arm))
built, pushed = rows[("U/rail", "U/slide")], rows[("U/rail", "U/cover")]
check("contact: pieces built into each other before the plan began are an event that says so (as_built, the depth at rest); a pair within the noise at rest "
      "that is pushed deeper during the plan is an event too",
      built["as_built"] is True and built["rest_penetration_mm"] == 2.5 and "built into each other" in built["why"]
      and pushed["as_built"] is False and pushed["rest_penetration_mm"] == 0.5 and pushed["penetration_mm"] == 2.1, (built, pushed))
track = next(x for x in C["rows"] if x["kind"] == "arm_track")
check("contact: the arm off the frames of its plan is one event, the worst link first, every link above the noise listed, from when it began",
      track["ok"] is None and track["event"] and track["a"] == "arm:link6" and track["max_mm"] == 12.4 and set(track["links"]) == {"link6", "link5"} and track["first_s"] == 19.5
      and "link6 by 12.4 mm" in track["why"], track)
check("contact: a recording that has only the time of each link's largest stand-off does not say when the arm left its frames",
      "does not say when that began" in track["why"] and "since_s" not in track and "end_mm" not in track, track)


def tracked(links):
    return next(x for x in IM.collision_rows(CONTACT, {**REC, "contacts": {**REC["contacts"], "arm": {"status": "on", "links": links}}})["rows"] if x["kind"] == "arm_track")


track = tracked({"link1": {"max_mm": 0.3, "t": 5.0, "since": None, "end_mm": 0.1}, "link5": {"max_mm": 4.0, "t": 20.5, "first": 19.2, "since": 19.2, "end_mm": 3.5},
                 "link6": {"max_mm": 12.4, "t": 21.0, "first": 6.0, "since": 19.0, "end_mm": 11.0}})
check("contact: an arm that still stands off its frames at the last sample says since when its links do so together (not when it was furthest off) and "
      "how far off it ends; each link has its own times",
      (track["first_s"], track["since_s"], track["end_mm"], track["last_s"]) == (18.2, 18.2, 11.0, 20.0) and track["links"]["link6"] == {"max_mm": 12.4, "t_s": 20.0, "first_s": 5.0, "since_s": 18.0, "end_mm": 11.0}
      and "2 of them stand off them together from 18.2 s to the end of the run, at most 11.0 mm at the last sample" in track["why"] and track["ok"] is None and track["event"], track)
track = tracked({"pad": {"max_mm": 1.2, "t": 9.0, "first": 0.1, "since": 0.1, "end_mm": 1.1}, "link6": {"max_mm": 300.0, "t": 30.0, "first": 6.0, "since": 21.0, "end_mm": 299.0}})
check("contact: a link that is a little off all the time does not move the time the arm left its frames", (track["first_s"], track["end_mm"]) == (20.0, 299.0), track)
track = tracked({"link6": {"max_mm": 12.4, "t": 21.0, "first": 6.0, "since": None, "end_mm": 0.2}})
check("contact: an arm that follows its frames again at the end says when it first stood off them",
      track["first_s"] == 5.0 and "since_s" not in track and "the first stood off them at 5.0 s and all follow them again" in track["why"], track)
bad = IM.collision_rows(CONTACT, {**REC, "contacts": {**REC["contacts"], "error": "step 50: timeout", "carrier_leaks": 3}})["rows"]
check("contact: a contact report not read to its end, and a carrier filter that was not taken, are failures of the run (no events)",
      [(x["kind"], x["ok"]) for x in bad if x["ok"] is False] == [("contact_report", False), ("carrier_filter", False)] and not any("event" in x for x in bad if x["ok"] is False), bad)
T = IM.tally({"collisions": C})
check("contact: the tally counts the events of the contact rows", T["verdicts"]["contact"] == {"passed": 0, "failed": 0, "events": 6} and T["events"] == 6 and T["failed_rows"] == 0, T)

NOTES = {}
for t_, sep_ in ((1.2, -0.0002), (2.5, -0.0004), (4.0, -0.006), (8.5, -0.006), (9.5, -0.0025), (9.6, -0.0012)):
    IM.note_contact(NOTES, "U/jaw", "item:vial", t_, sep_, 5.0 if t_ < 9.0 else 30.0, t_ < 1.5, cuts=[3.0, 9.0])
for t_ in (4.0, 5.0):
    IM.note_contact(NOTES, "U/base", "item:vial", t_, -0.005, 2.0, False, cuts=[3.0, 9.0])
for t_ in (1.2, 9.5):
    IM.note_contact(NOTES, "U/cover", "item:vial", t_, -0.0003, 1.0, t_ < 1.5, cuts=[3.0, 9.0])
jaw, cover, base = IM.recorded_pairs(NOTES)
check("contact record: a pair keeps its totals as before and, beside them, the same numbers per stretch between two changes of what carries what; a pair "
      "noted in another way has the one span of its totals",
      {k: jaw[k] for k in IM.SPAN} == {"first": 1.2, "last": 9.6, "steps": 6, "min_sep": -0.006, "min_sep_t": 4.0, "max_force_n": 30.0, "rest": True, "rest_min_sep": -0.0002}
      and [(s["first"], s["last"], s["steps"], s["min_sep"], s["min_sep_t"], s["rest"]) for s in jaw["spans"]]
      == [(1.2, 2.5, 2, -0.0004, 2.5, True), (4.0, 8.5, 2, -0.006, 4.0, False), (9.5, 9.6, 2, -0.0025, 9.5, False)]
      and [p["a"] for p in (jaw, cover, base)] == ["U/jaw", "U/cover", "U/base"] and len(base["spans"]) == 1 and len(cover["spans"]) == 2
      and IM.recorded_pairs({("a", "b"): pair("a", "b", -0.003)})[0]["spans"] == [{k: pair("a", "b", -0.003)[k] for k in IM.SPAN}], jaw)
out = IM.uncarried(jaw, [(3.0, 9.0)])
C2 = IM.collision_rows(CONTACT, {**REC, "contacts": {**REC["contacts"], "pairs": [jaw, base, cover]}})
r2 = {(x["a"], x["b"]): x for x in C2["rows"] if x["kind"] == "contact"}
check("contact: what an item and a body of the module that carries it do before it is taken and after it is let go is a contact like any other (how deep, "
      "how hard and when, from the spans outside the carry); what they do while it is carried makes no row; within the noise it is a touch",
      {k: out[k] for k in IM.SPAN} == {"first": 1.2, "last": 9.6, "steps": 4, "min_sep": -0.0025, "min_sep_t": 9.5, "max_force_n": 30.0, "rest": True, "rest_min_sep": -0.0002}
      and IM.uncarried(base, [(3.0, 9.0)]) is None and list(r2) == [("U/jaw", "item:vial")] and C2["touches"] == 1 and "carried_untold" not in C2
      and (r2[("U/jaw", "item:vial")]["penetration_mm"], r2[("U/jaw", "item:vial")]["deepest_s"], r2[("U/jaw", "item:vial")]["first_s"], r2[("U/jaw", "item:vial")]["force_n"])
      == (2.5, 8.5, 0.2, 30.0) and r2[("U/jaw", "item:vial")]["carried"] is None and r2[("U/jaw", "item:vial")]["module"] == "M01", (out, C2))
old = [pair("U/jaw", "item:vial", -0.006, t=5.0, first=3.5, last=8.0), pair("U/base", "item:vial", -0.006, t=9.5, first=3.5, last=9.6),
       pair("U/cover", "item:vial", -0.006, t=5.0, first=1.5, last=8.0), pair("pad:left", "item:vial", -0.004, t=20.0, first=19.0, last=21.0)]
C3 = IM.collision_rows(CONTACT, {**REC, "contacts": {**REC["contacts"], "pairs": old}})
check("contact: a recording that has one total per pair (no spans) is read as far as it tells: the carrying when the whole of it lies in the carry, a contact "
      "like any other when its deepest moment lies outside it, and counted as not told when the deepest moment was the carrying and the two also met outside; "
      "the pads of the gripper meet an item only to carry it, at any time",
      [(x["a"], x["b"], x["penetration_mm"]) for x in C3["rows"] if x["kind"] == "contact"] == [("U/base", "item:vial", 6.0)] and C3["carried_untold"] == 1
      and C.get("carried_untold") == 1, (C3["rows"], C3.get("carried_untold")))
drawn = [IM.collision_rows(CONTACT, {**REC, "contacts": {**REC["contacts"], "arm": {"status": s_, "links": {}}}})["rows"] for s_ in
         ("not used: no joint joint7 in the USD", "on, base anchored to the world by this runner", "off")]
check("contact: an arm that was drawn and not simulated (its USD did not fit) is a failure of the run, with the runner's reason: none of its contacts is "
      "in the report; an arm in the physics, or one switched off by the person, is not",
      [(x["kind"], x["ok"]) for x in drawn[0] if x["ok"] is False] == [("contact_report", False)] and "drawn and not simulated (not used: no joint joint7" in
      next(x["why"] for x in drawn[0] if x["ok"] is False) and not any(x["ok"] is False for d_ in drawn[1:] for x in d_), drawn[0][-1])


def no_loose(*_a, **_k):
    raise ValueError("no such file")


keep, IM.loose_rows = IM.loose_rows, no_loose
try:
    J = IM.judge({"name": "system", "arm": {"robot": "none"}}, {**REC, "t": [0.0, 1.0, 2.0], "poses": {}})
finally:
    IM.loose_rows = keep
T = IM.tally(J)
check("judge: a part of the run the judging itself could not do (the holds of the arm, the loose parts) is listed as an error of the run and counts "
      "among its failed rows: it is not passed over",
      [x["part"] for x in J["errors"]] == ["the holds of the arm", "the loose parts of the modules"] and all(x["why"].startswith("they could not be judged: ") for x in J["errors"])
      and "loose" not in J and J["transfer"]["error"] and T["failed_rows"] == 2
      and IM.tally({"transfer": {"error": "x"}})["failed_rows"] == 1 and "errors" not in IM.judge({"name": "system"}, {**REC, "t": [0.0, 1.0, 2.0], "poses": {}}), (J.get("errors"), T))

t12 = np.round(np.arange(0.0, 3.0, 1 / FPS), 4)
still = [at(0.1, 0.0, 0.1).tolist()] * len(t12)
flown = [at(0.1 + (0.5 if u > 2.0 else 0.0), 0.0, 0.1).tolist() for u in t12]
nan = [at(0.1, 0.0, 0.1).tolist() for _ in t12]
nan[40][0][3] = float("nan")
B = IM.blowup_rows({"t": t12.tolist(), "rest": 1.0, "poses": {"U/base": still, "U/lid": flown, "V/arm": nan, "item:vial": flown}})
check("blowup: a body 0.5 m on from one sample to the next (15 m/s) and one that is no longer a number are failed rows; a steady body and an item (a `set` moves "
      "one over) are not", [(x["body"], x["ok"], x.get("speed_m_s") is not None) for x in B] == [("U/lid", False, True), ("V/arm", False, False)]
      and all("event" not in x for x in B) and abs(B[0]["speed_m_s"] - 15.0) < 0.1 and "flew off" in B[0]["why"] and "no longer a number" in B[1]["why"], B)
check("blowup: the tally counts them as failed rows", IM.tally({"blowup": B})["failed_rows"] == 2)
twice = [at(0.1 + (0.4 if u > 1.5 else 0.0) + (0.9 if u > 2.5 else 0.0), 0.0, 0.1).tolist() for u in t12]
r = IM.blowup_rows({"t": t12.tolist(), "rest": 1.0, "poses": {"U/lid": twice}})[0]
check("blowup: the row is read at the first sample that shows the flight, not at the fastest one", abs(r["t_s"] - 0.533) < 0.002 and abs(r["speed_m_s"] - 12.0) < 0.1, r)
B = IM.blowup_rows({"t": t12.tolist(), "rest": 1.0, "poses": {"item:vial": flown, "item:cap": flown, "item:lid": flown, "item:tip": still}},
                   {"sets": [{"item": "vial", "t": 1.0}], "attach": [{"item": "lid", "to": {"urdf": "U", "link": "jaw"}, "t0": 1.02, "t1": None}]})
check("blowup: with the plan an item that flies off is a failed row like any body; one the plan sets over or fixes to its carrier in that sample is not",
      [(x["body"], x["ok"]) for x in B] == [("item:cap", False)] and abs(B[0]["t_s"] - 1.033) < 0.002 and "flew off" in B[0]["why"], B)

row13, near13, far13 = {"t0": 2.0, "at": at(0.3, 0.0, 0.1).tolist()}, at(0.305, 0.0, 0.1), at(0.3, 0.085, 0.1)
check("attach: a body of a module takes an item as the cup does, within attach_m of where the plan has it; further off it is not taken, with how far and from "
      "what; a row without the plan's place is not judged",
      IM.attach_gap({"urdf": "U", "link": "jaw"}, row13, near13, None) is None and IM.attach_gap({"urdf": "U", "link": "jaw"}, row13, far13, None) == (85.0, "where the plan has U/jaw take it")
      and IM.attach_gap({"arm": "link6"}, row13, far13, None) == (85.0, "where the plan has the cup take it") and IM.attach_gap({"urdf": "U", "link": "jaw"}, {"t0": 2.0}, far13, None) is None)

check("report: an entry that ran to its end with a failed row is a failed entry; one without is not; one that did not end is",
      IM.failed_entries({"a": {"status": "complete", "failed_rows": 2}, "b": {"status": "complete", "failed_rows": 0, "events": 5}, "c": {"status": "incomplete", "failed_rows": 0}}) == ["a", "c"])
T = IM.tally({"transfer": {"holds": [held(), held(gripped=False)]}, "carries": {"attach": [fixed(GOAL, GOAL)], "expect": [expected(GOAL), expected(LYING), expected(GOAL, item="nothing")]}})
check("report: the rows of an entry are counted per kind: passed, failed, events", T == {"verdicts": {"attach": {"passed": 1, "failed": 0}, "expect": {"passed": 1, "failed": 1, "events": 1},
                                                                                                        "hold": {"passed": 1, "failed": 0, "events": 1}}, "failed_rows": 1, "events": 2}, T)
ev = held(gripped=False)
check("report: an event row carries the facts, `ok` None, `event` True and `why` in words; a passed row has no `event`",
      ev["ok"] is None and ev["event"] is True and isinstance(ev["why"], str) and {"slip_mm", "turn_deg", "set_down_error_mm", "item_moved_mm", "link_moved_mm"} <= set(ev)
      and held()["ok"] is True and "event" not in held() and "why" not in held(), ev)


def rejudge(tag, path, with_name=True, lost=(), planned=()):
    e, rec = run({"j": {**SPIN, "range": not lost}, "f": {**SPIN, "mimic": {"joint": "j", "multiplier": -1.0}}}, {"j": path, "f": lambda tp: -path(tp)},
                 moves=[move("j", 0.0, TWO)], lost=lost)
    home = TMP / tag
    home.mkdir()
    job = {"name": "t", "drive_hold_gains": {}}
    (home / "plan.json").write_text(json.dumps({**job, "entries": [{**e, "moves": [*e["moves"], *planned]}]}), encoding="utf-8")
    if planned:
        (home / "job.json").write_text(json.dumps({**job, "entries": [{**e, "windows": [[0.0, 3.0]]}]}), encoding="utf-8")
    (home / "system_timeline.json").write_text(json.dumps({**rec, **({"entry": "system"} if with_name else {})}), encoding="utf-8")
    p = subprocess.run([sys.executable, "-I", "-X", "utf8", str(RUNNER), "--rejudge", str(home / "system_timeline.json"), str(home / "plan.json")],
                       capture_output=True, text=True, encoding="utf-8")
    return p.returncode, json.loads(p.stdout) if p.stdout.strip().startswith("{") else p.stderr[-600:]


rc, out = rejudge("good", lambda tp: ease(tp, 0.5, 2.0, 0.0, TWO))
rc2, out2 = rejudge("short", lambda tp: ease(tp, 0.5, 2.0, 0.0, TWO / 2), with_name=False)
rc3, out3 = rejudge("lost", lambda tp: ease(tp, 0.5, 2.0, 0.0, TWO), lost=["U/j"])
check("rejudge: a stored recording is judged again by the runner itself, without Isaac Sim; the exit code is 0 when nothing failed, also with events "
      "(a move one turn short, which the review judges), and 1 when a row failed (a joint the stage does not have)",
      rc == 0 and out["entry"] == "system" and (out["failed_rows"], out["events"]) == (0, 0) and out["verdicts"] == {"move": {"passed": 1, "failed": 0}, "mimic": {"passed": 1, "failed": 0}}
      and "notes" not in out and rc2 == 0 and (out2["failed_rows"], out2["events"]) == (0, 1) and out2["drives"]["moves"][0]["reached"] is False
      and out2["drives"]["moves"][0]["event"] and out2["verdicts"]["move"] == {"passed": 0, "failed": 0, "events": 1}
      and out2["drives"]["mimic"][0]["ok"] and out2["drives"]["mimic"][0]["leader_moved"] == 6.28319
      and out2["drives"]["mimic"][0]["expected"] == -6.28319
      and rc3 == 1 and out3["failed_rows"] >= 1 and out3["drives"]["moves"][0]["ok"] is False and out3["drives"]["moves"][0]["why"].startswith("not run"), (rc, out, rc2, out2, rc3, out3))

rc4, out4 = rejudge("part", lambda tp: ease(tp, 0.5, 2.0, 0.0, TWO), planned=[move("j", TWO, 2 * TWO, start=100.0)])
check("rejudge: of a run of a part of the job, only what ran is judged: the job as it ran lies beside the recording, and its windows are named",
      rc4 == 0 and out4["windows"] == [[0.0, 3.0]] and (out4["failed_rows"], out4["events"]) == (0, 0) and len(out4["drives"]["moves"]) == 1, (rc4, out4))

KIN = {r: json.loads((RUNNER.parents[2] / "robots" / r / "robot.json").read_text(encoding="utf-8"))["kinematics"] for r in ("ufactory_xarm6_lab", "ufactory_xarm6")}
check("the link the boxes of a tool hang on comes from the robot's record: the parent of the tool link the maker's USD lacks; a tool the USD has whole, "
      "or a record without a tool, has none",
      IM.tool_parent(KIN["ufactory_xarm6_lab"]) == "xarm_gripper_base_link" and IM.tool_parent(KIN["ufactory_xarm6"]) is None and IM.tool_parent({}) is None
      and IM.tool_parent({"usd": {"links": {"jaw": "jaw", "claw": None}}, "tool": {"joints": [{"parent": "flange", "child": "jaw"}, {"parent": "wrist", "child": "claw"}]}}) == "wrist",
      {r: IM.tool_parent(k) for r, k in KIN.items()})

P0, NEAR, FAR = np.array([0.1, 0.2, 0.3]), np.array([0.1, 0.2, 0.33]), np.array([0.1, 0.2, 0.36])
f1 = IM.filter_now([], ["/base"], ["/a/tray", "/a/pin"], True, {}, P0, 0.05)
f2 = IM.filter_now(f1[0], ["/base"], [], True, f1[1], P0, 0.05)
f3 = IM.filter_now(f2[0], ["/base"], [], True, f2[1], NEAR, 0.05)
f4 = IM.filter_now(f3[0], ["/base"], [], True, f3[1], FAR, 0.05)
f5 = IM.filter_now(f4[0], ["/base"], ["/b/cup"], True, f4[1], FAR, 0.05)
f6 = IM.filter_now(f5[0], ["/base"], ["/a/tray", "/a/pin"], True, f5[1], FAR, 0.05)
check("an item is kept from the module that carries it; once another carrier has it, the module it left collides with it again when the item is farther than "
      "its own size from where it was taken over, and not before; what holds for the whole run stays",
      f1 == (["/a/tray", "/a/pin"], {}) and f2[0] == ["/a/tray", "/a/pin"] and {k: v.tolist() for k, v in f2[1].items()} == {"/a/tray": P0.tolist(), "/a/pin": P0.tolist()}
      and f3[0] == ["/a/tray", "/a/pin"] and f4 == ([], {}) and f5 == (["/b/cup"], {})
      and f6[0] == ["/b/cup", "/a/tray", "/a/pin"] and list(f6[1]) == ["/b/cup"]
      and IM.filter_now(["/base", "/a/tray"], ["/base"], [], True, {"/a/tray": P0}, FAR, 0.05) == (["/base"], {})
      and IM.filter_now(["/base", "/a/tray"], ["/base"], [], True, {"/a/tray": P0}, FAR, None)[0] == ["/base", "/a/tray"]
      and IM.filter_now(["/base", "/a/tray", "/b/cup"], ["/base"], [], False, {"/a/tray": P0}, None, 0.05) == (["/base"], {}), (f1, f2, f3, f4, f5, f6))

v0, v3, vbad = IM.video_plan(10, 15, None), IM.video_plan(10, 15, {"every": 3, "subframes": 2}), IM.video_plan(10, 15, {"every": 0, "subframes": True})
check("video: without a word of the job every recorded frame is shown at the rate of the record, with 4 subframes; `video` of the job shows every "
      "third one at a third of the rate, so a second of the video stays a second of the run; a value that is no whole number from 1 on is not taken",
      v0 == (list(range(10)), 15.0, 4, {"every": 1, "subframes": 4}) and v3 == ([0, 3, 6, 9], 5.0, 2, {"every": 3, "subframes": 2})
      and vbad == v0 and IM.video_plan(0, 15, {"every": 3})[0] == [] and len(v3[0]) / v3[1] == 0.8 and IM.video_plan(7, 15, {"every": 2})[1] == 7.5, (v0, v3, vbad))

class _Point:
    def __init__(self, sep, imp):
        self.separation, self.impulse = sep, imp


class _Head:
    def __init__(self, a0, a1, n, off):
        self.actor0, self.actor1, self.num_contact_data, self.contact_data_offset = a0, a1, n, off


def _report(rng, actors, n):
    heads, data = [], []
    for _ in range(n):
        a0, a1 = rng.sample(actors, 2)
        k = rng.choice((0, 1, 3, 4))
        heads.append(_Head(a0, a1, k, len(data)))
        data += [_Point(rng.uniform(-0.003, 0.001), (rng.uniform(-1e-3, 1e-3), rng.uniform(-1e-3, 1e-3), rng.uniform(0, 3e-3))) for _ in range(k)]
    return heads, data


def _read_as_before(cont, heads, data, t, hz, name_of, where_, filt, hand, passed, cuts):
    cont["steps"] += 1
    for h in heads:
        if not h.num_contact_data:
            continue
        pts = [data[i] for i in range(h.contact_data_offset, h.contact_data_offset + h.num_contact_data)]
        a, b = sorted((name_of(h.actor0), name_of(h.actor1)))
        sep = min(float(d.separation) for d in pts)
        for x_, y_ in ((a, b), (b, a)):
            if x_.startswith("item:") and any((where_.get(y_) or "").startswith(c_)
                                              for c_ in [*(filt.get(x_[5:]) or []), *(hand if x_[5:] in passed else [])]):
                cont["carrier_leaks"] = cont.get("carrier_leaks", 0) + 1
        force = sum(math.sqrt(sum(float(v) * float(v) for v in d.impulse)) for d in pts) * hz
        IM.note_contact(cont["pairs"], a, b, t, sep, force, cont["steps"] <= IM.REAL["rest_steps"], cuts)


def _contacts_both_ways(seed):
    rng = random.Random(seed)
    names = {i: f"item:I{i:02d}.1" if i % 3 == 0 else f"M{i % 4:02d}_base/part_{i}" for i in range(60)}
    where_ = {}

    def name_of(x):
        where_.setdefault(names[x], "/World/" + names[x].replace(":", "_").replace(".", "_"))
        return names[x]

    filt = {"I03.1": ["/World/M03_base/part_"], "I06.1": ["/World/M02_base"]}
    hand, passed, cuts = ["/World/M01_base/part_1", "/World/M01_base/part_5"], {"I09.1"}, [1.0, 2.5]
    frames = [_report(rng, list(names), 140) for _ in range(30)]
    old, new = {"steps": 0, "pairs": {}}, {"steps": 0, "pairs": {}}
    pn = IM.PairNames(name_of, where_, filt, hand, passed)
    for k, (heads, data) in enumerate(frames):
        if k == 12:
            filt["I12.1"] = ["/World/M00_base"]
            passed.add("I15.1")
            pn.forget()
        t = 0.1 * k
        _read_as_before(old, heads, data, t, 960, name_of, where_, filt, hand, passed, cuts)
        new["steps"] += 1
        leaks = IM.contact_step(new["pairs"], heads, data, t, 960, new["steps"] <= IM.REAL["rest_steps"], cuts, pn)
        if leaks:
            new["carrier_leaks"] = new.get("carrier_leaks", 0) + leaks
    return old, new


_same = [_contacts_both_ways(s) for s in (1, 2, 3)]
check("contacts: the faster reading of the contact report gives the record of the pairs and the leaks it gave before, value for value, "
      "also when a filter changes in the middle of the run",
      all(o == n for o, n in _same) and all(o.get("carrier_leaks") for o, _ in _same) and all(len(o["pairs"]) > 50 for o, _ in _same),
      [(len(o["pairs"]), o.get("carrier_leaks"), n.get("carrier_leaks")) for o, n in _same])
check("contacts: the report is read every step unless the job asks for less (`contacts`: {every}); then the first steps, how the pieces "
      "stood, and every k-th after; a value that is no whole number from 1 on is not taken",
      IM.contacts_every(None) == 1 and IM.contacts_every({"every": 4}) == 4 and IM.contacts_every({"every": 0}) == 1
      and IM.contacts_every({"every": True}) == 1 and IM.contacts_every({"every": 2.0}) == 1
      and all(IM.read_now(s, 1, 3) for s in range(1, 50))
      and [s for s in range(1, 20) if IM.read_now(s, 4, 3)] == [1, 2, 3, 5, 9, 13, 17])

def _turned(rad):
    c, s = math.cos(rad), math.sin(rad)
    return [[1, 0, 0, 0], [0, c, -s, 0], [0, s, c, 0], [0, 0, 0, 1]]


_tp = [round(0.1 * k, 2) for k in range(41)]
_open = [0.0 if t < 1.0 else min(0.45, 0.45 * (t - 1.0)) if t < 2.5 else max(0.0, 0.45 - 0.9 * (t - 2.5)) for t in _tp]
_entry = {"urdfs": [{"name": "M12_base", "drive_hold_targets": [{"name": "lever", "type": "revolute", "home": 0.0}]}],
          "joint_expect": [{"urdf": "M12_base", "joint": "lever", "to": 0.48, "t0": 1.0, "t1": 3.0, "module": "M12", "row": 7, "operation": "O29"}]}
_J = {"M12_base/lever": {"type": "revolute", "axis": [1, 0, 0]}}
_rows = IM.pressed_rows(_entry, {"rel": {"M12_base/lever": [_turned(a) for a in _open]}}, np.asarray(_tp), _J)
_stuck = IM.pressed_rows(_entry, {"rel": {"M12_base/lever": [_turned(a if t < 2.5 else 0.45) for a, t in zip(_open, _tp)]}}, np.asarray(_tp), _J)
_shut = IM.pressed_rows(_entry, {"rel": {"M12_base/lever": [_turned(0.0) for _ in _tp]}}, np.asarray(_tp), _J)
_none = IM.pressed_rows(_entry, {"rel": {}}, np.asarray(_tp), _J)
_sd = IM.spring_drive({"stiffness": 0.3, "damping": 0.01}, "angular")
check("pressed: a joint another module presses passes when the press takes it within a tenth of the way to where the plan has it in its row and "
      "it stands at its home again at the end; not taken there, or not back, is an event; nothing recorded is not judged",
      _rows[0]["ok"] is True and abs(_rows[0]["reached"] - 0.45) < 1e-6 and _rows[0]["row"] == 7
      and _stuck[0]["ok"] is None and _stuck[0].get("event") and "not at its home" in _stuck[0]["why"]
      and _shut[0]["ok"] is None and "took it to 0 rad at most" in _shut[0]["why"]
      and _none[0]["ok"] is None and not _none[0].get("event") and _none[0]["why"].startswith("not judged"), (_rows, _stuck, _shut, _none))
check("pressed: the spring of a passive joint is its drive in USD units (per degree for a turning joint), with the cap of the passive drive; "
      "no spring, no drive of its own",
      abs(_sd["angular_stiffness"] - 0.3 * math.pi / 180) < 1e-12 and abs(_sd["angular_damping"] - 0.01 * math.pi / 180) < 1e-12
      and _sd["angular_max_force"] == IM.PASSIVE["angular_max_force"] and IM.spring_drive(None, "angular") is None
      and IM.spring_drive({"stiffness": 200.0}, "linear")["linear_stiffness"] == 200.0)
check("pressed: the rows of a press count among the verdicts of an entry",
      IM.tally({"pressed": {"rows": _rows + _stuck}})["verdicts"].get("pressed") == {"passed": 1, "failed": 0, "events": 1})

_box = {"name": "B1", "vertices": [[0, 0, 2.2], [1, 0, 2.2], [1, 0.07, 2.2], [0, 0.07, 2.2], [0, 0, 2.27], [1, 0, 2.27], [1, 0.07, 2.27], [0, 0.07, 2.27]],
        "faces": [[2, 1, 0], [3, 2, 0], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]]}
_pt = IM.plantest({"name": "system", "solids": [_box, {**_box, "name": "T9", "faces": _box["faces"][:-1]}]})
check("solids of the room: the job carries each fixed thing of the room (a table, a beam) as a closed mesh of triangles, made a static collider "
      "of its own; one that is not closed is refused before the run; a contact with it is of the kind `space`, like the floor's",
      _pt["solids"] == 2 and _pt["problems"] == ["solid T9: not a closed mesh of triangles"]
      and IM.body_kind("space:B1") == "space" and IM.body_kind("floor") == "floor" and IM.solid_path(_box) == "/World/Space_B1",
      _pt)

TWO = {"name": "system", "items": ITEMS[:1], "arms": [{"name": "M04_a", "module": "M04"}, {"name": "M07_b", "module": "M07"}],
       "holds": [{"item": "item", "arm": "M07_b", "link": "hand", "t0": 2.0, "t1": 7.2, "pose": GOAL.tolist()}]}
_item = [START if u < 2.0 else L @ IN_HAND for u, L in zip(tp, LINK, strict=True)]
_h2 = IM.transfer_report(TWO, tp, {"arm:M04/hand": [at(9.0)] * len(tp), "arm:M07/hand": LINK, "item:item": _item})["holds"][0]
_c2 = IM.collision_rows({**TWO, "owners": {}}, {"rest": 1.0, "contacts": {"pairs": [], "steps": 1, "arms": {
    "M04": {"status": "on", "links": {"link6": {"max_mm": 0.2, "t": 5.0}}},
    "M07": {"status": "not used: no joint joint_1 in the USD", "links": {"link6": {"max_mm": 9.0, "t": 6.0}}}}}})
check("arms: in a job with several arms each hold is read on the link of its own arm (labels `arm:<module>/<link>`), and the run of each arm is "
      "judged alone: the one off its frames and drawn without physics is named with its module, the other makes no row",
      _h2["result"] == "carried" and _h2["arm"] == "M07_b" and [(r["kind"], r["a"]) for r in _c2["rows"]] == [("arm_track", "arm:M07/link6"), ("contact_report", None)]
      and _c2["rows"][0]["why"].startswith("the arm of M07 stood off the frames") and "the arm of M07 was drawn and not simulated" in _c2["rows"][1]["why"]
      and _c2["arm_physics"] == {"M04": "on", "M07": "not used: no joint joint_1 in the USD"}, (_h2, _c2))

lims_ = {"orbit (u)": {"parent": "base", "child": "cup__orbit", "mimic": None}, "orbit (v)": {"parent": "cup__orbit", "child": "cup", "mimic": None},
         "jaw": {"parent": "base", "child": "front", "mimic": None}, "jaw_b": {"parent": "base", "child": "back", "mimic": {"joint": "jaw"}},
         "lid": {"parent": "cup", "child": "lid", "mimic": None}}
check("links that do not push on each other: a follower and its leader, and what an orbit carries and what stands round it; an item lighter than 10 g "
      "is simulated with 10 g, since two pads creep into a lighter one",
      IM.apart_links(lims_) == [("back", "front"), ("base", "cup")] and IM.GRASP["min_mass_kg"] == 0.01, IM.apart_links(lims_))

_gp, _hs = IM.GRASP, [{"item": "I12.1", "t0": 20.0, "t1": 30.0}, {"item": "I01.1", "t0": 2.0, "t1": 10.0}]
_plan = IM.pad_plan(_gp, _hs, {"I01.1": 0.02, "I12.1": 0.15})
_rows = [{"item": "I07.1", "to": {"item": "I05.1"}, "t0": 0.0, "t1": 5.0}, {"item": "I02.1", "to": {"item": "I01.1", "locked": True}, "t0": 0.0, "t1": 5.0},
         {"item": "I04.1", "to": {"urdf": "M02", "link": "nest"}, "t0": 0.0, "t1": 5.0}, {"item": "I07.1", "to": {"item": "I05.1"}, "t0": 9.0, "t1": None}]
_late = IM.until_gripped(_rows, [{"item": i, "t0": 5.0, "t1": 8.0} for i in ("I07.1", "I02.1", "I04.1")])
check("a grip: each pad presses with ten times the weight of the item, 5 N at least, set between two holds; what lies loose on another item stays "
      "with it until the fingers have closed, what is locked on it or stands in a module is free at once as before",
      [round(k * _gp["stall_m"], 2) for _, k in _plan] == [5.0, 14.71] and _plan[0][0] < 0 and _plan[1][0] == 15.0
      and IM.pad_stiffness(_gp, 5.0) == _gp["stiffness_n_m"] and IM.pad_stiffness(_gp, None) == 6250.0
      and [x["t1"] for x in _late] == [5.0 + IM.CLOSE_S, 5.0, 5.0, None], (_plan, _late))

_ride = [{"item": "I01.1", "to": {"item": "I07.1"}, "t0": 1.0, "t1": None}, {"item": "I02.1", "to": {"item": "I01.1", "locked": True}, "t0": 0.0, "t1": None}]
_boat = {"I07.1": 0.09, "I01.1": 0.02, "I02.1": 0.003}
_end = [round(IM.pad_plan({**_gp, "stiffness_n_m": 1e9, "pad_size_m": [0.004, 0.022, 0.038]}, [{"item": "I07.1", "t0": 2.0, "t1": 3.0}], _boat, _ride, b)[0][1]
              * _gp["stall_m"], 2) for b in (None, lambda h: 0.0, lambda h: 0.038)]
check("a grip: the weight counts what rides on the item, and an item held by its end is held with more, by how far its middle is from the fingers; "
      "a grip over the middle keeps its force",
      _end == [11.09, 11.09, 33.26] and IM.riders(_ride, "I07.1", 0.5) == ["I07.1"] and IM.riders(_ride, "I07.1", 2.0) == ["I07.1", "I01.1", "I02.1"], _end)

_at = lambda x, yaw=0.0: np.array([[np.cos(yaw), -np.sin(yaw), 0, x], [np.sin(yaw), np.cos(yaw), 0, 0], [0, 0, 1, 1.2], [0, 0, 0, 1.0]])
_dt, _ref, _was, _kept = 1 / 15, None, None, []
for _k in range(90):  # 0.15 mm/s for 6 s
    _now = _at((_ref[0, 3] if _ref is not None and _kept and _kept[-1][1] else (_was[0, 3] if _was is not None else 0.0)) - 0.15e-3 * _dt)
    _ref, _back = IM.stays(_ref, _was, _now, _dt, True)
    _kept.append((_now[0, 3], _back))
    _was = _now
check("an item that touches only what stands still keeps its place while the solver lets it creep; one that slides, tips or is touched by something "
      "that moves goes where the physics takes it",
      abs(_kept[-1][0]) < 5e-5 and any(b_ for _, b_ in _kept)
      and IM.stays(_at(0), _at(0), _at(-2e-4), _dt, True)[1] is False and IM.stays(_at(0), _at(0), _at(0, 0.01), _dt, True)[1] is False
      and IM.stays(_at(0), _at(0), _at(-3e-5), _dt, False)[1] is False and IM.stays(None, _at(0), _at(-3e-5), _dt, True)[1] is False, _kept[-3:])

print(json.dumps({"passed": sum(ok), "total": len(ok)}))
sys.exit(0 if all(ok) else 1)
