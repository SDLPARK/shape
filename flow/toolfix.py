from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import io
import uuid
from pathlib import Path

TOOL = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOL))
import run_interview as RI  # noqa: E402

ROOT = TOOL.parent
SCHEMA, HOME = "shape.toolfix.v1", Path("toolfix")  # in the project, beside system/: a design made anew keeps the record
CAP_USD, TURNS, TRIES = 10.0, 400, 5
TOOLS = ["Bash", "Edit", "Glob", "Grep", "Read", "Write"]
DENY = ["*../*", "*..\\*", "*cd ..*", "*ssh *", "*scp *", "*sftp*", "*rsh *", "*curl *", "*wget *", "*Invoke-WebRequest*", "*git push*",
        "*git -C*", "*--git-dir*", "*claude*", "*Claude*", "*pip install*", "*uv pip*"]
EVIDENCE = ("system/isaac/report.json", "system/isaac/results/motion_report.json", "system/isaac/job/job.json", "system/workflow.json",
            "system/verification.json", "system/scene.json", "concept/design.json")
ABOUT_RUN = """A run of
Isaac Sim of one design failed. The diagnosis of the run names causes in the tools, not in the design ("tool"), or
could not tell whether a cause lies in the design or in the tools ("unknown"):"""
ABOUT_FIRST = """One
design is about to run in Isaac Sim for the first time. Fit the runner to it before it runs: what the design is for and
what it should do (system.md, design.json), the plan of the batch (workflow.json) and the job the runner gets (job.json)
say what the run must move and what it must show. Where the runner does not move something the plan moves, or does not
judge whether an operation does what the design expects of it, add that to the runner; leave what it already does right."""
ABOUT_CHECKS = """The system
stage checked one design before Isaac Sim and found problems whose cause the person places in the tools, for this reason:
{note}
The problems:"""
PROMPT = """You fix the tools of SHAPE, a flow that designs laboratory automation and tests the design in Isaac Sim. {about}

{causes}

For an unknown cause, find out first whether the tools do what the design and its records ask (the plan of the batch,
the job, what the runner does with it): fix the tools when they do not; when they do, change nothing for it and say
what in the design the evidence points at.

Your folder holds two things. `code/` is a copy of the flow's code: the stages in flow/ (the arm planner in flow/arm.py,
the system stage in flow/system.py), the CAD tools in 2_cad/, the simulator tools in 3_sim/ with the Isaac runner
3_sim/simulator/isaac_motion.py, which runs the job in Isaac Sim and judges its recording. flow/README.md and the READMEs
of the other folders say what each part does. `evidence/` holds the diagnosis (diagnosis.md, diagnosis.json), the
evidence it was given (evidence.json, frames/), the report of the run and the runner's record (report.json,
motion_report.json), the job that ran (job.json), the plan of the batch (workflow.json), the checks of the system
(verification.json), the design (design.json, system.md) and the model of each module (modules/<module>/<model>/result:
its contract and its package as the system stage reads it: the URDF, the meshes and their collision pieces, report.json;
the module's own folder in the project holds its CAD).

Read code/.claude/skills/shape-runner/SKILL.md first: what the runner does and how it was changed before, and why.
The runner code/3_sim/simulator/isaac_motion.py is this design's own copy, and so is code/3_sim/tests/test_project.py: a
change to them stays with this design, so it may hold what only this design needs. A change anywhere else goes into the
code of every design: there no rule, number, name or exception taken from this design. A limit of a tool that a design cannot meet is not fixed by
lowering the limit: the stage that plans must then see it before Isaac Sim (a check that fails with words that say what
the design should change), or the tool must handle what the design asks for. If the diagnosis is wrong and the tools
are right, change nothing and say why. For every change add a check to the tests beside the code you change
(flow/tests/test_*.py, 3_sim/tests/; a check of this design's runner in 3_sim/tests/test_project.py) that fails without your change, and run the tests you touched: {python} for a file of
flow/tests (`cd code` and `{python} -I flow/tests/<file>`), and for 3_sim `cd code/3_sim` and `{python} -m pytest tests -q`
with PYTHONPATH set to its src and eval folders. Keep the code and its comments in English and short, in the style of
the file you change, with LF line ends (a file written from Python on Windows takes CRLF unless it is opened with
newline="\n"). Stay inside your folder: no network, no git, no installs, nothing of other folders.

When you are done, answer with a short summary: what was wrong, what you changed (files), the tests you added, and what
the next run of Isaac Sim should show. End it with two lines: `CHANGED: <one sentence>` and `WHY: <one sentence>`.{more}"""
AGAIN = """The flow ran every test suite of `code/` after your change, and some failed:

{failed}

Fix your change so that every suite passes (a test that fails because of your change is fixed by fixing the change, or
the test when the test's own expectation is the wrong thing). Then answer with the summary again."""


