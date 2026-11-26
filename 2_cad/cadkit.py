"""The CAD of one module as Python code.

A module is a set of named parts; each part is one solid (or a few) in millimetres, in the module's own frame.
The file a session writes builds the parts and saves them; the STEP of the module is what `Module.save` writes,
so it can be made again from the code at any time and by several modules at once (nothing is shared between two
runs: no CAD program, no server, no document that stays open).

    from cadkit import Module, box, cylinder, cut, moved
    m = Module("M01_storage_rack")
    plate = cut(box(300, 200, 10), moved(cylinder(31, 12), 50, 50, -1))
    m.add("Base plate", plate, color=(0.75, 0.75, 0.78))
    m.load("reference/library/…/post.step", prefix="Post 1: ", at=(20, 20, 10))     # a bought or library part
    m.save("M01_storage_rack_revised.step")

The geometry kernel is OpenCascade (the `OCP` package), the same one the checks read the STEP with. A part may be
given as an OCP shape, or as a CadQuery object when CadQuery is installed (Workplane, Shape, Assembly are taken
as they are). The helpers below cover the common solids; anything else can be built with OCP or CadQuery directly.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
import time
from pathlib import Path

SCHEMA = "cadtwin.cad_parts.v1"


# ---- shapes ----
def _shape(x):
    """An OCP shape of what was given (OCP shape, CadQuery Workplane, Shape or Assembly)."""
    from OCP.TopoDS import TopoDS_Shape

    if isinstance(x, TopoDS_Shape):
        return x
    if hasattr(x, "toCompound"):  # cadquery.Assembly
        x = x.toCompound()
    if hasattr(x, "vals") and hasattr(x, "val"):  # cadquery.Workplane
        got = [v for v in x.vals() if hasattr(v, "wrapped")]
        if len(got) == 1:
            x = got[0]
        else:
            from OCP.BRep import BRep_Builder
            from OCP.TopoDS import TopoDS_Compound

            comp, b = TopoDS_Compound(), BRep_Builder()
            b.MakeCompound(comp)
            for v in got:
                b.Add(comp, v.wrapped)
            return comp
    if hasattr(x, "wrapped") and isinstance(x.wrapped, TopoDS_Shape):
        return x.wrapped
    raise TypeError(f"not a shape: {type(x).__name__}")


def _trsf(x=0.0, y=0.0, z=0.0, rx=0.0, ry=0.0, rz=0.0):
    """Turn about x, then y, then z (degrees, about the origin), then shift."""
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

    t = gp_Trsf()
    for deg, d in ((rx, (1, 0, 0)), (ry, (0, 1, 0)), (rz, (0, 0, 1))):
        if deg:
            r = gp_Trsf()
            r.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(*d)), math.radians(deg))
            t = r.Multiplied(t)
    s = gp_Trsf()
    s.SetTranslation(gp_Vec(float(x), float(y), float(z)))
    return s.Multiplied(t)


def moved(shape, x=0.0, y=0.0, z=0.0, rx=0.0, ry=0.0, rz=0.0):
    """The shape turned about the origin (rx, ry, rz in degrees, in that order) and then shifted by x, y, z."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform

    return BRepBuilderAPI_Transform(_shape(shape), _trsf(x, y, z, rx, ry, rz), True).Shape()


def rotated(shape, deg, axis=(0, 0, 1), about=(0, 0, 0)):
    """The shape turned by `deg` about the line through `about` along `axis`."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf

    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(*map(float, about)), gp_Dir(*map(float, axis))), math.radians(deg))
    return BRepBuilderAPI_Transform(_shape(shape), t, True).Shape()


def mirrored(shape, normal=(1, 0, 0), about=(0, 0, 0)):
    """The mirror image in the plane through `about` with the given normal."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf

    t = gp_Trsf()
    t.SetMirror(gp_Ax2(gp_Pnt(*map(float, about)), gp_Dir(*map(float, normal))))
    return BRepBuilderAPI_Transform(_shape(shape), t, True).Shape()


def _ax2(at, axis):
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

    d = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1), "-x": (-1, 0, 0), "-y": (0, -1, 0), "-z": (0, 0, -1)}.get(axis, axis)
    return gp_Ax2(gp_Pnt(*map(float, at)), gp_Dir(*map(float, d)))


