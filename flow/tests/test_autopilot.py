"""The autopilot of the viewer's server: it takes the steps of two projects without a page, sends one round of fixes, waits for the usage limit."""
import importlib.util
import json
import shutil
import sys
import tempfile
import time
from datetime import datetime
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
    S["system"]["stale"] = S["system"]["status"] == "done"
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
free = project("free", [{"id": "PB01", "key": "k1", "reason": "r1", "fix": {"stage": "sim", "module": "M01", "args": ["--rebuild"], "text": None, "paid": False}}])
A.change(free, {"on": True, "cycles": 2})
go(lambda: not A.kept(free)["on"])
asked = [json.loads(x) for x in (TMP / "projects" / "asked.jsonl").read_text(encoding="utf-8").splitlines()]
check("a fix that needs no session, the model built again, is sent as well",
      mine("free")[4:8] == [["system", None, []], ["isaac", None, ["--yes"]], ["sim", "M01", ["--rebuild"]], ["sim", "M01", ["--submit"]]] and A.shown(free)["why"] == "done, no problem left.", (mine("free"), A.shown(free)))
broke = project("broke")
(broke / "project.json").write_text(json.dumps({**json.loads((broke / "project.json").read_text()), "stages": {"concept": {"status": "failed"}, "system": {"status": "idle"}}}))
A.change(broke, {"on": True, "cycles": 1})
go(lambda: not A.kept(broke)["on"])
asked = [json.loads(x) for x in (TMP / "projects" / "asked.jsonl").read_text(encoding="utf-8").splitlines()]
check("a concept that failed or was stopped is tried once more, as a CAD is, and the project goes on",
      mine("broke")[:3] == [["concept", None, ["--retry"]], ["concept", None, ["--proceed"]], ["cad", None, []]] and A.shown(broke)["why"] == "done, no problem left.", (mine("broke"), A.shown(broke)))
given = project("given")
(given / "project.json").write_text(json.dumps({"name": "given", "model": "opus", "entry": "cad", "stages": {"concept": {"status": "idle"}, "system": {"status": "idle"}},
                                                "modules": [{"id": "M01", "needs_cad": True, "cad": {"status": "done"}, "sim": {"status": "idle"}}], "todos": []}))
A.change(given, {"on": True, "cycles": 1})
go(lambda: not A.kept(given)["on"])
asked = [json.loads(x) for x in (TMP / "projects" / "asked.jsonl").read_text(encoding="utf-8").splitlines()]
check("equipment given as CAD: its plan is made first, then its models", mine("given")[:3] == [["concept", None, []], ["concept", None, ["--proceed"]], ["sim", None, []]]
      and A.shown(given)["why"] == "done, no problem left.", (mine("given"), A.shown(given)))
asks = project("asks")
(asks / "project.json").write_text(json.dumps({**json.loads((asks / "project.json").read_text()), "stages": {k: {"status": "done", "stale": k == "system"} for k in ("concept", "cad", "sim", "system")},
    "modules": [{"id": "M01", "needs_cad": True, "cad": {"status": "done"}, "sim": {"status": "done"}}],
    "todos": [{"kind": "review", "stage": s, "module": "M01", "request": f"M02:Q0{i}", "text": "M02 asks of M01"} for i, s in enumerate(("concept", "cad"), 1)]}))
A.change(asks, {"on": True, "cycles": 1})
go(lambda: not A.kept(asks)["on"])
asked = [json.loads(x) for x in (TMP / "projects" / "asked.jsonl").read_text(encoding="utf-8").splitlines()]
check("with every model made, a system that is out of date is made again before what the modules ask of each other is answered: those go together, as its problems",
      mine("asks") == [["system", None, []], ["isaac", None, ["--yes"]]], (mine("asks"), A.shown(asks)))
told = A.told(one)
check("what it did is kept for the alerts of the page", any(x.get("fixes") == 4 and x["round"] == 1 for x in told) and any((x.get("todo") or {}).get("kind") == "answers" for x in told))

