"""A robot arm its maker provides, moved from the `kinematics` of its robot.json. No agent, no simulator.

load      robot.json -> the arm as the functions below take it
fk, ik    joint values -> where every link is; a pose of the tool centre point (TCP) -> joint values
plan      the pick-and-place motion for a list of moves, as joint values over time

Poses are 4x4, in metres, as row lists. A joint follows the URDF convention: the child's origin in the parent frame,
then the turn about (or the slide along) `axis` in the child frame.

The home pose is `home` in the kinematics; an arm whose record states none rests with every joint at zero. For the
xArm 6 it is joints 2, 3 and 5 at -45, -45 and 90 deg: the tool points straight down, its TCP 0.26 m in front of the
base axis and 0.31 m above the base plane. On the maker's meshes the whole arm is then within 0.30 m of the base
axis, and its gripper is 0.31 m above the base plane and 0.19 m or more from the base and the first three links.
"""
from __future__ import annotations

import math

import numpy as np

SPEED = math.radians(60)
STEP, ROW_S, MIN_S, GRIP_S, DWELL_S, RISE = 0.01, 0.05, 0.5, 0.8, 0.3, 0.02
LIFTS = (0.05, 0.10, 0.15)  # m: how far straight up from a grasp or a place the tool goes before it leaves
RISES = (0.002, 0.004, 0.006, 0.01, 0.015, 0.025, 0.04)  # m over a place while the tool goes in from the side
SLIDE, REACH_IN = 0.03, 0.24  # m: a way in from the side is tried every SLIDE further out, as far as REACH_IN
ENTRIES = 4  # ways in that are tried for one turn of the tool at one end of a move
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
    """The pose of an arm's base in the space from `at` of its asset (metres, degrees): x, y, z; the base turned about
    its own x axis by `roll_deg` (180: it hangs from above), then about the vertical by `yaw_deg`."""
    w, r = math.radians(at.get("yaw_deg") or 0), math.radians(at.get("roll_deg") or 0)
    T = np.eye(4)
    T[:3, :3] = np.array([[math.cos(w), -math.sin(w), 0], [math.sin(w), math.cos(w), 0], [0, 0, 1]]) \
        @ np.array([[1, 0, 0], [0, math.cos(r), -math.sin(r)], [0, math.sin(r), math.cos(r)]])
    T[:3, 3] = at["x"], at["y"], at.get("z") or 0.0
    return (T.round(12) + 0.0).tolist()


def _motion(axis: np.ndarray, kind: str, value: float) -> np.ndarray:
    """The 4x4 motion of a joint at a value."""
    T = np.eye(4)
    if kind == "prismatic":
        T[:3, 3] = axis * value
    elif kind != "fixed":
        K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
        T[:3, :3] += math.sin(value) * K + (1 - math.cos(value)) * K @ K
    return T


def _joints(k: dict, point: str | None = None) -> list[dict]:
    """Every joint of the arm and its tool; the tool's mount and the TCP are fixed joints. `point` names another point
    of the tool to use as the TCP (`suction`: the contact face of a vacuum cup, `tool.suction`), when the tool has it."""
    tool = k.get("tool") or {}
    mount = [{"name": "tool_mount", "type": "fixed", **tool["mount"]}] if tool.get("mount") else []
    tcp = {"name": "tcp_fixed", "type": "fixed", "child": "tcp", **((tool.get(point) if point else None) or tool.get("tcp") or {"parent": k["flange"]})}
    return [*k["joints"], *mount, *(tool.get("joints") or []), tcp]


def pads_of(robot: dict) -> dict:
    """The faces of the gripper that hold a part, in mm, as the tool's entry in `tools` states them (`room_mm.pads`:
    `above_grasp`, how far they reach up the fingers from the grasp line, which is the TCP; `across`, their width);
    {} when it states none."""
    return _room(robot).get("pads") or {}


def _room(robot: dict) -> dict:
    """`room_mm` of the tool in `tools` that the kinematics name; {} when there is none."""
    name = ((robot.get("kinematics") or {}).get("tool") or {}).get("name")
    return next((t.get("room_mm") or {} for t in robot.get("tools") or [] if isinstance(t, dict) and name and t.get("name") == name), {})


def load(robot: dict, point: str | None = None) -> dict | None:
    """robot.json content -> the arm as the functions here take it; None without kinematics. `pad` is how far behind
    the TCP, along the tool axis, the middle of the pad faces lies (m): the point of the tool that holds a part.
    `tip` is how far the finger tips reach beyond the TCP (m; `room_mm.fingers.below_grasp`). With `point` "suction" the
    TCP is the contact face of the tool's vacuum cup (`tool.suction`): a part is held by its top with that point, so
    there are no pad faces and no finger tips (`pad`, `tip` 0); None when the tool has no such point. The arm of a tool
    that has one carries it as `suction_arm`. `depth`: of every link, how many of the arm's own moving joints lie
    between the base and it."""
    k = robot.get("kinematics")
    if not k or (point and not (k.get("tool") or {}).get(point)):
        return None
    tool, by_child = k.get("tool") or {}, {}
    # the pads of the tool's own fingers, or of the point's own faces (`room_mm.<point>.pads`, the rods); a cup has none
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
    for j in path:  # the way from the base to the TCP: each moving joint with the fixed poses before it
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
            "tip": 0.0 if point else float((_room(robot).get("fingers") or {}).get("below_grasp") or 0.0) / 1000,
            "jump": 0.2 if point else 0.1,  # a point beside the tool's axis swings the wrist further from one pose to the next
            **({"suction_arm": load(robot, "suction")} if not point and tool.get("suction") else {}),
            # the rods: two bars on the fingers whose tips, beside the tool's axis, hold a part as fingers do (`kinematics.tool.rods`)
            **({"rods_arm": load(robot, "rods")} if not point and tool.get("rods") else {})}


