"""The queue of changes of the viewer: what is written down while a step runs goes when it ends, together; the step can be stopped for it."""
import importlib.util
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TMP = Path(tempfile.mkdtemp(prefix="shape_queue_"))
passed, total = 0, 0


def check(name, ok, got=""):
    global passed, total
    total += 1
    passed += bool(ok)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  got {got}"))


# A flow that only moves the states of project.json on. A step sleeps for the seconds slow.json names and writes its end last, so a stopped one leaves none.
RUNNER = '''
import json, sys, time
from datetime import datetime
from pathlib import Path
p, cmd, *rest = Path(sys.argv[1]), sys.argv[2], *sys.argv[3:]
module = rest[0] if rest and not rest[0].startswith("--") else None
text = rest[rest.index("--reply") + 1] if "--reply" in rest else sys.stdin.buffer.read().decode("utf-8") if "--reply-stdin" in rest else ""
by = rest[rest.index("--by") + 1] if "--by" in rest else None
with open(p / "asked.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps([cmd, module, [x for x in rest if x.startswith("--") and x not in ("--by", "--by-model", "--lane", "--json")], text, by]) + "\\n")
time.sleep(json.loads((p / "slow.json").read_text()).get(cmd, 0) if (p / "slow.json").is_file() else 0)
P = json.loads((p / "project.json").read_text())
say = json.loads((p / "say.json").read_text()) if (p / "say.json").is_file() else {}
(p / "say.json").unlink(missing_ok=True)
if text:
    with open(p / "decisions.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"time": datetime.now().astimezone().isoformat(), "stage": cmd, "module": module, "action": "reply", "result": say.get("result", "applied"), "answer": say.get("answer")}) + "\\n")
if say.get("limit"):
    logs = p / "modules" / "M01_a" / "opus" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "chat0_1_run.json").write_text(json.dumps({"usage_limit": True, "usage_resets": say["limit"]}))
if say.get("exit"):
    print("the last line of the log")
    print(json.dumps({"ok": False}))
    sys.exit(1)
todos, took = [t for t in P["todos"] if (t["stage"], t["module"]) != (cmd, module)], "--proceed" in rest
if cmd == "concept":
    P["stages"]["concept"] |= {"status": "done" if took else "waiting", "design": "concept/design.json"}
    todos += [] if took else [{"kind": "proceed", "stage": "concept", "module": None}]
for m in P["modules"]:
    if cmd == "cad" and module in (None, m["id"]) and (module or m["cad"]["status"] in ("idle", "failed")):
        m["cad"], m["state"] = {"status": "done" if took else "waiting", "step": "s.step"}, "prep1" if took else "chat0"
        todos += [] if took else [{"kind": "proceed", "stage": "cad", "module": m["id"]}]
    if cmd == "sim" and module in (None, m["id"]):
        m["sim"] = {"status": "done", "record": "r.json"}
if cmd == "system":
    P["stages"]["system"] = {"status": "done", "stale": False}
(p / "project.json").write_text(json.dumps({**P, "todos": todos}))
print(json.dumps({"ok": True}))
'''
(TMP / "flow").mkdir()
(TMP / "flow" / "run.py").write_text(RUNNER, encoding="utf-8")
for f in ("models.py", "api_prices.json"):
    shutil.copy(ROOT / "flow" / f, TMP / "flow" / f)
spec = importlib.util.spec_from_file_location("shape_app_queue", ROOT / "ui" / "app.py")
APP = importlib.util.module_from_spec(spec)
spec.loader.exec_module(APP)
APP.CFG.projects, APP.CFG.runner, APP.CFG.python, APP.CFG.lane, APP.CFG.by, APP.CFG.read_only = TMP / "projects", TMP / "flow" / "run.py", sys.executable, 1, None, False
A, Q, JOB, APP.fresh_status = APP.AUTO, APP.QUEUE, APP.JOB, lambda root: None
DONE = {"status": "done", "step": "s.step"}


