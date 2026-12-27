import importlib.util
import json
import math
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import cadkit as K  # noqa: E402
import integrate as IG  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="cadtwin_cadkit_test_")).resolve()
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def raises(fn, word):
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        return word in str(e), str(e)
    return False, "nothing raised"


b = K.box(100, 50, 10)
check("box: volume", abs(K.volume(b) - 50000) < 1e-6)
check("box centred: its box", K.bbox(K.box(100, 50, 10, at=(0, 0, 5), centered=True)) == [-50.0, -25.0, 5.0, 50.0, 25.0, 15.0])
c = K.cylinder(20, 30, at=(5, 5, 0))
check("cylinder: volume", abs(K.volume(c) - math.pi * 100 * 30) < 1e-3)
check("cylinder along x: its box", [round(v, 3) for v in K.bbox(K.cylinder(20, 30, axis="x"))] == [0.0, -10.0, -10.0, 30.0, 10.0, 10.0])
h = K.hole(b, 10, (50, 25, 10))
check("hole: takes the cylinder away", abs(K.volume(b) - K.volume(h) - math.pi * 25 * 10) < 1e-3)
blind = K.hole(b, 10, (50, 25, 10), depth=4)
check("blind hole: takes its depth away", abs(K.volume(b) - K.volume(blind) - math.pi * 25 * 4) < 1e-3)
check("cut and fuse", abs(K.volume(K.cut(b, K.box(10, 50, 10))) - 45000) < 1e-6 and abs(K.volume(K.fuse(b, K.box(100, 50, 10, at=(0, 0, 10)))) - 100000) < 1e-3)
check("common", abs(K.volume(K.common(b, K.box(20, 20, 20, at=(90, 40, 0)))) - 1000) < 1e-6)
check("moved: shift and turn", [round(v, 3) for v in K.bbox(K.moved(b, 10, 0, 0, rz=90))] == [-40.0, 0.0, 0.0, 10.0, 100.0, 10.0])
check("rotated about a line", [round(v, 3) for v in K.bbox(K.rotated(b, 180, (0, 0, 1), (50, 25, 0)))] == [0.0, 0.0, 0.0, 100.0, 50.0, 10.0])
check("mirrored", [round(v, 3) for v in K.bbox(K.mirrored(b, (1, 0, 0)))] == [-100.0, 0.0, 0.0, 0.0, 50.0, 10.0])
check("prism: an L outline", abs(K.volume(K.prism([(0, 0), (40, 0), (40, 5), (5, 5), (5, 30), (0, 30)], 20)) - (40 * 5 + 5 * 25) * 20) < 1e-6)
check("prism in another plane: its box", [round(v, 3) for v in K.bbox(K.prism([(0, 0), (40, 0), (40, 5), (0, 5)], 20, plane="xz", at=7))] == [0.0, 7.0, 0.0, 40.0, 27.0, 5.0])
check("revolved: a disc", abs(K.volume(K.revolved([(0, 0), (10, 0), (10, 4), (0, 4)])) - math.pi * 100 * 4) < 1e-2)
straight = K.tube([(0, 0, 0), (0, 0, 100)], 6)
check("tube: a straight bar", abs(K.volume(straight) - math.pi * 9 * 100) < 1e-2)
bent = K.tube([(0, 0, 0), (0, 0, 60), (80, 0, 60), (80, 50, 60)], 6, bend_r=15)
m_bent = K.measure(bent)
check("tube with bends: one valid solid, shorter than its corners", m_bent["valid"] and m_bent["solids"] == 1 and K.volume(bent) < math.pi * 9 * 190, m_bent)
check("tube: a hose is hollow", abs(K.volume(K.tube([(0, 0, 0), (0, 0, 100)], 8, inner_d=5)) - math.pi * (16 - 6.25) * 100) < 1e-2)
check("tube: a corner without room for the bend stays sharp", K.measure(K.tube([(0, 0, 0), (0, 0, 5), (5, 0, 5)], 2, bend_r=50))["solids"] == 1)
check("tube: needs two points", raises(lambda: K.tube([(0, 0, 0), (0, 0, 0)], 2), "two different points")[0])
f = K.fillet(b, 2, lambda p, q: abs(p[2] - q[2]) > 9)
check("fillet on chosen edges: less volume, still valid", K.volume(f) < 50000 and K.measure(f)["valid"])
ch = K.chamfer(b, 1, lambda p, q: p[2] > 9 and q[2] > 9)
check("chamfer on chosen edges", K.volume(ch) < 50000 and K.measure(ch)["valid"])

