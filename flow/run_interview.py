r"""cadtwin interview harness: drive one coding agent through the three rounds for one module, one step per call.

    python run_interview.py <ID> --model opus|sonnet|gpt    the next step of that module and model
    python run_interview.py status                          progress of every module and model
    ... <ID> --model opus --retry      run the last failed step again
    ... <ID> --model opus --restart    start that model over (the old folder is moved to <module>\_old\, not deleted)
    ... <ID> --model opus --prepare    only the steps that need no person (agent sessions, review pages)

<ID> is the module id (the folder name up to the first "_", for example A01) or the folder name. The module folders
are in the current folder, or in --root. The flow is in aflow.py:
  round 0  the agent makes or revises the CAD from one request (a text, photos, or a STEP file with photos) and asks
           nothing; the person may then ask for changes; an empty line or --proceed goes on. A module with a STEP file
           and no photos starts at round 1.
  round 1  the agent drafts the rigid-body contract and writes a questionnaire; the tool shows at most 25 questions,
           the person answers them in this window (ask.py) and the same session applies the answers. Sub-rounds 1_1
           and 1_2 follow when the answers change the model.
  round 2  optional: the person looks at the review page and asks for fixes, or goes on. Then the tool builds the
           final package into result\.
A call does the steps it can and stops where the person is needed; the same command goes on from there. The run lock
is free while the person answers, and the window can be closed at any question. Sessions run at BelowNormal priority,
one at a time in a lane (lock), each after FREE_GB of memory are free, with a time limit and a memory cap over the
process tree. opus and sonnet run through Claude Code, gpt through the Codex CLI (codex_harness.py): the same prompts,
MCP server and limits. Paths of this machine come from paths.json (paths.py).
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import msvcrt
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

TOOL = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOL))
import aflow as AF  # noqa: E402
import api_cost as AC  # noqa: E402
import ask as ASK  # noqa: E402
import codex_harness as CX  # noqa: E402
from kill_audit import audit as kill_audit  # noqa: E402
from memcap import MemCap  # noqa: E402
from path_audit import audit_stream  # noqa: E402
from paths import CFG  # noqa: E402

AF.RI = sys.modules[__name__]

# ---- settings (the same for every module; recorded in every run file) ----
CODE = CFG["code"]  # the cadtwin code root: its src is on PYTHONPATH of the MCP server and the builds
CODE_M = CFG["code_measure"]  # the code root a module stays on after a measurement round
PY = CFG["python"]  # runs the MCP server and the builds
AGENT_ENV = CFG["agent_env"]  # the agent's Python environment (named in the prompt)
CLAUDE_BIN = CFG["claude_bin"]
CLI_VERSION = CFG["claude_version"]  # when set, a session of another CLI version is recorded as a problem
LOCKS, PAUSE, ORDER_FILE = TOOL, TOOL / "PAUSE.json", TOOL / "model_order.json"
MODELS = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5", "gpt": "gpt-6.1-sol"}
HARNESS = {"opus": "claude", "sonnet": "claude", "gpt": "codex"}
EFFORT = "high"
BASE_TOOLS = ["Bash", "Edit", "Glob", "Grep", "Read", "Write"]
WEB_TOOLS = ["WebFetch", "WebSearch"]  # a session that designs looks things up: papers, devices, catalogue parts
WEB_TAGS = ("concept", "reply_", "round0", "chat0")
KILL_GUARD = "Bash(taskkill:*) Bash(Stop-Process:*) Bash(pkill:*) Bash(killall:*)"
LIMITS = {"max_turns": 120, "budget_usd": 15.0, "timeout_min": 120,
          "max_turns_cad": 600, "budget_usd_cad": 40.0,  # _cad: a session that draws the CAD (round 0 and its changes)
          "max_turns_fix": 150, "budget_usd_fix": 15.0, "timeout_min_fix": 20,  # _fix: one that fixes chosen parts of it
          "max_turns_concept": 300, "budget_usd_concept": 30.0}  # _concept: stage 1, which looks up methods, devices and parts
FREE_GB, MEM_CAP_GB, COACD_WORKERS, BUILD_TIMEOUT_H = 7.0, 10.0, "3", 12
BUILD_SLOTS, POLL_S = 2, 20  # review-page and final builds at once over the machine (COACD_WORKERS each)
LANES = 16  # lanes a command may name; how many modules run at once is `parallel` in paths.json
PARTS = ("kinematics", "dynamics")
ID_RE = re.compile(r"^([A-Za-z]+\d+)(?:_.*)?$")  # a module folder is <ID>_<name>; the id is letters, then digits
SUBS = 2
SEQ = AF.QUESTIONNAIRES
PICTURE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif")
QUESTION_CAP = AF.CAP
PHOTO_Q = "Revise the CAD from the photos before round 0?"
CREATE_Q = "Make the CAD from the input in round 0 (no CAD is given)?"
TEXT_FILE = "description.txt"  # the written input of a module made from text: <module>\text\description.txt
ON_BEHALF = "claude_on_behalf_of_user (test setup: the user looked at the photos and approved)"


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def write_json(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"))


def free_gb() -> float:
    class MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = MS()
    m.dwLength = ctypes.sizeof(MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return round(m.ullAvailPhys / 2 ** 30, 2)


def below_normal() -> None:
    k = ctypes.windll.kernel32
    k.SetPriorityClass(k.GetCurrentProcess(), 0x00004000)  # BELOW_NORMAL_PRIORITY_CLASS; children inherit it


def console(stream) -> bool:
    mode = ctypes.c_uint32()  # NUL passes isatty() but is not a console
    return bool(stream and stream.isatty()
                and ctypes.windll.kernel32.GetConsoleMode(msvcrt.get_osfhandle(stream.fileno()), ctypes.byref(mode)))


def code_for(md: Path) -> Path:
    return CODE_M if any((md / "logs").glob("measure_m*.json")) else CODE


def code_commit(code: Path) -> str | None:
    """The commit of a code root: COMMIT.txt of a `git archive` copy, else the HEAD of a checkout."""
    f = code / "COMMIT.txt"
    if f.exists():
        return f.read_text(encoding="utf-8").strip()
    if not any((d / ".git").exists() for d in (code, code.parent)):  # the repository is this folder or the one above
        return None
    try:
        p = subprocess.run(["git", "-C", str(code), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout.strip() if p.returncode == 0 and p.stdout.strip() else None


def lane(n: int = 1) -> str:
    """The lock name of a lane (--lane): one run at a time in each."""
    return "" if n == 1 else f".{n}"


def tool_hashes() -> dict:
    files = [*sorted(TOOL.glob("*.py")), TOOL / "answer_guide_en.md", TOOL / "api_prices.json"]
    out = {f.relative_to(TOOL).as_posix(): sha256(f) for f in files}
    out |= {f"{d.parent.name}/prompts/{f.name}": sha256(f) for d in AF.PROMPT_DIRS for f in sorted(d.glob("*.md"))}
    return out | ({ORDER_FILE.name: sha256(ORDER_FILE)} if ORDER_FILE.exists() else {})


class Log:
    def __init__(self, md: Path):
        self.path = md / "logs" / "run.log"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, msg: str, show: bool = True) -> None:
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(f"{now()} {msg}\n")
        if show:
            print(msg, flush=True)


def wait_free(log: Log) -> float:
    while (f := free_gb()) < FREE_GB:
        log(f"Free memory {f} GB: waiting until {FREE_GB:.0f} GB is free (checked every 2 minutes).")
        time.sleep(120)
    return f


def clean_env(harness: str = "claude") -> dict:
    env = {k: v for k, v in os.environ.items()
           if not (k.upper().startswith("CLAUDE") or k.upper().startswith("MCP_") or k.upper() == "VIRTUAL_ENV")}
    env.update({"CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "DISABLE_AUTOUPDATER": "1",
                # no cross-session messaging: the session neither lists other sessions nor takes their messages
                "CLAUDE_CODE_HARBOR_KITE": "0"})
    if harness == "codex":
        env = {k: v for k, v in env.items() if not k.upper().startswith("CODEX_")}
        env["CODEX_MANAGED_BY_NPM"] = "1"  # what the npm launcher sets for this binary
        env["PATH"] = str(CX.AGENT_ENV_CODEX / "Scripts") + os.pathsep + env.get("PATH", "")
        return env
    env["PATH"] = str(AGENT_ENV / "Scripts") + os.pathsep + env.get("PATH", "")
    return env


# ---- module and model folders ----
def module_id(mdir: Path) -> str:
    return mdir.name.split("_")[0]


def again(mdir: Path, model: str) -> str:
    """The command that goes on with a run, as shown to the person."""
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
    """The module file. Its keys are all optional: step_file, step_sha256, create_from, reference, extra_rounds."""
    return mdir / "module.json"


def module_facts(mdir: Path) -> dict:
    f = module_info(mdir)
    return read_json(f) if f.exists() else {}


def create_from(mdir: Path) -> dict | None:
    """A module without CAD: round 0 makes the CAD from its photos (picture\\) or from its text (text\\description.txt),
    as set by "create_from" in the module file."""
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
    """Round 0 of this run makes the CAD or revises it (from text, from photos, or a STEP file revised from photos)."""
    try:
        return bool((read_json(md / "logs" / "session.json").get("revision_mode") or {}).get("cad_revision_before_round0"))
    except (OSError, ValueError):
        return False


def cad_edit(md: Path, tag: str | None = None) -> bool:
    """Whether a session may change the CAD. The CAD is Python code (work/cad/build.py, written with tools/cadkit.py), so
    no program has to be started and sessions of different modules change their CADs side by side. Every session of a
    run whose round 0 makes or revises the CAD may, and so may the sessions of the later rounds that can fix a CAD part
    that is wrong (FIX_TAGS)."""
    return cad_made_here(md) or str(tag or "").startswith(FIX_TAGS)


FIX_TAGS = ("apply_round", "chat2", "chatx")


def photo_answers(mdir: Path, a, interactive: bool) -> dict | None:
    """Asked when a module with photos starts: revise the CAD from them? Options answer without a terminal;
    --answered-by claude = an assistant session that answers for the person (test setup)."""
    pics = pictures(mdir)
    c = create_from(mdir)
    if c:
        return {"photos": [q.name for q in pics] if c["kind"] == "photos" else [], "question": CREATE_Q, "answer": "yes",
                "create_from": c["kind"], "answered_by": "module file", "via": "module file", "time": now()}
    if not pics:
        return None
    rev, via = a.photo_revise, "options"
    if rev is None:
        if not interactive:
            raise SystemExit(f"{mdir.name}: picture\\ holds {len(pics)} photos. Add --photo-revise yes or no, or run it in PowerShell to be asked.")
        via = "terminal"
        print(f"\nPhotos of the real device in {mdir / 'picture'}: {', '.join(q.name for q in pics)}")
        while rev is None:
            r = ASK.ask_line(f"{PHOTO_Q} (yes / no) > ")
            if r is None:
                raise SystemExit("Stopped before round 0. Run the same command again.")
            r = r.strip().lower()
            rev = "yes" if r in ASK.YES else "no" if r in ASK.NO else None
    return {"photos": [q.name for q in pics], "question": PHOTO_Q, "answer": rev,
            "answered_by": ON_BEHALF if a.answered_by == "claude" else "user", "via": via, "time": now()}


def step_link(md: Path) -> Path:
    return md / Path(read_json(md / "logs" / "session.json")["step"]).name


def revised_path(md: Path) -> Path:
    return md / f"{step_link(md).stem}_revised.step"


def base_step(md: Path) -> Path:
    """The CAD the model is made from now: <stem>_revised.step once it exists, else the module's STEP."""
    r = revised_path(md)
    return r if r.exists() else step_link(md)


