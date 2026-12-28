import os as _os; _os.environ.setdefault("SHAPE_REVIEW", "off"); _os.environ.setdefault("SHAPE_KEPT", "off")
import copy
import json
import sys
import tempfile
import types
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import run as FLOW  # noqa: E402
import run_interview as RI  # noqa: E402
import system as SY  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="cadtwin_links_test_")).resolve()
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


CT = FLOW.concept_tool()


def req(i, text, group, by, at, binding=None):
    return {"id": i, "text": text, "group": group, "level": "must", "accept": "it holds", "verify": {"by": by, "at": at}, "source": "request",
            "rationale": "the task needs it", **({"binding": binding} if binding else {})}


def way(i, f, name, how, r):
    return {"id": f, "text": i, "requirements": r, "given": "the request names it",
            "candidates": [{"id": f + "-A", "name": name, "principle": how, "meets": [{"requirement": x, "status": "yes", "why": "it does", "basis": "estimate"} for x in r]}]}


FIVE = [{"on": a, "status": "ok", "why": "they agree"} for a in CT.ASPECTS]
D = CT.check({
    "schema": CT.SCHEMA,
    "requirements": [req("R01", "warm every tube for 2 min", "workflow", "replay", "system", "as_written"), req("R02", "it fits the bench", "space", "check", "system")],
    "functions": [way("bring the content of a tube to 60 C", "F01", "dry block heater", "the tube stands in a heated metal well", ["R01"]),
                  way("move a tube between the rack and the block", "F02", "lift with a gripper", "a vertical slide carries a gripper", ["R01"])],
    "combinations": [{"id": "K01", "picks": {"F01": "F01-A", "F02": "F02-A"}, "checks": FIVE, "verdict": "recommended",
                      "compare": [{"criterion": "X1", "says": "one device", "basis": "estimate"}]}],
    "selection": {"criteria": [{"id": "X1", "name": "parts", "why": "fewer parts"}], "recommended": "K01", "why": "The request names both."},
    "modules": [{"id": "M01", "name": "station", "title": "Heating station", "kind": "new", "needs_cad": True, "role": "process", "requirements": ["R01", "R02"],
                 "realizes": ["F01-A", "F02-A"], "purpose": "Warms tubes.", "principle": "A heated block and a lift.",
                 "components": [{"id": "C01", "name": "block", "role": "warms", "source": "buy"}], "sequence": ["a tube is set in"],
                 "motions": [{"name": "lift", "type": "prismatic", "range": "0.1 m"}], "input_state": "closed tube", "output_state": "closed tube",
                 "requires": [{"id": "M01-R01", "text": "holds two tubes", "from": ["R01"]}, {"id": "M01-R02", "text": "the lift reaches the block", "from": ["R01"]}],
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
        {"id": "O03", "step": 1, "kind": "transfer", "item": "I01", "from": "S02", "to": "S01", "by": "M01", "motions": ["lift"], "text": "back"}]})
T = {"schema": "cadtwin.trace.v3",
     "parts": [{"id": "P01", "name": "Lift", "source": "make", "function": "Carries the gripper up and down.", "requirements": ["M01-R02"]},
               {"id": "P02", "name": "Block", "source": "buy", "function": "Holds the tube in a heated well.", "requirements": ["M01-R01", "R01"]},
               {"id": "P03", "name": "Plate", "source": "make", "function": "Carries everything.", "requirements": ["M01-R01"]}],
     "explain": {"summary": "x", "motions": [{"name": "lift", "type": "prismatic", "parts": ["P01"], "axis": [0, 0, 1], "range": [0, 100], "unit": "mm"}],
                 "steps": [{"n": 1, "text": "down", "operation": "O01", "motion": "lift", "to": 80}, {"n": 2, "text": "up", "operation": "O01", "motion": "lift", "to": 0},
                           {"n": 3, "text": "back", "operation": "O03", "motion": "lift", "to": 80}]},
     "ways": [{"id": "F01-A", "parts": ["P02"], "how": "the block has the well"}, {"id": "F02-A", "parts": ["P01"], "how": "the slide carries the gripper"}],
     "margins": [{"requirement": "M01-R02", "what": "lift stroke", "needs": 80, "has": 100, "unit": "mm", "sense": "at_least", "basis": "source"}]}
p = TMP / "proj"
W = p / "modules" / "M01_station" / "opus" / "work"
W.mkdir(parents=True)
(p / "system" / "isaac").mkdir(parents=True)
RI.write_json(W / "trace.json", T)
RI.write_json(W / "cad_check.json", {"reads": True, "problems": [], "criteria": []})
RI.write_json(W / "contract.json", {"default_body": "base", "bodies": [{"name": "base", "select": [{"name": "Block"}]}, {"name": "lift_body", "select": [{"name": "Lift"}]}],
                                    "joints": [{"name": "lift_z", "type": "prismatic", "parent": "base", "child": "lift_body",
                                                "evidence": [{"kind": "document", "ref": "lift", "text": "the lift"}]}]})
doc = {"model": "opus", "stages": {"concept": {"version": "c1"}, "system": {"version": "v1", "workflow": "system/workflow.json"}},
       "modules": [{"id": "M01", "folder": "modules/M01_station", "cad": {"version": "k1"}, "sim": {"version": "s1"}}]}


def rows(**change):
    out = [{"n": n, "step": 1, "sample": 1 + (n - 1) // 3, "operation": f"O0{1 + (n - 1) % 3}", "module": "M01", "state": "shown", "why": None, "check": None}
           for n in range(1, 7)]
    for n, v in change.items():
        out[int(n[1:]) - 1].update(v)
    return out


def chk(i, kind, status="fail", reason="it fails", modules=("M01",), **select):
    return {"id": i, "check": kind, "status": status, "modules": list(modules), "reason": reason, "select": select or None}


def table(checks, steps, design=D):
    return SY.verification(p, design, doc, checks, steps, "v1", write=False)


L = SY.links(p, D, doc, rows())
r1 = L["requirements"][0]
check("links: the function of a requirement and the candidate taken for it, with its principle and the module that carries it out",
      r1["function"][0] == {"id": "F01", "text": "bring the content of a tube to 60 C", "modules": ["M01"],
                            "candidate": {"id": "F01-A", "name": "dry block heater", "how": "the tube stands in a heated metal well", "stands": "kept"}}, r1["function"])
s1 = r1["structure"][0]
check("links: the structure: what the module needs for it, the parts that provide each with what the part does, and the body of the model it is in",
      (s1["module"], s1["how"]) == ("M01", "A heated block and a lift.")
      and s1["needs"][0] == {"id": "M01-R01", "text": "holds two tubes", "parts": [
          {"id": "P02", "name": "Block", "does": "Holds the tube in a heated well.", "body": "base"},
          {"id": "P03", "name": "Plate", "does": "Carries everything.", "body": "base"}]}
      and s1["needs"][1]["parts"] == [{"id": "P01", "name": "Lift", "does": "Carries the gripper up and down.", "body": "lift_body"}]
      and [x["id"] for x in s1["parts"]] == ["P02"] and s1["ways"][0] == {"id": "F01-A", "parts": ["P02"], "how": "the block has the well"}, s1)
o1 = r1["behaviour"][0]["operations"][0]
check("links: the behaviour: the workflow step, its operations, the motion with the joint and body of the model and the parts it moves, the steps of the "
      "CAD record and the rows of the replay",
      r1["behaviour"][0]["text"] == "warm every tube" and (o1["id"], o1["by"], o1["from"], o1["to"]) == ("O01", "M01", "S01", "S02")
      and o1["motions"] == [{"name": "lift", "joint": "lift_z", "body": "lift_body", "parts": ["P01"]}] and o1["cad_steps"] == [1, 2]
      and [x["n"] for x in o1["rows"]] == [1, 4] and r1["behaviour"][0]["operations"][1]["seconds"] == 120, o1)
check("links: the same from the other end: a row, a body and a joint lead back to the operation, the parts and the motion",
      L["index"]["rows"]["4"] == {"operation": "O01", "step": 1, "sample": 2, "requirement": "R01", "module": "M01"}
      and L["index"]["bodies"]["M01"] == {"base": ["P02", "P03"], "lift_body": ["P01"]}
      and L["index"]["joints"]["M01"]["lift_z"] == {"motion": "lift", "body": "lift_body", "type": "prismatic"}, L["index"])
check("links: a requirement no step and no function names has its modules and nothing else", L["requirements"][1]["behaviour"] == [] and L["requirements"][1]["function"] == []
      and L["requirements"][1]["structure"][0]["needs"] == [])
RI.write_json(p / "system" / "workflow.json", {"steps": rows()})
name = SY.write_links(p, D, doc)
first = (p / "links.json").stat().st_mtime_ns
SY.write_links(p, D, doc)
check("links: links.json is written for the project and left alone while nothing changed",
      name == "links.json" and RI.read_json(p / "links.json")["schema"] == "cadtwin.links.v1" and (p / "links.json").stat().st_mtime_ns == first
      and RI.read_json(p / "links.json")["of"] == {"concept": "c1", "cad": {"M01": "k1"}, "sim": {"M01": "s1"}, "system": "v1"})

check("problems: none while every check passes", table([chk("S01", "operation", "pass", row=1)], rows())["problems"] == [])
hit = {"state": "collides", "why": "I01.1 would be met by lift_body"}
V = table([chk("S01", "operation", reason="row 1 (O01): I01.1 would be met by lift_body of M01 1.0 s into the operation", row=1, module="M01", body="lift_body", item="I01.1"),
           chk("S04", "operation", reason="row 4 (O01): I01.2 would be met by lift_body of M01 1.0 s into the operation", row=4, module="M01", body="lift_body", item="I01.2")],
          rows(n1=hit, n4=hit))
q = V["problems"][0]
check("problems: rows of the batch that fail in the same way are one problem, with the checks and rows it stands for",
      len(V["problems"]) == 1 and (q["id"], q["severity"], q["found_at"], q["kind"], q["rows"], q["checks"]) == ("PB01", "fail", "system", "collides", [1, 4], ["S01", "S04"]), q)
check("problems: it is followed back from the requirement through the function, the candidate taken, the module and what it needs, the operation, the body of "
      "the model and its parts, each with its id and what it does",
      [(c["kind"], c["id"]) for c in q["chain"]] == [("requirement", "R01"), ("function", "F01"), ("candidate", "F01-A"), ("function", "F02"), ("candidate", "F02-A"),
                                                     ("module", "M01"), ("need", "M01-R02"), ("operation", "O01"), ("body", "lift_body"), ("part", "P01"), ("item", "I01.1")]
      and q["chain"][-2] == {"kind": "part", "id": "P01", "module": "M01", "text": "Lift: Carries the gripper up and down."} and q["requirements"] == ["R01"]
      and q["elements"] == {"module": "M01", "body": "lift_body", "operation": "O01", "item": "I01.1", "items": ["I01.1", "I01.2"], "parts": ["P01"]}, q["chain"])
check("problems: it names the stage to go back to and why, and the fix recommended for that stage: a command of the flow with its words and what follows",
      q["back_to"] == {"stage": "cad", "module": "M01", "name": "stage 2 (CAD)", "why": "the shape of the moving part and the targets of its steps are drawn and "
                       "explained in the CAD of this module; the model only plays them", "cause": "candidate"}
      and (q["fix"]["stage"], q["fix"]["module"], q["fix"]["args"], q["fix"]["paid"], q["fix"]["then"]) == ("cad", "M01", ["--reply"], True, ["cad M01 --proceed", "sim M01", "system"])
      and q["fix"]["text"] == "A check of the system stage fails at rows 1, 4 of the batch (O01: into the block): I01.1 would be met by lift_body of M01 1.0 s into the "
      "operation. It concerns lift_body (Lift), which serves M01-R02. It stands in the way of R01. The check shows what fails, not what causes it: find out first whether the cause lies here, and if it lies elsewhere change nothing and say where it lies. Correct the step targets of this operation or "
      "the shape of the part so that it does not reach into the item. Change only what this needs and keep everything else as it is."
      and [(a["stage"], a["module"]) for a in q["also"]] == [("sim", "M01"), ("concept", None)], q["fix"])
check("problems: the requirement it stands in the way of names it", next(x for x in V["requirements"] if x["id"] == "R01")["problems"] == ["PB01"]
      and next(x for x in V["requirements"] if x["id"] == "R02")["problems"] == [] and V["links_file"] == "links.json")
q8 = table([chk("S01", "operation", reason="row 1 (O01): I01.1 would be met by lift_body of M01 1.0 s into the operation", row=1, module="M01", body="lift_body", item="I01.1"),
            chk("S06", "operation", reason="row 3 (O03): I01.1 would be met by lift_body of M01 0.5 s into the operation", row=3, module="M01", body="lift_body", item="I01.1")],
           rows(n1=hit, n3=hit))["problems"]
check("problems: a part of the model that fails in the same way in several operations is one problem with one fix that names each of them",
      len(q8) == 1 and q8[0]["elements"]["operations"] == ["O01", "O03"] and q8[0]["rows"] == [1, 3] and q8[0]["reason"].endswith("The same in O03.")
      and [c["id"] for c in q8[0]["chain"] if c["kind"] == "operation"] == ["O01", "O03"]
      and q8[0]["fix"]["text"].startswith("A check of the system stage fails in 2 operations. At row 1 of the batch (O01: into the block): I01.1 would be met by "
                                          "lift_body of M01 1.0 s into the operation. At row 3 of the batch (O03: back): I01.1 would be met by lift_body of M01 0.5 s "
                                          "into the operation. It concerns lift_body (Lift)")
      and "Correct the step targets of these operations or the shape of the part" in q8[0]["fix"]["text"], q8)
for cause, stage, word in (("no_step", "cad", "Explain this operation in `explain.steps`"), ("no_model", "cad", "so that the model gets a joint for it"),
                           ("apart", "cad", "Correct the targets of the steps or the range of the motion"), ("concept", "concept", "Change the operations, the seats or the order"),
                           ("arm", "concept", "so that the arm has a free way")):
    q2 = table([chk("S02", "operation", reason="row 2 (O02): nothing carries it out", row=2, module="M01", item="I01.1")],
               rows(n2={"state": "missing", "why": "nothing carries it out", "cause": cause}))["problems"][0]
    check(f"problems: a row nothing carries out goes back to the stage that owns what is missing ({cause}: {stage})",
          (q2["kind"], q2["back_to"]["stage"], q2["fix"]["stage"]) == ("row_" + cause, stage, stage) and word in q2["fix"]["text"]
          and q2["fix"]["then"][0] == ("cad M01 --proceed" if stage == "cad" else "concept --proceed")
          and q2["back_to"]["cause"] == ("confirmed" if cause in ("no_step", "no_model", "concept") else "candidate")
          and ("find out first whether the cause lies here" in q2["fix"]["text"]) == (cause in ("apart", "arm")), q2)
for what, change in (("a robot arm used as it is", {"needs_cad": False}), ("a gripper the arm carries, its CAD given", {"role": "tool"})):
    D2 = copy.deepcopy(D)
    D2["modules"][0].update(change)
    q2 = table([chk("S02", "operation", reason="row 2 (O02): M01 has no model with joints: nothing in the assets carries this out", row=2, module="M01")],
               rows(n2={"state": "missing", "why": "M01 has no model with joints", "cause": "no_model"}), D2)["problems"][0]
    check(f"problems: an `act` of {what} goes back to the concept, not to a CAD that cannot give it a motion",
          (q2["kind"], q2["back_to"]["stage"], q2["back_to"]["module"], q2["back_to"]["cause"]) == ("row_no_model", "concept", None, "confirmed")
          and (q2["fix"]["stage"], q2["fix"]["module"], q2["fix"]["then"][0]) == ("concept", None, "concept --proceed")
          and "only through `transfer` and `present`" in q2["fix"]["text"] and "explain.motions" not in q2["fix"]["text"], q2)
q3 = table([chk("S03", "seat_room", reason="seat S02: a collision piece of base of M01 reaches 1.4 mm into the place of the I01", module="M01", body="base", seat="S02", item="I01")],
           rows())["problems"][0]
check("problems: a seat the collision pieces narrow goes back to the model of stage 3: the package is built again by the tool, which keeps the seats "
      "free, without a session; the CAD is the other way",
      (q3["back_to"]["stage"], q3["back_to"]["module"]) == ("sim", "M01") and q3["no_fix"] is None
      and q3["fix"] == {"stage": "sim", "module": "M01", "args": ["--rebuild"], "text": None, "paid": False, "then": ["system"]}
      and [(a["stage"], a["module"]) for a in q3["also"]] == [("cad", "M01")] and q3["requirements"] == ["R01"] and q3["elements"]["seat"] == "S02", q3)
check("problems: a check that measures the fault in what the stage owns is a confirmed cause; the operations that use the seat are kept with it",
      q3["back_to"]["cause"] == "confirmed" and q3["elements"]["related_operations"] == ["O01", "O02", "O03"]
      and [(c["id"], c.get("via")) for c in q3["chain"] if c["kind"] == "operation"] == [("O01", "seat"), ("O02", "seat"), ("O03", "seat")], q3["chain"])
q4 = table([chk("S05", "clear_of_each_other", reason="the boxes overlap by about 20 x 30 mm in plan")], rows())["problems"][0]
RI.write_json(W / "cad_check.json", {"reads": True, "problems": ["1 parts outside the envelope"], "outside_envelope": ["Plate"], "criteria": []})
q5 = table([chk("S05", "clear_of_each_other", reason="the boxes overlap by about 20 x 30 mm in plan")], rows())["problems"][0]
check("problems: modules that do not fit go back to the concept, or to the CAD of the module that leaves the room the concept gives it",
      (q4["back_to"]["stage"], q4["requirements"]) == ("concept", ["R02"]) and "Change the sizes or the places of the modules" in q4["fix"]["text"]
      and (q5["back_to"]["stage"], q5["back_to"]["module"]) == ("cad", "M01") and "Keep every part inside the envelope" in q5["fix"]["text"], (q4, q5))
RI.write_json(W / "cad_check.json", {"reads": True, "problems": ["2 overlapping pairs"], "criteria": [{"id": "layout", "asks": "the parts do not overlap", "status": "fail",
                                                                                        "found": {"overlaps": 2}}]})
RI.write_json(W / "trace.json", {**T, "margins": [{**T["margins"][0], "has": 60}]})
found = {x["kind"]: x for x in table([], rows())["problems"]}
check("problems: a finding of an earlier stage that fails a requirement is listed the same way: a number the design does not reach, a criterion of the review",
      set(found) == {"margin", "review_layout"} and found["margin"]["found_at"] == "cad" and found["margin"]["requirements"] == ["R01"]
      and "lift stroke: needs at least 80 mm, the design has 60" in found["margin"]["fix"]["text"]
      and "2 overlaps" in found["review_layout"]["reason"] and found["review_layout"]["also"][0]["how"].startswith("`cad M01 --fix FILE`")
      and found["margin"]["back_to"]["cause"] == "confirmed" and found["review_layout"]["back_to"]["cause"] == "confirmed", found)
RI.write_json(W / "trace.json", T)
RI.write_json(W / "cad_check.json", {"reads": True, "problems": ["1 operations whose steps do not state the time"], "criteria": [
    {"id": "function", "asks": "every operation is carried out", "status": "fail", "found": {"steps_time_mismatch": 1, "unresolved_requirements": 1}}],
    "steps_time_mismatch": [{"operation": "O02", "concept_seconds": 120, "steps_seconds": 60}], "unresolved_requirements": ["R02"]})
q9 = table([], rows())["problems"][0]
check("problems: a finding of the review keeps the operation and the requirement it names: the way from the failed check to the requirement, the "
      "operation and the module is not lost",
      q9["kind"] == "review_function" and q9["requirements"] == ["R02", "R01"] and q9["elements"]["operation"] == "O02"
      and ("operation", "O02") in [(c["kind"], c["id"]) for c in q9["chain"]] and ("requirement", "R01") in [(c["kind"], c["id"]) for c in q9["chain"]]
      and "in O02 (it warms): steps time mismatch, concept seconds 120, steps seconds 60" in q9["fix"]["text"]
      and next(x for x in table([], rows())["requirements"] if x["id"] == "R01")["problems"] == [q9["id"]], q9)
late = {**chk("S09", "end_state", reason="I01.1 ends on S02, not on S01"), "late": [{"item": "I01.1", "at": "S02", "wanted": "S01"}]}
q10 = table([late], rows(n1={"item": "I01.1"}, n3={"item": "I01.1"}, n4={"item": "I01.2"}))["problems"]
q10 = next(x for x in q10 if x["kind"] == "end_state")
check("problems: an item that ends in the wrong place leads to the operation that moved it last, and through it to the requirement",
      q10["elements"]["operation"] == "O03" and q10["requirements"] == ["R01"] and q10["back_to"] == {
          "stage": "concept", "module": None, "name": "stage 1 (concept)", "why": "where the items end, the repeats and the ways of the arm are written in the concept",
          "cause": "candidate"} and "in O03 (back): I01.1 ends on S02, not on S01" in q10["fix"]["text"], q10)
RI.write_json(W / "trace.json", T)
RI.write_json(W / "cad_check.json", {"reads": None, "problems": ["the check did not finish: timeout"]})
q6 = table([], rows())["problems"][0]
check("problems: a check that did not finish is an error, and no change of the design is recommended for it",
      (q6["severity"], q6["kind"], q6["fix"]) == ("error", "cad_check_error", None) and "Run the check of the CAD again" in q6["no_fix"])
RI.write_json(W / "cad_check.json", {"reads": True, "problems": [], "criteria": []})
Dc = copy.deepcopy(D)
Dc["checks"].append({"id": "C99", "kind": "process", "requirement": "R01", "module": "M01", "status": "fail", "reason": "the tube is not on its seat"})
q7 = table([], rows(), Dc)["problems"][0]
check("problems: a failed check of the concept goes back to the concept", (q7["found_at"], q7["back_to"]["stage"], q7["requirements"], q7["fix"]["args"]) == (
    "concept", "concept", ["R01"], ["--reply"]) and q7["back_to"]["module"] is None)

RI.write_json(p / "system" / "isaac" / "report.json", {"of": "v1", "ran": [{"what": "x"}], "skipped": [], "failed": [
    {"what": "system: M01_base/lift_z to 0.08", "level": "dynamic", "kind": "move", "module": "M01", "joint": "lift_z", "why": "ended 0.02 from its target"},
    {"what": "system: row 1: I01.1 after it is set down", "level": "dynamic", "kind": "expect", "row": 1, "item": "I01.1", "why": "12 mm from where the replay puts it"},
    {"what": "system", "kind": "entry", "why": "RuntimeError: the stage did not load"}]})
G = {x["kind"]: x for x in table([chk("S03", "seat_room", reason="seat S02 is narrowed", module="M01", body="base", seat="S02", item="I01")], rows())["problems"]}
check("problems: a drive that did not reach its target in the simulator goes back to the actuator chosen in the CAD, through the joint and its motion, "
      "with the operations that joint carries out and their requirement; the stage is a candidate, and the fix says so",
      G["drive"]["found_at"] == "isaac" and G["drive"]["back_to"]["stage"] == "cad" and {"kind": "joint", "id": "lift_z", "module": "M01", "text": "motion lift"} in G["drive"]["chain"]
      and "Check the actuator of this motion" in G["drive"]["fix"]["text"] and G["drive"]["also"][0]["stage"] == "sim"
      and G["drive"]["elements"]["related_operations"] == ["O01", "O03"] and G["drive"]["requirements"] == ["R01"]
      and [(c["id"], c.get("via")) for c in G["drive"]["chain"] if c["kind"] == "operation"] == [("O01", "joint"), ("O03", "joint")]
      and G["drive"]["back_to"]["cause"] == "candidate" and "find out first whether the cause lies here" in G["drive"]["fix"]["text"], G["drive"])
check("problems: an item that leaves its place after it is set down names a seat the collision pieces narrow only when it is that seat and that kind of "
      "item, and as a candidate, not as the cause",
      G["set_down"]["back_to"]["stage"] == "sim" and G["set_down"]["back_to"]["cause"] == "candidate"
      and "The system check S03 finds, at the same seat and for the same kind of item" in G["set_down"]["reason"] and G["set_down"]["fix"] is None
      and "A candidate, not a confirmed cause" in G["set_down"]["no_fix"] and G["set_down"]["rows"] == [1] and G["set_down"]["elements"]["seat"] == "S02", G["set_down"])
G2 = {x["kind"]: x for x in table([chk("S03", "seat_room", reason="seat S01 is narrowed", module="M01", body="base", seat="S01", item="I01")], rows())["problems"]}
G3 = {x["kind"]: x for x in table([chk("S03", "seat_room", reason="seat S02 is narrowed", module="M01", body="base", seat="S02", item="I09")], rows())["problems"]}
check("problems: another fault of the same module (another seat, or another kind of item) is not named as its cause",
      all(g["set_down"]["back_to"] == {"stage": None, "module": None, "name": None, "cause": None, "why": "the report does not say which element makes the item "
                                       "leave its place: compare the row with the replay"} and "S03" not in g["set_down"]["reason"] for g in (G2, G3)), G2["set_down"])
check("problems: what the report does not tie to a design element says so and names no stage",
      G["entry"]["severity"] == "error" and G["entry"]["back_to"]["stage"] is None and G["entry"]["fix"] is None and "run the job again" in G["entry"]["no_fix"])
check("problems: those of the simulator and the fails come first", [x["found_at"] for x in table([chk("S03", "seat_room", module="M01", body="base", seat="S02")], rows())["problems"]][:2]
      == ["isaac", "isaac"])
check("problems: each says what kind it is: traced to a stage of the design, a step of the tools that failed, or not tied to a design element yet",
      (G["drive"]["origin"], G["set_down"]["origin"], G["entry"]["origin"], G2["set_down"]["origin"]) == ("design", "design", "tool", "open"),
      [x["origin"] for x in G.values()])
RI.write_json(p / "system" / "isaac" / "report.json", {"of": "v1", "ran": [{"what": "x"}], "skipped": [], "failed": [
    {"what": "system: row 2: I01.1 after it is set down", "level": "dynamic", "kind": "expect", "row": 2, "item": "I01.1", "t": 12.0, "why": "126 mm from its place"},
    {"what": "system: I01.1 goes with jaw from 9.0 s", "level": "kinematic", "kind": "attach", "item": "I01.1", "t": 9.0, "why": "126 mm from where the plan has it"},
    {"what": "system: I01.1 held by gripper", "level": "dynamic", "kind": "hold", "item": "I01.1", "t": 4.0, "at": "set_down",
     "why": "set down 8.6 mm from its place; tilted 10.1 deg"}]})
timed = rows(n1={"item": "I01.1", "start_s": 0.0, "seconds": 5.0, "from_seat": "S01.1", "to_seat": "S02"})
RI.write_json(W / "cad_check.json", {"reads": True, "problems": [], "criteria": [],
                                     "seats_snug": [{"seat": "S02", "part": "Block", "fit_mm": 1.0, "volume_mm3": 30.0}]})
H = [x for x in table([], timed)["problems"] if x["found_at"] == "isaac"]
check("problems: an item the simulator could not set down is followed back to the place it was set into: when the check of the CAD measures that "
      "this place leaves the item less room than the placing allowance, that is the cause, in the CAD of the module that owns the seat, with the "
      "words to send; the row is found by the time of the set-down",
      len(H) == 1 and (H[0]["kind"], H[0]["origin"], H[0]["rows"]) == ("set_down", "design", [1])
      and H[0]["back_to"]["stage"] == "cad" and H[0]["back_to"]["module"] == "M01" and H[0]["back_to"]["cause"] == "confirmed"
      and "Block leaves the item less than 1.0 mm of room beside it" in H[0]["reason"] and H[0]["elements"]["seat"] == "S02"
      and H[0]["fix"]["args"] == ["--reply"] and "Widen the place of seat S02" in H[0]["fix"]["text"]
      and "find out first whether the cause lies here" not in H[0]["fix"]["text"] and H[0]["requirements"] == ["R01"], H)
check("problems: what fails with the same item after it left its place, before a row about it passes again, is not a problem of its own: it is "
      "listed under the first and read again once that one is settled",
      len(H[0]["follows"]) == 2 and "2 more rows about this item, or about what goes with it, fail after it" in H[0]["reason"]
      and H[0]["follows"][0].startswith("system: I01.1 goes with jaw"), H[0]["follows"])
RI.write_json(W / "cad_check.json", {"reads": True, "problems": [], "criteria": []})
RI.write_json(W / "trace.json", {**T, "fits": [{"seat": "S02", "parts": ["P02"], "closes": [], "room_mm": 1.2, "lead_in_mm": 1.0, "how": "a well"}]})
H2 = [x for x in table([], timed)["problems"] if x["found_at"] == "isaac"]
check("problems: when no check finds a fault at that place, no stage is named: the problem is open, and it says what the record gives the place",
      len(H2) == 1 and (H2[0]["kind"], H2[0]["origin"], H2[0]["back_to"]["stage"], H2[0]["fix"]) == ("set_down", "open", None, None)
      and "gives this place 1.2 mm of room beside the item and a lead-in of 1.0 mm" in H2[0]["reason"] and H2[0]["elements"]["seat"] == "S02", H2)
RI.write_json(p / "system" / "isaac" / "report.json", {"of": "v1", "ran": [{"what": "x"}], "skipped": [], "failed": [
    {"what": "system: I01.1 held by gripper", "level": "dynamic", "kind": "hold", "item": "I01.1", "t": 4.0, "at": "grip", "why": "the item went 0.0 mm while the link went 90 mm"}]})
H3 = [x for x in table([], timed)["problems"] if x["found_at"] == "isaac"]
check("problems: an item the arm did not take along is a problem of the grip, not of the place it was to be set into",
      len(H3) == 1 and (H3[0]["kind"], H3[0]["origin"]) == ("grip", "open") and "seat" not in H3[0]["elements"] and H3[0]["follows"] == [], H3)
RI.write_json(W / "trace.json", T)
(p / "system" / "isaac" / "report.json").unlink()
RI.write_json(p / "system" / "isaac" / "job" / "job.json", {"of": {"system": "v1"}, "entries": [{"name": "system"}]})
RI.write_json(p / "system" / "isaac" / "results" / "motion_report.json", {"status": "complete", "of": {"system": "v1"}, "entries": {"system": {
    "status": "complete", "windows": [[0.0, 10.0], [100.0, 120.0]], "transfer": {"holds": [
        {"item": "I01.1", "link": "jaw", "t0": 2.0, "t1": 4.0, "gripped": True, "set_down_ok": None, "result": "not set down in its place", "ok": None, "event": True, "why": "8 mm from its place"},
        {"item": "I01.2", "link": "jaw", "t0": 12.0, "t1": 14.0, "gripped": False, "result": "not gripped", "ok": None, "event": True, "why": "left behind"}]},
    "carries": {"attach": [{"item": "I01.1", "to": "jaw", "t0": 12.5, "result": "no such body", "ok": False, "why": "the run has no such item or body"}],
                "expect": [{"row": 2, "item": "I01.1", "t": 30.0, "ok": None, "event": True, "error_mm": 9, "tilt_deg": 1}]}}}})
rep5 = SY.report(p, "v1")
cut = {x["what"].split(": ", 1)[1][:14]: (x["t"], x.get("at")) for x in rep5["failed"]}
check("isaac: a run of windows cut out of the plan says its times as times of the plan, so that a row of the batch is found by them; the events (with the "
      "review off) and the failure of the run are both in `failed`, the events also under `events`",
      cut == {"I01.1 held by ": (4.0, "set_down"), "I01.2 held by ": (104.0, "grip"), "I01.1 goes wit": (102.5, None), "row 2: I01.1 a": (120.0, None)}
      and rep5["counts"]["events"] == 3 and rep5["counts"]["hard_failures"] == 1 and rep5["counts"]["failed"] == 4, (cut, rep5["counts"]))
rows8 = [{"n": 6, "start_s": 70.0, "seconds": 2.0}, {"n": 7, "start_s": 72.0, "seconds": 5.0}, {"n": 8, "start_s": 77.0, "seconds": 5.0}]
downs = SY.set_downs([{"row": 6, "item": "I01.1", "by": {"module": "M01"}, "t0": 71.0, "t1": 78.0, "pose": [[1]]},
                      {"row": 7, "item": "I01.2", "by": {"module": "M01"}, "t0": 72.5, "t1": 77.0, "pose": [[2]]},
                      {"row": 8, "item": "I01.3", "by": {"arm": True}, "t0": 77.5, "t1": 80.0, "pose": [[3]]},
                      {"row": 8, "item": "I01.4", "by": {"module": "M01"}, "t0": 78.0, "t1": None, "pose": None}], rows8)
check("isaac: an item taken in one row and held through the next is looked at after the row that sets it down; one set down where two rows "
      "meet belongs to the earlier row; what the arm sets down and what is still held is not listed",
      downs == [{"row": 8, "item": "I01.1", "t": 82.0, "pose": [[1]]}, {"row": 7, "item": "I01.2", "t": 77.0, "pose": [[2]]}], downs)
downs = SY.set_downs([{"row": 7, "item": "I01.1", "by": {"module": "M01"}, "t0": 72.5, "t1": 74.0, "pose": [[1]]},
                      {"row": 7, "item": "I01.1", "by": {"arm": True, "suction": True}, "t0": 74.0, "t1": 76.0, "pose": [[2]]},
                      {"row": 8, "item": "I01.1", "by": {"module": "M02"}, "t0": 80.0, "t1": 81.0, "pose": [[3]]}], rows8)
check("isaac: an item that is handed on within the row (lifted by a module, then taken by the cup) is looked at where the last carry of the row sets it "
      "down, not also where the first one let go of it; a carry of a later row does not hide it",
      downs == [{"row": 7, "item": "I01.1", "t": 77.0, "pose": [[2]]}, {"row": 8, "item": "I01.1", "t": 82.0, "pose": [[3]]}], downs)
check("a joint without a drive has to be pressed by something in the scene, except where the design says that the operator does it by hand",
      [SY.pressed(s, m) for s, m in (({"kind": "act", "by": None}, {"passive": True}), ({"kind": "act", "by": "operator"}, {"passive": True}),
                                     ({"kind": "transfer", "by": "operator"}, {"passive": True}), ({"kind": "act", "by": None}, {}))]
      == [True, False, True, False])
pairs = SY.no_contact([{"check": "clearance", "status": "unknown", "works_on": "I02.1", "select": {"module": "M01", "body": "jaw", "item": "I01.1"}},
                       {"check": "clearance", "status": "unknown", "works_on": "I02.1", "select": {"module": "M01", "body": "jaw", "item": "I01.1"}},
                       {"check": "clearance", "status": "fail", "select": {"module": "M01", "body": "arm", "item": "I01.2"}}])
check("isaac: the contact of a body with the item under the one it works on is left out of the simulation, once for each pair; a body that "
      "passes an item too closely is not such a pair",
      pairs == [{"module": "M01", "body": "jaw", "item": "I01.1"}], pairs)
said = [{"id": "S1", "reason": f"rod presses I07.1 from 8.0 s in (the model limits its joint to 5 N m: {SY.STOPS}); probe presses I03.1 from 9.0 s in ({SY.STOPS})"}]
inside = SY.reaching_in([{"check": "S1", "presses": [{"item": "I07.1", "module": "M13", "body": "rod"}, {"item": "I03.1", "module": "M06", "body": "probe"}]},
                         {"check": "S2", "presses": [{"item": "I07.1", "module": "M13", "body": "rod"}]}],
                        [{"item": "I07.1", "by": {"module": "M13", "body": "rod"}}, {"item": "I03.1", "by": {"arm": "M01", "body": "hand"}}], said)
check("isaac: a hook that reaches into the item it also carries does not touch the item's simple shape, which has no opening for it, and the replay "
      "says so; what reaches into an item that something else carries still presses it",
      inside == [{"module": "M13", "body": "rod", "item": "I07.1", "takes": True}] and said[0]["reason"].count(SY.ENTERS) == 1
      and said[0]["reason"].endswith(f"probe presses I03.1 from 9.0 s in ({SY.STOPS})"), (inside, said))
RI.write_json(p / "system" / "isaac" / "results" / "motion_report.json", {"status": "complete", "of": {"system": "v1"}, "entries": {"system": {
    "status": "complete", "apart": [{"urdf": "M01_base", "link": "jaw", "item": "I01.1"}], "drives": {"moves": [{"reached": True}]}}}})
left = [x for x in SY.report(p, "v1")["skipped"] if "contact of jaw with I01.1" in x["what"]]
RI.write_json(p / "system" / "isaac" / "job" / "job.json", {"of": {"system": "v1", "job": "j2"}, "entries": [{"name": "system"}]})
old_job = SY.report(p, "v1")
RI.write_json(p / "system" / "isaac" / "results" / "motion_report.json", {"status": "complete", "of": {"system": "v1", "job": "j2"}, "entries": {"system": {
    "status": "complete", "drives": {"moves": [{"reached": True}]}}}})
no_runner = SY.report(p, "v1")
RI.write_json(p / "system" / "isaac" / "results" / "motion_report.json", {"status": "complete", "of": {"system": "v1", "job": "j2"}, "runner": SY.code_version(SY.RUNNER),
                                                                          "entries": {"system": {"status": "complete", "drives": {"moves": [{"reached": True}]}}}})
check("isaac: the result of a job that was written again since, from the same system, is not a result of the job as it is now; neither is "
      "one that does not say which runner moved and judged it",
      old_job["current"] is False and "earlier job" in old_job["note"] and no_runner["current"] is False and "which runner" in no_runner["note"]
      and SY.report(p, "v1")["current"] is True, (old_job.get("note"), no_runner.get("note")))
check("isaac: a contact the run left out is listed as not simulated, with the reason", len(left) == 1 and "not simulated" in left[0]["why"], left)
for d in ("job", "results"):
    for g in (p / "system" / "isaac" / d).iterdir():
        g.unlink()
    (p / "system" / "isaac" / d).rmdir()
(p / "system" / "isaac" / "report.json").unlink(missing_ok=True)

a = types.SimpleNamespace(by=None, problem=q["key"])
FLOW.decide(p, "cad", "M01", "reply", a, {"cad": "k1"}, {"cad": "k1"}, "failed")
one = [chk("S01", "operation", reason="row 1 (O01): I01.1 would be met by lift_body of M01", row=1, module="M01", body="lift_body", item="I01.1")]
V1 = table(one, rows(n1=hit))
check("fix: a change that was sent and did not go through is listed as failed, and the problem does not count as answered",
      [(x["action"], x["result"]) for x in V1["problems"][0]["sent"]] == [("reply", "failed")] and V1["problems"][0]["found_again"] is False, V1["problems"][0]["sent"])
FLOW.decide(p, "cad", "M01", "reply", a, {"cad": "k2"}, {"cad": "k1"})
row = json.loads((p / "decisions.jsonl").read_text(encoding="utf-8").splitlines()[-1])
V2 = table(one, rows(n1=hit))
check("fix: a change sent for a problem is recorded after its step with the key of the problem, the versions it was made on and ended on and what came "
      "of it; a problem that is still there after a change was applied says so",
      (row["action"], row["by"], row["problem"], row["from"], row["of"], row["result"]) == ("reply", "person", q["key"], {"cad": "k1"}, {"cad": "k2"}, "applied")
      and V2["problems"][0]["key"] == q["key"] and V2["problems"][0]["found_again"] is True
      and V2["problems"][0]["sent"][-1] == {"time": row["time"], "by": "person", "stage": "cad", "module": "M01", "action": "reply", "result": "applied",
                                            "from": {"cad": "k1"}, "of": {"cad": "k2"}}, V2["problems"][0]["sent"])
FLOW.decide(p, "cad", "M01", "reply", a, {"cad": "k2"}, {"cad": "k2"}, "no_change", {"answer": "The lift clears it by 14 mm."})
q3 = table(one, rows(n1=hit))["problems"][0]
check("fix: a place that was asked and changed nothing is not asked again: the problem goes on, with that answer, to the next place it can come from, and "
      "the model of a module whose CAD is in order is passed by",
      q3["back_to"]["stage"] == "concept" and q3["fix"]["stage"] == "concept" and "The CAD of M01 was asked and changed nothing" in q3["fix"]["text"]
      and "The lift clears it by 14 mm." in q3["fix"]["text"] and "the seats stand too close" in q3["fix"]["text"]
      and [(x["stage"], x["module"]) for x in q3["also"]] == [("sim", "M01")], q3["fix"])
FLOW.decide(p, "concept", None, "reply", types.SimpleNamespace(by=None, problem=f"other+{q['key']}"), result="no_change")
q4 = table(one, rows(n1=hit))["problems"][0]
check("fix: when every place was asked and none is left, no fix is sent and the person reads the answers; a problem sent together with others counts too",
      q4["fix"] is None and q4["back_to"]["stage"] is None and "The lift clears it by 14 mm." in q4["no_fix"] and "The concept was asked" in q4["no_fix"], q4["no_fix"])
FLOW.decide(p, "concept", None, "reply", a, {"concept": "c2"}, {"concept": "c1"})
q5 = table(one, rows(n1=hit))["problems"][0]
check("fix: a change made for the problem since then opens every place again", (q5["fix"] or {}).get("module") == "M01", q5["back_to"])
FLOW.decide(p, "cad", "M01", "accept", types.SimpleNamespace(by=None), None)
check("fix: a decision without a problem carries none", "problem" not in json.loads((p / "decisions.jsonl").read_text(encoding="utf-8").splitlines()[-1]))

AF = FLOW.AF
t9 = copy.deepcopy(T)
AF.to_view(t9, AF.UP["+Z"])
seen9 = AF.viewed(t9)
s9, m9 = t9["explain"]["steps"], t9["explain"]["motions"][0]
check("fix: the finished record keeps the range and the step targets in the viewer's unit beside what was written for the CAD",
      (m9["range"], m9["cad"]["range"], s9[0]["to"], s9[0]["to_cad"]) == ([0.0, 0.1], [0, 100], 0.08, 80)
      and seen9 == {"motions": {"lift": [[0.0, 0.1], [0, 100]]}, "steps": {"1": [0.08, 80, "lift", "O01"], "2": [0.0, 0, "lift", "O01"], "3": [0.08, 80, "lift", "O03"]}}, seen9)
lost = copy.deepcopy(t9)
lost["explain"]["steps"][0]["to"] = 0.095
AF.to_view(lost, AF.UP["+Z"])
s9[0]["to"], m9["range"] = 0.095, [0.0, 0.12]
s9[2]["to_cad"] = 90
AF.to_view(t9, AF.UP["+Z"], seen9)
check("fix: a target or a range a later session changed in the viewer's unit is the new value; without what the last finish left it would be written over",
      (s9[0]["to"], s9[0]["to_cad"]) == (0.095, 95.0) and (m9["range"], m9["cad"]["range"]) == ([0.0, 0.12], [0.0, 120.0])
      and (s9[2]["to"], s9[2]["to_cad"]) == (0.09, 90) and (s9[1]["to"], s9[1]["to_cad"]) == (0.0, 0)
      and lost["explain"]["steps"][0]["to"] == 0.08, (s9, m9))
md = W.parent
(md / "logs").mkdir(exist_ok=True)
(md / "round0").mkdir(exist_ok=True)
RI.write_json(W / "trace.json", t9)
RI.write_json(md / "logs" / "reopen_f1.json", {"round": "f1", "record": seen9})
RI.write_json(W / "contract.json", {"default_body": "base", "bodies": [{"name": "base"}, {"name": "lift_body"}],
                                    "joints": [{"name": "lift_z", "type": "prismatic", "parent": "base", "child": "lift_body", "limits": {"lower": 0.0, "upper": 0.1},
                                                "evidence": [{"kind": "document", "ref": "lift", "text": "the lift"}]}],
                                    "motions": {"steps": [{"joint": "lift_z", "to": 0.08, "operation": "O01", "after": 0}, {"joint": "lift_z", "to": 0.0, "operation": "O01", "after": 1},
                                                          {"joint": "lift_z", "to": 0.07, "operation": "O03", "after": 2}]}})
said9 = []
table = AF.record_table(md, "tester", said9.append)
t9a = RI.read_json(table)
rows9 = {r["rule"]: r for r in t9a["answers"]}
open9 = "taken_over" not in RI.read_json(md / "logs" / "reopen_f1.json") and AF.record_table(md, "tester", lambda x: None) is not None
RI.write_json(md / "logs" / "measure_m1.json", {"round": "roundm1", "left_out": [{"question": "joints[lift_z].limits", "status": "conflict",
                                                                               "reason": "a person gave this value"}]})
AF.took_over(md, table, said9.append)
note9 = RI.read_json(md / "logs" / "reopen_f1.json")["taken_over"]
check("fix: after the CAD is accepted again the model takes over the range and the targets the record changed, where it still held what the record "
      "said before, as values of the record, which never replace one a person gave; a value changed in stage 3 stays and is named; the note is "
      "closed only once the values are in the model, with what was left; it is done once",
      rows9["limits"]["joints"] == ["lift_z"] and rows9["limits"]["answer"] == [0.0, 0.12] and rows9["limits"]["answered_by"] == "document"
      and t9a["leave_out"] is True and open9
      and [x["to"] for x in rows9["motions"]["answer"]] == [0.095, 0.0, 0.07] and len(note9["took"]) == 2 and note9["round"] == "roundm1"
      and len(note9["left"]) == 2 and "steps of lift in O03" in note9["left"][0] and "a person gave this value" in note9["left"][1]
      and any("not taken over" in x for x in said9) and AF.record_table(md, "tester", said9.append) is None, (rows9, note9))
t9n, c9n = copy.deepcopy(t9), RI.read_json(W / "contract.json")
t9n["explain"]["motions"][0]["name"] = "hoist"
for s in t9n["explain"]["steps"]:
    s["motion"] = "hoist"
RI.write_json(W / "trace.json", t9n)
RI.write_json(md / "logs" / "reopen_f3.json", {"round": "f3", "record": seen9})
blind = AF.record_table(md, "tester", lambda x: None)
RI.write_json(md / "logs" / "reopen_f3.json", {"round": "f3", "record": seen9})
RI.write_json(W / "contract.json", {**c9n, "joints": [{**c9n["joints"][0], "evidence": [*c9n["joints"][0]["evidence"], {"kind": "document", "ref": "hoist"}]}]})
rows9n = {r["rule"]: r for r in RI.read_json(AF.record_table(md, "tester", lambda x: None))["answers"]}
(md / "logs" / "reopen_f3.json").unlink()
RI.write_json(W / "trace.json", t9)
RI.write_json(W / "contract.json", c9n)
check("fix: a motion that got another name in the same change is the one it was: the model takes over its new range and targets",
      blind is None and rows9n["limits"]["answer"] == [0.0, 0.12] and [x["to"] for x in rows9n["motions"]["answer"]] == [0.095, 0.0, 0.07], (blind, rows9n))
def follows9(was, now_, model, limit=0.14):
    """The steps of a model after its record changed its steps from `was` to `now_`: [(motion, to, operation)]."""
    n = lambda rows: {"parts": [], "explain": {"motions": [{"name": m, "range": [0, 1], "unit": "m", "cad": {"range": [0, 1000]}} for m in ("lift", "slide")], "steps": [  # noqa: E731
        {"n": i, "motion": m, "to": to, "to_cad": 1000 * to, "operation": op, "seconds": 0.5, **({"beside": b[0]} if b else {})} for i, (m, to, op, *b) in enumerate(rows, 1)]}}
    there, c = RI.read_json(W / "trace.json"), RI.read_json(W / "contract.json")
    joint = {k: v for k, v in c["joints"][0].items() if k != "evidence"}
    RI.write_json(W / "trace.json", n(now_))
    RI.write_json(md / "logs" / "reopen_f6.json", {"round": "f6", "record": AF.viewed(n(was))})
    RI.write_json(W / "contract.json", {**c, "joints": [{**joint, "name": m, "limits": {"lower": 0.0, "upper": limit}} for m in ("lift", "slide")], "motions": {"steps": model}})
    t = AF.record_table(md, "tester", lambda x: None)
    left = RI.read_json(t).get("left") if t else RI.read_json(md / "logs" / "reopen_f6.json")["taken_over"]["left"]
    (md / "logs" / "reopen_f6.json").unlink()
    RI.write_json(W / "trace.json", there)
    RI.write_json(W / "contract.json", c)
    got = next((r["answer"] for r in RI.read_json(t)["answers"] if r["rule"] == "motions"), None) if t else None
    return got and [(s["joint"], s["to"], s["operation"], s.get("after"), s.get("start_s"), s.get("speed")) for s in got], left


one9 = [("lift", 0.037, "O11"), ("lift", 0.0, "O11"), ("slide", 0.135, "O11"), ("lift", 0.0375, "O11"), ("slide", 0.0, "O12")]
two9 = [("slide", 0.045, "O11"), *one9[:3], ("lift", 0.0285, "O11"), *one9[3:]]
model9 = [{"joint": m, "to": to, "operation": op, **({"after": k - 1} if k else {"start_s": 0.0})} for k, (m, to, op) in enumerate(one9)]
more9 = follows9(one9, two9, model9)
again9 = [{"joint": a, "to": b, "operation": c, **({"after": d} if d is not None else {"start_s": e})} for a, b, c, d, e, _ in more9[0] or []]
less9, beside9, far9 = follows9(two9, one9, again9), follows9(one9, [*one9[:3], ("slide", 0.12, "O11", 3), *one9[3:]], model9), follows9(one9, two9, model9, 0.04)
check("fix: a step the record has more or fewer than before is put into the model or taken out of it at its place in the order, and the steps beside it keep their "
      "targets; one that starts with another starts with it in the model too; one the model has not the range for is named",
      more9 == ([("slide", 0.045, "O11", None, 0.0, 0.09), ("lift", 0.037, "O11", 0, None, None), ("lift", 0.0, "O11", 1, None, None), ("slide", 0.135, "O11", 2, None, None),
                 ("lift", 0.0285, "O11", 3, None, 0.057), ("lift", 0.0375, "O11", 4, None, None), ("slide", 0.0, "O12", 5, None, None)], [])
      and [x[:5] for x in less9[0]] == [(s["joint"], s["to"], s["operation"], s.get("after"), s.get("start_s")) for s in model9]
      and [x[:4] for x in beside9[0][2:5]] == [("slide", 0.135, "O11", 1), ("slide", 0.12, "O11", 1), ("lift", 0.0375, "O11", 2)]
      and [x[1] for x in far9[0]] == [0.037, 0.0, 0.135, 0.0285, 0.0375, 0.0] and len(far9[1]) == 1 and "steps of slide in O11: the record has a new one to 0.045" in far9[1][0],
      (more9, less9, beside9, far9))


def drive9(newton, held, n):
    """What the model takes over when the record changes the drive of the lift from 20 N to `newton` and the model holds `held`."""
    was, now_ = copy.deepcopy(t9), copy.deepcopy(t9)
    was["explain"]["motions"][0]["drive"], now_["explain"]["motions"][0]["drive"] = {"force_n": 20.0}, {"force_n": newton}
    there, c = RI.read_json(W / "trace.json"), RI.read_json(W / "contract.json")
    RI.write_json(W / "trace.json", now_)
    RI.write_json(md / "logs" / f"reopen_f{n}.json", {"round": f"f{n}", "record": AF.viewed(was)})
    RI.write_json(W / "contract.json", {**c, "joints": [{**c["joints"][0], "limits": {**c["joints"][0]["limits"], "effort": held}}]})
    t = AF.record_table(md, "tester", lambda x: None)
    got = [(r["rule"], r["joints"], r["answer"]) for r in RI.read_json(t)["answers"] if r["rule"] == "effort_velocity"] if t else []
    left = RI.read_json(t).get("left") if t else RI.read_json(md / "logs" / f"reopen_f{n}.json")["taken_over"]["left"]
    (md / "logs" / f"reopen_f{n}.json").unlink()
    RI.write_json(W / "trace.json", there)
    RI.write_json(W / "contract.json", c)
    return got, [x for x in left if x.startswith("drive")]


d9 = [drive9(35.0, 20.0, 7), drive9(35.0, 50.0, 8), drive9(20.0, 20.0, 9)]
check("fix: the force of a drive the record changed goes into the model where it still held the old one; a value changed in stage 3 stays and is named",
      d9 == [([("effort_velocity", ["lift_z"], [35.0, None])], []), ([], ["drive of lift_z: the record now says 35, the model holds 50.0"]), ([], [])], d9)
RI.write_json(md / "logs" / "reopen_f2.json", {"round": "f2", "record": AF.viewed(t9)})
check("fix: a fix that leaves the motions of the record as they were gives the model nothing to take over",
      AF.record_table(md, "person", said9.append) is None and RI.read_json(md / "logs" / "reopen_f2.json")["taken_over"]["took"] == [])
t9b = copy.deepcopy(t9)
t9b["explain"]["steps"][0].update(to=0.11, to_cad=110)
RI.write_json(W / "trace.json", t9b)
RI.write_json(md / "logs" / "reopen_f3.json", {"round": "f3", "record": AF.viewed(t9)})
c9 = RI.read_json(W / "contract.json")
c9["motions"]["steps"][0]["to"] = 0.095
RI.write_json(W / "contract.json", c9)
left9b = AF.record_table(md, "person", said9.append)
note9b = RI.read_json(md / "logs" / "reopen_f3.json")["taken_over"]
check("fix: a target that lies outside the limits the model holds is not taken over and those limits are not widened: both are named for the "
      "person to settle",
      left9b is None and note9b["took"] == [] and len(note9b["left"]) == 1
      and "0.095 to 0.11, outside the limits [0.0, 0.1] the model holds; neither is changed" in note9b["left"][0], note9b)
c9["joints"][0]["limits"] = {"lower": 0.0, "upper": 0.12}
c9["motions"]["steps"][0]["to"], c9["motions"]["steps"][2]["to"] = 0.11, 0.09
RI.write_json(W / "contract.json", c9)
RI.write_json(md / "logs" / "reopen_f4.json", {"round": "f4", "record": seen9})
said9.clear()
check("fix: what the model holds already is neither taken over nor named as left",
      AF.record_table(md, "person", said9.append) is None and said9 == [] and RI.read_json(md / "logs" / "reopen_f4.json")["taken_over"]["left"] == [])
RI.write_json(W / "trace.json", T)

print(json.dumps({"passed": sum(ok), "total": len(ok)}))
sys.exit(0 if all(ok) else 1)
