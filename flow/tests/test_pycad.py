import os as _os; _os.environ.setdefault("SHAPE_REVIEW", "off"); _os.environ.setdefault("SHAPE_KEPT", "off")
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import aflow as AF  # noqa: E402
import run as FLOW  # noqa: E402
import run_interview as RI  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="cadtwin_pycad_test_")).resolve()
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


class NoCap:
    def __init__(self, gb):
        pass

    def assign_self(self):
        pass

    def report(self):
        return {}


def fake_mcp(md, code, *args):
    if code == AF.INVENTORY:
        out = Path(args[1])
        out.mkdir(parents=True, exist_ok=True)
        RI.write_json(out / "inventory.json", {"source": {"sha256": RI.sha256(Path(args[0]))}, "occurrences": []})
    elif code == AF.VIEW:
        RI.write_json(Path(args[1]), {"view": True, "up": args[2]})
    return {"ok": True}


def fake_build(md, contract, out, label, log, extras=None):
    (out / "contract" / "review").mkdir(parents=True)
    (out / "contract" / "review" / "review.html").write_text(json.dumps(extras or {}))
    return {"ok": True, "package_written": True, "checks_failed": [], "label": label}


def main(root, *args, model="gpt"):
    sys.stdin = io.StringIO()
    sys.argv = ["run_interview.py", *args, "--model", model, "--root", str(root)]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            rc = RI.main()
        except SystemExit as e:
            rc = e.code
    return rc, buf.getvalue()


REAL_MCP = AF.mcp
RI.CODE = TOOL.parent / "3_sim"
RI.LOCKS, RI.PAUSE = TMP / "locks", TMP / "PAUSE.json"
RI.USAGE, RI.USAGE_SEEN = TMP / "USAGE.json", TMP / "usage_seen.json"
RI.FORBIDDEN_PLACES, RI.FORBIDDEN_WORDS = [], []
RI.AGENT_ENV = TMP / "no_such_env"
RI.MemCap, RI.below_normal, RI.wait_free = NoCap, (lambda: None), (lambda log: 99.0)
RI.build, AF.mcp = fake_build, fake_mcp
AF.part_meshes = lambda md, R: None
AF.geometry_check = lambda md: RI.write_json(md / "work" / "cad_check.json", {"problems": []})
N = iter(range(10 ** 6))
AF.stamp = lambda: f"t{next(N):06d}"

HEAD = 'import sys\nsys.path.insert(0, "tools")\nfrom cadkit import Module, box, cylinder, hole, tube\n'
V1 = HEAD + '''m = Module("P01_plate")
m.add("Base plate", box(200, 100, 10))
m.add("Post", cylinder(12, 60, (20, 20, 10)))
m.add("Cable W01", tube([(10, 90, 12), (10, 90, 40), (150, 90, 40)], 6, bend_r=12))
m.save("P01_plate_revised.step")
'''
V2 = HEAD + '''m = Module("P01_plate")
m.add("Base plate", hole(box(200, 100, 10), 8, (100, 50, 10)))   # the person asked for a hole
m.add("Guide post", cylinder(12, 60, (20, 20, 10)))              # the same part with another name
m.add("Cable W01", tube([(10, 90, 12), (10, 90, 40), (150, 90, 40)], 6, bend_r=12))
m.add("Stop block", box(20, 20, 15, (160, 40, 10)))
m.save("P01_plate_revised.step")
'''
V2_OWN = V2 + '''import json, os, pathlib
if os.environ.get("CADKIT_DIR"):
    f = pathlib.Path(os.environ["CADKIT_DIR"]) / "cad_parts.json"
    x = json.loads(f.read_text(encoding="utf-8"))
    x["parts"][0]["placed"] = "0" * len(x["parts"][0]["placed"])
    f.write_text(json.dumps(x), encoding="utf-8")
'''
MODE, SEEN = {}, []


