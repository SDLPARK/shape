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
    return app, ask


APP, ask = viewer("one")
OTHER, ask2 = viewer("two")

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

check("the command lies where a terminal finds it", real().name.startswith("shape") and real().is_absolute())
got = ask2("POST", "/api/install")
listed = APP.HUB.load()["workspaces"]
check("the icon is made by shape install, and the first screen it opens lists this folder of projects", got == (200, {"made": ["shape.cmd", "SHAPE.lnk"], "icon": True}) and made == [1]
      and [w["name"] for w in listed if Path(w["projects"]) == OTHER.CFG.projects] == ["two"] and ask("GET", "/api/bot")[1]["no_icon"] is False, (got, listed))

shutil.rmtree(TMP, ignore_errors=True)
print(json.dumps({"passed": passed, "total": total}))
sys.exit(0 if passed == total else 1)
