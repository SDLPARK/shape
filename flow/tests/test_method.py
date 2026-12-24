import os as _os; _os.environ.setdefault("SHAPE_REVIEW", "off"); _os.environ.setdefault("SHAPE_KEPT", "off")
import copy
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import run as FLOW  # noqa: E402
import run_interview as RI  # noqa: E402
import system as SY  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="cadtwin_method_test_")).resolve()
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


CT = FLOW.concept_tool()
BASE = {"schema": CT.SCHEMA,
        "requirements": [
            {"id": "R01", "text": "warm every tube for 2 min", "group": "workflow", "level": "must", "accept": "each of the 2 tubes stands in the block for 120 s",
             "verify": {"by": "replay", "at": "system", "conditions": "one batch of 2 tubes", "method": "the time each tube stands on the block seat",
                        "checks": ["replay"]},
             "binding": "as_written", "source": "request, workflow step 1", "rationale": "the content dissolves at 60 C within 2 min", "assumptions": ["tubes are closed"]},
            {"id": "R02", "text": "it fits the bench", "group": "space", "level": "must", "accept": "every module lies inside the outline",
             "verify": {"by": "check", "at": "system", "checks": ["layout"]}, "source": "request, space", "rationale": "the bench is the only free place"},
            {"id": "R03", "text": "nobody is burnt", "group": "safety", "level": "must", "accept": "the hot block cannot be touched while it runs",
             "verify": {"by": "person", "at": "cad"}, "source": "request, safety", "rationale": "the block is at 60 C"},
            {"id": "R04", "text": "the content is clear afterwards", "group": "workflow", "level": "must", "accept": "the content of each tube is clear",
             "verify": {"by": "test", "at": "device"}, "binding": "result", "source": "request, workflow step 2", "rationale": "the goal of the step",
             "parent": "R01"}],
        "evidence": [{"id": "E01", "kind": "page", "title": "block heater", "url": "https://example.org/heater", "read": "page"}],
        "modules": [
            {"id": "M01", "name": "station", "kind": "new", "needs_cad": True, "role": "process", "requirements": ["R01", "R02", "R03", "R04"],
             "purpose": "Warms tubes.", "principle": "A heated block.", "components": [{"id": "C01", "name": "block", "role": "warms", "source": "buy"}],
             "method": {"summary": "dry block", "conditions": [{"name": "temperature", "value": "60 C", "basis": "estimate"}], "quality": []},
             "equipment": {"mode": "automated_manual", "maker": "Acme", "model": "H1", "why": "reaches 60 C", "evidence": ["E01"],
                           "fit": [{"for": "temperature", "needs": "60 C", "gives": "25 to 100 C", "basis": "source", "evidence": ["E01"]}]},
             "selection": {"criteria": ["no liquid on the bench", "price"], "why": "a dry block needs no bath"},
             "alternatives": [{"what": "water bath", "rejected": "open water next to the slide"}],
             "sequence": ["a tube is set in"], "motions": [{"name": "lift", "type": "prismatic", "range": "0.1 m"}],
             "input_state": "closed tube", "output_state": "closed tube", "requires": [{"id": "M01-R01", "text": "holds two tubes", "from": ["R01"]}],
             "safety": ["the block is hot: a cover keeps a hand off it", "the lift can pinch"],
             "size_m": [0.4, 0.3, 0.3], "place": {"x": 0.2, "y": 0.15, "yaw_deg": 0}, "power_w": 40, "cost": {"low": 1, "high": 2},
             "seats": [{"id": "S01", "name": "rack", "item": "I01", "x": 0.05, "y": 0.05, "z": 0.02, "grid": [2, 1], "pitch_mm": [50, 0], "filled": True},
                       {"id": "S02", "name": "block", "item": "I01", "x": 0.25, "y": 0.15, "z": 0.02}]}],
        "items": [{"id": "I01", "name": "tube", "shape": "cylinder", "size_mm": [16, 100]}],
        "batch": {"item": "I01", "count": 2, "ends": [{"item": "I01", "seat": "S01"}]},
        "links": [], "space": {"outline_m": [[0, 0], [1, 0], [1, 0.5], [0, 0.5]], "height_m": 0.5},
        "workflow": [{"n": 1, "text": "warm every tube", "requirement": "R01", "module": "M01", "per": "sample"}],
        "operations": [
            {"id": "O01", "step": 1, "kind": "transfer", "item": "I01", "from": "S01", "to": "S02", "by": "M01", "motions": ["lift"], "text": "into the block"},
            {"id": "O02", "step": 1, "kind": "act", "module": "M01", "motions": [], "item": "I01", "from": "S02", "text": "it warms", "seconds": 120, "basis": "source"},
            {"id": "O03", "step": 1, "kind": "transfer", "item": "I01", "from": "S02", "to": "S01", "by": "M01", "motions": ["lift"], "text": "back"}]}


def design(change=None):
    d = copy.deepcopy(BASE)
    if change:
        change(d)
    CT.bind(d)
    return CT.check(d)


def rows(d, **want):
    return [c for c in d["checks"] if all(c.get(k) == v for k, v in want.items())]


d = design()
check("a design whose must requirements all say where they come from, why they stand, what counts as met and how it is shown has that as one "
      "passed check", any("what counts as met" in c["reason"] and c["status"] == "pass" for c in d["checks"]), [c["reason"][:80] for c in d["checks"]])
