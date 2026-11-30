import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
os.environ["SHAPE_REVIEW"] = "on"
import diagnose as DG  # noqa: E402
import review as REV  # noqa: E402
import run as FLOW  # noqa: E402
import run_interview as RI  # noqa: E402
import video as VIDEO  # noqa: E402

asked, ok = [], True


def fake(answer, cost=1.25):
    def _ask(project, model, prompt, rec, cap=None, turns=None):
        asked.append({"prompt": prompt, "cap": cap, "turns": turns})
        return (json.dumps(answer) if isinstance(answer, dict) else answer), cost, None
    return _ask


def check(name, cond, got=None):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" | got {got}"))


def project(goal="build"):
    p = Path(tempfile.mkdtemp())
    mods = []
    for mid, name in (("M05", "station"), ("M07", "press")):
        md = p / "modules" / f"{mid}_{name}"
        (md / "opus" / "work").mkdir(parents=True)
        (md / "opus" / "result" / "package").mkdir(parents=True)
        RI.write_json(md / "opus" / "work" / "trace.json", {"parts": [{"id": "P001", "name": "Pusher rod"}]})
        RI.write_json(md / "opus" / "result" / "package" / "report.json", {
            "joints": [{"name": "pusher", "type": "prismatic", "parent": "base", "child": "pusher_rod", "limits": {"lower": 0.0, "upper": 0.01, "effort": 10.0}, "status": "inferred"},
                       {"name": "lid", "type": "revolute", "limits": {"lower": 0.0, "upper": 1.5}}],
            "dynamics": {"joints": {"pusher": {"effort": {"value": 10.0, "basis": "assumed"}}}},
            "bodies": {"pusher_rod": {"leaf_names": ["Pusher rod", "Rod tip"], "status": "inferred"}, "base": {"leaf_names": ["Base plate"]}},
            "pending": ["joint lid: effort unknown"], "assumptions": ["density 2700 kg/m^3 for parts without a mass"]})
        mods.append({"id": mid, "name": name, "folder": f"modules/{mid}_{name}", "cad": {"trace": f"modules/{mid}_{name}/opus/work/trace.json"},
                     "sim": {"report": f"modules/{mid}_{name}/opus/result/package/report.json"}})
    (p / "modules" / "M07_press" / "cad").mkdir()
    RI.write_json(p / "project.json", {"model": "opus", "goal": goal, "modules": mods})
    (p / "concept").mkdir()
    RI.write_json(p / "concept" / "design.json", {"operations": [
        {"id": "O03", "text": "The lid opens.", "by": "M05"},
        {"id": "O04", "text": "The pusher holds the vial.", "by": "M05", "evidence": [{"kind": "video", "t_s": [4.0, 6.0]}, {"kind": "description", "text": "A rod holds it."}]},
        {"id": "O05", "text": "The press comes down.", "by": "M07", "evidence": [{"kind": "video", "t_s": 9.0}]}]})
    home = p / "system" / "isaac"
    (home / "job").mkdir(parents=True)
    (home / "results").mkdir()
    RI.write_json(p / "system" / "workflow.json", {"steps": [
        {"n": 3, "operation": "O03", "text": "lid", "module": "M05", "start_s": 0.0, "seconds": 10.0, "moves": [{"module": "M05", "joint": "lid", "to": 1.0}]},
        {"n": 4, "operation": "O04", "text": "pusher", "module": "M05", "item": "I01.1", "start_s": 10.0, "seconds": 10.0, "moves": [{"module": "M05", "joint": "pusher", "to": 0.009}]},
        {"n": 5, "operation": "O05", "text": "press", "module": "M07", "start_s": 20.0, "seconds": 10.0, "moves": [{"module": "M07", "joint": "lid", "to": 1.0}]}]})
    RI.write_json(home / "job" / "job.json", {"entries": [{"name": "system", "owners": {"M05_base": "M05", "M07_base": "M07"}}]})
    contact = {"what": "system: M05_base/pusher_rod with item:I01.1", "kind": "contact", "module": "M05", "row": 4, "operation": "O04", "t": 12.0, "item": "I01.1",
               "a": "M05_base/pusher_rod", "b": "item:I01.1", "penetration_mm": 10.4, "force_n": 10.3, "first_s": 2.0, "last_s": 9.5, "deepest_s": 6.0, "why": "went 10.4 mm into each other"}
    move = {"what": "system: M07_base/lid to 1.0", "kind": "move", "module": "M07", "row": 5, "operation": "O05", "joint": "lid", "t": 21.0, "shortfall": 0.4,
            "touched": [{"body": "M05_base/base", "force_n": 3.0}], "why": "it went 0.6 for 1.0"}
    again = {"what": "system: M07_base/lid to 0.0", "kind": "move", "module": "M07", "row": 5, "operation": "O05", "joint": "lid", "t": 27.0, "why": "it went 0.2 for 1.0"}
    lost = {"what": "system: contact report", "kind": "contact_report", "why": "the contacts were not read all the way"}
    RI.write_json(home / "report.json", {"of": "v1", "current": True, "noise_mm": 1.0, "windows": [[10.0, 30.0]], "counts": {"failed": 4},
                                         "failed": [contact, move, again, lost], "skipped": [],
                                         "released": [{"id": "E01", "kind": "move", "what": "system: M05_base/lid to 1.0", "row": 3, "released": {"reason": "within its limit"}}]})
    RI.write_json(p / "system" / "verification.json", {"isaac": {"of": "v1", "current": True}, "problems": [
        {"id": "PB01", "key": "k1", "found_at": "isaac", "kind": "contact", "severity": "fail", "origin": "design", "rows": [4], "follows": [],
         "reason": "system: M05_base/pusher_rod with item:I01.1: went 10.4 mm into each other.", "elements": {"module": "M05", "operation": "O04", "item": "I01.1"},
         "back_to": {"stage": "cad", "module": "M05", "why": "the parts that meet are drawn in the CAD", "cause": "candidate"}, "fix": {"stage": "cad", "module": "M05", "text": "trace words"}},
        {"id": "PB02", "key": "k2", "found_at": "isaac", "kind": "drive", "severity": "fail", "origin": "design", "rows": [5], "follows": [],
         "reason": "system: M07_base/lid to 1.0: it went 0.6 for 1.0.", "elements": {"module": "M07", "joint": "lid", "operation": "O05"},
         "back_to": {"stage": "cad", "module": "M07", "cause": "candidate"}, "fix": {"stage": "cad", "module": "M07", "text": "trace words"}, "sent": [{"stage": "cad"}], "found_again": True},
        {"id": "PB03", "key": "k3", "found_at": "cad", "kind": "review_layout", "reason": "1 seats snug", "back_to": {"stage": "cad", "module": "M05"}}]})
    RI.write_json(home / "compare.json", {"of": {"system": "v1"}, "applicable": True, "operations": [
        {"id": "O03", "verdict": "yes"}, {"id": "O05", "text": "The press comes down.", "verdict": "no", "reason": "the press stays up", "sim_t_s": [21.5, 25.0], "real_t_s": [9.0]}]})
    return p


