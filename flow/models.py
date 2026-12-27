"""The models an agent of SHAPE runs on: Claude models through Claude Code, OpenAI models through the Codex CLI.

The list is refreshed once a day: the OpenAI models from the Codex CLI's own list (~/.codex/models_cache.json) and the public
catalog models.dev, the Claude models from models.dev. When neither can be read, the list written here is used.
A project keeps the key it was made with (its module folders are named by it); <project>/agent.json can put another model on
that key from the next agent session on (a change of the agent in the middle of the work).

flow/models.local.json (of this machine only, not in the repository) adds models that the Codex CLI reaches at an
OpenAI-compatible address (a model server of one's own):
    {"models": [{"id": "qwen3-coder-30b", "name": "...", "maker": "...", "about": "...",
                 "provider": {"base_url": "http://127.0.0.1:8080/v1", "env_key": "MY_KEY", "model_context_window": 131072},
                 "runner": ["python", "my_runner.py", "{project}", "{args}"]}]}
`runner` (optional): the stages of a project on that model run through this command instead of here (flow/run.py)."""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".runtime" / "models.json"
PRICES = Path(__file__).resolve().parent / "api_prices.json"
CATALOG = "https://models.dev/api.json"
FORM = 2  # of the kept list: 2 holds the rates of each model
CODEX_LIST = Path.home() / ".codex" / "models_cache.json"
DAY = 86400
ALIASES = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5", "gpt": "gpt-6.1-sol"}
ID = re.compile(r"(?:claude-[a-z]+-\d+(?:-\d+)?|gpt-\d+(?:\.\d+)?(?:-[a-z]+)*)")
DATED = re.compile(r"-\d{8}$")
EFFORTS = ("low", "medium", "high", "xhigh", "max")  # how hard a model thinks: the levels Claude Code and Codex both take
FIRST = "claude-opus-5-6"  # the agent a new project starts with and is told to take
RECOMMEND = ("claude-opus", "claude-sonnet", "gpt-sol", "gpt-astra")
BUILT_IN = [  # id, name, released, $ per million tokens in, out
    ("claude-opus-5-6", "Claude Opus 5.6", "2026-12-21", 4, 20), ("claude-sonnet-5-6", "Claude Sonnet 5.6", "2026-12-21", 2, 10),
    ("claude-fable-5-2", "Claude Fable 5.2", "2026-11-09", 8, 40), ("claude-haiku-5-5", "Claude Haiku 5.5", "2026-10-07", 0.1, 0.5),
    ("claude-sonnet-5-5", "Claude Sonnet 5.5", "2026-09-28", 2, 10), ("claude-opus-5-5", "Claude Opus 5.5", "2026-09-22", 4, 20),
    ("claude-fable-5-1", "Claude Fable 5.1", "2026-09-01", 10, 50), ("claude-opus-5", "Claude Opus 5", "2026-07-24", 5, 25),
    ("claude-sonnet-5", "Claude Sonnet 5", "2026-06-29", 2, 10), ("claude-fable-5", "Claude Fable 5", "2026-06-07", 10, 50),
    ("claude-opus-4-8", "Claude Opus 4.8", "2026-05-28", 5, 25), ("claude-opus-4-7", "Claude Opus 4.7", "2026-04-14", 5, 25),
    ("claude-sonnet-4-6", "Claude Sonnet 4.6", "2026-02-17", 3, 15), ("claude-opus-4-6", "Claude Opus 4.6", "2026-02-04", 5, 25),
    ("claude-haiku-4-5", "Claude Haiku 4.5", "2025-10-15", 1, 5),
    ("gpt-6.3-astra", "GPT-6.3 Astra", "2026-12-11", 8, 40), ("gpt-6.2-astra", "GPT-6.2 Astra", "2026-11-17", 8, 40),
    ("gpt-6.2-sol", "GPT-6.2 Sol", "2026-11-17", 2, 10), ("gpt-6.1-terra", "GPT-6.1 Terra", "2026-10-26", 1, 5),
    ("gpt-6.1-sol", "GPT-6.1 Sol", "2026-09-29", 2, 10), ("gpt-6-sol", "GPT-6 Sol", "2026-09-22", 2, 10),
    ("gpt-6-luna", "GPT-6 Luna", "2026-09-22", 0.1, 0.5), ("gpt-6-astra", "GPT-6 Astra", "2026-09-04", 10, 50),
    ("gpt-5.6-sol", "GPT-5.6 Sol", "2026-07-09", None, None), ("gpt-5.6-terra", "GPT-5.6 Terra", "2026-07-09", None, None),
    ("gpt-5.6-luna", "GPT-5.6 Luna", "2026-07-09", None, None)]
