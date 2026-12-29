r"""SHAPE UI: a local web page over project folders.

    3_sim\.venv\Scripts\python.exe ui\app.py --projects <folder that holds project folders>
"""
from __future__ import annotations

import argparse
import contextlib
import functools
import importlib.util
import io
import itertools
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import webbrowser
import zipfile
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

UI = Path(__file__).resolve().parent
sys.path[:0] = [x for x in (str(UI),) if x not in sys.path]
import auto  # noqa: E402
import bom as BOM  # noqa: E402
import bundle as BUNDLE  # noqa: E402
import cadfile as CADFILE  # noqa: E402
import cadpage as CADPAGE  # noqa: E402
import changes  # noqa: E402
import given as GIVEN  # noqa: E402
import placeholder as PLACEHOLDER  # noqa: E402
import report as REPORT  # noqa: E402
import shape as HUB  # noqa: E402
import summary as SUMMARY  # noqa: E402

WEB = UI / "web"
MEDIA = UI.parent / "docs" / "media"  # the overview video, which the tutorial of the helper plays
LIBRARY = UI.parent / "2_cad" / "library"
COMMUNITY = LIBRARY / "community"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-]{0,63}")
FILE_NAME = re.compile(r"[^\\/:*?\"<>|\x00-\x1f]{1,120}")
STAGES = ("concept", "cad", "sim", "system", "motion", "isaac", "diagnose", "extension")
ENTRIES = {"workflow": None, "description": "--description", "cad": "--step", "photos": "--photos"}
OPTIONS = ("--reply", "--proceed", "--note", "--retry", "--restart", "--yes", "--no", "--submit", "--select", "--problem", "--confirm", "--keep",
           "--diagnosis", "--dismiss", "--full-replay")
SECTIONS = (("workflow", "workflow", "## 1. Experimental workflow (required)"),
            ("space", "space", "## 2. Installation space (required)"), ("budget", "budget", "## 3. Budget (required)"),
            ("power", "power", "## 4. Power (required)"),
            ("safety", "safety", "## 5. Environment and safety constraints (required)"),
            ("parts", "parts", "## 6. Parts handled (optional)"), ("optional", "optional", "## Optional inputs"))
MAX_UPLOAD = 200 * 1024 * 1024
MAX_PICTURE = 10 * 1024 * 1024
PICTURE = re.compile(r"[0-9a-f]{32}\.(?:png|jpg|gif|webp)")  # a picture the person gave the helper in the chat, under the name it is kept by
MAX_BUNDLE = 8 * 1024 ** 3
TYPES = {".js": "text/javascript", ".json": "application/json", ".md": "text/markdown", ".txt": "text/plain",
         ".html": "text/html", ".css": "text/css", ".urdf": "text/xml", ".mp4": "video/mp4", ".svg": "image/svg+xml",
         ".csv": "text/csv", ".log": "text/plain", ".webp": "image/webp"}
TEXT = ("text/", "application/json")
DOCS_ROBOTS = "https://shape-docs.shape-docs.workers.dev/robots.html"
LONG = 8000  # longer words of --reply go to the runner on stdin
GOING_S = 600  # a command that follows the last one of its project within this time goes on with the same run
POPEN = {"stdin": subprocess.DEVNULL, "text": True, "encoding": "utf-8", "errors": "replace",
         "env": {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
         "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


class Config:
    projects: Path = Path.cwd()
    library: Path
    runner: Path
    python: str
    assets: Path
    incoming: Path
    read_only: bool
    lane: int
    by: str | None = None
    excerpt: bool = True  # the page can save some modules of a project as a file for somebody who helps (excerpt.py)
    hub: str | None = None  # the first screen that lists the workspaces, when this viewer is one of them


CFG = Config()
PROBE = """import os, subprocess, sys
sys.path.insert(0, sys.argv[1])
import paths
py, src = paths.CFG["python"], paths.CFG["code"] / "src"
r = subprocess.run([str(py), "-c", "import cadtwin.rigid.server"], capture_output=True, text=True, errors="replace",
                   env=dict(os.environ, PYTHONPATH=str(src)))
if r.returncode:
    sys.exit(f"{py}: {(r.stderr.strip().splitlines() or ['cannot import cadtwin.rigid.server'])[-1]}")
"""


LIVE: dict = {}
EXCERPTS: dict = {}  # id of a packed excerpt -> the name of its file and its ending
LOADING = threading.Lock()
STARTED = time.time()


def beside(name: str, needed: bool = False):
    """flow/<name>.py beside the runner, read once: requests that come together wait until it is read (None without it, unless it is needed)."""
    with LOADING:
        if name not in LIVE:
            try:
                spec = importlib.util.spec_from_file_location(f"shape_{name}", CFG.runner.with_name(f"{name}.py"))
                got = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(got)
            except (OSError, ImportError, AttributeError):
                if needed:
                    raise
                got = None
            LIVE[name] = got
        return LIVE[name]


def flow_live():
    """What runs in a project now, and this computer's memory and CPU."""
    return beside("live")


def unpacked(root: Path) -> list:
    """An archive among the files of the request becomes its files."""
    A = beside("attached")
    return A.unpack(root / "input" / "files") if A else []


def flow_models():
    """The models an agent and the helper can run on."""
    return beside("models", needed=True)


def machine() -> dict | None:
    return flow_live().machine() if flow_live() else None


def agent_of(root: Path) -> dict:
    """The project's key (its module folders are named by it), the model on it now, and the change of agent.json if there is one."""
    M, key = flow_models(), (read_json(root / "project.json") or {}).get("model") or "opus"
    chosen = M.chosen(root)
    now = M.resolve(chosen.get("model"), bound=False) or M.resolve(key, bound=False)
    return {"key": key, "id": now, "chosen": chosen or None, "priced": M.priced(now)}


def agent_program(harness: str) -> dict:
    """The program of an agent on this computer: its version, the plan it is logged in with, and what is missing. Empty when it cannot be told."""
    done = subprocess.run([CFG.python, str(CFG.runner.with_name("doctor.py")), "--agent", harness], capture_output=True, timeout=120, **POPEN)
    try:
        return json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {}


def agent_need(model: str) -> dict | None:
    """What is missing on this computer before an agent can run on this model: its program, or the login to it."""
    M = flow_models()
    if M.runner(model):
        return None
    got = agent_program(M.harness(model))
    return got if got.get("need") == "install" or got.get("need") and not M.provider(model) else None


def set_agent(root: Path, model: str) -> dict:
    M = flow_models()
    if not M.valid(model):
        raise ValueError("unknown model")
    was = agent_of(root)
    new = M.resolve(model, bound=False)
    if new == was["id"]:
        return was
    if need := agent_need(new):
        return {"need": need, "error": f"{need['program']} is not " + ("installed" if need["need"] == "install" else "logged in")}
    doc = {"model": new, "from": was["id"], "time": datetime.now().astimezone().isoformat(timespec="seconds"), "by": CFG.by or "person"}
    write_atomic(root / "agent.json", json.dumps(doc).encode("utf-8"))
    with open(root / "decisions.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"time": doc["time"], "stage": None, "module": None, "action": "agent", "by": doc["by"], "from": was["id"],
                             "to": new, "result": "applied"}) + "\n")
    X = beside("extensions")
    off = [x for x in X.active(root) if not X.fits(x, new)] if X else []  # they do not work with the new agent
    for x in off:
        X.switch(root, x["id"], False)
    return {**agent_of(root), **({"off": [x["name"] for x in off]} if off else {})}


def git(*args, timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(UI.parent), *args], capture_output=True, timeout=timeout,
                          **(POPEN | {"env": {**POPEN["env"], "GIT_TERMINAL_PROMPT": "0"}}))