d1 = design(lambda x: (x["requirements"][0].pop("accept"), x["requirements"][3].pop("binding"), x["requirements"][1].pop("rationale")))
bare = rows(d1, requirement="R01", status="unknown") + rows(d1, requirement="R04", status="unknown") + rows(d1, requirement="R02", status="unknown")
check("a must requirement whose record lacks `accept` or its rationale, or a workflow one without `binding`, is left undecided and the design is "
      "conditional", len(bare) == 3 and "accept" in bare[0]["reason"] and "binding" in bare[1]["reason"] and "rationale" in bare[2]["reason"]
      and d1["status"] == "conditional", bare)
check("the parent of a requirement is another requirement",
      "parent is the id of another requirement" in design(lambda x: x["requirements"][3].update(parent="R09"))["checks"][0]["reason"])
h0 = [(r["id"], r["rev"], r["history"][-1]["change"]) for r in d["requirements"]] if CT.stamp(d, None, "agent", "t0") == [] else None
import copy as _copy  # noqa: E402

d_new = _copy.deepcopy(d)
d_new["requirements"][0]["accept"] = "each tube stands in the block for at least 120 s"
d_new["modules"][0]["requires"][0]["rationale"] = "the rack has two holes"
changed = CT.stamp(d_new, d, "person", "t1")
check("every requirement has a version and a history: written at 1, one up with the fields that changed and who changed them, the others as they were",
      h0 and h0[0] == ("R01", 1, "written") and changed == ["R01", "M01-R01"] and d_new["requirements"][0]["rev"] == 2
      and d_new["requirements"][0]["history"][-1] == {"rev": 2, "time": "t1", "by": "person", "change": "changed: accept"}
      and d_new["requirements"][1]["rev"] == 1 and d_new["modules"][0]["requires"][0]["rev"] == 2, (h0, changed))
check("a result is made against the statement and the plan of a requirement: a change of its plan changes that mark, a change of its rationale "
      "does not; the design without the records stays the same through both",
      CT.req_hash(d_new["requirements"][0]) != CT.req_hash(d["requirements"][0]) and CT.req_hash(d_new["requirements"][1]) == CT.req_hash(d["requirements"][1])
      and CT.core_hash(d_new) != CT.core_hash(d) and CT.core_hash({**d, "requirements": d_new["requirements"]}) == CT.core_hash(d))
bad = design(lambda x: x["requirements"][0].update(verify={"by": "guess", "at": "system"}))
check("`verify` names how and where from fixed lists", bad["checks"][0]["status"] == "fail" and "verify is" in bad["checks"][0]["reason"])
bad_c = design(lambda x: x["requirements"][0]["verify"].update(checks=["replay", "looks fine"]))
check("a plan names its checks out of the list of the tool; another name is refused",
      bad_c["checks"][0]["status"] == "fail" and "verify.checks is a list of names out of" in bad_c["checks"][0]["reason"], bad_c["checks"][0]["reason"])
d_p = design(lambda x: x["requirements"][0]["verify"].pop("checks"))
check("a plan a tool decides that names no check and nothing left uncovered leaves the record of its requirement undecided",
      any("verify.checks" in c["reason"] and "which checks of the tools test what counts as met" in c["reason"] for c in rows(d_p, requirement="R01", status="unknown"))
      and not any("verify.checks" in c["reason"] for c in rows(design(lambda x: x["requirements"][0]["verify"].update(checks=[], uncovered=["the time is not measured"])),
                                                                 requirement="R01", status="unknown")), rows(d_p, requirement="R01"))
d_w = design()
d_w["requirements"][0]["accept"] = "each of the 2 tubes stands in the block for 300 s"
check("after what counts as met was changed a plan that keeps the mark of the earlier wording is a check that stays unknown",
      any("changed after its checks were chosen" in c["reason"] for c in rows(CT.check(d_w), requirement="R01", status="unknown"))
      and CT.crit_hash(d_w["requirements"][0]) != d_w["requirements"][0]["verify"]["for"] == CT.crit_hash(design()["requirements"][0]))
check("stage 1 tests what a plan can name: the sums, the placed footprints, one batch on paper for the steps of each requirement and its end",
      {c["test"] for c in d["checks"] if c.get("test")} == {"space", "batch", "batch_end"} and rows(d, requirement="R01", test="batch")[0]["status"] == "pass"
      and "6 rows of one batch carry out its steps:" in rows(d, requirement="R01", test="batch")[0]["reason"], [c for c in d["checks"] if c.get("test")])
GUIDE = (TOOL.parent / "1_concept" / "guidelines.md").read_text(encoding="utf-8")
check("the guidelines of stage 1 and the README list every check a plan can name, with its stage",
      all(f"`{k}` ({stage}):" in GUIDE for k, (stage, _) in CT.CHECKS.items())
      and all(f"`{k}`" in (TOOL / "README.md").read_text(encoding="utf-8") for k in CT.CHECKS), [k for k, (s, _) in CT.CHECKS.items() if f"`{k}` ({s}):" not in GUIDE])

U = {"id": "U01", "what": "the viscosity of the content", "needed_for": "the heating time", "modules": ["M01"], "requirements": ["R01"],
     "assumed": "like water", "decided_by": "person", "critical": True}
d2 = design(lambda x: x.update(unknowns=[U]))
check("a requirement that rests on an open value is not counted as met, also when a value is assumed for now",
      any("rests on the open value U01" in c["reason"] and "taken as like water" in c["reason"] for c in rows(d2, requirement="R01", status="unknown"))
      and d2["status"] == "conditional")
