"""A module's STEP file as others may see it: boxes for the parts that are not for sharing, the holes, pockets and inside of the other parts filled
in when asked, and no part that is closed in by others.

usage: plain_shape.py <job.json>
job: {"step", "out", "drawing", "name", "up", "known": [names] or null, "box": [names], "keep": [names] or null}
A part that is not known (not in the record of the parts) is a box too; known null: all are. keep null: the other parts stay as they are.
prints {"filled": [...], "boxes": [...], "hidden": [...], "open": [...]}, the names of the parts; open: a hole is still in it"""
from __future__ import annotations

import json
import math
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "2_cad")]
import cadkit as K  # noqa: E402
import part_mesh  # noqa: E402

CELLS = 200  # along the longest side of the module, to see which parts the air from outside reaches


def items(shape, kind, *outside_of) -> list:
    from OCP.TopExp import TopExp_Explorer

    out, e = [], TopExp_Explorer(shape, kind, *outside_of)
    while e.More():
        out.append(e.Current())
        e.Next()
    return out


def along(edge, n: int = 5) -> np.ndarray:
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.TopoDS import TopoDS

    edge = TopoDS.Edge_s(edge)
    if BRep_Tool.Degenerated_s(edge):
        return np.empty((0, 3))
    c = BRepAdaptor_Curve(edge)
    return np.array([[p.X(), p.Y(), p.Z()] for p in map(c.Value, np.linspace(c.FirstParameter(), c.LastParameter(), n))])


def normal(face, at):
    from OCP.BRep import BRep_Tool
    from OCP.GeomLProp import GeomLProp_SLProps
    from OCP.gp import gp_Pnt
    from OCP.ShapeAnalysis import ShapeAnalysis_Surface
    from OCP.TopAbs import TopAbs_REVERSED

    s = BRep_Tool.Surface_s(face)
    uv = ShapeAnalysis_Surface(s).ValueOfUV(gp_Pnt(*at), 1e-3)
    p = GeomLProp_SLProps(s, uv.X(), uv.Y(), 1, 1e-6)
    if not p.IsNormalDefined():
        return np.zeros(3)
    n = np.array([p.Normal().X(), p.Normal().Y(), p.Normal().Z()])
    return -n if face.Orientation() == TopAbs_REVERSED else n


def merged(solid):
    """The solid with the pieces of one plane or one round face put together, or as it is when it has none."""
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID

    tool = ShapeUpgrade_UnifySameDomain(solid, True, True, False)
    tool.Build()
    new = items(tool.Shape(), TopAbs_SOLID)
    return new[0] if len(new) == 1 and len(items(new[0], TopAbs_FACE)) < len(items(solid, TopAbs_FACE)) and around(new[0], solid) else solid


def around(new, old) -> bool:
    from OCP.BRepCheck import BRepCheck_Analyzer

    return (BRepCheck_Analyzer(new).IsValid() or not BRepCheck_Analyzer(old).IsValid()) and K.volume(new) >= 0.999 * K.volume(old) and np.abs(np.subtract(K.bbox(new), K.bbox(old))).max() < 0.01