def project(name, cad=DONE, state="done", sim=None, concept="done", slow=None, todos=()):
    root = TMP / "projects" / name
    root.mkdir(parents=True)
    row = lambda i: {"id": f"M0{i}", "needs_cad": True, "folder": f"modules/M0{i}_a", "state": state, "cad": dict(cad), "sim": dict(sim or {"status": "idle"})}  # noqa: E731
    (root / "project.json").write_text(json.dumps({"name": name, "model": "opus", "entry": "workflow", "todos": list(todos), "modules": [row(1), row(2)], "stages": {
        "concept": {"status": concept, "design": "concept/design.json"}, "cad": {"status": cad["status"]}, "sim": {"status": (sim or {}).get("status", "idle")}, "system": {"status": "idle"}}}))
    (root / "slow.json").write_text(json.dumps(slow or {}))
    return root


def go(until, most=30):
    t = time.time()
    while time.time() - t < most and not until():
        A.turn()
        time.sleep(0.02)
    return until()


def asked(root):
    f = root / "asked.jsonl"
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.is_file() else []


def add(root, stage, module, text):
    return Q.change(root, {"add": {"stage": stage, "module": module}, "text": text})


def states(root):
    return [x["state"] for x in Q.kept(root)["items"]]


def began(root, n):
    return go(lambda: len(asked(root)) >= n)


# ---- while nothing runs, the queue waits for Apply now ----
idle = project("idle")
add(idle, "cad", "M01", "Move the post.")
shown = add(idle, "cad", "M01", "Turn the plate.")
for _ in range(5):
    A.turn()
check("changes written while nothing runs wait, and the page is told they can go", asked(idle) == [] and shown["go"] is False and [x["wait"] for x in shown["items"]] == ["", ""] and not shown["first"], shown)
Q.change(idle, {"go": True})
go(lambda: states(idle) == ["done", "done"])
sent = asked(idle)
check("Apply now sends the changes of one CAD as one revision, in the person's name, with the smallest change asked for", len(sent) == 1 and sent[0][:3] == ["cad", "M01", ["--reply"]] and sent[0][4] is None
      and "1. Move the post.\n2. Turn the plate." in sent[0][3] and "asks for 2 changes" in sent[0][3] and sent[0][3].endswith(APP.changes.SMALL), sent)
check("and then nothing is left to go", Q.kept(idle)["go"] is False and Q.kept(idle).get("now") is None, Q.kept(idle))

# ---- while a step runs ----
busy = project("busy", slow={"cad": 1.5})
JOB.start(busy, "cad", "M02", ["--reply", "by hand"])
began(busy, 1)
shown = [add(busy, *x) for x in (("sim", "M01", "Lower the limit."), ("cad", "M01", "Longer arm."), ("concept", None, "Swap the two."), ("cad", "M02", "Rounder."))][-1]
check("what is written while a step runs goes by itself when it ends", shown["go"] is True and shown["first"] is True, shown)
(busy / "slow.json").write_text("{}")
go(lambda: len(asked(busy)) > 1 and not JOB.busy() and Q.kept(busy).get("now") is None)
for _ in range(5):
    A.turn()
check("the concept goes first, and the rest waits until the person has accepted it", [x[:2] for x in asked(busy)[1:]] == [["concept", None]] and states(busy) == ["waiting", "waiting", "done", "waiting"]
      and [x.get("wait") for x in Q.shown(busy)["items"]] == ["concept", "concept", None, "concept"], (asked(busy), Q.shown(busy)))
JOB.start(busy, "concept", None, ["--proceed"])
go(lambda: states(busy) == ["waiting", "done", "done", "done"])
check("then the CADs, each told that the concept changed after it was written", [x[:2] for x in asked(busy)[3:]] == [["cad", "M01"], ["cad", "M02"]] and all(x[3].startswith(APP.auto.AFTER) for x in asked(busy)[3:]), asked(busy))
for m in ("M01", "M02"):
    go(lambda: not JOB.busy())
    JOB.start(busy, "cad", m, ["--proceed"])