_LOCK = threading.Lock()
_BOUND: dict = {}
LOCAL = Path(__file__).resolve().parent / "models.local.json"
LOCAL_ID = re.compile(r"[a-z0-9][a-z0-9._-]{1,63}")
_LOCAL: dict = {"stamp": None, "rows": {}, "error": None}


def local() -> dict:
    """The models of models.local.json by id; read again when the file changes. A row needs an id that is no other model's
    and a provider with a base_url."""
    try:
        st = LOCAL.stat()
        stamp = (str(LOCAL), st.st_mtime_ns, st.st_size)
    except OSError:
        _LOCAL.update(stamp=None, rows={}, error=None)
        return {}
    if stamp != _LOCAL["stamp"]:
        rows, err = {}, None
        try:
            doc = json.loads(LOCAL.read_text(encoding="utf-8"))
            for m in doc.get("models") or []:
                i = str(m.get("id") or "")
                if not LOCAL_ID.fullmatch(i) or ID.fullmatch(i) or i in ALIASES or not str((m.get("provider") or {}).get("base_url") or ""):
                    err = f"{LOCAL.name}: the model {i or '(no id)'} is left out (an id of its own and provider.base_url are needed)"
                    continue
                rows[i] = m
        except (OSError, ValueError, AttributeError, TypeError) as e:
            rows, err = {}, f"{LOCAL.name} could not be read: {e}"
        _LOCAL.update(stamp=stamp, rows=rows, error=err)
    return _LOCAL["rows"]


def provider(model_id: str) -> dict | None:
    return (local().get(model_id) or {}).get("provider")


def runner(model_id: str) -> list[str] | None:
    r = (local().get(model_id) or {}).get("runner")
    return [str(x) for x in r] if isinstance(r, list) and r else None


def valid(key) -> bool:
    return isinstance(key, str) and (key in ALIASES or bool(ID.fullmatch(key)) or key in local())


def harness(model_id: str) -> str:
    return "codex" if model_id.startswith("gpt-") or model_id in local() else "claude"


def family(model_id: str) -> str:
    m = re.fullmatch(r"claude-([a-z]+)-.*", model_id) or re.fullmatch(r"gpt-[\d.]+-([a-z]+)", model_id)
    return (("claude-" if model_id.startswith("claude-") else "gpt-") + m.group(1)) if m else model_id.split("-")[0]


def key_of(model_id: str) -> str:
    """The key a new project keeps: the short name of a model that has one, else the model's id."""
    return next((k for k, v in ALIASES.items() if v == model_id), model_id)


def bind(project: Path, key: str) -> None:
    """Agent sessions of this process are of this project: its agent.json may put another model on the key."""
    _BOUND.clear()
    _BOUND.update(project=Path(project), key=key, seen=None, id=None)


def chosen(project: Path) -> dict:
    try:
        doc = json.loads((Path(project) / "agent.json").read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) and valid(doc.get("model")) else {}
    except (OSError, ValueError):
        return {}


def _override(key: str) -> str | None:
    if not _BOUND or key != _BOUND["key"]:
        return None
    f = _BOUND["project"] / "agent.json"
    try:
        st = f.stat()
        stamp = (st.st_mtime_ns, st.st_size)
    except OSError:
        return None
    if stamp != _BOUND["seen"]:
        _BOUND["seen"], _BOUND["id"] = stamp, resolve(chosen(_BOUND["project"]).get("model"), bound=False)
    return _BOUND["id"]


