from __future__ import annotations

import argparse
import contextlib
import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path, PureWindowsPath

if os.name == "nt":
    import msvcrt
else:
    import fcntl

TOOL = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOL))
import aflow as AF  # noqa: E402
import api_cost as AC  # noqa: E402
import ask as ASK  # noqa: E402
import codex_harness as CX  # noqa: E402
import extensions as EXT  # noqa: E402
import fetch as FE  # noqa: E402
import live as LIVE  # noqa: E402
import models as MD  # noqa: E402
from kill_audit import audit as kill_audit  # noqa: E402
if os.name == "nt":
    from memcap import MemCap  # noqa: E402
else:
    from memcap_posix import MemCap  # noqa: E402
from path_audit import audit_stream  # noqa: E402
from paths import CFG  # noqa: E402

AF.RI = sys.modules[__name__]

CODE = CFG["code"]
PY = CFG["python"]
AGENT_ENV = CFG["agent_env"]
CLAUDE_BIN = CFG["claude_bin"]
CLI_VERSION = CFG["claude_version"]
LOCKS, PAUSE = TOOL, TOOL / "PAUSE.json"
MODELS, HARNESS = MD.MODELS, MD.HARNESS  # a short name (opus, sonnet, gpt) or any model id; agent.json of the project may change it
HANDOVER = ("Another agent did the work in this folder until now, and its conversation is not with you. What it made is in the files: "
            "read them first to learn where the work stands, then do what this message asks.\n\n")
CONVERSATIONS = Path.home() / ".claude" / "projects"
EFFORT = "high"
BASE_TOOLS = ["Bash", "Edit", "Glob", "Grep", "Read", "Write"]
WEB_TOOLS = ["WebFetch", "WebSearch"]
WEB_TAGS = ("concept", "reply_", "round0", "chat0")
KILL_GUARD = "Bash(taskkill:*) Bash(Stop-Process:*) Bash(pkill:*) Bash(killall:*)"
LIMITS = {"max_turns": 120, "budget_usd": 15.0,
          "max_turns_cad": 600, "budget_usd_cad": 40.0,
          "max_turns_fix": 150, "budget_usd_fix": 15.0,
          "max_turns_concept": 300, "budget_usd_concept": 30.0}
FREE_WAIT_S, MEM_CAP_GB, COACD_WORKERS = 1800, 10.0, "3"
BUILD_SLOTS, POLL_S = 2, 20
LANES = 16
PARTS = ("kinematics", "dynamics")
ID_RE = re.compile(r"^([A-Za-z]+\d+)(?:_.*)?$")
SUBS = 2
SEQ = AF.QUESTIONNAIRES
PICTURE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif")
QUESTION_CAP = AF.CAP
PHOTO_Q = "Revise the CAD from the photos before round 0?"
CREATE_Q = "Make the CAD from the input in round 0 (no CAD is given)?"
TEXT_FILE = "description.txt"


now = ASK.now


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_json(p: Path):
    for _ in range(100):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except PermissionError:
            time.sleep(0.05)
    return json.loads(p.read_text(encoding="utf-8"))


def read_rows(p: Path) -> list:
    """The rows of a .jsonl file, none when it is missing or a row cannot be read."""
    try:
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return []


