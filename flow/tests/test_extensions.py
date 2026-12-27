"""Extensions: read from the list of this machine, switched on per project, run as processes of their own; without the list SHAPE is as it was."""
import argparse
import contextlib
import http.client
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TMP = Path(tempfile.mkdtemp(prefix="shape_ext_")).resolve()
LIST = TMP / "extensions.local.json"
os.environ.update(SHAPE_HOME=str(TMP / "home"), SHAPE_EXTENSIONS=str(LIST), SHAPE_REVIEW="off", SHAPE_MODELS_OFFLINE="1")
sys.path.insert(0, str(ROOT / "flow"))
import codex_harness as CX  # noqa: E402
import extensions as EXT  # noqa: E402
import run as FLOW  # noqa: E402
import system as SY  # noqa: E402

RI, AF = FLOW.RI, FLOW.AF
TOOLS = SY.tools_version(robots=FLOW.ROBOTS)
SY.tools_version = lambda robots=None: TOOLS  # read once: it reads every robot file
passed, total = 0, 0


def check(name, ok, got=""):
    global passed, total
    total += 1
    passed += bool(ok)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  got {got}"))


ENTRY = '''
import json, os, subprocess, sys, time
from pathlib import Path
cmd, args = sys.argv[1], sys.argv[2:]
project = Path(args[args.index("--project") + 1])
how = (project / "how.txt").read_text() if (project / "how.txt").exists() else ""
home = project / "system" / "fake"
if cmd == "prompt":
    if how == "no prompt":
        sys.exit("no words today")
    print(json.dumps({"text": "" if how == "no words" else "FAKE WORDS for " + args[args.index("--stage") + 1]}))
elif cmd == "plan":
    f = home / "plan.json"
    if "--answer" in args:
        said = Path(args[args.index("--answer") + 1]).read_text(encoding="utf-8")
        if "{" not in said:
            print(json.dumps({"ok": False, "why": "the answer holds no plan"}))
            sys.exit(1)
        f.write_text(said[said.index("{"):], encoding="utf-8")
    elif not f.is_file():
        f.write_text('{"scenes": ["found"]}')
    plan = json.loads(f.read_text(encoding="utf-8"))
    print(json.dumps({"ok": True, "scenes": plan["scenes"], "open": [f"{s}: it has no hollow" for s in plan["scenes"] if s.startswith("bad")], "plan": "system/fake/plan.json",
                      "env": os.environ.get("CADTWIN_FAKE"), "path": os.environ.get("PYTHONPATH")}))
elif how == "hang":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    (project / "child.txt").write_text(str(child.pid))
    time.sleep(600)
elif how == "break":
    print("a line of its own")
    sys.exit("the grains flew away")
elif how == "silent":
    print("no result")
else:
    (home / "seen.json").write_text((home / "state.json").read_text())
    print("PROGRESS not json")
    for i in (1, 2):
        print("PROGRESS " + json.dumps({"scene": "s1", "done": i / 2, "text": f"{i} of 2"}))
    if how != "no report":
        scenes = json.loads((home / "plan.json").read_text(encoding="utf-8"))["scenes"]
        bad = [s for s in scenes if s.startswith("bad")]
        for s in scenes:
            (home / "results" / s).mkdir(parents=True, exist_ok=True)
            (home / "results" / s / "film.mp4").write_bytes(b"film")
        (home / "results" / "report.json").write_text(json.dumps({"measures": [{"scene": "s1", "name": "mass", "value": 1.5, "unit": "g", "note": ""}], "warnings": [],
            "scenes": [{"id": s, "status": "failed" if s in bad else "done", "note": "it has no hollow" if s in bad else ""} for s in scenes]}))
        if bad:
            print(json.dumps({"ok": False, "why": bad[0] + ": it has no hollow"}))
            sys.exit(1)
    print(json.dumps({"ok": True, "report": "system/fake/results/report.json"}))
'''
GOOD = {"schema": "shape_extension.v1", "id": "fake", "name": "Fake", "title": "One line on it", "version": "0.1.0", "entry": "ext.py", "python": ".venv",
        "stages": ["sim", "system"], "env": {"CADTWIN_FAKE": "1"}}


def folder(name, **more):
    d = TMP / name
    d.mkdir()
    (d / "ext.py").write_text(ENTRY, encoding="utf-8")
    (d / "extension.json").write_text(json.dumps({k: v for k, v in {**GOOD, **more}.items() if v is not None}), encoding="utf-8")
    return d


def install(*dirs):
    LIST.write_text(json.dumps({"extensions": [{"path": str(d)} for d in dirs]}), encoding="utf-8")