once = project("once", FOUND[:2])
P = json.loads((once / "project.json").read_text())
found_at = datetime.fromtimestamp(time.time() - 60).astimezone().isoformat()
P["stages"]["system"] = {"status": "done", "stale": False, "version": "1", "verification": "system/verification.json", "problems": {"count": 2, "sent": {}}, "isaac": {"status": "idle"}}
P["modules"][0] |= {"cad": {"status": "done"}, "sim": {"status": "done"}}
(once / "system").mkdir()
(once / "system" / "verification.json").write_text(json.dumps({"time": found_at, "problems": FOUND[:2]}))
(once / "project.json").write_text(json.dumps({**P, "todos": [{"kind": "isaac", "stage": "system", "module": None, "text": "test"}]}))
begun = A.change(once, {"on": True, "once": True})
go(lambda: not A.kept(once)["on"])
asked = [json.loads(x) for x in (TMP / "projects" / "asked.jsonl").read_text(encoding="utf-8").splitlines()]
check("one round: the fixes of the problems found go, what they change is accepted and made again, the system is checked once more, and it stops without Isaac Sim",
      begun["once"] and mine("once") == [["cad", "M01", ["--reply", "--problem"]], ["cad", "M01", ["--proceed"]], ["sim", None, []], ["sim", "M01", ["--submit"]], ["system", None, []]]
      and A.shown(once)["used"] == 1 and A.shown(once)["why"].startswith("done, 1 round of fixes sent; 2 problems left"), (mine("once"), A.shown(once)))
check("Autopilot turned on after that has its own rounds again", "once" not in A.change(once, {"on": True}) and A.change(once, {"on": False})["cycles"] == 3)

cap = project("cap")
A.change(cap, {"on": True, "cap_usd": 1})
go(lambda: not A.kept(cap)["on"])
check("the cost cap stops it before a step starts", "has reached the cap of $1.00" in A.shown(cap)["why"] and not [x for x in asked if x[0] == "cap"])

def stood(change):
    """The effort in the settings after the change, and the words after the project on the command line of the stand-in."""
    A.change(cap, change)
    cmds, real = [], A.host.auto.subprocess
    A.host.auto.subprocess = type("S", (), {"run": lambda cmd, **kw: cmds.append(cmd[3:]) or type("R", (), {"stdout": '{"error": "x"}', "stderr": ""})})
    try:
        A.stand(type("P", (), {"root": cap}), A.kept(cap), {"stage": "cad", "module": "M01", "kind": "reply"})
    finally:
        A.host.auto.subprocess = real
    return A.kept(cap).get("effort"), *cmds


efforts = [stood(x) for x in ({}, {"model": "gpt-6.1-sol", "effort": "high"}, {"cycles": 2}, {"effort": "default"}, {"effort": "--x"})]
check("the stand-in answers with the model and the effort of the helper; with no effort chosen, or one that is no level, with the model's own",
      efforts == [(None, []), *[("high", ["--model", "gpt-6.1-sol", "--effort", "high"])] * 2, *[(None, ["--model", "gpt-6.1-sol"])] * 2], efforts)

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
cut = project("cut")
job = {"stage": "cad", "module": "M01", "since": datetime.now().astimezone().isoformat(timespec="seconds"), "item": 0}
item = {"ids": ["PB01"], "stage": "cad", "module": "M01", "state": "running", "args": ["--reply", "Move the post."]}
A.change(cut, {"on": True})
ends = []
for row in (None, "failed", "applied"):  # the viewer was closed during a fix: what the flow wrote down tells how it ended
    if row:
        (cut / "decisions.jsonl").write_text(json.dumps({"time": datetime.now().astimezone().isoformat(), "stage": "cad", "module": "M01", "action": "reply", "result": row}) + "\n")
    A.note(cut, now=job, batch={"active": True, "items": [dict(item)]})
    A.ended(cut, A.kept(cut)["run"])
    ends.append(A.kept(cut)["run"]["batch"]["items"][0]["state"])
