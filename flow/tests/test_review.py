import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
os.environ["SHAPE_REVIEW"] = "on"
import review as REV  # noqa: E402
import run_interview as RI  # noqa: E402

asked, real_ask = [], REV._ask


def fake(answer, cost=0.12):
    def _ask(project, model, prompt, rec):
        asked.append(prompt)
        return answer, cost, None
    return _ask


ok = True


def check(name, cond, got=None):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" | got {got}"))


proj = Path(tempfile.mkdtemp())
checks = [{"id": "S01", "check": "operation", "status": "fail", "reason": "row 15 (O13B): I01.1 would be met by pusher_rod of M05"},
          {"id": "S02", "check": "clearance", "status": "fail", "reason": "row 12: base of M09 passes A_P_6.1 at 0.0 mm"},
          {"id": "S03", "check": "transfer", "status": "pass", "reason": "a motion was found"}]
failed = [{"id": c["id"], "rule": c["check"], "reason": c["reason"]} for c in checks if c["status"] == "fail"]
REV._ask = fake('Here: {"checks": [{"id": "S01", "verdict": "not_a_violation", "reason": "the pusher presses the vial by design"},'
                ' {"id": "S02", "verdict": "violation", "reason": "the crimper base meets the cap"}, {"id": "S99", "verdict": "not_a_violation"}]}')
v = REV.review(proj, "system", "scene", "opus", failed, ["system/scene.json"], lambda *_: None)
check("parsed, unknown ids left out", set(v) == {"S01", "S02"} and v["S01"]["verdict"] == "not_a_violation", v)
check("the JSON of an answer, {} without one", [REV.said(x) for x in ('Here: {"a": {"b": 1}} done', "{not json}", "[1, 2]", "", None)] == [{"a": {"b": 1}}, {}, {}, {}, {}])
freed = REV.release(checks, v, REV.record_of(proj, "system", "scene", "opus", failed))
check("released: passes, keeps the rule's finding and the agent's reason", freed == ["S01"] and checks[0]["status"] == "pass"
      and checks[0]["rule"]["status"] == "fail" and "pusher_rod" in checks[0]["rule"]["reason"]
      and checks[0]["released"]["reason"] == "the pusher presses the vial by design" and checks[0]["reason"].startswith("released by the review agent"), checks[0])
check("a violation stays a failure", checks[1]["status"] == "fail" and "released" not in checks[1], checks[1])
rec = json.loads((proj / REV.record_of(proj, "system", "scene", "opus", failed)).read_text(encoding="utf-8"))
check("the record keeps the cost, the failures and the answer", rec["cost_usd"] == 0.12 and len(rec["failed"]) == 2 and rec["answer"], rec)
n = len(asked)
REV.review(proj, "system", "scene", "opus", failed, [], lambda *_: None)
check("the same failures again: the record is used, no second session", len(asked) == n, len(asked))
REV._ask = fake("no json here")
v2 = REV.review(proj, "concept", "design", "opus", [{"id": "C60", "rule": "geometry", "reason": "no room"}], [], lambda *_: None)
check("an answer without verdicts releases nothing", v2 == {}, v2)
os.environ["SHAPE_REVIEW"] = "off"
n = len(asked)
check("off: no session", REV.review(proj, "concept", "design", "opus", [{"id": "C61", "reason": "x"}], [], lambda *_: None) == {} and len(asked) == n)
os.environ["SHAPE_REVIEW"] = "on"

import system as SY  # noqa: E402
REV._ask = fake('{"checks": [{"id": "S05", "verdict": "not_a_violation", "reason": "intended contact"}]}')
cs = [{"id": "S05", "check": "operation", "status": "fail", "reason": "I01.1 would be met by lift_body of M01"},
      {"id": "S06", "check": "workflow_shown", "status": "fail", "reason": "1 of 2 rows ...", "select": {"row": 2}}]
steps = [{"n": 1, "state": "shown"}, {"n": 2, "state": "collides", "check": "S05"}]
freed = SY.review_checks(proj, "opus", cs, steps, [])
check("system: a released collision row is shown, and the shown rows check follows", freed == ["S05"] and steps[1]["state"] == "shown"
      and cs[1]["status"] == "pass" and cs[1]["select"] is None, (freed, steps, cs[1]))
REV._ask = fake('{"checks": [{"id": "S07", "verdict": "not_a_violation", "reason": "the arm is at rest already"}]}')
cs = [{"id": "S07", "check": "operation", "status": "fail", "reason": "nothing carries this out"}]
check("system: that nothing carries a row out is no judgement: the review is not asked and cannot release it",
      SY.review_checks(proj, "opus", cs, [{"n": 1, "state": "missing", "check": "S07"}], []) == [] and cs[0]["status"] == "fail", cs)