m1, m2, m3 = K.measure(b), K.measure(K.moved(b, 30, 0, 0, rz=37)), K.measure(h)
check("measure: the same solid elsewhere has the same shape hash and another placed hash", m1["shape"] == m2["shape"] and m1["placed"] != m2["placed"])
check("measure: another solid has another shape hash", m1["shape"] != m3["shape"])
check("measure: counts and validity", m1["solids"] == 1 and m1["faces"] == 6 and m1["valid"])

mod = K.Module("M01_test")
mod.add("Base plate", h, color=(0.7, 0.7, 0.72)).add("Post 1", K.cylinder(12, 80, (10, 10, 10))).add("Post 2", K.cylinder(12, 80, (90, 10, 10)))
mod.add("Cable W01", bent)
check("names in the order added", mod.names() == ["Base plate", "Post 1", "Post 2", "Cable W01"])
check("a name is used once", raises(lambda: mod.add("Post 1", b), "already")[0])
check("a part needs a name", raises(lambda: mod.add(" ", b), "needs a name")[0])
check("an unknown part is named in the error", raises(lambda: mod.get("Post 9"), "the parts are")[0])
check("not a shape", raises(lambda: mod.add("x", "text"), "not a shape")[0])
step = TMP / "m" / "M01_test_revised.step"
man = mod.save(step)
check("save: the STEP and the list of parts", step.exists() and (step.with_suffix(".parts.json")).exists() and [p["name"] for p in man["parts"]] == mod.names()
      and man["problems"] == [] and man["schema"] == K.SCHEMA)
(TMP / "w" / "work").mkdir(parents=True)
mod.save(TMP / "w" / "x.step")
check("save: the list goes to work/ when the folder is there", (TMP / "w" / "work" / "cad_parts.json").exists() and not (TMP / "w" / "x.parts.json").exists())
back = K.read_step(step)
check("read: the same names in the same order", [n for n, _, _ in back] == mod.names())
check("read: the same solids at the same places", all(K.measure(s)["placed"] == p["placed"] for (_, s, _), p in zip(back, man["parts"], strict=True)))
check("read: the colour of a part", back[0][2] is not None and all(abs(x - y) < 0.02 for x, y in zip(back[0][2], (0.7, 0.7, 0.72), strict=True)), back[0][2])
rows = K.listed(step)
check("listed: every part of a STEP file is numbered, with its assembly, its name and its box",
      [(r["n"], r["name"]) for r in rows] == list(enumerate(mod.names(), 1)) and {r["in"] for r in rows} == {"M01_test"}
      and all(abs(a - b) < 0.05 for a, b in zip(rows[1]["box_mm"], K.bbox(mod.get("Post 1")), strict=True)), rows[:2])
got = K.cut_out(step, [{"parts": [2, 3], "out": str(TMP / "cut" / "C01.step")}, {"parts": [1], "out": str(TMP / "cut" / "C02.step")}])
check("cut_out: parts chosen by number come out as files of their own, the same solids where they stood",
      list(got.values()) == [2, 1] and [n for n, _, _ in K.read_step(TMP / "cut" / "C01.step")] == ["Post 1", "Post 2"]
      and K.measure(K.read_step(TMP / "cut" / "C01.step")[1][1])["placed"] == man["parts"][2]["placed"], got)
empty = K.Module("M02_empty")
check("a module without parts is not saved", raises(lambda: empty.save(TMP / "e.step"), "no part")[0])
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace  # noqa: E402
from OCP.gp import gp_Pln  # noqa: E402

flat = K.Module("M03_flat").add("Sheet", BRepBuilderAPI_MakeFace(gp_Pln(), 0, 10, 0, 10).Face())
check("a part without a solid stops the save", raises(lambda: flat.save(TMP / "f.step"), "Sheet: no solid")[0] and not (TMP / "f.step").exists())
check("... and is listed when the save is not strict", flat.save(TMP / "f.step", strict=False)["problems"] == ["Sheet: no solid"])
given = K.Module("M04_given")
given.load(TMP / "f.step")
given.add("Block", K.box(10, 10, 10))
kept = given.save(TMP / "g.step")
given.add("Lid", BRepBuilderAPI_MakeFace(gp_Pln(), 0, 5, 0, 5).Face())
check("a part that a loaded file already had without a solid does not stop the save and stays listed; one the code makes so does",
      kept["problems"] == ["Sheet: no solid"] and [p["name"] for p in kept["parts"]] == ["Sheet", "Block"]
      and raises(lambda: given.save(TMP / "g2.step"), "not saved: Lid: no solid")[0] and not (TMP / "g2.step").exists()
      and K.problems_of(kept["parts"]) == ["Sheet: no solid"], kept["problems"])

