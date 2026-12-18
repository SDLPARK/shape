"""A model of flow/models.local.json: the Codex CLI reaches it at its own address, and with a runner the stages go elsewhere."""
import io
import json
import os
import sys
import tempfile
from argparse import Namespace
from pathlib import Path

os.environ.setdefault("SHAPE_REVIEW", "off")
os.environ["SHAPE_MODELS_OFFLINE"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import codex_harness as CX  # noqa: E402
import run as FLOW  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="shape_elsewhere_")).resolve()
passed, total = 0, 0


def check(name, ok):
    global passed, total
    total += 1
    passed += bool(ok)
    print(("ok   " if ok else "FAIL ") + name)


RUNNER = ("import json, pathlib, sys; p = pathlib.Path(sys.argv[1]); "
          "(p / 'ran_elsewhere.json').write_text(json.dumps({'args': sys.argv[2:], 'stdin': sys.stdin.read()}), encoding='utf-8'); "
          "print('the runner ran'); sys.exit(3)")
keep = FLOW.RI.MD.LOCAL
FLOW.RI.MD.LOCAL = TMP / "models.local.json"
FLOW.RI.MD.LOCAL.write_text(json.dumps({"models": [
    {"id": "lab-qwen", "maker": "Lab", "provider": {"base_url": "http://127.0.0.1:8080/v1", "env_key": "SHAPE_LAB_KEY", "model_context_window": 65536},
     "runner": [sys.executable, "-c", RUNNER, "{project}", "{args}"]},
    {"id": "own-server", "provider": {"base_url": "http://127.0.0.1:9000/v1"}}]}), encoding="utf-8")

o = CX.provider_overrides("lab-qwen")
check("the Codex CLI is pointed at the model's own server, on the Responses API",
      'model_provider="shape_local"' in o and any('base_url = "http://127.0.0.1:8080/v1"' in x and 'wire_api = "responses"' in x
                                                  and 'env_key = "SHAPE_LAB_KEY"' in x for x in o) and "model_context_window=65536" in o)
check("a model of the catalogs gets no provider", CX.provider_overrides("gpt-6.1-sol") == [])
cfg = {"py": Path("py"), "code": Path("code"), "state_dir": Path("st"), "workers": "1", "web": True}
cmd = CX.session_cmd(TMP, "lab-qwen", None, TMP / "last.txt", **cfg)
check("a local model does not search the web", 'web_search="disabled"' in cmd and "-m" in cmd and cmd[cmd.index("-m") + 1] == "lab-qwen")

wf = TMP / "workflow.md"
wf.write_text("Weigh a vial.\n", encoding="utf-8")
proj = TMP / "proj"
sys.argv = ["run.py", "new", str(proj), "--model", "lab-qwen", "--workflow", str(wf)]
check("a project can be made on a local model", FLOW.main() == 0 and FLOW.facts(proj)["model"] == "lab-qwen")

sys.argv = ["run.py", str(proj), "concept", "--reply-stdin", "--json"]
keep_in, sys.stdin = sys.stdin, io.TextIOWrapper(io.BytesIO("make it smaller".encode("utf-8")), encoding="utf-8")
rc = FLOW.main()
sys.stdin = keep_in
seen = json.loads((proj / "ran_elsewhere.json").read_text(encoding="utf-8")) if (proj / "ran_elsewhere.json").is_file() else {}
check("a stage of a project on a model with a runner goes through the runner, with its words", rc == 3
      and seen.get("args") == ["concept", "--reply-stdin"] and seen.get("stdin") == "make it smaller")
check("the project is not left running", not FLOW.facts(proj).get("running"))

f = FLOW.facts(proj)
a = Namespace(child=False, module=None, reply=None, reply_stdin=False)
check("status and input stay here", FLOW.run_elsewhere(proj, f, "status", a) is None and FLOW.run_elsewhere(proj, f, "input", a) is None)
check("a child of a stage stays where its stage runs", FLOW.run_elsewhere(proj, f, "cad", Namespace(**{**vars(a), "child": True})) is None)
os.environ["SHAPE_RUNNER_HERE"] = "1"
check("where the runner runs the stage, it runs there", FLOW.run_elsewhere(proj, f, "concept", a) is None)
del os.environ["SHAPE_RUNNER_HERE"]
check("a local model without a runner runs here", FLOW.run_elsewhere(proj, {**f, "model": "own-server"}, "concept", a) is None)

FLOW.RI.MD.LOCAL = keep
print(json.dumps({"passed": passed, "total": total}))
sys.exit(0 if passed == total else 1)