def fk(arm: dict, q, grip=None) -> dict[str, list]:
    """Joint values of the arm (rad, in order) and the gripper drive value (fully open when not given) -> the 4x4 pose
    of every link in the arm's base frame, tool links included, plus `tcp`."""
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
    T, axes, at = np.eye(4), [], []
    for (origin, axis, kind), value in zip(arm["chain"], q, strict=True):
        T = T @ origin
        axes.append(T[:3, :3] @ axis)
        at.append(T[:3, 3])
        T = T @ _motion(axis, kind, value)
    T = T @ arm["end"]
    a, d, turns = np.array(axes).T, (T[:3, 3] - np.array(at)).T, arm["turns"]
    cross = np.array([a[1] * d[2] - a[2] * d[1], a[2] * d[0] - a[0] * d[2], a[0] * d[1] - a[1] * d[0]])
    E = target[:3, :3] @ T[:3, :3].T
    w = np.array([E[2, 1] - E[1, 2], E[0, 2] - E[2, 0], E[1, 0] - E[0, 1]]) / 2
    s, c = np.linalg.norm(w), (np.trace(E) - 1) / 2
    if s > 1e-9:
        w *= math.atan2(s, c) / s
    elif c < 0:  # half a turn: E + 1 = 2 x axis x axis
        w = (E + np.eye(3))[:, np.argmax(np.diag(E))]
        w *= math.pi / np.linalg.norm(w)
    return np.concatenate([target[:3, 3] - T[:3, 3], w]), np.vstack([np.where(turns, cross, a), a * turns])


def ik(arm: dict, target, seed, tries: int = 4) -> list | None:
    """A 4x4 TCP pose in the base frame -> joint values within the limits, found by small steps from the seed (then
    from `tries` - 1 seeds near it); None when the pose is missed by more than 0.5 mm or 0.5 deg."""
    target, lo, hi = np.asarray(target, float), arm["lower"], arm["upper"]
    rng = np.random.default_rng(0)
    for n in range(tries):
        q = np.clip(np.asarray(seed, float) + (rng.uniform(-1, 1, len(lo)) if n else 0), lo, hi)
        for _ in range(60):
            e, J = _miss(arm, target, q)
            if e @ e < 1e-16:
                return q.tolist()
            dq = J.T @ np.linalg.solve(J @ J.T + 1e-6 * np.eye(6), e)
            q = np.clip(q + dq * min(1, 0.5 / np.abs(dq).max()), lo, hi)
        e = _miss(arm, target, q)[0]
        if np.linalg.norm(e[:3]) <= 5e-4 and np.linalg.norm(e[3:]) <= math.radians(0.5):
            return q.tolist()
    return None


def grip_value(arm: dict, width_m: float) -> float:
    """The gripper drive value at which the fingers are width_m apart: linear between open and closed, clamped."""
    w0, w1 = arm["opening_m"]
    part = min(1.0, max(0.0, (width_m - w0) / (w1 - w0))) if w1 != w0 else 0.0
    return arm["open"] + (arm["closed"] - arm["open"]) * part


def grasp_height(m: dict) -> float:
    """How far above the bottom of its item a move grips it: `grip_below_top` under its top (15 mm when the move
    names none), at half height when the item is not twice as high as that."""
    below, h = m.get("grip_below_top") or 0.015, m["size_m"][-1]
    return h - below if h > 2 * below else h / 2


def top_pad(arm: dict, grasp: float) -> float:
    """How far below the grasp point the TCP lies when an item is held from above (m): the middle of the pad faces
    (`pad` behind the TCP) is then at the grasp point, as it is from the side. Less for a low item: the finger tips
    (`tip` beyond the TCP) do not pass the bottom of the item, which stands `grasp` under the grasp point."""
    return min(arm.get("pad") or 0.0, max(0.0, grasp - (arm.get("tip") or 0.0)))


def pad_span(arm: dict, m: dict) -> tuple[float, float] | None:
    """From where to where above the bottom of its item the pad faces lie while a move holds it (m): taken from above,
    from the TCP (`top_pad` under the grasp point) up their length; from the side, their width about the grasp point.
    None when the tool states no pad faces or the item is held with another point of the tool (cup, rods)."""
    pads, grip = arm.get("pads") or {}, m.get("grip") or "top"
    if grip not in ("top", "side") or not pads.get("above_grasp"):
        return None
    grasp = grasp_height(m)
    if grip == "side":
        half = float(pads.get("across") or 0.0) / 2000
        return grasp - half, grasp + half
    low = grasp - top_pad(arm, grasp)
    return low, low + float(pads["above_grasp"]) / 1000


