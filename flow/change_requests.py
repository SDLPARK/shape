from __future__ import annotations

import hashlib
import json
from pathlib import Path

import run_interview as RI

SCHEMA, FILE = "cadtwin.requests.v1", "requests.json"
WHY = ("a module requests a change it cannot make on its own. The concept defines what one module provides to another. "
       "Each module draws its own part")
ASK = {"concept": "For a line, change the connection named in the request or add the required connection. For anything else, change what the "
                  "requested module `requires` and name the request in `from`. Change nothing else.",
       "cad": "Draw what the request and the concept's response require of this module. Draw each connection as a route that names the connection."}


def digest(x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:12]


def between(d: dict, a: str, b: str) -> list:
    return sorted(c["id"] for c in d.get("connections") or [] if isinstance(c, dict) and c.get("id")
                  and {(c.get("from") or {}).get("module"), (c.get("to") or {}).get("module")} == {a, b})


def asked(d: dict, of: str, key: str) -> str | None:
    """A mark of what the concept requires of a module because of a request (entries of `requires` that come `from` it); None without one."""
    rows = [[q.get(k) for k in ("id", "text", "accept")] for m in d.get("modules") or [] if m.get("id") == of
            for q in m.get("requires") or [] if isinstance(q, dict) and key in (q.get("from") or [])]
    return digest(rows) if rows else None


def records(p: Path, doc: dict) -> dict:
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


def ledger(p: Path, d: dict, mods: dict, checks: list | None = None) -> list:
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

    known = {*mods, *(m["id"] for m in d.get("modules") or [] if isinstance(m, dict) and m.get("id"))}

    def cad_of(m):  # a module the set-up buys (an arm) has none: the concept alone answers for it
        return (mods.get(m) or (None, None))[1]

    def draws(m, c):
        return any(isinstance(r, dict) and r.get("connection") == c for r in ((mods.get(m) or (None, None))[0] or {}).get("routes") or [])

    rows = []
    for mid, (t, cad) in mods.items():
        for n, q in enumerate((t or {}).get("requests") or []):
            if not isinstance(q, dict):
                continue
            row = {"key": f"{mid}:{q.get('id') or n + 1}", "from": mid, **{k: q.get(k) for k in ("of", "connection", "what", "why", "part", "caution")}}
            of, c = row["of"], row["connection"]
            bad = ("it names no other module of the design (`of`)" if of not in known or of == mid else
                   "it does not say what must change (`what`)" if not (isinstance(row["what"], str) and row["what"].strip()) else
                   f"the concept has no connection {c}" if c is not None and c not in conns else None)
            was = old.pop(row["key"], None)
            if bad:
                rows.append({**row, "seen": None, "now": None, "answer": None, "status": "open", "reason": f"the request cannot be read: {bad}"})
                continue
            # An open request may be put in other words (a module writes the answer into it); a closed one with other words asks anew.
            same = was and was.get("seen") and was.get("of") == of and (was.get("what") == row["what"] or was.get("status") in ("open", "ready")) and (
                was.get("connection") == c or was.get("connection") is None and c not in was["seen"]["between"])  # the module may write the answer into it
            seen = was["seen"] if same else {"time": RI.now(), "concept": concept, "connection": digest(conns[c]) if c else None,
                                              "between": between(d, mid, of), "asked": asked(d, of, row["key"]), "cad": {mid: cad, of: cad_of(of)}}
            answer = (c if digest(conns[c]) != seen["connection"] else None) if c else next((x for x in between(d, mid, of) if x not in seen["between"]), None)
            need = asked(d, of, row["key"])
            if not answer and need and need != seen.get("asked"):
                answer = of  # not a line: the concept answered in what that module requires
            line, told = answer in conns, was.get("answered") if same else None
            answered = None if not answer else told if told and told.get("answer") == answer else (
                {"answer": answer, "time": None, "cad": seen["cad"].get(of)} if same and was.get("answer") == answer
                else {"answer": answer, "time": RI.now(), "cad": cad_of(of)})
            moved = bool(answer) and cad_of(of) != answered["cad"]
            now = {"concept": bool(answer), "of": moved and (not line or draws(of, answer)) if of in mods else bool(answer),
                   "from": bool(answer) and (not line or draws(mid, answer)), "of_changed": seen["cad"].get(of) not in (None, cad_of(of))}
            ready, at = now["concept"] and now["of"] and now["from"], {"connection": digest(conns[answer]) if line else need, "cad": {mid: cad, of: cad_of(of)}}
            looked = [x for x in checks or [] if x.get("connection") == answer and x.get("check") in ("connection_ends", "connection_kind")] if ready else []
            closed = (ready and (not line or of not in mods) or bool(looked) and all(x.get("status") == "pass" for x in looked)) if checks is not None else bool(
                ready and same and was.get("status") == "closed" and was.get("at") == at)
            left = ([f"{of} has not followed: its CAD " + (f"draws no route of {answer}" if moved else "is as it was when the concept answered")] * (not now["of"])
                    + [f"{mid} draws no route of {answer}"] * (not now["from"])) if answer else [
                f"the concept still has {'connection ' + c + ' as it was' if c else f'no new connection between {mid} and {of} and no requirement for {of} linked to this request'}"
                + (f" ({of} changed its CAD on its own: that alone does not answer it)" if now["of_changed"] else "")]
            rows.append({**row, "seen": seen, "now": now, "answer": answer, "answered": answered, "at": at, "status": "closed" if closed else "ready" if ready else "open",
                         "reason": ("answered in the concept and in both modules, and the connection is drawn in both" if line and of in mods else
                                    "the concept addressed the request" + (f", and {of} then updated its CAD" if of in mods else "")) if closed else
                                   "answered in the concept and in both modules; the check of the connection has not passed yet" if ready else "; ".join(left)})
    rows += [{**r, "status": "withdrawn", "reason": "the record of the module no longer asks for it"} if r.get("status") != "closed" else r for r in old.values()]
    if rows or f.exists():
        RI.write_json(f, {"schema": SCHEMA, "requests": rows})
    return rows


