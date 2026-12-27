"""Checks that SHAPE can run on this computer: the Python of the tools, the agent programs, Isaac Sim, ffmpeg, memory and disk.
usage: doctor.py [--json] [--agent claude | codex]   --agent: only whether this agent program is installed and logged in"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOL))
ROOT = TOOL.parent
QUIET = {"capture_output": True, "text": True, "errors": "replace", "timeout": 40, "stdin": subprocess.DEVNULL,
         "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


def version(cmd: list) -> str | None:
    try:
        r = subprocess.run(cmd, **QUIET)
        return (r.stdout or r.stderr).strip().splitlines()[0][:80] if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, IndexError):
        return None


AGENT = {"claude": ("Claude Code", "claude_bin", ["auth", "status"], "claude auth login",
                    "irm https://claude.ai/install.ps1 | iex" if os.name == "nt" else "curl -fsSL https://claude.ai/install.sh | bash"),
         "codex": ("Codex CLI", "codex_bin", ["login", "status"], "codex login", "npm install -g @openai/codex")}


def agent(harness: str, cfg: dict) -> dict:
    """Whether the program an agent runs on is ready: `need` is "install", "login" or None, `how` the commands for it.
    A program that does not tell whether it is logged in counts as ready."""
    name, key, ask, login, install = AGENT[harness]
    found = version([str(cfg[key]), "--version"])
    if not found:
        return {"program": name, "need": "install", "how": [install, login], "version": None, "plan": None}
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "CODEX_"))}  # as the sessions run
    try:
        r = subprocess.run([str(cfg[key]), *ask], **QUIET, env=env)
        said = r.stdout + r.stderr
    except (OSError, subprocess.SubprocessError):
        said = ""
    out = re.search(r'not logged in|"loggedIn":\s*false', said, re.I)
    plan = re.search(r'"subscriptionType":\s*"(\w+)"', said) or re.search(r'"authMethod":\s*"((?!claude\.ai)[^"]+)"', said)  # an API key has no plan
    return {"program": name, "need": "login" if out else None, "how": [login] if out else [], "version": found, "plan": plan[1] if plan and not out else None}


def checks() -> list[dict]:
    out = []

    def add(key: str, ok: bool | None, said: str, fix: str = "") -> None:
        out.append({"key": key, "ok": ok, "said": said, **({"fix": fix} if fix and not ok else {})})

    try:
        from paths import CFG
    except SystemExit as e:
        add("paths", False, str(e), "Fix flow/paths.json or delete it to use the defaults.")
        return out
    add("paths", True, "flow/paths.json read" if (TOOL / "paths.json").is_file() else "no flow/paths.json: the defaults are used")
    py = Path(CFG["python"])
    probe = version([str(py), "-c", "import sys; sys.path.insert(0, sys.argv[1]); import cadtwin.rigid.server; print('ok')",
                     str(Path(CFG["code"]) / "src")]) if py.is_file() else None
    add("python", bool(probe), f"tools Python: {py}" if probe else f"the tools Python cannot load the CAD tools: {py}",
        "Run the install step of the README again (3_sim/.venv).")
    ready = []
    for key, made in (("claude", "Claude"), ("codex", "OpenAI")):
        a = agent(key, CFG)
        ready.append(not a["need"])
        add(key, ready[-1] or None, f"{a['program']} {a['version']}" + (", not logged in" if a["need"] else "") if a["version"] else f"{a['program']} not found",
            f"To use {made} models: " + ", then ".join(a["how"]))
    if not any(ready):
        out[-1]["ok"] = out[-2]["ok"] = False
    isaac = CFG.get("isaac_runner")
    add("isaac", True if isaac else None, "Isaac Sim runner set in flow/paths.json" if isaac else "no Isaac Sim runner: the last test step is skipped",
        "Set isaac_runner in flow/paths.json to test the assets in Isaac Sim.")
    ff = CFG.get("ffmpeg")
    add("ffmpeg", True if ff else None, f"ffmpeg: {ff}" if ff else "ffmpeg not found: videos are not made", "Install ffmpeg to make videos.")
    try:
        import live
        m = live.machine() or {}
        free = m.get("free_gb")
        if free is not None:
            add("memory", not m["low"], f"{free} GB of memory free", f"Close other programs: a run starts once {m['need_gb']} GB is free.")
    except Exception:  # noqa: BLE001 - the check reports, it does not stop
        pass
    disk = shutil.disk_usage(ROOT).free / 1e9
    add("disk", disk >= 20, f"{disk:.0f} GB free on the disk of SHAPE", "Free some disk space: a project takes 5 to 30 GB.")
    git = version(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"])
    file = ROOT / "VERSION"
    name = f"V{file.read_text(encoding='utf-8').strip()} ({git})" if file.is_file() else git
    add("version", bool(git) or None, f"SHAPE {name}" if git else "not a git copy: updates are not checked")
    return out


if __name__ == "__main__":
    if "--agent" in sys.argv[1:-1]:
        from paths import CFG as PATHS
        print(json.dumps(agent(sys.argv[sys.argv.index("--agent") + 1], PATHS)))
        sys.exit()
    rows = checks()
    if "--json" in sys.argv:
        print(json.dumps({"checks": rows}, ensure_ascii=False))
    else:
        for r in rows:
            print({True: "ok  ", False: "FIX ", None: "--  "}[r["ok"]] + r["said"] + (f"  ({r['fix']})" if r.get("fix") else ""))
    sys.exit(0 if all(r["ok"] is not False for r in rows) else 1)
