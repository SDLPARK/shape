"""The shapes of a file for somebody who helps: as they are for a company it is sent to, and for a website a box for each maker's part, the holes
and the inside of the other parts filled in, and nothing that is closed in. Each hole here has a radius of its own, which is looked for in the file."""
import csv
import io
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import numpy as np
from OCP.BRep import BRep_Builder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
from OCP.TopoDS import TopoDS_Compound

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "ui"), str(ROOT / "flow"), str(ROOT / "2_cad")]
import bundle as B  # noqa: E402
import cadkit as K  # noqa: E402
import excerpt as X  # noqa: E402
import plain_shape as S  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="shape_plain_")).resolve()
HOLE, POCKET, VOID, BORE, MAKER, INNER = 3.217, 5.813, 4.129, 2.371, 6.547, 1.933
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def round_hole(shape, r, at, h):
    return K.cut(shape, K.cylinder(2 * r, h, at))


def together(*shapes):
    out, builder = TopoDS_Compound(), BRep_Builder()
    builder.MakeCompound(out)
    for s in shapes:
        builder.Add(out, s)
    return out


def plate():
    """A plate with a through hole, a pocket, a hollow inside, a pin with a bore, and a slot that is open at the side."""
    s = round_hole(round_hole(K.box(100, 60, 20), HOLE, (20, 20, -1), 30), POCKET, (50, 20, 12), 30)
    s = K.fuse(K.cut(s, K.sphere(2 * VOID, (75, 20, 8))), K.cylinder(16, 15, (20, 45, 20)))
    return K.cut(round_hole(s, BORE, (20, 45, 25), 30), K.box(20, 10, 30, (90, 40, -5)))


def tube():
    """Open at both ends, with a notch in one of them and a window in the wall: nothing here can be filled in."""
    s = K.cut(K.cylinder(136, 210), K.cylinder(130, 230, (0, 0, -1)))
    return K.moved(K.cut(K.cut(s, K.box(20, 68, 21.5, (58, -35.5, -0.5))), K.box(20, 66, 154, (-76, -33, 11))), 400, 0, 0)


def parts():
    walls = {"wall bottom": K.box(60, 60, 3, (200, 0, 0)), "wall top": K.box(60, 60, 3, (200, 0, 57)), "wall left": K.box(3, 60, 54, (200, 0, 3)),
             "wall right": K.box(3, 60, 54, (257, 0, 3)), "wall front": K.box(54, 3, 54, (203, 0, 3)), "wall back": K.box(54, 3, 54, (203, 57, 3))}
    return {"Plate": plate(), "Bracket": round_hole(K.box(40, 40, 10, (0, 100, 0)), HOLE + 1, (20, 120, -1), 20), "Motor": round_hole(K.box(42, 42, 50, (0, 200, 0)), MAKER, (21, 221, 30), 40),
            "Tube": tube(), **walls, "Controller": round_hole(K.box(20, 20, 20, (220, 20, 20)), INNER, (230, 30, 19), 30)}


def project():
    root, mods = TMP / "cell", []
    for i, shapes in (("M01", parts()), ("M02", {"Other": K.box(5, 5, 5)})):
        base, M = f"modules/{i}_part/opus", K.Module(i)
        for n, s in shapes.items():
            M.add(n, s)
        (root / base / "work").mkdir(parents=True)
        M.save(root / base / f"{i}.step", manifest=TMP / "parts.json")
        rows = [{"id": f"P{k:02d}", "name": n, "source": "buy" if n == "Motor" else "make", "function": "lid over the controller" if n == "wall top" else "=part of it", "method": f"milled, for {n}", "mass_g": 12.5,
                 "box_m": np.round(np.reshape(K.bbox(s), (2, 3)) / 1000, 5).tolist(), **({"model": "supplied", "maker": "Motor Works", "share": False} if n == "Motor" else {"model": "designed"})}
                for k, (n, s) in enumerate(shapes.items(), 1)]
        (root / base / "work/trace.json").write_text(json.dumps({"schema": "cadtwin.trace.v3", "module": i, "parts": rows}), encoding="utf-8")
        out = io.StringIO()
        table = csv.DictWriter(out, ["id", "pieces", "name", "function", "maker", "method", "model", "share"], extrasaction="ignore", lineterminator="\n")
        table.writeheader()
        table.writerows([{**r, "share": "no" if r["name"] == "Motor" else ""} for r in rows[:-2]] + [{**rows[-1], "id": "P90", "name": "wall and controller", "pieces": f"{rows[-2]['id']}; {rows[-1]['id']}"}] if i == "M01" else rows)
        (root / base / "bom.csv").write_text(out.getvalue(), encoding="utf-8")
        S.part_mesh.write(S.part_mesh.meshes(root / base / f"{i}.step"), S.np.eye(3).tolist(), root / base / "work/parts_data.js")
        mods.append({"id": i, "name": f"{i.lower()} unit", "folder": f"modules/{i}_part", "state": "done", "cad": {"status": "done", "step": f"{base}/{i}.step", "trace": f"{base}/work/trace.json",
                                                                                                             "bom": f"{base}/bom.csv", "parts": f"{base}/work/parts_data.js"}})
    (root / "project.json").write_text(json.dumps({"schema": "shape.project.v1", "name": "cell", "modules": mods, "stages": {}}), encoding="utf-8")
    return root