VIDEO.PATHS.CFG["ffmpeg"] = None
check("a second of the plan is played at a second of the run: a job cut out of the plan runs its windows one after the other",
      DG.run_s(12.0, [[10.0, 30.0]]) == 2.0 and DG.run_s(45.0, [[10.0, 30.0], [40.0, 50.0]]) == 25.0 and DG.run_s(5.0, [[10.0, 30.0]]) is None and DG.run_s(7.5, []) == 7.5)
p = project()
ev = DG.evidence(p)
F = {s["id"]: s for s in ev["findings"]}
check("the findings: the problems the run found, each with the rows of the report it stands for (named by its words, or of its row and module), and "
      "the operation the comparison does not find reproduced; the problem of an earlier stage and the released event are context",
      list(F) == ["PB01", "PB02", "CMP:O05"] and [x["kind"] for x in F["PB01"]["events"]] == ["contact"] and [x["t"] for x in F["PB02"]["events"]] == [21.0, 27.0]
      and F["CMP:O05"]["kind"] == "differs_from_reference" and F["CMP:O05"]["rows"] == [5]
      and [q["id"] for q in ev["context"]["problems"]] == ["PB03"] and ev["context"]["released"][0]["review"] == "within its limit"
      and [x["kind"] for x in ev["context"]["failed_rows_without_a_problem"]] == ["contact_report"], (list(F), ev["context"]))
check("a finding carries its rows of the batch, their operations with the evidence of the plan, the trace and what was sent for it",
      F["PB01"]["plan"][0]["n"] == 4 and F["PB01"]["operations"][0]["evidence"][0]["t_s"] == [4.0, 6.0] and F["PB01"]["trace"]["stage"] == "cad"
      and F["PB01"]["trace"]["words"] == "trace words" and F["PB02"]["trace"]["found_again"] is True and F["CMP:O05"]["trace"] is None, F["PB01"])
