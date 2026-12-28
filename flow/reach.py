"""Does a planned motion of a robot arm run into something?"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import pickle
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

sys.path[:0] = [x for x in (str(Path(__file__).resolve().parent),) if x not in sys.path]
import arm as ARM  # noqa: E402
import keep as KEEP  # noqa: E402

GRID, SLABS, POCKET = 0.006, 8, 0.004


def box_points(size, at, grid: float = GRID) -> np.ndarray:
    """Points about `grid` apart on the faces of a box [w, d, h] whose bottom face has its centre at `at` {x, y, z, yaw_deg}."""
    w, dp, h = (max(float(v), 1e-4) for v in size)
    out = []
    for axis, (a, b, c) in enumerate(((dp, h, w), (w, h, dp), (w, dp, h))):  # the two faces across each axis
        na, nb = max(2, int(a / grid) + 1), max(2, int(b / grid) + 1)
        u, v = np.meshgrid(np.linspace(-a / 2, a / 2, na), np.linspace(-b / 2, b / 2, nb))
        for side in (-c / 2, c / 2):
            cols = [None, None, None]
            cols[axis] = np.full(u.size, side)
            cols[(axis + 1) % 3], cols[(axis + 2) % 3] = (u.ravel(), v.ravel()) if axis != 1 else (v.ravel(), u.ravel())
            out.append(np.column_stack(cols))
    P = np.vstack(out) + [0, 0, h / 2]
    t = math.radians(at.get("yaw_deg") or 0)
    R = np.array([[math.cos(t), -math.sin(t), 0], [math.sin(t), math.cos(t), 0], [0, 0, 1]])
    return P @ R.T + [at["x"], at["y"], at["z"]]


def concept_obstacles(d: dict) -> tuple[list[dict], list[str]]:
    out, blind = [], []
    for m in [m for m in d.get("modules") or [] if m.get("role") != "tool"]:  # a gripper of the person's own rides on its arm
        shown = [c for c in m.get("components") or [] if c.get("size_mm") and c.get("at") and c.get("shape") in ("box", "cylinder")]
        if not shown and m.get("kind") != "manual" and not m.get("asset"):
            blind.append(m["id"])
        for c in shown:
            s, ax = [v / 1000 for v in c["size_mm"]], c.get("axis") or "z"
            size = s if c["shape"] == "box" else (s[0], s[0], s[1]) if ax == "z" else (s[1], s[0], s[0]) if ax == "x" else (s[0], s[1], s[0])
            P = box_points(size, c["at"])
            out.append({"name": " ".join(str(x) for x in (m["id"], c.get("id"), c.get("name")) if x), "module": m["id"], "component": c.get("id"),
                        "motion": c["motion"] if isinstance(c.get("motion"), str) else None,
                        "moving": bool(c.get("motion")), "lo": P.min(axis=0), "hi": P.max(axis=0), "points": P})
    return out, blind


def link_boxes(folder: Path, gripper: str | None = None) -> dict:
    """boxes.json of an arm; with a gripper of the list other than its own, the boxes of that gripper in place of its own tool's."""
    def read(f):
        try:
            return {k: [(np.asarray(lo, float), np.asarray(hi, float)) for lo, hi in v]
                    for k, v in json.loads(Path(f).read_text(encoding="utf-8"))["links"].items()}
        except (OSError, ValueError, KeyError):
            return {}
    out = read(Path(folder) / "boxes.json")
    try:
        robot = json.loads((Path(folder) / "robot.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        robot = {}
    if not gripper or gripper == robot.get("gripper") or not out:
        return out
    own = ((robot.get("kinematics") or {}).get("tool") or {}).get("meshes") or {}
    return {**{k: v for k, v in out.items() if k not in own}, **read(Path(folder).parent / "_tools" / f"{gripper}.boxes.json")}


def slabs(folder: Path, meshes: dict, skip=()) -> dict:
    import trimesh
    out = {}
    for link, m in meshes.items():
        if link in skip or not (folder / m["file"]).is_file():
            continue
        V, F = ARM.link_mesh(folder, m)
        S = np.vstack([V, trimesh.sample.sample_surface(trimesh.Trimesh(V, F, process=False), 20000, seed=0)[0]])
        i = int(np.argmax(np.ptp(S, axis=0)))
        cuts = np.linspace(S[:, i].min(), S[:, i].max(), SLABS + 1)
        parts = [S[(S[:, i] >= a) & (S[:, i] <= b)] for a, b in zip(cuts[:-1], cuts[1:], strict=True)]
        out[link] = [[(s.min(axis=0) - 0.001).round(5).tolist(), (s.max(axis=0) + 0.001).round(5).tolist()] for s in parts if len(s)]
    return out


def still_boxes(folder: Path, robot: dict, arm: dict, boxes: dict) -> dict:
    """The boxes of what `unboxed` leaves out, for the tool and the item in it, which must not touch them either; not of a link the tool is in at home."""
    P = ARM.fk(arm, arm["home"], arm["open"])
    P = {k: np.asarray(v, float) for k, v in P.items()}
    out = slabs(folder, {k: m for k, m in (robot["kinematics"].get("meshes") or {}).items() if k in unboxed(arm)})
    return {k: v for k, v in out.items() if not tester([], boxes, depth=arm["depth"], still={k: v})(P, None, {})}


NOTE = (f"as boxes in each link's own frame (metres), measured on the maker's meshes: each mesh cut into {SLABS} slices along its longest "
        "side, each slice's box 1 mm larger all round")


def unboxed(arm: dict) -> set:
    """The links an arm's boxes leave out: its base, what is fixed to it (no moving joint between them: they reach below its mounting face and
    would meet whatever the arm stands on) and the first link."""
    def still(link):
        j = arm["by_child"].get(link)
        return j is None or (j.get("type") or "fixed") == "fixed" and still(j["parent"])
    return {arm["base"], *(c for c, j in arm["by_child"].items() if j["name"] == arm["names"][0] or still(c))}


def measure_boxes(folder: Path) -> dict:
    robot = json.loads((folder / "robot.json").read_text(encoding="utf-8"))
    arm, k = ARM.load(robot), robot["kinematics"]
    fixed = unboxed(arm)
    doc = {"robot": robot.get("id"), "note": f"the links of the arm and its tool {NOTE}; the base, what is fixed to it and the first link are left out",
           "links": slabs(folder, {**(k.get("meshes") or {}), **((k.get("tool") or {}).get("meshes") or {})}, fixed)}
    (folder / "boxes.json").write_text(json.dumps(doc, indent=1), encoding="utf-8", newline="\n")
    return doc


def measure_tool_boxes(tools: Path, gid: str) -> dict:
    """robots/_tools/<id>.boxes.json: the links of a gripper of the list."""
    t = json.loads((tools / f"{gid}.json").read_text(encoding="utf-8"))
    doc = {"tool": gid, "note": f"the links of the gripper {NOTE}", "links": slabs(tools / gid, t["kinematics"].get("meshes") or {})}
    (tools / f"{gid}.boxes.json").write_text(json.dumps(doc, indent=1), encoding="utf-8", newline="\n")
    return doc


def arm_points(model: dict, base, boxes: dict, q=None, grip=None) -> dict:
    P, B = ARM.fk(model, model["home"] if q is None else q, grip), np.asarray(base, float)
    out = {}
    for link, slabs in boxes.items():
        if link in P and slabs:
            T = B @ np.asarray(P[link], float)
            X = np.vstack([box_points(hi - lo, {"x": (lo[0] + hi[0]) / 2, "y": (lo[1] + hi[1]) / 2, "z": lo[2]}) for lo, hi in slabs])
            out[link] = X @ T[:3, :3].T + T[:3, 3]
    return out


RESTS = [(h, r, a) for h in (0.45, 0.6, 0.3) for r in (0.35, 0.5, 0.25) for a in (0, 45, -45, 90, -90, 135, -135, 180)]


def rest(model: dict, base, boxes: dict, parts: list, top: float | None = None) -> tuple[list | None, str | None]:
    """Where an arm waits. (None, None) when its own home is clear of `parts`, of the floor and of itself and stays under `top`; else
    (q, why its home is not): q is the first pose of RESTS that is (its tool straight down at a height, a distance and a side of its base,
    the first two in parts of the length of the arm), None when none is."""
    B, hits = np.asarray(base, float), tester(parts, boxes, floor=0.0, depth=model["depth"])

    def wrong(q):
        met = hits({k: B @ np.asarray(v, float) for k, v in ARM.fk(model, q, model["open"]).items()}, None, {})
        z = max((float(X[:, 2].max()) for X in arm_points(model, B, boxes, q, model["open"]).values()), default=0.0)
        return f"it meets {met}" if met else f"it reaches {z * 1000:.0f} mm high, above the space ({top * 1000:.0f} mm)" if top is not None and z > top + 0.001 else None
    why = wrong(model["home"])
    if not why:
        return None, None
    L = sum(float(np.linalg.norm(T[:3, 3])) for T, _, _ in model["chain"]) + float(np.linalg.norm(model["end"][:3, 3]))
    x, y, Bi, up = B[0, 0], B[1, 0], np.linalg.inv(B), 1.0 if B[2, 2] > 0 else -1.0
    for h, r, a in RESTS:
        w = math.atan2(y, x) + math.radians(a)
        p = B[:3, 3] + [r * L * math.cos(w), r * L * math.sin(w), up * h * L]
        T = ARM._down(Bi, p, math.degrees(w))
        q = next((q for s in ARM._sides(model, Bi, p) for q in [ARM.ik(model, T, s, 8)] if q is not None), None)
        if q is not None and not wrong(q):
            return [round(float(v), 6) for v in q], why
    return None, why


def _boxes_meet(Ta, la, ha, Tb, lb, hb) -> bool:
    """Whether two boxes (lo, hi in the frames Ta, Tb) reach into each other: no axis separates them."""
    A, R = Ta[:3, :3], Ta[:3, :3].T @ Tb[:3, :3]
    t = A.T @ (Tb[:3, :3] @ ((lb + hb) / 2) + Tb[:3, 3] - A @ ((la + ha) / 2) - Ta[:3, 3])
    ea, eb, Q = (ha - la) / 2, (hb - lb) / 2, np.abs(R) + 1e-9
    if np.any(np.abs(t) > ea + Q @ eb) or np.any(np.abs(t @ R) > ea @ Q + eb):
        return False
    for i in range(3):
        j, k = (i + 1) % 3, (i + 2) % 3
        for n in range(3):
            u, v = (n + 1) % 3, (n + 2) % 3
            if abs(t[k] * R[j, n] - t[j] * R[k, n]) > ea[j] * Q[k, n] + ea[k] * Q[j, n] + eb[u] * Q[i, v] + eb[v] * Q[i, u]:
                return False
    return True


SURE = 1e-9  # m: nearer than this to touching, the single test decides


def _any_meet(Ta, A: tuple, Tb, B: tuple) -> bool:
    """Whether any box of the set A (lo, hi: one row per box, in the frame Ta) reaches into one of the set B: what _boxes_meet says of the pairs,
    worked out for all of them at once."""
    (la, ha), (lb, hb), Ra, Rb = A, B, Ta[:3, :3], Tb[:3, :3]
    R = Ra.T @ Rb
    Q, ea, eb = np.abs(R) + 1e-9, (ha - la) / 2, (hb - lb) / 2
    t = ((((lb + hb) / 2) @ Rb.T + Tb[:3, 3])[None] - (((la + ha) / 2) @ Ra.T + Ta[:3, 3])[:, None]) @ Ra
    apart = np.maximum((np.abs(t) - ea[:, None] - (eb @ Q.T)[None]).max(axis=-1), (np.abs(t @ R) - (ea @ Q)[:, None] - eb[None]).max(axis=-1))
    i, j = np.nonzero(apart <= SURE)
    if not len(i):
        return False
    apart, t, ea, eb = apart[i, j], t[i, j].T, ea[i].T, eb[j].T
    for x in range(3):
        y, z = (x + 1) % 3, (x + 2) % 3
        for n in range(3):
            u, v = (n + 1) % 3, (n + 2) % 3
            apart = np.maximum(apart, np.abs(t[z] * R[y, n] - t[y] * R[z, n]) - (ea[y] * Q[z, n] + ea[z] * Q[y, n] + eb[u] * Q[x, v] + eb[v] * Q[x, u]))
    if (apart < -SURE).any():
        return True
    return any(_boxes_meet(Ta, la[i[k]], ha[i[k]], Tb, lb[j[k]], hb[j[k]]) for k in np.flatnonzero(apart <= SURE))


def inner_height(h: float, top: float = 0.001, bottom: float = 0.002) -> tuple[float, float]:
    k = min(1.0, h / (2 * (top + bottom))) if h > 0 else 0.0
    return bottom * k, h - top * k


def inner_half(width: float, slim: float = 0.001) -> float:
    """Half the width of an item that is tested: `slim` in from each side, for a thin sheet half of the way to its middle."""
    return width / 2 - min(slim, width / 4)


def tester(parts: list, boxes: dict, floor: float | None = None, depth: dict | None = None, still: dict | None = None):
    """The test arm.plan asks along a move. `still`: boxes of links that only the tool and the item are tested against."""
    from scipy.spatial import cKDTree
    parts = [(n, P) for n, P in parts if len(P)]
    names = [n for n, _ in parts]
    points = np.vstack([P for _, P in parts]) if parts else np.zeros((0, 3))
    label = np.repeat(np.arange(len(parts)), [len(P) for _, P in parts]) if parts else np.zeros(0, int)
    tree = cKDTree(points) if len(points) else None
    corners = np.array([[i, j, k] for i in (0, 1) for j in (0, 1) for k in (0, 1)], float)
    still = still or {}
    whole = {**boxes, **still}
    depth = {k: v for k, v in (depth or {}).items() if whole.get(k)}
    pairs = [(a, b) for a in depth for b in depth if depth[a] - depth[b] >= 3 and (b not in still or depth[a] == max(depth.values()))]
    held = [b for b in depth if max(depth.values()) - depth[b] >= 3]
    ball, sets = {}, {k: (np.array([lo for lo, _ in whole[k]], float), np.array([hi for _, hi in whole[k]], float)) for k in depth}
    for k in depth:
        c = np.mean([np.add(lo, hi) / 2 for lo, hi in whole[k]], axis=0)
        ball[k] = (c, max(float(np.linalg.norm(np.maximum(np.abs(lo - c), np.abs(hi - c)))) for lo, hi in whole[k]))

    def own(poses, item, m):
        mid = {k: poses[k][:3, :3] @ c + poses[k][:3, 3] for k, (c, _) in ball.items()}
        for a, b in pairs:
            if np.linalg.norm(mid[a] - mid[b]) < ball[a][1] + ball[b][1] and _any_meet(poses[a], sets[a], poses[b], sets[b]):
                return f"the arm's own {b}"
        if item is None or not held:
            return None
        s, T = m["size_m"], np.asarray(item, float)
        z0, z1 = inner_height(s[-1])
        x, y = inner_half(s[0]), inner_half(s[-2])
        lo, hi = np.array([-x, -y, z0]), np.array([x, y, z1])
        c, r = T[:3, :3] @ ((lo + hi) / 2) + T[:3, 3], float(np.linalg.norm(hi - lo)) / 2
        return next((f"the arm's own {b}" for b in held if np.linalg.norm(c - mid[b]) < r + ball[b][1]
                     and _any_meet(T, (lo[None], hi[None]), poses[b], sets[b])), None)

    flat = [(link, lo, hi) for link, slabs in boxes.items() for lo, hi in slabs]
    of = [(link, k, k + len(slabs)) for k, (link, slabs) in zip(np.cumsum([0, *map(len, boxes.values())]).tolist(), boxes.items(), strict=False) if len(slabs)]
    half = np.array([(hi - lo) / 2 for _, lo, hi in flat]).reshape(-1, 3)
    middle = np.array([(lo + hi) / 2 for _, lo, hi in flat]).reshape(-1, 3)
    wide = np.linalg.norm(half, axis=1) + 1e-6

    def worth(poses) -> np.ndarray:
        """The slabs that have a point near them or come near the floor; the others cannot meet anything."""
        C, low = np.empty_like(middle), np.empty(len(flat))
        for link, a, b in of:
            T = poses[link]
            C[a:b] = middle[a:b] @ T[:3, :3].T + T[:3, 3]
            low[a:b] = C[a:b, 2] - half[a:b] @ np.abs(T[2, :3])
        close = tree.query_ball_point(C, wide, return_length=True) > 0 if tree else np.zeros(len(flat), bool)
        return np.flatnonzero(close | (low < floor)) if floor is not None else np.flatnonzero(close)

    def outside(poses, item, m):
        for link, lo, hi in [flat[i] for i in worth(poses)] if flat else ():
            T = poses[link]
            if floor is not None and ((lo + (hi - lo) * corners) @ T[:3, :3].T + T[:3, 3])[:, 2].min() < floor - 0.001:
                return "the bench"
            near = tree.query_ball_point(T[:3, :3] @ ((lo + hi) / 2) + T[:3, 3], float(np.linalg.norm(hi - lo)) / 2) if tree else []
            if near:
                X = (points[near] - T[:3, 3]) @ T[:3, :3]
                inside = np.all((X > lo) & (X < hi), axis=1)
                if inside.any():
                    return names[label[near][inside][0]]
        if item is None or tree is None:
            return None
        s, item = m["size_m"], np.asarray(item, float)
        near = tree.query_ball_point(item[:3, 3] + item[:3, 2] * s[-1] / 2, float(np.linalg.norm(s)))
        if not near:
            return None
        inside = within((points[near] - item[:3, 3]) @ item[:3, :3], m)
        return names[label[near][inside][0]] if inside.any() else None

    def within(X, m):
        """Which points, in the frame of an item, lie in it."""
        s = m["size_m"]
        half = [inner_half(v) for v in s[:-1]]
        z0, z1 = inner_height(s[-1])
        inside = (X[:, 2] > z0) & (X[:, 2] < z1)
        inside &= (X[:, 0] ** 2 + X[:, 1] ** 2 < half[0] ** 2) if len(half) == 1 else (np.abs(X[:, 0]) < half[0]) & (np.abs(X[:, 1]) < half[1])
        if m.get("solid"):  # the item as it is drawn; what stands on it stays a box
            own = inside & (X[:, 2] < m["solid"]["high"])
            k = np.rint((X[own] - m["solid"]["lo"]) / m["solid"]["step"]).astype(int)
            deep = np.all((k >= 0) & (k < m["solid"]["in"].shape), axis=1)
            deep[deep] = m["solid"]["in"][tuple(k[deep].T)]
            inside[own] = deep
        return inside

    def between(a, b, m):
        """What an item with a drawing meets from one pose to the next: a wall of it may be thinner than the way between them."""
        s, way = m["size_m"], np.linalg.norm(b[:3, 3] - a[:3, 3]) + max(m["size_m"]) * np.linalg.norm(b[:3, :3] - a[:3, :3])
        near = tree.query_ball_point((a[:3, 3] + b[:3, 3]) / 2 + a[:3, 2] * s[-1] / 2, float(np.linalg.norm(s)) + way / 2) if tree and way > m["solid"]["step"] else []
        P = points[near] if near else np.zeros((0, 3))
        close = np.all(np.abs((P - a[:3, 3]) @ a[:3, :3] - [0, 0, s[-1] / 2]) < np.array([s[0], s[-2], s[-1]]) / 2 + way, axis=1)
        if not close.any():
            return None
        u = np.linspace(0, 1, math.ceil(way / m["solid"]["step"]) + 1)[1:-1, None, None]
        T = a + u * (b - a)
        inside = within(((P[close] - T[:, None, :3, 3]) @ T[:, :3, :3]).reshape(-1, 3), m).reshape(len(u), -1)
        return names[label[near][close][inside.any(axis=0)][0]] if inside.any() else None

    def hits(poses, item, m):
        return outside(poses, item, m) or own(poses, item, m)

    hits.between = between
    return hits


def touching(parts: list, boxes: dict):
    """What the links of an arm run into at a row of poses, as a function of (model, base, poses): {(name, link): the points of it inside the link and
    how deep they lie in it (m)}."""
    from scipy.spatial import cKDTree
    parts = [(n, np.asarray(P, float)) for n, P in parts if len(P)]
    points = np.vstack([P for _, P in parts]) if parts else np.zeros((0, 3))
    label, tree = np.repeat(np.arange(len(parts)), [len(P) for _, P in parts]), cKDTree(points)

    def meets(model: dict, base, poses: list) -> dict:
        B, out = np.asarray(base, float), {}
        for f in poses:
            at = {k: B @ np.asarray(v, float) for k, v in ARM.fk(model, f[1:-1], f[-1]).items()}
            for link, slabs in boxes.items():
                T = at.get(link)
                for lo, hi in slabs if T is not None else ():
                    near = np.asarray(tree.query_ball_point(T[:3, :3] @ ((lo + hi) / 2) + T[:3, 3], float(np.linalg.norm(hi - lo)) / 2), int)
                    X = (points[near] - T[:3, 3]) @ T[:3, :3]
                    deep = np.minimum(X - lo, hi - X).min(axis=1) if len(near) else np.zeros(0)
                    for k in np.unique(label[near[deep > 0]]) if (deep > 0).any() else ():
                        mine = (deep > 0) & (label[near] == k)
                        out.setdefault((parts[k][0], link), []).append((points[near[mine]], deep[mine]))
        return {k: (np.vstack([p for p, _ in v]), np.concatenate([d for _, d in v])) for k, v in out.items()}
    return meets


def nearest(model: dict, base, move: dict, meets) -> tuple | None:
    """Of the plain ways of a move that nothing of the planner lets through, the one that runs least deep into something: (turn, way, what it meets)."""
    best = None
    for turn, way, poses in ARM.ways(model, base, move):
        got = meets(model, base, poses)
        size = (max((float(d.max()) for _, d in got.values()), default=0.0), sum(len(d) for _, d in got.values()))
        if got and (best is None or size < best[0]):
            best = (size, turn, way, got)
    return best and best[1:]


def item_points(shape: str, size_m: list, bottom, R=None) -> np.ndarray:
    """Points about 3 mm apart on the surface of an item whose bottom face has its centre at `bottom`, upright or turned by R."""
    s, n = size_m, 0.003
    if shape == "cylinder":
        k, rows = max(12, int(math.pi * s[0] / n)), max(2, int(s[1] / n) + 1)
        a, z = np.meshgrid(np.linspace(0, 2 * math.pi, k, endpoint=False), np.linspace(0, s[1], rows))
        P = np.column_stack([s[0] / 2 * np.cos(a.ravel()), s[0] / 2 * np.sin(a.ravel()), z.ravel()])
        r, a2 = np.meshgrid(np.linspace(0, s[0] / 2, max(2, int(s[0] / 2 / n) + 1)), np.linspace(0, 2 * math.pi, k, endpoint=False))
        cap = np.column_stack([(r * np.cos(a2)).ravel(), (r * np.sin(a2)).ravel(), np.zeros(r.size)])
        P = np.vstack([P, cap, cap + [0, 0, s[1]]])
    else:
        P = box_points(s, {"x": 0, "y": 0, "z": 0}, n)
    return (P if R is None else P @ np.asarray(R, float).T) + np.asarray(bottom, float)


def without_pockets(P: np.ndarray, seats: list, radius: float) -> np.ndarray:
    """The points of a box that are not in the column of an item on one of the seats (the pocket the item stands in)."""
    for p in seats:
        P = P[~((np.hypot(P[:, 0] - p[0], P[:, 1] - p[1]) < radius) & (P[:, 2] > p[2] - 0.001))]
    return P


def tool_pieces(hulls: list, boxes: list, slack: float = 0.004) -> list:
    """Of the convex hulls (lo, hi, planes) of a module's collision pieces, those that are a part the design fixes to the
    tool: a piece whose sides, sorted, are no longer than the sides of one of `boxes` ((lo, hi) in m, the bodies of
    `tool_part`) by more than `slack`, and at least half as long. The CAD of the arm's module may draw such a part where it
    stood when drawn, but the tool carries its own copy: the drawn one is not in the way."""
    want = [np.sort(np.asarray(hi, float) - np.asarray(lo, float)) for lo, hi in boxes]
    return [h for h in hulls if h is not None and any(np.all(np.sort(h[1] - h[0]) <= w + slack) and np.all(np.sort(h[1] - h[0]) >= w / 2) for w in want)]


def without_pieces(P: np.ndarray, hulls: list, grow: float = 0.003) -> np.ndarray:
    """The points of P that are not in a hull (lo, hi, planes as of scipy's ConvexHull) or within `grow` of it."""
    keep = np.ones(len(P), bool)
    for lo, hi, eq in hulls:
        near = np.flatnonzero(np.all((P > lo - grow) & (P < hi + grow), axis=1))
        if len(near):
            keep[near[(P[near] @ eq[:, :3].T + eq[:, 3]).max(1) < grow]] = False
    return P[keep]


def in_the_way(obstacles: list, r: dict) -> tuple[list, list]:
    seats, parts, away = [r["from"], r["to"]], [], []
    radius = max(r["size_m"][:-1]) / 2 + POCKET
    for o in obstacles:
        near = [p for p in [*seats, *([np.add(r["at"]["over"], q) for q in r["at"].get("path") or [[0, 0, 0]]] if r.get("at") else [])]
                if o["lo"][0] < p[0] + 0.06 and o["hi"][0] > p[0] - 0.06 and o["lo"][1] < p[1] + 0.06 and o["hi"][1] > p[1] - 0.06
                and o["hi"][2] > p[2] + 0.002]
        if o["moving"] and near:
            away.append(o["name"])
            continue
        parts.append((o["name"], without_pockets(o["points"], seats, radius)))
    for name, shape, size, xyz, *turn in r.get("others") or []:
        parts.append((f"the item {name}", without_pockets(item_points(shape, size, xyz, turn[0] if turn else None), seats, radius)))
    return parts, away


def carried(obstacles: list, moved: dict) -> list:
    """The placed components of a module that a mobile robot has driven from where it waits ([x0, y0, yaw0_deg, x1, y1, yaw1_deg]) to where it stands."""
    out = []
    for o in obstacles:
        x0, y0, w0, x1, y1, w1 = moved.get(o["module"]) or (0, 0, 0, 0, 0, 0)
        if (x0, y0, w0) == (x1, y1, w1):
            out.append(o)
            continue
        t = math.radians(w1 - w0)
        P = (o["points"] - [x0, y0, 0]) @ np.array([[math.cos(t), math.sin(t), 0], [-math.sin(t), math.cos(t), 0], [0, 0, 1]]) + [x1, y1, 0]
        out.append({**o, "points": P, "lo": P.min(axis=0), "hi": P.max(axis=0)})
    return out


def with_joints(arm: dict, base, move: dict, work):
    """work(), with the joint values the solver found for this move of this arm before: they do not depend on what stands around, so a layout in which
    something else has moved needs only what it asks anew."""
    if KEEP.off():
        return work()
    key, t = KEEP.mark(Path(ARM.__file__), arm, np.asarray(base, float), move), time.monotonic()
    there, known = KEEP.find("joints", key)
    ARM.KNOWN, n = known if there else {}, len(known) if there else 0
    try:
        return work()
    finally:
        known, ARM.KNOWN = ARM.KNOWN, None
        if len(known) > n and time.monotonic() - t > 1 and len(known) < 400_000:
            KEEP.store("joints", key, known)


def _plan_one(job: tuple) -> dict:
    model, base, move, parts, boxes = job
    got = with_joints(model, base, move, lambda: ARM.plan(model, base, [move], hits=tester(parts, boxes, 0.0, model["depth"], model.get("still"))))
    mv = (got["moves"] or [{}])[0]
    return ({"status": "fail", "reason": got["problems"][0].split(": ", 1)[-1]} if got["problems"] else
            {"status": "fail", "meets": mv["meets"], "turn_deg": mv.get("turn_deg"), "reason": ARM.met_words(mv)} if mv.get("meets") else
            {"status": "pass", "turn_deg": mv.get("turn_deg"),
             "reason": f"{mv.get('path')}, the tool {mv.get('clear_z', 0) * 1000:.0f} mm high on the way"})


def _plan_all(jobs: dict) -> dict:
    keys, workers = list(jobs), int(os.environ.get("SHAPE_PLAN_WORKERS") or max(1, (os.cpu_count() or 2) - 2))
    if len(keys) > 1 and workers > 1:
        try:
            from concurrent.futures import ProcessPoolExecutor
            with ProcessPoolExecutor(max_workers=min(workers, len(keys))) as pool:
                return dict(zip(keys, pool.map(_plan_one, [jobs[k] for k in keys])))
        except Exception:  # noqa: BLE001
            pass
    return {k: _plan_one(jobs[k]) for k in keys}


_FIXED: dict = {}


def _fixed(path: str) -> None:
    with open(path, "rb") as f:
        _FIXED.update(pickle.load(f))


def _row(job: tuple) -> dict:
    arm, base, move, boxes, *groups = job
    if not boxes:
        return ARM.plan(arm, base, [move])
    parts = [x if len(x) == 2 else (x[0], _FIXED[x[1]] if x[2] is None else _FIXED[x[1]] @ x[2][:3, :3].T + x[2][:3, 3]) for g in groups for x in g]
    return with_joints(arm, base, move, lambda: ARM.plan(arm, base, [move], hits=tester(parts, boxes, 0.0, arm["depth"], arm.get("still"))))


class Ahead:
    """The motions of the rows of a batch. Each starts and ends with the arm at rest, so it does not depend on the one before: the rows are gone
    through once to collect what has to be planned (`collect`), that is planned on several cores, and then they are played with the results. A
    motion that was not foreseen is planned when it is needed, so the result is the one of planning them one after the other."""

    def __init__(self, fixed: dict):
        _FIXED.clear()
        _FIXED.update(fixed)  # key -> points that keep their shape: the bodies of the modules (in their own frames) and the solids of the room
        self.marks, self.jobs, self.got, self.collect = {}, {}, {}, False
        self.code = KEEP.mark(Path(__file__), Path(ARM.__file__))

    def plan(self, arm: dict, base: list, move: dict, boxes: dict, *groups: list) -> dict:
        """The motion of one row through what stands around: rows (name, points), or (name, key of fixed points, pose or None)."""
        told = []
        for x in (x for g in groups for x in g):
            if len(x) == 3 and x[1] not in self.marks:
                self.marks[x[1]] = KEEP.mark(_FIXED[x[1]])
            told += [x[0], np.asarray(x[1])] if len(x) == 2 else [[x[0], self.marks[x[1]], x[2]]]
        key = KEEP.mark(self.code, arm, base, move, {k: [[lo, hi] for lo, hi in v] for k, v in boxes.items()}, *told)
        job = (arm, base, move, boxes, *groups)
        if self.collect:
            self.jobs[key] = job
            return {"problems": ["ahead: not planned yet"], "moves": [], "holds": [], "frames": []}
        if key not in self.got:
            there, got = (False, None) if KEEP.off() else KEEP.find("motion", key)
            self.got[key] = got if there else _row(job)
            if not there and not KEEP.off():
                KEEP.store("motion", key, self.got[key])
        return copy.deepcopy(self.got[key])

    def run(self) -> None:
        """Plan what was collected and is not kept from an earlier run."""
        self.collect = False
        for key in list(self.jobs):
            there, got = (False, None) if KEEP.off() else KEEP.find("motion", key)
            if there:
                self.got[key] = got
                del self.jobs[key]
        workers = min(_workers(), len(self.jobs))
        if workers < 2:
            return
        with tempfile.TemporaryDirectory(prefix="shape_plan_") as tmp:
            f = Path(tmp) / "fixed.pickle"
            with open(f, "wb") as s:
                pickle.dump(_FIXED, s, protocol=pickle.HIGHEST_PROTOCOL)
            try:
                from concurrent.futures import ProcessPoolExecutor
                with ProcessPoolExecutor(workers, initializer=_fixed, initargs=(str(f),)) as pool:
                    for key, got in zip(self.jobs, pool.map(_row, self.jobs.values()), strict=True):
                        self.got[key] = got
                        if not KEEP.off():
                            KEEP.store("motion", key, got)
            except Exception:  # noqa: BLE001  no processes to be had, or no memory for them: the rows are planned as they come
                pass
        self.jobs.clear()


def _workers() -> int:
    """How many motions are planned at once: the cores but two, and no more than the free memory carries."""
    if said := os.environ.get("SHAPE_PLAN_WORKERS"):
        return int(said)
    try:
        import psutil
        room = int(psutil.virtual_memory().available / 1.5e9) - 1
    except ImportError:
        room = 4
    return max(1, min((os.cpu_count() or 2) - 2, room))


def plan_concept(d: dict, moves: list, robots: Path, cache: Path | None = None) -> dict:
    """The motions of the design's arms, planned through the placed components of the concept."""
    mods = {m["id"]: m for m in d.get("modules") or []}
    (obstacles, blind), out, away, arms, rests = concept_obstacles(d), [], set(), {}, {}
    named = {o["name"]: o for o in obstacles}

    def holds(o, r):
        return any(o["lo"][0] <= p[0] <= o["hi"][0] and o["lo"][1] <= p[1] <= o["hi"][1] and o["lo"][2] <= p[2] + 0.002
                   and o["hi"][2] <= p[2] + r["size_m"][-1] + 1e-9 for p in (r["from"], r["to"]))  # under or around the item, not over its top
    try:
        known = json.loads(cache.read_text(encoding="utf-8")) if cache and cache.is_file() else {}
    except (OSError, ValueError):
        known = {}
    rows, jobs = [], {}
    for r in moves:
        a = (mods.get(r["by"]) or {}).get("asset")
        if not a:
            continue
        if a.get("gripper") in mods:
            out.append({"n": r["n"], "status": "unknown", "reason": f"the gripper of {r['by']} is the person's own ({a['gripper']}): its shape is known "
                                                                     "only from its model, so this way is planned in the system stage"})
            continue
        if r["by"] not in arms:
            try:
                robot = ARM.robot_of(robots, a)
            except (OSError, ValueError):
                robot = {}
            robot = ARM.extend(robot, ARM.tool_parts(d, r["by"]))  # the tool as the design builds it
            arms[r["by"]] = (ARM.load(robot) if robot.get("kinematics") else None, link_boxes(Path(robots) / a["robot"], a.get("gripper")))
        (model, boxes), at = arms[r["by"]], r.get("base") or a["at"]
        w = math.radians(at.get("yaw_deg") or 0)
        base = ARM.base_pose(at) if at.get("roll_deg") else [[math.cos(w), -math.sin(w), 0.0, at["x"]], [math.sin(w), math.cos(w), 0.0, at["y"]],
                                                              [0.0, 0.0, 1.0, at.get("z") or 0.0], [0, 0, 0, 1.0]]
        if not model or not boxes:
            out.append({"n": r["n"], "status": "unknown", "reason": f"{a['robot']} has no kinematics or no link boxes here: the motion is not planned"})
            continue
        if r["by"] not in rests:  # an arm whose own zero pose does not fit where it stands waits folded; one that rides on a mobile robot keeps its own
            rests[r["by"]] = None if a["at"].get("on") else rest(
                model, base, boxes, [(o["name"], o["points"]) for o in obstacles if not o["moving"]], (d.get("space") or {}).get("height_m"))[0]
            model["home"] = rests[r["by"]] or model["home"]
        parts, gone = in_the_way(carried(obstacles, r.get("moved") or {}), r)
        away.update(gone)
        move = {k: r[k] for k in ("item", "shape", "size_m", "from", "to", "grip", "grip_below_top", "grip_at", "at") if r.get(k) is not None}
        key = hashlib.sha256(json.dumps([{**a, "at": at}, move, [(n, len(P), P.sum(axis=0).round(4).tolist()) for n, P in parts], model["depth"],
                                         *([rests[r["by"]]] if rests[r["by"]] else []), *([tp] if (tp := ARM.tool_parts(d, r["by"])) else [])],
                                        sort_keys=True, default=str).encode()).hexdigest()[:20]
        if key not in known and key not in jobs:
            jobs[key] = (model, base, move, parts, boxes)
        rows.append((len(out), r, key, gone))
        out.append(None)
    known.update(_plan_all(jobs))
    for i, r, key, gone in rows:
        out[i] = {"n": r["n"], **known[key], **({"away": [{"name": n, **{k: named[n].get(k) for k in ("module", "component", "motion")},
                                                          "carries": holds(named[n], r)} for n in gone]} if gone else {})}
    if cache:
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(known), encoding="utf-8")
        except OSError:
            pass
    return {"rows": out, "away": sorted(away), "blind": blind}


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "boxes":
        doc = measure_boxes(Path(sys.argv[2]))
        print(f"wrote {Path(sys.argv[2]) / 'boxes.json'}: {len(doc['links'])} links")
    else:
        print(__doc__)
