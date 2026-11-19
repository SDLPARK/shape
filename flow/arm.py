from __future__ import annotations

import html
import math

import numpy as np

HOME = {"ufactory_xarm6": [0.0, -math.pi / 4, -math.pi / 4, 0.0, math.pi / 2, 0.0]}
SPEED = math.radians(60)
STEP, ROW_S, MIN_S, GRIP_S, DWELL_S, RISE = 0.01, 0.05, 0.5, 0.8, 0.3, 0.02


def _pose(xyz, rpy) -> np.ndarray:
    (sr, sp, sy), (cr, cp, cy) = np.sin(rpy), np.cos(rpy)
    T = np.eye(4)
    T[:3, :3] = [[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
                 [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
                 [-sp, cp * sr, cp * cr]]
    T[:3, 3] = xyz
    return T


def _motion(axis: np.ndarray, kind: str, value: float) -> np.ndarray:
    T = np.eye(4)
    if kind == "prismatic":
        T[:3, 3] = axis * value
    elif kind != "fixed":
        K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
        T[:3, :3] += math.sin(value) * K + (1 - math.cos(value)) * K @ K
    return T


def _joints(k: dict) -> list[dict]:
    tool = k.get("tool") or {}
    mount = [{"name": "tool_mount", "type": "fixed", **tool["mount"]}] if tool.get("mount") else []
    tcp = {"name": "tcp_fixed", "type": "fixed", "child": "tcp", **(tool.get("tcp") or {"parent": k["flange"]})}
    return [*k["joints"], *mount, *(tool.get("joints") or []), tcp]


def pads_of(robot: dict) -> dict:
    return _room(robot).get("pads") or {}


def _room(robot: dict) -> dict:
    name = ((robot.get("kinematics") or {}).get("tool") or {}).get("name")
    return next((t.get("room_mm") or {} for t in robot.get("tools") or [] if isinstance(t, dict) and name and t.get("name") == name), {})


def load(robot: dict) -> dict | None:
    k = robot.get("kinematics")
    if not k:
        return None
    tool, by_child, pads = k.get("tool") or {}, {}, pads_of(robot)
    for j in _joints(k):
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
    return {"base": k["base"], "names": [j["name"] for j in moving], "by_child": by_child, "chain": chain, "end": T,
            "turns": np.array([j["type"] != "prismatic" for j in moving]),
            "lower": np.array([-math.inf if j.get("lower") is None else j["lower"] for j in moving]),
            "upper": np.array([math.inf if j.get("upper") is None else j["upper"] for j in moving]),
            "speed": np.minimum(SPEED, [j.get("velocity") or SPEED for j in moving]),
            "home": k.get("home") or HOME.get(robot.get("id")) or [0.0] * len(moving),
            "drive": tool.get("drive"), "open": tool.get("open", 0.0), "closed": tool.get("closed", 0.0),
            "opening_m": [(tool.get("opening_mm") or {}).get(s, 0.0) / 1000 for s in ("at_open", "at_closed")],
            "holds": by_child["tcp"]["parent"], "pads": pads, "pad": float(pads.get("above_grasp") or 0.0) / 2000,
            "tip": float((_room(robot).get("fingers") or {}).get("below_grasp") or 0.0) / 1000}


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
    elif c < 0:
        w = (E + np.eye(3))[:, np.argmax(np.diag(E))]
        w *= math.pi / np.linalg.norm(w)
    return np.concatenate([target[:3, 3] - T[:3, 3], w]), np.vstack([np.where(turns, cross, a), a * turns])


def ik(arm: dict, target, seed) -> list | None:
    target, lo, hi = np.asarray(target, float), arm["lower"], arm["upper"]
    rng = np.random.default_rng(0)
    for n in range(4):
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
    w0, w1 = arm["opening_m"]
    part = min(1.0, max(0.0, (width_m - w0) / (w1 - w0))) if w1 != w0 else 0.0
    return arm["open"] + (arm["closed"] - arm["open"]) * part


def grasp_height(m: dict) -> float:
    below, h = m.get("grip_below_top") or 0.015, m["size_m"][-1]
    return h - below if h > 2 * below else h / 2


def top_pad(arm: dict, grasp: float) -> float:
    return min(arm.get("pad") or 0.0, max(0.0, grasp - (arm.get("tip") or 0.0)))


def _down(Bi: np.ndarray, p, turn_deg: float, side: bool = False, pad: float = 0.0) -> np.ndarray:
    c, s = math.cos(math.radians(turn_deg)), math.sin(math.radians(turn_deg))
    if side:
        return Bi @ np.array([[0, s, c, p[0] + pad * c], [0, -c, s, p[1] + pad * s], [1, 0, 0, p[2]], [0, 0, 0, 1]])
    return Bi @ np.array([[c, s, 0, p[0]], [s, -c, 0, p[1]], [0, 0, -1, p[2] - pad], [0, 0, 0, 1]])


def _toward(arm: dict, Bi: np.ndarray, p) -> list:
    q, (x, y), at = list(arm["home"]), (Bi @ [*p, 1])[:2], fk(arm, arm["home"])["tcp"]
    q[0] += (math.atan2(y, x) - math.atan2(at[1][3], at[0][3]) + math.pi) % (2 * math.pi) - math.pi
    return q


def _straight(p0: np.ndarray, p1: np.ndarray) -> list:
    n = max(1, math.ceil(np.linalg.norm(p1 - p0) / STEP))
    return [p0 + (p1 - p0) * i / n for i in range(n + 1)]


def _follow(arm: dict, targets: list, q: list, jump: float = 0.1) -> list | None:
    out = [q]
    for T in targets:
        q = ik(arm, T, out[-1])
        if q is None or np.abs(np.subtract(q, out[-1])).max() > jump:
            return None
        out.append(q)
    return out


def _line(arm: dict, Bi: np.ndarray, points: list, turn_deg: float, q: list, side: bool = False) -> list | None:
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


def _hand(turn_deg: float, grasp: float, side: bool = False, pad: float = 0.0) -> np.ndarray:
    return np.linalg.inv(_down(np.eye(4), [0, 0, grasp], turn_deg, side, pad))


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


def _first(arm: dict, B: np.ndarray, hits, qs: list, grip: float, m: dict, G) -> str | None:
    return next((w for w in (_met(arm, B, hits, q, grip, m, G) for q in qs) if w), None) if hits else None


def _joint_way(q0, q1) -> list:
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


def _shows(arm: dict, Bi: np.ndarray, m: dict, turn: float, G: np.ndarray, grasp: float, up: np.ndarray, over_a: np.ndarray, q: list,
           side: bool):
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


WHERE = {"across": "on the way across", "down": "on the way down over the place it is shown at", "turn": "while it is turned"}
NO_PADS = ("where the pad faces hold an item taken from the side: the tool's entry in `tools` states none (`room_mm.pads`), so its TCP is put on the item's axis")
TRIES = 120


def met_words(mv: dict) -> str:
    rows = mv.get("meets_all") or [[mv["meets"], mv.get("meets_at") or "on the way"]]
    return ("the arm, its tool or the item in it would meet something on every way that was tried: "
            + "; ".join(f"{a} {b}" for a, b in rows[:6]) + (f"; and {len(rows) - 6} more" if len(rows) > 6 else ""))


def _move(arm: dict, Bi: np.ndarray, m: dict, q0: list, clear_z: float | None, hits=None) -> dict | str:
    a, b, size, at, side = np.array(m["from"], float), np.array(m["to"], float), m["size_m"], m.get("at"), m.get("grip") == "side"
    B, wide, shown, tried, seen = np.linalg.inv(Bi), grip_value(arm, min(size[:-1]) + 0.02), None, 0, {}
    grasp = grasp_height(m)
    arm = {**arm, "pad": arm["pad"] if side else top_pad(arm, grasp)}
    turns = range(0, 360, 90 if at and not side else 30) if m["shape"] == "cylinder" else [
        t for t in (0, 90, 180, 270) if size[0] == size[1] or (t % 180 == 90) == (size[0] < size[1])]
    turns = [t for t in turns if t in (m.get("turns") or turns)] or list(turns)
    pick, place, near = a + [0, 0, grasp], b + [0, 0, grasp + 0.001], _toward(arm, Bi, a)
    for name, p, seed in (("pick", pick, near), ("place", place, _toward(arm, Bi, b))):
        if not any(ik(arm, _down(Bi, p, t, side, arm["pad"]), seed) for t in turns):
            return f"the {name} is out of reach at grasp height"
    top = max(a[2], b[2], *([at["over"][2]] if at else []))
    z0 = top + size[-1] + 0.12 if clear_z is None else clear_z
    low = min(z0, top + grasp + 0.02)
    heights = [*np.arange(z0, low - 1e-9, -0.01)]
    if hits and clear_z is None:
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
            for carry, drop, way in _carries(arm, Bi, m, t, G, grasp, z, start, side):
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
                        break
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
    if shown:
        shown["meets_all"] = [list(k) for k in seen]
    return shown or f"no way from the pick to the place at a clear height of {z0:.3f} m, nor lower down to {low:.3f} m"


def _go(rows: list, qs: list, speed: np.ndarray, grip: float | None = None) -> None:
    t0, g0 = rows[-1][0], rows[-1][-1]
    qs, n = np.asarray(qs, float), len(qs) - 1
    k = math.ceil(max(MIN_S, (np.abs(np.diff(qs, axis=0)) / speed).max() * n * math.pi / 2) / ROW_S - 1e-9)
    for i in range(1, k + 1):
        u = (1 - math.cos(math.pi * i / k)) / 2 * n
        j = min(int(u), n - 1)
        rows.append([t0 + ROW_S * i, *(qs[j] + (qs[j + 1] - qs[j]) * (u - j)), g0 if grip is None else g0 + (grip - g0) * u / n])


def _grip(rows: list, grip: float) -> float:
    t0, *q, g0 = rows[-1]
    k = round(GRIP_S / ROW_S)
    rows.extend([t0 + ROW_S * i, *q, g0 + (grip - g0) * i / k] for i in range(1, k + 1))
    rows.append([t0 + GRIP_S + DWELL_S, *q, grip])
    return t0 + GRIP_S


def plan(arm: dict, base, moves: list, clear_z: float | None = None, hits=None) -> dict:
    B = np.asarray(base, float)
    Bi, speed = np.linalg.inv(B), 0.999 * arm["speed"]
    rows, holds, done, problems = [[0.0, *arm["home"], arm["open"]]], [], [], []
    arm = {"pad": 0.0, **arm}

    def reach(q, grip, m, turns=()):
        way, met, how = _transit(arm, B, hits, rows[-1][1:-1], q, grip, m, turns)
        for qa, qb in zip(way, way[1:], strict=False):
            _go(rows, [qa, qb], speed, grip)
        return met, how

    def turned(got):
        first = [q[0] for qs in (got["down"], got["drop"], *(qs for name, qs in got["carry"] if name != "hold")) for q in qs]
        return [k for k in (-2 * math.pi, 2 * math.pi) if arm["lower"][0] <= min(first) + k and max(first) + k <= arm["upper"][0]]

    for n, m in enumerate(moves):
        got = _move(arm, Bi, m, rows[-1][1:-1], clear_z, hits)
        if isinstance(got, str):
            problems.append(f"{m['item']}: {got}")
            continue
        width, t_start, (x, y, z_to), t_at = min(m["size_m"][:-1]), rows[-1][0], m["to"], None
        wide = grip_value(arm, width + 0.02)
        met, how = reach(got["down"][0], wide, m, turned(got) if hits else ())
        off = rows[-1][1] - got["down"][0][0]
        if abs(off) > 1e-9:
            got = {**got, **{k: [[q[0] + off, *q[1:]] for q in got[k]] for k in ("down", "drop")},
                   "carry": [(name, qs if name == "hold" else [[q[0] + off, *q[1:]] for q in qs]) for name, qs in got["carry"]]}
        _go(rows, got["down"], speed)
        t0 = _grip(rows, grip_value(arm, width))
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
        holds.append({"item": m["item"], "link": arm["holds"], "t0": round(t0, 6), "t1": round(t1, 6),
                      "pose": [[1.0, 0.0, 0.0, x], [0.0, 1.0, 0.0, y], [0.0, 0.0, 1.0, z_to], [0.0, 0.0, 0.0, 1.0]]})
        meets = (got["meets"], got["meets_at"]) if got.get("meets") else (met[0][0], "on the way to the item") if met else None
        done.append({"n": n, "item": m["item"], "t_start": round(t_start, 6), "t_end": round(rows[-1][0], 6), "turn_deg": got["turn"],
                     "clear_z": round(got["z"], 6), "path": got["way"], "grip": m.get("grip") or "top", **({"t_at": t_at} if t_at else {}),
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


def urdf(robot: dict, folder: str) -> str:
    k = robot["kinematics"]
    meshes, joints = {**(k.get("meshes") or {}), **((k.get("tool") or {}).get("meshes") or {})}, _joints(k)

    def n(v):
        return " ".join(f"{x:.9g}" for x in v)

    def origin(o):
        return f'<origin xyz="{n(o.get("xyz") or [0, 0, 0])}" rpy="{n(o.get("rpy") or [0, 0, 0])}"/>'

    out = ['<?xml version="1.0"?>',
           "<!-- Written from the kinematics in robot.json. Every link has the same small placeholder inertia, not the maker's. -->",
           f'<robot name="{robot.get("id") or "arm"}">']
    for link in [k["base"], *(j["child"] for j in joints)]:
        out.append(f'  <link name="{link}">\n    <inertial><mass value="0.1"/>'
                   '<inertia ixx="1e-4" ixy="0" ixz="0" iyy="1e-4" iyz="0" izz="1e-4"/></inertial>')
        if link in meshes:
            m = meshes[link]
            file = html.escape("/".join(x for x in (folder.replace("\\", "/").rstrip("/"), m["file"]) if x))
            scale = f' scale="{n(m["scale"])}"' if m.get("scale") else ""
            out.append(f'    <visual>{origin(m)}<geometry><mesh filename="{file}"{scale}/></geometry></visual>')
        out.append("  </link>")
    for j in joints:
        out.append(f'  <joint name="{j["name"]}" type="{j["type"]}">\n'
                   f'    <parent link="{j["parent"]}"/><child link="{j["child"]}"/>{origin(j)}')
        if j["type"] != "fixed":
            limit = "".join(f' {key}="{j[key]:.9g}"' for key in ("lower", "upper", "effort", "velocity") if j.get(key) is not None)
            mimic = j.get("mimic")
            out.append(f'    <axis xyz="{n(j.get("axis") or [0, 0, 1])}"/><limit{limit}/>' + (
                f'<mimic joint="{mimic["joint"]}" multiplier="{mimic.get("multiplier", 1):.9g}" offset="{mimic.get("offset", 0):.9g}"/>'
                if mimic else ""))
        out.append("  </joint>")
    return "\n".join([*out, "</robot>"]) + "\n"