def runs(md, code=None):
    f = md / "work" / "cad" / "build.py"
    f.parent.mkdir(parents=True, exist_ok=True)
    if code is not None:
        f.write_text(code, encoding="utf-8")
    return subprocess.run([str(RI.PY), str(f)], cwd=md, capture_output=True, text=True)


def session(md, mid, model, rnd, prompt, sid, resume, log, tag=None, prev_tag=None):
    SEEN.append((tag, prompt))
    W = md / "work"
    if tag == "round0":
        how = MODE.get("round0", "code")
        if how == "no code":
            runs(md, V1)
            (W / "cad" / "build.py").unlink()
        elif how == "breaks":
            runs(md, V1)
            (W / "cad" / "build.py").write_text(V1 + "raise SystemExit('a file the session deleted is missing')\n", encoding="utf-8")
        else:
            runs(md, V1)
        (md / "revised_log.txt").write_text("plate, post, cable\n")
        RI.write_json(W / "cad_revisions.json", {"up_axis": "+Z", "changes": [{"name": "plate", "change": "added", "parts": ["Base plate"], "note": "s1"}]})
        (md / "round0" / "READY").write_text("")
    elif tag.startswith("chat0"):
        if MODE.get("chat0") == "own list":
            runs(md, V2_OWN)
        elif MODE.get("chat0") == "other step":
            runs(md, V2)
            (W / "cad" / "build.py").write_text(V1, encoding="utf-8")
        else:
            runs(md, V2)
    (md / "logs" / f"{tag}_last_message.txt").write_text("done", encoding="utf-8")
    meta = {"tag": tag, "session_id": "thread-1", "problems": []}
    RI.write_json(md / "logs" / f"{tag}_run.json", meta)
    return meta


def text_module(root, name):
    mdir = root / name
    (mdir / "text").mkdir(parents=True)
    (mdir / "text" / RI.TEXT_FILE).write_text("A plate with a post and a cable.\n", encoding="utf-8")
    RI.write_json(mdir / "module.json", {"create_from": "text"})
    return mdir


RI.run_session = session

root = TMP / "made"
(root / "reference_r0").mkdir(parents=True)
(root / "reference_r0" / "README.md").write_text("notes\n", encoding="utf-8")
mdir = text_module(root, "P01_plate")
md = mdir / "gpt"
rc, out = main(root, "P01", "--prepare")
p0 = SEEN[0][1]
check("round 0 prompt: the CAD is code written with tools/cadkit.py, and the tool runs it again", "`work/cad/build.py`" in p0
      and "`tools/cadkit.py`" in p0 and "The tool runs the file again after you" in p0 and "{CAD" not in p0 and "MCP server `{" not in p0)
parts = RI.read_json(md / "work" / AF.CAD_PARTS)
idn = RI.read_json(md / "work" / AF.CAD_IDENTITY)
check("round 0 is accepted when the tool makes the same CAD from the code", AF.state(md) == "chat0" and (md / "logs" / "round0_build.log").exists()
      and [x["name"] for x in parts["parts"]] == ["Base plate", "Post", "Cable W01"] and parts["step_sha256"] == RI.sha256(RI.revised_path(md))[:12]
      and idn["code"] is True and not idn["code_step_taken"] and idn["added"] == ["Base plate", "Post", "Cable W01"] and idn["from"] is None, (AF.state(md), out[-600:]))
check("the time the code took is kept: making the parts, saving, measuring, the whole run", set(parts["seconds"]) == {"parts", "save", "measure", "run"}
      and parts["seconds"]["run"] >= parts["seconds"]["parts"], parts.get("seconds"))
check("the session's folder has cadkit as the flow has it; the tool left no folder of its own run", (md / "tools" / "cadkit.py").read_bytes() == AF.CADKIT.read_bytes()
      and not list((md / "work" / "tmp").glob("build_*")))