M = F["PB01"]["model"]["M05"]
check("and what the model says of the joints and the bodies in it: the joint its row moves with how far its values are to be trusted, the body of the "
      "run by the module the job gives its articulation, what the model left open or assumed, where the records are",
      [j["name"] for j in M["joints"]] == ["pusher"] and M["joints"][0]["values"]["effort"]["basis"] == "assumed" and M["bodies"]["pusher_rod"]["part_names"] == ["Pusher rod", "Rod tip"]
      and M["pending"] and M["assumptions"] and M["cad_record"].endswith("work/trace.json") and set(F["PB02"]["model"]) == {"M05", "M07"}
      and list(F["PB02"]["model"]["M05"]["bodies"]) == ["base"] and F["PB02"]["model"]["M05"]["joints"] == [], (M, F["PB02"]["model"]))
rows = {s["n"]: s for s in RI.read_json(p / "system" / "workflow.json")["steps"]}
check("the moments of a finding in the video: the start of its row, the moments its rows of the run name, the end of the row, in seconds of the run",
      DG.moments(F["PB01"], rows, [[10.0, 30.0]]) == [(0.0, "sim 0 s, row 4 starts"), (2.0, "sim 2 s"), (6.0, "sim 6 s"), (10.0, "sim 10 s, row 4 ends")]
      and [t for t, _ in DG.moments(F["CMP:O05"], rows, [[10.0, 30.0]])] == [10.0, 11.5, 15.0, 20.0], DG.moments(F["PB01"], rows, [[10.0, 30.0]]))
check("without ffmpeg or a video there are no frames and the evidence says so; a new design has no reference; the evidence is written to the folder of the run",
      ev["run"]["video"] is None and "ffmpeg" in ev["run"]["note"] and F["PB01"]["frames"] == {"sheet": None, "sim": [], "real": []} and ev["reference"] is None
      and (p / "system" / "diagnosis" / "v1" / "evidence.json").is_file() and ev["of"]["system"] == "v1" and len(ev["of"]["report"]) == 12, (ev["run"], ev["of"]))
W = RI.read_json(p / "system" / "diagnosis" / "v1" / "evidence.json")
check("as written, what several findings share stands once: the rows of the batch, the operations, and per module its records, what its model assumed and "
      "the joints and bodies the findings name; a list of numbers stands on one line",
      list(W["rows"]) == ["4", "5"] and list(W["operations"]) == ["O04", "O05"] and W["modules"]["M05"]["assumptions"] and "plan" not in W["findings"][0]
      and W["findings"][0]["operations"] == ["O04"] and W["findings"][0]["model"]["M05"] == {"joints": ["pusher"], "bodies": ["pusher_rod"]}
      and W["modules"]["M05"]["joints"]["pusher"]["limits"]["effort"] == 10.0 and list(W["modules"]["M05"]["bodies"]) == ["pusher_rod", "base"]
      and W["modules"]["M05"]["cad_given"] is False
      and '"t_s": [4.0, 6.0]' in (p / "system" / "diagnosis" / "v1" / "evidence.json").read_text(encoding="utf-8"), (W["modules"], W["findings"][0]))

I4 = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]


def shifted(y=0.0, z=0.0, lying=False):
    R = [[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]] if lying else [r[:3] for r in I4[:3]]
    return [[*R[0], 0.1], [*R[1], y], [*R[2], 0.2 + z], [0.0, 0.0, 0.0, 1.0]]


pm = project()
RI.write_json(pm / "system" / "isaac" / "results" / "system_timeline.json", {
    "t": [float(k) for k in range(11)], "joints": {"M05_base/pusher": {"type": "prismatic", "axis": [0.0, 1.0, 0.0]}, "M05_base/lid": {"type": "revolute", "axis": [1.0, 0.0, 0.0]}},
    "bodies": {"pusher_rod": "/World/M05_base/Physics/pusher_rod", "M07_base.Geometry.pusher_rod": "/World/M07_base/Geometry/pusher_rod",
               "table": "/World/M05_base/Physics/table", "cover": "/World/M05_cover/Geometry/cover"},
    "rel": {"M05_base/pusher": [shifted(y=0.001 * min(k, 8)) for k in range(11)]},
    "poses": {"pusher_rod": [shifted(y=0.001 * min(k, 8)) for k in range(11)], "M07_base.Geometry.pusher_rod": [shifted()] * 11,
              "table": [shifted()] * 11, "cover": [shifted(z=-0.001 * k) for k in range(11)],
              "item:I01.1": [shifted(z=-0.05 if 4 <= k <= 5 else 0.0, lying=k >= 4) for k in range(11)]}})
