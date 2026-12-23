import os as _os; _os.environ.setdefault("SHAPE_REVIEW", "off"); _os.environ.setdefault("SHAPE_KEPT", "off")
import copy
import re
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import change_requests as REQ  # noqa: E402
import run_interview as RI  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="cadtwin_requests_test_")).resolve()
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


p = TMP / "proj"
doc = {"model": "opus", "modules": [{"id": i, "folder": f"modules/{i}_x"} for i in ("M01", "M03", "M05")] + [{"id": "M09", "folder": None}]}
W09 = {"id": "W09", "kind": "air", "from": {"module": "M05", "port": "valve station 1"}, "to": {"module": "M03", "port": "hood cylinder"}}
design = {"connections": [W09, {"id": "W01", "kind": "power", "from": {"module": "M05", "port": "X2"}, "to": {"module": "M01", "port": "terminal"}}]}
Q = {"id": "Q01", "of": "M05", "connection": "W09", "what": "a second 5/2 valve and two more 4 mm tubes for the door cylinder", "why": "the hood door has its own cylinder",
     "part": "P49", "caution": "K06"}
traces = {"M01": {"routes": [{"connection": "W01", "kind": "power"}]}, "M03": {"routes": [{"connection": "W09", "kind": "air"}], "requests": [Q]},
          "M05": {"routes": [{"connection": "W01", "kind": "power"}, {"connection": "W09", "kind": "air"}]}}


N = iter(range(10 ** 6))


def write(cad=None):
    RI.write_json(p / "concept" / "design.json", design)
    for i, t in traces.items():
        md = p / "modules" / f"{i}_x" / "opus"
        (md / "work").mkdir(parents=True, exist_ok=True)
        (md / "logs").mkdir(exist_ok=True)
        RI.write_json(md / "logs" / "session.json", {"step": f"{i}.step"})
        RI.write_json(md / "work" / "trace.json", t)
        if not (md / f"{i}_revised.step").exists() or i in (cad or ()):
            (md / f"{i}_revised.step").write_text(f"{i} {next(N)}", encoding="utf-8")


def state(checks=None):
    return REQ.ledger(p, design, REQ.records(p, doc), checks)


(p / "concept").mkdir(parents=True)
write()
m01 = RI.sha256(p / "modules" / "M01_x" / "opus" / "M01_revised.step")
r = state()[0]
check("a request of a record is kept with what stood when it was first seen, and is open", r["key"] == "M03:Q01" and r["status"] == "open"
      and r["seen"]["between"] == ["W09"] and set(r["seen"]["cad"]) == {"M03", "M05"} and r["now"] == {"concept": False, "of": False, "from": False, "of_changed": False}
      and "still has connection W09 as it was" in r["reason"] and RI.read_json(p / REQ.FILE)["schema"] == REQ.SCHEMA, r)
out = [{"id": "S01", "check": "connection_ends", "status": "pass", "connection": "W09", "modules": ["M05", "M03"]}]
REQ.checks(p, design, doc, out)
c = out[-1]
pr = REQ.problem(c)
check("it is a failed check of the system level that names the two modules only, and goes back to the concept first",
      c["check"] == "change_request" and c["status"] == "fail" and c["modules"] == ["M03", "M05"] and c["request"] == "M03:Q01" and "redo" not in c
      and "M01" not in str(c) and pr["back"] == ("concept", None) and [a[:2] for a in pr["also"]] == [("cad", "M03"), ("cad", "M05")], (c, pr))
sig = re.search(r"def add\(found_at, kind, severity, reason, (.*?)\):", (TOOL / "system.py").read_text(encoding="utf-8"), re.S).group(1)
check("the problem list takes it as it is given (the names REQ.problem returns are arguments of its `add`)",
      all(re.search(rf"\b{k}\b", sig) for k in pr) and "**REQ.problem(c)" in (TOOL / "system.py").read_text(encoding="utf-8"), sig)