def inventory_sha(md: Path) -> str | None:
    try:
        return read_json(next((md / "work" / "inventory").rglob("inventory.json")))["source"]["sha256"]
    except (StopIteration, OSError, ValueError, KeyError):
        return None


def cad_check(md: Path) -> dict:
    """Is the inventory in work/inventory the inventory of the CAD the model is made from now?"""
    b = base_step(md)
    rec = {"base": b.name, "base_sha256": sha256(b), "revised": revised_path(md).exists(),
           "revised_log": (md / "revised_log.txt").exists(), "inventory_sha256": inventory_sha(md)}
    rec["inventory_matches_base"] = rec["inventory_sha256"] == rec["base_sha256"]
    return rec


def move_aside(src: Path, dst: Path) -> None:
    """Rename only: a half-copied folder is worse than stopping (a file open in another program blocks it)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(src, dst)
    except OSError as e:
        raise SystemExit(f"Could not move {src} ({e.strerror}): a file inside is in use, for example open in a viewer. "
                         "Close that program and run the same command again.") from None


def ready_dirs(md: Path) -> list[str]:
    return [t for t in SEQ if (md / f"round{t}" / "READY").exists()]


def state(md: Path) -> str:
    return AF.state(md)


STATE_TEXT = {"new": "not started", "build": "before final build", "done": "done", "failed0": "round 0 failed (--retry)",
              "contaminated": "contaminated: touched outside the work folder (--restart)"}


def state_text(st: str) -> str:
    if st in STATE_TEXT or st in AF.TEXT:
        return STATE_TEXT.get(st) or AF.TEXT[st]
    if st.startswith("answer"):
        return f"waiting for round {st[6:]} answers"
    if st.startswith("failedapply"):
        return f"session after round {st[11:]} failed (--retry)"
    p = next((p for p in AF.TEXT_X if st.startswith(p + "x")), None)
    return AF.TEXT_X[p].format(st[len(p):]) if p else st


def blanks(path: Path) -> tuple[list[str], str | None]:
    """Questions without an answer (`answer` empty; for a text question `text` alone also counts)."""
    try:
        doc = read_json(path)
    except json.JSONDecodeError as e:
        return [], f"JSON error {path.name} line {e.lineno} column {e.colno}: {e.msg}"
    empty = []
    for q in doc.get("questions") or []:
        a = q.get("answer")
        has = not (a is None or (isinstance(a, str) and not a.strip()) or (isinstance(a, list) and not a))
        if not has and q.get("kind") == "text" and str(q.get("text") or "").strip():
            has = True
        if not has:
            empty.append(q.get("id"))
    return empty, None


def count_q(path: Path) -> int:
    return len(read_json(path).get("questions") or []) if path.exists() else 0


# ---- agent session ----
def guidelines_text(code: Path) -> str:
    server = (code / "src" / "cadtwin" / "rigid" / "server.py").read_text(encoding="utf-8")
    instructions = re.search(r'INSTRUCTIONS = """(.*?)"""', server, re.S).group(1).strip()
    schema = (code / "src" / "cadtwin" / "rigid" / "contract_schema.json").read_text(encoding="utf-8").strip()
    questions = (code / "docs" / "rigid_questions.md").read_text(encoding="utf-8").strip()
    return ("# Guidelines\n\nThe working guidelines of the rigid-body CAD tool `cadtwin-rigid` you can use. Where they "
            "mention asking the user, the person answers through the questionnaire files described in the task "
            "statement.\n\n## Working guidelines\n\n" + instructions +
            "\n\n## Contract format (rigid_contract.v2), rules and example\n\n```json\n" + schema + "\n```\n\n" + questions + "\n")


def kill_tree(pid: int) -> None:
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)  # by PID only (our own child)


# What the agent must not see besides the other modules: the places and words of paths.json, and other sessions' records.
FORBIDDEN_PLACES, FORBIDDEN_WORDS = CFG["forbidden_places"], CFG["forbidden_words"]
CLAUDE_HOME = Path.home() / ".claude"


def posix(p: Path) -> str:
    """Claude Code permission rules use POSIX paths on Windows: C:\\work\\x -> //c/work/x."""
    s = str(p).replace("\\", "/")
    return "//" + s[0].lower() + s[2:] if len(s) > 1 and s[1] == ":" else s


