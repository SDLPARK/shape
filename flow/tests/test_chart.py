import os as _os; _os.environ.setdefault("SHAPE_REVIEW", "off")
"""The chart of candidates of the concept, without agents: the functions the workflow needs, the candidates for each and
how they stand against the requirements, the combinations and their examination, the recommendation, the record of the
order of the work, and the way from a chosen candidate to the CAD and the verification table. Temporary folders only.

    python -I flow/tests/test_chart.py      (from the repository root, no arguments; exit code 0 = all passed)"""
import contextlib
import copy
import importlib.util
import io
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

TMP = Path(tempfile.mkdtemp(prefix="cadtwin_morph_test_")).resolve()
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


CT = FLOW.concept_tool()


def req(i, text, group, accept, by, at, binding=None, level="must"):
    return {"id": i, "text": text, "group": group, "level": level, "accept": accept, "verify": {"by": by, "at": at}, "source": "request",
            "rationale": "the task needs it", **({"binding": binding} if binding else {})}


def row(r, status="yes", basis="estimate", why="it does", ev=None):
    return {"requirement": r, "status": status, "why": why, "basis": basis, **({"evidence": ev} if ev else {})}


FIVE = [{"on": a, "status": "ok", "why": f"{a} agree"} for a in CT.ASPECTS]
CHART = [
    {"id": "F01", "text": "bring the content of a tube to 60 C and keep it there", "requirements": ["R01", "R04"],
     "candidates": [
         {"id": "F01-A", "name": "dry block heater", "principle": "the tube stands in a heated metal well", "evidence": ["E01"],
          "conditions": ["the tube fits a 16 mm well"], "unknowns": ["U01"],
          "meets": [row("R01", basis="source", ev=["E01"]), row("R04"), row("R03", why="a cover keeps a hand off the block")]},
         {"id": "F01-B", "name": "water bath", "principle": "the tube hangs in heated water", "evidence": ["E01"],
          "meets": [row("R01"), row("R04"), row("R03", "no", why="open hot water stands next to the slide")]},
         {"id": "F01-C", "name": "heated gripper", "principle": "the gripper warms the tube while it holds it", "merges": ["F02"],
          "meets": [row("R01"), row("R04"), row("R05")]}]},
    {"id": "F02", "text": "move a tube between the rack and the block", "requirements": ["R05"], "given": "a lift with a gripper sets the tubes in",
     "candidates": [{"id": "F02-A", "name": "lift with a gripper", "principle": "a vertical slide carries a gripper", "meets": [row("R05")]}]}]
COMBOS = [
    {"id": "K01", "name": "block and lift", "picks": {"F01": "F01-A", "F02": "F02-A"}, "checks": FIVE, "verdict": "recommended",
     "compare": [{"criterion": "X1", "says": "0.12 m2 of bench", "basis": "estimate"}, {"criterion": "X2", "says": "one bought device", "basis": "estimate"}]},
    {"id": "K02", "name": "bath and lift", "picks": {"F01": "F01-B", "F02": "F02-A"}, "verdict": "rejected", "why": "the bath is dropped"},
    {"id": "K03", "name": "heated gripper", "picks": {"F01": "F01-C", "F02": "F01-C"}, "verdict": "alternative",
     "why": "smaller, if the person allows warming and carrying as one step",
     "compare": [{"criterion": "X1", "says": "0.05 m2 of bench", "basis": "estimate"}, {"criterion": "X2", "says": "a gripper to be made", "basis": "estimate"}]}]
SELECT = {"criteria": [{"id": "X1", "name": "bench area", "from": ["R06"]}, {"id": "X2", "name": "parts to buy", "why": "the budget is open"}],
          "recommended": "K01", "why": "It is the only combination that stands and keeps the steps apart.",
          "depends_on": [{"unknown": "U01", "if": "the content is far more viscous than water", "then": None}], "confirm": ["the cover over the block"]}