spec = importlib.util.spec_from_file_location("check_cad", ROOT / "check_cad.py")
CC = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CC)
leaves = CC.load(step)
check("check_cad reads the same part names", [n for n, _ in leaves] == mod.names())

lm = K.Module("M04_lines")
lm.add("Base plate", K.box(300, 100, 10)).add("Post 1", K.cylinder(12, 80, (20, 50, 10))).add("Post 2", K.cylinder(12, 80, (280, 50, 10)))
lm.add("Cable on the plate", K.tube([(20, 20, 13), (280, 20, 13)], 6)).add("Cable over the air", K.tube([(20, 50, 90), (280, 50, 90)], 6))
lm.add("Cable up a little", K.tube([(150, 80, 13), (150, 80, 40)], 6))
for i in range(5):
    lm.add(f"Tie {i + 1}", K.box(4, 14, 14, at=(60 + 45 * i, 43, 83)))
lstep = TMP / "lines" / "M04_lines_revised.step"
lm.save(lstep)
ltrace = TMP / "lines" / "trace.json"
ltrace.write_text(json.dumps({"schema": "cadtwin.trace.v3", "parts": [{"id": f"P0{i + 1}", "name": n} for i, n in enumerate(lm.names())], "routes": [
    {"id": "W01", "kind": "power", "part": "P04", "path_mm": [[20, 20, 13], [280, 20, 13]], "diameter_mm": 6},
    {"id": "W02", "kind": "signal", "part": "P05", "path_mm": [[20, 50, 90], [280, 50, 90]], "diameter_mm": 6},
    {"id": "W03", "kind": "air", "part": "P06", "path_mm": [[150, 80, 13], [150, 80, 40]], "diameter_mm": 6},
    {"id": "W04", "kind": "air", "part": "P06", "diameter_mm": 6}]}), encoding="utf-8")
lc = CC.check(lstep, ltrace)
air = lc.get("lines_in_the_air") or []
check("lines: a cable laid on the plate and one that leaves it for a short way are held; one carried across the air between two posts is "
      "listed with its free stretch, whatever ties hang on it; a route without points is not checked and says so",
      [x["route"] for x in air] == ["W02"] and 200 < air[0]["free_mm"] < 260 and air[0]["part"] == "Cable over the air"
      and any("hangs in the air" in p for p in lc["problems"]) and lc.get("lines_unreadable") == ["W04"]
      and any("cables and hoses without the points" in p for p in lc["not_checked"]), (air, lc.get("lines_unreadable"), lc["problems"]))

wm = K.Module("M05_wires")
wm.add("Base plate", K.box(300, 200, 10)).add("Tower", K.box(20, 20, 200, at=(10, 90, 10))).add("Rail", K.box(240, 10, 50, at=(50, 95, 10)))
wm.add("Slide", K.box(40, 40, 20, at=(100, 80, 60)))
loop = [(30, 100, 150), (60, 100, 150), (60, 100, 180), (120, 100, 180), (120, 100, 80)]
wm.add("Loop", K.tube(loop, 3, bend_r=10)).add("Loop jacket", K.tube(loop, 6, bend_r=10, inner_d=3)).add("Loop tie", K.box(20, 14, 4, at=(110, 93, 130)))
wm.add("Straight wire", K.tube([(30, 105, 70), (100, 105, 70)], 3)).add("Loose tail", K.tube([(150, 150, 12), (150, 150, 50)], 3))
wstep, wtrace = TMP / "wires" / "M05_wires_revised.step", TMP / "wires" / "trace.json"
wm.save(wstep)
wtrace.write_text(json.dumps({"schema": "cadtwin.trace.v3", "parts": [{"id": f"P0{i + 1}", "name": n} for i, n in enumerate(wm.names())], "routes": [
    {"id": "W01", "kind": "power", "from": {"part": "P02"}, "to": {"part": "P04"}, "part": "P05", "path_mm": loop, "diameter_mm": 3},
    {"id": "W02", "kind": "signal", "from": {"part": "P02"}, "to": {"part": "P04"}, "part": "P08", "path_mm": [[30, 105, 70], [100, 105, 70]], "diameter_mm": 3},
    {"id": "W03", "kind": "signal", "from": {"part": "P01"}, "to": {"part": "P02"}, "part": "P09", "path_mm": [[150, 150, 12], [150, 150, 50]], "diameter_mm": 3}],
    "explain": {"motions": [{"name": "slide", "type": "prismatic", "parts": ["P04"], "axis": [1, 0, 0], "range": [0, 100], "unit": "mm"}]}}), encoding="utf-8")
