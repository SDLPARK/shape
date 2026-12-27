import os as _os; _os.environ.setdefault("SHAPE_REVIEW", "off"); _os.environ.setdefault("SHAPE_KEPT", "off")
import importlib.util
import shutil
import sys
import tempfile
import types
from pathlib import Path

import numpy as np

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import run as FLOW  # noqa: E402
import system as SY  # noqa: E402

RI = FLOW.RI
spec = importlib.util.spec_from_file_location("isaac_motion", SY.RUNNER)
IM = importlib.util.module_from_spec(spec)
spec.loader.exec_module(IM)
TMP = Path(tempfile.mkdtemp(prefix="cadtwin_trace_")).resolve()
RUN = SY.code_version(SY.RUNNER)
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def project(name, job, got):
    p = TMP / name
    for d in ("job", "results"):
        (p / "system" / "isaac" / d).mkdir(parents=True, exist_ok=True)
    RI.write_json(p / "system" / "isaac" / "job" / "job.json", job)
    RI.write_json(p / "system" / "isaac" / "results" / "motion_report.json", {"status": "complete", "runner": RUN, **got})
    return p


D = {"requirements": [{"id": "R01", "text": "the batch runs", "group": "workflow"}],
     "modules": [{"id": "M03", "name": "dose", "title": "Dosing"}, {"id": "M04", "name": "shake", "title": "Shaker"}],
     "operations": [{"id": "O01", "text": "dose", "by": "M03", "step": 1}, {"id": "O02", "text": "shake", "by": "M04", "step": 2}],
     "workflow": [{"n": 1, "requirement": "R01"}, {"n": 2, "requirement": "R01"}]}
LINKS = {"index": {"rows": {}, "bodies": {}, "joints": {}}, "requirements": []}
STEPS = [{"n": 1, "operation": "O01", "module": "M03", "start_s": 0.0, "seconds": 10.0, "state": "shown"},
         {"n": 2, "operation": "O02", "module": "M04", "start_s": 10.0, "seconds": 10.0, "state": "shown"}]


def probs(p, rep, checks=(), steps=STEPS, d=D):
    return SY.problems(p, d, list(checks), steps, LINKS, rep, {}, [], SY.REQ.digest)


mim = {"urdf": "base", "joint": "chain", "leader": "slide", "by": "job", "expected": 0.07, "moved": 0.01, "ok": False, "why": "it went +0.01 m for +0.07"}
JOB = {"of": {"system": "v1", "job": "j1"}, "entries": [
    {"name": "M03__module", "model": "M03", "variant": "module", "urdfs": [{"name": "base"}], "owners": {"base": "M03"}},
    {"name": "M04__module", "model": "M04", "variant": "module", "urdfs": [{"name": "base"}], "owners": {"base": "M04"}},
    {"name": "system", "urdfs": [{"name": "M03_base"}, {"name": "M04_base"}], "owners": {"M03_base": "M03", "M04_base": "M04"}}]}
late = {"urdf": "M04_base", "joint": "lid", "from": 0.0, "to": 0.1, "reached": False, "ok": None, "event": True, "why": "it went +0.08 m for +0.1"}
GOT = {"of": {"system": "v1", "job": "j1"}, "entries": {
    "M03__module": {"status": "complete", "drives": {"mimic": [mim]}}, "M04__module": {"status": "complete", "drives": {"mimic": [mim]}},
    "system": {"status": "complete", "drives": {"moves": [late]}}}}
p = project("old_job", JOB, GOT)
rep = SY.report(p, "v1")
who = [(x["entry"], x["articulation"], x["module"]) for x in rep["failed"]]
check("report: two modules whose articulation has the same name `base` are told apart by the entry of the job, in a run of one module and "
      "in the batch; no row names a module `base`",
      rep["current"] and who == [("M03__module", "base", "M03"), ("M04__module", "base", "M04"), ("system", "M04_base", "M04")]
      and not any(x.get("unmapped") for x in rep["failed"]), who)
check("report: a row goes by the runner's `ok` alone: a failed coupling (ok False) is a failure, a move that stopped short (ok None, an event) is flagged and, "
      "with the review off, counts as failed with that said; both numbers are kept",
      [x["kind"] for x in rep["events"]] == ["move"] and rep["events"][0]["id"] == "E01" and rep["events"][0]["review"]["verdict"] is None
      and rep["counts"] == {"ran": 3, "skipped": 0, "events": 1, "released": 0, "failed": 3, "hard_failures": 2} and rep["released"] == []
      and next(x for x in rep["ran"] if "joint moves" in x["what"])["result"].startswith("0 reached"), (rep["counts"], rep["events"]))
P = probs(p, rep)
check("problems: each of them goes back to the CAD of its own module, which the design has",
      sorted((q["back_to"]["stage"], q["back_to"]["module"], q["fix"]["module"]) for q in P) == [("cad", "M03", "M03"), ("cad", "M04", "M04"), ("cad", "M04", "M04")]
      and all(q["back_to"]["cause"] == "candidate" and q["origin"] == "design" for q in P), P)
