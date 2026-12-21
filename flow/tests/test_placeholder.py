"""A part that may not be passed on is drawn as a placeholder when the project is saved as a .shape file (a box when drawing fails), library
models of sources that do not allow it stay back too, a project with a robot without licence is private only, and in a received project the
maker's file takes the place of a placeholder."""
import http.client
import importlib.util
import json
import math
import os
import shutil
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "ui")]
import bundle as B  # noqa: E402
import placeholder as P  # noqa: E402
from cadtwin.rigid.review import _mesh  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="shape_placeholder_test_")).resolve()
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def write(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    (p.write_bytes if isinstance(data, bytes) else lambda t: p.write_text(t, encoding="utf-8"))(data)


def solid(lo, hi, inner=()):
    """A box with points inside it, as a maker's model has: (points, triangles)."""
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    v = [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0], [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1], *inner]
    f = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]]
    f += [[8 + k, 8 + (k + 1) % len(inner), 0] for k in range(len(inner))]
    return np.array(v, float), np.array(f, int)


def joined(*meshes):
    v, f, n = [], [], 0
    for a, b in meshes:
        v.append(a)
        f.append(b + n)
        n += len(a)
    return np.vstack(v), np.vstack(f)


def js(name, value):
    return f"window.{name} = {json.dumps(value)};\n"


