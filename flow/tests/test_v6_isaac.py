"""How the Isaac runner (3_sim/simulator/isaac_motion.py) judges a run, without Isaac Sim: joint moves by their signed
travel turn after turn, waves and orbits over their whole time, a grip by the pose of the item in the holding link,
attached items and set-downs against where the plan has them, what was not run, and the exit code. Every rule is fed
a made-up recording; the stored run of 2026-11-16 is judged again when its files are there. Temporary folders only.

    python -I flow/tests/test_v6_isaac.py      (from the repository root, no arguments; exit code 0 = all passed)"""
import importlib.util
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

RUNNER = Path(__file__).resolve().parents[2] / "3_sim" / "simulator" / "isaac_motion.py"
spec = importlib.util.spec_from_file_location("isaac_motion", RUNNER)
IM = importlib.util.module_from_spec(spec)
spec.loader.exec_module(IM)  # imported: its functions only, no job and no run
TMP = Path(tempfile.mkdtemp(prefix="cadtwin_isaac_test_")).resolve()
FPS = 30
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def at(x=0.0, y=0.0, z=0.0, yaw=0.0, roll=0.0):
    """A 4x4 at x, y, z, turned `yaw` degrees about z and then `roll` about its x."""
    c, s, cr, sr = (f(math.radians(a)) for a in (yaw, roll) for f in (math.cos, math.sin))
    M = np.eye(4)
    M[:3, :3] = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]) @ np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]])
    M[:3, 3] = x, y, z
    return M


def ease(tp, start, sec, a, b):
    return np.array([a + (b - a) * IM.smooth((u - start) / sec) for u in tp])


def joint_poses(q, axis, turning):
    """The relative poses of a joint (child in parent) at its values q, behind an origin that is set off and turned."""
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
    """An entry of a job and the recording of its run: `joints` {name: {type, axis, ..}} of one model U, `paths` {name:
    the joint's values at the plan times, as a function of them}."""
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
    """The row of one move from a to b (2 s from 0.5 s on) of a joint that went as `path` says."""
    return IM.judge(*run({"j": joint}, {"j": path}, moves=[move("j", a, b)]))["drives"]["moves"][0]


# ---- 1. a move is judged on the signed travel of its joint, turn after turn
r = moved(SLIDE, 0.0, -0.24, lambda tp: ease(tp, 0.5, 2.0, 0.0, -0.24))
check("move: a slide that goes where it is sent is reached, with its signed travel", r["reached"] and r["ok"] and r["travel"] == -0.24 and r["error"] == 0.0 and "why" not in r, r)
r = moved(SPIN, 0.0, TWO, lambda tp: ease(tp, 0.5, 2.0, 0.0, TWO))
check("move: a joint sent two turns that makes two turns is reached", r["reached"] and abs(r["travel"] - TWO) < 1e-3, r)
r = moved(SPIN, 0.0, TWO, lambda tp: np.radians(np.interp(tp, [0.5, 1.3, 1.6, 2.5], [0, 240, 160, 360])))
check("move: sent two turns, it goes forth, back and forth again and ends one turn on: not reached, though it stands as at its target",
      r["reached"] is False and r["ok"] is False and abs(r["travel"] - 2 * math.pi) < 1e-3 and "+1.00 turns for +2.00" in r["why"], r)
r = moved(SPIN, 0.0, TWO, lambda tp: 0 * tp)
check("move: a joint that does not move fails, also when its target is whole turns away", r["reached"] is False and r["why"].startswith("it did not move"), r)
r = moved(SLIDE, 0.0, 0.05, lambda tp: ease(tp, 0.5, 2.0, 0.0, -0.05))
check("move: a joint that goes the wrong way fails", r["reached"] is False and r["travel"] == -0.05 and r["why"].startswith("it went the wrong way"), r)
r, r2 = (moved(SLIDE, 0.0, 0.24, lambda tp, far=far: ease(tp, 0.5, 2.0, 0.0, far)) for far in (0.2388, 0.2399))
check("move: 1.2 mm short of 240 mm fails, 0.1 mm short is reached (the tolerance does not grow with the travel)",
      r["reached"] is False and abs(r["error"] - 0.0012) < 1e-5 and r2["reached"] and IM.MOVE_TOL_M < 0.0012, (r, r2))