new = {**GOT, "entries": {k: {**v, "owners": {"base": k[:3]} if k != "system" else {"M03_base": "M03", "M04_base": "M04"}} for k, v in GOT["entries"].items()}}
p = project("new_runner", {"of": {"system": "v1", "job": "j1"}, "entries": [{"name": n} for n in GOT["entries"]]}, new)
check("report: a result that carries `owners` (the runner copies them from its job) is mapped by them alone",
      [x["module"] for x in SY.report(p, "v1")["failed"]] == ["M03", "M04", "M04"])
p = project("job_gone", {"of": {"system": "v1", "job": "j2"}, "entries": [{"name": "system"}]}, GOT)
rep = SY.report(p, "v1")
P = probs(p, rep)
check("report: the result of an earlier tool whose job is no longer in the project cannot be mapped: its rows are unmapped, with no module",
      rep["current"] is False and all(x["module"] is None and x["unmapped"] for x in rep["failed"]) and len(rep["failed"]) == 3, rep["failed"])
check("problems: an unmapped row is listed with what it found, sends no command and names no stage; it is a matter of the tools",
      len(P) == 3 and all(q["kind"] == "unmapped" and q["fix"] is None and q["back_to"]["stage"] is None and q["origin"] == "tool"
                          and "Run the job again" in q["no_fix"] and "module" not in q["elements"] for q in P), P)
rep = {"failed": [{"what": "system: M09_base/lid to 0.1", "kind": "move", "module": "M09", "joint": "lid", "why": "short"}]}
P = probs(p, rep, checks=[{"id": "S01", "check": "moving_clear", "status": "fail", "modules": ["M77"], "reason": "a part meets another"},
                          {"id": "S02", "check": "seat_room", "status": "fail", "modules": [], "reason": "narrow", "select": {"seat": "S1", "item": "I01"}}])
check("problems: a finding that names a module the design does not have gets no command either, from the simulator or from a check",
      len(P) == 3 and all(q["fix"] is None and q["back_to"]["stage"] is None and q["no_fix"] for q in P)
      and sorted(q["kind"] for q in P) == ["moving_clear", "seat_room", "unmapped"], P)

gap_ = {"check": "tool_on_flange", "status": "fail", "modules": ["M03"], "reason": "the gripper does not touch the arm", "select": {"module": "M03"}, "gap_mm": 7.6}
P = probs(p, {}, checks=[{**gap_, "id": "S01"}]) + probs(p, {}, checks=[{**gap_, "id": "S01", "gripper": "M04"}])
check("problems: a gap between an arm and a gripper of the list is a matter of the files that describe them, with no change of the design; one "
      "before the person's own gripper goes to the CAD of that gripper",
      [(q["kind"], q["back_to"]["stage"], q["back_to"]["module"], q["fix"] is None, bool(q["no_fix"])) for q in P]
      == [("tool_on_flange", None, None, True, True), ("tool_on_flange", "cad", "M04", False, False)], P)

wide = {"id": "S01", "check": "tool_opening", "status": "fail", "modules": ["M03", "M04"], "reason": "the hand opens 0 to 40 mm. Does not fit: I01 (55 mm)",
        "select": {"module": "M03"}, "gripper": "M04"}
P = probs(p, {}, checks=[wide])
check("problems: an item that is wider than the gripper opens goes back to the concept, which chooses what is gripped and how, with the CAD of the "
      "person's own gripper as the other way", len(P) == 1 and P[0]["back_to"]["stage"] == "concept" and P[0]["fix"]["stage"] == "concept"
      and [(x["stage"], x["module"]) for x in P[0]["also"]] == [("cad", "M04")], P)


def gone(item, t, row=None, kind="expect", **kv):
    return {"what": f"system: row {row}: {item} after it is set down", "kind": kind, "item": item, "t": t, "row": row, "why": "9 mm from its place", **kv}


def items(rep):
    return sorted((q["at_s"], q["elements"]["item"], q["kind"], len(q["follows"])) for q in probs(p, rep) if q["found_at"] == "isaac")


three = items({"failed": [gone("I03.1", 50.0, kind="hold", at="grip"), gone("I01.1", 10.0, 1), gone("I02.1", 30.0, 2)], "ran": []})
check("problems: three different items that fail in one run are three problems, each traced by itself: none is filed under the one that "
      "failed first", three == [(10.0, "I01.1", "set_down", 0), (30.0, "I02.1", "set_down", 0), (50.0, "I03.1", "grip", 0)], three)
same = items({"failed": [gone("I01.1", 10.0, 1), gone("I01.1", 14.0, kind="hold", at="grip"), gone("I01.1", 18.0, kind="attach")], "ran": []})
check("problems: what fails with the same item afterwards, before a row about it passes again, follows from the first", same == [(10.0, "I01.1", "set_down", 2)], same)
again = items({"failed": [gone("I01.1", 10.0, 1), gone("I01.1", 40.0, 2)], "ran": [{"kind": "hold", "item": "I01.1", "t": 25.0, "result": "carried"}]})
check("problems: the same item that fails again after a row about it passed is a new problem, not a consequence",
      again == [(10.0, "I01.1", "set_down", 0), (40.0, "I01.1", "set_down", 0)], again)