def box(w, d, h, at=(0, 0, 0), centered=False):
    """A box w x d x h along x, y, z with its lowest corner at `at` (or its centre in x and y there, standing on z)."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt

    x, y, z = at
    if centered:
        x, y = x - w / 2, y - d / 2
    return BRepPrimAPI_MakeBox(gp_Pnt(float(x), float(y), float(z)), float(w), float(d), float(h)).Shape()


def cylinder(d, h, at=(0, 0, 0), axis="z"):
    """A cylinder of diameter d and height h; `at` is the centre of its first face, `axis` the way it rises."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder

    return BRepPrimAPI_MakeCylinder(_ax2(at, axis), d / 2.0, float(h)).Shape()


def cone(d1, d2, h, at=(0, 0, 0), axis="z"):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone

    return BRepPrimAPI_MakeCone(_ax2(at, axis), d1 / 2.0, d2 / 2.0, float(h)).Shape()


def sphere(d, at=(0, 0, 0)):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeSphere
    from OCP.gp import gp_Pnt

    return BRepPrimAPI_MakeSphere(gp_Pnt(*map(float, at)), d / 2.0).Shape()


def _face(points, plane="xy", at=0.0):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCP.gp import gp_Pnt

    def p3(u, v):
        return {"xy": (u, v, at), "xz": (u, at, v), "yz": (at, u, v)}[plane]

    poly = BRepBuilderAPI_MakePolygon()
    for u, v in points:
        poly.Add(gp_Pnt(*map(float, p3(u, v))))
    poly.Close()
    return BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()


def prism(points, h, plane="xy", at=0.0):
    """A closed outline [(u, v), …] in the plane `plane` at height `at`, pulled out by h along the plane's normal."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.gp import gp_Vec

    n = {"xy": (0, 0, 1), "xz": (0, 1, 0), "yz": (1, 0, 0)}[plane]
    return BRepPrimAPI_MakePrism(_face(points, plane, at), gp_Vec(*(float(h) * k for k in n))).Shape()


def revolved(points, deg=360.0, axis="z"):
    """A closed outline [(r, z), …] in the xz plane (r from the z axis) turned about the z axis; then laid along `axis`."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt

    s = BRepPrimAPI_MakeRevol(_face(points, "xz"), gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), math.radians(deg)).Shape()
    return {"z": s, "x": moved(s, ry=90), "y": moved(s, rx=-90)}.get(axis, s)


def tube(points, d, bend_r=None, inner_d=None):
    """A round bar (or a pipe with `inner_d`) of diameter d along the points [(x, y, z), …]; corners are rounded
    with `bend_r` where the legs are long enough for it. For cables, hoses and tubes."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipe
    from OCP.GC import GC_MakeArcOfCircle
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    P = [tuple(map(float, p)) for p in points]
    P = [p for i, p in enumerate(P) if i == 0 or math.dist(p, P[i - 1]) > 1e-6]
    if len(P) < 2:
        raise ValueError("a tube needs two different points")

    def unit(a, b):
        n = math.dist(a, b)
        return tuple((q - p) / n for p, q in zip(a, b))

    wire, here = BRepBuilderAPI_MakeWire(), P[0]
    for i in range(1, len(P)):
        corner, last = P[i], i == len(P) - 1
        if last or not bend_r:
            if math.dist(here, corner) > 1e-6:
                wire.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(*here), gp_Pnt(*corner)).Edge())
            here = corner
            continue
        u, v = unit(here, corner), unit(corner, P[i + 1])
        cos = max(-1.0, min(1.0, sum(a * b for a, b in zip(u, v))))
        ang = math.acos(cos)
        cut_len = bend_r * math.tan(ang / 2) if ang > 1e-6 else 0.0
        room = min(math.dist(here, corner), math.dist(corner, P[i + 1]) / (1 if i + 1 == len(P) - 1 else 2))
        if ang < 1e-3 or abs(ang - math.pi) < 1e-3 or cut_len > room - 1e-6:  # straight on, a turn back, or no room: a sharp corner
            if math.dist(here, corner) > 1e-6:
                wire.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(*here), gp_Pnt(*corner)).Edge())
            here = corner
            continue
        a = tuple(c - cut_len * k for c, k in zip(corner, u))
        b = tuple(c + cut_len * k for c, k in zip(corner, v))
        bis = unit((0, 0, 0), tuple(q - p for p, q in zip(u, v)))
        mid = tuple(c + (bend_r / math.cos(ang / 2) - bend_r) * k for c, k in zip(corner, bis))
        if math.dist(here, a) > 1e-6:
            wire.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(*here), gp_Pnt(*a)).Edge())
        wire.Add(BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(gp_Pnt(*a), gp_Pnt(*mid), gp_Pnt(*b)).Value()).Edge())
        here = b
    spine = wire.Wire()
    start = unit(P[0], P[1])

    def ring(dia):
        c = gp_Circ(gp_Ax2(gp_Pnt(*P[0]), gp_Dir(*start)), dia / 2.0)
        return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(c).Edge()).Wire()

    outer = BRepOffsetAPI_MakePipe(spine, BRepBuilderAPI_MakeFace(ring(d), True).Face()).Shape()
    if inner_d:
        return cut(outer, BRepOffsetAPI_MakePipe(spine, BRepBuilderAPI_MakeFace(ring(inner_d), True).Face()).Shape())
    return outer


def cut(a, *tools):
    """a without what the tools take away."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut

    out = _shape(a)
    for t in tools:
        out = BRepAlgoAPI_Cut(out, _shape(t)).Shape()
    return out