def words(r: dict) -> str:
    return (f"{r['from']} asks of {r.get('of')}" + (f" (connection {r['connection']})" if r.get("connection") else "") + f": {r.get('what')}"
            + (f" Why: {r['why']}" if r.get("why") else "") + f" Still open: {r['reason']}.")


def waiting(p: Path, stage: str, module: str | None = None) -> list:
    try:
        rows = [r for r in RI.read_json(p / FILE).get("requests") or [] if r.get("status") == "open" and r.get("now")]
    except (OSError, ValueError, AttributeError):
        return []
    if stage == "concept":
        return [r for r in rows if not r["now"].get("concept")]
    return [r for r in rows if r["now"].get("concept") and ((r.get("of") == module and not r["now"].get("of")) or (r["from"] == module and not r["now"].get("from")))]


def brief(rows: list, stage: str) -> str:
    if not rows:
        return ""
    lines = "\n".join(f"- {r['key']}: {r['from']} asks of {r.get('of')}" + (f", connection {r['connection']}" if r.get("connection") else ", no connection named")
                      + (f" (the concept answered it with {'what this module requires' if r['answer'] == r.get('of') else 'connection ' + r['answer']})"
                         if stage == "cad" and r.get("answer") else "")
                      + f": {r.get('what')}" + (f" Why: {r['why']}" if r.get("why") else "") for r in rows)
    head = ("Requests between modules that are open. The detailed design of one module asks something of another module that it cannot change itself. "
            "The records these requests stand in are outside your folder, so they are given here in full; the person's reply may speak of them.\n\n" + lines + "\n\n")
    if stage == "concept":
        return head + ("For a request the reply takes up: when it is about a line, change the connection the request names or add the connection it needs "
                       "between the two modules. When it is about anything else (a clear space, a place, a height, a hole, a way of gripping), add no "
                       "connection: change or add the entry of `requires` of the asked module that says it, name the key of the request in its `from`, and "
                       "bring what else the concept says of it (components, seats, operations) into line. Change nothing else. A request counts as answered here when the "
                       "connection it names has changed or, where it names none, when a new connection joins the two modules, or when such an entry of "
                       "`requires` is new or has changed. Where the design already gives what a request asks, change nothing for it and say so in its line: such a request ends "
                       "when the module that asks takes it out of its record. A request the reply turns down or does not speak of stays as it is. At the "
                       "end of your final message add one line per request above, with its key: what you changed in which connection, or that you left it "
                       "and why.")
    return head + ("For a request the reply takes up: draw what the request and the answer of the concept ask of this module; a connection as a route of `work/trace.json` "
                   "whose `connection` is the connection the concept answered it with. A request counts as followed by this module when its CAD has changed and, "
                   "for a connection, such a route is there. Where this module already draws what a request asks, change nothing for it and say so in its line: such a request "
                   "ends when the module that asks takes it out of its record. Leave the words of a request in the record as they are: what this module needs beyond "
                   "it is a new request with an id of its own. A request the reply does not speak of stays as it is. In your answer add "
                   "one line per request above, with its key: what you drew, or that you left it and why.")