RI.write_json(pm / "system" / "scene.json", {"seats": {"S07": {"module": "M05", "body": "table"}}})
wf = RI.read_json(pm / "system" / "workflow.json")
wf["steps"][1].update(from_seat="S07.1", to_seat="S07.1")
wf["tracks"] = {"I01.1": [{"t": 0.0, "on": {"world": True}, "pose": shifted(z=0.003), "rel": shifted(z=0.003)},
                          {"t": 10.0, "on": {"module": "M05", "body": "pusher_rod"}, "pose": shifted(), "rel": I4},
                          {"t": 18.0, "on": {"module": "M05", "body": "table"}, "pose": shifted(y=0.008), "rel": I4}]}
RI.write_json(pm / "system" / "workflow.json", wf)
rp = RI.read_json(pm / "system" / "isaac" / "report.json")
rp["failed"][0] = {**rp["failed"][0], "kind": "loose_part", "articulation": "M05_cover"}
RI.write_json(pm / "system" / "isaac" / "report.json", rp)
RI.write_json(pm / "system" / "isaac" / "job" / "job.json", {"entries": [{"name": "system", "owners": {"M05_base": "M05", "M07_base": "M07", "M05_cover": "M05"}}]})
mo = {s["id"]: s for s in DG.evidence(pm)["findings"]}["PB01"]["motion"]
check("with the runner's record of every frame a finding says how its joints, bodies and items moved: at its moments, and where each stood farthest from its "
      "place in between; a body is taken by the module the job gives its articulation; the body a seat of its rows is on and a loose part it names belong to it",
      mo["joints"] == {"M05 pusher": [{"t_s": t, "travel": v, "unit": "mm"} for t, v in ((0.0, 0.0), (2.0, 2.0), (6.0, 6.0), (8.0, 8.0), (10.0, 8.0))]}
      and list(mo["bodies"]) == ["M05 pusher_rod", "M05 table", "M05 cover (loose)"] and mo["bodies"]["M05 cover (loose)"][-1]["moved_mm"] == 10.0
      and {k: mo["items"]["I01.1"][2][k] for k in ("t_s", "at_m", "moved_mm", "tilt_deg")} == {"t_s": 4.0, "at_m": [0.1, 0.0, 0.15], "moved_mm": 50.0, "tilt_deg": 90.0}
      and mo["items"]["I01.1"][1]["tilt_deg"] == 0.0, mo)
check("and the frame where the item was farthest from where the plan has it is among them", [x["t_s"] for x in mo["items"]["I01.1"]] == [0.0, 2.0, 4.0, 5.0, 6.0, 10.0], mo["items"])
it = {x["t_s"]: x for x in mo["items"]["I01.1"]}
check("an item also says how far it is from where the plan has it on what carries it then: the plan sets it on the rod, which carries it 2 mm in two seconds "
      "while the item stays behind; at 4 s it has dropped and lies on its side; from 8 s the plan has it on the table, where it should be 8 mm along",
      (it[0.0]["off_plan_mm"], it[0.0]["plan_on"]) == (0.0, "M05 pusher_rod") and it[2.0]["off_plan_mm"] == 2.0 and it[4.0]["off_plan_mm"] == 50.16
      and it[4.0]["off_plan_tilt_deg"] == 90.0 and (it[10.0]["off_plan_mm"], it[10.0]["plan_on"]) == (8.0, "M05 table")
      and DG.plan_s(2.0, [[10.0, 30.0]]) == 12.0 and DG.plan_s(25.0, [[10.0, 30.0], [40.0, 50.0]]) == 45.0 and DG.plan_s(7.5, []) == 7.5, it)
T0 = {"t": [0.0, 1.0], "poses": {}, "bodies": {}}
check("an item the plan leaves where it stands (on nothing that moves) is held against that place in the space",
      DG.planned(T0, [{"t": 0.0, "on": {"world": True}, "pose": shifted(z=0.003)}], {}, [])(1) == (shifted(z=0.003), "the world")
      and DG.planned(T0, [], {}, []) is None and DG.planned(T0, [{"t": 0.0, "on": {"module": "M09", "body": "none"}, "pose": I4}], {}, [])(0) is None)
tl = RI.read_json(pm / "system" / "isaac" / "results" / "system_timeline.json")
RI.write_json(pm / "system" / "isaac" / "results" / "system_timeline.json", {**tl, "rest": 1.0, "t": [k + 1.0 for k in range(11)]})
evl, seen, frame_at = DG.evidence(pm), [], VIDEO.frame_at
VIDEO.frame_at = lambda video, t, out, width=0: bool(seen.append(t))
try:
    DG.shots(pm, pm / "system" / "diagnosis" / "v1", evl["findings"][0], Path("run.mp4"), None, rows, [[10.0, 30.0]], [], 1.0)
finally:
    VIDEO.frame_at = frame_at