rider = items({"failed": [gone("I01.1", 10.0, 1), gone("I02.1", 11.0, 2), gone("I05.1", 12.0, kind="attach", **{"with": "I01.1"})], "ran": []})
check("problems: an item that goes with the one that failed follows from it (a reason); another item that merely fails later does not (an order in time)",
      rider == [(10.0, "I01.1", "set_down", 1), (11.0, "I02.1", "set_down", 0)], rider)
NOTE = {"closes_on": [{"item": "I04.1", "wide_mm": 29.0, "over_mm": 14.0}], "item_wide_mm": 28.0, "of_mm": 30.0}
held = [{**STEPS[0], "item": "I03.1", "arm": {"grip": "top", "turn_deg": 0, "path": "straight", **x}} for x in ({"pads": NOTE}, {})]
said = [next(q["reason"] for q in probs(p, {"failed": [gone("I03.1", 5.0, 1, kind="hold", at="grip")], "ran": []}, steps=[s, STEPS[1]]) if q["kind"] == "grip")
        for s in held]
check("problems: a grip that fails in the run carries what the plan saw of the pad faces at that row (something wider than the item stands on "
      "it between them); a row whose plan saw nothing says nothing of the kind",
      "The plan of this row says of the grip: the pad faces close on I04.1 (29 mm wide, 14 of their 30 mm)" in said[0]
      and "The plan of this row" not in said[1], said)
ON = {"id": "S07", "check": "grip_on_rider", "modules": [], "reason": "rows 1, 4: the gripper takes I03 (28 mm wide where it closes) with I04 on it on "
      "seat S30; 14 of the 30 mm of its pad faces lie at the height of I04, which is wider (29 mm): the pad faces close on I04, not on I03.",
      "scope": "poses", "checked": 2, "select": {"row": 1, "t": 3.0, "module": None, "body": None, "item": "I03.1"}, "at_m": None, "rider": "I04", "seat": "S30"}
on = [q for q in probs(p, {}, checks=[{**ON, "status": s} for s in ("fail", "pass")], steps=held) if q["kind"] == "grip_on_rider"]
check("problems: pad faces that close on something wider that stands on the item go back to the concept as one problem, with the seat where "
      "`locked` would say that the two are one; the same check passed (the design says locked) is no problem",
      len(on) == 1 and on[0]["found_at"] == "system" and on[0]["fix"]["stage"] == "concept" and on[0]["checks"] == ["S07"]
      and "`locked` on seat S30" in on[0]["fix"]["text"] and "hold I03 below it" in on[0]["fix"]["text"] and on[0]["back_to"]["cause"] == "confirmed", on)

def turn(to=3.0, of=30.0):
    return {"n": 1, "step": 1, "operation": "O01", "module": "M03", "state": "shown", "start_s": 0.0, "seconds": 20.0,
            "moves": [{"module": "M03", "joint": "stir", "from": 0.0, "to": to, **({"turn_of": of} if of else {}), "start_s": 0.0, "seconds": 20.0}]}


check("replay: a row whose long turn is shown in part knows the whole turn and how long it lasts",
      SY.cut_turns(turn()) == [{"module": "M03", "joint": "stir", "shown": 3.0, "whole": 30.0, "shown_s": 20.0, "whole_s": 200.0}]
      and SY.whole_seconds(turn()) == 200.0 and SY.whole_seconds(turn(of=None)) == 20.0 and SY.cut_turns(turn(of=None)) == [], SY.cut_turns(turn()))
CT = FLOW.concept_tool()
D7 = {"requirements": [{"id": "R01", "text": "stir the powder", "group": "workflow", "level": "must", "rev": 1, "limit": 100, "unit": "s",
                        "verify": {"by": "replay", "at": "isaac", "checks": ["replay", "time", "run"], "sense": "at_most", "operations": ["O01"]}}],
      "modules": [{"id": "M03", "name": "dose", "kind": "new", "requirements": ["R01"]}],
      "operations": [{"id": "O01", "kind": "act", "text": "stir", "module": "M03", "by": "M03", "step": 1}], "workflow": [{"n": 1, "requirement": "R01"}]}
CT.bind(D7)
DOC7 = {"model": "opus", "stages": {"concept": {"version": "c1"}}, "modules": [{"id": "M03", "folder": None, "cad": None, "sim": None}]}
p7 = TMP / "p7"
(p7 / "system" / "isaac").mkdir(parents=True)
PASSED = {"what": "system: row 1: I01.1 after it is set down", "kind": "expect", "row": 1, "item": "I01.1", "level": "dynamic", "result": "0.1 mm"}