r, r2 = (moved(SLIDE, 0.0, 0.004, lambda tp, far=far: ease(tp, 0.5, 2.0, 0.0, far)) for far in (0.0037, 0.0039))
check("move: a short travel is held to a part of itself", r["reached"] is False and r2["reached"], (r, r2))
r = moved(SPIN, 0.0, 84.0, lambda tp: 84.0 * np.clip(tp - 0.5, 0.0, 1.0))
check("move: a joint that turns 2.8 rad from one sample to the next cannot be followed turn by turn: not reached", r["reached"] is False and "cannot be counted" in r["why"], r)
e, rec = run({"j": SLIDE}, {"j": lambda tp: ease(tp, 0.5, 1.0, 0.0, 0.1) + ease(tp, 1.5, 1.0, 0.0, 0.1)}, moves=[move("j", 0.0, 0.1, 1.0), move("j", 0.1, 0.2, 1.0, 1.5)])
check("move: a move is read until the next move of its joint starts", [m["reached"] for m in IM.judge(e, rec)["drives"]["moves"]] == [True, True])

# ---- 6. what the plan has and the run did not play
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
check("not run: such rows count as failed", T["verdicts"]["move"] == {"passed": 1, "failed": 5} and T["verdicts"]["wave"] == {"passed": 0, "failed": 1}
      and T["failed_rows"] == 7 and T["verdicts"]["joint"] == {"passed": 0, "failed": 1}, T)

# ---- 7. a follower is judged with its sign
JAWS = {"jaw": {"type": "prismatic", "axis": [-1, 0, 0]}, "jaw2": {"type": "prismatic", "axis": [1, 0, 0], "mimic": {"joint": "jaw", "multiplier": 1.0}}}


def followed(sign, multiplier=1.0):
    j = {**JAWS, "jaw2": {**JAWS["jaw2"], "mimic": {"joint": "jaw", "multiplier": multiplier}}}
    paths = {"jaw": lambda tp: ease(tp, 0.5, 2.0, 0.0, 0.005), "jaw2": lambda tp: ease(tp, 0.5, 2.0, 0.0, sign * 0.005)}
    return IM.judge(*run(j, paths, moves=[move("jaw", 0.0, 0.005)]))["drives"]["mimic"][0]


r, r2 = followed(1), followed(-1)
check("mimic: a follower that goes along is ok; one that goes the other way fails", r["ok"] and (r["expected"], r["moved"]) == (0.005, 0.005)
      and r2["ok"] is False and r2["moved"] == -0.005 and r2["why"].startswith("it went the wrong way"), (r, r2))
r, r2 = followed(-1, -1.0), followed(1, -1.0)
check("mimic: with a negative multiplier the other way is the right one", r["ok"] and r["expected"] == -0.005 and r2["ok"] is False, (r, r2))

# ---- 9. the level is that of the row's own joint
e, rec = run({"a": SLIDE, "b": {**SLIDE, "limit": "test"}}, {n: lambda tp: ease(tp, 0.5, 2.0, 0.0, 0.1) for n in "ab"}, moves=[move("a", 0.0, 0.1), move("b", 0.0, 0.1)])
D = IM.judge(e, rec)["drives"]
check("level: a joint without an effort limit makes its own rows kinematic, not those of the others",
      [m["level"] for m in D["moves"]] == ["dynamic", "kinematic"] and D["limits"] == {"model": 1, "test": 1} and D["level"] == "kinematic", D)

# ---- 10. a command no drive can follow is a failed row of its own
e, rec = run({"j": SLIDE}, {"j": lambda tp: ease(tp, 0.5, 1.0, 0.0, 1.0) - ease(tp, 2.0, 1.6, 0.0, 1.0)}, moves=[move("j", 0.0, 1.0, 1.0), move("j", 1.0, 0.0, 1.6, 2.0)],
             waves=[{"urdf": "U", "joint": "j", "amplitude": 0.04, "frequency_hz": 5.0, "start_s": 4.0, "seconds": 1.0}])
