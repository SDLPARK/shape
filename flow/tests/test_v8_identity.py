"""Which part is which after a CAD was made again, told by the solids themselves and not by their hashes, without agents
and without a CAD program: a change the hashes do not see (two holes on the other diagonal of a plate), a session that
leaves a STEP its code does not make, a session that changes the code only, the same CAD saved again, names followed
through two changes, equal solids that cannot be told apart, a removed part, and a CAD whose earlier solids are not
there to compare. The fixture is a temporary folder.

    python -I flow/tests/test_v8_identity.py      (from the repository root, no arguments; exit code 0 = all passed)"""
import contextlib
import io
import subprocess
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import aflow as AF  # noqa: E402
import run_interview as RI  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="cadtwin_identity_test_")).resolve()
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
    (out / "contract" / "review" / "review.html").write_text("{}")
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


RI.CODE = RI.CODE_M = TOOL.parent / "3_sim"
RI.LOCKS, RI.PAUSE, RI.ORDER_FILE = TMP / "locks", TMP / "PAUSE.json", TMP / "model_order.json"
RI.USAGE, RI.USAGE_SEEN = TMP / "USAGE.json", TMP / "usage_seen.json"
RI.FORBIDDEN_PLACES, RI.FORBIDDEN_WORDS = [], []
RI.AGENT_ENV = TMP / "no_such_env"
RI.MemCap, RI.below_normal, RI.wait_free = NoCap, (lambda: None), (lambda log: 99.0)
RI.build, AF.mcp = fake_build, fake_mcp
AF.part_meshes = lambda md, R: None
AF.geometry_check = lambda md: RI.write_json(md / "work" / "cad_check.json", {"problems": []})
N = iter(range(10 ** 6))
AF.stamp = lambda: f"t{next(N):06d}"

HEAD = 'import sys\nsys.path.insert(0, "tools")\nfrom cadkit import Module, box, cylinder, hole\nm = Module("P01_plate")\n'
TAIL = 'm.save("P01_plate_revised.step")\n'
HOLES_A = 'm.add("Plate", hole(hole(box(300, 200, 10), 20, (50, 50, 10)), 20, (250, 150, 10)))\n'
HOLES_B = 'm.add("Plate", hole(hole(box(300, 200, 10), 20, (50, 150, 10)), 20, (250, 50, 10)))   # the holes on the other diagonal\n'
PINS = 'm.add("Pin A", cylinder(4, 10, (60, 20, 10)))\nm.add("Pin B", cylinder(4, 10, (80, 20, 10)))\n'


def post(name):
    return f'm.add("{name}", cylinder(12, 60, (20, 20, 10)))\n'


VA = HEAD + HOLES_A + post("Post") + PINS + TAIL
VB = HEAD + HOLES_B + post("Post") + PINS + TAIL
VC = HEAD + HOLES_B + post("Guide post") + PINS + TAIL
VD = HEAD + HOLES_B + post("Stud") + PINS + TAIL
VE = HEAD + HOLES_B + post("Stud") + 'm.add("Dowel 1", cylinder(4, 10, (65, 20, 10)))\nm.add("Dowel 2", cylinder(4, 10, (85, 20, 10)))\n' + TAIL
VF = HEAD + HOLES_B + PINS + TAIL
PLAN = []


def runs(md, code=None, run=True):
    f = md / "work" / "cad" / "build.py"
    f.parent.mkdir(parents=True, exist_ok=True)
    if code is not None:
        f.write_text(code, encoding="utf-8")
    return subprocess.run([str(RI.PY), str(f)], cwd=md, capture_output=True, text=True) if run else None


def session(md, mid, model, rnd, prompt, sid, resume, log, tag=None, prev_tag=None):
    if tag == "round0":
        runs(md, VA)
        (md / "revised_log.txt").write_text("plate, post, pins\n")
        RI.write_json(md / "work" / "cad_revisions.json", {"up_axis": "+Z", "changes": []})
        (md / "round0" / "READY").write_text("")
    elif tag.startswith("chat0"):
        PLAN.pop(0)(md)
    (md / "logs" / f"{tag}_last_message.txt").write_text("done", encoding="utf-8")
    meta = {"tag": tag, "session_id": "thread-1", "problems": []}
    RI.write_json(md / "logs" / f"{tag}_run.json", meta)
    return meta


RI.run_session = session
root = TMP / "made"
(root / "reference_r0").mkdir(parents=True)
(root / "reference_r0" / "README.md").write_text("notes\n", encoding="utf-8")
mdir = root / "P01_plate"
(mdir / "text").mkdir(parents=True)
(mdir / "text" / RI.TEXT_FILE).write_text("A plate with two holes, a post and two pins.\n", encoding="utf-8")
RI.write_json(mdir / "module.json", {"create_from": "text"})
md = mdir / "gpt"
W = md / "work"