def without(solid, faces):
    """The solid with these faces taken away and the ones around them closed over the gap, or None when it cannot be done or takes anything else away."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Defeaturing
    from OCP.TopAbs import TopAbs_SOLID

    tool = BRepAlgoAPI_Defeaturing()
    tool.SetShape(solid)
    for f in faces:
        tool.AddFaceToRemove(f)
    tool.Build()
    new = items(tool.Shape(), TopAbs_SOLID) if tool.IsDone() else []
    return new[0] if len(new) == 1 and around(new[0], solid) and K.volume(K.cut(solid, new[0])) < 1e-5 * K.volume(solid) else None


def net(shape) -> tuple:
    """The faces of a shape, the numbers of the edges of each, the faces at each edge, points on each edge, and the map of the edges."""
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS
    from OCP.TopTools import TopTools_IndexedMapOfShape

    of, beside = TopTools_IndexedMapOfShape(), defaultdict(set)
    TopExp.MapShapes_s(shape, TopAbs_EDGE, of)
    faces = [TopoDS.Face_s(f) for f in items(shape, TopAbs_FACE)]
    edges = [{of.FindIndex(e) for e in items(f, TopAbs_EDGE)} for f in faces]
    for i, own in enumerate(edges):
        for k in own:
            beside[k].add(i)
    return faces, edges, beside, {k: along(of.FindKey(k)) for k in range(1, of.Extent() + 1)}, of


def round_holes(solid) -> tuple[list, int]:
    """The faces of the round holes: walls that face their own axis and go all the way round it, with the faces between them (the end of a blind hole).
    And how many more there are with free-form faces around them, which the kernel takes minutes to extend over the gap."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_BezierSurface, GeomAbs_BSplineSurface, GeomAbs_Cylinder

    faces, edges, beside, line, _ = net(solid)
    walls, out, slow, xyz = defaultdict(dict), set(), 0, lambda p: np.array([p.X(), p.Y(), p.Z()])
    for i, f in enumerate(faces):
        a = BRepAdaptor_Surface(f)
        if a.GetType() != GeomAbs_Cylinder:
            continue
        c, wide = a.Cylinder(), a.LastUParameter() - a.FirstUParameter()
        o, d = xyz(c.Axis().Location()), xyz(c.Axis().Direction())
        at = xyz(a.Value(a.FirstUParameter() + wide / 2, (a.FirstVParameter() + a.LastVParameter()) / 2)) - o
        if normal(f, at + o) @ (at - at @ d * d) < 0:
            d = d * np.sign(d[np.abs(d).argmax()])
            walls[(*(np.round(d, 4) + 0.0), *(np.round(o - o @ d * d, 2) + 0.0), round(c.Radius(), 3))][i] = wide
    for (*axis, r), own in walls.items():
        if sum(own.values()) < 2 * math.pi - 0.01:
            continue
        d, foot, mine, todo = np.array(axis[:3]), np.array(axis[3:]), set(own), list(own)
        while todo:
            for j in {j for k in edges[todo.pop()] for j in beside[k]} - mine:
                p = np.vstack([line[k] for k in edges[j]])
                if len(p) and np.linalg.norm(np.cross(p - foot, d), axis=1).max() < r + 0.01:
                    mine.add(j)
                    todo.append(j)
        near = {j for i in mine for k in edges[i] for j in beside[k]} - mine
        if sum(BRepAdaptor_Surface(faces[j]).GetType() in (GeomAbs_BezierSurface, GeomAbs_BSplineSurface) for j in near) > 2:
            slow += 1
        else:
            out |= mine
    return [faces[i] for i in sorted(out)], slow


