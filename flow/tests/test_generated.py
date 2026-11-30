import os as _os; _os.environ.setdefault("SHAPE_REVIEW", "off"); _os.environ.pop("SHAPE_MOTION", None)
"""The design's own motion script (flow/motion.py) and the floor joints of the system stage, without agents and without
Isaac Sim: what of a script's steps is used, which scripts may run, the input and the result of one build, the script
deleted with its design, a module moved across the space in the replay and in the Isaac job; and that all of it is off
unless SHAPE_MOTION=on (an experimental add-on).

    python -I flow/tests/test_generated.py      (from the repository root, no arguments; exit code 0 = all passed)"""
import json
import math
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import motion as MOTION  # noqa: E402
import system as SY  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="shape_generated_")).resolve()
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


need = {("M02", "O03"), ("M05", "O07")}
joints = {"M02": {"lift": {"type": "prismatic", "limits": {"lower": 0.0, "upper": 0.1}}, "pin": {"type": "fixed"}},
          "M05": {**SY.floor_joints({"outline_m": [[0, 0], [4, 0], [4, 3], [0, 3]]}, {"x": 1.0, "y": 1.0})}}
floor_ok = {"M02": "M02 has 2 articulations fixed to the floor, not one", "M05": True}
doc = {"schema": MOTION.SCHEMA, "floor": ["M05", "M02"],
       "steps": [{"module": "M02", "operation": "O03", "joint": "lift", "to": 0.05, "speed": 0.02},
                 {"module": "M02", "operation": "O09", "joint": "lift", "to": 0.05},
                 {"module": "M02", "operation": "O03", "joint": "lift", "to": 0.2},
                 {"module": "M02", "operation": "O03", "joint": "pin", "to": 0.0},
                 {"module": "M02", "operation": "O03", "joint": "floor_x", "to": 0.5},
                 {"module": "M05", "operation": "O07", "joint": "floor_x", "to": 2.5, "wait_s": 1.0},
                 {"module": "M05", "operation": "O07", "joint": "floor_x", "to": 3.5}],
       "left": [{"module": "M05", "operation": "O07", "why": "x"}, {"module": "M09", "operation": "O01", "why": "not a row"}]}
got = MOTION.checked(doc, need, joints, floor_ok)
why = [x["why"] for x in got["rejected"]]
check("a step is used only for a row to give moves, on a joint the module has, within its limits; a floor joint only for a module the "
      "script names in `floor` that may move across the space",
      got["floor"] == ["M05"] and got["steps"] == [{"module": "M02", "operation": "O03", "joint": "lift", "to": 0.05, "speed": 0.02},
                                                   {"module": "M05", "operation": "O07", "joint": "floor_x", "to": 2.5, "wait_s": 1.0}]
      and why == ["M02 has 2 articulations fixed to the floor, not one", "M02 O09 is not an operation to give moves", "0.2 lies outside the limits of lift",
                  "M02 has no joint pin", "M02 has no joint floor_x", "3.5 lies outside the limits of floor_x"]
      and got["left"] == [{"module": "M05", "operation": "O07", "why": "x"}], (got["steps"], why))
check("a document that is not of the format gives nothing",
      MOTION.checked({"steps": []}, need, joints, floor_ok)["error"] and not MOTION.checked([], need, joints, floor_ok)["steps"])
check("a row is covered by a step or by `left`; the rest is what a new session is asked for",
      MOTION.uncovered(got, need) == [] and MOTION.uncovered({"steps": [], "left": got["left"]}, need) == [("M02", "O03")])

wave = MOTION.checked({"schema": MOTION.SCHEMA, "steps": [
    {"module": "M02", "operation": "O03", "joint": "lift", "to": 0.05, "wave": {"amplitude": 0.0003, "frequency_hz": 150, "seconds": 0.5}},
    {"module": "M02", "operation": "O03", "joint": "lift", "to": 0.0, "wave": {"amplitude": 0.0003, "frequency_hz": 150, "seconds": 0.5}},
    {"module": "M02", "operation": "O03", "joint": "lift", "to": 0.05, "wave": {"amplitude": 0.0003, "seconds": 0.5}}]}, need, joints, floor_ok)
check("a step may swing about its target (`wave`: a vibration); a wave that leaves the joint's limits or lacks a number is not used",
      wave["steps"] == [{"module": "M02", "operation": "O03", "joint": "lift", "to": 0.05, "wave": {"amplitude": 0.0003, "frequency_hz": 150.0, "seconds": 0.5}}]
      and ["leaves the limits" in wave["rejected"][0]["why"], "frequency_hz" in wave["rejected"][1]["why"]] == [True, True]
      and SY.sequence("O03", [{**wave["steps"][0], "generated": True}], {"lift": {}}, {})[0]["wave"]["frequency_hz"] == 150.0, wave)
stand = MOTION.checked({"schema": MOTION.SCHEMA, "steps": [
    {"module": "M02", "operation": "O03", "joint": "lift", "to": 0.05, "wave": {"amplitude": 0.0003, "frequency_hz": 25, "seconds": 1}}]},
    need, joints, floor_ok, {("M02", "O03"): {"motions": ["vibrator"], "joints": []}})