def said():
    return (md / "logs" / "run.log").read_text(encoding="utf-8")


def idn():
    return RI.read_json(W / AF.CAD_IDENTITY)


def step_sha():
    return RI.sha256(RI.revised_path(md))


rc, out = main(root, "P01", "--prepare")
v1, K = step_sha(), AF.kit()
check("round 0: the CAD is made from its code", AF.state(md) == "chat0" and idn()["code"] is True and idn()["added"] == ["Plate", "Post", "Pin A", "Pin B"], out[-400:])
parts_a = RI.read_json(W / AF.CAD_PARTS)

# ---- a real change the hashes do not see
PLAN.append(lambda md: runs(md, VB))
main(root, "P01", "--reply", "the two holes on the other diagonal")
i, parts_b = idn(), RI.read_json(W / AF.CAD_PARTS)
check("holes on the other diagonal: the lists of parts carry the same hashes for the plate, and the solids say it changed",
      parts_a["parts"][0]["placed"] == parts_b["parts"][0]["placed"] and K.same_parts(parts_a, parts_b)
      and i["changed"] == ["Plate"] and i["same"] == ["Post", "Pin A", "Pin B"] and i["compared"] == "solids" and not i["unsure"] and step_sha() != v1, i)
check("the CAD before the session is kept for that comparison", (W / AF.CAD_BEFORE_STEP).exists() and RI.sha256(W / AF.CAD_BEFORE_STEP) == v1)

# ---- a session that leaves a STEP its code does not make, although the hashes of the two are equal
PLAN.append(lambda md: (runs(md, VA), runs(md, VB, run=False)))
main(root, "P01", "--reply", "leave it")
i = idn()
check("the STEP of the session (holes on one diagonal) is not what its code makes (the other): told by the solids, the STEP of the code is taken",
      i["code"] is True and i["code_step_taken"] is True and "1 parts differ: Plate" in said() and len(i["same"]) == 4 and not i["changed"], i)

# ---- a session that changes the code and leaves the STEP as it was
before = step_sha()
PLAN.append(lambda md: runs(md, VC, run=False))
main(root, "P01", "--reply", "call the post a guide post")
i = idn()
check("the code was changed and not run: the tool runs it, takes its STEP, and the part is followed under its new name",
      step_sha() != before and i["code_step_taken"] is True and i["renamed"] == [{"from": "Post", "to": "Guide post", "by": "place and solid"}]
      and AF.chat_rows(md, "0")[-1].get("cad_code") == "made again by the tool", i)

# ---- names followed through two changes; what changed since a version, under the names of now
PLAN.append(lambda md: runs(md, VD))
main(root, "P01", "--reply", "call it a stud")
t = AF.touched_since(md, v1)
check("a name is followed from change to change (Post, Guide post, Stud) and the name it had on the way is not a name of the first CAD; "
      "the plate is named as changed since the first CAD",
      AF.renames_since(md, v1) == {"Post": "Stud"} and AF.renames_since(md, step_sha()) == {} and t == {"parts": ["Plate"], "open": []}, (AF.renames_since(md, v1), t))
RI.write_json(W / "contract.json", {"step_sha256": v1, "bodies": []})
log = []
took = AF.carry_over(md, lambda *a, **k: log.append(a[0]))
note = RI.read_json(W / AF.CARRIED) if (W / AF.CARRIED).exists() else {}
check("the model of stage 3 is taken over when every part is followed for certain", took is True and any("another name" in x for x in log), (took, log, note))
tr = W / "trace.json"
keep_tr = tr.read_bytes() if tr.exists() else None
RI.write_json(tr, {"explain": {"motions": [], "steps": [{"n": 1, "motion": "slide", "to": 0.01, "to_cad": 10, "operation": "O07"},
                                                        {"n": 2, "motion": "orbit", "to": None, "operation": "O08"}, {"n": 3, "motion": None, "to": None, "operation": None}]}})
RI.write_json(W / "contract.json", {"step_sha256": v1, "bodies": [], "motions": {"steps": [{"joint": "slide", "to": 0.0}]}})
log = []
took = AF.carry_over(md, lambda *a, **k: log.append(a[0]))
RI.write_json(W / "contract.json", {"step_sha256": v1, "bodies": [], "motions": {"steps": [{"joint": "slide", "to": 0.01, "operation": "O07"}]}})
gaps = AF.record_gaps(md)
tr.write_bytes(keep_tr) if keep_tr is not None else tr.unlink()
check("a model whose motion sequence has no step for an operation the record of the fixed CAD now explains is not taken over; "
      "a step without a target (an orbit) or without an operation asks for none, and a model that has the step is not stopped",
      took is False and len(log) == 1 and "step 1: slide in O07" in log[0] and "O08" not in log[0] and gaps == [], (took, log, gaps))

