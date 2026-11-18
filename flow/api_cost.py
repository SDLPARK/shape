r"""API-price cost of a Codex session. Codex on a ChatGPT plan reports tokens only, and its exec usage of a resumed thread
is the thread total, not the session. This reads the session's own rollout in ~/.codex/sessions: one token_count event
per model request, whose total_token_usage grows by that request. Each request in the session's time window is priced
with api_prices.json (short or long context by that request's input tokens), so the result is this session only and
comparable with Claude Code's total_cost_usd (also API prices).

    python -I api_cost.py <run file> ...     print the cost of finished Codex sessions (<model>\logs\<tag>_run.json)
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

TOOL = Path(__file__).resolve().parent
PRICES = TOOL / "api_prices.json"
FIELDS = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens", "reasoning_output_tokens")


def _ts(s: str) -> datetime:
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _events(thread_id: str) -> list[tuple[datetime, dict]]:
    out = set()
    for f in sorted((Path.home() / ".codex" / "sessions").rglob(f"*{thread_id}*.jsonl")):
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            p = e.get("payload") if isinstance(e.get("payload"), dict) else {}
            info = p.get("info") if p.get("type") == "token_count" else None
            if e.get("type") == "event_msg" and isinstance(info, dict) and info.get("total_token_usage"):
                tot = info["total_token_usage"]
                out.add((e["timestamp"], tuple(int(tot.get(k) or 0) for k in FIELDS)))
    return sorted((_ts(t), dict(zip(FIELDS, v, strict=False))) for t, v in out)


def round_cost(model_id: str, thread_id: str | None, start: str, end: str | None) -> dict:
    """Cost and tokens of the requests of one session (start..end, a few seconds of slack)."""
    price = (json.loads(PRICES.read_text(encoding="utf-8"))["models"]).get(model_id)
    if not price or not thread_id:
        return {"usd": None, "why": "no price for the model" if not price else "no thread id"}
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
        tier = "long" if d["input_tokens"] > price["long_context_above_input_tokens"] else "short"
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
            "basis": f"API price estimate: {model_id} {price['tier']} {price['source']} (checked {price['checked']}), per request"}


def add_to_run(run: Path) -> dict | None:
    """Write the cost into one finished Codex round*_run.json (result.round_cost_usd, total_cost_usd = this round plus the
    rounds before, result.api_cost). The earlier rounds of the same model get theirs first."""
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


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    for a in sys.argv[1:]:
        meta = json.loads(Path(a).read_text(encoding="utf-8"))
        print(json.dumps(round_cost(meta.get("model_id"), meta.get("session_id"), meta.get("start"), meta.get("end")), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
