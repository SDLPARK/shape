from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_interview as RI  # noqa: E402
import system as SY  # noqa: E402
import toolfix as TF  # noqa: E402

RESULTS = []


def check(name, ok, detail=None):
    RESULTS.append((name, bool(ok)))
    if not ok:
        print(f"FAIL {name}\n  {detail}")


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args], capture_output=True, check=True,
                          stdin=subprocess.DEVNULL).stdout.decode().strip()


T = Path(tempfile.mkdtemp(prefix="shape_toolfix_test_"))
root, p = T / "code", T / "projects" / "demo"
sim = root / "3_sim"
(sim / "simulator").mkdir(parents=True)
(sim / "tests").mkdir()
(sim / "simulator" / "isaac_motion.py").write_text("FLOOR = 0.005\n", encoding="utf-8")
(sim / "tests" / "test_runner.py").write_text("def test_floor():\n    assert True\n", encoding="utf-8")
git(sim, "init", "-q")
git(sim, "add", "-A")
git(sim, "commit", "-q", "-m", "sim base")
(root / "flow" / "tests").mkdir(parents=True)
(root / "flow" / "arm.py").write_text("def grasp(h, below):\n    return h / 2\n", encoding="utf-8")
(root / "flow" / "tests" / "test_arm.py").write_text(
    "import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path(__file__).resolve().parents[1]))\nimport arm\n"
    "sys.exit(0 if arm.grasp(10, 2) in (5, 8) else 1)\n", encoding="utf-8")
(root / ".claude" / "skills" / "shape-runner").mkdir(parents=True)
(root / TF.SKILL).write_text("# Changes\n", encoding="utf-8")
git(root, "init", "-q")
git(root, "add", "-A")
git(root, "commit", "-q", "-m", "base")

report = p / "system" / "isaac" / "report.json"
report.parent.mkdir(parents=True)
report.write_text(json.dumps({"of": "sys1"}), encoding="utf-8")
home = p / "system" / "diagnosis" / "sys1"
home.mkdir(parents=True)
DIAG = {"of": {"system": "sys1", "report": RI.sha256(report)[:12]}, "tools": ["D01"], "entries": [
    {"id": "D01", "title": "the pads meet the glass by half a millimetre", "problems": ["isaac:O03:grip"],
     "what": {"text": "the gripper closes above the plate"}, "cause": {"origin": "tool", "tool": "planner", "why": "the half-height rule"}},
    {"id": "D02", "title": "the tray is too low", "problems": ["isaac:O05:place"], "what": {"text": "x"},
     "cause": {"origin": "design", "tool": None, "why": "the CAD"}},
    {"id": "D03", "title": "the plate is not carried", "problems": ["isaac:O07:grip"], "what": {"text": "y"},
     "cause": {"origin": "unknown", "tool": None, "why": "not found"}}]}
(home / "diagnosis.json").write_text(json.dumps(DIAG), encoding="utf-8")
(home / "diagnosis.md").write_text("# diagnosis", encoding="utf-8")
(p / "system" / "workflow.json").write_text("{}", encoding="utf-8")

check("the add-on is off unless SHAPE_TOOLFIX=on", not TF.enabled() if os.environ.get("SHAPE_TOOLFIX") is None else True)
check("the repositories of a copy: the root and 3_sim when it is a repository of its own", TF.repos(root) == [root, sim])

SEEN = []


def agent(edits):
    def session(ws, model, prompt, sid, resume):
        SEEN.append({"ws": ws, "prompt": prompt, "sid": sid, "resume": resume})
        for f, text in (edits[len(SEEN) - 1] if len(SEEN) <= len(edits) else {}).items():
            q = ws / "code" / f
            if text is None:
                q.unlink()
            else:
                q.parent.mkdir(parents=True, exist_ok=True)
                q.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
        return f"summary {len(SEEN)}", 1.25, None
    return session


keep_session = TF.session
TF.session = agent([
    {"flow/arm.py": "def grasp(h, below):\n    return h - below if below < h else h / 2\n",
     "3_sim/simulator/isaac_motion.py": "FLOOR = 0.005\nPADS = 'checked before Isaac'\n",
     "3_sim/tests/test_pads.py": "def test_pads():\n    assert 1 + 1 == 3\n"},
    {"3_sim/tests/test_pads.py": "def test_pads():\n    assert 1 + 1 == 2\n"}])
lines = []
rec = TF.run(p, "opus", set(), lines.append, root)
ws = Path(rec["workspace"])
check("a cause in the tools goes to a session in a folder of its own: a copy of the committed code of both repositories and the evidence of the run",
      (ws / "code" / "flow" / "arm.py").is_file() and (ws / "code" / "3_sim" / "simulator" / "isaac_motion.py").is_file()
      and (ws / "evidence" / "diagnosis.json").is_file() and (ws / "evidence" / "report.json").is_file() and (ws / "evidence" / "workflow.json").is_file()
      and not ws.is_relative_to(root), rec)
