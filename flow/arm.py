"""A robot arm its maker provides, moved from the `kinematics` of its robot.json."""
from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path

import numpy as np

SPEED = math.radians(60)
STEP, ROW_S, MIN_S, RAMP_S, GRIP_S, DWELL_S, RISE = 0.01, 0.05, 0.5, 0.2, 0.8, 0.3, 0.02
LIFTS = (0.05, 0.10, 0.15)
RISES = (0.002, 0.004, 0.006, 0.01, 0.015, 0.025, 0.04)  # m over a place while the tool goes in from the side
SLIDE, REACH_IN = 0.03, 0.24
ENTRIES = 4
SPARE = 0.02, 0.01  # how much further apart than the item is wide the open fingers are (m); the second where the first has no room
CLEARS = 0.001, 0.008, 0.002  # m: by how much a grip is raised at a time and at most, and how much of the pads stays on the item
SEARCH = {"step": 0.05, "nodes": 600, "turn_m": 0.002, "margin": 0.25, "up": 0.3, "down": 0.02, "shortcuts": 40}  # the search round what is in the way


def _pose(xyz, rpy) -> np.ndarray:
    """A position and roll, pitch, yaw as a 4x4 pose."""
    (sr, sp, sy), (cr, cp, cy) = np.sin(rpy), np.cos(rpy)
    T = np.eye(4)
    T[:3, :3] = [[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
                 [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
                 [-sp, cp * sr, cp * cr]]
    T[:3, 3] = xyz
    return T


def base_pose(at: dict) -> list:
    w, r = math.radians(at.get("yaw_deg") or 0), math.radians(at.get("roll_deg") or 0)
    T = np.eye(4)
    T[:3, :3] = np.array([[math.cos(w), -math.sin(w), 0], [math.sin(w), math.cos(w), 0], [0, 0, 1]]) \
        @ np.array([[1, 0, 0], [0, math.cos(r), -math.sin(r)], [0, math.sin(r), math.cos(r)]])
    T[:3, 3] = at["x"], at["y"], at.get("z") or 0.0
    return (T.round(12) + 0.0).tolist()


_ONE, _CROSS, _UP, _SIX = np.eye(4), {}, np.array([0.0, 0.0, 1.0]).tobytes(), 1e-6 * np.eye(6)


def _motion(axis: np.ndarray, kind: str, value: float) -> np.ndarray:
    """The 4x4 motion of a joint at a value."""
    T = _ONE.copy()
    if kind == "prismatic":
        T[:3, 3] = axis * value
    elif kind != "fixed":
        key = axis.tobytes()
        if key == _UP:  # about z the sum below comes to these four numbers
            s = math.sin(value)
            T[0, 0] = T[1, 1] = 1.0 - (1 - math.cos(value))
            T[0, 1], T[1, 0] = -s, s
            return T
        K = _CROSS.get(key)
        if K is None:
            K = _CROSS[key] = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
        T[:3, :3] += math.sin(value) * K + (1 - math.cos(value)) * K @ K
    return T


def _joints(k: dict, point: str | None = None) -> list[dict]:
    """Every joint of the arm and its tool; the tool's mount and the TCP are fixed joints."""
    tool = k.get("tool") or {}
    mount = [{"name": "tool_mount", "type": "fixed", **tool["mount"]}] if tool.get("mount") else []
    tcp = {"name": "tcp_fixed", "type": "fixed", "child": "tcp", **((tool.get(point) if point else None) or tool.get("tcp") or {"parent": k["flange"]})}
    return [*k["joints"], *mount, *(tool.get("joints") or []), tcp]


def pads_of(robot: dict) -> dict:
    return _room(robot).get("pads") or {}


def _room(robot: dict) -> dict:
    """`room_mm` of the tool in `tools` that the kinematics name; {} when there is none."""
    name = ((robot.get("kinematics") or {}).get("tool") or {}).get("name")
    return next((t.get("room_mm") or {} for t in robot.get("tools") or [] if isinstance(t, dict) and name and t.get("name") == name), {})


def gripper(robots, gid: str | None) -> dict | None:
    """A gripper of the list: robots/_tools/<id>.json."""
    f = Path(robots) / "_tools" / f"{gid}.json"
    return json.loads(f.read_text(encoding="utf-8")) if gid and f.is_file() else None


def mesh_rows(m: dict) -> list[dict]:
    """Every mesh a link is drawn with: its first and, where the maker draws it with several, the others (`more`)."""
    return [m, *(m.get("more") or [])]


def link_mesh(folder: Path, m: dict) -> tuple:
    """The vertices and faces of a link in its own frame, all of its meshes together; those whose file is not there are left out."""
    import trimesh
    Vs, Fs, n = [], [], 0
    for x in mesh_rows(m):
        if not (folder / x["file"]).is_file():
            continue
        mesh = trimesh.load_mesh(folder / x["file"])
        mesh = mesh.dump(concatenate=True) if isinstance(mesh, trimesh.Scene) else mesh
        own = _pose(x.get("xyz") or [0, 0, 0], x.get("rpy") or [0, 0, 0])
        Vs.append((np.asarray(mesh.vertices, float) * (x.get("scale") or [1, 1, 1])) @ own[:3, :3].T + own[:3, 3])
        Fs.append(np.asarray(mesh.faces, np.int64) + n)
        n += len(Vs[-1])
    return (np.vstack(Vs), np.vstack(Fs)) if Vs else (None, None)


def with_tool(robot: dict, tool: dict | None) -> dict:
    """robot.json with a gripper of the list on its flange in place of its own; its files are read from robots/_tools/<id>/ (or the tool's `folder`)."""
    k = robot.get("kinematics")
    if not tool or not k:
        return robot
    t, kt, here = tool["tool"], tool["kinematics"], tool["folder"] if "folder" in tool else f"../_tools/{tool['id']}/"
    kin = {**k, "tool": {"name": t["name"], **{x: v for x, v in kt.items() if x not in ("mount", "meshes")},
                         "mount": {"parent": k["flange"], **kt["mount"]},
                         "meshes": {n: {**m, "file": here + m["file"], **({"more": [{**x, "file": here + x["file"]} for x in m["more"]]} if m.get("more") else {})}
                                    for n, m in (kt.get("meshes") or {}).items()}}}
    own = {**t, **{f: here + t[f] for f in ("urdf", "meshes") if t.get(f)}}
    return {**robot, "kinematics": kin, "tools": [own], "gripper": tool["id"]}


def robot_of(robots, asset: dict | None) -> dict:
    """The robot.json of a module's asset, with the gripper the asset names in place of the arm's own."""
    f = Path(robots) / str((asset or {}).get("robot")) / "robot.json"
    robot = json.loads(f.read_text(encoding="utf-8")) if asset and f.is_file() else {}
    gid = (asset or {}).get("gripper")
    robot = with_tool(robot, gripper(robots, gid)) if robot and gid and gid != robot.get("gripper") else robot
    own, tool = (robot.get("tools") or [{}])[0].get("opening_mm"), ((robot.get("kinematics") or {}).get("tool") or {}).get("opening_mm")
    if own and tool and (short := tool["at_closed"] - own[0]) > 0:  # the maker's gripper closes further than the faces of its meshes do
        robot["kinematics"]["tool"]["opening_mm"] = {s: round(v - short, 3) for s, v in tool.items()}
    return robot


def extend(robot: dict, parts: dict | None) -> dict:
    """The robot with the parts a design fixes to its tool (finger extenders, longer pads), so that the planner and the
    simulator take the tool as built. `parts`, in mm in the tool's own frames: `pad_offset_mm`, how much further out each
    pad face stands from the maker's at the same drive (the opening grows by twice that); `pads` ({above_grasp, across})
    and `below_grasp_mm` (finger tips beyond the TCP) when they change; `boxes` [{link, lo_mm, hi_mm}], the collision
    bodies of the parts in the frame of the finger link that carries them. The robot itself is not changed."""
    if not parts or not (robot.get("kinematics") or {}).get("tool"):
        return robot
    out = copy.deepcopy(robot)
    tool, off = out["kinematics"]["tool"], float(parts.get("pad_offset_mm") or 0.0)
    if tool.get("opening_mm"):
        tool["opening_mm"] = {s: v + 2 * off for s, v in tool["opening_mm"].items()}
    room = _room(out)
    if parts.get("pads"):
        room["pads"] = {**(room.get("pads") or {}), **parts["pads"]}
    if parts.get("below_grasp_mm") is not None and room:
        room["fingers"] = {**(room.get("fingers") or {}), "below_grasp": parts["below_grasp_mm"]}
    tool["finger_boxes"] = {}
    for b in parts.get("boxes") or []:
        tool["finger_boxes"].setdefault(b["link"], []).append([[v / 1000 for v in b["lo_mm"]], [v / 1000 for v in b["hi_mm"]]])
    return out


def tool_parts(d: dict, mid: str) -> dict | None:
    """What the components of module `mid` of design `d` that are fixed to its robot's tool state (`tool_part`, see
    `extend`); None when it draws none. Pad and tip values: the last component that states them wins; boxes add up."""
    got = [c["tool_part"] for m in d.get("modules") or [] if m.get("id") == mid for c in m.get("components") or []
           if isinstance(c.get("tool_part"), dict)]
    return {**{k: v for x in got for k, v in x.items()}, "boxes": [b for x in got for b in x.get("boxes") or []]} if got else None


def part_boxes(robot: dict) -> dict:
    """The collision boxes `extend` put on the finger links of the robot: {link: [(low, high) corners in m, as arrays]}."""
    return {ln: [(np.array(lo, float), np.array(hi, float)) for lo, hi in bs]
            for ln, bs in ((robot.get("kinematics") or {}).get("tool") or {}).get("finger_boxes", {}).items()}


def load(robot: dict, point: str | None = None) -> dict | None:
    """robot.json content -> the arm as the functions here take it; None without kinematics."""
    k = robot.get("kinematics")
    if not k or (point and not (k.get("tool") or {}).get(point)):
        return None
    tool, by_child = k.get("tool") or {}, {}
    pads = pads_of(robot) if not point else ((_room(robot).get(point) or {}).get("pads") or {})
    for j in _joints(k, point):
        axis = np.array(j.get("axis") or [0, 0, 1], float)
        by_child[j["child"]] = {**j, "origin": _pose(j.get("xyz") or [0, 0, 0], j.get("rpy") or [0, 0, 0]),
                                "axis": axis / np.linalg.norm(axis)}
    path, link = [], "tcp"
    while link != k["base"]:
        path.insert(0, by_child[link])
        link = path[0]["parent"]
    own = {j["name"] for j in k["joints"] if j["type"] != "fixed"}
    moving, chain, T = [], [], np.eye(4)
    for j in path:
        T = T @ j["origin"]
        if j["name"] in own:
            moving.append(j)
            chain.append((T, j["axis"], j["type"]))
            T = np.eye(4)
    def before(link):
        n = 0
        while link in by_child:
            n, link = n + (by_child[link]["name"] in own), by_child[link]["parent"]
        return n

    return {"base": k["base"], "names": [j["name"] for j in moving], "by_child": by_child, "chain": chain, "end": T,
            "depth": {k["base"]: 0, **{c: before(c) for c in by_child}},
            "turns": np.array([j["type"] != "prismatic" for j in moving]),
            "lower": np.array([-math.inf if j.get("lower") is None else j["lower"] for j in moving]),
            "upper": np.array([math.inf if j.get("upper") is None else j["upper"] for j in moving]),
            "speed": np.minimum(SPEED, [j.get("velocity") or SPEED for j in moving]),
            "home": k.get("home") or [0.0] * len(moving),
            "drive": tool.get("drive"), "open": tool.get("open", 0.0), "closed": tool.get("closed", 0.0),
            "opening_m": [(tool.get("opening_mm") or {}).get(s, 0.0) / 1000 for s in ("at_open", "at_closed")],
            "holds": by_child["tcp"]["parent"], "pads": pads, "pad": float(pads.get("above_grasp") or 0.0) / 2000,
            "depth_m": float((_room(robot).get("fingers") or {}).get("above_grasp") or 0.0) / 1000,
            "tip": 0.0 if point else float((_room(robot).get("fingers") or {}).get("below_grasp") or 0.0) / 1000,
            "jump": 0.2 if point else 0.1,
            **({"suction_arm": load(robot, "suction")} if not point and tool.get("suction") else {}),
            **({"rods_arm": load(robot, "rods")} if not point and tool.get("rods") else {})}


def fk(arm: dict, q, grip=None) -> dict[str, list]:
    value = {**dict(zip(arm["names"], q, strict=True)), arm["drive"]: arm["open"] if grip is None else grip}
    T = {arm["base"]: np.eye(4)}

    def at(link):
        if link not in T:
            j = arm["by_child"][link]
            m = j.get("mimic")
            x = value.get(m["joint"], 0.0) * m.get("multiplier", 1) + m.get("offset", 0) if m else value.get(j["name"], 0.0)
            T[link] = at(j["parent"]) @ j["origin"] @ _motion(j["axis"], j["type"], x)
        return T[link]

    return {link: at(link).tolist() for link in [arm["base"], *arm["by_child"]]}


def _miss(arm: dict, target: np.ndarray, q) -> tuple:
    """How far the TCP is from the target at joint values q (position, then rotation vector), and the Jacobian."""
    chain, turns = arm["chain"], arm["turns"]
    T, n = _ONE, len(chain)
    a, at = np.empty((3, n)), np.empty((3, n))
    for i, ((origin, axis, kind), value) in enumerate(zip(chain, q, strict=True)):
        T = T @ origin
        a[:, i] = T[:3, :3] @ axis
        at[:, i] = T[:3, 3]
        T = T @ _motion(axis, kind, value)
    T = T @ arm["end"]
    p = T[:3, 3]
    d = p[:, None] - at
    a0, a1, a2 = a
    d0, d1, d2 = d
    J = np.empty((6, n))
    J[0], J[1], J[2] = a1 * d2 - a2 * d1, a2 * d0 - a0 * d2, a0 * d1 - a1 * d0
    if not turns.all():
        J[:3] = np.where(turns, J[:3], a)
    J[3:] = a * turns
    E = target[:3, :3] @ T[:3, :3].T
    (e00, e01, e02), (e10, e11, e12), (e20, e21, e22) = E.tolist()
    w = np.array([e21 - e12, e02 - e20, e10 - e01]) / 2
    s, c = math.sqrt(w.dot(w)), (e00 + e11 + e22 - 1) / 2
    if s > 1e-9:
        w *= math.atan2(s, c) / s
    elif c < 0:  # half a turn: E + 1 = 2 x axis x axis
        w = (E + np.eye(3))[:, np.argmax(np.diag(E))]
        w *= math.pi / np.linalg.norm(w)
    e = np.empty(6)
    e[:3] = target[:3, 3] - p
    e[3:] = w
    return e, J


KNOWN = None  # what ik gave before, where a caller keeps it: {the hash of what it was asked: joint values or None}


def ik(arm: dict, target, seed, tries: int = 4) -> list | None:
    if KNOWN is None:
        return _ik(arm, target, seed, tries)
    key = hashlib.blake2b(b"".join(np.asarray(x, float).tobytes() for x in (arm["end"], target, seed)) + bytes([tries]), digest_size=16).digest()
    if key not in KNOWN:
        KNOWN[key] = _ik(arm, target, seed, tries)
    got = KNOWN[key]
    return got and list(got)


def _ik(arm: dict, target, seed, tries: int) -> list | None:
    target, lo, hi = np.asarray(target, float), arm["lower"], arm["upper"]
    rng = None
    for n in range(tries):
        if n and rng is None:
            rng = np.random.default_rng(0)
        q = np.minimum(np.maximum(np.asarray(seed, float) + (rng.uniform(-1, 1, len(lo)) if n else 0), lo), hi)
        for _ in range(60):
            e, J = _miss(arm, target, q)
            if e @ e < 1e-16:
                return q.tolist()
            dq = J.T @ np.linalg.solve(J @ J.T + _SIX, e)
            q = np.minimum(np.maximum(q + dq * min(1, 0.5 / np.abs(dq).max()), lo), hi)
        e = _miss(arm, target, q)[0]
        if np.linalg.norm(e[:3]) <= 5e-4 and np.linalg.norm(e[3:]) <= math.radians(0.5):
            return q.tolist()
    return None


def grip_value(arm: dict, width_m: float) -> float:
    """The gripper drive value at which the fingers are width_m apart: linear between open and closed, clamped."""
    w0, w1 = arm["opening_m"]
    part = min(1.0, max(0.0, (width_m - w0) / (w1 - w0))) if w1 != w0 else 0.0
    return arm["open"] + (arm["closed"] - arm["open"]) * part


def held_by(arm: dict, m: dict) -> str:
    """How a move holds its item: a tool with a vacuum cup and no fingers holds with the cup, whatever the move names."""
    return "suction" if arm.get("suction_arm") and not arm.get("drive") else m.get("grip") or "top"


def grasp_height(m: dict) -> float:
    below, h = m.get("grip_below_top") or 0.015, m["size_m"][-1]
    return h - below if h > below else h / 2


def grasp_point(m: dict, high: float | None = None) -> np.ndarray:
    """Where the tool holds an item, from the middle of its bottom face: over that middle, or where the item says (`grip_at`)."""
    return np.array([*(m.get("grip_at") or {}).get("at", (0.0, 0.0)), grasp_height(m) if high is None else high])


def grip_width(m: dict) -> float:
    return (m.get("grip_at") or {}).get("wide") or min(m["size_m"][:-1])


def grip_turns(m: dict, step: int) -> list:
    """The turns of the tool at which its fingers close on an item: every `step` deg round a cylinder, else across the narrower side of a box or
    along the axis the item says; from the side, not from over the rest of an item that is held at its end."""
    g, size = m.get("grip_at"), m["size_m"]
    if m["shape"] == "cylinder" and not g:
        return list(range(0, 360, step))
    turns = [t for t in (0, 90, 180, 270) if ((t % 180 == 90) == (g["along"] == "x") if g else size[0] == size[1] or (t % 180 == 90) == (size[0] < size[1]))]
    return [t for t in turns if not g or m.get("grip") != "side" or np.dot(g["at"], [math.cos(math.radians(t)), math.sin(math.radians(t))]) < 1e-9]


def top_pad(arm: dict, grasp: float, m: dict) -> float:
    return min(arm.get("pad") or 0.0, max(0.0, grasp - (arm.get("tip") or 0.0))) - (m.get("raised_m") or 0.0)


def side_pad(arm: dict, m: dict) -> float:
    """How far before its TCP the tool has the middle of an item taken from the side: the middle of its pads, and, when a box is so long that its end
    would reach the linkage behind the fingers, only as far as the fingers are deep (the box is held by its end)."""
    half, pad = max(m["size_m"][:-1]) / 2, arm.get("pad") or 0.0
    return pad if m["shape"] != "box" or m.get("grip_at") or not pad or not arm.get("depth_m") else min(pad, arm["depth_m"] - half)


def pad_span(arm: dict, m: dict) -> tuple[float, float] | None:
    pads, grip = arm.get("pads") or {}, m.get("grip") or "top"
    if grip not in ("top", "side") or not pads.get("above_grasp"):
        return None
    grasp = grasp_height(m)
    if grip == "side":
        half = float(pads.get("across") or 0.0) / 2000
        return grasp - half, grasp + half
    low = grasp - top_pad(arm, grasp, m)
    return low, low + float(pads["above_grasp"]) / 1000


def pads_on(arm: dict, m: dict, own: list, riders: list) -> dict | None:
    """What the plan can see of the pad faces not lying on the item alone when a move takes it."""
    span = pad_span(arm, m)
    if span is None:
        return None
    (lo, hi), (wide, h), out = span, own, {}
    over = [({"item": r[0], "wide_mm": round(r[1] * 1000, 3), "over_mm": round((min(hi, r[2] + r[3]) - max(lo, r[2])) * 1000, 3)}, len(r) > 4 and bool(r[4]))
            for r in riders if r[1] > wide + 1e-9 and min(hi, r[2] + r[3]) - max(lo, r[2]) > 1e-9]
    first, past, on_item = [x for x, fast in over if not fast], [x for x, fast in over if fast], round(max(0.0, min(hi, h) - max(lo, 0.0)) * 1000, 3)
    if first:
        out.update(closes_on=first, item_wide_mm=round(wide * 1000, 3))
    if past:
        out.update(passes=past, item_wide_mm=round(wide * 1000, 3), on_item_mm=on_item)
    if (lo + hi) / 2 > h + 1e-9:
        out.update(above_top_mm=round(((lo + hi) / 2 - h) * 1000, 3), on_item_mm=on_item)
    return {**out, "of_mm": round((hi - lo) * 1000, 3)} if out else None


def pads_words(note: dict | None) -> str:
    """`pads_on` as a clause for a sentence about the move ("" when there is nothing to say)."""
    if not note:
        return ""
    said = []
    for x in note.get("closes_on") or []:
        said.append(f"the pad faces close on {x['item']} ({x['wide_mm']:g} mm wide, {x['over_mm']:g} of their {note['of_mm']:g} mm), which stands on "
                    f"the item and is wider than it ({note['item_wide_mm']:g} mm)")
    for x in note.get("passes") or []:
        said.append(f"the pad faces pass {x['item']} ({x['wide_mm']:g} mm wide), which is locked on the item, and close on the item under it "
                    f"({note['item_wide_mm']:g} mm wide): {note['on_item_mm']:g} of their {note['of_mm']:g} mm are on the item"
                    + ("" if note["on_item_mm"] > 0 else ", so nothing of them holds it"))
    if note.get("above_top_mm") is not None:
        said.append(f"the middle of the pad faces lies {note['above_top_mm']:g} mm above the top of the item: {note['on_item_mm']:g} of their "
                    f"{note['of_mm']:g} mm are on it")
    return "; ".join(said)


def _down(Bi: np.ndarray, p, turn_deg: float, side: bool = False, pad: float = 0.0) -> np.ndarray:
    c, s = math.cos(math.radians(turn_deg)), math.sin(math.radians(turn_deg))
    if side:
        return Bi @ np.array([[0, s, c, p[0] + pad * c], [0, -c, s, p[1] + pad * s], [1, 0, 0, p[2]], [0, 0, 0, 1]])
    return Bi @ np.array([[c, s, 0, p[0]], [s, -c, 0, p[1]], [0, 0, -1, p[2] - pad], [0, 0, 0, 1]])


def _postures(arm: dict, target, near: list, others: bool):
    """The seed of the plain way, and, where that one meets something, the other ways the arm can hold its tool there, the nearest first."""
    yield near
    if not others:
        return
    rng, found = np.random.default_rng(0), []
    lo, hi = np.maximum(arm["lower"], -math.pi), np.minimum(arm["upper"], math.pi)
    for _ in range(80):
        q = ik(arm, target, rng.uniform(lo, hi).tolist(), 1)
        if q and not any(np.abs((np.subtract(q, x) + math.pi) % (2 * math.pi) - math.pi).max() < 0.05 for x in found):
            found.append(q)
    yield from sorted(found, key=lambda q: float(np.abs(np.subtract(q, near)).sum()))


def _toward(arm: dict, Bi: np.ndarray, p) -> list:
    """The home pose with the first joint turned so that the tool is on the side of world point p."""
    q, (x, y), at = list(arm["home"]), (Bi @ [*p, 1])[:2], fk(arm, arm["home"])["tcp"]
    q[0] += (math.atan2(y, x) - math.atan2(at[1][3], at[0][3]) + math.pi) % (2 * math.pi) - math.pi
    return q


def _sides(arm: dict, Bi: np.ndarray, p) -> list:
    """The poses the arm may start from for world point p: `_toward`, then the same half a turn on. A home pose that stands upright has no
    side of its own, so the second is for the arm that cannot bend toward p from the first."""
    q = _toward(arm, Bi, p)
    return [q, [q[0] + (math.pi if q[0] <= 0 else -math.pi), *q[1:]]]


def _seed(arm: dict, Bi: np.ndarray, p, poses: list) -> list | None:
    """The first of `_sides` from which the arm reaches one of `poses`. Where it reaches none from either, the pose that twice the tries find
    for one of them, to start from there; None when those find none."""
    sides = _sides(arm, Bi, p)
    return next((s for s in sides if any(ik(arm, T, s) for T in poses)), None) or next(
        (q for s in sides for T in poses for q in [ik(arm, T, s, 8)] if q), None)


def _straight(p0: np.ndarray, p1: np.ndarray) -> list:
    """Points every 10 mm from p0 to p1."""
    n = max(1, math.ceil(np.linalg.norm(p1 - p0) / STEP))
    return [p0 + (p1 - p0) * i / n for i in range(n + 1)]


def _follow(arm: dict, targets: list, q: list, jump: float | None = None, tries: int = 4) -> list | None:
    jump = arm.get("jump", 0.1) if jump is None else jump
    out = [q]
    for T in targets:
        q = ik(arm, T, out[-1], tries)
        if q is None or np.abs(np.subtract(q, out[-1])).max() > jump:
            return None
        out.append(q)
    return out


def _line(arm: dict, Bi: np.ndarray, points: list, turn_deg, q: list, side: bool = False) -> list | None:
    if isinstance(turn_deg, tuple):
        ts = np.linspace(turn_deg[0], turn_deg[0] + (turn_deg[1] - turn_deg[0] + 180) % 360 - 180, len(points))[1:]
        return _follow(arm, [_down(Bi, p, t, side, arm["pad"]) for p, t in zip(points[1:], ts, strict=True)], q)
    return _follow(arm, [_down(Bi, p, turn_deg, side, arm["pad"]) for p in points[1:]], q)


def _across(arm: dict, Bi: np.ndarray, p0: np.ndarray, p1: np.ndarray, turn_deg: float, q: list, side: bool = False):
    c = np.linalg.inv(Bi)[:2, 3]
    (r0, a0), (r1, a1) = ((math.hypot(*(p[:2] - c)), math.atan2(p[1] - c[1], p[0] - c[0])) for p in (p0, p1))
    short = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
    for da in (None, short, short - math.copysign(2 * math.pi, short)):
        n = max(1, math.ceil((abs(da) * max(r0, r1) + abs(r1 - r0)) / STEP)) if da is not None else 0
        qs = _line(arm, Bi, _straight(p0, p1) if da is None else [
            [c[0] + r * math.cos(a), c[1] + r * math.sin(a), p0[2]]
            for r, a in zip(np.linspace(r0, r1, n + 1), np.linspace(a0, a0 + da, n + 1), strict=True)], turn_deg, q, side)
        if qs:
            yield qs, "straight" if da is None else "around the base"


def _hand(turn_deg: float, grasp, side: bool = False, pad: float = 0.0) -> np.ndarray:
    """The item in the frame of the TCP: gripped upright, at `grasp` from the middle of its bottom, by the tool held as `_down` says."""
    return np.linalg.inv(_down(np.eye(4), grasp, turn_deg, side, pad))


def _lean(Bi: np.ndarray, G: np.ndarray, top, height: float, toward: float, angle: float) -> np.ndarray:
    k = np.array([-math.sin(toward), math.cos(toward), 0.0])
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    T = np.eye(4)
    T[:3, :3] += math.sin(angle) * K + (1 - math.cos(angle)) * K @ K
    T[:3, 3] = np.asarray(top, float) - T[:3, 2] * height
    return Bi @ T @ np.linalg.inv(G)


def _met(arm: dict, B: np.ndarray, hits, q: list, grip: float, m: dict, G) -> str | None:
    P = {k: B @ np.asarray(v) for k, v in fk(arm, q, grip).items()}
    return hits(P, None if G is None else P["tcp"] @ G, m)


def _first(arm: dict, B: np.ndarray, hits, qs: list, grip: float, m: dict, G, begun: bool = False) -> str | None:
    """What is met first on the way through qs (`begun`: nothing at the first of them, as is known)."""
    if not hits:
        return None
    w = next((w for w in (_met(arm, B, hits, q, grip, m, G) for q in qs[int(begun):]) if w), None)
    if w or G is None or not m.get("solid") or not hasattr(hits, "between"):
        return w
    T = [B @ np.asarray(fk(arm, q, grip)["tcp"]) @ G for q in qs]
    return next((w for a, b in zip(T, T[1:], strict=False) for w in [hits.between(a, b, m)] if w), None)


def _joint_way(q0, q1) -> list:
    """Joint values from q0 to q1, straight in joint space, no joint more than 0.05 rad from one to the next."""
    d = np.subtract(q1, q0)
    n = max(1, math.ceil(np.abs(d).max() / 0.05))
    return [(np.asarray(q0, float) + d * i / n).tolist() for i in range(n + 1)]


def _transit(arm: dict, B: np.ndarray, hits, q0, q1, grip: float, m: dict, turns=()) -> tuple[list, list, str]:
    def first(way):
        return next((w for a, b in zip(way, way[1:], strict=False) for w in [_first(arm, B, hits, _joint_way(a, b)[1:-1], grip, m, None)] if w), None)

    home = arm["home"][1:]
    ways = [("straight", [list(q0), list(q1)]), ("folded", [list(q0), [q0[0], *home], [q1[0], *home], list(q1)])]
    ways += [("folded, the other way round", [list(q0), [q0[0], *home], [q1[0] + k, *home], [q1[0] + k, *q1[1:]]])
             for k in turns if (q1[0] + k - q0[0]) * (q1[0] - q0[0]) < 0]
    met = []
    for name, way in ways:
        w = first(way)
        if not w:
            return way, [], name
        met.append([w, name])
    return ways[0][1], met, "straight"


def _shows(arm: dict, Bi: np.ndarray, m: dict, turn: float, G: np.ndarray, grasp: np.ndarray, up: np.ndarray, over_a: np.ndarray, q: list,
           side: bool):
    """The item over the place it is shown at: (across, down, turned, the legs of its path there, turned back, up again, the way in words)."""
    at, height = m["at"], m["size_m"][-1]
    angle, stops = math.radians(at.get("tilt_deg") or 0), [np.add(at["over"], p) for p in at.get("path") or [[0.0, 0.0, 0.0]]]
    o, end = stops[0], stops[-1]
    c = np.linalg.inv(Bi)[:2, 3]
    out = math.atan2(o[1] - c[1], o[0] - c[0])
    n = max(2, math.ceil(abs(angle) / 0.04), math.ceil(abs(RISE + height - at["above"]) / STEP))
    for across, way in _across(arm, Bi, over_a, up, turn, q, side):
        lower = _line(arm, Bi, _straight(up, o + (grasp + [0, 0, RISE])), turn, across[-1], side)
        for d in (0, 45, -45, 90, -90, 135, -135, 180) if lower else ():
            lean = _follow(arm, [_lean(Bi, G, o + [0, 0, (1 - u) * (RISE + height) + u * at["above"]], height, out + math.radians(d), u * angle)
                                 for u in np.linspace(0, 1, n + 1)[1:]], lower[-1], 0.2)
            legs, rise, lift = [], lean and lean[::-1], lower[::-1]
            for a, b in zip(stops, stops[1:], strict=False) if lean else ():
                legs.append(_follow(arm, [_lean(Bi, G, p + [0, 0, at["above"]], height, out + math.radians(d), angle) for p in _straight(a, b)[1:]],
                                    legs[-1][-1] if legs else lean[-1]))
                if not legs[-1]:
                    break
            if legs and legs[-1]:
                rise = _follow(arm, [_lean(Bi, G, end + [0, 0, (1 - u) * (RISE + height) + u * at["above"]], height, out + math.radians(d), u * angle)
                                     for u in np.linspace(1, 0, n + 1)[1:]], legs[-1][-1], 0.2)
                lift = rise and _line(arm, Bi, _straight(end + (grasp + [0, 0, RISE]), np.array([*(end + grasp)[:2], up[2]])), turn, rise[-1], side)
            if lean and all(legs) and rise and lift:
                yield across, lower, lean, legs, rise, lift, f"{way}, turned toward {round(math.degrees(out) + d) % 360} deg from x"
            if not angle:
                break


def _carries(arm: dict, Bi: np.ndarray, m: dict, turn: float, G: np.ndarray, grasp: np.ndarray, z: float, q: list, side: bool):
    a, b = np.array(m["from"], float), np.array(m["to"], float)
    over_a, over_b, place = np.array([*(a + grasp)[:2], z]), np.array([*(b + grasp)[:2], z]), b + (grasp + [0, 0, 0.001])
    if not m.get("at"):
        for across, way in _across(arm, Bi, over_a, over_b, turn, q, side):
            drop = _line(arm, Bi, _straight(over_b, place), turn, across[-1], side)
            if drop:
                yield [("across", across)], drop, way
        return
    (first, *_, last), over = m["at"].get("path") or [[0.0, 0.0]] * 2, m["at"]["over"]
    up, off = (np.array([over[0] + p[0] + grasp[0], over[1] + p[1] + grasp[1], z], float) for p in (first, last))
    for across, lower, lean, legs, rise, lift, way in _shows(arm, Bi, m, turn, G, grasp, up, over_a, q, side):
        for back, _ in _across(arm, Bi, off, over_b, turn, lift[-1], side):
            drop = _line(arm, Bi, _straight(over_b, place), turn, back[-1], side)
            if drop:
                yield [("across", across), ("down", lower), ("turn", lean),
                       *([("work", qs) for qs in legs] or [("hold", float(m["at"].get("hold_s") or 0))]),
                       ("turn", rise), ("down", lift), ("across", back)], drop, way
                break


def _state(arm: dict, B: np.ndarray, q) -> np.ndarray | None:
    T = B @ np.asarray(fk(arm, q)["tcp"])
    if T[2, 2] > -0.9999:
        return None
    return np.array([T[0, 3], T[1, 3], T[2, 3] + arm["pad"], math.degrees(math.atan2(T[1, 0], T[0, 0]))])


def _edge(arm: dict, Bi: np.ndarray, B: np.ndarray, hits, s0, q0, s1, grip: float, m: dict, G) -> list | None:
    s0, d = np.asarray(s0, float), np.subtract(s1, s0)
    n = max(1, math.ceil(max(np.linalg.norm(d[:3]) / STEP, abs(d[3]) / 5)))
    qs = _follow(arm, [_down(Bi, (s0 + d * i / n)[:3], (s0 + d * i / n)[3], False, arm["pad"]) for i in range(1, n + 1)], list(q0), tries=1)
    return qs if qs and not _first(arm, B, hits, qs, grip, m, G, True) else None


def _swing(arm: dict, Bi: np.ndarray, B: np.ndarray, hits, sa, qa, sb, grip: float, m: dict, G):
    qs = _edge(arm, Bi, B, hits, sa, qa, sb, grip, m, G)
    if qs:
        yield qs, "straight"
    c, d = B[:2, 3], np.subtract(sb, sa)
    (r0, a0), (r1, a1) = ((math.hypot(*(np.asarray(s[:2]) - c)), math.atan2(s[1] - c[1], s[0] - c[0])) for s in (sa, sb))
    short = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
    for da in (short, short - math.copysign(2 * math.pi, short)):
        n = max(1, math.ceil(max((abs(da) * max(r0, r1) + abs(r1 - r0) + abs(d[2])) / STEP, abs(d[3]) / 5)))
        u = np.linspace(0, 1, n + 1)[1:]
        qs = _follow(arm, [_down(Bi, [c[0] + (r0 + (r1 - r0) * v) * math.cos(a0 + da * v), c[1] + (r0 + (r1 - r0) * v) * math.sin(a0 + da * v),
                                      sa[2] + d[2] * v], sa[3] + d[3] * v, False, arm["pad"]) for v in u], list(qa), tries=1)
        if qs and not _first(arm, B, hits, qs, grip, m, G, True):
            yield qs, "around the base"


def _turned(arm: dict, B: np.ndarray, q0, q1) -> float:
    """How far the tool turns about the vertical (deg, full turns counted) while the joints go straight from q0 to q1."""
    hs = [math.atan2(T[1, 0], T[0, 0]) for T in (B @ np.asarray(fk(arm, q)["tcp"]) for q in _joint_way(q0, q1))]
    return math.degrees(sum((b - a + math.pi) % (2 * math.pi) - math.pi for a, b in zip(hs, hs[1:], strict=False)))


def _turns_near(arm: dict, poses: list, start, at) -> np.ndarray:
    k = np.round(np.subtract(at, start) / (2 * math.pi)) * 2 * math.pi
    A = np.asarray(poses, float)
    return np.where((A.min(axis=0) + k >= arm["lower"]) & (A.max(axis=0) + k <= arm["upper"]), k, 0.0)


def _search(arm: dict, Bi: np.ndarray, B: np.ndarray, hits, sa, qa, sb, qb, grip: float, m: dict, G, ends=None) -> list | None:
    if not hits:
        return None
    rng, W, jump = np.random.default_rng(0), np.array([1.0, 1.0, 1.0, SEARCH["turn_m"]]), arm.get("jump", 0.1)
    sa, sb = np.asarray(sa, float), np.asarray(sb, float)
    if ends is None:
        sb = np.array([*sb[:3], sa[3] + (sb[3] - sa[3] + 180) % 360 - 180])
    lo = np.minimum(sa, sb) - [SEARCH["margin"], SEARCH["margin"], SEARCH["down"], 45]
    hi = np.maximum(sa, sb) + [SEARCH["margin"], SEARCH["margin"], SEARCH["up"], 45]
    trees = [([sa], [list(qa)], [None]), ([sb], [list(qb)], [None])]

    def step(t, i, to):
        """One step of tree t from its state i toward `to`: (the new state's place in the tree, whether it is `to`); None when the step is not free."""
        S, Q, up = trees[t]
        far = float(np.linalg.norm((to - S[i]) * W))
        if far < 1e-9:
            return i, True
        s1 = to if far <= SEARCH["step"] else S[i] + (to - S[i]) * SEARCH["step"] / far
        qs = _edge(arm, Bi, B, hits, S[i], Q[i], s1, grip, m, G)
        if not qs:
            return None
        S.append(s1)
        Q.append(qs[-1])
        up.append(i)
        return len(S) - 1, far <= SEARCH["step"]

    def reach(t, to):
        """Tree t toward `to` from its nearest state, as far as it gets: the place of `to` in it, or None."""
        got = step(t, int(np.argmin(np.linalg.norm((np.asarray(trees[t][0]) - to) * W, axis=1))), to)
        while got and not got[1]:
            got = step(t, got[0], to)
        return got[0] if got else None

    def back(t, i):
        S, _, up = trees[t]
        out = []
        while i is not None:
            out.append(S[i])
            i = up[i]
        return out[::-1]

    def dense(states):
        out = [list(qa)]
        for s0, s1 in zip(states, states[1:], strict=False):
            qs = _edge(arm, Bi, B, hits, s0, out[-1], s1, grip, m, G)
            if not qs:
                return None
            out += qs[1:]
        return out if ends is None or any(np.abs(np.subtract(out[-1], e)).max() <= jump for e in ends) else None

    missed = 0
    for k in range(-1, 4 * SEARCH["nodes"]):
        if len(trees[0][0]) + len(trees[1][0]) >= SEARCH["nodes"] or missed > 20:
            break
        a = k % 2
        if k < 0:
            ia, ib = 0, reach(1, sa)  # first: the goal's tree straight to the start
        else:
            to = lo + (hi - lo) * rng.random(4)
            got = step(a, int(np.argmin(np.linalg.norm((np.asarray(trees[a][0]) - to) * W, axis=1))), to)
            met = reach(1 - a, trees[a][0][got[0]]) if got else None
            ia, ib = (None, None) if met is None else (got[0], met) if a == 0 else (met, got[0])
        if ib is None:
            continue
        states = back(0, ia) + back(1, ib)[::-1][1:]
        way = dense(states)
        if not way:
            missed += 1
            continue
        for _ in range(SEARCH["shortcuts"]):
            if len(states) < 3:
                break
            i, j = sorted(int(v) for v in rng.choice(len(states), 2, replace=False))
            shorter = dense([*states[:i + 1], *states[j:]]) if j - i > 1 else None
            if shorter:
                states, way = [*states[:i + 1], *states[j:]], shorter
        return way
    return None


def _over(arm: dict, Bi: np.ndarray, B: np.ndarray, hits, sa, qa, sb, ends: list, grip: float, m: dict) -> list | None:
    z = max(sa[2], sb[2])
    a, b = [*sa[:2], z, sa[3]], [*sb[:2], z, sb[3]]
    up = _edge(arm, Bi, B, hits, sa, qa, a, grip, m, None)
    for qs, _ in _swing(arm, Bi, B, hits, a, up[-1], b, grip, m, None) if up else ():
        down = _edge(arm, Bi, B, hits, b, qs[-1], sb, grip, m, None)
        if down and any(np.abs(np.subtract(down[-1], e)).max() <= arm.get("jump", 0.1) for e in ends):
            return [*up, *qs[1:], *down[1:]]
    return None


def ways(arm: dict, base, m: dict):
    """The plain ways a move of the gripper could be made, whatever stands around: (turn of the tool, way, the poses with the opening of the fingers)."""
    Bi, side = np.linalg.inv(np.asarray(base, float)), m.get("grip") == "side"
    if held_by(arm, m) in ("suction", "rods"):
        return
    size, at, grasp = m["size_m"], m.get("at"), grasp_point(m)
    arm = {"pad": 0.0, **arm}
    arm = {**arm, "pad": side_pad(arm, m) if side else top_pad(arm, grasp[2], m)}
    a, wide = np.array(m["from"], float), grip_value(arm, grip_width(m) + 0.02)
    x, y = (a + grasp)[:2]
    z = max(a[2], m["to"][2], *([at["over"][2]] if at else [])) + size[-1] + 0.12
    turns = grip_turns(m, 90 if at and not side else 30) if m["shape"] == "cylinder" or m.get("grip_at") else (0, 90, 180, 270)
    near = _seed(arm, Bi, a, [_down(Bi, [x, y, z], t, side, arm["pad"]) for t in turns]) or _toward(arm, Bi, a)
    for t in turns:
        start = ik(arm, _down(Bi, [x, y, z], t, side, arm["pad"]), near)
        down = start and _line(arm, Bi, _straight(np.array([x, y, z]), a + grasp), t, start, side)
        for carry, drop, way in _carries(arm, Bi, m, t, _hand(t, grasp, side, arm["pad"]), grasp, z, start, side) if down else ():
            qs = [*down[::2], down[-1], *(q for name, part in carry if name != "hold" for q in [*part[::3], part[-1]]), *drop[::2], drop[-1]]
            yield t, way, [[0.0, *q, wide] for q in qs]


def _brushes(arm: dict, m: dict, turn: float, u: np.ndarray, far: float, rise: float) -> bool:
    """Whether the open fingers would touch the item that stands at its place while they go `far` (m) along u, `rise` over where they hold it:
    they are `spare_m` further apart than it is wide, and close along the y axis of the tool. Held at its end, an item is left over that end."""
    size, span = m["size_m"], pad_span(arm, m)
    if m.get("grip") in ("suction", "rods") or (span[0] if span else 0.0) + rise >= size[-1]:
        return False
    if m.get("grip_at") and np.dot(m["grip_at"]["at"], u[:2]) < -1e-9:
        return True
    width, pads = grip_width(m), arm.get("pads") or {}
    room = max(0.0, min(m.get("spare_m", SPARE[0]), max(arm["opening_m"]) - width)) / 2 - 0.001
    t, reach = math.radians(turn), max(size[:-1]) / 2 + float(pads.get("across") or 20.0) / 2000
    along, past = abs(u[0] * math.sin(t) - u[1] * math.cos(t)), abs(u[0] * math.cos(t) + u[1] * math.sin(t))
    return far * along > room and room * past < reach * along


def _entries(arm: dict, Bi: np.ndarray, B: np.ndarray, hits, p: np.ndarray, turn: float, grip: float, m: dict, G, seed: list):
    at = ik(arm, _down(Bi, p, turn, False, arm["pad"]), seed)
    if at is None or (hits and _met(arm, B, hits, at, grip, m, G)):
        return

    def free(pts, q):
        qs = _line(arm, Bi, pts, turn, q)
        return qs if qs and not _first(arm, B, hits, qs, grip, m, G, True) else None

    for lift in LIFTS:
        up = free(_straight(p, p + [0, 0, lift]), at)
        if up:
            yield p + [0, 0, lift], _straight(p + [0, 0, lift], p), up[-1], "from above"
            break
    if not hits:
        return
    blocked = False
    for rise in (*RISES, *([0.0] if m.get("grip_at") else [])):  # held at its end, an item also goes level into its place, as into two slots
        low = [at] if not rise else None if blocked else free(_straight(p, p + [0, 0, rise]), at)
        blocked = not low  # a higher rise passes this one
        if blocked:
            continue
        for deg in range(0, 360, 30):
            u, pt, q = np.array([math.cos(math.radians(deg)), math.sin(math.radians(deg)), 0.0]), p + [0, 0, rise], low[-1]
            for k in range(round(REACH_IN / SLIDE)):
                if _brushes(arm, m, turn, u, (k + 1) * SLIDE, rise):
                    break
                out = free(_straight(pt, pt + SLIDE * u), q)
                if not out:
                    break
                pt, q = pt + SLIDE * u, out[-1]
                up = free(_straight(pt, pt + [0, 0, LIFTS[0]]), q)
                if up:
                    top = pt + [0, 0, LIFTS[0]]
                    yield top, [*_straight(top, pt), *_straight(pt, p + [0, 0, rise])[1:], *_straight(p + [0, 0, rise], p)[1:]], up[-1], \
                        f"in from the side ({deg} deg from x, {rise * 1000:g} mm over the place, {np.linalg.norm(pt[:2] - p[:2]) * 1000:.0f} mm out)"
                    break


def _free_move(arm: dict, Bi: np.ndarray, m: dict, q0: list, clear_z: float | None, hits, grasp: np.ndarray, wide: float) -> dict | None:
    a, b, size, B = np.array(m["from"], float), np.array(m["to"], float), m["size_m"], np.linalg.inv(Bi)
    pick, place, round_ = a + grasp, b + (grasp + [0, 0, 0.001]), m["shape"] == "cylinder" and not m.get("grip_at")
    turns = grip_turns(m, 15)
    z0 = max(a[2], b[2]) + size[-1] + 0.12 if clear_z is None else clear_z
    G = {t: _hand(t, grasp, False, arm["pad"]) for t in turns}
    sa, sb = (_seed(arm, Bi, w, [_down(Bi, p, t, False, arm["pad"]) for t in turns]) or _toward(arm, Bi, w) for w, p in ((a, pick), (b, place)))
    ways = {"pick": {t: _entries(arm, Bi, B, hits, pick, t, wide, m, G[t], sa) for t in turns},
            "place": {t: _entries(arm, Bi, B, hits, place, t, wide, m, G[t], sb) for t in turns}}
    have = {"pick": {t: [] for t in turns}, "place": {t: [] for t in turns}}

    def entry(end, t, k):
        while len(have[end][t]) <= k and ways[end][t] is not None:
            nxt = next(ways[end][t], None)
            if nxt is None:
                ways[end][t] = None
            else:
                have[end][t].append(nxt)
        return have[end][t][k] if len(have[end][t]) > k else None

    def across(ta, tb, ea, eb, search):
        """The item from the start of its way out of the pick to the start of its way into the place: (joint values, name, height)."""
        (pa, _, qa, _), (pb, _, qb, _) = ea, eb
        tb_ = ta + (tb - ta + 180) % 360 - 180
        sa, sb = np.array([*pa, ta], float), np.array([*pb, tb_], float)
        if search:
            got = _search(arm, Bi, B, hits, sa, qa, sb, qb, wide, m, G[ta])
            return (got, "round what is in the way", float(max(_state(arm, B, q)[2] for q in got))) if got else None
        for qs, way in _swing(arm, Bi, B, hits, sa, qa, sb, wide, m, G[ta]):
            return qs, way, float(max(pa[2], pb[2]))
        zg = max(pa[2], pb[2])
        for z in [zg, *(h for h in ([z0 + 0.05 * k for k in range(5)] if clear_z is None else [z0]) if h > zg + 1e-6)]:
            up = _edge(arm, Bi, B, hits, sa, qa, [pa[0], pa[1], z, ta], wide, m, G[ta])
            for over, way in _across(arm, Bi, np.array([pa[0], pa[1], z]), np.array([pb[0], pb[1], z]), (ta, tb_), up[-1]) if up else ():
                if _first(arm, B, hits, over, wide, m, G[ta], True):
                    continue
                down = _edge(arm, Bi, B, hits, [pb[0], pb[1], z, tb_], over[-1], sb, wide, m, G[ta])
                if down:
                    return [*up, *over[1:], *down[1:]], way, float(z)
        return None

    def made(ta, tb, ea, eb, search):
        got = across(ta, tb, ea, eb, search)
        if not got:
            return None
        drop = _line(arm, Bi, eb[1], tb, got[0][-1])
        if not drop or _first(arm, B, hits, drop, wide, m, G[ta], True):
            return None
        down = _line(arm, Bi, ea[1], ta, ea[2])
        return down and {"turn": ta, "turn_to": tb, "z": got[2], "way": got[1], "down": down, "carry": [("across", got[0])], "drop": drop,
                         "entry": [ea[3], eb[3]]}

    if not any(entry("pick", t, 0) for t in turns) or not any(entry("place", t, 0) for t in turns):
        return None  # the tool does not fit at one of the two ends, at any turn
    tried = set()
    for depth in range(ENTRIES):
        pairs = []
        for ta in turns:
            for tb in (turns if round_ else [ta]):
                for ka in range(depth + 1):
                    for kb in range(depth + 1):
                        if max(ka, kb) == depth and (ta, tb, ka, kb) not in tried:
                            ea, eb = entry("pick", ta, ka), entry("place", tb, kb)
                            if ea and eb:
                                pairs.append((float(np.abs(np.subtract(ea[2], q0)).sum()) + 0.01 * abs((ta - tb + 180) % 360 - 180) + ka + kb, ta, tb, ka, kb))
        pairs.sort()
        for search, some in ((False, pairs[:NEAREST]), (True, pairs[:2])):
            for _, ta, tb, ka, kb in some:
                tried.add((ta, tb, ka, kb))
                got = made(ta, tb, have["pick"][ta][ka], have["place"][tb][kb], search)
                if got:
                    return got
        if not hits:
            break
    return None


WHERE = {"across": "on the way across", "down": "on the way down over the place it is shown at", "turn": "while it is turned", "work": "on its path over the place"}
NO_PADS = ("where the pad faces hold an item taken from the side: the tool's entry in `tools` states none (`room_mm.pads`), so its TCP is put on the item's axis")
TRIES = 120
NEAREST = 12
SLACK = 0.0011  # m: the boxes of a tool are 1 mm larger than the tool all round


def met_words(mv: dict) -> str:
    """What a planned move runs into, in words: every way that was tried, with what it met first."""
    rows = mv.get("meets_all") or [[mv["meets"], mv.get("meets_at") or "on the way"]]
    return ("the arm, its tool or the item in it would meet something on every way that was tried: "
            + "; ".join(f"{a} {b}" for a, b in rows[:6]) + (f"; and {len(rows) - 6} more" if len(rows) > 6 else ""))


def _move(arm: dict, Bi: np.ndarray, m: dict, q0: list, clear_z: float | None, hits=None) -> dict | str:
    """One move as {turn, z, way, down, carry, drop}, or why it cannot be made."""
    a, b, size, at, side = np.array(m["from"], float), np.array(m["to"], float), m["size_m"], m.get("at"), m.get("grip") == "side"
    if m.get("grip") == "rods":
        if not arm.get("rods_arm"):
            return "the tool has no rods (`kinematics.tool.rods`)"
        arm = arm["rods_arm"]
    if m.get("grip") == "suction":
        cup = arm.get("suction_arm")
        if not cup or at:
            return "the tool has no vacuum cup (`kinematics.tool.suction`)" if not cup else "an item held by a vacuum cup is not shown over a place"
        high = grasp_point(m, max(size[-1], SLACK))  # over a sheet thinner than that the boxes of the tool would reach what it lies on
        got = _free_move(cup, Bi, m, q0, clear_z, hits, high, cup["open"])
        if got or not hits:
            return got or "no way from the pick to the place with the vacuum cup"
        bare = _free_move(cup, Bi, m, q0, clear_z, None, high, cup["open"])  # the plain way, to show where it fails
        if not bare:
            return "the pick or the place is out of reach of the vacuum cup"
        G, B = _hand(bare["turn"], high, False, 0.0), np.linalg.inv(Bi)
        met = next(((w, where) for qs, where in ((bare["down"], "on the way down to the item"), (bare["carry"][0][1], "on the way across"),
                                                  (bare["drop"], "on the way down to its place"))
                    for w in [_first(cup, B, hits, qs, cup["open"], m, G)] if w), None)
        return {**bare, **({"meets": met[0], "meets_at": met[1], "meets_all": [list(met)]} if met else {})}
    B, wide, shown, tried, seen = np.linalg.inv(Bi), grip_value(arm, grip_width(m) + m.get("spare_m", SPARE[0])), None, 0, {}
    grasp = grasp_point(m)
    arm = {**arm, "pad": side_pad(arm, m) if side else top_pad(arm, grasp[2], m)}  # the place of the grasp point in the tool, for this move
    turns = grip_turns(m, 90 if at and not side else 30)
    pick, place, near = a + grasp, b + (grasp + [0, 0, 0.001]), None
    for name, p, w in (("pick", pick, a), ("place", place, b)):
        seed = _seed(arm, Bi, w, [_down(Bi, p, t, side, arm["pad"]) for t in turns])
        if seed is None:
            return f"the {name} is out of reach at grasp height"
        near = near or seed
    top = max(a[2], b[2], *([at["over"][2]] if at else []))
    z0 = top + size[-1] + 0.12 if clear_z is None else clear_z
    low = min(z0, top + grasp[2] + 0.02)
    heights = [*np.arange(z0, low - 1e-9, -0.01)]
    if hits and clear_z is None:
        heights = [z0, *(z0 + 0.05 * k for k in range(1, 5)), *heights[1:]]
    for near in _postures(arm, _down(Bi, [*pick[:2], z0], turns[0], side, arm["pad"]), near, bool(hits and side and not at)):
        tried = 0
        for z in heights:
            over_a, best = np.array([*pick[:2], z]), None
            for t in turns:
                G = _hand(t, grasp, side, arm["pad"])
                start = ik(arm, _down(Bi, over_a, t, side, arm["pad"]), near)
                down = start and _line(arm, Bi, _straight(over_a, pick), t, start, side)
                if not down:
                    continue
                at_pick = _first(arm, B, hits, [*down[::2], down[-1]], wide, m, G)
                for carry, drop, way in _carries(arm, Bi, m, t, G, grasp, z, start, side):  # the first way that meets nothing
                    found = (at_pick, "on the way down to the item") if at_pick else next(
                        ((w, WHERE[name]) for name, qs in carry if name != "hold"
                         for w in [_first(arm, B, hits, [*qs[::5 if name == "across" else 2], qs[-1]], wide, m, G)] if w), None)
                    found = found or next(((w, "on the way down to its place")
                                           for w in [_first(arm, B, hits, [*drop[::2], drop[-1]], wide, m, G)] if w), None)
                    got = {"turn": t, "z": float(z), "way": way, "down": down, "carry": carry, "drop": drop}
                    if found:
                        shown, tried = shown or {**got, "meets": found[0], "meets_at": found[1]}, tried + 1
                        seen.setdefault(found, None)
                        if at_pick or tried >= TRIES:
                            break  # the other ways start with the same way down
                        continue
                    cost = sum(np.abs(np.diff(s, axis=0)).sum()
                               for s in ([q0, start], down, down, drop, drop, *(qs for name, qs in carry if name != "hold")))
                    if best is None or cost < best[0]:
                        best = (cost, got)
                    break
                if tried >= TRIES:
                    break
            if best:
                return best[1]
            if tried >= TRIES:
                break
    if hits and not side and not at:
        free = _free_move(arm, Bi, m, q0, clear_z, hits, grasp, wide)
        if free:
            return free
    if shown:
        shown["meets_all"] = [list(k) for k in seen]
    return shown or f"no way from the pick to the place at a clear height of {z0:.3f} m, nor lower down to {low:.3f} m"


def _closed(arm: dict, B: np.ndarray, hits, got: dict, m: dict) -> str | None:
    """What the fingers meet once they have closed on the item where it is taken or set down: closing brings the tips of many grippers lower."""
    return _first(arm, B, hits, [got["down"][-1], got["drop"][-1]], grip_value(arm, grip_width(m)), m, None)


def _raised(arm: dict, B: np.ndarray, hits, got: dict, m: dict, again) -> tuple[dict, dict]:
    """The move with its grip raised until the closed fingers clear what is round the item; as it was when no height does."""
    step, most, least = CLEARS
    for k in range(1, round(most / step) + 1):
        up = {**m, "raised_m": k * step}
        span = pad_span(arm, up)
        if span is None or m["size_m"][-1] - span[0] < least:
            break
        new = again(up)
        if isinstance(new, dict) and "meets" not in new and not _closed(arm, B, hits, new, up):
            return new, up
    return got, m


def _go(rows: list, qs: list, speed: np.ndarray, grip: float | None = None) -> None:
    """Adds the rows of one segment through the joint values qs (the first is where the arm is)."""
    t0, g0 = rows[-1][0], rows[-1][-1]
    qs, n = np.asarray(qs, float), len(qs) - 1
    k = math.ceil(max(MIN_S, (np.abs(np.diff(qs, axis=0)) / speed).max() * n * math.pi / 2) / ROW_S - 1e-9)
    for i in range(1, k + 1):
        u = (1 - math.cos(math.pi * i / k)) / 2 * n
        j = min(int(u), n - 1)
        rows.append([t0 + ROW_S * i, *(qs[j] + (qs[j + 1] - qs[j]) * (u - j)), g0 if grip is None else g0 + (grip - g0) * u / n])


def _along(rows: list, qs: list, speed: np.ndarray, seconds: float) -> None:
    """Adds the rows of a leg an item is worked along, at an even speed with short ramps, in `seconds` or as fast as the joints can."""
    t0, g0, qs, n = rows[-1][0], rows[-1][-1], np.asarray(qs, float), len(qs) - 1
    s = max(seconds, MIN_S, (np.abs(np.diff(qs, axis=0)) / speed).max() * n + RAMP_S)
    k, r = math.ceil(s / ROW_S - 1e-9), RAMP_S / s
    for i in range(1, k + 1):
        x = i / k
        u = n / (1 - r) * (x * x / (2 * r) if x < r else 1 - r - (1 - x) ** 2 / (2 * r) if x > 1 - r else x - r / 2)
        j = min(int(u), n - 1)
        rows.append([t0 + ROW_S * i, *(qs[j] + (qs[j + 1] - qs[j]) * (u - j)), g0])


def _grip(rows: list, grip: float) -> float:
    """Adds the rows of the gripper going to a value with the arm still, then the dwell; the time it got there."""
    t0, *q, g0 = rows[-1]
    k = round(GRIP_S / ROW_S)
    rows.extend([t0 + ROW_S * i, *q, g0 + (grip - g0) * i / k] for i in range(1, k + 1))
    rows.append([t0 + GRIP_S + DWELL_S, *q, grip])
    return t0 + GRIP_S


def plan(arm: dict, base, moves: list, clear_z: float | None = None, hits=None) -> dict:
    B = np.asarray(base, float)
    Bi, speed = np.linalg.inv(B), 0.999 * arm["speed"]  # the rows are rounded
    rows, holds, done, problems = [[0.0, *arm["home"], arm["open"]]], [], [], []
    arm, moves = {"pad": 0.0, **arm}, [{**m, "grip": held_by(arm, m)} for m in moves]

    def reach(q, grip, m, turns=()):
        cup = m.get("grip") == "suction" and arm.get("suction_arm")
        rods = m.get("grip") == "rods" and arm.get("rods_arm")
        way, met, how = _transit(arm, B, hits, rows[-1][1:-1], q, grip, m, () if cup else turns)
        if met:
            tool, at = cup or rods or arm, rows[-1][1:-1]
            sa, sb = _state(tool, B, at), _state(tool, B, q)
            if sa is not None and sb is not None:
                free = _search(tool, Bi, B, hits, sa, at, [*sb[:3], sa[3] + _turned(tool, B, at, q)], q, grip, m, None, [list(q)])
                if free:
                    _go(rows, [*free, list(q)], speed, grip)
                    return [], "round what is in the way"
            near = (np.asarray(q, float) + _turns_near(arm, [q], q, at)).tolist()  # the same pose on the turns of the joints the arm stands on
            if np.abs(np.subtract(near, q)).max() > 1:
                way2, met2, how2 = _transit(arm, B, hits, at, near, grip, m, ())
                if not met2 and not _first(arm, B, hits, _joint_way(near, q)[1:-1], grip, m, None):
                    for qa, qb in zip([*way2, list(q)], [*way2[1:], list(q)], strict=False):
                        _go(rows, [qa, qb], speed, grip)
                    return [], f"{how2}, then the joints turned back"
            if cup and turns:
                way, met, how = _transit(arm, B, hits, rows[-1][1:-1], q, grip, m, turns)
            if met and sa is not None and sb is not None:
                free = _over(tool, Bi, B, hits, sa, at, [*sb[:3], sa[3] + _turned(tool, B, at, q)], [list(q)], grip, m)
                if free:
                    _go(rows, [*free, list(q)], speed, grip)
                    return [], "over what is in the way"
        for qa, qb in zip(way, way[1:], strict=False):
            _go(rows, [qa, qb], speed, grip)
        return met, how

    def turned(got):
        """The full turns of the first joint that keep every pose of a move inside its limits."""
        first = [q[0] for qs in (got["down"], got["drop"], *(qs for name, qs in got["carry"] if name != "hold")) for q in qs]
        return [k for k in (-2 * math.pi, 2 * math.pi) if arm["lower"][0] <= min(first) + k and max(first) + k <= arm["upper"][0]]

    for n, m in enumerate(moves):
        got = _move(arm, Bi, m, rows[-1][1:-1], clear_z, hits)
        if isinstance(got, dict) and "meets" in got and m["grip"] not in ("suction", "rods"):
            less = {**m, "spare_m": SPARE[1]}
            again = _move(arm, Bi, less, rows[-1][1:-1], clear_z, hits)
            if isinstance(again, dict) and "meets" not in again:
                got, m = again, less
        if hits and isinstance(got, dict) and "meets" not in got and m["grip"] == "top" and _closed(arm, B, hits, got, m):
            got, m = _raised(arm, B, hits, got, m, lambda x: _move(arm, Bi, x, rows[-1][1:-1], clear_z, hits))
        if isinstance(got, str):
            problems.append(f"{m['item']}: {got}")
            continue
        width, t_start, (x, y, z_to), t_at = grip_width(m), rows[-1][0], m["to"], None
        cup = m.get("grip") == "suction"  # a vacuum cup: the gripper's drive stays where it is
        if cup:
            k = _turns_near(arm, [q for qs in (got["down"], got["drop"], *(qs for name, qs in got["carry"] if name != "hold")) for q in qs],
                            got["down"][0], rows[-1][1:-1])
            if np.abs(k).max() > 1:
                got = {**got, **{key: (np.asarray(got[key]) + k).tolist() for key in ("down", "drop")},
                       "carry": [(name, qs if name == "hold" else (np.asarray(qs) + k).tolist()) for name, qs in got["carry"]]}
        wide = arm["open"] if cup else grip_value(arm, width + m.get("spare_m", SPARE[0]))
        met, how = reach(got["down"][0], wide, m, turned(got) if hits else ())
        off = rows[-1][1] - got["down"][0][0]
        if abs(off) > 1e-9:
            got = {**got, **{k: [[q[0] + off, *q[1:]] for q in got[k]] for k in ("down", "drop")},
                   "carry": [(name, qs if name == "hold" else [[q[0] + off, *q[1:]] for q in qs]) for name, qs in got["carry"]]}
        _go(rows, got["down"], speed)
        t0 = _grip(rows, arm["open"] if cup else grip_value(arm, width))  # a cup: the time the vacuum takes
        _go(rows, got["down"][::-1], speed)
        path = np.asarray((m.get("at") or {}).get("path") or [[0.0, 0.0, 0.0]], float)
        legs = np.linalg.norm(np.diff(path, axis=0), axis=1)
        share = iter(legs / (legs.sum() or 1) * float((m.get("at") or {}).get("hold_s") or 0))
        for name, qs in got["carry"]:
            if name == "work":
                t_work = rows[-1][0]
                _along(rows, qs, speed, next(share))
                t_at = [t_at[0] if t_at else round(t_work, 6), round(rows[-1][0], 6)]
            elif name == "hold":
                t_at = [round(rows[-1][0], 6), round(rows[-1][0] + qs, 6)]
                rows.append([rows[-1][0] + qs, *rows[-1][1:]])
            else:
                _go(rows, qs, speed)
        _go(rows, got["drop"], speed)
        t1 = rows[-1][0]
        _grip(rows, wide)
        _go(rows, got["drop"][::-1], speed)
        rods = m.get("grip") == "rods" and arm.get("rods_arm")
        holds.append({"item": m["item"], "link": (arm["suction_arm"] if cup else rods or arm)["holds"], "t0": round(t0, 6), "t1": round(t1, 6),
                      **({"by": "suction"} if cup else {"by": "rods"} if rods else {}),
                      "pose": [[1.0, 0.0, 0.0, x], [0.0, 1.0, 0.0, y], [0.0, 0.0, 1.0, z_to], [0.0, 0.0, 0.0, 1.0]]})
        meets = (got["meets"], got["meets_at"]) if got.get("meets") else (met[0][0], "on the way to the item") if met else None
        done.append({"n": n, "item": m["item"], "t_start": round(t_start, 6), "t_end": round(rows[-1][0], 6), "turn_deg": got["turn"],
                     "clear_z": round(got["z"], 6), "path": got["way"], "grip": m.get("grip") or "top", **({"raised_m": m["raised_m"]} if m.get("raised_m") else {}), **({"t_at": t_at} if t_at else {}),
                     **({"turn_to_deg": got["turn_to"], "entry": got["entry"]} if got.get("entry") else {}),
                     **({"approach": how} if how != "straight" else {}),
                     **({"meets": meets[0], "meets_at": meets[1],
                         "meets_all": got.get("meets_all") or [[w, f"on the way to the item ({h})"] for w, h in met]} if meets else {})})
    if done:
        met, _ = reach(arm["home"], arm["open"], moves[done[-1]["n"]])
        if met and not done[-1].get("meets"):
            done[-1].update(meets=met[0][0], meets_at="on the way home", meets_all=[[w, f"on the way home ({h})"] for w, h in met])
    return {"joints": [*arm["names"], arm["drive"]], "frames": [[round(v, 6) for v in r] for r in rows],
            "holds": holds, "moves": done, "seconds": round(rows[-1][0], 6), "problems": problems,
            "not_checked": ["the arm against itself"] + ([] if hits else ["the arm, its tool and the item against everything else"])
            + ([NO_PADS] if not arm.get("pads") and any(m.get("grip") == "side" for m in moves) else [])}