go(lambda: not JOB.busy())
check("a change of a model waits until the model is made", states(busy)[0] == "waiting" and Q.shown(busy)["items"][0]["wait"] == "made", Q.shown(busy))
JOB.start(busy, "sim", None, [])
go(lambda: states(busy)[0] == "done")
check("and goes right after it", [x[:3] for x in asked(busy)[-2:]] == [["sim", None, []], ["sim", "M01", ["--reply"]]], asked(busy)[-2:])

# ---- the running step is stopped for the queue ----
first = project("first", slow={"cad": 60})
P = json.loads((first / "project.json").read_text())
P["modules"][1] |= {"state": "failed0", "cad": {"status": "failed"}}
P["modules"][0]["state"] = "prep1"
(first / "project.json").write_text(json.dumps(P))
JOB.start(first, "cad", None, ["--restart"], None, 3)
began(first, 1)
add(first, "cad", "M01", "Longer arm.")
add(first, "cad", "M02", "Use a belt.")
check("a CAD that is being drawn can be stopped for a change of it", [x["wait"] for x in Q.shown(first)["items"]] == ["", ""] and Q.shown(first)["first"] is True, Q.shown(first))
(first / "slow.json").write_text("{}")
t = time.time()
said = Q.change(first, {"first": True})
check("Stop and apply first stops the step and keeps what it was", time.time() - t < 12 and said["stopped"]["args"] == ["--retry"] and said["stopped"]["parallel"] == 3 and not JOB.state()["running"], said)
(first / "project.json").write_text(json.dumps({**P, "modules": [*P["modules"], {"id": "M03", "needs_cad": True, "folder": "modules/M03_a", "state": "new", "cad": {"status": "idle"}, "sim": {"status": "idle"}}]}))
go(lambda: not Q.kept(first).get("stopped") and not JOB.busy())
check("the changes go first, the one of the stopped CAD with the session that goes on; then the stopped step is taken up again",
      [x[:3] for x in asked(first)[1:]] == [["cad", "M01", ["--reply"]], ["cad", "M02", ["--retry", "--reply"]], ["cad", None, ["--retry"]]] and states(first) == ["done", "done"], asked(first))

mine = project("mine", slow={"cad": 60})
JOB.start(mine, "cad", "M01", ["--reply", "The first words."])
began(mine, 1)
add(mine, "cad", "M01", "And these.")
(mine / "slow.json").write_text("{}")
Q.change(mine, {"first": True})
go(lambda: states(mine) == ["done", "done"])
check("words the stopped step carried are not lost: they go back into the queue and are sent with the new ones",
      len(asked(mine)) == 2 and "1. The first words.\n2. And these." in asked(mine)[1][3] and not Q.kept(mine).get("stopped"), asked(mine))

again = project("again", slow={"cad": 60})
add(again, "cad", "M01", "One.")
Q.change(again, {"go": True})
began(again, 1)
other = add(again, "cad", "M02", "Three.")["first"]
Q.change(again, {"id": 2, "remove": True})
check("a revision of the queue is not stopped for a change that would only come after it", other is False and add(again, "cad", "M01", "Two.")["first"] is True, other)
(again / "slow.json").write_text("{}")
Q.change(again, {"first": True})
go(lambda: states(again) == ["done", "done"])
check("a revision of the queue itself can be stopped the same way: one revision with both follows", len(asked(again)) == 2 and "1. One.\n2. Two." in asked(again)[1][3], asked(again))

# ---- with the autopilot ----
auto = project("auto", cad={"status": "idle"}, state="new", slow={"cad": 60})
A.change(auto, {"on": True, "cycles": 1, "parallel": 2})
began(auto, 1)
add(auto, "concept", None, "Swap the two.")
(auto / "slow.json").write_text("{}")
said = Q.change(auto, {"first": True})
go(lambda: len(asked(auto)) >= 4 and not JOB.busy())
check("with Autopilot on, the change goes in the person's name, Autopilot accepts it, and the stopped step goes on as Autopilot's", A.shown(auto)["on"] is True
      and [[x[0], x[1], x[2], x[4]] for x in asked(auto)[:4]] == [["cad", None, [], "autopilot"], ["concept", None, ["--reply"], None], ["concept", None, ["--proceed"], "autopilot"], ["cad", None, ["--retry"], "autopilot"]],
      (asked(auto), A.kept(auto)))