pi = proj / "isaac_proj"
(pi / "system" / "isaac" / "job").mkdir(parents=True)
(pi / "system" / "isaac" / "results").mkdir(parents=True)
RI.write_json(pi / "project.json", {"model": "opus"})
RI.write_json(pi / "system" / "isaac" / "job" / "job.json", {"of": {"system": "v1", "job": "j1"}, "entries": [{"name": "system"}]})
RI.write_json(pi / "system" / "workflow.json", {"steps": [{"n": 4, "operation": "O03", "start_s": 0.0, "seconds": 20.0}, {"n": 5, "operation": "O04", "start_s": 20.0, "seconds": 20.0}]})
RI.write_json(pi / "system" / "isaac" / "results" / "motion_report.json", {"status": "complete", "of": {"system": "v1", "job": "j1"}, "runner": SY.code_version(SY.RUNNER), "entries": {
    "system": {"status": "complete", "owners": {"M05_base": "M05", "M13_base": "M13"}, "drives": {"level": "dynamic", "moves": [
        {"urdf": "M13_base", "joint": "pin", "from": 0.0, "to": 0.027, "start_s": 25.0, "seconds": 1.0, "row": 5, "operation": "O04", "module": "M13", "travel": 0.0155,
         "shortfall": 0.0115, "reached": False, "effort_limit": 60.0, "touched": [{"body": "M12_base/base", "penetration_mm": 0.05, "force_n": 54.5}], "ok": None, "event": True,
         "why": "it went +0.0155 m for +0.027; its body touched M12_base/base (0.05 mm, 54.5 N)"},
        {"urdf": "M05_base", "joint": "lid", "from": 0.0, "to": 0.1, "start_s": 2.0, "seconds": 1.0, "row": 4, "module": "M05", "travel": 0.1, "reached": True, "ok": True}]},
     "collisions": {"pairs_seen": 3, "touches": 2, "noise_mm": 1.0, "rows": [
         {"kind": "contact", "a": "M05_base/pusher", "b": "item:I01.1", "kinds": ["link", "item"], "first_s": 3.0, "last_s": 6.0, "deepest_s": 4.0, "penetration_mm": 2.4,
          "rest_penetration_mm": 0.0, "as_built": False, "force_n": 8.0, "module": "M05", "ok": None, "event": True, "why": "M05_base/pusher and item:I01.1 went 2.40 mm into each other"},
         {"kind": "contact_report", "a": None, "b": None, "ok": False, "why": "the contacts of the run were not read all the way: timeout"}]}}}})
REV._ask = fake('{"checks": [{"id": "E02", "verdict": "not_a_violation", "reason": "the pusher presses the vial by design (O03)"},'
                ' {"id": "E01", "verdict": "violation", "reason": "the pins stop 11.5 mm short on the cell: the carriage is too weak"}]}')
rep = SY.report(pi, "v1")
E = {x["id"]: x for x in rep["events"]}
check("isaac events: every flagged row goes to the review agent once; `not_a_violation` is released with the reason, `violation` stays failed with it; a failure "
      "of the run itself is never reviewed; the contact without a plan row takes the row of the batch its time lies in",
      rep["counts"] == {"ran": 1, "skipped": 0, "events": 2, "released": 1, "failed": 2, "hard_failures": 1}
      and E["E02"]["kind"] == "contact" and E["E02"]["review"]["verdict"] == "not_a_violation" and E["E02"]["row"] == 4 and E["E02"]["operation"] == "O03"
      and rep["released"][0]["id"] == "E02" and rep["released"][0]["released"]["reason"].startswith("the pusher presses")
      and E["E01"]["kind"] == "move" and E["E01"]["review"]["verdict"] == "violation" and E["E01"]["touched"][0]["force_n"] == 54.5
      and [x["kind"] for x in rep["failed"]] == ["contact_report", "move"] and "The review agent: the pins stop" in rep["failed"][1]["why"]
      and "E02" not in {x.get("id") for x in rep["failed"]} and (pi / E["E01"]["review"]["record"]).is_file(), (rep["counts"], rep["failed"], E))
n = len(asked)
rep2 = SY.report(pi, "v1")
check("isaac events: the same events again use the record, no second session; the report is the same", len(asked) == n and rep2["counts"] == rep["counts"])
mr = pi / "system" / "isaac" / "results" / "motion_report.json"
was = RI.read_json(mr)
RI.write_json(mr, {**was, "entries": {"system": {"status": "incomplete", "owners": was["entries"]["system"]["owners"],
                                                 "errors": [{"part": "the holds of the arm", "why": "they could not be judged: KeyError('pads')"}],
                                                 "stopped": {"entry": "system", "t": 12.5, "why": "2 bodies without a pose"}}}})
rep3 = SY.report(pi, "v1")
RI.write_json(mr, was)
check("isaac: a part of the run the runner could not judge, and a run that stopped before its plan ended, are failures of the run in the report (kind `run`): "
      "they are not passed over and not reviewed",
      [(x["kind"], x["what"]) for x in rep3["failed"]] == [("run", "system: the holds of the arm"), ("run", "system: the run")] and rep3["failed"][1]["t"] == 12.5
      and "stopped at 12.5 s, before the plan ended: 2 bodies without a pose" in rep3["failed"][1]["why"] and rep3["counts"]["events"] == 0
      and SY.report(pi, "v1")["counts"] == rep["counts"], rep3["failed"])