wc = CC.check(wstep, wtrace)
check("lines: one between a part that stays and one that moves follows both, with its jacket and the tie that hangs on it",
      list(wc["lines_held"]) == ["W01", "W02"] and [h[1] for h in wc["lines_held"]["W01"]["holds"]][::len(wc["lines_held"]["W01"]["holds"]) - 1] == ["Tower", "Slide"]
      and wc["lines_held"]["W01"]["holds"][0][0] == 0 and wc["lines_held"]["W01"]["holds"][-1][0] == wc["lines_held"]["W01"]["length_mm"] == 220
      and [w[0] for w in wc["lines_held"]["W01"]["with"]] == ["Loop", "Loop jacket", "Loop tie"] and 160 < wc["lines_held"]["W01"]["with"][2][1] < 180, wc["lines_held"])
check("lines: one that is too short for the motion between its ends and one whose end is in the air, away from the part it names, are listed",
      [(x["route"], x["apart_mm"], x["length_mm"], x["at"]) for x in wc["lines_too_short"]] == [("W02", 170, 70, {"slide": 100})]
      and [(x["route"], x["end"], x["port"]) for x in wc["lines_off_their_port"]] == [("W03", "to", "Tower")] and wc["lines_in_the_air"] == [],
      (wc["lines_too_short"], wc["lines_off_their_port"], wc["lines_in_the_air"]))
tm = K.Module("M07_tethered")
tm.add("Base plate", K.box(300, 200, 10)).add("Fork", K.box(60, 40, 90, at=(20, 20, 10))).add("Union", K.box(10, 10, 6, at=(45, 35, 130)))
tm.add("Port", K.box(20, 20, 200, at=(140, 30, 10)))
way = [(50, 40, 136), (50, 40, 200), (140, 40, 200)]
tm.add("Hose", K.tube(way, 6)).add("Stub", K.tube([(46, 36, 100), (46, 36, 134)], 3))
tstep, ttrace = TMP / "tethered" / "M07_tethered_revised.step", TMP / "tethered" / "trace.json"
tm.save(tstep)
CAP = {"item": "I01", "shape": "cylinder", "size_mm": [40, 30]}
SPOTS = [{"id": "S01", **CAP, "at_mm": [50, 40, 100]}, {"id": "S02", "item": "I02", "shape": "cylinder", "size_mm": [60, 80], "at_mm": [260, 150, 10],
                                                       "riders": [{**CAP, "at_mm": [0, 0, 80]}]}]


def tethered(seats, union):
    parts = [{"id": f"P0{i + 1}", "name": n, **(union if n in ("Union", "Stub") else {})} for i, n in enumerate(tm.names())]
    ttrace.write_text(json.dumps({"schema": "cadtwin.trace.v3", "parts": parts, "routes": [
        {"id": "W01", "kind": "liquid", "from": {"part": "P03"}, "to": {"part": "P04"}, "part": "P05", "path_mm": way, "diameter_mm": 6},
        {"id": "W02", "kind": "liquid", "from": {"part": "P03"}, "to": {"part": "P02"}, "part": "P06", "path_mm": [[46, 36, 134], [46, 36, 100]], "diameter_mm": 3}]}),
        encoding="utf-8")
    return CC.check(tstep, ttrace, None, seats)


t1, t2, t3, t4 = tethered(SPOTS, {}), tethered(SPOTS[:1], {}), tethered(SPOTS, {"goes_with": "S01"}), tethered(SPOTS, {"goes_with": "S09"})
check("seats: a part that stays on top of an item with another place to go is listed, until the record says it goes with the item; an item that "
      "stays where it is may be covered; a seat the description does not have is listed",
      [[(x["seat"], x["part"]) for x in t["seats_covered"]] for t in (t1, t2, t3, t4)] == [[("S01", "Union")], [], [], [("S01", "Union")]]
      and any("in place on top of an item" in p for p in t1["problems"]) and [t["goes_with_unknown"] for t in (t3, t4)] == [[], ["Stub", "Union"]],
      [(t["seats_covered"], t["goes_with_unknown"]) for t in (t1, t2, t3, t4)])