def flow(*words):
    keep, sys.argv, out = sys.argv, ["run.py", str(P), *words], io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            return FLOW.main(), out.getvalue()
    finally:
        sys.argv = keep


def sim_row():
    return FLOW.status(P)["modules"][0]["sim"]


def mcp():
    cmd = RI.session_cmd(md, "opus", "", "sid", False, "prep1")
    claude = RI.read_json(Path(cmd[cmd.index("--mcp-config") + 1]))["mcpServers"]["cadtwin-rigid"]["env"]
    codex = next(x for x in CX.config_overrides(Path("py"), Path("code"), Path("st"), "1") if x.startswith("mcp_servers."))
    return claude, codex


# A project with one finished model and a finished system.
P = TMP / "projects" / "one"
(TMP / "workflow.md").write_text("Weigh a vial.\n", encoding="utf-8")
P.parent.mkdir()
sys.argv = ["run.py", "new", str(P), "--model", "opus", "--description", str(TMP / "workflow.md"), "--name", "holder"]
with contextlib.redirect_stdout(io.StringIO()):
    FLOW.main()
mdir = FLOW.modules(P)[0]
md = mdir / "opus"
for f, doc in (("logs/session.json", {"flow": AF.FLOW, "session_id": "s0", "last_tag": "chat2_1", "step": "holder.step"}), ("result/contract.json", {"a": 1}), ("result/DONE", {"build": {}}),
               ("result/package/manifest.json", {"files": []}), ("work/contract.json", {"a": 1})):
    (md / f).parent.mkdir(parents=True, exist_ok=True)
    (md / f).write_text(json.dumps(doc), encoding="utf-8")
(P / "system").mkdir(exist_ok=True)


def made(version):
    doc = FLOW.status(P)
    RI.write_json(P / "system" / "scene.json", {"version": version, "from": FLOW.system_from(doc["stages"]["concept"], doc["modules"], P), "checks": []})
    RI.write_json(P / "system" / "workflow.json", {"steps": []})


made("v1")

# Nothing installed.
EXT.bind(P)
before = FLOW.status(P)
check("the small project stands: its model and its system are finished", sim_row()["status"] == "done" and before["stages"]["system"]["status"] == "done"
      and not before["stages"]["system"]["stale"], (sim_row()["status"], before["stages"]["system"]))
check("without a list there is no extension, no environment and no words for an agent", EXT.listed() == ([], []) and EXT.ENV == {} and EXT.prompt("sim") == "" and EXT.active(P) == [])
check("without a list the state of a project says nothing of extensions", "extensions" not in before and "extensions" not in json.dumps(before))
plain = mcp()
check("without a list the tools of an agent get the environment they had", set(plain[0]) == {"CADTWIN_STATE_DIR", "PYTHONPATH", "CADTWIN_COACD_WORKERS", "CADTWIN_REVIEW"})
rc, said = flow("extension", "fake", "run")
check("without a list `extension` runs nothing and says so", rc == 1 and "Installed: none" in said and not (P / "system" / "fake").exists(), said)

# What is installed.
fake = folder("fake")
bad = [folder("b_schema", schema="v0"), folder("b_id", id="Bad Id"), folder("b_isaac", id="isaac"), folder("b_entry", entry="none.py"), folder("b_out", entry="../fake/ext.py"),
       folder("b_env", env={"path": "1"}), folder("b_env2", env={"CADTWIN_X": 1}), folder("b_stage", stages=["paint"]), folder("b_tool", tools=["gone.py"]), folder("b_tool2", tools=["../one.py"]), folder("b_title", title=None), folder("b_models", models="claude-opus-5-6"), folder("b_twice")]
install(fake, *bad, TMP / "nowhere")
rows, errors = EXT.listed()
check("an extension with a good extension.json is taken, and each other one says what is wrong with it", [x["id"] for x in rows] == ["fake"] and len(errors) == len(bad) + 1
      and all(e.startswith(d.name + ": ") for e, d in zip(errors, bad)), errors)
LIST.write_text("{", encoding="utf-8")
check("a list that cannot be read is an error, not a crash", EXT.listed()[0] == [] and len(EXT.listed()[1]) == 1)
install(fake)
check("installed and off: the project is as it was", {**FLOW.status(P), "updated": 0} == {**before, "updated": 0} and EXT.on(P) == [] and mcp() == plain)

# Switched on.
try:
    EXT.switch(P, "other", True)
    refused = False
except ValueError:
    refused = True
