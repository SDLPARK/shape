"""The autopilot of the viewer's server: it takes the steps of two projects without a page, sends one round of fixes, waits for the usage limit."""
import importlib.util
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TMP = Path(tempfile.mkdtemp(prefix="shape_auto_"))
passed, total = 0, 0


def check(name, ok, got=""):
    global passed, total
    total += 1
    passed += bool(ok)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  got {got}"))


# A flow that only moves the states of project.json on, as the real one does, and writes down what it was asked.
RUNNER = '''
import json, sys, time
from datetime import datetime
from pathlib import Path
p, cmd, *rest = Path(sys.argv[1]), sys.argv[2], *sys.argv[3:]
module = rest[0] if rest and not rest[0].startswith("--") else None
P = json.loads((p / "project.json").read_text())
now = datetime.now().astimezone().isoformat()
text = rest[rest.index("--reply") + 1] if "--reply" in rest else ""
with open(p.parent / "asked.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps([p.name, cmd, module, [x for x in rest if x.startswith("--") and x not in ("--by", "--by-model", "--lane", "--json")], text]) + "\\n")
by = rest[rest.index("--by") + 1] if "--by" in rest else None
S, M, todos = P["stages"], P["modules"][0], []
said = {"time": now, "stage": cmd, "module": module, "by": by, "action": "reply" if text else "run", "result": "applied"}
if "--problem" in rest:
    said["problem"] = rest[rest.index("--problem") + 1]
with open(p / "decisions.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps(said) + "\\n")
hit = p / "limit.json"
if cmd == "cad":
    logs = p / "modules" / "M01_a" / "opus" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    if hit.exists():
        (logs / "round0_run.json").write_text(json.dumps({"usage_limit": True, "usage_resets": json.loads(hit.read_text())}))
        hit.unlink()
        M["cad"]["status"] = "failed"
        todos = [{"kind": "resume", "stage": "cad", "module": "M01", "limit": "usage", "resets": time.time() - 5, "text": "stopped"}]
        (p / "project.json").write_text(json.dumps({**P, "todos": todos}))
        sys.exit(1)
    (logs / "round0_run.json").write_text("{}")
    M["cad"]["status"] = "done" if "--proceed" in rest else "waiting"
    todos = [] if "--proceed" in rest else [{"kind": "proceed", "stage": "cad", "module": "M01", "text": "look"}]
    M["sim"] = {"status": "idle"}
    S["system"]["stale"] = S["system"]["status"] == "done"
elif cmd == "sim":
    M["sim"]["status"] = "done" if "--submit" in rest else "waiting"
    todos = [] if "--submit" in rest else [{"kind": "answers", "stage": "sim", "module": "M01", "text": "answers"}]
elif cmd == "concept":
    S["concept"]["status"] = "done" if "--proceed" in rest else "waiting"
    todos = [] if "--proceed" in rest else [{"kind": "proceed", "stage": "concept", "module": None, "text": "read"}]
elif cmd == "system":
    n = P.get("made", 0) + 1
    rows = [] if n > 1 else json.loads((p / "found.json").read_text())
    (p / "system").mkdir(exist_ok=True)
    (p / "system" / "verification.json").write_text(json.dumps({"time": now, "problems": rows}))
    S["system"] = {"status": "done", "stale": False, "version": str(n), "verification": "system/verification.json", "problems": {"count": len(rows), "sent": {}},
                   "isaac": {"status": "idle"}}
    P["made"] = n
    todos = [{"kind": "isaac", "stage": "system", "module": None, "text": "test"}]
elif cmd == "isaac":
    S["system"]["isaac"]["status"] = "declined"
(p / "project.json").write_text(json.dumps({**P, "todos": todos}))
print(json.dumps({"ok": True}))
'''
(TMP / "flow").mkdir()
(TMP / "flow" / "run.py").write_text(RUNNER, encoding="utf-8")
for f in ("models.py", "api_prices.json"):
    shutil.copy(ROOT / "flow" / f, TMP / "flow" / f)
spec = importlib.util.spec_from_file_location("shape_app_auto", ROOT / "ui" / "app.py")
APP = importlib.util.module_from_spec(spec)
spec.loader.exec_module(APP)
APP.CFG.projects, APP.CFG.runner, APP.CFG.python, APP.CFG.lane, APP.CFG.by, APP.CFG.read_only = TMP / "projects", TMP / "flow" / "run.py", sys.executable, 1, None, False
A, APP.fresh_status = APP.AUTO, lambda root: None

fix = lambda stage, module, text: {"stage": stage, "module": module, "args": ["--reply"], "text": text, "paid": True}  # noqa: E731
FOUND = [{"id": "PB01", "key": "k1", "reason": "r1", "fix": fix("cad", "M01", "Move the post.")}, {"id": "PB02", "key": "k2", "reason": "r2", "fix": fix("cad", "M01", "Turn the plate.")},
         {"id": "PB03", "key": "k3", "reason": "r3", "kind": "change_request", "fix": fix("concept", None, "Drop W1."), "also": [{"stage": "cad", "module": "M01"}]},
         {"id": "PB04", "key": "k4", "reason": "r4", "fix": fix("sim", "M01", "Lower the limit.")}]


def project(name, found=()):
    root = TMP / "projects" / name
    root.mkdir(parents=True)
    (root / "project.json").write_text(json.dumps({"name": name, "model": "opus", "entry": "workflow", "stages": {"concept": {"status": "done", "cost_usd": 1.0}, "system": {"status": "idle"}},
                                                   "modules": [{"id": "M01", "needs_cad": True, "cad": {"status": "idle"}, "sim": None}], "todos": []}))
    (root / "found.json").write_text(json.dumps(list(found)))
    return root