def make(root, name, **more):
    out = TMP / name
    out.unlink(missing_ok=True)
    return out, X.make(root, out, ["M01"], "A part", "Can you make this?", "solve", **more)


def radii(step: bytes) -> set:
    text = step.decode("latin-1").replace("\n", "")
    return {r for r in (HOLE, HOLE + 1, POCKET, VOID, BORE, MAKER, INNER) if f",{r:.3f}" in text or f",{r:.4f}".rstrip("0") in text}


def main():
    s, closed, left = S.filled(S.items(plate(), TopAbs_SOLID)[0])
    check("a hole, a pocket, a hollow and the bore of a pin are filled in", s is not None and closed == 4 and left == 0 and abs(K.volume(s) - (100 * 60 * 20 - 10 * 10 * 20 + np.pi * 64 * 15)) < 1, f"{closed} {s and K.volume(s)}")
    check("the pin and the slot at the side stay", np.allclose(K.bbox(s), [0, 0, 0, 100, 60, 35], atol=0.01))
    check("a second time there is nothing to fill in", S.filled(s)[1] == 0)
    rod, bar, wide = K.cylinder(40, 60), K.box(100, 60, 20), K.cut(K.box(60, 60, 60), K.box(50, 50, 50, (5, 5, 5)))
    two = BRepAlgoAPI_Fuse(K.box(50, 60, 20), K.box(50, 60, 20, (50, 0, 0))).Shape()
    pin, slot = K.cylinder(6, 30, (-28, 0, 30), "x"), K.box(60, 4, 9, (0, -2, 20))
    same = lambda s, full: s is not None and abs(K.volume(s) - K.volume(full)) < 0.5 and K.volume(K.cut(full, s)) < 0.5  # noqa: E731
    check("a hole across the seam of a rod, through and blind", all(same(S.outside(K.cut(rod, K.cylinder(5, n, (-30, 0, 30), "x"))), rod) and same(S.outside(K.cut(rod, K.cylinder(5, n, (30 - n, 0, 30), "x"))), rod) for n in (60, 25)))
    check("a window and a pocket with corners across the seam", all(same(S.outside(K.cut(rod, K.moved(slot, x, 0, 0))), rod) for x in (-30, 5)))
    check("a pin on the axis of such a hole, on the other side, stays", same(S.outside(K.cut(K.fuse(rod, pin), K.cylinder(8, 25, (5, 0, 30), "x"))), K.fuse(rod, pin)))
    hose, long = K.tube([(0, 0, 0), (100, 0, 0), (100, 80, 0)], 8, 25), K.cylinder(30, 60, (60, 0, 0), "x")
    check("a bent hose is not touched, and the bore of a long part is filled in", S.outside(hose) is hose and same(S.outside(K.cut(K.fuse(long, K.box(8, 36, 36, (60, -18, -18))), K.cylinder(9, 80, (50, 0, 0), "x"))), K.fuse(long, K.box(8, 36, 36, (60, -18, -18)))))
    check("a hole across two faces of one plane", len(S.items(two, TopAbs_FACE)) > 6 and same(S.outside(round_hole(two, 4, (50, 30, -1), 30)), bar))
    check("what is inside another solid of the same part, and a loose face", same(S.outside(together(wide, K.cylinder(3, 30, (30, 30, 10)))), K.box(60, 60, 60)) and same(S.outside(together(bar, S.items(rod, TopAbs_FACE)[0])), bar))
    check("a part without a hole is not touched", S.outside(rod) is rod)
    two_holes = round_hole(round_hole(K.box(60, 40, 10), 3, (15, 20, -1), 12), 6, (42, 20, -1), 12)
    around, S.around = S.around, lambda new, old: around(new, old) and K.volume(new) - K.volume(old) < 1000  # an opening that cannot be closed: the wide one
    try:
        left: list = []
        got = S.outside(together(two_holes, K.box(5, 5, 5, (100, 0, 0))), left)
        check("an opening that cannot be closed stays, the others are filled in, and it is told", left[0] > 0 and left[1] == 0 and len(S.items(got, TopAbs_SOLID)) == 2
              and same(got, together(round_hole(K.box(60, 40, 10), 6, (42, 20, -1), 12), K.box(5, 5, 5, (100, 0, 0)))), str(left))
    finally:
        S.around = around
    filled, S.filled = S.filled, lambda solid, *a: (None, 0, 0) if len(S.items(solid, TopAbs_FACE)) > 7 else filled(solid, *a)
    try:
        got = S.outside(together(two_holes, round_hole(K.box(20, 20, 20, (100, 0, 0)), 3, (110, 10, -1), 30)))
        check("one piece that cannot be filled in is a box, not the whole part", same(got, together(K.box(60, 40, 10), K.box(20, 20, 20, (100, 0, 0)))) and S.outside(two_holes) is None)
    finally:
        S.filled = filled
    boxes = S.part_mesh.meshes_of(list(parts().items()))
    check("a part in a closed box is closed in", S.closed_in(boxes) == ["Controller"], str(S.closed_in(boxes)))
    del boxes["wall front"]
    check("and not when a side is open", S.closed_in(boxes) == [])

    said = X.Veil({"design": "a word"}).step("HEADER;FILE_NAME('D:\\\\jobs\\\\acme\\\\M01.step','');FILE_SCHEMA(('AUTOMOTIVE_DESIGN') /* D:\\acme */);ENDSEC;PRODUCT('M:/F adapter 1/2 inch');PRODUCT('/mnt/acme/a.step');PRODUCT('own design');PRODUCT('C:\\\\Users\\\\me\\\\grip');PRODUCT('\\X2\\BD80\\X0\\ a.step');")
    check("a STEP file keeps its kind and the names of its parts, and tells no folder", said == "HEADER;FILE_NAME('M01.step','');FILE_SCHEMA(('AUTOMOTIVE_DESIGN') );ENDSEC;PRODUCT('M:/F adapter 1/2 inch');PRODUCT('a.step');PRODUCT('own [hidden]');PRODUCT('grip');PRODUCT('\\X2\\BD80\\X0\\ a.step');", said)
    ask = lambda names, known: X.unknown("ADVANCED_FACE " + " ".join(f"PRODUCT('{n}','')" for n in names), [{"id": "P01", "name": n} for n in known], ("M01", "capper", "grip"))  # noqa: E731
    check("a part that no record speaks of is found, also one with the name of the module or of the file", ask(["grip"], []) and ask(["M01", "M01 Gear", "Axle"], ["Axle"]) and ask(["M01", "Axle", "Axle"], ["Axle"]) and ask(["M01", "Gear", "Axle"], ["Axle"]))
    check("and the name of the whole is none", not ask(["M01 Capper", "Axle"], ["Axle"]))

    root = project()
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    everything = {HOLE, HOLE + 1, POCKET, VOID, BORE, MAKER, INNER}
    was = (root / "modules/M01_part/opus/M01.step").read_bytes()
    check("the radii are in the STEP of the project", radii(was) == everything, str(radii(was)))

    file, got = make(root, "a.zip", direct=True)
    with zipfile.ZipFile(file) as z:
        inside = {n: z.read(n) for n in z.namelist()}
    check("for a company: a ZIP with the question, the STEP and the parts list", sorted(inside) == ["M01/M01.step", "M01/parts.csv", "question.txt"] and inside["question.txt"].decode() == "A part\n\nCan you make this?\n", str(sorted(inside)))
    check("every shape is as it is, the maker's too, and the person is told which are a maker's", radii(inside["M01/M01.step"]) == everything and got["shapes"]["makers"] == ["Motor"] and got["sharing"] == "none", str(got["shapes"]))
    rows = list(csv.DictReader(io.StringIO(inside["M01/parts.csv"].decode("utf-8-sig"))))
    check("the parts list says how the parts are made, no cell is a formula, and nothing of sharing", rows[0]["method"] == "milled, for Plate" and rows[0]["function"] == "'=part of it" and not {"share", "model"} & set(rows[0]), str(rows[0]))

    def opened(file):
        data = dict(X.contents(file))
        base = "modules/M01_part/opus/"
        return data[base + "M01.step"], json.loads(data[base + "work/trace.json"])["parts"], list(csv.DictReader(io.StringIO(data[base + "bom.csv"].decode()))), B.drawn(data[base + "work/parts_data.js"])[1]["parts"]

    file, got = make(root, "b.shape")
    step, trace, rows, drawn = opened(file)
    motor = next(p for p in trace if p["name"] == "Motor")
    check("for a website: the maker's part is a box and the others are as they are", radii(step) == everything - {MAKER} and got["shapes"] == {"filled": [], "boxes": ["Motor"], "hidden": [], "open": [], "makers": []}, f"{radii(step)} {got['shapes']}")
    check("its record says so, and the file may be shared", "box" in motor["simplified"] and not {"method", "model", "share"} & set(motor) and got["sharing"] == "none" and B.check(file)["not_shared"] == [], str(motor))
    points = np.array(B.unpack_mesh(next(p for p in drawn if p["name"] == "Motor")["visual"])[0]).reshape(-1, 3)
    check("the drawing has the box too", len(np.unique(np.round(points, 5), axis=0)) == 8, str(len(points)))

    file, got = make(root, "c.shape", simple=True, keep=["M01:P02"])
    step, trace, rows, drawn = opened(file)
    names = {p["name"] for p in trace}
    check("the holes and the inside are filled in, but for the part that is kept", radii(step) == {HOLE + 1} and "Bracket" not in got["shapes"]["filled"] and "Plate" in got["shapes"]["filled"], f"{radii(step)} {got['shapes']}")
    check("a part with a hole that stays is told", got["shapes"]["open"] == ["Tube"], str(got["shapes"]))
    check("what is closed in is nowhere in the file", got["shapes"]["hidden"] == ["Controller"] and "Controller" not in names | {p["name"] for p in drawn} and b"Controller" not in step and names == {p["name"] for p in drawn}, str(names))
    check("nor in the parts list, where the row of two parts is now of the other one", [(r["id"], r["name"], r["pieces"]) for r in rows[9:]] == [("P10", "wall back", "P10")] and len(rows) == 10, str(rows[8:]))
    check("nor in what another part says", next(p for p in trace if p["name"] == "wall top")["function"] == "lid over the [hidden]", str(trace))
    plate_ = next(p for p in trace if p["name"] == "Plate")
    check("how a filled part is made is not told, and that of a kept one is", "method" not in plate_ and "mass_g" not in plate_ and "filled in" in plate_["simplified"] and next(p for p in trace if p["name"] == "Bracket")["method"] == "milled, for Bracket"
          and rows[0]["method"] == "" and rows[1]["method"] == "milled, for Bracket", str(plate_))
    mesh = B.unpack_mesh(next(p for p in drawn if p["name"] == "Plate")["visual"])[0]
    deep = [q for q in np.array(mesh).reshape(-1, 3) if 0.044 < q[0] < 0.056 and 0.014 < q[1] < 0.026]
    check("the drawing has no pocket either", not deep, str(deep[:3]))
    check("the project itself is as it was", before == {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})

    trace = root / "modules/M01_part/opus/work/trace.json"
    was = trace.read_text(encoding="utf-8")
    trace.write_text(was.replace('"id": "P03"', '"id": 3'), encoding="utf-8")
    file, got = make(root, "e.shape")
    check("a maker's part whose record has no proper id is a box", MAKER not in radii(opened(file)[0]) and got["shapes"]["boxes"] == ["Motor"], str(got["shapes"]))
    trace.write_text(json.dumps({"parts": [p for p in json.loads(was)["parts"] if p["name"] != "Motor"]}), encoding="utf-8")
    file, got = make(root, "g.shape")
    check("so is a part that the record forgot", MAKER not in radii(opened(file)[0]) and got["shapes"]["boxes"] == ["Motor"], str(got["shapes"]))
    trace.write_text('{"parts": []}', encoding="utf-8")
    file, got = make(root, "f.shape")
    check("a CAD that came without a record: boxes only", radii(opened(file)[0]) == set() and len(got["shapes"]["boxes"]) == 11, str(got["shapes"]))
    trace.write_text(was.replace('"name": "Motor"', '"name": "Drive"'), encoding="utf-8")
    try:
        make(root, "d.shape")
        said = ""
    except ValueError as e:
        said = str(e)
    check("a maker's part that is not in the STEP by its name: no file", "Drive" in said and not (TMP / "d.shape").exists(), said)
    shutil.rmtree(TMP, ignore_errors=True)
    print(f"{sum(ok)} of {len(ok)} passed")
    return 0 if all(ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