def pads_on(arm: dict, m: dict, own: list, riders: list) -> dict | None:
    """What the plan can see of the pad faces not lying on the item alone when a move takes it. `own`: [width along the
    closing line, height] of the item itself (m); `riders`: [name, width along the closing line, bottom above the item's
    bottom, height, locked on the item] of everything that stands on it. `closes_on`: the riders wider than the item
    that reach into the height of the faces (the pads meet them first), each with its width and how much of the faces it
    takes; `passes`: those of them the design says are locked on the item (one body with it: the gripper does not meet
    them and closes on the item under them); `above_top_mm`: how far above the item's top the middle of the faces lies,
    the point the plan holds an item with; `on_item_mm` of `of_mm` of the faces are on the item itself. None when none
    of this is so, or the tool states no pad faces. Lengths are compared as they are; nothing here says that a grip
    holds or fails."""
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
    """The TCP pose in the base frame that holds an upright item whose grasp point (on its axis, at the height it is
    gripped) is at world point p. From above: the tool points straight down along the item's axis, its x axis turned
    from the world's x, the TCP `pad` below p; the pad faces lie along that axis, their middle (`pad` behind the TCP)
    at p. With `side`: the tool points level along that
    direction, its x axis up, the TCP `pad` beyond p, so that the middle of the pad faces (`pad` behind the TCP) is on
    the item's axis. The fingers close along the same level line. Every pose of a move comes from here (`_hand`,
    `_line`), so the item has one place in the tool from the grip to the moment it is let go. `pad` of a move is the
    arm's from the side and `top_pad` from above (`_move`)."""
    c, s = math.cos(math.radians(turn_deg)), math.sin(math.radians(turn_deg))
    if side:
        return Bi @ np.array([[0, s, c, p[0] + pad * c], [0, -c, s, p[1] + pad * s], [1, 0, 0, p[2]], [0, 0, 0, 1]])
    return Bi @ np.array([[c, s, 0, p[0]], [s, -c, 0, p[1]], [0, 0, -1, p[2] - pad], [0, 0, 0, 1]])


def _toward(arm: dict, Bi: np.ndarray, p) -> list:
    """The home pose with the first joint turned so that the tool is on the side of world point p."""
    q, (x, y), at = list(arm["home"]), (Bi @ [*p, 1])[:2], fk(arm, arm["home"])["tcp"]
    q[0] += (math.atan2(y, x) - math.atan2(at[1][3], at[0][3]) + math.pi) % (2 * math.pi) - math.pi
    return q


def _straight(p0: np.ndarray, p1: np.ndarray) -> list:
    """Points every 10 mm from p0 to p1."""
    n = max(1, math.ceil(np.linalg.norm(p1 - p0) / STEP))
    return [p0 + (p1 - p0) * i / n for i in range(n + 1)]


def _follow(arm: dict, targets: list, q: list, jump: float | None = None, tries: int = 4) -> list | None:
    """Joint values along TCP poses in the base frame, each found from the one before, the first being where the arm
    is. None when a pose is missed or a joint would move more than `jump` rad (the arm's own, 0.1) between two of them."""
    jump = arm.get("jump", 0.1) if jump is None else jump
    out = [q]
    for T in targets:
        q = ik(arm, T, out[-1], tries)
        if q is None or np.abs(np.subtract(q, out[-1])).max() > jump:
            return None
        out.append(q)
    return out


def _line(arm: dict, Bi: np.ndarray, points: list, turn_deg, q: list, side: bool = False) -> list | None:
    """Joint values along world points with the tool held as `_down` says, the first point being where the arm is.
    `turn_deg` may be a pair (from, to): the tool then turns evenly along the points, the short way round."""
    if isinstance(turn_deg, tuple):
        ts = np.linspace(turn_deg[0], turn_deg[0] + (turn_deg[1] - turn_deg[0] + 180) % 360 - 180, len(points))[1:]
        return _follow(arm, [_down(Bi, p, t, side, arm["pad"]) for p, t in zip(points[1:], ts, strict=True)], q)
    return _follow(arm, [_down(Bi, p, turn_deg, side, arm["pad"]) for p in points[1:]], q)


def _across(arm: dict, Bi: np.ndarray, p0: np.ndarray, p1: np.ndarray, turn_deg: float, q: list, side: bool = False):
    """The ways from p0 to p1 at one height that can be solved, one after the other as (joint values, name): straight,
    then around the vertical through the arm's base with the distance from it changing evenly (the short way, then the
    long way)."""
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


def _hand(turn_deg: float, grasp: float, side: bool = False, pad: float = 0.0) -> np.ndarray:
    """The item in the frame of the TCP: gripped upright, `grasp` over its bottom, by the tool held as `_down` says."""
    return np.linalg.inv(_down(np.eye(4), [0, 0, grasp], turn_deg, side, pad))


def _lean(Bi: np.ndarray, G: np.ndarray, top, height: float, toward: float, angle: float) -> np.ndarray:
    """The TCP pose in the base frame when the item in the gripper has the centre of its top at world point `top` and
    its axis turned `angle` from upright toward the horizontal direction `toward` (both rad)."""
    k = np.array([-math.sin(toward), math.cos(toward), 0.0])
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    T = np.eye(4)
    T[:3, :3] += math.sin(angle) * K + (1 - math.cos(angle)) * K @ K
    T[:3, 3] = np.asarray(top, float) - T[:3, 2] * height
    return Bi @ T @ np.linalg.inv(G)


def _met(arm: dict, B: np.ndarray, hits, q: list, grip: float, m: dict, G) -> str | None:
    """What the arm, its tool or the item in it (G: the item in the TCP's frame; None when the gripper is empty) meets
    at joint values q, as `hits` names it."""
    P = {k: B @ np.asarray(v) for k, v in fk(arm, q, grip).items()}
    return hits(P, None if G is None else P["tcp"] @ G, m)


def _first(arm: dict, B: np.ndarray, hits, qs: list, grip: float, m: dict, G) -> str | None:
    return next((w for w in (_met(arm, B, hits, q, grip, m, G) for q in qs) if w), None) if hits else None


