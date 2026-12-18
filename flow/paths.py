from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parent
FILE = TOOL / "paths.json"
KEYS = ("code", "python", "agent_env", "agent_env_codex", "claude_bin", "claude_version", "codex_dir",
        "codex_version", "isaac_runner", "ffmpeg", "forbidden_places", "forbidden_words", "parallel")


def read(file: Path = FILE) -> dict:
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as e:
        raise SystemExit(f"{file}: JSON error at line {e.lineno} column {e.colno}: {e.msg}") from None
    unknown = sorted(set(raw) - set(KEYS)) if isinstance(raw, dict) else ["(not an object)"]
    if unknown:
        raise SystemExit(f"{file}: unknown keys {unknown}; the keys are {', '.join(KEYS)}")
    return {k: v for k, v in raw.items() if v is not None}


def folder(value) -> Path:
    p = Path(value)
    return p if p.is_absolute() else TOOL / p


def command(value, name: str) -> Path:
    return folder(value) if value else Path(shutil.which(name + ".exe") or shutil.which(name) or name)


def machine_parallel() -> int:
    """How many modules are worked on side by side when paths.json does not say: as this computer's memory carries (live.py)."""
    if str(TOOL) not in sys.path:
        sys.path.insert(0, str(TOOL))
    try:
        import live
        return live.default_parallel()
    except ImportError:
        return 6


def load(file: Path = FILE) -> dict:
    raw = read(file)
    env = Path(sys.executable).parent.parent
    code = folder(raw.get("code") or TOOL.parent / "3_sim")
    agent_env = folder(raw.get("agent_env") or env)
    codex_dir = folder(raw["codex_dir"]) if raw.get("codex_dir") else None
    return {
        "code": code,
        "python": folder(raw.get("python") or sys.executable),
        "agent_env": agent_env,
        "agent_env_codex": folder(raw.get("agent_env_codex") or agent_env),
        "claude_bin": command(raw.get("claude_bin"), "claude"),
        "claude_bin_set": bool(raw.get("claude_bin")),
        "claude_version": raw.get("claude_version"),
        "codex_bin": codex_dir / "bin" / ("codex.exe" if os.name == "nt" else "codex") if codex_dir else command(None, "codex"),
        "codex_version": raw.get("codex_version"),
        "parallel": max(1, int(raw.get("parallel") or machine_parallel())),
        "isaac_runner": [str(x) for x in raw["isaac_runner"]] if raw.get("isaac_runner") else None,
        "ffmpeg": folder(raw["ffmpeg"]) if raw.get("ffmpeg") else (Path(shutil.which("ffmpeg")) if shutil.which("ffmpeg") else None),
        "forbidden_places": [folder(p) for p in raw.get("forbidden_places") or []],
        "forbidden_words": [str(w) for w in raw.get("forbidden_words") or []],
    }


CFG = load()