RUN = "3_sim/simulator/isaac_motion.py"
OWN = {RUN: "isaac_motion.py", "3_sim/tests/test_project.py": "test_project.py"}
SKILL = ".claude/skills/shape-runner/SKILL.md"


def enabled() -> bool:
    return os.environ.get("SHAPE_TOOLFIX", "off").strip().lower() in ("on", "1", "true", "yes")


def repos(root: Path = ROOT) -> list[Path]:
    return [root] + ([root / "3_sim"] if (root / "3_sim" / ".git").exists() else [])


def git(repo: Path, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, stdin=subprocess.DEVNULL)
    if check and r.returncode:
        raise RuntimeError(f"git {args[0]} in {repo.name}: {r.stderr.decode('utf-8', 'replace').strip()[:400]}")
    return r.stdout.decode("utf-8", "replace").strip()


def versions(root: Path = ROOT, p: Path | None = None) -> dict:
    import system as SY
    own = p / "runner" / OWN[RUN] if p else None
    return {"runner": SY.code_version(own if own and own.is_file() else root / RUN), "tools": SY.tools_version(root, root / "robots")}


def records(p: Path) -> list[dict]:
    out = []
    for f in sorted((p / HOME).glob("*.json"), key=lambda f: int(f.stem) if f.stem.isdigit() else 0):
        try:
            out.append(RI.read_json(f))
        except (OSError, ValueError):
            pass
    return out


def tool_entries(doc: dict, dismissed: set) -> list[dict]:
    """The entries whose cause lies in the tools or could not be placed (an unknown cause may lie in the tools: the session
    looks), without those the person set aside."""
    return [e for e in doc.get("entries") or [] if (e.get("cause") or {}).get("origin") in ("tool", "unknown") and e.get("id") not in dismissed]


def keys(e: dict) -> list[str]:
    return [str(k) for k in e.get("problems") or []] or [f"title:{e.get('title')}"]


def spent(p: Path, e: dict) -> int:
    mine = set(keys(e))
    return max([sum(len(r.get("sessions") or []) for r in records(p) if mine & set(r.get("problems") or []))] or [0])


def export(repo: Path, out: Path) -> None:
    data = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", "HEAD"], capture_output=True, check=True,
                          stdin=subprocess.DEVNULL).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        t.extractall(out, filter="data")


def workspace(p: Path, n: int, home: Path, root: Path = ROOT) -> Path:
    ws = root.parent / f"{root.name}_toolfix" / f"{p.name}_{n}"
    if ws.exists():
        ws = ws.with_name(f"{ws.name}_{uuid.uuid4().hex[:6]}")
    code = ws / "code"
    code.mkdir(parents=True)
    for repo in repos(root):
        export(repo, code / repo.relative_to(root))
    for f, name in OWN.items():
        if (p / "runner" / name).is_file():
            shutil.copyfile(p / "runner" / name, code / f)
    git(code, "init", "-q")
    git(code, "add", "-A")
    git(code, "-c", "user.name=flow", "-c", "user.email=flow@local", "commit", "-q", "-m", "base")
    ev = ws / "evidence"
    ev.mkdir()
    for rel in EVIDENCE:
        if (p / rel).is_file():
            shutil.copy2(p / rel, ev / Path(rel).name)
    for name in ("diagnosis.json", "diagnosis.md", "evidence.json", "answers.json"):
        if (home / name).is_file():
            shutil.copy2(home / name, ev / name)
    if (home / "frames").is_dir():
        shutil.copytree(home / "frames", ev / "frames")
    if (p / "concept" / "system.md").is_file():
        shutil.copy2(p / "concept" / "system.md", ev / "system.md")
    for q in sorted(p.glob("modules/*/*/result/contract.json")):
        (ev / q.relative_to(p)).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(q, ev / q.relative_to(p))
    for pkg in sorted(p.glob("modules/*/*/result/package")):  # the models as the system stage reads them: URDF, meshes, report
        if pkg.is_dir():
            shutil.copytree(pkg, ev / pkg.relative_to(p), ignore=lambda d, names: [n for n in names if (Path(d) / n).is_file()
                                                                                      and (Path(d) / n).stat().st_size > 50 * 2 ** 20])
    return ws