d3 = design(lambda x: x.update(unknowns=[{**U, "assumed": None}]))
check("a critical open value that is neither asked nor assumed fails", any(c["status"] == "fail" and "ask the person or state the value assumed" in c["reason"]
                                                                              for c in d3["checks"]))
d4 = design(lambda x: x.update(unknowns=[{**U, "assumed": None}], status="questions", questions=[{"id": "Q01", "text": "how viscous is it?"}]))
check("asked of the person, it does not fail", not any("ask the person or state" in c["reason"] for c in d4["checks"]))
check("an open value names modules and requirements that exist",
      "unknown module M09" in design(lambda x: x.update(unknowns=[{**U, "modules": ["M09"]}]))["checks"][0]["reason"])

check("the way chosen, what it was compared on and the way not taken are one passed check of the module",
      any("chosen over 1 other ways (water bath)" in c["reason"] and c["status"] == "pass" for c in rows(d, module="M01")))
d5 = design(lambda x: x["modules"][0].pop("alternatives"))
check("a choice without an alternative cannot be followed", any("no other way of doing the task is named" in c["reason"] for c in rows(d5, module="M01", status="unknown")))
d6 = design(lambda x: (x["modules"][0].pop("alternatives"), x["modules"][0].update(selection={"given": True, "why": "the request names a dry block"})))
check("a way the request fixes needs none", any("the request fixes the way" in c["reason"] and c["status"] == "pass" for c in rows(d6, module="M01")))

check("the device is set against what the task needs, row by row", any("1 rows set what the task needs" in c["reason"] and c["status"] == "pass"
                                                                           for c in rows(d, module="M01")))
d7 = design(lambda x: x["modules"][0]["equipment"].update(fit=[]))
check("without rows nothing shows that the device suits", any("equipment.fit has no rows" in c["reason"] for c in rows(d7, module="M01", status="unknown")))
d8 = design(lambda x: x["modules"][0]["equipment"].update(fit=[{"for": "R01", "needs": "120 s timer", "basis": "open"}]))
check("a row that is open leaves what it is for not shown, and a condition without a row is named",
      any("no row for the conditions: temperature" in c["reason"] for c in rows(d8, module="M01", status="unknown"))
      and any("is not shown to meet it" in c["reason"] for c in rows(d8, requirement="R01", status="unknown")))

text, page = CT.description(d2, d2["modules"][0]), CT.system(d2)
check("the description carries the safety notes with their ids and the open values to stage 2, and not the plan of the requirements: a change "
      "of a plan leaves the input of stage 2 as it is",
      "M01-N1: the block is hot" in text and "M01-N2: the lift can pinch" in text and "U01: the viscosity of the content" in text
      and "stands in the block for 120 s" not in text, text[-900:])
check("system.md has the records of the requirements, the open values, the ways considered and the fit of the devices",
      all(x in page for x in ("| met when | shown by | bound | from | rev |", "R04 / request, workflow step 2".replace("R04", "R01"), "## Open values",
                              "## Ways considered", "## Equipment fit", "| water bath |",
                              "R01: why: the content dissolves at 60 C within 2 min. assumes: tubes are closed. conditions: one batch of 2 tubes")), page[:1500])

CC = importlib.util.spec_from_file_location("check_cad", FLOW.REPO / "2_cad" / "check_cad.py")
CAD = importlib.util.module_from_spec(CC)
CC.loader.exec_module(CAD)
T = {"schema": "cadtwin.trace.v3", "parts": [{"id": "P01", "name": "Cover", "source": "make", "requirements": ["M01-R01"], "material": "PC", "method": "bent sheet"},
                                              {"id": "P02", "name": "Block", "source": "buy", "requirements": ["M01-R01"]}],
     "cautions": [{"id": "K01", "part": "P02", "kind": "safety"}],
     "explain": {"summary": "x", "steps": [{"n": 1, "text": "y"}],
                 "motions": [{"name": "lift", "type": "prismatic", "parts": ["P02"], "axis": [0, 0, 1], "range": [0, 100], "unit": "mm",
                              "drive": {"force_n": 40, "speed": 100, "basis": "source"}},
                             {"name": "door", "type": "prismatic", "parts": ["P01"], "axis": [1, 0, 0], "range": [0, 100], "unit": "mm", "drive": None}]},
     "safety": [{"note": "M01-N1", "parts": ["P01"], "how": "the cover closes the block"}, {"note": "M01-N2", "caution": "K01", "how": "left to the person"}],
     "access": {"assembly": "the block first, then the cover", "maintenance": [{"what": "the block is cleaned", "part": "P02", "how": "from the front"}]}}
notes = [{"id": "M01-N1", "text": "hot"}, {"id": "M01-N2", "text": "pinch"}]
got = CAD.told(T, ["Cover", "Block"], {"safety": notes})
check("review: safety notes answered by parts or by a caution, and a stated access, leave nothing to list",
      got["safety_not_answered"] == [] and got["access_not_stated"] == [], got)
T2 = {**T, "safety": [{"note": "M01-N1", "parts": ["P09"]}], "access": {"assembly": "x"}}
got2 = CAD.told(T2, ["Cover", "Block"], {"safety": notes})
check("review: a note answered by a part the record does not have, a note left out and an access without maintenance are listed",
      got2["safety_not_answered"] == ["M01-N1", "M01-N2"] and len(got2["access_not_stated"]) == 1, got2)