def judged(steps, rep=None, write=False):
    if rep is None:
        (p7 / "system" / "isaac" / "report.json").unlink(missing_ok=True)
    else:
        RI.write_json(p7 / "system" / "isaac" / "report.json", {"of": "v1", "current": True, "ran": [PASSED], "skipped": [], "failed": [], **rep})
    r = SY.verification(p7, D7, DOC7, [], steps, "v1", write=write)["requirements"][0]
    return r["result"], {e["check"]: e["status"] for e in r["evidence"]}, r


whole, part, one = judged([turn(of=None)], {}), judged([turn()]), judged([turn(7.0, 70.0)])
check("verification: a row played to its end within the time, replayed and run, passes at the level of forces",
      whole[0] == "pass" and whole[1] == {"time": "pass", "replay": "pass", "run": "pass"} and whole[2]["checked"] == "forces", whole[:2])
check("verification: a turn the replay shows in part is timed as the whole turn, so a limit on its time is not met by the part shown; less than "
      "one turn of it does not show the turn, one whole turn does",
      part[0] == "fail" and part[1]["time"] == "fail" and part[1]["replay"] == "unknown" and "the time of the whole turn is counted" in part[2]["evidence"][0]["reason"]
      and one[1]["replay"] == "pass" and one[1]["time"] == "fail", (part[:2], one[:2]))
cut = {"what": "system: U/stir to 30.0", "kind": "partial", "module": "M03", "row": 1, "joint": "stir", "asked": 30.0, "ran": 3.0, "why": "of the turn to 30 the job ran the part to 3"}
ran_part, window = judged([turn(of=None)], {"skipped": [cut]}), judged([turn(of=None)], {"windows": [[0.0, 10.0]]})
run7 = next(e for e in ran_part[2]["evidence"] if e["check"] == "run")
check("verification: what the simulator ran a part of is not passed as the whole: the requirement stays undecided, and the evidence says what part ran",
      ran_part[0] == "inconclusive" and ran_part[1]["run"] == "unknown" and run7["partial"] and "run in part only" in run7["reason"], ran_part[:2])
check("verification: a row outside what a job cut out of the plan ran is not passed by the rows that ran",
      window[0] == "inconclusive" and window[1]["run"] == "unknown" and "outside what the job ran" in next(e for e in window[2]["evidence"] if e["check"] == "run")["reason"],
      window[:2])
stale = judged([turn(of=None)], {"current": False})
check("verification: a result that is not that of the job and the runner as they are now is no evidence", "run" not in stale[1] and stale[0] != "pass", stale[:2])
D8 = {**D7, "requirements": [*D7["requirements"], {"id": "R02", "text": "the powder is stirred evenly", "group": "workflow", "level": "must", "rev": 1, "parent": "R01",
                                                     "verify": {"by": "replay", "at": "isaac", "checks": ["replay", "run"]}},
                             {"id": "R03", "text": "stirring leaves no residue", "group": "workflow", "level": "must", "rev": 1, "parent": "R02",
                              "verify": {"by": "replay", "at": "isaac", "checks": ["replay", "run"]}}]}
CT.bind(D8)
RI.write_json(p7 / "system" / "isaac" / "report.json", {"of": "v1", "current": True, "ran": [PASSED], "skipped": [], "failed": []})
V8 = {r["id"]: r for r in SY.verification(p7, D8, DOC7, [], [turn(of=None)], "v1", write=False)["requirements"]}
r2, r3 = V8["R02"], V8["R03"]
check("verification: a requirement derived from another (`parent`) has no step of its own: it takes the rows of the steps that name its parent, up the chain, "
      "for the replay and the run, and the evidence says so",
      r2["result"] == "pass" and {e["check"]: e["status"] for e in r2["evidence"]} == {"replay": "pass", "run": "pass"}
      and all("(rows of step 1, which names R01, of which this derives)" in e["reason"] for e in r2["evidence"])
      and r3["result"] == "pass" and "which names R01, of which this derives" in r3["evidence"][0]["reason"]
      and not any("derives" in e["reason"] for e in V8["R01"]["evidence"]), (r2["evidence"], r3["evidence"]))
CT.bind(D7)


def turned(path, seconds=24.0, joint="stir", kind="continuous", axis=(0, 0, 1)):
    t = np.round(np.arange(0.0, seconds + IM.REST, 1 / 30), 4)
    q, M = np.array([path(x - IM.REST) for x in t]), np.tile(np.eye(4), (len(t), 1, 1))
    if kind == "prismatic":
        M[:, :3, 3] = np.outer(q, axis)
    else:
        M[:, 0, 0], M[:, 0, 1], M[:, 1, 0], M[:, 1, 1] = np.cos(q), -np.sin(q), np.sin(q), np.cos(q)
    return t, M.round(6).tolist()


t7, M7 = turned(lambda x: 3.0 * IM.smooth((x - 0.5) / 20.0))
E7 = {"name": "system", "urdfs": [{"name": "U", "urdf": "u.urdf", "drive_hold_targets": [{"name": "stir", "type": "continuous"}]}], "waves": [],
      "moves": [{"urdf": "U", "joint": "stir", "from": 0.0, "to": 3.0, "turn_of": 30.0, "start_s": 0.5, "seconds": 20.0, "module": "M03", "row": 1, "operation": "O01"}]}
