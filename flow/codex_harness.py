from __future__ import annotations

import json
import os
import re
from pathlib import Path

import extensions as EXT
import models as MD
from paths import CFG

CODEX_BIN = CFG["codex_bin"]
CODEX_VERSION = CFG["codex_version"]
CODEX_EFFORT = "high"
PROFILE = "cadtwin_interview"
FEATURES_OFF = ("apps", "browser_use", "browser_use_external", "computer_use", "image_generation", "multi_agent", "plugins",
                "remote_plugin", "goals", "skill_search", "skill_mcp_dependency_install", "tool_suggest", "hooks", "fast_mode",
                "ultrafast_mode", "workspace_dependencies", "in_app_browser", "multi_agent_v2", "sleep_tool")
MCP_ENV_VARS = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "APPDATA",
                "LOCALAPPDATA", "PROGRAMDATA", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE") + (("HOME", "TMPDIR") if os.name != "nt" else ())
AGENT_ENV_CODEX = CFG["agent_env_codex"]
MCP_START_S = 600  # the first start of the tool server after a while reads thousands of files from the disk


def env_bin(env: Path) -> str:
    return str(Path(env) / ("Scripts" if os.name == "nt" else "bin"))


def python_exe(env: Path) -> str:
    return (Path(env_bin(env)) / ("python.exe" if os.name == "nt" else "python")).as_posix()


def codex_prompt(text: str) -> str:
    return text.replace("{SHELL}", "PowerShell" if os.name == "nt" else "Bash").replace("{PYTHON}", f"`{python_exe(AGENT_ENV_CODEX)}`")


def toml_str(s: str) -> str:
    return json.dumps(s)


def config_overrides(py: Path, code: Path, state_dir: Path, workers: str, web: bool = False) -> list[str]:
    fs = {":root": "read", ":workspace_roots": "write"}
    fs_toml = "{" + ", ".join(f"{toml_str(k)} = {toml_str(v)}" for k, v in fs.items()) + "}"
    env = {"CADTWIN_STATE_DIR": str(state_dir), "PYTHONPATH": str(code / "src"), "CADTWIN_COACD_WORKERS": workers, "CADTWIN_REVIEW": "1", **EXT.ENV}
    env_toml = "{" + ", ".join(f"{k} = {toml_str(v)}" for k, v in env.items()) + "}"
    mcp = ("{command = " + toml_str(str(py)) + ', args = ["-u", "-m", "cadtwin.rigid.server"], env = ' + env_toml +
           ", env_vars = [" + ", ".join(toml_str(v) for v in MCP_ENV_VARS) + f"], startup_timeout_sec = {MCP_START_S}, tool_timeout_sec = 3600"
           ', required = true, default_tools_approval_mode = "approve"}')
    kv = [f"model_reasoning_effort={toml_str(CODEX_EFFORT)}", 'approval_policy="never"', 'windows.sandbox="elevated"',
          f"default_permissions={toml_str(PROFILE)}", f"permissions.{PROFILE}.filesystem={fs_toml}",
          f'web_search="{"live" if web else "disabled"}"', "project_doc_max_bytes=0", 'history.persistence="none"',
          "skills.bundled.enabled=false", "skills.include_instructions=false",
          "agents.enabled=false",
          f"mcp_servers.cadtwin-rigid={mcp}"]
    return [x for k in kv for x in ("-c", k)] + [x for f in FEATURES_OFF for x in ("--disable", f)]


def provider_overrides(model_id: str) -> list[str]:
    """A model of models.local.json: its own OpenAI-compatible server (the Responses API, the only one Codex speaks)."""
    pv = MD.provider(model_id)
    if not pv:
        return []
    table = {"name": str(pv.get("name") or model_id), "base_url": str(pv["base_url"]), "wire_api": "responses",
             **({"env_key": str(pv["env_key"])} if pv.get("env_key") else {})}
    kv = ['model_provider="shape_local"', "model_providers.shape_local={" + ", ".join(f"{k} = {toml_str(v)}" for k, v in table.items()) + "}"]
    kv += [f"{k}={int(pv[k])}" for k in ("model_context_window", "model_auto_compact_token_limit") if isinstance(pv.get(k), int)]
    return [x for k in kv for x in ("-c", k)]