EXT.switch(P, "fake", True)
check("only an installed extension can be switched on; the project keeps which are on", refused and json.loads((P / "extensions.json").read_text()) == {"on": ["fake"]})
EXT.bind(P)
claude, codex = mcp()
check("an extension that is on adds its environment to the programs of the stages and to the tools of both kinds of agent",
      RI.clean_env()["CADTWIN_FAKE"] == "1" and claude == {**plain[0], "CADTWIN_FAKE": "1"} and 'CADTWIN_FAKE = "1"' in codex)

seen, keep = [], RI.run_session
RI.run_session = lambda md_, name, model, n, prompt, *a, tag=None, **k: seen.append((tag, prompt)) or {"session_id": "s1"}
quiet = lambda *a, **k: None  # noqa: E731
for tag in ("chat0_1", "prep1", "chatc1_1"):
    AF.run(md, mdir, "opus", 1, "Do it.", tag, quiet)
check("its words stand at the end of the instructions of the simulation agent, not of the CAD agent",
      [p for _, p in seen] == ["Do it.", "Do it.\n\nFAKE WORDS for sim", "Do it.\n\nFAKE WORDS for sim"], seen)
check("the session keeps which extensions it was told about", AF.session(md)["extensions"] == ["fake"])

# One of the CAD stage: words and tools for the sessions that draw, nothing else.
pen = folder("pen", id="pen", stages=["cad"], env=None, tools=["pen.py"])
(pen / "pen.py").write_text("ink = 1", encoding="utf-8")
install(fake, pen)
no_pen, said, keep_edit = FLOW.status(P), len(seen), RI.cad_edit
EXT.switch(P, "pen", True)
EXT.bind(P)
RI.cad_edit = lambda md_, tag=None: str(tag).startswith(("round0", "chat0", "chat2"))
for tag in ("round0_more_1", "chat0_2", "chat2_9", "prep1"):
    AF.run(md, mdir, "opus", 1, "Do it.", tag, quiet)
RI.cad_edit = keep_edit
check("an extension of the CAD stage speaks to the sessions that draw the CAD, and gives them its tools", [p for _, p in seen[said:]]
      == ["Do it.\n\nFAKE WORDS for cad"] * 2 + ["Do it.\n\nFAKE WORDS for sim\n\nFAKE WORDS for cad", "Do it.\n\nFAKE WORDS for sim"] and (md / "tools" / "pen.py").is_file(), seen[said:])
row = FLOW.status(P)
check("the CAD says that it took part; no model is out of date for it and the system runs nothing of it", AF.session(md)["cad_extensions"] == ["pen"]
      and row["modules"][0]["cad"]["extensions"] == ["pen"] and row["modules"][0]["sim"] == no_pen["modules"][0]["sim"]
      and [x["id"] for x in row["extensions"]] == ["fake"], row.get("extensions"))
EXT.switch(P, "pen", False)
install(fake)
EXT.bind(P)
RI.write_json(md / "logs" / "session.json", {k: v for k, v in AF.session(md).items() if k != "cad_extensions"})
del seen[said:]
(P / "how.txt").write_text("no prompt")
try:
    AF.run(md, mdir, "opus", 1, "Do it.", "prep1", quiet)
    stopped = ""
except SystemExit as e:
    stopped = str(e)
check("a session does not start when the extension cannot say its words", "no words today" in stopped and len(seen) == 3, stopped)
(P / "how.txt").unlink()
real_text = RI.guidelines_text
told_on, EXT.ENV = real_text(RI.CODE), {}
told_off, EXT.ENV = real_text(RI.CODE), {"CADTWIN_FAKE": "1"}
schema = lambda t: json.loads(t.split("```json\n", 1)[1].split("\n```", 1)[0])  # noqa: E731
check("with an extension on, the guidelines are what the simulation tool itself says under its environment, in the same form", schema(told_on) == schema(told_off)
      and told_on.split("```json")[0] == told_off.split("```json")[0] and told_on.split("\n```\n", 1)[1] == told_off.split("\n```\n", 1)[1])
RI.guidelines_text = lambda code: f"guidelines under {sorted(EXT.ENV)}"
(md / "guidelines.md").write_text("guidelines under []", encoding="utf-8")
AF.run(md, mdir, "opus", 1, "Do it.", "chatc1_2", quiet)
kept_text = (md / "guidelines.md").read_text(encoding="utf-8")
RI.write_json(md / "logs" / "session.json", {k: v for k, v in AF.session(md).items() if k != "extensions"})
for tag in ("chatc1_3", "chatc1_4"):
    AF.run(md, mdir, "opus", 1, "Do it.", tag, quiet)