def version() -> str:
    try:
        return "V" + (UI.parent / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def fetch() -> str:
    """Fetch the branch GitHub shows first, which is where new versions go, as origin/HEAD; '' or what went wrong."""
    try:
        got = git("ls-remote", "--symref", "origin", "HEAD", timeout=60)
        if first := re.match(r"ref: refs/heads/(\S+)", got.stdout):
            to = f"refs/remotes/origin/{first[1]}"
            got = git("fetch", "--quiet", "origin", f"+refs/heads/{first[1]}:{to}", timeout=900)
            if not got.returncode:
                got = git("symbolic-ref", "refs/remotes/origin/HEAD", to)
    except subprocess.TimeoutExpired:
        return "GitHub did not answer."
    return "" if first and not got.returncode else fault_of(got.stderr, "GitHub could not be reached")


def newer() -> list[str]:
    """What came after this copy, newest first. A copy whose history is another one finds its place by its files."""
    here = git("rev-parse", "HEAD^{tree}").stdout.strip()
    rows = [x.split("\t", 1) for x in git("log", "--first-parent", "--format=%T%x09%s", "HEAD..origin/HEAD").stdout.splitlines()]
    return [said for _, said in itertools.takewhile(lambda x: x[0] != here, rows)]


def steps_to_new() -> list[tuple]:
    """The git commands that bring this copy to the new version. A published copy whose branch has ended goes over to the new branch, which
    a clone of one branch (--depth 1) has to be told of; one with commits of its own is only ever moved forward, so that they are not lost."""
    if git("merge-base", "--is-ancestor", "HEAD", "origin/HEAD").returncode and git("branch", "-r", "--contains", "HEAD").stdout.strip():
        to = git("rev-parse", "--abbrev-ref", "origin/HEAD").stdout.strip().removeprefix("origin/")
        return [("remote", "set-branches", "origin", to), ("checkout", "-B", to, "--track", f"origin/{to}")]
    return [("merge", "--ff-only", "origin/HEAD")]


def new_version() -> dict:
    """Whether GitHub holds a newer SHAPE than this copy, and what changed (nothing here changes)."""
    head = git("rev-parse", "--short", "HEAD")
    if head.returncode:
        return {"checked": False, "said": "not a git copy"}
    if said := fetch():
        return {"checked": False, "said": said}
    new = newer()
    return {"checked": True, "head": head.stdout.strip(), "version": version(), "behind": len(new), "new": new[:8],
            "how": [*(" ".join(("git", *c)) for c in steps_to_new()), "git submodule update --init", *filter(None, [" ".join(sync_command())])]}


def sync_command() -> list:
    """What gives 3_sim/.venv the Python packages of this copy, run in the folder of SHAPE; empty when SHAPE runs on another Python.
    --python keeps that environment: without it uv may delete it and make a new one under the viewers that run on it."""
    home = UI.parent
    py = Path(HUB.python_of(home))
    return ["uv", "sync", "--project", "3_sim", "--python", str(py.relative_to(home)), "--frozen", "--inexact", "--no-install-project",
            "--link-mode", "copy", "--extra", "cad", "--extra", "eval", "--extra", "web"] if py.is_relative_to(home / "3_sim") else []


def package_list() -> bytes:
    sim = UI.parent / "3_sim"
    return b"".join(f.read_bytes() for f in (sim / "pyproject.toml", sim / "uv.lock") if f.is_file())


def install_packages() -> str:
    """Install the Python packages of this copy; '' or what went wrong."""
    cmd = sync_command()
    if not cmd:
        return ""
    uv = shutil.which("uv", path=os.pathsep.join((os.environ.get("PATH", ""), str(Path.home() / ".local" / "bin"))))
    if not uv:
        return "I couldn't find uv, the program that installs the new Python packages."
    try:
        r = subprocess.run([uv, *cmd[1:]], cwd=UI.parent, capture_output=True, timeout=1800, **POPEN)
    except subprocess.TimeoutExpired:
        return "I couldn't download the new Python packages within 30 minutes."
    if r.returncode == 0:
        return ""
    return (f"I couldn't install the new Python packages: {fault_of(r.stderr, 'uv failed').strip('\u00d7. ')}. Check your internet connection. "
            "If it works, close SHAPE, reopen it, and click Update before doing anything else.")


def fault_of(stderr: str, else_: str) -> str:
    said = [x.strip() for x in stderr.splitlines() if x.strip()]
    return next((x for x in said if x.startswith(("error:", "fatal:", "\u00d7"))), said[-1] if said else else_)


def at_work() -> str | None:
    """Where a step runs that uses this copy of SHAPE: in this folder of projects, or in another workspace."""
    L = flow_live()
    here = JOB.state()
    if here["running"]:
        return here["project"]
    name = next((p["name"] for p in list_projects() if L and L.running(CFG.projects / p["name"])), None)
    return name or next((w["name"] for w in siblings() if HUB.state(w).get("busy")), None)


def siblings() -> list[dict]:
    """The other workspaces whose viewers run from this copy of SHAPE."""
    rows = HUB.load()["workspaces"] if (HUB.HOME / "workspaces.json").is_file() else []
    return [w for w in rows if Path(w["home"]) == UI.parent and Path(w["projects"]) != CFG.projects]


def update() -> dict:
    """Bring this copy of SHAPE and its Python packages to the newest ones and start the viewer again. When a part of it fails, or the
    new one does not start, the copy goes back to what it was."""
    with JOB.lock:
        if JOB.closed:
            return {"updated": False, "why": "An update is running."}
        JOB.closed = True
    done, held = False, []
    try:
        for w in siblings():
            held += [w] if HUB.get(f"http://127.0.0.1:{w['port']}/api/hold", {"on": True}) else []
        if name := at_work():
            return {"updated": False, "busy": name}
        old, listed, fault, files = git("rev-parse", "HEAD").stdout.strip(), package_list(), fetch(), []
        if not fault and not newer():
            return {"updated": False, "same": True}
        try:
            for cmd in () if fault else (*steps_to_new(), ("submodule", "update", "--init")):
                r = git(*cmd, timeout=900)
                if r.returncode:
                    fault = fault_of(r.stderr, "git failed")
                    files = [x.strip() for x in r.stderr.splitlines() if x.startswith("\t")]
                    break
        except subprocess.TimeoutExpired:
            fault = "GitHub did not answer."
        repack = not fault and package_list() != listed
        if repack:
            fault = install_packages()
        if not fault:
            new = subprocess.run([CFG.python, str(UI / "app.py"), "--help"], capture_output=True, timeout=120, **POPEN)
            fault = (new.stderr.strip().splitlines() or ["the viewer did not start"])[-1] if new.returncode else tool_server_fault()
            fault = f"The new version does not start: {fault}" if fault else ""
        if fault:
            if git("rev-parse", "HEAD").stdout.strip() != old:
                git("reset", "--keep", old, timeout=120)
                git("submodule", "update", "--init", timeout=900)
                if repack:
                    install_packages()
            return {"updated": False, "why": fault, "files": files[:20]}
        done = True
        for w in siblings():
            HUB.get(f"http://127.0.0.1:{w['port']}/api/restart", {})
        first_screen()
        restart()
        return {"updated": True}
    finally:
        JOB.closed = done
        for w in [] if done else held:
            HUB.get(f"http://127.0.0.1:{w['port']}/api/hold", {"on": False})


def first_screen() -> None:
    """The first screen starts again too, when it runs from this copy."""
    try:
        if str(UI / "shape.py") not in HUB.command().read_text(encoding="utf-8", errors="replace"):
            return
        reg = HUB.load()
        if HUB.get(HUB.hub_url(reg) + "api/workspaces") is not None:
            HUB.get(HUB.hub_url(reg) + "api/quit", {})
            time.sleep(0.5)
            HUB.ensure_hub(reg)
    except (OSError, ValueError):
        pass


def restart() -> None:
    """The viewer starts again with the arguments it was started with, once this answer is sent."""
    LIVE["restart"] = JOB.closed = True
    threading.Timer(0.5, LIVE["server"].shutdown).start()


def start_again() -> None:
    cmd = [sys.executable, *sys.orig_argv[1:], *([] if "--no-browser" in sys.argv else ["--no-browser"])]
    if AUTO.held:
        AUTO.held.close()
    if os.name != "nt":
        os.execv(sys.executable, cmd)
    sys.exit(subprocess.call(cmd))  # Windows cannot replace a process: this one stays and waits for the new one


def doctor() -> dict:
    done = subprocess.run([CFG.python, str(CFG.runner.with_name("doctor.py")), "--json"], capture_output=True, timeout=120, **POPEN)
    try:
        return json.loads((done.stdout.strip().splitlines() or ["{}"])[-1])
    except ValueError:
        return {"checks": [{"key": "python", "ok": False, "said": (done.stderr or "the check did not run").strip()[-300:]}]}


def picture_kind(data: bytes) -> str | None:
    """What kind of picture the bytes are, by how they begin: one the helper's agent can open, or None."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return "webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else None


bot = HUB.bot


def install() -> dict:
    """The desktop icon and the `shape` command (shape install), and this folder of projects on the first screen they open."""
    made, reg = HUB.install(), HUB.load()
    if not any(Path(w["projects"]) == CFG.projects for w in reg["workspaces"]):
        name, taken = f"{'Projects ' if CFG.projects.name.isdigit() else ''}{CFG.projects.name}", {w["name"].lower() for w in reg["workspaces"]}
        HUB.add(reg, CFG.projects, next(n for n in (name, *(f"{name} {i}" for i in range(2, 99))) if n.lower() not in taken))
        HUB.save(reg)
    return {"made": made, "icon": not any("no desktop icon" in x for x in made)}


def keep_picture(data: bytes) -> str:
    kind = picture_kind(data)
    if not kind:
        raise ValueError("not a picture the helper can open (PNG, JPEG, GIF or WebP)")
    name = f"{uuid.uuid4().hex}.{kind}"
    write_atomic(CFG.incoming / "pictures" / name, data)
    return name


def pictures(names) -> list[str]:
    """The kept pictures of these names that are still there, as the paths the helper's agent opens."""
    return [str(CFG.incoming / "pictures" / n) for n in (names if isinstance(names, list) else [])[:8]
            if isinstance(n, str) and PICTURE.fullmatch(n) and (CFG.incoming / "pictures" / n).is_file()]


def helper(root: Path | None, data: dict) -> dict:
    data = dict(data, pictures=pictures(data.get("pictures")),
                history=[dict(r, pics=pictures(r.get("pics"))) for r in data.get("history") or [] if isinstance(r, dict)])
    done = subprocess.run([CFG.python, str(CFG.runner.with_name("chat.py")), *([str(root)] if root else [])],
                          input=json.dumps(data, ensure_ascii=False), capture_output=True, timeout=600, **(POPEN | {"stdin": None}))
    try:
        return json.loads((done.stdout.strip().splitlines() or ["{}"])[-1])
    except ValueError:
        return {"error": "the helper gave no answer: " + (done.stderr or "")[-300:]}


def words_of(root: Path) -> dict:
    """The Korean of what the agents of this project wrote: <project>/ko.json, and for the example the one that comes with SHAPE."""
    out = {}
    for f in ([WEB / "example_ko.json"] if is_example(root) else []) + [root / "ko.json"]:
        try:
            got = json.loads(f.read_text(encoding="utf-8"))
            out.update(got if isinstance(got, dict) else {})
        except (OSError, ValueError):
            pass
    return out


KO_LOCK = threading.Lock()


def translate(root: Path, data: dict) -> dict:
    if received(root):
        raise ValueError("This project came in a file: it is for looking only.")
    have, texts = words_of(root), [t for t in data.get("texts") or [] if isinstance(t, str) and 0 < len(t) <= 6000][:600]
    ask = {"texts": [t for t in texts if t not in have], "lang": "ko", "model": data.get("model"), "effort": data.get("effort")}
    if not ask["texts"]:
        return {"rows": {t: have[t] for t in texts}}
    done = subprocess.run([CFG.python, str(CFG.runner.with_name("translate.py"))], input=json.dumps(ask, ensure_ascii=False), capture_output=True, timeout=900,
                          **(POPEN | {"stdin": None}))
    try:
        got = json.loads((done.stdout.strip().splitlines() or ["{}"])[-1])
    except ValueError:
        got = {"rows": {}, "error": "no translation came back: " + (done.stderr or "")[-300:]}
    if got.get("rows"):
        with KO_LOCK:
            own = root / "ko.json"
            kept = read_json(own) if own.is_file() else {}
            write_atomic(own, json.dumps({**kept, **got["rows"]}, ensure_ascii=False, indent=0).encode("utf-8"))
    return got


def live_of(root: Path) -> dict | None:
    L = flow_live()
    if not L:
        return None
    rows = L.running(root)
    for x in rows:
        x["usual"] = usual(root, x)
    return {"running": rows, "stall_min": L.STALL_MIN, "quiet_min": L.QUIET_MIN}


def usual(root: Path, x: dict) -> dict | None:
    """How long the step this process works on usually takes, and how long it has run; None when no finished project tells."""
    P = read_json(root / "project.json")
    m = next((m for m in P.get("modules") or [] if m.get("id") == x.get("module")), None)
    if m:
        stage = next((k for k in ("cad", "sim") if (m.get(k) or {}).get("status") == "running"), None)
    else:
        stage = (P.get("running") or {}).get("stage")
        stage = stage if stage in ("concept", "system") else None
    if time.time() - LIVE.get("estimated", 0) > 600:
        try:
            LIVE.update(estimated=time.time(), estimate=estimate())
        except (OSError, ValueError):  # a project of the folder is being written
            LIVE.setdefault("estimate", {"steps": {}})
    step = LIVE["estimate"]["steps"].get(stage) or {}
    if not step.get("seconds"):
        return None
    return {"stage": stage, "seconds": step["seconds"], "example": bool(step.get("example")), "n": step["n"],
            "ran_s": round(time.time() - float(x.get("started") or time.time()) - float((x.get("session") or {}).get("idle_s") or 0))}


def tool_server_fault() -> str:
    if not (CFG.runner.parent / "paths.py").is_file():
        return ""
    try:
        r = subprocess.run([CFG.python, "-c", PROBE, str(CFG.runner.parent)], capture_output=True, timeout=180, **POPEN)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"{CFG.python}: {e}"
    return "" if r.returncode == 0 else (r.stderr.strip().splitlines() or [f"{CFG.python}: the check did not run"])[-1]


class Job:

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.proc: subprocess.Popen | None = None
        self.info: dict = {}
        self.lines: deque[str] = deque(maxlen=400)
        self.reader: threading.Thread | None = None
        self.closed = False  # no command starts any more: SHAPE is being updated
        self.ended: dict = {}  # project -> how the last command the autopilot or the queue of changes started there ended
        self.spec: dict = {}  # what the last command was asked for
        self.over = (None, 0.0)  # the project of the last command and when it ended

    def busy(self) -> bool:
        return self.closed or self.reader is not None and self.reader.is_alive()

    def state(self) -> dict:
        with self.lock:
            running = self.proc is not None and self.proc.poll() is None
            exit_code = None if running or self.proc is None else self.proc.returncode
            lines = list(self.lines)
            result = None
            if not running and lines and lines[-1].startswith("{"):
                try:
                    result = json.loads(lines[-1])
                except ValueError:
                    pass
            return {**self.info, "running": running, "exit": exit_code, "result": result, "tail": lines[-120:]}

    def start(self, project: Path, stage: str, module: str | None, extra: list[str], by: str | None = None, parallel: int | None = None,
              by_model: str | None = None, queue: bool = False) -> dict:
        with self.lock:
            if self.proc is not None and self.proc.poll() is None:
                raise RuntimeError("another command is running")
            if self.closed:
                raise RuntimeError("SHAPE is being updated")
            words, self.spec = None, {"args": list(extra), "parallel": parallel, "by_model": by_model}
            if "--reply" in extra[:-1] and len(extra[extra.index("--reply") + 1]) > LONG:  # Windows refuses a command line over 32767 characters
                i = extra.index("--reply")
                words, extra = extra[i + 1], extra[:i] + ["--reply-stdin"] + extra[i + 2:]
            by = CFG.by or by
            cmd = [CFG.python, str(CFG.runner), str(project), stage] + ([module] if module else []) + extra + (["--by", by] if by else []) \
                + (["--by-model", by_model] if by and by_model else []) + ["--lane", str(CFG.lane), "--json"]
            self.lines.clear()
            going = self.over[0] == project and time.time() - self.over[1] < GOING_S
            opts = POPEN | {"env": {**POPEN["env"], **({"SHAPE_PARALLEL": str(parallel)} if parallel else {}), **({"SHAPE_GOING": "1"} if going else {})}}
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **(opts | {"stdin": subprocess.PIPE} if words is not None else opts))
            if words is not None:
                self.proc.stdin.write(words)
                self.proc.stdin.close()
            self.info = {"project": project.name, "stage": stage, "module": module, **({"by": by} if by else {}), **({"queue": True} if queue else {}),
                         "since": datetime.now().astimezone().isoformat(timespec="seconds")}
            self.reader = threading.Thread(target=self._read, args=(self.proc, self.info, project), daemon=True)
            self.reader.start()
        if not queue:
            QUEUE.began(project, stage, self.spec["args"])
        return self.state()

    def _read(self, proc: subprocess.Popen, info: dict, project: Path) -> None:
        for line in proc.stdout:  # type: ignore[union-attr]
            self.lines.append(line.rstrip("\n"))
        proc.wait()
        self.over = (project, time.time())
        if info.get("by") == auto.NAME or info.get("queue"):
            self.ended[info["project"]] = {"since": info["since"], **{k: v for k, v in self.state().items() if k in ("exit", "result", "tail")}}

    def stop(self) -> None:
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                return
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True)
            else:
                self.proc.terminate()
            with contextlib.suppress(subprocess.TimeoutExpired):
                self.proc.wait(10)


JOB = Job()


def project_dir(name: str) -> Path:
    if not NAME.fullmatch(name):
        raise ValueError("bad project name")
    return CFG.projects / name