t = REQ.todos(p)
check("what was accepted is to be looked at again: a todo of the concept that names the request", len(t) == 1 and t[0]["kind"] == "review"
      and t[0]["stage"] == "concept" and t[0]["module"] is None and t[0]["request"] == "M03:Q01", t)
w0 = REQ.waiting(p, "concept")
b0 = REQ.brief(w0, "concept")
check("the request waits for the concept, and a session of the concept is told it in full with what makes it count as answered: it cannot read the record it stands in",
      [x["key"] for x in w0] == ["M03:Q01"] and REQ.waiting(p, "cad", "M05") == [] and REQ.waiting(p, "cad", "M03") == []
      and "- M03:Q01: M03 asks of M05, connection W09: a second 5/2 valve and two more 4 mm tubes for the door cylinder Why: the hood door has its own cylinder" in b0
      and "counts as answered here when the connection it names has changed" in b0 and "one line per request" in b0 and REQ.brief([], "concept") == ""
      and "Where the design already gives what a request asks, change nothing for it" in b0 and "when the module that asks takes it out of its record" in b0
      and "M03 takes the request out of its record (cad M03 --reply)" in t[0]["text"], (b0, t[0]["text"]))

traces["M05"]["routes"].append({"connection": "W09", "kind": "air", "name": "door valve tubes"})
write(cad=["M05"])
r = state()[0]
check("the asked module changed alone: still open, and it is said that this alone does not answer it", r["status"] == "open" and r["now"]["of_changed"]
      and not r["now"]["of"] and "on its own" in r["reason"], r)

was = copy.deepcopy(design)
W09["to"]["port"] = "hood cylinder and door cylinder"
W09["note"] = "two valves, four tubes"
write()
early = state()[0]
check("a change the asked module made before the concept answered does not follow the answer: it has to change after it",
      early["now"] == {"concept": True, "of": False, "from": True, "of_changed": True} and early["answered"]["answer"] == "W09"
      and "M05 has not followed: its CAD is as it was when the concept answered" in early["reason"] and early["status"] == "open", early)
(p / REQ.FILE).unlink()
design_now, design["connections"][0] = copy.deepcopy(design), was["connections"][0]
write()
state()
design.update(design_now)
write()
r = state()[0]
out = []
REQ.checks(p, design, doc, out)
check("the connection of the concept changed and the asked module did not: open, the asked module is what has to follow",
      r["status"] == "open" and r["now"] == {"concept": True, "of": False, "from": True, "of_changed": False} and r["answer"] == "W09"
      and out[-1]["redo"] == ["M05"] and REQ.problem(out[-1])["back"] == ("cad", "M05") and REQ.todos(p)[0]["stage"] == "cad" and REQ.todos(p)[0]["module"] == "M05", (r, out))
w5 = REQ.waiting(p, "cad", "M05")
b5 = REQ.brief(w5, "cad")
check("once the concept has answered, the request waits for the module that has not followed and no longer for the concept; a session of that module is told it "
      "with the connection it was answered with",
      REQ.waiting(p, "concept") == [] and [x["key"] for x in w5] == ["M03:Q01"] and REQ.waiting(p, "cad", "M03") == [] and REQ.waiting(p, "cad", "M01") == []
      and "- M03:Q01: M03 asks of M05, connection W09 (the concept answered it with connection W09): a second 5/2 valve" in b5
      and "a route of `work/trace.json` whose `connection` is the connection the concept answered it with" in b5
      and "Where this module already draws what a request asks, change nothing for it" in b5, b5)

write(cad=["M05"])
r = state()[0]
out = [{"id": "S01", "check": "connection_ends", "status": "pass", "connection": "W09", "modules": ["M05", "M03"]}]
REQ.checks(p, design, doc, out)
fails = [{"id": "S01", "check": "connection_ends", "status": "pass", "connection": "W09"}, {"id": "S02", "check": "connection_kind", "status": "fail", "connection": "W09"}]
check("the concept, the asked module and the asking module have followed: ready; closed when the check of that connection passes with the CADs together",
      r["status"] == "ready" and out[-1]["status"] == "pass" and state(fails)[0]["status"] == "ready" and len(REQ.todos(p)) == 1
      and state(out[:1])[0]["status"] == "closed" and state()[0]["status"] == "closed", (r, out[-1]))