A.change(auto, {"on": False})
go(lambda: not JOB.busy())

# ---- stop, limit, failure, nothing to do ----
stop = project("stop", slow={"cad": 60})
add(stop, "cad", "M01", "One.")
Q.change(stop, {"go": True})
began(stop, 1)
Q.hold(stop)
JOB.stop()
for _ in range(20):
    A.turn()
    time.sleep(0.02)
check("Stop stops the queue too: the change waits, and nothing goes by itself", len(asked(stop)) == 1 and states(stop) == ["waiting"] and Q.kept(stop)["go"] is False, (asked(stop), Q.kept(stop)))

both = project("both", slow={"cad": 60})
JOB.start(both, "cad", None, [])
began(both, 1)
add(both, "cad", "M01", "One.")
Q.change(both, {"first": True})
began(both, 2)
Q.hold(both)
JOB.stop()
for _ in range(20):
    A.turn()
    time.sleep(0.02)
check("nor does the step that was stopped for the queue go on by itself then", len(asked(both)) == 2 and Q.kept(both)["stopped"]["stage"] == "cad" and not JOB.busy(), (asked(both), Q.kept(both)))

limit = project("limit")
(limit / "say.json").write_text(json.dumps({"limit": time.time() + 3600, "exit": 1}))
add(limit, "cad", "M01", "One.")
Q.change(limit, {"go": True})
go(lambda: Q.kept(limit).get("until"))
for _ in range(5):
    A.turn()
check("a change the usage limit stopped waits until the limit is over", len(asked(limit)) == 1 and states(limit) == ["waiting"] and 3500 < Q.kept(limit)["until"] - time.time() < 3700, Q.kept(limit))

bad = project("bad")
(bad / "say.json").write_text(json.dumps({"exit": 1}))
add(bad, "cad", "M01", "One.")
Q.change(bad, {"go": True})
go(lambda: states(bad) == ["failed"])
check("a change that failed says why and does not go again by itself", Q.kept(bad)["items"][0]["why"] == "the last line of the log" and Q.kept(bad)["go"] is False, Q.kept(bad))
(bad / "say.json").write_text(json.dumps({"result": "no_change", "answer": "It is so already."}))
Q.change(bad, {"id": 1, "text": "One, please."})
Q.change(bad, {"go": True})
go(lambda: states(bad) == ["done"])
check("changed words go again, and a revision that changed nothing says what the agent answered", asked(bad)[1][3].startswith("One, please.") and Q.kept(bad)["items"][0]["answer"] == "It is so already.", Q.kept(bad))
Q.change(bad, {"clear": True})
check("what is done can be cleared", Q.kept(bad)["items"] == [])

asks = project("asks", concept="waiting", todos=[{"kind": "reply", "stage": "concept", "module": None}])
check("a concept that asks something waits for the answer first", add(asks, "concept", None, "Smaller.")["items"][0]["wait"] == "asks")
words = add(asks, "cad", "M07", "x")["items"][1]
check("a module that is no longer there is named", words["wait"] == "gone", words)
for wrong in ({"add": {"stage": "system"}, "text": "x"}, {"add": {"stage": "cad"}, "text": "x"}, {"add": {"stage": "cad", "module": "M01"}, "text": " "}):
    try:
        Q.change(asks, wrong)
        check("a change without a step or words is refused", False, wrong)
    except ValueError:
        pass

cut = project("cut")
add(cut, "cad", "M01", "One.")
doc = Q.kept(cut)
doc["items"][0]["state"] = "running"
(cut / APP.changes.FILE).write_text(json.dumps({**doc, "go": True, "now": {"stage": "cad", "module": "M01", "since": APP.auto.now()}}))
JOB.ended.clear()
go(lambda: states(cut) == ["done"])
check("a change that was cut off when the viewer closed is sent again when it starts", len(asked(cut)) == 1, asked(cut))

print(json.dumps({"passed": passed, "total": total}))
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(passed != total)