v1 = RI.sha256(RI.revised_path(md))
rc, out = main(root, "P01", "--reply", "a hole in the middle of the plate, and a stop block")
idn = RI.read_json(md / "work" / AF.CAD_IDENTITY)
hist = [json.loads(x) for x in (md / "logs" / "cad_identity.jsonl").read_text(encoding="utf-8").splitlines()]
check("a change: the tool makes the CAD again from the changed code and says which part is which",
      RI.sha256(RI.revised_path(md)) != v1 and idn["from"] == v1[:12] and idn["to"] == RI.sha256(RI.revised_path(md))[:12]
      and idn["same"] == ["Cable W01"] and idn["changed"] == ["Base plate"] and idn["renamed"] == [{"from": "Post", "to": "Guide post", "by": "place and solid"}]
      and idn["added"] == ["Stop block"] and idn["removed"] == [] and len(hist) == 2 and "loads `work/cad/base.step`" not in SEEN[-1][1], idn)
check("the chat keeps what became of the code", AF.chat_rows(md, "0")[-1].get("cad_code") == "made again by the tool" and AF.chat_rows(md, "0")[-1].get("page_rebuilt"))
check("the names a part had: followed from the CAD the model was made on", AF.renames_since(md, v1) == {"Post": "Guide post"}
      and AF.renames_since(md, RI.sha256(RI.revised_path(md))) == {} and AF.renames_since(md, "no such version") == {})
MODE["chat0"] = "own list"
rc, out = main(root, "P01", "--reply", "leave it as it is")
idn = RI.read_json(md / "work" / AF.CAD_IDENTITY)
check("the STEP of the session and the STEP of the code are compared as a reader finds them in the files, not by the list the code keeps: "
      "the same CAD is not taken for another one", idn["code"] is True and idn["code_step_taken"] is False
      and len(idn["same"]) == 4 and not idn["changed"], idn)
MODE["chat0"] = "other step"
v2 = RI.sha256(RI.revised_path(md))
runs(md, V1)
rc, out = main(root, "P01", "--reply", "take the hole out again")
idn = RI.read_json(md / "work" / AF.CAD_IDENTITY)
check("a session that leaves another STEP than its code makes: the STEP of the code is taken, and it is said",
      idn["code"] is True and idn["code_step_taken"] is True and [x["name"] for x in RI.read_json(md / "work" / AF.CAD_PARTS)["parts"]] == ["Base plate", "Post", "Cable W01"]
      and "is not what work\\cad\\build.py makes" in (md / "logs" / "run.log").read_text(encoding="utf-8"), idn)
MODE.pop("chat0")

for how, word in (("no code", "is missing: the CAD was not written as code"), ("breaks", "does not make the STEP when the tool runs it")):
    MODE["round0"] = how
    r2 = TMP / f"made_{how.replace(' ', '_')}"
    (r2 / "reference_r0").mkdir(parents=True)
    m2 = text_module(r2, "P01_plate") / "gpt"
    rc, out = main(r2, "P01", "--prepare")
    check(f"round 0 is not accepted when the code {word.split(':')[0]}", AF.state(m2) != "chat0" and word in out and list((m2 / "round0").glob("READY_rejected_*")), out[-400:])
MODE.pop("round0")