def _joint_way(q0, q1) -> list:
    """Joint values from q0 to q1, straight in joint space, no joint more than 0.05 rad from one to the next."""
    d = np.subtract(q1, q0)
    n = max(1, math.ceil(np.abs(d).max() / 0.05))
    return [(np.asarray(q0, float) + d * i / n).tolist() for i in range(n + 1)]


def _transit(arm: dict, B: np.ndarray, hits, q0, q1, grip: float, m: dict, turns=()) -> tuple[list, list, str]:
    """The way of the empty arm between two poses as (way points, what every way met when none is free, its name):
    straight in joint space; when that meets something, folded to the home pose at the turn of the first joint it has,
    turned, and out again; when that meets something too, the same with the first joint going round the other way to
    the same pose a full turn apart (`turns`: the full turns its limits allow; the way then ends on that turn); when
    every way meets something, the straight way."""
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


def _shows(arm: dict, Bi: np.ndarray, m: dict, turn: float, G: np.ndarray, grasp: float, up: np.ndarray, over_a: np.ndarray, q: list,
           side: bool):
    """For a move that shows the item over a place (`at`): the ways from over the pick that can be solved, one after
    the other as (joint values across, straight down, through the turn, name). The item leans away from the arm first
    (its body on the arm's side), then to the directions 45 deg apart on both sides."""
    at, height = m["at"], m["size_m"][-1]
    o, angle = np.array(at["over"], float), math.radians(at.get("tilt_deg") or 0)
    c = np.linalg.inv(Bi)[:2, 3]
    out = math.atan2(o[1] - c[1], o[0] - c[0])
    n = max(2, math.ceil(abs(angle) / 0.04), math.ceil(abs(RISE + height - at["above"]) / STEP))
    for across, way in _across(arm, Bi, over_a, up, turn, q, side):
        lower = _line(arm, Bi, _straight(up, o + [0, 0, RISE + grasp]), turn, across[-1], side)
        for d in (0, 45, -45, 90, -90, 135, -135, 180) if lower else ():
            lean = _follow(arm, [_lean(Bi, G, o + [0, 0, (1 - u) * (RISE + height) + u * at["above"]], height, out + math.radians(d), u * angle)
                                 for u in np.linspace(0, 1, n + 1)[1:]], lower[-1], 0.2)
            if lean:
                yield across, lower, lean, f"{way}, turned toward {round(math.degrees(out) + d) % 360} deg from x"
            if not angle:
                break


def _carries(arm: dict, Bi: np.ndarray, m: dict, turn: float, G: np.ndarray, grasp: float, z: float, q: list, side: bool):
    """The ways of the item from over its place to its target that can be solved, one after the other as (the segments
    with the item in the gripper [(name, joint values | seconds)], joint values down to the target, name)."""
    a, b = np.array(m["from"], float), np.array(m["to"], float)
    over_a, over_b, place = np.array([a[0], a[1], z]), np.array([b[0], b[1], z]), b + [0, 0, grasp + 0.001]
    if not m.get("at"):
        for across, way in _across(arm, Bi, over_a, over_b, turn, q, side):
            drop = _line(arm, Bi, _straight(over_b, place), turn, across[-1], side)
            if drop:
                yield [("across", across)], drop, way
        return
    up = np.array([*m["at"]["over"][:2], z], float)
    for across, lower, lean, way in _shows(arm, Bi, m, turn, G, grasp, up, over_a, q, side):
        for back, _ in _across(arm, Bi, up, over_b, turn, across[-1], side):
            drop = _line(arm, Bi, _straight(over_b, place), turn, back[-1], side)
            if drop:
                yield [("across", across), ("down", lower), ("turn", lean), ("hold", float(m["at"].get("hold_s") or 0)),
                       ("turn", lean[::-1]), ("down", lower[::-1]), ("across", back)], drop, way
                break


def _state(arm: dict, B: np.ndarray, q) -> np.ndarray | None:
    """The tool at joint values q as (x, y, z, turn_deg) of the point it holds a part with, as `_down` puts it from above;
    None when the tool does not point straight down."""
    T = B @ np.asarray(fk(arm, q)["tcp"])
    if T[2, 2] > -0.9999:
        return None
    return np.array([T[0, 3], T[1, 3], T[2, 3] + arm["pad"], math.degrees(math.atan2(T[1, 0], T[0, 0]))])


def _edge(arm: dict, Bi: np.ndarray, B: np.ndarray, hits, s0, q0, s1, grip: float, m: dict, G) -> list | None:
    """Joint values from the state s0 (x, y, z, turn_deg; the arm at q0) straight to the state s1, every 10 mm and 5 deg;
    None when a pose is missed, a joint jumps or something is met on the way."""
    s0, d = np.asarray(s0, float), np.subtract(s1, s0)
    n = max(1, math.ceil(max(np.linalg.norm(d[:3]) / STEP, abs(d[3]) / 5)))
    qs = _follow(arm, [_down(Bi, (s0 + d * i / n)[:3], (s0 + d * i / n)[3], False, arm["pad"]) for i in range(1, n + 1)], list(q0), tries=1)
    return qs if qs and not _first(arm, B, hits, qs[1:], grip, m, G) else None


def _swing(arm: dict, Bi: np.ndarray, B: np.ndarray, hits, sa, qa, sb, grip: float, m: dict, G):
    """The free ways from the state sa (the arm at qa) to the state sb on which everything changes evenly, one after the
    other as (joint values, name): straight; then round the vertical through the arm's base, the distance from it, the
    angle round it, the height and the turn of the tool changing evenly (the short way, then the long way)."""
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
        if qs and not _first(arm, B, hits, qs[1:], grip, m, G):
            yield qs, "around the base"


