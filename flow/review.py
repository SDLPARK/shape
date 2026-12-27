import hashlib
import json
import os
import re
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import codex_harness as CX
import run_interview as RI

CAP_USD = 1.0
CHUNK = 12
AT_ONCE = 6
TURNS = 40
TOOLS = ["Read", "Grep", "Glob"]
PROMPT = """You review the rule checks of the {stage} stage of SHAPE, a flow that designs laboratory automation and turns it into
simulation assets, that failed. A rule check is code: it follows its rule to the letter and can call a case its rule did not
foresee a failure (for example an intended contact, or two seats that are never filled at the same time). For each failed
check below, read what it says and the design files it refers to, and decide whether the design really breaks what the rule
guards. Do not change any file and run nothing but commands that read files.{about}

Answer with JSON only, in this form:
{{"checks": [{{"id": "<id>", "verdict": "violation" or "not_a_violation", "reason": "<one or two sentences: the evidence, with the file and what it says>"}}]}}

Say "not_a_violation" only when the files show that what the rule guards against cannot happen in this design; when you are
not sure, say "violation". Give every check below one entry.

Failed checks:
{checks}

Files of the project (paths from the project folder; read what you need):
{files}
"""


def enabled() -> bool:
    return os.environ.get("SHAPE_REVIEW", "on").lower() != "off"


def _key(stage: str, scope: str, model: str, failed: list[dict]) -> str:
    rows = sorted((str(c["id"]), str(c.get("rule") or ""), str(c.get("reason") or "")) for c in failed)
    return hashlib.sha256(json.dumps([stage, scope, model, rows]).encode("utf-8")).hexdigest()[:16]


def said(text: str | None) -> dict:
    """The JSON object in the answer of an agent, {} when it holds none."""
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}


def _parse(text: str, ids: set) -> dict:
    out = {}
    for x in said(text).get("checks") or []:
        if isinstance(x, dict) and str(x.get("id")) in ids and x.get("verdict") in ("violation", "not_a_violation"):
            out[str(x["id"])] = {"verdict": x["verdict"], "reason": str(x.get("reason") or "")[:600]}
    return out


def _ask(project: Path, model: str, prompt: str, rec: Path, cap: float = CAP_USD, turns: int = TURNS,
         dirs: tuple = (), tools: list | None = None, deny: tuple = (), effort: str | None = None, inside: bool = False) -> tuple[str | None, float | None, str | None]:
    """One session that only reads, in `project`; `dirs` are folders outside it that it may read as well. `tools` are its tools in place
    of the reading ones, and `deny` the permission rules that are refused (a site its web tools may not open). An `effort` that is none of
    models.EFFORTS leaves the model at its own. `inside`: a Claude model reads nothing outside `project` and `dirs`."""
    model_id, harness, tools = RI.MODELS[model], RI.HARNESS[model], TOOLS if tools is None else tools
    effort = effort if effort in RI.MD.EFFORTS else None
    try:
        if harness == "codex":
            last = rec.with_suffix(".answer.txt")
            cmd = [str(CX.CODEX_BIN), "exec", "-C", str(project), "--sandbox", "read-only", "--skip-git-repo-check", "--ignore-user-config",
                   "--ignore-rules", "-c", 'windows.sandbox="elevated"', "-m", model_id, *(("-c", f"model_reasoning_effort={CX.toml_str(effort)}") if effort else ()), "-o", str(last), *CX.provider_overrides(model_id), "--json", "-"]
            start = RI.now()
            r = subprocess.run(cmd, input=prompt.encode("utf-8"), capture_output=True, env=RI.clean_env("codex"), cwd=str(project))
            thread = re.search(rb'"thread_id": *"([^"]+)"', r.stdout or b"")
            cost = RI.AC.round_cost(model_id, thread[1].decode(), start, None).get("usd") if thread else None
            full = r.returncode and re.search(rb"usage limit|rate limit|quota", r.stdout or b"", re.I)
            return (last.read_text(encoding="utf-8") if last.is_file() else None), cost, None if r.returncode == 0 else \
                RI.limit_words(RI.AC.limit_resets(thread[1].decode()) if thread else None) if full else f"codex exit {r.returncode}"
        RI.check_usage()
        cmd = [str(RI.CLAUDE_BIN), "-p", "--model", model_id, *(("--effort", effort) if effort else ()), "--setting-sources", "", "--strict-mcp-config",
               "--tools", ",".join(tools), *(() if inside else ("--allowedTools", " ".join(tools))), *(("--disallowedTools", *deny) if deny else ()),
               "--permission-prompts", "none", "--disable-slash-commands",
               *(x for d in dirs for x in ("--add-dir", str(d))),
               "--max-turns", str(turns), "--max-budget-usd", str(cap), "--session-id", str(uuid.uuid4()), "--output-format", "stream-json", "--verbose"]
        out = rec.with_name(f"{rec.stem}_stream.jsonl")
        with open(out, "w", encoding="utf-8") as fh:
            q = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=fh, stderr=subprocess.DEVNULL, env=RI.clean_env(), cwd=str(project))
            q.stdin.write(prompt.encode("utf-8"))
            q.stdin.close()
            seen = RI.LIVE.Watch(q.pid, out, rec.stem)
            try:
                while True:
                    try:
                        q.wait(timeout=RI.PAUSE_POLL_S)
                        break
                    except subprocess.TimeoutExpired:
                        if seen.stalled():
                            RI.kill_tree(q.pid)
                            q.wait()
                            return None, None, f"the session wrote nothing for {RI.LIVE.STALL_MIN} min while its programs were idle, and was stopped"
            finally:
                seen.close()
        seen = RI.records(out)
        doc = next((e for e in reversed(seen) if e.get("type") == "result"), {})
        full = q.returncode and any((e.get("rate_limit_info") or {}).get("status") == "rejected" for e in seen if e.get("type") == "rate_limit_event")
        return doc.get("result"), doc.get("total_cost_usd"), None if q.returncode == 0 else RI.limit_words(RI.limit_resets(seen, None)) if full else f"claude exit {q.returncode}"
    except (OSError, ValueError) as e:
        return None, None, f"{type(e).__name__}: {e}"