given = TMP / "given" / "G01_rack" / "gpt"
(given / "logs").mkdir(parents=True)
(given / "work").mkdir()
src = given / "G01_rack.step"
runs(TMP / "src", V1.replace("P01_plate_revised.step", "x.step").replace('sys.path.insert(0, "tools")', f"sys.path.insert(0, {str(AF.CADKIT.parent)!r})"))
src.write_bytes((TMP / "src" / "x.step").read_bytes())
RI.write_json(given / "logs" / "session.json", {"step": str(src), "harness": "claude", "revision_mode": {}})
check("a CAD given as a file: only the sessions that can fix a part may change it", not RI.cad_edit(given, "prep1") and RI.cad_edit(given, "chat2_1"))
AF.cad_ready(given)
before = RI.read_json(given / "work" / AF.CAD_BEFORE)
words = AF.cad_words(given, "chat2_1")
check("before the session: cadkit, a copy of the CAD for the code to load, the list of its parts; the prompt says how",
      (given / "tools" / "cadkit.py").exists() and (given / AF.BASE_STEP).read_bytes() == src.read_bytes()
      and [x["name"] for x in before["parts"]] == ["Base plate", "Post", "Cable W01"] and "loads `work/cad/base.step`" in words["{CAD_FIX}"]
      and "`work/cad/build.py`" in words["{CAD_FIX}"] and "`G01_rack_revised.step`" in words["{CAD_FIX}"] and "cut it with Python" in words["{SPLIT_HOW}"])
LOAD = HEAD + '''m = Module("G01_rack")
m.load("work/cad/base.step")
m.change("Base plate", lambda s: hole(s, 8, (100, 50, 10)))
m.move("Post", x=5)
m.add("Stop block", box(20, 20, 15, (160, 40, 10)))
m.save("G01_rack_revised.step")
'''
runs(given, LOAD)
got = AF.cad_built(given, "chat2_1", RI.Log(given))
idn = RI.read_json(given / "work" / AF.CAD_IDENTITY)
check("the code loads the file, changes parts and adds one: every part that stays keeps its name",
      got is True and idn["changed"] == ["Base plate"] and idn["moved"] == ["Post"] and idn["same"] == ["Cable W01"] and idn["added"] == ["Stop block"]
      and idn["renamed"] == idn["removed"] == [] and (given / AF.BASE_STEP).read_bytes() == src.read_bytes(), idn)
AF.cad_ready(given)
check("the next session starts from the code: the copy of the file is left as it was, the list before is the CAD as it is now",
      (given / AF.BASE_STEP).read_bytes() == src.read_bytes() and len(RI.read_json(given / "work" / AF.CAD_BEFORE)["parts"]) == 4
      and AF.cad_words(given, "chat2_1")["{CAD_BASE}"] == "")
plain = TMP / "given" / "G02_plain" / "gpt"
(plain / "logs").mkdir(parents=True)
(plain / "work").mkdir()
(plain / "G02_plain.step").write_bytes(src.read_bytes())
RI.write_json(plain / "logs" / "session.json", {"step": str(plain / "G02_plain.step"), "harness": "claude", "revision_mode": {}})
check("a CAD nobody changed has no code and needs none", AF.cad_built(plain, "chat2_1", RI.Log(plain)) is None)
real_code, came = (given / AF.BUILD).read_text(encoding="utf-8"), RI.read_json(given / "work" / AF.CAD_BEFORE)
SAYS = ('import json, os, shutil\nout = os.environ["CADKIT_DIR"]\nshutil.copy(os.environ["CADKIT_OWN_STEP"], os.path.join(out, "G01_rack_revised.step"))\n'
        'json.dump({"parts": [], "problems": %r}, open(os.path.join(out, "cad_parts.json"), "w"))\n')


def built_with(problems, bad_before=("Post",)):
    RI.write_json(given / "work" / AF.CAD_BEFORE, {**came, "parts": [{**p, "valid": p["name"] not in bad_before} for p in came["parts"]]})
    (given / AF.BUILD).write_text(SAYS % (problems,), encoding="utf-8")
    return AF.cad_built(given, "chat2_2", RI.Log(given))


