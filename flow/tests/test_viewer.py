"""What the server of the viewer does beside running the stages: the helper's settings, the desktop icon, names, times and updates."""
import http.client
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TMP = Path(tempfile.mkdtemp(prefix="shape_viewer_"))
os.environ["SHAPE_HOME"] = str(TMP / "home")
passed, total = 0, 0


def check(name, ok, got=""):
    global passed, total
    total += 1
    passed += bool(ok)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  got {got}"))


def viewer(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "ui" / "app.py")
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    app.CFG.projects, app.CFG.runner, app.CFG.python, app.CFG.lane, app.CFG.by, app.CFG.read_only = TMP / name, ROOT / "flow" / "run.py", sys.executable, 1, None, False
    app.CFG.incoming = TMP / "incoming"
    app.CFG.projects.mkdir()
    server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def ask(method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=60)
        c.request(method, path, None if body is None else json.dumps(body), {"Content-Type": "application/json"})
        r = c.getresponse()
        return r.status, json.loads(r.read() or b"{}")
    ask.port = server.server_port
    return app, ask


APP, ask = viewer("one")
OTHER, ask2 = viewer("two")

arms = {r["id"]: r.get("share") for r in ask("GET", "/api/robots")[1]["robots"] if r["kind"] != "gripper"}
lines = [x.split(" | ") for x in (ROOT / "robots" / "ROBOTS.md").read_text(encoding="utf-8").splitlines() if " | share: " in x]
check("the list of robots says of every arm and mobile robot whether its licence lets a project be shared, as ROBOTS.md does; a licence that is missing or not known does not",
      len(arms) > 270 and {x[0]: x[-1] == "share: yes" for x in lines} == arms and arms["ur_ur5e"] and arms["ufactory_xarm6"]
      and not any(arms[k] for k in ("jaka_zu5", "yaskawa_nex4", "kawasaki_rs007l", "universal_robots_ur20", "agilex_tracer", "idealworks_iw_hub", "nvidia_carter_v1"))
      and arms["mir_mir250"], len(arms))
own = {"sources": [{"what": "description files", "license": "the person's own"}, {"what": "specifications"}]}
check("a licence counts when it is a known open one", [APP.BUNDLE.why_private(x) is None for x in (
    own, {}, {"sources": [{"what": "description files", "license": "MIT (LICENSE)"}]}, {"sources": [{"what": "description files"}]})] == [False, False, True, False])

listed = {r["id"]: r for r in ask("GET", "/api/robots")[1]["robots"]}
still = [r for r in listed.values() if r["kind"] == "arm" and not r["motion"]]
bad = ask("POST", "/api/robots?name=arm.zip&maker=A&model=B")
check("an arm without motion data comes with arms like it that move; one from a file that is no URDF or zip is refused and leaves nothing behind",
      still and all(len(r["like"]) == 3 and all(listed[i]["kind"] == "arm" and listed[i]["motion"] for i in r["like"]) for r in still)
      and bad[0] == 400 and "cannot be opened as a zip" in str(bad[1]) and not (ROOT / "robots" / "a_b").exists(), (len(still), bad))
check("the places of modules are taken as numbers only", APP.places_of([{"id": "M01", "x": 1, "y": 2.5, "yaw_deg": 90, "more": 1}]) == [{"id": "M01", "x": 1.0, "y": 2.5, "yaw_deg": 90.0}]
      and all(ask("POST", "/api/p/nothing/move", {"places": x})[0] in (400, 404) for x in ([], [{"id": "M01", "x": "1", "y": 2}], [{"id": "../M01", "x": 1, "y": 2}])))

lay = TMP / "one" / "placed"
(lay / "input" / "files").mkdir(parents=True)
(lay / "project.json").write_text(json.dumps({"name": "placed", "stages": {}, "modules": []}))
(lay / "input" / "workflow.md").write_text("# Purpose\n")
device = {"id": "D01", "name": " Balance ", "size_m": [0.2, 0.3, 0.25], "place": {"x": 0.4, "y": 0.5, "yaw_deg": 450}, "points": [{"x": 0, "y": 0.05}], "file": None, "robot": None}
plan = lambda *d, size=(1.5, 1, None): {"space": {"size_m": list(size)}, "devices": list(d)}  # noqa: E731
put = ask("PUT", "/api/p/placed/layout", plan(device, {**device, "id": "D02", "name": "Arm", "robot": "ufactory_xarm6"}))
refused = [ask("PUT", "/api/p/placed/layout", x)[0] for x in (plan({**device, "name": " "}), plan(device, device), plan({**device, "size_m": [0, 1, 1]}), plan({**device, "robot": still[0]["id"]}),
                                                               plan({**device, "file": "x.step"}), plan({**device, "place": {"x": "1", "y": 0}}), plan(device, size=(1, 1)))]
