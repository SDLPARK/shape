import os as _os; _os.environ.setdefault("SHAPE_REVIEW", "off")
"""Stage 3, without agents: what the runner takes from the CAD record (followers, orbits, drives,
masses), the proposals and open values it writes from the package's dynamics, and answers that only give values
applied by the tool itself. The fixture is a temporary folder; the rigid tools run for real on a small STEP file.

    python -I flow/tests/test_sim.py      (from the repository root, no arguments; exit code 0 = all passed)"""
import contextlib
import copy
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
SIM = TOOL.parent / "3_sim"
sys.path[:0] = [str(TOOL), str(SIM / "src"), str(SIM / "tests")]
import aflow as AF  # noqa: E402
import run_interview as RI  # noqa: E402
from cadtwin.rigid.inventory import inventory_step  # noqa: E402
from fixtures import write_hinged_box  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="cadtwin_sim_test_")).resolve()
ok, said = [], []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def log(msg, show=True):
    said.append(msg)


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


def module(name):
    mdir = TMP / "root" / name
    md = mdir / "gpt"
    for sub in ("work", "logs", "round1", "result"):
        (md / sub).mkdir(parents=True)
    return mdir, md


mdir, md = module("A01_gripper")
RI.write_json(mdir / "module.json", {
    "operations": [{"id": "O01", "kind": "act", "motions": ["shake"], "text": "shake", "seconds": 600, "wait_s": 60,
                    "repeat": {"until": "clear", "max": 6}, "step": 6}],
    "repeats": [{"operations": ["O01"], "max": 6}], "components_from_asset": ["C02"], "clearance_mm": 2.0, "components": ["C01"]})
RI.write_json(md / "work" / "trace.json", {
    "parts": [{"id": "P1", "name": "LID", "source": "buy", "mass_g": 500, "url": "https://maker.example/lid", "simplified": "outline only"},
              {"id": "P2", "name": "HINGE_PIN", "source": "make", "material": "stainless steel A2", "simplified": "no thread"},
              {"id": "P3", "name": "ISO 4762 M3x8", "source": "buy", "mass_g": 1.0}],
    "explain": {"steps": [], "motions": [
        {"name": "jaws", "type": "prismatic", "parts": ["P3"], "unit": "m", "range": [0, 0.004], "cad": {"axis": [1, 0, 0]},
         "drive": {"force_n": 20, "speed": 50, "basis": "source", "evidence": []}},
        {"name": "jaws (b)", "type": "prismatic", "with": "jaws", "unit": "m", "range": [0, 0.004], "cad": {"axis": [-1, 0, 0]}},
        {"name": "shake", "type": "orbit", "unit": "m", "radius_mm": 2.0, "frequency_hz": 25.0, "cad": {"axis": [0, 0, 1]},
         "drive": {"torque_nm": 0.084, "speed": 9000, "basis": "estimate"}}]}})
wrote = AF.digest(mdir, md)
rec = RI.read_json(md / "work" / AF.DIGEST)
mo = {m["name"]: m for m in rec["motions"]}
check("record: every part with its mass, its material and whether it is a bought part drawn as a simplified solid",
      wrote and rec["parts"] == [
          {"part": "LID", "mass_kg": 0.5, "material": None, "bought": True, "simplified": True, "url": "https://maker.example/lid"},
          {"part": "HINGE_PIN", "mass_kg": None, "material": "stainless steel A2", "bought": False, "simplified": False, "url": None},
          {"part": "ISO 4762 M3x8", "mass_kg": 0.001, "material": None, "bought": True, "simplified": False, "url": None}], rec["parts"])
check("record: the drive of an orbit is a turning drive (N*m, rad/s); a slide's is N and m/s; `with` is carried",
      mo["shake"]["drive"]["effort"] == 0.084 and mo["shake"]["drive"]["effort_unit"] == "N*m" and abs(mo["shake"]["drive"]["velocity"] - 157.079633) < 1e-5
      and mo["shake"]["radius_m"] == 0.002 and mo["jaws"]["drive"]["effort"] == 20 and mo["jaws"]["drive"]["velocity"] == 0.05
      and mo["jaws (b)"]["with"] == "jaws", mo)
