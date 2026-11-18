"""Machine-specific settings of the harness, read from `paths.json` next to this file.

`paths.example.json` lists the keys. A key that is missing or null, or a missing file, takes the default:
the code in `3_sim` next to this folder, the interpreter that runs the tool, the CLIs found on PATH, empty lists.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parent
FILE = TOOL / "paths.json"
KEYS = ("code", "code_measure", "python", "agent_env", "agent_env_codex", "claude_bin", "claude_version", "codex_dir",
        "codex_version", "isaac_runner", "forbidden_places", "forbidden_words", "parallel")
GONE = ("solidedge_mcp", "cad_in_stage3")  # keys of the time a CAD program drew the CAD: read and left out, so an old file still loads


def read(file: Path = FILE) -> dict:
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as e:
        raise SystemExit(f"{file}: JSON error at line {e.lineno} column {e.colno}: {e.msg}") from None
    unknown = sorted(set(raw) - set(KEYS) - set(GONE)) if isinstance(raw, dict) else ["(not an object)"]
    if unknown:
        raise SystemExit(f"{file}: unknown keys {unknown}; the keys are {', '.join(KEYS)}")
    return {k: v for k, v in raw.items() if v is not None and k not in GONE}


def folder(value) -> Path:
    p = Path(value)
    return p if p.is_absolute() else TOOL / p


def command(value, name: str) -> Path:
    """A CLI: the configured file, else the one PATH finds (the .exe before a .cmd shim, which would mangle a prompt
    given as an argument), else its bare name."""
    return folder(value) if value else Path(shutil.which(name + ".exe") or shutil.which(name) or name)


def load(file: Path = FILE) -> dict:
    raw = read(file)
    env = Path(sys.executable).parent.parent  # <environment>\Scripts\python.exe
    code = folder(raw.get("code") or TOOL.parent / "3_sim")
    agent_env = folder(raw.get("agent_env") or env)
    codex_dir = folder(raw["codex_dir"]) if raw.get("codex_dir") else None
    return {
        "code": code,
        "code_measure": folder(raw.get("code_measure") or code),
        "python": folder(raw.get("python") or sys.executable),
        "agent_env": agent_env,
        "agent_env_codex": folder(raw.get("agent_env_codex") or agent_env),
        "claude_bin": command(raw.get("claude_bin"), "claude"),
        "claude_bin_set": bool(raw.get("claude_bin")),
        "claude_version": raw.get("claude_version"),
        "codex_bin": codex_dir / "bin" / "codex.exe" if codex_dir else command(None, "codex"),
        "codex_version": raw.get("codex_version"),
        # how many modules of a stage run at once (each its own process, session and files); 1 = one after the other
        "parallel": max(1, int(raw.get("parallel") or 4)),
        # a command (list) that runs an Isaac job and brings back what it writes; {job} and {results} are folders
        "isaac_runner": [str(x) for x in raw["isaac_runner"]] if raw.get("isaac_runner") else None,
        "forbidden_places": [folder(p) for p in raw.get("forbidden_places") or []],
        "forbidden_words": [str(w) for w in raw.get("forbidden_words") or []],
    }


CFG = load()
