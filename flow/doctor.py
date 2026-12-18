"""Checks that SHAPE can run on this computer: the Python of the tools, the agent programs, Isaac Sim, ffmpeg, memory and disk.
usage: doctor.py [--json]"""
import json
import os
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
    claude = version([str(CFG["claude_bin"]), "--version"])
    codex = version([str(CFG["codex_bin"]), "--version"])
    add("claude", bool(claude) or None, f"Claude Code {claude}" if claude else "Claude Code not found",
        "Install Claude Code and log in, to use Claude models.")
    add("codex", bool(codex) or None, f"Codex CLI {codex}" if codex else "Codex CLI not found", "Install the Codex CLI and log in, to use OpenAI models.")
    if not claude and not codex:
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
            add("memory", free >= 8, f"{free:.0f} GB of memory free", "Close other programs: an agent session and a CAD build need about 8 GB.")
    except Exception:  # noqa: BLE001 - the check reports, it does not stop
        pass
    disk = shutil.disk_usage(ROOT).free / 1e9
    add("disk", disk >= 20, f"{disk:.0f} GB free on the disk of SHAPE", "Free some disk space: a project takes 5 to 30 GB.")
    git = version(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"])
    add("version", bool(git) or None, f"SHAPE {git}" if git else "not a git copy: updates are not checked")
    return out


if __name__ == "__main__":
    rows = checks()
    if "--json" in sys.argv:
        print(json.dumps({"checks": rows}, ensure_ascii=False))
    else:
        for r in rows:
            print({True: "ok  ", False: "FIX ", None: "--  "}[r["ok"]] + r["said"] + (f"  ({r['fix']})" if r.get("fix") else ""))
    sys.exit(0 if all(r["ok"] is not False for r in rows) else 1)
