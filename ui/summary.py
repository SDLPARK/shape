"""One printable page that sums up a SHAPE project: the request, the modules, the numbers, the checks and who made it."""

from __future__ import annotations

import html
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

CUBE = ('<svg viewBox="0 0 40 40" width="34" height="34" aria-hidden="true"><g stroke="#fff" stroke-width="1.4" stroke-linejoin="round">'
        '<path d="M20 4 36 12 20 20 4 12Z" fill="#3d8bff"/><path d="M4 12 20 20V37L4 29Z" fill="#1f5fd0"/>'
        '<path d="M36 12 20 20V37L36 29Z" fill="#0f3a8a"/></g></svg>')
CSS = """
body{font:14px/1.45 Inter,'Segoe UI',Arial,sans-serif;color:#0b1220;margin:0;background:#f5f6f8}
main{max-width:900px;margin:24px auto;background:#fff;padding:32px 40px;border:1px solid #e2e8f0;border-radius:10px}
header{display:flex;align-items:center;gap:10px;border-bottom:2px solid #0b1220;padding-bottom:12px;margin-bottom:18px}
header b{font-size:24px;font-weight:800;letter-spacing:.5px}header span{margin-left:auto;color:#64748b}
h1{font-size:20px;margin:0 0 4px}h2{font-size:15px;margin:22px 0 8px;text-transform:uppercase;letter-spacing:.6px;color:#334155}
.sub{color:#64748b}.req{white-space:pre-wrap;background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;padding:10px 12px;max-height:none}
.nums{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}.nums div{border:1px solid #e2e8f0;border-radius:6px;padding:8px 10px}
.nums b{display:block;font-size:17px}table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:5px 6px;border-bottom:1px solid #e2e8f0;vertical-align:top}
th{font-size:12px;color:#64748b;font-weight:600}.num{font-variant-numeric:tabular-nums;white-space:nowrap}
footer{margin-top:26px;color:#64748b;font-size:12px;display:flex;justify-content:space-between}
button{font:inherit;padding:6px 14px;border-radius:6px;border:1px solid #2563eb;background:#2563eb;color:#fff;cursor:pointer}
@media print{body{background:#fff}main{border:0;margin:0;padding:0;max-width:none}button{display:none}@page{margin:16mm}}
"""


def read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def money(v) -> str:
    return "" if v is None else f"${v:,.0f}" if v >= 100 else f"${v:,.2f}"


def span(sec) -> str:
    if not sec:
        return ""
    m = round(sec / 60)
    return f"{m // 60} h {m % 60} min" if m >= 60 else f"{m} min"