facts = AF.concept_facts(mdir)
check("the times and repeats stage 1 gives an operation, and the components an asset brings, go on to the CAD session; the clearance does not",
      facts["operations"] == [{"id": "O01", "kind": "act", "motions": ["shake"], "text": "shake", "seconds": 600, "wait_s": 60,
                               "repeat": {"until": "clear", "max": 6}}]
      and facts["repeats"] == [{"operations": ["O01"], "max": 6}] and facts["components_from_asset"] == ["C02"] and "clearance_mm" not in facts, facts)

joints = [{"name": "jaws", "type": "prismatic", "parent": "base", "child": "jaw_a", "axis": [1, 0, 0], "limits": {"lower": 0.0, "upper": 0.004},
           "evidence": [{"kind": "document", "ref": "jaws", "text": "x"}]},
          {"name": "second jaw", "type": "prismatic", "parent": "base", "child": "jaw_b", "axis": [1, 0, 0], "limits": {"lower": -0.004, "upper": 0.0},
           "evidence": [{"kind": "document", "ref": "jaws (b)", "text": "the other jaw"}]},
          {"name": "shake", "type": "fixed", "parent": "base", "child": "table", "axis": [0, 0, 1], "evidence": [{"kind": "document", "ref": "shake", "text": "orbit"}]}]
RI.write_json(md / "work" / "contract.json", {"schema": "rigid_contract.v2", "bodies": [], "joints": copy.deepcopy(joints)})
AF.couple(md, log)
doc = RI.read_json(md / "work" / "contract.json")
by = {j["name"]: j for j in doc["joints"]}
check("the tool couples a joint whose motion moves with another: found by the motion it cites, sign from its axis against the record's",
      by["second jaw"].get("mimic") == {"joint": "jaws", "multiplier": -1.0, "offset": 0.0}, by["second jaw"])
check("the tool makes the fixed joint of an orbit an orbit joint and fills the drive values a joint leaves empty",
      by["shake"]["type"] == "orbit" and by["shake"]["orbit"] == {"radius_m": 0.002, "frequency_hz": 25.0}
      and by["shake"]["limits"]["effort"] == 0.084 and by["jaws"]["limits"]["effort"] == 20 and by["jaws"]["limits"]["velocity"] == 0.05
      and by["jaws"]["evidence"][-1]["basis"] == "source", (by["shake"], by["jaws"]))
n = len(said)
AF.couple(md, log)
check("it says what it wrote, records it as a version of its own, and writes nothing the second time",
      "second jaw follows jaws" in said[0] and "the tool, from the CAD record" in (md / "work" / "contract.log.jsonl").read_text(encoding="utf-8")
      and len(said) == n and RI.read_json(md / "work" / "contract.json") == doc, said)
check("the review-page build is given the record", AF.extras(md, "1")["documents_path"] == str(md / "work" / AF.DIGEST), AF.extras(md, "1"))

dyn = {"bodies": {"lid": {"mass_kg": 0.522341, "basis": "source", "from": "0.5 kg: the mass the CAD record gives from the part's page"},
                  "base": {"mass_kg": 4.2, "basis": "assumed", "from": "4.2 kg: volume at 2700 kg/m^3, a density nobody gave"}},
       "joints": {"jaws": {"effort": {"value": 20.0, "used": 20.0, "basis": "source", "from": "the drive of 'jaws' in the CAD record"},
                           "velocity": {"value": None, "used": 1000.0, "basis": "assumed", "from": "nothing gives the speed"},
                           "acceleration": {"value": None, "used": 20000.0, "basis": "calculated", "from": "effort 20 N / moved mass 0.001 kg"}},
                  "lift": {"effort": {"value": None, "used": 0.0, "basis": "assumed", "from": "nothing gives the force of the drive"},
                           "velocity": {"value": None, "used": 1000.0, "basis": "assumed", "from": "nothing gives the speed"},
                           "acceleration": {"value": None, "used": None, "basis": "assumed", "from": "no force to work it out from"}}}}
RI.write_json(md / "work" / "review_build_1" / "package" / "contract" / "report.json", {"dynamics": dyn})


def q(qid, rule, target, value, kind="number"):
    return {"id": qid, "rule": rule, "part": "dynamics", "kind": kind, "question": qid, "target": target, "asked_by": "mcp",
            "current": {"value": value, "status": "pending" if value is None else "inferred"}, "answer": "", "text": "", "answered_by": "user"}


