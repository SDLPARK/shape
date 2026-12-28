"""The CAD files a person put into a project go into the .shape file as simple shapes: the outside stays, the holes are filled in, in the STEP file and
in every page that shows the module; a file the person keeps goes in as it is. Each hole here has a radius of its own, which is looked for."""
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
sys.path[:0] = [str(ROOT / "ui"), str(ROOT / "flow"), str(ROOT / "2_cad")]
import bundle as B  # noqa: E402
import cadkit as K  # noqa: E402
import given as G  # noqa: E402
import part_mesh  # noqa: E402
import placeholder as P  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="shape_given_test_")).resolve()
PALM, FINGER, BENCH, PLATE = 7.213, 2.371, 5.813, 4.129
TOOL, OWN, ARM, ITEM = "modules/M02_gripper/opus/", "modules/M02_gripper/opus/result/package/review/review_data.js", "system/arm/M01_review_data.js", "system/items/I01_review_data.js"
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data) if isinstance(data, bytes) else path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def holed(shape, r, at, h=99):
    return K.cut(shape, K.cylinder(2 * r, h, at))


def step(path, shapes):
    M = K.Module("whole")
    for n, s in shapes.items():
        M.add(n, s)
    path.parent.mkdir(parents=True, exist_ok=True)
    M.save(path, manifest=TMP / "parts.json")
    return path.read_bytes()


def page(path, bodies, extra=None):
    write(path, "window.CADTWIN_REVIEW = " + json.dumps({"bodies": [{"name": n, "visual": P.packed(p, t), "collision": P.packed(p, t)} for n, (p, t) in bodies.items()], **(extra or {})}) + ";\n")


TURN = np.array([[0.0, -1, 0], [1, 0, 0], [0, 0, 1]])  # the gripper on the arm: turned and moved
GRIPPER = {"Palm": holed(K.box(60, 40, 20), PALM, (30, 20, -9)), "Finger": holed(K.box(10, 8, 50, (5, 4, 20)), FINGER, (10, 8, 21)), "Screw": K.cylinder(5, 4, (50, 30, 20))}


def project(name):
    root = TMP / "projects" / name
    given = step(root / "modules/M02_gripper/cad/grip.step", GRIPPER)
    for rel in ("input/robots/grip.step", "concept/input/robots/grip.step", TOOL + "grip.step", TOOL + "work/cad_before.step"):
        write(root / rel, given)
    bench = step(root / "input/files/bench.step", {"Bench": holed(K.box(200, 100, 10), BENCH, (50, 50, -1)),
                                                      "Pipe": K.cut(K.cut(K.cylinder(40, 60, (20, 20, 10)), K.cylinder(34, 80, (20, 20, 0))),
                                                                    K.fuse(K.box(20, 20, 20, (-5, 10, 30)), K.box(20, 20, 60, (30, 10, 20))))})
    write(root / "input/files/cover.stl", b"solid cover")
    step(root / "modules/M03_deck/opus/M03.step", {"Plate": holed(K.box(80, 80, 6), PLATE, (40, 40, -1))})
    for rel in (TOOL + "result/package/meshes/palm.obj", TOOL + "work/inventory/shapes/0.brep", "system/tools/M02/meshes/M02_palm.stl"):
        write(root / rel, b"the shape of the gripper")
    m = {n: (p / 1000, t) for n, (p, t) in part_mesh.meshes_of(list(GRIPPER.items())).items()}
    bodies = {"palm": G.joined([m["Palm"], m["Screw"]]), "jaw": m["Finger"]}
    page(root / OWN, bodies, {"spaces": [{"name": "bolt", "points": [PALM]}]})
    page(root / TOOL / "round1/review/review_data.js", bodies)
    link = (np.array([[0.0, 0, 0], [0.1, 0, 0], [0, 0.1, 0], [0, 0, 0.1]]), np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]))
    page(root / ARM, {"link_6": link, **{f"M02_{n}": (p @ TURN.T + [0.5, 0.2, 0.9], t) for n, (p, t) in bodies.items()}})
    page(root / ITEM, {"jaw": (bodies["jaw"][0] - [0.01, 0.008, 0], bodies["jaw"][1])})
    with zipfile.ZipFile(root / "system/assets.zip", "w") as z:
        z.writestr("modules/M02_gripper/meshes/palm.stl", b"the shape of the gripper")
        z.writestr("README.txt", b"read me")
    write(root / "system/scene.json", {"modules": [{"id": "M01", "asset": {"review_data": ARM}}, {"id": "M02", "review_data": OWN, "as_items": {"jaw": ["a"]}}]})
    write(root / "project.json", {"schema": "shape.project.v1", "name": name, "stages": {}, "modules": [
        {"id": "M02", "name": "gripper", "folder": "modules/M02_gripper", "cad": {"status": "done", "step": "modules/M02_gripper/cad/grip.step"},
         "sim": {"review": OWN.replace("review_data.js", "review.html")}},
        {"id": "M03", "name": "deck", "folder": "modules/M03_deck", "cad": {"status": "done", "step": "modules/M03_deck/opus/M03.step"}}]})
    return root, given, bench