def _turned(arm: dict, B: np.ndarray, q0, q1) -> float:
    """How far the tool turns about the vertical (deg, full turns counted) while the joints go straight from q0 to q1."""
    hs = [math.atan2(T[1, 0], T[0, 0]) for T in (B @ np.asarray(fk(arm, q)["tcp"]) for q in _joint_way(q0, q1))]
    return math.degrees(sum((b - a + math.pi) % (2 * math.pi) - math.pi for a, b in zip(hs, hs[1:], strict=False)))


def _turns_near(arm: dict, poses: list, start, at) -> np.ndarray:
    """The full turns (rad, one per joint) that bring the joint values `start` nearest to `at`, each only where every one
    of `poses` (joint values) shifted by it stays inside that joint's limits: the same poses, on other turns of the joints."""
    k = np.round(np.subtract(at, start) / (2 * math.pi)) * 2 * math.pi
    A = np.asarray(poses, float)
    return np.where((A.min(axis=0) + k >= arm["lower"]) & (A.max(axis=0) + k <= arm["upper"]), k, 0.0)


def _search(arm: dict, Bi: np.ndarray, B: np.ndarray, hits, sa, qa, sb, qb, grip: float, m: dict, G, ends=None) -> list | None:
    """A way of the tool, pointing straight down, from the state sa (the arm at qa) to the state sb (at qb) round what is
    in the way, as joint values every 10 mm; None when none is found. Two trees of states, one from each end, grow by
    steps toward random states of the room round the two ends, and toward each other (RRT-Connect). Where they meet,
    the joints are followed from qa over the whole way, so it has no jump; it is then shortened wherever two of its
    states can be joined straight. `ends`: joint values of which the way must arrive at one; the tool then turns to sb
    as far as sb says (else the short way round, arriving at any joint values that put the tool at sb). The same call
    gives the same way."""
    if not hits:
        return None
    rng, W, jump = np.random.default_rng(0), np.array([1.0, 1.0, 1.0, SEARCH["turn_m"]]), arm.get("jump", 0.1)
    sa, sb = np.asarray(sa, float), np.asarray(sb, float)
    if ends is None:
        sb = np.array([*sb[:3], sa[3] + (sb[3] - sa[3] + 180) % 360 - 180])
    lo = np.minimum(sa, sb) - [SEARCH["margin"], SEARCH["margin"], SEARCH["down"], 45]
    hi = np.maximum(sa, sb) + [SEARCH["margin"], SEARCH["margin"], SEARCH["up"], 45]
    trees = [([sa], [list(qa)], [None]), ([sb], [list(qb)], [None])]  # of each: states, the joint values at them, the state each was reached from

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

    missed = 0  # ways on which the two trees met but the joints could not be followed, or arrived a turn apart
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
    """A way of the tool, pointing straight down, from the state sa (the arm at qa) to the state sb over what stands
    between them, as joint values: straight up or down to the height of the higher of the two, at that height to the
    other end (`_swing`: straight, round the base the short way, the long way), and straight down or up to sb. None
    when none of them is free or arrives at one of `ends` (joint values: the turns of the joints count)."""
    z = max(sa[2], sb[2])
    a, b = [*sa[:2], z, sa[3]], [*sb[:2], z, sb[3]]
    up = _edge(arm, Bi, B, hits, sa, qa, a, grip, m, None)
    for qs, _ in _swing(arm, Bi, B, hits, a, up[-1], b, grip, m, None) if up else ():
        down = _edge(arm, Bi, B, hits, b, qs[-1], sb, grip, m, None)
        if down and any(np.abs(np.subtract(down[-1], e)).max() <= arm.get("jump", 0.1) for e in ends):
            return [*up, *qs[1:], *down[1:]]
    return None


def _entries(arm: dict, Bi: np.ndarray, B: np.ndarray, hits, p: np.ndarray, turn: float, grip: float, m: dict, G, seed: list):
    """The ways from free room to the point p (a grasp or a place) with the tool at `turn`, one after the other as (the
    point the way starts at, the world points from there to p, the joint values at its start, its name): straight down
    from the lowest of LIFTS over p that is free; then in from the side, level at one of RISES over p, from the nearest
    point (every SLIDE, as far as REACH_IN) where the tool can be lifted LIFTS[0], in twelve directions round p. Every
    pose of a way is free of what `hits` knows with the item in the tool. Nothing when the tool does not fit at p."""
    at = ik(arm, _down(Bi, p, turn, False, arm["pad"]), seed)
    if at is None or (hits and _met(arm, B, hits, at, grip, m, G)):
        return

    def free(pts, q):
        qs = _line(arm, Bi, pts, turn, q)
        return qs if qs and not _first(arm, B, hits, qs[1:], grip, m, G) else None

    for lift in LIFTS:
        up = free(_straight(p, p + [0, 0, lift]), at)
        if up:
            yield p + [0, 0, lift], _straight(p + [0, 0, lift], p), up[-1], "from above"
            break
    if not hits:
        return
    for rise in RISES:
        low = free(_straight(p, p + [0, 0, rise]), at)
        if not low:
            break  # a higher rise passes this one
        for deg in range(0, 360, 30):
            u, pt, q = np.array([math.cos(math.radians(deg)), math.sin(math.radians(deg)), 0.0]), p + [0, 0, rise], low[-1]
            for _ in range(round(REACH_IN / SLIDE)):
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