kept = json.loads((lay / "input" / "layout.json").read_text(encoding="utf-8"))
check("the equipment the person places is kept with the request in metres and degrees; what is no size, no place, no arm that moves or no file of the request is refused, and nothing changes",
      put[0] == 200 and put[1]["layout"] == kept and [(d["name"], d["place"]["yaw_deg"], d["robot"]) for d in kept["devices"]] == [("Balance", 90.0, None), ("Arm", 90.0, "ufactory_xarm6")]
      and refused == [400] * 7, (put, refused))
check("taking the layout off leaves the request as it was", ask("PUT", "/api/p/placed/layout", None)[1]["layout"] is None and not (lay / "input" / "layout.json").exists())
(lay / "input" / "files" / "bad.step").write_text("no STEP")
check("a STEP file without a readable size says so", ask("POST", "/api/p/placed/size?name=bad.step")[0] == 400)
none = ask("GET", "/api/p/placed/wiring")
(lay / "concept").mkdir()
(lay / "concept" / "design.json").write_text(json.dumps({"connections": [{"id": "W01", "kind": "power", "from": {"module": "M01", "port": "out"}, "to": {"module": "M02", "port": "in"}}],
                                                        "modules": [{"id": m, "size_m": [0.2, 0.2, 0.2], "place": {"x": x, "y": 0.5}} for m, x in (("M01", 0.3), ("M02", 0.9))]}))
ticked = [ask("PUT", "/api/p/placed/looked", {"id": "W01", "on": on})[1]["lines"][0]["looked"] for on in (True, False, True)]
check("the rows of the wiring and safety page come with the ticks of the person, which are kept; a row that is not there takes none",
      none == (200, {}) and ticked == [True, False, True] and ask("GET", "/api/p/placed/wiring")[1]["lines"][0]["looked"]
      and ask("PUT", "/api/p/placed/looked", {"id": "W09", "on": True})[0] == 400, (none, ticked))
shutil.rmtree(lay)

slow, NEW = TMP / "slow", viewer("three")[0]
slow.mkdir()
for f, last in (("live", "def machine(): return 1"), ("models", "def chosen(root): return 1"), ("attached", "def unpack(folder): return [1]")):
    (slow / f"{f}.py").write_text(f"import time\nopen({str(slow / 'read.txt')!r}, 'a').write('{f} ')\ntime.sleep(0.3)\n{last}\n", encoding="utf-8")
NEW.CFG.runner, got = slow / "run.py", []


def first(use):
    try:
        got.append(use())
    except AttributeError as e:
        got.append(str(e))


together = [threading.Thread(target=first, args=(use,)) for use in (NEW.machine, lambda: NEW.flow_models().chosen(TMP), lambda: len(NEW.unpacked(TMP))) for _ in range(3)]
[x.start() for x in together], [x.join() for x in together]
check("requests that come together right after the start wait until a file of the flow is read, and it is read once",
      got == [1] * 9 and sorted((slow / "read.txt").read_text().split()) == ["attached", "live", "models"], (got, (slow / "read.txt").read_text()))
(slow / "live.py").unlink(), (slow / "models.py").unlink()
NEW.LIVE.clear()
check("a flow without live.py still answers", NEW.machine() is None)

real, made = APP.HUB.command, []
for app in (APP, OTHER):
    app.HUB.command, app.HUB.install = lambda: TMP / "shape.cmd", lambda: made.append(1) or (TMP / "shape.cmd").write_text("x") and ["shape.cmd", "SHAPE.lnk"]
check("a new computer has no settings of the helper, and no icon yet", ask("GET", "/api/bot") == (200, {"no_icon": True}))
put = ask("PUT", "/api/bot", {"lang": "ko", "used": False, "model": "claude-sonnet-5-5", "notify": True})
check("what is chosen in one viewer is there in every other", put[0] == 200 and ask2("GET", "/api/bot")[1] == {"lang": "ko", "used": False, "model": "claude-sonnet-5-5", "notify": True, "no_icon": True}
      and (TMP / "home" / "bot.json").is_file(), put)
check("one setting changes alone, and what is no setting is refused", ask2("PUT", "/api/bot", {"lang": "en"})[1]["model"] == "claude-sonnet-5-5"
      and ask("PUT", "/api/bot", {"lang": "xx"})[0] == 400 and ask("PUT", "/api/bot", {"model": "a b"})[0] == 400 and ask("PUT", "/api/bot", {"home": "x"})[0] == 400
      and ask("GET", "/api/bot")[1]["lang"] == "en")
check("the effort of the helper is kept beside its model, and the page is given the levels to choose from", ask("PUT", "/api/bot", {"effort": "high"})[0] == 200
      and ask2("GET", "/api/bot")[1]["effort"] == "high" and ask("PUT", "/api/bot", {"effort": "--x"})[0] == 400
      and ask("GET", "/api/models")[1]["efforts"] == ["low", "medium", "high", "xhigh", "max"])