def fuse(a, *others):
    """One solid of a and the others (they must touch or overlap to become one)."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain

    out = _shape(a)
    for t in others:
        out = BRepAlgoAPI_Fuse(out, _shape(t)).Shape()
    u = ShapeUpgrade_UnifySameDomain(out, True, True, True)
    u.Build()
    return u.Shape()


def common(a, b):
    """What a and b share."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common

    return BRepAlgoAPI_Common(_shape(a), _shape(b)).Shape()


def hole(shape, d, at, depth=None, axis="z"):
    """The shape with a round hole of diameter d drilled from `at` against `axis` (through everything without `depth`)."""
    size = 1e4 if depth is None else float(depth)
    back = {"x": "-x", "y": "-y", "z": "-z", "-x": "x", "-y": "y", "-z": "z"}[axis]
    return cut(shape, cylinder(d, size, at, back))


def _edges(shape, where=None):
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    ex, seen, out = TopExp_Explorer(shape, TopAbs_EDGE), [], []
    while ex.More():
        e = TopoDS.Edge_s(ex.Current())
        ex.Next()
        if any(e.IsSame(s) for s in seen):
            continue
        seen.append(e)
        c = BRepAdaptor_Curve(e)
        a, b = c.Value(c.FirstParameter()), c.Value(c.LastParameter())
        if where is None or where((a.X(), a.Y(), a.Z()), (b.X(), b.Y(), b.Z())):
            out.append(e)
    return out


def fillet(shape, r, where=None):
    """The shape with its edges rounded by r; `where(p0, p1)` picks edges by their two end points (all edges without it)."""
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet

    s = _shape(shape)
    f = BRepFilletAPI_MakeFillet(s)
    for e in _edges(s, where):
        f.Add(float(r), e)
    return f.Shape()


def chamfer(shape, d, where=None):
    """The shape with its edges cut off by d; `where(p0, p1)` picks edges by their two end points."""
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer

    s = _shape(shape)
    f = BRepFilletAPI_MakeChamfer(s)
    for e in _edges(s, where):
        f.Add(float(d), e)
    return f.Shape()


# ---- measures ----
def volume(shape) -> float:
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(_shape(shape), g)
    return g.Mass()