check("review: a module that came without these notes is not held against them", "safety_not_answered" not in CAD.told(T, ["Cover", "Block"], {"motions": ["lift"]}))
table, scope = CAD.review({**got, "overlaps": [], "invalid": [], "motions_not_checked": [], "motion_overlaps": []}, T)
by = {r["id"]: r for r in table}
check("review: the findings stand under the criteria of an embodiment review; what no tool looks at is `stated`, a motion without a drive is open",
      [r["id"] for r in table] == ["function", "motion", "layout", "interfaces", "drive", "safety", "access", "simplification"]
      and by["safety"]["status"] == by["access"]["status"] == "stated" and by["drive"]["status"] == "unknown" and "door" in by["drive"]["note"]
      and by["layout"]["status"] == "pass", by)
table3, scope3 = CAD.review({**got, "made_parts_simplified": ["Cover"], "bought_without_source": []}, T)
check("review: a made part whose record says what is left out of its shape is stated, as the prompt asks, and does not fail the CAD",
      {r["id"]: r["status"] for r in table3}["simplification"] == "stated" and "omitted from 1 made parts" in scope3["not_covered"][-1]
      and {r["id"]: r["status"] for r in CAD.review({**got, "bought_without_source": []}, T)[0]}["simplification"] == "pass", (table3, scope3))
table2, _ = CAD.review({**got2, "overlaps": [{"a": "x", "b": "y"}]}, T2)
check("review: a finding under a criterion fails it", {r["id"]: r["status"] for r in table2} | {} and
      {r["id"]: r["status"] for r in table2}["safety"] == "fail" and {r["id"]: r["status"] for r in table2}["layout"] == "fail")
check("review: the CAD says what it covers and what it leaves to a manufacturing design",
      "material and way of making for 1 of 1 made parts" in scope["covered"][3] and "tolerance classes of made parts" in scope["not_covered"])

p = TMP / "proj"
(p / "system").mkdir(parents=True)
(p / "modules" / "M01_station" / "opus" / "work").mkdir(parents=True)
RI.write_json(p / "modules" / "M01_station" / "opus" / "work" / "trace.json", {**T, "margins": [
    {"requirement": "M01-R01", "what": "holes", "needs": 2, "has": 2, "unit": "", "sense": "at_least", "basis": "source"}]})
RI.write_json(p / "modules" / "M01_station" / "opus" / "work" / "cad_check.json", {"problems": [], "criteria": table})
doc = {"model": "opus", "stages": {"concept": {"version": "c1"}},
       "modules": [{"id": "M01", "folder": "modules/M01_station", "cad": {"version": "k1"}, "sim": {"version": "s1", "verdict": {"verified": True, "open": []}}}]}
steps = [{"n": 1, "step": 1, "state": "shown"}, {"n": 2, "step": 1, "state": "shown"}]
checks = [{"id": "S01", "check": "inside_space", "status": "pass", "reason": "inside"}, {"id": "S02", "check": "end_state", "status": "pass", "reason": "ends"}]