check("the causes in the tools and those the diagnosis could not place are given; a cause in the design is not",
      rec["entries"] == ["D01", "D03"] and "D01" in SEEN[0]["prompt"] and "D02" not in SEEN[0]["prompt"] and "half-height rule" in SEEN[0]["prompt"]
      and "D03 the plate is not carried (unknown" in SEEN[0]["prompt"], SEEN[0]["prompt"][:600])
check("a suite that fails after the change goes back to the same session with its words; the second turn passes and is merged",
      len(SEEN) == 2 and SEEN[1]["resume"] and SEEN[1]["sid"] == SEEN[0]["sid"] and "3_sim/tests" in SEEN[1]["prompt"]
      and [s["tests"].get("3_sim/tests") for s in rec["sessions"]] == [1, 0] and rec["result"] == "merged", (rec["sessions"], SEEN[1]["prompt"][:300]))
own = p / "runner" / "isaac_motion.py"
check("a change of the runner goes to the design's own runner beside the shared one it came from, not into the shared code",
      own.is_file() and "PADS" in own.read_text(encoding="utf-8") and (p / "runner" / "base.py").read_text(encoding="utf-8") == "FLOOR = 0.005\n"
      and "PADS" not in (sim / "simulator" / "isaac_motion.py").read_text(encoding="utf-8") and b"\r" not in own.read_bytes(), rec)
check("what was changed is added to the runner skill, the shared code it touched is committed",
      "demo (its runner): the pads meet the glass" in (root / TF.SKILL).read_text(encoding="utf-8")
      and TF.SKILL in git(root, "show", "--name-only", "--format=", "HEAD").split(), rec)
check("the change of the shared code is committed in each repository it touches, 3_sim first and its new commit in the root",
      set(rec["commits"]) == {".", "3_sim"} and git(sim, "rev-parse", "--short=12", "HEAD") == rec["commits"]["3_sim"]
      and (sim / "tests" / "test_pads.py").is_file()
      and "h - below" in (root / "flow" / "arm.py").read_text(encoding="utf-8")
      and "3_sim" in git(root, "show", "--name-only", "--format=", "HEAD").split() and not git(root, "status", "--porcelain")
      and not git(sim, "status", "--porcelain") and "Tool fix for demo (D01" in git(root, "log", "-1", "--format=%s"), rec)
check("what a session writes with CRLF line ends goes in with the repository's LF",
      b"\r" not in (root / "flow" / "arm.py").read_bytes() and b"\r" not in (sim / "tests" / "test_pads.py").read_bytes(), rec)
check("the record names the versions of the runner and the tools before and after, and the files",
      rec["versions"]["before"]["runner"] != rec["versions"]["after"]["runner"] and rec["versions"]["before"]["tools"] != rec["versions"]["after"]["tools"]
      and sorted(rec["files"]) == ["3_sim/simulator/isaac_motion.py", "3_sim/tests/test_pads.py", "flow/arm.py"]
      and TF.state(p)["result"] == "merged" and TF.state(p)["cost_usd"] == 2.5 and any("merged" in x for x in lines), (rec, lines))

SEEN.clear()
TF.session = agent([{}])
rec2 = TF.run(p, "opus", set(), lines.append, root)
check("a session that changes nothing: no commit, and the earlier fix is named in its prompt",
      rec2["result"] == "no_change" and git(root, "rev-parse", "--short=12", "HEAD") == rec["commits"]["."] and "Earlier fixes" in SEEN[0]["prompt"], rec2)
check("the next session works on the design's own runner",
      "PADS" in (SEEN[0]["ws"] / "code" / TF.RUN).read_text(encoding="utf-8") and rec2["versions"]["before"]["runner"] == SY.code_version(own), rec2)

check("an entry the person set aside is not given", TF.run(p, "opus", {"D01", "D03"}, lines.append, root) is None)

(root / "flow" / "arm.py").write_text("changed by hand\n", encoding="utf-8")
SEEN.clear()
rec3 = TF.run(p, "opus", set(), lines.append, root)
check("code with changes that are not committed: no session, refused", rec3["result"] == "refused" and not SEEN, rec3)
git(root, "checkout", "--", "flow/arm.py")

SEEN.clear()
TF.session = agent([{"flow/arm.py": "def grasp(h, below):\n    return 0\n"}] * 9)
rec4 = TF.run(p, "opus", set(), lines.append, root)
check("a change that keeps a suite failing: the session is told again, at most TRIES sessions for one problem of the runs in all, nothing merged",
      rec4["result"] == "failed" and len(SEEN) == TF.TRIES - 3 and "h - below" in (root / "flow" / "arm.py").read_text(encoding="utf-8"), (rec4, len(SEEN)))
