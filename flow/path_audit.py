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
OUTSIDE = re.compile(r"(?<![a-z0-9_.-])/[a-z]/[^\s\"'),;\]]+" if os.name == "nt" else
                     r"(?<![a-z0-9_.:-])/(?:users|home|volumes|mnt|media)/[^\s\"'),;\]]+")
CLAUDE_CLI = re.compile(r"(?:^|[\s;&|(`'\"/])claude(?:\.exe)?(?:\s|$|[\"'])")


def norm(s: str) -> str:
    s = re.sub(r"/{2,}", "/", s.replace("\\", "/").lower())
    return re.sub(r"\b([a-z]):/", lambda m: f"/{m.group(1)}/", s)


REF_WORDS = [*(norm(w) for w in CFG["forbidden_words"] if w.strip()), "/.claude", ".claude/projects"]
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
    if any(inside(posixpath.normpath(posixpath.join(b, rel)), own) for b in bases):
        return False
    for root, dirs, _ in os.walk(re.sub(r"^/([a-z])/", r"\1:/", own)):
        dirs[:] = [d for d in dirs if not d.startswith((".", "_"))]
        target = posixpath.normpath(posixpath.join(norm(root), rel))
        if inside(target, own) and exists(target):
            return False
    return True


def audit_stream(stream: Path, md: Path) -> dict:
    own = norm(str(md.resolve()))
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(md.resolve())).lower()
    own_tmp = norm(os.path.join(os.environ.get("TEMP") or tempfile.gettempdir(), "claude", slug))
    allowed = (own, own_tmp, *ALLOWED)
    swaps = [(r, f"{r[:3]}<{i}>") for i, r in enumerate(sorted(allowed, key=len, reverse=True)) if " " in r]
    allowed_short = tuple(short(r, swaps) for r in allowed)
    uses, results, sid = {}, {}, None
    for line in stream.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if e.get("type") == "system" and e.get("subtype") == "init" and e.get("session_id"):
            sid = str(e["session_id"]).lower()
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
    # A match starts only where a word starts: a picture in the record is one word of millions of letters, and trying each letter took hours.
    mine = re.compile(r"(?<![^\s\"'()\[\],;])[^\s\"'()\[\]]*/\.claude/projects/" + re.escape(slug) + "/" + re.escape(sid) + r"/tool-results(?:/[^\s\"'()\[\],;]*)?") if sid else None
    for uid, b in uses.items():
        t = "\n".join(norm(s) for s in strings(b.get("input")))
        if mine:
            t = mine.sub("", t)
        why = [w for w in REF_WORDS if w in t]
        if b.get("name") == "Bash" and CLAUDE_CLI.search(t):
            why.append("claude cli")
        web = b.get("name") in ("WebSearch", "WebFetch")
        if not web and re.search(r"\.\./|/\.\.(?:/|\s|$|[\"'])|(?:^|[\s\"'=(])\.\.(?:$|[\s\"')])", t):
            fp = norm(str((b.get("input") or {}).get("file_path") or "")) if isinstance(b.get("input"), dict) else ""
            bases = ([posixpath.dirname(fp)] if fp.startswith(own) else []) + [own]
            rels = [r for r in REL_DOTDOT.findall(t) if ".." in r and not r.startswith("/")]
            if not rels or any(leaves(r, bases, own) for r in rels):
                why.append("parent (..)")
        for p in [] if web else OUTSIDE.findall(short(t, swaps)):
            if (os.name != "nt" or p[1] in DRIVES) and not p.startswith(allowed_short):
                why.append("outside " + p[:100])
        r = results.get(uid) or {}
        rt = "\n".join(norm(s) for s in strings(r.get("content")))
        empty = bool(r.get("is_error")) or not rt.strip() or rt.strip() in ("no files found", "no matches found", "found 0 files")
        if why:
            flagged.append({"tool": b.get("name"), "why": why[:5], "input": json.dumps(b.get("input"), ensure_ascii=False)[:300],
                            "outcome": "blocked" if empty else "reached"})
        rt_check = re.sub(r"full output saved to: [^\s\"']+", "", rt)
        rt_check = re.sub(r"\[binary content \([^)\n]*\) also saved to [^\]\n]*/\.claude/projects/" + re.escape(slug) + r"/[^\]\n]*(?:\]|$)",
                          "", rt_check, flags=re.M)
        rt_check = mine.sub("", rt_check) if mine else rt_check
        if not empty and any(w in rt_check for w in REF_WORDS):
            shown.append({"tool": b.get("name"), "result": rt[:200]})
    reached = [f for f in flagged if f["outcome"] == "reached"] + shown + inbound
    return {"tool_calls": len(uses), "flagged": flagged, "results_showing_reference": shown, "inbound_messages": inbound,
            "attempts_blocked": sum(f["outcome"] == "blocked" for f in flagged), "reached": len(reached),
            "contaminated": bool(reached)}
