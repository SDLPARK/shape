"""The lines between the modules and what keeps people safe, one row each, for the person to go through once the layout is confirmed.
Read from what the stages already wrote: the concept (connections, safeguards, safety notes), the CAD records (routes, safety, the check of the
lines) and the system. Nothing is worked out by a model. A row says how far it was looked at: it does not replace a risk assessment."""
import hashlib
import json
import math
from pathlib import Path

KINDS = {"stop": "How a person stops every motion", "guard": "What keeps people away from what moves", "interlock": "What stops a machine when its door or cover is opened",
         "electrical": "Protection of the mains and against a fault current"}
FAULTS = {"lines_in_the_air": "a stretch hangs in the air", "lines_off_their_port": "an end does not reach its port", "lines_too_short": "too short for the motion it follows"}


def read(f: Path):
    try:
        return json.loads(f.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def run_of(points: list) -> float:
    return sum(math.dist(a, b) for a, b in zip(points, points[1:]))


def cads(p: Path, doc: dict) -> dict:
    """{module id: (record of its CAD, check of its CAD)} of the modules that have one."""
    out = {}
    for m in doc.get("modules") or []:
        w = p / str(m.get("folder")) / str(doc.get("model")) / "work"
        t = read(w / "trace.json") if m.get("folder") else None
        if isinstance(t, dict) and t.get("parts"):
            out[m["id"]] = (t, read(w / "cad_check.json") or {})
    return out


def apart(a: dict, b: dict) -> float | None:
    """How far a line goes between two modules as the plan draws it: along x, then along y, from middle to middle."""
    return sum(abs(a["place"][k] - b["place"][k]) for k in "xy") if a.get("place") and b.get("place") else None


def line(w: dict, mods: dict, made: dict) -> dict:
    ends = list(dict.fromkeys(w[k]["module"] for k in ("from", "to")))
    drawn = {e: [r for r in made[e][0].get("routes") or [] if r.get("connection") == w["id"]] for e in ends if e in made}
    row = {"id": w["id"], "kind": w["kind"], "from": w["from"], "to": w["to"], "note": w.get("note"), "parts": {}}
    routes = [r for rs in drawn.values() for r in rs]
    if not routes:
        far = apart(mods[ends[0]], mods[ends[-1]]) if len(ends) == 2 else None
        row.update(length_m=None if far is None else round(far, 2), basis="estimate")
    else:
        row.update(length_m=round(sum(run_of(r.get("path_mm") or []) for r in routes) / 1000, 2), basis="drawn", routes=len(routes), moving=any(r.get("moving") for r in routes),
                   diameter_mm=max((r["diameter_mm"] for r in routes if isinstance(r.get("diameter_mm"), (int, float))), default=None))
        row["parts"] = {e: sorted({x for r in rs for x in [*(r.get("parts") or []), r.get("part")] if x}) for e, rs in drawn.items() if rs}
    bad = [(e, say) for e, rs in drawn.items() for key, say in FAULTS.items() if {x.get("route") for x in made[e][1].get(key) or []} & {r.get("id") for r in rs}]
    faults = [f"{e}: {say}" for e, say in bad]
    missing, wait = [e for e, rs in drawn.items() if not rs], [e for e in ends if e not in drawn and mods[e].get("needs_cad")]
    faults += [f"not drawn in the CAD of {', '.join(missing)}"] if missing else []
    row["redo"] = list(dict.fromkeys([*missing, *(e for e, _ in bad)]))  # the modules whose CAD has to be done again for it
    blind = [e for e, rs in drawn.items() if rs and "lines_in_the_air" not in made[e][1]]
    row["status"], row["reason"] = ("fail", "; ".join(faults)) if faults else ("plan", "on the plan only: no CAD of it yet") if not routes else \
        ("unknown", f"no CAD yet of {', '.join(wait)}") if wait else ("unknown", f"not checked in {', '.join(blind)}") if blind else \
        ("pass", "drawn from port to port, held along its way")
    return row


def safeguards(d: dict, made: dict, lines: list) -> list:
    names = {(m["id"], c.get("id")): c.get("name") for m in d["modules"] for c in m.get("components") or []}
    out, by = [], {x["id"]: x for x in lines}
    for kind, asks in KINDS.items():
        found = [g for g in d.get("safeguards") or [] if g.get("kind") == kind]
        for g in found or [None]:
            row = {"id": f"{kind}{found.index(g) + 1 if g and len(found) > 1 else ''}", "kind": kind, "asks": asks, "state": "unrecorded", "text": "", "why": None, "modules": [], "parts": {}, "facts": [], "redo": []}
            if g:
                row.update(state=g["state"], text=g["text"], why=g.get("why"), modules=g.get("modules") or [])
                for at in g.get("components") or []:
                    mid, cid = at["module"], at["id"]
                    if mid in made:
                        parts = [x["id"] for x in made[mid][0]["parts"] if x.get("component") == cid]
                        row["parts"].setdefault(mid, []).extend(parts)
                    row["facts"].append({"module": mid, "component": cid, "name": names.get((mid, cid)), "drawn": bool(parts) if mid in made else None})
                for w in g.get("connections") or []:
                    if w in by:
                        row["facts"].append({"connection": w, "status": by[w]["status"], "reason": by[w]["reason"]})
                if row["state"] == "designed" and (any(f.get("drawn") is False or f.get("status") == "fail" for f in row["facts"])):
                    row["state"] = "missing"
                    row["redo"] = list(dict.fromkeys([*(f["module"] for f in row["facts"] if f.get("drawn") is False),
                                                      *(m for f in row["facts"] if f.get("status") == "fail" for m in by[f["connection"]]["redo"])]))
            out.append(row)
    return out


def notes(d: dict, made: dict) -> list:
    out = []
    for m in d["modules"]:
        answers = {x.get("note"): x for x in (made[m["id"]][0].get("safety") or [])} if m["id"] in made else {}
        cautions = {x.get("id"): x for x in (made[m["id"]][0].get("cautions") or [])} if m["id"] in made else {}
        for k, text in enumerate(m.get("safety") or [], 1):
            a = answers.get(f"{m['id']}-N{k}") or {}
            left = bool(a.get("caution")) and (cautions.get(a["caution"]) or {}).get("status") == "needs_check"
            out.append({"id": f"{m['id']}-N{k}", "module": m["id"], "text": str(text), "how": a.get("how"), "parts": {m["id"]: a["parts"]} if a.get("parts") else {},
                        "redo": [m["id"]] if m["id"] in made and not a else [],
                        "state": "note" if m["id"] not in made else "unanswered" if not a else "person" if left or not a.get("parts") else "designed"})
    return out


def rows(p: Path) -> dict | None:
    """What the page shows; None before there is a concept."""
    doc, d = read(p / "project.json"), read(p / "concept" / "design.json")
    if not isinstance(doc, dict) or not isinstance(d, dict) or not d.get("modules"):
        return None
    mods, made = {m["id"]: m for m in d["modules"]}, cads(p, doc)
    lines = [line(w, mods, made) for w in d.get("connections") or []]
    out = {"lines": lines, "safeguards": safeguards(d, made, lines), "notes": notes(d, made), "recorded": "safeguards" in d, "drawn": sorted(made)}
    seen = read(p / "concept" / "looked.json") or {}
    for r in [*lines, *out["safeguards"], *out["notes"]]:  # a tick of the person holds as long as the row says the same
        r["sign"] = hashlib.sha256(json.dumps({k: v for k, v in r.items() if k != "id"}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
        r["looked"] = (seen.get(r["id"]) or {}).get("sign") == r["sign"]
    return out