def bbox(shape) -> list:
    """[xmin, ymin, zmin, xmax, ymax, zmax] in mm."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib

    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(_shape(shape), b, False, False)
    return [round(v, 4) for v in b.Get()]


def _count(shape, kind) -> int:
    from OCP.TopExp import TopExp
    from OCP.TopTools import TopTools_IndexedMapOfShape

    m = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(shape, kind, m)
    return m.Extent()


def problems_of(parts: list) -> list:
    """What would make a STEP unusable, from the measures of its parts ({name, solids, volume_mm3, valid}, as `measure` and a
    list of parts give them): a part without a solid, or one the kernel calls invalid."""
    return [f"{p['name']}: no solid" if p["solids"] < 1 or p["volume_mm3"] <= 0 else f"{p['name']}: the solid is not valid"
            for p in parts if p["solids"] < 1 or p["volume_mm3"] <= 0 or not p["valid"]]


def measure(shape) -> dict:
    """What tells one part from another: volume, area, box, centre, counts, and two hashes: `shape` (the same wherever
    the part stands and however it is turned) and `placed` (the same only when it also stands where it stood)."""
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID

    s = _shape(shape)
    gv, ga = GProp_GProps(), GProp_GProps()
    BRepGProp.VolumeProperties_s(s, gv)
    BRepGProp.SurfaceProperties_s(s, ga)
    c = gv.CentreOfMass()
    pm = gv.PrincipalProperties()
    moments = sorted(pm.Moments())
    counts = {"solids": _count(s, TopAbs_SOLID), "faces": _count(s, TopAbs_FACE), "edges": _count(s, TopAbs_EDGE)}

    def sig(x, digits=4):  # numbers rounded to a few significant figures, so that noise of the kernel does not change a hash
        return float(f"{x:.{digits}g}") if x else 0.0

    own = [sig(gv.Mass()), sig(ga.Mass()), *[sig(v) for v in moments], counts["solids"], counts["faces"], counts["edges"]]
    box_ = bbox(s)
    place = [round(c.X(), 2), round(c.Y(), 2), round(c.Z(), 2), *[round(v, 2) for v in box_]]
    h = lambda v: hashlib.sha256(json.dumps(v).encode()).hexdigest()[:16]  # noqa: E731
    return {"volume_mm3": round(gv.Mass(), 3), "area_mm2": round(ga.Mass(), 3), "box_mm": box_,
            "centre_mm": [round(c.X(), 3), round(c.Y(), 3), round(c.Z(), 3)], **counts,
            "valid": bool(BRepCheck_Analyzer(s).IsValid()), "shape": h(own), "placed": h([own, place])}


# ---- reading a STEP ----
def read_step(path) -> list:
    """[(name, shape in the file's own frame, colour or None)] of the leaves of a STEP file, in millimetres."""
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Quantity import Quantity_Color
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDF import TDF_Label, TDF_LabelSequence
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopLoc import TopLoc_Location
    from OCP.XCAFDoc import XCAFDoc_ColorGen, XCAFDoc_ColorSurf, XCAFDoc_DocumentTool

    def name_of(label) -> str:
        attr = TDataStd_Name()
        return attr.Get().ToExtString() if label.FindAttribute(TDataStd_Name.GetID_s(), attr) else ""

    own = os.environ.get("CADKIT_OWN_STEP")  # the tool makes the CAD again from its code: the code may not read what it writes
    if own and Path(path).resolve() == Path(own).resolve():
        raise ValueError(f"{Path(path).name} is the STEP this code writes: a CAD is made from its code (and from work/cad/base.step when it "
                         "came as a file), never from the STEP of an earlier run")
    doc = TDocStd_Document(TCollection_ExtendedString("cadkit"))
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    reader.SetColorMode(True)
    if reader.ReadFile(str(path)) != IFSelect_RetDone or not reader.Transfer(doc):
        raise ValueError(f"the STEP file cannot be read: {path}")
    tool, colors = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main()), XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    out = []

    def colour(*shapes):
        for s in shapes:
            for kind in (XCAFDoc_ColorSurf, XCAFDoc_ColorGen):
                c = Quantity_Color()
                if not s.IsNull() and colors.GetColor(s, kind, c):
                    return (round(c.Red(), 4), round(c.Green(), 4), round(c.Blue(), 4))
        return None

    def walk(label, loc) -> None:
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
                inst = name_of(label)
                out.append((name_of(target) or ("" if inst.startswith("=>[") else inst), shape.Moved(here), colour(shape, tool.GetShape_s(label))))

    free = TDF_LabelSequence()
    tool.GetFreeShapes(free)
    for i in range(1, free.Length() + 1):
        walk(free.Value(i), TopLoc_Location())
    return out


# ---- the module ----
def _numbered(name: str, taken) -> str:
    """The name, with a number behind it when it is taken already."""
    new, k = name, 1
    while new in taken:
        k += 1
        new = f"{name} ({k})"
    return new


class Module:
    """The named parts of one module, in the order they were added."""

    def __init__(self, name: str):
        self.name, self.parts, self.started = name, {}, time.time()

    def names(self) -> list:
        return list(self.parts)

    def shapes(self) -> dict:
        return {n: p["shape"] for n, p in self.parts.items()}

    def get(self, name: str):
        """The shape of a part (an OCP shape)."""
        return self.parts[self._known(name)]["shape"]

    def _known(self, name: str) -> str:
        if name not in self.parts:
            raise KeyError(f"no part is called {name!r}; the parts are: {', '.join(self.parts) or 'none yet'}")
        return name

    def _free(self, name: str) -> str:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("a part needs a name")
        if name in self.parts:
            raise ValueError(f"a part is called {name!r} already: every part has its own name")
        return name

    def add(self, name: str, shape, color=None, source: str | None = None):
        """A new part. `color` (r, g, b from 0 to 1) is how it is shown; `source` says where a part that was not
        built here comes from (a file)."""
        self.parts[self._free(name)] = {"shape": _shape(shape), "color": tuple(color) if color else None, "source": source}
        return self

    def load(self, path, prefix: str = "", at=None, only=None, rename=None) -> list:
        """The parts of a STEP file (an existing CAD, a bought part, a library component) as parts of this module, with
        the names they have in the file (after `prefix`). `at` = (x, y, z) or (x, y, z, rx, ry, rz) puts all of them
        somewhere else; `only` keeps the named ones; `rename` {name in the file: name here}. Returns the names added."""
        got, added = read_step(path), []
        for i, (name, shape, color) in enumerate(got):
            name = name or f"part {i + 1}"
            if only is not None and name not in only:
                continue
            # a name used more than once (in the file, or here already): each part keeps its own
            new = _numbered((rename or {}).get(name) or f"{prefix}{name}", self.parts)
            if at is not None:
                shape = moved(shape, *at)
            self.add(new, shape, color, source=str(path))
            self.parts[new]["came"] = self.parts[new]["shape"]  # as the file has it: what it lacks there is not made here
            added.append(new)
        if not added:
            raise ValueError(f"no part was taken from {path}" + (f" (asked for {sorted(only)})" if only is not None else ""))
        return added

    def remove(self, name: str):
        del self.parts[self._known(name)]
        return self

    def rename(self, old: str, new: str):
        self._known(old)
        self._free(new)
        self.parts = {(new if k == old else k): v for k, v in self.parts.items()}
        return self

    def replace(self, name: str, shape):
        """The same part with another shape (its name, colour and place in the list stay)."""
        self.parts[self._known(name)]["shape"] = _shape(shape)
        return self

    def move(self, name: str, x=0.0, y=0.0, z=0.0, rx=0.0, ry=0.0, rz=0.0):
        self.parts[self._known(name)]["shape"] = moved(self.get(name), x, y, z, rx, ry, rz)
        return self

    def change(self, name: str, how):
        """The part after `how(shape)`: for a cut, a hole, a fillet on a part that exists."""
        return self.replace(name, how(self.get(name)))

    def manifest(self) -> dict:
        return {"schema": SCHEMA, "module": self.name,
                "parts": [{"name": n, **measure(p["shape"]), **({"source": p["source"]} if p["source"] else {})} for n, p in self.parts.items()]}

    def problems(self) -> list:
        """What would make the STEP unusable: a part without a solid, or one the kernel calls invalid."""
        return problems_of([{"name": n, **measure(p["shape"])} for n, p in self.parts.items()])

    def save(self, path, manifest=None, strict: bool = True) -> dict:
        """Writes the STEP (millimetres, one named part per solid group, flat under the module) and the list of parts with
        their measures (`work/cad_parts.json` beside the STEP when that folder is there, else `<stem>.parts.json`, or
        `manifest`). `seconds` in it: making the parts (from the module's first line to the save), writing the STEP and
        measuring the parts. Stops when a part has no valid solid, unless the file it was loaded from had it so."""
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.Interface import Interface_Static
        from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB
        from OCP.STEPCAFControl import STEPCAFControl_Writer
        from OCP.STEPControl import STEPControl_AsIs
        from OCP.TCollection import TCollection_ExtendedString
        from OCP.TDataStd import TDataStd_Name
        from OCP.TDocStd import TDocStd_Document
        from OCP.TopLoc import TopLoc_Location
        from OCP.XCAFDoc import XCAFDoc_ColorGen, XCAFDoc_DocumentTool

        if not self.parts:
            raise ValueError("the module has no part")
        bad = self.problems()
        if bad and strict:
            came = set(problems_of([{"name": n, **measure(p["came"])} for n, p in self.parts.items() if p.get("came") is not None and any(x.startswith(f"{n}: ") for x in bad)]))
            if made := [x for x in bad if x not in came]:
                raise ValueError("not saved: " + "; ".join(made))
        path, t_save = Path(path), time.time()
        if os.environ.get("CADKIT_DIR"):  # the tool runs the code again into a folder of its own and compares
            path = Path(os.environ["CADKIT_DIR"]) / path.name
            manifest = path.parent / "cad_parts.json"
        doc = TDocStd_Document(TCollection_ExtendedString("BinXCAF"))
        tool, colors = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main()), XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
        XCAFDoc_DocumentTool.SetLengthUnit_s(doc, 0.001)
        root = tool.NewShape()
        TDataStd_Name.Set_s(root, TCollection_ExtendedString(self.name))
        for n, p in self.parts.items():
            label = tool.AddShape(p["shape"], False)
            TDataStd_Name.Set_s(label, TCollection_ExtendedString(n))
            comp = tool.AddComponent(root, label, TopLoc_Location())
            TDataStd_Name.Set_s(comp, TCollection_ExtendedString(n))  # product and instance carry the same name
            if p["color"]:
                colors.SetColor(label, Quantity_Color(*map(float, p["color"]), Quantity_TOC_RGB), XCAFDoc_ColorGen)
        tool.UpdateAssemblies()
        writer = STEPCAFControl_Writer()
        writer.SetNameMode(True)
        writer.SetColorMode(True)
        Interface_Static.SetCVal_s("write.step.unit", "MM")
        Interface_Static.SetIVal_s("write.step.assembly", 1)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not (writer.Transfer(doc, STEPControl_AsIs) and writer.Write(str(path)) == IFSelect_RetDone):
            raise RuntimeError(f"the STEP was not written: {path}")
        t_done = time.time()
        out = {**self.manifest(), "step": path.name, "problems": bad}
        out["seconds"] = {"parts": round(t_save - self.started, 2), "save": round(t_done - t_save, 2), "measure": round(time.time() - t_done, 2)}
        work = path.parent / "work"
        Path(manifest or (work / "cad_parts.json" if work.is_dir() else path.with_suffix(".parts.json"))).write_text(json.dumps(out, indent=1), encoding="utf-8")
        return out


