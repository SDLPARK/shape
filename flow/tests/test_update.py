"""The Update button: a viewer that runs from a git copy gets the new version, starts again by itself, and keeps what it was when that fails."""
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TMP = Path(tempfile.mkdtemp(prefix="shape_update_"))
ENV = {**os.environ, "SHAPE_HOME": str(TMP / "home"), "GIT_CONFIG_COUNT": "4", "GIT_CONFIG_KEY_0": "protocol.file.allow", "GIT_CONFIG_VALUE_0": "always",
       "GIT_CONFIG_KEY_1": "user.name", "GIT_CONFIG_VALUE_1": "test", "GIT_CONFIG_KEY_2": "user.email", "GIT_CONFIG_VALUE_2": "test@example.org",
       "GIT_CONFIG_KEY_3": "core.autocrlf", "GIT_CONFIG_VALUE_3": "false"}
passed, total = 0, 0


def check(name, ok, got=""):
    global passed, total
    total += 1
    passed += bool(ok)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  got {got}"))


def git(at, *args):
    r = subprocess.run(["git", "-C", str(at), *args], capture_output=True, text=True, env=ENV)
    if r.returncode:
        raise SystemExit(f"git {args}: {r.stderr}")
    return r.stdout.strip()


def release(files, words):
    for rel, text in files.items():
        (SRC / rel).write_text(text, encoding="utf-8", newline="\n")
    git(SRC, "add", "-A")
    git(SRC, "commit", "-qm", words)


def ask(method, path, body=None, port=None):
    c = http.client.HTTPConnection("127.0.0.1", port or PORT, timeout=60)
    c.request(method, path, None if body is None else json.dumps(body), {"Content-Type": "application/json"})
    r = c.getresponse()
    raw = r.read()
    return r.status, json.loads(raw) if r.getheader("Content-Type", "").startswith("application/json") else raw.decode()


def up(was=None, most=40, port=None):
    end = time.time() + most
    while time.time() < end:
        try:
            now = ask("GET", "/api/where", port=port)[1]
            if now["started"] != was:
                return now
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(0.1)
    raise SystemExit("the viewer does not answer: " + (TMP / "viewer.log").read_text(encoding="utf-8", errors="replace")[-800:])


PARTS, SRC, COPY = TMP / "parts", TMP / "github", TMP / "copy"
for d in (PARTS, SRC):
    d.mkdir()
    git(d, "init", "-q", "-b", "main")
(PARTS / "part.txt").write_text("1")
git(PARTS, "add", "-A")
git(PARTS, "commit", "-qm", "parts 1")
shutil.copytree(ROOT / "ui", SRC / "ui", ignore=shutil.ignore_patterns("__pycache__", "*.bak_*", "intro", "library"))
(SRC / "flow").mkdir()
for f in ("licence.py", "models.py", "live.py", "api_prices.json"):
    shutil.copy(ROOT / "flow" / f, SRC / "flow" / f)
(SRC / "flow" / "run.py").write_text("import time\ntime.sleep(3)\n")
(SRC / ".gitignore").write_text("__pycache__/\n.runtime/\n")
git(SRC, "submodule", "add", "-q", str(PARTS), "3_sim")
release({}, "first")
git(TMP, "clone", "-q", "--recurse-submodules", str(SRC), str(COPY))
ports, views, rows = [], [], []
for folder in ("projects", "other"):
    (TMP / folder / "lab").mkdir(parents=True)
    (TMP / folder / "lab" / "project.json").write_text(json.dumps({"name": "lab", "model": "opus", "stages": {}, "modules": []}))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        ports.append(s.getsockname()[1])
    rows.append({"id": len(ports), "name": folder, "projects": str(TMP / folder), "port": ports[-1], "lane": 17 - len(ports), "home": str(COPY)})
    views.append(subprocess.Popen([sys.executable, "-u", str(COPY / "ui" / "app.py"), "--projects", str(TMP / folder), "--port", str(ports[-1]), "--lane", str(17 - len(ports)), "--no-browser"],
                                  stdout=open(TMP / "viewer.log", "ab"), stderr=subprocess.STDOUT, cwd=str(TMP), env=ENV))