def review(project: Path, stage: str, scope: str, model: str, failed: list[dict], files: list[str], log=print, about: str = "") -> dict:
    if not failed or not enabled() or model not in RI.MODELS:
        return {}
    folder = project / "review"
    folder.mkdir(exist_ok=True)
    rec = folder / f"{stage}_{scope}_{_key(stage, scope, model, failed)}.json"
    if rec.is_file():
        try:
            return RI.read_json(rec).get("verdicts") or {}
        except (OSError, ValueError):
            pass
    parts = [failed[k:k + CHUNK] for k in range(0, len(failed), CHUNK)]
    log(f"Review of {len(failed)} failed {stage} checks ({scope}) by {len(parts)} new {model} session(s), at most {CAP_USD:g} USD each")
    verdicts, costs, errs, answers = {}, [], [], []

    def ask(n):
        prompt = PROMPT.format(stage=stage, about=("\n\nThe rule: " + about) if about else "",
                               checks="\n".join(f"- {c['id']} ({c.get('rule') or 'rule'}): {c.get('reason')}" for c in parts[n]),
                               files="\n".join(f"- {f}" for f in files) or "- (none named)")
        return _ask(project, model, prompt, rec if len(parts) == 1 else rec.with_name(f"{rec.stem}_{n}{rec.suffix}"))
    with RI.LIVE.doing(f"Reviewing {len(failed)} failed {stage} checks with an agent, to tell real faults from intended ones", project), \
            ThreadPoolExecutor(max_workers=min(len(parts), AT_ONCE)) as pool:  # each part is a session of its own that only reads
        said = list(pool.map(ask, range(len(parts))))
    for part, (text, cost, err) in zip(parts, said, strict=True):
        verdicts.update(_parse(text or "", {str(c["id"]) for c in part}))
        costs.append(cost), errs.append(err), answers.append(text)
    cost = sum(c for c in costs if isinstance(c, (int, float))) if any(isinstance(c, (int, float)) for c in costs) else None
    err = "; ".join(e for e in errs if e) or None
    RI.write_json(rec, {"stage": stage, "scope": scope, "model": RI.MODELS[model], "time": RI.now(), "cost_usd": cost, "error": err,
                        "failed": failed, "verdicts": verdicts, "answer": answers[0] if len(answers) == 1 else answers, "sessions": len(parts)})
    freed = [i for i, v in verdicts.items() if v["verdict"] == "not_a_violation"]
    log(f"Review: {len(freed)} of {len(failed)} released{' (' + ', '.join(freed) + ')' if freed else ''}"
        + (f", {cost:.2f} USD" if isinstance(cost, (int, float)) else "") + (f"; {err}" if err else "") + f" ({rec.name})")
    return verdicts