def lf(code: Path) -> list[str]:
    out = []
    for x in git(code, "ls-files", "-z", "--modified", "--others", "--exclude-standard").split("\0"):
        q = code / x if x else None
        if q and q.is_file() and b"\0" not in (b := q.read_bytes()) and b"\r\n" in b:
            q.write_bytes(b.replace(b"\r\n", b"\n"))
            out.append(x)
    return out


def changed(code: Path) -> list[tuple[str, str]]:
    lf(code)
    git(code, "add", "-A")
    rows = [x.split("\t", 1) for x in git(code, "diff", "--cached", "--name-status", "--no-renames", "HEAD").splitlines() if "\t" in x]
    return [(s[0], f) for s, f in rows if not f.startswith(("flow/.", "3_sim/.")) and "__pycache__" not in f]


def suites(code: Path, py: str) -> list[tuple[str, list[str], Path, dict | None]]:
    out = [(f"flow/tests/{f.name}", [py, "-I", str(f)], code, None) for f in sorted((code / "flow" / "tests").glob("test_*.py"))]
    sim = code / "3_sim"
    env = {**RI.clean_env(), "PYTHONPATH": os.pathsep.join([str(sim / "src"), str(sim / "eval")])}
    out += [(f"3_sim/{t}", [py, "-m", "pytest", t, "-q", "-p", "no:cacheprovider"], sim, env) for t in ("tests", "eval/tests") if (sim / t).is_dir()]
    return out


def test(code: Path, py: str) -> dict:
    out = {}
    for name, cmd, cwd, env in suites(code, py):
        r = subprocess.run(cmd, cwd=str(cwd), env=env or RI.clean_env(), capture_output=True, stdin=subprocess.DEVNULL)
        text = (r.stdout + r.stderr).decode("utf-8", "replace").strip().splitlines()
        out[name] = {"rc": r.returncode, **({"tail": "\n".join(text[-25:])} if r.returncode else {})}
    return out


def session(ws: Path, model: str, prompt: str, sid: str, resume: bool) -> tuple[str | None, float | None, str | None]:
    try:
        RI.check_usage()
        cmd = [str(RI.CLAUDE_BIN), "-p", "--model", RI.MODELS[model], "--setting-sources", "", "--restricted", "--strict-mcp-config",
               "--tools", ",".join(TOOLS), "--allowedTools", " ".join(TOOLS),
               "--disallowedTools", *RI.KILL_GUARD.split(" "), *[f"Bash({d})" for d in DENY],
               "--permission-mode", "acceptEdits", "--permission-prompts", "none", "--disable-slash-commands",
               "--max-turns", str(TURNS), "--max-budget-usd", str(CAP_USD), *(["--resume", sid] if resume else ["--session-id", sid]),
               "--output-format", "json"]
        r = subprocess.run(cmd, input=prompt.encode("utf-8"), capture_output=True, env=RI.clean_env(), cwd=str(ws))
        doc = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
        return doc.get("result"), doc.get("total_cost_usd"), None if r.returncode == 0 else f"claude exit {r.returncode}"
    except (OSError, ValueError, KeyError) as e:
        return None, None, f"{type(e).__name__}: {e}"


def learn(code: Path, p: Path, todo: list, answer: str | None, own: bool) -> None:
    f = code / SKILL
    if not f.is_file():
        return
    said = dict(re.findall(r"^\W*(CHANGED|WHY):\W*(.+?)\W*$", answer or "", re.M))
    what = said.get("CHANGED") or "; ".join(str(e.get("title") or e["id"]) for e in todo)
    with f.open("a", encoding="utf-8", newline="\n") as h:
        h.write(f"- {RI.now()[:10]} {p.name} ({'its runner' if own else 'shared code'}): {what}." + (f" Why: {said['WHY']}." if said.get("WHY") else "") + "\n")