D = IM.judge(e, rec)["drives"]
check("command: a move whose peak speed (pi/2 times its mean) or a wave whose peak speed (2 pi f amplitude) is over the velocity limit of its joint is "
      "listed as infeasible; one below it is not",
      [(x["kind"], x["start_s"], x["peak_speed"], x["velocity_limit"], x["ok"]) for x in D["infeasible"]] == [("move", 0.5, 1.5708, 1.0, False), ("wave", 4.0, 1.25664, 1.0, False)]
      and IM.tally({"drives": D})["verdicts"]["command"] == {"passed": 0, "failed": 2}, D["infeasible"])
check("command: the plan test names them before a run", len(IM.plantest({**e, "urdfs": [{"name": "U", "drive_hold_targets": [{"name": "j", "type": "prismatic", "velocity": 1.0}]}]})["over_speed"]) == 2)

# ---- 2. a wave over its whole time; two slides a quarter period apart as one circle
WU = {"urdf": "U", "joint": "u", "amplitude": 0.002, "frequency_hz": 5.0, "phase_deg": 90, "ramp_s": 0.5, "start_s": 1.0, "seconds": 6.0}
WV = {**WU, "joint": "v", "phase_deg": 0}
PAIR = {"u": {"type": "prismatic", "axis": [1, 0, 0], "parent": "base", "child": "mid"}, "v": {"type": "prismatic", "axis": [0, 1, 0], "parent": "mid", "child": "top"}}
TAU = np.arange(0.0, 6.0 + 1e-9, 1 / 16 / 5.0)


def cmd(w, f=None):
    return np.array([IM.wave_at({**w, "frequency_hz": f or w["frequency_hz"]}, u) for u in TAU])


def waved(x, y=None, joints=PAIR, wu=WU):
    """The rows of the wave(s) whose joints went x (and y), probed 16 times a period."""
    probe = {str(n): {"t0": 1.0, "dt": 1 / 80, "x": v.tolist()} for n, v in enumerate([x] if y is None else [x, y])}
    return IM.judge(*run(joints, {}, waves=[wu] if y is None else [wu, WV], swings=probe, seconds=8.0))["drives"]["waves"]


a, b = waved(0.96 * cmd(WU), 0.96 * cmd(WV))
check("orbit: two slides that draw the circle they are sent are ok, with its radius, its roundness and its turns over the whole time",
      a["ok"] and b["ok"] and a["orbit"]["ok"] and a["orbit"]["with"] == "v" and b["orbit"]["with"] == "u" and abs(a["orbit"]["radius"] - 0.00192) < 1e-6
      and a["orbit"]["out_of_round"] < 0.01 and abs(a["orbit"]["turns"] - a["orbit"]["turns_expected"]) < 0.2 and 29 < a["orbit"]["turns"] <= 30
      and a["achieved"] == 0.00192 and a["achieved_hz"] == 5.0 and a["cycles"] == a["cycles_expected"] and a["judged_s"] == 6.0 and a["level"] == "dynamic", (a, b))
a, b = waved(cmd(WU), cmd(WU))
check("orbit: a line instead of a circle fails, though each slide swings as it should", a["ok"] is False and b["ok"] is False and a["orbit"]["ok"] is False
      and "it is no circle" in a["why"] and a["achieved"] == 0.002 and a["cycles"] == a["cycles_expected"], a)
a, b = waved(cmd(WU), -cmd(WV))
check("orbit: a circle the wrong way round fails", a["ok"] is False and abs(a["orbit"]["turns"] + a["orbit"]["turns_expected"]) < 0.2 and a["orbit"]["turns"] < -29 and "it goes round the wrong way" in a["why"]
      and a["orbit"]["out_of_round"] < 0.01, a)
a, b = waved(cmd(WU, 2.5), cmd(WV, 2.5))
check("orbit: half the revolutions fail", a["ok"] is False and abs(a["orbit"]["turns"] - a["orbit"]["turns_expected"] / 2) < 0.6 and abs(a["achieved_hz"] - 2.5) < 0.1
      and "cycles for" in a["why"] and "turns for" in a["why"], a)