again = "`guidelines.md` has changed since you read it: read it again first.\n\n"
check("the guidelines follow the switch: written again for the first session that hears of it, which is told to read them, and left alone after that",
      kept_text == "guidelines under []" and (md / "guidelines.md").read_text(encoding="utf-8") == "guidelines under ['CADTWIN_FAKE']"
      and [p.startswith(again) for _, p in seen[3:]] == [False, True, False], (kept_text, seen[3:]))
RI.guidelines_text = real_text

# A finished model and the switch.
was, now = before["modules"][0]["sim"], sim_row()
check("a model made before the switch is out of date for it; the model itself, its acceptance and the system stand", now == {**was, "extension_stale": True}
      and not FLOW.status(P)["stages"]["system"]["stale"] and FLOW.status(P)["todos"] == before["todos"], now)
asked, keep_run = [], FLOW.module_run


def module_run(p, mdir_, model, extra, lane=1):
    asked.append(extra)
    RI.write_json(md / "result" / "DONE", {"build": {}, **({"extensions": on} if (on := EXT.ids(P, "sim")) else {})})
    return 0


FLOW.module_run = module_run
flow("sim")
words = asked[0][asked[0].index("--correct") + 1] if asked and "--correct" in asked[0] else ""
check("`sim` opens a correction round for it, with what changed", len(asked) == 1 and "Fake was switched on" in words and "switched off" not in words, asked)
check("then the model is as the switch says, and `sim` leaves it alone", "extension_stale" not in sim_row() and flow("sim")[0] == 0 and not any("--correct" in x for x in asked[1:]), asked)
EXT.switch(P, "fake", False)
asked.clear()
check("switched off, the model is out of date again", sim_row().get("extension_stale"))
flow("sim", mdir.name, "--reply", "Turn the lid the other way.")
words = asked[0][asked[0].index("--correct") + 1] if asked else ""
check("the person's own correction carries what the switch asks for", words.startswith("Turn the lid the other way.") and "Fake was switched off" in words, asked)
FLOW.module_run, RI.run_session = keep_run, keep
RI.write_json(md / "result" / "DONE", {"build": {}, "extensions": ["fake"]})
LIST.unlink()
check("with no extension installed any more nothing is out of date for it", "extension_stale" not in sim_row())
install(fake)
EXT.switch(P, "fake", True)

# Plan and run. The agent is a stand-in: `replies` holds its next answers, `prompts` what it was asked.
prompts, replies = [], []


def agent(project, model, prompt, rec):
    prompts.append(prompt)
    return replies.pop(0) if replies else (None, None, "the agent is off")


FLOW.DG.ask = agent
kept = lambda: json.loads((P / "system" / "fake" / "state.json").read_text())  # noqa: E731
replies.append(('Here it is: {"scenes": ["s1"]}', 0.2, None))
os.environ["PYTHONPATH"] = "somewhere"
rc, said = flow("extension", "fake", "plan")
os.environ.pop("PYTHONPATH")
check("`plan` prints what the extension answers; it runs with its own environment and without the Python path of SHAPE", rc == 0 and '"scenes": ["s1"]' in said and '"env": "1"' in said
      and '"path": null' in said, said)
check("an agent plans it first, with the extension's words for the system stage; the session is kept", prompts == ["FAKE WORDS for system"]
      and RI.read_json(P / "system" / "fake" / "session_1.json")["cost_usd"] == 0.2 and kept()["plan"] == {"file": "system/fake/plan.json", "open": [], "system": "v1"}, (prompts, kept()))
state = lambda: {k: v for k, v in FLOW.status(P)["extensions"][0].items() if k not in ("id", "name")}  # noqa: E731
check("an extension that is on and has not run", state() == {"status": "idle", "stale": False, "note": None, "report": None, "video": None, "plan": "system/fake/plan.json"}, state())
told, keep_note = [], FLOW.LIVE.note
FLOW.LIVE.note = lambda **k: told.append(k)
rc, said = flow("extension", "fake", "run")
FLOW.LIVE.note = keep_note
now = state()
check("`run` leaves its report and its video in the project", rc == 0 and now["status"] == "done" and not now["stale"] and now["report"] == "system/fake/results/report.json"
      and now["video"] == "system/fake/results/s1/film.mp4", (rc, said, now))
check("while it ran the state said so, with what it runs on", json.loads((P / "system" / "fake" / "seen.json").read_text()) == {
    "of": {"system": "v1", "isaac": None}, "extension": "0.1.0", "plan": {"file": "system/fake/plan.json", "open": [], "system": "v1"}, "status": "running", "pid": os.getpid(), "note": ""})