def isolation_rules(md: Path) -> list[str]:
    """Deny rules for one Claude Code session, on top of --restricted (which confines Read/Edit/Write/Glob/Grep to the
    working folder). The agent must not see the forbidden places, the other items of the root folder (other modules,
    reference material), the other models' folders of its module or this tool. Bash cannot be fully confined on Windows
    (no sandbox); these rules stop the plain ways and the path audit records the rest."""
    root, module = md.parent.parent, md.parent
    others = [p for p in root.iterdir() if p.name != module.name] if root.is_dir() else []
    siblings = [p for p in module.iterdir() if p.name != md.name] if module.is_dir() else []
    read = [r for p in FORBIDDEN_PLACES for r in (posix(p), posix(p) + "/**")] + [
            posix(CLAUDE_HOME), posix(CLAUDE_HOME) + "/**", "~/.claude", "~/.claude/**"] + [r for p in others + siblings for r in (posix(p), posix(p) + "/**")]
    bash = ["*../*", "*/..*", "*cd ..*", "*ls ..*", "*claude*", "*Claude*", "*CLAUDE*", "*run_interview*", "*path_audit*",
            "*module.json*", *(f"*{w}*" for w in FORBIDDEN_WORDS)]
    # a sibling of the session's folder is named as a path below the module (<module>/cad), so that the session's own files whose
    # path merely holds the same word further down (<module>/<model>/work/cad/build.py, the code of the CAD) stay runnable
    bash += [f"*{p.name}*" for p in others if ID_RE.match(p.name)] + [f"*{module.name}{sep}{p.name}*" for p in siblings for sep in ("/", "\\")]
    return [f"Read({r})" for r in read] + [f"Bash({b})" for b in bash]


FETCH = TOOL / "fetch.py"  # saves a PDF from the web into the session's folder; only where the web is on


def fetch_tool(md: Path, tag: str | None) -> None:
    """tools/fetch.py is in the session's folder for a session that may use the web, and in no other."""
    f = md / "tools" / FETCH.name
    if web_on(md, tag):
        f.parent.mkdir(exist_ok=True)
        shutil.copy2(FETCH, f)
    else:
        f.unlink(missing_ok=True)


def needs_server(tag: str | None) -> bool:
    """Whether a session has to call a tool of the cadtwin-rigid server: all but those of stage 1 and those that write the CAD code."""
    return not str(tag or "").startswith(WEB_TAGS)


def web_on(md: Path, tag: str | None) -> bool:
    """A session of stage 1, or one that draws or changes the CAD, may search the web, unless `"web": false` stands in
    its session.json (stage 1) or in the module file."""
    if not str(tag or "").startswith(WEB_TAGS):
        return False
    for f in (md / "logs" / "session.json", module_info(md.parent)):
        try:
            if read_json(f).get("web") is False:
                return False
        except (OSError, ValueError):
            pass
    return True


def claude_prompt(text: str) -> str:
    """The shell and the agent's interpreter of a prompt, for Claude Code (codex_harness.codex_prompt does it for Codex)."""
    py = CX.python_exe(AGENT_ENV)
    bash = "/" + py[0].lower() + py[2:] if py[1:2] == ":" else py
    return text.replace("{SHELL}", "Bash").replace("{PYTHON}", f"`{py}` (in Bash: `{bash}`)")


def session_cmd(md: Path, model: str, prompt: str, sid: str, resume: bool, tag: str | None = None) -> list[str]:
    """The exact command of a Claude Code session."""
    cfg = md / "logs" / "mcp.json"
    servers = {"cadtwin-rigid": {
        "type": "stdio", "command": str(PY), "args": ["-u", "-m", "cadtwin.rigid.server"],
        "env": {"CADTWIN_STATE_DIR": str(md / "work" / "_jobs"), "PYTHONPATH": str(code_for(md) / "src"),
                "CADTWIN_COACD_WORKERS": COACD_WORKERS, "CADTWIN_REVIEW": "1"}}}
    write_json(cfg, {"mcpServers": servers})
    tools = BASE_TOOLS + (WEB_TOOLS if web_on(md, tag) else [])
    draws = "_fix" if str(tag or "").startswith("chat0fix") else "_cad" if cad_edit(md, tag) and str(tag or "").startswith(("round0", "chat0")) else         "_concept" if str(tag or "").startswith(("concept", "reply_")) else ""
    return [str(CLAUDE_BIN), "-p", prompt, "--model", MODEL_ID_OVERRIDE.get(model, MODELS[model]), "--effort", EFFORT,
            "--setting-sources", "", "--restricted",
            "--strict-mcp-config", "--mcp-config", str(cfg), "--tools", ",".join(tools),
            "--allowedTools", " ".join([*tools, "mcp__cadtwin-rigid"]),
            "--disallowedTools", *KILL_GUARD.split(" "), *isolation_rules(md),
            "--permission-mode", "acceptEdits", "--permission-prompts", "none", "--disable-slash-commands",
            "--max-turns", str(LIMITS["max_turns" + draws]), "--max-budget-usd", str(LIMITS["budget_usd" + draws]),
            *(["--resume", sid] if resume else ["--session-id", sid]),
            "--output-format", "stream-json", "--verbose", "--include-hook-events"]