def write_json(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    tmp.write_bytes(json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"))
    for _ in range(100):
        try:
            return os.replace(tmp, p)
        except PermissionError:
            time.sleep(0.05)
    os.replace(tmp, p)


def memory_gb() -> tuple[float, float]:
    """Free and total memory of this computer, GB."""
    if os.name != "nt":
        import psutil
        m = psutil.virtual_memory()
        return round(m.available / 2 ** 30, 2), round(m.total / 2 ** 30, 2)
    class MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = MS()
    m.dwLength = ctypes.sizeof(MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return round(m.ullAvailPhys / 2 ** 30, 2), round(m.ullTotalPhys / 2 ** 30, 2)


def free_gb() -> float:
    return memory_gb()[0]


def below_normal() -> None:
    if os.name != "nt":
        os.nice(10)
        return
    k = ctypes.windll.kernel32
    k.SetPriorityClass(k.GetCurrentProcess(), 0x00004000)


def console(stream) -> bool:
    if os.name != "nt":
        return bool(stream and stream.isatty())
    mode = ctypes.c_uint32()
    return bool(stream and stream.isatty()
                and ctypes.windll.kernel32.GetConsoleMode(msvcrt.get_osfhandle(stream.fileno()), ctypes.byref(mode)))


def code_commit(code: Path) -> str | None:
    f = code / "COMMIT.txt"
    if f.exists():
        return f.read_text(encoding="utf-8").strip()
    if not any((d / ".git").exists() for d in (code, code.parent)):
        return None
    try:
        p = subprocess.run(["git", "-C", str(code), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout.strip() if p.returncode == 0 and p.stdout.strip() else None


def lane(n: int = 1) -> str:
    return "" if n == 1 else f".{n}"


def tool_hashes() -> dict:
    files = [*sorted(TOOL.glob("*.py")), TOOL / "answer_guide_en.md", TOOL / "api_prices.json"]
    out = {f.relative_to(TOOL).as_posix(): sha256(f) for f in files}
    return out | {f"{d.parent.name}/prompts/{f.name}": sha256(f) for d in AF.PROMPT_DIRS for f in sorted(d.glob("*.md"))}


class Log:
    def __init__(self, md: Path):
        self.path = md / "logs" / "run.log"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, msg: str, show: bool = True) -> None:
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(f"{now()} {msg}\n")
        if show:
            print(msg, flush=True)


def mem_cap_gb() -> float:
    """What a flow process and the programs it starts may take together: MEM_CAP_GB, more where more is free."""
    f, total = memory_gb()
    return max(MEM_CAP_GB, round(f - LIVE.need_gb(total), 1))


def wait_free(log: Log) -> float:
    """Waits for free memory before a step. SHAPE_GOING says to this process and the ones it starts that their run has started ("1"), or
    that it went on without the memory it wanted ("0"): then nothing waits again."""
    (f, total), at, going = memory_gb(), getattr(log, "path", None), os.environ.get("SHAPE_GOING")

    def short() -> float:
        need = LIVE.need_gb(total, bool(going) or LIVE.others_working(at))
        return 0.0 if going == "0" or f >= need or LIVE.at_ease() else need

    def words() -> str:
        return f"Waiting for free memory: {f:.1f} of {total:.0f} GB free, needs {need} GB. Close other programs."
    quiet = 0.0  # the wait counts only while no other agent session of the project runs: one that does gives its memory back when it ends
    if need := short():
        with LIVE.doing(words(), at, needs_gb=need):
            while need := short():
                busy = LIVE.others_working(at)
                if not busy and quiet >= FREE_WAIT_S:
                    log(f"Going on with little free memory ({f} of {total:.0f} GB free, {need} GB wanted): it may run slowly.")
                    going = "0"
                    break
                LIVE.note(what=words(), needs_gb=need)
                log(f"Free memory {f} GB: waiting until {need} GB is free (checked every 2 minutes, for at most {FREE_WAIT_S // 60} minutes "
                    f"while no other module of this project runs{'; one runs now' if busy else ''}).")
                t0 = time.time()
                time.sleep(120)
                quiet += 0.0 if busy else time.time() - t0
                f = free_gb()
    os.environ["SHAPE_GOING"] = going or "1"
    return f


# The prompt cache of a session: left to itself the program writes the first request for an hour, at twice the price of plain input, and the rest for
# five minutes once the plan's included usage is gone. Five minutes cost less in every run for the modules; run.py takes the hour where it pays.
CACHE_TTL = "5m"


def clean_env(harness: str = "claude") -> dict:
    env = {k: v for k, v in os.environ.items()
           if not (k.upper().startswith("CLAUDE") or k.upper().startswith("MCP_") or k.upper() == "VIRTUAL_ENV")}
    env.update({"CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "DISABLE_AUTOUPDATER": "1",
                "CLAUDE_CODE_HARBOR_KITE": "0", "CLAUDE_CODE_PROMPT_CACHE_TTL": CACHE_TTL,
                "MCP_TIMEOUT": str(CX.MCP_START_S * 1000)})
    if harness == "codex":
        env = {k: v for k, v in env.items() if not k.upper().startswith("CODEX_")}
        env["CODEX_MANAGED_BY_NPM"] = "1"
        env["PATH"] = CX.env_bin(CX.AGENT_ENV_CODEX) + os.pathsep + env.get("PATH", "")
        return env
    env["PATH"] = CX.env_bin(AGENT_ENV) + os.pathsep + env.get("PATH", "")
    return env


def module_id(mdir: Path) -> str:
    return mdir.name.split("_")[0]


def again(mdir: Path, model: str) -> str:
    return f"run_interview.py {module_id(mdir)} --model {model}"


def find_module(root: Path, key: str) -> Path:
    exact = root / key
    if exact.is_dir() and ID_RE.match(key):
        return exact
    hits = [p for p in root.iterdir() if p.is_dir() and (p.name == key or module_id(p).upper() == key.upper())]
    if len(hits) != 1:
        raise SystemExit(f"Module '{key}' not found in {root} ({len(hits)} candidates). See the list with: run_interview.py status")
    return hits[0]


def module_info(mdir: Path) -> Path:
    return mdir / "module.json"


def module_facts(mdir: Path) -> dict:
    f = module_info(mdir)
    return read_json(f) if f.exists() else {}


def create_from(mdir: Path) -> dict | None:
    m = module_facts(mdir)
    return {"kind": m["create_from"]} if m.get("create_from") in ("photos", "text") else None


def module_step(mdir: Path) -> Path:
    m = module_facts(mdir)
    if m.get("step_file"):
        step = mdir / "cad" / m["step_file"]
        if not step.exists():
            raise SystemExit(f"{step} does not exist.")
        return step
    steps = [p for p in (mdir / "cad").glob("*") if p.suffix.lower() in (".step", ".stp")]
    if len(steps) != 1:
        raise SystemExit(f"{mdir / 'cad'} must hold exactly one STEP file (now {len(steps)}).")
    return steps[0]


def pictures(mdir: Path) -> list[Path]:
    d = mdir / "picture"
    return sorted(p for p in d.iterdir() if p.is_file() and p.suffix.lower() in PICTURE_EXT) if d.is_dir() else []


def cad_made_here(md: Path) -> bool:
    try:
        return bool((read_json(md / "logs" / "session.json").get("revision_mode") or {}).get("cad_revision_before_round0"))
    except (OSError, ValueError):
        return False


def cad_edit(md: Path, tag: str | None = None) -> bool:
    return cad_made_here(md) or str(tag or "").startswith(FIX_TAGS)


FIX_TAGS = ("apply_round", "chat2")


def photo_answers(mdir: Path, a, interactive: bool) -> dict | None:
    pics = pictures(mdir)
    c = create_from(mdir)
    if c:
        return {"photos": [q.name for q in pics] if c["kind"] == "photos" else [], "question": CREATE_Q, "answer": "yes",
                "create_from": c["kind"], "answered_by": "module file", "via": "module file", "time": now()}
    video = AF.project_video(mdir)
    if not (pics or video):
        return None
    rev, via = a.photo_revise, "options"
    if rev is None:
        if not interactive:
            raise SystemExit(f"{mdir.name}: picture\\ holds {len(pics)} photos" + (", and the project has a video of the set-up" if video else "")
                             + ". Add --photo-revise yes or no, or run it in PowerShell to be asked.")
        via = "terminal"
        print(f"\nPhotos of the real device in {mdir / 'picture'}: {', '.join(q.name for q in pics) or 'none'}"
              + (f"; frames of a video of the set-up in {video}" if video else ""))
        while rev is None:
            r = ASK.ask_line(f"{PHOTO_Q} (yes / no) > ")
            if r is None:
                raise SystemExit("Stopped before round 0. Run the same command again.")
            r = r.strip().lower()
            rev = "yes" if r in ASK.YES else "no" if r in ASK.NO else None
    return {"photos": [q.name for q in pics], "question": PHOTO_Q, "answer": rev,
            "answered_by": "user", "via": via, "time": now()}


def step_link(md: Path) -> Path:
    return md / PureWindowsPath(read_json(md / "logs" / "session.json")["step"]).name


def revised_path(md: Path) -> Path:
    return md / f"{step_link(md).stem}_revised.step"


def base_step(md: Path) -> Path:
    r = revised_path(md)
    return r if r.exists() else step_link(md)


def inventory_sha(md: Path) -> str | None:
    try:
        return read_json(next((md / "work" / "inventory").rglob("inventory.json")))["source"]["sha256"]
    except (StopIteration, OSError, ValueError, KeyError):
        return None


def cad_check(md: Path) -> dict:
    b = base_step(md)
    rec = {"base": b.name, "base_sha256": sha256(b), "revised": revised_path(md).exists(),
           "revised_log": (md / "revised_log.txt").exists(), "inventory_sha256": inventory_sha(md)}
    rec["inventory_matches_base"] = rec["inventory_sha256"] == rec["base_sha256"]
    return rec


BUSY_TRIES, BUSY_WAIT_S = 20, 2.0


def move_aside(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        raise SystemExit(f"Could not move {src} to {dst.name}: a folder of that name is there already (left by an earlier run); nothing was moved.")
    for left in range(BUSY_TRIES - 1, -1, -1):  # a copy, a backup or a virus scan holds a file for a moment
        try:
            return os.rename(src, dst)
        except OSError as e:
            if not left:
                raise SystemExit(f"Could not move {src} ({e.strerror}): a file inside is in use, for example open in a viewer. "
                                 "Close that program and run the same command again.") from None
            time.sleep(BUSY_WAIT_S)


def ready_dirs(md: Path) -> list[str]:
    return [t for t in SEQ if (md / f"round{t}" / "READY").exists()]


STATE_TEXT = {"new": "not started", "build": "before final build", "done": "done", "failed0": "round 0 failed (--retry)",
              "contaminated": "contaminated: touched outside the work folder (--restart)"}


def state_text(st: str) -> str:
    if st in STATE_TEXT or st in AF.TEXT:
        return STATE_TEXT.get(st) or AF.TEXT[st]
    if st.startswith("answer"):
        return f"waiting for round {st[6:]} answers"
    if st.startswith("failedapply"):
        return f"session after round {st[11:]} failed (--retry)"
    return st


def blanks(path: Path) -> tuple[list[str], str | None]:
    try:
        doc = read_json(path)
    except json.JSONDecodeError as e:
        return [], f"JSON error {path.name} line {e.lineno} column {e.colno}: {e.msg}"
    return [q.get("id") for q in doc.get("questions") or [] if not ASK.has_answer(q)], None


def count_q(path: Path) -> int:
    return len(read_json(path).get("questions") or []) if path.exists() else 0


SERVER_SAYS = ("import asyncio, json; from fastmcp import Client; from cadtwin.rigid.server import mcp\n"
               "async def main():\n"
               "    async with Client(mcp) as c:\n"
               "        return [c.initialize_result.instructions, (await c.read_resource('rigid://contract'))[0].text]\n"
               "print(json.dumps(asyncio.run(main())))")


def guidelines_text(code: Path) -> str:
    if EXT.ENV:  # an extension can change what the tool says, and a session cannot read the tool's resources itself
        p = subprocess.run([str(PY), "-c", SERVER_SAYS], env=dict(clean_env(), PYTHONPATH=str(code / "src")), capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if p.returncode:
            raise SystemExit(f"The simulation tool did not give its guidelines: {p.stderr[-600:]}")
        instructions, schema = (x.strip() for x in json.loads(p.stdout.strip().splitlines()[-1]))
    else:
        server = (code / "src" / "cadtwin" / "rigid" / "server.py").read_text(encoding="utf-8")
        instructions = re.search(r'INSTRUCTIONS = """(.*?)"""', server, re.S).group(1).strip()
        schema = (code / "src" / "cadtwin" / "rigid" / "contract_schema.json").read_text(encoding="utf-8").strip()
    questions = (code / "docs" / "rigid_questions.md").read_text(encoding="utf-8").strip()
    return ("# Guidelines\n\nThe working guidelines of the rigid-body CAD tool `cadtwin-rigid` you can use. Where they "
            "mention asking the user, the person answers through the questionnaire files described in the task "
            "statement.\n\n## Working guidelines\n\n" + instructions +
            "\n\n## Contract format (rigid_contract.v2), rules and example\n\n```json\n" + schema + "\n```\n\n" + questions + "\n")


def kill_tree(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        return
    import psutil
    try:
        top = psutil.Process(pid)
        for p in [*top.children(recursive=True), top]:
            p.kill()
    except psutil.Error:
        pass


def records(path: Path) -> list:
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return [r for r in rows if isinstance(r, dict)]


PAUSE_FILE, PAUSE_POLL_S = "pause.json", 2
GO_ON = ("The person paused your session before the work was finished and has now started it again. What you made is still in the "
         "working directory. Go on from where you stopped and finish the steps of your instructions.")


def pause_asked(md: Path) -> Path | None:
    f = next((d / PAUSE_FILE for d in (md, *md.parents) if (d / "project.json").is_file()), None)
    return f if f is not None and f.is_file() else None


def wait_pause(md: Path, log: Log, what: str) -> float:
    f, t = pause_asked(md), time.time()
    if f is None:
        return 0.0
    log(f"Paused ({what}). What was made is kept; `resume` goes on from here.")
    while f.is_file():
        time.sleep(PAUSE_POLL_S)
    log(f"Resumed after {(time.time() - t) / 60:.1f} min of pause.")
    return time.time() - t


def freeze(pid: int, on: bool) -> bool:
    try:
        import psutil
        tree = [psutil.Process(pid), *psutil.Process(pid).children(recursive=True)]
    except Exception:
        return False
    for q in tree:
        try:
            q.suspend() if on else q.resume()
        except psutil.Error:
            pass
    return True


FORBIDDEN_PLACES, FORBIDDEN_WORDS = CFG["forbidden_places"], CFG["forbidden_words"]
CLAUDE_HOME = Path.home() / ".claude"


def posix(p: Path) -> str:
    s = str(p).replace("\\", "/")
    return "//" + s[0].lower() + s[2:] if len(s) > 1 and s[1] == ":" else s


def no_claude(md: Path) -> list[str]:
    """No command names Claude Code or its folder. The folder of a model whose key has the word in it (claude-opus-5-6) stays usable."""
    ends = ("", " *", ".*", "/*", "\\*", "_*", '"*', "'*", "-code*")
    return [r for w in ("claude", "Claude", "CLAUDE") for r in ((f"*.{w}*", *(f"*{w}{e}" for e in ends)) if w in md.name else (f"*{w}*",))]


def isolation_rules(md: Path) -> list[str]:
    root, module = md.parent.parent, md.parent
    others = [p for p in root.iterdir() if p.name != module.name] if root.is_dir() else []
    siblings = [p for p in module.iterdir() if p.name != md.name] if module.is_dir() else []
    read = [r for p in FORBIDDEN_PLACES for r in (posix(p), posix(p) + "/**")] + [
            posix(CLAUDE_HOME), posix(CLAUDE_HOME) + "/**", "~/.claude", "~/.claude/**"] + [r for p in others + siblings for r in (posix(p), posix(p) + "/**")]
    bash = ["*../*", "*/..*", "*cd ..*", "*ls ..*", *no_claude(md), "*run_interview*", "*path_audit*",
            "*module.json*", *(f"*{w}*" for w in FORBIDDEN_WORDS)]
    bash += [f"*{p.name}*" for p in others if ID_RE.match(p.name)] + [f"*{module.name}{sep}{p.name}*" for p in siblings for sep in ("/", "\\")]
    return [f"Read({r})" for r in read] + [f"Bash({b})" for b in bash]


FETCH = TOOL / "fetch.py"


def fetch_tool(md: Path, tag: str | None) -> None:
    f = md / "tools" / FETCH.name
    if web_on(md, tag):
        f.parent.mkdir(exist_ok=True)
        shutil.copy2(FETCH, f)
    else:
        f.unlink(missing_ok=True)


@contextlib.contextmanager
def fetch_desk(md: Path, on: bool):
    """Codex runs a session without a network: while it runs, its tools/fetch.py asks here for the PDFs it wants to save."""
    desk, over = md / FE.OUT / FE.DESK, threading.Event()
    shutil.rmtree(desk, ignore_errors=True)
    if not on:
        yield
        return
    desk.mkdir(parents=True)

    def work():
        while not over.wait(1):
            with contextlib.suppress(OSError):  # a file the session is just writing or removing: the next round takes it
                FE.serve(md)
    threading.Thread(target=work, daemon=True).start()
    try:
        yield
    finally:
        over.set()
        shutil.rmtree(desk, ignore_errors=True)


def needs_server(tag: str | None) -> bool:
    return not str(tag or "").startswith(WEB_TAGS)


def web_on(md: Path, tag: str | None) -> bool:
    if not str(tag or "").startswith(WEB_TAGS):
        return False
    for f in (md / "logs" / "session.json", module_info(md.parent)):
        try:
            if read_json(f).get("web") is False:
                return False
        except (OSError, ValueError):
            pass
    return True


PYTHON_AGAIN = "Use the Python interpreter {PYTHON} from here on, also where an earlier message of this session named another path.\n\n"


def told_python(L: Path, tag: str) -> str | None:
    try:
        return read_json(L / f"{tag}_run.json").get("python")
    except (OSError, ValueError):
        return None


def python_again(prompt: str, resume: bool, told: str | None, python: str) -> str:
    return PYTHON_AGAIN + prompt if resume and told != python else prompt


def claude_prompt(text: str) -> str:
    py = CX.python_exe(AGENT_ENV)
    if py[1:2] != ":":
        return text.replace("{SHELL}", "Bash").replace("{PYTHON}", f"`{py}`")
    bash = "/" + py[0].lower() + py[2:]
    return text.replace("{SHELL}", "Bash").replace("{PYTHON}", f"`{py}` (in Bash: `{bash}`)")


def conversation_here(sid: str | None) -> bool:
    """Whether Claude Code keeps the conversation of a session on this computer (the sessions run without CLAUDE_CONFIG_DIR). A project that
    came from another computer does not bring it; where the folder of conversations is not there at all, the session goes on as before."""
    return not sid or not CONVERSATIONS.is_dir() or any(CONVERSATIONS.glob(f"*/{sid}.jsonl"))


def session_cmd(md: Path, model: str, prompt: str, sid: str, resume: bool, tag: str | None = None) -> list[str]:
    cfg = md / "logs" / "mcp.json"
    servers = {"cadtwin-rigid": {
        "type": "stdio", "command": str(PY), "args": ["-u", "-m", "cadtwin.rigid.server"],
        "env": {"CADTWIN_STATE_DIR": str(md / "work" / "_jobs"), "PYTHONPATH": str(CODE / "src"),
                "CADTWIN_COACD_WORKERS": COACD_WORKERS, "CADTWIN_REVIEW": "1", **EXT.ENV}}}
    write_json(cfg, {"mcpServers": servers})
    tools = BASE_TOOLS + (WEB_TOOLS if web_on(md, tag) else [])
    draws = "_fix" if str(tag or "").startswith("chat0fix") else "_cad" if cad_edit(md, tag) and str(tag or "").startswith(("round0", "chat0")) else         "_concept" if str(tag or "").startswith(("concept", "reply_")) else ""
    return [str(CLAUDE_BIN), "-p", "--model", MODELS[model], "--effort", EFFORT,
            "--setting-sources", "", "--restricted",
            "--strict-mcp-config", "--mcp-config", str(cfg), "--tools", ",".join(tools),
            "--allowedTools", " ".join([*tools, "mcp__cadtwin-rigid"]),
            "--disallowedTools", *KILL_GUARD.split(" "), *isolation_rules(md),
            "--permission-mode", "acceptEdits", "--permission-prompts", "none", "--disable-slash-commands",
            "--max-turns", str(LIMITS["max_turns" + draws]), "--max-budget-usd", str(LIMITS["budget_usd" + draws]),
            *(["--resume", sid] if resume else ["--session-id", sid]),
            "--output-format", "stream-json", "--verbose", "--include-hook-events"]


def session_pictures(md: Path, tag: str = "") -> list[Path]:
    return pictures(md) if tag == "round0" or tag.startswith("chat0") else []


def codex_cmd(md: Path, model: str, sid: str | None, resume: bool, rnd: int | str) -> list[str]:
    tag = rnd if isinstance(rnd, str) else f"round{rnd}"
    return CX.session_cmd(md, MODELS[model], sid if resume else None,
                          md / "logs" / f"{tag}_last_message.txt", images=session_pictures(md, tag), py=PY, code=CODE,
                          state_dir=md / "work" / "_jobs", workers=COACD_WORKERS, web=web_on(md, tag))


def begun(L: Path, tag: str, sid: str) -> None:
    """Written as soon as the first session has its id, so that a process lost with the computer leaves a session that can go on."""
    write_json(L / "session.json", {**read_json(L / "session.json"), "session_id": sid, "last_tag": tag,
                                    "by": {"pid": os.getpid(), "started": LIVE._born()}})


def run_session(md: Path, mid: str, model: str, rnd: int, prompt: str, sid: str | None, resume: bool, log: Log,
                tag: str | None = None, prev_tag: str | None = None) -> dict:
    L = md / "logs"
    tg = tag or f"round{rnd}"
    if HARNESS[model] == "claude":
        check_usage()
    fetch_tool(md, tg)
    wait_pause(md, log, f"before the agent session {tg}")
    harness, handover = HARNESS[model], None
    if resume:
        before = L / f"{prev_tag or f'round{rnd - 1}'}_run.json"
        was = read_json(before).get("model_id") if before.is_file() else None
        if was and was != MODELS[model]:  # the agent was changed: a new session reads the folder instead of the old conversation
            handover, resume = was, False
            sid = str(uuid.uuid4()) if harness == "claude" else None
            prompt = HANDOVER + prompt
            log(f"The agent changed from {was} to {MODELS[model]}: a new session starts and reads what was made.")
        elif harness == "claude" and not conversation_here(sid):
            handover, resume, sid = "a conversation that is not on this computer", False, str(uuid.uuid4())
            prompt = HANDOVER + prompt
            log("The conversation of this module's agent is not on this computer (the project came from another one): a new session starts "
                "and reads what was made.")
    python = CX.python_exe(CX.AGENT_ENV_CODEX if harness == "codex" else AGENT_ENV)
    prompt = python_again(prompt, resume, told_python(L, prev_tag or f"round{rnd - 1}"), python)
    if harness == "codex":
        prompt = CX.codex_prompt(prompt)
        cmd = codex_cmd(md, model, sid, resume, tg)
        shown_cmd = cmd
    else:
        prompt = claude_prompt(prompt)
        cmd = session_cmd(md, model, prompt, sid, resume, tg)
        shown_cmd = cmd
    (L / f"{tg}_prompt.txt").write_bytes(prompt.encode("utf-8"))
    model_id = MODELS[model]
    meta = {"module": mid, "model": model, "model_id": model_id, "harness": harness, "round": rnd, "tag": tg, "session_id": sid,
            "resume": resume, **({"handover": {"from": handover}} if handover else {}), "effort": CX.CODEX_EFFORT if harness == "codex" else EFFORT, "cmd": shown_cmd, "python": python,
            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            "code_snapshot": {"path": str(CODE), "commit": code_commit(CODE)},
            "tool_sha256": tool_hashes(),
            "guidelines_sha256": sha256(md / "guidelines.md") if (md / "guidelines.md").exists() else None,
            "limits": LIMITS,
            "kill_guard": KILL_GUARD if harness == "claude" else "sandbox user (cannot stop the user's processes)",
            "start": now(), "mem_free_gb_start": free_gb()}
    if harness == "codex":
        meta["cli"] = {"path": str(CX.CODEX_BIN), "version": CX.CODEX_VERSION,
                       "sha256": sha256(CX.CODEX_BIN) if CX.CODEX_BIN.is_file() else None}
    meta["revision_mode"] = {"pictures": [{"name": q.name, "sha256": sha256(q)} for q in pictures(md)],
                             "attached": harness == "codex", "cad": "python" if cad_edit(md, tg) else None,
                             "cad_before": cad_check(md) if (md / "work" / "inventory").exists() else None}
    stream = L / f"{tg}_stream.jsonl"
    raw = L / f"{tg}_codex.jsonl" if harness == "codex" else stream
    log(f"Agent session started: {tg}, model {model_id}, session {sid or '(new Codex thread)'} (free memory {meta['mem_free_gb_start']} GB)")
    t0, idle, pauses, interrupted, stall = time.time(), 0.0, 0, False, None
    with LIVE.doing(None, md), fetch_desk(md, harness == "codex" and web_on(md, tg)), open(raw, "w", encoding="utf-8") as out, open(L / f"{tg}_stderr.txt", "w", encoding="utf-8") as err:
        def start(c: list, words: str) -> subprocess.Popen:
            q = subprocess.Popen(c, cwd=md, env=clean_env("codex") if harness == "codex" else clean_env(), stdin=subprocess.PIPE, stdout=out,
                                 stderr=err, text=True, encoding="utf-8")
            q.stdin.write(words)
            q.stdin.close()
            return q

        def go_on() -> tuple[list, str]:
            out.flush()
            seen = records(raw)
            if harness == "codex":
                thread = sid if resume else CX.summarize(seen)["thread_id"]
                return (codex_cmd(md, model, thread, True, tg), CX.codex_prompt(GO_ON)) if thread else (cmd, prompt)
            if any(e.get("type") == "assistant" for e in seen):
                return session_cmd(md, model, claude_prompt(GO_ON), meta["session_id"], True, tg), claude_prompt(GO_ON)
            if not resume:
                meta["session_id"] = str(uuid.uuid4())
            return session_cmd(md, model, prompt, meta["session_id"], resume, tg), prompt

        p = start(cmd, prompt)
        meta["claude_pid" if harness == "claude" else "codex_pid"] = p.pid
        rule, watch, said, read, stopped = usage_rule() if harness == "claude" else None, UsageWatch(raw), t0, t0, None
        alive, noted = LIVE.Watch(p.pid, raw, tg, harness), resume or not (L / "session.json").is_file()
        try:
            while True:
                try:
                    p.wait(timeout=min(PAUSE_POLL_S, USAGE_POLL_S) if rule else PAUSE_POLL_S)
                    break
                except subprocess.TimeoutExpired:
                    if not noted and (own := meta["session_id"] or CX.summarize(records(raw))["thread_id"]):
                        begun(L, tg, own)
                        noted = True
                    if time.time() - said >= 115:
                        said = time.time()
                        print(f"  running {(said - t0 - idle) / 60:.0f} min (record {raw.stat().st_size // 1024} KB)", flush=True)
                    if rule and time.time() - read >= USAGE_POLL_S:
                        read, stopped = time.time(), usage_over(watch.read(), rule["stop_at"])
                    if stopped or alive.stalled():
                        stall = None if stopped else alive.said()
                        kill_tree(p.pid)
                        p.wait()
                        break
                    if pause_asked(md):
                        kill_tree(p.pid)
                        p.wait()
                        gap = wait_pause(md, log, f"the agent session {tg}")
                        idle, pauses = idle + gap, pauses + 1
                        p = start(*go_on())
                        alive.resumed(p.pid, gap)
        except KeyboardInterrupt:
            interrupted = True
            kill_tree(p.pid)
            p.wait()
        if rule:
            meta["usage"] = watch.read()
            if stopped:
                meta["usage_stop"] = stopped
                log(f"The session was stopped: {stopped}. Run the same command with --retry after the reset.")
        if stall:
            meta["stalled"] = stall
            log(f"The agent session wrote nothing for {LIVE.STALL_MIN} min while the programs it started were idle, and was stopped: "
                "run the same step again (--retry).")
    meta.update(wall_sec=round(time.time() - t0 - idle, 1), exit=p.returncode, interrupted=interrupted, end=now(),
                **({"paused": {"times": pauses, "seconds": round(idle, 1)}} if pauses else {}))
    cx = None
    if harness == "codex":
        raw_events = records(raw)
        stream.write_bytes("\n".join(json.dumps(e, ensure_ascii=False) for e in CX.to_claude_stream(raw_events)).encode("utf-8"))
        cx = CX.summarize(raw_events)
        if not resume:
            meta["session_id"] = cx["thread_id"]
    events = records(stream)
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), None)
    results = [e for e in events if e.get("type") == "result"]
    tools, inputs = Counter(), []
    for e in events:
        if e.get("type") == "assistant":
            for blk in ((e.get("message") if isinstance(e.get("message"), dict) else {}).get("content") or []):
                if blk.get("type") == "tool_use":
                    tools[blk.get("name")] += 1
                    inputs.append({"name": blk.get("name"), "input": blk.get("input")})
    checks = {}
    if init:
        t = init.get("tools") or []
        checks = {"cli_version": CLI_VERSION in (None, init.get("claude_code_version")),
                  "builtin_tools": sorted(x for x in t if not x.startswith("mcp__")) == sorted(BASE_TOOLS + (WEB_TOOLS if web_on(md, tg) else [])),
                  "mcp_connected": {s["name"] for s in init.get("mcp_servers") or []} == {"cadtwin-rigid"}
                  and all(s.get("status") == "connected" for s in init.get("mcp_servers") or []),
                  "no_skills": not init.get("skills"), "model": init.get("model") == MODELS[model]}
    if cx is not None:
        items = cx["items"]
        checks = {"thread_started": bool(cx["thread_id"]), "same_thread": (cx["thread_id"] == sid) if resume else True,
                  **({"mcp_used": any(k.startswith("mcp__cadtwin-rigid__") for k in items)} if needs_server(tg) else {}),
                  "no_subagents_or_web": not any(k in items for k in ("collab_tool_call", *(() if web_on(md, tg) else ("web_search",)))),
                  "no_turn_errors": not cx["errors"]}
    pa = audit_stream(stream, md)
    hits = [f for f in pa["flagged"] if f["outcome"] == "reached"] + pa["results_showing_reference"]
    freed = None
    if pa["contaminated"]:
        import review as REV
        ok, freed = REV.isolation(md, tg, hits[:20], lambda m: log(m))
        if ok:
            write_json(L / f"CONTAMINATION_RELEASED_{tg}.json", {"round": rnd, "tag": tg, "time": now(), "reached": hits[:20], "review": freed})
            pa["contaminated"], pa["released_by_review"] = False, freed
        else:
            freed = None
    if pa["contaminated"]:
        write_json(L / "CONTAMINATED.json", {"round": rnd, "tag": tg, "time": now(), "reached": hits[:20],
                                              "note": "the session reached material outside its folder; start over with --restart"})
    limit = any(e.get("type") == "rate_limit_event" and (e.get("rate_limit_info") or {}).get("status") == "rejected"
                and not (e["rate_limit_info"].get("isUsingOverage") or e["rate_limit_info"].get("overageInUse"))
                for e in events) or any("hit your session limit" in str(r.get("result", "")).lower() for r in results) \
        or bool(meta.get("usage_stop"))
    resets = limit_resets(events, meta.get("usage"), rule["stop_at"] if rule and meta.get("usage_stop") else 1.0) if limit else None
    prev = L / f"{prev_tag or f'round{rnd - 1}'}_run.json"
    prev_cost = (read_json(prev).get("result") or {}).get("total_cost_usd") or 0 if resume and prev.exists() else 0
    total = results[-1].get("total_cost_usd") if results else None
    if cx is not None:
        limit = cx["usage_limit"]
        resets = AC.limit_resets(cx["thread_id"]) if limit else None
        isolation = {"sandbox": "codex elevated Windows sandbox (user CodexSandboxOffline)",
                     "filesystem": {":root": "read", ":workspace_roots (model folder)": "write"}, "network": "off",
                     "features_off": list(CX.FEATURES_OFF), "agents": "off", "web_search": "live" if web_on(md, tg) else "disabled", "skills": "off",
                     "user_config": "ignored", "rules": "ignored", "agents_md": "off"}
        result = {"num_turns": cx["turns"], "subtype": "error" if cx["errors"] else "success",
                  "total_cost_usd": None, "round_cost_usd": None,
                  "usage": cx["usage"], "errors": cx["errors"]}
    else:
        isolation = {"restricted": True, "rules": isolation_rules(md), "web": WEB_TOOLS if web_on(md, tg) else []}
        result = {"num_turns": sum(r.get("num_turns") or 0 for r in results), "subtype": results[-1].get("subtype") if results else None,
                  "total_cost_usd": total,
                  "round_cost_usd": round(total - prev_cost, 4) if total is not None else None,
                  "usage": {k: sum(((r.get("usage") or {}).get(k) or 0) for r in results)
                            for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")}}
    web = [{"search": (x["input"] or {}).get("query")} if x["name"] == "WebSearch" else {"page": (x["input"] or {}).get("url")}
           for x in inputs if x["name"] in WEB_TOOLS and isinstance(x["input"], dict)]
    web += [{"file": u} for x in inputs if isinstance(x["input"], dict)
            for u in re.findall(r"fetch\.py[\"']?\s+[\"']?(https?://[^\s\"']+)", str(x["input"].get("command") or ""))]
    if web:
        write_json(L / f"{tg}_web.json", web)
    meta.update(checks=checks, audit_hits=hits[:20], usage_limit=limit, **({"usage_resets": resets} if resets else {}), isolation=isolation, web_calls=len(web), isolation_review=freed,
                path_audit={k: pa[k] for k in ("tool_calls", "attempts_blocked", "reached", "contaminated")} | {"flagged": pa["flagged"][:30]}, process_kill=kill_audit(events, f"{md.parent.name}/{md.name}", str(md)),
                tool_calls=dict(tools), memory=None, result=result,
                problems=[k for k, v in checks.items() if not v] + (["no_init"] if not init and harness == "claude" else []) +
                (["contaminated_outside_paths"] if pa["contaminated"] else []) + (["usage_limit"] if limit else []) +
                (["interrupted"] if interrupted else []) + (["stalled"] if stall else []))
    write_json(L / f"{tg}_run.json", meta)
    if cx is not None:
        try:
            AC.add_to_run(L / f"{tg}_run.json")
            meta = read_json(L / f"{tg}_run.json")
        except Exception as e:
            log(f"API cost not computed: {e}", show=False)
    u = meta["result"].get("usage_round") or (cx or {}).get("usage") or {}
    cost = (f"this round cost ${meta['result']['round_cost_usd']}" if harness == "claude"
            else f"tokens in {u.get('input_tokens', 0):,} / out {u.get('output_tokens', 0):,}, "
                 f"API price ${meta['result'].get('round_cost_usd')}")
    log(f"Session ended: {tg}, {meta['wall_sec'] / 60:.1f} min, exit code {p.returncode}, {cost}"
        + (f", problems {meta['problems']}" if meta["problems"] else "")
        + (f", path audit: {pa['attempts_blocked']} attempts outside the work folder blocked" if pa["attempts_blocked"] else ""))
    said = (L / f"{tg}_stderr.txt").read_text(encoding="utf-8", errors="replace").strip().splitlines()
    if p.returncode and said and not (interrupted or stall):
        log(f"The session ended with an error: {said[-1][:400]}")
    if freed:
        log(f"The path audit flagged material outside the work folder; the review agent found none of it a real reach ({freed}): the session counts.")
    if pa["contaminated"]:
        log("Warning: this session touched material outside the work folder (contaminated). This model goes no further. "
            "Read logs\\CONTAMINATED.json and start again with --restart.")
    return meta


BUILD_CODE = ("import json,sys; from cadtwin.rigid.build import run_job\n"
              "try:\n r=run_job({'inventory_path':sys.argv[1],'contract_path':sys.argv[2],'output_dir':sys.argv[3],'review':True},"
              " lambda m: None); print(json.dumps({'ok':True}))\n"
              "except Exception as e:\n print(json.dumps({'ok':False,'error':str(e)[:800]}))\n")
BUILD_CODE_X = BUILD_CODE.replace("'review':True}", "'review':True,**json.loads(sys.argv[4])}")


def occurrence_ids(doc) -> set[str]:
    out = set()
    if isinstance(doc, dict):
        for k, v in doc.items():
            if k == "id" and isinstance(v, str) and v.startswith("occ:"):
                out.add(v)
            else:
                out |= occurrence_ids(v)
    elif isinstance(doc, list):
        for v in doc:
            out |= occurrence_ids(v)
    return out


def split_inventory(contract: Path, official: Path, md: Path) -> Path | None:
    try:
        want = {s.get("name") for s in read_json(contract).get("splits") or [] if s.get("status") == "confirmed"}
        sha = sha256(official)
        for cand in sorted((md / "work").rglob("inventory.json")) if want else []:
            inv = read_json(cand)
            if (inv.get("split_from") or {}).get("sha256") == sha and \
                    want <= {s.get("name") for s in inv.get("splits") or []}:
                return cand
    except (OSError, ValueError):
        pass
    return None


def build_inventory(md: Path, contract: Path) -> tuple[Path, str | None]:
    official = next((md / "work" / "inventory").rglob("inventory.json"))
    cut = split_inventory(contract, official, md)
    if cut:
        return cut, f"built with the inventory rigid_split cut, {cut.relative_to(md)}"
    try:
        wanted, base = occurrence_ids(read_json(contract)), read_json(official)
    except (OSError, ValueError):
        return official, None
    have = {o.get("occurrence_id") for o in base.get("occurrences") or []}
    missing = wanted - have
    if not missing:
        return official, None
    for cand in sorted((md / "work").rglob("*.json")):
        if cand == official or "contract" in cand.name:
            continue
        try:
            doc = read_json(cand)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict) or doc.get("schema") != "inventory.v1" or \
                (doc.get("source") or {}).get("sha256") != (base.get("source") or {}).get("sha256"):
            continue
        if wanted <= {o.get("occurrence_id") for o in doc.get("occurrences") or []}:
            return cand, (f"built with the agent's own inventory {cand.relative_to(md)}: the contract names {len(missing)} occurrences "
                          f"that only it has (e.g. {sorted(missing)[0]})")
    return official, None


def build_slot(who: str) -> tuple[RunLock, int]:
    told = 0.0
    while True:
        for i in range(1, BUILD_SLOTS + 1):
            lk = RunLock(who, f".build{i}")
            if lk.take():
                return lk, i
        if time.time() - told > 600:
            busy = "; ".join(RunLock("", f".build{i}").holder() for i in range(1, BUILD_SLOTS + 1))
            print(f"Waiting for a build slot ({BUILD_SLOTS} builds at a time over the machine): {busy}", flush=True)
            told = time.time()
        time.sleep(POLL_S)


def build(md: Path, contract: Path, out: Path, label: str, log: Log, extras: dict | None = None) -> dict:
    what = f"the simulation package of {module_id(md.parent)} ({label}): meshes, collision shapes and the review page"
    with LIVE.doing(f"Waiting for a build slot ({BUILD_SLOTS} builds at a time on this computer) to build {what}", md):
        slot, n = build_slot(f"{md.parent.name} {md.name} {label}")
    try:
        with LIVE.doing(f"Building {what}", md):
            return _build(md, contract, out, label, log, extras) | {"build_slot": n}
    finally:
        slot.release()


def _build(md: Path, contract: Path, out: Path, label: str, log: Log, extras: dict | None = None) -> dict:
    inv, inv_note = build_inventory(md, contract)
    if inv_note:
        log(f"Note: {inv_note}.")
    f = wait_free(log)
    log(f"Package build started ({label}, CoACD workers {COACD_WORKERS}, free memory {f} GB). A large model can take hours. "
        "Do not close this window until it ends (closing stops the build; run the same command again to build it again).")
    env = dict(clean_env(), PYTHONPATH=str(CODE / "src"), CADTWIN_COACD_WORKERS=COACD_WORKERS)
    t0 = time.time()
    code, more = (BUILD_CODE_X, [json.dumps(extras)]) if extras else (BUILD_CODE, [])
    p = subprocess.Popen([str(PY), "-c", code, str(inv), str(contract), str(out), *more], env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    said, idle = t0, 0.0
    try:
        while True:
            try:
                so, se = p.communicate(timeout=PAUSE_POLL_S)
                break
            except subprocess.TimeoutExpired:
                if time.time() - said >= 300:
                    said = time.time()
                    print(f"  building {(said - t0 - idle) / 60:.0f} min", flush=True)
                if pause_asked(md) and freeze(p.pid, True):
                    idle += wait_pause(md, log, f"the package build {label}")
                    freeze(p.pid, False)
    except KeyboardInterrupt:
        kill_tree(p.pid)
        so, se = p.communicate()
    res = (so.strip().splitlines() or [""])[-1]
    try:
        r = json.loads(res)
    except json.JSONDecodeError:
        r = {}
    ok = r.get("ok") is True
    written = (out / "contract" / "report.json").exists()
    failed = re.findall(r"'([^']+)'", (re.search(r"checks failed: \[(.*?)\]", r.get("error", "")) or [None, ""])[1]) \
        if not ok and written else []
    rec = {"label": label, "contract": str(contract), "contract_sha256": sha256(contract), "output_dir": str(out),
           "wall_sec": round(time.time() - t0 - idle, 1), "returncode": p.returncode, "ok": ok, "package_written": written,
           "checks_failed": failed, "result": res[:1000], "stderr_tail": se[-1500:], "coacd_workers": COACD_WORKERS, "end": now(),
           "inventory": str(inv), "inventory_note": inv_note, **({"env": dict(EXT.ENV)} if EXT.ENV else {})}
    if ok:
        msg = "success"
    elif written:
        msg = f"package built, {len(failed)} checks failed {failed} (shown in report.json and the review page)"
    else:
        msg = "failed (no package)"
    log(f"Package build ended ({label}): {msg}, {rec['wall_sec'] / 60:.1f} min")
    return rec


def check_pause(now: datetime | None = None) -> None:
    try:
        p = read_json(PAUSE)
        start, end = datetime.fromisoformat(p["from"]), datetime.fromisoformat(p["until"])
    except (OSError, ValueError, KeyError, TypeError):
        return
    if start <= (now or datetime.now().astimezone()) < end:
        raise SystemExit(f"Paused {start:%m-%d %H:%M} to {end:%H:%M} ({p.get('why', 'PAUSE.json')}): nothing new starts. "
                         f"Run the same command again after {end:%H:%M}; it goes on from the same step.")


USAGE, USAGE_SEEN, USAGE_POLL_S = TOOL / "USAGE.json", TOOL / "usage_seen.json", 15


def usage_rule() -> dict | None:
    try:
        r = read_json(USAGE)
        return {"stop_at": float(r["stop_at"]), "start_below": float(r.get("start_below", r["stop_at"]))}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def usage_reading(info: dict) -> dict:
    w = info.get("unifiedWindows") or {}
    if not w and info.get("rateLimitType") in ("five_hour", "seven_day") and info.get("utilization") is not None:
        w = {info["rateLimitType"]: info}
    return {"windows": {k: {"utilization": v.get("utilization"), "resets": v.get("resetsAt")} for k, v in w.items() if isinstance(v, dict)},
            "extra": bool(info.get("isUsingOverage") or info.get("overageInUse")),
            "extra_used": info.get("utilization") if info.get("rateLimitType") == "overage" else None}


def limit_resets(events: list, seen: dict | None, least: float = 1.0) -> float | None:
    """When the limit that stopped a Claude session is over: the reset time of the window that refused it, else of the latest one used to `least`."""
    for i in (e.get("rate_limit_info") or {} for e in reversed(events) if e.get("type") == "rate_limit_event"):
        if i.get("status") == "rejected" and i.get("resetsAt"):
            return i["resetsAt"]
    return max((w["resets"] for w in ((seen or {}).get("windows") or {}).values() if w.get("resets") and (w.get("utilization") or 0) >= least), default=None)


def limit_words(resets: float | None) -> str:
    return "usage limit of the plan" + (f" until {int(resets)}" if resets else "")


def usage_over(u: dict | None, at: float, when: float | None = None) -> str | None:
    if not u:
        return None
    live = {k: w for k, w in (u.get("windows") or {}).items() if when is None or not w.get("resets") or w["resets"] > when}
    if u.get("extra") and (when is None or live):
        return "the service bills extra usage beyond the plan"
    for k, w in live.items():
        if (w.get("utilization") or 0) >= at:
            end = f", it resets at {datetime.fromtimestamp(w['resets']):%m-%d %H:%M}" if w.get("resets") else ""
            return f"the {k} window of the plan is used to {w['utilization']:.2f} (limit of this tool {at:.2f}){end}"
    return None


def check_usage() -> None:
    rule = usage_rule()
    if not rule:
        return
    try:
        seen = read_json(USAGE_SEEN)
    except (OSError, ValueError):
        return
    why = usage_over(seen, rule["start_below"], time.time())
    if why:
        raise SystemExit(f"No session starts: {why}. Run the same command again after the reset.")


class UsageWatch:

    def __init__(self, stream: Path):
        self.stream, self.pos, self.rest, self.last = stream, 0, b"", None

    def read(self) -> dict | None:
        try:
            with open(self.stream, "rb") as f:
                f.seek(self.pos)
                data = f.read()
                self.pos = f.tell()
        except OSError:
            return self.last
        *lines, self.rest = (self.rest + data).split(b"\n")
        for line in lines:
            if b'"rate_limit_event"' in line:
                try:
                    u = usage_reading(json.loads(line).get("rate_limit_info") or {})
                except ValueError:
                    continue
                if u != self.last:
                    self.last = u
                    write_json(USAGE_SEEN, {"time": now(), **u})
        return self.last


RENDER_CODE = "import sys; from cadtwin.rigid.review import render_package; render_package(sys.argv[1])"


def reuse_review_build(md: Path, contract: Path, out: Path, log: Log, seats: Path | None = None) -> dict | None:
    recs = sorted((md / "logs").glob("build_review_*.json"), key=lambda p: p.stat().st_mtime)
    if not recs or any(p.stat().st_mtime > recs[-1].stat().st_mtime for p in (CODE / "src").rglob("*.py")):  # the tool changed since that build
        return None
    try:
        rec = read_json(recs[-1])
        src = Path(rec["output_dir"]) / "contract"
        inv, inv_note = build_inventory(md, contract)
        used = read_json(src / "report.json")["provenance"]["inputs"]
        if not (rec.get("ok") is True and rec["contract_sha256"] == sha256(contract) == used["contract"]["sha256"]
                and Path(rec["inventory"]) == inv and rec.get("env", {}) == EXT.ENV and used["inventory"]["sha256"] == sha256(inv)
                and (used.get("seats") or {}).get("sha256") == (sha256(seats) if seats else None)):
            return None
        files = read_json(src / "manifest.json")["files"]
        if not files or any(sha256(src / f["path"]) != f["sha256"] for f in files if f["path"] != "manifest.json"):
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    t0 = time.time()
    shutil.copytree(src, out / "contract", ignore=shutil.ignore_patterns("review"))
    p = subprocess.run([str(PY), "-c", RENDER_CODE, str(out / "contract")], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=dict(clean_env(), PYTHONPATH=str(CODE / "src")))
    if p.returncode or not (out / "contract" / "review" / "review.html").exists():
        shutil.rmtree(out, ignore_errors=True)
        log(f"Could not reuse the review-page build ({rec['label']}): building the final result as usual.", show=False)
        return None
    wall = round(time.time() - t0, 1)
    log(f"Final result: the package of the last review-page build ({rec['label']}) is reused, same contract and "
        f"inventory (sha256 checked); only the review page was written again, {wall / 60:.1f} min.")
    return {"label": "final result", "contract": str(contract), "contract_sha256": rec["contract_sha256"],
            "output_dir": str(out), "wall_sec": wall, "returncode": 0, "ok": True, "package_written": True,
            "checks_failed": [], "result": '{"ok": true}', "stderr_tail": p.stderr[-1500:],
            "coacd_workers": COACD_WORKERS, "end": now(), "inventory": str(inv), "inventory_note": inv_note,
            "reused_review_build": {"record": recs[-1].name, "label": rec["label"], "output_dir": rec["output_dir"],
                                    "end": rec["end"], "wall_sec": rec["wall_sec"]}}


def final_build(md: Path, log: Log) -> bool:
    check_pause()
    res, W = md / "result", md / "work"
    res.mkdir(exist_ok=True)
    tmp = W / "final_build"
    if tmp.exists():
        shutil.move(str(tmp), str(W / f"final_build_failed_{AF.stamp()}"))
    AF.couple(md, log)
    shutil.copy2(W / "contract.json", W / "contract_final.json")
    seats = AF.seats_file(md)
    rec = reuse_review_build(md, W / "contract_final.json", tmp, log, seats) \
        or build(md, W / "contract_final.json", tmp, "final result", log, {"seats_path": str(seats)} if seats else None)
    write_json(md / "logs" / "build_result.json", rec)
    pkg = tmp / "contract"
    if not ((rec["ok"] or rec["package_written"]) and pkg.is_dir()):
        log("The final build failed. See logs\\build_result.json. To try again, run the same command again.")
        return False
    if (res / "package").exists():
        shutil.move(str(res / "package"), str(res / f"package_old_{AF.stamp()}"))
    shutil.move(str(pkg), str(res / "package"))
    shutil.copy2(W / "contract.json", res / "contract.json")
    for extra in ("contract.history", "contract.log.jsonl"):
        src = W / extra
        if src.is_dir():
            shutil.copytree(src, res / extra, dirs_exist_ok=True)
        elif src.exists():
            shutil.copy2(src, res / extra)
    ms = AF.measure_record(md)
    for k in SEQ + tuple(m["round"] for m in ms):
        a = md / f"round{k}" / "applied.json"
        if a.exists():
            shutil.copy2(a, res / f"applied_round{k}.json")
    cad = cad_check(md)
    if not cad["inventory_matches_base"]:
        log(f"Note: the build inventory is not the inventory of {cad['base']} (logs\\build_result.json).")
    never = None
    if ready_dirs(md):
        last = md / f"round{ready_dirs(md)[-1]}" / "deferred.json"
        if last.exists():
            never = {"file": str(last.relative_to(md)), "count": len(read_json(last).get("deferred") or [])}
            shutil.copy2(last, res / "never_asked.json")
            log(f"Note: {never['count']} questions over the limit of {question_cap(md)} were never asked; their values stay open "
                "(result\\never_asked.json).")
    AF.review_record(md)
    AF.open_values(md)
    corr, own = AF.correction_record(md), AF.session(md).get("extensions")
    write_json(res / "DONE", {"time": now(), "contract_sha256": sha256(res / "contract.json"), "build": rec,
                              "cad": cad, **({"never_asked": never} if never else {}),
                              **({"corrections": corr} if corr else {}), **({"extensions": own} if own else {}),
                              **({"measurements": ms} if ms else {})})
    if rec["checks_failed"]:
        log(f"Note: checks failed in the final package {rec['checks_failed']} (shown in result\\package\\report.json and the review page)")
    return True


def picture_note(md: Path, harness: str) -> str:
    pics = pictures(md)
    if not pics:
        return ""
    how = "they are also attached to this message" if harness == "codex" else "open each with the Read tool"
    return f"{len(pics)} files: {', '.join(q.name for q in pics)}; {how}"


def next_sub(t: str) -> str | None:
    fam, _, n = t.partition("_")
    k = int(n or 0)
    return f"{fam}_{k + 1}" if k < SUBS else None


def is_cad_question(q: dict) -> bool:
    return q.get("rule") in ("split", "broken", "floating", "support")


def question_cap(md: Path) -> int | None:
    return module_facts(md.parent).get("question_cap", QUESTION_CAP) or None


def cap_round(md: Path, t: str, carried=()) -> dict:
    rd, full = md / f"round{t}", md / "logs" / f"questions_full_round{t}"
    if not full.exists():
        full.mkdir(parents=True)
        for p in PARTS:
            shutil.copy2(rd / f"{p}.json", full / f"{p}.json")
    docs = {p: read_json(full / f"{p}.json") for p in PARTS}
    skip = set(carried)
    asked = [(p, i, q) for p in PARTS for i, q in enumerate(docs[p].get("questions") or [])
             if not (p == "dynamics" and q.get("id") in skip)]
    order = sorted(asked, key=lambda x: (not is_cad_question(x[2]), PARTS.index(x[0]), x[1]))
    cap = question_cap(md) or len(order)
    keep, rest = {(p, i) for p, i, _ in order[:cap]}, order[cap:]
    rec = {"time": now(), "cap": question_cap(md), "written": len(order), "asked": len(order) - len(rest),
           "cad_questions": sum(1 for _, _, q in order if is_cad_question(q)), "carried_not_asked": len(skip),
           "deferred": [{"part": p, "id": q.get("id"), "rule": q.get("rule"), "asked_by": q.get("asked_by"),
                         "question": q.get("question")} for p, _, q in rest]}
    if rest:
        for p in PARTS:
            docs[p]["questions"] = [q for i, q in enumerate(docs[p].get("questions") or [])
                                    if (p, i) in keep or (p == "dynamics" and q.get("id") in skip)]
            write_json(rd / f"{p}.json", docs[p])
        write_json(rd / "deferred.json", rec)
    write_json(md / "logs" / f"questions_cap_round{t}.json", rec)
    return rec


def ensure_cap(md: Path, t) -> None:
    rd = md / f"round{t}"
    if (md / "logs" / f"questions_cap_round{t}.json").exists() or not (rd / "kinematics.json").exists():
        return
    if any(ASK.has_answer(q) for p in PARTS for q in read_json(rd / f"{p}.json").get("questions") or []):
        return
    cap_round(md, str(t), carry_skips(md, str(t)) if str(t) != "0" else [])


def keep_cad_version(md: Path, label: str) -> None:
    r = revised_path(md)
    if r.exists():
        d = md / "logs" / "cad_versions"
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy2(r, d / f"{label}_{sha256(r)[:12]}.step")


def set_aside(md: Path, tags: list[str], why: str) -> None:
    stamp = AF.stamp()
    for t in tags:
        d = md / f"round{t}"
        if d.exists():
            shutil.move(str(d), str(md / "work" / f"round{t}_{why}_{stamp}"))


def carry_skips(md: Path, t: str) -> list[str]:
    earlier = {}
    for x in SEQ[:SEQ.index(t)]:
        f = md / "logs" / f"answers_round{x}" / "dynamics.json"
        if f.exists():
            for q in read_json(f).get("questions") or []:
                earlier[(q.get("id"), q.get("question"))] = q
    ids = [q.get("id") for q in read_json(md / f"round{t}" / "dynamics.json").get("questions") or []
           if (e := earlier.get((q.get("id"), q.get("question")))) is not None and not ASK.has_answer(e)]
    if ids:
        write_json(md / f"round{t}" / "carried_skips.json", {"time": now(), "ids": ids,
                                                             "why": "left empty by the person in an earlier interview, asked again unchanged"})
    return ids


def receive_answers(md: Path, t, note: str | None, model: str, retry: bool, by: str | None = None) -> None:
    rd = md / f"round{t}"
    if by and not retry:
        for part in PARTS:
            d = read_json(rd / f"{part}.json")
            for q in d.get("questions") or []:
                if not ASK.has_answer(q):
                    q["answered_by"] = "unattended"
                    if part == "kinematics":
                        q["answer"] = "unknown"
                elif q.get("answered_by") != "proposal":
                    q["answered_by"] = "unattended"
                q["seen"] = False
            write_json(rd / f"{part}.json", d)
        note = note or f"sent by {by} in the person's place; no person looked at the answers"
    empty, err = blanks(rd / "kinematics.json")
    if err:
        raise SystemExit(err)
    if empty:
        print(f"{rd / 'kinematics.json'} has {len(empty)} questions without an answer (write \"unknown\" if you do not know):")
        for i in empty:
            print(f"  - {i}")
        raise SystemExit(1)
    _, err = blanks(rd / "dynamics.json")
    if err:
        raise SystemExit(err)
    if retry:
        return
    term = ASK.terminal_seconds(md, t)
    spent = f" · about {term['seconds_on_questions'] / 60:.0f} min spent on the questions in the terminal" if term else ""
    while console(sys.stdin) and not (note or "").strip():
        note = ASK.ask_line(f"Round {t} one-line memo (source material, time taken{spent}): ")
        if note is None:
            raise SystemExit("Ended without a memo. The answers are saved; run the same command again and the memo is asked first.")
    note = note or ""
    with open(md / "notes.txt", "a", encoding="utf-8") as f:
        f.write(f"{now()} round{t} {MODELS[model]}: {note.strip()}\n")
    keep = md / "logs" / f"answers_round{t}"
    keep.mkdir(parents=True, exist_ok=True)
    for part in PARTS:
        shutil.copy2(rd / f"{part}.json", keep / f"{part}.json")
    write_json(keep / "received.json", {"time": now(), "note": note.strip(), "by": by or "person",
                                        "sha256": {p: sha256(rd / f"{p}.json") for p in PARTS},
                                        "dynamics_empty": len(blanks(rd / "dynamics.json")[0]),
                                        "dynamics_questions": count_q(rd / "dynamics.json"),
                                        "entered": "terminal" if term else "file", "terminal": term})


def restore_answers(md: Path, t, tag: str, log: Log) -> None:
    rd, keep = md / f"round{t}", md / "logs" / f"answers_round{t}"
    changed = [p for p in PARTS if sha256(rd / f"{p}.json") != sha256(keep / f"{p}.json")]
    if not changed:
        return
    moved = md / "logs" / f"answers_round{t}_changed_by_agent"
    moved.mkdir(parents=True, exist_ok=True)
    for part in PARTS:
        shutil.copy2(rd / f"{part}.json", moved / f"{part}.json")
        shutil.copy2(keep / f"{part}.json", rd / f"{part}.json")
    meta = read_json(md / "logs" / f"{tag}_run.json")
    write_json(md / "logs" / f"{tag}_run.json", meta | {"answer_files_changed_by_agent": changed})
    log(f"Warning: the agent changed an answer file ({changed}); the person's file was restored ({moved.name}).")


def rename_logs(md: Path, tag: str) -> None:
    stamp = AF.stamp()
    ends = ("run.json", "stream.jsonl", "codex.jsonl", "stderr.txt", "prompt.txt", "last_message.txt")
    for f in (md / "logs").glob(f"{tag}_*"):
        if f.name[len(tag) + 1:] in ends:
            f.rename(f.with_name(f"{tag}_failed_{stamp}_" + f.name[len(tag) + 1:]))


def status(root: Path) -> None:
    mods = sorted(p for p in root.iterdir() if p.is_dir() and ID_RE.match(p.name))
    print(f"{'module':<28} " + " ".join(f"{m:<24}" for m in MODELS))
    for m in mods:
        cells = []
        for model in MODELS:
            md = m / model
            if not md.exists():
                cells.append("not started")
                continue
            st = AF.state(md)
            txt = state_text(st)
            if st.startswith("answer"):
                k = st[6:]
                e, err = blanks(md / f"round{k}" / "kinematics.json")
                txt += f" (blank {len(e)}/{count_q(md / f'round{k}' / 'kinematics.json')})" if not err else " (JSON error)"
            runs = sorted((md / "logs").glob("round*_run.json"))
            cost = (read_json(runs[-1]).get("result") or {}).get("total_cost_usd") if runs else None
            cells.append(txt + (f" ${cost:.2f}" if cost else ""))
        print(f"{m.name:<28} " + " ".join(f"{c:<24}" for c in cells))


class RunLock:

    def __init__(self, who: str, lane: str = "", folder: Path | None = None):
        self.who, self.fh, self.lane, self.dir = who, None, lane, folder or LOCKS

    @property
    def held(self) -> bool:
        return self.fh is not None

    def holder(self) -> str:
        f = self.dir / f".run.lock{self.lane}.info"
        return f.read_text(encoding="utf-8").strip() if f.exists() else ""

    def take(self, wait: bool = False) -> bool:
        self.dir.mkdir(parents=True, exist_ok=True)
        fh = open(self.dir / f".run.lock{self.lane}", "a+")
        told = 0.0
        marker = self.dir / f".run.waiting{self.lane}"
        while True:
            try:
                fh.seek(0)
                if os.name == "nt":
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if not wait:
                    fh.close()
                    return False
                if not told:
                    marker.write_text(f"{self.who} pid {os.getpid()} since {now()}", encoding="utf-8")
                if time.time() - told > 600:
                    print(f"Waiting for another run to end ({self.holder()}). Your answers are saved. Close the window if you do not want to wait. "
                          "Run the same command later and it continues from the answer check.", flush=True)
                    told = time.time()
                try:
                    time.sleep(POLL_S)
                except KeyboardInterrupt:
                    fh.close()
                    self._unmark(marker)
                    raise SystemExit("Stopped waiting. Your answers are saved. Run the same command again later.") from None
        self._unmark(marker)
        self.fh = fh
        (self.dir / f".run.lock{self.lane}.info").write_text(f"{self.who} pid {os.getpid()} since {now()}", encoding="utf-8")
        return True

    @staticmethod
    def _unmark(marker: Path) -> None:
        try:
            if marker.exists() and f"pid {os.getpid()} " in marker.read_text(encoding="utf-8"):
                marker.unlink()
        except OSError:
            pass

    def release(self) -> None:
        if self.fh is None:
            return
        try:
            self.fh.seek(0)
            if os.name == "nt":
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        self.fh.close()
        self.fh = None


HELD: list[RunLock] = []


def main() -> int:
    try:
        return _main()
    finally:
        while HELD:
            HELD.pop().release()


def _main() -> int:
    try:
        sys.stdout.reconfigure(errors="replace")
    except AttributeError:
        pass
    ap = argparse.ArgumentParser(description="cadtwin interview harness (the next step of one module and model per call)")
    ap.add_argument("target", help="module id (A01 ...) or 'status'")
    ap.add_argument("--model", choices=MODELS)
    ap.add_argument("--root", type=Path, help="the folder that holds the module folders (default: the current folder)")
    ap.add_argument("--note", help="the one-line note for notes.txt (otherwise the tool asks)")
    ap.add_argument("--retry", action="store_true", help="run the last failed step again")
    ap.add_argument("--restart", action="store_true", help="start this model over; the old folder is moved to <module>\\_old\\")
    ap.add_argument("--yes", action="store_true", help="do not ask before --restart")
    ap.add_argument("--prepare", action="store_true",
                    help="only the steps that need no person: agent sessions and review pages, no questions")
    ap.add_argument("--photo-revise", choices=("yes", "no"),
                    help="a module with a STEP file and photos: revise the CAD from them in round 0 (otherwise the tool asks)")
    ap.add_argument("--reply", help="one reply in round 0, round 2 or a live check, without a terminal; the agent answers and the run ends")
    ap.add_argument("--submit", action="store_true", help="round 1: the person has looked at the proposed answers and submits the questionnaire")
    ap.add_argument("--by", help="who sends the answers when it is not the person (a test run without a person): recorded, and no answer counts as looked at")
    ap.add_argument("--fix", help="round 0: a JSON file of chosen cautions and parts ({\"items\": [{\"caution\" | \"part\", \"how\"}]}); only those are changed")
    ap.add_argument("--proceed", action="store_true",
                    help="round 0 or round 2 without a terminal: no (more) change, go on to the next step")
    ap.add_argument("--correct", help="a finished run: the person's correction after the simulation check opens a "
                                      "correction round (the old result is kept as result_before_c<k>)")
    ap.add_argument("--measure", help="a finished run: a measure_table.v1 file (values measured from a video or a "
                                      "datasheet) opens a measurement round m<k> through the MCP (old result: result_before_m<k>)")
    ap.add_argument("--until", choices=("cad",), help=argparse.SUPPRESS)
    ap.add_argument("--lane", type=int, choices=range(1, LANES + 1), default=1, metavar=f"1-{LANES}",
                    help="one run at a time in a lane; --lane 2 or 3 runs next to lane 1")
    a = ap.parse_args()
    root = (a.root or Path.cwd()).resolve()
    if a.target.lower() == "status":
        status(root)
        return 0
    if not a.model:
        raise SystemExit("Add --model opus, --model sonnet or --model gpt.")
    mdir = find_module(root, a.target)
    md = mdir / a.model
    if a.prepare:
        st_p = "new" if a.restart or not md.exists() else AF.state(md)
        if st_p not in ("new", "failed0", "prep1", "failedprep1", "open2"):
            print(f"{mdir.name} / {a.model}: not prepared (state {state_text(st_p)}).")
            return 0
        if st_p.startswith("failed") and not a.retry:
            print(f"{mdir.name} / {a.model}: {state_text(st_p)}. To prepare it again use --prepare --retry.")
            return 1
    mlock = RunLock(f"{mdir.name} {a.model} lane {a.lane}", f".{mdir.name}.{a.model}", LOCKS / ".model_locks")
    if not mlock.take():
        raise SystemExit(f"Another run is in progress for {mdir.name} / {a.model} (another window or lane): {mlock.holder()}\n"
                         "  Run the same command again after it ends.")
    HELD.append(mlock)
    interactive = console(sys.stdin)
    lock = RunLock(f"{mdir.name} {a.model}", lane(a.lane))
    who = f"{mdir.name} / {a.model}"
    st0 = AF.state(md) if md.exists() else "new"
    if st0.startswith("answer") and not (a.restart or a.retry) and interactive:
        k = st0[6:]
        empty, err = blanks(md / f"round{k}" / "kinematics.json")
        if err:
            raise SystemExit(err)
        if (md / f"round{k}" / "review" / "review.html").exists() or not empty:
            Log(md)(f"command: {' '.join(sys.argv[1:])} | state {st0} | terminal interview (outside the lock)", show=False)
            ensure_cap(md, k)
            if not ASK.ask_round(md, k, who):
                return 0
            lock.take(wait=True)
    photo = photo_answers(mdir, a, interactive) if a.restart or st0 == "new" or (st0 == "failed0" and a.retry) else None
    if not lock.held and not lock.take():
        raise SystemExit(f"Another run is in progress (only one at a time in lane {a.lane}): {lock.holder()}\n  Run the same command again after it ends. "
                         "If a questionnaire to answer already exists, the questions start at once without waiting.")
    below_normal()
    cap = MemCap(mem_cap_gb())
    cap.assign_self()
    if a.restart and md.exists():
        if not a.yes and input(f"{md} will be moved to {mdir / '_old'} and everything starts again. Continue? (yes): ").strip() != "yes":
            return 1
        move_aside(md, mdir / "_old" / f"{a.model}_{AF.stamp()}")
    md.mkdir(parents=True, exist_ok=True)
    log = Log(md)
    try:
        return AF.loop(mdir, md, a, log, lock, interactive, photo)
    finally:
        rep = cap.report()
        log(f"peak memory {rep.get('peak_job_memory_gb')} GB (cap {rep.get('mem_cap_gb', MEM_CAP_GB):.0f} GB, cap reached {rep.get('mem_cap_hits')} times)", show=False)
        write_json(md / "logs" / f"memory_{AF.stamp()}.json", rep)
        lock.release()


if __name__ == "__main__":
    sys.exit(main())