def step(path, *shapes):
    """A STEP file (millimetres) of the union of OCP shapes."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    s = shapes[0]
    for x in shapes[1:]:
        s = BRepAlgoAPI_Fuse(s, x).Shape()
    path.parent.mkdir(parents=True, exist_ok=True)
    sys.stdout.flush()
    keep, null = os.dup(1), os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 1)  # the writer talks on the console
    try:
        w = STEPControl_Writer()
        w.Transfer(s, STEPControl_AsIs)
        w.Write(str(path))
    finally:
        os.dup2(keep, 1)
        os.close(null)
        os.close(keep)
    return path


def ocp_box(x, y, z, dx, dy, dz):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    return BRepPrimAPI_MakeBox(gp_Pnt(x, y, z), dx, dy, dz).Shape()


def ocp_cylinder(x, y, z, r, h):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, y, z), gp_Dir(0, 0, 1)), r, h).Shape()


LIBRARY = """# Reference CAD library
## Catalog (1)
Lab holder | Holds a vial | devices/lab/holder.step | 60 x 60 x 40 | S002
## components/guides (2)
components/guides/guide.step | Small guide | 60 x 30 x 10 | S003
components/guides/other.step | Other | 1 x 1 x 1 | S004
## Sources (6)
key | owner | licence | redistribution | proof | link
S001 | A lab | internal use | redistribution: no (internal) | proof | https://example.org
S002 | A twin of the lab | made from S001 | redistribution: as S001 | proof | https://example.org
S003 | Someone | MIT | redistribution: yes with license notice | proof | https://example.org
S004 | Chain | CC BY 4.0 | redistribution: as S003 | proof | https://example.org
S005 | Loop | CC BY 4.0 | redistribution: as S006 | proof | https://example.org
S006 | Loop too | CC BY 4.0 | redistribution: as S005 | proof | https://example.org
"""
REPO = TMP / "repo"  # a SHAPE install with this library and a few robots of the catalog
write(REPO / "2_cad" / "library" / "LIBRARY.md", LIBRARY)
for r in ("jaka_zu5", "ufactory_xarm6", "yaskawa_nex4"):
    write(REPO / "robots" / r / "robot.json", (ROOT / "robots" / r / "robot.json").read_bytes())
B.SHAPE_HOME = REPO
lib = B.read_library(LIBRARY)
HOLDER_TERMS = "S002 A twin of the lab, made from S001: redistribution no"
check("library: a source passes its files on only when its redistribution says yes, or as one that does (a chain is followed, a loop or an "
      "unknown source does not pass); a library model of such a source stays here whatever its record says, with the source's terms",
      [B.passes_on(k, lib["sources"]) for k in ("S001", "S002", "S003", "S004", "S005", "S999")] == [False, False, True, True, False, False]
      and B.library_terms({"model": "library", "reference": "devices/lab/holder.step (cut to fit)"}, lib) == HOLDER_TERMS
      and B.kept_back({"model": "library", "reference": "devices\\lab\\holder.step", "share": True}, lib)
      and B.library_terms({"model": "library", "url": "reference/library/devices/lab/holder.step"}, lib) == HOLDER_TERMS
      and not B.kept_back({"model": "library", "reference": "components/guides/other.step"}, lib) and not B.kept_back({"model": "library", "reference": "devices/lab/holder.step"})
      and B.library_terms({"model": "generated", "reference": "devices/lab/holder.step"}, lib) is None, lib["sources"])
real = B.library_of(ROOT)
check("library: in the library of SHAPE exactly S087, S088, S089, S143 and S911 do not pass their files on",
      real is not None and sorted(k for k in real["sources"] if not B.passes_on(k, real["sources"])) == ["S087", "S088", "S089", "S143", "S911"])

size = [60.0, 20.0, 10.0]
prims = P.valid([{"shape": "box", "min": [-5, 0, 0], "max": [500, 10, 5]}, {"shape": "cylinder", "axis": "x", "base": [10, 5, 5], "radius": 50, "length": -30},
                 {"shape": "box", "min": [1, 1, 1], "max": [1, 2, 3]}, {"shape": "sphere", "radius": 3}, {"shape": "cylinder", "axis": "w", "base": [0, 0, 0], "radius": 1, "length": 1},
                 {"shape": "box", "min": ["a", 0, 0], "max": [1, 1, 1]}, "box", {"shape": "box", "min": [0, 0, 0], "max": [1, 1, float("nan")]}], size)
many = P.valid([{"shape": "box", "min": [0, 0, 0], "max": [1, 1, 1]}] * 20, size)
box_m = [[0.1, 0.2, 0.3], [0.16, 0.22, 0.31]]
m = P.mesh(prims, box_m)
pts, tris = B.unpack_mesh(m)
inside = all(B.within(pts[k], pts[k + 1], pts[k + 2], box_m, 1e-6) for k in range(0, len(pts), 3))
check("draw: primitives are clamped into the part's box (a box cut to it, a cylinder with a negative length turned and narrowed), broken ones "
      "dropped, at most 12; the mesh is in metres in the part's frame: a box 8 points and 12 triangles, a cylinder 50 points and 96 triangles",
      prims == [{"shape": "box", "min": [0.0, 0.0, 0.0], "max": [60.0, 10.0, 5.0]}, {"shape": "cylinder", "axis": "x", "base": [0.0, 5.0, 5.0], "radius": 5.0, "length": 10.0}]
      and len(many) == 12 and (len(pts) // 3, len(tris) // 3) == (58, 108) and inside and P.mesh([], box_m) is None, (prims, len(many)))
check("share: only addresses of the web (http, https) are kept; javascript:, data:, ftp: and file: ones are dropped",
      [B.web(u) for u in ("https://maker.example/a?b=1", " http://x.example/p ", "javascript:alert(1)", "data:text/html,<b>x</b>", "ftp://x.example/a.step",
                          "file:///C:/x.step", "https://x.example/\"onmouseover=1", 7)] == ["https://maker.example/a?b=1", "http://x.example/p", None, None, None, None, None, None])

# a project: a designed plate, a maker's rail and carriage (not to be passed on), a maker's block whose file is here, a library holder of a
# source that does not pass it on, a library guide of one that does, and a given sensor
PLATE, RAIL, CARRIAGE = ([0, 0, 0], [0.4, 0.3, 0.01]), ([0.1, 0.1, 0.01], [0.3, 0.12, 0.03]), ([0.15, 0.095, 0.03], [0.2, 0.125, 0.05])
HOLDER, GUIDE, SENSOR = ([0.02, 0.2, 0.01], [0.08, 0.26, 0.05]), ([0.02, 0.02, 0.01], [0.08, 0.05, 0.02]), ([0.33, 0.03, 0.01], [0.36, 0.06, 0.04])
plate, guide = solid(*PLATE), solid(*GUIDE)
rail, carriage = solid(*RAIL, [[0.2, 0.11, 0.025], [0.12, 0.105, 0.02]]), solid(*CARRIAGE, [[0.17, 0.11, 0.04]])
holder, sensor = solid(*HOLDER, [[0.05, 0.23, 0.03]]), solid(*SENSOR, [[0.345, 0.045, 0.02], [0.34, 0.05, 0.03]])
LBLOCK = step(TMP / "files" / "block.step", ocp_box(0, 0, 0, 60, 20, 10), ocp_box(0, 0, 10, 15, 20, 25), ocp_cylinder(45, 10, 10, 6, 18))
fp, ft = P.tessellate(LBLOCK)
a = math.radians(37)
TURN = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]]) @ np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])
SHIFT = np.array([0.32, 0.18, 0.01]) - (fp @ TURN.T).min(0)
block = (fp @ TURN.T + SHIFT, ft)
BLOCK = (block[0].min(0).tolist(), block[0].max(0).tolist())
PARTS = [{"id": "P01", "name": "Base plate", "source": "make", "model": "designed", "box_m": list(PLATE)},
         {"id": "P02", "name": "Rail", "source": "buy", "maker": "HIWIN", "product": "MGN12 rail", "part_number": "MGN12", "model": "official", "terms": "maker's terms",
          "share": False, "url": "javascript:alert(1)", "box_m": list(RAIL)},
         {"id": "P03", "name": "Carriage", "source": "buy", "maker": "HIWIN", "part_number": "MGN12H", "model": "official", "get": {"url": "https://www.hiwin.example/mgn12h"},
          "box_m": list(CARRIAGE)},
         {"id": "P04", "name": "Block", "source": "buy", "maker": "Acme", "product": "L block", "part_number": "LB-60", "model": "official", "function": "Holds the sensor",
          "reference": "input/vendor/block.step (as downloaded)", "confirmed": ["60 x 20 x 35 mm"], "box_m": [BLOCK[0], BLOCK[1]]},
         {"id": "P05", "name": "Holder", "source": "reuse", "model": "library", "reference": "devices/lab/holder.step (cut to fit)", "share": True, "box_m": list(HOLDER)},
         {"id": "P06", "name": "Guide", "source": "reuse", "model": "library", "reference": "components/guides/guide.step", "box_m": list(GUIDE)},
         {"id": "P07", "name": "Sensor", "source": "buy", "maker": "Sensa", "product": "S30", "model": "supplied", "url": "ftp://sensa.example/s30.step", "box_m": list(SENSOR)}]
REVIEW = {"schema": "cadtwin_review.v1", "joints": [{"name": "slide", "type": "prismatic", "parent": "base", "child": "slide", "axis": [1, 0, 0]}],
          "bodies": [{"name": "base", "leaves": 6, "leaf_names": ["Base plate", "Rail", "Block", "Holder", "Guide", "Sensor"],
                      "visual": _mesh(*joined(plate, rail, block, holder, guide, sensor)), "collision": _mesh(*rail)},
                     {"name": "slide", "leaves": 1, "leaf_names": ["Carriage"], "visual": _mesh(*carriage), "collision": None}]}
BOM = "id,name,quantity,pieces,share,to_get\nP02,MGN12 rail,1,P02; P03,no,\nP07,Sensor S30,1,P07,,https://sensa.example/get/s30\n"
MESHES = {"Base plate": plate, "Rail": rail, "Carriage": carriage, "Block": block, "Holder": holder, "Guide": guide, "Sensor": sensor}


def project(p):
    rig = p / "modules" / "M01_rig" / "opus"
    write(p / "project.json", json.dumps({"name": p.name, "model": "opus", "stages": {}, "modules": [
        {"id": "M01", "name": "rig", "folder": "modules/M01_rig", "cad": {"trace": "modules/M01_rig/opus/work/trace.json", "parts": "modules/M01_rig/opus/work/parts_data.js",
                                                                      "review": "modules/M01_rig/opus/round0/review/review.html"},
         "sim": {"review": "modules/M01_rig/opus/result/package/review/review.html", "package": "modules/M01_rig/opus/result/package"}}]}))
    write(rig / "work" / "trace.json", json.dumps({"schema": "trace", "parts": PARTS}, indent=1))
    write(rig / "bom.csv", BOM)
    write(rig / "work" / "parts_data.js", js("CADTWIN_PARTS", {"schema": "cadtwin.parts.v1", "parts": [{"name": n, "visual": _mesh(*x)} for n, x in MESHES.items()]}))
    for page in ("result/package/review", "round0/review", "work/review_build_0/package/contract/review"):
        write(rig / page / "review_data.js", js("CADTWIN_REVIEW", REVIEW))
        write(rig / page / "review.html", "<script src='review_data.js'></script>")
    write(p / "input" / "vendor" / "block.step", LBLOCK.read_bytes())
    write(p / "system" / "scene.json", json.dumps({"modules": [{"id": "M01", "review_data": "modules/M01_rig/opus/result/package/review/review_data.js"}]}))
    return p


ANSWER = {"M01_rig/opus/P02": [{"shape": "box", "min": [0, 5, 0], "max": [200, 15, 12]}, {"shape": "box", "min": [-10, 0, 12], "max": [500, 20, 20]}],
          "M01_rig/opus/P03": "no idea",
          "M01_rig/opus/P04": [{"shape": "box", "min": [0, 0, 0], "max": [69, 64, 8]}, {"shape": "cylinder", "axis": "z", "base": [30, 30, 8], "radius": 10, "length": 12}],
          "M01_rig/opus/P05": [{"shape": "box", "min": [0, 0, 0], "max": [60, 60, 10]}, {"shape": "cylinder", "axis": "z", "base": [30, 30, 10], "radius": 20, "length": 30}],
          "M01_rig/opus/P07": [{"shape": "cylinder", "axis": "z", "base": [15, 15, 0], "radius": 14, "length": 30}, {"shape": "sphere"}]}
seen = []


def fake(folder, model, prompt, rec, cap, turns):
    seen.append({"files": sorted(os.listdir(folder)), "parts": json.loads((Path(folder) / "parts.json").read_text(encoding="utf-8")), "prompt": prompt,
                 "model": model, "cap": cap, "turns": turns, "in": Path(folder).resolve().is_relative_to(TMP / "projects")})
    return "Here they are:\n" + json.dumps(ANSWER), 0.12, None


spec = importlib.util.spec_from_file_location("shape_app", ROOT / "ui" / "app.py")
APP = importlib.util.module_from_spec(spec)
spec.loader.exec_module(APP)
APP.CFG.projects, APP.CFG.runner, APP.CFG.python, APP.CFG.read_only, APP.CFG.lane = TMP / "projects", ROOT / "flow" / "run.py", sys.executable, False, 1
APP.CFG.incoming, APP.CFG.library, APP.CFG.assets = TMP / "incoming", TMP / "mine", TMP
APP.CFG.incoming.mkdir()
P.ASK = fake

lab = project(TMP / "projects" / "rig")
listed = {p["part"]: p for p in B.project_parts(lab)}
check("save screen: the library holder of a source that does not pass it on is ticked by itself with the source's terms, also when its record says "
      "share true; the guide of a source that does is not",
      [k for k, p in listed.items() if p["auto"]] == ["P02", "P03", "P04", "P05", "P07"] and listed["P05"]["why"] == HOLDER_TERMS and not listed["P06"]["auto"], listed)
drawn = APP.placeholders_of(lab, None)
words = json.dumps(seen[0]["parts"]) + seen[0]["prompt"] if seen else ""
check("draw: one agent session of the project's model, in a new folder outside the project that holds only the parts list; it gets the words and "
      "sizes of each part (name, what it does, maker, product, sizes, box size, body), never a path, a file name or a point of a shape",
      len(seen) == 1 and seen[0]["files"] == ["parts.json"] and not seen[0]["in"] and seen[0]["model"] == "opus" and (seen[0]["cap"], seen[0]["turns"]) == (3.0, 4)
      and [x["key"] for x in seen[0]["parts"]] == [f"M01_rig/opus/{k}" for k in ("P02", "P03", "P04", "P05", "P07")]
      and seen[0]["parts"][2]["size_mm"] == [round((h - l) * 1000, 3) for l, h in zip(*BLOCK)] and seen[0]["parts"][2]["body"] == "base"
      and seen[0]["parts"][2]["confirmed"] == ["60 x 20 x 35 mm"] and all("box_m" not in x and "reference" not in x for x in seen[0]["parts"])
      and not any(w in words for w in ("block.step", "input/vendor", str(lab), "holder.step", "\"p\":")), seen[:1])
mp = drawn["map"] or {}
key = lambda k: ("M01_rig", "opus", k)  # noqa: E731
turn = np.array(mp.get(key("P04"), {}).get("transform") or np.zeros((4, 4)))
check("placement: the file the maker's block came from is found in input/vendor, its hash kept, and the turn and shift that put its triangles onto "
      "the block as the CAD page draws it are found again (within 0.1 mm); a part whose file is not here has none",
      mp.get(key("P04"), {}).get("file") == "block.step" and mp[key("P04")]["sha256"] == B.file_sha(LBLOCK)
      and np.abs(turn[:3, :3] - TURN).max() < 2e-3 and np.abs((fp @ turn[:3, :3].T + turn[:3, 3]) - block[0]).max() < 1e-4
      and mp.get(key("P02"), {}).get("transform") is None and mp.get(key("P02"), {}).get("file") is None
      and mp[key("P03")]["mesh"] is None and all(mp[key(k)]["mesh"] for k in ("P02", "P04", "P05", "P07")), {k: {x: v.get(x) for x in ("file", "transform")} for k, v in mp.items()})

made = B.pack(lab, TMP / "rig.shape", placeholders=drawn["map"])
got = B.unpack(TMP / "rig.shape", TMP / "projects")
rig = "modules/M01_rig/opus/"
trace = {p["id"]: p for p in json.loads((got / rig / "work/trace.json").read_text(encoding="utf-8"))["parts"]}
check("save: the CAD record says what stands in for each (placeholder, or box where nothing could be drawn); the holder's copy says it may not be "
      "shared and why; the guide and the plate are as they were",
      [trace[k].get("shared_as") for k in ("P01", "P02", "P03", "P04", "P05", "P06", "P07")] == [None, "placeholder", "box", "placeholder", "placeholder", None, "placeholder"]
      and trace["P05"]["share"] is False and trace["P05"]["terms"] == HOLDER_TERMS and trace["P06"] == PARTS[5] and trace["P01"] == PARTS[0]
      and [(x["part"], x["as"]) for x in made["private"]] == [("P02", "placeholder"), ("P03", "box"), ("P04", "placeholder"), ("P05", "placeholder"), ("P07", "placeholder")],
      {k: (v.get("shared_as"), v.get("share"), v.get("terms")) for k, v in trace.items()})
side = {e["part"]: e for e in json.loads((got / "placeholders.json").read_text(encoding="utf-8"))}
doc = json.loads(zipfile.ZipFile(TMP / "rig.shape").read("manifest.json"))


def value(rel, root=got):
    return B.drawn((root / rel).read_bytes())[1]


def range_mesh(page, d, name):
    """The points and triangles a record of placeholders.json points at in a page."""
    if d["body"] is None:
        x = next(x for x in page["parts"] if x["name"] == name)
        p, i = P.unpack(x["visual"])
        return p, i
    b = next(b for b in page["bodies"] if b["name"] == d["body"])
    p, i = P.unpack(b["visual"])
    (v0, vn), (f0, fn) = d["vertex"], d["face"]
    return p[v0:v0 + vn], i[f0:f0 + fn] - v0


def ranges_right(root, entries):
    bad = []
    for e in entries:
        q, j = P.unpack(e["mesh"])
        for d in e["drawn"]:
            p, i = range_mesh(value(d["page"], root), d, e["name"])
            if p.shape != q.shape or not np.array_equal(p, q) or not np.array_equal(i, j):
                bad.append((e["part"], d["page"], d["body"]))
    return bad


pages = {rig + "work/parts_data.js": None, rig + "result/package/review/review_data.js": "base", rig + "round0/review/review_data.js": "base"}
check("save: placeholders.json lists each part that stays here, with where to get it (only http or https: the maker's page of the record, the BOM's "
      "for a given part), the file and its place, its box, what stands in and where its triangles are: in the parts page by name, in the motion "
      "review in the body it moves with; it is in the list of files",
      sorted(side) == ["P02", "P03", "P04", "P05", "P07"] and side["P02"]["url"] is None and side["P03"]["url"] == "https://www.hiwin.example/mgn12h"
      and side["P07"]["url"] == "https://sensa.example/get/s30" and side["P04"]["file"] == "block.step" and side["P04"]["transform"] == mp[key("P04")]["transform"]
      and side["P03"]["as"] == "box" and P.unpack(side["P03"]["mesh"])[0].shape == (8, 3) and side["P04"]["box"] == [BLOCK[0], BLOCK[1]]
      and all({d["page"]: d["body"] for d in side[k]["drawn"]} == (pages if k != "P03" else {**pages, rig + "result/package/review/review_data.js": "slide",
                                                                                                  rig + "round0/review/review_data.js": "slide"}) for k in side)
      and side["P02"]["product"] == "MGN12 rail" and side["P02"]["part_number"] == "MGN12" and "placeholders.json" in {f["path"] for f in doc["files"]}
      and not ranges_right(got, side.values()), (ranges_right(got, side.values()), {k: (e["url"], e["as"], [(d["page"][-24:], d["body"]) for d in e["drawn"]]) for k, e in side.items()}))
corners = {(round(b[i & 1][0], 6), round(b[i >> 1 & 1][1], 6), round(b[i >> 2 & 1][2], 6)) for b in (RAIL, CARRIAGE, HOLDER, SENSOR, BLOCK) for i in range(8)}
theirs = {tuple(round(float(v), 6) for v in q) for q in np.vstack([rail[0], carriage[0], holder[0], sensor[0], block[0]]).astype(np.float32)} - corners
left = [(rel, x["name"]) for rel in pages for x in (value(rel).get("parts") or []) + (value(rel).get("bodies") or []) for k in ("visual", "collision")
        if isinstance(x.get(k), dict) and theirs & {tuple(round(float(v), 6) for v in q) for q in P.unpack(x[k])[0]}]
check("save: no point of the parts that stay here is in the pages the viewer draws, check finds nothing, and the card and the list name them",
      not left and B.check(TMP / "rig.shape")["not_shared"] == [] and [x["part"] for x in doc["private"]] == ["P02", "P03", "P04", "P05", "P07"]
      and json.loads(zipfile.ZipFile(TMP / "rig.shape").read("card.json"))["boxed_parts"] == 5, left)

read = {f["path"]: (got / f["path"]).read_bytes() for f in doc["files"] if B.looked_at(f["path"])}
tampered = {**read, rig + "work/parts_data.js": (lab / rig / "work/parts_data.js").read_bytes()}
dense, out_of = json.loads(read["placeholders.json"]), json.loads(read["placeholders.json"])
cloud = np.array(HOLDER[0]) + np.random.default_rng(1).random((700, 3)) * (np.array(HOLDER[1]) - np.array(HOLDER[0]))
for doc_, mesh_ in ((dense, _mesh(cloud, np.array([[k, k + 1, k + 2] for k in range(0, 698, 3)]))), (out_of, _mesh(*solid([0.01, 0.2, 0.01], [0.08, 0.26, 0.05])))):
    next(e for e in doc_ if e["part"] == "P05")["mesh"] = mesh_  # more points than a placeholder has; a shape that reaches out of the holder's box
flagged = [B.not_shared_in(doc, {**read, "placeholders.json": json.dumps(x).encode()}) for x in (dense, out_of)]
check("check: a page that still holds the points of the parts is named, and so is a placeholders.json with a placeholder of more points than one has "
      "or reaching out of its part's box (with the pages its placeholder is in); the copy as made passes",
      B.not_shared_in(doc, read) == [] and B.not_shared_in(doc, tampered) == [rig + "work/parts_data.js"]
      and all(set(x) >= {"placeholders.json", rig + "work/parts_data.js"} for x in flagged), (B.not_shared_in(doc, tampered), flagged))

nothing = P.draw(P.parts_list(lab, [p for p in B.project_parts(lab) if p["auto"]]), "opus", ask=lambda *a: (None, None, "claude exit 1"))
broke = P.draw(P.parts_list(lab, [p for p in B.project_parts(lab) if p["auto"]]), "opus", ask=lambda *a: 1 / 0)
B.pack(lab, TMP / "boxes.shape", placeholders={k: {"mesh": None} for k in mp})
boxes = {p["id"]: p.get("shared_as") for p in json.loads((B.unpack(TMP / "boxes.shape", TMP / "opened") / rig / "work/trace.json").read_text(encoding="utf-8"))["parts"]}
check("draw: when the agent fails or no agent can be run, every part gets its box and the reason is kept; packed so, the records say box",
      not any(nothing["meshes"].values()) and nothing["error"] == "claude exit 1" and not any(broke["meshes"].values()) and "ZeroDivisionError" in broke["error"]
      and [boxes[k] for k in ("P02", "P03", "P04", "P05", "P07")] == ["box"] * 5 and B.check(TMP / "boxes.shape")["not_shared"] == [], (nothing["error"], broke["error"], boxes))
kept = B.pack(lab, TMP / "kept.shape", private=[])
kept_trace = {p["id"]: p for p in json.loads((B.unpack(TMP / "kept.shape", TMP / "opened") / rig / "work/trace.json").read_text(encoding="utf-8"))["parts"]}
check("save: a library holder the person keeps in still goes out marked share false with its source's terms, so check names the pages that hold it",
      not kept["private"] and kept_trace["P05"]["share"] is False and kept_trace["P05"]["terms"] == HOLDER_TERMS and "shared_as" not in kept_trace["P05"]
      and rig + "work/parts_data.js" in B.check(TMP / "kept.shape")["not_shared"], kept_trace["P05"])

bot = TMP / "projects" / "bot"
write(bot / "project.json", json.dumps({"name": "bot", "stages": {}, "modules": []}))
write(bot / "concept" / "design.json", json.dumps({"modules": [{"id": "M01", "asset": {"robot": "jaka_zu5"}},
                                                               {"id": "M02", "components": [{"provided_by": {"robot": "ufactory_xarm6", "part": "arm"}}]}]}))
write(bot / "system" / "scene.json", json.dumps({"modules": [{"id": "M03", "asset": {"robot": "yaskawa_nex4"}}, {"id": "M04", "asset": {"robot": "../x"}}]}))
bot_made = B.pack(bot, TMP / "bot.shape")
with zipfile.ZipFile(TMP / "bot.shape") as z:
    bot_doc, bot_card = json.loads(z.read("manifest.json")), json.loads(z.read("card.json"))
why = [{"kind": "robot", "robot": r, "why": "the maker's files carry no licence"} for r in ("jaka_zu5", "yaskawa_nex4")]
listed_robots = sorted(r for r in os.listdir(ROOT / "robots") if B.NAME.fullmatch(r) and B.unlicensed(r, ROOT))
check("robots: a project that uses a robot whose maker's files carry no licence (in its concept or its scene) is private only, and the list and "
      "what pack says tell which and why; a robot with a licence is not named; the catalog has 25 such robots, and 12 arms whose meshes come under "
      "terms of their own",
      bot_card["third_party"] == "private_only" and bot_doc["private_because"] == why and bot_made["private_because"] == why and bot_made["sharing"] == "private_only"
      and B.check(TMP / "bot.shape")["not_shared"] == [] and "private_because" not in doc and len(listed_robots) == 37
      and sum("no licence known" in B.unlicensed(r, ROOT) for r in listed_robots) == 12
      and {"jaka_zu5", "denso_cobotta_pro_900", "nvidia_carter_v1", "yaskawa_nhc12"} <= set(listed_robots), (bot_doc.get("private_because"), bot_card["third_party"], len(listed_robots)))

server = APP.ThreadingHTTPServer(("127.0.0.1", 0), APP.Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()


def ask(method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=300)
    c.request(method, path, body if isinstance(body, (bytes, type(None))) else json.dumps(body), headers or {})
    r = c.getresponse()
    data = r.read()
    return r.status, json.loads(data) if data else {}


seen.clear()
saved = ask("POST", "/api/p/rig/bundle", {"title": "t"})[1]
ask("POST", "/api/p/rig/bundle", {"id": saved.get("id")})
check("viewer: saving draws the placeholders first and says how many are drawn and how many are boxes; the agent's error is said only with a box",
      saved.get("placeholders") == {"drawn": 4, "boxes": 1, "left_out": 0, "error": None} and len(seen) == 1 and not list(APP.CFG.incoming.iterdir()), saved.get("placeholders"))

name, at = got.name, f"/api/p/{got.name}/placeholders"
first = ask("GET", at)[1]["parts"]
before = {e["part"]: e for e in json.loads((got / "placeholders.json").read_text(encoding="utf-8"))}
same = ask("POST", f"{at}?key=M01_rig/opus/P04&name=block.step", LBLOCK.read_bytes())
after = {e["part"]: e for e in json.loads((got / "placeholders.json").read_text(encoding="utf-8"))}
placed = [range_mesh(value(d["page"]), d, "Block")[0] for d in after["P04"]["drawn"]]
check("open: the list window gets each part with its maker, product, link and state; the same file the sender used is put on the block exactly where "
      "the sender's was, in every page, without a notice",
      [(x["key"], x["state"], x["as"]) for x in first][:2] == [("M01_rig/opus/P02", "open", "placeholder"), ("M01_rig/opus/P03", "open", "box")]
      and first[3]["file"] is None and first[2]["file"] == "block.step" and first[1]["url"] == "https://www.hiwin.example/mgn12h" and first[0]["url"] is None
      and same[0] == 200 and same[1]["how"] == "placed" and same[1]["notice"] is None and len(placed) == 3
      and all(p.shape == fp.shape and np.abs(p.min(0) - np.array(BLOCK[0])).max() < 1e-4 and np.abs(p.max(0) - np.array(BLOCK[1])).max() < 1e-4 for p in placed)
      and (got / "input" / "vendor" / "M01_rig_opus_P04_block.step").read_bytes() == LBLOCK.read_bytes(), (same, first[:2]))
moved = [(d["page"][-24:], before["P05"]["drawn"][n]["vertex"][0], d["vertex"][0]) for n, d in enumerate(after["P05"]["drawn"]) if d["body"]]
check("open: in the body the block moves with, the ranges of the placeholders after it move down by what was taken away, and every placeholder still "
      "is where its range says",
      not ranges_right(got, [e for k, e in after.items() if k != "P04"]) and moved and all(new < old for _, old, new in moved), (moved, ranges_right(got, after.values())))
t2 = {p["id"]: p for p in json.loads((got / rig / "work/trace.json").read_text(encoding="utf-8"))["parts"]}
check("open: the copy of the CAD record of the block no longer says a placeholder stands in; it says share false and who put the file in, so saved "
      "again it stays back",
      "shared_as" not in t2["P04"] and t2["P04"]["share"] is False and t2["P04"]["terms"] == P.PUT_BY and t2["P05"]["shared_as"] == "placeholder"
      and {p["part"]: p["auto"] for p in B.project_parts(got)}["P04"], t2["P04"])
cyl = step(TMP / "files" / "s30.step", ocp_cylinder(0, 0, 0, 13, 28))
other = ask("POST", f"{at}?key=M01_rig/opus/P07&name=s30.step", cyl.read_bytes())
sensed = [range_mesh(value(d["page"]), d, "Sensor")[0] for d in json.loads((got / "placeholders.json").read_text(encoding="utf-8"))[-1]["drawn"]]
centre = (np.array(SENSOR[0]) + np.array(SENSOR[1])) / 2
big = ask("POST", f"{at}?key=M01_rig/opus/P02&name=rail.step", step(TMP / "files" / "rail.step", ocp_box(0, 0, 0, 220, 22, 21)).read_bytes())
rails = [range_mesh(value(d["page"]), d, "Rail")[0] for d in json.loads((got / "placeholders.json").read_text(encoding="utf-8"))[0]["drawn"]]
check("open: another file of about the size of the part is put into its box by its size, centred (made smaller where it is larger than the box), "
      "with a notice to check it",
      other[0] == 200 and other[1]["how"] == "fitted" and "based on its size" in other[1]["notice"] and "Check the placement." in other[1]["notice"] and len(sensed) == 3
      and all(np.abs((p.min(0) + p.max(0)) / 2 - centre).max() < 1e-6 for p in sensed) and big[0] == 200 and "scaled it down slightly to fit" in big[1]["notice"]
      and all((p.min(0) >= np.array(RAIL[0]) - 1e-6).all() and (p.max(0) <= np.array(RAIL[1]) + 1e-6).all() for p in rails)
      and [x["state"] for x in other[1]["parts"] if x["key"].endswith(("P04", "P07"))] == ["placed", "fitted"], (other, big))
far = step(TMP / "files" / "plate.step", ocp_box(0, 0, 0, 200, 200, 5))
untouched = {rel: (got / rel).read_bytes() for rel in pages}
refused = [ask("POST", f"{at}?key=M01_rig/opus/P05&name=plate.step", far.read_bytes()),
           ask("POST", f"{at}?key=M01_rig/opus/P05&name=holder.stl", b"solid x\nendsolid x\n"),
           ask("POST", f"{at}?key=M01_rig/opus/P05&name=holder.step", b"ISO-10303-21; not a real one"),
           ask("POST", f"{at}?key=M01_rig/opus/P99&name=holder.step", far.read_bytes()),
           ask("POST", f"{at}?key=M01_rig/opus/P05&name=..%2F..%2Fx.step", far.read_bytes())]
APP.MAX_UPLOAD, was = 4096, APP.MAX_UPLOAD
refused.append(ask("POST", f"{at}?key=M01_rig/opus/P05&name=big.step", b"x" * 5000))
APP.MAX_UPLOAD = was
check("open: a file far off the part's size, a file that is not STEP (by its name or its inside), a part not in the list and a file larger than "
      "allowed are refused with a reason, and nothing changes",
      [r[0] for r in refused] == [400] * 6 and "don't match" in refused[0][1]["error"] and "STEP" in refused[1][1]["error"] and "Unable to read" in refused[2][1]["error"]
      and "isn't on the placeholder list" in refused[3][1]["error"] and "exceeds" in refused[5][1]["error"]
      and untouched == {rel: (got / rel).read_bytes() for rel in pages}
      and sorted(os.listdir(got / "input" / "vendor")) == ["M01_rig_opus_P02_rail.step", "M01_rig_opus_P04_block.step", "M01_rig_opus_P07_s30.step"]
      and {x["key"]: x["state"] for x in ask("GET", at)[1]["parts"]}["M01_rig/opus/P05"] == "open", [(r[0], r[1].get("error")) for r in refused])
evil = json.loads((got / "placeholders.json").read_text(encoding="utf-8"))
evil[0]["url"], evil[1]["url"] = "javascript:alert(1)", "data:text/html,x"
write(got / "placeholders.json", json.dumps(evil))
shown = ask("GET", at)[1]["parts"]
check("open: the list window never gets an address that is not http or https, even from a changed placeholders.json; other writes to a received "
      "project are still refused, and a project of one's own has no placeholders to replace",
      shown[0]["url"] is None and shown[1]["url"] is None and ask("POST", f"/api/p/{name}/vendor?key=M01:P04&name=x.step", b"x")[0] == 403
      and ask("POST", "/api/p/rig/placeholders?key=M01_rig/opus/P04&name=block.step", LBLOCK.read_bytes())[0] == 403
      and ask("GET", "/api/p/rig/placeholders")[1] == {"parts": []}, shown[:2])
server.shutdown()

ask_ = P.agent()
import review as RV  # noqa: E402  (on the path once agent() ran)
seen, real = {}, RV._ask
RV._ask = lambda folder, model, prompt, rec, cap, turns: (seen.update(tools=list(RV.TOOLS), model=model), ("{}", 0.0, None))[1]
try:
    ask_(TMP, "gpt", "draw", TMP / "answer.json", 1.0, 1)
finally:
    RV._ask = real
check("draw: the agent session gets no tool at all (it cannot open the maker's files) and is a Claude session, and the review's tools come back after",
      seen == {"tools": [], "model": "opus"} and RV.TOOLS == ["Read", "Grep", "Glob"], (seen, RV.TOOLS))
shutil.rmtree(TMP, ignore_errors=True)
print(json.dumps({"passed": sum(ok), "total": len(ok)}))
sys.exit(0 if all(ok) else 1)