own = MOTION.checked({"schema": MOTION.SCHEMA, "steps": [{"module": "M02", "operation": "O03", "joint": "lift", "to": 0.05}]},
                     need, joints, floor_ok, {("M02", "O03"): {"motions": ["lift"], "joints": ["lift"]}})
check("an operation that names a motion moves only the joints of that motion: when its joint is fixed no other joint stands in for it "
      "(the operation is left); an operation that names none is not held to it",
      not stand["steps"] and "does not stand in" in stand["rejected"][0]["why"] and "no joint of the model that moves" in stand["rejected"][0]["why"]
      and own["steps"] and got["steps"], stand["rejected"])

check("a script may import the standard modules of IMPORTS and numpy, nothing that reaches the system, and may not eval",
      MOTION.imports_ok("import json, math, re\nimport numpy as np\nfrom collections import deque\n") is None
      and "os" in MOTION.imports_ok("import os\n") and "subprocess" in MOTION.imports_ok("from subprocess import run\n")
      and "eval" in MOTION.imports_ok("x = eval('1')\n") and "syntax" in MOTION.imports_ok("def (:\n"))
check("the code of a session's answer is its python block", MOTION.code_of("text\n```python\nprint(1)\n```\nmore") == "print(1)\n"
      and MOTION.code_of("no code") is None)

import diagnose as DG  # noqa: E402
import run as FLOW  # noqa: E402

p0 = TMP / "off"
(p0 / MOTION.HOME).mkdir(parents=True)
(p0 / MOTION.HOME / MOTION.SCRIPT).write_text("raise SystemExit(5)\n", encoding="utf-8")
words0 = DG.PROMPT.format(about="", evidence="e", real="", task="", cap=1, findings="", answers="", files="", motion="", **DG.stage_words())
try:
    FLOW.motion(p0, type("A", (), {"reply": "x"})())
    refused = None
except SystemExit as e:
    refused = str(e)
check("off by default: a script in the project is not run and not counted (no input written, no version of the system), no row goes to it, "
      "the diagnosis has no stage motion and the command motion refuses",
      not MOTION.enabled() and not MOTION.on() and MOTION.version(p0) and MOTION.active(p0) is None
      and MOTION.prepare(p0, {"modules": [], "rows": []}, [{"module": "M05", "operation": "O07", "rows": [4]}], joints, floor_ok, "opus") is None
      and not (p0 / MOTION.HOME / "input.json").exists()
      and SY.design_motion(p0, {}, "opus", {}, [], {}, {}, {}, {}, {}, {}, {}, [], {}, None, {}) is None
      and "motion" not in FLOW.system_from({}, [], p0)
      and '"motion"' not in words0 and 'record) or "sim"' in words0 and refused and "SHAPE_MOTION=on" in refused, (refused,))
_os.environ["SHAPE_MOTION"] = "on"
words1 = DG.PROMPT.format(about="", evidence="e", real="", task="", cap=1, findings="", answers="", files="", motion="", **DG.stage_words())
check("SHAPE_MOTION=on turns it on: the script counts for the system and the diagnosis may name the stage motion",
      MOTION.enabled() and MOTION.active(p0) == MOTION.version(p0) and FLOW.system_from({}, [], p0).get("motion") == MOTION.version(p0)
      and '"sim" or "motion" or null' in words1 and '"motion" (the design' in words1)

p = TMP / "proj"
p.mkdir()
data = {"modules": [], "rows": []}
check("a design with no row to give moves and no script gets no motion folder",
      MOTION.prepare(p, data, [], joints, floor_ok, "opus") is None and not (p / MOTION.HOME).exists())
home = p / MOTION.HOME
home.mkdir(parents=True)
(home / MOTION.SCRIPT).write_text("import json, sys\nd = json.load(open(sys.argv[1]))\n"
                                  "json.dump({'schema': 'shape.motion.v1', 'floor': ['M05'], 'steps': [{'module': x['module'], 'operation': x['operation'], "
                                  "'joint': 'floor_x', 'to': 0.25} for x in d['need']]}, open(sys.argv[2], 'w'))\n", encoding="utf-8")
built = MOTION.prepare(p, data, [{"module": "M05", "operation": "O07", "rows": [4]}], joints, floor_ok, "opus")
check("with a script the build writes input.json (with `need` and `format`), runs the script on it and keeps what is used, with the "
      "versions of the input and the script; with the agents off no session is started",
      built["floor"] == ["M05"] and built["steps"] == [{"module": "M05", "operation": "O07", "joint": "floor_x", "to": 0.25}]
      and built["of"]["script"] == MOTION.version(p) and json.loads((home / "input.json").read_text(encoding="utf-8"))["need"][0]["rows"] == [4]
      and "format" in json.loads((home / "input.json").read_text(encoding="utf-8")) and not list(home.glob("session_*.json"))
      and (home / "checked.json").is_file(), built)