def across_seam(face, of) -> list:
    """The openings that lie across the seam of a face that goes all the way round: there the outer edge of the face runs around them too."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve2d
    from OCP.BRepTools import BRepTools
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_VERTEX
    from OCP.TopoDS import TopoDS

    def places(e):
        c = BRepAdaptor_Curve2d(e, face)
        return np.array([[p.X(), p.Y()] for p in map(c.Value, np.linspace(c.FirstParameter(), c.LastParameter(), 9))])

    rows = [TopoDS.Edge_s(e) for e in items(BRepTools.OuterWire_s(face), TopAbs_EDGE)]
    seam = [np.ptp(places(e), axis=0).argmin() for e in rows if BRep_Tool.IsClosed_s(e, face)]  # a seam runs across the way round: 0 is u, 1 is v
    if not seam or len(set(seam)) > 1:
        return []
    k, (u0, u1, v0, v1) = seam[0], BRep_Tool.Surface_s(face).Bounds()
    loops = []  # [edges, corners, places on the way round], joined where they touch
    for e in rows:
        if BRep_Tool.IsClosed_s(e, face) or BRep_Tool.Degenerated_s(e):
            continue
        one = [{of.FindIndex(e)}, set(), list(places(e)[:, k] / (u1 - u0, v1 - v0)[k] % 1)]
        one[1] = {tuple(np.round([q.X(), q.Y(), q.Z()], 4)) for q in (BRep_Tool.Pnt_s(TopoDS.Vertex_s(v)) for v in items(e, TopAbs_VERTEX))}
        for other in [x for x in loops if x[1] & one[1]]:
            loops.remove(other)
            one = [one[0] | other[0], one[1] | other[1], one[2] + other[2]]
        loops.append(one)
    wide = lambda at: np.diff(np.sort([*at, min(at) + 1])).max() < 0.45  # noqa: E731 - goes all the way round: an end of the face
    return [own for own, _, at in loops if not wide(at)]


def filled(solid, seams: bool = True, leave=None):
    """(The outside of a solid without its holes and pockets, how many openings were closed, how many stay). A face with an opening in it keeps its
    outer edge only, and what lies behind the opening goes; what stands on a face stays. When that makes no good solid around the old one, as many
    openings are closed as make one (leave: the openings that stay, for these tries); None when there is none."""
    from OCP.BRep import BRep_Builder, BRep_Tool
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
    from OCP.BRepClass3d import BRepClass3d
    from OCP.BRepTools import BRepTools
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FORWARD, TopAbs_SHELL, TopAbs_WIRE
    from OCP.TopoDS import TopoDS, TopoDS_Shell

    shell = BRepClass3d.OuterShell_s(TopoDS.Solid_s(solid))
    faces, edges, beside, line, of = net(shell)
    ids = lambda shape: {of.FindIndex(e) for e in items(shape, TopAbs_EDGE)}  # noqa: E731
    holes, stay = {}, 0  # (face, number of the wire, below 0 across its seam) -> its edges, where the faces behind go into the body
    for i, f in enumerate(faces):
        outer = BRepTools.OuterWire_s(f)
        inner = [(n, ids(w)) for n, w in enumerate(items(f, TopAbs_WIRE)) if not w.IsSame(outer)]
        for n, own in inner + [(-n, own) for n, own in enumerate(across_seam(f, of), 1)]:
            deep = []
            for k in own:
                if len(line[k]):
                    at = line[k][2]
                    deep += [((np.vstack([line[e] for e in edges[j]]) - at) @ normal(f, at)).mean() for j in beside[k] - {i}]
            if deep and np.mean(deep) < -1e-9:
                if n < 0 and not seams or (i, n) in (leave or ()):
                    stay += 1
                else:
                    holes[i, n] = own
    first, box = 0, np.reshape(K.bbox(shell), (2, 3))
    far = lambda p: np.linalg.norm(p - box.mean(0), axis=1).max() if len(p) else -1.0  # noqa: E731
    if line:  # the edge that is farthest from the middle is on the outside
        k = max(sorted(line, key=lambda k: -far(line[k]))[:40], key=lambda k: far(along(of.FindKey(k), 65)))
        first = max(beside[k], key=lambda i: math.dist(*np.reshape(K.bbox(faces[i]), (2, 3))))
    while True:
        closed, seen, todo = {(i, k) for (i, _), own in holes.items() for k in own}, {first}, [first]
        while todo:
            i = todo.pop()
            for j in {j for k in edges[i] if (i, k) not in closed for j in beside[k]} - seen:
                seen.add(j)
                todo.append(j)
        # what is reached another way (a slot that is open at the side) is of the outside: its openings stay
        through = [h for h, own in holes.items() if h[0] in seen and any(j in seen for k in own for j in beside[k] - {h[0]})]
        if not through:
            break
        stay += len(through)
        for h in through:
            del holes[h]
    if not holes and len(items(solid, TopAbs_SHELL)) == 1:
        return solid, 0, stay
    if any(n < 0 for _, n in holes):  # the kernel closes the faces over what is taken away
        new = without(BRepBuilderAPI_MakeSolid(shell).Solid(), [f for i, f in enumerate(faces) if i not in seen])
        return filled(solid, False, leave) if new is None else (new, len(holes), stay)
    builder, new, count = BRep_Builder(), TopoDS_Shell(), 0
    builder.MakeShell(new)
    for i in sorted(seen):
        f, shut = faces[i], {n for j, n in holes if j == i}
        if shut:
            g = TopoDS.Face_s(f.EmptyCopied()).Oriented(TopAbs_FORWARD)
            for n, w in enumerate(items(f.Oriented(TopAbs_FORWARD), TopAbs_WIRE)):
                if n not in shut:
                    builder.Add(g, w)
            f, count = g.Oriented(f.Orientation()), count + len(shut)
        builder.Add(new, f)
    if BRep_Tool.IsClosed_s(new):
        new.Closed(True)
        out = BRepBuilderAPI_MakeSolid(new).Solid()
        if around(out, solid):
            return out, count, stay
    if leave is not None or not holes:
        return None, count, stay
    every, shut = sorted(holes), set()
    tries = [every[:len(every) // 2], every[len(every) // 2:]]
    while tries:
        some = tries.pop()
        if filled(solid, seams, set(every) - shut - set(some))[0] is not None:
            shut |= set(some)
        elif len(some) > 1:
            tries += [some[:len(some) // 2], some[len(some) // 2:]]
    return filled(solid, seams, set(every) - shut)


def outside(shape, left: list | None = None):
    """A part with its holes, pockets and inside filled in (the shape itself when it has none), or None when it cannot be made. left: gets how many
    openings of each solid stay."""
    from OCP.BRep import BRep_Builder
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID
    from OCP.TopoDS import TopoDS_Compound

    was, solids = items(shape, TopAbs_SOLID), []
    try:
        for s in was:
            one = merged(s)
            new, _, stay = filled(one)
            if new is None and one is not s:
                new, _, stay = filled(one := s)
            if new is not None:
                walls, slow = round_holes(new)  # that lead into a slot that stays
                if walls:
                    if (more := without(new, walls)) is not None:
                        new, _, stay = filled(more)
                        new = more if new is None else new
                    walls, slow = round_holes(new)
                stay += len(walls) + slow
            if new is None and len(was) > 1:
                new = box_around(s)
            solids.append(s if new is one else new)
            if left is not None:
                left.append(stay)
        if not solids or None in solids:
            return None
        if len(solids) > 1:
            inner = closed_in(part_mesh.meshes_of(list(enumerate(solids))))
            solids = [s for i, s in enumerate(solids) if i not in inner]
    except Exception:  # noqa: BLE001 - the CAD kernel: a box stands in
        return None
    if len(solids) == len(was) and all(a is b for a, b in zip(solids, was)) and not items(shape, TopAbs_FACE, TopAbs_SOLID) and not items(shape, TopAbs_EDGE, TopAbs_FACE):
        return shape
    if len(solids) == 1:
        return solids[0]
    out, builder = TopoDS_Compound(), BRep_Builder()
    builder.MakeCompound(out)
    for s in solids:
        builder.Add(out, s)
    return out


def outside_once(shape, left: list, done: dict):
    """outside(), worked out once for a part that is used many times. done: what was worked out."""
    from OCP.TopLoc import TopLoc_Location

    bare = shape.Located(TopLoc_Location())
    if hash(bare) not in done:
        stay = []
        done[hash(bare)] = (bare, outside(bare, stay), stay)
    bare, new, stay = done[hash(bare)]
    left += stay
    return shape if new is bare else new and new.Moved(shape.Location())


def box_around(shape):
    x0, y0, z0, x1, y1, z1 = K.bbox(shape)
    return K.box(*(max(d, 0.01) for d in (x1 - x0, y1 - y0, z1 - z0)), at=(x0, y0, z0))


def closed_in(found: dict) -> list:
    """The parts that the air from outside does not reach."""
    from scipy import ndimage

    low, high = np.min([v.min(0) for v, _ in found.values()], axis=0), np.max([v.max(0) for v, _ in found.values()], axis=0)
    step = float((high - low).max()) / CELLS
    full, cells = np.zeros(np.ceil((high - low) / step).astype(int) + 4, bool), {}
    for name, (v, f) in found.items():
        t = v[f]
        long = np.linalg.norm(np.roll(t, -1, 1) - np.roll(t, -2, 1), axis=2).argmax(1)  # points from the corner across the longest side
        a, b, c = (t[np.arange(len(t)), (long + k) % 3] for k in range(3))
        count = np.stack([np.linalg.norm(x - a, axis=1) * 2 / step for x in (b, c)], 1).astype(int) + 1
        mine = []
        for m, n in np.unique(count, axis=0):
            on = (count == (m, n)).all(1)
            s, r = (x.ravel()[:, None, None] for x in np.meshgrid(np.linspace(0, 1, m + 1), np.linspace(0, 1, n + 1)))
            at = a[on] + s * (b - a)[on] + r * (1 - s) * (c - a)[on]
            mine.append(np.unique(np.ravel_multi_index((((at.reshape(-1, 3) - low) / step).astype(int) + 2).T, full.shape)))
        cells[name] = np.concatenate(mine)
        full.flat[cells[name]] = True
    air, _ = ndimage.label(~full)
    near = ndimage.binary_dilation(air == air[0, 0, 0]).ravel()
    return [name for name, at in cells.items() if not near[at].any()]


def make(job: dict, was: dict | None = None) -> dict:
    """was: gets the triangles of each part as it was."""
    from aflow import UP

    M, box, keep = K.Module(job["name"]), set(job["box"]), None if job["keep"] is None else set(job["keep"])
    M.load(job["step"])
    if missing := sorted(box - set(M.names())):
        raise ValueError(f"not in the STEP file by name: {', '.join(missing[:5])}")
    if was is not None:
        was.update(part_mesh.meshes_of([(n, M.get(n)) for n in M.names()]))
    done: dict = {}
    known, out = set(M.names() if job["known"] is None else job["known"]), {"filled": [], "boxes": [], "hidden": [], "open": []}
    for name in M.names():
        shape, left = M.get(name), []
        plain = None if name in box or name not in known else shape if keep is None or name in keep else outside_once(shape, left, done)
        if plain is None:
            out["boxes"].append(name)
        elif plain is not shape:
            out["filled"].append(name)
        if plain is not None and any(left):
            out["open"].append(name)
        M.replace(name, plain if plain is not None else box_around(shape))
    found = part_mesh.meshes_of([(n, M.get(n)) for n in M.names()])
    if keep is not None:
        out["hidden"] = [n for n in closed_in(found) if n not in keep]
        for n in out["hidden"]:
            M.remove(n)
            del found[n]
    with tempfile.TemporaryDirectory(prefix="plain_shape_") as t:
        M.save(Path(job["out"]), manifest=Path(t) / "parts.json", strict=False)
    part_mesh.write(found, UP.get(job["up"], UP["+Z"]), Path(job["drawing"]))
    return {k: [n for n in v if k == "hidden" or n not in out["hidden"]] for k, v in out.items()}


if __name__ == "__main__":
    try:
        print(json.dumps(make(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))))
    except (ValueError, RuntimeError) as e:
        print(json.dumps({"error": str(e)}))
        sys.exit(1)
