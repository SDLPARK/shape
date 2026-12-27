from __future__ import annotations

import importlib.util
import json
import math
import sys
from pathlib import Path

import numpy as np


def meshes(step: Path) -> dict | None:
    spec = importlib.util.spec_from_file_location("check_cad", Path(__file__).resolve().parents[1] / "2_cad" / "check_cad.py")
    cc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cc)
    leaves = cc.load(step)
    return None if leaves is None else meshes_of(leaves)


def meshes_of(leaves: list) -> dict:
    """The triangles of each part, of [(name, shape)]."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRep import BRep_Tool
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS

    out: dict[str, tuple[list, list]] = {}
    for name, shape in leaves:
        box = Bnd_Box()
        BRepBndLib.Add_s(shape, box)
        if box.IsVoid():
            continue
        x0, y0, z0, x1, y1, z1 = box.Get()
        BRepMesh_IncrementalMesh(shape, max(0.05, 0.004 * math.dist((x0, y0, z0), (x1, y1, z1))), False, 0.5, True)
        V, F = out.setdefault(name, ([], []))
        n = sum(len(v) for v in V)
        faces = TopExp_Explorer(shape, TopAbs_FACE)
        while faces.More():
            face, loc = TopoDS.Face_s(faces.Current()), TopLoc_Location()
            tri = BRep_Tool.Triangulation_s(face, loc)
            if tri is not None and tri.NbTriangles():
                T = loc.Transformation()
                pts = [tri.Node(i).Transformed(T) for i in range(1, tri.NbNodes() + 1)]
                idx = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles() + 1)], int) - 1
                V.append(np.array([[q.X(), q.Y(), q.Z()] for q in pts], float))
                F.append((idx[:, ::-1] if face.Orientation() == TopAbs_REVERSED else idx) + n)
                n += len(pts)
            faces.Next()
    return {k: (np.vstack(v), np.vstack(f)) for k, (v, f) in out.items() if v}


def write(found: dict, R, out: Path) -> dict:
    from cadtwin.rigid.review import (
        VISUAL_BUDGET,
        _decimate,
        _mesh,
    )

    total, parts = sum(len(f) for _, f in found.values()) or 1, []
    for name, (v, f) in found.items():
        v, f = _decimate(v @ np.array(R, float).T * 0.001, f, max(400, int(VISUAL_BUDGET * len(f) / total)))
        parts.append({"name": name, "visual": _mesh(v, f)})
    out.write_text("window.CADTWIN_PARTS = " + json.dumps({"schema": "cadtwin.parts.v1", "units": "metres, up = +Z", "parts": parts}) + ";\n",
                   encoding="utf-8")
    return {"parts": len(parts), "triangles": sum(p["visual"]["n"] for p in parts)}


def main(argv: list[str]) -> int:
    found = meshes(Path(argv[0]))
    if found is None:
        print(json.dumps({"ok": False, "error": "the STEP file cannot be read"}))
        return 1
    print(json.dumps({"ok": True, **write(found, json.loads(argv[1]), Path(argv[2]))}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