def said(*rows_):
    (p / "decisions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows_), encoding="utf-8")


def judged():
    return {r["id"]: r for r in SY.verification(p, d, doc, checks, steps, "v1")["requirements"]}


MET = {**{r["id"]: CT.crit_hash(r) for r in d["requirements"]}, **{q["id"]: CT.need_hash(q) for q in d["modules"][0]["requires"]}}
said({"stage": "concept", "module": None, "action": "accept", "by": "person", "of": {"concept": "c1"}, "requirements": MET},
     {"stage": "cad", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k1"}, "requirements": MET},
     {"stage": "sim", "module": "M01", "action": "submit", "by": "person", "of": {"cad": "k1", "model": "m0"}},
     {"stage": "sim", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k1", "model": "s1"}, "requirements": MET})
V = judged()
whole = RI.read_json(p / "system" / "verification.json")
check("verification: a requirement shown by the replay passes on positions when every row of its step is shown, with the file and the version of "
      "every check and what the result was made against",
      V["R01"]["result"] == "pass" and V["R01"]["how"] == "tool" and V["R01"]["checked"] == "positions"
      and {e["version"] for e in V["R01"]["evidence"]} == {"c1", "k1", "v1"} and whole["of"]["cad"] == {"M01": "k1"}
      and {e["file"] for e in V["R01"]["evidence"]} >= {"concept/design.json", "modules/M01_station/opus/work/trace.json", "system/workflow.json"}
      and V["R01"]["judged"]["requirement"] == CT.req_hash(d["requirements"][0]) and V["R01"]["judged"]["cad"] == {"M01": "k1"}
      and V["R01"]["judged"]["system"] == "v1", V["R01"])
check("verification: where a requirement is in the CAD is said apart from whether it is met: what the module needs for it, with the parts that carry it",
      V["R01"]["link"] == {"status": "linked", "modules": ["M01"], "derived": [{"id": "M01-R01", "module": "M01", "text": "holds two tubes",
                                                                                "parts": ["P01", "P02"], "status": "linked", "why": None, "rev": 1}]}
      and V["R03"]["link"]["status"] == "not_linked" and whole["linked"]["linked"] == 1, (V["R01"]["link"], V["R03"]["link"]))
check("verification: a requirement of the space rests on the checks of the placed boxes", V["R02"]["result"] == "pass" and V["R02"]["checked"] == "positions")
check("verification: a requirement a person confirms at the CAD passes when the person accepted that CAD as it is now",
      V["R03"]["result"] == "pass" and V["R03"]["how"] == "person", V["R03"])
check("verification: the plan of a requirement names the checks that test what counts as met; each is listed with its stage, what it compares and "
      "how it went, and only they decide",
      [(x["name"], x["stage"], x["status"]) for x in V["R01"]["checks"]] == [("replay", "system", "pass")] and V["R01"]["bound"] is True
      and "the rows of the batch" in V["R01"]["checks"][0]["tests"] and "1 checks named by its plan passed (replay)" in V["R01"]["why"]
      and [(x["name"], x["status"]) for x in V["R02"]["checks"]] == [("layout", "pass")], (V["R01"]["checks"], V["R01"]["why"]))
check("verification: a requirement that only a test on the real device shows is not run here, and says that it lies outside",
      V["R04"]["result"] == "not_run" and V["R04"]["outside"] is True)
check("verification: with every stage accepted by the person on these versions the system counts as validated by the person",
      whole["validation"]["validated"] is True and whole["validation"]["on_behalf"] == 0 and whole["counts"]["pass"] == 3
      and whole["validation"]["missing"] == [])
said({"stage": "concept", "module": None, "action": "accept", "by": "person", "of": {"concept": "c1"}, "requirements": MET})
judged()
one = RI.read_json(p / "system" / "verification.json")["validation"]
check("verification: an acceptance of stage 1 alone does not validate the system: the stages no acceptance is recorded for are named",
      one["validated"] is False and one["missing"] == ["cad M01", "sim M01"] and "no acceptance is recorded for: cad M01, sim M01" in one["note"], one)
said({"stage": "concept", "module": None, "action": "accept", "by": "person", "of": {"concept": "c1"}, "requirements": MET},
     {"stage": "cad", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k1"}, "requirements": MET},
     {"stage": "sim", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k1", "model": "s0"}, "requirements": MET})
judged()
check("verification: an acceptance of an earlier model does not validate the system, although its CAD is the same",
      RI.read_json(p / "system" / "verification.json")["validation"]["validated"] is False)
d_t = _copy.deepcopy(d)
d_t["requirements"][0].update(limit=120, unit="s")
d_t["requirements"][0]["verify"] = {"by": "replay", "at": "system", "checks": ["replay", "time"], "sense": "at_least", "operations": ["O02"]}
CT.bind(d_t)
steps_t = [{"n": 1, "step": 1, "state": "shown", "operation": "O01", "seconds": 4.0}, {"n": 2, "step": 1, "state": "shown", "operation": "O02", "seconds": 120.0},
           {"n": 3, "step": 1, "state": "shown", "operation": "O02", "seconds": 120.0}]
said({"stage": "cad", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k1"}, "requirements": {**MET, "R01": CT.crit_hash(d_t["requirements"][0])}})


def timed():
    return {r["id"]: r for r in SY.verification(p, d_t, doc, checks, steps_t, "v1", write=False)["requirements"]}["R01"]


t1 = timed()
check("verification: a duration the requirement states is measured in the replay, for the operations its plan names, against its limit",
      t1["result"] == "pass" and [(x["name"], x["status"]) for x in t1["checks"]] == [("replay", "pass"), ("time", "pass")]
      and "the shortest lasts 120 s; the requirement asks for at least 120 s" in [e for e in t1["evidence"] if e.get("name") == "time"][0]["reason"], t1["why"])
d_t["requirements"][0].update(limit=3600, accept="each of the 2 tubes stands in the block for at least 3600 s")
d_t["requirements"][0]["verify"].pop("for")
CT.bind(d_t)
said({"stage": "cad", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k1"}, "requirements": {**MET, "R01": CT.crit_hash(d_t["requirements"][0])}})
t2 = timed()
check("verification: with the criterion raised to 3600 s and the plan written again for it, the same replay of 120 s fails the requirement: the new "
      "criterion is what is tested",
      t2["result"] == "fail" and "system time" in t2["why"] and [e for e in t2["evidence"] if e.get("name") == "time"][0]["value"] == 120.0, t2["why"])
d_t["requirements"][0].update(limit=5, unit="min", accept="one batch is over within 5 min")
d_t["requirements"][0]["verify"] = {"by": "check", "at": "system", "checks": ["time"], "sense": "at_most", "span": "batch"}
CT.bind(d_t)
said({"stage": "cad", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k1"}, "requirements": {**MET, "R01": CT.crit_hash(d_t["requirements"][0])}})
for s_, at_ in zip(steps_t, (0.0, 10.0, 140.0)):
    s_["start_s"] = at_
t3 = timed()
steps_t[2]["start_s"] = 200.0
t4 = timed()
check("verification: the time of the whole batch, from its first row to the end of its last, is measured against a limit when the plan says `span: batch`",
      t3["result"] == "pass" and "the 3 rows of the batch last 260 s" in [e for e in t3["evidence"] if e.get("name") == "time"][0]["reason"]
      and t4["result"] == "fail" and [e for e in t4["evidence"] if e.get("name") == "time"][0]["value"] == 320.0, (t3["why"], t4["why"]))
ok_t = design(lambda x: (x["requirements"][0].update(limit=2, unit="h"), x["requirements"][0]["verify"].update(checks=["time"], sense="at_most", span="batch")))
no_t = design(lambda x: (x["requirements"][0].update(limit=2, unit="h"), x["requirements"][0]["verify"].update(checks=["time"], sense="at_most", span="all")))
check("the check `time` over the whole batch needs no operations; another span is not taken",
      "the check `time` needs" not in str(ok_t["checks"][0].get("reason")) and "time" in ok_t["requirements"][0]["verify"]["checks"]
      and "the check `time` needs a numeric limit" in str(no_t["checks"][0].get("reason")), (ok_t["checks"][0], no_t["checks"][0]))
bad_t = design(lambda x: x["requirements"][0]["verify"].update(checks=["replay", "time"]))
check("the check `time` needs a limit in a unit of time, a sense and the operations whose time is meant",
      bad_t["checks"][0]["status"] == "fail" and "the check `time` needs a numeric limit" in bad_t["checks"][0]["reason"], bad_t["checks"][0]["reason"])
said({"stage": "concept", "module": None, "action": "accept", "by": "person", "of": {"concept": "c1"}, "requirements": MET},
     {"stage": "cad", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k1"}, "requirements": MET},
     {"stage": "sim", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k1", "model": "s1"}, "requirements": MET})
V = judged()
whole = RI.read_json(p / "system" / "verification.json")
said({"stage": "concept", "module": None, "action": "accept", "by": "person", "of": {"concept": "c1"}, "requirements": MET},
     {"stage": "cad", "module": "M01", "action": "accept", "by": "9e_test", "of": {"cad": "k1"}, "requirements": MET})
V = judged()
whole = RI.read_json(p / "system" / "verification.json")
check("verification: accepted in the person's place, it is not confirmed and the system is not validated",
      V["R03"]["result"] == "inconclusive" and "9e_test" in V["R03"]["why"] and whole["validation"]["validated"] is False
      and "9e_test" in whole["validation"]["note"], V["R03"])
said({"stage": "cad", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k0"}, "requirements": MET})
V0 = judged()
check("verification: an acceptance of an earlier version does not confirm this one, and the numbers of that CAD are not taken as looked at",
      V0["R03"]["result"] == "inconclusive" and "another version" in V0["R03"]["why"] and V0["R01"]["result"] == "inconclusive"
      and "no acceptance of this CAD stands" in [e for e in V0["R01"]["evidence"] if e.get("name") == "margin"][0]["reason"], (V0["R03"]["why"], V0["R01"]["why"]))
said({"stage": "cad", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k0"}, "requirements": MET},
     {"stage": "cad", "module": "M01", "action": "edit", "by": "person", "from": {"cad": "k0"}, "of": {"cad": "k1"}, "result": "applied"})
check("verification: a change the person decided after accepting carries the acceptance on to the version it ended on",
      judged()["R03"]["result"] == "pass")
said({"stage": "cad", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k0"}, "requirements": MET},
     {"stage": "cad", "module": "M01", "action": "edit", "by": "person", "from": {"cad": "k0"}, "of": {"cad": "k1"}, "result": "failed"})
check("verification: a change that did not go through carries nothing on", judged()["R03"]["result"] == "inconclusive")
said({"stage": "cad", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k1"}, "requirements": {**MET, "R03": "an earlier wording"}})
check("verification: an acceptance made before what counts as met was changed does not confirm the requirement as it stands now",
      judged()["R03"]["result"] == "inconclusive" and "before what counts as met" in judged()["R03"]["why"], judged()["R03"]["why"])
said({"stage": "cad", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k1"}})
check("verification: an acceptance that does not say what counted as met leaves the numbers of the CAD undecided",
      judged()["R01"]["result"] == "inconclusive" and "does not say what counted as met" in str(judged()["R01"]["evidence"]))
said()
check("verification: with no acceptance recorded it was not run", judged()["R03"]["result"] == "not_run")
said({"stage": "cad", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k1"}, "requirements": MET})
d_n = _copy.deepcopy(d)
d_n["requirements"][0]["verify"].pop("checks")
keep_n, d = d, d_n
check("verification: a plan that names no check decides nothing: records of where the requirement is carried are not a test of it",
      judged()["R01"]["result"] == "inconclusive" and "names no check" in judged()["R01"]["why"] and judged()["R01"]["how"] is None, judged()["R01"]["why"])
d_n["requirements"][0]["verify"].update(checks=["replay"], uncovered=["the temperature the content reaches"])
CT.bind(d_n)
check("verification: what no check covers keeps the requirement undecided, whatever the named checks show",
      judged()["R01"]["result"] == "inconclusive" and "no check covers: the temperature" in judged()["R01"]["why"], judged()["R01"]["why"])
d_n["requirements"][0]["verify"].pop("uncovered")
d_n["requirements"][0]["accept"] = "each of the 2 tubes stands in the block for 300 s"
check("verification: after what counts as met was changed the checks chosen for the old wording decide nothing",
      judged()["R01"]["result"] == "inconclusive" and "changed after its checks were chosen" in judged()["R01"]["why"]
      and judged()["R01"]["bound"] is False, judged()["R01"]["why"])
CT.bind(d_n)
check("verification: a plan that keeps the mark of the earlier wording is not marked again by the tool", judged()["R01"]["bound"] is False)
d_n["requirements"][0]["verify"].pop("for")
CT.bind(d_n)
check("verification: stated again for the new wording, they decide again, against an acceptance of the CAD that knows the new wording",
      judged()["R01"]["result"] == "inconclusive" and "worked out before what counts as met" in str(judged()["R01"]["evidence"]))
said({"stage": "cad", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k1"}, "requirements": {**MET, "R01": CT.crit_hash(d_n["requirements"][0])}})
check("verification: and pass once the person accepted the CAD against it", judged()["R01"]["result"] == "pass", judged()["R01"]["why"])
d_n["requirements"][0]["verify"]["checks"] = ["replay", "run"]
CT.bind(d_n)
check("verification: a named check that has not looked at it yet leaves it undecided: the others do not stand in for it",
      judged()["R01"]["result"] == "inconclusive" and "not checked yet: run" in judged()["R01"]["why"], judged()["R01"]["why"])
d = keep_n
said({"stage": "cad", "module": "M01", "action": "accept", "by": "person", "of": {"cad": "k1"}, "requirements": MET})
steps[1]["state"] = "missing"
check("verification: a row of its step that nothing carries out fails the requirement", judged()["R01"]["result"] == "fail")
steps[1]["state"] = "shown"
RI.write_json(p / "modules" / "M01_station" / "opus" / "work" / "cad_check.json", {"reads": None, "problems": ["the check did not finish: timeout"]})
check("verification: a check that did not finish is a run error, not a fail and not a pass", judged()["R01"]["result"] == "error" and "did not finish" in judged()["R01"]["why"])
RI.write_json(p / "modules" / "M01_station" / "opus" / "work" / "cad_check.json", {"problems": [], "criteria": table})
(p / "system" / "isaac").mkdir(exist_ok=True)
d_i = _copy.deepcopy(d)
d_i["requirements"][0]["verify"] = {"by": "simulation", "at": "isaac", "checks": ["run"]}
CT.bind(d_i)
keep, d = d, d_i
check("verification: a requirement that a run in the simulator shows is not run before that run", judged()["R01"]["result"] == "not_run")
RI.write_json(p / "system" / "isaac" / "state.json", {"status": "failed", "from": {"system": "v1"}, "note": "the runner ended with code 1 and left no report"})
check("verification: a run that left no report is a run error", judged()["R01"]["result"] == "error" and "left no report" in judged()["R01"]["why"])
RI.write_json(p / "system" / "isaac" / "report.json", {"of": "v1", "ran": [{"what": "x"}], "failed": [], "skipped": []})
check("verification: a run that says nothing about the rows or the modules of the requirement decides nothing for it",
      judged()["R01"]["result"] == "inconclusive" and "says nothing about them" in str(judged()["R01"]["evidence"]))
RI.write_json(p / "system" / "isaac" / "report.json", {"of": "v0", "ran": [{"what": "x", "row": 1, "level": "dynamic"}], "failed": [], "skipped": []})
RI.write_json(p / "system" / "isaac" / "state.json", {"status": "done", "from": {"system": "v0"}})
check("verification: a run of another version of the system does not count for this one",
      judged()["R01"]["result"] == "not_run" and RI.read_json(p / "system" / "verification.json")["isaac"]["current"] is False, judged()["R01"]["why"])
RI.write_json(p / "system" / "isaac" / "report.json", {"of": "v1", "ran": [{"what": "x", "row": 1, "level": "dynamic"}], "failed": [], "skipped": []})
check("verification: with the report of the run on this version it passes with forces", judged()["R01"]["result"] == "pass" and judged()["R01"]["checked"] == "forces")
RI.write_json(p / "system" / "isaac" / "report.json", {"of": "v1", "ran": [{"what": "x", "row": 1, "level": "dynamic"}], "skipped": [],
                                                      "failed": [{"what": "y", "row": 2, "kind": "expect", "why": "it left its place"}]})
check("verification: a row of its steps that fails in the run fails it; a failure of other rows does not",
      judged()["R01"]["result"] == "fail" and judged()["R02"]["result"] == "pass", judged()["R01"]["why"])
RI.write_json(p / "system" / "isaac" / "report.json", {"of": "v1", "ran": [{"what": "x", "row": 1, "level": "dynamic"}], "failed": [], "skipped": []})
d = d2
check("verification: a requirement that rests on an open value is inconclusive, whatever the replay shows",
      judged()["R01"]["result"] == "inconclusive" and "unknown" in judged()["R01"]["why"])
d = keep

judged()
state = SY.requirement_states(p, d, doc)
by_id = {x["id"]: x for x in state["rows"]}
check("list: each requirement with its link and its result as the system stage judged them; nothing is stale while nothing changed",
      state["file"] == "system/verification.json" and (by_id["R01"]["link"], by_id["R01"]["result"], by_id["R01"]["stale"]) == ("linked", "pass", False)
      and by_id["R04"]["outside"] is True and state["counts"]["stale"] == 0, state)
d_e = _copy.deepcopy(d)
d_e["requirements"][0]["accept"] = "each tube stands in the block for at least 120 s"
CT.stamp(d_e, d, "person", "t2")
st_e = {x["id"]: x for x in SY.requirement_states(p, d_e, doc)["rows"]}
check("list: after the plan of a requirement changed its result must be verified again, and only its",
      st_e["R01"]["stale"] is True and "rev 1 to 2" in st_e["R01"]["stale_why"] and st_e["R02"]["stale"] is False, st_e["R01"])
doc_k = _copy.deepcopy(doc)
doc_k["modules"][0]["cad"]["version"] = "k2"
st_k = {x["id"]: x for x in SY.requirement_states(p, d, doc_k)["rows"]}
check("list: after the CAD of a module changed, the results of the requirements it carries must be verified again",
      st_k["R01"]["stale"] is True and "the CAD of M01 changed since" in st_k["R01"]["stale_why"] and st_k["R03"]["stale"] is True, st_k["R01"])
d_m = _copy.deepcopy(d)
d_m["modules"][0]["size_m"] = [0.5, 0.3, 0.3]
st_m = {x["id"]: x for x in SY.requirement_states(p, d_m, doc)["rows"]}
check("list: after the design changed, what the system stage showed must be verified again", st_m["R02"]["stale"] is True and "the design changed" in st_m["R02"]["stale_why"])
(p / "system" / "verification.json").unlink()
live = SY.requirement_states(p, d, doc)
check("list: before the system stage has run the links are worked out and what it shows is not run; nothing is written",
      live["file"] is None and {x["id"]: x for x in live["rows"]}["R01"]["link"] == "linked"
      and {x["id"]: x for x in live["rows"]}["R01"]["result"] == "not_run" and not (p / "system" / "verification.json").exists(), live["rows"][0])

import types  # noqa: E402

q = TMP / "edit"
(q / "concept" / "logs").mkdir(parents=True)
RI.write_json(q / "project.json", {"name": "edit", "model": "opus", "entry": "workflow"})
d0 = design()
CT.stamp(d0, None, "agent", "t0")
CT.write(q / "concept" / "design.json", d0)
(q / "concept" / "READY").write_text("", encoding="utf-8")
RI.write_json(q / "concept" / "logs" / "session.json", {"session_id": "s"})
said_ = []
RI.write_json(q / "edit.json", {"requirements": [{"id": "R01", "accept": "each tube stands in the block for at least 120 s",
                                                    "verify": {"by": "replay", "at": "system", "conditions": "two batches"}},
                                                   {"id": "M01-R01", "rationale": "two tubes are one batch"}]})
rc = FLOW.concept_edit(q, types.SimpleNamespace(edit=str(q / "edit.json"), by="9e_test"), said_.append)
d1e = CT.read(q / "concept" / "design.json")
row = [json.loads(x) for x in (q / "decisions.jsonl").read_text(encoding="utf-8").splitlines()][-1]
check("edit: the person's fields are written at once, the version goes up with who changed what, the pages are written again and the decision is kept",
      rc == 0 and d1e["requirements"][0]["accept"].endswith("at least 120 s") and d1e["requirements"][0]["rev"] == 2
      and d1e["requirements"][0]["history"][-1]["by"] == "9e_test" and d1e["requirements"][0]["history"][-1]["change"] == "changed: accept, verify"
      and d1e["modules"][0]["requires"][0]["rationale"] == "two tubes are one batch" and d1e["requirements"][1]["rev"] == 1
      and "at least 120 s" in (q / "concept" / "system.md").read_text(encoding="utf-8") and (q / "concept" / "logs" / "design_before_edit_1.json").exists()
      and row["action"] == "edit" and row["by"] == "9e_test" and row["of"]["concept"], (rc, said_))
for bad_, word in (({"requirements": [{"id": "R01", "text": "warm every tube for 5 min"}]}, "--reply"), ({"requirements": [{"id": "R77", "accept": "x"}]}, "no requirement R77"),
                   ({"requirements": [{"id": "M01-R01", "binding": "result"}]}, "does not change M01-R01.binding")):
    RI.write_json(q / "edit.json", bad_)
    try:
        FLOW.concept_edit(q, types.SimpleNamespace(edit=str(q / "edit.json"), by=None), said_.append)
        got_ = ""
    except SystemExit as e:
        got_ = str(e.code)
    check(f"edit: refused with the reason ({word})", word in got_ and CT.read(q / "concept" / "design.json") == d1e, got_)

place_ = next(m for m in d1e["modules"] if m.get("place"))
mid_, mdir_ = place_["id"], q / "modules" / f"{place_['id']}_{place_['name']}"
FLOW.concept_accept(q, said_.append)
(mdir_ / "opus" / "work").mkdir(parents=True)
(mdir_ / "opus" / "work" / "cad.txt").write_text("drawn", encoding="utf-8")
RI.write_json(mdir_ / "opus" / "logs" / "session.json", {"step": "model.step"})
RI.write_json(q / "edit.json", {"places": [{"id": mid_, "x": place_["place"]["x"] + 0.05, "y": place_["place"]["y"], "yaw_deg": 180}]})
rc = FLOW.concept_edit(q, types.SimpleNamespace(edit=str(q / "edit.json"), by=None, retry=False), said_.append)
d2e = CT.read(q / "concept" / "design.json")
now_ = next(m for m in d2e["modules"] if m["id"] == mid_)
check("a module moved on the layout: its CAD stays where it is, knows where it was drawn, and does not wait for the new numbers of its description",
      rc == 0 and now_["place"]["yaw_deg"] == 180 and (mdir_ / "opus" / "work" / "cad.txt").is_file() and not (mdir_ / "text" / FLOW.AF.DESCRIBED).exists()
      and RI.read_json(mdir_ / "opus" / "work" / "drawn_at.json")["place"] == place_["place"] and "The person moved it there" in (mdir_ / "text" / RI.TEXT_FILE).read_text(encoding="utf-8")
      and (q / "concept" / "DONE").is_file(), (rc, said_[-3:], sorted(x.name for x in (mdir_ / "text").glob("*"))))

print(json.dumps({"passed": sum(ok), "total": len(ok)}))
sys.exit(0 if all(ok) else 1)