def page(root: Path) -> str:
    p, e = read(root / "project.json") or {}, html.escape
    d = read(root / "concept" / "design.json") or {}
    st, mods, tot = p.get("stages") or {}, p.get("modules") or [], d.get("totals") or {}
    byid = {m.get("id"): m for m in d.get("modules") or []}
    try:
        request = (root / (p.get("input") or {}).get("workflow", "input/workflow.md")).read_text(encoding="utf-8").strip()
    except (OSError, TypeError):
        request = ""
    cost, outline = tot.get("cost") or {}, (d.get("space") or {}).get("outline_m") or []
    xs, ys = [a[0] for a in outline], [a[1] for a in outline]
    nums = [("Build cost", f"{money(cost.get('low'))} to {money(cost.get('high'))}" if cost.get("low") is not None else "not known",
             f"budget {money(cost['limit'])}" if cost.get("limit") else ""),
            ("Power", f"{tot['peak_w']:,} W peak" if tot.get("peak_w") else "not known", f"limit {tot['power_limit_w']:,} W" if tot.get("power_limit_w") else ""),
            ("Space", f"{max(xs) - min(xs):.2f} x {max(ys) - min(ys):.2f} m" if xs else "not known", f"{(d.get('space') or {}).get('height_m', '')} m high" if xs else ""),
            ("One batch", span((tot.get("time_s") or {}).get("stated")) or "not known",
             f"up to {span((tot.get('time_s') or {}).get('worst'))}" if (tot.get("time_s") or {}).get("worst") else "")]
    rows = []
    for m in mods:
        x = byid.get(m.get("id")) or {}
        c, robot = x.get("cost") or {}, (x.get("asset") or {}).get("robot")
        used = sorted(set((m.get("cad") or {}).get("agents", []) + (m.get("sim") or {}).get("agents", [])))
        cells = (f"<b>{e(m.get('id', ''))}</b>", e(x.get("title") or m.get("name") or "") + (f"<div class=sub>{e(robot)}</div>" if robot else ""),
                 e(x.get("kind") or m.get("kind") or ""), "<span class=num>" + " x ".join(f"{v:.2f}" for v in x.get("size_m") or []) + "</span>",
                 f"<span class=num>{money(c.get('low'))} to {money(c.get('high'))}</span>" if c.get("low") is not None else "",
                 e((m.get("cad") or {}).get("status") or ("no CAD" if not m.get("needs_cad") else "")), e((m.get("sim") or {}).get("status") or ""),
                 "<span class=num>" + e(", ".join(used)) + "</span>")
        rows.append("<tr>" + "".join(f"<td>{v}</td>" for v in cells) + "</tr>")
    verdict = (st.get("system") or {}).get("verdict") or {}
    checks = verdict.get("checks") or {}
    reqs = Counter(str(r.get("result") or "not checked").replace("_", " ") for r in ((p.get("requirements") or {}).get("rows") or []))
    spent = [x for x in [st.get("concept")] + [m.get(k) for m in mods for k in ("cad", "sim")] if x]
    sec, usd = sum(x.get("seconds") or 0 for x in spent), sum(x.get("cost_usd") or 0 for x in spent)
    agents = sorted({a for x in spent for a in x.get("agents") or []})
    unknown = sorted({m for x in spent for m in x.get("cost_unknown") or []})
    cost = " and ".join([money(usd)] * bool(usd) + [f"an unknown cost for {', '.join(unknown)}"] * bool(unknown)) or "$0"
    said = [json.loads(line) for line in (root / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()] if (root / "decisions.jsonl").is_file() else []
    auto = [x for x in said if x.get("by") and x["by"] != "person" and x.get("action") != "agent"]
    swaps = [x for x in said if x.get("action") == "agent"]
    made = [f"Agents: {e(', '.join(agents) or 'none yet')}.", f"The agent worked for {span(sec) or '0 min'} at a cost of {e(cost)}."]
    if auto:
        by = Counter(f"{x['by']}" + (f" ({x['by_model']})" if x.get("by_model") else "") for x in auto)
        made.append("Steps done for you: " + e(", ".join(f"{k} {n} times" for k, n in by.items())) + ".")
    for x in swaps:
        made.append(f"The agent model changed from {e(x.get('from') or '')} to {e(x.get('to') or '')} on {e(str(x.get('time', ''))[:10])}.")
    drawn: dict = {}
    for m in mods:
        for x in ((read(root / m["cad"]["trace"]) or {}).get("parts") or []) if (m.get("cad") or {}).get("trace") else []:
            if isinstance(x, dict) and x.get("get"):
                drawn.setdefault(" ".join(str(x[k]) for k in ("maker", "part_number") if x.get(k)) or str(x.get("name")), set()).add(str(m.get("id")))
    similar = "; ".join(f"{k} ({', '.join(sorted(v))})" for k, v in sorted(drawn.items()))
    stages = " ".join(f"{k} {e((st.get(k) or {}).get('status') or 'idle')}." for k in ("concept", "cad", "sim", "system"))
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{e(p.get('title') or p.get('name') or root.name)}: SHAPE summary</title><style>{CSS}</style></head>
<body><main><header>{CUBE}<b>SHAPE</b><span>{datetime.now().strftime('%Y-%m-%d')}</span></header>
<h1>{e(p.get('title') or p.get('name') or root.name)}</h1><div class="sub">{e(stages)}</div>
<h2>Request</h2><div class="req">{e(request[:1500]) + ('...' if len(request) > 1500 else '') or '<span class=sub>No request written yet.</span>'}</div>
<h2>The design</h2><div class="nums">{''.join(f'<div><span class=sub>{a}</span><b>{e(b)}</b><span class=sub>{e(c)}</span></div>' for a, b, c in nums)}</div>
<h2>Modules</h2><table><thead><tr><th>ID</th><th>Module</th><th>Kind</th><th>Size (m)</th><th>Cost</th><th>CAD</th><th>Simulation</th><th>Agent</th></tr></thead>
<tbody>{''.join(rows) or '<tr><td colspan=8 class=sub>No modules yet.</td></tr>'}</tbody></table>
{f"<h2>Similar shapes</h2><p>The CAD agent drew similar shapes for {len(drawn)} purchased products ({e(similar)}) because the manufacturers' CAD files were missing. When you add a manufacturer's CAD file, the CAD agent replaces that product's shape.</p>" if drawn else ""}
<h2>Checks</h2><p>{checks.get('pass', 0)} pass, {checks.get('fail', 0)} fail, {checks.get('unknown', 0)} could not be told.
Requirements: {e(', '.join(f'{n} {k}' for k, n in reqs.items()) or 'none yet')}. {'Verified.' if verdict.get('verified') else 'Not verified on the real system.'}</p>
<h2>Design process</h2><p>{' '.join(made)}</p>
<footer><span>Made with SHAPE (github.com/SDLPARK/shape)</span><button onclick="print()">Print or save as PDF</button></footer>
</main></body></html>"""