check("a module no request names keeps what it has: its CAD and its record are as they were, and no todo names it",
      RI.sha256(p / "modules" / "M01_x" / "opus" / "M01_revised.step") == m01 and REQ.todos(p) == [] and all("M01" not in str(x.get("modules")) for x in out[1:]))

traces["M03"]["requests"] = [Q, {"id": "Q02", "of": "M01", "connection": None, "what": "a 24 V outlet for the door switch", "why": "the switch is new"},
                             {"id": "Q03", "of": "M77", "what": "something"}, {"id": "Q04", "of": "M05", "connection": "W99", "what": "x"}]
write()
rows = {x["key"]: x for x in state(out[:1])}
check("a request without a connection is open until a new connection joins the two modules; a request that names no module or no connection of the "
      "design is said to be unreadable, and stays open", rows["M03:Q02"]["status"] == "open" and "no new connection between M03 and M01" in rows["M03:Q02"]["reason"]
      and "cannot be read" in rows["M03:Q03"]["reason"] and "no connection W99" in rows["M03:Q04"]["reason"] and rows["M03:Q01"]["status"] == "closed", rows)
design["connections"].append({"id": "W17", "kind": "power", "from": {"module": "M01", "port": "X3"}, "to": {"module": "M03", "port": "door switch"}})
traces["M03"]["routes"].append({"connection": "W17", "kind": "power"})
write()
half = {x["key"]: x for x in state()}["M03:Q02"]
traces["M01"]["routes"].append({"connection": "W17", "kind": "power"})
write(cad=["M01"])
full = {x["key"]: x for x in state()}["M03:Q02"]
check("the new connection is found as its answer; with the asking module alone it is open, with both it is ready",
      half["answer"] == "W17" and half["status"] == "open" and "M01 has not followed" in half["reason"] and full["status"] == "ready", (half, full))
traces["M03"]["requests"][1]["connection"] = "W17"
write()
named = {x["key"]: x for x in state()}["M03:Q02"]
check("the asking module that writes the connection it was answered with into its request does not ask anew",
      named["status"] == "ready" and named["answered"] == full["answered"] and named["seen"] == full["seen"], named)
traces["M03"]["requests"] = [Q]
write()
rows = {x["key"]: x for x in state()}
check("a request that left its record is withdrawn and stays in the ledger; a closed one stays closed between two runs of the system",
      rows["M03:Q02"]["status"] == "withdrawn" and rows["M03:Q03"]["status"] == "withdrawn" and rows["M03:Q01"]["status"] == "closed", rows)
write(cad=["M05"])
again = state()[0]
check("a closed request whose module changed again is not closed any more until the system has looked at the connection again",
      again["status"] == "ready" and state(out[:1])[0]["status"] == "closed", again)
led = RI.read_json(p / REQ.FILE)
RI.write_json(p / REQ.FILE, {**led, "requests": [{**led["requests"][0], "status": "open", "now": {"concept": True, "of": True, "from": False, "of_changed": True}},
                                                 {**led["requests"][0], "key": "M03:Q09", "status": "open", "now": None}]})
t2 = REQ.todos(p)
check("the todo of an answered request names the module that has not followed (the one asked first, then the one that asked), and the request waits for that "
      "module; a request that cannot be read waits for no session",
      t2[0]["stage"] == "cad" and t2[0]["module"] == "M03" and [x["key"] for x in REQ.waiting(p, "cad", "M03")] == ["M03:Q01"]
      and REQ.waiting(p, "cad", "M05") == [] and REQ.waiting(p, "concept") == [], t2)

