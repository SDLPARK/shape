"""Render a STEP file to PNG from fixed directions (same camera rule for every file, so results can be compared).

    python render_step.py <in.step> <out_prefix> [--up Z|Y] [--views iso,front,side,top] [--size 1400] [--keep name,name]

One colour per leaf part (repeated in order), white background, parallel projection. Run with the OCP + VTK interpreter.
--keep draws only leaves whose name contains one of the given strings (case-insensitive); the rest are left out.
"""
import argparse
import sys

import vtk
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label, TDF_LabelSequence
from OCP.TDocStd import TDocStd_Document
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_DocumentTool

PALETTE = [(0.36, 0.54, 0.74), (0.85, 0.60, 0.35), (0.50, 0.70, 0.50), (0.78, 0.45, 0.45), (0.60, 0.52, 0.75),
           (0.65, 0.65, 0.65), (0.80, 0.72, 0.42), (0.45, 0.70, 0.72), (0.75, 0.55, 0.68), (0.55, 0.60, 0.45)]
VIEWS = {"iso": (1.0, -1.2, 0.8), "front": (0.0, -1.0, 0.0), "side": (1.0, 0.0, 0.0), "top": (0.0, 0.0, 1.0),
         "iso2": (-1.0, -1.2, 0.8), "iso3": (1.0, 1.2, 0.8), "iso4": (-1.0, 1.2, 0.8), "back": (0.0, 1.0, 0.0)}


def name_of(label: TDF_Label) -> str:
    attr = TDataStd_Name()
    return attr.Get().ToExtString() if label.FindAttribute(TDataStd_Name.GetID_s(), attr) else ""


def leaves(path: str) -> list:
    doc = TDocStd_Document(TCollection_ExtendedString("r"))
    rd = STEPCAFControl_Reader()
    rd.SetNameMode(True)
    if rd.ReadFile(path) != IFSelect_RetDone or not rd.Transfer(doc):
        raise SystemExit("cannot read " + path)
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    out = []

    def walk(label: TDF_Label, loc: TopLoc_Location) -> None:
        ref = TDF_Label()
        target = ref if tool.IsReference_s(label) and tool.GetReferredShape_s(label, ref) else label
        here = loc.Multiplied(tool.GetLocation_s(label)) if tool.IsReference_s(label) else loc
        if tool.IsAssembly_s(target):
            kids = TDF_LabelSequence()
            tool.GetComponents_s(target, kids)
            for i in range(1, kids.Length() + 1):
                walk(kids.Value(i), here)
        else:
            shape = tool.GetShape_s(target)
            if not shape.IsNull():
                out.append((name_of(target) or name_of(label), shape.Moved(here)))

    free = TDF_LabelSequence()
    tool.GetFreeShapes(free)
    for i in range(1, free.Length() + 1):
        walk(free.Value(i), TopLoc_Location())
    return out


def polydata(shape, deflection: float) -> vtk.vtkPolyData:
    BRepMesh_IncrementalMesh(shape, deflection, False, 0.4, True)
    pts, tris = vtk.vtkPoints(), vtk.vtkCellArray()
    ex = TopExp_Explorer(shape, TopAbs_FACE)
    while ex.More():
        face = TopoDS.Face_s(ex.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        if tri is not None:
            trsf, base = loc.Transformation(), pts.GetNumberOfPoints()
            for i in range(1, tri.NbNodes() + 1):
                p = tri.Node(i).Transformed(trsf)
                pts.InsertNextPoint(p.X(), p.Y(), p.Z())
            rev = face.Orientation() == TopAbs_REVERSED
            for i in range(1, tri.NbTriangles() + 1):
                a, b, c = tri.Triangle(i).Get()
                tris.InsertNextCell(3)
                for v in ((a, c, b) if rev else (a, b, c)):
                    tris.InsertCellPoint(base + v - 1)
        ex.Next()
    pd = vtk.vtkPolyData()
    pd.SetPoints(pts)
    pd.SetPolys(tris)
    return pd


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("step")
    ap.add_argument("out")
    ap.add_argument("--up", default="Z")
    ap.add_argument("--views", default="iso")
    ap.add_argument("--size", type=int, default=1400)
    ap.add_argument("--keep", default="")
    ap.add_argument("--drop", default="")
    a = ap.parse_args()
    keep = [k.lower() for k in a.keep.split(",") if k]
    drop = [k.lower() for k in a.drop.split(",") if k]
    parts = [(n, s) for n, s in leaves(a.step)
             if (not keep or any(k in n.lower() for k in keep)) and not any(k in n.lower() for k in drop)]
    if not parts:
        raise SystemExit("nothing to draw")
    ren = vtk.vtkRenderer()
    ren.SetBackground(1, 1, 1)
    bounds = vtk.vtkBoundingBox()
    datas = []
    for n, s in parts:
        datas.append(polydata(s, 0.2))
        if datas[-1].GetNumberOfPoints():
            bounds.AddBounds(datas[-1].GetBounds())
    for i, pd in enumerate(datas):
        nrm = vtk.vtkPolyDataNormals()
        nrm.SetInputData(pd)
        nrm.SetFeatureAngle(40)
        m = vtk.vtkPolyDataMapper()
        m.SetInputConnection(nrm.GetOutputPort())
        act = vtk.vtkActor()
        act.SetMapper(m)
        act.GetProperty().SetColor(*PALETTE[i % len(PALETTE)])
        act.GetProperty().SetAmbient(0.25)
        act.GetProperty().SetDiffuse(0.75)
        ren.AddActor(act)
        edges = vtk.vtkFeatureEdges()
        edges.SetInputData(pd)
        edges.BoundaryEdgesOn()
        edges.FeatureEdgesOn()
        edges.SetFeatureAngle(35)
        edges.ManifoldEdgesOff()
        edges.NonManifoldEdgesOff()
        em = vtk.vtkPolyDataMapper()
        em.SetInputConnection(edges.GetOutputPort())
        em.ScalarVisibilityOff()
        ea = vtk.vtkActor()
        ea.SetMapper(em)
        ea.GetProperty().SetColor(0.15, 0.15, 0.15)
        ea.GetProperty().SetLineWidth(1.2)
        ren.AddActor(ea)
    win = vtk.vtkRenderWindow()
    win.SetOffScreenRendering(1)
    win.SetSize(a.size, a.size)
    win.AddRenderer(ren)
    c = [0.0] * 3
    bounds.GetCenter(c)
    cam = ren.GetActiveCamera()
    cam.ParallelProjectionOn()
    up = (0, 1, 0) if a.up.upper() == "Y" else (0, 0, 1)
    for v in a.views.split(","):
        d = VIEWS[v]
        if a.up.upper() == "Y":
            d = (d[0], d[2], -d[1])
        cam.SetFocalPoint(*c)
        cam.SetPosition(c[0] + d[0], c[1] + d[1], c[2] + d[2])
        cam.SetViewUp(*((0, 1, 0) if v == "top" and a.up.upper() != "Y" else ((0, 0, -1) if v == "top" else up)))
        ren.ResetCamera()
        cam.Zoom(0.95)
        ren.ResetCameraClippingRange()
        win.Render()
        w2i = vtk.vtkWindowToImageFilter()
        w2i.SetInput(win)
        w2i.Update()
        wr = vtk.vtkPNGWriter()
        wr.SetFileName(f"{a.out}_{v}.png")
        wr.SetInputConnection(w2i.GetOutputPort())
        wr.Write()
    print(len(parts), "leaves drawn", [round(x, 1) for x in (bounds.GetLength(0), bounds.GetLength(1), bounds.GetLength(2))])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