check("the agent is not asked again for the same version of the system", len(prompts) == 1)
check("its progress is shown", {"what": "Fake: s1, 1 of 2, 50 %"} in told, told)
check("a command that ran is not left as running", "running" not in RI.read_json(P / "project.json") or not RI.read_json(P / "project.json")["running"])
made("v2")
check("another version of the system puts the result out of date", state()["stale"] and state()["stale_why"] == ["system"], state())
made("v1")
(P / "system" / "isaac").mkdir(exist_ok=True)
(P / "system" / "isaac" / "report.json").write_text("{}")
check("another result of Isaac Sim puts it out of date", state()["stale_why"] == ["isaac"], state())
(P / "system" / "isaac" / "report.json").unlink()
(fake / "extension.json").write_text(json.dumps({**GOOD, "version": "0.2.0"}))
check("so does another version of the extension", state()["stale_why"] == ["extension"], state())
(fake / "extension.json").write_text(json.dumps(GOOD))
RI.write_json(P / "system" / "fake" / "state.json", {"status": "running", "pid": os.getpid(), "of": {"system": "v1"}})
check("a run goes by its own process, whatever the index says", not RI.read_json(P / "project.json").get("running") and state()["status"] == "running", state())
RI.write_json(P / "system" / "fake" / "state.json", {"status": "running", "pid": 0, "of": {"system": "v1"}})
check("a run whose process is gone is a failed run", state()["status"] == "failed" and state()["note"], state())
for how, why in (("break", "the grains flew away"), ("silent", "no result"), ("no report", "the run produced no report")):
    (P / "how.txt").write_text(how)
    shutil.rmtree(P / "system" / "fake" / "results", ignore_errors=True)
    rc, said = flow("extension", "fake", "run", "--json")
    check(f"a run that fails says why ({how})", rc == 1 and state()["status"] == "failed" and why in state()["note"] and why in json.loads(said.strip().splitlines()[-1])["message"], (state(), said))
(P / "how.txt").write_text("hang")
limit, EXT.LIMIT_S["run"], t0 = EXT.LIMIT_S["run"], 12, time.time()
flow("extension", "fake", "run")
child = int((P / "child.txt").read_text())
EXT.LIMIT_S["run"] = limit
time.sleep(0.5)
check("a run over its time limit is stopped with the programs it started", time.time() - t0 < 300 and "stopped after" in state()["note"] and not FLOW.pid_alive(child), state())
(P / "how.txt").unlink()

prompts.clear()
replies += [('{"scenes": ["s1", "bad1"]}', 0.1, None), ('{"scenes": ["s1", "bad2"]}', 0.1, None)]
rc, said = flow("extension", "fake", "run", "--reply", "Look at the blade too.")
check("the person's words go to the agent, with where the plan stands", prompts[0].startswith("FAKE WORDS for system") and "The person asks: Look at the blade too." in prompts[0]
      and "system/fake/plan.json" in prompts[0], prompts)
check("what is wrong with its answer goes back to it once, with the answer", len(prompts) == 2 and "- bad1: it has no hollow" in prompts[1] and '{"scenes": ["s1", "bad1"]}' in prompts[1], prompts)
now = state()
check("what is still open is shown, and the scenes that can run are run: their films and measures stand", rc == 0 and now["status"] == "done" and now["open"] == ["bad2: it has no hollow"]
      and now["video"] == "system/fake/results/s1/film.mp4" and "videos" not in now and now["report"] and "failed: bad2" in said, (rc, said, now))
was, asks = kept(), lambda: [d["note"] for d in FLOW.decision_rows(P) if d["action"] == "extension_reply"]
rc, said = flow("extension", "fake", "run", "--reply", "And the lid.")
check("a change that no agent planned changes nothing and says so; the record keeps the one that was made", rc == 1 and "nothing changed because no agent planned" in said and kept() == was
      and asks() == ["Look at the blade too."], (said, asks()))
made("v2")
prompts.clear()
replies += [("I cannot say.", 0.1, None), ("Still not.", 0.1, None)]
rc, said = flow("extension", "fake", "run")
check("an answer without a plan is asked for once more; then the extension's own plan runs, and the note says so", len(prompts) == 2 and "- the answer holds no plan" in prompts[1]
      and state()["status"] == "done" and "the answer holds no plan" in state()["note"] and "system" not in kept()["plan"], (prompts, state(), kept()))