(home / MOTION.SCRIPT).write_text("import os\n", encoding="utf-8")
bad = MOTION.prepare(p, data, [{"module": "M05", "operation": "O07", "rows": [4]}], joints, floor_ok, "opus")
(home / MOTION.SCRIPT).write_text("raise SystemExit(3)\n", encoding="utf-8")
fails = MOTION.prepare(p, data, [{"module": "M05", "operation": "O07", "rows": [4]}], joints, floor_ok, "opus")
check("a script that imports what it may not is not run, one that fails gives no step; both say why and leave the row uncovered",
      not bad["steps"] and "not run" in bad["error"] and not fails["steps"] and "ended with 3" in fails["error"]
      and fails["uncovered"] == [{"module": "M05", "operation": "O07"}], (bad, fails))
import diagnose as DG  # noqa: E402
import run as FLOW  # noqa: E402

said = MOTION.fix(p, "the doser goes the other way", "opus")
try:
    FLOW.motion(p, type("A", (), {"reply": None})())
    words = None
except SystemExit as e:
    words = str(e)
check("a person's change of the script (motion --reply) needs words, and with the agents off it writes nothing and says why; a cause in "
      "the script is a stage of the diagnosis whose request goes to motion --reply",
      "agents are off" in said and words and "--reply" in words and DG.STAGES["motion"] == "motion"
      and DG.target("motion", None, {}, set()) == (("motion", None), None), (said, words))
check("the design starts over: its motion script and all it gave are deleted",
      MOTION.forget(p) and not home.exists() and MOTION.version(p) is None and MOTION.forget(p) is False)

mod = {"pose": np.eye(4), "bodies": {"base": {"points": np.zeros((1, 3))}}, "joints": {}, "home": {}, "floor": {"centre": [1.0, 1.0]}}
F = SY.floor_of(mod, {"floor_x": 0.5, "floor_y": -0.2, "floor_yaw": math.pi / 2})
check("the floor joints: a slide along x and y of the space and a turn about the vertical through the module's place; none for any other module",
      np.allclose(F @ [1.0, 1.0, 0.3, 1.0], [1.5, 0.8, 0.3, 1.0]) and np.allclose(F @ [2.0, 1.0, 0.0, 1.0], [1.5, 1.8, 0.0, 1.0])
      and np.allclose(SY.floor_of({**mod, "floor": None}, {"floor_x": 1.0}), np.eye(4))
      and np.allclose(SY.frames(mod, {"floor_x": 0.5})["base"][:3, 3], [0.5, 0.0, 0.0]), F.tolist())
fj = SY.floor_joints({"outline_m": [[0, 0], [4, 0], [4, 3], [0, 3]]}, {"x": 1.0, "y": 1.0})
check("the slides reach the outline of the space from the module's place; the turn goes round twice either way",
      fj["floor_x"]["limits"]["lower"] == -1.0 and fj["floor_x"]["limits"]["upper"] == 3.0 and fj["floor_y"]["limits"]["upper"] == 2.0
      and fj["floor_yaw"]["type"] == "revolute" and SY.floor_joints({}, {"x": 0, "y": 0})["floor_x"]["limits"]["lower"] == -10.0, fj)

src = TMP / "m.urdf"
src.write_text('<?xml version="1.0"?><robot name="m"><link name="base"/><link name="lid"/><joint name="hinge" type="revolute"><parent link="base"/>'
               '<child link="lid"/><axis xyz="0 1 0"/><limit lower="0" upper="1" effort="0" velocity="1"/></joint></robot>', encoding="utf-8")
pose = [[0.0, -1.0, 0.0, 2.0], [1.0, 0.0, 0.0, 1.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
targets = SY.floor_urdf(src, TMP / "m_floor.urdf", pose, {"centre": [2.5, 1.0], "joints": {k: v["limits"] for k, v in fj.items()}})
root = ET.parse(TMP / "m_floor.urdf").getroot()
J = {j.get("name"): j for j in root.findall("joint")}
kids = {j.find("child").get("link") for j in root.findall("joint")}
axis = {k: [float(v) for v in J[k].find("axis").get("xyz").split()] for k in ("floor_x", "floor_y", "floor_yaw")}
check("the URDF around a package's: floor_base is its root, then the slides along x and y of the space (in the URDF's frame), the turn about "
      "the vertical through the module's place and the package's root as it was; the three joints get drive targets at 0",
      [x.get("name") for x in root.findall("link") if x.get("name") not in kids] == ["floor_base"] and J["floor_fixed"].find("child").get("link") == "base"
      and np.allclose(axis["floor_x"], [0, -1, 0]) and np.allclose(axis["floor_y"], [1, 0, 0]) and np.allclose(axis["floor_yaw"], [0, 0, 1])
      and np.allclose([float(v) for v in J["floor_yaw"].find("origin").get("xyz").split()], [0, -0.5, 0]) and "hinge" in J
      and [t["name"] for t in targets] == list(MOTION.FLOOR) and all(t["target"] == 0.0 for t in targets), (axis, targets))

print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