# ---- which part is which after the CAD was made again ----
TOL, TOL_MM = 1e-6, 1e-4  # how far two solids may be apart and still be the same: of a volume, an area or a length; of a place


def _marks(shape) -> dict:
    """What the boundary of a shape is made of and where each piece lies: {("face", kind of surface) | ("edge", 0):
    [(area or length, x, y, z of its centre), …] sorted}."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS
    from OCP.TopTools import TopTools_IndexedMapOfShape

    out = {}
    for kind, what in ((TopAbs_FACE, "face"), (TopAbs_EDGE, "edge")):
        m = TopTools_IndexedMapOfShape()
        TopExp.MapShapes_s(shape, kind, m)
        for i in range(1, m.Extent() + 1):
            g, s = GProp_GProps(), m.FindKey(i)
            (BRepGProp.SurfaceProperties_s if what == "face" else BRepGProp.LinearProperties_s)(s, g)
            c = g.CentreOfMass()
            out.setdefault((what, int(BRepAdaptor_Surface(TopoDS.Face_s(s)).GetType()) if what == "face" else 0), []).append(
                (g.Mass(), c.X(), c.Y(), c.Z()))
    return {k: sorted(v) for k, v in out.items()}


def differ(a, b) -> bool | None:
    """Whether two shapes are different solids as they stand. This compares the solids themselves, piece by piece of
    their boundaries: the volume, then every face (kind of surface, area, where its centre lies) and every edge (length,
    centre) of the one must be a face or an edge of the other. The hashes of `measure` only say where to look. Solids
    that fill the same space with their faces split in another way count as different. None when the kernel cannot
    tell (a shape without volume, an error of the kernel)."""
    import bisect

    try:
        a, b = _shape(a), _shape(b)
        va, vb = volume(a), volume(b)
        if not (va > 0 and vb > 0):
            return None
        if abs(va - vb) > TOL * max(va, vb):
            return True
        A, B = _marks(a), _marks(b)
    except Exception:  # noqa: BLE001  (the kernel raises errors of its own)
        return None
    if {k: len(v) for k, v in A.items()} != {k: len(v) for k, v in B.items()}:
        return True
    for k, rows in A.items():
        left = list(B[k])
        for m, *p in rows:  # sorted by size on both sides: the match of a piece lies among those of its size
            lo = bisect.bisect_left(left, (m - TOL * abs(m) - 1e-9,))
            hit = next((j for j in range(lo, len(left)) if left[j][0] <= m + TOL * abs(m) + 1e-9
                        and all(abs(u - v) <= TOL_MM for u, v in zip(p, left[j][1:], strict=True))), None)
            if hit is None:
                return True
            del left[hit]
    return False


def _frames(shape) -> tuple:
    """The centre of a solid and the four ways its principal axes can point; none when two of its moments are equal
    (a round or square solid: its axes are not told apart, so a turn of it is not followed)."""
    from OCP.BRepGProp import BRepGProp
    from OCP.gp import gp_Ax3, gp_Dir
    from OCP.GProp import GProp_GProps

    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, g)
    pm, c = g.PrincipalProperties(), g.CentreOfMass()
    (m0, x), (m1, _), (m2, z) = sorted(zip(pm.Moments(), (pm.FirstAxisOfInertia(), pm.SecondAxisOfInertia(), pm.ThirdAxisOfInertia()), strict=True),
                                       key=lambda t: t[0])
    if min(m1 - m0, m2 - m1) <= 1e-4 * max(m2, 1e-12):
        return c, []
    return c, [gp_Ax3(c, gp_Dir(z.X() * sz, z.Y() * sz, z.Z() * sz), gp_Dir(x.X() * sx, x.Y() * sx, x.Z() * sx)) for sx in (1, -1) for sz in (1, -1)]


def carried(a, b) -> bool | None:
    """Whether `a`, moved as a rigid body, is the solid `b`: a shift of the centre is tried first, then the principal
    axes laid onto each other. None when these moves do not settle it, or the kernel cannot tell. Nothing is fitted."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf, gp_Vec

    try:
        a, b = _shape(a), _shape(b)
        (ca, fa), (cb, fb) = _frames(a), _frames(b)
        shift = gp_Trsf()
        shift.SetTranslation(gp_Vec(cb.X() - ca.X(), cb.Y() - ca.Y(), cb.Z() - ca.Z()))
        ways = [shift]
        for f in fb if fa else ():
            t = gp_Trsf()
            t.SetDisplacement(fa[0], f)
            ways.append(t)
        got = [differ(BRepBuilderAPI_Transform(a, t, True).Shape(), b) for t in ways]
    except Exception:  # noqa: BLE001
        return None
    return True if False in got else None if None in got or not (fa and fb) else False