os.environ["SHAPE_REVIEW"] = "off"
RI.write_json(pi / "system" / "isaac" / "compare.json", {"of": {"system": "v1"}, "applicable": True, "note": "two operations seen", "counts": {"yes": 1, "no": 0, "cannot_tell": 1}, "operations": [{}]})
rep3 = SY.report(pi, "v1")
check("isaac events: with the review off every event stands as failed and says so; the comparison with the real video (compare.json of this version) rides along",
      rep3["counts"]["failed"] == 3 and rep3["counts"]["released"] == 0 and all(x["review"]["verdict"] is None and "no review" in x["review"]["reason"] for x in rep3["events"])
      and rep3["compare"] == {"of": {"system": "v1"}, "applicable": True, "note": "two operations seen", "counts": {"yes": 1, "no": 0, "cannot_tell": 1}}, rep3.get("compare"))
RI.write_json(pi / "system" / "isaac" / "compare.json", {"of": {"system": "v0"}, "applicable": True, "counts": {"yes": 1}})
check("isaac events: a comparison of another version of the system is left out", "compare" not in SY.report(pi, "v1"))
os.environ["SHAPE_REVIEW"] = "on"

import aflow as AF  # noqa: E402
md = proj / "modules" / "M05_station" / "opus"
(md / "work").mkdir(parents=True)
out = md / "work" / "cad_check.json"
snug = "parts that stay and leave an item less room beside it than the placing allowance: the place cannot be loaded"
check("cad: the problem texts of check_cad.py map to their lists", AF.problem_keys().get(snug) == "seats_snug" and AF.problem_keys().get("pairs of solids that overlap") == "overlaps")
RI.write_json(out, {"problems": ["1 " + snug, "2 pairs of solids that overlap"], "seats_snug": [{"seat": "S07"}], "overlaps": [["a", "b"], ["c", "d"]]})
REV._ask = fake('{"checks": [{"id": "P1", "verdict": "not_a_violation", "reason": "S07 is loaded by the pusher, never from above"}, {"id": "P2", "verdict": "violation", "reason": "real"}]}')
got = AF.cad_review(md, out)
after = json.loads(out.read_text(encoding="utf-8"))
check("cad: a released problem leaves `problems` for `released`, and its list leaves with it; the others stay", got == ["P1"]
      and after["problems"] == ["2 pairs of solids that overlap"] and after["released"][0]["reason"].startswith("S07 is loaded")
      and after["seats_snug"] == [] and after["released_lists"]["seats_snug"] == [{"seat": "S07"}] and len(after["overlaps"]) == 2, after)

(md / "logs").mkdir(parents=True, exist_ok=True)
hits = [{"tool": "Bash", "why": ["parent (..)"], "input": "grep -c 'base_c....\\.obj'", "outcome": "reached"}]
RI.write_json(md / "logs" / "CONTAMINATED.json", {"round": 2, "tag": "apply_round1", "time": "t", "reached": hits})
RI.write_json(md / "logs" / "apply_round1_run.json", {"problems": ["contaminated_outside_paths", "no_init"]})
REV._ask = fake('{"checks": [{"id": "H1", "verdict": "violation", "reason": "it read another module"}]}')
check("isolation: a real reach keeps the flag", AF.release_contamination(md, lambda m: None) is False and (md / "logs" / "CONTAMINATED.json").exists())
(proj / "review").mkdir(exist_ok=True)
for f in (proj / "review").glob("isolation_*"):
    f.unlink()
REV._ask = fake('{"checks": [{"id": "H1", "verdict": "not_a_violation", "reason": "four dots of a regex, not a path"}]}')
got = AF.release_contamination(md, lambda m: None)
run = json.loads((md / "logs" / "apply_round1_run.json").read_text(encoding="utf-8"))
check("isolation: a false flag is set aside, the run record says so, the model goes on", got is True and not (md / "logs" / "CONTAMINATED.json").exists()
      and (md / "logs" / "CONTAMINATION_RELEASED_apply_round1.json").exists() and run["problems"] == ["no_init"] and run["isolation_review"].startswith("review/isolation_"), run)
check("isolation: a session of a folder that is no model is not reviewed", REV.isolation(proj / "concept", "concept1", hits) == (False, None))
cmds = []


def seen(cmd, **kw):
    cmds.append(cmd)
    raise OSError("not run")


REV._ask, REV.subprocess, RI.check_usage = real_ask, type("P", (), {"run": seen, "Popen": seen, "PIPE": None, "DEVNULL": None}), lambda: None
for model in ("opus", "gpt"):
    for effort in ("xhigh", None, "default", "x; rm"):
        REV._ask(proj, model, "p", proj / "level.json", effort=effort)
given = [("--effort xhigh" in " ".join(c), 'model_reasoning_effort="xhigh"' in c, "effort" in " ".join(c)) for c in cmds]
check("the effort asked for goes to Claude Code and to Codex, each in its own words; none, or one that is no level, leaves the model at its own",
      given == [(True, False, True), *[(False, False, False)] * 3, (False, True, True), *[(False, False, False)] * 3], given)
print(json.dumps({"passed": None if not ok else "all"}))
sys.exit(0 if ok else 1)