check("lines: a hose on a part that goes with an item follows it, and has to reach every place of the item; a tube that goes with it as a whole does not bend",
      t1["lines_held"] == {} and list(t3["lines_held"]) == ["W01"] and [h[1] for h in t3["lines_held"]["W01"]["holds"]][::len(t3["lines_held"]["W01"]["holds"]) - 1] == ["Union", "Port"]
      and [(x["route"], x["length_mm"], x["at"]) for x in t3["lines_too_short"]] == [("W01", 154, {"I01 on S02": 237.3})], (t3["lines_held"], t3["lines_too_short"]))
from OCP.BRep import BRep_Builder  # noqa: E402
from OCP.TopoDS import TopoDS_Compound  # noqa: E402


def loose_solids(solids):
    out, b = TopoDS_Compound(), BRep_Builder()
    b.MakeCompound(out)
    for x in solids:
        b.Add(out, x)
    return out


cm = K.Module("M06_chain")
cm.add("Base plate", K.box(400, 100, 10)).add("Tower", K.box(20, 40, 100, at=(330, 30, 10))).add("Slide", K.box(40, 40, 60, at=(250, 30, 12)))
turn = [(330, 50, 100), (60, 50, 100), (60, 50, 40), (250, 50, 40)]
cm.add("Loop", K.tube(turn, 6, bend_r=10))
chain = [K.box(*size, at=at) for y in (40, 58) for size, at in (((270, 2, 20), (60, y, 90)), ((190, 2, 20), (60, y, 30)), ((20, 2, 80), (40, y, 30)))]
cleat = [K.box(4, 20, 60, at=(40, 40, 40)), K.box(60, 20, 4, at=(44, 40, 60))]
cstep, ctrace = TMP / "chain" / "M06_chain_revised.step", TMP / "chain" / "trace.json"
hung = []
for name, solids in (("Cable carrier", chain), ("Bracket in the air", cleat)):
    one = K.Module("M06_chain")
    for n in cm.names():
        one.add(n, cm.get(n))
    one.add(name, loose_solids(solids))
    one.save(cstep)
    ctrace.write_text(json.dumps({"schema": "cadtwin.trace.v3", "parts": [{"id": f"P0{i + 1}", "name": n} for i, n in enumerate(one.names())], "routes": [
        {"id": "W01", "kind": "power", "from": {"part": "P02"}, "to": {"part": "P03"}, "part": "P04", "path_mm": turn, "diameter_mm": 6}],
        "explain": {"motions": [{"name": "slide", "type": "prismatic", "parts": ["P03"], "axis": [-1, 0, 0], "range": [0, 100], "unit": "mm"}]}}), encoding="utf-8")
    hung.append(CC.check(cstep, ctrace, only_lines=True)["lines_in_the_air"])
check("lines: a cable carrier drawn as walls round the line is one carrier and holds it all the way; a bracket at its bend is none",
      hung[0] == [] and [x["route"] for x in hung[1]] == ["W01"], hung)
check("lines: the command looks at them alone when asked", CC.main([str(wstep), str(wtrace), "--lines", "--json", str(TMP / "held.json")]) == 0
      and json.loads((TMP / "held.json").read_text(encoding="utf-8"))["lines_held"] == wc["lines_held"])

m2_ = K.Module("M01_test")
got = m2_.load(step)
check("load: every part of the file with its name", got == mod.names())
m2_.change("Base plate", lambda s: K.hole(s, 6, (20, 25, 10)))
m2_.move("Post 2", z=5)
m2_.rename("Cable W01", "Cable W01 power")
m2_.remove("Post 1")
m2_.add("Stop block", K.box(20, 20, 15, (40, 15, 10)))
man2 = m2_.save(TMP / "m2" / "M01_test_revised.step")
def ident(x, y):
    return K.identity(x.manifest(), y.manifest(), (x.shapes(), y.shapes()))


idn = K.identity(man, man2, (K.shapes_of(step), m2_.shapes()))
check("identity: changed, moved, renamed, removed, added", idn == {"same": [], "moved": ["Post 2"], "changed": ["Base plate"],
                                                                  "renamed": [{"from": "Cable W01", "to": "Cable W01 power", "by": "place and solid"}],
                                                                  "added": ["Stop block"], "removed": ["Post 1"], "unsure": [], "ambiguous": [],
                                                                  "compared": "solids"}, idn)