check("a fix that was cut off is sent again, one that ended is not", ends == ["waiting", "failed", "sent"], ends)
kept_run, asked_for = A.run, []
A.run = lambda p, doc, stage, module, args, i: asked_for.append((stage, module)) or True
for why in (["concept"], ["concept", "tools"]):  # the concept was changed for PB01; nothing was sent for PB02 yet
    row = {"stage": "cad", "module": "M01", "args": ["--reply", "Move the post."]}
    left = {"active": True, "items": [{"ids": ["PB01"], "stage": "concept", "module": None, "state": "sent"}, {**row, "ids": ["PB01"], "state": "waiting"}, {**row, "ids": ["PB02"], "module": "M02", "state": "waiting"}]}
    P_ = APP.auto.Project(A.host, cut)
    P_.stage = lambda key, why=why: {"status": "done", "stale": True, "stale_why": why}
    for _ in range(3):
        A.send(P_, {}, left)
        for x in left["items"]:
            x["state"] = "sent" if x["state"] == "running" else x["state"]
    asked_for.append(A.kept(cut)["run"]["batch"]["active"])
A.run = kept_run
check("when the tools changed in the middle of a round, what was begun is finished and the other problems wait for the next System",
      asked_for == [("cad", "M01"), ("cad", "M02"), False, ("cad", "M01"), False], asked_for)
A.note(cut, batch={"active": True, "items": [dict(item)]})
A.change(cut, {"on": False})
check("turned off in the middle of a round, the page offers the fixes again", A.shown(cut)["batch"]["active"] is False and A.kept(cut)["run"]["batch"]["active"] is True)
part = {"group": "g", "module": "M01", "part": "P1", "key": "M01:P1", "maker": "X", "number": "1", "product": "1", "name": "rail", "core": True, "page": "maker", "file": "a.step", "late": False}
keep_get, waits_for = APP.to_get, []
for state_ in ("added", "sent"):
    APP.to_get = lambda root: {"parts": [dict(part, state=state_)]}
    waits_for.append(A.files(APP.auto.Project(A.host, cut), {}))
APP.to_get = keep_get
check("a maker's file the CAD agent was told of is not waited for", waits_for == ["wait", ""], waits_for)

APP.CADFILE.GET = lambda url, part=None, most=0: (0, url, b"")  # no internet
cads = project("cads")
(cads / "modules" / "M01_a").mkdir(parents=True)
buy = lambda i, **k: {"id": i, "name": i, "source": "buy", "maker": "X", "part_number": i, "get": {"url": "https://maker.example/" + i, "at": "maker"}, **k}  # noqa: E731
(cads / "modules" / "M01_a" / "trace.json").write_text(json.dumps({"parts": [buy("P1"), buy("P2"), buy("P3")], "explain": {"motions": [{"parts": ["P1", "P2"]}]}}))
P = json.loads((cads / "project.json").read_text(encoding="utf-8"))
P["modules"][0] |= {"cad": {"status": "done", "trace": "modules/M01_a/trace.json"}, "sim": {"status": "idle"}}
(cads / "project.json").write_text(json.dumps(P))
A.change(cads, {"on": True, "cad_wait_h": 5})
A.turn()
first = A.shown(cads)
A.turn()
check("it waits for the maker's CAD files of the parts that move, for the hours the person set", first["cad_wait_h"] == 5 and abs(first["cad_until"] - time.time() - 5 * 3600) < 60
      and not APP.JOB.busy() and {x["state"] for x in APP.to_get(cads)["parts"]} == {"open"}, first)