RI.write_json(pm / "system" / "isaac" / "results" / "system_timeline.json", tl)
RI.write_json(pm / "system" / "isaac" / "results" / "motion_report.json", {"entries": {"system": {"transfer": {"rest_s": 0.5}}}})
check("the recording begins before the plan (the runner lets the scene rest first): the frame record is read in the seconds of the report, and a frame "
      "of the video is taken that much later; without the record the runner's report says how long",
      evl["run"]["lead_s"] == 1.0 and evl["findings"][0]["motion"] == mo and seen == [1.0, 3.0, 7.0, 11.0] and DG.lead_s(pm / "system" / "isaac", None) == 0.5
      and DG.lead_s(pm / "system" / "isaac", {"rest": 2}) == 2.0 and DG.lead_s(pm / "nowhere", None) == 0.0, (evl["run"], seen))
(pm / "system" / "isaac" / "results" / "motion_report.json").unlink()
check("without that record a finding has no motion, and the prompt does not speak of it", F["PB01"]["motion"] is None and "`motion`" not in DG.PROMPT.format(
    about="", evidence="e", real="", task="", cap=1, findings="", answers="", files="", motion="", **DG.stage_words()))

from PIL import Image  # noqa: E402


def fake_ffmpeg(cmd, timeout=0):
    cmd = [str(x) for x in cmd]
    if "-vf" in cmd and cmd[cmd.index("-vf") + 1].startswith("fps="):
        for k in range(3):
            Image.new("RGB", (64, 36), (k * 60, 80, 120)).save(cmd[-1] % (k + 1))
        return subprocess.CompletedProcess(cmd, 0, "", "")
    if "-frames:v" in cmd:
        Image.new("RGB", (64, 36), (200, 100, 50)).save(cmd[-1])
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return subprocess.CompletedProcess(cmd, 1, "", "Input #0\n  Duration: 00:00:20.00, start: 0.0\n")


pt = project("twin")
(pt / "input" / "files").mkdir(parents=True)
(pt / "input" / "files" / "device.mp4").write_bytes(b"real")
(pt / "input" / "files" / "front.jpg").write_bytes(b"jpg")
(pt / "input" / "workflow.md").write_text("A rod holds the vial while the table shakes.", encoding="utf-8")
(pt / "system" / "isaac" / "results" / "system.mp4").write_bytes(b"sim")
VIDEO.PATHS.CFG["ffmpeg"], real_run = Path(tempfile.gettempdir()) / "ffmpeg.exe", VIDEO.run
VIDEO.run = fake_ffmpeg
try:
    VIDEO.frames(pt / "input" / "files" / "device.mp4", pt / "input" / "video")
    evt = DG.evidence(pt)
finally:
    VIDEO.run = real_run
    VIDEO.PATHS.CFG["ffmpeg"] = None
Ft = {s["id"]: s for s in evt["findings"]}
fr = Ft["PB01"]["frames"]
check("with the videos: per finding the single frames of the simulation at its moments and of the real video at the seconds the plan took the operation "
      "from and on to where the next operation begins, one contact sheet of both, and the whole simulation video as contact sheets",
      [x["t_s"] for x in fr["sim"]] == [0.0, 2.0, 6.0, 10.0] and [x["t_s"] for x in fr["real"]] == [4.0, 5.0, 6.0, 7.5, 9.0] and (pt / fr["sheet"]).is_file()
      and [x["t_s"] for x in Ft["PB02"]["frames"]["real"]] == [9.0]
      and all((pt / x["file"]).is_file() for x in fr["sim"] + fr["real"]) and evt["run"]["video"] == "system/isaac/results/system.mp4"
      and evt["run"]["overview"]["sheets"] and (pt / evt["run"]["overview"]["sheets"][0]).is_file(), (fr, evt["run"]))
O = [{"id": "A", "evidence": [{"kind": "video", "t_s": [10, 12]}, {"kind": "video", "t_s": [20, 22]}]}, {"id": "B"}, {"id": "C", "evidence": [{"kind": "video", "t_s": 11.0}]},
     {"id": "D", "evidence": [{"kind": "video", "t_s": 30.0}]}]
check("the seconds of the real video: a step lasts until the next operation the plan saw begins; none past an operation that begins earlier, none for an "
      "operation the plan did not see, and at most the frames of one sheet, the first operation first",
      DG.real_times([O[0]], O) == [10.0, 11.0, 12.0, 20.0, 21.0, 22.0] and DG.real_times([O[2]], O) == [11.0, 20.5, 30.0] and DG.real_times([O[1]], O) == []
      and DG.real_times([O[3]], O) == [30.0] and DG.real_times([O[2], O[0]], O) == [11.0, 20.5, 30.0, 10.0, 12.0, 20.0, 21.0, 22.0],
      [DG.real_times([o], O) for o in O])