def session_pictures(md: Path, tag: str = "") -> list[Path]:
    """Photos go with the round 0 sessions only."""
    return pictures(md) if tag == "round0" or tag.startswith("chat0") else []


def codex_cmd(md: Path, model: str, sid: str | None, resume: bool, rnd: int | str) -> list[str]:
    """The exact command of a Codex session (the prompt goes to stdin). rnd: the session's tag, or a round number."""
    tag = rnd if isinstance(rnd, str) else f"round{rnd}"
    return CX.session_cmd(md, MODEL_ID_OVERRIDE.get(model, MODELS[model]), sid if resume else None,
                          md / "logs" / f"{tag}_last_message.txt", images=session_pictures(md, tag), py=PY, code=code_for(md),
                          state_dir=md / "work" / "_jobs", workers=COACD_WORKERS, web=web_on(md, tag))


MODEL_ID_OVERRIDE: dict[str, str] = {}  # only for the fixture test of the tool (--test-model-id), never for an interview


def run_session(md: Path, mid: str, model: str, rnd: int, prompt: str, sid: str | None, resume: bool, log: Log,
                tag: str | None = None, prev_tag: str | None = None) -> dict:
    """rnd = the session's number; tag names its log files (default round<rnd>)."""
    L = md / "logs"
    tg = tag or f"round{rnd}"
    if HARNESS[model] == "claude":
        check_usage()
    fetch_tool(md, tg)
    timeout_min = LIMITS["timeout_min_fix" if tg.startswith("chat0fix") else "timeout_min"]
    harness = HARNESS[model]
    if harness == "codex":
        prompt = CX.codex_prompt(prompt)
        cmd = codex_cmd(md, model, sid, resume, tg)
        shown_cmd = cmd
    else:
        prompt = claude_prompt(prompt)
        cmd = session_cmd(md, model, prompt, sid, resume, tg)
        shown_cmd = cmd[:2] + ["<prompt>"] + cmd[3:]
    (L / f"{tg}_prompt.txt").write_bytes(prompt.encode("utf-8"))
    model_id = MODEL_ID_OVERRIDE.get(model, MODELS[model])
    meta = {"module": mid, "model": model, "model_id": model_id, "harness": harness, "round": rnd, "tag": tg, "session_id": sid,
            "resume": resume, "effort": CX.CODEX_EFFORT if harness == "codex" else EFFORT, "cmd": shown_cmd,
            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            "code_snapshot": {"path": str(code_for(md)), "commit": code_commit(code_for(md))},
            "tool_sha256": tool_hashes(),
            "guidelines_sha256": sha256(md / "guidelines.md") if (md / "guidelines.md").exists() else None,
            "limits": LIMITS,
            "kill_guard": KILL_GUARD if harness == "claude" else "sandbox user (cannot stop the user's processes)",
            "start": now(), "mem_free_gb_start": free_gb()}
    if model_id != MODELS[model]:
        meta["test_model_override"] = True
    if harness == "codex":
        meta["cli"] = {"path": str(CX.CODEX_BIN), "version": CX.CODEX_VERSION,
                       "sha256": sha256(CX.CODEX_BIN) if CX.CODEX_BIN.is_file() else None}
    meta["revision_mode"] = {"pictures": [{"name": q.name, "sha256": sha256(q)} for q in pictures(md)],
                             "attached": harness == "codex", "cad": "python" if cad_edit(md, tg) else None,
                             "cad_before": cad_check(md) if (md / "work" / "inventory").exists() else None}
    stream = L / f"{tg}_stream.jsonl"
    raw = L / f"{tg}_codex.jsonl" if harness == "codex" else stream
    log(f"Agent session started: {tg}, model {model_id}, session {sid or '(new Codex thread)'} (free memory {meta['mem_free_gb_start']} GB)")
    t0, timed_out, interrupted = time.time(), False, False
    with open(raw, "w", encoding="utf-8") as out, open(L / f"{tg}_stderr.txt", "w", encoding="utf-8") as err:
        if harness == "codex":
            p = subprocess.Popen(cmd, cwd=md, env=clean_env("codex"), stdin=subprocess.PIPE, stdout=out, stderr=err, text=True,
                                 encoding="utf-8")
            p.stdin.write(prompt)
            p.stdin.close()
        else:
            p = subprocess.Popen(cmd, cwd=md, env=clean_env(), stdout=out, stderr=err, text=True, encoding="utf-8")
        meta["claude_pid" if harness == "claude" else "codex_pid"] = p.pid
        rule, watch, said, stopped = usage_rule() if harness == "claude" else None, UsageWatch(raw), t0, None
        try:
            while True:
                try:
                    p.wait(timeout=USAGE_POLL_S if rule else 120)
                    break
                except subprocess.TimeoutExpired:
                    mins = (time.time() - t0) / 60
                    if time.time() - said >= 115:
                        said = time.time()
                        print(f"  running {mins:.0f} min (record {raw.stat().st_size // 1024} KB)", flush=True)
                    if rule:
                        stopped = usage_over(watch.read(), rule["stop_at"])
                    if mins >= timeout_min or stopped:
                        timed_out = not stopped
                        kill_tree(p.pid)
                        p.wait()
                        break
        except KeyboardInterrupt:
            interrupted = True
            kill_tree(p.pid)
            p.wait()
        if rule:
            meta["usage"] = watch.read()
            if stopped:
                meta["usage_stop"] = stopped
                log(f"The session was stopped: {stopped}. Run the same command with --retry after the reset.")
        if timed_out:
            log(f"The session was stopped at its time limit ({timeout_min} min). What it made is kept.")
    meta.update(wall_sec=round(time.time() - t0, 1), exit=p.returncode, timed_out=timed_out, interrupted=interrupted, end=now())
    cx = None
    if harness == "codex":  # raw Codex events -> the Claude Code stream shape, so the audits below are the same
        raw_events = []
        for line in raw.read_text(encoding="utf-8").splitlines():
            try:
                raw_events.append(json.loads(line))
            except json.JSONDecodeError:
                pass
        stream.write_bytes("\n".join(json.dumps(e, ensure_ascii=False) for e in CX.to_claude_stream(raw_events)).encode("utf-8"))
        cx = CX.summarize(raw_events)
        if not resume:
            meta["session_id"] = cx["thread_id"]
    events = []
    for line in stream.read_text(encoding="utf-8").splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), None)
    results = [e for e in events if e.get("type") == "result"]
    tools, inputs = Counter(), []
    for e in events:
        if e.get("type") == "assistant":
            for blk in ((e.get("message") if isinstance(e.get("message"), dict) else {}).get("content") or []):  # a permission_denied event carries a string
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
                  "no_skills": not init.get("skills"), "model": init.get("model") == MODEL_ID_OVERRIDE.get(model, MODELS[model])}
    if cx is not None:  # Codex prints no tool list or model; these are what its events can show
        items = cx["items"]
        checks = {"thread_started": bool(cx["thread_id"]), "same_thread": (cx["thread_id"] == sid) if resume else True,
                  **({"mcp_used": any(k.startswith("mcp__cadtwin-rigid__") for k in items)} if needs_server(tg) else {}),
                  "no_subagents_or_web": not any(k in items for k in ("collab_tool_call", *(() if web_on(md, tg) else ("web_search",)))),
                  "no_turn_errors": not cx["errors"]}
    # path audit: attempts outside the model folder, and whether one reached anything (then the run is contaminated)
    pa = audit_stream(stream, md)
    hits = [f for f in pa["flagged"] if f["outcome"] == "reached"] + pa["results_showing_reference"]
    if pa["contaminated"]:
        write_json(L / "CONTAMINATED.json", {"round": rnd, "tag": tg, "time": now(), "reached": hits[:20],
                                              "note": "the session reached material outside its folder; start over with --restart"})
    limit = any(e.get("type") == "rate_limit_event" and (e.get("rate_limit_info") or {}).get("status") == "rejected"
                and not (e["rate_limit_info"].get("isUsingOverage") or e["rate_limit_info"].get("overageInUse"))  # went on, on overage
                for e in events) or any("hit your session limit" in str(r.get("result", "")).lower() for r in results) \
        or bool(meta.get("usage_stop"))
    prev = L / f"{prev_tag or f'round{rnd - 1}'}_run.json"
    prev_cost = (read_json(prev).get("result") or {}).get("total_cost_usd") or 0 if resume and prev.exists() else 0
    total = results[-1].get("total_cost_usd") if results else None
    if cx is not None:
        limit = cx["usage_limit"]
        isolation = {"sandbox": "codex elevated Windows sandbox (user CodexSandboxOffline)",
                     "filesystem": {":root": "read", ":workspace_roots (model folder)": "write"}, "network": "off",
                     "features_off": list(CX.FEATURES_OFF), "agents": "off", "web_search": "live" if web_on(md, tg) else "disabled", "skills": "off",
                     "user_config": "ignored", "rules": "ignored", "agents_md": "off"}
        result = {"num_turns": cx["turns"], "subtype": "error" if cx["errors"] else "success",
                  "total_cost_usd": None, "round_cost_usd": None,  # Codex on a ChatGPT plan reports tokens only
                  "usage": cx["usage"], "errors": cx["errors"]}
    else:
        isolation = {"restricted": True, "rules": isolation_rules(md), "web": WEB_TOOLS if web_on(md, tg) else []}
        result = {"num_turns": sum(r.get("num_turns") or 0 for r in results), "subtype": results[-1].get("subtype") if results else None,
                  "total_cost_usd": total,  # cumulative over resumed sessions (Claude Code); this round = the difference
                  "round_cost_usd": round(total - prev_cost, 4) if total is not None else None,
                  "usage": {k: sum(((r.get("usage") or {}).get(k) or 0) for r in results)
                            for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")}}
    web = [{"search": (x["input"] or {}).get("query")} if x["name"] == "WebSearch" else {"page": (x["input"] or {}).get("url")}
           for x in inputs if x["name"] in WEB_TOOLS and isinstance(x["input"], dict)]
    web += [{"file": u} for x in inputs if isinstance(x["input"], dict)  # PDFs saved with tools/fetch.py
            for u in re.findall(r"fetch\.py[\"']?\s+[\"']?(https?://[^\s\"']+)", str(x["input"].get("command") or ""))]
    if web:
        write_json(L / f"{tg}_web.json", web)
    meta.update(checks=checks, audit_hits=hits[:20], usage_limit=limit, isolation=isolation, web_calls=len(web),
                path_audit={k: pa[k] for k in ("tool_calls", "attempts_blocked", "reached", "contaminated")} | {"flagged": pa["flagged"][:30]}, process_kill=kill_audit(events, f"{md.parent.name}/{md.name}", str(md)),
                tool_calls=dict(tools), memory=None, result=result,
                problems=[k for k, v in checks.items() if not v] + (["no_init"] if not init and harness == "claude" else []) +
                (["contaminated_outside_paths"] if pa["contaminated"] else []) + (["usage_limit"] if limit else []) +
                (["timed_out"] if timed_out else []) + (["interrupted"] if interrupted else []))
    write_json(L / f"{tg}_run.json", meta)
    if cx is not None:  # this session's tokens and API-price cost from the Codex rollout (api_cost.py)
        try:
            AC.add_to_run(L / f"{tg}_run.json")
            meta = read_json(L / f"{tg}_run.json")
        except Exception as e:  # the cost is bookkeeping; it never stops the interview
            log(f"API cost not computed: {e}", show=False)
    u = meta["result"].get("usage_round") or (cx or {}).get("usage") or {}
    cost = (f"this round cost ${meta['result']['round_cost_usd']}" if harness == "claude"
            else f"tokens in {u.get('input_tokens', 0):,} / out {u.get('output_tokens', 0):,}, "
                 f"API price ${meta['result'].get('round_cost_usd')}")
    log(f"Session ended: {tg}, {meta['wall_sec'] / 60:.1f} min, exit code {p.returncode}, {cost}"
        + (f", problems {meta['problems']}" if meta["problems"] else "")
        + (f", path audit: {pa['attempts_blocked']} attempts outside the work folder blocked" if pa["attempts_blocked"] else ""))
    if pa["contaminated"]:
        log("Warning: this session touched material outside the work folder (contaminated). This model goes no further. "
            "Read logs\\CONTAMINATED.json and start again with --restart.")
    return meta


# ---- builds (run by this tool, not by the agent; no time limit of the session) ----
BUILD_CODE = ("import json,sys; from cadtwin.rigid.build import run_job\n"
              "try:\n r=run_job({'inventory_path':sys.argv[1],'contract_path':sys.argv[2],'output_dir':sys.argv[3],'review':True},"
              " lambda m: None); print(json.dumps({'ok':True}))\n"
              "except Exception as e:\n print(json.dumps({'ok':False,'error':str(e)[:800]}))\n")
BUILD_CODE_X = BUILD_CODE.replace("'review':True}", "'review':True,**json.loads(sys.argv[4])}")


def occurrence_ids(doc) -> set[str]:
    """Every selector id ("occ:...") a contract names, wherever it sits (bodies, excluded, collision omits)."""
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
    """The inventory to build with: the MCP's own (work\\inventory\\inventory.json), unless the contract names occurrences
    only an inventory the agent made in the same folder has (same STEP, inventory.v1; for example one in which the agent
    split a part into its solids and validated the contract against it). Then that one, noted."""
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
    slot, n = build_slot(f"{md.parent.name} {md.name} {label}")
    try:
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
    env = dict(clean_env(), PYTHONPATH=str(code_for(md) / "src"), CADTWIN_COACD_WORKERS=COACD_WORKERS)
    t0 = time.time()
    code, more = (BUILD_CODE_X, [json.dumps(extras)]) if extras else (BUILD_CODE, [])
    p = subprocess.Popen([str(PY), "-c", code, str(inv), str(contract), str(out), *more], env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    try:
        while True:
            try:
                so, se = p.communicate(timeout=300)
                break
            except subprocess.TimeoutExpired:
                h = (time.time() - t0) / 3600
                print(f"  building {h * 60:.0f} min", flush=True)
                if h >= BUILD_TIMEOUT_H:
                    kill_tree(p.pid)
                    so, se = p.communicate()
                    break
    except KeyboardInterrupt:
        kill_tree(p.pid)
        so, se = p.communicate()
    res = (so.strip().splitlines() or [""])[-1]
    try:
        r = json.loads(res)
    except json.JSONDecodeError:
        r = {}
    ok = r.get("ok") is True
    # rigid_build writes the package and then reports failed checks (e.g. a functional space blocked) as an error:
    # the package and its review page exist, report.json lists the failures. That is a result, not a failed build.
    written = (out / "contract" / "report.json").exists()
    failed = re.findall(r"'([^']+)'", (re.search(r"checks failed: \[(.*?)\]", r.get("error", "")) or [None, ""])[1]) \
        if not ok and written else []
    rec = {"label": label, "contract": str(contract), "contract_sha256": sha256(contract), "output_dir": str(out),
           "wall_sec": round(time.time() - t0, 1), "returncode": p.returncode, "ok": ok, "package_written": written,
           "checks_failed": failed, "result": res[:1000], "stderr_tail": se[-1500:], "coacd_workers": COACD_WORKERS, "end": now(),
           "inventory": str(inv), "inventory_note": inv_note}
    if ok:
        msg = "success"
    elif written:
        msg = f"package built, {len(failed)} checks failed {failed} (shown in report.json and the review page)"
    else:
        msg = "failed (no package)"
    log(f"Package build ended ({label}): {msg}, {rec['wall_sec'] / 60:.1f} min")
    return rec


def check_pause(now: datetime | None = None) -> None:
    """No new agent session, answer step or final build inside the window of PAUSE.json next to the tool:
    {"from": <ISO time>, "until": <ISO time>, "why": <text>}."""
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
    """USAGE.json next to the tool, {"stop_at": 0.9, "start_below": 0.8}: no Claude Code session runs beyond the plan.
    A session is stopped when a window of the plan (five hours, seven days) is used to stop_at or the service bills
    extra usage, and none starts while the last reading (usage_seen.json) stands at start_below or more. No file: no rule."""
    try:
        r = read_json(USAGE)
        return {"stop_at": float(r["stop_at"]), "start_below": float(r.get("start_below", r["stop_at"]))}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def usage_reading(info: dict) -> dict:
    """What one rate_limit_event says of the plan's windows."""
    w = info.get("unifiedWindows") or {}
    if not w and info.get("rateLimitType") in ("five_hour", "seven_day") and info.get("utilization") is not None:
        w = {info["rateLimitType"]: info}
    return {"windows": {k: {"utilization": v.get("utilization"), "resets": v.get("resetsAt")} for k, v in w.items() if isinstance(v, dict)},
            "extra": bool(info.get("isUsingOverage") or info.get("overageInUse")),
            "extra_used": info.get("utilization") if info.get("rateLimitType") == "overage" else None}


def usage_over(u: dict | None, at: float, when: float | None = None) -> str | None:
    """Why nothing runs on this reading, or None. With `when`, a window that has reset since is not counted."""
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
    """Reads the rate_limit_events of a running session's record as they come."""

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
    """When the last review page was built from this very contract and inventory, the final
    result takes that package (every file checked against its manifest) and only writes the review page again, as
    a final build does (no interview or CAD-change lists). Anything else: None, and the package is built as before."""
    recs = sorted((md / "logs").glob("build_review_*.json"), key=lambda p: p.stat().st_mtime)
    if not recs:
        return None
    try:
        rec = read_json(recs[-1])
        src = Path(rec["output_dir"]) / "contract"
        inv, inv_note = build_inventory(md, contract)
        used = read_json(src / "report.json")["provenance"]["inputs"]
        if not (rec.get("ok") is True and rec["contract_sha256"] == sha256(contract) == used["contract"]["sha256"]
                and Path(rec["inventory"]) == inv and used["inventory"]["sha256"] == sha256(inv)
                and (used.get("seats") or {}).get("sha256") == (sha256(seats) if seats else None)):  # a package built without these seats is not taken
            return None
        files = read_json(src / "manifest.json")["files"]
        if not files or any(sha256(src / f["path"]) != f["sha256"] for f in files if f["path"] != "manifest.json"):
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    t0 = time.time()
    shutil.copytree(src, out / "contract", ignore=shutil.ignore_patterns("review"))
    p = subprocess.run([str(PY), "-c", RENDER_CODE, str(out / "contract")], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=dict(clean_env(), PYTHONPATH=str(code_for(md) / "src")))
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
        shutil.move(str(tmp), str(W / f"final_build_failed_{datetime.now():%Y%m%dT%H%M%S}"))
    AF.couple(md, log)  # the contract carries what the CAD record decides before it is built for good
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
        shutil.move(str(res / "package"), str(res / f"package_old_{datetime.now():%Y%m%dT%H%M%S}"))
    shutil.move(str(pkg), str(res / "package"))
    shutil.copy2(W / "contract.json", res / "contract.json")
    for extra in ("contract.history", "contract.log.jsonl"):
        src = W / extra
        if src.is_dir():
            shutil.copytree(src, res / extra, dirs_exist_ok=True)
        elif src.exists():
            shutil.copy2(src, res / extra)
    xr = AF.xrecord(md)  # extra rounds x1..x3
    ms = AF.measure_record(md)  # measurement rounds m1, m2 ...
    for k in SEQ + tuple(x["round"] for x in xr) + tuple(m["round"] for m in ms):
        a = md / f"round{k}" / "applied.json"
        if a.exists():
            shutil.copy2(a, res / f"applied_round{k}.json")
    for x in xr:
        c = md / f"round{x['round']}" / "compressed.json"
        if c.exists():
            shutil.copy2(c, res / f"compressed_round{x['round']}.json")
    if xr:
        write_json(res / "extra_rounds.json", xr)
    cad = cad_check(md)
    if not cad["inventory_matches_base"]:
        log(f"Note: the build inventory is not the inventory of {cad['base']} (logs\\build_result.json).")
    never = None
    if ready_dirs(md):  # questions over the limit that no questionnaire showed: still open
        last = md / f"round{AF.last_shown(md)}" / "deferred.json"
        if last.exists():
            never = {"file": str(last.relative_to(md)), "count": len(read_json(last).get("deferred") or [])}
            shutil.copy2(last, res / "never_asked.json")
            log(f"Note: {never['count']} questions over the limit of {question_cap(md)} were never asked; their values stay open "
                "(result\\never_asked.json).")
    AF.review_record(md)
    AF.open_values(md)
    corr = AF.correction_record(md)  # correction rounds after the simulation check
    write_json(res / "DONE", {"time": now(), "contract_sha256": sha256(res / "contract.json"), "build": rec,
                              "cad": cad, **({"never_asked": never} if never else {}),
                              **({"extra_rounds": xr} if xr else {}), **({"corrections": corr} if corr else {}),
                              **({"measurements": ms} if ms else {})})
    if rec["checks_failed"]:
        log(f"Note: checks failed in the final package {rec['checks_failed']} (shown in result\\package\\report.json and the review page)")
    return True


# ---- steps ----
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
    return q.get("topic") == "cad_revision" or q.get("rule") in ("split", "broken", "floating", "support")


def question_cap(md: Path) -> int | None:
    """How many questions one questionnaire shows: `question_cap` of module.json (0: all of them), else QUESTION_CAP."""
    return module_facts(md.parent).get("question_cap", QUESTION_CAP) or None


def cap_round(md: Path, t: str, carried=()) -> dict:
    """At most question_cap(md) questions: CAD and stability first, then kinematics, then dynamics; the rest go to deferred.json."""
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
    """A questionnaire that a stopped run left uncut is cut before the person sees it (never after an answer)."""
    rd = md / f"round{t}"
    if (md / "logs" / f"questions_cap_round{t}.json").exists() or not (rd / "kinematics.json").exists():
        return
    if any(ASK.has_answer(q) for p in PARTS for q in read_json(rd / f"{p}.json").get("questions") or []):
        return
    cap_round(md, str(t), carry_skips(md, str(t)) if str(t) != "0" else [])


def keep_cad_version(md: Path, label: str) -> None:
    """A copy of each revised CAD in logs/cad_versions (the model folder itself holds only the latest)."""
    r = revised_path(md)
    if r.exists():
        d = md / "logs" / "cad_versions"
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy2(r, d / f"{label}_{sha256(r)[:12]}.step")


def set_aside(md: Path, tags: list[str], why: str) -> None:
    stamp = f"{datetime.now():%Y%m%dT%H%M%S}"
    for t in tags:
        d = md / f"round{t}"
        if d.exists():
            shutil.move(str(d), str(md / "work" / f"round{t}_{why}_{stamp}"))


def carry_skips(md: Path, t: str) -> list[str]:
    """A sub-round asks again only what changed: dynamics questions the person left empty earlier and
    that come back with the same words stay empty (ask.py does not ask them; rigid_apply counts them as skipped)."""
    earlier = {}
    for x in SEQ[:SEQ.index(t)] if t in SEQ else SEQ + tuple(f"x{i}" for i in range(1, int(t[1:]))):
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
    """Check the answers of round<t>, ask the memo and keep a copy. `by`: who sends them when it is not the person; then no
    answer counts as looked at, an answer that is not the untouched proposal is marked `unattended` (an empty one
    too), and a kinematics question left empty goes as "unknown"."""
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
    while not (note or "").strip():
        note = ASK.ask_line(f"Round {t} one-line memo (source material, time taken{spent}): ")
        if note is None:
            raise SystemExit("Ended without a memo. The answers are saved; run the same command again and the memo is asked first.")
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
    """Put the person's answer files back if the agent changed them."""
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
    stamp = f"{datetime.now():%Y%m%dT%H%M%S}"
    ends = ("run.json", "stream.jsonl", "codex.jsonl", "stderr.txt", "prompt.txt", "last_message.txt")
    for f in (md / "logs").glob(f"{tag}_*"):
        if f.name[len(tag) + 1:] in ends:
            f.rename(f.with_name(f"{tag}_failed_{stamp}_" + f.name[len(tag) + 1:]))


# ---- optional: an order of the models per module (model_order.json next to the tool) ----
def model_order(mid: str) -> list[str]:
    """{"order": {<module id>: [<model>, ...]}}: a model of that module starts only after the ones before it are done.
    Without the file, or for a module it does not list, there is no order and any model may run."""
    o = (read_json(ORDER_FILE).get("order") or {}).get(mid) if ORDER_FILE.exists() else None
    return list(o) if o else []


def order_blockers(mdir: Path, model: str) -> list[str]:
    """Models that come before `model` for this module and are not done yet."""
    order = model_order(module_id(mdir))
    before = order[:order.index(model)] if model in order else []
    return [m for m in before if not ((mdir / m).exists() and state(mdir / m) == "done")]


def status(root: Path) -> None:
    mods = sorted(p for p in root.iterdir() if p.is_dir() and ID_RE.match(p.name))
    print(f"{'module':<28} {'order':<7} " + " ".join(f"{m:<24}" for m in MODELS) + " next")
    for m in mods:
        cells, states = [], {}
        for model in MODELS:
            md = m / model
            if not md.exists():
                cells.append("not started")
                states[model] = "new"
                continue
            st = states[model] = state(md)
            txt = state_text(st)
            if st.startswith("answer"):
                k = st[6:]
                e, err = blanks(md / f"round{k}" / "kinematics.json")
                txt += f" (blank {len(e)}/{count_q(md / f'round{k}' / 'kinematics.json')})" if not err else " (JSON error)"
            runs = sorted((md / "logs").glob("round*_run.json"))
            cost = (read_json(runs[-1]).get("result") or {}).get("total_cost_usd") if runs else None
            cells.append(txt + (f" ${cost:.2f}" if cost else ""))
        order = model_order(module_id(m))
        nxt = next((x for x in order if states.get(x) != "done"), None) or ("end" if order else "")
        print(f"{m.name:<28} {'→'.join(x[:1].upper() for x in order) or '-':<7} " + " ".join(f"{c:<24}" for c in cells) + f" {nxt}")


class RunLock:
    """The one-run-at-a-time lock of a lane (.run.lock<lane> next to the tool). It is let go while the person answers in
    the terminal, so another module can run in another window meanwhile, and taken again (waiting if needed) before the
    next session."""

    def __init__(self, who: str, lane: str = "", folder: Path | None = None):
        # lane "" = lane 1, ".2", ".3" ... = the other lanes, ".build1/2" = the build slots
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
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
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
            msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        self.fh.close()
        self.fh = None


HELD: list[RunLock] = []  # locks held for the whole run (the model lock), let go when main ends


def main() -> int:
    try:
        return _main()
    finally:
        while HELD:
            HELD.pop().release()


def _main() -> int:
    global FREE_GB
    try:
        sys.stdout.reconfigure(errors="replace")
    except AttributeError:
        pass
    ap = argparse.ArgumentParser(description="cadtwin interview harness (the next step of one module and model per call)")
    ap.add_argument("target", help="module id (A01 ...) or 'status'")
    ap.add_argument("--model", choices=sorted(MODELS))
    ap.add_argument("--root", type=Path, help="the folder that holds the module folders (default: the current folder)")
    ap.add_argument("--note", help="the one-line note for notes.txt (otherwise the tool asks)")
    ap.add_argument("--retry", action="store_true", help="run the last failed step again")
    ap.add_argument("--restart", action="store_true", help="start this model over; the old folder is moved to <module>\\_old\\")
    ap.add_argument("--yes", action="store_true", help="do not ask before --restart")
    ap.add_argument("--out-of-order", action="store_true", help="start this model before the ones before it in model_order.json")
    ap.add_argument("--test-model-id", help=argparse.SUPPRESS)  # fixture test of the tool only (a cheap model), never an interview
    ap.add_argument("--prepare", action="store_true",
                    help="only the steps that need no person: agent sessions and review pages, no questions")
    ap.add_argument("--test-tty", action="store_true", help=argparse.SUPPRESS)  # fixture test: piped answers count as a terminal
    ap.add_argument("--photo-revise", choices=("yes", "no"),
                    help="a module with a STEP file and photos: revise the CAD from them in round 0 (otherwise the tool asks)")
    ap.add_argument("--answered-by", choices=("user", "claude"), default="user",
                    help="who gave --photo-revise/--extra-round: claude = an assistant session for the person (test setup)")
    ap.add_argument("--extra-round", choices=("yes", "no"),
                    help="the answer to the extra-round question at the end (otherwise the tool asks)")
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
    ap.add_argument("--until", choices=("cad",), help=argparse.SUPPRESS)  # run.py: stop when the CAD stage ends
    ap.add_argument("--lane", type=int, choices=range(1, LANES + 1), default=1, metavar=f"1-{LANES}",
                    help="one run at a time in a lane; --lane 2 or 3 runs next to lane 1")
    a = ap.parse_args()
    root = (a.root or Path.cwd()).resolve()
    if a.target.lower() == "status":
        status(root)
        return 0
    if not a.model:
        raise SystemExit("Add --model opus, --model sonnet or --model gpt.")
    if a.test_model_id:
        if a.root is None:
            raise SystemExit("--test-model-id is only for a test folder (--root).")
        MODEL_ID_OVERRIDE[a.model] = a.test_model_id
    mdir = find_module(root, a.target)
    if a.test_model_id:
        FREE_GB = 6.0  # the fixture is tiny
    md = mdir / a.model
    deviation = None
    if a.prepare:
        if a.out_of_order:
            raise SystemExit("--prepare is not used together with --out-of-order.")
        st_p = "new" if a.restart or not md.exists() else state(md)
        if st_p not in ("new", "failed0", "prep1", "failedprep1", "open2") \
                and not st_p.startswith(("compressx", "failedcompressx", "offerx", "openx")):
            print(f"{mdir.name} / {a.model}: not prepared (state {state_text(st_p)}).")
            return 0
        if st_p.startswith("failed") and not a.retry:
            print(f"{mdir.name} / {a.model}: {state_text(st_p)}. To prepare it again use --prepare --retry.")
            return 1
    if (not md.exists() or state(md) == "new" or a.restart) and not a.prepare and (blockers := order_blockers(mdir, a.model)):
        order = model_order(module_id(mdir))
        if not a.out_of_order:
            raise SystemExit(f"The model order of {mdir.name} is {' → '.join(order)}. Models to finish first: {', '.join(blockers)}.\n"
                             f"  To start out of order add --out-of-order (it is recorded in logs\\order_deviation.json).")
        deviation = {"time": now(), "order": order, "not_done_before": blockers}
    mlock = RunLock(f"{mdir.name} {a.model} lane {a.lane}", f".{mdir.name}.{a.model}", LOCKS / ".model_locks")
    if not mlock.take():  # one run of a model at a time over windows and lanes
        raise SystemExit(f"Another run is in progress for {mdir.name} / {a.model} (another window or lane): {mlock.holder()}\n"
                         "  Run the same command again after it ends.")
    HELD.append(mlock)
    interactive = console(sys.stdin) or bool(sys.stdin and a.test_tty and a.test_model_id)
    lock = RunLock(f"{mdir.name} {a.model}", lane(a.lane))
    who = f"{mdir.name} / {a.model}"
    # answers first, without the lock: the person answers in this window while another module may run in another one
    st0 = state(md) if md.exists() else "new"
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
    # the photo question of a module: asked before round 0 starts, outside the lock
    photo = photo_answers(mdir, a, interactive) if a.restart or st0 == "new" or (st0 == "failed0" and a.retry) else None
    if not lock.held and not lock.take():
        raise SystemExit(f"Another run is in progress (only one at a time in lane {a.lane}): {lock.holder()}\n  Run the same command again after it ends. "
                         "If a questionnaire to answer already exists, the questions start at once without waiting.")
    below_normal()
    cap = MemCap(MEM_CAP_GB)
    cap.assign_self()
    if a.restart and md.exists():
        if not a.yes and input(f"{md} will be moved to {mdir / '_old'} and everything starts again. Continue? (yes): ").strip() != "yes":
            return 1
        move_aside(md, mdir / "_old" / f"{a.model}_{datetime.now():%Y%m%dT%H%M%S}")
    md.mkdir(parents=True, exist_ok=True)
    if deviation:
        write_json(md / "logs" / "order_deviation.json", deviation)
    log = Log(md)
    try:
        return AF.loop(mdir, md, a, log, lock, interactive, photo)
    finally:
        rep = cap.report()
        log(f"peak memory {rep.get('peak_job_memory_gb')} GB (cap {MEM_CAP_GB:.0f} GB, cap reached {rep.get('mem_cap_hits')} times)", show=False)
        write_json(md / "logs" / f"memory_{datetime.now():%Y%m%dT%H%M%S}.json", rep)
        lock.release()


if __name__ == "__main__":
    sys.exit(main())