(P / "system" / "fake" / "plan.json").unlink()
rc, said = flow("extension", "fake", "run")
check("with the agent off, what the extension finds by itself runs", rc == 0 and "the agent is off" in state()["note"] and state()["video"] == "system/fake/results/found/film.mp4", state())
replies += [('{"scenes": []}', 0.1, None)]
rc, said = flow("extension", "fake", "run")
check("a plan without a scene is a finished one with nothing to compute", rc == 0 and state()["status"] == "done" and state()["report"] is None and state()["video"] is None
      and "nothing to simulate" in state()["note"], state())
prompts.clear()
made("v3")
(P / "how.txt").write_text("no words")
rc, said = flow("extension", "fake", "plan")
check("no words for the stage, no agent", rc == 0 and not prompts and kept()["plan"]["system"] == "v3", (said, kept()))
(P / "how.txt").unlink()
made("v1")
replies.append(('{"scenes": ["s1"]}', 0.1, None))
flow("extension", "fake", "run")
made_from = RI.read_json(P / "system" / "scene.json")
RI.write_json(P / "system" / "scene.json", {**made_from, "from": {**made_from["from"], "sim": "x"}})
rc, said = flow("extension", "fake", "run")
check("it does not run on a system that is out of date", rc == 1 and "out of date" in said, said)
RI.write_json(P / "system" / "scene.json", made_from)
with contextlib.redirect_stderr(io.StringIO()):
    try:
        odd = flow("cad", "M01", "run")
    except SystemExit as e:
        odd = e.code
check("the other commands take no more words than before", odd == 2, odd)

