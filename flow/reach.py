"""Does a planned motion of a robot arm run into something? numpy, scipy and arm.py only.

Stage 1 uses it on the concept, before any CAD: the placed components of every module are boxes, and the arm of the
design is planned through them (`plan_concept`; `tools/concept.py` calls it when this file lies next to it). The
system level uses the same test on the models of the modules (`tester`).

    python reach.py boxes <robot folder>     writes boxes.json: the links of the arm as boxes, from the maker's meshes
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [x for x in (str(Path(__file__).resolve().parent),) if x not in sys.path]
import arm as ARM  # noqa: E402

GRID, SLABS, POCKET = 0.006, 8, 0.004  # points on a concept box; slices of a link; room around an item in what holds it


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
    """Every placed component of the design as the box around it: [{name, module, moving, lo, hi, points}], and the
    modules that place none (nothing of them stands in the way here). A component that moves stands where it is drawn."""
    out, blind = [], []
    for m in d.get("modules") or []:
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


def link_boxes(folder: Path) -> dict:
    """The links of an arm and its tool as boxes in each link's own frame, {link: [(lo, hi), ...]}: from boxes.json in
    the robot's folder (written by `boxes`, below)."""
    try:
        return {k: [(np.asarray(lo, float), np.asarray(hi, float)) for lo, hi in v]
                for k, v in json.loads((Path(folder) / "boxes.json").read_text(encoding="utf-8"))["links"].items()}
    except (OSError, ValueError, KeyError):
        return {}