kept, worse, strict = built_with(["Post: the solid is not valid"]), built_with(["Post: the solid is not valid", "Stop block: no solid"]), built_with(["Post: the solid is not valid"], ())
(given / AF.BUILD).write_text(real_code, encoding="utf-8")
RI.write_json(given / "work" / AF.CAD_BEFORE, came)
said = (given / "logs" / "run.log").read_text(encoding="utf-8")
check("code that keeps a part as unusable as the CAD had it before the session makes the CAD (it is said, and does not hold the round back); a part the code "
      "makes unusable, or one that was sound before, does not",
      kept is True and worse is False and strict is False and "1 parts were unusable in the CAD before this session and are as they came (Post: the solid is not valid)" in said
      and "with 1 parts that cannot be used (Stop block: no solid)" in said and "with 1 parts that cannot be used (Post: the solid is not valid)" in said
      and AF.kit().problems_of([{"name": "a", "solids": 1, "volume_mm3": 5.0, "valid": True}, {"name": "b", "solids": 0, "volume_mm3": 0.0, "valid": True},
                                {"name": "c", "solids": 2, "volume_mm3": 9.0, "valid": False}]) == ["b: no solid", "c: the solid is not valid"],
      (kept, worse, strict, said[-600:]))

AF.mcp = REAL_MCP
contract = TMP / "contract.json"
RI.write_json(contract, {"schema": "rigid_contract.v2", "bodies": [{"name": "post", "select": [{"name": "Post"}, {"name": "Base plate"}]}],
                         "excluded": [{"select": [{"name": "Cable W01"}]}], "joints": [{"name": "Post"}],
                         "flexible": [{"name": "lead", "parts": [{"name": "Lead W02"}]}]})
res = AF.mcp(md, AF.RENAME, contract, json.dumps({"Post": "Guide post", "Lead W02": "Lead"}))
doc = RI.read_json(contract)
check("selectors of the model take the new name of a part; nothing else that happens to carry the name does",
      res.get("ok") is True and res.get("renamed") == 2 and doc["flexible"] == [{"name": "lead", "parts": [{"name": "Lead"}]}] and doc["bodies"][0]["select"] == [{"name": "Guide post"}, {"name": "Base plate"}]
      and doc["joints"] == [{"name": "Post"}] and doc["bodies"][0]["name"] == "post", (res, doc))
row_ = lambda i, *path: {"occurrence_id": f"occ:{i}", "name": path[-1], "names_path": ["Unit", *path]}  # noqa: E731
for f_, rows_ in {"old": [row_(1, "Plate"), row_(2, "Post"), row_(3, "Pin"), row_(4, "Pin")],
                  "new": [row_(1, "Plate"), row_(2, "Cover"), row_(3, "Guide post"), row_(4, "Pin"), row_(5, "Pin")]}.items():
    RI.write_json(TMP / f"{f_}_inv.json", {"occurrences": rows_})
by_number = {"schema": "rigid_contract.v2", "bodies": [{"name": "slide", "select": [{"id": "occ:2"}, {"id": "occ:4"}]}, {"name": "base", "select": [{"id": "occ:1"}]}],
             "joints": [{"name": "travel", "driver": "occ:3"}], "collision": {"omit_select": [{"id": "occ:2"}]}}
RI.write_json(contract, by_number)
res = AF.mcp(md, AF.RENAME, contract, json.dumps({"Post": "Guide post"}), TMP / "old_inv.json", TMP / "new_inv.json")
doc = RI.read_json(contract)
RI.write_json(contract, {**by_number, "joints": [{"name": "travel", "driver": "occ:9"}]})
gone = AF.mcp(md, AF.RENAME, contract, json.dumps({}), TMP / "old_inv.json", TMP / "new_inv.json")
check("a part the model names by its number in the CAD is the same part after a fix that put another one before it, also under a new name and among equal names; "
      "a part that is not found again is named and the model stays as it was",
      res.get("ok") is True and res.get("lost") == [] and [[s["id"] for s in b["select"]] for b in doc["bodies"]] == [["occ:3", "occ:5"], ["occ:1"]]
      and doc["joints"][0]["driver"] == "occ:4" and doc["collision"]["omit_select"] == [{"id": "occ:3"}]
      and gone.get("lost") == ["Post", "occ:9"] and RI.read_json(contract)["bodies"] == by_number["bodies"], (res, doc, gone))
