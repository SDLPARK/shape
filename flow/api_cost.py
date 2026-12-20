from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import models as MD

NO_PRICE = "no price for the model"
FIELDS = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens", "reasoning_output_tokens")


def _ts(s: str) -> datetime:
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


@lru_cache(maxsize=64)
def _read(f: Path, size: int) -> frozenset:
    out = set()
    with open(f, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"token_count"' not in line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            p = e.get("payload") if isinstance(e.get("payload"), dict) else {}
            info = p.get("info") if p.get("type") == "token_count" else None
            if e.get("type") == "event_msg" and isinstance(info, dict) and info.get("total_token_usage"):
                tot = info["total_token_usage"]
                out.add((e["timestamp"], tuple(int(tot.get(k) or 0) for k in FIELDS)))
    return frozenset(out)


def _events(thread_id: str) -> list[tuple[datetime, dict]]:
    found = (Path.home() / ".codex" / "sessions").rglob(f"*{thread_id}*.jsonl")
    return [(_ts(t), dict(zip(FIELDS, v, strict=False))) for t, v in sorted(set().union(*(_read(f, f.stat().st_size) for f in found)))]


def limit_resets(thread_id: str | None) -> float | None:
    """When the limit that stopped a Codex session is over: the reset time of the window of the plan its record gives as full."""
    last = None
    for f in (Path.home() / ".codex" / "sessions").rglob(f"*{thread_id}*.jsonl") if thread_id else []:
        with open(f, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if '"rate_limits"' in line:
                    try:
                        last = ((json.loads(line).get("payload") or {}).get("rate_limits")) or last
                    except (ValueError, AttributeError):
                        continue
    full = [w["resets_at"] for w in ((last or {}).get("primary"), (last or {}).get("secondary")) if w and w.get("resets_at") and (w.get("used_percent") or 0) >= 100]
    return max(full) if full else None


def round_cost(model_id: str, thread_id: str | None, start: str, end: str | None) -> dict:
    price = MD.rates(model_id)
    if not price or not thread_id:
        return {"usd": None, "why": NO_PRICE if not price else "no thread id"}
    t0 = _ts(start) - timedelta(seconds=5)
    t1 = (_ts(end) if end else datetime.now(timezone.utc)) + timedelta(seconds=5)
    prev = dict.fromkeys(FIELDS, 0)
    usd, n, longs = 0.0, 0, 0
    used = dict.fromkeys(FIELDS, 0)
    for t, tot in _events(thread_id):
        d = {k: tot[k] - prev[k] for k in FIELDS}
        prev = tot
        if not t0 <= t <= t1 or not (d["input_tokens"] or d["output_tokens"]):
            continue
        tier = "long" if price.get("long") and d["input_tokens"] > price["above"] else "short"
        r = price[tier]
        plain = d["input_tokens"] - d["cached_input_tokens"] - d["cache_write_input_tokens"]
        usd += (plain * r["input"] + d["cached_input_tokens"] * r["cached_input"] + d["cache_write_input_tokens"] * r["cache_write"]
                + d["output_tokens"] * r["output"]) / 1e6
        n += 1
        longs += tier == "long"
        for k in FIELDS:
            used[k] += d[k]
    if not n:
        return {"usd": None, "why": "no token events of this session in the rollout"}
    return {"usd": round(usd, 4), "requests": n, "long_context_requests": longs, "usage_round": used,
            "basis": f"API price estimate: {model_id} Standard {price.get('source', 'models.local.json')} (checked {price.get('checked')}), per request"}


def add_to_run(run: Path) -> dict | None:
    meta = json.loads(run.read_text(encoding="utf-8"))
    if meta.get("harness") != "codex":
        return None
    rnd = int(meta.get("round") or 0)
    prev_total = 0.0
    if rnd:
        prev = run.with_name(f"round{rnd - 1}_run.json")
        if prev.exists():
            add_to_run(prev)
            prev_total = (json.loads(prev.read_text(encoding="utf-8")).get("result") or {}).get("total_cost_usd") or 0.0
    res = meta.setdefault("result", {})
    c = round_cost(meta.get("model_id"), meta.get("session_id"), meta.get("start"), meta.get("end"))
    res["api_cost"] = c
    if c.get("usd") is not None:
        res["round_cost_usd"] = c["usd"]
        res["total_cost_usd"] = round(prev_total + c["usd"], 4)
        res["usage_round"] = c["usage_round"]
    run.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return c