def merge(code: Path, files: list[tuple[str, str]], why: str, root: Path = ROOT, p: Path | None = None) -> dict:
    if p is not None and (own := [(s, f) for s, f in files if f in OWN]):
        d = p / "runner"
        d.mkdir(exist_ok=True)
        if not (d / "base.py").is_file():
            (d / "base.py").write_bytes((root / RUN).read_bytes().replace(b"\r\n", b"\n"))
        for s, f in own:
            (d / OWN[f]).unlink(missing_ok=True) if s == "D" else shutil.copyfile(code / f, d / OWN[f])
        files = [x for x in files if x not in own]
    sub = [r for r in repos(root) if r != root]
    commits = {}
    for r in sub + [root]:
        mine = [(s, f) for s, f in files if next((x for x in sub if Path(f).is_relative_to(x.relative_to(root))), root) == r]
        for s, f in mine:
            dst = root / f
            if s == "D":
                dst.unlink(missing_ok=True)
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(code / f, dst)
        names = [Path(f).relative_to(r.relative_to(root)).as_posix() for _, f in mine]
        names += [x.relative_to(root).as_posix() for x in sub if x in commits] if r == root else []
        if not names:
            continue
        git(r, "add", "-A", "--", *names)
        git(r, "-c", "user.name=SHAPE toolfix", "-c", "user.email=toolfix@local", "commit", "-q", "-m", why)
        commits[r] = git(r, "rev-parse", "--short=12", "HEAD")
    return {r.relative_to(root).as_posix(): c for r, c in commits.items()}


