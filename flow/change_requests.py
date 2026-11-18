"""What the detailed design of one module asks of another module.

A CAD session draws one module. When a part it draws needs something of another module that the concept does not give
(a second valve and two tubes in the cabinet for a cylinder it added), the change is not its own to make, and a
caution in words reaches nobody. Its record (`work/trace.json`) names it as a request:

    "requests": [{"id": "Q01", "of": "M05", "connection": "W09" | null, "what": "...", "why": "...", "part": "P49" | null, "caution": "K06" | null}]

`ledger` keeps every request with what stood when it was first seen (`<project>/requests.json`) and says how far it is
answered. A request is answered at three places: the connection of the concept it names has changed (or, when it names
none, a new connection joins the two modules), the module it asks has changed its CAD and draws that connection, and
the module that asks draws it too. One of them alone leaves it `open`; all three make it `ready`, and it is `closed`
when the check of that connection passes with the CADs standing together. A request that left its record is
`withdrawn`. Only the two modules and the connection are named: nothing else is touched.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import run_interview as RI

SCHEMA, FILE = "cadtwin.requests.v1", "requests.json"
WHY = ("a module asks for a change it cannot make itself: the connection between the two modules is laid down in the concept, "
       "and each of them draws its own end")
ASK = {"concept": "Change the connection the request names (or add the connection it needs) between the two modules, and nothing else.",
       "cad": "Draw what the request and the connection of the concept ask of this module, as a route that names the connection."}


def digest(x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:12]


def between(d: dict, a: str, b: str) -> list:
    return sorted(c["id"] for c in d.get("connections") or [] if isinstance(c, dict) and c.get("id")
                  and {(c.get("from") or {}).get("module"), (c.get("to") or {}).get("module")} == {a, b})


def records(p: Path, doc: dict) -> dict:
    """{module id: (its CAD record or None, the version of its CAD or None)} of the modules that have a folder."""
    out = {}
    for m in doc.get("modules") or []:
        md = p / m["folder"] / doc["model"] if m.get("folder") else None
        if md is None:
            continue
        try:
            t = RI.read_json(md / "work" / "trace.json")
        except (OSError, ValueError):
            t = None
        try:
            cad = RI.sha256(RI.base_step(md))[:12]
        except (OSError, ValueError, KeyError):
            cad = None
        out[m["id"]] = (t if isinstance(t, dict) else None, cad)
    return out


def ledger(p: Path, d: dict, mods: dict, checks: list | None = None, write: bool = True) -> list:
    """The requests of all records with their state (see the head of this file). `checks`: the checks of the CADs
    standing together as `system` has just made them, for `closed`; without them (`status`, between two runs of
    `system`) a request stays closed only while its connection and the two CADs are those it was closed on (`at`)."""
    f = p / FILE
    try:
        old = {r["key"]: r for r in RI.read_json(f).get("requests") or []}
    except (OSError, ValueError, KeyError, TypeError):
        old = {}
    conns = {c["id"]: c for c in d.get("connections") or [] if isinstance(c, dict) and c.get("id")}
    try:
        concept = RI.sha256(p / "concept" / "design.json")[:12]
    except OSError:
        concept = None

    def draws(m, c):
        return any(isinstance(r, dict) and r.get("connection") == c for r in ((mods.get(m) or (None, None))[0] or {}).get("routes") or [])

    rows = []
    for mid, (t, cad) in mods.items():
        for n, q in enumerate((t or {}).get("requests") or []):
            if not isinstance(q, dict):
                continue
            row = {"key": f"{mid}:{q.get('id') or n + 1}", "from": mid, **{k: q.get(k) for k in ("of", "connection", "what", "why", "part", "caution")}}
            of, c = row["of"], row["connection"]
            bad = ("it names no other module of the design (`of`)" if of not in mods or of == mid else
                   "it does not say what must change (`what`)" if not (isinstance(row["what"], str) and row["what"].strip()) else
                   f"the concept has no connection {c}" if c is not None and c not in conns else None)
            was = old.pop(row["key"], None)
            if bad:
                rows.append({**row, "seen": None, "now": None, "answer": None, "status": "open", "reason": f"the request cannot be read: {bad}"})
                continue
            same = was and was.get("seen") and all(was.get(k) == row[k] for k in ("of", "connection", "what"))
            seen = was["seen"] if same else {"time": RI.now(), "concept": concept, "connection": digest(conns[c]) if c else None,
                                              "between": between(d, mid, of), "cad": {mid: cad, of: mods[of][1]}}
            answer = (c if digest(conns[c]) != seen["connection"] else None) if c else next((x for x in between(d, mid, of) if x not in seen["between"]), None)
            now = {"concept": bool(answer), "of": mods[of][1] != seen["cad"].get(of) and bool(answer) and draws(of, answer),
                   "from": bool(answer) and draws(mid, answer), "of_changed": mods[of][1] != seen["cad"].get(of)}
            ready, at = now["concept"] and now["of"] and now["from"], {"connection": digest(conns[answer]) if answer else None, "cad": {mid: cad, of: mods[of][1]}}
            looked = [x for x in checks or [] if x.get("connection") == answer and x.get("check") in ("connection_ends", "connection_kind")] if ready else []
            closed = (bool(looked) and all(x.get("status") == "pass" for x in looked)) if checks is not None else bool(
                ready and same and was.get("status") == "closed" and was.get("at") == at)
            left = ([f"{of} has not followed: its CAD " + (f"draws no route of {answer}" if now["of_changed"] else "is as it was")] * (not now["of"])
                    + [f"{mid} draws no route of {answer}"] * (not now["from"])) if answer else [
                f"the concept still has {'connection ' + c + ' as it was' if c else 'no new connection between ' + mid + ' and ' + of}"
                + (f" ({of} changed its CAD on its own: that alone does not answer it)" if now["of_changed"] else "")]
            rows.append({**row, "seen": seen, "now": now, "answer": answer, "at": at, "status": "closed" if closed else "ready" if ready else "open",
                         "reason": "answered in the concept and in both modules, and the connection is drawn in both" if closed else
                                   "answered in the concept and in both modules; the check of the connection has not passed yet" if ready else "; ".join(left)})
    rows += [{**r, "status": "withdrawn", "reason": "the record of the module no longer asks for it"} if r.get("status") != "closed" else r for r in old.values()]
    if write and (rows or f.exists()):
        RI.write_json(f, {"schema": SCHEMA, "requests": rows})
    return rows


def words(r: dict) -> str:
    return (f"{r['from']} asks of {r.get('of')}" + (f" (connection {r['connection']})" if r.get("connection") else "") + f": {r.get('what')}"
            + (f" Why: {r['why']}" if r.get("why") else "") + f" Still open: {r['reason']}.")


def checks(p: Path, d: dict, doc: dict, out: list) -> None:
    """One check of the system level per request that stands: `change_request`, failed until the request is closed.
    `redo` names what has to change next (the concept first, then the modules)."""
    for r in ledger(p, d, records(p, doc), list(out)):
        if r["status"] == "withdrawn":
            continue
        now = r.get("now") or {}
        redo = [] if r["status"] != "open" or not now.get("concept") else [m for m, ok in ((r["of"], now["of"]), (r["from"], now["from"])) if not ok]
        out.append({"id": f"S{len(out) + 1:02d}", "check": "change_request", "status": "pass" if r["status"] == "closed" else "fail",
                    "modules": [m for m in (r["from"], r.get("of")) if m], "reason": words(r), "scope": "static", "checked": 1,
                    "select": None if r["status"] == "closed" else {"module": (redo or [r["from"]])[0]}, "at_m": None, "request": r["key"],
                    **({"connection": r.get("answer") or r["connection"]} if r.get("answer") or r.get("connection") else {}),
                    **({"redo": redo} if redo else {})})


def problem(c: dict) -> dict:
    """How a failed `change_request` goes into the list of problems: back to the concept while its connection is as it
    was, then to the module that has not followed; the other places are named beside it."""
    ms, redo = c.get("modules") or [], c.get("redo") or []
    back = ("cad", redo[0]) if redo else ("concept", None)
    also = [("cad", m, f"`cad {m} --reply \"...\"`", "its end of the connection, once the concept has changed") for m in ms if m != back[1]][:2]
    return {"back": back, "why": WHY, "ask": ASK[back[0]], "check": c["id"], "module": ms[0] if ms else None, "cause": str(c.get("request")), "sure": True,
            "also": also + ([("concept", None, "`concept --reply \"...\"`", "the connection between the two modules")] if redo else [])}


def todos(p: Path) -> list:
    """What the open requests ask the person to look at again (read from the ledger as the last `system` wrote it)."""
    try:
        rows = [r for r in RI.read_json(p / FILE).get("requests") or [] if r.get("status") in ("open", "ready")]
    except (OSError, ValueError, AttributeError):
        return []
    return [{"kind": "review", "stage": "concept" if not (r.get("now") or {}).get("concept") else "cad",
             "module": None if not (r.get("now") or {}).get("concept") else r.get("of"), "request": r["key"],
             "text": f"A change one module asks of another is open ({r['key']}): {words(r)} What was accepted for "
                     f"{' and '.join(m for m in (r['from'], r.get('of')) if m)} and for that connection stands on a design that is asked to change: "
                     "change the concept (concept --reply), then the modules (cad M --reply), and run system again.", "files": {}} for r in rows]
