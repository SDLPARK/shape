"""Extensions of SHAPE: folders with an extension.json, switched on project by project.

flow/extensions.local.json (of this machine only, not in the repository; the installer of an extension writes it; SHAPE_EXTENSIONS
names another file) lists them:
    {"extensions": [{"path": "C:/.../shape-materials"}]}
<project>/extensions.json says which are on there: {"on": ["materials"]}. Without the list nothing here does anything.

Those in OWN come with SHAPE. One with a `setup` works after the person's own Claude Code did once what that file says: what it brought is in
<SHAPE_HOME or ~/.shape>/extensions/<id>, with ready.json when it is complete and tools/ for the agent.

An extension is never imported: its entry runs in a process of its own, `<python> <entry> <command> ...`. Lines `PROGRESS {"done": 0.35,
"text": "..."}` say how far it is, and its last line is one JSON object, the result."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCAL = Path(os.environ.get("SHAPE_EXTENSIONS") or HERE / "extensions.local.json")
OWN = [] if os.environ.get("SHAPE_EXTENSIONS") else [HERE / "builds3d"]
HOME = Path(os.environ.get("SHAPE_HOME") or Path.home() / ".shape") / "extensions"
FILE, SCHEMA, STAGES = "extensions.json", "shape_extension.v1", ("cad", "sim", "system")
ID, NAME = re.compile(r"[a-z][a-z0-9_-]{0,31}"), re.compile(r"[A-Z][A-Z0-9_]*")
LIMIT_S = {"prompt": 180, "plan": 1800, "run": 12 * 3600}
TAKEN = {"isaac", "motion", "arm", "items", "scenarios", "diagnosis"}  # folders of the system stage: an extension works in system/<id>
ENV: dict = {}  # what the extensions of this process's project add to the environment of its programs
_BOUND: dict = {"project": None, "rows": []}


def read(folder: Path) -> dict:
    x = json.loads((folder / "extension.json").read_text(encoding="utf-8-sig"))
    if not isinstance(x, dict) or x.get("schema") != SCHEMA:
        raise ValueError(f"its schema is not {SCHEMA}")
    if not ID.fullmatch(str(x.get("id"))) or x["id"] in TAKEN:
        raise ValueError(f"the id {x.get('id')!r} cannot be used")
    if bad := [k for k in ("name", "title", "version", "entry") if not (isinstance(x.get(k), str) and x[k].strip())]:
        raise ValueError(f"{', '.join(bad)} missing")
    for k in ("entry", "python", "setup"):
        if x.get(k) and not (folder / str(x[k])).resolve().is_relative_to(folder.resolve()):
            raise ValueError(f"{k} is outside its folder")
    if not (folder / x["entry"]).is_file():
        raise ValueError(f"{x['entry']} is not there")
    stages, env, tools, models = x.get("stages") or [], x.get("env") or {}, x.get("tools") or [], x.get("models") or []
    if not isinstance(stages, list) or any(s not in STAGES for s in stages):
        raise ValueError(f"stages takes {', '.join(STAGES)}")
    if not isinstance(models, list) or any(not isinstance(m, str) for m in models):
        raise ValueError("models takes the ids of models")
    if not isinstance(tools, list) or any(not isinstance(t, str) or not (folder / t).resolve().is_relative_to(folder.resolve()) for t in tools):
        raise ValueError("tools takes files of its folder")
    if gone := [t for t in tools if not (folder / t).is_file()]:
        raise ValueError(f"{', '.join(gone)} not there")
    if not isinstance(env, dict) or any(not NAME.fullmatch(k) or not isinstance(v, str) for k, v in env.items()):
        raise ValueError("env takes names in capitals and text")
    return {**{k: x[k] for k in ("id", "name", "title", "version", "entry")}, "python": x.get("python"), "stages": stages, "env": env, "tools": tools, "models": models, "setup": x.get("setup"),
            "needs": x.get("needs") or {}, "folder": folder}


def listed() -> tuple[list, list]:
    """The extensions installed on this machine, and what is wrong with the ones that cannot be used."""
    errors = []
    try:
        paths = [Path(str(x["path"])) for x in json.loads(LOCAL.read_text(encoding="utf-8-sig"))["extensions"]]
    except FileNotFoundError:
        paths = []
    except (OSError, ValueError, KeyError, TypeError) as e:
        paths, errors = [], [f"{LOCAL.name} cannot be read ({type(e).__name__}: {e})"]
    rows = {}
    for f in [*OWN, *paths]:
        try:
            x = read(f)
            if x["id"] in rows:
                raise ValueError(f"the id {x['id']} is there twice")
            rows[x["id"]] = x
        except (OSError, ValueError) as e:
            errors.append(f"{f.name}: {e}")
    return list(rows.values()), errors


def ready(x: dict) -> bool:
    return not x["setup"] or (HOME / x["id"] / "ready.json").is_file()


def setup(x: dict, claude: str, python: str = sys.executable) -> list:
    """The command that sets an extension up: the person's own Claude Code, in the folder of the extension, on the words of its setup file."""
    home = HOME / x["id"]
    home.mkdir(parents=True, exist_ok=True)
    take = " ".join(f'"{Path(p).as_posix()}"' for p in (python, x["folder"] / "take.py", home))
    (home / "setup.md").write_text((x["folder"] / x["setup"]).read_text(encoding="utf-8").replace("{command}", take), encoding="utf-8")
    return [claude, "--model", x["models"][0], "Do what setup.md in this folder says."]