def look_dir(name: str) -> Path:
    """The folder of a project to read. The example that comes with SHAPE is there for every viewer: the tutorial shows it."""
    d = project_dir(name)
    return UI.parent / "projects" / "example" if name == "example" and not d.is_dir() else d


def inside(root: Path, rel: str) -> Path:
    path = (root / rel).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("path outside the project")
    return path


def kept(path: Path) -> Path:
    """The file, or while the result of a module is being made again, the one of the result before: the system was made from that."""
    top = next((p for p in path.parents if p.name == "result"), None)
    if path.is_file() or top is None or (top / "DONE").is_file():
        return path
    old = [f for d in top.parent.glob("result_before_*") if (f := d / path.relative_to(top)).is_file()]
    return max(old, key=lambda f: f.stat().st_mtime, default=path)


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, PermissionError):  # it is being written
        time.sleep(0.2)
        return json.loads(path.read_text(encoding="utf-8"))


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    for left in range(40, -1, -1):
        try:
            return os.replace(tmp, path)
        except PermissionError:  # Windows, while another thread or program reads the file
            if not left:
                raise
            time.sleep(0.05)


def picked_name(query: dict) -> str:
    name = Path(query.get("name") or "").name
    if not FILE_NAME.fullmatch(name) or name.startswith("."):
        raise ValueError("bad file name")
    return name


VIEWER = type("Viewer", (), {"__getattr__": lambda _, name: globals()[name]})()
AUTO, QUEUE = auto.Autopilot(VIEWER), changes.Queue(VIEWER)


GET_FILE = "to_get.json"  # <project>/to_get.json: what the person decided about the maker's CAD files that only a person can download
VENDOR = Path("input") / "vendor"
GET_KEY = re.compile(r"M\d{2}:[A-Za-z0-9_\-]{1,24}")
GET_LOCK = threading.Lock()  # to_get.json is written for the person and by the lookup of the download pages
FINDING: dict = {}  # project folder -> {product: "finding" or "failed"}: the lookup of its download page, in this run of the viewer
LOOKING: dict = {}  # project folder -> the products whose page is being read for the file itself (CADFILE)
FIND_MOST, LOOK_MOST, FIND_AT_ONCE = 40, 200, 2


def get_doc(root: Path) -> dict:
    try:
        doc = read_json(root / GET_FILE)
    except (OSError, ValueError):
        doc = {}
    doc = doc if isinstance(doc, dict) else {}
    return {"files": doc["files"] if isinstance(doc.get("files"), dict) else {}, "pages": doc["pages"] if isinstance(doc.get("pages"), dict) else {},
            "direct": doc["direct"] if isinstance(doc.get("direct"), dict) else {}, **{k: [x for x in doc.get(k) or [] if isinstance(x, str)]
                                                                                    if isinstance(doc.get(k), list) else [] for k in ("similar", "use", "sent")}}


def settle_get(root: Path, similar=(), use=(), sent=()) -> None:
    """The later word wins: a part the person now gives the maker's file for no longer keeps its drawn shape, and the other way round.
    A file given again for a part the CAD agent was told about goes to the agent again."""
    similar, use, sent = set(similar), set(use), set(sent)
    with GET_LOCK:
        doc = get_doc(root)
        doc["similar"] = sorted((set(doc["similar"]) | similar) - use)
        doc["use"] = sorted((set(doc["use"]) | use) - similar)
        doc["sent"] = sorted((set(doc["sent"]) | sent) - (use - sent))
        write_atomic(root / GET_FILE, json.dumps(doc, ensure_ascii=False, indent=1).encode("utf-8"))


def product_of(p: dict) -> str | None:
    """The bought product a part of a CAD record is a piece of, as the parts list rows them (flow/aflow.py bom_rows): the same maker and
    part number, or the same maker, product and component where there is no number."""
    word = lambda v: " ".join(str(v).lower().split()) if v is not None else ""  # noqa: E731
    n, product = word(p.get("part_number")), word(p.get("product"))
    return "|".join([word(p.get("maker")), n] if n else [word(p.get("maker")), product, str(p.get("component"))]) if n or product else None


def to_get(root: Path) -> dict:
    """The bought parts whose maker's CAD only a person can download (`get` in the record of the part), and what was decided about each:
    open, added (the person put the file into input/vendor/), queued (they said to use it), sent (the CAD agent was told to use it) or
    similar (the drawn shape stays). `group` names the product a part is a piece of: one file is for all of its pieces, in every module.
    `core`: a piece of the product moves with a motion of its module, so the maker's shape matters to what the module does.
    `page` says where its CAD is downloaded, with the address in `link`: on the maker's site ("maker"), by a 3Dfindit search ("3dfindit"),
    nowhere that was found ("none"); "finding" while it is looked up, "failed" when the lookup gave nothing, None before one. `unseen`:
    the site kept the agent out, so the address is what a search showed. `url` is the page the CAD agent noted for the part.
    `direct` is what reading the page of the maker gave (CADFILE.find): the address of the file itself, or the words of the button to press;
    None before it was read, {"state": "looking"} meanwhile. A page the CAD agent noted that is gone or does not name the product counts as
    none until the lookup finds a better one."""
    finding = dict(FINDING.get(str(root), {}))  # before the file: a lookup that ends in between is then still "finding", not a product without a page
    looking = set(LOOKING.get(str(root), ()))
    doc, out, core = get_doc(root), [], set()
    for m in read_json(root / "project.json").get("modules") or []:
        cad = m.get("cad") or {}
        if cad.get("status") != "done" or not cad.get("trace"):
            continue
        try:
            trace = read_json(inside(root, cad["trace"]))
            parts = trace.get("parts") or []
        except (OSError, ValueError, AttributeError):
            continue
        explain = trace.get("explain") if isinstance(trace.get("explain"), dict) else {}
        moving = {i for mo in explain.get("motions") or [] if isinstance(mo, dict) for i in mo.get("parts") or [] if isinstance(i, str)}
        for p in parts:
            get = p.get("get") if isinstance(p, dict) else None
            if not isinstance(get, dict) or not isinstance(p.get("id"), str) or not GET_KEY.fullmatch(f"{m.get('id')}:{p['id']}"):
                continue
            key, url = f"{m['id']}:{p['id']}", str(get.get("url") or "")
            group = product_of(p) or key
            core |= {group} if p["id"] in moving else set()
            file = doc["files"].get(group) or doc["files"].get(key)
            file = file if isinstance(file, str) and (root / VENDOR / file).is_file() else None
            url, maker, number = url if CADPAGE.address(url) else None, str(p.get("maker") or "")[:80], str(p.get("part_number") or "")[:120]
            read = doc["direct"].get(group)
            read = read if isinstance(read, dict) else {}
            page = doc["pages"].get(group)
            page = page if isinstance(page, dict) and page.get("at") in CADPAGE.AT else {}
            if url and get.get("at") in CADPAGE.AT[:2] and page.get("instead") != url:
                page = {} if read.get("of") == url and read.get("state") in ("gone", "far") else {"at": get["at"], "url": url}
            link = CADPAGE.address(page.get("url")) if page.get("at") == "maker" else None
            read = {"state": "looking"} if link and group in looking else read if link and read.get("of") == link else None
            out.append({"key": key, "module": m["id"], "part": p["id"], "name": str(p.get("name") or p["id"])[:120], "maker": maker,
                        "product": str(p.get("product") or p.get("part_number") or "")[:120], "number": number,
                        "group": group, "unit": str(p.get("piece_of") or p["id"])[:80], "url": url,
                        "page": page.get("at") or finding.get(group), "note": str(page.get("note") or "")[:200], "unseen": (read or {}).get("state") == "closed" or page.get("unseen") is True and (read or {}).get("state") != "file",
                        "link": CADPAGE.search_3d(maker, number or str(p.get("product") or "")[:120]) if page.get("at") == "3dfindit" else link, "direct": read,
                        "why": str(get.get("why") or "")[:300], "file": file,
                        "state": "sent" if key in doc["sent"] else "similar" if key in doc["similar"] else "open" if not file
                        else "queued" if key in doc["use"] else "added",
                        "late": (m.get("sim") or {}).get("status") not in (None, "idle")})
    told = {p["group"] for p in out if p["state"] in ("queued", "sent")}  # a product whose file the person said to use: a piece that comes later uses it too
    return {"parts": [dict(p, core=p["group"] in core, state="queued" if p["state"] == "added" and p["group"] in told else p["state"]) for p in out],
            "folder": VENDOR.as_posix()}


def find_pages(root: Path, groups: list, lang: str) -> dict:
    """Starts the lookup of where the CAD of these products is downloaded: an agent finds the page (CADPAGE.find, a few sessions side by
    side), and the page is read for the file itself (CADFILE.look). What they find goes into to_get.json; a product no page was found for
    is "failed" until it is asked for again."""
    state, reading, rows, pages = FINDING.setdefault(str(root), {}), LOOKING.setdefault(str(root), set()), {}, {}
    before = get_doc(root)["direct"]
    for p in to_get(root)["parts"]:
        if p["group"] not in groups:
            continue
        if p["page"] in (None, "failed") and len(rows) < FIND_MOST:
            rows.setdefault(p["group"], {"maker": p["maker"], "part_number": p["number"], "product": p["product"], "page": p["url"], "said": p["why"],
                                         "wrong": CADPAGE.WRONG.get((before.get(p["group"]) or {}).get("state"))})
        if p["page"] == "maker" and not p["direct"] and len(pages) < LOOK_MOST:
            pages.setdefault(p["group"], p)
    state.update({g: "finding" for g in rows})
    model, todo = str((read_json(root / "project.json") or {}).get("model") or "opus"), list(rows)

    def keep(kind: str, got: dict) -> None:
        with GET_LOCK:
            doc = get_doc(root)
            doc[kind].update(got)
            write_atomic(root / GET_FILE, json.dumps(doc, ensure_ascii=False, indent=1).encode("utf-8"))

    def look(found: dict) -> None:
        def done(g: str, got: dict) -> None:
            keep("direct", {g: {"of": found[g]["link"], **got}})
            reading.discard(g)
        try:
            CADFILE.look([{"id": g, "url": p["link"], "number": p["number"] or p["product"]} for g, p in found.items()], done)
        finally:
            reading.difference_update(found)

    def one(chunk: list) -> None:
        ids = {f"p{i}": g for i, g in enumerate(chunk, 1)}
        try:
            out = CADPAGE.find([{"id": i, **rows[g]} for i, g in ids.items()], model, lang)
            got = out["pages"]
            for i, page in got.items():
                was = rows[ids[i]]
                if page["at"] == "none" and was["wrong"] == CADPAGE.WRONG["far"]:  # nothing nearer: the page of the CAD agent stays
                    page.update(at="maker", url=was["page"])
                page["instead"] = was["page"]
            keep("pages", {ids[i]: page for i, page in got.items()})
            (root / "logs").mkdir(exist_ok=True)
            with open(root / "logs" / "cad_pages.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"time": datetime.now().isoformat(timespec="seconds"), "products": chunk, "found": {ids[i]: x["at"] for i, x in got.items()},
                                    "model": model, "cost_usd": out["cost_usd"], "error": out["error"]}, ensure_ascii=False) + "\n")
        except (OSError, ValueError):
            got = {}
        found = {p["group"]: p for p in to_get(root)["parts"] if p["group"] in chunk and p["page"] == "maker" and not p["direct"]}
        reading.update(found)  # before the page counts as found: nobody else starts to read it
        for i, g in ids.items():
            state.pop(g) if i in got else state.update({g: "failed"})
        look(found)

    def work() -> None:
        with ThreadPoolExecutor(FIND_AT_ONCE) as pool:
            list(pool.map(one, [todo[i:i + CADPAGE.CHUNK] for i in range(0, len(todo), CADPAGE.CHUNK)]))
    reading.update(pages)
    for go in ((work, ()) if todo else None, (look, (pages,)) if pages else None):
        if go:
            threading.Thread(target=go[0], args=go[1], daemon=True).start()
    return to_get(root)


GOT = (".step", ".stp", ".zip")  # what a maker's download is: a STEP file, or a zip with one inside


def new_downloads(since: float) -> dict:
    """The files in the person's Downloads folder that can be a maker's CAD and came after `since` (a `now` this gave before). A file a
    browser is still writing has another ending, so it is not among them."""
    now, files = time.time(), []
    try:
        for f in downloads().iterdir() if since else []:
            at = max(f.stat().st_mtime, f.stat().st_ctime) if f.suffix.lower() in GOT and f.is_file() else 0
            if at >= since and FILE_NAME.fullmatch(f.name):
                files.append({"name": f.name, "at": at})
        folder = str(downloads()) if downloads().is_dir() else None
    except OSError:
        folder = None
    return {"folder": folder, "now": now, "files": sorted(files, key=lambda x: x["at"])}