a, b = waved(cmd(WU) * (TAU < 3.0), cmd(WV) * (TAU < 3.0))
check("orbit: a circle that stops half way fails", a["ok"] is False and a["orbit"]["turns"] < 0.55 * a["orbit"]["turns_expected"], a)
a, b = waved(0.7 * cmd(WU), 0.7 * cmd(WV))
check("orbit: a circle of 70 % of its radius fails", a["ok"] is False and "its radius is 0.0014 for 0.002" in a["why"] and "it swings 0.0014 for 0.002" in a["why"], a)
a, b = waved(cmd(WU), cmd(WV), {**PAIR, "v": {**PAIR["v"], "axis": [1, 0, 0]}})
check("orbit: two slides along the same line are no circle to judge: each is a wave of its own", a["ok"] and b["ok"] and "orbit" not in a and "orbit" not in b, (a, b))
(a,), (b,), (c,) = waved(0.96 * cmd(WU)), waved(cmd(WU, 2.5)), waved(0 * TAU)
check("wave: one wave is judged on its amplitude and its cycles over the whole time: as sent ok, half the cycles and a joint that stands still fail",
      a["ok"] and "orbit" not in a and a["cycles"] == a["cycles_expected"] and b["ok"] is False and b["cycles"] < 0.55 * b["cycles_expected"]
      and c["ok"] is False and c["achieved"] == 0.0 and c["cycles"] == 0, (a, b, c))
(a,) = waved(cmd(WU), wu={**WU, "planned_s": 600.0})
check("wave: of a wave the job cut from a longer plan the row says how much was run and judged; the rest is not called passed",
      a["ok"] and (a["planned_s"], a["judged_s"], a["not_run_s"]) == (600.0, 6.0, 594.0), a)
slow = {"urdf": "U", "joint": "u", "amplitude": 0.01, "frequency_hz": 1.0, "ramp_s": 0.5, "start_s": 1.0, "seconds": 4.0}
(a,) = IM.judge(*run({"u": PAIR["u"]}, {"u": lambda tp: np.array([IM.wave_at(slow, x - 1.0) for x in tp])}, waves=[slow]))["drives"]["waves"]
fast = {**slow, "frequency_hz": 25.0}
(b,) = IM.judge(*run({"u": PAIR["u"]}, {"u": lambda tp: np.array([IM.wave_at(fast, x - 1.0) for x in tp])}, waves=[fast]))["drives"]["waves"]
check("wave: without the runner's probe a wave is read from the samples of the recording when they are 8 a period; when they are fewer it is not "
      "judged, and the row says so", a["ok"] and a["achieved_hz"] == 1.0 and b["ok"] is None and "cannot be counted" in b["why"], (a, b))

# ---- 3. a hold by the arm: the pose of the item in the frame of the link that holds it, and where it is set down
tp = np.round(np.arange(-1.0, 12.0, 1 / FPS), 4)
LINK = [at(float(np.interp(u, [4, 6], [0.0, 0.3])), 0.0, 0.3 + float(np.interp(u, [3, 4, 6, 7], [0.0, 0.1, 0.1, 0.0]))) for u in tp]
IN_HAND, START, GOAL = at(0.0, 0.0, -0.1), at(0.0, 0.0, 0.2), at(0.3, 0.0, 0.2)
ITEMS = [{"id": "item", "shape": "cylinder", "size_m": [0.02, 0.05], "pose_m": START.tolist()}, {"id": "box", "shape": "box", "size_m": [0.04, 0.02, 0.03], "pose_m": START.tolist()}]


def held(in_hand=lambda u: IN_HAND, goal=GOAL, after=lambda u, P: P, gripped=True):
    """The row of a hold from 2.0 to 7.2 s: the item stands `in_hand(t)` in the link while held and goes on as `after` says."""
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
check("hold: an item that slides 5 mm sideways in the grip has slipped, though its distance from the link changes by a tenth of a millimetre",
      h["result"] == "slipped" and h["ok"] is False and h["slip_mm"] == 5.0 and math.hypot(0.1, 0.005) - 0.1 < 0.00013 and "shifted 5.0 mm" in h["why"], h)
h = held(lambda u: at(0.0, 0.0, -0.1, yaw=float(np.interp(u, [4, 5], [0.0, 20.0]))))
check("hold: an item that turns 20 degrees in the grip has slipped, though it does not shift", h["result"] == "slipped" and h["slip_mm"] == 0.0 and h["turn_deg"] == 20.0
      and h["set_down_ok"], h)