# ---- the same CAD saved again
AF.cad_ready(md)
runs(md)
AF.cad_built(md, "saved_again", lambda *a, **k: None)
i = idn()
check("the same code run again: every part is the same, whatever the file says about itself", i["same"] == ["Plate", "Stud", "Pin A", "Pin B"]
      and not (i["changed"] or i["moved"] or i["renamed"] or i["added"] or i["removed"] or i["unsure"] or i["ambiguous"]) and i["code_step_taken"] is False, i)

# ---- equal solids under other names at other places: not guessed, said, and the model is not taken over by itself
PLAN.append(lambda md: runs(md, VE))
main(root, "P01", "--reply", "dowels instead of the pins, 5 mm further")
i = idn()
log = []
RI.write_json(W / "contract.json", {"step_sha256": v1, "bodies": []})
took = AF.carry_over(md, lambda *a, **k: log.append(a[0]))
check("two equal pins that left and two equal dowels that came: `ambiguous`, not renamed; the tool says it",
      i["renamed"] == [] and i["removed"] == ["Pin A", "Pin B"] and i["added"] == ["Dowel 1", "Dowel 2"]
      and [(x["from"], x["to"]) for x in i["ambiguous"]] == [(["Pin A", "Pin B"], ["Dowel 1", "Dowel 2"])] and "are not followed" in said(), i)
check("the model is not taken over by a guess: carry_over stops and names the parts", took is False and len(log) == 1
      and "cannot be followed for certain" in log[0] and "Pin A, Pin B -> Dowel 1, Dowel 2" in log[0] and (W / "contract.json").exists(), (took, log))

# ---- a removed part, and a CAD whose earlier solids are not there to compare
AF.cad_ready(md)
(W / AF.CAD_BEFORE_STEP).unlink()
runs(md, VF)
AF.cad_built(md, "no_solids_before", lambda *a, **k: None)
i = idn()
check("a removed part is named; without the solids of the CAD before, no part counts as the same: all are `unsure` and count as changed",
      i["removed"] == ["Stud", "Dowel 1", "Dowel 2"] and i["same"] == [] and i["compared"] == "hashes" and [u["name"] for u in i["unsure"]] == ["Plate"]
      and i["added"] == ["Pin A", "Pin B"] and "Plate" in AF.touched_since(md, i["from"])["parts"], i)

# ---- a CAD that came as a file: the code loads work/cad/base.step, the file stays as it came, and the code does not read what it writes
import shutil  # noqa: E402

GIVEN = ('import sys\nsys.path.insert(0, "tools")\nfrom cadkit import Module, box, hole\nm = Module("P01_plate")\nm.load("work/cad/base.step")\n'
         'm.change("Plate", lambda s: hole(s, 8, (150, 100, 10)))\nm.add("Label plate", box(40, 20, 2, (10, 170, 10)))\nm.save("P01_plate_revised.step")\n')
base, kept = W / "cad" / "base.step", md / "logs" / "cad_versions" / "base.step"
shutil.copy2(RI.revised_path(md), base)
came = RI.sha256(base)
AF.cad_ready(md)
runs(md, GIVEN)
log = []
made = AF.cad_built(md, "given", lambda *a, **k: log.append(a[0]))
i = idn()
check("a CAD that came as a file is changed by code that loads it: the tool makes the same CAD again, part by part, and the file is as it came",
      made is True and i["changed"] == ["Plate"] and i["added"] == ["Label plate"] and i["same"] == ["Pin A", "Pin B"] and i["code_step_taken"] is False
      and RI.sha256(base) == came == RI.sha256(kept), (made, i, log))
AF.cad_ready(md)
runs(md, GIVEN + 'import shutil\nshutil.copy("P01_plate_revised.step", "work/cad/base.step")\n')
log = []
made = AF.cad_built(md, "wrote_over", lambda *a, **k: log.append(a[0]))
check("a session that writes over the file that came: it is put back as it came, and that is said", RI.sha256(base) == came and made is True
      and any("is put back as it came" in x for x in log), (made, log))
AF.cad_ready(md)
runs(md, 'import sys\nsys.path.insert(0, "tools")\nfrom cadkit import Module, box\nm = Module("P01_plate")\nm.load("P01_plate_revised.step")\n'
         'm.add("Block " + str(len(m.names())), box(5, 5, 5, (0, 0, 30)))\nm.save("P01_plate_revised.step")\n')
log = []
made = AF.cad_built(md, "reads_own", lambda *a, **k: log.append(a[0]))
check("code that builds on the STEP of its own earlier run is not taken as the code of the CAD: the tool's run stops there and says why",
      made is False and "is the STEP this code writes" in (md / "logs" / "reads_own_build.log").read_text(encoding="utf-8")
      and any("did not make" in x for x in log), (made, log))

print(f"\n{sum(ok)}/{len(ok)} passed   (fixture: {TMP})")
sys.exit(0 if all(ok) else 1)