check("an existing device: what the person gave of it is the reference (description, the frames of its video, photos)",
      evt["reference"]["description"] == "input/workflow.md" and evt["reference"]["video"]["file"] == "input/files/device.mp4"
      and evt["reference"]["video"]["sheets"] and evt["reference"]["pictures"] == ["input/files/front.jpg"], evt["reference"])

mods = {m["id"]: m for m in RI.read_json(p / "project.json")["modules"]}
rep_file = "modules/M05_station/opus/result/package/report.json"
E = DG.parse(p, json.dumps({"entries": [
    {"findings": ["PB01", "k2"], "title": "The pusher goes through the vial", "what": {"text": "At row 4 the rod enters the vial.", "frames": ["system/isaac/report.json", "nowhere.jpg"]},
     "cause": {"origin": "design", "stage": "cad", "module": "M05", "certainty": "confirmed", "why": "the target is past the wall",
               "evidence": [{"file": rep_file, "says": "upper 0.01"}, {"file": "../outside.json", "says": "x"}]},
     "request": "Shorten the stroke of the pusher", "questions": [{"text": "How far does the real rod travel?", "why": "the target follows from it"}, {"why": "no text"}]},
    {"findings": ["PB01", "CMP:O05"], "cause": {"origin": "tool", "tool": "planner", "certainty": "confirmed", "why": "the path", "evidence": [{"file": rep_file, "says": "y"}]},
     "request": "Change the CAD"}]}), ev, mods, {"M07"})
check("one entry per cause: a finding is named by its id or its key and belongs to the first entry that names it; the entry keeps the problems of the trace, "
      "the rows, the frames that are files of the project, and whether the trace named the same stage",
      [e["findings"] for e in E] == [["PB01", "PB02"], ["CMP:O05"]] and E[0]["problems"] == ["k1", "k2"] and E[0]["what"]["rows"] == [4, 5]
      and E[0]["what"]["frames"] == ["system/isaac/report.json"] and [t["agrees"] for t in E[0]["trace"]] == [True, False] and E[0]["id"] == "D01", E)
check("a cause is confirmed with a file of the project that shows it; the request goes to the command of its stage, closed as the stage agents read it; "
      "a question needs its words and gets an id",
      E[0]["cause"]["certainty"] == "confirmed" and E[0]["cause"]["evidence"] == [{"file": rep_file, "says": "upper 0.01"}]
      and E[0]["request"] == {"stage": "cad", "module": "M05", "args": ["--reply"], "text": "Shorten the stroke of the pusher." + DG.CLOSE}
      and E[0]["questions"] == [{"id": "D01.Q1", "text": "How far does the real rod travel?", "why": "the target follows from it"}], E[0])
check("a cause in the tools is never sent to a design agent, whatever the session wrote",
      E[1]["cause"]["origin"] == "tool" and E[1]["cause"]["tool"] == "planner" and E[1]["request"] is None and "tools" in E[1]["no_request"], E[1])
E2 = DG.parse(p, json.dumps({"entries": [
    {"findings": ["PB01"], "cause": {"origin": "design", "stage": "cad", "module": "M05", "certainty": "confirmed", "evidence": [{"file": "missing.json", "says": "x"}]}, "request": "Do it!"},
    {"findings": ["PB02"], "cause": {"origin": "design", "stage": "cad", "module": "M07", "certainty": "candidate"}, "request": "Raise the drive."},
    {"findings": ["CMP:O05"], "cause": {"origin": "design", "stage": "cad", "module": "M99"}, "request": "Draw it."}]}), ev, mods, {"M07"})
check("confirmed without a file that is there is a candidate, and the request says so first; the CAD of a given device takes its change in stage 3; a "
      "module the design does not have gets no request",
      E2[0]["cause"]["certainty"] == "candidate" and E2[0]["request"]["text"] == DG.CANDIDATE + "Do it!" + DG.CLOSE
      and (E2[1]["request"]["stage"], E2[1]["request"]["module"]) == ("sim", "M07") and E2[2]["request"] is None and "no module" in E2[2]["no_request"]
      and E2[2]["cause"]["module"] is None, E2)
E3 = DG.parse(p, 'no json', ev, mods, set()) + DG.parse(p, json.dumps({"entries": [{"findings": ["PB02"], "cause": {"origin": "design", "stage": "wiring"}, "request": "x"},
                                                                                     {"findings": ["PB77"]}, "junk"]}), ev, mods, set())
