"""The rows of the wiring and safety page (flow/wiring.py): python flow/tests/test_wiring.py"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wiring as W  # noqa: E402

TMP, ok = Path(tempfile.mkdtemp(prefix="shape_wiring_test_")), []


def check(what, good, got=None):
    ok.append(bool(good))
    print(("PASS " if good else "FAIL ") + what + ("" if good else f"  [{got}]"))


def put(f: Path, data):
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data), encoding="utf-8")


def module(mid, x, **more):
    return {"id": mid, "needs_cad": True, "size_m": [0.4, 0.4, 0.3], "place": {"x": x, "y": 0.5, "yaw_deg": 0},
            "components": [{"id": "C01", "name": "Emergency-stop button"}], "safety": ["a pinch point"], **more}


def wire(wid, a, b, kind="power"):
    return {"id": wid, "kind": kind, "from": {"module": a, "port": "out"}, "to": {"module": b, "port": "in"}}


def route(rid, wid, end):
    return {"id": rid, "connection": wid, "kind": "power", "part": f"P-{rid}", "path_mm": [[0, 0, 0], [end, 0, 0]], "diameter_mm": 6, "moving": False}


p = TMP / "p"
design = {"modules": [module("M01", 0.5), module("M02", 1.5)], "connections": [wire("W01", "M01", "M02"), wire("W02", "M02", "M01", "signal"), wire("W03", "M01", "M02", "air")]}
put(p / "project.json", {"model": "opus", "modules": [{"id": m, "folder": f"modules/{m}"} for m in ("M01", "M02")]})
check("a project without a concept has no rows", W.rows(p) is None)
put(p / "concept" / "design.json", design)
r = W.rows(p)
check("before the CAD a line has the length of the plan and says it is an estimate", [(x["status"], x["basis"], x["length_m"]) for x in r["lines"]] == [("plan", "estimate", 1.0)] * 3, r["lines"])
check("a design that says nothing about the four safeguards has a row for each, marked as not recorded",
      [(g["kind"], g["state"]) for g in r["safeguards"]] == [(k, "unrecorded") for k in W.KINDS] and not r["recorded"], r["safeguards"])

work = {m: p / "modules" / m / "opus" / "work" for m in ("M01", "M02")}
clean = {k: [] for k in W.FAULTS}
trace = {"parts": [{"id": "P1", "component": "C01"}], "routes": [route("R1", "W01", 700), route("R2", "W02", 300)],
         "safety": [{"note": "M01-N1", "parts": ["P1"], "how": "a cover"}]}
put(work["M01"] / "trace.json", trace)
put(work["M01"] / "cad_check.json", clean)
r = W.rows(p)
check("with the CAD of one end only a line stays open and names the module that is missing", r["lines"][0]["status"] == "unknown" and "M02" in r["lines"][0]["reason"], r["lines"][0])
put(work["M02"] / "trace.json", {"parts": [{"id": "P1"}], "routes": [route("R1", "W01", 500), route("R2", "W02", 100)]})
put(work["M02"] / "cad_check.json", {**clean, "lines_in_the_air": [{"route": "R2"}]})
r = W.rows(p)
one, two, three = r["lines"]
check("drawn in both modules the length is the sum of what was drawn", one["status"] == "pass" and one["length_m"] == 1.2 and one["basis"] == "drawn" and one["diameter_mm"] == 6, one)
check("a stretch that hangs in the air makes the line one to fix, by the name of the module", two["status"] == "fail" and two["reason"].startswith("M02:") and two["redo"] == ["M02"], two)
check("a line no CAD draws is one to fix", three["status"] == "fail" and "M01, M02" in three["reason"] and three["redo"] == ["M01", "M02"] and not one["redo"], three)
check("a safety note the CAD answers names its parts, one it does not answer says so",
      [n["state"] for n in r["notes"]] == ["designed", "unanswered"] and r["notes"][0]["parts"] == {"M01": ["P1"]}
      and [n["redo"] for n in r["notes"]] == [[], ["M02"]], r["notes"])

design["safeguards"] = [{"id": "G01", "kind": "stop", "state": "designed", "text": "a button", "components": [{"module": "M01", "id": "C01"}]},
                        {"id": "G02", "kind": "guard", "state": "designed", "text": "a fence", "components": [{"module": "M02", "id": "C01"}]},
                        {"id": "G03", "kind": "electrical", "state": "designed", "text": "an earth line", "connections": ["W02"]}]
put(p / "concept" / "design.json", design)
r = W.rows(p)
by = {g["kind"]: g for g in r["safeguards"]}
check("a safeguard whose part is in the CAD holds; one whose part is not drawn or whose line has a fault does not",
      [by[k]["state"] for k in W.KINDS] == ["designed", "missing", "unrecorded", "missing"] and by["stop"]["parts"] == {"M01": ["P1"]}
      and [by[k]["redo"] for k in W.KINDS] == [[], ["M02"], [], ["M02"]], by)

put(p / "concept" / "looked.json", {x["id"]: {"sign": x["sign"]} for x in (r["lines"][0], by["stop"])})
r = W.rows(p)
check("a tick of the person shows on its row and on no other", [x["id"] for k in ("lines", "safeguards", "notes") for x in r[k] if x["looked"]] == ["W01", "stop"])
trace["routes"][0]["path_mm"][1][0] = 900
put(work["M01"] / "trace.json", trace)
r = W.rows(p)
check("a tick falls when the row says something else than when it was made", not r["lines"][0]["looked"] and r["safeguards"][0]["looked"], r["lines"][0])

shutil.rmtree(TMP, ignore_errors=True)
print(json.dumps({"passed": sum(ok), "total": len(ok)}))
sys.exit(0 if all(ok) else 1)