R7 = {"t": t7.tolist(), "poses": {}, "attach": [], "swings": {}, "not_found": [], "rel": {"U/stir": M7}, "followers": [],
      "moving": [{"name": "stir", "urdf": "U", "type": "continuous", "home": 0.0, "lower": 0.0, "upper": 0.0, "limit": "model"}],
      "joints": {"U/stir": {"type": "continuous", "parent": "base", "child": "stir", "axis": [0, 0, 1], "velocity": 1.0, "mimic": None}}}
m7 = IM.judge(E7, R7)["drives"]["moves"][0]
check("runner: a move that is a part of a longer turn keeps the turn it was cut from, what was not run, and the row, operation and module the job gave it",
      m7["reached"] and (m7["turn_of"], m7["not_run"], m7["row"], m7["operation"], m7["module"]) == (30.0, 27.0, 1, "O01", "M03"), m7)
p = project("partial", {"of": {"system": "v1", "job": "j1"}, "entries": [{"name": "system"}]},
            {"of": {"system": "v1", "job": "j1"}, "entries": {"system": {"status": "complete", "owners": {"U": "M03"}, "drives": {"moves": [m7], "level": "dynamic"}}}})
rep = SY.report(p, "v1")
check("report: the part that ran is listed as run, and the turn as run in part only, with its module and its row",
      rep["current"] and not rep["failed"] and [(x["kind"], x["module"], x["row"], x["asked"], x["ran"]) for x in rep["skipped"]] == [("partial", "M03", 1, 30.0, 3.0)]
      and "1 reached their targets" in rep["ran"][0]["result"], rep["skipped"])
p = project("one_body", {"of": {"system": "v1", "job": "j1"}, "entries": [{"name": "system"}]},
            {"of": {"system": "v1", "job": "j1"}, "entries": {"system": {"status": "complete", "owners": {"R": "M03"}, "one_body": {"R": 19}, "drives": {"moves": []}}}})
rep = SY.report(p, "v1")
check("report: the links of a maker's model that were not looked at against each other are named among what was not run",
      [(x["module"], x["what"]) for x in rep["skipped"]] == [("M03", "system: the 19 links of R against each other")], rep["skipped"])
p = project("fixed_pair", {"of": {"system": "v1", "job": "j1"}, "entries": [{"name": "system"}]},
            {"of": {"system": "v1", "job": "j1"}, "entries": {"system": {"status": "complete", "owners": {"R": "M02"}, "drives": {"moves": []},
                                                                         "collisions": {"rows": [], "fixed": [{"a": "R/base", "b": "arm:link_base", "penetration_mm": 18.6}]}}}})
rep = SY.report(p, "v1")
check("report: two bodies fixed to the world that overlap are named among what was not run",
      not rep["failed"] and [(x["module"], x["what"]) for x in rep["skipped"]] == [("M02", "system: R/base with arm:link_base")], rep["skipped"])

def bench_job(packages, out):
    out.mkdir(parents=True, exist_ok=True)
    for x in packages:
        (out / "packages" / f"{x['model']}__module").mkdir(parents=True)
    RI.write_json(out / "job.json", {"entries": [{"name": f"{x['model']}__module", "model": x["model"], "variant": "module", "urdfs": [
        {"name": "base", "urdf": f"packages/{x['model']}__module/base.urdf", "drive_hold_targets": [{"name": "stir", "type": "continuous", "target": 0.0}]}]} for x in packages]})


stand_in = {"cadtwin_eval": types.ModuleType("cadtwin_eval"), "cadtwin_eval.isaac_job": types.ModuleType("isaac_job"),
            "cadtwin_eval.isaac_package": types.ModuleType("isaac_package")}
stand_in["cadtwin_eval.isaac_job"].bench_job, stand_in["cadtwin_eval.isaac_package"].usd_name = bench_job, str
kept = {k: sys.modules.get(k) for k in stand_in}
sys.modules.update(stand_in)
pj = TMP / "job"
for mid in ("M03", "M04"):
    (pj / "pkg" / mid).mkdir(parents=True)
    RI.write_json(pj / "pkg" / mid / "scene.json", {"articulations": [{"name": "base", "bodies": ["base", "stir"]}]})
RI.write_json(pj / "pkg" / "M03" / "flexible.json", {"parts": [{"name": "wire", "mesh": "flexible/wire.stl"}]})
(pj / "pkg" / "M03" / "flexible").mkdir()
(pj / "pkg" / "M03" / "flexible" / "wire.stl").write_bytes(b"solid")
rows_j = [{"id": mid, "package": f"pkg/{mid}", "pose": SY.I4, "asset": None, "size_m": None, "place": None} for mid in ("M03", "M04")]
steps_j = [{"n": 3, "operation": "O01", "start_s": 5.0, "moves": [
    {"module": "M04", "joint": "stir", "from": 0.0, "to": 3.0, "turn_of": 30.0, "start_s": 0.0, "seconds": 20.0}]}]