file_ = next(x["group"] for x in APP.to_get(cads)["parts"] if x["part"] == "P2")
(cads / "input" / "vendor").mkdir(parents=True)
(cads / "input" / "vendor" / "p2.step").write_text("x")
APP.write_atomic(cads / APP.GET_FILE, json.dumps({"files": {file_: "p2.step"}}).encode())
A.note(cads, asked=time.time() - 6 * 3600)
more = A.shown(cads)["cad_until"] - time.time()
A.quiet.clear()
A.turn()
still = not APP.JOB.busy() and "asked" in A.kept(cads)["run"]
import os  # noqa: E402
os.utime(cads / "input" / "vendor" / "p2.step", (time.time() - 6 * 3600,) * 2)
A.quiet.clear()
A.turn()
check("a file that is added starts the time again; when it is over the files that are there are used and the rest keeps its similar shape",
      abs(more - 5 * 3600) < 60 and still and [x["state"] for x in APP.to_get(cads)["parts"]] == ["similar", "queued", "similar"] and "cad_until" not in A.shown(cads)
      and {k: A.told(cads)[-1].get(k) for k in ("similar", "files", "hours")} == {"similar": 2, "files": 1, "hours": 5}, (more, still, APP.to_get(cads)["parts"], A.told(cads)))
A.turn()
while APP.JOB.busy():
    time.sleep(0.02)
asked = [json.loads(x) for x in (TMP / "projects" / "asked.jsonl").read_text(encoding="utf-8").splitlines()]
(cads / "project.json").write_text(json.dumps(P))
check("the file goes to the CAD agent then, and can still be given for a part that kept its similar shape", mine("cads") == [["cad", "M01", ["--reply"]]]
      and "p2.step" in [x[4] for x in asked if x[0] == "cads"][0] and not APP.settle_get(cads, use=["M01:P1"]) and APP.to_get(cads)["parts"][0]["state"] == "open", mine("cads"))
said_ = (lambda s: importlib.util.module_from_spec(s))(importlib.util.spec_from_file_location("summary_", ROOT / "ui" / "summary.py"))
said_.__spec__.loader.exec_module(said_)
check("the summary names the products drawn with a similar shape", "X P1 (M01)" in said_.page(cads) and "Similar shapes" not in said_.page(one))
A.change(cads, {"on": False})

late = project("late")
stopped = [{"kind": "resume", "stage": "cad", "module": m, "limit": "usage", "resets": time.time() - 5, "text": "stopped"} for m in ("M01", "M02")]
P = json.loads((late / "project.json").read_text(encoding="utf-8"))
(late / "project.json").write_text(json.dumps({**P, "todos": stopped}))
A.put_off(late, {"stage": "cad", "module": "M02", "until": time.time() + 600})
A.put_off(late, {"stage": "cad", "module": "M01", "until": time.time() + 60})
A.turn()
held, shown = not APP.JOB.busy(), A.shown(late).get("later")
A.put_off(late, {"stage": "cad", "module": "M02"})
A.put_off(late, {"stage": "cad", "module": "M01", "until": time.time() - 61})
A.turn()
while APP.JOB.busy():
    time.sleep(0.02)
A.turn()
asked = [json.loads(x) for x in (TMP / "projects" / "asked.jsonl").read_text(encoding="utf-8").splitlines()]
check("a step put off until the limit is over starts then, once, with the autopilot off", held and [x["module"] for x in shown] == ["M02", "M01"] and mine("late") == [["cad", "M01", ["--retry"]]]
      and "later" not in A.shown(late), (held, shown, mine("late")))
A.put_off(late, {"stage": "cad", "module": "M01", "until": time.time() - 61})
A.turn()
check("a step that no longer waits for the limit is not started then", not APP.JOB.busy() and "later" not in A.shown(late))
(late / "limit.json").write_text(json.dumps(over))
A.change(late, {"on": True})
go(lambda: A.shown(late).get("until"))
P = json.loads((late / "project.json").read_text(encoding="utf-8"))
P["todos"] = [{"kind": "resume", "stage": "cad", "module": "M01", "limit": "usage", "harness": "claude", "resets": over, "text": "stopped"}]
(late / "project.json").write_text(json.dumps(P))
shutil.copy(ROOT / "flow" / "doctor.py", TMP / "flow" / "doctor.py")
paths = lambda file: (TMP / "flow" / "paths.py").write_text(f"CFG = {{'claude_bin': r'{file}', 'codex_bin': r'{file}'}}", encoding="utf-8")  # noqa: E731