check("the command lies where a terminal finds it", real().name.startswith("shape") and real().is_absolute())
got = ask2("POST", "/api/install")
listed = APP.HUB.load()["workspaces"]
check("the icon is made by shape install, and the first screen it opens lists this folder of projects", got == (200, {"made": ["shape.cmd", "SHAPE.lnk"], "icon": True}) and made == [1]
      and [w["name"] for w in listed if Path(w["projects"]) == OTHER.CFG.projects] == ["two"] and ask("GET", "/api/bot")[1]["no_icon"] is False, (got, listed))

E = ask("GET", "/api/estimate")[1]
check("with no finished project, the times are those of the example that comes with SHAPE", E["projects"] == 0 and all(E["steps"][k]["example"] and E["steps"][k]["seconds"] > 60 for k in ("concept", "cad", "sim"))
      and E["modules"]["sim"] == 5, E)
work = TMP / "one" / "lab"
(work / "logs" / "now").mkdir(parents=True)


def now(cad="running", sim=None, stage="cad"):
    (work / "project.json").write_text(json.dumps({"name": "lab", "running": {"stage": stage}, "stages": {}, "modules": [{"id": "M01", "cad": {"status": cad}, "sim": sim}]}))
    APP.LIVE.pop("estimated", None)
    return [x["usual"] for x in APP.live_of(work)["running"]]


(work / "logs" / "now" / "1.json").write_text(json.dumps({"pid": os.getpid(), "started": time.time() - 2100, "module": "M01", "what": "Drawing", "since": time.time() - 5}))
APP.flow_live().alive = lambda doc: True
got = now()
check("a running step tells how long it usually takes and how long it has run, not only its last phase", got[0]["stage"] == "cad" and got[0]["example"] and got[0]["seconds"] == E["steps"]["cad"]["seconds"]
      and 2099 <= got[0]["ran_s"] <= 2102, got)
old = TMP / "one" / "old"
old.mkdir()
(old / "project.json").write_text(json.dumps({"stages": {}, "modules": [{"id": "M01", "needs_cad": True, "cad": {"status": "done", "seconds": 6000, "cost_usd": 3}}]}))
got = now()
check("a project finished on this computer counts before the example, for the steps it has", got[0]["seconds"] == 6000 and not got[0]["example"] and now("done", {"status": "running"})[0]["example"]
      and now("done")[0] is None, got)

kor = "\uc2ac\ub7ec\ub9ac 1"
first, again, other = (ask("POST", "/api/projects", {"name": n, "model": "opus", "goal": "build"}) for n in (f"  {kor} ", kor, "My lab: line A"))
rows = {p["name"]: p.get("title") for p in ask("GET", "/api/projects")[1]["projects"]}
check("a project takes a name in any language with spaces; its folder gets letters and digits, and the name is shown", first == (200, {"name": "project_1"}) and again[0] == 400
      and other == (200, {"name": "My_lab_line_A"}) and rows["project_1"] == kor and rows["My_lab_line_A"] == "My lab: line A" and rows["lab"] is None, (first, again, other, rows))
APP.fresh_status(TMP / "one" / "project_1")
check("the name stays when the state of the project is written again, and the summary shows it", ask("GET", "/api/p/project_1")[1]["project"]["title"] == kor
      and kor in APP.SUMMARY.page(TMP / "one" / "project_1"))
plain = ask("POST", "/api/projects", {"name": "plain_2", "model": "opus"})
check("a name that is good for a folder is the folder's name as before; an empty one is refused", plain == (200, {"name": "plain_2"}) and "title" not in APP.read_json(TMP / "one" / "plain_2" / "project.json")
      and ask("POST", "/api/projects", {"name": " ", "model": "opus"})[0] == 400, plain)


def attach(what, size):
    """The answer to a file, and whether the connection is still good after it: when it is not, a page says only "Failed to fetch"."""
    c, got = http.client.HTTPConnection("127.0.0.1", ask.port, timeout=60), []
    try:
        for request in (("POST", f"/api/p/plain_2/{what}?name=big.step", b"x" * size), ("GET", "/api/where")):
            c.request(*request)
            r = c.getresponse()
            got += [r.status, json.loads(r.read() or b"{}").get("error")]
    except (OSError, ValueError, http.client.HTTPException) as e:
        got.append(type(e).__name__)
    return got


was, APP.MAX_UPLOAD = APP.MAX_UPLOAD, 1024 ** 2
large = [attach(what, 32 * 1024 ** 2) for what in ("file", "robotfile")]
files = TMP / "one" / "plain_2" / "input" / "files"
kept, small = (files / "big.step").exists(), attach("file", 1024 ** 2)
APP.MAX_UPLOAD = was
check("a file of up to 200 MB is attached; a larger one is refused with its limit, and the connection stays good", was == 200 * 1024 ** 2
      and large == [[400, "The file exceeds 1 MB.", 200, None]] * 2 and not kept and small == [200, None, 200, None] and (files / "big.step").stat().st_size == 1024 ** 2, (was, large, kept, small))

shutil.rmtree(TMP, ignore_errors=True)
print(json.dumps({"passed": passed, "total": total}))
sys.exit(0 if passed == total else 1)