def session_cmd(md: Path, model_id: str, thread_id: str | None, last_msg: Path, images: list | tuple = (), **cfg) -> list[str]:
    if MD.provider(model_id):
        cfg["web"] = False
    common = [*(x for im in images for x in ("--image", str(im))), "--json", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules", "-m", model_id,
              "-o", str(last_msg), *config_overrides(**cfg), *provider_overrides(model_id)]
    if thread_id:
        return [str(CODEX_BIN), "exec", "-C", str(md), "resume", *common, thread_id, "-"]
    return [str(CODEX_BIN), "exec", "-C", str(md), *common, "-"]


def _text(o) -> str:
    if isinstance(o, str):
        return o
    if isinstance(o, list):
        return "\n".join(_text(x) for x in o)
    if isinstance(o, dict):
        for k in ("text", "content", "structured_content", "output"):
            if k in o and o[k] is not None:
                return _text(o[k])
        return json.dumps(o, ensure_ascii=False)
    return "" if o is None else str(o)


SHELL_WRAP = re.compile(r'^\s*"?[A-Za-z]:\\[^"]*?\\(?:powershell|pwsh|cmd)(?:\.exe)?"?\s+(?:-NoProfile\s+|-NonInteractive\s+)*(?:-Command|/c)\s+',
                        re.I)


def inner_command(cmd: str | None) -> str:
    s = SHELL_WRAP.sub("", cmd or "", count=1)
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "'\"":
        s = s[1:-1]
    return re.sub(r"\\{2,}", lambda m: "\\" * (len(m.group(0)) // 2), s)


def to_claude_stream(events: list[dict]) -> list[dict]:
    out = []
    for e in events:
        if e.get("type") != "item.completed":
            continue
        it = e.get("item") or {}
        kind, iid = it.get("type") or it.get("item_type"), it.get("id")
        if kind == "command_execution":
            use = {"name": "Bash", "input": {"command": inner_command(it.get("command"))}}
            res = {"content": it.get("aggregated_output") or "", "is_error": it.get("status") != "completed" or (it.get("exit_code") not in (0, None))}
        elif kind == "file_change":
            use = {"name": "Edit", "input": {"changes": it.get("changes")}}
            res = {"content": it.get("status") or "", "is_error": it.get("status") != "completed"}
        elif kind == "mcp_tool_call":
            use = {"name": f"mcp__{it.get('server')}__{it.get('tool')}", "input": it.get("arguments")}
            err = it.get("error")
            res = {"content": _text(err if err else it.get("result")), "is_error": bool(err) or it.get("status") != "completed"}
        elif kind in ("web_search", "todo_list"):
            use = {"name": kind, "input": {k: v for k, v in it.items() if k not in ("id", "type")}}
            res = {"content": "", "is_error": False}
        else:
            continue
        out.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": iid, **use}]}})
        out.append({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": iid, **res}]}})
    return out


def summarize(events: list[dict]) -> dict:
    thread = next((e.get("thread_id") for e in events if e.get("type") == "thread.started"), None)
    usage, turns, errors, tools = {}, 0, [], {}
    for e in events:
        t = e.get("type")
        if t == "turn.completed":
            turns += 1
            for k, v in (e.get("usage") or {}).items():
                if isinstance(v, (int, float)):
                    usage[k] = usage.get(k, 0) + v
        elif t in ("turn.failed", "error"):
            errors.append(json.dumps(e, ensure_ascii=False)[:500])
        elif t == "item.completed":
            it = e.get("item") or {}
            k = it.get("type")
            name = f"mcp__{it.get('server')}__{it.get('tool')}" if k == "mcp_tool_call" else k
            tools[name] = tools.get(name, 0) + 1
    low = " ".join(errors).lower()
    limit = any(w in low for w in ("usage limit", "rate limit", "quota", "429"))
    return {"thread_id": thread, "turns": turns, "usage": usage, "errors": errors[:10], "usage_limit": limit, "items": tools}
