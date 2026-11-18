"""The parts of a CAD as meshes for a viewer.

    python part_mesh.py <step file> <3x3 rotation as JSON> <out.js>

One mesh per part name of the STEP file (the leaves of the assembly, read as 2_cad/check_cad.py reads them), in the
coordinates of the review page: metres, turned by the rotation so that the up axis is +Z. The file holds
`window.CADTWIN_PARTS = {"parts": [{"name": ..., "visual": {"p", "i", "it", "n"}}]}`, the mesh form of review_data.js
(base64 float32 points and u16 or u32 triangles). Meshes are thinned to the triangle budget of a review page.
Run it as its own process with a time limit: meshing a broken solid can hang.
"""
from __future__ import annotations

import importlib.util
import json
import math
import sys
from pathlib import Path

import numpy as np


def meshes(step: Path) -> dict | None:
    """{part name: (points in mm, triangles)} of the leaves of the assembly; None when the file cannot be read."""
    spec = importlib.util.spec_from_file_location("check_cad", Path(__file__).resolve().parents[1] / "2_cad" / "check_cad.py")
    cc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cc)
    from OCP.Bnd import Bnd_Box
    from OCP.BRep import BRep_Tool
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS

    leaves = cc.load(step)
    if leaves is None:
        return None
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


def main(argv: list[str]) -> int:
    from cadtwin.rigid.review import (  # one mesh form and one budget for every page
        VISUAL_BUDGET,
        _decimate,
        _mesh,
    )

    step, R, out = Path(argv[0]), np.array(json.loads(argv[1]), float), Path(argv[2])
    found = meshes(step)
    if found is None:
        print(json.dumps({"ok": False, "error": "the STEP file cannot be read"}))
        return 1
    total, parts = sum(len(f) for _, f in found.values()) or 1, []
    for name, (v, f) in found.items():
        v, f = _decimate(v @ R.T * 0.001, f, max(400, int(VISUAL_BUDGET * len(f) / total)))
        parts.append({"name": name, "visual": _mesh(v, f)})
    out.write_text("window.CADTWIN_PARTS = " + json.dumps({"schema": "cadtwin.parts.v1", "units": "metres, up = +Z", "parts": parts}) + ";\n",
                   encoding="utf-8")
    print(json.dumps({"ok": True, "parts": len(parts), "triangles": sum(p["visual"]["n"] for p in parts)}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