h = held(goal=at(0.3, 0.0, 0.19))
check("hold: an item the arm leaves 10 mm above where the plan sets it down fails: an arm's set-down has its own verdict",
      h["result"] == "not set down in its place" and h["ok"] is False and h["set_down_ok"] is False and h["set_down_error_mm"] == 10.0 and h["slip_mm"] == 0.0
      and h["why"] == "set down 10.0 mm from its place", h)
h = held(goal=at(0.3, 0.0, 0.2, roll=8.0))
check("hold: an item set down tilted fails", h["result"] == "not set down in its place" and h["tilt_deg"] == 8.0, h)
h = held(after=lambda u, P: at(0.3 + 0.02 * (min(u, 7.7) - 7.2), 0.0, 0.2), goal=at(0.31, 0.0, 0.2))
check("hold: an item that is still moving when its set-down is read fails, though it is at its place then", h["set_down_error_mm"] == 0.0 and h["at_rest"] is False
      and h["ok"] is False and "still moving" in h["why"], h)
h = held(gripped=False)
check("hold: an item that stays behind is not gripped", h["result"] == "not gripped" and h["gripped"] is False and h["ok"] is False and "while the link went" in h["why"], h)
check("hold: a hold of a link the run does not have is a failed row", IM.transfer_report({"items": ITEMS[:1], "holds": [{"item": "item", "link": "none", "t0": 2.0, "t1": 7.2, "pose": GOAL.tolist()}]},
                                                                                    tp, {"item:item": [START] * len(tp)})["holds"][0]["ok"] is False)

# ---- 4. an item fixed to what carries it: where it is at t0 against where the plan has it
FINGER = {"urdf": "U", "link": "finger"}
LYING = at(0.3, 0.13, 0.21, roll=90.0)


def fixed(pose, planned=None, log=None, more=()):
    """The row of an attach at 3.0 s of an item that stands at `pose` (a 4x4, or a function of the plan time)."""
    row = {"item": "item", "to": FINGER, "t0": 3.0, "t1": 5.0, **({"at": planned.tolist()} if planned is not None else {})}
    poses = {"item:item": [pose(u) if callable(pose) else pose for u in tp]}
    return IM.attach_rows({"items": ITEMS, "attach": [*more, row]}, tp, poses, log)[-1]


x = fixed(GOAL @ at(0.0005), GOAL)
check("attach: an item that is where the plan has it when it is taken is attached", x["result"] == "attached" and x["ok"] and x["against"] == "plan" and x["off_mm"] == 0.5 and "note" not in x, x)
x = fixed(LYING, GOAL)
check("attach: an item that lies on its side 130 mm from where the plan has it is not attached", x["result"] == "not where the plan has it" and x["ok"] is False
      and x["off_mm"] > 130 and x["tilt_deg"] == 90.0 and "mm from where the plan has it; tilted 90.0 deg" in x["why"], x)
x, x2, x3 = fixed(START), fixed(LYING), fixed(lambda u: at(0.01 * u, 0.0, 0.2))
check("attach: a plan that does not say where the item is can only ask that it stands as at its start and rests; the row says that the place was not given",
      x["ok"] and x["result"] == "attached" and x["against"] == "start" and "does not say where" in x["note"] and x2["ok"] is False and x2["result"] == "not as it stood at its start"
      and "tilted 90.0 deg" in x2["why"] and x3["ok"] is False and x3["why"] == "still moving", (x, x2, x3))
x = fixed(lambda u: at(0.01 * u, 0.0, 0.2), more=[{"item": "item", "to": {"item": "box"}, "t0": 0.0, "t1": 3.0}])
check("attach: an item that something else carried until then is not asked to rest", x["ok"], x)
x = fixed(GOAL, log=[{"item": "item", "to": FINGER, "t0": 3.0, "t1": 5.0, "result": "attached", "at": GOAL.tolist(), "pose": LYING.tolist()},
                     {"item": "item", "to": FINGER, "t0": 6.0, "result": "no such body"}])
check("attach: the pose the runner noted at the step it fixed the item is what is judged; a body the run does not have is a failed row",
      x["result"] == "no such body" and x["ok"] is False
      and IM.attach_rows({"items": ITEMS, "attach": []}, tp, {"item:item": [GOAL] * len(tp)}, [{"item": "item", "to": FINGER, "t0": 3.0, "t1": 5.0, "at": GOAL.tolist(),
                                                                                             "pose": LYING.tolist()}])[0]["result"] == "not where the plan has it", x)

