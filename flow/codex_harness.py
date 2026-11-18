r"""The Codex side of the harness: one session with the Codex CLI instead of Claude Code.

Same prompt, same MCP server, same time limit. Isolation by the Codex elevated Windows sandbox: the agent's commands run
as the sandbox user, may write only in the model folder, and have no network. The user's Codex configuration (plugins,
skills, hooks, memories, rules, AGENTS.md) and web search are off. The Codex JSON events are also rewritten into the
Claude Code stream shape (logs\<tag>_stream.jsonl), so the same path and process-kill audits run on both; the raw
events stay in logs\<tag>_codex.jsonl.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from paths import CFG

CODEX_BIN = CFG["codex_bin"]
CODEX_VERSION = CFG["codex_version"]  # recorded with each session
CODEX_EFFORT = "high"
PROFILE = "cadtwin_interview"
# Codex features that would give the agent more than the shell, file edits and the MCP servers
FEATURES_OFF = ("apps", "browser_use", "browser_use_external", "computer_use", "image_generation", "multi_agent", "plugins",
                "remote_plugin", "goals", "skill_search", "skill_mcp_dependency_install", "tool_suggest", "hooks", "fast_mode",
                "ultrafast_mode", "workspace_dependencies", "in_app_browser", "multi_agent_v2", "sleep_tool")
# kept on: code_mode_host (a code_mode_only model makes its tool calls through the code-mode host; off = no tools)
MCP_ENV_VARS = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "APPDATA",
                "LOCALAPPDATA", "PROGRAMDATA", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE")
# the agent's Python for Codex: the sandbox user cannot read the user profile, so this environment and its base
# interpreter must lie outside it
AGENT_ENV_CODEX = CFG["agent_env_codex"]


def python_exe(env: Path) -> str:
    return (Path(env) / "Scripts" / "python.exe").as_posix()


def codex_prompt(text: str) -> str:
    """The only change of the prompt for Codex: its shell on Windows is PowerShell, and its own Python."""
    return text.replace("{SHELL}", "PowerShell").replace("{PYTHON}", f"`{python_exe(AGENT_ENV_CODEX)}`")


def toml_str(s: str) -> str:
    return json.dumps(s)  # a JSON string is a valid TOML basic string


def config_overrides(md: Path, py: Path, code: Path, state_dir: Path, workers: str, web: bool = False) -> list[str]:
    # The elevated Windows sandbox needs read access to the whole disk (":root"), and it enforces "deny" entries by
    # adding lasting NTFS deny entries to those folders, so none are used: reads outside the model folder are kept out
    # by the prompt and found afterwards by the path audit, as for Claude Code's Bash.
    fs = {":root": "read", ":workspace_roots": "write"}
    fs_toml = "{" + ", ".join(f"{toml_str(k)} = {toml_str(v)}" for k, v in fs.items()) + "}"
    env = {"CADTWIN_STATE_DIR": str(state_dir), "PYTHONPATH": str(code / "src"), "CADTWIN_COACD_WORKERS": workers, "CADTWIN_REVIEW": "1"}
    env_toml = "{" + ", ".join(f"{k} = {toml_str(v)}" for k, v in env.items()) + "}"
    # required: Codex waits for the server before the first turn. An optional server that is still starting is left
    # out without a word; a required one that cannot start stops the session with an error.
    mcp = ("{command = " + toml_str(str(py)) + ', args = ["-u", "-m", "cadtwin.rigid.server"], env = ' + env_toml +
           ", env_vars = [" + ", ".join(toml_str(v) for v in MCP_ENV_VARS) + "], startup_timeout_sec = 120, tool_timeout_sec = 3600"
           ', required = true, default_tools_approval_mode = "approve"}')
    kv = [f"model_reasoning_effort={toml_str(CODEX_EFFORT)}", 'approval_policy="never"', 'windows.sandbox="elevated"',
          f"default_permissions={toml_str(PROFILE)}", f"permissions.{PROFILE}.filesystem={fs_toml}",
          f'web_search="{"live" if web else "disabled"}"', "project_doc_max_bytes=0", 'history.persistence="none"',
          "skills.bundled.enabled=false", "skills.include_instructions=false",
          "agents.enabled=false",  # no sub-agents
          f"mcp_servers.cadtwin-rigid={mcp}"]
    return [x for k in kv for x in ("-c", k)] + [x for f in FEATURES_OFF for x in ("--disable", f)]


def session_cmd(md: Path, model_id: str, thread_id: str | None, last_msg: Path, images: list | tuple = (), **cfg) -> list[str]:
    """The exact command of a Codex session; the prompt goes to stdin ("-"). Images (the photos of the real device) are
    attached to the prompt; they come before the other options, as --image takes several values."""
    common = [*(x for im in images for x in ("--image", str(im))), "--json", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules", "-m", model_id,
              "-o", str(last_msg), *config_overrides(md, **cfg)]
    if thread_id:  # `exec resume` takes no -C: it goes to `exec` before the subcommand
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
    """Codex reports each command with its shell launcher ("C:\\WINDOWS\\...\\powershell.exe" -Command '...'); the launcher
    is Codex's, not the agent's, so the audits look at the script only (the raw events keep the whole line)."""
    s = SHELL_WRAP.sub("", cmd or "", count=1)
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "'\"":
        s = s[1:-1]
    # the launcher line doubles every backslash of the script; undo it so that paths inside the model folder match it
    return re.sub(r"\\{2,}", lambda m: "\\" * (len(m.group(0)) // 2), s)


def to_claude_stream(events: list[dict]) -> list[dict]:
    """Rewrite completed Codex items as Claude Code assistant tool_use / user tool_result pairs, for the audits."""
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
    """Thread id, usage over the turns of this call, tools used, errors and usage-limit signs."""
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