names_ = ["Frame", "Upper nest", "Upper ear", "Lower nest", "Lower ear"]
inv_ = {"source": {"sha256": "s"}, "occurrences": [{"occurrence_id": f"o{i}", "parent_id": None, "name": n, "is_assembly": False, "error": None, "world_matrix": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], "bbox_world_m": {"min": [i, 0, 0], "max": [i + 1, 1, 1]}}
                                                   for i, n in enumerate(names_)]}
slide_ = lambda name, body: {"name": name, "type": "prismatic", "parent": "base", "child": body, "axis": [0, 1, 0], "evidence": [{"kind": "document", "ref": name}]}  # noqa: E731
RI.write_json(contract, {"schema": "rigid_contract.v2", "step_sha256": "s", "default_body": "base", "bodies": [
    {"name": "base", "select": [{"name": "Frame"}]}, {"name": "upper", "select": [{"name": "Upper nest"}, {"name": "Upper ear"}]},
    {"name": "lower", "select": [{"name": "Lower nest"}, {"name": "Lower ear"}]}], "joints": [slide_("shelf", "upper"), slide_("second", "lower")]})
RI.write_json(TMP / "inventory.json", inv_)
move_ = lambda name, *parts: {"name": name, "type": "prismatic", "parts": list(parts)}  # noqa: E731
called = [(g_ := AF.mcp(md, AF.CALLED, contract, TMP / "inventory.json", json.dumps(m))).get("names", g_) for m in (
    [move_("lower_shelf", "Lower nest", "Lower ear"), move_("upper_shelf", "Upper nest", "Upper ear"), move_("door", "Frame")],
    [move_("lower_shelf", "Lower nest", "Lower ear"), move_("upper_shelf", "Upper nest", "Upper ear")])]
refs = [[e["ref"] for e in j["evidence"]] for j in RI.read_json(contract)["joints"]]
check("a motion with another name in the record of the fixed CAD is the joint that moves the same parts; one that moves the parts of no joint stays without",
      called == [{"second": "lower_shelf", "shelf": "upper_shelf"}, {}] and refs == [["shelf", "upper_shelf"], ["second", "lower_shelf"]], (called, refs))
AF.mcp = fake_mcp

proj = TMP / "project"
(proj / "modules").mkdir(parents=True)
for i in range(1, 6):
    (proj / "modules" / f"M0{i}_m{i}").mkdir()
RI.write_json(proj / "project.json", {"schema": "cadtwin.project.v3", "model": "gpt"})
child = TMP / "child.py"
child.write_text('''import json, sys, time
from pathlib import Path
p, cmd, mid, lane = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[sys.argv.index("--lane") + 1]
plan = json.loads((p / "plan.json").read_text())
t0 = time.time()
time.sleep(plan.get(mid, {}).get("seconds", 1.5))
(p / f"ran_{mid}.json").write_text(json.dumps({"module": mid, "lane": lane, "start": t0, "end": time.time(), "args": sys.argv[4:], "tmp": __import__("os").environ.get("TMP")}))
print("module", mid, "on lane", lane)
sys.exit(plan.get(mid, {}).get("rc", 0))
''', encoding="utf-8")
FLOW.CHILD, FLOW.PARALLEL, FLOW.SIDE_POLL_S = [sys.executable, str(child)], 2, 0.05
FLOW.module_state = lambda mdir, model: "chat0"
mods = sorted((proj / "modules").iterdir())


def side(plan, **opts):
    RI.write_json(proj / "plan.json", plan)
    for old in proj.glob("ran_*.json"):
        old.unlink()
    a = types.SimpleNamespace(**{"child": False, "serial": False, "confirm": False, "reply": None, "fix": None, "set": None, "note": None,
                                 "proceed": False, "submit": False, "retry": False, "restart": False, "rebuild": False, "by": None, **opts})
    buf, t0 = io.StringIO(), time.time()
    with contextlib.redirect_stdout(buf):
        rc = FLOW.fan_out(proj, a, "cad", mods)
    rows = sorted((json.loads(x.read_text()) for x in proj.glob("ran_*.json")), key=lambda r: r["end"])
    return rc, rows, buf.getvalue(), time.time() - t0


