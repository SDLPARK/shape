"""The models of SHAPE: short names and model ids, a change of the agent by agent.json, the list read from the catalogs."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["SHAPE_MODELS_OFFLINE"] = "1"
import api_cost as AC  # noqa: E402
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
M.CACHE.write_text(json.dumps({"form": M.FORM, "checked": 9e12, "catalog": rows, "codex": [], "source": ["models.dev"]}), encoding="utf-8")
L = M.listing()
top = [r["id"] for r in L["models"] if r["recommended"]]
check("the newest Opus, Sonnet, Sol and Astra are recommended", top == ["claude-opus-9", "claude-sonnet-5-6", "gpt-6.3-astra", "gpt-7-sol"]
      or sorted(top) == sorted(["claude-opus-9", "claude-sonnet-5-6", "gpt-6.3-astra", "gpt-7-sol"]))
check("the agent a new project starts with is built in", L["first"] == M.FIRST and M.FIRST in [r[0] for r in M.BUILT_IN])
check("the models built in stay in the list", any(r["id"] == "claude-haiku-4-5" for r in L["models"]))
check("Claude models come before OpenAI models, newest first", [r["maker"] for r in L["models"]].index("OpenAI") > 0
      and L["models"][0]["id"] == "claude-opus-9")
check("without models.local.json no local model is listed", not any(r.get("local") for r in L["models"]))

COST = {"input": 8, "output": 40, "cache_read": 0.4, "cache_write": 10, "tiers": [{"input": 16, "output": 60, "cache_read": 0.8, "cache_write": 20, "tier": {"type": "context", "size": 272000}}]}
sold = M.from_catalog({"openai": {"models": {"g": {"id": "gpt-8-astra", "name": "GPT-8 Astra", "release_date": "2027-06-01", "tool_call": True, "reasoning": True, "cost": COST}}}})
M.CACHE.write_text(json.dumps({"form": M.FORM, "checked": time.time(), "catalog": rows + sold, "codex": [], "source": ["models.dev"]}), encoding="utf-8")
r8 = M.rates("gpt-8-astra") or {}
check("the catalog's prices are kept: input, cache, output and those of a long context", r8.get("short") == {"input": 8, "cached_input": 0.4, "cache_write": 10, "output": 40}
      and r8.get("long") == {"input": 16, "cached_input": 0.8, "cache_write": 20, "output": 60} and r8.get("above") == 272000)
check("a model without a price has none, one of api_prices.json keeps it", M.rates("gpt-7-sol") is None and not M.priced("gpt-7-sol") and M.priced("gpt-6.1-sol") and M.priced("claude-opus-9"))
keep_home, AC.Path.home = AC.Path.home, staticmethod(lambda: p)
(p / ".codex" / "sessions").mkdir(parents=True)
tokens = lambda t, i, c, w, o: json.dumps({"timestamp": t, "type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": {  # noqa: E731
    "input_tokens": i, "cached_input_tokens": c, "cache_write_input_tokens": w, "output_tokens": o}}}})
(p / ".codex" / "sessions" / "rollout-x-th1.jsonl").write_text("\n".join([tokens("2027-06-02T00:00:10Z", 100000, 80000, 10000, 1000), tokens("2027-06-02T00:00:20Z", 400000, 300000, 10000, 3000)]), encoding="utf-8")
c = AC.round_cost("gpt-8-astra", "th1", "2027-06-02T00:00:00+00:00", "2027-06-02T00:01:00+00:00")
want = (10000 * 8 + 80000 * 0.4 + 10000 * 10 + 1000 * 40 + 80000 * 16 + 220000 * 0.8 + 2000 * 60) / 1e6
check("a Codex session is priced request by request, long ones at the long price", abs(c["usd"] - round(want, 4)) < 1e-9 and c["requests"] == 2 and c["long_context_requests"] == 1)
check("a session of a model without a price says so", AC.round_cost("gpt-7-sol", "th1", "2027-06-02T00:00:00+00:00", None) == {"usd": None, "why": AC.NO_PRICE})
AC.Path.home = keep_home

keep_local = M.LOCAL
M.LOCAL = p / "models.local.json"
M.LOCAL.write_text(json.dumps({"models": [
    {"id": "qwen3-coder-30b", "name": "Qwen3 Coder 30B", "maker": "Lab", "provider": {"base_url": "http://127.0.0.1:8080/v1",
     "env_key": "SHAPE_LAB_KEY", "model_context_window": 65536}, "runner": ["py", "away.py", "{project}", "{args}"]},
    {"id": "own-server", "provider": {"base_url": "http://127.0.0.1:9000/v1"}},
    {"id": "claude-opus-9", "provider": {"base_url": "http://x/v1"}}, {"id": "no-provider"}]}), encoding="utf-8")
L = M.listing()
local = {r["id"]: r for r in L["models"] if r.get("local")}
check("models.local.json adds its models after the others", sorted(local) == ["own-server", "qwen3-coder-30b"]
      and L["models"][-1]["local"] and local["qwen3-coder-30b"]["maker"] == "Lab" and local["own-server"]["maker"] == "Local")
check("an id of another model or a row without a provider is left out, and said so", "local_error" in L and "claude-opus-9" not in local)
check("a local model is a key, runs on the Codex CLI and costs nothing here", M.MODELS["qwen3-coder-30b"] == "qwen3-coder-30b"
      and M.HARNESS["qwen3-coder-30b"] == "codex" and local["own-server"]["price"] == [0, 0])
check("a runner sends the stages elsewhere; a model without one runs here", local["qwen3-coder-30b"]["elsewhere"]
      and M.runner("qwen3-coder-30b") == ["py", "away.py", "{project}", "{args}"] and M.runner("own-server") is None
      and not local["own-server"]["elsewhere"])
check("its provider is given to the Codex CLI", M.provider("qwen3-coder-30b")["base_url"] == "http://127.0.0.1:8080/v1" and M.provider("opus") is None)
check("a local model without a price costs nothing here", M.rates("own-server")["short"]["output"] == 0 and M.priced("own-server"))
M.LOCAL.write_text("{bad json", encoding="utf-8")
check("a broken models.local.json adds nothing and says why", not M.valid("own-server") and "could not be read" in (M.listing().get("local_error") or ""))
M.LOCAL.unlink()
check("without the file the local models are gone again", not M.valid("qwen3-coder-30b") and M.HARNESS.get("qwen3-coder-30b") is None)
M.LOCAL = keep_local
M.CACHE = keep
print(json.dumps({"passed": passed, "total": total}))
sys.exit(0 if passed == total else 1)