def checks(p: Path, d: dict, doc: dict, out: list) -> None:
    for r in ledger(p, d, records(p, doc), list(out)):
        if r["status"] == "withdrawn":
            continue
        now = r.get("now") or {}
        redo = [] if r["status"] != "open" or not now.get("concept") else [m for m, ok in ((r["of"], now["of"]), (r["from"], now["from"])) if not ok]
        out.append({"id": f"S{len(out) + 1:02d}", "check": "change_request", "status": "pass" if r["status"] == "closed" else "fail",
                    "modules": [m for m in (r["from"], r.get("of")) if m], "reason": words(r), "scope": "static", "checked": 1,
                    "select": None if r["status"] == "closed" else {"module": (redo or [r["from"]])[0]}, "at_m": None, "request": r["key"],
                    **({"connection": c} if (c := r.get("connection") if r.get("answer") == r.get("of") else r.get("answer") or r.get("connection")) else {}),
                    **({"redo": redo} if redo else {})})


def problem(c: dict) -> dict:
    ms, redo = c.get("modules") or [], c.get("redo") or []
    back = ("cad", redo[0]) if redo else ("concept", None)
    also = [("cad", m, f"`cad {m} --reply \"...\"`", "its part of the change once the concept has been updated") for m in ms if m != back[1]][:2]
    return {"back": back, "why": WHY, "ask": ASK[back[0]], "check": c["id"], "module": ms[0] if ms else None, "cause": str(c.get("request")), "sure": True,
            "also": also + ([("concept", None, "`concept --reply \"...\"`", "what the concept says between the two modules")] if redo else [])}


def todos(p: Path) -> list:
    try:
        rows = [r for r in RI.read_json(p / FILE).get("requests") or [] if r.get("status") in ("open", "ready")]
    except (OSError, ValueError, AttributeError):
        return []
    def next_module(r):
        now = r.get("now") or {}
        return None if not now.get("concept") else r["from"] if now.get("of") and not now.get("from") else r.get("of")

    return [{"kind": "review", "stage": "concept" if not (r.get("now") or {}).get("concept") else "cad",
             "module": next_module(r), "request": r["key"], "from": r["from"], "of": r.get("of"),
             "text": f"A change one module asks of another is open ({r['key']}): {words(r)} What was accepted for "
                     f"{' and '.join(m for m in (r['from'], r.get('of')) if m)} and between them stands on a design that is asked to change: "
                     "change the concept (concept --reply), then the modules (cad M --reply), and run system again. Where the design already "
                     f"gives what is asked, {r['from']} takes the request out of its record (cad {r['from']} --reply).", "files": {}} for r in rows]