def together(rows=None):
    rec = RI.read_json(sorted((proj / "logs").glob("cad_parallel_*.json"))[-1])["modules"]
    marks = sorted([(r["from_s"], 1) for r in rec.values()] + [(r["to_s"], -1) for r in rec.values()], key=lambda m: (m[0], m[1]))
    n = best = 0
    for _, d in marks:
        n += d
        best = max(best, n)
    return best


rc, rows, said, took = side({})
check("five modules, two at a time: each a process of its own on its own lane, none on a lane another one runs in",
      rc == 0 and sorted(r["module"] for r in rows) == ["M01", "M02", "M03", "M04", "M05"] and together(rows) == 2
      and all(r["args"][:2] == ["--lane", r["lane"]] and "--child" in r["args"] for r in rows)
      and all(a["lane"] != b["lane"] for a in rows for b in rows if a is not b and a["start"] < b["end"] and b["start"] < a["end"]), (rc, rows, said))
own = [x["seconds"] for x in RI.read_json(sorted((proj / "logs").glob("cad_parallel_*.json"))[-1])["modules"].values()]
check("side by side takes less time than one after the other", took < sum(own) * 0.8, (took, own))
check("each module writes its own log; the run is recorded with the time of every module",
      all("module M0" in (proj / "logs" / f"cad_M0{i}.log").read_text(encoding="utf-8") for i in range(1, 6))
      and len(list((proj / "logs").glob("cad_parallel_*.json"))) == 1
      and set(RI.read_json(next((proj / "logs").glob("cad_parallel_*.json")))["modules"]) == {"M01", "M02", "M03", "M04", "M05"}
      and all({"rc", "seconds", "state", "lane", "from_s", "to_s"} <= set(v) for v in RI.read_json(next((proj / "logs").glob("cad_parallel_*.json")))["modules"].values()))
rc, rows, said, took = side({"M02": {"rc": 3}, "M04": {"rc": 1, "seconds": 0.1}}, retry=True, by="tester")
check("a module that fails does not stop the others; the failed ones are named, with the command that runs them again",
      rc == 1 and len(rows) == 5 and "Failed: M02, M04" in said and "cad --retry" in said
      and all("--retry" in r["args"] and r["args"][r["args"].index("--by") + 1] == "tester" for r in rows), said)
FLOW.PARALLEL = 4
rc, rows, said, took = side({})
check("four at a time", rc == 0 and together() == 4, (together(), said))
for name, opts in (("one module", None), ("--serial", {"serial": True}), ("words for one module", {"reply": "bigger"}), ("a module started by this function", {"child": True}),
                   ("a file for one module", {"fix": "f.json"}), ("--confirm", {"confirm": True})):
    if opts is None:
        a = types.SimpleNamespace(child=False, serial=False, confirm=False, reply=None, fix=None, set=None, note=None)
        got = FLOW.fan_out(proj, a, "cad", mods[:1])
    else:
        got = side({}, **opts)[0]
    check(f"not side by side: {name}", got is None, got)
FLOW.PARALLEL = 1
check("not side by side: parallel 1 in paths.json", side({})[0] is None)
held = RI.RunLock("another run", RI.lane(1))
held.take()
FLOW.PARALLEL = 2
rc, rows, said, took = side({})
held.release()
check("a lane another run holds is left alone", rc == 0 and "1" not in {r["lane"] for r in rows} and together(rows) == 2, sorted({r["lane"] for r in rows}))

print(json.dumps({"passed": sum(ok), "total": len(ok)}))
sys.exit(0 if all(ok) else 1)