check("every finding is in exactly one entry: one the answer leaves out is listed as not diagnosed; a stage the flow does not have makes the cause unknown",
      [e["findings"] for e in E3] == [["PB01"], ["PB02"], ["CMP:O05"], ["PB02"], ["PB01"], ["CMP:O05"]] and all(e.get("not_diagnosed") for e in E3[:3] + E3[4:])
      and E3[3]["cause"]["origin"] == "unknown" and E3[3]["request"] is None and "not_diagnosed" not in E3[3], E3)

good = {"entries": [{"findings": ["PB01"], "title": "Pusher", "what": {"text": "The rod enters the vial."},
                     "cause": {"origin": "design", "stage": "cad", "module": "M05", "certainty": "confirmed", "why": "w", "evidence": [{"file": rep_file, "says": "s"}]},
                     "request": "Shorten the stroke.", "questions": [{"text": "How far?", "why": "target"}]},
                    {"findings": ["PB02", "CMP:O05"], "title": "Press", "cause": {"origin": "tool", "tool": "physics", "why": "w"}}]}
REV._ask = fake(good)
logs = []
doc = DG.run(p, "opus", logs.append)
home = p / "system" / "diagnosis" / "v1"
check("a run: one session of the project's model with the cost cap and no time limit; the prompt names the evidence and every finding and no case; the "
      "diagnosis, its page and the record of the session are written",
      len(asked) == 1 and asked[0]["cap"] == DG.CAP_USD and "system/diagnosis/v1/evidence.json" in asked[0]["prompt"] and "- PB01 (contact, rows 4)" in asked[0]["prompt"]
      and "- CMP:O05" in asked[0]["prompt"] and "there is no real device" in asked[0]["prompt"] and doc["cost_usd"] == 1.25 and doc["tools"] == ["D02"] and doc["questions"] == 1
      and RI.read_json(home / "diagnosis.json")["entries"][0]["request"]["stage"] == "cad" and "## D01 Pusher" in (home / "diagnosis.md").read_text(encoding="utf-8")
      and RI.read_json(home / "session_1.json")["answer"] and "2 entries for 3 findings" in logs[-1], (asked, logs))
st = DG.state(p)
check("the state for project.json: the file, the counts, and current while the report is the one it was made from",
      st["file"] == "system/diagnosis/v1/diagnosis.json" and st["current"] and (st["entries"], st["requests"], st["tools"], st["questions"]) == (2, 1, 1, 1), st)
check("the person's answers are kept by question, with who gave them; an unknown question is not taken",
      DG.answer(p, {"D01.Q1": "9 mm", "D09.Q1": "x", "D01.Q2": ""}, "person") == ["D01.Q1"]
      and RI.read_json(home / "answers.json")["answers"][0] | {"time": 0} == {"question": "D01.Q1", "asked": "How far?", "text": "9 mm", "by": "person", "time": 0})
draft = doc["entries"][0]["request"]["text"]
check("what was sent stands to the draft: as drafted when the request is in the words (alone, with the facts the person gave, or among others), else edited",
      DG.sent(p, "D01", draft) == {"of": "v1", "entries": {"D01": "as_drafted"}}
      and DG.sent(p, "D01", draft + "\n\n" + DG.FACTS + "\n- How far? 9 mm") == {"of": "v1", "entries": {"D01": "as_drafted"}, "answers": True}
      and DG.sent(p, "D01+D02+D07", "1. Problem PB01: " + draft.replace("stroke", "travel")) == {"of": "v1", "entries": {"D01": "edited", "D02": "edited"}}, DG.sent(p, "D01", draft))
(p / "_old").mkdir(exist_ok=True)
os.rename(p / "system", p / "_old" / "system_20260101T000000")
moved = DG.sent(p, "D01", draft), DG.diagnosed(p).name
(p / "system").mkdir()
empty = DG.sent(p, "D01", draft)
(p / "system").rmdir()
os.rename(p / "_old" / "system_20260101T000000", p / "system")
check("a change sent after an acceptance of the concept moved the system aside still stands to the diagnosis it answers: the run diagnosed "
      "last is read, also once a new system without a run is there; with the system in place nothing changes",
      moved == ({"of": "v1", "entries": {"D01": "as_drafted"}}, "system_20260101T000000") and empty == moved[0]
      and DG.diagnosed(p) == p / "system" and DG.sent(p, "D01", draft) == {"of": "v1", "entries": {"D01": "as_drafted"}}, (moved, empty))
doc2 = DG.run(p, "opus", logs.append)
check("the diagnosis made again reads the answers, and the one before is kept under its number",
      "The person answered: 9 mm" in asked[-1]["prompt"] and doc2["answers"] == ["D01.Q1"] and (home / "diagnosis_1.json").is_file() and doc2["session"] == "session_2.json")