def _free_move(arm: dict, Bi: np.ndarray, m: dict, q0: list, clear_z: float | None, hits, grasp: float, wide: float) -> dict | None:
    """A move of an item held from above, found by search: {turn, turn_to, z, way, down, carry, drop, entry}, or None.
    Each end of the move is reached by a way of `_entries` (down from above, or in from the side where something is
    over the place), for every turn of the tool that fits there; a round item may be set down at another turn than
    it was taken at. Between the two ends the item goes across at one height (straight, or round the base), and where
    that meets something, round it (`_search`). The ends nearest to where the arm stands are tried first."""
    a, b, size, B = np.array(m["from"], float), np.array(m["to"], float), m["size_m"], np.linalg.inv(Bi)
    pick, place, round_ = a + [0, 0, grasp], b + [0, 0, grasp + 0.001], m["shape"] == "cylinder"
    turns = range(0, 360, 15) if round_ else [t for t in (0, 90, 180, 270) if size[0] == size[1] or (t % 180 == 90) == (size[0] < size[1])]
    z0 = max(a[2], b[2]) + size[-1] + 0.12 if clear_z is None else clear_z
    G = {t: _hand(t, grasp, False, arm["pad"]) for t in turns}
    ways = {"pick": {t: _entries(arm, Bi, B, hits, pick, t, wide, m, G[t], _toward(arm, Bi, a)) for t in turns},
            "place": {t: _entries(arm, Bi, B, hits, place, t, wide, m, G[t], _toward(arm, Bi, b)) for t in turns}}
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
                if _first(arm, B, hits, over[1:], wide, m, G[ta]):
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
        if not drop or _first(arm, B, hits, drop[1:], wide, m, G[ta]):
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


WHERE = {"across": "on the way across", "down": "on the way down over the place it is shown at", "turn": "while it is turned"}
NO_PADS = ("where the pad faces hold an item taken from the side: the tool's entry in `tools` states none (`room_mm.pads`), so its TCP is put on the item's axis")
TRIES = 120  # ways of one move that can be solved but meet something, before the first of them is taken as it is
NEAREST = 12  # pairs of ends of a move (`_free_move`) that are joined at one height, before the search round what is in the way


def met_words(mv: dict) -> str:
    """What a planned move runs into, in words: every way that was tried, with what it met first."""
    rows = mv.get("meets_all") or [[mv["meets"], mv.get("meets_at") or "on the way"]]
    return ("the arm, its tool or the item in it would meet something on every way that was tried: "
            + "; ".join(f"{a} {b}" for a, b in rows[:6]) + (f"; and {len(rows) - 6} more" if len(rows) > 6 else ""))


def _move(arm: dict, Bi: np.ndarray, m: dict, q0: list, clear_z: float | None, hits=None) -> dict | str:
    """One move as {turn, z, way, down, carry, drop}, or why it cannot be made. When every way that can be solved meets
    something, the first of them comes back with `meets` and `meets_at`: the motion can then be shown where it fails."""
    a, b, size, at, side = np.array(m["from"], float), np.array(m["to"], float), m["size_m"], m.get("at"), m.get("grip") == "side"
    if m.get("grip") == "rods":  # held between the tool's rods, from above: the arm whose TCP is the rods' grasp line; the gripper closes as usual
        if not arm.get("rods_arm"):
            return "the tool has no rods (`kinematics.tool.rods`)"
        arm = arm["rods_arm"]
    if m.get("grip") == "suction":  # held by its top with the vacuum cup: the arm whose TCP is the cup's face; the gripper stays as it is
        cup = arm.get("suction_arm")
        if not cup or at:
            return "the tool has no vacuum cup (`kinematics.tool.suction`)" if not cup else "an item held by a vacuum cup is not shown over a place"
        got = _free_move(cup, Bi, m, q0, clear_z, hits, size[-1], cup["open"])
        if got or not hits:
            return got or "no way from the pick to the place with the vacuum cup"
        bare = _free_move(cup, Bi, m, q0, clear_z, None, size[-1], cup["open"])  # the plain way, to show where it fails
        if not bare:
            return "the pick or the place is out of reach of the vacuum cup"
        G, B = _hand(bare["turn"], size[-1], False, 0.0), np.linalg.inv(Bi)
        met = next(((w, where) for qs, where in ((bare["down"], "on the way down to the item"), (bare["carry"][0][1], "on the way across"),
                                                  (bare["drop"], "on the way down to its place"))
                    for w in [_first(cup, B, hits, qs, cup["open"], m, G)] if w), None)
        return {**bare, **({"meets": met[0], "meets_at": met[1], "meets_all": [list(met)]} if met else {})}
    B, wide, shown, tried, seen = np.linalg.inv(Bi), grip_value(arm, min(size[:-1]) + 0.02), None, 0, {}
    grasp = grasp_height(m)
    arm = {**arm, "pad": arm["pad"] if side else top_pad(arm, grasp)}  # the place of the grasp point in the tool, for this move
    turns = range(0, 360, 90 if at and not side else 30) if m["shape"] == "cylinder" else [
        t for t in (0, 90, 180, 270) if size[0] == size[1] or (t % 180 == 90) == (size[0] < size[1])]
    pick, place, near = a + [0, 0, grasp], b + [0, 0, grasp + 0.001], _toward(arm, Bi, a)
    for name, p, seed in (("pick", pick, near), ("place", place, _toward(arm, Bi, b))):
        if not any(ik(arm, _down(Bi, p, t, side, arm["pad"]), seed) for t in turns):
            return f"the {name} is out of reach at grasp height"
    top = max(a[2], b[2], *([at["over"][2]] if at else []))
    z0 = top + size[-1] + 0.12 if clear_z is None else clear_z
    low = min(z0, top + grasp + 0.02)
    heights = [*np.arange(z0, low - 1e-9, -0.01)]
    if hits and clear_z is None:  # when every way at the first height meets something: higher first, then lower
        heights = [z0, *(z0 + 0.05 * k for k in range(1, 5)), *heights[1:]]
    for z in heights:
        over_a, best = np.array([a[0], a[1], z]), None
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
    if hits and not side and not at:  # every way above meets something, or none can be solved: in from the side, round what is in the way
        free = _free_move(arm, Bi, m, q0, clear_z, hits, grasp, wide)
        if free:
            return free
    if shown:
        shown["meets_all"] = [list(k) for k in seen]
    return shown or f"no way from the pick to the place at a clear height of {z0:.3f} m, nor lower down to {low:.3f} m"