def identity(old: dict | None, new: dict, shapes: tuple | None = None) -> dict:
    """How the parts of a CAD that was made again answer to those before (two lists of parts as `Module.save` writes
    them): `same` (name and solid as before), `moved` (same name and solid, another place), `changed` (same name,
    another solid), `renamed` [{from, to}] (another name, the same solid at the same place, or the only one of that
    solid), `added`, `removed`. The hashes of the lists only find the candidates: `shapes` = ({name: shape} before,
    {name: shape} now) are the solids themselves, and a part is `same`, `moved` or `renamed` only when they say so
    (`differ`, `carried`). What they could not say is `unsure` [{name | from, to, like, why}]: such a part counts as
    changed, such a pair is not followed. `ambiguous` [{from, to, why}] are equal solids that left and came under other
    names: which is which is not guessed. Names are what the record, the model and the approvals hold on to, so a part
    that keeps its name keeps what was said about it; `changed`, `renamed`, `removed`, `unsure` and `ambiguous` are what
    must be looked at again. `compared` says what was compared: "solids", or "hashes" (no shapes were given)."""
    a = {p["name"]: p for p in (old or {}).get("parts") or []}
    b = {p["name"]: p for p in new.get("parts") or []}
    A, B = shapes or ({}, {})
    out = {"same": [], "moved": [], "changed": [], "renamed": [], "added": [], "removed": [], "unsure": [], "ambiguous": []}

    def alike(n, m, placed):  # True, False, or None with the reason
        if n not in A or m not in B:
            return None, "the solids were not compared (no shape of the CAD before or after)"
        got = (None if (d := differ(A[n], B[m])) is None else not d) if placed else carried(A[n], B[m])
        return got, None if got is not None else ("the kernel could not compare the two solids" if placed else
                                                  "no rigid move from the one to the other was found to compare them")

    for n in b:
        if n in a:
            placed = a[n]["placed"] == b[n]["placed"]
            if not placed and a[n]["shape"] != b[n]["shape"]:
                out["changed"].append(n)
                continue
            got, why = alike(n, n, placed)
            if got is None:
                out["unsure"].append({"name": n, "like": "same" if placed else "moved", "why": why})
            else:
                out["same" if got and placed else "moved" if got else "changed"].append(n)
    gone, new_ = [n for n in a if n not in b], [n for n in b if n not in a]
    for kind in ("placed", "shape"):  # first the ones that stand where they stood, then those that are the only one of their solid
        for n in list(gone):
            hit = [m for m in new_ if b[m][kind] == a[n][kind]]
            if len(hit) == 1 and sum(1 for g in gone if a[g][kind] == a[n][kind]) == 1:
                got, why = alike(n, hit[0], kind == "placed")
                if got:
                    out["renamed"].append({"from": n, "to": hit[0], "by": "place and solid" if kind == "placed" else "solid"})
                    gone.remove(n)
                    new_.remove(hit[0])
                elif got is None and not any(u.get("from") == n for u in out["unsure"]):
                    out["unsure"].append({"from": n, "to": hit[0], "like": "renamed", "why": why})
    for n in gone:  # equal solids under other names: not guessed, and said
        twins, hit = [g for g in gone if a[g]["shape"] == a[n]["shape"]], [m for m in new_ if b[m]["shape"] == a[n]["shape"]]
        if hit and len(twins) + len(hit) > 2 and not any(n in x["from"] for x in out["ambiguous"]):
            out["ambiguous"].append({"from": twins, "to": hit, "why": "equal solids: which of them is which cannot be told"})
    out["added"], out["removed"], out["compared"] = new_, gone, "solids" if shapes else "hashes"
    return out


