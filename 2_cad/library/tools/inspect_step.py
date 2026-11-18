"""Read one STEP file and print facts for the catalogue as JSON: solids, part names, overall box in mm.

Run in its own process (OCC can hang or use a lot of memory on a bad file): inspect_many.py does that with a time limit.
"""
import json
import sys
from collections import Counter

from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label, TDF_LabelSequence
from OCP.TDocStd import TDocStd_Document
from OCP.TopAbs import TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.XCAFDoc import XCAFDoc_DocumentTool


def name_of(label: TDF_Label) -> str:
    attr = TDataStd_Name()
    return attr.Get().ToExtString() if label.FindAttribute(TDataStd_Name.GetID_s(), attr) else ""


def main(path: str) -> dict:
    doc = TDocStd_Document(TCollection_ExtendedString("cat"))
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    if reader.ReadFile(path) != IFSelect_RetDone:
        return {"ok": False, "error": "STEP reader could not read the file"}
    if not reader.Transfer(doc):
        return {"ok": False, "error": "STEP transfer failed"}
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    free = TDF_LabelSequence()
    tool.GetFreeShapes(free)
    top, leaves, assemblies = [], Counter(), 0
    box, solids, shells, faces = Bnd_Box(), 0, 0, 0

    def walk(label: TDF_Label, depth: int) -> None:
        nonlocal assemblies
        ref = TDF_Label()
        target = ref if tool.IsReference_s(label) and tool.GetReferredShape_s(label, ref) else label
        nm = name_of(target) or name_of(label)
        if tool.IsAssembly_s(target):
            assemblies += 1
            kids = TDF_LabelSequence()
            tool.GetComponents_s(target, kids)
            for i in range(1, kids.Length() + 1):
                walk(kids.Value(i), depth + 1)
        else:
            leaves[nm] += 1

    for i in range(1, free.Length() + 1):
        lab = free.Value(i)
        top.append(name_of(lab))
        walk(lab, 0)
        shape = tool.GetShape_s(lab)
        if not shape.IsNull():
            BRepBndLib.Add_s(shape, box, False)
            ex = TopExp_Explorer(shape, TopAbs_SOLID)
            while ex.More():
                solids += 1
                ex.Next()
            ex = TopExp_Explorer(shape, TopAbs_SHELL)
            while ex.More():
                shells += 1
                ex.Next()
            if WITH_FACES:
                ex = TopExp_Explorer(shape, TopAbs_FACE)
                while ex.More():
                    faces += 1
                    ex.Next()
    out = {"ok": True, "top_names": top[:8], "assemblies": assemblies, "leaf_occurrences": sum(leaves.values()),
           "leaf_definitions": len(leaves), "solids": solids, "shells": shells,
           "leaf_names": [f"{n} x{c}" if c > 1 else n for n, c in leaves.most_common(None if WITH_FACES else 40)]}
    if WITH_FACES:
        out["faces"] = faces
    if not box.IsVoid():
        x0, y0, z0, x1, y1, z1 = box.Get()
        out["bbox_min_mm"] = [round(v, 2) for v in (x0, y0, z0)]
        out["bbox_size_mm"] = [round(v, 1) for v in (x1 - x0, y1 - y0, z1 - z0)]
    return out


WITH_FACES = False


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    paths = sys.argv[1:]
    if paths and paths[0] == "--faces":
        WITH_FACES, paths = True, paths[1:]
    if len(paths) == 1 and paths[0].startswith("@"):  # a file with one path per line
        paths = [x for x in open(paths[0][1:], encoding="utf-8").read().splitlines() if x.strip()]
    for path in paths:
        try:
            res = main(path)
        except Exception as e:  # noqa: BLE001 - report any reader failure as data
            res = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        if len(paths) > 1:
            res["path"] = path
        print(json.dumps(res, ensure_ascii=False), flush=True)