REV._ask = fake(good, cost=None)
os.environ["SHAPE_REVIEW"] = "off"
n = len(asked)
off = DG.run(project(), "opus", logs.append)
os.environ["SHAPE_REVIEW"] = "on"
check("with the review agents off no session runs: every finding is listed as not diagnosed and the diagnosis says why",
      len(asked) == n and "SHAPE_REVIEW" in off["error"] and all(e.get("not_diagnosed") for e in off["entries"]) and len(off["entries"]) == 3, off)
pe = project()
RI.write_json(pe / "system" / "isaac" / "report.json", {"of": "v1", "current": True, "failed": [], "released": []})
RI.write_json(pe / "system" / "isaac" / "compare.json", {})
RI.write_json(pe / "system" / "verification.json", {"isaac": {"of": "v1", "current": True}, "problems": []})
check("a run without a failure is not diagnosed", DG.run(pe, "opus", logs.append) is None and len(asked) == n and not (pe / "system" / "diagnosis").exists())
ps = project()
RI.write_json(ps / "system" / "verification.json", {"isaac": {"of": "v0", "current": True}, "problems": []})
check("a run the verification has not traced: every failed row is a finding of its own",
      [s["id"] for s in DG.evidence(ps)["findings"]] == ["R01", "R02", "R03", "R04", "CMP:O05"])

A = dict(reply=None, dismiss=None, note=None, by=None, problem=None, diagnosis=None)
FLOW.status = lambda q: {"stages": {"system": {"isaac": {"status": "failed", "stale": False, "report": "system/isaac/report.json", "diagnosis": DG.state(q)}}}}
FLOW.facts = lambda q: {"model": "opus"}
rc = FLOW.diagnose(p, argparse.Namespace(**A))
check("diagnose: the diagnosis is made again", rc == 0 and RI.read_json(home / "diagnosis.json")["session"] == "session_3.json" and (home / "diagnosis_2.json").is_file())
FLOW.diagnose(p, argparse.Namespace(**{**A, "reply": json.dumps({"D01.Q1": "8 mm"})}))
FLOW.diagnose(p, argparse.Namespace(**{**A, "dismiss": "D02", "note": "an artifact", "problem": "k2"}))
FLOW.decide(p, "cad", "M05", "reply", argparse.Namespace(**{**A, "reply": draft, "diagnosis": "D01", "problem": "k1"}))
FLOW.decide(p, "cad", "M05", "accept", argparse.Namespace(**{**A, "reply": draft, "diagnosis": "D01"}))
D = [json.loads(x) for x in (p / "decisions.jsonl").read_text(encoding="utf-8").splitlines()]
check("the person's choices are decisions of the person: an answer, an entry set aside, and a request sent with the entry it comes from and whether it went as "
      "drafted; the diagnosis itself is no decision",
      [(x["action"], x["by"]) for x in D] == [("diagnosis_answer", "person"), ("diagnosis_dismiss", "person"), ("reply", "person"), ("accept", "person")]
      and D[0]["diagnosis"] == {"of": "v1", "questions": ["D01.Q1"]} and D[1]["diagnosis"] == {"of": "v1", "entries": ["D02"]} and D[1]["note"] == "an artifact"
      and D[1]["problem"] == "k2" and D[2]["diagnosis"] == {"of": "v1", "entries": {"D01": "as_drafted"}} and D[2]["problem"] == "k1" and "diagnosis" not in D[3], D)


def refused(**kw):
    try:
        FLOW.diagnose(p, argparse.Namespace(**{**A, **kw}))
    except SystemExit as e:
        return str(e.code)
    return ""


check("an entry the diagnosis does not have, or answers that are not answers to its questions, are refused",
      "no entry D09" in refused(dismiss="D09") and "as JSON" in refused(reply="the rod travels 9 mm") and "as JSON" in refused(reply='{"D09.Q1": "x"}'))
RI.write_json(p / "system" / "isaac" / "report.json", {"of": "v1", "current": True, "failed": [], "released": []})
check("a diagnosis of another report than the one that lies there is not current, and takes no choice", DG.state(p)["current"] is False and "no diagnosis of this run" in refused(dismiss="D01"))
REV._ask = fake(good)
n = len(asked)
pa = project()
check("after a run the diagnosis is made by itself once per report, and not while the review agents are off",
      FLOW.diagnosis_run(pa, "opus")["entries"] and FLOW.diagnosis_run(pa, "opus") is None and len(asked) == n + 1)
print(json.dumps({"passed": None if not ok else "all"}))
sys.exit(0 if ok else 1)