check("identity: nothing before", K.identity(None, man)["added"] == mod.names())
again = K.Module("M01_test").add("Base plate", h).add("Post 1", K.cylinder(12, 80, (10, 10, 10))).add("Post 2", K.cylinder(12, 80, (90, 10, 10))).add("Cable W01", bent)
check("identity: the same CAD again, in memory and as the STEP that was saved and read back",
      ident(mod, again)["same"] == mod.names() and K.identity(man, man, (mod.shapes(), K.shapes_of(step)))["same"] == mod.names()
      and K.same_cad(step, step) == {"same": True, "differ": [], "unsure": []})
i0 = K.identity(man, again.manifest())
check("identity: without the solids nothing counts as the same (the hashes only find candidates)",
      i0["same"] == [] and [u["name"] for u in i0["unsure"]] == mod.names() and i0["compared"] == "hashes", i0)
two = K.Module("t").add("Pin A", K.cylinder(4, 10)).add("Pin B", K.cylinder(4, 10, (20, 0, 0)))
two2 = K.Module("t").add("Pin 1", K.cylinder(4, 10)).add("Pin 2", K.cylinder(4, 10, (20, 0, 0)))
check("identity: two equal solids with new names are told apart by their places",
      ident(two, two2)["renamed"] == [{"from": "Pin A", "to": "Pin 1", "by": "place and solid"}, {"from": "Pin B", "to": "Pin 2", "by": "place and solid"}])
two3 = K.Module("t").add("Pin 1", K.cylinder(4, 10, (5, 0, 0))).add("Pin 2", K.cylinder(4, 10, (25, 0, 0)))
i3 = ident(two, two3)
check("identity: equal solids that also moved are not guessed, and are named as not told apart",
      i3["renamed"] == [] and i3["removed"] == ["Pin A", "Pin B"] and i3["added"] == ["Pin 1", "Pin 2"]
      and [(x["from"], x["to"]) for x in i3["ambiguous"]] == [(["Pin A", "Pin B"], ["Pin 1", "Pin 2"])], i3)
one = K.Module("t").add("Pin A", K.cylinder(4, 10)).add("Plate", b)
one2 = K.Module("t").add("Dowel", K.cylinder(4, 10, (7, 0, 0))).add("Plate", b)
check("identity: the only one of its solid is found again although it moved", ident(one, one2)["renamed"] == [{"from": "Pin A", "to": "Dowel", "by": "solid"}])

plate = K.box(300, 200, 10)
d1 = K.hole(K.hole(plate, 20, (50, 50, 10)), 20, (250, 150, 10))
d2 = K.hole(K.hole(plate, 20, (50, 150, 10)), 20, (250, 50, 10))
D1, D2 = K.Module("d").add("Plate", d1).add("Pin", K.cylinder(6, 20, (10, 10, 10))), K.Module("d").add("Plate", d2).add("Pin", K.cylinder(6, 20, (10, 10, 10)))
check("the hashes of the two plates are equal (volume, area, moments, counts, centre, box), the solids are not",
      K.measure(d1)["placed"] == K.measure(d2)["placed"] and K.same_parts(D1.manifest(), D2.manifest())
      and K.differ(d1, d2) is True and K.differ(d1, d1) is False and K.differ(d1, K.moved(d1, 0, 0, 0)) is False)
i4 = ident(D1, D2)
check("identity: holes on the other diagonal are a changed part, the pin beside it is the same", i4["changed"] == ["Plate"] and i4["same"] == ["Pin"] and not i4["unsure"], i4)
D1.save(TMP / "d1" / "d_revised.step")
D2.save(TMP / "d2" / "d_revised.step")
sc = K.same_cad(TMP / "d1" / "d_revised.step", TMP / "d2" / "d_revised.step")
check("same_cad: two STEP files whose lists of parts are equal and whose solids are not", sc == {"same": False, "differ": ["Plate"], "unsure": []}, sc)
check("a rigid move is followed (shift and turn of a plate, shift of a pin); a turned pin is not settled and a mirror image is no move",
      K.carried(d1, K.moved(d1, 12, -7, 3, rx=20, rz=37)) is True and K.carried(K.cylinder(6, 20), K.cylinder(6, 20, (5, 5, 5))) is True
      and K.carried(K.cylinder(6, 20), K.cylinder(6, 20, axis="x")) is None
      and K.carried(K.fuse(K.box(30, 20, 5), K.box(5, 5, 9)), K.mirrored(K.fuse(K.box(30, 20, 5), K.box(5, 5, 9)))) is False)