PORT, OTHER = ports
(TMP / "home").mkdir()
(TMP / "home" / "workspaces.json").write_text(json.dumps({"hub": 1, "workspaces": rows}))
try:
    first, beside = up(), up(port=OTHER)
    page = (SRC / "ui" / "web" / "index.html").read_text(encoding="utf-8")
    release({"ui/web/index.html": page.replace("<title>SHAPE</title>", "<title>SHAPE 2</title>")}, "second")
    (PARTS / "part.txt").write_text("2")
    git(PARTS, "commit", "-qam", "parts 2")
    git(SRC / "3_sim", "pull", "-q", "origin", "main")
    release({}, "third")
    news = ask("POST", "/api/version")[1]
    check("a newer version is told with what changed", news["checked"] and news["behind"] == 2 and news["new"] == ["third", "second"], news)
    ask("POST", "/api/p/lab/run", {"stage": "concept", "args": []})
    busy = ask("POST", "/api/update")[1]
    check("while a step runs nothing is updated", busy == {"updated": False, "busy": "lab"} and git(COPY, "log", "-1", "--format=%s") == "first", busy)
    ask("POST", "/api/p/lab/run", {"stage": "concept", "args": []}, OTHER)
    while ask("GET", "/api/job")[1]["running"]:
        time.sleep(0.1)
    ask("POST", "/api/stop", port=OTHER)
    ask("POST", "/api/p/lab/run", {"stage": "concept", "args": []}, OTHER)
    busy = ask("POST", "/api/update")[1]
    ask("POST", "/api/stop", port=OTHER)
    while ask("GET", "/api/job", port=OTHER)[1]["running"]:
        time.sleep(0.1)
    ask("POST", "/api/hold", {"on": True}, OTHER)
    held = ask("POST", "/api/p/lab/run", {"stage": "concept", "args": []}, OTHER)[0]
    ask("POST", "/api/hold", {"on": False}, OTHER)
    free = ask("POST", "/api/p/lab/run", {"stage": "concept", "args": []}, OTHER)[0]
    ask("POST", "/api/stop", port=OTHER)
    check("nor while one runs in another workspace of this copy, and while it is updated no command starts there", busy["updated"] is False and busy["busy"] and held != 200 and free == 200, (busy, held, free))
    while ask("GET", "/api/job", port=OTHER)[1]["running"]:
        time.sleep(0.1)
    tab = http.client.HTTPConnection("127.0.0.1", PORT, timeout=60)  # a page keeps its connection open
    tab.request("GET", "/api/where")
    tab.getresponse().read()
    got = ask("POST", "/api/update")[1]
    now = up(first["started"])
    check("the update brings both the copy and its submodule to the new version and starts the viewer again at the same address with the same folder",
          got == {"updated": True} and "<title>SHAPE 2</title>" in ask("GET", "/")[1] and (COPY / "3_sim" / "part.txt").read_text() == "2"
          and {k: now[k] for k in ("projects", "lane")} == {k: first[k] for k in ("projects", "lane")}, (got, now))
    try:
        tab.request("GET", "/api/where")
        told = json.loads(tab.getresponse().read())["started"]
    except (OSError, http.client.HTTPException):  # closed by the old viewer: a page asks again on a new one
        told = None
    tab.close()
    check("the page that was open is not answered by the old viewer any more, so it loads the new one", told in (None, now["started"]), told)
    check("the other workspace starts again too", up(beside["started"], port=OTHER)["projects"] == beside["projects"])
    check("with nothing new it says so and stays", ask("POST", "/api/update")[1] == {"updated": False, "same": True} and ask("GET", "/api/where")[1]["started"] == now["started"])

    css = COPY / "ui" / "web" / "app.css"
    mine = css.read_text(encoding="utf-8") + "/* mine */\n"
    css.write_text(mine, encoding="utf-8", newline="\n")
    release({"ui/web/app.css": (SRC / "ui" / "web" / "app.css").read_text(encoding="utf-8") + "/* theirs */\n"}, "fourth")
    edited = ask("POST", "/api/update")[1]
    check("a file the person changed stops it: the version and the file stay, and the file is named", edited["updated"] is False and edited["files"] == ["ui/web/app.css"]
          and git(COPY, "log", "-1", "--format=%s") == "third" and css.read_text(encoding="utf-8") == mine, edited)
    git(COPY, "checkout", "--", "ui/web/app.css")
    app = (SRC / "ui" / "app.py").read_text(encoding="utf-8")
    release({"ui/app.py": app.replace("import argparse\n", "import no_such_module\n", 1)}, "fifth")
    broken = ask("POST", "/api/update")[1]
    check("a version that does not start is taken back", broken["updated"] is False and "no_such_module" in broken["why"] and git(COPY, "log", "-1", "--format=%s") == "third"
          and not git(COPY, "status", "--porcelain") and ask("GET", "/api/where")[1]["started"] == now["started"], broken)
    ok = ask("POST", "/api/p/lab/run", {"stage": "concept", "args": []})[0]
    check("after an update that was not made, steps run as before", ok == 200, ok)
finally:
    for port, V in zip(ports, views):
        try:
            ask("POST", "/api/stop", port=port)
            pid = ask("GET", "/api/where", port=port)[1]["pid"]
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True) if os.name == "nt" else os.kill(pid, 15)
        except (OSError, http.client.HTTPException):
            pass
        V.kill()
        V.wait()
    for f in TMP.rglob("*"):  # git keeps its objects read-only
        f.chmod(0o700)
    shutil.rmtree(TMP, ignore_errors=True)
print(json.dumps({"passed": passed, "total": total}))
sys.exit(0 if passed == total else 1)