# ---- 5. an item once it was set down
def expected(pose, item="item", attach=(), goal=GOAL):
    entry = {"items": ITEMS, "attach": list(attach), "expect": [{"row": 7, "item": item, "t": 3.0, "pose": goal.tolist()}]}
    return IM.expect_rows(entry, tp, {f"item:{i['id']}": [pose(u) if callable(pose) else pose for u in tp] for i in ITEMS})[0]


x = expected(GOAL @ at(0.001, 0.0, 0.0002))
check("expect: an item that rests at its place is ok", x["ok"] and x["row"] == 7 and x["error_mm"] == 1.02 and x["tilt_deg"] == 0.0 and x["at_rest"] and "held" not in x, x)
x, x2 = expected(GOAL @ at(0.0, 0.0, 0.004)), expected(GOAL @ at(0.0, 0.0, 0.01))
check("expect: an item that stands 4 mm or 10 mm above its place fails", x["ok"] is False and x["error_mm"] == 4.0 and x2["ok"] is False and x2["why"] == "10.0 mm from its place"
      and IM.PLACE_MM < 4, (x, x2))
x = expected(GOAL @ at(roll=5.0))
check("expect: an item that leans 5 degrees fails", x["ok"] is False and x["tilt_deg"] == 5.0, x)
x = expected(lambda u: at(0.3 + 0.02 * (u - 3.5), 0.0, 0.2))
check("expect: an item that still moves when it is read fails, though it is at its place at that moment", x["ok"] is False and x["error_mm"] == 0.0 and x["at_rest"] is False
      and x["why"].startswith("still moving"), x)
x = expected(GOAL, item="nothing")
check("expect: a row for an item the run does not have fails", x["ok"] is False and x["why"] == "the run has no such item" and x["item"] == "nothing", x)
x = expected(lambda u: at(0.3 + 0.02 * (u - 3.5), 0.0, 0.2), attach=[{"item": "item", "to": FINGER, "t0": 2.0, "t1": 9.0}])
check("expect: a row read while the item is fixed to a body is marked held (its place is that body's) and is not asked to rest", x["held"] is True and x["ok"] and "at_rest" not in x, x)
x, x2, x3 = expected(GOAL @ at(yaw=30.0), "box"), expected(GOAL @ at(yaw=180.0), "box"), expected(GOAL @ at(yaw=30.0))
check("expect: a box that stands turned about its upright fails, half a turn round it stands as planned; a cylinder has no such turn",
      x["ok"] is False and x["yaw_deg"] == 30.0 and x2["ok"] and x2["yaw_deg"] == 0.0 and x3["ok"] and "yaw_deg" not in x3, (x, x2, x3))

# ---- 8. a failed row is seen in the entry, in failed_entries and in the exit code
check("report: an entry that ran to its end with a failed row is a failed entry; one without is not; one that did not end is",
      IM.failed_entries({"a": {"status": "complete", "failed_rows": 2}, "b": {"status": "complete", "failed_rows": 0}, "c": {"status": "incomplete", "failed_rows": 0}}) == ["a", "c"])
T = IM.tally({"transfer": {"holds": [held(), held(gripped=False)]}, "carries": {"attach": [fixed(GOAL, GOAL)], "expect": [expected(GOAL), expected(LYING)]}})
check("report: the rows of an entry are counted per kind", T == {"verdicts": {"attach": {"passed": 1, "failed": 0}, "expect": {"passed": 1, "failed": 1},
                                                                                 "hold": {"passed": 1, "failed": 1}}, "failed_rows": 2}, T)


def rejudge(tag, path, with_name=True):
    """The runner's own --rejudge on a recording written as its timeline: (exit code, what it printed)."""
    e, rec = run({"j": SPIN, "f": {**SPIN, "mimic": {"joint": "j", "multiplier": -1.0}}}, {"j": path, "f": lambda tp: -path(tp)}, moves=[move("j", 0.0, TWO)])
    home = TMP / tag
    home.mkdir()
    (home / "job.json").write_text(json.dumps({"name": "t", "drive_hold_gains": {}, "entries": [e]}), encoding="utf-8")
    (home / "system_timeline.json").write_text(json.dumps({**rec, **({"entry": "system"} if with_name else {})}), encoding="utf-8")
    p = subprocess.run([sys.executable, "-I", "-X", "utf8", str(RUNNER), "--rejudge", str(home / "system_timeline.json"), str(home / "job.json")],
                       capture_output=True, text=True, encoding="utf-8")
    return p.returncode, json.loads(p.stdout) if p.stdout.strip().startswith("{") else p.stderr[-600:]