def go(until, most=60):
    t = time.time()
    while time.time() - t < most and not until():
        A.turn()
        time.sleep(0.02)


one, two = project("one", FOUND), project("two")
off = project("off")
(off / "autopilot.json").write_text('{"on": true, "cycles": 3, "used": 0}')
on1, on2 = A.change(one, {"on": True, "cycles": 2, "parallel": 3}), A.change(two, {"on": True, "cycles": 2})
go(lambda: not A.kept(one)["on"] and not A.kept(two)["on"])
asked = [json.loads(x) for x in (TMP / "projects" / "asked.jsonl").read_text(encoding="utf-8").splitlines()]
mine = lambda n: [[c, m, a] for p, c, m, a, _ in asked if p == n]  # noqa: E731
check("both projects are taken to the end without a page: every step in its order, and the last word says why it stopped",
      mine("two") == [["cad", None, []], ["cad", "M01", ["--proceed"]], ["sim", None, []], ["sim", "M01", ["--submit"]], ["system", None, []], ["isaac", None, ["--yes"]]]
      and A.shown(two)["why"] == "done, no problem left." and A.shown(one)["why"] == "done, no problem left.", (mine("two"), A.shown(one), A.shown(two)))
first = [i for i, x in enumerate(asked) if x[0] == "two"]
check("the two take turns", first and first[0] < 3 and asked[0][0] != asked[1][0], [x[0] for x in asked])
sent = [x for x in asked if x[0] == "one" and x[4]]
check("one round of fixes goes upstream first, one change for each stage and module, and the model of a module whose CAD changes waits",
      [(x[1], x[2]) for x in sent] == [("concept", None), ("cad", "M01")] and sent[0][4] == "Drop W1." and "--problem" in sent[1][3]
      and "answers 3 problems" in sent[1][4] and "Move the post." in sent[1][4] and "Turn the plate." in sent[1][4] and "draw the end of M01" in sent[1][4]
      and sent[1][4].startswith("This change was written before the concept changed") and A.shown(one)["used"] == 1, sent)
check("what an agent proposed is accepted between the changes", mine("one")[6:11] == [["concept", None, ["--reply", "--problem"]], ["concept", None, ["--proceed"]],
      ["cad", "M01", ["--reply", "--problem"]], ["cad", "M01", ["--proceed"]], ["sim", None, []]], mine("one"))
check("a project whose autopilot was turned on before this version, or in another viewer, is not run", mine("off") == [] and A.shown(off)["on"] is False and "Turn it on here" in A.shown(off)["why"])
told = A.told(one)
check("what it did is kept for the alerts of the page", any(x.get("fixes") == 4 and x["round"] == 1 for x in told) and any((x.get("todo") or {}).get("kind") == "answers" for x in told))

cap = project("cap")
A.change(cap, {"on": True, "cap_usd": 1})
go(lambda: not A.kept(cap)["on"])
check("the cost cap stops it before a step starts", "has reached the cap of $1.00" in A.shown(cap)["why"] and not [x for x in asked if x[0] == "cap"])

lim = project("lim")
over = time.time() + 3600
(lim / "limit.json").write_text(json.dumps(over))
A.change(lim, {"on": True})
go(lambda: A.shown(lim).get("until"))
waits = A.shown(lim)
before = len((TMP / "projects" / "asked.jsonl").read_text(encoding="utf-8").splitlines())
for _ in range(5):
    A.turn()
check("a session stopped by the usage limit does not end it: it waits until the limit is over and starts nothing meanwhile",
      waits["on"] and abs(waits["until"] - over - 60) < 2 and len((TMP / "projects" / "asked.jsonl").read_text(encoding="utf-8").splitlines()) == before
      and any(x.get("wait") and x["known"] for x in A.told(lim)), waits)
A.note(lim, until=time.time() - 1)
go(lambda: not A.kept(lim)["on"])
asked = [json.loads(x) for x in (TMP / "projects" / "asked.jsonl").read_text(encoding="utf-8").splitlines()]
check("after that it goes on with the session that stopped, to the end", mine("lim")[:3] == [["cad", None, []], ["cad", "M01", ["--retry"]], ["cad", "M01", ["--proceed"]]]
      and A.shown(lim)["why"] == "done, no problem left.", (mine("lim"), A.shown(lim)))

again = project("again", FOUND[:1])
A.change(again, {"on": True})
go(lambda: (A.kept(again).get("run") or {}).get("now"))
B = APP.auto.Autopilot(A.host)  # the viewer is started again while a command runs
while APP.JOB.busy():
    time.sleep(0.05)
APP.JOB.ended.clear()
check("a second viewer of the same folder takes no step", not B.turn() and not B.held and A.held)
A.held.close()
APP.AUTO = A = B
go(lambda: not A.kept(again)["on"])
asked = [json.loads(x) for x in (TMP / "projects" / "asked.jsonl").read_text(encoding="utf-8").splitlines()]
check("a viewer started again goes on where it was, and starts nothing twice", A.shown(again)["why"] == "done, no problem left." and mine("again")[:2] == [["cad", None, []], ["cad", "M01", ["--proceed"]]],
      (A.shown(again), mine("again")))
turned = project("turned")
A.change(turned, {"on": True})
A.turn()
A.change(turned, {"on": False})
while APP.JOB.busy():
    time.sleep(0.05)
A.turn()
asked = [json.loads(x) for x in (TMP / "projects" / "asked.jsonl").read_text(encoding="utf-8").splitlines()]
check("turned off, nothing more starts", len(mine("turned")) == 1, mine("turned"))
shutil.rmtree(TMP, ignore_errors=True)
print(json.dumps({"passed": passed, "total": total}))
sys.exit(0 if passed == total else 1)
