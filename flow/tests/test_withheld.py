"""A part that may not be shared stays on this computer when the project is saved as a .shape file: a box of its outer size stands in for it."""
import hashlib
import http.client
import importlib.util
import json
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
from cadtwin.rigid.review import _mesh  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="shape_withheld_")).resolve()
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


PLATE, RAIL, CARRIAGE = ([0, 0, 0], [0.4, 0.3, 0.01]), ([0.1, 0.1, 0.01], [0.3, 0.12, 0.03]), ([0.15, 0.095, 0.03], [0.2, 0.125, 0.05])
GROOVE, BLOCK = [[0.2, 0.11, 0.025], [0.12, 0.105, 0.02]], [[0.17, 0.11, 0.04]]  # what only the maker's model has
plate, rail, carriage = solid(*PLATE), solid(*RAIL, GROOVE), solid(*CARRIAGE, BLOCK)
PARTS = [{"id": "P01", "name": "Base plate", "source": "make", "model": "designed", "box_m": [PLATE[0], PLATE[1]]},
         {"id": "P02", "name": "Rail", "source": "buy", "maker": "HIWIN", "part_number": "MGN12", "model": "official", "terms": "maker's terms", "share": False,
          "box_m": [RAIL[0], RAIL[1]]},
         {"id": "P03", "name": "Carriage", "source": "buy", "maker": "HIWIN", "part_number": "MGN12", "model": "official", "box_m": [CARRIAGE[0], CARRIAGE[1]]}]
REVIEW = {"schema": "cadtwin_review.v1", "joints": [{"name": "slide", "type": "prismatic", "parent": "base", "child": "slide", "axis": [1, 0, 0]}],
          "bodies": [{"name": "base", "leaves": 2, "leaf_names": ["Base plate", "Rail"], "visual": _mesh(*joined(plate, rail)), "collision": _mesh(*rail)},
                     {"name": "slide", "leaves": 1, "leaf_names": ["Carriage"], "visual": _mesh(*carriage), "collision": None}]}
BOM = "id,name,quantity,pieces,share\nP01,Base plate,1,P01,\nP02,MGN12 rail,1,P02; P03,no\n"  # the carriage is a piece of the rail's row