D3 = K.Module("d").add("Plate", K.moved(d1, 12, -7, 3, rz=37)).add("Stud", K.cylinder(6, 20, axis="x"))
i5 = ident(D1, D3)
check("identity: a moved part is `moved` when the solids say so; a pair of names they cannot confirm is `unsure` and not followed",
      i5["moved"] == ["Plate"] and i5["renamed"] == [] and i5["removed"] == ["Pin"] and i5["added"] == ["Stud"]
      and [(u.get("from"), u.get("to"), u["like"]) for u in i5["unsure"]] == [("Pin", "Stud", "renamed")], i5)
i6 = ident(D1, K.Module("d").add("Plate", d1))
check("identity: a removed part", i6["removed"] == ["Pin"] and i6["same"] == ["Plate"] and not i6["ambiguous"], i6)

lib = K.Module("lib")
lib.load(step, prefix="Rack: ", at=(0, 0, 100), only=["Post 1", "Post 2"], rename={"Post 2": "Rear post"})
check("load: only some parts, a prefix, another name, another place", lib.names() == ["Rack: Post 1", "Rear post"] and K.bbox(lib.get("Rack: Post 1"))[2] == 110.0)
check("load: asking for a part the file does not have", raises(lambda: K.Module("x").load(step, only=["Nope"]), "no part was taken")[0])
dup = K.Module("dup").add("Screw", K.cylinder(3, 8))
dup.load(TMP / "m" / "M01_test_revised.step", only=["Post 1"], rename={"Post 1": "Screw"})
check("load: a name that is taken already gets its own", len(dup.names()) == 2 and len(set(dup.names())) == 2, dup.names())
check("load: a file that is not a STEP", raises(lambda: K.Module("x").load(TMP / "nope.step"), "cannot be read")[0])

try:
    import cadquery as cq
    wp = cq.Workplane("XY").box(10, 20, 30)
    check("a CadQuery object is taken as it is", abs(K.volume(K.Module("q").add("Block", wp).get("Block")) - 6000) < 1e-6)
except ImportError:
    print("SKIP a CadQuery object is taken as it is (CadQuery is not installed here)")

I4 = [[1.0, 0, 0, 0], [0, 1.0, 0, 0], [0, 0, 1.0, 0], [0, 0, 0, 1.0]]


def shifted(x, y=0.0, z=0.0, yaw=0.0):
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    return [[c, -s, 0, x], [s, c, 0, y], [0, 0, 1.0, z], [0, 0, 0, 1.0]]


a_step, b_step = TMP / "a.step", TMP / "b.step"
K.Module("MA").add("Plate A", K.box(100, 100, 10)).add("Arm A", K.box(30, 10, 10, (90, 45, 20))).add("Leg A", K.box(10, 10, 10, (90, 45, 10))).save(a_step)
K.Module("MB").add("Plate B", K.box(100, 100, 10)).add("Tower B", K.box(10, 10, 40, (0, 45, 10))).save(b_step)
ta, tb = TMP / "ta.json", TMP / "tb.json"
ta.write_text(json.dumps({"routes": [{"id": "W1", "kind": "power", "connection": "W01"}, {"id": "W2", "kind": "signal", "connection": "W02"}]}), encoding="utf-8")
tb.write_text(json.dumps({"routes": [{"id": "L1", "kind": "power", "connection": "W01"}]}), encoding="utf-8")
conns = [{"id": "W01", "kind": "power", "from": {"module": "MA", "port": "X1"}, "to": {"module": "MB", "port": "X2"}},
         {"id": "W02", "kind": "signal", "from": {"module": "MA", "port": "X3"}, "to": {"module": "MB", "port": "X4"}},
         {"id": "W03", "kind": "air", "from": {"module": "MA", "port": "P"}, "to": {"module": "MZ", "port": "Q"}}]


def integ(pose_b):
    return IG.run({"modules": [{"id": "MA", "step": str(a_step), "pose": I4, "trace": str(ta)},
                               {"id": "MB", "step": str(b_step), "pose": pose_b, "trace": str(tb)}], "connections": conns})


far = integ(shifted(300))
by = {(c["check"], c.get("connection")): c for c in far["checks"]}
check("together: boxes that do not meet pass without a look at the solids", by[("solids_clear", None)]["status"] == "pass" and by[("solids_clear", None)]["looked_at"] == 1)
check("together: a connection drawn in both", by[("connection_ends", "W01")]["status"] == "pass")
check("together: a connection one module does not draw names that module", by[("connection_ends", "W02")]["status"] == "fail" and by[("connection_ends", "W02")]["redo"] == ["MB"]
      and far["modules_to_look_at"] == ["MB"])
