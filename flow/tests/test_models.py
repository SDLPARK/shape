"""The models of SHAPE: short names and model ids, a change of the agent by agent.json, the list read from the catalogs."""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["SHAPE_MODELS_OFFLINE"] = "1"
import models as M  # noqa: E402

passed, total = 0, 0


def check(name, ok):
    global passed, total
    total += 1
    passed += bool(ok)
    print(("ok   " if ok else "FAIL ") + name)


check("short names stand for the models they named", M.MODELS["opus"] == "claude-opus-5-5" and M.MODELS["gpt"] == "gpt-6.1-sol")
check("any model id is a key of its own", M.MODELS["claude-opus-4-8"] == "claude-opus-4-8" and M.HARNESS["gpt-6.3-astra"] == "codex")
check("a word that is no model is refused", "--model x" not in M.MODELS and "claude-opus 5" not in M.MODELS and M.MODELS.get("rm -rf") is None)
check("a model id with a date or a command is refused", not M.valid("claude-opus-5;calc") and not M.valid("-gpt-6"))
check("a new project keeps the short name of a model that has one", M.key_of("claude-sonnet-5-5") == "sonnet" and M.key_of("claude-opus-5") == "claude-opus-5")

p = Path(tempfile.mkdtemp(prefix="shape_models_"))
M.bind(p, "opus")
check("without agent.json the key gives its own model", M.MODELS["opus"] == "claude-opus-5-5" and M.HARNESS["opus"] == "claude")
(p / "agent.json").write_text(json.dumps({"model": "gpt-6.2-astra"}), encoding="utf-8")
check("agent.json puts another model on the project's key", M.MODELS["opus"] == "gpt-6.2-astra" and M.HARNESS["opus"] == "codex")
check("other keys are not changed", M.MODELS["sonnet"] == "claude-sonnet-5-5")
(p / "agent.json").write_text(json.dumps({"model": "bad model"}), encoding="utf-8")
check("an agent.json with no model in it changes nothing", M.MODELS["opus"] == "claude-opus-5-5")
M._BOUND.clear()

doc = {"anthropic": {"models": {
    "a": {"id": "claude-opus-9", "name": "Claude Opus 9", "release_date": "2027-05-01", "tool_call": True, "reasoning": True, "cost": {"input": 4, "output": 20}},
    "b": {"id": "claude-opus-9-20270501", "name": "Claude Opus 9", "release_date": "2027-05-01", "tool_call": True, "reasoning": True},
    "c": {"id": "claude-opus-3", "name": "Claude Opus 3", "release_date": "2024-01-01", "status": "deprecated", "tool_call": True, "reasoning": True}}},
    "openai": {"models": {
        "d": {"id": "gpt-7-sol", "name": "GPT-7 Sol", "release_date": "2027-04-01", "tool_call": True, "reasoning": True},
        "e": {"id": "gpt-7-sol-healthcare", "name": "GPT-7 Sol Healthcare", "release_date": "2027-04-02", "tool_call": True, "reasoning": True},
        "f": {"id": "text-embedding-9", "name": "Embedding", "release_date": "2027-04-03"}}}}
rows = M.from_catalog(doc)
check("the catalog gives new models, without dated copies, retired, special or embedding models",
      sorted(r["id"] for r in rows) == ["claude-opus-9", "gpt-7-sol"])
keep = M.CACHE
M.CACHE = p / "models.json"
M.CACHE.write_text(json.dumps({"checked": 9e12, "catalog": rows, "codex": [], "source": ["models.dev"]}), encoding="utf-8")
L = M.listing()
top = [r["id"] for r in L["models"] if r["recommended"]]
check("the newest Opus, Sonnet, Sol and Astra are recommended", top == ["claude-opus-9", "claude-sonnet-5-5", "gpt-6.3-astra", "gpt-7-sol"]
      or sorted(top) == sorted(["claude-opus-9", "claude-sonnet-5-5", "gpt-6.3-astra", "gpt-7-sol"]))
check("the models built in stay in the list", any(r["id"] == "claude-haiku-4-5" for r in L["models"]))
check("Claude models come before OpenAI models, newest first", [r["maker"] for r in L["models"]].index("OpenAI") > 0
      and L["models"][0]["id"] == "claude-opus-9")
M.CACHE = keep
print(json.dumps({"passed": passed, "total": total}))
sys.exit(0 if passed == total else 1)