RI.write_json(md / "round1" / "kinematics.json", {"schema": "rigid_interview.v1", "part": "kinematics", "questions": []})
RI.write_json(md / "round1" / "dynamics.json", {"schema": "rigid_interview.v1", "part": "dynamics", "questions": [
    q("bodies[lid].mass_kg", "mass", "lid", None), q("bodies[base].mass_kg", "mass", "base", None),
    q("joints[jaws].acceleration", "acceleration", "jaws", None), q("joints[lift].acceleration", "acceleration", "lift", None),
    q("joints[jaws].effort_velocity", "effort_velocity", "jaws", [20.0, None], "numbers")]})
filled = AF.propose(md, "1")
d = {x["id"]: x for x in RI.read_json(md / "round1" / "dynamics.json")["questions"]}
check("a mass the contract leaves empty is proposed as the package worked it out, with the package's word for it",
      filled == 3 and d["bodies[lid].mass_kg"]["answer"] == 0.5223 and d["bodies[lid].mass_kg"]["answered_by"] == "proposal"
      and d["bodies[lid].mass_kg"]["proposed"]["basis"] == "source" and d["bodies[lid].mass_kg"]["proposed"]["label"] == "source"
      and d["bodies[base].mass_kg"]["proposed"]["basis"] == "estimate" and d["bodies[base].mass_kg"]["proposed"]["label"] == "assumed"
      and d["bodies[base].mass_kg"]["proposed"]["from"].startswith("the package (assumed): 4.2 kg"), d["bodies[lid].mass_kg"])
check("an acceleration is proposed where it could be calculated; where nothing gives it, and for a drive value, the question stays open",
      d["joints[jaws].acceleration"]["answer"] == 20000.0 and d["joints[jaws].acceleration"]["proposed"]["label"] == "calculated"
      and d["joints[lift].acceleration"]["proposed"]["answer"] is None and d["joints[lift].acceleration"]["proposed"]["basis"] == "open"
      and d["joints[jaws].effort_velocity"]["proposed"]["answer"] is None, (d["joints[jaws].acceleration"], d["joints[lift].acceleration"]))

res = md / "result"
(res / "package").mkdir()
RI.write_json(res / "contract.json", {"schema": "rigid_contract.v2", "bodies": [{"name": "lid"}, {"name": "base"}], "joints": [
    {"name": "jaws", "type": "prismatic", "parent": "base", "child": "jaw_a", "axis": [1, 0, 0], "home": 0.0, "actuated": True,
     "limits": {"lower": 0.0, "upper": 0.004, "effort": 20.0}},
    {"name": "second jaw", "type": "prismatic", "parent": "base", "child": "jaw_b", "axis": [1, 0, 0], "mimic": {"joint": "jaws", "multiplier": -1.0}},
    {"name": "shake", "type": "orbit", "parent": "base", "child": "table", "axis": [0, 0, 1], "orbit": {"radius_m": 0.002, "frequency_hz": 25.0}}]})
RI.write_json(res / "package" / "report.json", {"bodies": {"lid": {"mass_kg": 0.522341, "density_kg_m3": 2700.0}, "base": {"mass_kg": 4.2, "density_assumed": True, "density_kg_m3": 2700.0}},
                                                "dynamics": dyn})
AF.open_values(md)
ov = RI.read_json(res / "open_values.json")["values"]
row = {r["what"]: r for r in ov}
check("open values: a drive value nobody gave carries what the model uses and its basis; a calculated one is not called assumed",
      row["joints[jaws].limits.velocity"]["state"] == "assumed" and row["joints[jaws].limits.velocity"]["basis"] == "assumed"
      and row["joints[jaws].limits.velocity"]["used"] == "1000 m/s (assumed: nothing gives the speed)"
      and row["joints[jaws].limits.acceleration"]["state"] == "never_asked" and row["joints[jaws].limits.acceleration"]["basis"] == "calculated"
      and row["joints[jaws].limits.acceleration"]["used"] == "2e+04 m/s/s (calculated: effort 20 N / moved mass 0.001 kg)"
      and row["joints[jaws].limits.effort"]["used"] == "20.0 N" and "basis" not in row["joints[jaws].limits.effort"], row["joints[jaws].limits.velocity"])