BASE = {"schema": CT.SCHEMA,
        "requirements": [req("R01", "warm every tube for 2 min", "workflow", "each tube stands in the block for 120 s", "replay", "system", "as_written"),
                         req("R02", "it fits the bench", "space", "every module lies inside the outline", "check", "system"),
                         req("R03", "nobody is burnt", "safety", "the hot block cannot be touched", "person", "cad"),
                         req("R04", "the content is clear afterwards", "workflow", "each content is clear", "test", "device", "result"),
                         req("R05", "set each tube into the block and back", "workflow", "each tube ends in its rack hole", "replay", "system", "as_written"),
                         req("R06", "as little bench as possible", "optional", "the footprint is stated", "check", "concept", level="prefer")],
        "evidence": [{"id": "E01", "kind": "page", "title": "block heater", "url": "https://example.org/heater", "read": "page"},
                     {"id": "E02", "kind": "paper", "title": "heating of tubes", "doi": "10.1/x", "read": "abstract"}],
        "unknowns": [{"id": "U01", "what": "the viscosity of the content", "needed_for": "the heating time", "modules": [], "requirements": [],
                      "assumed": "like water", "decided_by": "person", "critical": True}],
        "functions": CHART, "combinations": COMBOS, "selection": SELECT,
        "modules": [
            {"id": "M01", "name": "station", "kind": "new", "needs_cad": True, "role": "process", "requirements": ["R01", "R02", "R03", "R04", "R05"],
             "realizes": ["F01-A", "F02-A"], "purpose": "Warms tubes.", "principle": "A heated block.",
             "components": [{"id": "C01", "name": "block", "role": "warms", "source": "buy"}],
             "method": {"summary": "dry block", "conditions": [{"name": "temperature", "value": "60 C", "basis": "estimate"}], "quality": []},
             "equipment": {"mode": "automated_manual", "maker": "Acme", "model": "H1", "why": "reaches 60 C", "evidence": ["E01"],
                           "fit": [{"for": "temperature", "needs": "60 C", "gives": "25 to 100 C", "basis": "source", "evidence": ["E01"]}]},
             "sequence": ["a tube is set in"], "motions": [{"name": "lift", "type": "prismatic", "range": "0.1 m"}],
             "input_state": "closed tube", "output_state": "closed tube", "requires": [{"id": "M01-R01", "text": "holds two tubes", "from": ["R01"]}],
             "safety": ["the block is hot"], "size_m": [0.4, 0.3, 0.3], "place": {"x": 0.2, "y": 0.15, "yaw_deg": 0}, "power_w": 40,
             "cost": {"low": 1, "high": 2},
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


def design(change=None, folder=None):
    d = copy.deepcopy(BASE)
    if change:
        change(d)
    return CT.check(d, None, folder)


def found(d, word, status=None):
    return [c for c in d["checks"] if word in c["reason"] and (status is None or c["status"] == status)]


def cand(d, i):
    return next(c for f in d["functions"] for c in f["candidates"] if c["id"] == i)


def combo(d, i):
    return next(k for k in d["combinations"] if k["id"] == i)


d = design()
check("chart: a candidate with grounds for every must requirement of its function stands; one that does not meet a must requirement is dropped; one "
      "that does two steps of the request as one needs the person",
      (cand(d, "F01-A")["screen"], cand(d, "F01-B")["screen"]["status"], cand(d, "F01-C")["screen"]["status"]) == (
          {"status": "kept", "why": []}, "dropped", "needs_person")
      and "does not meet R03" in cand(d, "F01-B")["screen"]["why"][0] and "R01, R04, R05 as one step" in cand(d, "F01-C")["screen"]["why"][0]
      and "R01, R05 are bound as the request writes" in cand(d, "F01-C")["screen"]["why"][1], [cand(d, i)["screen"] for i in ("F01-A", "F01-B", "F01-C")])
d1 = design(lambda x: cand(x, "F01-A")["meets"][0].update(evidence=["E02"]))
check("chart: a `yes` called a source of which only the abstract was read is not counted as met: the candidate is not decided",
      cand(d1, "F01-A")["screen"]["status"] == "open" and "without a source that was read: R01" in cand(d1, "F01-A")["screen"]["why"][0]
      and combo(d1, "K01")["state"]["status"] == "open" and found(d1, "is not shown to be feasible", "unknown"), cand(d1, "F01-A")["screen"])
d2 = design(lambda x: cand(x, "F01-A")["meets"].pop(1))
check("chart: a must requirement of the function without a row leaves the candidate not decided",
      cand(d2, "F01-A")["screen"] == {"status": "open", "why": ["nothing says whether it meets R04"]})
d3 = design(lambda x: (cand(x, "F01-A")["meets"][1].update(status="open", basis="open", why="no source gives the clearing time")))
check("chart: an open row stays open with its reason", cand(d3, "F01-A")["screen"]["why"] == ["not decided for R04: no source gives the clearing time"])
d4 = design(lambda x: x["unknowns"][0].update(assumed=None))
check("chart: a candidate that rests on a critical open value for which nothing is assumed is not decided",
      cand(d4, "F01-A")["screen"]["status"] == "open" and "rests on U01" in cand(d4, "F01-A")["screen"]["why"][0])
d5 = design(lambda x: cand(x, "F02-A").update(changes="the tubes are tipped in from a chute instead of being set in"))
check("chart: a candidate that changes the way the request writes a step needs the person, and a design that follows it fails",
      cand(d5, "F02-A")["screen"]["status"] == "needs_person" and combo(d5, "K01")["state"]["status"] == "needs_person"
      and found(d5, "changes the request without the person's agreement", "fail"), cand(d5, "F02-A")["screen"])
d6 = design(lambda x: cand(x, "F01-C").update(agreed="warm it on the way if that is simpler"))
check("chart: with the person's words it stands, and says so",
      cand(d6, "F01-C")["screen"]["status"] == "kept" and cand(d6, "F01-C")["screen"]["agreed"].startswith("warm it"))
fold6 = TMP / "said"
(fold6 / "input").mkdir(parents=True)
(fold6 / "logs").mkdir()
(fold6 / "input" / "workflow.md").write_text("# Workflow\nWarm the tube, then move it.\n", encoding="utf-8")


def seen6():
    x = copy.deepcopy(d6)
    CT.morph(x, fold6)
    return cand(x, "F01-C")["screen"]


no6 = seen6()
(fold6 / "logs" / "replies.jsonl").write_text(json.dumps({"n": 1, "by": "9e_test", "text": "Fine: warm it on the  way if that is simpler."}) + "\n", encoding="utf-8")
by6 = seen6()
(fold6 / "input" / "workflow.md").write_text("# Workflow\nWarm it on the way if that is simpler.\n", encoding="utf-8")
check("chart: the words that allow a change must be the person's own: they are looked for, word for word, in the request and in the replies, and "
      "who said them is kept; words found in neither allow nothing",
      no6["status"] == "needs_person" and "found word for word neither in the request nor in a reply" in no6["why"][-1] and "agreed" not in no6
      and (by6["status"], by6["agreed_by"]) == ("kept", "9e_test") and seen6()["agreed_by"] == "request", (no6, by6))
d7 = design(lambda x: x["functions"][1].pop("given"))
check("chart: a function with one candidate says why there is one (the request fixes it, or no second way is worth looking at)",
      found(d7, "function F02 (move a tube between the rack and the block) has 1 candidate", "unknown"))
d8 = design(lambda x: x["functions"][0].update(requirements=["R01"]))
check("chart: every must step of the workflow has a function", [c["requirement"] for c in found(d8, "no function is derived from it", "unknown")] == ["R04"])
d9 = design(lambda x: x.pop("functions") and x.pop("combinations") and x.pop("selection") and x["modules"][0].pop("realizes"))
check("chart: a design without a chart says that its choices cannot be followed, and has no summary",
      found(d9, "no chart of functions and candidates", "unknown") and "morph" not in d9)

check("combinations: one whose candidates stand and that was examined on the five points can be designed; one with a dropped candidate cannot; one "
      "with a candidate that changes the request waits for the person",
      [combo(d, i)["state"]["status"] for i in ("K01", "K02", "K03")] == ["feasible", "infeasible", "needs_person"]
      and "F01-B: does not meet R03" in combo(d, "K02")["state"]["why"][0], [combo(d, i)["state"] for i in ("K01", "K02", "K03")])
da = design(lambda x: combo(x, "K01").update(checks=FIVE[:3]))
check("combinations: a point that was not looked at is not counted as ok", combo(da, "K01")["state"] == {"status": "open", "why": ["not looked at: interface, shared"]})
db = design(lambda x: combo(x, "K01").update(checks=[*FIVE[:4], {"on": "shared", "status": "conflict", "why": "both need the one lift at once"}]))
check("combinations: a conflict ends a combination, and a design that follows it fails",
      combo(db, "K01")["state"]["status"] == "infeasible" and found(db, "the recommended combination K01 has a conflict", "fail"))
dc = design(lambda x: combo(x, "K01").update(checks=[*FIVE[:4], {"on": "shared", "status": "open", "why": "the duty cycle of the lift is not known"}]))
check("combinations: what could not be settled stays open and reaches the list of what is left to confirm",
      combo(dc, "K01")["state"]["status"] == "open" and {"kind": "combination", "id": "K01", "text": "shared: the duty cycle of the lift is not known"}
      in dc["morph"]["remaining"], dc["morph"]["remaining"])
dd = design(lambda x: (x["functions"][1]["candidates"].append({"id": "F02-B", "name": "swing arm", "principle": "an arm swings the tube over",
                                                                  "meets": [row("R05")]})))
check("combinations: a candidate that stands and that no combination examines is named", found(dd, "no combination examines: F02-B", "unknown"))
de = design(lambda x: (x["functions"][1]["candidates"].append({"id": "F02-B", "name": "swing arm", "principle": "an arm swings the tube over",
                                                                  "meets": [row("R05")], "unused": "its swing leaves the bench outline"})))
check("combinations: unless it says why it goes with nothing", not found(de, "no combination examines"))
dz = design(lambda x: (cand(x, "F02-A")["meets"][0].update(status="open"),
                       x["functions"][1]["candidates"].append({"id": "F02-B", "name": "swing arm", "principle": "an arm swings the tube over",
                                                               "meets": [row("R05")]})))
check("combinations: the summary says how many the candidates that stand allow, how many were examined, the centre (for every function the "
      "candidate that stands with the fewest open points) and how many picks each combination changes of it",
      d["morph"]["centre"] == {"F01": "F01-A", "F02": "F02-A"} and d["morph"]["differs"]["K01"] == 0 and d["morph"]["differs"]["K02"] == 1
      and (d["morph"]["possible"], d["morph"]["examined"]) == (1, 3) and dz["morph"]["centre"]["F02"] == "F02-B"
      and dz["morph"]["differs"]["K01"] == 1 and dz["morph"]["possible"] == 2,
      (d["morph"]["centre"], d["morph"]["differs"], d["morph"]["possible"], dz["morph"]["centre"], dz["morph"]["differs"], dz["morph"]["possible"]))
check("combinations: picks name one candidate for every function, of that function or one that also does it",
      "picks names one candidate for every function" in design(lambda x: combo(x, "K01").update(picks={"F01": "F01-A"}))["checks"][0]["reason"]
      and "picks names one candidate" in design(lambda x: combo(x, "K01").update(picks={"F01": "F01-A", "F02": "F01-A"}))["checks"][0]["reason"])

check("selection: the recommended combination stands, the others have their verdict, and the comparison has no sum",
      found(d, "recommended: K01 (F01: F01-A, F02: F02-A)", "pass") and found(d, "are compared on 2 criteria (bench area, parts to buy)", "pass")
      and (d["morph"]["recommended"], d["morph"]["picks"], d["morph"]["states"], d["morph"]["realized_by"]) == (
          "K01", {"F01": "F01-A", "F02": "F02-A"}, {"feasible": 1, "open": 0, "needs_person": 1, "infeasible": 1}, {"F01-A": ["M01"], "F02-A": ["M01"]}),
      [c["reason"][:90] for c in d["checks"] if c["kind"] == "selection"])
check("selection: what is left to confirm lists the open values under the picked candidates, what would change the recommendation, what the "
      "person should look at and the candidates only the person can allow",
      [(x["kind"], x["id"]) for x in d["morph"]["remaining"]] == [("unknown", "U01"), ("depends", "U01"), ("confirm", None), ("person", "F01-C")],
      d["morph"]["remaining"])
df = design(lambda x: x["selection"].update(recommended="K03"))
check("selection: a combination that changes the request is not recommended, and the verdicts must agree with the examination",
      found(df, "changes the request without the person's agreement", "fail") and found(df, "the verdicts do not agree with the examination: K01, K03", "fail"))
dg = design(lambda x: combo(x, "K02").update(verdict="alternative"))
check("selection: a combination with a conflict is rejected", found(dg, "the verdicts do not agree with the examination: K02", "fail"))
dh = design(lambda x: combo(x, "K01")["compare"].pop())
check("selection: every combination without a conflict is compared on every criterion", found(dh, "not compared: K01 on X2", "unknown"))
di = design(lambda x: x["selection"].update(depends_on=[]))
check("selection: a critical open value under a picked candidate is named among what would change the recommendation",
      found(di, "rests on U01 and does not say what would change it", "unknown"))
for key in ("score", "weight"):
    dj = design(lambda x, key=key: combo(x, "K01")["compare"][0].update({key: 4}))
    check(f"selection: a {key} is refused", dj["checks"][0]["status"] == "fail" and "no scores, weights or ranks" in dj["checks"][0]["reason"])
dk = design(lambda x: x["modules"][0].update(realizes=["F01-A"]))
check("selection: the modules follow the recommended combination: a picked candidate that no module carries out fails",
      found(dk, "no module carries out F02-A", "fail") and found(d, "by a module: F01-A by M01; F02-A by M01", "pass"))
dl = design(lambda x: x["modules"][0].update(realizes=["F01-A", "F02-A", "F01-B"]))
check("selection: so does a module that carries out a candidate that was not picked", found(dl, "carried out but not picked: F01-B (M01)", "fail"))
check("selection: a module that names its candidates has its choice in the chart",
      any("its way of working is chosen in the chart of candidates: F01-A (dry block heater) of 3 for F01; F02-A" in c["reason"] and c["status"] == "pass"
          for c in d["checks"] if c["module"] == "M01"))
check("selection: what the tool writes does not change the mark of the design; another recommendation does",
      CT.core_hash(d) == CT.core_hash(design(folder=TMP)) and CT.core_hash(df) != CT.core_hash(d))

f1 = TMP / "ordered"
f1.mkdir()
early = {k: copy.deepcopy(v) for k, v in BASE.items() if k in ("schema", "requirements", "evidence", "unknowns", "functions")}
bare = [{k: copy.deepcopy(v) for k, v in c.items() if k in ("id", "name", "picks", "checks")} for c in COMBOS]
g1 = CT.gate(early, "chart", f1)
g2 = CT.gate({**early, "combinations": [{**bare[0], "checks": FIVE[:3]}]}, "combine", f1)
g3 = CT.gate({**early, "combinations": bare}, "combine", f1)
log = [json.loads(x) for x in (f1 / "logs" / "morph.jsonl").read_text(encoding="utf-8").splitlines()]
check("order: `chart` records the candidates once they stand; `combine` asks for every point of a combination to be looked at and records when that holds",
      g1 == (True, []) and g2 == (False, ["combination K01: not looked at: interface, shared (one row of `checks` for each, also when it is ok)"])
      and g3[0] is True and CT.gate({**early, "combinations": []}, "combine", TMP)[1] == ["no combination of the candidates is examined (combinations)"] and [(r["gate"], r["ok"], r["modules"]) for r in log] == [
          ("chart", True, 0), ("combine", False, 0), ("combine", True, 0)] and log[0]["candidates"] == ["F01-A", "F01-B", "F01-C", "F02-A"], (g1, g2, g3))
dm = design(folder=f1)
check("order: a design whose chart and combinations were recorded before any module existed says so",
      found(dm, "before any module was designed, and both are recorded as they stand now", "pass") and dm["morph"]["procedure"]["status"] == "pass",
      [c["reason"] for c in dm["checks"] if c["kind"] == "selection"][-1])
dn = design(lambda x: cand(x, "F01-A").update(principle="the tube stands in a heated aluminium well"), folder=f1)
check("order: a chart changed after it was recorded must be recorded again", found(dn, "changed after they were last recorded", "unknown"))
f2 = TMP / "late"
f2.mkdir()
CT.gate(copy.deepcopy(BASE), "chart", f2)
CT.gate(copy.deepcopy(BASE), "combine", f2)
check("order: a chart first recorded when the modules were already designed cannot be shown to come before the design",
      found(design(folder=f2), "first recorded when 1 modules were already designed", "unknown"))
check("order: without a record nothing shows the order", found(design(folder=TMP), "were not recorded while the concept was made", "unknown"))
more = copy.deepcopy(BASE)
more["functions"][1]["candidates"].append({"id": "F02-B", "name": "swing arm", "principle": "an arm swings the tube over", "meets": [row("R05")],
                                           "unused": "its swing leaves the bench outline"})
CT.gate(copy.deepcopy(more), "chart", f1)
CT.gate(copy.deepcopy(more), "combine", f1)
do = CT.check(copy.deepcopy(more), None, f1)
check("order: a candidate added after the first examination is marked as such",
      cand(do, "F02-B")["screen"].get("late") is True and "late" not in cand(do, "F01-A")["screen"]
      and found(do, "added after the first examination: F02-B", "pass"), cand(do, "F02-B")["screen"])
f3 = TMP / "cli"
f3.mkdir()
CT.write(f3 / "design.json", {**early, "functions": [{**copy.deepcopy(CHART[0]), "candidates": copy.deepcopy(CHART[0]["candidates"][:1])}, copy.deepcopy(CHART[1])]})
out = io.StringIO()
with contextlib.redirect_stdout(out):
    rc = CT.main(["chart", str(f3 / "design.json")])
check("order: the command prints how each candidate stands and what is to do before going on, and fails until that is done",
      rc == 1 and "kept         F01-A dry block heater" in out.getvalue() and "to do before going on:" in out.getvalue()
      and "function F01" in out.getvalue().split("to do before going on:")[1], out.getvalue())

text, page = CT.description(d, d["modules"][0]), CT.system(d)
check("trace: the description takes the chosen ways to stage 2, to be drawn and not replaced",
      "Chosen way of working" in text and "F01-A, for F01 (bring the content of a tube to 60 C and keep it there): dry block heater. the tube stands in a "
      "heated metal well Applies when: the tube fits a 16 mm well." in text and "do not draw another principle" in text, text[:1500])
check("trace: stage 2 gets them as facts of the module", CT.chosen(d, d["modules"][0])[1] == {
    "id": "F02-A", "function": "F02", "text": "move a tube between the rack and the block", "name": "lift with a gripper",
    "principle": "a vertical slide carries a gripper", "conditions": []})
check("trace: system.md has the chart, the combinations, the comparison, what would change the recommendation and what is left to confirm",
      all(x in page for x in ("## Functions and candidates", "| F01-B water bath |", "| dropped |", "## Combinations", "| K02 | bath and lift |",
                              "## Selection", "Recommended: K01.", "nothing says that it is the best possible", "| bench area | R06 | 0.12 m2 of bench [estimate]",
                              "What would change the recommendation", "U01: if the content is far more viscous than water", "Left to confirm",
                              "person F01-C:")), page[page.find("## Functions"):][:2500])
CC = importlib.util.spec_from_file_location("check_cad", FLOW.REPO / "2_cad" / "check_cad.py")
CAD = importlib.util.module_from_spec(CC)
CC.loader.exec_module(CAD)
T = {"schema": "cadtwin.trace.v3", "parts": [{"id": "P01", "name": "Lift", "source": "make", "requirements": ["M01-R01"]},
                                              {"id": "P02", "name": "Block", "source": "buy", "requirements": ["M01-R01"]}],
     "explain": {"summary": "x", "steps": [{"n": 1, "text": "y"}], "motions": []},
     "ways": [{"id": "F01-A", "parts": ["P02"], "how": "the block has the well"}, {"id": "F02-A", "parts": ["P01"], "how": "the slide carries the gripper"}]}
facts = {"ways": CT.chosen(d, d["modules"][0])}
got = CAD.told(T, ["Lift", "Block"], facts)
got2 = CAD.told({**T, "ways": [{"id": "F01-A", "parts": ["P09"]}]}, ["Lift", "Block"], facts)
check("trace: the record of the CAD names the parts that carry out each chosen way; one without parts of the record is listed and fails the function "
      "criterion of the review",
      got["ways_not_answered"] == [] and got2["ways_not_answered"] == ["F01-A", "F02-A"] and "ways_not_answered" not in CAD.told(T, ["Lift", "Block"], {"motions": []})
      and {r["id"]: r["status"] for r in CAD.review({**got2, "overlaps": []}, T)[0]}["function"] == "fail", (got, got2))
p = TMP / "proj"
(p / "modules" / "M01_station" / "opus" / "work").mkdir(parents=True)
(p / "system").mkdir()
RI.write_json(p / "modules" / "M01_station" / "opus" / "work" / "trace.json", T)
doc = {"model": "opus", "stages": {"concept": {"version": "c1"}}, "modules": [{"id": "M01", "folder": "modules/M01_station", "cad": {"version": "k1"}}]}
V = SY.verification(p, d, doc, [], [], "v1", write=False)
r1 = next(x for x in V["requirements"] if x["id"] == "R01")
check("trace: the verification table goes from a requirement to its function, the candidate taken, the module and the parts",
      r1["functions"] == [{"id": "F01", "text": "bring the content of a tube to 60 C and keep it there", "candidates": 3, "modules": ["M01"],
                           "chosen": {"id": "F01-A", "name": "dry block heater", "stands": "kept"}, "parts": ["P02"]}]
      and "functions" not in next(x for x in V["requirements"] if x["id"] == "R02"), r1.get("functions"))
check("trace: it says which combination the assets follow and that nobody has accepted it yet",
      V["selection"] == {"recommended": "K01", "picks": {"F01": "F01-A", "F02": "F02-A"}, "states": d["morph"]["states"], "remaining": 4,
                         "chosen_by": "agent", "asked": None, "accepted": None}, V["selection"])
(p / "decisions.jsonl").write_text("".join(json.dumps(x) + "\n" for x in (
    {"stage": "concept", "module": None, "action": "select", "by": "person", "of": {"concept": "c0", "picks": {"F01": "F01-A", "F02": "F02-A"}}},
    {"stage": "concept", "module": None, "action": "accept", "by": "person", "time": "t9", "of": {"concept": "c1"}})), encoding="utf-8")
s2 = SY.selection_state(p, d, "c1")
check("trace: a combination the person took is theirs, and their acceptance of this concept is kept with it",
      s2["chosen_by"] == "person" and s2["accepted"] == {"by": "person", "time": "t9"} and SY.selection_state(p, d, "c2")["accepted"] is None
      and SY.selection_state(p, df, "c1")["chosen_by"] == "agent", s2)

(p / "concept").mkdir()
CT.write(p / "concept" / "design.json", d)
w1, c1 = FLOW.select_words(p, types.SimpleNamespace(select=["K03"]))
w2, c2 = FLOW.select_words(p, types.SimpleNamespace(select=["F01=F01-B"]))
check("select: a combination, or candidates for some functions on top of the recommended one, become the person's words and what is recorded",
      w1 == "I looked at the chart of candidates and I take combination K03: F01-C for F01, F01-C for F02." and c1 == {"picks": {"F01": "F01-C", "F02": "F01-C"}}
      and c2 == {"picks": {"F01": "F01-B", "F02": "F02-A"}} and "these candidates: F01-B for F01, F02-A for F02" in w2, (w1, w2))
for bad_ in (["K09"], ["F01=F09-A"], ["F09=F01-A"]):
    try:
        FLOW.select_words(p, types.SimpleNamespace(select=bad_))
        msg = ""
    except SystemExit as e:
        msg = str(e.code)
    check(f"select: {bad_[0]} is refused with what can be given", "Give the id of a combination (K01, K02, K03) or pairs" in msg, msg)

print(json.dumps({"passed": sum(ok), "total": len(ok)}))
sys.exit(0 if all(ok) else 1)