def run(p: Path, model: str, dismissed: set = frozenset(), log=print, root: Path = ROOT, problems: list | None = None,
        note: str | None = None, first: bool = False) -> dict | None:
    import diagnose as DG
    import system as SY
    if first and ((p / "runner").exists() or any((r.get("of") or {}).get("first") for r in records(p))):
        return None
    if problems or first:
        v = DG.read(p / "system" / "verification.json")
        version, home, doc = (v.get("of") or {}).get("system"), p / "system", {}
    if first:
        todo = [{"id": "first", "title": "the runner fitted to the design before its first run", "problems": ["first"], "cause": {"origin": "tool", "tool": "runner"}}]
    elif problems:  # problems of the system check that the person places in the tools, with the reason (`note`)
        by = {q.get("key"): q for q in v.get("problems") or []}
        todo = [{"id": k, "title": " ".join(str(by[k].get("reason") or "").split())[:120], "problems": [k],
                 "what": {"text": by[k].get("reason")}, "cause": {"origin": "tool", "tool": None, "why": note or ""}} for k in problems if k in by]
    else:
        version = DG.ran(p)
        home = DG.folder(p, version)
        doc = DG.read(home / DG.FILE)
        todo = tool_entries(doc, set(dismissed))
    if not todo:
        return None
    n = len(records(p)) + 1
    rec = {"schema": SCHEMA, "time": RI.now(), "of": {"system": version, "diagnosis": (doc.get("of") or {}).get("report"),
                                                       **({"problems": list(problems), "note": note} if problems else {}), **({"first": True} if first else {})},
           "entries": [e["id"] for e in todo], "problems": sorted({k for e in todo for k in keys(e)}), "sessions": [],
           "base": {}, "result": None, "why": None, "commits": {}, "files": [], "versions": {"before": versions(root, p), "after": None}}
    f = p / HOME / f"{n}.json"
    over = [e["id"] for e in todo if spent(p, e) >= TRIES]
    if over:
        rec |= {"result": "over", "why": f"{', '.join(over)}: {TRIES} sessions were spent on their problems already; the person decides"}
        RI.write_json(f, rec)
        log(f"Tool fix: not tried again ({rec['why']}).")
        return rec
    dirty = [str(r.relative_to(root)) if r != root else "." for r in repos(root) if git(r, "status", "--porcelain", "--untracked-files=no")]
    if dirty:
        rec |= {"result": "refused", "why": f"the code has changes that are not committed ({', '.join(dirty)})"}
        RI.write_json(f, rec)
        log(f"Tool fix: not started, {rec['why']}.")
        return rec
    rec["base"] = {str(r.relative_to(root)) if r != root else ".": git(r, "rev-parse", "--short=12", "HEAD") for r in repos(root)}
    if said := SY.runner_update(p, root / RUN):
        log(f"Tool fix: {said}.")
    ws = workspace(p, n, home, root)
    rec["workspace"] = str(ws)
    causes = "\n".join(f"- {e['id']} {e.get('title') or ''} ({(e.get('cause') or {}).get('origin')}, tool: {(e.get('cause') or {}).get('tool')}; "
                       f"problems {', '.join(keys(e))}): "
                       f"{(e.get('what') or {}).get('text') or ''} Cause: {(e.get('cause') or {}).get('why') or ''}" for e in todo)
    earlier = [r for r in records(p) if r.get("result") == "merged"]
    more = ("\n\nEarlier fixes of the tools for this design (already in the code): " + "; ".join(
        f"{r.get('entries')}: {', '.join(r.get('files') or [])}" for r in earlier)) if earlier else ""
    prompt = PROMPT.format(about=ABOUT_FIRST if first else ABOUT_CHECKS.format(note=note) if problems else ABOUT_RUN, causes="" if first else causes,
                           python=RI.PY, more=more)
    sid, left = str(uuid.uuid4()), TRIES - max(spent(p, e) for e in todo)
    RI.write_json(f, rec)
    for k in range(1, left + 1):
        log(f"Tool fix: a {model} session works on {', '.join(rec['entries'])} (try {k}, at most {CAP_USD:g} USD)")
        answer, cost, err = session(ws, model, prompt, sid, k > 1)
        files = changed(ws / "code")
        tests = test(ws / "code", str(RI.PY)) if files else {}
        rec["sessions"].append({"n": k, "time": RI.now(), "cost_usd": cost, "error": err, "answer": answer, "files": [f"{s} {x}" for s, x in files],
                                "tests": {s: t["rc"] for s, t in tests.items()}})
        RI.write_json(f, rec)
        if not files:
            rec |= {"result": "no_change", "why": err or "the session changed no code"}
            break
        failed = {s: t for s, t in tests.items() if t["rc"]}
        if not failed:
            now = {str(r.relative_to(root)) if r != root else ".": git(r, "rev-parse", "--short=12", "HEAD") for r in repos(root)}
            if now != rec["base"]:
                rec |= {"result": "refused", "why": "the code was changed while the session worked: the fix is in its folder, not merged"}
                break
            why = (f"Runner fitted to {p.name} before its first run" if first else
                   f"Tool fix for {p.name} ({', '.join(rec['entries'])} of the {'system checks' if problems else 'diagnosis'} of system {version}): "
                   + "; ".join(f"{e['id']} {e.get('title') or ''}" for e in todo)) + "\n\nChanged: " + ", ".join(x for _, x in files)
            learn(ws / "code", p, todo, answer, any(f in OWN for _, f in files))
            rec |= {"result": "merged", "commits": merge(ws / "code", changed(ws / "code"), why, root, p), "files": [x for _, x in files]}
            break
        prompt = AGAIN.format(failed="\n\n".join(f"{s}:\n{t.get('tail') or ''}" for s, t in failed.items()))
    else:
        rec |= {"result": "failed", "why": f"the test suites still failed after {left} sessions"}
    rec["versions"]["after"] = versions(root, p)
    RI.write_json(f, rec)
    cost = sum(s.get("cost_usd") or 0 for s in rec["sessions"])
    log(f"Tool fix: {rec['result']}" + (f" ({rec['why']})" if rec.get("why") else "")
        + (f"; runner {rec['versions']['before']['runner']} -> {rec['versions']['after']['runner']}, tools {rec['versions']['before']['tools']} -> "
           f"{rec['versions']['after']['tools']}; " + ("build the system again and send the next run of Isaac Sim" if rec["versions"]["before"]["tools"]
                                                         != rec["versions"]["after"]["tools"] else "send the next run of Isaac Sim (isaac --yes)")
           if rec["result"] == "merged" else "")
        + f"; {cost:.2f} USD ({f.relative_to(p).as_posix()}).")
    return rec


def state(p: Path) -> dict | None:
    rs = records(p)
    if not rs:
        return None
    r = rs[-1]
    return {"file": (HOME / f"{len(rs)}.json").as_posix(), "time": r.get("time"), "result": r.get("result"), "why": r.get("why"),
            "entries": r.get("entries"), "commits": r.get("commits"), "versions": r.get("versions"),
            "cost_usd": round(sum(s.get("cost_usd") or 0 for s in r.get("sessions") or []), 4)}