check("together: a connection to a module that is not here is left out", ("connection_ends", "W03") not in by)
near = integ(shifted(105, 30))
c0 = next(c for c in near["checks"] if c["check"] == "solids_clear")
check("together: boxes meet, solids do not", c0["status"] == "pass" and c0["reason"].endswith("share no volume"), c0)
hit = IG.run({"modules": [{"id": "MA", "step": str(a_step), "pose": I4, "trace": str(ta)},
                          {"id": "MB", "step": str(b_step), "pose": shifted(110, 0, -5), "trace": str(tb)}], "connections": []})
c1 = next(c for c in hit["checks"] if c["check"] == "solids_clear")
check("together: solids that share volume are named with their modules", c1["status"] == "fail" and c1["overlaps"][0] == {"a": "Arm A", "b": "Tower B", "volume_mm3": 1000.0}
      and hit["modules_to_look_at"] == ["MA", "MB"] and hit["failed"] == 1, c1)
turned = IG.run({"modules": [{"id": "MA", "step": str(a_step), "pose": I4}, {"id": "MB", "step": str(b_step), "pose": shifted(250, 100, 0, 180)}], "connections": conns})
ct = {(c["check"], c.get("connection")): c for c in turned["checks"]}
check("together: a turned module stands where its pose puts it", ct[("solids_clear", None)]["status"] == "pass")
check("together: a module without a record is unknown, not passed", ct[("connection_ends", "W01")]["status"] == "unknown" and turned["unknown"] == 2)
gone = IG.run({"modules": [{"id": "MA", "step": str(a_step), "pose": I4}, {"id": "MB", "step": str(TMP / "none.step"), "pose": I4}], "connections": []})
check("together: a CAD that cannot be read is unknown", gone["checks"][0]["status"] == "unknown" and "MB" in gone["checks"][0]["reason"])
tb.write_text(json.dumps({"routes": [{"id": "L1", "kind": "signal", "connection": "W01"}, {"id": "L2", "kind": "signal", "connection": "W02"}]}), encoding="utf-8")
kind = integ(shifted(300))
ck = [c for c in kind["checks"] if c["check"] == "connection_kind"]
check("together: both ends draw the same kind of line", len(ck) == 1 and ck[0]["connection"] == "W01" and ck[0]["redo"] == ["MB"], ck)
out = TMP / "integration.json"
spec_file = TMP / "spec.json"
spec_file.write_text(json.dumps({"modules": [{"id": "MA", "step": str(a_step), "pose": I4}], "connections": []}), encoding="utf-8")
check("together: the command writes its result", IG.main([str(spec_file), str(out)]) == 0 and json.loads(out.read_text(encoding="utf-8"))["schema"] == "cadtwin.integration.v1")

gm = K.Module("M08_geared")
gm.add("Base plate", K.box(300, 100, 10)).add("Slide", K.box(40, 40, 40, at=(10, 30, 12))).add("Spindle", K.box(200, 4, 4, at=(20, 48, 30)))
gstep, gtrace = TMP / "geared" / "M08_geared_revised.step", TMP / "geared" / "trace.json"
gm.save(gstep)
gtrace.write_text(json.dumps({"schema": "cadtwin.trace.v3", "parts": [{"id": f"P0{i + 1}", "name": n} for i, n in enumerate(gm.names())], "explain": {"motions": [
    {"name": "slide", "type": "prismatic", "parts": ["P02"], "axis": [1, 0, 0], "range": [0, 100], "unit": "mm"},
    {"name": "spin", "type": "continuous", "parts": ["P03"], "axis": [1, 0, 0], "point_mm": [20, 50, 32], "with": "slide"}]}}), encoding="utf-8")
gc = CC.check(gstep, gtrace)
check("motions: a shaft without a range that turns with a slide goes with it: it is no part that stays in the way of the slide",
      gc["motion_overlaps"] == [] and [(r["motion"], r["status"]) for r in gc["motion_checks"]] == [("slide", "checked"), ("spin", "checked")],
      (gc["motion_overlaps"], gc["motion_checks"]))
said = {k for x in (lc, wc, t1, t3) for k, v in x.items() if isinstance(v, list)} - {"problems", "not_checked", "scope", "criteria", "motion_checks", "box_mm"}
check("check_cad: every list of findings has its row in the one table that the review, the summary and the printed lines are made from",
      said <= set(CC.FINDINGS) and {x[0] for x in CC.FINDINGS.values()} - {None} == {k for k, _ in CC.CRITERIA}, sorted(said - set(CC.FINDINGS)))

print(json.dumps({"passed": sum(ok), "total": len(ok)}))
sys.exit(0 if all(ok) else 1)