def program(said):
    f = TMP / ("codex.cmd" if sys.platform == "win32" else "codex")
    f.write_text(f'@if "%1"=="login" (echo {said}& exit /b 1) else (echo codex 1)\n' if sys.platform == "win32" else f'#!/bin/sh\n[ "$1" = login ] && echo "{said}" && exit 1\necho codex 1\n')
    f.chmod(0o755)
    return f


was_ = APP.agent_of(late)["id"]
paths(TMP / "none.exe")
gone = APP.set_agent(late, "gpt-6.1-sol")
paths(program("Not logged in"))
out = APP.set_agent(late, "gpt-6.1-sol")
check("another agent is not taken while its program is missing or not logged in, and what to do is said", gone["need"]["need"] == "install" and len(gone["need"]["how"]) == 2
      and out["need"]["need"] == "login" and out["need"]["how"] == ["codex login"] and APP.agent_of(late)["id"] == was_ and not (late / "agent.json").exists(), (gone, out))
paths(program("Logged in using ChatGPT"))
APP.set_agent(late, "gpt-6.1-sol")
check("with both in place it is taken", APP.agent_of(late)["id"] == "gpt-6.1-sol")
A.wake(late)
A.turn()
check("an agent of the other maker goes on at once: the wait was for the old one", (A.kept(late)["run"].get("now") or {}).get("stage") == "cad" and not A.shown(late).get("until"), A.kept(late))
A.change(late, {"on": False})
while APP.JOB.busy():
    time.sleep(0.02)

sys.path.insert(0, str(ROOT / "flow"))
import aflow as AF  # noqa: E402
import api_cost as AC  # noqa: E402
import run_interview as RI  # noqa: E402
ev = lambda status, at, **k: {"type": "rate_limit_event", "rate_limit_info": {"status": status, "rateLimitType": "five_hour", "resetsAt": at, **k}}  # noqa: E731
seen = {"windows": {"five_hour": {"utilization": 0.95, "resets": 100}, "seven_day": {"utilization": 0.4, "resets": 900}}}
check("when a Claude limit is over comes from the refusal, else from the window that is full", RI.limit_resets([ev("allowed", 5), ev("rejected", 700), ev("allowed", 9)], None) == 700
      and RI.limit_resets([], seen, 0.9) == 100 and RI.limit_resets([], seen) is None)
keep = AC.Path.home
AC.Path.home = staticmethod(lambda: TMP)
(TMP / ".codex" / "sessions").mkdir(parents=True)
win = lambda used, at: {"used_percent": used, "window_minutes": 300, "resets_at": at}  # noqa: E731
(TMP / ".codex" / "sessions" / "rollout-th9.jsonl").write_text("\n".join(json.dumps({"type": "event_msg", "payload": {"type": "token_count", "rate_limits": x}}) for x in (
    {"primary": win(20, 1), "secondary": None}, {"primary": win(100, 3000), "secondary": win(60, 9000)})), encoding="utf-8")
check("and a Codex one from the record of its session", AC.limit_resets("th9") == 3000 and AC.limit_resets("other") is None)
AC.Path.home = keep
L = TMP / "logs"
L.mkdir()
(L / "round0_run.json").write_text(json.dumps({"usage_limit": True, "usage_resets": 3000, "harness": "codex"}))
one_, text = AF.usage_limit(L), AF.resets_text({"resets": 3000})
(L / "round0_more_1_run.json").write_text("{}")
os.utime(L / "round0_run.json", (1, 1))
check("the to-do says which limit and when it is over, only while the last session is the one it stopped", one_ == {"limit": "usage", "resets": 3000, "harness": "codex"}
      and "over at 1970" in text and AF.usage_limit(L) is None, (one_, text))
check("the stand-in that meets the limit says so in words the autopilot reads", A.host.auto.LIMIT.search(RI.limit_words(1234.5))[1] == "1234" and A.host.auto.LIMIT.search(RI.limit_words(None)))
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