def same_parts(a: dict | None, b: dict | None) -> bool:
    """Two lists of parts name the same hashes at the same places, in the same order: a first look only; the solids
    themselves are compared by `same_cad`."""
    def key(m):
        return [(p["name"], p["placed"]) for p in (m or {}).get("parts") or []]
    return bool(a and b) and key(a) == key(b)


def shapes_of(step) -> dict:
    """{name: shape} of the leaves of a STEP file. A name the file uses more than once gets a number, as `Module.load`
    does it."""
    out = {}
    for i, (name, shape, _) in enumerate(read_step(step)):
        out[_numbered(name or f"part {i + 1}", out)] = shape
    return out


def same_cad(a, b) -> dict:
    """Whether two STEP files hold the same named solids at the same places, in the same order, as the solids themselves
    say: {"same": True | False | None, "differ": [names], "unsure": [names]}. None: a pair could not be compared."""
    A, B = shapes_of(a), shapes_of(b)
    if list(A) != list(B):
        return {"same": False, "differ": [n for n in [*A, *B] if n not in A or n not in B] or ["the order of the parts"], "unsure": []}
    got = {n: differ(A[n], B[n]) for n in A}
    bad, unsure = [n for n, d in got.items() if d], [n for n, d in got.items() if d is None]
    return {"same": False if bad else None if unsure else True, "differ": bad, "unsure": unsure}


