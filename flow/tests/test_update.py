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
ENV = {**os.environ, "PATH": str(TMP / "bin") + os.pathsep + os.environ["PATH"], "SHAPE_HOME": str(TMP / "home"), "GIT_CONFIG_COUNT": "4", "GIT_CONFIG_KEY_0": "protocol.file.allow", "GIT_CONFIG_VALUE_0": "always",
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


def parts(n):
    """A new version of the submodule with another list of Python packages."""
    (PARTS / "part.txt").write_text(n)
    (PARTS / "uv.lock").write_text(n)
    git(PARTS, "commit", "-qam", f"parts {n}")
    git(SRC / "3_sim", "pull", "-q", "origin", "main")


def installed():
    f = COPY / "3_sim" / ".venv" / "installed"
    return f.read_text() if f.is_file() else None


PARTS, SRC, COPY = TMP / "parts", TMP / "github", TMP / "copy"
for d in (PARTS, SRC):
    d.mkdir()
    git(d, "init", "-q", "-b", "main")
(PARTS / "part.txt").write_text("1")
(PARTS / "uv.lock").write_text("1")
(PARTS / ".gitignore").write_text(".venv/\n")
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
git(TMP, "clone", "-q", "--depth", "1", "--recurse-submodules", SRC.as_uri(), str(COPY))  # as the install guide does: one branch, one commit
(TMP / "bin").mkdir()  # a uv that writes down what it was asked and which list it installed
(TMP / "bin" / "uv.py").write_text("""import json, sys
from pathlib import Path
lock = Path("3_sim/uv.lock").read_text()
with open(Path(__file__).with_name("asked"), "a") as f:
    f.write(json.dumps([lock, sys.argv[1:]]) + "\\n")
if lock == "missing":
    sys.exit("error: Failed to fetch no-such-package")
Path("3_sim/.venv/installed").write_text(lock)
""")
tool = TMP / "bin" / ("uv.cmd" if os.name == "nt" else "uv")
tool.write_text(f'@"{sys.executable}" "{TMP / "bin" / "uv.py"}" %*\n' if os.name == "nt" else f'#!/bin/sh\nexec "{sys.executable}" "{TMP / "bin" / "uv.py"}" "$@"\n')
tool.chmod(0o755)
VENV = COPY / "3_sim" / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
VENV.parent.mkdir(parents=True)
VENV.touch()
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
    parts("2")
    release({}, "third")
    news = ask("POST", "/api/version")[1]
    check("a newer version is told with what changed", news["checked"] and news["behind"] == 2 and news["new"] == ["third", "second"]
          and news["how"][-1].startswith("uv sync --project 3_sim --python "), news)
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
    asked = [json.loads(x) for x in (TMP / "bin" / "asked").read_text().splitlines()]
    check("a new list of Python packages is installed once, into the environment that is there", installed() == "2" and len(asked) == 1
          and asked[0][1][asked[0][1].index("--python") + 1] == str(VENV.relative_to(COPY)), asked)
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
    parts("missing")
    release({}, "no package")
    short = ask("POST", "/api/update")[1]
    check("when the packages cannot be installed the version is taken back", short["updated"] is False and "no-such-package" in short["why"]
          and git(COPY, "log", "-1", "--format=%s") == "third" and (COPY / "3_sim" / "uv.lock").read_text() == installed() == "2", short)
    parts("5")
    app = (SRC / "ui" / "app.py").read_text(encoding="utf-8")
    release({"ui/app.py": app.replace("import argparse\n", "import no_such_module\n", 1)}, "fifth")
    broken = ask("POST", "/api/update")[1]
    check("a version that does not start is taken back with its packages", broken["updated"] is False and "no_such_module" in broken["why"] and git(COPY, "log", "-1", "--format=%s") == "third"
          and not git(COPY, "status", "--porcelain") and installed() == "2" and ask("GET", "/api/where")[1]["started"] == now["started"], broken)
    ok = ask("POST", "/api/p/lab/run", {"stage": "concept", "args": []})[0]
    check("after an update that was not made, steps run as before", ok == 200, ok)
    ask("POST", "/api/stop", port=PORT)
    while ask("GET", "/api/job")[1]["running"]:
        time.sleep(0.1)

    # GitHub shows another branch first: the same files in fewer commits, and new versions go only there
    release({"ui/app.py": app}, "V1.0.2")
    now = up()
    last = ask("POST", "/api/update")[1]
    now = up(now["started"])
    git(SRC, "checkout", "-q", "-b", "release", git(SRC, "commit-tree", "HEAD^{tree}", "-m", "V1.0.2 in one"))
    same, still = ask("POST", "/api/version")[1], ask("POST", "/api/update")[1]
    check("a branch with the same files in other commits is no new version", last == {"updated": True} and same["checked"] and same["behind"] == 0 and still == {"updated": False, "same": True}, (last, same, still))
    release({"VERSION": "1.0.3\n"}, "V1.0.3")
    news = ask("POST", "/api/version")[1]
    check("only what is new on that branch is told", news["behind"] == 1 and news["new"] == ["V1.0.3"] and news["how"][:2] == ["git remote set-branches origin release", "git checkout -B release --track origin/release"], news)
    css.write_text(mine, encoding="utf-8", newline="\n")
    moved = ask("POST", "/api/update")[1]
    now = up(now["started"])
    check("the update goes over to that branch, keeps a file the person changed, and git pull works there", moved == {"updated": True} and now["version"] == "V1.0.3"
          and git(COPY, "rev-parse", "HEAD") == git(SRC, "rev-parse", "release") and git(COPY, "rev-parse", "--abbrev-ref", "@{u}") == "origin/release" and css.read_text(encoding="utf-8") == mine, (moved, now))
    git(COPY, "checkout", "--", "ui/web/app.css")
    release({"VERSION": "1.0.4\n"}, "V1.0.4")
    ask("POST", "/api/update")
    now = up(now["started"])
    check("the next version comes as before", now["version"] == "V1.0.4" and git(COPY, "status", "--porcelain") == "", now)
    git(COPY, "commit", "-q", "--allow-empty", "-m", "mine")
    git(SRC, "checkout", "-q", "--orphan", "third")
    release({"VERSION": "1.0.5\n"}, "V1.0.5")
    own = ask("POST", "/api/update")[1]
    check("a copy with commits of its own is left as it is", own["updated"] is False and own["why"] and git(COPY, "log", "-1", "--format=%s") == "mine", own)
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