def _go(rows: list, qs: list, speed: np.ndarray, grip: float | None = None) -> None:
    """Adds the rows of one segment through the joint values qs (the first is where the arm is). It starts and stops
    smoothly and is as short as the speed limits allow, 0.5 s at least. The gripper goes to `grip` on the way."""
    t0, g0 = rows[-1][0], rows[-1][-1]
    qs, n = np.asarray(qs, float), len(qs) - 1
    k = math.ceil(max(MIN_S, (np.abs(np.diff(qs, axis=0)) / speed).max() * n * math.pi / 2) / ROW_S - 1e-9)
    for i in range(1, k + 1):
        u = (1 - math.cos(math.pi * i / k)) / 2 * n
        j = min(int(u), n - 1)
        rows.append([t0 + ROW_S * i, *(qs[j] + (qs[j + 1] - qs[j]) * (u - j)), g0 if grip is None else g0 + (grip - g0) * u / n])


def _grip(rows: list, grip: float) -> float:
    """Adds the rows of the gripper going to a value with the arm still, then the dwell; the time it got there."""
    t0, *q, g0 = rows[-1]
    k = round(GRIP_S / ROW_S)
    rows.extend([t0 + ROW_S * i, *q, g0 + (grip - g0) * i / k] for i in range(1, k + 1))
    rows.append([t0 + GRIP_S + DWELL_S, *q, grip])
    return t0 + GRIP_S


