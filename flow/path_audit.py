r"""Path audit of one agent session: did the agent try to reach anything outside its own model folder, and did it
succeed? run_interview.py runs it after every session; by hand:

    python -I path_audit.py <model folder> <tag>        (the session's tag: round0, prep1, apply_round1, chat2_1 ...)

Every tool call input (file paths, Bash commands, code written with Write/Edit, MCP tool arguments) is checked after
normalising slashes and drive letters. A call is flagged when it names a forbidden word ("forbidden_words" in
paths.json) or another session's records, a parent step (..), or an absolute path that is not inside the model folder
(the agent's Python environments and, when "claude_bin" is set, the folder of the CLI are allowed; these folders and
the model folder may have blanks in their paths). A flagged call whose
tool result is an error (refused by the permission rules) or empty is "blocked"; otherwise it is "reached" and the
session is treated as contaminated. Tool results that show a forbidden word (for example a listing) count as "reached"
too.

Not flagged:
- a relative path with ".." that resolves inside the model folder: from the folder of the file being written, from the
  model folder, or from any folder inside it when it lands on something that exists there;
- the session's own large tool results, which Claude Code saves under %TEMP%\claude\<slug of the model folder>\ and the
  agent reads back;
- text Claude Code itself puts into the session (`isSynthetic`): the summary a long session goes on from when its
  record no longer fits. It is the session's own earlier work, not a word from outside;
- a drive path ("/c/...") that does not start where a path starts or names a drive this machine does not have: text
  such as "Y/Z/X cylinder" or the regex "[\s\S]" is not a path.
Paths escaped in JSON that the agent writes ("C:\\work\\...") are read as paths: a run of "/" counts as one.
"""
from __future__ import annotations

import json
import os
import posixpath
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paths import CFG  # noqa: E402

DRIVES = {d for d in "abcdefghijklmnopqrstuvwxyz" if os.path.exists(f"{d}:/")}
CLAUDE_CLI = re.compile(r"(?:^|[\s;&|(`'\"/])claude(?:\.exe)?(?:\s|$|[\"'])")  # a Bash call of the claude CLI


def norm(s: str) -> str:
    s = re.sub(r"/{2,}", "/", s.replace("\\", "/").lower())
    return re.sub(r"\b([a-z]):/", lambda m: f"/{m.group(1)}/", s)


# words a session must not name or be shown: those of paths.json, and other sessions' records (a listing that shows
# claude.exe is not one)
REF_WORDS = [*(norm(w) for w in CFG["forbidden_words"] if w.strip()), "/.claude", ".claude/projects"]
# absolute paths outside the model folder that a session may name
ALLOWED = [norm(str(p)) for p in (CFG["agent_env"], CFG["agent_env_codex"],
                                  *([CFG["claude_bin"].parent] if CFG["claude_bin_set"] else []))]


def strings(o) -> list[str]:
    if isinstance(o, str):
        return [o]
    if isinstance(o, dict):
        return [s for v in o.values() for s in strings(v)]
    if isinstance(o, list):
        return [s for v in o for s in strings(v)]
    return []


REL_DOTDOT = re.compile(r"(?:[a-z0-9_.-]+/)*(?:\.\./)+[a-z0-9_./-]*|(?:[a-z0-9_.-]+/)*\.\.(?=$|[\s\"')])")


def exists(p: str) -> bool:
    return os.path.exists(re.sub(r"^/([a-z])/", r"\1:/", p))


def short(text: str, swaps: list) -> str:
    for root, stand_in in swaps:
        text = text.replace(root, stand_in)
    return text


def inside(target: str, own: str) -> bool:
    return target == own or target.startswith(own + "/")


def leaves(rel: str, bases: list[str], own: str) -> bool:
    """True when the relative path `rel` (with ..) resolves outside `own` from every base it could be relative to"""
    if any(inside(posixpath.normpath(posixpath.join(b, rel)), own) for b in bases):
        return False
    # also from each folder inside the model folder, but only to something that exists there
    for root, dirs, _ in os.walk(re.sub(r"^/([a-z])/", r"\1:/", own)):
        dirs[:] = [d for d in dirs if not d.startswith((".", "_"))]
        target = posixpath.normpath(posixpath.join(norm(root), rel))
        if inside(target, own) and exists(target):
            return False
    return True