check("open values: a mass says how it came about; a follower and an orbit have one row each, their values are not listed apart",
      row["bodies[lid].mass_kg"]["used"].startswith("0.5223 kg (source: 0.5 kg: the mass the CAD record gives") and row["bodies[lid].mass_kg"]["state"] == "never_asked"
      and row["bodies[base].mass_kg"]["state"] == "assumed" and row["bodies[base].mass_kg"]["basis"] == "assumed"
      and [r["what"] for r in ov if "second jaw" in r["what"]] == ["joints[second jaw]"] and "follows jaws x -1" in row["joints[second jaw]"]["used"]
      and [r["what"] for r in ov if "shake" in r["what"]] == ["joints[shake]"] and "radius 0.002 m at 25.0 Hz" in row["joints[shake]"]["used"],
      [r["what"] for r in ov])

P = {"proposed": {"answer": [0.0, 1.9], "text": "from the data sheet"}}
cases = [({"kind": "numbers", "rule": "limits", "answer": [0.0, 1.5], "text": "from the data sheet", **P}, None),
         ({"kind": "numbers", "rule": "limits", "answer": [0.0, 1.5], "text": "also make the lid longer", **P}, "the person wrote words of their own"),
         ({"kind": "confirm", "rule": "joint", "answer": "yes", "text": ""}, None),
         ({"kind": "confirm", "rule": "joint", "answer": "no", "text": ""}, "a no: the model must be changed"),
         ({"kind": "confirm", "rule": "body", "answer": "unknown", "text": ""}, None),
         ({"kind": "text", "rule": "open", "answer": "The lid also slides.", "text": ""}, "an answer in words"),
         ({"kind": "text", "rule": "open", "answer": "No.", "text": "", "proposed": {"answer": "No.", "text": ""}}, None),
         ({"kind": "choice", "rule": "floating", "answer": "right as drawn", "text": ""}, "an answer in words"),
         ({"kind": "steps", "rule": "motions", "answer": [{"joint": "lid", "to": 1.0, "start_s": 0}], "text": ""}, None),
         ({"kind": "choice", "asked_by": "agent", "answer": "b", "text": "", "patches": {"a": [], "b": []}, "proposed": {"answer": "a"}},
          "an agent's question none of whose answers changes the model by itself"),
         ({"kind": "choice", "asked_by": "agent", "answer": "a", "text": "", "patches": {"a": [], "b": []}, "proposed": {"answer": "a"}},
          "an agent's question none of whose answers changes the model by itself"),
         ({"kind": "choice", "asked_by": "agent", "answer": "unknown", "text": "", "patches": {"a": [], "b": []}, "proposed": {"answer": "a"}}, None),
         ({"kind": "choice", "asked_by": "agent", "answer": "a", "text": "", "patches": {"a": [], "b": [{"op": "remove", "path": "/x"}]}, "proposed": {"answer": "a"}}, None),
         ({"kind": "choice", "asked_by": "agent", "answer": "b", "text": "", "patches": {"a": [], "b": [{"op": "remove", "path": "/x"}]}, "proposed": {"answer": "a"}}, None),
         ({"kind": "confirm", "asked_by": "agent", "answer": "yes", "text": "", "patches": {"yes": [], "no": []}, "proposed": {"answer": "yes"}},
          "an agent's question none of whose answers changes the model by itself"),
         ({"kind": "number", "asked_by": "agent", "answer": 3, "text": "", "patch": [], "proposed": {"answer": 2}}, "an agent's question answered otherwise than proposed"),
         ({"kind": "number", "rule": "mass", "answer": "", "text": ""}, None)]
got = [AF.needs_session(c) for c, _ in cases]
check("answers that only give or confirm a value need no session; a no, words of the person's own, answers in words and an agent's question "
      "that no answer of which changes the model do",
      got == [w for _, w in cases], got)

mdir2, md2 = module("A02_box")
with quiet():
    step = write_hinged_box(md2 / "box.step")
    inv = Path(inventory_step(step, md2 / "work" / "inventory")["inventory_path"])