def measure_boxes(folder: Path) -> dict:
    """boxes.json of a robot folder, from the maker's meshes: every link of the tool and of the arm from its second
    moving link on (the base and the first link stand on their module), its mesh cut into SLABS slices along its
    longest side, each slice's box 1 mm larger all round."""
    import trimesh
    robot = json.loads((folder / "robot.json").read_text(encoding="utf-8"))
    arm, k = ARM.load(robot), robot["kinematics"]
    fixed = {arm["base"], *(c for c, j in arm["by_child"].items() if j["name"] == arm["names"][0])}
    out = {}
    for link, m in {**(k.get("meshes") or {}), **((k.get("tool") or {}).get("meshes") or {})}.items():
        if link in fixed or not (folder / m["file"]).is_file():
            continue
        mesh = trimesh.load_mesh(folder / m["file"])
        mesh = mesh.dump(concatenate=True) if isinstance(mesh, trimesh.Scene) else mesh
        own = ARM._pose(m.get("xyz") or [0, 0, 0], m.get("rpy") or [0, 0, 0])
        V = (np.asarray(mesh.vertices, float) * (m.get("scale") or [1, 1, 1])) @ own[:3, :3].T + own[:3, 3]
        S = np.vstack([V, trimesh.sample.sample_surface(trimesh.Trimesh(V, mesh.faces, process=False), 20000, seed=0)[0]])
        i = int(np.argmax(np.ptp(S, axis=0)))
        cuts = np.linspace(S[:, i].min(), S[:, i].max(), SLABS + 1)
        parts = [S[(S[:, i] >= a) & (S[:, i] <= b)] for a, b in zip(cuts[:-1], cuts[1:], strict=True)]
        out[link] = [[(s.min(axis=0) - 0.001).round(5).tolist(), (s.max(axis=0) + 0.001).round(5).tolist()] for s in parts if len(s)]
    doc = {"robot": robot.get("id"), "note": "the links of the arm and its tool as boxes in each link's own frame (metres), measured on the "
           f"maker's meshes: each mesh cut into {SLABS} slices along its longest side, each slice's box 1 mm larger all round; the base and "
           "the first link are left out", "links": out}
    (folder / "boxes.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    return doc


def arm_points(model: dict, base, boxes: dict, q=None, grip=None) -> dict:
    """An arm as something that stands in the way: of every link that has boxes, points about GRID apart on their faces,
    in the space, the arm at joint values q (its home when not given) and its gripper at `grip` (open when not given)."""
    P, B = ARM.fk(model, model["home"] if q is None else q, grip), np.asarray(base, float)
    out = {}
    for link, slabs in boxes.items():
        if link in P and slabs:
            T = B @ np.asarray(P[link], float)
            X = np.vstack([box_points(hi - lo, {"x": (lo[0] + hi[0]) / 2, "y": (lo[1] + hi[1]) / 2, "z": lo[2]}) for lo, hi in slabs])
            out[link] = X @ T[:3, :3].T + T[:3, 3]
    return out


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


def inner_height(h: float, top: float = 0.001, bottom: float = 0.002) -> tuple[float, float]:
    """From where to where along its axis a point counts as inside an item of height h: from `bottom` above its bottom face
    to `top` below its top face (what only touches it is not inside). The two are scaled down together where they would
    take more than half of the height, so that a thin disc keeps an inside."""
    k = min(1.0, h / (2 * (top + bottom))) if h > 0 else 0.0
    return bottom * k, h - top * k


def tester(parts: list, boxes: dict, floor: float | None = None, depth: dict | None = None):
    """The test arm.plan asks along a move. `parts`: (name, points) of everything that stands in the way. Returns
    hits(poses, item, move): the name of the first part that has a point inside a box of a link of the arm or its tool
    (`boxes`), or inside the item in the gripper (`item`: the 4x4 pose of the centre of its bottom face, its axis along
    z; 1 mm slimmer at its side and its top, from 2 mm above its bottom, `inner_height`; None when the gripper is empty), or "the bench" when a link reaches
    below `floor`; None when nothing is met. With `depth` (arm.load: of every link, the arm's joints before it) the arm
    is tested against itself as well: "the arm's own <link>" when a link three joints or more further out, or the item
    in the gripper (the box round it), has got into a box of that link. Nearer links stand at each other by their build."""
    from scipy.spatial import cKDTree
    parts = [(n, P) for n, P in parts if len(P)]
    names = [n for n, _ in parts]
    points = np.vstack([P for _, P in parts]) if parts else np.zeros((0, 3))
    label = np.repeat(np.arange(len(parts)), [len(P) for _, P in parts]) if parts else np.zeros(0, int)
    tree = cKDTree(points) if len(points) else None
    corners = np.array([[i, j, k] for i in (0, 1) for j in (0, 1) for k in (0, 1)], float)
    depth = {k: v for k, v in (depth or {}).items() if boxes.get(k)}
    pairs = [(a, b) for a in depth for b in depth if depth[a] - depth[b] >= 3]
    held = [b for b in depth if max(depth.values()) - depth[b] >= 3]
    ball = {}  # of each link: the middle of its boxes and how far they reach from it
    for k in depth:
        c = np.mean([(lo + hi) / 2 for lo, hi in boxes[k]], axis=0)
        ball[k] = (c, max(float(np.linalg.norm(np.maximum(np.abs(lo - c), np.abs(hi - c)))) for lo, hi in boxes[k]))

    def own(poses, item, m):
        mid = {k: poses[k][:3, :3] @ c + poses[k][:3, 3] for k, (c, _) in ball.items()}
        for a, b in pairs:
            if np.linalg.norm(mid[a] - mid[b]) < ball[a][1] + ball[b][1] and any(
                    _boxes_meet(poses[a], la, ha, poses[b], lb, hb) for la, ha in boxes[a] for lb, hb in boxes[b]):
                return f"the arm's own {b}"
        if item is None or not held:
            return None
        s, T = m["size_m"], np.asarray(item, float)
        z0, z1 = inner_height(s[-1])
        lo, hi = np.array([0.001 - s[0] / 2, 0.001 - s[-2] / 2, z0]), np.array([s[0] / 2 - 0.001, s[-2] / 2 - 0.001, z1])
        c, r = T[:3, :3] @ ((lo + hi) / 2) + T[:3, 3], float(np.linalg.norm(hi - lo)) / 2
        return next((f"the arm's own {b}" for b in held if np.linalg.norm(c - mid[b]) < r + ball[b][1]
                     and any(_boxes_meet(T, lo, hi, poses[b], lb, hb) for lb, hb in boxes[b])), None)

    def outside(poses, item, m):
        for link, slabs in boxes.items():
            T = poses[link]
            for lo, hi in slabs:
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
        X, L = (points[near] - item[:3, 3]) @ item[:3, :3], label[near]
        half = [max(v / 2 - 0.001, 0.001) for v in s[:-1]]
        z0, z1 = inner_height(s[-1])
        inside = (X[:, 2] > z0) & (X[:, 2] < z1)
        inside &= (X[:, 0] ** 2 + X[:, 1] ** 2 < half[0] ** 2) if len(half) == 1 else (np.abs(X[:, 0]) < half[0]) & (np.abs(X[:, 1]) < half[1])
        return names[L[inside][0]] if inside.any() else None

    def hits(poses, item, m):
        return outside(poses, item, m) or own(poses, item, m)

    return hits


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


def in_the_way(obstacles: list, r: dict) -> tuple[list, list]:
    """What stands in the way of one move, as [(name, points)], and the names of what is taken to have moved away.
    `obstacles`: boxes as `concept_obstacles` gives them. `r`: the move ({size_m, from, to, at, others}; `others`:
    [name, shape, size_m, [x, y, z]] of every other item, with a fifth entry, its 3x3 turn, when it does not stand
    upright). The column of the item over the two seats of the move is cut out of every box and every other item (the
    pocket it stands in, the item it stands on); a box that moves and reaches into the room over a seat of the move or
    over the place the item is shown at is taken to have moved away."""
    seats, parts, away = [r["from"], r["to"]], [], []
    radius = max(r["size_m"][:-1]) / 2 + POCKET
    for o in obstacles:
        near = [p for p in [*seats, *([r["at"]["over"]] if r.get("at") else [])]
                if o["lo"][0] < p[0] + 0.06 and o["hi"][0] > p[0] - 0.06 and o["lo"][1] < p[1] + 0.06 and o["hi"][1] > p[1] - 0.06
                and o["hi"][2] > p[2] + 0.002]
        if o["moving"] and near:
            away.append(o["name"])
            continue
        parts.append((o["name"], without_pockets(o["points"], seats, radius)))
    for name, shape, size, xyz, *turn in r.get("others") or []:
        parts.append((f"the item {name}", without_pockets(item_points(shape, size, xyz, turn[0] if turn else None), seats, radius)))
    return parts, away


def plan_concept(d: dict, moves: list, robots: Path, cache: Path | None = None) -> dict:
    """The motions of the design's arms, planned through the placed components of the concept.

    `moves`: [{n, by, item, shape, size_m, grip, grip_below_top, from, to, at, others}] as tools/concept.py writes them
    for the rows of one batch that an arm carries out (places in metres; `others`: [name, shape, size_m, [x, y, z]] of
    every other item standing somewhere). Returns {"rows": [{n, status, reason, meets, turn_deg, away}], "away": [...],
    "blind": [...]}. `away` of a row: the components taken to have moved out of the way for it, [{name, module,
    component, motion, carries}]; `carries`: a seat of the move lies in the component and the component does not rise
    over the item's top (it holds the item there and need not give way; a hood or a cover does).

    Every placed component stands in the way as the box around it, and every other item where it stands, with the
    two exceptions of `in_the_way` (the pocket of the item is cut out; a component that moves and reaches over a seat
    of the move is taken to have moved away: `away`). A module that places no component is not looked at (`blind`).
    `cache` keeps the results by the hash of everything they depend on."""
    mods = {m["id"]: m for m in d.get("modules") or []}
    (obstacles, blind), out, away, arms = concept_obstacles(d), [], set(), {}
    named = {o["name"]: o for o in obstacles}

    def holds(o, r):
        return any(o["lo"][0] <= p[0] <= o["hi"][0] and o["lo"][1] <= p[1] <= o["hi"][1] and o["lo"][2] <= p[2] + 0.002
                   and o["hi"][2] <= p[2] + r["size_m"][-1] + 1e-9 for p in (r["from"], r["to"]))  # under or around the item, not over its top
    try:
        known = json.loads(cache.read_text(encoding="utf-8")) if cache and cache.is_file() else {}
    except (OSError, ValueError):
        known = {}
    for r in moves:
        a = (mods.get(r["by"]) or {}).get("asset")
        if not a:
            continue
        if r["by"] not in arms:
            try:
                robot = json.loads((Path(robots) / a["robot"] / "robot.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                robot = {}
            w = math.radians(a["at"].get("yaw_deg") or 0)
            arms[r["by"]] = (ARM.load(robot) if robot.get("kinematics") else None, link_boxes(Path(robots) / a["robot"]),
                             ARM.base_pose(a["at"]) if a["at"].get("roll_deg") else
                             [[math.cos(w), -math.sin(w), 0.0, a["at"]["x"]], [math.sin(w), math.cos(w), 0.0, a["at"]["y"]],
                              [0.0, 0.0, 1.0, a["at"].get("z") or 0.0], [0, 0, 0, 1.0]])
        model, boxes, base = arms[r["by"]]
        if not model or not boxes:
            out.append({"n": r["n"], "status": "unknown", "reason": f"{a['robot']} has no kinematics or no link boxes here: the motion is not planned"})
            continue
        parts, gone = in_the_way(obstacles, r)
        away.update(gone)
        move = {k: r[k] for k in ("item", "shape", "size_m", "from", "to", "grip", "grip_below_top", "at") if r.get(k) is not None}
        key = hashlib.sha256(json.dumps([a, move, [(n, len(P), P.sum(axis=0).round(4).tolist()) for n, P in parts], model["depth"]],
                                        sort_keys=True, default=str).encode()).hexdigest()[:20]
        if key not in known:
            got = ARM.plan(model, base, [move], hits=tester(parts, boxes, floor=0.0, depth=model["depth"]))
            mv = (got["moves"] or [{}])[0]
            known[key] = ({"status": "fail", "reason": got["problems"][0].split(": ", 1)[-1]} if got["problems"] else
                          {"status": "fail", "meets": mv["meets"], "turn_deg": mv.get("turn_deg"), "reason": ARM.met_words(mv)} if mv.get("meets") else
                          {"status": "pass", "turn_deg": mv.get("turn_deg"),
                           "reason": f"{mv.get('path')}, the tool {mv.get('clear_z', 0) * 1000:.0f} mm high on the way"})
        out.append({"n": r["n"], **known[key], **({"away": [{"name": n, **{k: named[n].get(k) for k in ("module", "component", "motion")},
                                                             "carries": holds(named[n], r)} for n in gone]} if gone else {})})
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