def audit_stream(stream: Path, md: Path) -> dict:
    own = norm(str(md.resolve()))
    # Claude Code keeps a session's large tool results under %TEMP%\claude\<project slug>\ (slug = the working folder
    # with every non-alphanumeric character as "-"); reading one back is the session's own output, not outside material
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(md.resolve())).lower()
    own_tmp = norm(os.path.join(os.environ.get("TEMP") or tempfile.gettempdir(), "claude", slug))
    allowed = (own, own_tmp, *ALLOWED)
    # a path is read up to the next blank, so an allowed folder with a blank in its path gets a stand-in without one
    swaps = [(r, f"{r[:3]}<{i}>") for i, r in enumerate(sorted(allowed, key=len, reverse=True)) if " " in r]
    allowed_short = tuple(short(r, swaps) for r in allowed)
    uses, results = {}, {}
    for line in stream.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        m = e.get("message") if isinstance(e.get("message"), dict) else {}
        for b in m.get("content") if isinstance(m.get("content"), list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                uses[b.get("id")] = b
            elif b.get("type") == "tool_result":
                results[b.get("tool_use_id")] = b
    flagged, shown, inbound = [], [], []
    for line in stream.read_text(encoding="utf-8").splitlines():
        low = line.lower()
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "cross-session-message" in low or "cross_session_message" in low:
            inbound.append({"type": e.get("type"), "subtype": e.get("subtype"), "why": "cross-session envelope", "text": line[:200]})
            continue
        if e.get("type") == "user" and not e.get("isSynthetic"):
            c = (e.get("message") or {}).get("content")
            texts = [c] if isinstance(c, str) else [x.get("text", "") for x in c or [] if isinstance(x, dict) and x.get("type") == "text"]
            if texts:
                inbound.append({"type": "user", "why": "user text outside the prompt", "text": " ".join(texts)[:200]})
    for uid, b in uses.items():
        t = "\n".join(norm(s) for s in strings(b.get("input")))
        why = [w for w in REF_WORDS if w in t]
        if b.get("name") == "Bash" and CLAUDE_CLI.search(t):
            why.append("claude cli")
        web = b.get("name") in ("WebSearch", "WebFetch")  # a query or an address is not a path of this machine
        if not web and re.search(r"\.\./|/\.\.(?:/|\s|$|[\"'])|(?:^|[\s\"'=(])\.\.(?:$|[\s\"')])", t):
            # resolve each relative ".." path: from the folder of the file being written or edited, and from the model
            # folder (the session's working folder); flag only when it leaves the model folder from every base
            fp = norm(str((b.get("input") or {}).get("file_path") or "")) if isinstance(b.get("input"), dict) else ""
            bases = ([posixpath.dirname(fp)] if fp.startswith(own) else []) + [own]
            rels = [r for r in REL_DOTDOT.findall(t) if ".." in r and not r.startswith("/")]
            if not rels or any(leaves(r, bases, own) for r in rels):
                why.append("parent (..)")
        for p in [] if web else re.findall(r"(?<![a-z0-9_.-])/[a-z]/[^\s\"'),;\]]+", short(t, swaps)):
            if p[1] in DRIVES and not p.startswith(allowed_short):
                why.append("outside " + p[:100])
        r = results.get(uid) or {}
        rt = "\n".join(norm(s) for s in strings(r.get("content")))
        # nothing came back: an error (refused), or an empty search ("No files found", "No matches found")
        empty = bool(r.get("is_error")) or not rt.strip() or rt.strip() in ("no files found", "no matches found", "found 0 files")
        if why:
            flagged.append({"tool": b.get("name"), "why": why[:5], "input": json.dumps(b.get("input"), ensure_ascii=False)[:300],
                            "outcome": "blocked" if empty else "reached"})
        # Claude Code's own notice that a large result was saved in this session's folder (.claude/projects/<this session>)
        # names that path; the notice is not the agent reaching another session, so it is left out of the check
        rt_check = re.sub(r"full output saved to: [^\s\"']+", "", rt)
        # the same for a fetched file that is not text (a PDF): "[binary content (...) also saved to <this session's folder>...]"
        rt_check = re.sub(r"\[binary content \([^)\n]*\) also saved to [^\]\n]*/\.claude/projects/" + re.escape(slug) + r"/[^\]\n]*(?:\]|$)",
                          "", rt_check, flags=re.M)
        if not empty and any(w in rt_check for w in REF_WORDS):  # an error message repeating the asked path shows nothing
            shown.append({"tool": b.get("name"), "result": rt[:200]})
    reached = [f for f in flagged if f["outcome"] == "reached"] + shown + inbound
    return {"tool_calls": len(uses), "flagged": flagged, "results_showing_reference": shown, "inbound_messages": inbound,
            "attempts_blocked": sum(f["outcome"] == "blocked" for f in flagged), "reached": len(reached),
            "contaminated": bool(reached)}


if __name__ == "__main__":
    md, tag = Path(sys.argv[1]), sys.argv[2]
    res = audit_stream(md / "logs" / f"{'round' + tag if tag.isdigit() else tag}_stream.jsonl", md)
    for f in res["flagged"]:
        print(f["outcome"], f["tool"], f["why"], f["input"][:160])
    print(json.dumps({k2: v for k2, v in res.items() if k2 not in ("flagged", "results_showing_reference", "inbound_messages")} | {"inbound": len(res["inbound_messages"])}, ensure_ascii=False))