def plan(arm: dict, base, moves: list, clear_z: float | None = None, hits=None) -> dict:
    """The motion that carries the item of every move from its place to its target, one move after the other.

    `base` is the pose of the arm's base in the world (Z up). A move is {"item", "shape": "cylinder" | "box",
    "size_m": [diameter, height] | [w, d, h], "from", "to"}: the centre of the item's bottom face in the world, the
    item upright, a box with its sides along the world's x and y. The arm starts at home with the gripper fully
    open, goes over the item, straight down with the gripper 20 mm wider than the item, grips (the diameter, or the
    smaller side of a box) 15 mm below the item's top, or `grip_below_top` of the move (at half height when the item
    is not twice as high as that), goes straight up,
    across at the clear height, straight down until the item is 1 mm above its target, lets go, straight up, on to
    the next move, and home after the last. A move that cannot be solved is left out and named in `problems`; `moves`
    in the result has the ones that were solved, each with its place `n` in the list given.

    A move with `grip` "side" holds the item from the side: the tool lies level, pointing along `turn_deg`, the
    fingers on both sides of the item at the same height as from above; it comes down over the item, and goes up
    from it, like that. The body of the gripper is then beside the item, not over it. The middle of the pad faces
    (`pad` of the arm, from `room_mm.pads` of the tool) is on the item's axis, so the TCP at the finger tips lies that
    far beyond it; from above the pad faces lie along the item's axis with their middle at the grasp height too, so the
    TCP lies that far below it (`top_pad`: less for a low item, whose bottom the finger tips do not pass). The item
    keeps that place in the tool while it is carried, turned and set down.

    A move with `at` {"over": [x, y, z], "above", "tilt_deg", "hold_s"} shows the item on the way (a pour, a look by a
    camera): across to over the world point `over` (the top of what stands there), straight down until the item's
    bottom is 20 mm above it, then the item turns about a horizontal axis by `tilt_deg` while the centre of its top
    comes down along the vertical through `over` to `above` over it, stays `hold_s`, goes back the same way and on to
    its target (which may be the place it came from). The side it leans to is the first that can be solved and meets
    nothing: away from the arm, then every 45 deg on both sides. The entry of the move carries `t_at`, the start and
    the end of the stay.

    A move with `grip` "suction" is held by its top with the tool's vacuum cup (`kinematics.tool.suction`): the cup's
    face on the middle of the item's top, the gripper as it stands; its hold carries `by` "suction" and the link the
    cup is on. With `hits`, such a move, and a move from above that every way above fails for, is searched
    (`_free_move`): each end is reached straight down, or in from the side under what is over the place, and the item
    goes round what is in the way; the move then carries `entry` (the way at each end) and `turn_to_deg` (a round item
    may be set down at another turn than it was taken at). The empty arm goes round what is in the way too when the
    straight and the folded way meet something (`approach`).

    - The tool points straight down except in that turn. `turn_deg` is the angle of the TCP's x axis from the world's
      x axis about the vertical, the same from pick to place; the fingers are taken to close along the TCP's y axis.
      Of the turns that can be solved (every 30 deg for a cylinder, every 90 deg when it is shown on the way), the one
      with the least joint motion is taken.
    - `clear_z` is the world height of the grasp point on the way across: by default 0.12 m above the item's top at the
      higher of its places. When that is out of reach it is lowered in steps of 10 mm, as long as the item's
      bottom stays 20 mm above the higher place. With `hits`, when every way at the first height meets something,
      heights up to 0.2 m above it are tried first, 50 mm apart.
    - The way across is a straight line. When that cannot be solved (it passes too near the arm's base, where a
      joint would have to turn more than 0.1 rad per 10 mm) or, with `hits`, meets something on the way or at the
      place, it goes around the base at the same height, the short way, then the long way (`path`).
    - The ways to and from home and from one move to the next are straight in joint space, so the tool's height
      and direction are not held there. With `hits`, a way that meets something is replaced by one that folds the
      arm to its home pose first, turns it and reaches out again; when that meets something too on the way to an
      item, by one that turns the first joint round the other way (the same pose a full turn apart, when the limits
      of the joint allow it over the whole move; the move then carries `approach`). When every one of these meets
      something and the tool points down at both ends, it goes over what is in the way: at the height of the higher
      end to the other end (straight, or round the base), then straight down, arriving on the same turns of the joints.
    - No joint turns faster than 60 deg/s or its own limit; every segment starts and stops smoothly; closing and
      opening take 0.8 s, then 0.3 s of rest. Rows are 0.05 s apart while something moves, linear in between.
    - A hold says which link carries the item from `t0` (the gripper has closed) to `t1` (it starts to open), and
      `pose` is where the item's bottom centre stands in the world after that.

    Collisions are not checked here. With `hits` the caller checks them: `hits(poses, item, move)` is asked along
    every way (every 20 mm, across every 50 mm, every 0.05 rad between moves) with the world pose of every link, the
    gripper as wide as on the approach, and the world pose of the item as if it were in the gripper (4x4: the centre of
    its bottom face, its axis along z; None on the ways of the empty arm), and names what the arm, the tool or the item
    meets, or None. A way that meets something is not taken while another is free. When every way meets something, the
    move is still planned along the first way that could be solved and its entry in `moves` carries `meets` (what it
    runs into), `meets_at` (on which part of the way) and `meets_all` (the same for every way that was tried, each
    pair once), so that a viewer can show where it fails. The arm against
    itself is never checked (`not_checked`). A tool whose entry states no pad faces holds an item from the side with
    its TCP on the item's axis; `not_checked` then says so (NO_PADS): nothing stands for the measurement."""
    B = np.asarray(base, float)
    Bi, speed = np.linalg.inv(B), 0.999 * arm["speed"]  # the rows are rounded
    rows, holds, done, problems = [[0.0, *arm["home"], arm["open"]]], [], [], []
    arm = {"pad": 0.0, **arm}

    def reach(q, grip, m, turns=()):
        cup = m.get("grip") == "suction" and arm.get("suction_arm")
        rods = m.get("grip") == "rods" and arm.get("rods_arm")
        way, met, how = _transit(arm, B, hits, rows[-1][1:-1], q, grip, m, () if cup else turns)
        if met:  # the straight and the folded way meet something: round it, the tool pointing down
            tool, at = cup or rods or arm, rows[-1][1:-1]
            sa, sb = _state(tool, B, at), _state(tool, B, q)
            if sa is not None and sb is not None:  # the tool turns as far as the joints it must arrive at ask for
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
            if cup and turns:  # the first joint round the other way (it then stays a full turn off)
                way, met, how = _transit(arm, B, hits, rows[-1][1:-1], q, grip, m, turns)
            if met and sa is not None and sb is not None:  # last: over what is in the way, at the height of the higher end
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
        if isinstance(got, str):
            problems.append(f"{m['item']}: {got}")
            continue
        width, t_start, (x, y, z_to), t_at = min(m["size_m"][:-1]), rows[-1][0], m["to"], None
        cup = m.get("grip") == "suction"  # a vacuum cup: the gripper's drive stays where it is
        if cup:  # the same move on the turns of the joints nearest to where the arm stands: nothing to turn back on the way to it
            k = _turns_near(arm, [q for qs in (got["down"], got["drop"], *(qs for name, qs in got["carry"] if name != "hold")) for q in qs],
                            got["down"][0], rows[-1][1:-1])
            if np.abs(k).max() > 1:
                got = {**got, **{key: (np.asarray(got[key]) + k).tolist() for key in ("down", "drop")},
                       "carry": [(name, qs if name == "hold" else (np.asarray(qs) + k).tolist()) for name, qs in got["carry"]]}
        wide = arm["open"] if cup else grip_value(arm, width + 0.02)
        met, how = reach(got["down"][0], wide, m, turned(got) if hits else ())
        off = rows[-1][1] - got["down"][0][0]
        if abs(off) > 1e-9:  # it came round the other way: the rest of the move on that turn of the first joint
            got = {**got, **{k: [[q[0] + off, *q[1:]] for q in got[k]] for k in ("down", "drop")},
                   "carry": [(name, qs if name == "hold" else [[q[0] + off, *q[1:]] for q in qs]) for name, qs in got["carry"]]}
        _go(rows, got["down"], speed)
        t0 = _grip(rows, arm["open"] if cup else grip_value(arm, width))  # a cup: the time the vacuum takes
        _go(rows, got["down"][::-1], speed)
        for name, qs in got["carry"]:
            if name == "hold":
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
                     "clear_z": round(got["z"], 6), "path": got["way"], "grip": m.get("grip") or "top", **({"t_at": t_at} if t_at else {}),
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