def on(project: Path) -> list:
    try:
        ids = json.loads((Path(project) / FILE).read_text(encoding="utf-8"))["on"]
        return [x for x in ids if isinstance(x, str)]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def switch(project: Path, ext: str, to: bool) -> None:
    if ext not in [x["id"] for x in listed()[0]]:
        raise ValueError("This extension is not installed.")
    if to and not all(ready(x) for x in listed()[0] if x["id"] == ext):
        raise ValueError("This extension is not set up on this computer.")
    f = Path(project) / FILE
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps({"on": sorted({*on(project), ext} if to else {*on(project)} - {ext})}), encoding="utf-8")
    os.replace(tmp, f)


def fits(x: dict, model: str) -> bool:
    """Whether an extension works with this model: one that it names or a later version of it, and any model when it names none."""
    split = [(re.sub(r"[\d.-]", "", m), [int(n) for n in re.findall(r"\d+", m)]) for m in (model, *x["models"])]
    return len(split) == 1 or any(name == split[0][0] and version <= split[0][1] for name, version in split[1:])


def with_model(model: str, entry: str) -> list:
    """The extensions that come on in a new project on this model. A project that starts from a finished CAD has none of the CAD stage."""
    return [x for x in listed()[0] if x["models"] and ready(x) and fits(x, model) and (entry != "cad" or x["stages"] != ["cad"])]


def active(project: Path) -> list:
    ids = on(project)
    return [x for x in listed()[0] if x["id"] in ids] if ids else []


def ids(project: Path, stage: str) -> list:
    return sorted(x["id"] for x in active(project) if stage in x["stages"])


def bind(project: Path) -> None:
    """The stages of this process are of this project: its extensions add to the environment of the programs they start."""
    for k in ENV:
        os.environ.pop(k, None)
    ENV.clear()
    _BOUND.update(project=Path(project), rows=active(project))
    for x in _BOUND["rows"]:
        ENV.update(x["env"])
    os.environ.update(ENV)


def bound(stage: str) -> list:
    return sorted(x["id"] for x in _BOUND["rows"] if stage in x["stages"])


def tools(stage: str, to: Path) -> None:
    """The files the extensions of this process's project give the agent of a stage, beside the tools of SHAPE."""
    for x in _BOUND["rows"]:
        if stage in x["stages"]:
            for t in [*(x["folder"] / t for t in x["tools"]), *(HOME / x["id"]).glob("tools/*")]:
                shutil.copy2(t, to / t.name)


def python_of(x: dict) -> str:
    env = x["folder"] / x["python"] if x["python"] else None
    f = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python") if env else None
    return str(f) if f and f.is_file() else sys.executable


def call(x: dict, command: str, project: Path, *words: str, say=None) -> dict:
    """Runs one command of an extension: its result, with `ok` and, when it is not ok, `why`."""
    from run_interview import kill_tree
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")}
    env |= {**x["env"], "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    limit, late, last = LIMIT_S[command], threading.Event(), ""
    with tempfile.TemporaryFile() as err:
        try:
            p = subprocess.Popen([python_of(x), "-u", str(x["folder"] / x["entry"]), command, *words, "--project", str(project)], cwd=x["folder"], env=env,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err, text=True, encoding="utf-8", errors="replace",
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            return {"ok": False, "why": f"it could not start ({type(e).__name__}: {e})"}

        def stop():
            late.set()
            kill_tree(p.pid)
        timer = threading.Timer(limit, stop)
        timer.daemon = True
        timer.start()
        try:
            for line in p.stdout:
                line = line.strip()
                if line.startswith("PROGRESS "):
                    try:
                        at = json.loads(line[9:])
                    except ValueError:
                        continue
                    if say and isinstance(at, dict):
                        say(at)
                elif line:
                    if last:
                        print(last, flush=True)
                    last = line
            p.wait()
        finally:
            timer.cancel()
            if p.poll() is None:
                kill_tree(p.pid)
        err.seek(0)
        said = [t for t in err.read().decode("utf-8", errors="replace").splitlines() if t.strip()]
    try:
        doc = json.loads(last)
    except ValueError:
        doc = None
    if not isinstance(doc, dict):
        if last:
            print(last)
        doc = {}
    if p.returncode == 0 and doc and doc.get("ok") is not False:
        return {**doc, "ok": True}
    if said:
        print("\n".join(said[-30:]))
    return {**doc, "ok": False, "why": f"it was stopped after {limit / 3600:.1f} h" if late.is_set() else str(
        doc.get("why") or doc.get("error") or (said[-1] if said else f"it ended with code {p.returncode} and no result"))[:500]}


def prompt(stage: str) -> str:
    """What the extensions of this process's project add to the instructions of the agent of a stage. Without them the agent would work past
    an extension that is on, so a stage does not start when one cannot say them."""
    out = []
    for x in _BOUND["rows"]:
        if stage in x["stages"]:
            if not ready(x):
                raise SystemExit(f"{x['name']} is on in this project but not set up on this computer. Switch it off and on again in the CAD view.")
            r = call(x, "prompt", _BOUND["project"], "--stage", stage)
            if not r["ok"]:
                raise SystemExit(f"The extension {x['name']} could not provide instructions for the agent ({r['why']}). Fix the extension or switch it off for this project.")
            out.append(str(r.get("text") or "").strip())
    return "".join(f"\n\n{t}" for t in out if t)