(p / REQ.FILE).unlink()
traces["M03"]["requests"] = [{"id": "Q05", "of": "M01", "connection": None, "what": "keep 34 mm clear for the fingers", "why": "the fingers are 20 mm wide"}]
design["modules"] = [{"id": "M01", "requires": [{"id": "M01-R01", "text": "32 mm clear for the fingers", "from": ["R01"]}]}, {"id": "M03"}]
write()
s0 = state([])[0]
led = RI.read_json(p / REQ.FILE)
led["requests"][0]["seen"]["cad"]["M01"] = None
RI.write_json(p / REQ.FILE, led)
first_ = state([])[0]
check("the first CAD of the asked module, made after the request, is no change of it", first_["now"]["of_changed"] is False and "on its own" not in first_["reason"], first_)
b_ = REQ.brief(REQ.waiting(p, "concept"), "concept")
design["modules"][0]["requires"][0].update(text="34 mm clear for the fingers", **{"from": ["R01", "M03:Q05"]})
write()
s1 = state([])[0]
w1, b1 = REQ.waiting(p, "cad", "M01"), REQ.brief(REQ.waiting(p, "cad", "M01"), "cad")
write(cad=["M01"])
out = []
REQ.checks(p, design, doc, out)
s2 = RI.read_json(p / REQ.FILE)["requests"][0]
s3 = state()[0]
check("a request that is not about a line is answered in what the asked module requires, without a connection: it is open until such an entry names it, waits "
      "for the asked module alone, and is closed once that module changed its CAD",
      s0["status"] == "open" and "no requirement for M01 linked to this request" in s0["reason"] and "add no connection" in b_
      and s1["answer"] == "M01" and s1["now"] == {"concept": True, "of": False, "from": True, "of_changed": False} and len(w1) == 1
      and REQ.waiting(p, "cad", "M03") == [] and "(the concept answered it with what this module requires): keep 34 mm clear" in b1
      and s2["status"] == "closed" and out[-1]["status"] == "pass" and "connection" not in out[-1] and s3["status"] == "closed",
      (s0, s1, s2, s3["status"], b1))

(p / REQ.FILE).unlink()
traces["M03"]["requests"] = [{"id": "Q06", "of": "M02", "connection": None, "what": "come 20 mm higher over the hood", "why": "the lid stands there"}]
design["modules"].append({"id": "M02", "needs_cad": False, "asset": {"robot": "r1"}})
write()
a0, wa = state([])[0], REQ.waiting(p, "concept")
design["modules"][-1]["requires"] = [{"id": "M02-R01", "text": "20 mm higher over the hood", "from": ["M03:Q06"]}]
write()
a1 = state([])[0]
check("what a module asks of one that has no CAD (a robot arm) can be read, waits for the concept, and is closed by its answer",
      a0["status"] == "open" and "cannot be read" not in a0["reason"] and [x["key"] for x in wa] == ["M03:Q06"] and a1["status"] == "closed"
      and a1["reason"] == "the concept addressed the request" and state()[0]["status"] == "closed", (a0, a1))

(p / REQ.FILE).unlink()
design["connections"] = [W09]
traces["M03"]["requests"], traces["M03"]["routes"] = [Q], []
write()
state([])
W09["note"] = "two valves"
write()
b0 = state([])[0]
traces["M03"].update(requests=[{**Q, "what": "a second 5/2 valve and two more 4 mm tubes, as W09 now gives them"}], routes=[{"connection": "W09", "kind": "air"}])
write(cad=["M03", "M05"])
b1 = state(out_ := [{"id": "S01", "check": "connection_ends", "status": "pass", "connection": "W09"}])[0]
traces["M03"]["requests"] = [{**Q, "what": "a third valve"}]
write()
b2 = state(out_)[0]
check("an open request that is put in other words keeps its answer, so asking and answering ends; a closed one with other words asks anew",
      b0["now"]["concept"] and b0["status"] == "open" and b1["status"] == "closed" and b1["seen"] == b0["seen"] and "as W09 now gives them" in b1["what"]
      and b2["status"] == "open" and not b2["now"]["concept"], (b0, b1, b2))

print(f"\n{sum(ok)}/{len(ok)} passed   (fixture: {TMP})")
sys.exit(0 if all(ok) else 1)