def parts_of(step, module: str | None = None) -> dict:
    """The list of parts of a STEP file as it stands (a CAD that came as a file, or one made earlier). A name the file
    uses more than once gets a number, as `Module.load` does it."""
    m = Module(module or Path(step).stem)
    for i, (name, shape, color) in enumerate(read_step(step)):
        m.parts[_numbered(name or f"part {i + 1}", m.parts)] = {"shape": shape, "color": color, "source": None}
    return {**m.manifest(), "step": Path(step).name}


def main(argv) -> int:
    """cadkit.py parts <step> <out.json> [module]     the list of parts of a STEP file
    cadkit.py identity <old.json> <new.json> <out.json> [<old.step> <new.step>]     which part is which; with the two
                                                                                   STEP files, as the solids themselves say
    cadkit.py same <a.step> <b.step> <out.json>     whether two STEP files hold the same solids at the same places"""
    if len(argv) >= 3 and argv[0] == "parts":
        Path(argv[2]).write_text(json.dumps(parts_of(argv[1], argv[3] if len(argv) > 3 else None), indent=1), encoding="utf-8")
        return 0
    if len(argv) in (4, 6) and argv[0] == "identity":
        old = json.loads(Path(argv[1]).read_text(encoding="utf-8")) if Path(argv[1]).is_file() else None
        shapes = (shapes_of(argv[4]), shapes_of(argv[5])) if len(argv) == 6 and Path(argv[4]).is_file() and Path(argv[5]).is_file() else None
        Path(argv[3]).write_text(json.dumps(identity(old, json.loads(Path(argv[2]).read_text(encoding="utf-8")), shapes), indent=1), encoding="utf-8")
        return 0
    if len(argv) == 4 and argv[0] == "same":
        Path(argv[3]).write_text(json.dumps(same_cad(argv[1], argv[2]), indent=1), encoding="utf-8")
        return 0
    print(main.__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