def release(checks: list[dict], verdicts: dict, record: str) -> list[str]:
    out = []
    for c in checks:
        v = verdicts.get(str(c.get("id")))
        if c.get("status") == "fail" and v and v["verdict"] == "not_a_violation":
            c["rule"] = {"status": "fail", "reason": c.get("reason")}
            c["released"] = {"by": "review agent", "reason": v["reason"], "record": record}
            c["status"] = "pass"
            c["reason"] = f"released by the review agent ({v['reason']}); the rule found: {c['rule']['reason']}"
            out.append(str(c["id"]))
    return out


def record_of(project: Path, stage: str, scope: str, model: str, failed: list[dict]) -> str:
    return f"review/{stage}_{scope}_{_key(stage, scope, model, failed)}.json"


ISOLATION = ("an agent session works on one module and may read and write only inside its own folder ({folder}): no other "
             "module, no earlier result kept aside, no reference answer. The check flags every tool call whose input names a path "
             "outside that folder (or a '..' in it) and every tool result that shows such a path; one that reached something makes "
             "the session contaminated. Judge whether the session really read or wrote material outside its folder; text that only "
             "looks like a path, or a path the tool runner itself wrote (for example where it saved a long output) and the session "
             "did not open, is not a violation.")


ISAAC = ("the Isaac Sim run of the batch (system/isaac). The runner judges its recording with one number only, the position noise of the "
         "simulator ({noise} mm; an angle counts by the displacement it makes at the extent of what turns), and holds no thresholds and no "
         "special cases beyond it: a press, a stop on an item and an intended contact look to it like a collision. Each event below is what it "
         "noticed, with the measured facts: a contact pair (who with whom, how deep, how hard, when, the plan row then, whether an item was "
         "carried then, whether the pieces were built into each other before the plan began), a joint move that stopped short (asked, travel, "
         "the effort limit of its model, what its body touched meanwhile), a held item that shifted or was set down off its place, an item off "
         "its place after a set-down, a loose part that moved, a wave off its amplitude or cycles, the arm off the frames of its plan, a command "
         "faster than its joint's limit. For each, decide whether it shows an error of the design or of the assets (a part that reaches into "
         "another, an item lost or set down wrong, a joint blocked by what it should clear, a drive too weak for its load) or an intended or "
         "normal behaviour of the device (a press with the force its model allows, a contact the operation needs, a part meant to move, "
         "settling the device tolerates). The full rows are in system/isaac/results/motion_report.json (`drives`, `carries`, `collisions`, "
         "`loose` of each entry); the job says what was asked, the workflow which row does what.")
ISAAC_FILES = ["system/isaac/results/motion_report.json", "system/isaac/job/job.json", "system/workflow.json", "concept/design.json",
               "modules/<id>_<name>/<model>/result/package/report.json (the model of each module)"]


def isaac_rows(events: list[dict]) -> list[dict]:
    return [{"id": str(e["id"]), "rule": str(e.get("kind") or "event"), "reason": f"{e.get('what')}: {e.get('why')}"} for e in events]


def isaac(project: Path, model: str, events: list[dict], log=print, noise_mm=None) -> tuple[dict, str | None]:
    rows = isaac_rows(events)
    if not rows or model not in RI.MODELS:
        return {}, None
    return review(project, "isaac", "system", model, rows, ISAAC_FILES, log, about=ISAAC.format(noise=noise_mm)), record_of(project, "isaac", "system", model, rows)


def isolation(md: Path, tag: str, hits: list, log=print) -> tuple[bool, str | None]:
    project, model = md.parents[2], md.name
    if not hits or model not in RI.MODELS:
        return False, None
    failed = [{"id": f"H{k + 1}", "rule": "work-folder isolation", "reason": json.dumps(h, ensure_ascii=False)[:700]} for k, h in enumerate(hits)]
    rel = md.relative_to(project).as_posix()
    scope = f"{md.parent.name.split('_')[0]}_{tag}"
    v = review(project, "isolation", scope, model, failed, [f"{rel}/logs/{tag}_stream.jsonl (the session, one event a line)"], log,
               about=ISOLATION.format(folder=rel))
    ok = bool(v) and all((v.get(c["id"]) or {}).get("verdict") == "not_a_violation" for c in failed)
    return ok, record_of(project, "isolation", scope, model, failed)