# The viewer.
spec = importlib.util.spec_from_file_location("shape_app_ext", ROOT / "ui" / "app.py")
APP = importlib.util.module_from_spec(spec)
spec.loader.exec_module(APP)
APP.CFG.projects, APP.CFG.runner, APP.CFG.python, APP.CFG.lane, APP.CFG.by, APP.CFG.read_only = P.parent, ROOT / "flow" / "run.py", sys.executable, 1, None, False
server = APP.ThreadingHTTPServer(("127.0.0.1", 0), APP.Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()


def ask(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=60)
    c.request(method, path, None if body is None else json.dumps(body), {"Content-Type": "application/json"})
    r = c.getresponse()
    return r.status, json.loads(r.read() or b"{}")


EXT.switch(P, "fake", False)
got = ask("GET", "/api/p/one")[1]
check("the page is told what is installed and what is on", got["extensions"] == {"rows": [{"id": "fake", "name": "Fake", "title": "One line on it", "version": "0.1.0", "stages": ["sim", "system"], "on": False, "ready": True}], "errors": []}, got.get("extensions"))
st, got = ask("PUT", "/api/p/one/extensions", {"id": "fake", "on": True})
check("the page switches it on, and the state of the project follows", st == 200 and got["extensions"]["rows"][0]["on"] and RI.read_json(P / "project.json")["extensions"][0]["id"] == "fake", got)
check("an extension that is not installed is refused", ask("PUT", "/api/p/one/extensions", {"id": "other", "on": True})[0] == 400 and EXT.on(P) == ["fake"])
check("a run needs an extension and one of its two commands", [ask("POST", "/api/p/one/run", {"stage": "extension", "module": m, "args": a})[0]
                                                               for m, a in ((None, ["run"]), ("fake", []), ("fake", ["run", "--yes"]), ("fake", ["run", "--note", "x"]))] == [400] * 4)
st, job = ask("POST", "/api/p/one/run", {"stage": "extension", "module": "fake", "args": ["run"]})
while APP.JOB.state()["running"]:
    time.sleep(0.2)
got = ask("GET", "/api/p/one?fresh")[1]
check("the page runs it", st == 200 and got["job"]["exit"] == 0 and got["project"]["extensions"][0]["status"] == "done", (st, got["job"], got["project"].get("extensions")))
APP.JOB.state, keep_state = lambda: {"running": True, "project": "one"}, APP.JOB.state
check("nothing is switched while a command runs", ask("PUT", "/api/p/one/extensions", {"id": "fake", "on": False})[0] == 409 and EXT.on(P) == ["fake"])
APP.JOB.state = keep_state
index = {**RI.read_json(P / "project.json"), "extensions": [{"id": "fake", "status": "running"}]}
check("a shared file does not say that an extension runs", json.loads(APP.BUNDLE.at_rest(json.dumps(index).encode()))["extensions"][0]["status"] == "idle")
install(fake, folder("drawer", id="drawer", stages=["cad"], models=["claude-opus-5-6"]))
rows = {m["id"]: m.get("with") for m in ask("GET", "/api/models")[1]["models"]}
check("the page is told which extensions come on with a model", rows["claude-opus-5-6"] == [{"name": "Fake", "stages": ["cad"], "ready": True}] and not any(v for k, v in rows.items() if k != "claude-opus-5-6"), rows)
APP.CFG.incoming = TMP / "incoming"
APP.CFG.incoming.mkdir()
made = {(m, e): (ask("POST", "/api/projects", {"name": f"{e} {i}", "model": m, "entry": e, **more}), EXT.on(P.parent / f"{e}_{i}"))
        for i, (m, e, more) in enumerate((("claude-opus-5-6", "workflow", {}), ("claude-opus-5-5", "workflow", {}), ("claude-opus-5-6", "description", {"text": "A block.", "module_name": "block"})))}
check("a new project on that model has it on, one on another model has not", [x[1] for x in made.values()] == [["drawer"], [], ["drawer"]], made)
check("a project that starts from a finished CAD has none of the CAD stage", EXT.with_model("claude-opus-5-6", "cad") == [])
drawer = {"models": ["claude-opus-5-6"]}
check("an extension works with a model it names and its later versions, and one that names none with any", [EXT.fits(drawer, m) for m in (
    "claude-opus-5-6", "claude-opus-5-10", "claude-opus-6", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-6", "gpt-6.3-astra")] == [True] * 3 + [False] * 4 and EXT.fits({"models": []}, "gpt-6.3-astra"))
turn = lambda p, on: ask("PUT", f"/api/p/{p}/extensions", {"id": "drawer", "on": on})  # noqa: E731
st, got = turn("workflow_1", True)
check("under another agent it is not switched on, and the page is told what it needs", (st, EXT.on(P.parent / "workflow_1")) == (409, []) and got["error"] == "Fake works only when all of these are met."
      and got["needs"] == [{"key": "agent", "text": "Agent: Claude Opus 5.6 or later", "ok": False, "now": "Claude Opus 5.5"}], got)
APP.agent_need = lambda model: None
new = P.parent / "workflow_0"
check("a change to an agent it does not work with switches it off and says so; back on the first agent it can be switched on", APP.set_agent(new, "gpt-6.1-sol").get("off") == ["Fake"] and EXT.on(new) == []
      and "off" not in APP.set_agent(new, "claude-opus-5-6") and turn("workflow_0", True)[0] == 200 and EXT.on(new) == ["drawer"])
LIST.unlink()
got = ask("GET", "/api/p/one?fresh")[1]
check("without a list the page is told nothing of extensions, and the switch is refused", "extensions" not in got and "extensions" not in got["project"]
      and ask("PUT", "/api/p/one/extensions", {"id": "fake", "on": True})[0] == 403)

OURS, X = ROOT / "flow" / "builds3d", APP.beside("extensions")
EXT.OWN[:] = X.OWN[:] = [OURS]
b3 = lambda how, **body: ask(how, "/api/p/workflow_0/extensions", {"id": "builds3d", **body})  # noqa: E731
row = lambda: ask("GET", "/api/p/workflow_0?fresh")[1]["extensions"]["rows"][0]  # noqa: E731
HAS = {"need": None, "how": [], "version": "2.1.300 (Claude Code)", "plan": "pro"}
met = lambda **k: (setattr(APP, "agent_program", lambda harness: {**HAS, **k}), b3("PUT", on=True)[1]["needs"])[1]  # noqa: E731
oks = lambda **k: [x["ok"] for x in met(**k) if x["key"] in ("claude", "plan")]  # noqa: E731
check("Claude 3D Builds comes with SHAPE; before its setup it is not switched on, and no new project has it on", b3("PUT", on=True)[0] == 409 and not row()["ready"] and not row()["on"]
      and EXT.with_model("claude-opus-5-6", "workflow") == [])
check("the page is told each thing it needs and whether it is so here", [x["key"] for x in met()] == ["agent", "claude", "plan", "node"] and [oks(), oks(plan="team"), oks(plan="api_key"), oks(plan=None), oks(version="2.1.99"),
      oks(version="3.0.1"), oks(need="login", plan=None), oks(need="install", version=None, plan=None)] == [[True, True], [True, False], [True, False], [True, None], [False, True], [True, True], [False, None], [False, None]], met())
met(plan="team")
check("its setup does not start while something is missing", b3("POST")[0] == 400)
met()
sys.path.insert(0, str(ROOT / "flow"))
import doctor as DOC  # noqa: E402
keep_doc, DOC.version = (DOC.version, DOC.subprocess.run), lambda cmd: "2.1.300"
said = lambda t: (setattr(DOC.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": t, "stderr": ""})), DOC.agent("claude", {"claude_bin": "claude"}))[1]  # noqa: E731
plans = [(x["need"], x["plan"]) for x in map(said, ('{"loggedIn": true, "authMethod": "claude.ai", "subscriptionType": "max"}', '{"loggedIn": true, "authMethod": "api_key"}',
                                                    '{"loggedIn": true, "authMethod": "claude.ai"}', '{"loggedIn": false, "authMethod": "none"}', "logged in"))]
DOC.version, DOC.subprocess.run = keep_doc
check("the plan is read from what Claude Code says of its login", plans == [(None, "max"), (None, "api_key"), (None, None), ("login", None), (None, None)], plans)
opened, keep_popen = [], APP.subprocess.Popen
APP.subprocess.Popen = lambda cmd, **k: opened.append((cmd, k)) if "setup.md" in str(cmd) else keep_popen(cmd, **k)
st, got = b3("POST")
APP.subprocess.Popen = keep_popen
home = EXT.HOME / "builds3d"
words = (home / "setup.md").read_text(encoding="utf-8")
check("its setup opens the person's Claude Code on words that name the check and its place", st == 200 and got["opened"] == (os.name == "nt") == bool(opened) and len(got["how"]) == 2
      and "take.py" in words and home.as_posix() in words and "{command}" not in words and not any(k.startswith("CLAUDE") for _, k2 in opened for k in k2["env"]), got)
if shutil.which("node"):
    import hashlib
    import subprocess
    came = TMP / "came" / "artifact-type"
    (came / "kernel").mkdir(parents=True)
    (came / "cli.mjs").write_text('import fs from "fs"; fs.writeFileSync(process.argv[process.argv.indexOf("--step") + 1], "STEP");', encoding="utf-8")
    (came / "kernel" / "partdown.md").write_text("The language.", encoding="utf-8")
    sha = {n: hashlib.sha256((came / n).read_bytes()).hexdigest() for n in ("cli.mjs", "kernel/partdown.md")}
    (came / "cli-files.txt").write_text("".join(f"{v} 1 artifact-type/{k}\n" for k, v in sha.items()) + "00 1 artifact-type/solver/piece-1.txt\n", encoding="utf-8")
    take = lambda s: subprocess.run([sys.executable, str(OURS / "take.py"), str(home), str(came), s], capture_output=True, text=True)  # noqa: E731
    text = (came / "kernel" / "partdown.md").read_bytes()
    bad = take("0" * 64)
    (came / "kernel" / "partdown.md").write_text("Something else.", encoding="utf-8")
    worse = take(sha["cli.mjs"])
    check("files of another release and files that changed are not taken", bad.returncode and worse.returncode and "kernel/partdown.md" in worse.stderr and not row()["ready"], bad.stderr + worse.stderr)
    (came / "kernel" / "partdown.md").write_bytes(text)
    good = take(sha["cli.mjs"])
    check("what the person's account brought is taken, and then it is switched on; a new project on that model has it on", good.stdout.strip() == "ready" and row()["ready"] and b3("PUT", on=True)[0] == 200
          and row()["on"] and [x["id"] for x in EXT.with_model("claude-sonnet-5-6", "workflow")] == ["builds3d"], good.stderr)
    EXT.bind(new)
    (TMP / "given").mkdir()
    EXT.tools("cad", TMP / "given")
    check("the agent that draws gets the tool, the language and the words", {f.name for f in (TMP / "given").iterdir()} == {"builds3d.py", "partdown.md", "builds3d.json"} and "builds3d.py" in EXT.prompt("cad"))
    check("set up, it still asks for an agent it works with", APP.set_agent(new, "gpt-6.1-sol").get("off") == ["Claude 3D Builds"] and [x["ok"] for x in b3("PUT", on=True)[1]["needs"]] == [False, True, True, True]
          and "off" not in APP.set_agent(new, "claude-opus-5-6") and b3("PUT", on=True)[0] == 200)
    (home / "ready.json").unlink()
    try:
        said = EXT.prompt("cad")
    except SystemExit as e:
        said = str(e)
    check("a project that has it on does not draw without it on a computer where it is not set up", "not set up on this computer" in said, said)
    check("the files of the engine do not go into a shared file", all(APP.BUNDLE.left_out_because(f"modules/M01/opus/tools/{n}", False) for n in ("partdown.md", "builds3d.json")))
server.shutdown()

shutil.rmtree(TMP, ignore_errors=True)
print(json.dumps({"passed": passed, "total": total}))
sys.exit(0 if passed == total else 1)