def step_of(name: str, data: bytes, said: tuple = ()) -> tuple[str, bytes]:
    """The STEP file of a maker's download: the file itself, or the STEP file of a zip: its only one, or the one whose name
    carries the most of the part number or the name of the product (`said`)."""
    if name.lower().endswith(".zip"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                inner = [i for i in z.infolist() if i.filename.lower().endswith(GOT[:2]) and not i.is_dir()]
                fits = [max((CADFILE.fit(x, i.filename) for x in said), default=0) for i in inner]
                if len(inner) > 1 and max(fits) > 0 and fits.count(max(fits)) == 1:
                    inner = [inner[fits.index(max(fits))]]
                if len(inner) != 1:
                    raise ValueError(f"{name} holds {len(inner)} STEP files: add the one of this part" + "".join(f"\n{i.filename}" for i in inner[:12]))
                name, data = Path(inner[0].filename).name, z.open(inner[0]).read(MAX_UPLOAD + 1)
        except (zipfile.BadZipFile, RuntimeError):
            raise ValueError(f"{name} cannot be opened as a zip") from None
    if not name.lower().endswith(GOT[:2]) or not FILE_NAME.fullmatch(name) or len(data) > MAX_UPLOAD:
        raise ValueError(f"a STEP file of at most {MAX_UPLOAD // 1024 ** 2} MB is needed")
    return name, data


def default_parallel() -> int:
    L = flow_live()
    machine_n = L.default_parallel() if L else 6
    try:
        return max(1, int(read_json(CFG.runner.with_name("paths.json")).get("parallel") or machine_n))
    except (OSError, ValueError, AttributeError):
        return machine_n


def is_example(d: Path) -> bool:
    return d.resolve() == (UI.parent / "projects" / "example").resolve()


def received(d: Path) -> dict | None:
    """What a project that came in a .shape file says of itself; such a project is for looking only."""
    f = d / BUNDLE.RECEIVED
    if not f.is_file():
        return None
    try:
        said = read_json(f)
    except (OSError, ValueError):
        said = {}
    return {**{k: str(said.get(k) or "") for k in ("file", "title", "summary", "opened")}, "not_opened": [str(x) for x in said.get("not_opened") or []][:50]}


def downloads() -> Path:
    return Path.home() / "Downloads"


def placeholders_of(root: Path, private: list | None) -> dict:
    """For the save: a placeholder drawn by an agent session for each part that stays on this computer, where the file it came from is and
    how that sits in the part; a part whose drawing fails gets None and its box stands in. {"map": for BUNDLE.pack, "error": of the drawing}."""
    chosen = BUNDLE.chosen_of(BUNDLE.project_parts(root), private)
    held = PLACEHOLDER.parts_list(root, chosen)
    if not held:
        return {"map": None, "error": None}
    got = PLACEHOLDER.draw(held, str((read_json(root / "project.json") or {}).get("model") or "opus"))
    out, cache = {}, {}
    for p in chosen:
        key = f"{p['module']}/{p['model']}/{p['part']}"
        if key in got["meshes"]:
            where = PLACEHOLDER.placement(root, p, cache) or {}
            out[(p["module"], p["model"], p["part"])] = {"mesh": got["meshes"][key], **{k: where.get(k) for k in ("file", "sha256", "transform")}}
    return {"map": out, "error": got["error"]}


def list_projects() -> list[dict]:
    out = []
    for d in sorted(CFG.projects.iterdir()) if CFG.projects.is_dir() else []:
        index = d / "project.json"
        if not d.is_dir() or not NAME.fullmatch(d.name) or not index.exists():
            continue
        row = {"name": d.name, **({"example": True} if is_example(d) else {}), **({"received": True} if received(d) else {})}
        try:
            doc = read_json(index)
            row.update(todo=bool(doc.get("todo")), **({"title": doc["title"]} if doc.get("title") else {}))
        except (OSError, ValueError, AttributeError):
            pass
        out.append(row)
    return out


def estimate() -> dict:
    """What the steps took in the finished projects of this computer: the median time and cost of the concept, of one module's CAD
    and simulation model, and of the system, with how many projects and modules it comes from. What none of them has comes from the
    example in this copy of SHAPE (`example`)."""
    example = UI.parent / "projects" / "example"
    seen: dict = {k: {"s": [], "usd": []} for k in ("concept", "cad", "sim", "system")}
    used, counts = 0, {"cad": [], "sim": []}
    for d in CFG.projects.iterdir() if CFG.projects.is_dir() else []:
        doc = read_json(d / "project.json") if NAME.fullmatch(d.name) and (d / "project.json").is_file() else None
        if not isinstance(doc, dict) or received(d) or is_example(d):
            continue
        before = sum(len(v["s"]) for v in seen.values())
        stages = doc.get("stages") or {}
        for k in ("concept", "system"):
            st = stages.get(k) or {}
            if st.get("status") == "done" and st.get("seconds"):
                seen[k]["s"].append(st["seconds"])
                if st.get("cost_usd"):
                    seen[k]["usd"].append(st["cost_usd"])
        for m in doc.get("modules") or []:
            for k in ("cad", "sim"):
                st = m.get(k) or {}
                if st.get("status") == "done" and st.get("seconds"):
                    seen[k]["s"].append(st["seconds"])
                    if st.get("cost_usd"):
                        seen[k]["usd"].append(st["cost_usd"])
        if sum(len(v["s"]) for v in seen.values()) > before:
            used += 1
            mods = doc.get("modules") or []
            counts["cad"].append(sum(1 for m in mods if m.get("needs_cad")))
            counts["sim"].append(len(mods))
    mid = lambda v: sorted(v)[len(v) // 2] if v else None  # noqa: E731
    steps = {k: {"seconds": mid(v["s"]), "cost_usd": mid(v["usd"]), "n": len(v["s"])} for k, v in seen.items()}
    doc = read_json(example / "project.json") if (example / "project.json").is_file() else {}
    mods = doc.get("modules") or []
    for k, step in steps.items():
        if step["seconds"]:
            continue
        rows = [m.get(k) or {} for m in mods if k == "sim" or m.get("needs_cad")] if k in ("cad", "sim") else [(doc.get("stages") or {}).get(k) or {}]
        rows = [r for r in rows if r.get("status") == "done" and r.get("seconds")]
        if rows:
            steps[k] = {"seconds": mid([r["seconds"] for r in rows]), "cost_usd": mid([r["cost_usd"] for r in rows if r.get("cost_usd")]), "n": len(rows), "example": True}
    typical = {k: mid(v) for k, v in counts.items()}
    if not used and mods:
        typical = {"cad": sum(1 for m in mods if m.get("needs_cad")), "sim": len(mods)}
    return {"projects": used, "parallel": default_parallel(), "modules": typical, "steps": steps}


def find_parts(words: str) -> list[dict]:
    """Lines of the CAD library's list that hold every word asked for: the catalog of whole devices first, then single parts."""
    keys = [w for w in re.split(r"[\s,]+", words.lower()) if len(w) > 1][:6]
    index = LIBRARY / "LIBRARY.md"
    if not keys or not index.is_file():
        return []
    out = []
    for line in index.read_text(encoding="utf-8", errors="replace").splitlines():
        cells = [c.strip() for c in line.split(" | ")]
        if len(cells) < 4 or not any(c.endswith((".step", ".stp")) for c in cells) or not all(k in line.lower() for k in keys):
            continue
        path = next(c for c in cells if c.endswith((".step", ".stp")))
        if any(r["path"] == path for r in out):
            continue
        name, what = (cells[0], cells[1]) if cells[2] == path else (Path(path).stem.replace("_", " "), cells[1])
        size = next((c for c in cells if re.fullmatch(r"[\d.]+ x [\d.]+ x [\d.]+", c)), "")
        out.append({"name": name, "what": what, "path": path, "size_mm": size})
        if len(out) >= 12:
            break
    return out


def list_robots() -> list[dict]:
    out, every = [], {}
    for f in sorted((CFG.runner.parent.parent / "robots").glob("*/robot.json")):
        r = read_json(f) or {}
        if r.get("listed") is False:
            continue
        files = r.get("files") or {}
        every[r.get("id") or f.parent.name] = {**r, "share": BUNDLE.why_private(r) is None}
        out.append({"id": r.get("id") or f.parent.name, "maker": r.get("maker"), "model": r.get("model"), "kind": r.get("kind") or "arm",
                    **{k: r.get(k) for k in ("dof", "reach_mm", "payload_kg", "size_mm")},
                    "gripper": next((t.get("name") for t in r.get("tools") or []), None),
                    "motion": bool(r.get("kinematics")), "isaac": bool(files.get("usd")), "share": BUNDLE.why_private(r) is None})
    for f in sorted((CFG.runner.parent.parent / "robots" / "_tools").glob("*.json")):
        t = read_json(f) or {}
        x = t.get("tool")
        if f.name.endswith(".boxes.json") or not isinstance(x, dict) or t.get("listed") is False:
            continue
        out.append({"id": t.get("id") or f.stem, "maker": t.get("maker"), "model": x.get("name"), "kind": "gripper",
                    **{k: x.get(k) for k in ("type", "opening_mm", "grip_force_n", "payload_kg")},
                    "motion": bool(t.get("kinematics")), "isaac": not t.get("replay_only"), "replay_only": t.get("replay_only")})
    for r in out:
        if r["kind"] == "arm" and not r["motion"]:
            r["like"] = concept_tool().alike(every, r["id"])
    return out


@functools.cache
def concept_tool():
    spec = importlib.util.spec_from_file_location("shape_concept", CFG.runner.parent.parent / "1_concept" / "concept.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def add_arm(name: str, data: bytes, maker: str, model: str) -> str:
    """A robot arm of the person's own joins the list: its URDF, or a zip with one URDF and its meshes. Returns its id."""
    tool, maker, model = CFG.runner.parent.parent / "robots" / "add_robot.py", maker.strip(), model.strip()
    rid = re.sub(r"[^a-z0-9]+", "_", f"{maker} {model}".lower()).strip("_")
    if not maker or not model or not rid or len(rid) > 80:
        raise ValueError("Enter the arm's maker and model in English letters and numbers.")
    if (tool.parent / rid).exists():
        raise ValueError(f"{maker} {model} is in the list already ({rid}).")
    with tempfile.TemporaryDirectory(prefix="shape_arm_") as tmp:
        top = Path(tmp).resolve()
        if name.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    if sum(i.file_size for i in z.infolist()) > 5 * MAX_UPLOAD:
                        raise ValueError(f"{name} is too large when it is opened.")
                    z.extractall(top)
            except (zipfile.BadZipFile, RuntimeError):
                raise ValueError(f"{name} cannot be opened as a zip") from None
        else:
            (top / name).write_bytes(data)
        found = next((x for end in ("*.urdf", "*.urdf.xacro", "*.xacro") if (x := sorted(top.rglob(end)))), [])
        if len(found) != 1:
            raise ValueError(f"{name} has {len(found) or 'no'} URDF files" + (f" ({', '.join(x.name for x in found[:6])})" if found else "") + ". Upload a ZIP with one URDF and its meshes.")
        try:
            done = subprocess.run([CFG.python, str(tool), "new", rid, "--urdf", str(found[0]), "--top", str(top), "--maker", maker, "--model", model,
                                   "--gripper", "robotiq_2f85"], capture_output=True, timeout=600, **POPEN)
            if "has no links" in done.stdout + done.stderr:
                raise ValueError(f"{found[0].name} describes no arm by itself. Upload the URDF of the whole arm.")
            said = (done.stdout.strip().splitlines() or done.stderr.strip().splitlines()[-1:] or ["the URDF could not be read"])[0]
        except subprocess.TimeoutExpired:
            said = "reading the URDF took more than 10 minutes"
    made = (read_json(tool.parent / rid / "robot.json") or {}).get("kinematics")
    if not made or made.get("meshes") and not (tool.parent / rid / "boxes.json").is_file():
        fault = said
    elif not made.get("meshes"):
        fault = "The ZIP lacks mesh files listed in the URDF. Upload a ZIP with the URDF and all its meshes."
    else:
        return rid
    shutil.rmtree(tool.parent / rid, ignore_errors=True)
    raise ValueError(f"Could not add the arm. {fault}")


def remove_project(root: Path) -> str:
    if root.is_junction() or root.is_symlink():  # a link to a project that is kept elsewhere: the link goes, the project stays where it is
        os.unlink(root)
        return str(root)
    dest = CFG.projects / "_deleted" / f"{root.name}_{datetime.now():%Y%m%d_%H%M%S}"
    dest.parent.mkdir(exist_ok=True)
    os.rename(root, dest)
    stack = [dest]
    while stack:
        try:
            with os.scandir(stack.pop()) as entries:
                for e in entries:
                    if e.is_junction() or e.is_symlink():
                        if e.is_dir():
                            os.unlink(e.path)
                    elif e.is_dir():
                        stack.append(e.path)
        except OSError:
            pass
    return str(dest)


def folder_for(title: str) -> str:
    """A folder name of letters and digits for a project with this title, one that no folder has."""
    base = "_".join(re.findall(r"[A-Za-z0-9]+", title))[:56]
    base = base if re.search(r"[A-Za-z]", base) else "project" + (f"_{base}" if base else "")
    return next(n for n in (base, *(f"{base}_{i}" for i in range(2, 9999))) if not (CFG.projects / n).exists())


def new_project(data: dict) -> dict:
    title = " ".join(str(data.get("name") or "").split())
    if not title or len(title) > 80 or not title.isprintable():
        raise ValueError("Give the project a name of 1 to 80 characters.")
    plain = NAME.fullmatch(title)
    if not plain and any(p.get("title") == title for p in list_projects()):
        raise ValueError("a project of this name exists")
    root = project_dir(title if plain else folder_for(title))
    model, entry, goal = data.get("model"), data.get("entry") or "workflow", data.get("goal")
    if root.exists():
        raise ValueError("a project of this name exists")
    if not flow_models().valid(model) or entry not in ENTRIES or goal not in (None, "build", "twin"):
        raise ValueError("bad model, entry or goal")
    cmd = [CFG.python, str(CFG.runner), "new", str(root), "--model", model] + (["--goal", goal] if goal else []) + ([] if plain else [f"--title={title}"])
    if ENTRIES[entry]:
        picked = [inside(CFG.incoming, Path(str(n)).name) for n in data.get("files") or [data.get("file") or "-"]]
        module, text = str(data.get("module_name") or ""), str(data.get("text") or "").strip()
        if text and entry == "photos":
            raise ValueError("photos and a description cannot be given together yet")
        if text:
            write_atomic(CFG.incoming / "description.txt", text.encode("utf-8"))
            picked = [CFG.incoming / "description.txt"] if entry == "description" else picked
        if not picked or not all(f.is_file() for f in picked) or not NAME.fullmatch(module):
            raise ValueError("a file and a module name are needed")
        cmd += [ENTRIES[entry]] + [str(f) for f in picked]
        cmd += ["--name", module]
    done = subprocess.run(cmd + ["--json"], capture_output=True, timeout=120, **POPEN)
    if done.returncode != 0 or not (root / "project.json").is_file():
        raise ValueError((done.stdout + done.stderr).strip()[-600:] or "the flow did not make the project")
    return {"name": root.name}


def list_library(root: Path | None = None) -> list[dict]:
    out, root = [], root or CFG.library
    for d in sorted(root.iterdir()) if root.is_dir() else []:
        try:
            item = read_json(d / "item.json") if NAME.fullmatch(d.name) else None
        except (OSError, ValueError):
            item = None
        if isinstance(item, dict) and (d / f"{d.name}.step").is_file():
            out.append({**item, "id": d.name, "picture": (d / "picture.png").is_file(), "path": library_path(d)})
    return sorted(out, key=lambda x: str(x.get("saved") or ""), reverse=True)


def sign_item(name: str, data: dict) -> dict:
    path = CFG.library / name / "item.json"
    item = read_json(path)
    item.update({"by": " ".join(str(data.get("by") or "").split())[:40], "email": str(data.get("email") or "").strip()[:120],
                 "share": bool(data.get("share"))})
    write_atomic(path, json.dumps(item, ensure_ascii=False, indent=1).encode("utf-8"))
    return {"mine": list_library()}


def library_path(folder: Path) -> str | None:
    step = folder / f"{folder.name}.step"
    return step.relative_to(LIBRARY.resolve()).as_posix() if step.resolve().is_relative_to(LIBRARY.resolve()) else None


def new_item(name: str, fallback: str) -> Path:
    base = re.sub(r"[^A-Za-z0-9_\-]+", "_", name).strip("_-")[:48] or fallback
    return CFG.library / next(b for b in (base if i == 0 else f"{base}_{i + 1}" for i in range(999)) if not (CFG.library / b).exists())


def make_item(folder: Path, step: Path, opts: list[str], meta: dict) -> dict:
    done = subprocess.run([CFG.python, str(UI / "library_part.py"), str(step), str(folder), *opts], capture_output=True, timeout=900, **POPEN)
    if done.returncode or not (folder / f"{folder.name}.step").is_file():
        shutil.rmtree(folder, ignore_errors=True)
        raise ValueError((done.stdout + done.stderr).strip()[-600:] or "the parts were not saved")
    meta["saved"] = datetime.now().astimezone().isoformat(timespec="seconds")
    write_atomic(folder / "item.json", json.dumps(meta, ensure_ascii=False, indent=1).encode("utf-8"))
    return {**meta, "id": folder.name, "picture": (folder / "picture.png").is_file(), "path": library_path(folder)}


def upload_item(name: str, data: bytes) -> dict:
    if not name.lower().endswith((".step", ".stp")) or not data:
        raise ValueError("a STEP file is needed")
    write_atomic(CFG.incoming / name, data)
    label = " ".join(re.sub(r"\.(step|stp)$", "", name, flags=re.I).replace("_", " ").split())[:80]
    return make_item(new_item(label, "part"), CFG.incoming / name, ["--as-is"], {"name": label, "use": "", "parts": None, "from": {"file": name}})


def save_part(root: Path, data: dict) -> dict:
    mid, parts, name = str(data.get("module") or ""), data.get("parts") or [], " ".join(str(data.get("name") or "").split())[:80]
    m = next((x for x in read_json(root / "project.json").get("modules") or [] if x.get("id") == mid), None)
    if not m or (m.get("sim") or {}).get("status") != "done" or not (m.get("cad") or {}).get("step"):
        raise ValueError("pick a module whose simulation is done")
    if not name or not isinstance(parts, list) or not all(isinstance(x, str) and x.strip() for x in parts):
        raise ValueError("give a name and the parts")
    meta = {"name": name, "use": " ".join(str(data.get("use") or "").split())[:160], "parts": parts or None,
            "from": {"project": root.name, "module": mid, "module_name": m.get("name"), "step": m["cad"]["step"]}}
    return make_item(new_item(name, mid), inside(root, m["cad"]["step"]), ["--only", *parts] if parts else [], meta)


def open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def extensions_of(root: Path) -> dict:
    """The extensions installed on this machine and which are on in the project; empty, and nothing of them on the page, while there is none."""
    X = beside("extensions")
    rows, errors = X.listed() if X else ([], [])
    on = X.on(root) if rows else []
    return {"extensions": {"rows": [{**{k: x[k] for k in ("id", "name", "title", "version", "stages")}, "on": x["id"] in on, "ready": X.ready(x)} for x in rows], "errors": errors}} if rows or errors else {}


def agents(again: bool) -> dict:
    """The models to choose from, each with the extensions that come on in a new project on it."""
    doc, X = flow_models().listing(force=again), beside("extensions")
    rows = [x for x in X.listed()[0] if x["models"]] if X else []
    for m in doc["models"]:
        if own := [{"name": x["name"], "stages": x["stages"], "ready": X.ready(x)} for x in rows if X.fits(x, m["id"])]:
            m["with"] = own
    return doc


def conditions(root: Path, x: dict) -> list[dict]:
    """What an extension needs, one row each: `ok` (None when it cannot be told), what is there now, and `how` to get it."""
    X, now, needs, name = beside("extensions"), agent_of(root)["id"], x["needs"], {m["id"]: m["name"] for m in flow_models().listing()["models"]}
    rows = [{"key": "agent", "text": f"Agent: {', '.join(name.get(m, m) for m in x['models'])} or later", "ok": X.fits(x, now), "now": name.get(now, now)}]
    number = lambda s: [int(n) for n in re.findall(r"\d+", s or "")[:3]]  # noqa: E731
    if needs.get("claude"):
        got = agent_program("claude")
        plan, there = got.get("plan"), got.get("version")
        rows.append({"key": "claude", "text": f"Claude Code {needs['claude']} or later, logged in", "now": "not logged in" if got.get("need") == "login" else there or "not found",
                     "ok": got.get("need") is None and number(there) >= number(needs["claude"]) if got else None, "how": got.get("how") or ["claude update"]})
        rows.append({"key": "plan", "text": f"Claude plan: {', '.join(p.capitalize() for p in needs['plans'])}", "ok": plan in needs["plans"] if plan else None, "now": plan and plan.capitalize()})
    if needs.get("node"):
        node = shutil.which("node")
        there = subprocess.run([node, "--version"], capture_output=True, timeout=60, **POPEN).stdout.strip() if node else ""
        rows.append({"key": "node", "text": f"Node.js {needs['node']} or later", "ok": number(there) >= [needs["node"]], "now": there or "not found", "how": ["https://nodejs.org"]})
    return rows


def set_up(root: Path, ext: str) -> dict:
    """Opens the person's own Claude Code in a window of its own on the setup of an extension; elsewhere than on Windows the page shows the command."""
    X = beside("extensions")
    x = next((x for x in X.listed()[0] if x["id"] == ext and x["setup"]), None)
    if not x:
        raise ValueError("This extension has no setup.")
    if any(r["ok"] is False for r in conditions(root, x)):
        raise ValueError(f"{x['name']} works only when all of these are met.")
    cmd, home = X.setup(x, str(beside("paths", True).CFG["claude_bin"]), CFG.python), X.HOME / ext
    if os.name == "nt":
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("CLAUDE")}
        subprocess.Popen(cmd, cwd=home, env=env, creationflags=subprocess.CREATE_NEW_CONSOLE)
    return {"opened": os.name == "nt", "how": [f'cd "{home.as_posix()}"', f'claude --model {cmd[2]} "{cmd[-1]}"']}


def fresh_status(root: Path) -> None:
    if CFG.runner.is_file():
        try:
            subprocess.run([CFG.python, str(CFG.runner), str(root), "status", "--json"], capture_output=True, timeout=60, **POPEN)
        except (OSError, subprocess.TimeoutExpired):
            pass


def split_input(text: str) -> tuple[str, dict, dict]:
    lines = text.splitlines()
    level = "##" if any(x.startswith("## ") for x in lines) else "#"
    title, key, fields, heads = "", "workflow", {k: [] for k, _, _ in SECTIONS}, {}
    for line in lines:
        m = re.fullmatch(r"(#+)\s+(.+?)\s*", line)
        if m and m.group(1) == "#" and level == "##" and not title:
            title = line
            continue
        hit = next((k for k, word, _ in SECTIONS[1:] + SECTIONS[:1] if m and word in m.group(2).lower()), None)
        if m and m.group(1) == level and hit:
            key, heads[hit] = hit, line
            continue
        fields[key].append(line)
    return title, {k: "\n".join(v).strip() for k, v in fields.items()}, heads


def read_input(root: Path) -> dict:
    f = root / "input" / "workflow.md"
    fields = split_input(f.read_text(encoding="utf-8") if f.exists() else "")[1]
    files = sorted(p.name for p in (root / "input" / "files").iterdir()) if (root / "input" / "files").is_dir() else []
    mine = sorted(p.name for p in (root / "input" / "robots").iterdir()) if (root / "input" / "robots").is_dir() else []
    return {"fields": fields, "files": files, "robots": read_json(root / "input" / "robots.json") if (root / "input" / "robots.json").is_file() else None, "robot_files": mine,
            "layout": read_json(root / "input" / "layout.json") if (root / "input" / "layout.json").is_file() else None}


def write_robots(root: Path, data) -> None:
    """input/robots.json: the robot arm, mobile robot and gripper the person chose before the concept."""
    rows = list_robots()
    ids = {r["id"]: r["kind"] for r in rows}
    d = data if isinstance(data, dict) else {}
    arm, mobile, grip, own = d.get("arm") or "auto", d.get("mobile") or "none", d.get("gripper") or "default", d.get("own")
    if arm not in ("auto", "none") and ids.get(arm) != "arm":
        raise ValueError("arm is auto, none or a robot arm of the list")
    if still := next((r for r in rows if r["id"] == arm and not r["motion"]), None):
        raise ValueError(f"{still['model']} has no motion data and would stand still in the simulation. Choose one that moves, such as {', '.join(still['like'])}, or add its URDF.")
    if mobile not in ("auto", "none") and ids.get(mobile) != "mobile":
        raise ValueError("mobile is auto, none or a mobile robot of the list")
    if grip not in ("auto", "default", "own") and ids.get(grip) != "gripper":
        raise ValueError("gripper is auto, default, own or a gripper of the list")
    out = {"arm": arm, "mobile": mobile, "gripper": grip}
    if grip == "own":
        own = own if isinstance(own, dict) else {}
        have = {p.name for p in (root / "input" / "robots").iterdir()} if (root / "input" / "robots").is_dir() else set()
        files = {k: own.get(k) or None for k in ("step", "urdf")}
        if any(v and v not in have for v in files.values()):
            raise ValueError("send the gripper's files first")
        if not str(own.get("name") or "").strip() or not (files["step"] or files["urdf"] or str(own.get("text") or "").strip()):
            raise ValueError("A custom gripper needs a name and a STEP file, a URDF, or a description.")
        out["own"] = {"name": str(own["name"]).strip(), **files, "text": str(own.get("text") or "").strip() or None}
    write_atomic(root / "input" / "robots.json", (json.dumps(out, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


def wiring(root: Path, tick: dict | None = None) -> dict:
    """The rows of the wiring and safety page (flow/wiring.py); `tick` {id, on} marks one as looked at by the person."""
    tool = beside("wiring", True)
    got = tool.rows(root) or {}
    if tick:
        f, row = root / "concept" / "looked.json", next((r for k in ("lines", "safeguards", "notes") for r in got.get(k) or [] if r["id"] == tick.get("id")), None)
        if not row:
            raise ValueError("This row is not in the design any more. Open the page again.")
        seen = read_json(f) if f.is_file() else {}
        seen.pop(row["id"], None)
        if tick.get("on"):
            seen[row["id"]] = {"sign": row["sign"], "at": datetime.now().astimezone().isoformat(timespec="seconds")}
        write_atomic(f, (json.dumps(seen, indent=1) + "\n").encode("utf-8"))
        got = tool.rows(root)
    return got


def write_layout(root: Path, data) -> None:
    """input/layout.json: the equipment the person placed before the concept (metres, degrees; the points of a device from its own centre)."""
    f = root / "input" / "layout.json"
    if data is None:
        f.unlink(missing_ok=True)
        return

    def number(v, low=-1000.0, high=1000.0):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
            raise ValueError("Give sizes and places as numbers, in metres.")
        return round(float(v), 4)

    def size(v):
        if not isinstance(v, list) or len(v) != 3:
            raise ValueError("Give the width, the depth and the height.")
        return [number(v[0], 0.001), number(v[1], 0.001)]
    arms, files, out = {r["id"]: r for r in list_robots() if r["kind"] == "arm"}, {x.name for x in (root / "input" / "files").glob("*")}, []
    space = size((data.get("space") or {}).get("size_m")) + [None if data["space"]["size_m"][2] is None else number(data["space"]["size_m"][2], 0.001)]
    for x in data.get("devices") or []:
        at, robot, file = x.get("place") or {}, x.get("robot") or None, x.get("file") or None
        if not re.fullmatch(r"D\d{2}", str(x.get("id"))) or x["id"] in {y["id"] for y in out} or not str(x.get("name") or "").strip():
            raise ValueError("Each device needs a name.")
        if robot and not (arms.get(robot) or {}).get("motion"):
            raise ValueError("Choose a robot arm of the list that has motion data.")
        if file and file not in files:
            raise ValueError(f"Add the file {file} first.")
        out.append({"id": x["id"], "name": " ".join(str(x["name"]).split())[:80], "size_m": size(x.get("size_m")) + [number(x["size_m"][2], 0.001)],
                    "place": {"x": number(at.get("x")), "y": number(at.get("y")), "yaw_deg": number(at.get("yaw_deg") or 0) % 360},
                    "points": [{k: number(p.get(k)) for k in "xy"} for p in x.get("points") or []], "file": file, "robot": robot})
    write_atomic(f, (json.dumps({"space": {"size_m": space}, "devices": out}, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


def size_of_step(path: Path) -> list[float]:
    """The box of a STEP file in metres: width, depth, height."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "parts.json"
        subprocess.run([CFG.python, "-I", str(CFG.runner.parent.parent / "2_cad" / "cadkit.py"), "listed", str(path), str(out)], capture_output=True, timeout=600, **POPEN)
        rows = read_json(out) if out.is_file() else []
    if not rows:
        raise ValueError("SHAPE could not read a size from this file. Enter the size instead.")
    return [round((max(r["box_mm"][k + 3] for r in rows) - min(r["box_mm"][k] for r in rows)) / 1000, 4) for k in range(3)]


def write_input(root: Path, fields: dict) -> None:
    f = root / "input" / "workflow.md"
    title, _, heads = split_input(f.read_text(encoding="utf-8") if f.exists() else "")
    one = any(h.startswith("# ") for h in heads.values())
    parts = ["" if one else title or (f"# Workflow input: {read_json(root / 'project.json').get('title') or root.name}" if not heads else "")]
    for key, _, heading in SECTIONS:
        text = str(fields.get(key) or "").strip()
        if text or key not in ("parts", "optional"):
            parts.append(f"{heads.get(key, heading[one:])}\n\n{text}".rstrip())
    write_atomic(f, ("\n\n".join(p for p in parts if p) + "\n").encode("utf-8"))
    (root / "input" / "files").mkdir(parents=True, exist_ok=True)


def write_fix(root: Path, module: str, items) -> Path:
    cad = next((m.get("cad") or {} for m in read_json(root / "project.json").get("modules") or [] if m.get("id") == module), {})
    if not cad.get("trace"):
        raise ValueError("this module has no CAD to fix")
    rows = [{k: str(it.get(k) or "").strip() for k in ("caution", "part", "check", "how") if k == "how" or it.get(k)}
            for it in (items if isinstance(items, list) else []) if isinstance(it, dict)]
    if not rows or any(len(r) != 2 or ("part" in r and not r["how"]) for r in rows):
        raise ValueError("each item names one caution, one part or one finding of the check, and a part needs a text")
    path = inside(root, cad["trace"]).with_name("fix_request.json")
    write_atomic(path, json.dumps({"items": rows}, ensure_ascii=False, indent=1).encode("utf-8"))
    return path


EDIT_KEYS = ("accept", "verify", "rationale", "assumptions", "source", "parent", "binding")


def places_of(rows) -> list[dict]:
    """Where the person put modules on the layout: metres and degrees."""
    out = [{"id": str(x.get("id")), **{k: float(x[k]) for k in ("x", "y", "yaw_deg") if isinstance(x.get(k), (int, float))}} for x in rows or [] if isinstance(x, dict)]
    if not out or not all(re.fullmatch(r"M\d{2}", x["id"]) and {"x", "y"} <= set(x) and all(abs(v) < 1000 for k, v in x.items() if k != "id") for x in out):
        raise ValueError("Give x and y of the module as numbers.")
    return out


TRIAL: dict = {}


def try_places(root: Path, data: dict) -> dict:
    """The design with modules at other places, checked anew and not written. A newer trial ends the one before."""
    places, last = places_of(data.get("places")), TRIAL.get("proc")
    if last and last.poll() is None:
        TRIAL["proc"] = None
        subprocess.run(["taskkill", "/PID", str(last.pid), "/T", "/F"], capture_output=True) if os.name == "nt" else last.kill()
    proc = TRIAL["proc"] = subprocess.Popen([CFG.python, str(CFG.runner.parent.parent / "1_concept" / "concept.py"), "move", str(root / "concept" / "design.json"),
                                             *([] if data.get("paths") else ["quick"])], stdout=subprocess.PIPE, stderr=subprocess.PIPE, **(POPEN | {"stdin": subprocess.PIPE}))
    said = proc.communicate(json.dumps(places), timeout=600)[0].strip().splitlines()
    got = json.loads(said[-1]) if said and said[-1].startswith("{") else {"error": "the places could not be checked"}
    if got.get("error"):
        raise ValueError(got["error"])
    return got


def write_edit(root: Path, edit) -> Path:
    rows = []
    if isinstance(edit, dict) and edit.get("places"):
        path = root / "concept" / "edit_request.json"
        write_atomic(path, json.dumps({"places": places_of(edit["places"])}, indent=1).encode("utf-8"))
        return path
    for it in (edit.get("requirements") if isinstance(edit, dict) else None) or []:
        if not isinstance(it, dict) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_\-]{0,31}", str(it.get("id") or "")):
            raise ValueError("each change names one requirement by its id")
        row = {"id": str(it["id"]), **{k: it[k] for k in EDIT_KEYS if k in it}}
        if len(row) == 1 or set(it) - set(row):
            raise ValueError("a change holds the id and at least one of: " + ", ".join(EDIT_KEYS))
        rows.append(row)
    if not rows:
        raise ValueError("nothing to change")
    path = root / "concept" / "edit_request.json"
    if not path.parent.is_dir():
        raise ValueError("this project has no concept yet")
    write_atomic(path, json.dumps({"requirements": rows}, ensure_ascii=False, indent=1).encode("utf-8"))
    return path


def write_answers(root: Path, files: dict) -> dict:
    written = {}
    for rel, rows in files.items():
        path = inside(root, rel)
        doc = read_json(path)
        if not str(doc.get("schema", "")).startswith("rigid_interview"):
            raise ValueError(f"{rel} is not a questionnaire")
        by_id = {q.get("id"): q for q in doc.get("questions") or []}
        for row in rows:
            q = by_id.get(row.get("id"))
            if q is None:
                raise ValueError(f"{rel} has no question {row.get('id')}")
            q["answer"], q["text"] = row.get("answer", ""), str(row.get("text") or "")
            if "seen" in row:
                q["seen"] = bool(row["seen"])
            if row.get("answered_by") in ("person", "proposal"):
                q["answered_by"] = row["answered_by"]
        write_atomic(path, json.dumps(doc, ensure_ascii=False, indent=1).encode("utf-8"))
        written[rel] = len(rows)
    return written


class Handler(BaseHTTPRequestHandler):
    server_version = "shape-ui"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        pass

    def local(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        origin = self.headers.get("Origin")
        return host in ("127.0.0.1", "localhost") and (origin is None or urlsplit(origin).hostname in ("127.0.0.1", "localhost"))

    def send(self, status: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(TEXT) else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, data, status: int = 200) -> None:
        self.send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json")

    def fail(self, status: int, message: str) -> None:
        self.json({"error": message}, status)

    def body(self, limit: int = 4 * 1024 * 1024) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            while n > 0 and (piece := self.rfile.read(min(n, 1 << 20))):  # taken in and dropped: a browser still sending never sees the answer
                n -= len(piece)
            raise ValueError(f"The file exceeds {limit // 1024 ** 2} MB.")
        return self.rfile.read(n)

    def file(self, path: Path, extra: dict | None = None) -> None:
        if not path.is_file():
            return self.fail(404, "no such file")
        ctype = TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        size = path.stat().st_size
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if m and (m.group(1) or m.group(2)):
            start = int(m.group(1)) if m.group(1) else max(0, size - int(m.group(2)))
            end = min(int(m.group(2)), size - 1) if m.group(1) and m.group(2) else size - 1
            if start > end:
                return self.send(416, b"", ctype, {"Content-Range": f"bytes */{size}"})
            with open(path, "rb") as fh:
                fh.seek(start)
                data = fh.read(end - start + 1)
            return self.send(206, data, ctype, {"Content-Range": f"bytes {start}-{end}/{size}", "Accept-Ranges": "bytes", **(extra or {})})
        self.send(200, path.read_bytes(), ctype, {"Accept-Ranges": "bytes", **(extra or {})})

    def open_bundle(self, name: str) -> dict:
        """A .shape file from the page, written to the disk piece by piece and opened as a new project."""
        left = int(self.headers.get("Content-Length") or 0)
        self.close_connection = True  # what is left of a refused file is not read
        if not 0 < left <= MAX_BUNDLE:
            raise ValueError("the file is empty or too large")
        if shutil.disk_usage(CFG.incoming).free < left + 2 ** 28:
            raise ValueError("not enough room on the disk")
        tmp = CFG.incoming / f"{uuid.uuid4().hex}.shape"
        try:
            with open(tmp, "wb") as fh:
                while left:
                    piece = self.rfile.read(min(left, 1 << 20))
                    if not piece:
                        raise ValueError("the file did not arrive whole")
                    fh.write(piece)
                    left -= len(piece)
            return {"name": BUNDLE.unpack(tmp, CFG.projects, shown=name).name}
        except BUNDLE.BAD as e:
            raise ValueError(f"This is not a good .shape file: {BUNDLE.why(e)}") from e
        finally:
            tmp.unlink(missing_ok=True)

    def save_excerpt(self, root: Path, data: dict) -> dict:
        """Some modules of the project as one file (excerpt.py), as they are for a company or a person ("direct") or for a website; it goes to Downloads by the second step of save_bundle."""
        import excerpt
        made = uuid.uuid4()
        words = [w.strip() for w in str(data.get("words") or "").split(",") if w.strip()]
        got = excerpt.make(root, CFG.incoming / f"{made.hex}.pack", [str(m) for m in data.get("modules") or []][:100], str(data.get("title") or ""),
                           str(data.get("ask") or "")[:4000], str(data.get("kind") or "review"), words, bool(data.get("direct")), bool(data.get("simple")),
                           [str(k) for k in data.get("keep") or []][:5000], CFG.python)
        EXCERPTS[str(made)] = ("help_" + "_".join(got["modules"][:5]), ".zip" if got["direct"] else ".shape")  # the name of the file does not tell the project either
        return {"id": str(made), **got}

    def save_bundle(self, root: Path, data: dict) -> dict:
        """Two steps: pack the project and say what went in and what to look at; then, when the person says so, put the file into Downloads."""
        if (made := data.get("id")) is not None:
            tmp = CFG.incoming / f"{uuid.UUID(str(made)).hex}.pack"
            if not data.get("save"):
                tmp.unlink(missing_ok=True)
                return {}
            name, end = EXCERPTS.pop(str(made), (root.name, ".shape"))
            stem = f"{name}_{datetime.now():%Y%m%d_%H%M}"
            dest, n = downloads() / f"{stem}{end}", 2
            while dest.exists():
                dest, n = dest.with_name(f"{stem}_{n}{end}"), n + 1
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(tmp, dest)
            return {"file": str(dest)}
        made = uuid.uuid4()
        words = [w.strip() for w in str(data.get("words") or "").split(",") if w.strip()][:20]
        parts = data.get("private")  # the parts left out, as the person chose them; none given: those that may not be shared
        private = [{k: str(x.get(k) or "")[:120] for k in ("module", "model", "part")} for x in parts[:5000] if isinstance(x, dict)] if isinstance(parts, list) else None
        keep = {str(x) for x in data["keep"][:5000]} if isinstance(data.get("keep"), list) else set()  # the CAD files the person gave that go in as they are
        with tempfile.TemporaryDirectory(prefix="shape_given_") as t, ThreadPoolExecutor(1) as pool:
            drawing = pool.submit(placeholders_of, root, private)
            given, drawn = GIVEN.simple(root, keep, Path(t), CFG.python), drawing.result()
            got = BUNDLE.pack(root, CFG.incoming / f"{made.hex}.pack", " ".join(str(data.get("title") or "").split())[:200], str(data.get("summary") or "").strip()[:4000],
                              words, [CFG.runner.parent.parent], costs=data.get("costs") is not False, emails=data.get("emails") is not False, private=private,
                              placeholders=drawn["map"], given=given)
        shown = [p.get("as") for p in got["private"]]
        return {"id": str(made), **got, "placeholders": {"drawn": shown.count("placeholder"), "boxes": shown.count("box"), "left_out": shown.count("left out"),
                                                         "error": drawn["error"] if shown.count("box") else None}}

    def get(self, parts: list[str], query: dict) -> None:
        if not parts:
            return self.send(200, HUB.page("index.html"), "text/html; charset=utf-8", {"Content-Security-Policy": "script-src 'self'; object-src 'none'; base-uri 'none'"})
        if parts[0] == "web" and len(parts) > 1:
            return self.file(inside(WEB, "/".join(parts[1:])))
        if parts[0] == "vendor" and len(parts) == 2:
            return self.file(inside(CFG.assets, parts[1]))
        if parts[0] == "media" and len(parts) == 2:
            return self.file(inside(MEDIA, parts[1]))
        if len(parts) == 4 and parts[:3] == ["api", "chat", "picture"] and PICTURE.fullmatch(parts[3]):
            return self.file(CFG.incoming / "pictures" / parts[3], {"X-Content-Type-Options": "nosniff"})
        if parts[0] in ("library", "community") and len(parts) == 3 and NAME.fullmatch(parts[1]):
            return self.file(inside((CFG.library if parts[0] == "library" else COMMUNITY) / parts[1], parts[2]))
        if parts == ["api", "library"]:
            return self.json({"mine": list_library(), "community": list_library(COMMUNITY), "folder": str(CFG.library)})
        if parts[0] == "f" and len(parts) > 2:
            path = kept(inside(look_dir(parts[1]), "/".join(parts[2:])))
            if "tail" in query and path.is_file():
                with open(path, "rb") as fh:
                    fh.seek(max(0, path.stat().st_size - 65536))
                    lines = fh.read().decode("utf-8", "replace").splitlines()
                return self.json({"lines": lines[-int(query["tail"] or 100):]})
            apart = received(look_dir(parts[1])) and path.suffix.lower() != ".pdf"  # a page of a received project runs nothing
            return self.file(path, {"Content-Security-Policy": "sandbox", "X-Content-Type-Options": "nosniff"} if apart else None)
        if parts == ["api", "projects"]:
            return self.json({"projects": list_projects(), "job": JOB.state(), "parallel": default_parallel(), "machine": machine(),
                              "flow": CFG.runner.is_file() or CFG.read_only, "remove": not (CFG.read_only or CFG.by), "share": not CFG.read_only, "excerpt": CFG.excerpt and not CFG.read_only,
                              "hub": CFG.hub})
        if parts == ["api", "where"]:
            return self.json({"projects": str(CFG.projects), "lane": CFG.lane, "read_only": CFG.read_only, "hub": CFG.hub, "pid": os.getpid(), "started": STARTED, "version": version()})
        if parts == ["api", "job"]:
            return self.json(JOB.state())
        if parts == ["api", "models"]:
            return self.json(agents("refresh" in query))
        if parts == ["api", "bot"]:
            return self.json({**bot(), "no_icon": not CFG.read_only and not HUB.command().is_file()})
        if parts == ["api", "doctor"]:
            return self.json(doctor())
        if parts == ["api", "estimate"]:
            return self.json(estimate())
        if parts == ["api", "find"]:
            return self.json({"parts": find_parts(query.get("q") or "")})
        if parts == ["api", "robots"]:
            return self.json({"robots": list_robots(), "docs": DOCS_ROBOTS})
        if len(parts) == 4 and parts[:2] == ["api", "p"] and parts[3] == "parts":  # for the save screen: the parts, and which may not be shared
            root = look_dir(parts[2])
            if not (root / "project.json").is_file():
                return self.fail(404, "no such project")
            return self.json({"parts": BUNDLE.project_parts(root), "given": [{k: r[k] for k in ("id", "name", "module", "simple")} for r in GIVEN.listing(root)]})
        if len(parts) == 4 and parts[:2] == ["api", "p"] and parts[3] == "placeholders":  # a received project: the parts drawn as placeholders
            root = look_dir(parts[2])
            if not (root / "project.json").is_file():
                return self.fail(404, "no such project")
            return self.json(PLACEHOLDER.listing(root))
        if len(parts) == 4 and parts[:2] == ["api", "p"] and parts[3] == "ko":  # what the agents wrote, in Korean, as far as it was translated
            return self.json({"rows": words_of(look_dir(parts[2])), "can": not CFG.read_only and not received(look_dir(parts[2]))})
        if len(parts) == 4 and parts[:2] == ["api", "p"] and parts[3] == "bom.xlsx":  # the parts lists as an Excel file
            root, module = look_dir(parts[2]), query.get("module") or None
            if not (root / "project.json").is_file() or (module and not NAME.fullmatch(module)):
                return self.fail(404, "no such project")
            return self.send(200, BOM.xlsx(root, module, query.get("lang") == "ko"), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             {"Content-Disposition": f'attachment; filename="BOM_{root.name}{"_" + module if module else ""}.xlsx"'})
        if len(parts) == 4 and parts[:2] == ["api", "p"] and parts[3] == "wiring":  # the lines between the modules and what keeps people safe
            return self.json(wiring(look_dir(parts[2])))
        if len(parts) == 4 and parts[:2] == ["api", "p"] and parts[3] == "get":  # the maker's CAD files a person has to download
            root = look_dir(parts[2])
            if not (root / "project.json").is_file():
                return self.fail(404, "no such project")
            return self.json(to_get(root))
        if parts == ["api", "downloads"]:  # a maker's file the person just downloaded: the list of files to get takes it from there
            return self.json(new_downloads(float(query.get("since") or 0)))
        if len(parts) == 4 and parts[:2] == ["api", "p"] and parts[3] == "summary":
            root = look_dir(parts[2])
            if not (root / "project.json").is_file():
                return self.fail(404, "no such project")
            return self.send(200, SUMMARY.page(root).encode("utf-8"), "text/html; charset=utf-8")
        if len(parts) == 3 and parts[:2] == ["api", "p"]:
            root = look_dir(parts[2])
            index = root / "project.json"
            if not index.is_file():
                return self.fail(404, "no such project")
            came = received(root)
            if "fresh" in query and not CFG.read_only and not came:
                fresh_status(root)
            return self.json({"project": read_json(index), "input": read_input(root), "job": JOB.state(), "example": is_example(root),
                              "received": came, "autopilot": None if came else AUTO.shown(root), "did": [] if came else AUTO.told(root), "machine": machine(),
                              "queue": None if came or is_example(root) or CFG.read_only else QUEUE.shown(root),
                              "live": None if came else live_of(root), "agent": agent_of(root), **extensions_of(root)})
        self.fail(404, "not found")

    def change(self, method: str, parts: list[str], query: dict) -> None:
        if CFG.read_only:
            self.rfile.read(int(self.headers.get("Content-Length") or 0))  # else the next request on this connection starts inside it
            return self.fail(403, "this page is read-only")
        if method == "POST" and parts == ["api", "projects"]:
            if not CFG.runner.is_file():
                return self.fail(503, f"flow runner not found: {CFG.runner}")
            return self.json(new_project(json.loads(self.body() or b"{}")))
        if method == "POST" and parts == ["api", "open"]:
            return self.json(self.open_bundle(picked_name(query)))
        if method == "POST" and parts == ["api", "downloads"]:
            open_folder(downloads())
            return self.json({})
        if method == "POST" and parts == ["api", "incoming"]:
            name = picked_name(query)
            write_atomic(CFG.incoming / name, self.body(MAX_UPLOAD))
            return self.json({"file": name})
        if method == "POST" and parts == ["api", "robots"]:
            rid = add_arm(picked_name(query), self.body(MAX_UPLOAD), query.get("maker") or "", query.get("model") or "")
            return self.json({"id": rid, "robots": list_robots(), "docs": DOCS_ROBOTS})
        if method == "PUT" and parts == ["api", "bot"]:
            return self.json(bot(json.loads(self.body() or b"{}")))
        if method == "POST" and parts == ["api", "install"]:
            return self.json(install())
        if method == "POST" and parts == ["api", "version"]:
            return self.json(new_version())
        if method == "POST" and parts == ["api", "update"]:
            return self.json(update())
        if method == "POST" and parts == ["api", "hold"]:  # another viewer of this copy updates it: no command starts meanwhile
            JOB.closed = bool(json.loads(self.body() or b"{}").get("on"))
            if JOB.closed:  # the other viewer may end before it says that the update is over
                free = threading.Timer(1800, setattr, (JOB, "closed", False))
                free.daemon = True
                free.start()
            return self.json({"held": JOB.closed})
        if method == "POST" and parts == ["api", "restart"]:
            if JOB.state()["running"]:
                return self.fail(409, "a command is running")
            restart()
            return self.json({})
        if method == "POST" and parts == ["api", "chat", "picture"]:
            return self.json({"picture": keep_picture(self.body(MAX_PICTURE))})
        if method == "POST" and parts == ["api", "chat"]:
            return self.json(helper(None, json.loads(self.body() or b"{}")))
        if method == "POST" and parts == ["api", "stop"]:
            if JOB.info.get("project"):
                QUEUE.hold(project_dir(JOB.info["project"]))
            JOB.stop()
            if (name := JOB.info.get("project")) and not JOB.state()["running"]:
                fresh_status(project_dir(name))
            return self.json(JOB.state())
        if method == "POST" and parts == ["api", "library", "upload"]:
            return self.json(upload_item(picked_name(query), self.body(MAX_UPLOAD)))
        if method == "POST" and parts[:2] == ["api", "library"] and len(parts) <= 3:
            item = CFG.library / parts[2] if len(parts) == 3 and NAME.fullmatch(parts[2]) else CFG.library
            open_folder(item if item.is_dir() else CFG.library)
            return self.json({"folder": str(item)})
        if method == "PUT" and len(parts) == 3 and parts[:2] == ["api", "library"] and NAME.fullmatch(parts[2]):
            return self.json(sign_item(parts[2], json.loads(self.body() or b"{}")))
        if method == "DELETE" and len(parts) == 3 and parts[:2] == ["api", "library"] and NAME.fullmatch(parts[2]):
            if (CFG.library / parts[2]).is_dir():
                dest = CFG.library / "_removed" / f"{parts[2]}_{datetime.now():%Y%m%d_%H%M%S}"
                dest.parent.mkdir(exist_ok=True)
                os.rename(CFG.library / parts[2], dest)
            return self.json({"mine": list_library()})
        if method == "DELETE" and len(parts) == 3 and parts[:2] == ["api", "p"]:
            root, job = project_dir(parts[2]), JOB.state()
            if CFG.by:
                return self.fail(403, "only the person deletes a project")
            if not (root / "project.json").is_file():
                return self.fail(404, "no such project")
            fresh_status(root)
            if (job["running"] and job.get("project") == root.name) or read_json(root / "project.json").get("running"):
                return self.fail(409, "a command is running in this project")
            try:
                return self.json({"moved": remove_project(root)})
            except PermissionError:
                return self.fail(409, "a file of this project is open in another program: close it and try again")
        if len(parts) != 4 or parts[:2] != ["api", "p"]:
            return self.fail(404, "not found")
        root, what = project_dir(parts[2]), parts[3]
        if not root.is_dir():
            return self.fail(404, "no such project")
        if method == "POST" and what == "bundle":
            return self.json(self.save_bundle(root, json.loads(self.body() or b"{}")))
        if method == "POST" and what == "excerpt" and CFG.excerpt and not received(root):
            return self.json(self.save_excerpt(root, json.loads(self.body() or b"{}")))
        if method == "POST" and what == "chat":
            return self.json(helper(root, json.loads(self.body() or b"{}")))
        if method == "PUT" and what == "ko":  # the texts of the page that are not in Korean yet
            return self.json(translate(root, json.loads(self.body() or b"{}")))
        if method == "POST" and what == "report":
            data = json.loads(self.body() or b"{}")
            return self.json(REPORT.make(root, downloads(), bool(data.get("request")), {"job": JOB.state(), "doctor": doctor(), "machine": machine(),
                                                                                      "agent": agent_of(root), "viewer": data.get("state")}))
        if method == "POST" and what == "placeholders":  # the maker's file for a part drawn as a placeholder: the one change a received project takes
            self.close_connection = True  # what is left of a refused file is not read
            if not received(root):
                return self.fail(403, "You can replace placeholders only in projects opened from a shared file.")
            name = picked_name(query)
            if not name.lower().endswith((".step", ".stp")):
                raise ValueError("Add a STEP file (.step or .stp).")
            return self.json(PLACEHOLDER.put(root, str(query.get("key") or ""), name, self.body(MAX_UPLOAD), write_atomic, inside))
        if received(root):
            return self.fail(403, "This project came in a file: it is for looking only.")
        if method == "POST" and what in ("pause", "resume"):
            if not CFG.runner.is_file():
                return self.fail(503, f"flow runner not found: {CFG.runner}")
            done = subprocess.run([CFG.python, str(CFG.runner), str(root), what, *(["--by", CFG.by] if CFG.by else [])], capture_output=True, timeout=60, **POPEN)
            return self.json({"ok": done.returncode == 0, "said": (done.stdout or "").strip().splitlines()[-1:], "job": JOB.state()})
        if method == "POST" and what == "move":
            return self.json(try_places(root, json.loads(self.body() or b"{}")))
        if method == "PUT" and what == "queue":
            if is_example(root):
                return self.fail(403, "This is an example: it takes no changes.")
            return self.json(QUEUE.change(root, json.loads(self.body() or b"{}")))
        if method == "PUT" and what == "autopilot":
            return self.json(AUTO.change(root, json.loads(self.body() or b"{}")))
        if method == "POST" and what == "vendor":  # a maker's CAD file the person downloaded, for the product of one part: the next CAD round uses it
            self.close_connection = True  # what is left of a refused file is not read
            key, name = str(query.get("key") or ""), picked_name(query)
            part = next((p for p in to_get(root)["parts"] if p["key"] == key), {})
            group = part.get("group")
            if not group or not name.lower().endswith(GOT):
                raise ValueError("a STEP file for a part of the list is needed")
            if query.get("from") == "downloads" and (downloads() / name).stat().st_size > MAX_UPLOAD:
                raise ValueError(f"The file exceeds {MAX_UPLOAD // 1024 ** 2} MB.")
            name, data = step_of(name, (downloads() / name).read_bytes() if query.get("from") == "downloads" else self.body(MAX_UPLOAD), (part["number"], part["product"]))
            name = re.sub(r"[^A-Za-z0-9]+", "_", group).strip("_")[:40] + "_" + Path(name).stem[:70] + Path(name).suffix.lower()
            write_atomic(root / VENDOR / name, data)
            with GET_LOCK:
                doc = get_doc(root)
                doc["files"][group] = name
                write_atomic(root / GET_FILE, json.dumps(doc, ensure_ascii=False, indent=1).encode("utf-8"))
            return self.json(to_get(root))
        if method == "PUT" and what == "get":
            data = json.loads(self.body() or b"{}")
            settle_get(root, **{k: [x for x in data.get(k) or [] if isinstance(x, str) and GET_KEY.fullmatch(x)] for k in ("similar", "use", "sent")})
            return self.json(to_get(root))
        if method == "POST" and what == "pages":  # look up where the maker's CAD of these products is downloaded
            data = json.loads(self.body() or b"{}")
            return self.json(find_pages(root, [g for g in data.get("groups") or [] if isinstance(g, str)], "ko" if data.get("lang") == "ko" else "en"))
        if method == "PUT" and what == "later":
            return self.json(AUTO.put_off(root, json.loads(self.body() or b"{}")))
        if method == "PUT" and what == "agent":
            now = set_agent(root, str(json.loads(self.body() or b"{}").get("model") or ""))
            if now.get("need"):
                return self.json(now, 409)
            AUTO.wake(root)
            return self.json(now)
        if method == "POST" and what == "extensions":  # the one-time setup of an extension
            return self.json(set_up(root, str(json.loads(self.body() or b"{}").get("id"))))
        if method == "PUT" and what == "extensions":
            if is_example(root) or not extensions_of(root):
                return self.fail(403, "Extensions cannot be switched on here.")
            data, job = json.loads(self.body() or b"{}"), JOB.state()
            fresh_status(root)
            if (job["running"] and job.get("project") == root.name) or read_json(root / "project.json").get("running"):
                return self.fail(409, "a command is running in this project")
            X = beside("extensions")
            x = next((x for x in X.listed()[0] if x["id"] == data.get("id")), None) if data.get("on") is True else None
            if x and not (X.ready(x) and X.fits(x, agent_of(root)["id"])):
                return self.json({"error": f"{x['name']} works only when all of these are met.", "needs": conditions(root, x)}, 409)
            beside("extensions").switch(root, str(data.get("id")), data.get("on") is True)
            fresh_status(root)
            return self.json(extensions_of(root))
        if method == "PUT" and what == "input":
            write_input(root, json.loads(self.body()))
            return self.json(read_input(root))
        if method == "POST" and what == "file":
            name = picked_name(query)
            write_atomic(root / "input" / "files" / name, self.body(MAX_UPLOAD))
            got = unpacked(root) if name.lower().endswith(".zip") else []
            return self.json({**read_input(root), "unpacked": got})
        if method == "DELETE" and what == "file":
            target = root / "input" / "files" / picked_name(query)
            if target.is_file():
                target.unlink()
            return self.json(read_input(root))
        if method == "POST" and what == "library":
            return self.json(save_part(root, json.loads(self.body() or b"{}")))
        if method == "PUT" and what == "robots":
            write_robots(root, json.loads(self.body() or b"{}"))
            return self.json(read_input(root))
        if method == "PUT" and what == "looked":  # the person looked at a row of the wiring and safety page
            return self.json(wiring(root, json.loads(self.body() or b"{}")))
        if method == "PUT" and what == "layout":
            write_layout(root, json.loads(self.body() or b"null"))
            return self.json(read_input(root))
        if method == "POST" and what == "size":  # of a STEP file of the request
            return self.json({"size_m": size_of_step(root / "input" / "files" / picked_name(query))})
        if method == "POST" and what == "robotfile":
            write_atomic(root / "input" / "robots" / picked_name(query), self.body(MAX_UPLOAD))
            return self.json(read_input(root))
        if method == "PUT" and what == "answers":
            return self.json({"written": write_answers(root, json.loads(self.body()).get("files") or {})})
        if method == "POST" and what == "run":
            data = json.loads(self.body() or b"{}")
            stage, module = data.get("stage"), data.get("module")
            extra = [str(a) for a in data.get("args") or []]
            if stage not in STAGES or (module is not None and not NAME.fullmatch(str(module))):
                return self.fail(400, "bad stage or module")
            if stage == "extension" and (not module or extra[:1] not in (["plan"], ["run"]) or extra[1:] and (len(extra) != 3 or extra[1] != "--reply")):
                return self.fail(400, "an extension is planned or run")
            edit = data.get("edit")
            if any(a.startswith("--") and a not in OPTIONS and not (a == "--edit" and edit is not None) for a in extra):
                return self.fail(400, "unknown option")
            if not CFG.runner.is_file():
                return self.fail(503, f"flow runner not found: {CFG.runner}")
            if data.get("fix") is not None:
                if stage != "cad" or not module:
                    return self.fail(400, "a fix belongs to the CAD of one module")
                extra += ["--fix", str(write_fix(root, str(module), data["fix"]))]
            if edit is not None:
                if stage != "concept" or module or extra != ["--edit"]:
                    return self.fail(400, "an edit of the requirements belongs to the concept alone")
                extra = ["--edit", str(write_edit(root, edit))]
            n = data.get("parallel")
            if n is not None and not (isinstance(n, int) and 1 <= n <= 16):
                return self.fail(400, "parallel is a whole number from 1 to 16")
            try:
                return self.json(JOB.start(root, stage, module, extra, None, n))
            except RuntimeError as e:
                return self.fail(409, str(e))
        self.fail(404, "not found")

    def route(self) -> None:
        if LIVE.get("restart"):  # on a connection a page kept open: closed without an answer, so that the page asks the new viewer
            self.close_connection = True
            return
        if not self.local():
            return self.fail(403, "local use only")
        url = urlsplit(self.path)
        parts = [unquote(p) for p in url.path.split("/") if p]
        query = {k: v[-1] for k, v in parse_qs(url.query, keep_blank_values=True).items()}
        try:
            if self.command in ("GET", "HEAD"):
                self.get(parts, query)
            else:
                self.change(self.command, parts, query)
        except (ValueError, KeyError, subprocess.TimeoutExpired) as e:
            self.fail(400, str(e))
        except OSError as e:
            self.fail(500, str(e))

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = route


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--projects", type=Path, default=Path.cwd(), help="folder that holds the project folders")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--runner", type=Path, default=UI.parent / "flow" / "run.py", help="the flow's run.py")
    ap.add_argument("--python", default=sys.executable, help="interpreter that runs the flow")
    ap.add_argument("--assets", type=Path, default=UI.parent / "3_sim" / "src" / "cadtwin" / "rigid" / "review_assets",
                    help="folder with three.min.js and OrbitControls.js")
    ap.add_argument("--library", type=Path, default=LIBRARY / "mine",
                    help="folder of the person's CAD library; under 2_cad/library the CAD sessions can open its files")
    ap.add_argument("--lane", type=int, choices=range(1, 17), metavar="1-16", default=1, help="the lane of the flow that the commands run in")
    ap.add_argument("--read-only", action="store_true", help="show the projects; run nothing and write nothing")
    ap.add_argument("--no-excerpt", action="store_true", help="leave out Ask for help, which saves some modules of a project as a file for somebody who helps")
    ap.add_argument("--by", help="the page is used by someone in the person's place (a run without a person): every command is recorded with this name")
    ap.add_argument("--hub", help="address of the first screen that lists the workspaces (ui/shape.py); the name SHAPE at the top leads back there")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    CFG.projects, CFG.runner, CFG.python, CFG.assets = a.projects.resolve(), a.runner.resolve(), a.python, a.assets.resolve()
    CFG.library = a.library.resolve()
    fault = "" if a.read_only else tool_server_fault()
    if fault:
        sys.exit(f"Not started: the flow's tool server does not start, so every stage would fail at once.\n  {fault}\n"
                 "Start the page with the interpreter of the environment the flow is installed in "
                 r"(3_sim\.venv\Scripts\python.exe ui\app.py ...), name that interpreter with --python, or add --read-only to look only.")
    CFG.incoming, CFG.read_only, CFG.lane = Path(tempfile.mkdtemp(prefix="shape_ui_")), a.read_only, a.lane
    CFG.by, CFG.excerpt = a.by, not a.no_excerpt
    CFG.hub = a.hub if a.hub and re.fullmatch(r"http://127\.0\.0\.1:\d{2,5}/", a.hub) else None
    if not (CFG.assets / "three.min.js").is_file():
        print(f"three.min.js not found in {CFG.assets}: name its folder with --assets (the 3D views need it)")
    ThreadingHTTPServer.request_queue_size = 128  # one page asks for some twenty files at once; with 5 waiting, several pages are refused some
    LIVE["server"] = server = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    url = f"http://127.0.0.1:{a.port}/"
    print(f"SHAPE UI {url}\nprojects    {CFG.projects}\nflow        {CFG.runner}", flush=True)
    if not CFG.read_only:
        threading.Thread(target=AUTO.loop, daemon=True).start()
    if not a.no_browser:
        threading.Timer(0.4, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        JOB.stop()
        time.sleep(0.1)
    if LIVE.get("restart"):
        server.server_close()
        start_again()


if __name__ == "__main__":
    main()