def project(p, share="kept", cr=False):
    """share: "kept" as PARTS says; otherwise the `share` the bought parts' records carry (None: left out), with no BOM row marked no."""
    rig, free = p / "modules" / "M01_rig" / "opus", p / "modules" / "M02_free" / "opus"
    write(p / "project.json", json.dumps({"name": p.name, "stages": {}, "modules": [
        {"id": "M01", "name": "rig", "folder": "modules/M01_rig", "cad": {"trace": "modules/M01_rig/opus/work/trace.json", "parts": "modules/M01_rig/opus/work/parts_data.js",
                                                                      "review": "modules/M01_rig/opus/round0/review/review.html"},
         "sim": {"review": "modules/M01_rig/opus/result/package/review/review.html", "package": "modules/M01_rig/opus/result/package"}},
        {"id": "M02", "name": "free", "folder": "modules/M02_free", "cad": {"parts": "modules/M02_free/opus/work/parts_data.js"}}]}))
    parts = [dict(x) for x in PARTS] if share == "kept" else [
        {**{k: v for k, v in x.items() if k != "share"}, **({"share": share} if share is not None and x["source"] == "buy" else {})} for x in PARTS]
    bom = BOM if share == "kept" else BOM.replace(",no\n", ",yes\n" if share is True else ",\n")
    write(rig / "work" / "trace.json", json.dumps({"schema": "trace", "parts": parts}, indent=1))
    write(rig / "bom.csv", bom.replace("\n", "\r") if cr else bom)
    write(rig / "work" / "parts_data.js", js("CADTWIN_PARTS", {"schema": "cadtwin.parts.v1", "parts": [
        {"name": "Base plate", "visual": _mesh(*plate)}, {"name": "Rail", "visual": _mesh(*rail)}, {"name": "Carriage", "visual": _mesh(*carriage)}]}))
    for page in ("result/package/review", "round0/review", "work/review_build_0/package/contract/review"):
        write(rig / page / "review_data.js", js("CADTWIN_REVIEW", REVIEW))
        write(rig / page / "review.html", "<script src='review_data.js'></script>")
        write(rig / page / "three.min.js", "var THREE = {};")
    write(rig / "M01_rig_revised.step", "ISO-10303-21; the rail of the maker")
    write(rig / "result" / "package" / "base.urdf", "<robot name='base'><link name='base'/></robot>")
    write(rig / "result" / "package" / "meshes" / "base_visual.stl", b"solid rail\0\1\2")
    write(rig / "result" / "package" / "meshes" / "base_c000.obj", "v 0.2 0.11 0.025\n")
    write(rig / "work" / "inventory" / "shapes" / "P02.brep", "DBRep rail")
    write(rig / "work" / "vendor" / "mgn12.step", "ISO-10303-21; fetched")
    write(p / "input" / "vendor" / "mgn12.step", "ISO-10303-21; given")
    write(p / "input" / "vendor" / "mgn12.pdf", "%PDF- data sheet")
    write(free / "work" / "trace.json", json.dumps({"parts": [{"id": "P01", "name": "Stand", "box_m": [[0, 0, 0], [0.1, 0.1, 0.1]]}]}))
    write(free / "work" / "parts_data.js", js("CADTWIN_PARTS", {"parts": [{"name": "Stand", "visual": _mesh(*solid([0.1, 0.1, 0.01], [0.3, 0.12, 0.03]))}]}))
    write(free / "M02_free_revised.step", "ISO-10303-21; a stand")
    write(p / "system" / "scene.json", json.dumps({"modules": [{"id": "M01", "review_data": "modules/M01_rig/opus/result/package/review/review_data.js"}]}))
    for who in ("M01_base", "M02_base"):
        write(p / "system" / "isaac" / "results" / "usd" / "system" / who / "base.usda", "#usda 1.0\npoint3f[] points = [(0.2, 0.11, 0.025)]\n")
    write(p / "system" / "isaac" / "results" / "usd" / "system" / "scene.usda", "#usda 1.0\n")
    write(p / "system" / "isaac" / "results" / "system.mp4", b"\0\0\0\x18ftypisom")
    with zipfile.ZipFile(p / "system" / "assets.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in (("scene.json", "{}"), ("modules/M01_rig/base.urdf", "<robot name='base'/>"), ("modules/M01_rig/meshes/base_visual.stl", b"solid rail\0"),
                           ("modules/M01_rig/review/review_data.js", js("CADTWIN_REVIEW", REVIEW)), ("modules/M02_free/meshes/base_visual.stl", b"solid stand\0")):
            z.writestr(zipfile.ZipInfo(name, (2026, 12, 17, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
    return p


def points(data):
    """Every point of the meshes of a page's data, by part or body."""
    kind, value = B.drawn(data)
    out = {}
    for x in (value.get("parts") or []) + (value.get("bodies") or []):
        for k in ("visual", "collision"):
            if isinstance(x.get(k), dict):
                p, i = B.unpack_mesh(x[k])
                out.setdefault(x["name"], []).extend(tuple(round(v, 6) for v in p[3 * n:3 * n + 3]) for n in range(len(p) // 3))
    return out


def corners(box):
    return {(round(box[a][0], 6), round(box[b][1], 6), round(box[c][2], 6)) for a in (0, 1) for b in (0, 1) for c in (0, 1)}


def manifest(f):
    with zipfile.ZipFile(f) as z:
        return json.loads(z.read("manifest.json")), json.loads(z.read("card.json"))


lab = project(TMP / "projects" / "lab")
before = {p: p.read_bytes() for p in lab.rglob("*") if p.is_file()}
listed = {(p["id"], p["part"]): p for p in B.project_parts(lab)}
check("save screen: every part is listed with its module, maker and why; the rail (its terms) and the carriage (the BOM row of the same product) are ticked by themselves",
      [k for k, p in listed.items() if p["auto"]] == [("M01", "P02"), ("M01", "P03")] and listed[("M01", "P02")]["why"] == "maker's terms"
      and listed[("M01", "P03")]["why"] and listed[("M01", "P02")]["maker"] == "HIWIN" and not listed[("M02", "P01")]["auto"], listed)
made = B.pack(lab, TMP / "lab.shape")
got = B.unpack(TMP / "lab.shape", TMP / "opened")
doc, card = manifest(TMP / "lab.shape")
why = {x["path"]: x["reason"] for x in doc["left_out"]}
rig = "modules/M01_rig/opus/"
gone = [rig + x for x in ("M01_rig_revised.step", "result/package/meshes/base_visual.stl", "result/package/meshes/base_c000.obj", "work/inventory/shapes/P02.brep",
                          "work/review_build_0/package/contract/review/review_data.js")] + ["system/isaac/results/usd/system/M01_base/base.usda",
                                                                                           "system/isaac/results/usd/system/scene.usda"]
check("save: the project stays as it was; every other file of the module that holds the shape of parts, the copy of a page not in use, the Isaac scene "
      "of the module and of the whole system are left out and named so in the list",
      before == {p: p.read_bytes() for p in lab.rglob("*") if p.is_file()} and all(not (got / x).exists() and why.get(x) == B.NOT_SHARED for x in gone)
      and (got / rig / "result/package/base.urdf").is_file() and (got / "system/isaac/results/system.mp4").is_file(), (why, [x for x in gone if (got / x).exists()]))
seen = {rel: points((got / rel).read_bytes()) for rel in (rig + "work/parts_data.js", rig + "result/package/review/review_data.js", rig + "round0/review/review_data.js")}
theirs = {tuple(round(v, 6) for v in q) for q in np.vstack([rail[0], carriage[0]])} - corners(RAIL) - corners(CARRIAGE)
left = [(rel, n) for rel, x in seen.items() for n, q in x.items() if theirs & set(q)]
check("save: no point of the maker's rail or carriage is in the pages the viewer draws", not left and all(seen.values()), left)
parts_ = seen[rig + "work/parts_data.js"]
body = seen[rig + "result/package/review/review_data.js"]
check("save: a box of the outer size of each stands in for it: in the parts of the CAD view by its name, in the review of the motion on the body that "
      "holds it (the carriage on the slide that moves); what is not of them stays",
      set(parts_["Rail"]) == corners(RAIL) and set(parts_["Carriage"]) == corners(CARRIAGE) and set(parts_["Base plate"]) == {tuple(round(v, 6) for v in q) for q in plate[0]}
      and corners(RAIL) <= set(body["base"]) and set(body["slide"]) == corners(CARRIAGE) and corners(PLATE) <= set(body["base"]), (parts_, body))
trace = json.loads((got / rig / "work/trace.json").read_text(encoding="utf-8"))
with zipfile.ZipFile(got / "system" / "assets.zip") as z:
    members = z.namelist()
free = "modules/M02_free/opus/"
check("save: the CAD record says a box stands in for the two, the archive of the assets keeps no mesh or page of the module, and the other module is as it is",
      [p.get("shared_as") for p in trace["parts"]] == [None, "box", "box"] and members == ["scene.json", "modules/M01_rig/base.urdf", "modules/M02_free/meshes/base_visual.stl"]
      and all((got / x).read_bytes() == (lab / x).read_bytes() for x in (free + "work/parts_data.js", free + "M02_free_revised.step", "system/isaac/results/usd/system/M02_base/base.usda")),
      (trace["parts"], members))
check("save: the list, the card and what pack says name the two parts; check finds nothing left of them",
      [(x["id"], x["part"]) for x in doc["private"]] == [("M01", "P02"), ("M01", "P03")] and card["boxed_parts"] == 2
      and [x["name"] for x in made["private"]] == ["Rail", "Carriage"] and B.check(TMP / "lab.shape")["not_shared"] == [], (doc.get("private"), card, made["private"]))

kept = B.pack(lab, TMP / "kept.shape", private=[])
flagged = B.check(TMP / "kept.shape")["not_shared"]
check("check: a file that kept them (every part unticked) is named not shareable, the pages by the points of the parts in them",
      not kept["private"] and {rig + "M01_rig_revised.step", rig + "work/parts_data.js", rig + "result/package/review/review_data.js",
                               "system/assets.zip > modules/M01_rig/meshes/base_visual.stl"} <= set(flagged), flagged)
mine = B.pack(lab, TMP / "mine.shape", private=[{"module": "M01_rig", "model": "opus", "part": "P02"}, {"module": "M01", "part": "P01"}])
doc2, _ = manifest(TMP / "mine.shape")
check("save: the choice of the save screen goes to the pack (a part added, one taken away); check still names the one taken away, which its BOM row marks",
      [x["part"] for x in doc2["private"]] == ["P01", "P02"] and rig + "work/parts_data.js" in B.check(TMP / "mine.shape")["not_shared"], doc2.get("private"))
with_them = B.pack(lab, TMP / "third.shape", third_party=True)
doc3, _ = manifest(TMP / "third.shape")
names3 = {f["path"] for f in doc3["files"]}
check("save: with the files of others kept, the CAD given or fetched for a bought part still stays here; its data sheet goes in",
      "input/vendor/mgn12.pdf" in names3 and not {"input/vendor/mgn12.step", rig + "work/vendor/mgn12.step"} & names3 and B.check(TMP / "third.shape")["not_shared"] == [], names3)

open_ = project(TMP / "projects" / "open", share=True)
plain = B.pack(open_, TMP / "open.shape")
doc4, card4 = manifest(TMP / "open.shape")
# the manifest of this project as the packer of e8be116 makes it, before a maker's part needed `share` true to go in
check("save: a project whose maker's parts say share true is packed exactly as before: the same manifest, nothing named or boxed",
      hashlib.sha256(json.dumps(doc4, sort_keys=True).encode()).hexdigest() == "87bcb68f132c17ec9045197c41ab5c2ddd7ce6c6bea2465549112bd05ad5f228" and "boxed_parts" not in card4 and plain["private"] == []
      and B.check(TMP / "open.shape")["not_shared"] == [], hashlib.sha256(json.dumps(doc4, sort_keys=True).encode()).hexdigest())

check("share: a part stays here when its record says share false (or the word false or no), or when it is a maker's or a given model whose record "
      "does not say share true",
      [B.kept_back(p) for p in ({"model": "official"}, {"model": "official", "share": "false"}, {"model": "supplied", "share": "yes"}, {"model": "official", "share": True},
                                {"model": "designed"}, {"model": "library", "share": "no"}, {"model": "generated", "share": False}, {"model": "supplied", "share": True})]
      == [True, True, True, False, False, True, True, False])
seen_ = []
for name, said in (("bare", None), ("words", "false")):
    B.pack(project(TMP / "projects" / name, share=said), TMP / f"{name}.shape")
    B.pack(TMP / "projects" / name, TMP / f"{name}_all.shape", private=[])
    trace_ = json.loads((B.unpack(TMP / f"{name}.shape", TMP / "opened") / rig / "work/trace.json").read_text(encoding="utf-8"))
    seen_.append(([p.get("shared_as") for p in trace_["parts"]], B.check(TMP / f"{name}.shape")["not_shared"], bool(B.check(TMP / f"{name}_all.shape")["not_shared"])))
check("save: a maker's part whose record leaves share out, or writes it as the word false, is boxed like one marked false (no BOM row marks it); "
      "check finds nothing left of it, and names a file that kept it", seen_ == [([None, "box", "box"], [], True)] * 2, seen_)
B.pack(project(TMP / "projects" / "cr", cr=True), TMP / "cr.shape")
doc5, _ = manifest(TMP / "cr.shape")
check("save and check: a BOM whose lines end in CR alone, as old Mac spreadsheets write them, is read like any other and check does not stop",
      B.bom_not_shared(BOM.replace("\n", "\r")) == {"P02", "P03"} and [(x["id"], x["part"]) for x in doc5["private"]] == [("M01", "P02"), ("M01", "P03")]
      and B.check(TMP / "cr.shape")["not_shared"] == [], doc5.get("private"))
check("check: a record nested too deep to read counts as one that cannot be read, and the check goes on",
      B.not_shared_in({"files": [], "zips": []}, {"project.json": b"[" * 200000, "modules/M01_rig/opus/work/trace.json": b"[" * 200000}) == [])

spec = importlib.util.spec_from_file_location("shape_app", ROOT / "ui" / "app.py")
APP = importlib.util.module_from_spec(spec)
spec.loader.exec_module(APP)
APP.CFG.projects, APP.CFG.runner, APP.CFG.python, APP.CFG.read_only, APP.CFG.lane = TMP / "projects", ROOT / "flow" / "run.py", sys.executable, False, 1
APP.CFG.incoming, APP.CFG.library, APP.CFG.assets = TMP / "incoming", TMP / "mine", TMP
APP.CFG.incoming.mkdir()
APP.PLACEHOLDER.ASK = lambda *a: ("{}", 0.0, None)  # no agent session in a test: the boxes stand in
server = APP.ThreadingHTTPServer(("127.0.0.1", 0), APP.Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()


def ask(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=120)
    c.request(method, path, json.dumps(body) if body is not None else None)
    r = c.getresponse()
    return r.status, json.loads(r.read() or b"{}")


shown = ask("GET", "/api/p/lab/parts")[1]["parts"]
auto, chosen = ask("POST", "/api/p/lab/bundle", {"title": "t"})[1], ask("POST", "/api/p/lab/bundle", {"title": "t", "private": [{"module": "M01_rig", "model": "opus", "part": "P02"}]})[1]
for x in (auto, chosen):
    ask("POST", "/api/p/lab/bundle", {"id": x["id"]})
check("viewer: the save screen gets the parts with those that may not be shared ticked, and what the person keeps ticked is what the pack leaves out",
      [p["part"] for p in shown if p["auto"]] == ["P02", "P03"] and [p["name"] for p in auto["private"]] == ["Rail", "Carriage"]
      and [p["name"] for p in chosen["private"]] == ["Rail"] and not list(APP.CFG.incoming.iterdir()) and ask("GET", "/api/p/none/parts")[0] == 404, (auto.get("private"), chosen.get("private")))
server.shutdown()
shutil.rmtree(TMP, ignore_errors=True)
print(json.dumps({"passed": sum(ok), "total": len(ok)}))
sys.exit(0 if all(ok) else 1)