rows_j[1]["pose"] = quarter_j = [[0.0, -1.0, 0.0, 2.0], [1.0, 0.0, 0.0, 1.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
wire_j = {"module": "M04", "id": "L1", "path_m": [[2.0, 1.0, 0.0], [2.0, 1.5, 0.0]]}
bends_j = [{**wire_j, "follow": {"holds": [[0.0, None], [0.5, "stir"]], "with": [["wire", None, [[0, 0, 0], [0.5, 0, 0]]]]}},
           {**wire_j, "id": "L2", "follow": {"holds": [[0.0, None], [0.5, "base"]], "with": []}}, {**wire_j, "id": "L3"}]
said_j = SY.isaac(pj, rows_j, steps_j, {}, (), {"routes": bends_j,
                  "waves": [{"module": "M03", "joint": "stir", "amplitude": 0.1, "frequency_hz": 1.0, "start_s": 30.0, "seconds": 5.0, "row": 4}]},
                  {"system": "v1"})
for k, v in kept.items():
    sys.modules.pop(k) if v is None else sys.modules.update({k: v})
J = RI.read_json(pj / "system" / "isaac" / "job" / "job.json")
sysj = J["entries"][-1]
at_job = {f.relative_to(pj / "system" / "isaac" / "job" / "packages").as_posix() for f in (pj / "system" / "isaac" / "job" / "packages").rglob("*") if f.is_file()}
check("job: the flexible parts of a package go along, next to its bodies", at_job == {"M03__module/flexible.json", "M03__module/flexible/wire.stl"}, at_job)
line_j = {"id": "L1", "module": "M04", "urdfs": ["M04_base"], "pose_m": quarter_j, "holds": [[0.0, "M04_base", "base"], [0.5, "M04_base", "stir"]],
          "with": [[None, [[0, 0, 0], [0.5, 0, 0]]]], "path_m": [[0.0, 0.0, 0.0], [0.5, 0.0, 0.0]]}
check("job: a line whose ends move apart goes along with what holds it, in the frame of its module, also in the job of the module alone; one that nothing pulls does not",
      sysj["lines"] == [line_j] and [e["lines"] for e in J["entries"][:2]] == [
          [], [{**line_j, "urdfs": ["base"], "pose_m": SY.I4, "holds": [[0.0, "base", "base"], [0.5, "base", "stir"]]}]], [e["lines"] for e in J["entries"]])
check("job: every entry says which module each articulation belongs to; a move says its module, its row and its operation, and the turn it is a "
      "part of; the job names the runner that goes with it",
      [e["owners"] for e in J["entries"]] == [{"base": "M03"}, {"base": "M04"}, {"M03_base": "M03", "M04_base": "M04"}]
      and sysj["moves"] == [{"urdf": "M04_base", "joint": "stir", "from": 0.0, "to": 3.0, "start_s": 5.0, "seconds": 20.0, "module": "M04", "row": 3,
                             "operation": "O01", "turn_of": 30.0}]
      and (sysj["waves"][0]["urdf"], sysj["waves"][0]["module"], sysj["waves"][0]["row"]) == ("M03_base", "M03", 4)
      and J["of"]["runner"] == RUN and J["of"]["system"] == "v1", (said_j, sysj.get("moves"), J.get("of")))

SLOW = {"U/slide": {"type": "prismatic", "parent": "base", "child": "slide", "axis": [1, 0, 0], "velocity": 0.07, "mimic": None},
        "U/chain": {"type": "prismatic", "parent": "base", "child": "chain", "axis": [1, 0, 0], "velocity": 0.035, "mimic": {"joint": "slide", "multiplier": 0.5}}}


def lead(x):
    return min(max(0.07 * x, 0.0), 0.147)


def chain(follows=0.5, leader=True, joints=SLOW):
    t, C = turned(lambda x: follows * lead(x), 4.0, kind="prismatic", axis=(1, 0, 0))
    rec = {"t": t.tolist(), "poses": {}, "attach": [], "swings": {}, "not_found": [], "joints": joints,
           "rel": {"U/chain": C, **({"U/slide": turned(lead, 4.0, kind="prismatic", axis=(1, 0, 0))[1]} if leader else {})},
           "moving": [{"name": "slide", "urdf": "U", "type": "prismatic", "home": 0.0, "lower": 0.0, "upper": 0.15, "limit": "model"}],
           "followers": [{"urdf": "U", "joint": "chain", "leader": "slide", "multiplier": 0.5, "by": "job"}]}
    return IM.judge({"name": "M03__module", "urdfs": [{"name": "U", "urdf": "u.urdf", "drive_hold_targets": []}]}, rec)["drives"]["mimic"][0]


a, b, c = chain(), chain(leader=False), chain(follows=0.2)
check("mimic: in the joint test a leader driven within its model's speed does not go as far as the test asks in its second; a follower that goes "
      "half of what the leader went is coupled as it should be",
      a["ok"] and a["leader_moved"] == 0.07933 and (a["expected"], a["moved"]) == (0.03967, 0.03967), a)
check("mimic: without a recording of the leader such a row cannot tell (not judged, no event); a follower that does not go with its leader is an event",
      b["ok"] is None and "event" not in b and "cannot be judged" in b["why"] and c["ok"] is None and c["event"] and c["why"].startswith("it went"), (b, c))
fast = chain(leader=False, joints={**SLOW, "U/slide": {**SLOW["U/slide"], "velocity": 1.0}})
check("mimic: a leader that was not recorded and can follow the test is taken to have gone as asked, as before", fast["ok"] is None and fast["event"] and fast["expected"] == 0.0735, fast)

root = TMP / "tools"
for name in SY.TOOLS:
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SY.ROOT / name, root / name)
(root / "robots" / "r1").mkdir(parents=True)
(root / "robots" / "r1" / "robot.json").write_text("{}", encoding="utf-8")


def tools(change=None, text=b"\n# changed\n"):
    f = root / change if change else None
    was = f.read_bytes() if f else None
    if f:
        f.write_bytes(was + text if text else was.replace(b"\n", b"\r\n"))
    v = SY.tools_version(root, root / "robots")
    if f:
        f.write_bytes(was)
    return v


v0 = tools()
check("tools: the version of the tools changes when only the runner, only the judging code or only a robot file changes, not with the line ends",
      v0 == tools() and len({v0, tools("3_sim/simulator/isaac_motion.py"), tools("flow/system.py"), tools("robots/r1/robot.json")}) == 4
      and tools("flow/arm.py", text=None) == v0 and FLOW.system_from({"version": "c1"}, [])["tools"] == SY.tools_version(robots=FLOW.ROBOTS))
p = project("other_runner", {"of": {"system": "v1", "job": "j1"}, "entries": [{"name": "system"}]},
            {"of": {"system": "v1", "job": "j1"}, "runner": "000000000000", "entries": {"system": {"status": "complete", "drives": {"moves": [{"reached": True}]}}}})
rep = SY.report(p, "v1")
check("report: a result another runner moved and judged is not a result of the tools as they are, although the system and the job are the same",
      rep["current"] is False and rep["runner"] == "000000000000" and "the runner is now " + RUN in rep["note"], rep.get("note"))
p = project("rejudged", {"of": {"system": "v1", "job": "j1"}, "drive_hold_gains": {}, "entries": [{"name": "system"}]},
            {"of": {"system": "v1", "job": "j1"}, "runner": "000000000000", "status": "failed", "failed_rows": 1,
             "entries": {"system": {"status": "complete", "hz": 960, "transfer": {"hz": 960, "holds": [{"ok": False}]}, "blowup": [{"ok": False}], "failed_rows": 1}}})
RI.write_json(p / "system" / "isaac" / "results" / "system_timeline.json", {"entry": "system", "t": [1.0, 1.1, 1.2], "rest": 1.0, "poses": {}})
again, got = SY.rejudge(p), RI.read_json(p / "system" / "isaac" / "results" / "motion_report.json")
rep = SY.report(p, "v1")
check("rejudge: a run another runner moved is judged again with the runner as it is (the recordings, no Isaac Sim); it then counts, says which "
      "runner moved it, and the report as it came back is kept",
      again == ["system"] and rep["current"] and rep["rejudged"]["moved_by"] == "000000000000" and got["runner"] == RUN
      and "blowup" not in got["entries"]["system"] and got["entries"]["system"]["transfer"] == {"hz": 960} and got["failed_rows"] == 0
      and (p / "system" / "isaac" / "results" / "motion_report_judged_by_000000000000.json").is_file(), (again, rep.get("note"), got))
RI.write_json(p / "system" / "isaac" / "results" / "motion_report.json", {**got, "runner": "000000000000", "of": {"system": "v0", "job": "j1"}})
check("rejudge: a run of another job or system is not judged again (it is run again)", SY.rejudge(p) == [])
RI.write_json(p / "system" / "isaac" / "results" / "motion_report.json",
              {**got, "runner": "000000000000", "entries": {"system": {**got["entries"]["system"], "windows": [[0.0, 2.0]]}}})
try:
    part = SY.rejudge(p)
except RuntimeError as e:
    part = str(e)
check("rejudge: a run of a part of the job is not judged against the whole job", "only a part of system was run" in part, part)


def read_back(why, **flags):
    keep_ = FLOW.status, SY.rejudge, SY.report
    FLOW.status = lambda q: {"stages": {"system": {"status": "done", "stale": True, "stale_why": why, "version": "v1"}}}
    SY.rejudge, SY.report = (lambda q: []), (lambda q, v: None)
    try:
        return FLOW.isaac(p, types.SimpleNamespace(**{"yes": False, "no": False, "full_replay": False, **flags}))
    except SystemExit as e:
        return str(e)
    finally:
        FLOW.status, SY.rejudge, SY.report = keep_


check("isaac: a run that came back after only the tools changed is still read; a new run, or one after the assets changed, waits for the system",
      read_back(["tools"]) == 0 and "out of date" in str(read_back(["tools", "cad"])) and "out of date" in str(read_back(["tools"], yes=True)))
judged([turn(of=None)], {}, write=True)
fresh = SY.requirement_states(p7, D7, DOC7)["rows"][0]
V7 = RI.read_json(p7 / "system" / "verification.json")
RI.write_json(p7 / "system" / "verification.json", {**V7, "of": {**V7["of"], "tools": "000000000000"}})
old = SY.requirement_states(p7, D7, DOC7)["rows"][0]
check("verification: a verdict the system tools made stands while they are the same, and is stale once they have changed",
      V7["of"]["tools"] == SY.tools_version(robots=FLOW.ROBOTS) and (fresh["result"], fresh["stale"]) == ("pass", False)
      and old["stale"] and "tools" in old["stale_why"], (fresh, old))
MET = {"R01": "h1"}
acc = {"stage": "sim", "module": "M01", "action": "accept", "by": "person", "of": {"model": "m1"}, "requirements": MET}
put = {"stage": "sim", "module": "M01", "action": "set", "by": "person", "from": {"model": "m1"}, "of": {"model": "m2"}}


def stand(rows, now, stale=False):
    s = FLOW.standing(rows, "sim", "M01", now, stale)
    return s["by"], s["current"], s["requirements"]


check("acceptance: it stands for the version it was made on and for what the person changed since; a model built again without a decision, or one "
      "marked stale, must be looked at again, and what counted as met when it was accepted is kept either way",
      stand([acc], "m1") == ("person", True, MET) and stand([acc, put], "m2") == ("person", True, MET) and stand([acc], "m2") == ("person", False, MET)
      and stand([acc, put], "m3") == ("person", False, MET) and stand([acc, put], "m2", stale=True) == ("person", False, MET)
      and stand([acc, {**put, "by": "9e_test"}], "m2") == ("9e_test", True, MET))

def way(blocked):
    ck = {"id": "S10", "check": "transfer", "status": "fail", "modules": ["M04"], "blocked_by": blocked,
          "reason": "row 2 (O02, I01.1 from seat S01 to seat S04): the way meets clamp of M04",
          "select": {"row": 2, "module": "M04", "body": "clamp", "item": "I01.1"}}
    return probs(TMP / "way", {}, [ck])


clamp = {"module": "M04", "body": "clamp", "joint": "clamp", "how": "driven", "operations": [], "unbound": 4, "at": 0.0}
none, late_, lone = way([clamp]), way([{**clamp, "operations": ["O01"], "unbound": 0}]), way([{**clamp, "how": "passive"}])
other = way([{**clamp, "body": "lid", "joint": "lid"}])
later = way([{**clamp, "operations": ["O01"], "unbound": 0, "first": "S03", "seat": "S04"}])
check("problems: a drawer that stands out for the first seat of a row and not for this one is a gap in the record of its CAD, not a question of the layout",
      [(q["kind"], q["back_to"]["stage"], q["back_to"]["module"], q["fix"]["stage"]) for q in later] == [("row_target", "cad", "M04", "cad")]
      and "gives steps for seat S03, the first seat in the row" in SY.blocked_words({**clamp, "operations": ["O01"], "first": "S03", "seat": "S04"}, "O02"), later)
check("problems: when what the way shown meets is a part that only its own joint moves and no operation moves, the process lacks an action "
      "(stage 1, confirmed, with the CAD of that module as the other way); a part an operation does move, one met on another way only, and one "
      "that moves by contact only stay a question of layout and order",
      [(q["kind"], q["back_to"]["stage"], q["back_to"]["cause"], q["fix"]["stage"]) for q in none] == [("transfer_blocked", "concept", "confirmed", "concept")]
      and "Add to the process the operation of M04 that moves clamp out of the way before O02" in none[0]["fix"]["text"]
      and "4 steps of the CAD record of M04 move it and name no operation" in none[0]["back_to"]["why"]
      and [(a["stage"], a["module"]) for a in none[0]["also"]] == [("cad", "M04")] and none[0]["elements"]["joint"] == "clamp"
      and [[(q["kind"], q["back_to"]["cause"]) for q in x] for x in (late_, other, lone)] == [[("transfer", "candidate")]] * 3, (none, late_, other, lone))

new = [SY.problems(p, D, [{"id": "S01", "check": k, "status": "fail", "reason": "it does not", "modules": ["M03"], "select": {"module": "M03", **b}}], STEPS,
                   LINKS, {}, {}, [], SY.REQ.digest) for k, b in (("a_check_of_tomorrow", {"body": "lid"}), ("a_check_of_tomorrow", {}), ("workflow_shown", {}))]
check("problems: a check nobody has written a rule for goes to the CAD of the module when it names a part, else to the concept, as a candidate; the count of the "
      "rows makes no problem of its own", [[(q["back_to"]["stage"], q["back_to"]["module"], q["back_to"]["cause"]) for q in x] for x in new]
      == [[("cad", "M03", "candidate")], [("concept", None, "candidate")], []], new)

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{sum(ok)} of {len(ok)} passed")
sys.exit(0 if all(ok) else 1)
