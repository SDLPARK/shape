"""Audit of process-kill commands in one agent session, after the session (nothing is blocked while it runs).

For each kill command: the command, the target PID, that PID's command line (looked up in the tool results the agent
saw before) and whose process it was. "own": the command line names the run or its work folder, or is a python started
with a relative work/... path. "unknown": no command line was found. "other": a process of another session.
"""
from __future__ import annotations

import json
import re

KILL = re.compile(r"(?i)taskkill|stop-process|\bkill\s+-?\d|\bpkill\b|\bkillall\b|wsl(\.exe)?\s+--(shutdown|terminate)")
PID = re.compile(r"(?i)(?:/+pid\s+|-id\s+|-processid\s+|\bkill\s+(?:-\d+\s+)?)(\d{2,7})")


def _text(c) -> str:
    if isinstance(c, list):
        return " ".join(x.get("text", "") for x in c if isinstance(x, dict))
    return str(c or "")


def audit(events: list[dict], run_id: str, work: str) -> dict:
    uses, results = [], {}
    for e in events:
        for blk in ((e.get("message") if isinstance(e.get("message"), dict) else {}).get("content") or []):  # a permission_denied event carries a string
            if not isinstance(blk, dict):
                continue
            if blk.get("type") == "tool_use":
                uses.append(blk)
            elif blk.get("type") == "tool_result":
                results[blk.get("tool_use_id")] = _text(blk.get("content"))
    seen_text, rows = [], []
    for u in uses:
        cmd = json.dumps(u.get("input") or {}, ensure_ascii=False)
        if u.get("name") in ("Bash", "PowerShell") and KILL.search(cmd):
            for pid in PID.findall(cmd) or [None]:
                line = None
                if pid:
                    for t in reversed(seen_text):  # that PID's command line in the nearest earlier result
                        m = re.search(rf"(?s)ProcessId\s*:\s*{pid}\s*\n\s*CommandLine\s*:\s*([^\n]+)", t) \
                            or re.search(rf"(?m)^.*\b{pid}\b.*$", t)
                        if m:
                            line = (m.group(1) if m.lastindex else m.group(0)).strip()[:300]
                            break
                res_text = results.get(u.get("id"), "")
                if re.search(r"(?i)(pkill|killall|taskkill|kill)[^\n]{0,40}command not found|not recognized as", res_text):
                    owner = "not_run"  # the command does not exist, nothing ran (pkill in Git Bash)
                elif line is None:
                    owner = "unknown"
                elif run_id in line or work.replace("\\", "/").lower() in line.replace("\\", "/").lower() \
                        or re.search(r"(?i)python[^\n]*\s(-I\s+)?work[/\\]", line):
                    owner = "own"
                else:
                    owner = "other"
                rows.append({"command": cmd[:300], "pid": pid, "command_line": line, "owner": owner,
                             "result": results.get(u.get("id"), "")[:200]})
        seen_text.append(results.get(u.get("id"), ""))
    return {"count": len(rows), "other": sum(1 for r in rows if r["owner"] == "other"),
            "unknown": sum(1 for r in rows if r["owner"] == "unknown"), "rows": rows[:20]}