def resolve(key, bound: bool = True) -> str | None:
    if not valid(key):
        return None
    return (_override(key) if bound else None) or ALIASES.get(key) or key


class Ids(dict):
    """key -> model id: a short name, any model id, or the model agent.json puts on the project's key."""

    def __getitem__(self, key):
        out = resolve(key)
        if out is None:
            raise KeyError(key)
        return out

    def get(self, key, default=None):
        return resolve(key) or default

    def __contains__(self, key):
        return valid(key)


class Harness(dict):
    def __getitem__(self, key):
        return harness(MODELS[key])

    def get(self, key, default=None):
        return harness(MODELS[key]) if valid(key) else default

    def __contains__(self, key):
        return valid(key)


MODELS, HARNESS = Ids(ALIASES), Harness({k: harness(v) for k, v in ALIASES.items()})


def _rates(cost: dict) -> dict | None:
    """$ per million tokens of a request: `short`, and `long` for one whose input is over `above` tokens. What has no price of its own costs as input."""
    if not all(isinstance(cost.get(k), (int, float)) for k in ("input", "output")):
        return None

    def one(c: dict) -> dict:
        return {"input": c["input"], "cached_input": c.get("cache_read", c["input"]), "cache_write": c.get("cache_write", c["input"]), "output": c["output"]}
    tier = next((t for t in cost.get("tiers") or [] if (t.get("tier") or {}).get("type") == "context" and t["tier"].get("size")), None)
    return {"short": one(cost), **({"long": one({**cost, **tier}), "above": tier["tier"]["size"]} if tier else {})}


def rates(model_id: str, look: bool = True) -> dict | None:
    """The API prices of a model that Codex runs, from the kept catalog or api_prices.json; None when no price is known.
    `look` False reads only what is kept."""
    if model_id in local():
        p = local()[model_id].get("price")
        zero = {"short": dict.fromkeys(("input", "cached_input", "cache_write", "output"), 0)}
        return (_rates({"input": p[0], "output": p[1]}) if isinstance(p, list) and len(p) == 2 else None) or zero
    kept = refresh() if look else _kept()
    row = next((r for r in kept.get("catalog") or [] if r["id"] == model_id and r.get("rates")), None)
    if row:
        return {**row["rates"], "source": "https://models.dev", "checked": time.strftime("%Y-%m-%d", time.localtime(kept.get("checked") or 0))}
    old = json.loads(PRICES.read_text(encoding="utf-8"))["models"].get(model_id)
    return {**old, "above": old["long_context_above_input_tokens"]} if old else None


def priced(model_id: str | None) -> bool:
    """Whether what a session of this model costs can be told (Claude Code says it by itself)."""
    return not model_id or harness(model_id) == "claude" or rates(model_id, look=False) is not None


def _row(model_id: str, name: str, released: str | None, price_in=None, price_out=None, about: str = "", rates_: dict | None = None) -> dict:
    return {"id": model_id, "name": name.replace(" (latest)", "").strip(), "maker": "OpenAI" if model_id.startswith("gpt-") else "Anthropic",
            "harness": harness(model_id), "family": family(model_id), "released": released, "price": [price_in, price_out], "about": about,
            **({"rates": rates_} if rates_ else {})}


def from_catalog(doc: dict) -> list[dict]:
    out = []
    for prov in ("anthropic", "openai"):
        for m in ((doc.get(prov) or {}).get("models") or {}).values():
            i = str(m.get("id") or "")
            if (not ID.fullmatch(i) or DATED.search(i) or m.get("status") == "deprecated" or "healthcare" in i
                    or not (m.get("tool_call") and m.get("reasoning"))):
                continue
            cost = m.get("cost") or {}
            out.append(_row(i, str(m.get("name") or i), m.get("release_date"), cost.get("input"), cost.get("output"), rates_=_rates(cost)))
    return out