rc, out = rejudge("good", lambda tp: ease(tp, 0.5, 2.0, 0.0, TWO))
rc2, out2 = rejudge("bad", lambda tp: ease(tp, 0.5, 2.0, 0.0, TWO / 2), with_name=False)
check("rejudge: a stored recording is judged again by the runner itself, without Isaac Sim; the exit code is 0 when every row passed and 1 when one failed",
      rc == 0 and out["entry"] == "system" and out["failed_rows"] == 0 and out["verdicts"] == {"move": {"passed": 1, "failed": 0}, "mimic": {"passed": 1, "failed": 0}}
      and "notes" not in out and rc2 == 1 and out2["failed_rows"] == 1 and out2["drives"]["moves"][0]["reached"] is False
      and out2["drives"]["mimic"][0]["ok"] and out2["drives"]["mimic"][0]["leader_moved"] == 6.28319  # it went with its leader, which stopped short: one failure, the leader's
      and out2["drives"]["mimic"][0]["expected"] == -6.28319, (rc, out, rc2, out2))

# ---- the run of 2026-11-16 (check_261116d), judged again from its stored timeline
REAL = Path(__file__).resolve().parents[4] / "archive" / "flow" / "isaac_try"
files = [REAL / "check_261116d_out" / "out" / "out" / "system_timeline.json", REAL / "check_261116d_job" / "job.json"]
if all(f.is_file() for f in files):
    p = subprocess.run([sys.executable, "-I", "-X", "utf8", str(RUNNER), "--rejudge", *map(str, files)], capture_output=True, text=True, encoding="utf-8")
    out = json.loads(p.stdout) if p.stdout.strip().startswith("{") else {}
    D, K, H = out.get("drives") or {}, out.get("carries") or {}, (out.get("transfer") or {}).get("holds") or [{}]
    far = [m for m in D.get("moves") or [] if abs(m["to"] - m["from"]) > 2 * math.pi]
    check("stored run: the two moves of two turns that made one are not reached; every other slide but two that were asked for more than their speed is",
          p.returncode == 1 and len(D["moves"]) == 56 and len(far) == 2 and all(m["reached"] is False and "1.00 turns for" in m["why"] for m in far)
          and sum(m["reached"] for m in D["moves"]) == 52 and {(m["urdf"], m["joint"]) for m in D["moves"] if not m["reached"]}
          <= {(x["urdf"], x["joint"]) for x in D["infeasible"]} and len(D["infeasible"]) == 7 and all(m["ok"] for m in D["mimic"]), p.stderr[-400:] or out.get("verdicts"))
    check("stored run: the first hold is not ok (the item slipped in the grip and stood 10 mm above its place); the second took nothing",
          H[0].get("ok") is False and H[0]["result"] == "slipped" and H[0]["slip_mm"] > 8 and H[0]["set_down_error_mm"] > 9.9 and H[0]["set_down_ok"] is False
          and H[1]["result"] == "not gripped", H)
    check("stored run: the items taken lying on their side are not attached; the rows read while an item was fixed are marked; the orbit, recorded "
          "15 times a second, is not judged, and the notes say what the recording leaves open",
          [x["ok"] for x in K["attach"]] == [True] * 4 + [False] * 7 and not any(x["ok"] for x in K["expect"]) and sum(bool(x.get("held")) for x in K["expect"]) == 2
          and all(w["ok"] is None and abs(w["orbit"]["radius"] - 0.00193) < 2e-5 for w in D["waves"]) and len(out["notes"]) == 4
          and out["verdicts"]["hold"] == {"passed": 0, "failed": 2}, out.get("verdicts"))
else:
    print("SKIP stored run: its files are not here")

print(json.dumps({"passed": sum(ok), "total": len(ok)}))
sys.exit(0 if all(ok) else 1)