SEEN.clear()
rec5 = TF.run(p, "opus", set(), lines.append, root)
check("a problem the sessions were spent on: not tried again, the person decides", rec5["result"] == "over" and not SEEN, rec5)
(p / "system" / "verification.json").write_text(json.dumps({"of": {"system": "sys2"}, "problems": [
    {"key": "pk1", "reason": "row 1 (O01): the item is 85.5 mm wide and the open gripper 88.9 mm"}]}), encoding="utf-8")
SEEN.clear()
TF.session = agent([{"flow/arm.py": "def grasp(h, below):\n    return h - below if below < h else h / 2  # with what the design adds\n"}])
rec6 = TF.run(p, "opus", set(), lines.append, root, problems=["pk1", "nokey"], note="the design draws finger extenders the planner does not know")
check("problems of the system check that the person places in the tools go to a session with the person's reason, without a run of Isaac "
      "Sim; the record names them",
      rec6["result"] == "merged" and rec6["entries"] == ["pk1"] and rec6["of"]["problems"] == ["pk1", "nokey"] and rec6["of"]["system"] == "sys2"
      and "finger extenders the planner" in SEEN[0]["prompt"] and "85.5 mm wide" in SEEN[0]["prompt"] and "before Isaac Sim" in SEEN[0]["prompt"]
      and (Path(rec6["workspace"]) / "evidence" / "verification.json").is_file() and "system checks of system sys2" in git(root, "log", "-1", "--format=%s"), rec6)
p2 = T / "projects" / "fresh"
(p2 / "system").mkdir(parents=True)
(p2 / "system" / "verification.json").write_text(json.dumps({"of": {"system": "sys3"}, "problems": []}), encoding="utf-8")
SEEN.clear()
TF.session = agent([{TF.RUN: "FLOOR = 0.005\nSTIR = 'judged'\n", "3_sim/tests/test_project.py": "def test_stir():\n    assert True\n"}])
rec7 = TF.run(p2, "opus", set(), lines.append, root, first=True)
check("before the first run a session fits the runner to the design; the fit and its test stay with the design",
      rec7["result"] == "merged" and rec7["of"] == {"system": "sys3", "diagnosis": None, "first": True} and "first time" in SEEN[0]["prompt"]
      and "STIR" in (p2 / "runner" / "isaac_motion.py").read_text(encoding="utf-8") and (p2 / "runner" / "test_project.py").is_file()
      and not (sim / "tests" / "test_project.py").exists() and "fresh (its runner)" in (root / TF.SKILL).read_text(encoding="utf-8"), rec7)
check("the runner is fitted once", TF.run(p2, "opus", set(), lines.append, root, first=True) is None)
TF.session = keep_session

said = T / "said.md"
said.write_text("", encoding="utf-8")
keep_skill, TF.SKILL = TF.SKILL, "said.md"
TF.learn(T, p, [{"id": "D9"}], "done\n**CHANGED:** the lid is judged on its vial.\nWHY: it was not judged\n", True)
TF.SKILL = keep_skill
check("the skill line takes the session's CHANGED and WHY", said.read_text(encoding="utf-8").endswith(
    "demo (its runner): the lid is judged on its vial. Why: it was not judged.\n"), said.read_text(encoding="utf-8"))

m = T / "merge" / "runner"
m.mkdir(parents=True)
(m / "base.py").write_text("a\nb\nc\n", encoding="utf-8")
(m / "isaac_motion.py").write_text("a\nB\nc\n", encoding="utf-8")
(T / "shared.py").write_text("a\nb\nc\nd\n", encoding="utf-8")
note = SY.runner_update(m.parent, T / "shared.py")
check("a later change of the shared runner is merged into the design's runner",
      note and (m / "isaac_motion.py").read_text(encoding="utf-8") == "a\nB\nc\nd\n" and (m / "base.py").read_text(encoding="utf-8") == "a\nb\nc\nd\n", note)
(T / "shared.py").write_text("a\nX\nc\nd\n", encoding="utf-8")
note = SY.runner_update(m.parent, T / "shared.py")
check("where both changed the same lines, the design's runner stays as it is",
      "runs as it is" in (note or "") and (m / "isaac_motion.py").read_text(encoding="utf-8") == "a\nB\nc\nd\n", note)
check("a project without its own runner uses the shared one", SY.runner_of(p2.parent / "none") == SY.RUNNER and SY.runner_of(m.parent) == m / "isaac_motion.py")

shutil.rmtree(T, ignore_errors=True)
passed = sum(ok for _, ok in RESULTS)
print(json.dumps({"passed": passed, "total": len(RESULTS)}))
sys.exit(0 if passed == len(RESULTS) else 1)