box = json.loads((SIM / "src" / "cadtwin" / "rigid" / "contract_schema.json").read_text(encoding="utf-8"))["example"]
box["step_sha256"] = RI.read_json(inv)["source"]["sha256"]
box["joints"][0].update(limits={"lower": 0.0, "upper": 1.9, "effort": 2.5, "velocity": 3.0}, home=0.0, actuated=True, status="inferred")
contract = md2 / "work" / "contract.json"
RI.write_json(contract, box)
env = dict(RI.clean_env(), PYTHONPATH=str(SIM / "src"), CADTWIN_REVIEW="1")
asked = AF._mcp(AF.MCP_QUESTIONS, [inv, contract, md2 / "round1", ""], env)
AF.propose(md2, "1")
(md2 / "round1" / "READY").write_text("")


def answers(change):
    for part in RI.PARTS:
        f = md2 / "round1" / f"{part}.json"
        data = RI.read_json(f)
        for x in data["questions"]:
            if x["id"] in change:
                x.update(change[x["id"]], answered_by="user", seen=True)
            elif not RI.ASK.has_answer(x) and part == "kinematics":
                x["answer"] = "unknown"
        RI.write_json(f, data)


before = RI.sha256(contract)
keep = {part: (md2 / "round1" / f"{part}.json").read_text(encoding="utf-8") for part in RI.PARTS}
answers({"joints[lid_hinge].status": {"answer": "no"}})
no = AF.apply_by_tool(md2, "1", "apply_round1", log)
check("a no goes to a session: the tool applies nothing and marks nothing",
      asked.get("kinematics") and no is False and RI.sha256(contract) == before and not (md2 / "work" / "ROUND1_DONE").exists()
      and not (md2 / "logs" / "apply_round1_run.json").exists() and not (md2 / "round1" / "applied.json").exists(), (asked, no))
for part, text in keep.items():
    (md2 / "round1" / f"{part}.json").write_text(text, encoding="utf-8")
answers({"joints[lid_hinge].limits": {"answer": [0.0, 1.5]}, "joints[lid_hinge].acceleration": {"answer": 40.0}})
noted = AF.apply_by_tool(md2, "1", "apply_round1", log, "The motor floats in midair.")
text_n = AF.fill("apply.md", {"{DEFERRED_NOTE}": "", "{CHECKS}": "", "{NOTE}": "NOTE-HERE"})
check("a note the person wrote with the answers goes to a session: the tool applies nothing, and the prompt of that session has a place for the note "
      "and tells it to act on its own questions that carry no patch",
      noted is False and RI.sha256(contract) == before and not (md2 / "work" / "ROUND1_DONE").exists() and not (md2 / "logs" / "apply_round1_run.json").exists()
      and "yourself.NOTE-HERE" in text_n and "your own questions that carry no patch" in text_n, (noted, text_n[:400]))
yes = AF.apply_by_tool(md2, "1", "apply_round1", log)
after = RI.read_json(contract)["joints"][0]
run = RI.read_json(md2 / "logs" / "apply_round1_run.json") if yes else {}
done = {r["question_id"]: r["status"] for r in RI.read_json(md2 / "round1" / "applied.json")["answers"]} if yes else {}
check("a changed limit and a new acceleration are applied by the tool itself: the contract has them, the round is done, no session, cost 0",
      yes is True and after["limits"]["upper"] == 1.5 and after["limits"]["acceleration"] == 40.0 and after["limits"]["effort"] == 2.5
      and (md2 / "work" / "ROUND1_DONE").exists() and run.get("tool") is True and run["result"] == {"round_cost_usd": 0.0} and run["session_id"] is None
      and done.get("joints[lid_hinge].limits") == "applied" and done.get("joints[lid_hinge].status") == "kept"
      and not (md2 / "work" / "apply_trial_1").exists() and AF.state.__name__ == "state", (yes, after, run, done))
check("what the person changed is their evidence; a proposal nobody looked at stays a design value",
      yes and any(e.get("kind") == "interview" and e.get("ref") == "joints[lid_hinge].limits" for e in after["evidence"]) and after["status"] == "inferred",
      after.get("evidence"))
again = AF.apply_by_tool(md2, "1", "apply_round1", log)
check("answers written for another state of the contract are left to a session", again is False)

print(json.dumps({"passed": sum(ok), "total": len(ok)}))
if all(ok):
    shutil.rmtree(TMP, ignore_errors=True)
else:
    print(f"fixture kept: {TMP}")
sys.exit(0 if all(ok) else 1)