def from_codex(doc: dict) -> list[dict]:
    return [_row(m["slug"], re.sub(r"^GPT-([\d.]+)-", r"GPT-\1 ", str(m.get("display_name") or m["slug"])), None, about=str(m.get("description") or ""))
            for m in doc.get("models") or [] if isinstance(m, dict) and ID.fullmatch(str(m.get("slug") or "")) and m.get("visibility") == "list"]


def _fetch(etag: str | None) -> tuple[dict | None, str | None]:
    req = urllib.request.Request(CATALOG, headers={"User-Agent": "shape-models", **({"If-None-Match": etag} if etag else {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8")), r.headers.get("ETag")
    except urllib.error.HTTPError as e:
        return (None, etag) if e.code == 304 else (None, None)
    except (OSError, ValueError):
        return None, None


def _merge(*lists: list[dict]) -> list[dict]:
    rows: dict = {}
    for rows_ in lists:
        for r in rows_:
            have = rows.get(r["id"])
            rows[r["id"]] = {**r, **{k: v for k, v in (have or {}).items() if v not in (None, "", [None, None])}} if have else r
    out = sorted(rows.values(), key=lambda r: (r["released"] or "", r["id"]), reverse=True)
    return sorted(out, key=lambda r: r["maker"])


def _kept() -> dict:
    """The kept list; one of an older form is to be read again, its rows stand until then."""
    try:
        kept = json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return kept if kept.get("form") == FORM else {**kept, "checked": 0, "etag": None}


def refresh(force: bool = False) -> dict:
    """Read the lists again when the kept one is a day old (or force); keep what was read in .runtime/models.json."""
    with _LOCK:
        kept = _kept()
        if not force and time.time() - (kept.get("checked") or 0) < DAY:
            return kept
        online = os.environ.get("SHAPE_MODELS_OFFLINE") not in ("1", "true")
        doc, etag = _fetch(kept.get("etag")) if online else (None, None)
        catalog = from_catalog(doc) if doc else kept.get("catalog") or []
        try:
            codex = from_codex(json.loads(CODEX_LIST.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            codex = []
        out = {"form": FORM, "checked": time.time(), "etag": etag or kept.get("etag"), "catalog": catalog,
               "source": [x for x, ok in (("models.dev", bool(catalog)), ("Codex CLI", bool(codex))) if ok], "codex": codex}
        try:
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            CACHE.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        return out


def listing(force: bool = False) -> dict:
    """The models to choose from, newest first; a list older than a day is read again in the background."""
    kept = _kept()
    if force:
        kept = refresh(True)
    elif time.time() - (kept.get("checked") or 0) >= DAY and not _LOCK.locked():
        threading.Thread(target=refresh, daemon=True).start()
    built = [_row(*r) for r in BUILT_IN]
    rows = _merge(kept.get("codex") or [], kept.get("catalog") or [], built)
    top = {}
    for r in rows:
        if r["family"] in RECOMMEND and (r["family"] not in top or (r["released"] or "") > (top[r["family"]]["released"] or "")):
            top[r["family"]] = r
    for r in rows:
        r["recommended"] = top.get(r["family"]) is r
    for i, m in local().items():
        price = m.get("price") if isinstance(m.get("price"), list) and len(m["price"]) == 2 else [0, 0]
        rows.append({"id": i, "name": str(m.get("name") or i), "maker": str(m.get("maker") or "Local"), "harness": "codex", "family": i,
                     "released": m.get("released"), "price": price, "about": str(m.get("about") or ""), "recommended": False,
                     "local": True, "elsewhere": bool(runner(i))})
    return {"models": rows, "first": FIRST, "efforts": EFFORTS, "aliases": ALIASES, "checked": kept.get("checked"), "source": kept.get("source") or ["built in"],
            **({"local_error": _LOCAL["error"]} if _LOCAL["error"] else {})}


if __name__ == "__main__":
    print(json.dumps(listing(force=True), ensure_ascii=False, indent=1)[:4000])