def saved(root, keep=(), name="x"):
    work = TMP / f"work_{name}"
    work.mkdir()
    file = TMP / f"{name}.shape"
    got = B.pack(root, file, given=G.simple(root, set(keep), work))
    out = B.unpack(file, TMP / "opened", name)
    return file, got, {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*") if p.is_file()}


def radii(data) -> set:
    text = data.decode("latin-1").replace("\n", "")
    return {r for r in (PALM, FINGER, BENCH, PLATE) if f",{r:.3f}" in text}


def shown(data) -> dict:
    return {b["name"]: P.unpack(b["visual"]) for b in B.drawn(data)[1]["bodies"] if b.get("visual")}


def same(a, b) -> bool:
    return np.allclose([a[0].min(0), a[0].max(0)], [b[0].min(0), b[0].max(0)], atol=2e-4)


def main():
    root, given, bench = project("cell")
    was = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    rows = {r["name"]: r for r in G.listing(root)}
    check("each CAD file the person gave is listed once, with the module it is of and whether it can be made simple; what SHAPE drew is not",
          {n: (r["module"], r["simple"], len(r["files"])) for n, r in rows.items()} == {"grip.step": ("M02 gripper", True, 2), "bench.step": ("", True, 1), "cover.stl": ("", False, 1)}, str(rows))

    file, got, now = saved(root)
    steps = {r: d for r, d in now.items() if r.endswith(".step")}
    check("every copy of a given STEP file is the simple one, at its place, and the CAD that SHAPE drew is as it was",
          len(steps) == 7 and {r for r, d in steps.items() if radii(d)} == {"modules/M03_deck/opus/M03.step"} and len({d for r, d in steps.items() if r.endswith(("grip.step", "cad_before.step"))}) == 1
          and steps["modules/M03_deck/opus/M03.step"] == (root / "modules/M03_deck/opus/M03.step").read_bytes(), str({r: radii(d) for r, d in steps.items()}))
    (TMP / "a.step").write_bytes(steps["modules/M02_gripper/cad/grip.step"])
    M = K.Module("a")
    M.load(TMP / "a.step")
    check("each part keeps its name and its outside, without its hole", M.names() == list(GRIPPER) and all(np.allclose(K.bbox(M.get(n)), K.bbox(s), atol=0.01) for n, s in GRIPPER.items())
          and abs(K.volume(M.get("Palm")) - 60 * 40 * 20) < 1 and abs(K.volume(M.get("Finger")) - 10 * 8 * 50) < 1)
    check("other files with the shape of the module, and pages that are not in use, stay here", not [r for r in now if r.endswith((".obj", ".brep", ".stl")) or "round1" in r]
          and zipfile.ZipFile(file).testzip() is None and [n for n in zipfile.ZipFile(root / "system/assets.zip").namelist()] != zipfile.ZipFile(TMP / "opened/x/system/assets.zip").namelist() == ["README.txt"], str(sorted(now)))
    before, after = shown(was[root / OWN]), shown(now[OWN])
    solid = lambda m: abs(np.einsum("ij,ij->i", m[0][m[1][:, 0]], np.cross(m[0][m[1][:, 1]], m[0][m[1][:, 2]])).sum() / 6) * 1e9  # noqa: E731
    check("the page of the module shows each body with its own parts as they are now", list(after) == ["palm", "jaw"] and all(same(before[n], after[n]) for n in after)
          and B.drawn(now[OWN])[1]["spaces"] == [] and abs(solid(after["palm"]) - (60 * 40 * 20 + np.pi * 2.5 ** 2 * 4)) < 3 and abs(solid(after["jaw"]) - 4000) < 1, str({n: solid(m) for n, m in after.items()}))
    b4, arm, item = shown(was[root / ARM]), shown(now[ARM]), shown(now[ITEM])
    check("so does the page of the arm that carries it, where it is there, and its own links stay", all(same(b4[n], arm[n]) for n in b4) and np.array_equal(b4["link_6"][0], arm["link_6"][0])
          and abs(solid(arm["M02_jaw"]) - 4000) < 1 and len(arm["M02_palm"][1]) == len(after["palm"][1]), str({n: solid(m) for n, m in arm.items()}))
    check("and the page of an item that is a loose part of it", same(shown(was[root / ITEM])["jaw"], item["jaw"]) and abs(solid(item["jaw"]) - 4000) < 1)
    check("what stands in for each is told, and a format that cannot be made simple is left out", {x["name"]: x["as"] for x in got["given"]} == {"grip.step": "simple", "bench.step": "simple", "cover.stl": "left out"}
          and [x["open"] for x in got["given"]] == [["Pipe"], [], []] and "input/files/cover.stl" not in now and B.check(file)["not_shared"] == [], str(got["given"]))
    check("the project itself is not touched", was == {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})

    _, got, now = saved(root, [r["id"] for r in rows.values()], "kept")
    check("a file the person keeps goes in as it is, with its pages", now["input/robots/grip.step"] == given and now["input/files/bench.step"] == bench and now["input/files/cover.stl"] == b"solid cover"
          and now[ARM] == was[root / ARM] and now[OWN] == was[root / OWN] and TOOL + "result/package/meshes/palm.obj" in now and {x["as"] for x in got["given"]} == {"given"})

    changed = step(root / TOOL / "grip_revised.step", {**GRIPPER, "Palm": holed(K.box(60, 40, 25), PALM, (30, 20, -9))})
    write(root / "project.json", (root / "project.json").read_text().replace("modules/M02_gripper/cad/grip.step", TOOL + "grip_revised.step"))
    write(root / "modules/M03_deck/opus/work/trace.json", {"parts": [{"id": "P01", "name": "Plate", "model": "supplied", "box_m": [[0, 0, 0], [0.08, 0.08, 0.006]]}]})
    write(root / "input/files/bench.step", b"ISO-10303-21; not a STEP file")
    file, got, now = saved(root, name="changed")
    check("the CAD made from a given one is made simple too", changed != now[TOOL + "grip_revised.step"] and not radii(now[TOOL + "grip_revised.step"]) and not radii(now["modules/M02_gripper/cad/grip.step"])
          and ARM in now and not np.array_equal(shown(now[ARM])["M02_jaw"][0], b4["M02_jaw"][0]))
    check("next to a part that may not be shared the simple shapes stay in the file, and it is found good", "input/robots/grip.step" in now and "modules/M03_deck/opus/M03.step" not in now and B.check(file)["not_shared"] == [], str(B.check(file)))
    check("a STEP file that cannot be read is left out", "input/files/bench.step" not in now and {x["name"]: x["as"] for x in got["given"]}["bench.step"] == "left out")
    (root / TOOL / "grip_revised.step").unlink()
    write(root / "project.json", (root / "project.json").read_text().replace(TOOL + "grip_revised.step", "modules/M02_gripper/cad/grip.step"))
    for rel in ("modules/M02_gripper/cad/grip.step", "input/robots/grip.step", "concept/input/robots/grip.step", TOOL + "grip.step"):
        write(root / rel, b"ISO-10303-21; not a STEP file")
    _, got, now = saved(root, name="broken")
    check("one of a module, with the pages that may show it", not [r for r in now if r.startswith("modules/M02_gripper") and r.endswith((".step", ".js"))] and ARM not in now and ITEM not in now, str(sorted(now)))

    viewer()
    shutil.rmtree(TMP, ignore_errors=True)
    print(json.dumps({"passed": sum(ok), "total": len(ok)}))
    sys.exit(0 if all(ok) else 1)


def viewer():
    root, given, _ = project("seen")
    spec = importlib.util.spec_from_file_location("shape_app", ROOT / "ui" / "app.py")
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    app.CFG.projects, app.CFG.runner, app.CFG.python, app.CFG.read_only, app.CFG.lane = TMP / "projects", ROOT / "flow" / "run.py", sys.executable, False, 1
    app.CFG.incoming, app.CFG.library, app.CFG.assets = TMP / "incoming", TMP / "mine", TMP
    app.CFG.incoming.mkdir()
    server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def ask(method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=300)
        c.request(method, path, json.dumps(body) if body is not None else None)
        return json.loads(c.getresponse().read() or b"{}")

    rows = ask("GET", "/api/p/seen/parts")["given"]
    bench = next(r["id"] for r in rows if r["name"] == "bench.step")
    got = ask("POST", "/api/p/seen/bundle", {"title": "t", "keep": [bench]})
    check("viewer: the save screen gets the files, and only the ticked ones are made simple", [set(r) for r in rows] == [{"id", "name", "module", "simple"}] * 3
          and {x["name"]: x["as"] for x in got["given"]} == {"grip.step": "simple", "bench.step": "given", "cover.stl": "left out"}, str(got.get("given") or got))
    ask("POST", "/api/p/seen/bundle", {"id": got.get("id")})
    server.shutdown()


if __name__ == "__main__":
    main()
