from __future__ import annotations

import hashlib
import copy
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import aflow as AF
import arm as ARM
import change_requests as REQ
import keep as KEEP
import motion as MOTION
import run_interview as RI

MOVE_S, CARRY_S, FACES, GRID, SLABS, MEET_M = 2.0, 3.0, 8000, 0.003, 8, 0.005
LONG_S = 20.0
STEP_M, STEP_RAD = 0.005, 0.05
SEAT_M = 0.0005
TIP_M = 0.010  # how far behind the tips of its fingers a gripper holds, when nobody says where
ROLL_M = 0.001  # an item stands on the axis of the spindle it turns with when it is no farther from it
TOOL_GAP_M = 0.002  # an arm and its gripper that come no nearer than this, as drawn, do not touch
SIM = Path(__file__).resolve().parents[1] / "3_sim"
I4 = [[float(i == j) for j in range(4)] for i in range(4)]
MESH = "import sys; sys.path.insert(0, sys.argv[1]); import system; from pathlib import Path; sys.exit(system.item_mesh(Path(sys.argv[2]), Path(sys.argv[3])))"


def box_of(md: Path, up: str) -> list | None:
    try:
        inv = RI.read_json(next((md / "work" / "inventory").rglob("inventory.json")))
    except (StopIteration, OSError, ValueError):
        return None
    R, lo, hi = AF.UP.get(up, AF.UP["+Z"]), None, None
    for o in inv.get("occurrences") or []:
        b = o.get("bbox_world_m")
        if o.get("parent_id") is not None or not b:
            continue
        mn, mx = (b.get("min"), b.get("max")) if isinstance(b, dict) else (b[:3], b[3:])
        corners = [[sum(R[i][k] * (mn[k] if (n >> k) & 1 == 0 else mx[k]) for k in range(3)) for i in range(3)] for n in range(8)]
        cl, ch = [min(c[i] for c in corners) for i in range(3)], [max(c[i] for c in corners) for i in range(3)]
        lo = cl if lo is None else [min(lo[i], cl[i]) for i in range(3)]
        hi = ch if hi is None else [max(hi[i], ch[i]) for i in range(3)]
    return [lo, hi] if lo else None


def urdf_meshes(pkg: Path, tag: str) -> dict:
    out = {}
    for urdf in sorted(pkg.glob("*.urdf")):
        for link, body in re.findall(r'<link name="([^"]+)">(.*?)</link>', urdf.read_text(encoding="utf-8"), re.S):
            out.setdefault(link, []).extend(re.findall(rf'<{tag}>.*?<mesh filename="([^"]+)"', body, re.S))
    return out


def package_box(pkg: Path, report: dict) -> list | None:
    import numpy as np
    import trimesh
    seen, lo, hi = urdf_meshes(pkg, "visual"), None, None
    pieces = urdf_meshes(pkg, "collision")
    for link in seen.keys() | pieces.keys():
        o = ((report.get("bodies") or {}).get(link) or {}).get("frame_origin_world_m")
        if o is None:
            continue
        for f in seen.get(link) or pieces.get(link) or []:
            try:
                b = np.asarray(trimesh.load(pkg / f, force="mesh").bounds, float) + np.asarray(o, float)
            except Exception:  # noqa: BLE001
                continue
            lo, hi = (b[0], b[1]) if lo is None else (np.minimum(lo, b[0]), np.maximum(hi, b[1]))
    return [lo.round(6).tolist(), hi.round(6).tolist()] if lo is not None else None


def pose(place: dict, box: list | None, size: list | None = None) -> list:
    a = math.radians(place.get("yaw_deg") or 0)
    c, s = math.cos(a), math.sin(a)
    if box and size:
        dx, dy = (box[0][0] + box[1][0]) / 2 - place["x"], (box[0][1] + box[1][1]) / 2 - place["y"]
        w, h = (abs(c) * size[0] + abs(s) * size[1]) / 2, (abs(s) * size[0] + abs(c) * size[1]) / 2
        if (abs(c * dx + s * dy) <= size[0] / 2 and abs(c * dy - s * dx) <= size[1] / 2) or all(  # or a line reaches far out of a module that stands there
                box[0][i] <= place[k] - r + 0.005 and box[1][i] >= place[k] + r - 0.005 for i, (k, r) in enumerate((("x", w), ("y", h)))):
            return [row[:] for row in I4]
    cx, cy, z0 = ((box[0][0] + box[1][0]) / 2, (box[0][1] + box[1][1]) / 2, box[0][2]) if box else (0.0, 0.0, 0.0)
    return [[c, -s, 0.0, place["x"] - (c * cx - s * cy)], [s, c, 0.0, place["y"] - (s * cx + c * cy)],
            [0.0, 0.0, 1.0, -z0], [0.0, 0.0, 0.0, 1.0]]


def moved(place: dict, drawn: dict | None, box: list | None, size: list | None = None) -> list:
    if not drawn or "x" not in drawn or pose(drawn, box, size) != I4:
        return pose(place, box, size)
    a = math.radians((place.get("yaw_deg") or 0) - (drawn.get("yaw_deg") or 0))
    c, s = math.cos(a), math.sin(a)
    return [[c, -s, 0.0, place["x"] - (c * drawn["x"] - s * drawn["y"])], [s, c, 0.0, place["y"] - (s * drawn["x"] + c * drawn["y"])],
            [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]


def asset_of(c: dict, known: dict) -> dict | None:
    a = c.get("asset")
    if not a:
        return None
    rb, at = known.get(a["robot"]) or {}, a["at"]
    w = math.radians(at.get("yaw_deg") or 0)
    files = rb.get("files") or {}
    base = ARM.base_pose(at) if at.get("roll_deg") else [[math.cos(w), -math.sin(w), 0.0, at["x"]], [math.sin(w), math.cos(w), 0.0, at["y"]],
                                                     [0.0, 0.0, 1.0, at.get("z") or 0.0], [0.0, 0.0, 0.0, 1.0]]
    g = known.get(a.get("gripper")) or {}
    return {"robot": a["robot"], "name": rb.get("name") or a["robot"],
            "pose": base, **({"gripper": a["gripper"]} if a.get("gripper") else {}),
            "reach_m": (rb.get("reach_mm") or 0) / 1000 or None, "tool": g.get("name") or ((rb.get("tools") or [{}])[0]).get("name"),
            "usd": files.get("usd"), "urdf": files.get("urdf"), "cad": files.get("cad"), "kind": rb.get("kind") or "arm",
            **({"at": at, "stops": a.get("stops") or [], "max_speed_mps": rb.get("max_speed_mps"), "max_accel_mps2": rb.get("max_accel_mps2")} if rb.get("kind") == "mobile" else {}),
            **({"on": at["on"]} if at.get("on") else {})}


def maker_files(rid: str, gripper: str | None = None) -> str:
    """The maker's files a robot's kinematics draw from, fetched when they are not here (they are not kept in the repository)."""
    robots = Path(__file__).resolve().parents[1] / "robots"
    sys.path[:0] = [x for x in (str(robots),) if x not in sys.path]
    try:
        import add_robot
        r = RI.read_json(robots / rid / "robot.json")
        return "; ".join([add_robot.fetch(rid), *(add_robot.fetch(g) for g in {gripper or r.get("gripper")} if g)])
    except (ImportError, OSError, ValueError, KeyError, subprocess.CalledProcessError) as e:
        return f"{rid}: the maker's files could not be fetched ({type(e).__name__}: {e}); run python robots/add_robot.py fetch {rid}"


def spot(x: float, y: float, z: float) -> list:
    return [[1.0, 0.0, 0.0, x], [0.0, 1.0, 0.0, y], [0.0, 0.0, 1.0, z], [0.0, 0.0, 0.0, 1.0]]


def arm_page(robot: dict, arm: dict, folder: Path) -> tuple:
    sys.path[:0] = [x for x in (str(SIM / "src"),) if x not in sys.path]
    try:
        import numpy as np
        import trimesh
        from cadtwin.rigid.review import _decimate, _mesh
    except ImportError:
        return None, {}
    import reach as REACH
    k, zero, boxes = robot["kinematics"], {arm["base"]: np.eye(4)}, {}
    tool, fixed, flange = (k.get("tool") or {}).get("meshes") or {}, REACH.unboxed(arm), k["flange"]

    def at(link):
        if link not in zero:
            zero[link] = at(arm["by_child"][link]["parent"]) @ arm["by_child"][link]["origin"]
        return zero[link]

    bodies = []
    for link, m in {**(k.get("meshes") or {}), **tool}.items():
        if not (folder / m["file"]).is_file():
            continue
        V, F = ARM.link_mesh(folder, m)
        if link not in fixed:
            S = np.vstack([V, trimesh.sample.sample_surface(trimesh.Trimesh(V, F, process=False), 20000, seed=0)[0]])
            k = int(np.argmax(np.ptp(S, axis=0)))
            cuts = np.linspace(S[:, k].min(), S[:, k].max(), SLABS + 1)
            parts = [S[(S[:, k] >= a) & (S[:, k] <= b)] for a, b in zip(cuts[:-1], cuts[1:], strict=True)]
            boxes[link] = [(s.min(axis=0) - 0.001, s.max(axis=0) + 0.001) for s in parts if len(s)]
        V = V @ at(link)[:3, :3].T + at(link)[:3, 3]
        bodies.append({"name": link, "visual": _mesh(*_decimate(V, F, FACES))})
    joints = [{"name": j["name"], "type": j["type"], "parent": j["parent"], "child": link,
               "axis": (at(link)[:3, :3] @ j["axis"]).round(9).tolist(), "origin": at(link)[:3, 3].round(9).tolist(),
               "lower": j.get("lower"), "upper": j.get("upper"), **({"mimic": j["mimic"]} if j.get("mimic") else {})}
              for link, j in arm["by_child"].items()]
    return ({"bodies": bodies, "joints": joints, "flange": at(flange).round(9).tolist()} if bodies else None), boxes


def kept_page(robot: dict, model: dict, folder: Path) -> tuple:
    import reach as REACH
    files = [folder / x["file"] for part in (robot["kinematics"], robot["kinematics"].get("tool") or {}) for m in (part.get("meshes") or {}).values() for x in ARM.mesh_rows(m)]
    return KEEP.kept("arm_page", (Path(__file__), Path(ARM.__file__), Path(REACH.__file__), SIM / "src" / "cadtwin" / "rigid" / "review.py"), (robot, *files),
                     lambda: arm_page(robot, model, folder), lambda got: got[0] is not None)


def arm_pages(p: Path, d: dict) -> None:
    """The arms of a design for the CAD page, which shows them, and the grippers of the person's own on their flanges, before the system is made."""
    import run as FLOW
    if (p / "system" / "scene.json").exists():
        return
    own = FLOW.concept_tool().tools_of(d)
    for m in d.get("modules") or []:
        a = m.get("asset") or {}
        file = FLOW.ROBOTS / str(a.get("robot")) / "robot.json"
        if not isinstance(a.get("at"), dict) or a["at"].get("on") or not file.is_file():
            continue
        robot = ARM.robot_of(FLOW.ROBOTS, a)
        if not robot.get("kinematics") or robot.get("kind") == "mobile":
            continue
        if a.get("gripper") in own:
            robot = {**robot, "kinematics": {k: v for k, v in robot["kinematics"].items() if k != "tool"}, "tools": []}
        k = robot["kinematics"]
        if not all((file.parent / y["file"]).is_file() for x in (k, k.get("tool") or {}) for v in (x.get("meshes") or {}).values() for y in ARM.mesh_rows(v)):
            print(maker_files(a["robot"], None if a.get("gripper") in own else a.get("gripper")))
        page = kept_page(robot, ARM.load(robot), file.parent)[0]
        if page:
            f = p / "system" / "arm" / f"{m['id']}_review_data.js"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(f"window.CADTWIN_REVIEW = {json.dumps({**page, 'pose': ARM.base_pose(a['at'])})};\n", encoding="utf-8")


tool_parts = ARM.tool_parts  # what a design fixes to a robot's tool (arm.py)


def tool_words(d: dict, mid: str) -> str:
    """Added to the words of an arm that finds no motion: a made component of its module that is fixed to the tool
    (gripper, finger, tool in its kind, role or name) but states no `tool_part`, so that the tools cannot use it."""
    if tool_parts(d, mid):
        return ""
    lost = [f"{c.get('id')} {c.get('name')}" for m in d.get("modules") or [] if m.get("id") == mid for c in m.get("components") or []
            if c.get("source") == "make" and any(w in f"{c.get('kind')} {c.get('role')} {c.get('name')}".lower() for w in ("gripper", "finger", "tool"))]
    return (f". The design draws {', '.join(lost)} for the tool of {mid} but states no `tool_part` for it (pad_offset_mm, pads, below_grasp_mm, "
            "boxes in the frame of the finger link): the planner and the simulator take the maker's tool until it does") if lost else ""


def tool_ghosts(p: Path, row: dict, report: dict, d: dict) -> dict:
    """{body: (origin, hulls)} of the collision pieces in the package of module `row` that are parts the design fixes to
    the tool of its arm: drawn in the module's CAD, they would stand in the way of the tool that carries them."""
    import numpy as np
    import reach as REACH
    boxes = [(np.array(b["lo_mm"], float) / 1000, np.array(b["hi_mm"], float) / 1000) for b in (tool_parts(d, row["id"]) or {}).get("boxes") or []]
    if not row.get("package"):
        return {}
    pkg, out = p / row["package"], {}
    named = drawn_tool_parts(pkg, d, row["id"])
    if not boxes and not named:
        return {}
    for body, files in urdf_meshes(pkg, "collision").items():
        o = ((report.get("bodies") or {}).get(body) or {}).get("frame_origin_world_m")
        if o is None:
            continue
        mine = named.get(body)
        got = ([h for f, part in zip(files, mine, strict=True) if part and (h := hull(pkg, f))] if mine is not None
               else REACH.tool_pieces([hull(pkg, f) for f in files], boxes) if boxes else [])
        if got:
            out[body] = (np.asarray(o, float), got)
    return out


def drawn_tool_parts(pkg: Path, d: dict, mid: str) -> dict:
    """{body: [whether each collision piece of the body, in the URDF's order, is a CAD part of a component that the design
    fixes to the tool]}, for a package whose pieces are one convex hull per CAD part (`convex_hull_per_leaf`, the parts
    in the order of grouping.json) and whose CAD record (work/trace.json next to the result) names each part's component;
    a body made only of such parts, whatever its pieces. A body left out: its pieces cannot be told apart this way, and the
    sizes decide (`reach.tool_pieces`)."""
    comps = {c.get("id") for m in d.get("modules") or [] if m.get("id") == mid for c in m.get("components") or [] if c.get("tool_part")}
    try:
        report = RI.read_json(pkg / "report.json")
        groups = RI.read_json(pkg / "grouping.json").get("bodies") or []
        trace = RI.read_json(pkg.parents[1] / "work" / "trace.json")
    except (OSError, ValueError):
        return {}
    of = {str(x.get("name")): x.get("component") for x in trace.get("parts") or [] if isinstance(x, dict)}
    meshes, out = urdf_meshes(pkg, "collision"), {}
    for g in groups:
        body, parts = g.get("name"), [str(x).split("/", 1)[-1] for x in g.get("parts") or []]
        b, n = (report.get("bodies") or {}).get(body) or {}, len(meshes.get(body) or [])
        if not (comps and parts and n and all(x in of for x in parts)):
            continue
        if all(of[x] in comps for x in parts):
            out[body] = [True] * n
        elif b.get("collision_method") == "convex_hull_per_leaf" and n == len(parts):
            out[body] = [of[x] in comps for x in parts]
    return out


def tool_boxes(robot: dict, boxes: dict) -> list:
    k = robot.get("kinematics") or {}
    usd = (k.get("usd") or {}).get("links") or {}
    return [[lo.tolist(), hi.tolist()] for j in (k.get("tool") or {}).get("joints") or [] if j.get("child") in usd and usd[j["child"]] is None
            for lo, hi in boxes.get(j["child"]) or []]


def solid(file: Path, pose: list, report: dict, packaged: bool = True) -> dict | None:
    import base64

    import numpy as np
    import trimesh
    try:
        text = file.read_text(encoding="utf-8")
        data = json.loads(text[text.index("{"):].rstrip().rstrip(";"))
    except (OSError, ValueError):
        return None
    bodies = {}
    for b in data.get("bodies") or []:
        v = b.get("visual")
        if not v or not v.get("n") or b.get("flexible"):  # a part that bends is no solid
            continue
        V = np.frombuffer(base64.b64decode(v["p"]), "<f4").reshape(-1, 3).astype(float)
        F = np.frombuffer(base64.b64decode(v["i"]), "<u2" if v["it"] == "u16" else "<u4").reshape(-1, 3).astype(np.int64)
        mesh = trimesh.Trimesh(V, F, process=False)
        more = trimesh.sample.sample_surface(mesh, int(min(80000, max(100, mesh.area / GRID ** 2))), seed=0)[0]
        bodies[b["name"]] = {"points": np.vstack([V, more]), "faces": V[F], "support": b.get("support")}
    joints = {j["name"]: j for j in report.get("joints") or [] if isinstance(j, dict)} or {
        j["name"]: {"type": j["type"], "limits": {"lower": j.get("lower"), "upper": j.get("upper")}, "home": 0.0} for j in data.get("joints") or []}
    if not packaged and not any(j.get("type") in ("revolute", "prismatic", "continuous") for j in joints.values()):
        return None
    drawn = {j["child"]: {**j, **({"mimic": joints[j["name"]]["mimic"]} if (joints.get(j["name"]) or {}).get("mimic") and not j.get("mimic") else {})}
             for j in data.get("joints") or []}
    effort = {j["child"]: ((j.get("limits") or {}).get("effort"), "N" if j.get("type") == "prismatic" else "N m")
              for j in report.get("joints") or [] if isinstance(j, dict) and j.get("child")}

    def depth(name, n=0):
        up = (drawn.get(name) or {}).get("parent") or (bodies.get(name) or {}).get("support")
        return depth(up, n + 1) if up and n < 64 else n
    bodies = {name: bodies[name] for name in sorted(bodies, key=depth)}  # of two that hold an item alike, the one the other rides on comes first
    return {"pose": np.asarray(pose, float), "bodies": bodies, "joints": drawn, "effort": effort,
            "home": {n: j.get("home") or 0.0 for n, j in joints.items()}, "zero": dict.fromkeys(joints, 0.0)} if bodies else None


def item_mesh(step: Path, out: Path) -> int:
    import numpy as np
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    sys.path[:0] = [x for x in (str(SIM / "src"),) if x not in sys.path]
    from cadtwin.rigid.geometry import _faces_arrays
    from cadtwin.rigid.review import _decimate, _mesh
    reader = STEPControl_Reader()
    if reader.ReadFile(str(step)) != IFSelect_RetDone or not reader.TransferRoots():
        return 1
    shape = reader.OneShape()
    BRepMesh_IncrementalMesh(shape, 0.1, False, 0.35, True).Perform()
    V, F, _ = _faces_arrays(shape)
    if not len(F):
        return 1
    V = V / 1000
    V -= [(V[:, 0].min() + V[:, 0].max()) / 2, (V[:, 1].min() + V[:, 1].max()) / 2, V[:, 2].min()]
    page = {"bodies": [{"name": step.stem, "visual": _mesh(*_decimate(V, F, FACES))}], "joints": [],
            "size_mm": [round(float(v) * 1000, 2) for v in np.ptp(V, axis=0)]}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"window.CADTWIN_REVIEW = {json.dumps(page)};\n", encoding="utf-8")
    return 0


def drawings(p: Path, kinds: dict, rel) -> dict:
    out = {}
    for x in kinds.values():
        src, dst = p / str(x.get("file") or "-"), p / "system" / "items" / f"{x['id']}_review_data.js"
        if src.suffix.lower() not in (".step", ".stp") or not src.is_file() or p.resolve() not in src.resolve().parents:
            continue
        if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime:
            try:
                subprocess.run([str(RI.PY), "-I", "-c", MESH, str(Path(__file__).resolve().parent), str(src), str(dst)], env=RI.clean_env(),
                               capture_output=True, timeout=180, stdin=subprocess.DEVNULL)
            except (OSError, subprocess.TimeoutExpired):
                continue
        if dst.exists():
            out[x["id"]] = rel(p, dst)
    return out


def drawn_items(p: Path, rows: list, mods: dict, items: list, kinds: dict, drawn: dict, rel) -> None:
    """A loose part of a module's CAD that stands where an item of the batch starts is that item, drawn a second time: it is taken out of the module,
    and what holds one item only gives its kind the drawn shape. {part: [items]} stays with the module (`as_items`)."""
    import base64

    import numpy as np
    for r in rows:
        mod, loose = mods.get(r["id"]), {}
        for name in r["detachable"] if mod else []:
            b, F = mod["bodies"].get(name), frames(mod, mod["zero"]).get(name)
            if b is None:
                continue
            P = b["points"] @ F[:3, :3].T + F[:3, 3]
            mid = {i["id"]: (np.asarray(i["pose"], float) @ [0, 0, kinds[i["type"]]["size_mm"][-1] / 2000, 1])[:3] for i in items}
            if here := [k for k, c in mid.items() if (c >= P.min(axis=0)).all() and (c <= P.max(axis=0)).all()]:
                loose[name] = here
        if not loose:
            continue
        text = (p / r["review_data"]).read_text(encoding="utf-8")
        shapes = {b["name"]: b.get("visual") for b in json.loads(text[text.index("{"):].rstrip().rstrip(";")).get("bodies") or []}
        for name, here in loose.items():
            it, v = next(i for i in items if i["id"] == here[0]), shapes.get(name)
            if len(here) == 1 and v and it["type"] not in drawn:
                M = np.linalg.inv(np.asarray(it["pose"], float)) @ frames(mod, mod["zero"])[name]
                V = np.frombuffer(base64.b64decode(v["p"]), "<f4").reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
                page = {"bodies": [{"name": name, "visual": {**v, "p": base64.b64encode(V.astype("<f4").tobytes()).decode()}}], "joints": []}
                dst = p / "system" / "items" / f"{it['type']}_review_data.js"
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(f"window.CADTWIN_REVIEW = {json.dumps(page)};\n", encoding="utf-8")
                drawn[it["type"]] = rel(p, dst)
        for name in loose:
            del mod["bodies"][name]
            mod["joints"].pop(name, None)
        r["as_items"] = loose


def tied(rows: list, mods: dict, traces: dict, items: list) -> None:
    """What the CAD record says is fastened to an item and travels with it is no obstacle that stays: it is taken out of the module for the checks,
    and the views move it with the item (`goes_with`: {body: item})."""
    at = {i["seat"]: i["id"] for i in items}
    for r in rows:
        mod, go = mods.get(r["id"]), {}
        for x in (traces.get(r["id"]) or {}).get("parts") or []:
            if mod and isinstance(x, dict) and x.get("goes_with") in at:
                go.update({b: at[x["goes_with"]] for b in ("with_" + re.sub(r"\W", "_", x["goes_with"]), x.get("name")) if b in mod["bodies"]})
        for b in go:
            del mod["bodies"][b]
            mod["joints"].pop(b, None)
        if go:
            r["goes_with"] = go


def item_sizes(p: Path, d: dict, rows: list, kinds: dict, drawn: dict, C) -> list[dict]:
    """Is what is drawn of an item of the size the design gives it? All checks take the size of the design, so a drawing of another size is not
    shown: it is taken out of `drawn`. A module's CAD may leave a cap or a label off the item, so there only a side twice as long or half counts."""
    import base64

    import numpy as np
    out = []
    for i, page in list(drawn.items()):
        text = (p / page).read_text(encoding="utf-8")
        v = json.loads(text[text.index("{"):].rstrip().rstrip(";"))["bodies"][0]["visual"]
        box = [round(float(a) * 1000, 1) for a in np.ptp(np.frombuffer(base64.b64decode(v["p"]), "<f4").reshape(-1, 3), axis=0)]
        mid = None if kinds[i].get("file") else next((r["id"] for r in rows if any(k.split(".")[0] == i for ks in (r.get("as_items") or {}).values() for k in ks)), None)
        wrong = C.drawn_size(kinds[i], box)
        if wrong and mid and all(0.5 < a / b < 2 for a, b in zip(sorted(box), C.size_of(kinds[i]))):
            wrong = None
        if wrong:
            del drawn[i]
        out.append({"check": "item_size", "status": "fail" if wrong else "pass", "modules": [mid] if mid else [], "level": "kinematic",
                    "reason": f"{wrong}{f' ({mid} draws it)' if mid else ''}; the replay shows the item in the size of the design" if wrong else
                    f"{i} is drawn in the size of the design", "scope": "static", "checked": 1, "select": {"item": i} if wrong else None, "at_m": None})
    return out


def frames(mod: dict, values: dict) -> dict:
    """Where every body stands. What did not move since the last look is the same array again: nobody writes into it."""
    import numpy as np
    q, T, still, one = {**mod["home"], **values}, {}, mod.setdefault("still", {}), mod.setdefault("one", np.eye(4))

    def at(name, depth=0):
        if name not in T:
            j, up = mod["joints"].get(name), (mod["bodies"].get(name) or {}).get("support")
            T[name] = one
            if j and depth < 64:
                k = j.get("mimic")
                x = q.get(k["joint"], 0.0) * k.get("multiplier", 1) + k.get("offset", 0) if k else q.get(j["name"], 0.0)
                on, was = at(j["parent"], depth + 1), still.get(name)
                if not was or was[0] is not j or was[1] != x or was[2] is not on:
                    o, a = np.asarray(j.get("origin") or [0, 0, 0], float), np.asarray(j.get("axis") or [0, 0, 1], float)
                    M = ARM._motion(a, j["type"], x) if j["type"] in ("revolute", "continuous", "prismatic") else np.eye(4)
                    M[:3, 3] += o - M[:3, :3] @ o
                    was = still[name] = j, x, on, on @ M
                T[name] = was[3]
            elif up in mod["bodies"] and depth < 64:
                T[name] = at(up, depth + 1)
        return T[name]

    base, stands = floor_of(mod, q) @ mod["pose"] if mod.get("floor") else mod["pose"], mod.setdefault("stands", {})
    for name in mod["bodies"]:
        t, was = at(name), stands.get(name)
        if not was or was[0] is not base or was[1] is not t:
            stands[name] = base, t, base @ t
    return {name: stands[name][2] for name in mod["bodies"]}


def floor_of(mod: dict, values: dict):
    import numpy as np
    F = np.eye(4)
    if not mod.get("floor"):
        return F
    cx, cy = mod["floor"]["centre"]
    a = float(values.get("floor_yaw") or 0.0)
    F[:2, :2] = [[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]]
    F[:2, 3] = np.array([cx, cy]) - F[:2, :2] @ np.array([cx, cy]) + [float(values.get("floor_x") or 0.0), float(values.get("floor_y") or 0.0)]
    return F


def things(d: dict, C) -> tuple:
    spots, out, pose = C.seats(d), [], {}
    for sid, s in spots.items():
        if not s["holds"]:
            continue
        if s["on"] is None:
            P = spot(s["x"], s["y"], s["z"])
        else:
            P = [row[:] for row in pose[s["on"]]]
            for i in range(3):
                P[i][3] += s["at_mm"][i] / 1000
        pose[s["holds"]] = P
        out.append({"id": s["holds"], "type": s["item"], "seat": sid, "pose": P, **({"on": s["on"]} if s["on"] else {})})
    return spots, out


def seat_bodies(mods: dict, spots: dict, kinds: dict, reports: dict | None = None) -> dict:
    """What each seat is on: the body that touches the item, one under it before one that is only around it or in its bore (`holds`), one of the
    seat's own module before another; a body that is under the item without touching it only when none touches it. A body that touches an item only
    beside or in it holds nothing but a roll: any other item hangs on what brought it there. So does an item at a seat where the model has nothing
    touch it but what closes on it (`met`): what is only near it does not carry it."""
    import numpy as np
    out, drawn = {}, {}
    hung = {(mid, s["id"]) for mid, r in (reports or {}).items() for s in r.get("seats") or []
            if not s.get("touching") and any(abs(m["depth_m"]) <= MEET_M for m in s.get("met") or [])}
    for sid, s in spots.items():
        if s["on"] is not None:
            out[sid] = {"item": s["on"]}
            continue
        kind = kinds.get(s.get("item"))
        if not mods.get(s["module"]) or not kind:
            continue
        size, best = [v / 1000 for v in kind["size_mm"]], None
        half, T = max(size[:-1]) / 2, np.array(spot(s["x"], s["y"], s["z"]))
        roll = bool(kind.get("round")) or len(size) == 3 and min(abs(size[k] - size[2]) for k in (0, 1)) <= ROLL_M
        for mid in mods:
            if mid not in drawn:
                drawn[mid] = {name: mods[mid]["bodies"][name]["points"] @ M[:3, :3].T + M[:3, 3] for name, M in frames(mods[mid], mods[mid]["zero"]).items()}
            for name, P in drawn[mid].items():
                P = P[np.abs(P - T[:3, 3]).max(axis=1) < max(size) + 0.010]
                if not len(P):
                    continue
                d, g = P - T[:3, 3], gaps(P, T, size, kind.get("round"))
                r = np.hypot(d[:, 0], d[:, 1])
                near = (r < half) & (d[:, 2] > -0.010) & (d[:, 2] < 0.005)
                n, touch = int(near.sum()), bool(g.min() <= MEET_M)
                key = (touch, n > 0, mid == s["module"], n, int((g < 0.002).sum()))
                if (n or touch and roll) and (s["module"], sid) not in hung and (best is None or key > best[0]):
                    best = (key, name, bool((near & (r < half - 0.002) & (d[:, 2] < 0.001)).any()), mid)
        if best:
            out[sid] = {"module": best[3], "body": best[1], **({} if best[2] else {"holds": True})}
    return out


def stations(rows: list, on: dict, mods: dict, joints: dict, plays: dict) -> dict:
    """Seats between which a module takes items by moving the very body both are on (a turntable, a belt with pockets): they stay where they are, and
    what stands at them rides on that body. {seat: (module, body)}"""
    out = {}
    for r in rows:
        who, a, b = r["by"], on.get(r["from"]) or {}, on.get(r["to"]) or {}
        if r["kind"] == "act" or who not in mods or not a.get("body") or (a.get("module"), a["body"]) != (who, b.get("body")) or b.get("module") != who:
            continue
        moved, name = {joint_of(joints.get(who) or {}, m) for m in r["motions"] or []} | {s.get("joint") for s in plays.get(who) or []
                                                                                         if s.get("operation") == r["operation"]}, a["body"]
        for _ in range(64):
            j = mods[who]["joints"].get(name)
            if j and j.get("name") in moved:
                out[r["from"]] = out[r["to"]] = (who, a["body"])
            name = j["parent"] if j else (mods[who]["bodies"].get(name) or {}).get("support")
            if name is None or r["from"] in out:
                break
    return out


def rolls(mods: dict, spots: dict, kinds: dict, on: dict) -> dict:
    """Items the concept gives as a lying box with a square section, without a word on `round`, that stand on a body turning about their own middle
    line: a roll on its spindle. {item: {"axis", "module", "body"}}"""
    import numpy as np
    out = {}
    for sid, b in on.items():
        s, mod = spots[sid], mods.get(b.get("module"))
        kind = kinds.get(s.get("item")) or {}
        if not mod or kind.get("shape") != "box" or kind.get("round") is not None or kind["id"] in out:
            continue
        size, F, name = [v / 1000 for v in kind["size_mm"]], frames(mod, mod["zero"]), b["body"]
        mid = np.array([s["x"], s["y"], s["z"] + size[2] / 2])
        for _ in range(64):
            if name not in mod["bodies"]:
                break
            j = mod["joints"].get(name)
            up = j["parent"] if j else mod["bodies"][name].get("support")
            if j and j["type"] in ("revolute", "continuous"):
                T = F.get(up, mod["pose"])
                a, d = T[:3, :3] @ np.asarray(j.get("axis") or [0, 0, 1], float), mid - (T @ [*(j.get("origin") or [0, 0, 0]), 1.0])[:3]
                k = next((k for k in (0, 1) if abs(a[k]) > 0.9999 * np.linalg.norm(a)), None)
                if k is not None and abs(size[1 - k] - size[2]) <= ROLL_M and np.linalg.norm(np.delete(d, k)) <= ROLL_M:
                    out[kind["id"]] = {"axis": "xy"[k], "module": b["module"], "body": b["body"]}
                    break
            name = up
    return out


def row_at(steps: list, t: float) -> dict | None:
    return next((s for s in steps if s["start_s"] - 1e-6 <= t <= s["start_s"] + s["seconds"] + 1e-6), None)


def set_downs(carries: list, steps: list) -> list:
    out = []
    for c in carries:
        if c["t1"] is None or not c["pose"] or (c["by"].get("arm") and not c["by"].get("suction")):
            continue
        r = row_at(steps, c["t1"]) or next((s for s in steps if s["n"] == c["row"]), None)
        if r and not any(d is not c and d["item"] == c["item"] and c["t1"] - 1e-6 <= d["t0"] < r["start_s"] + r["seconds"] - 1e-6 for d in carries):
            out.append({"row": r["n"], "item": c["item"], "t": round(r["start_s"] + r["seconds"], 3), "pose": c["pose"]})
    return out


def pressed(step: dict, move: dict) -> bool:
    """A joint without a drive that something in the scene has to press. The operator's hand is not in the scene: what it moves is moved."""
    return bool(move.get("passive")) and not (step.get("kind") == "act" and step.get("by") == "operator")


def no_contact(checks: list) -> list:
    seen = {}
    for c in checks:
        s = c.get("select") or {}
        if c.get("works_on") and s.get("module") and s.get("body") and s.get("item"):
            seen.setdefault((s["module"], s["body"], s["item"]), {"module": s["module"], "body": s["body"], "item": s["item"]})
    return list(seen.values())


STOPS = "it stops on the item and pushes it with at most that; whether that holds is judged in Isaac Sim"
ENTERS = "it takes this item and reaches into it there: the item's simple shape has no opening for it, so the two do not touch in Isaac Sim"


def reaching_in(steps: list, carries: list, checks: list) -> list:
    """A body that reaches into the item it also carries (a hook, a bayonet tip) goes into an opening the item's simple shape does not have."""
    by = {(c["by"].get("module"), c["by"].get("body"), c["item"]) for c in carries}
    seen, reasons = {}, {c["id"]: c for c in checks}
    for s in steps:
        for x in s.get("presses") or []:
            if (x["module"], x["body"], x["item"]) in by:
                seen.setdefault((x["module"], x["body"], x["item"]), {"module": x["module"], "body": x["body"], "item": x["item"], "takes": True})
                c = reasons.get(s.get("check"))
                if c:
                    head, mark, tail = str(c["reason"]).partition(f"{x['body']} presses {x['item']} from ")
                    c["reason"] = head + mark + tail.replace(STOPS, ENTERS, 1)
    return list(seen.values())


def seat_room(p: Path, rows: list, mods: dict, reports: dict, spots: dict, kinds: dict, on: dict) -> tuple[list, int]:
    import numpy as np
    out, looked = [], 0
    for r in rows:
        mod, rep = mods.get(r["id"]), reports.get(r["id"]) or {}
        mine = {k: s for k, s in spots.items() if s["on"] is None and s["module"] == r["id"] and kinds.get(s.get("item"))}
        if not mod or not r.get("package") or not mine:
            continue
        pkg = p / r["package"]
        kept = {x.get("id") for x in rep.get("seats") or [] if isinstance(x, dict)}
        unkept = sorted(k for k in mine if k not in kept)
        if unkept:
            s = mine[unkept[0]]
            out.append({"seat": unkept[0], "module": r["id"], "item": s["item"], "body": None, "unkept": unkept, "at_m": [s["x"], s["y"], s["z"]]})
        pieces, F = urdf_meshes(pkg, "collision"), frames(mod, mod["zero"])
        found, n = KEEP.kept("seat_room", (Path(__file__),), (pkg / "manifest.json", pkg / "report.json", r["id"], mine, {s["item"]: kinds[s["item"]] for s in mine.values()},
                                                              {k: on.get(k) for k in mine}, F),
                             lambda r=r, mine=mine, pkg=pkg, rep=rep, pieces=pieces, F=F: seats_met(r["id"], mine, pkg, rep, pieces, F, kinds, on))
        out += found
        looked += n
    return out, looked


def seats_met(mid: str, mine: dict, pkg: Path, rep: dict, pieces: dict, F: dict, kinds: dict, on: dict) -> tuple[list, int]:
    """The items on the seats of one module against its own collision pieces."""
    import numpy as np
    out, looked = [], 0
    for key, s in mine.items():
        kind = kinds[s["item"]]
        size, ring = [v / 1000 for v in kind["size_mm"]], np.linspace(0, 2 * np.pi, 24, endpoint=False)
        zs = np.linspace(0.0005, size[-1] - 0.0005, int(min(60, max(8, size[-1] / 0.0015))))
        flat = ([(f * size[0] / 2 * np.cos(a), f * size[0] / 2 * np.sin(a)) for f in (1.0, 0.7, 0.35) for a in ring] + [(0.0, 0.0)]
                if kind["shape"] == "cylinder" else [(u * size[0] / 2, v * size[1] / 2) for u in np.linspace(-1, 1, 9) for v in np.linspace(-1, 1, 9)])
        P = np.array([[s["x"] + a, s["y"] + b, s["z"] + z] for z in zs for a, b in flat])
        if kind.get("round"):
            P = P[inside_item(P, np.array([[1, 0, 0, s["x"]], [0, 1, 0, s["y"]], [0, 0, 1, s["z"]], [0, 0, 0, 1.0]]), size, 0.0, kind["round"])]
        c = on.get(key) or {}
        holder, worst = c.get("body") if c.get("holds") and c.get("module") == mid else None, None
        looked += 1
        for body, files in pieces.items():
            o = ((rep.get("bodies") or {}).get(body) or {}).get("frame_origin_world_m")
            if body == holder or body not in F or not files or o is None:
                continue
            L = (P - F[body][:3, 3]) @ F[body][:3, :3] - np.asarray(o, float)
            span = L.min(0), L.max(0)
            for f in files:
                depth = reach_into(L, hull(pkg, f), span)
                if depth is None:
                    continue
                inside = depth > SEAT_M
                if inside.any() and (worst is None or depth.max() > worst[0]):
                    worst = (float(depth.max()), body, float(P[inside][:, 2].min() - s["z"]), float(P[inside][:, 2].max() - s["z"]))
        if worst:
            out.append({"seat": key, "module": mid, "item": s["item"], "body": worst[1], "depth_mm": round(worst[0] * 1000, 2),
                        "from_mm": round(worst[2] * 1000, 1), "to_mm": round(worst[3] * 1000, 1), "at_m": [s["x"], s["y"], s["z"]]})
    return out, looked


def norm(x) -> str:
    return "".join(ch for ch in str(x).lower() if ch.isalnum())


def joint_of(joints: dict, motion: str) -> str | None:
    return next((name for name, j in joints.items() if norm(name) == norm(motion) or any(
        isinstance(e, dict) and e.get("kind") == "document" and norm(e.get("ref")) == norm(motion) for e in j.get("evidence") or [])), None)


def geared(plays: list, joints: dict, trace: dict) -> dict:
    """What moves with another joint in the CAD record and has steps of its own in the model (a screw with its slide): {it: (the other, k, o)}, it
    stands at k times where the other stands + o."""
    ex, out, at, far = trace.get("explain") if isinstance(trace.get("explain"), dict) else {}, {}, {}, {}
    home = {n: float(j.get("home") or 0.0) for n, j in joints.items()}
    leads = {mine: lead for m in ex.get("motions") or [] if isinstance(m, dict) and m.get("with") for lead, mine in [(joint_of(joints, m["with"]), joint_of(joints, m.get("name")))]
             if lead and mine and mine != lead and not joints[mine].get("mimic")}
    for s in plays:
        lead, mine = leads.get(s.get("joint")), s.get("joint")
        if lead in at and abs(at[lead] - home[lead]) > far.get(mine, 1e-9):
            far[mine] = abs(at[lead] - home[lead])
            k = (s["to"] - home[mine]) / (at[lead] - home[lead])
            out[mine] = lead, k, home[mine] - k * home[lead]
        at[mine] = s["to"]
    return out


def seat_poses(joints: dict, trace: dict) -> dict:
    """{seat: {joint: where it stands while the item is there}}, as the record of the CAD says (`fits[].pose`, mm or deg from the drawn pose)."""
    out = {}
    for f in trace.get("fits") or []:
        if isinstance(f, dict) and isinstance(f.get("pose"), dict):
            at = {joint_of(joints, k): v for k, v in f["pose"].items() if isinstance(v, (int, float))}
            out[f.get("seat")] = {j: v * (0.001 if joints[j].get("type") == "prismatic" else math.pi / 180) for j, v in at.items() if j}
    return out


def for_place(op: str, plays: list, first: dict, here: dict, axes: dict) -> tuple[list, str]:
    """The moves the CAD explains for the first place of a row, for another place of it, and what changed: a motion goes as far as the record says
    for this place, and one that only serves the first place changes places with the one of the same kind and direction that only serves this one
    (axes: {joint: (kind, unit axis)})."""
    swap, out, said = {}, [], []
    for j in (j for j in first if first[j] and not here.get(j) and j in axes):
        twin = next((k for k in here if here[k] and not first.get(k) and k in axes and k not in swap and axes[k][0] == axes[j][0] and axes[k][1] @ axes[j][1] > 0.999), None)
        swap |= {j: twin, twin: j} if twin else {}
    for s in plays:
        j, to = s.get("joint"), s.get("to")
        k = swap.get(j, j)
        if first.get(j) and k in here and abs(to - first[j]) < 5e-4 < abs(to - here[k]):
            to = here[k]
        if (k, to) != (j, s.get("to")):
            said += [f"{k} in place of {j}" if k != j else f"{j} to {to:g}"] if s.get("operation") == op else []
            s = {**s, "joint": k, "to": to, "for_seat": True}
        out.append(s)
    return out, ", ".join(dict.fromkeys(said))


def sequence(op: str, plays: list, joints: dict, trace: dict, seconds: float | None = None, gear: dict | None = None) -> list[dict]:
    """The moves of an operation in their order. What starts with another move goes with it (`beside`), and so does what the CAD record moves with it."""
    ex = trace.get("explain") if isinstance(trace.get("explain"), dict) else {}
    kinds, before, named, along = {m.get("name"): m for m in ex.get("motions") or [] if isinstance(m, dict)}, 0, {s.get("joint") for s in plays}, {}
    for m in kinds.values():
        lead, mine = m.get("with") and joint_of(joints, m["with"]), joint_of(joints, m.get("name"))
        if lead and mine and mine != lead and mine not in named and (joints[mine].get("type") or "fixed") != "fixed" and not joints[mine].get("mimic") \
                and len({joints[n].get("type") in ("revolute", "continuous") for n in (lead, mine)}) == 1:  # a slide has its own way when a shaft turns
            along.setdefault(lead, []).append(mine)

    def wait(s):  # what a module waits for between two operations are rows of their own here (the arm, another module, a time the concept states)
        return (s.get("wait_s") or 0.0) if s.get("generated") or s.get("after") is not None and plays[s["after"]].get("operation") == op else 0.0
    out, starts, gear = [], {}, geared(plays, joints, trace) if gear is None else gear
    for s in plays:
        if s.get("operation") != op or s.get("joint") not in joints:
            continue
        lead, *turns = gear.get(s["joint"], (None,))
        when = ("at", s["start_s"]) if s.get("start_s") is not None else ("after", s.get("after"), s.get("wait_s") or 0.0)
        host = None if s.get("wave") or s.get("generated") else next((e for e in reversed(out) if e["joint"] == lead), None) or (starts.get(when) if len(when) == 2 or when[1] is not None else None)
        if host and not host.get("wave") and s["joint"] not in (host["joint"], *(b["joint"] for b in host.get("beside", []))):
            host.setdefault("beside", []).append({"joint": s["joint"], "to": s["to"], "speed": s.get("speed"), **({"gear": turns} if lead == host["joint"] else {}),
                                                  **({"passive": True} if s.get("passive") else {})})
            continue
        out.append({"joint": s["joint"], "to": s["to"], "speed": s.get("speed"), "wait_s": wait(s), **({"wave": s["wave"]} if s.get("wave") else {}),
                    **({"along": along[s["joint"]]} if along.get(s["joint"]) else {}), **{x: True for x in ("passive", "generated", "for_seat") if s.get(x)}})
        starts.setdefault(when, out[-1])
    told = {}
    for s in ex.get("steps") or []:
        if not isinstance(s, dict) or s.get("operation") != op:
            continue
        m = kinds.get(s.get("motion")) or {}
        if m.get("type") == "orbit" and isinstance(m.get("radius_mm"), (int, float)):
            if m["name"] in told:
                told[m["name"]]["again"] += 1
                continue
            told[m["name"]] = {"motion": m["name"], "orbit": {"radius_m": m["radius_mm"] / 1000, "frequency_hz": m.get("frequency_hz") or 1.0,
                                                              "normal": m.get("axis") or [0, 0, 1]},
                               "seconds": seconds or s.get("seconds") or 5.0, "again": 0}
            lead = m.get("with") and joint_of(joints, m["with"])
            host = next((i for i, e in enumerate(out) if lead and e.get("joint") == lead), None)
            if host is not None:  # it goes round while what drives it turns
                told[m["name"]]["with"] = lead
            out.insert(min(before, len(out)) if host is None else host + 1, told[m["name"]])
            before += 1
        elif m.get("type") in ("prismatic", "revolute", "continuous"):
            before += 1
    return out


def shakes(op: str, trace: dict) -> dict | None:
    """An operation whose steps only make a part shake in its place (a motion of type `other`): the model keeps that part still, so there is no joint to move."""
    ex = trace.get("explain") if isinstance(trace.get("explain"), dict) else {}
    kinds = {m.get("name"): m.get("type") for m in ex.get("motions") or [] if isinstance(m, dict)}
    told = [s for s in ex.get("steps") or [] if isinstance(s, dict) and s.get("operation") == op and s.get("motion")]
    if not told or any(kinds.get(s["motion"]) != "other" for s in told):
        return None
    return {"motions": list(dict.fromkeys(s["motion"] for s in told)), "seconds": sum(s.get("seconds") or 0 for s in told)}


def floor_ok(p: Path, row: dict) -> bool | str:
    if row.get("asset"):
        return f"{row['id']} is built around a robot arm, which does not move across the space"
    if not row.get("package"):
        return f"{row['id']} has no package yet"
    try:
        fixed = [a for a in RI.read_json(p / row["package"] / "scene.json").get("articulations") or [] if a.get("fixed_base", True)]
    except (OSError, ValueError):
        fixed = []
    return True if len(fixed) == 1 else f"{row['id']} has {len(fixed)} articulations fixed to the floor, not one"


def floor_joints(space: dict, place: dict) -> dict:
    pts = [x for x in (space or {}).get("outline_m") or [] if isinstance(x, list) and len(x) == 2]
    lo, hi = ([min(x[k] for x in pts) for k in (0, 1)], [max(x[k] for x in pts) for k in (0, 1)]) if pts else ([-10.0] * 2, [10.0] * 2)
    c = [float(place.get("x") or 0.0), float(place.get("y") or 0.0)]
    return {**{name: {"name": name, "type": "prismatic", "home": 0.0, "floor": True,
                      "limits": {"lower": round(lo[k] - c[k], 6), "upper": round(hi[k] - c[k], 6), "velocity": MOTION.FLOOR_SPEED[name],
                                 "acceleration": MOTION.FLOOR_ACCEL[name]}}
               for k, name in enumerate(MOTION.FLOOR[:2])},
            "floor_yaw": {"name": "floor_yaw", "type": "revolute", "home": 0.0, "floor": True,
                          "limits": {"lower": round(-2 * math.pi, 6), "upper": round(2 * math.pi, 6), "velocity": MOTION.FLOOR_SPEED["floor_yaw"],
                                     "acceleration": MOTION.FLOOR_ACCEL["floor_yaw"]}}}


def drive(at: dict, stop: dict, now: dict, joints: dict, ins: float = 0.0, outs: float = 0.0) -> list[dict]:
    """The moves of a mobile robot from where it stands (now: its floor joints) to a stop: it turns to the way, forwards or backwards, whichever
    turn is shorter, drives straight there and turns to the stop's heading; at most its speed along the way. With `outs` it first backs out
    that far along its heading; with `ins` it drives to the point that far in front of the stop, turns there to the stop's heading and comes
    in straight along it. It only drives along its heading or turns where it stands (a differential drive)."""
    x, y, w = (float(now.get(k) or 0.0) for k in MOTION.FLOOR)
    a0 = math.radians(at.get("yaw_deg") or 0)
    tx, ty, tw = stop["x"] - at["x"], stop["y"] - at["y"], math.radians((stop.get("yaw_deg") or 0) - (at.get("yaw_deg") or 0))
    yaw, out = joints["floor_yaw"]["limits"], []

    def turn(to, w):
        k = to + 2 * math.pi * round((w - to) / (2 * math.pi))
        return min((v for v in (k - 2 * math.pi, k, k + 2 * math.pi) if yaw["lower"] - 1e-9 <= v <= yaw["upper"] + 1e-9), key=lambda v: abs(v - w), default=k)

    def straight(x, y, gx, gy):
        far = math.hypot(gx - x, gy - y)
        lead, other = ("floor_x", "floor_y") if abs(gx - x) >= abs(gy - y) else ("floor_y", "floor_x")
        go = {"floor_x": gx, "floor_y": gy}
        out.append({"joint": lead, "to": go[lead], "with": {other: go[other]}, "wait_s": 0.0,
                    "speed": 2 / math.pi * joints[lead]["limits"]["velocity"] * abs(go[lead] - (x if lead == "floor_x" else y)) / far})
    if outs:
        bx, by = x - outs * math.cos(w + a0), y - outs * math.sin(w + a0)
        straight(x, y, bx, by)
        x, y = bx, by
    sx, sy = tx - ins * math.cos(tw + a0), ty - ins * math.sin(tw + a0)
    far = math.hypot(sx - x, sy - y)
    if far > 1e-6:
        h = math.atan2(sy - y, sx - x) - a0
        w1 = min((turn(h, w), turn(h + math.pi, w)), key=lambda v: abs(v - w))
        if abs(w1 - w) > 1e-9:
            out.append({"joint": "floor_yaw", "to": round(w1, 9), "speed": yaw["velocity"], "wait_s": 0.0})
            w = w1
        straight(x, y, sx, sy)
    w2 = turn(tw, w)
    if abs(w2 - w) > 1e-9:
        out.append({"joint": "floor_yaw", "to": round(w2, 9), "speed": yaw["velocity"], "wait_s": 0.0})
    if ins:
        straight(sx, sy, tx, ty)
    return out or [{"joint": "floor_x", "to": x, "speed": None, "wait_s": 0.0}]


STAND_OFF_M = (0.3, 0.6, 1.0)


def route_words(route: dict | None) -> str:
    if not route:
        return "it drives as its moves say"
    how = (f"it backs out {route['backs_out_m']:g} m along its heading, " if route.get("backs_out_m") else "it ") + (
        f"comes in to stop {route['stop']} along its heading from {route['comes_in_m']:g} m in front of it" if route.get("comes_in_m") else
        f"drives straight to stop {route['stop']} and turns there")
    return how + ("" if route.get("clear") else " (no route it may take keeps clear, so the straight one is shown)")


def drive_ways(at: dict, stop: dict, now: dict, joints: dict, stops: list) -> list[tuple]:
    """The routes a mobile robot may take to a stop, in the order to try them: [((backs out m, comes in m), moves)]. It comes in along the
    stop's heading from STAND_OFF_M in front of it and, when it stands at a stop, first backs out of it the same way; the straight route of
    drive() comes last. A route whose turning points lie outside its floor joints' range is left out; at the stop already, it stays."""
    x, y, w = (float(now.get(k) or 0.0) for k in MOTION.FLOOR)
    a0 = math.radians(at.get("yaw_deg") or 0)

    def off(v, k):
        lim = joints[k]["limits"]
        return v < lim["lower"] - 1e-9 or v > lim["upper"] + 1e-9

    def same(a, b):
        return abs((a - b + math.pi) % (2 * math.pi) - math.pi) < 1e-6

    def there(s):
        return math.hypot(s["x"] - at["x"] - x, s["y"] - at["y"] - y) < 1e-6 and same(math.radians(s.get("yaw_deg") or 0) - a0, w)
    if there(stop):
        return [((0.0, 0.0), drive(at, stop, now, joints))]
    here = any(there(s) for s in stops)
    tx, ty, tw = stop["x"] - at["x"], stop["y"] - at["y"], math.radians(stop.get("yaw_deg") or 0)
    out = []
    for o, i in sorted(((o, i) for o in (STAND_OFF_M if here else (0.0,)) for i in STAND_OFF_M), key=lambda v: (v[0] + v[1], v)):
        pts = [(x - o * math.cos(w + a0), y - o * math.sin(w + a0)), (tx - i * math.cos(tw), ty - i * math.sin(tw))]
        if not any(off(px, "floor_x") or off(py, "floor_y") for px, py in pts):
            out.append(((o, i), drive(at, stop, now, joints, i, o)))
    return out + [((0.0, 0.0), drive(at, stop, now, joints))]


def mobile_page(robot: dict, folder: Path) -> tuple:
    """The review page of a mobile robot (its links at the zero pose of its description, its lowest point on the floor), the points of its
    surface in its own frame, how far it was lifted and the boxes of its links in its own frame (slab_boxes)."""
    sys.path[:0] = [x for x in (str(SIM / "src"),) if x not in sys.path]
    try:
        import numpy as np
        import trimesh
        from cadtwin.rigid.review import _decimate, _mesh
    except ImportError:
        return None, None, 0.0, {}
    parts, low = mobile_base(robot, folder)
    if not parts:
        return None, None, low, {}
    meshes = [trimesh.Trimesh(V, F, process=False) for _, V, F in parts]
    per = [np.vstack([m.vertices, trimesh.sample.sample_surface(m, int(min(80000, max(100, m.area / GRID ** 2))), seed=0)[0]]) for m in meshes]
    return ({"bodies": [{"name": link, "visual": _mesh(*_decimate(V, F, FACES))} for link, V, F in parts], "joints": []}, np.vstack(per), low,
            {link: slab_boxes(P) for (link, _, _), P in zip(parts, per, strict=True)})


def stow_of(robot: dict, model: dict) -> dict:
    """The pose an arm riding on a mobile robot holds while the robot drives, and where it comes from: the home robot.json states, else the
    initial positions the maker's description gives (kinematics.initial, read by robots/add_robot.py), else the arm's pose at the start of the
    batch (its home)."""
    k = robot.get("kinematics") or {}

    def fits(q):
        return q and len(q) == len(model["names"]) and all(lo - 1e-9 <= v <= hi + 1e-9 for v, lo, hi in zip(q, model["lower"], model["upper"], strict=True))
    if fits(robot.get("home")):
        return {"q": [float(v) for v in robot["home"]], "from": "the home robot.json states"}
    if fits((k.get("initial") or {}).get("q")):
        return {"q": [float(v) for v in k["initial"]["q"]], "from": f"the initial positions of the maker's description ({k['initial'].get('basis')})"}
    return {"q": [float(v) for v in model["home"]], "from": "the arm's pose at the start of the batch"}


def slab_boxes(P) -> list:
    """Boxes around points as the arms' link boxes are measured: cut into SLABS slices along their longest side, each slice's box 1 mm larger
    all round; [(lo, hi)]."""
    import numpy as np
    P = np.asarray(P, float)
    if not len(P):
        return []
    i = int(np.argmax(np.ptp(P, axis=0)))
    cuts = np.linspace(P[:, i].min(), P[:, i].max(), SLABS + 1)
    return [(s.min(0) - 0.001, s.max(0) + 0.001) for s in (P[(P[:, i] >= a) & (P[:, i] <= b)] for a, b in zip(cuts[:-1], cuts[1:], strict=True)) if len(s)]


def sweep_hit(moving: list, fixed: dict, clear: float):
    """Whether a moving part comes within `clear` of something fixed. moving: [(name, T, LO, HI)], the boxes of a part (rows of LO, HI) in its
    frame T; fixed (sweep_fixed): boxes [(name, module, T, lo, hi)] and points with a tree. (part, the thing it meets, its module, a point
    there) or None."""
    import numpy as np
    import reach as REACH
    for name, T, LO, HI in moving:
        lo_, hi_ = LO - clear, HI + clear
        C, r = ((lo_ + hi_) / 2) @ T[:3, :3].T + T[:3, 3], np.linalg.norm(hi_ - lo_, axis=1) / 2
        for oname, mid, G, glo, ghi, g, gr in fixed["boxes"]:
            for k in np.flatnonzero(np.linalg.norm(C - g, axis=1) < r + gr):
                if REACH._boxes_meet(T, lo_[k], hi_[k], G, glo, ghi):
                    return name, oname, mid, C[k]
        if fixed["tree"] is None:
            continue
        for k, near in enumerate(fixed["tree"].query_ball_point(C, r)):
            if near:
                X = (fixed["points"][near] - T[:3, 3]) @ T[:3, :3]
                inside = np.flatnonzero(np.all((X > lo_[k]) & (X < hi_[k]), axis=1))
                if inside.size:
                    i = near[inside[0]]
                    return (name, *fixed["names"][fixed["labels"][i]], fixed["points"][i])
    return None


def sweep_fixed(boxes: list, points: list) -> dict:
    """What a moving part may meet: boxes [(name, module, T, lo, hi)] and point clouds [(name, module, P)] in the space."""
    import numpy as np
    from scipy.spatial import cKDTree
    points = [x for x in points if len(x[2])]
    P = np.vstack([x[2] for x in points]) if points else np.zeros((0, 3))
    return {"boxes": [(n, m, G, lo, hi, G[:3, :3] @ ((lo + hi) / 2) + G[:3, 3], float(np.linalg.norm(hi - lo)) / 2) for n, m, G, lo, hi in boxes],
            "points": P, "tree": cKDTree(P) if len(P) else None, "names": [(n, m) for n, m, _ in points],
            "labels": np.repeat(np.arange(len(points)), [len(x[2]) for x in points]) if points else np.zeros(0, int)}


def design_motion(p: Path, d: dict, model: str, W: dict, rows: list, mods: dict, joints: dict, plays: dict, traces: dict, arms: dict,
                  spots: dict, on: dict, items: list, kinds: dict, seat_at, q: dict) -> dict | None:
    if not MOTION.enabled():
        return None
    import numpy as np
    geo, by = {g["n"] for g in W["geo"]}, {r["id"]: r for r in rows}
    need = {}
    for r in W["rows"]:
        kind = r["kind"]
        who = r["by"] if kind != "act" else r["module"]
        if r["status"] != "pass" or (kind != "act" and who == "operator") or (kind != "act" and who in arms and r["n"] in geo) or who not in mods or r.get("stop"):
            continue
        if (r["motions"] or kind != "act") and not sequence(r["operation"], plays.get(who) or [], joints.get(who) or {}, traces.get(who) or {}, r.get("seconds")):
            need.setdefault((who, r["operation"]), {"rows": [], "motions": list(r["motions"] or [])})["rows"].append(r["n"])
    js = {mid: joints.get(mid) or {} for mid in mods}
    need = [{"module": m, "operation": o, **x, "joints": list(dict.fromkeys(
        j for name in x["motions"] if (j := joint_of(js[m], name)) and (js[m][j].get("type") or "fixed") != "fixed"))}
        for (m, o), x in need.items()]
    if not need and not MOTION.version(p):
        return None
    ok = {mid: floor_ok(p, by[mid]) if mid in by else f"{mid} is not in the scene" for mid in mods}
    extra = {mid: floor_joints(d.get("space") or {}, by[mid]["place"]) for mid, v in ok.items() if v is True}

    def rnd(x):
        return np.round(np.asarray(x, float), 6).tolist()

    def mod_doc(mid):
        F, P = frames(mods[mid], q.get(mid) or {}), mods[mid]["pose"]
        boxes = {name: (lambda X: [rnd(X.min(0)), rnd(X.max(0))])(mods[mid]["bodies"][name]["points"] @ M[:3, :3].T + M[:3, 3]) for name, M in F.items()}
        js = []
        for j in mods[mid]["joints"].values():
            lim = (joints.get(mid, {}).get(j["name"]) or {}).get("limits") or {}
            js.append({"name": j["name"], "type": j["type"], "parent": j.get("parent"), "child": j.get("child"),
                       "axis": rnd(P[:3, :3] @ np.asarray(j.get("axis") or [0, 0, 1], float)),
                       "origin": rnd((P @ np.array([*(j.get("origin") or [0, 0, 0]), 1.0]))[:3]),
                       "lower": lim.get("lower"), "upper": lim.get("upper"), "velocity": speed_limit(lim), "home": mods[mid]["home"].get(j["name"], 0.0)})
        lo = [min(b[0][k] for b in boxes.values()) for k in range(3)] if boxes else None
        hi = [max(b[1][k] for b in boxes.values()) for k in range(3)] if boxes else None
        return {"id": mid, "name": (by.get(mid) or {}).get("name"), "place": (by.get(mid) or {}).get("place"), "pose": rnd(P),
                "box_m": [lo, hi] if boxes else None, "bodies": [{"name": k, "box_m": v} for k, v in boxes.items()], "joints": js,
                "steps": [{k: s.get(k) for k in ("operation", "joint", "to")} for s in plays.get(mid) or []], "floor_ok": ok[mid],
                "floor_joints": {k: v["limits"] for k, v in extra[mid].items()} if mid in extra else None}

    data = {"space": d.get("space") or {}, "modules": [mod_doc(mid) for mid in mods],
            "seats": [{"key": key, "module": s["module"], "body": (on.get(key) or {}).get("body"), "on": s["on"], "at_m": rnd(seat_at(key)[:3, 3])}
                      for key, s in spots.items()],
            "items": [{"id": i["id"], "kind": i["id"].split(".")[0], "shape": (kinds.get(i["id"].split(".")[0]) or {}).get("shape"),
                       "size_m": [v / 1000 for v in (kinds.get(i["id"].split(".")[0]) or {}).get("size_mm") or []], "seat": i["seat"]} for i in items],
            "rows": [{k: r.get(k) for k in ("n", "operation", "kind", "text", "by", "module", "item", "from", "to", "motions", "seconds")} for r in W["rows"]]}
    gen = MOTION.prepare(p, data, need, {mid: {**joints.get(mid, {}), **extra.get(mid, {})} for mid in mods}, ok, model, print)
    if not gen:
        return None
    for mid in gen["floor"]:
        place = by[mid]["place"]
        mods[mid]["floor"] = {"centre": [float(place.get("x") or 0.0), float(place.get("y") or 0.0)]}
        joints.setdefault(mid, {}).update(extra[mid])
        for name in extra[mid]:
            mods[mid]["home"][name] = q.setdefault(mid, {})[name] = 0.0
        by[mid]["floor"] = {**mods[mid]["floor"], "joints": {k: v["limits"] for k, v in extra[mid].items()}}
    for s in gen["steps"]:
        plays.setdefault(s["module"], []).append({**s, "generated": True})
    return gen


def gives_way(mod: dict, known: dict, plays: list, body: str) -> dict | None:
    name, seen = body, set()
    while name in mod["joints"] and name not in seen:
        seen.add(name)
        j = mod["joints"][name]
        if j.get("type") in ("revolute", "continuous", "prismatic"):
            lead = (j.get("mimic") or (known.get(j["name"]) or {}).get("mimic") or {}).get("joint") or j["name"]
            steps = [s for s in plays if s.get("joint") == lead]
            return {"joint": j["name"], **({"follows": lead} if lead != j["name"] else {}),
                    "how": "passive" if (known.get(lead) or {}).get("actuated") is False else "mimic" if lead != j["name"] else "driven",
                    "operations": sorted({s["operation"] for s in steps if s.get("operation")}), "unbound": sum(1 for s in steps if not s.get("operation"))}
        name = j.get("parent")
    return None


def blocked_words(b: dict, op: str) -> str:
    lead = b.get("follows") or b["joint"]
    what = f"{b['body']} of {b['module']} is moved by its joint {b['joint']}" + (f" (which follows {lead})" if b.get("follows") else "")
    if b["how"] == "passive" and not b["operations"]:
        return (f"{what}, which nothing drives (it moves by contact only). The replay moves no part by contact, so it stands where it is drawn: "
                "whether the item or the gripper pushes it aside is not shown here (not supported)")
    if b.get("first"):
        return (f"{what}. The CAD record for {b['module']} gives steps for seat {b['first']}, the first seat in the row. It does not specify the positions of "
                f"the moving parts at seat {b['seat']} (`pose` in `fits`). So the replay moved {b['module']} as it would for the first seat")
    if b["operations"]:
        return (f"{what}, which the batch moves in {', '.join(b['operations'])}; when this row starts it stands at {b['at']:g}, as the last of them "
                f"left it: the operation of {b['module']} that frees the seat must come before {op}")
    return (f"{what}, and no operation of the batch moves that joint"
            + (f" ({b['unbound']} steps of the motion sequence of {b['module']} move it and name no operation: they are never played)" if b["unbound"] else "")
            + f": the process lacks the operation of {b['module']} that frees the seat before {op} and the one that closes it afterwards. Nothing of a "
            "module moves during another module's operation")


def orbit_body(report: dict, motion: str) -> str | None:
    for j in report.get("joints") or []:
        if isinstance(j, dict) and (norm(j.get("name")) == norm(motion) or any(
                isinstance(e, dict) and e.get("kind") == "document" and norm(e.get("ref")) == norm(motion) for e in j.get("evidence") or [])):
            return j.get("child")
    return None


def orbit_joints(report: dict, motion: str) -> dict | None:
    return next((o for o in report.get("orbits") or [] if isinstance(o, dict) and norm(o.get("name")) == norm(motion)
                 and len(o.get("joints") or []) == 2), None)


def lying(X, size: list, axis: str):
    """How far points in the frame of an item that is round about its lying axis are from that axis, and from its middle along it."""
    import numpy as np
    k = "xy".index(axis)
    return np.hypot(X[:, 1 - k], X[:, 2] - size[2] / 2), np.abs(X[:, k]), size[2] / 2, size[k] / 2


def gaps(P, T, size: list, axis: str | None = None):
    import numpy as np
    X = (P - T[:3, 3]) @ T[:3, :3]
    if axis:
        r, a, radius, half = lying(X, size, axis)
        return np.hypot(np.maximum(r - radius, 0), np.maximum(a - half, 0))
    dz = np.maximum(np.maximum(-X[:, 2], X[:, 2] - size[-1]), 0)
    dr = np.maximum(np.hypot(X[:, 0], X[:, 1]) - size[0] / 2, 0) if len(size) == 2 else \
        np.hypot(np.maximum(np.abs(X[:, 0]) - size[0] / 2, 0), np.maximum(np.abs(X[:, 1]) - size[1] / 2, 0))
    return np.hypot(dr, dz)


def apart(P, T, size: list, axis: str | None = None) -> float:
    return float(gaps(P, T, size, axis).min())


def stands_on(P, T, size: list) -> bool:
    """Whether an item that stands at T stands on these points."""
    import numpy as np
    X = (P - T[:3, 3]) @ T[:3, :3]
    return bool(((np.hypot(X[:, 0], X[:, 1]) < max(size[:-1]) / 2) & (X[:, 2] > -MEET_M) & (X[:, 2] < 0.001)).any())


def drop(clouds: list, P, size: list) -> float | None:
    """How far under its foot an item that stands at P finds what it stands on, when that is further than it may be out and nearer than the item is high."""
    import numpy as np
    X = (np.vstack(clouds) - P[:3, 3]) @ P[:3, :3]
    z = X[(np.hypot(X[:, 0], X[:, 1]) < max(size[:-1]) / 2 - 0.001) & (X[:, 2] < 0.001), 2]
    return float(-z.max()) if len(z) and MEET_M < -z.max() < size[-1] else None


def bearer(F: list, A: list, D: list, bodies: dict, size: list, times: list, skip=(), axis: str | None = None) -> tuple | None:
    import numpy as np
    from scipy.spatial.distance import cdist
    best, A, D, t = None, np.array(A), np.array(D), np.array(times)
    for name, pts in bodies.items():
        if name in skip or not len(pts):
            continue
        inv, seen = np.linalg.inv(np.array([f[name] for f in F])), {}
        a, d = inv @ A, inv @ D  # the item where it is and where it goes, as the body sees them
        x, y = a[:, :3, 3], d[:, :3, 3]
        if (np.maximum(x.min(0) - y.max(0), y.min(0) - x.max(0)) > MEET_M).any():
            continue
        off = cdist(x, y)
        near = np.triu((off <= MEET_M) & (a[:, :3, 2] @ d[:, :3, 2].T >= 0.996), 1)
        for i in np.flatnonzero(near.any(axis=1)):
            j = np.flatnonzero(near[i])
            err = np.round(off[i, j] * 1000)
            j = j[err == err.min()]
            j, k = int(j[t[j].argmax()]), a[i].round(9).tobytes()
            if k not in seen:
                seen[k] = apart(pts, a[i], size, axis), not axis and stands_on(pts, a[i], size)
            key = (round(seen[k][0] * 1000), not seen[k][1], int(err.min()), -float(t[j] - t[i]))
            if best is None or key < best[0]:
                best = (key, name, int(i), j, seen[k][0])
    return best and best[1:]


def bore(P, T, size: list, hollow: dict):
    """How far each point in the bore of a cup or over its mouth is from the wall and the floor; below 0 elsewhere."""
    import numpy as np
    X = (P - T[:3, 3]) @ T[:3, :3]
    wall, over = size[0] / 2 - hollow["wall_mm"] / 1000 - np.hypot(X[:, 0], X[:, 1]), X[:, 2] - size[-1]
    return np.where((wall > 0) & (over > 0), np.hypot(wall, over), np.minimum(wall, X[:, 2] - hollow["floor_mm"] / 1000))


def outline(file: Path, size: list) -> list | None:
    """The drawn radius of a round item that stands, mm by mm from its foot up; None when what is drawn is not of the size the design gives."""
    import base64

    import numpy as np
    import trimesh
    text = file.read_text(encoding="utf-8")
    v = json.loads(text[text.index("{"):].rstrip().rstrip(";"))["bodies"][0]["visual"]
    V = np.frombuffer(base64.b64decode(v["p"]), "<f4").reshape(-1, 3).astype(float)
    F = np.frombuffer(base64.b64decode(v["i"]), "<u2" if v["it"] == "u16" else "<u4").reshape(-1, 3).astype(np.int64)
    P = np.vstack([V, trimesh.sample.sample_surface(trimesh.Trimesh(V, F, process=False), 40000, seed=0)[0]])
    r, z, n = np.hypot(P[:, 0], P[:, 1]), P[:, 2], math.ceil(size[-1] * 1000)
    if abs(z.min()) > 0.002 or abs(z.max() - size[-1]) > 0.002 or abs(r.max() - size[0] / 2) > 0.002:
        return None
    at = [r[(z >= (k - 1) / 1000) & (z <= (k + 2) / 1000)] for k in range(n)]
    return [float(x.max()) if len(x) else size[0] / 2 for x in at]


def over_neck(low: dict, top: dict | None, at_mm: list) -> bool:
    """Whether a round item set on that place of another goes over its neck, as a cap does: it ends lower than the top and is too wide for the bore."""
    if any(len((x or {}).get("size_mm") or []) != 2 or x.get("round") for x in (low, top)):
        return False
    return max(abs(v) for v in at_mm[:2]) < 1 and at_mm[2] < low["size_mm"][1] - 1 and top["size_mm"][0] > (low["size_mm"][0] - 2 * low["hollow"]["wall_mm"] if low.get("hollow") else 0)


def off_outline(P, T, size: list, radii: list):
    """How far each point at the height of a round item is from what is drawn of it; below 0 in it and over or under it."""
    import numpy as np
    X = (P - T[:3, 3]) @ T[:3, :3]
    k = np.floor(X[:, 2] * 1000).astype(int)
    return np.where((k >= 0) & (k < len(radii)), np.hypot(X[:, 0], X[:, 1]) - np.asarray(radii)[np.clip(k, 0, len(radii) - 1)], -1.0)


def inside_item(P, T, size: list, slim: float = 0.001, axis: str | None = None):
    import numpy as np
    import reach as REACH
    X = (P - T[:3, 3]) @ T[:3, :3]
    if axis:
        r, a, radius, half = lying(X, size, axis)
        return (r < REACH.inner_half(2 * radius, slim)) & (a < REACH.inner_half(2 * half, slim))
    half = [REACH.inner_half(v, slim) for v in size[:-1]]
    z0, z1 = REACH.inner_height(size[-1], slim)
    ok = (X[:, 2] > z0) & (X[:, 2] < z1)
    return ok & ((X[:, 0] ** 2 + X[:, 1] ** 2 < half[0] ** 2) if len(half) == 1 else (np.abs(X[:, 0]) < half[0]) & (np.abs(X[:, 1]) < half[1]))


def box_checks(space: dict, rows: list, C) -> list[dict]:
    boxes, out = {}, []
    for r in rows:
        s = r["size_m"]
        b = r["box_m"] or (s and [[-s[0] / 2, -s[1] / 2, 0.0], [s[0] / 2, s[1] / 2, s[2]]])
        if not b:
            continue
        P = r["pose"]
        foot = [(P[0][0] * x + P[0][1] * y + P[0][3], P[1][0] * x + P[1][1] * y + P[1][3])
                for x, y in ((b[0][0], b[0][1]), (b[1][0], b[0][1]), (b[1][0], b[1][1]), (b[0][0], b[1][1]))]
        cx, cy = sum(v[0] for v in foot) / 4, sum(v[1] for v in foot) / 4
        span = [f(v[i] for v in foot) for i in (0, 1) for f in (min, max)]
        foot = [(cx + (x - cx) * 0.998, cy + (y - cy) * 0.998) for x, y in foot]
        boxes[r["id"]] = (foot, b[0][2] + P[2][3], b[1][2] + P[2][3], "CAD box" if r["box_m"] else "declared size", span)

    def add(check, modules, ok, reason):
        out.append({"id": f"S{len(out) + 1:02d}", "check": check, "modules": modules,
                    "status": "unknown" if ok is None else "pass" if ok else "fail", "reason": reason})

    outline, top = [tuple(v) for v in space.get("outline_m") or []], space.get("height_m")
    for mid, (foot, _, z1, basis, n) in boxes.items():
        ok = C.within(foot, outline) if len(outline) > 2 else None
        add("inside_space", [mid], ok, f"{basis}: the footprint (x {n[0] * 1000:.0f} to {n[1] * 1000:.0f} mm, y {n[2] * 1000:.0f} to {n[3] * 1000:.0f} mm) "
            + ("cannot be compared, the space has no outline" if ok is None else "lies inside the space" if ok else "reaches outside the space"))
        add("under_height_limit", [mid], None if top is None else z1 <= top + 0.001,
            f"{basis}: top at {z1 * 1000:.0f} mm" + ("" if top is None else f", limit {top * 1000:.0f} mm"))
    ids, rides = list(boxes), {(r["id"], r["asset"]["on"]) for r in rows if (r.get("asset") or {}).get("on")}
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            hit = C.overlap(boxes[a][0], boxes[b][0]) and min(boxes[a][2], boxes[b][2]) - max(boxes[a][1], boxes[b][1]) > 0.001 and not {(a, b), (b, a)} & rides
            na, nb = boxes[a][4], boxes[b][4]
            by = [(min(na[i + 1], nb[i + 1]) - max(na[i], nb[i])) * 1000 for i in (0, 2)]
            add("clear_of_each_other", [a, b], not hit, (f"the boxes overlap by about {by[0]:.0f} x {by[1]:.0f} mm in plan" if hit else
                                                         "the boxes do not overlap") + f" ({boxes[a][3]}, {boxes[b][3]})")
    return out


def in_outline(P, poly):
    """Which of the points P (n x 2 or more) lie inside the polygon `poly` [[x, y], ..], seen from above."""
    import numpy as np
    P, Q = np.asarray(P, float), np.asarray(poly, float)
    x, y, inside = P[:, 0], P[:, 1], np.zeros(len(P), bool)
    for (x0, y0), (x1, y1) in zip(Q, np.roll(Q, -1, axis=0), strict=True):
        cross = (y0 > y) != (y1 > y)
        with np.errstate(divide="ignore", invalid="ignore"):
            inside ^= cross & (x < x0 + (y - y0) * (x1 - x0) / (y1 - y0))
    return inside


def prism(outline: list, z0: float, z1: float) -> tuple:
    """A solid of the room as a closed mesh: its outline from z0 up to z1 (vertices, triangles); the caps cut into ears."""
    n = len(outline)
    pts = [tuple(map(float, p)) for p in outline]
    if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1], strict=True)) < 0:
        pts = pts[::-1]
    left, ears = list(range(n)), []
    while len(left) > 3:
        for k in range(len(left)):
            i, j, m = left[k - 1], left[k], left[(k + 1) % len(left)]
            (ax, ay), (bx, by), (cx, cy) = pts[i], pts[j], pts[m]
            if (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) <= 1e-12:
                continue
            if any(in_outline([pts[o]], [pts[i], pts[j], pts[m]])[0] for o in left if o not in (i, j, m)):
                continue
            ears.append((i, j, m))
            left.pop(k)
            break
        else:
            break
    ears.append(tuple(left[:3]))
    V = [[x, y, z0] for x, y in pts] + [[x, y, z1] for x, y in pts]
    F = [[c, b, a] for a, b, c in ears] + [[a + n, b + n, c + n] for a, b, c in ears]
    for a in range(n):
        b = (a + 1) % n
        F += [[a, b, b + n], [a, b + n, a + n]]
    return V, F


def room_solids(space: dict, C) -> list[dict]:
    import reach as REACH
    given = C.space_solids(space)
    return KEEP.kept("room", (Path(__file__), Path(REACH.__file__)), (given,), lambda: [room_solid(s) for s in given])


def room_solid(s: dict) -> dict:
    import numpy as np
    import reach as REACH
    import trimesh
    V, F = prism(s["outline_m"], *s["z_m"])
    mesh = trimesh.Trimesh(np.asarray(V, float), np.asarray(F, np.int64), process=False)
    P = trimesh.sample.sample_surface_even(mesh, int(min(400000, max(200, mesh.area / REACH.GRID ** 2))), seed=0)[0]
    return {**s, "mesh": {"vertices": np.round(V, 6).tolist(), "faces": F}, "points": np.vstack([np.asarray(V, float), P])}


def in_solid(P, s: dict, deep: float = 0.0):
    """Which points lie inside the solid `s` of the room by more than `deep` (up and down; the outline as it is)."""
    import numpy as np
    P = np.asarray(P, float)
    return (P[:, 2] > s["z_m"][0] + deep) & (P[:, 2] < s["z_m"][1] - deep) & in_outline(P, s["outline_m"])


def fixed_bodies(mod: dict) -> list:
    """The bodies of a module that no joint moves: every joint between them and the module's root is fixed."""
    def still(name, depth=0):
        j, up = mod["joints"].get(name), (mod["bodies"].get(name) or {}).get("support")
        if j:
            return j.get("type") not in ("revolute", "continuous", "prismatic") and depth < 64 and still(j["parent"], depth + 1)
        return still(up, depth + 1) if up in mod["bodies"] and depth < 64 else True
    return [name for name in mod["bodies"] if still(name)]


SMALL_G = 200  # a part up to this mass inside a solid of the room is a screw, an anchor or a bush in its hole


def solids_clear(mods: dict, solids: list, drawn=None) -> list[dict]:
    """Of every module, the deepest a body at home reaches into a solid of the room: [{module, body, solid, depth_mm, at_m}]. `drawn(module)` gives the
    parts of its CAD; screws, anchors and bushes that pass through the solid are left out."""
    import numpy as np
    out = []
    for mid, mod in mods.items():
        worst, holes = None, None
        for name, M in frames(mod, mod["home"]).items():
            P = mod["bodies"][name]["points"] @ M[:3, :3].T + M[:3, 3]
            for s in solids:
                k = np.flatnonzero(in_solid(P, s, SEAT_M))
                if k.size and drawn:
                    holes = [x for x in drawn(mid) if x[3]] if holes is None else holes
                    T = np.linalg.inv(np.asarray(mod["pose"], float))
                    X = P[k] @ T[:3, :3].T + T[:3, 3]
                    k = k[~np.any([np.all((X > lo - 0.001) & (X < hi + 0.001), axis=1) for _, lo, hi, _ in holes], axis=0)] if holes else k
                if k.size:
                    d = np.minimum(P[k, 2] - s["z_m"][0], s["z_m"][1] - P[k, 2])
                    if worst is None or d.max() > worst[0]:
                        worst = (float(d.max()), name, s, P[k[int(d.argmax())]])
        if worst:
            out.append({"module": mid, "body": worst[1], "solid": f"{worst[2]['id']} ({worst[2]['name']})", "depth_mm": round(worst[0] * 1000, 1),
                        "at_m": worst[3].round(4).tolist()})
    return out


SMALL_M = 0.03  # a part that reaches less than this into the way of an arm is changed itself; more than that is a matter of the layout


def drawn_parts(p: Path, mid: str) -> list:
    """The parts of a module's CAD as boxes in the frame of its CAD: [(name, lo, hi, it is a small part such as a screw)]."""
    import numpy as np
    try:
        md = next(p.glob(f"modules/{mid}_*")) / RI.read_json(p / "project.json")["model"]
        rows = [(x["name"], *np.asarray(x["box_m"], float), 0 < (x.get("mass_g") or 0) <= SMALL_G) for x in RI.read_json(md / "work" / "trace.json").get("parts") or [] if x.get("name") and x.get("box_m")]
    except (StopIteration, OSError, ValueError, KeyError, TypeError):
        return []
    return [x for x in rows if len(x[1]) == len(x[2]) == 3]


def drawn_at(parts: list, X):
    """The place in the list of the smallest part (drawn_parts) whose box holds a point, for each of the points X in the frame of the CAD; -1 where none does."""
    import numpy as np
    best, size = np.full(len(X), -1), np.full(len(X), np.inf)
    for i, (_, lo, hi, _) in enumerate(parts):
        into, v = np.all((X > lo - 0.004) & (X < hi + 0.004), axis=1), float(np.prod(np.maximum(hi - lo, 1e-4)))
        best[into & (v < size)], size[into & (v < size)] = i, v
    return best


def what_it_touches(p: Path, mods: dict, met: dict, kept: dict) -> list[dict]:
    """The parts a motion of an arm runs into (REACH.touching), the most touched first: [{module, body, part, link, deep_mm, from_mm, to_mm}]."""
    import numpy as np
    rows = {}
    for (name, link), (P, deep) in met.items():
        mid, _, body = name.partition(" ")
        if body not in (mods.get(mid) or {"bodies": {}})["bodies"]:
            mid, body = None, name
        if mid and mid not in kept:
            kept[mid] = drawn_parts(p, mid)
        back = np.linalg.inv(np.asarray(mods[mid]["pose"], float)) if mid else np.eye(4)
        X = P @ back[:3, :3].T + back[:3, 3]
        best = drawn_at(kept.get(mid) or [], X)
        for i in np.unique(best):
            m = best == i
            r = rows.setdefault((mid, body, kept[mid][i][0] if i >= 0 else None), {"links": {}, "P": [], "deep": 0.0})
            r["links"][link], r["deep"] = r["links"].get(link, 0) + int(m.sum()), max(r["deep"], float(deep[m].max()))
            r["P"].append(P[m])
    out = []
    for (mid, body, part), r in sorted(rows.items(), key=lambda x: -sum(x[1]["links"].values())):
        P = np.vstack(r["P"])
        out.append({"module": mid, "body": body, "part": part, "link": max(r["links"], key=r["links"].get), "deep_mm": round(r["deep"] * 1000, 1),
                    "from_mm": (P.min(axis=0) * 1000).round(0).tolist(), "to_mm": (P.max(axis=0) * 1000).round(0).tolist()})
    return out


def touch_words(row: dict) -> str:
    rows, way = row["touches"], row.get("nearest")
    return (f"The way that comes closest (the tool turned {way['turn_deg']:g} deg, {way['path']}) runs into " if way else "The motion shown runs into ") + "; ".join(f"{x['part'] or x['body']}" + (f" of {x['module']}" if x["module"] else "") + f" by {x['deep_mm']:g} mm ({x['link']} of the arm, at x {x['from_mm'][0]:g} to "
                     f"{x['to_mm'][0]:g}, y {x['from_mm'][1]:g} to {x['to_mm'][1]:g}, z {x['from_mm'][2]:g} to {x['to_mm'][2]:g} mm in the space)" for x in rows[:5])


def tool_gap(robot: dict, model: dict, folder: Path) -> float | None:
    """How near the arm's last link and its tool come to each other as drawn, in m (about 0 too where one reaches into the other); None when
    one of the two has no mesh or a mesh of them is not here."""
    import numpy as np
    import trimesh
    from scipy.spatial import cKDTree
    k, by, end = robot["kinematics"], model["by_child"], [robot["kinematics"]["flange"]]
    while (j := by.get(end[-1])) and j["type"] == "fixed":
        end.append(j["parent"])
    both = {n: m for n, m in (k.get("meshes") or {}).items() if n in end}, (k.get("tool") or {}).get("meshes") or {}
    if not all((Path(folder) / x["file"]).is_file() for meshes in both for m in meshes.values() for x in ARM.mesh_rows(m)):
        return None
    P, sides = ARM.fk(model, model["home"], model["open"]), []
    for meshes in both:
        got = []
        for n, m in meshes.items():
            V, F = ARM.link_mesh(folder, m)
            if V is not None:
                T, mesh = np.asarray(P[n], float), trimesh.Trimesh(V, F, process=False)
                X = np.vstack([V, trimesh.sample.sample_surface(mesh, 20000, seed=0)[0]])
                got.append(X @ T[:3, :3].T + T[:3, 3])
        if not got:
            return None
        sides.append(np.vstack(got))
    return float(cKDTree(sides[0]).query(sides[1])[0].min())


def off_faces(o, faces, far: float) -> float:
    """How far the point o is from the drawn faces, exactly, where it is nearer than `far`: the points of a large body lie wider apart than what is allowed."""
    import numpy as np
    import trimesh
    near = faces[np.all((faces.min(1) <= o + far) & (faces.max(1) >= o - far), axis=1)]
    return min([far, *np.linalg.norm(trimesh.triangles.closest_point(near, np.tile(o, (len(near), 1))) - o, axis=1).tolist()]) if len(near) else far


def held_up(mods: dict, solids: list, bases: dict, tol: float, arms: dict | None = None, rides: dict | None = None) -> tuple[list, int]:
    import numpy as np
    from scipy.spatial import cKDTree
    P, box, moving = {}, {}, {}  # moving: what a joint carries, on which an arm may stand (the slide of a rail)
    for mid, mod in mods.items():
        F, still = frames(mod, mod["home"]), fixed_bodies(mod)
        for name in mod["bodies"] if mid in bases or mid in (rides or {}).values() else still:
            X = mod["bodies"][name]["points"] @ F[name][:3, :3].T + F[name][:3, 3]
            if name not in still:
                moving[mid, name] = X
                continue
            P[mid, name], box[mid, name] = X, (X.min(0) - tol, X.max(0) + tol)
    for name, X in (arms or {}).items():
        P["", name], box["", name] = np.asarray(X, float), (np.min(X, 0) - tol, np.max(X, 0) + tol)
    trees = {}

    def tree(k):
        if k not in trees:
            trees[k] = cKDTree(P[k] if k in P else moving[k])
        return trees[k]

    def face(X, s, z):
        return (np.abs(X[:, 2] - z) <= tol) & in_outline(X, s["outline_m"])

    def seat(mid, B):  # what is near the base of an arm: (how far, its name, the body of a module)
        o, up, got = B[:3, 3], B[:3, 2], []
        for k in (*P, *moving):
            if k[0] in (mid, (rides or {}).get(mid)):
                d, body = float(tree(k).query(o)[0]), mods[k[0]]["bodies"][k[1]]
                if body.get("faces") is not None:
                    T = frames(mods[k[0]], mods[k[0]]["home"])[k[1]]
                    d = off_faces(T[:3, :3].T @ (o - T[:3, 3]), body["faces"], d)
                got.append((d, f"{k[1]} of {k[0]}", k if k in P else None))
        for s in solids:
            for h in s["z_m"]:
                if in_outline([o], s["outline_m"])[0] and h > tol and (h <= o[2] + tol if up[2] > 0 else h >= o[2] - tol):
                    got.append((abs(o[2] - h), f"the {'top' if h == s['z_m'][1] else 'underside'} of {s['id']} ({s['name']}) at {h * 1000:.0f} mm", None))
        if up[2] > 0:
            got.append((float(o[2]), "the floor", None))
        return min(got, key=lambda x: x[0]) if got else (None, None, None)

    seats = {mid: seat(mid, np.asarray(B, float)) for mid, B in bases.items()}
    waits = {k: s[2] for k in P if not k[0] for mid, s in seats.items() if s[2] and s[0] <= tol and k[1].startswith(f"the arm of {mid} (")}  # held when what it stands on is
    held = {k for k, X in P.items() if not k[0] and k not in waits or X[:, 2].min() <= tol or any(face(X, s, z).any() for s in solids for z in s["z_m"] if z > tol)}
    grew = True
    while grew:
        grew = False
        for k in [k for k in P if k not in held]:
            if k in waits:
                if waits[k] in held:
                    held.add(k)
                    grew = True
                continue
            lo, hi = box[k]
            for g in list(held):
                glo, ghi = box[g]
                if (lo > ghi).any() or (glo > hi).any():
                    continue
                X = P[k][np.all((P[k] >= glo) & (P[k] <= ghi), axis=1)]
                if len(X) and np.isfinite(tree(g).query(X, distance_upper_bound=tol)[0]).any():
                    held.add(k)
                    grew = True
                    break

    def nearest(X, below):
        z = X[:, 2].min() if below else X[:, 2].max()
        foot = X[np.abs(X[:, 2] - z) <= 0.005]
        got = [(z, "the floor")] if below else []
        for s in solids:
            for h in s["z_m"]:
                if in_outline(foot, s["outline_m"]).any() and (h <= z + tol if below else h >= z - tol) and h > tol:
                    got.append((abs(z - h), f"the {'top' if h == s['z_m'][1] else 'underside'} of {s['id']} ({s['name']}) at {h * 1000:.0f} mm"))
        for g in held:
            if (box[g][0][:2] > foot[:, :2].max(0) + 0.01).any() or (box[g][1][:2] < foot[:, :2].min(0) - 0.01).any():
                continue
            Y = P[g]
            Y = Y[(Y[:, 2] <= z + tol) if below else (Y[:, 2] >= z - tol)]
            if len(Y):
                d, _ = cKDTree(Y[:, :2]).query(foot[:, :2], distance_upper_bound=0.01)
                if np.isfinite(d).any():
                    h = Y[:, 2].max() if below else Y[:, 2].min()
                    got.append((abs(z - h), f"{g[1]} of {g[0]}" if g[0] else g[1]))
        return min(got) if got else None

    out = []
    for k in P:
        if k[0] and k not in held:
            near = [(*x, b) for b in (True, False) for x in [nearest(P[k], b)] if x]
            gap, on, below = min(near) if near else (None, None, True)
            out.append({"module": k[0], "body": k[1], "gap_mm": None if gap is None else round(float(gap) * 1000, 1), "on": on, "below": below})
    for mid, (gap, on, _) in seats.items():
        if gap is None or gap > tol:
            out.append({"module": mid, "arm": True, "gap_mm": None if gap is None else round(float(gap) * 1000, 1), "on": on, "below": np.asarray(bases[mid], float)[2, 2] > 0})
    return out, sum(1 for k in P if k[0]) + len(bases)


HULLS: dict = {}


def hull(pkg: Path, name: str):
    cache, f = HULLS, (str(pkg), name)
    if f not in cache:
        import numpy as np
        import trimesh
        from scipy.spatial import ConvexHull
        try:
            V = np.asarray(trimesh.load(pkg / name, force="mesh").vertices, float)
            cache[f] = (V.min(0), V.max(0), ConvexHull(V).equations)
        except Exception:  # noqa: BLE001
            cache[f] = None
    return cache[f]


def reach_into(L, h, span):
    if h is None or (span[1] < h[0]).any() or (span[0] > h[1]).any():
        return None
    return -(L @ h[2][:, :3].T + h[2][:, 3]).max(1)


def shape_checks(p: Path, rows: list, mods: dict, reports: dict, checks: list) -> None:
    by, F, marks = {r["id"]: r for r in rows}, {}, {}

    def same(m):
        """What the shapes of a module come from: its package, its points and how it stands."""
        if m not in marks:
            pkg = p / by[m]["package"]
            marks[m] = KEEP.NEVER if not (pkg / "manifest.json").is_file() else KEEP.mark(pkg / "manifest.json", pkg / "report.json", {k: v for k, v in F[m].items()}, *(x for n, b in mods[m]["bodies"].items() for x in (n, b["points"])))
        return marks[m]
    for c in checks:
        mine = c.get("modules") or []
        if c.get("check") != "clear_of_each_other" or c.get("status") != "fail" or any(m not in mods or not by[m].get("package") for m in mine):
            continue
        for m in mine:
            if m not in F:
                F[m] = frames(mods[m], mods[m]["home"])
        worst = KEEP.kept("shapes_met", (Path(__file__),), (mine, *(same(m) for m in mine)), lambda mine=mine: shapes_met(p, mine, by, F, mods, reports))
        if worst:
            c.update(reason=f"{c['reason']}; the placed shapes: {worst[2]} of {worst[1]} reaches {worst[0] * 1000:.1f} mm into {worst[4]} of {worst[3]}, "
                            "the joints at rest", select={"module": worst[1], "body": worst[2]}, at_m=worst[5])
        else:
            c.update(status="pass", reason=f"{c['reason']}; the placed shapes do not reach into each other: no surface point of one lies more than "
                                           f"{SEAT_M * 1000:g} mm inside a collision piece of the other, the joints at rest")


def shapes_met(p: Path, mine: list, by: dict, F: dict, mods: dict, reports: dict):
    """The deepest place where one of two modules reaches into a collision piece of the other, or None."""
    import numpy as np
    worst = None
    for a, b in (mine, mine[::-1]):
        pkg, rep, pieces = p / by[b]["package"], reports.get(b) or {}, urdf_meshes(p / by[b]["package"], "collision")
        Fa, Fb = F[a], F[b]
        for na, body in mods[a]["bodies"].items():
            P = body["points"] @ Fa[na][:3, :3].T + Fa[na][:3, 3]
            for nb, files in pieces.items():
                o = ((rep.get("bodies") or {}).get(nb) or {}).get("frame_origin_world_m")
                if nb not in Fb or o is None or not files:
                    continue
                L = (P - Fb[nb][:3, 3]) @ Fb[nb][:3, :3] - np.asarray(o, float)
                span = L.min(0), L.max(0)
                for f in files:
                    d = reach_into(L, hull(pkg, f), span)
                    if d is not None and d.max() > SEAT_M and (worst is None or d.max() > worst[0]):
                        worst = (float(d.max()), a, na, b, nb, P[int(d.argmax())].round(4).tolist())
    return worst


def videos(p: Path, rows: list) -> None:
    home = p / "system" / "isaac"
    for src, dst in [(home / "results" / f"{r['id']}__module.mp4", (p / r["package"]).parent / "isaac" / "motion.mp4") for r in rows if r["package"]] \
            + [(home / "results" / "system.mp4", home / "workflow.mp4")]:
        if src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)


ROOT = Path(__file__).resolve().parents[1]
RUNNER = SIM / "simulator" / "isaac_motion.py"
TOOLS = ("flow/system.py", "flow/motion.py", "flow/arm.py", "flow/reach.py", "1_concept/concept.py", "2_cad/integrate.py", "3_sim/simulator/isaac_motion.py",
         "3_sim/eval/cadtwin_eval/isaac_job.py", "3_sim/eval/cadtwin_eval/isaac_package.py")


def code_version(f: Path) -> str | None:
    try:
        return hashlib.sha256(Path(f).read_bytes().replace(bytes([13, 10]), bytes([10]))).hexdigest()[:12]
    except OSError:
        return None


def runner_of(p: Path) -> Path:
    own = Path(p) / "runner" / "isaac_motion.py"
    return own if own.is_file() else RUNNER


def runner_update(p: Path, shared: Path = RUNNER) -> str | None:
    """Bring the project's own runner up to changes of the shared runner made since it was copied (git merge-file)."""
    own, base = Path(p) / "runner" / "isaac_motion.py", Path(p) / "runner" / "base.py"
    if not own.is_file() or not base.is_file() or code_version(base) == code_version(shared):
        return None
    tmp = [own.with_name(f"{n}.tmp") for n in ("own", "base", "shared")]
    for f, t in zip((own, base, Path(shared)), tmp):
        t.write_bytes(f.read_bytes().replace(bytes([13, 10]), bytes([10])))
    new = tmp[2].read_bytes()
    try:
        r = subprocess.run(["git", "merge-file", "-p", *map(str, tmp)], capture_output=True, stdin=subprocess.DEVNULL)
    finally:
        for t in tmp:
            t.unlink(missing_ok=True)
    if r.returncode:
        return "the shared runner changed where this project's runner was changed too: the project's runner runs as it is"
    own.write_bytes(r.stdout)
    base.write_bytes(new)
    return "the project's runner took in the changes of the shared runner"


def tools_version(root: Path = ROOT, robots: Path | None = None) -> str:
    files = [Path(root) / f for f in TOOLS] + (sorted([*Path(robots).glob("*/robot.json"), *Path(robots).glob("_tools/*.json")]) if robots else [])
    return hashlib.sha256("|".join(f"{f.name}:{code_version(f)}" for f in files).encode()).hexdigest()[:12]


def owners(job: dict, got: dict) -> dict:
    out = {e["name"]: dict(e["owners"]) for e in job.get("entries") or [] if e.get("owners")}
    for name, r in (got.get("entries") or {}).items():
        if isinstance(r, dict) and r.get("owners"):
            out[name] = dict(r["owners"])
    return out


def cut_turns(s: dict) -> list:
    out = []
    for m in s.get("moves") or []:
        if m.get("turn_of") is not None and m.get("to") != m.get("from") and m["turn_of"] != m["from"]:
            share = (m["to"] - m["from"]) / (m["turn_of"] - m["from"])
            out.append({"module": m.get("module"), "joint": m.get("joint"), "shown": round(abs(m["to"] - m["from"]), 6), "whole": round(abs(m["turn_of"] - m["from"]), 6),
                        "shown_s": m["seconds"], "whole_s": m.get("turn_s") or round(m["seconds"] / share, 3)})
    return out


def whole_seconds(s: dict) -> float:
    cut = cut_turns(s)
    if not cut:
        return s["seconds"]
    ends = max((m.get("start_s") or 0.0) + (m.get("seconds") or 0.0) for m in s["moves"])
    return round(max(s["seconds"], ends + sum(c["whole_s"] - c["shown_s"] for c in cut)), 2)


def report(p: Path, version: str | None) -> dict | None:
    home = p / "system" / "isaac"
    try:
        got, job = RI.read_json(home / "results" / "motion_report.json"), RI.read_json(home / "job" / "job.json")
    except (OSError, ValueError):
        return None
    try:
        steps = RI.read_json(p / "system" / "workflow.json").get("steps") or []
    except (OSError, ValueError):
        steps = []
    steps = [s for s in steps if isinstance(s.get("start_s"), (int, float)) and isinstance(s.get("seconds"), (int, float)) and s.get("n") is not None]
    of = (got.get("of") or {}).get("system") if isinstance(got.get("of"), dict) else None
    same = of is None or (got["of"].get("job") == (job.get("of") or {}).get("job"))
    ran_by, runner = got.get("runner"), code_version(runner_of(p))
    if of is not None and of == version:
        try:
            videos(p, RI.read_json(p / "system" / "scene.json").get("modules") or [])
        except (OSError, ValueError):
            pass
    if (job.get("of") or {}).get("system") != of or not same:
        job = {"entries": [{"name": n} for n in got.get("entries") or {}]}
    own, cut, noise = owners(job, got), None, None
    ran, skipped, failed, events = [], [], [], []
    for e in job.get("entries") or []:
        name, r = e["name"], (got.get("entries") or {}).get(e["name"])
        if r is None:
            skipped.append({"what": name, "why": "the run ended before this entry" if got.get("status") != "complete" else "not in the report"})
        elif r.get("status") not in ("complete", "incomplete"):
            failed.append({"what": name, "kind": "entry", "why": (str(r.get("exception") or "").strip().splitlines() or [f"stopped at: {r.get('status')}"])[-1][:300]})
        else:
            holds, D, K = (r.get("transfer") or {}).get("holds") or [], r.get("drives") or {}, r.get("carries") or {}
            C, L, level, cuts = r.get("collisions") or {}, r.get("loose") or {}, D.get("level") or "kinematic", r.get("windows") or []
            noise = C.get("noise_mm", noise)

            def plan_s(t, cuts=cuts):
                at = 0.0
                for a, b in cuts if t is not None else ():
                    if t <= at + b - a + 1e-6:
                        return round(a + t - at, 3)
                    at += b - a
                return t

            def whose(x, name=name):
                mid = x.get("module") or (own.get(name) or {}).get(x.get("urdf"))
                return {"module": mid, **({} if mid else {"unmapped": True}), "entry": name, "articulation": x.get("urdf"),
                        **{k: x[k] for k in ("row", "operation") if x.get(k) is not None}}

            def where(row, t):
                s = row_at(steps, t) if t is not None and row.get("row") is None and steps else None
                return {**row, **({"row": s["n"], **({"operation": s["operation"]} if s.get("operation") else {})} if s else {})}

            def sort(x, row, words):
                ok, why = x.get("ok"), str(x.get("why") or words)
                if ok is True:
                    ran.append({**row, "result": words})
                elif ok is False:
                    failed.append({**row, "why": why})
                elif x.get("event"):
                    events.append({**row, "why": why})
                else:
                    skipped.append({"what": row["what"], "why": why})
            cut = (cuts or cut) if name == "system" else cut
            failed += [{"what": f"{name}: joint {n}", "level": "kinematic", "kind": "joint_not_found", "joint": str(n).split("/", 1)[-1],
                        **whose({"urdf": str(n).split("/", 1)[0]}),
                        "why": "the stage Isaac Sim made of the model has no joint that answers to this name: it was not driven"}
                       for n in D.get("not_found") or []]
            for h in holds:
                row = where({"what": f"{name}: {h.get('item')} held by {h.get('link')}", "level": "dynamic", "kind": "hold", "item": h.get("item"), "entry": name,
                             "t": plan_s(h.get("t1")), "at": "set_down" if h.get("gripped") and h.get("set_down_ok", True) is not True else "grip",
                             **{k: h[k] for k in ("slip_mm", "turn_deg", "set_down_error_mm", "tilt_deg", "at_rest") if h.get(k) is not None}}, plan_s(h.get("t0")))
                sort(h, row, str(h.get("result")) + (f", slip {h['slip_mm']} mm" if h.get("slip_mm") is not None else ""))
            for x in K.get("attach") or []:
                row = where({"what": f"{name}: {x.get('item')} goes with {x.get('to')} from {x.get('t0')} s" + (f" to {x['t1']} s" if x.get("t1") is not None else ""),
                             "level": "kinematic", "kind": "attach", "item": x.get("item"), "entry": name, "t": plan_s(x.get("t0")),
                             **{k: x[k] for k in ("off_mm", "tilt_deg", "against") if x.get(k) is not None},
                             **({"with": x["to"]["item"]} if isinstance(x.get("to"), dict) and x["to"].get("item") else {})}, plan_s(x.get("t0")))
                sort(x, row, str(x.get("result")) + (f" ({x['note']})" if x.get("note") else ""))
            for x in K.get("expect") or []:
                row = {"what": f"{name}: row {x.get('row')}: {x.get('item')} after it is set down", "level": "kinematic" if x.get("held") else "dynamic",
                       "kind": "expect", "row": x.get("row"), "item": x.get("item"), "entry": name, "t": plan_s(x.get("t")),
                       **{k: x[k] for k in ("error_mm", "tilt_deg", "yaw_deg", "at_rest") if x.get(k) is not None}}
                sort(x, row, f"{x.get('error_mm')} mm from where the replay puts it, tilted {x.get('tilt_deg')} deg" + (", fixed to what carries it" if x.get("held") else ""))
            moved = D.get("moves") or []
            if moved:
                ran.append({"what": f"{name}: {len(moved)} joint moves of the workflow", "level": level, "entry": name,
                            "result": f"{sum(bool(m.get('reached')) for m in moved)} reached their targets" + (f"; drive limits: {D.get('limits')}" if D.get("limits") else "")})
                for m in moved:
                    if m.get("ok") is not True:
                        sort(m, {"what": f"{name}: {m.get('urdf')}/{m.get('joint')} to {m.get('to')}", "level": m.get("level") or level, "kind": "move",
                                 **whose(m), "joint": m.get("joint"), "t": plan_s(m.get("start_s")),
                                 **{k: m[k] for k in ("from", "to", "travel", "shortfall", "effort_limit", "touched", "ran") if m.get(k) is not None}},
                             f"ended {m.get('error')} from its target")
                skipped += [{"what": f"{name}: {m.get('urdf')}/{m.get('joint')} to {m['turn_of']}", "kind": "partial", **whose(m), "joint": m.get("joint"),
                             "asked": m["turn_of"], "ran": m.get("to"),
                             "why": f"of the turn from {m.get('from')} to {m['turn_of']} the job ran the part to {m.get('to')} ({m.get('seconds')} s); "
                                    "the rest was not run, so what ran does not show the whole turn"} for m in moved if m.get("turn_of") is not None]
            pressed = (r.get("pressed") or {}).get("rows") or []
            if pressed:
                ran.append({"what": f"{name}: {len(pressed)} joints another module presses", "level": "dynamic", "entry": name,
                            "result": f"{sum(x.get('ok') is True for x in pressed)} taken where the plan has them and back at their home"})
                for x in pressed:
                    if x.get("ok") is not True:
                        sort(x, {"what": f"{name}: {x.get('urdf')}/{x.get('joint')} pressed to {x.get('to')}", "level": "dynamic", "kind": "pressed",
                                 **whose(x), "joint": x.get("joint"), "t": plan_s(x.get("t0")),
                                 **{k: x[k] for k in ("to", "reached", "end") if x.get(k) is not None}}, "not taken there by the press")
            for x in D.get("infeasible") or []:
                sort(x, {"what": f"{name}: {x.get('urdf')}/{x.get('joint')}: the {x.get('kind')} at {x.get('start_s')} s", "level": "kinematic", "kind": "command",
                         **whose(x), "joint": x.get("joint"), "t": plan_s(x.get("start_s")), "peak_speed": x.get("peak_speed"), "velocity_limit": x.get("velocity_limit")},
                     str(x.get("why")))
            for w in D.get("waves") or []:
                row = {"what": f"{name}: {w.get('urdf')}/{w.get('joint')} swings {w.get('amplitude')} at {w.get('frequency_hz')} Hz for {w.get('seconds')} s",
                       "level": w.get("level") or level, "kind": "wave", **whose(w), "joint": w.get("joint"), "t": plan_s(w.get("start_s"))}
                o = w.get("orbit") or {}
                sort(w, row, f"measured {w.get('achieved')} at {w.get('achieved_hz')} Hz over {w.get('judged_s')} s" + (
                    f"; with {o.get('with')} a circle of radius {o.get('radius')}, {o.get('turns')} turns for {o.get('turns_expected')}" if o else ""))
                if w.get("not_run_s"):
                    skipped.append({"what": row["what"], "kind": "partial", **whose(w), "joint": w.get("joint"), "asked": w.get("planned_s"), "ran": w.get("seconds"),
                                    "why": f"{w['not_run_s']} s of the {w.get('planned_s')} s of the plan were not run"})
            for m in D.get("mimic") or []:
                sort(m, {"what": f"{name}: {m.get('urdf')}/{m.get('joint')} goes with {m.get('leader')}", "level": m.get("level") or level, "kind": "mimic",
                         **whose(m), "joint": m.get("joint"), "leader": m.get("leader"), "t": plan_s(m.get("start_s"))},
                     f"moved {m.get('moved')} for {m.get('expected')} ({m.get('by')})" + (f", its leader {m['leader_moved']}" if m.get("leader_moved") is not None else ""))
            skipped += [{"what": f"{name}: the {n} links of {u} against each other", **whose({"urdf": u}),
                         "why": "they are fixed to each other in the maker's model and move as one body"} for u, n in (r.get("one_body") or {}).items()]
            skipped += [{"what": f"{name}: {x['a']} with {x['b']}", "kind": "fixed", **whose({"urdf": next((y.partition("/")[0] for y in (x["a"], x["b"]) if "/" in y and ":" not in y), None)}),
                         "why": f"both are fixed to the world, so neither can push the other; their collision shapes overlap by {x['penetration_mm']:g} mm"}
                        for x in C.get("fixed") or []]
            for x in C.get("rows") or []:
                urdf = next((str(y).partition("/")[0] for y in (x.get("a"), x.get("b")) if y and "/" in str(y) and ":" not in str(y)), None)
                item = next((str(y)[5:] for y in (x.get("a"), x.get("b")) if str(y).startswith("item:")), None)
                row = where({"what": f"{name}: {x.get('a')} with {x.get('b')}" if x.get("b") else f"{name}: {x.get('a') or x.get('kind')}", "level": "dynamic",
                             "kind": x.get("kind"), **whose({"urdf": urdf, **{k: x[k] for k in ("module", "row", "operation") if x.get(k) is not None}}),
                             "t": plan_s(x.get("first_s")), **({"item": item} if item else {}),
                             **{k: x[k] for k in ("a", "b", "kinds", "penetration_mm", "rest_penetration_mm", "as_built", "force_n", "first_s", "last_s", "deepest_s",
                                                  "carried", "max_mm", "links") if x.get(k) is not None}}, plan_s(x.get("first_s")))
                sort(x, row, str(x.get("why")))
            for x in L.get("rows") or []:
                if x.get("ok") is not True:
                    sort(x, {"what": f"{name}: loose part {x.get('urdf')}", "level": "dynamic", "kind": "loose_part", **whose({"urdf": x.get("urdf"), "module": x.get("module")}),
                             "t": plan_s(x.get("max_at_s")),
                             **{k: x[k] for k in ("end_mm", "max_mm", "max_at_s", "tilt_deg", "drop_mm", "settle_mm", "settle_tilt_deg", "module_back") if x.get(k) is not None}},
                         str(x.get("why")))
            if L.get("rows"):
                ran.append({"what": f"{name}: {L.get('parts')} loose parts of the modules", "level": "dynamic", "entry": name,
                            "result": f"{sum(x.get('ok') is True for x in L['rows'])} stayed where they rested" + (f"; {len(L['skipped'])} not read" if L.get("skipped") else "")})
            failed += [{"what": f"{name}: {x.get('body')}", "level": "dynamic", "kind": "blowup", "entry": name, "t": plan_s(x.get("t_s")), "speed_m_s": x.get("speed_m_s"),
                        "why": str(x.get("why"))} for x in r.get("blowup") or []]
            failed += [{"what": f"{name}: {x.get('part')}", "level": "dynamic", "kind": "run", "entry": name, "why": str(x.get("why"))} for x in r.get("errors") or []]
            if r.get("stopped"):
                failed.append({"what": f"{name}: the run", "level": "dynamic", "kind": "run", "entry": name, "t": plan_s(r["stopped"].get("t")),
                               "why": f"the run stopped at {r['stopped'].get('t')} s, before the plan ended: {r['stopped'].get('why')}"})
            takes = {(x.get("urdf"), x.get("link"), x.get("item")) for x in e.get("apart") or [] if x.get("takes")}
            skipped += [{"what": f"{name}: contact of {x.get('link')} with {x.get('item')}",
                         "why": "not simulated: the body takes this item and reaches into it, and the simple shape the simulator gives the item "
                                "has no opening for it" if (x.get("urdf"), x.get("link"), x.get("item")) in takes else
                                "not simulated: the body works on an item that stands on this one, and the simple shape the simulator gives "
                                "the item cannot say whether they meet"}
                        for x in r.get("apart") or []]
            if not holds and not moved and not K:
                n = sum(len(g) for _, g in r.get("plan") or [])
                ran.append({"what": f"{name}: {n} joints moved through their ranges" + (", each alone; the batch moves the others" if n < len(r.get("moving") or []) else ""),
                            "level": level, "entry": name,
                            "result": "complete" + ("" if r.get("video") else ", no video")})
        skipped += [{"what": f"{name}: {x}", "why": "not part of the Isaac job"} for x in e.get("left_out") or []]
    again = ": run the job again, or read it again (isaac), which judges its recordings with the runner as it is"
    note = ("the result does not say which version of the system it ran" if of is None else
            f"the result was made from version {of} of the system; the system is now {version}: run the job again" if of != version else
            "the result is that of an earlier job of this system: the job has been written again since and asks or expects something else. "
            "Run the job again" if not same else
            "the result does not say which runner moved and judged it" + again if ran_by is None else
            f"the result was moved and judged by runner {ran_by}; the runner is now {runner}" + again if ran_by != runner else None)
    released, hard = [], len(failed)
    if events:
        import review as REV
        for k, x in enumerate(events, 1):
            x["id"] = f"E{k:02d}"
        verdicts, record = {}, None
        if note is None:
            try:
                model = RI.read_json(p / "project.json").get("model")
            except (OSError, ValueError, AttributeError):
                model = None
            verdicts, record = REV.isaac(p, model, events, print, noise)
        for x in events:
            v = verdicts.get(x["id"])
            x["review"] = {"verdict": v["verdict"], "reason": v["reason"], "record": record} if v else {
                "verdict": None, "reason": "no review: the result is not that of the assets as they are now" if note else
                "no review (off, no model of the project, or no answer): what the code found stands"}
            if v and v["verdict"] == "not_a_violation":
                released.append({**x, "released": {"by": "review agent", "reason": v["reason"], "record": record}})
            else:
                failed.append({**x, "why": x["why"] + (f". The review agent: {v['reason']}" if v else "")})
    try:
        cmp_ = RI.read_json(home / "compare.json")
        cmp_ = {k: cmp_.get(k) for k in ("of", "applicable", "note", "counts")} if isinstance(cmp_, dict) and (cmp_.get("of") or {}).get("system") == of else None
    except (OSError, ValueError):
        cmp_ = None
    out = {"schema": "cadtwin.isaac.v1", "of": of, "runner": ran_by, "current": note is None, **({"note": note} if note else {}),
           **({"rejudged": got["rejudged"]} if got.get("rejudged") else {}),
           **({"windows": cut} if cut else {}), "seconds": got.get("wall_s"), "noise_mm": noise, **({"compare": cmp_} if cmp_ else {}),
           "counts": {"ran": len(ran), "skipped": len(skipped), "events": len(events), "released": len(released), "failed": len(failed), "hard_failures": hard},
           "ran": ran, "skipped": skipped, "events": events, "released": released, "failed": failed,
           "levels": "kinematic = positions only (an item fixed to what carries it, a joint held by test gains); dynamic = forces are in it "
                     "(a friction grip, an item left to gravity, a joint driven within the effort limit of the model)",
           "verdicts": "every row goes by the runner's `ok`: True ran, False failed (the run or the stage, no review releases it), None an event: the "
                       "code noticed something above the simulator's noise and holds no verdict; the review agent says violation (failed) or "
                       "not_a_violation (released); without an answer the finding stands as failed"}
    RI.write_json(home / "report.json", out)
    return out


read_run = report

JUDGED = ("drives", "pressed", "carries", "transfer", "collisions", "loose", "blowup", "errors")
MOVED = ("rest_s", "hz", "arms", "grasp", "fingers", "asset", "pad_offset_mm")


def rejudge(p: Path) -> list[str]:
    """Judge a returned run again with the current runner when only the runner changed (no Isaac Sim)."""
    res_dir, job = p / "system" / "isaac" / "results", p / "system" / "isaac" / "job" / "job.json"
    got, runner = RI.read_json(res_dir / "motion_report.json"), code_version(runner_of(p))
    old = got.get("runner")
    if not old or old == runner or not job.is_file():
        return []
    of, jof = got.get("of") or {}, RI.read_json(job).get("of") or {}
    if not of.get("system") or (of.get("system"), of.get("job")) != (jof.get("system"), jof.get("job")):
        return []
    entries = {n: e for n, e in (got.get("entries") or {}).items() if isinstance(e, dict) and (res_dir / f"{n}_timeline.json").is_file()}
    if not entries:
        return []
    found = {}
    for name in entries:
        r = subprocess.run([sys.executable, "-I", str(runner_of(p)), "--rejudge", str(res_dir / f"{name}_timeline.json"), str(job)], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
        try:
            found[name] = json.loads(r.stdout)
        except ValueError:
            raise RuntimeError(f"the runner could not judge {name} again: {(r.stderr.strip().splitlines() or ['no output'])[-1][:300]}") from None
        if found[name].get("windows") != entries[name].get("windows"):
            raise RuntimeError(f"only a part of {name} was run, and the job as it ran is not beside its recording: system/isaac/results/job.json")
    shutil.copy2(res_dir / "motion_report.json", res_dir / f"motion_report_judged_by_{old}.json")
    for name, f in found.items():
        e = entries[name]
        for part in JUDGED:
            if part == "transfer":
                e[part] = {**{k: v for k, v in (e.get(part) or {}).items() if k in MOVED}, **(f.get(part) or {})}
                if not e[part]:
                    e.pop(part)
            elif part in f:
                e[part] = f[part]
            else:
                e.pop(part, None)
        e.update({k: f[k] for k in ("verdicts", "failed_rows", "events") if k in f})
    es = got["entries"].values()
    got.update(runner=runner, failed_entries=[n for n, e in got["entries"].items() if isinstance(e, dict) and (e.get("status") != "complete" or e.get("failed_rows"))],
               failed_rows=sum(e.get("failed_rows") or 0 for e in es if isinstance(e, dict)), events=sum(e.get("events") or 0 for e in es if isinstance(e, dict)),
               rejudged={"moved_by": old, "judged_by": runner, "time": RI.now(), "entries": sorted(found),
                         "before": f"motion_report_judged_by_{old}.json"})
    RI.write_json(res_dir / "motion_report.json", got)
    return sorted(found)


RESULTS = {"pass": "every check its plan names as the test of what counts as met (`checks`) ran on the versions judged here and passed, the "
                    "plan was stated for the criterion as it stands, and it leaves nothing uncovered (`how`: tool, with `checked` saying how "
                    "far that goes: records = statements and sums, positions = geometry and the replay of the batch without forces, forces = "
                    "a run in the simulator); or the person accepted that stage on the versions and the criterion judged here (`how`: person)",
           "fail": "a check that speaks to it failed",
           "error": "a check or a run that speaks to it did not finish, so it says nothing either way",
           "not_run": "none of the checks its plan names has looked at it yet; with `outside`, it is shown by a test on the real device, "
                      "which this project does not carry out",
           "inconclusive": "it could not be decided: its plan names no check that tests what counts as met, or was not stated again after "
                           "the criterion changed; a named check has not run, or leaves a part uncovered; something it rests on is open or "
                           "only stated; a check was made before the criterion changed; or it was accepted in the person's place or on "
                           "another version"}
LINKS = {"linked": "every thing the modules need for it is carried by parts of their CAD", "partly_linked": "some of them are, some are not yet",
         "not_linked": "no part of a CAD names it, or the CAD is not made yet", "no_cad": "no module that needs a CAD carries it"}
LEVEL = {"record": "records", "sum": "records", "geometry": "positions", "process": "positions", "motion": "positions", "cad": "positions",
         "replay": "positions", "simulation": "forces"}


def read(f) -> dict:
    try:
        return RI.read_json(f)
    except (OSError, ValueError):
        return {}


def decisions(p: Path) -> list:
    try:
        return [json.loads(x) for x in (p / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return []


def verification(p: Path, d: dict, doc: dict, checks: list, steps: list, version: str | None, write: bool = True) -> dict:
    import run as FLOW
    C = FLOW.concept_tool()
    stages, mods = doc.get("stages") or {}, {m["id"]: m for m in doc.get("modules") or []}
    cv = (stages.get("concept") or {}).get("version")
    home = p / "system" / "isaac"
    came, state = read(home / "report.json"), read(home / "state.json")
    isaac = came if version and came.get("of") == version and came.get("current", True) else {}
    broke = state.get("status") == "failed" and (state.get("from") or {}).get("system") == version and not isaac
    said = decisions(p)
    work = {i: f"{m['folder']}/{doc['model']}/work" for i, m in mods.items() if m.get("folder") and m.get("cad")}
    cad = {i: (read(p / w / "trace.json"), read(p / w / "cad_check.json")) for i, w in work.items()}
    step_of = {w.get("n"): w.get("requirement") for w in d.get("workflow") or []}
    parent = {r["id"]: r.get("parent") for r in d.get("requirements") or [] if r.get("id")}

    def rows_of(rid, seen=()):
        mine_ = [s for s in steps if step_of.get(s.get("step")) == rid]
        if mine_ or not parent.get(rid) or rid in seen:
            return mine_, None
        rows_, via = rows_of(parent[rid], (*seen, rid))
        return rows_, (via or parent[rid]) if rows_ else None

    def last(stage, module):
        m = mods.get(module) or {}
        return FLOW.standing(said, stage, module, cv if stage == "concept" else (m.get(stage) or {}).get("version"),
                             stage == "sim" and bool((m.get("sim") or {}).get("stale")))
    accepted = [x for x in [last("concept", None), *(last(s, i) for i, m in mods.items() if m.get("cad") for s in ("cad", "sim"))] if x]
    made = {(x["stage"], x["module"]): x["requirements"] for x in accepted if x["current"]}
    out = []
    for r in d.get("requirements") or []:
        v = r.get("verify") or {}
        names = [x for x in v.get("checks") or [] if x in C.CHECKS]
        ev = [{"stage": "concept", "check": c["id"], "kind": c.get("kind") or "record", "version": cv, "reason": str(c.get("reason"))[:240],
               "file": "concept/design.json", **({"name": c["test"]} if c.get("test") else {}), **({"value": c["value"]} if c.get("value") is not None else {}),
               "status": "stated" if r["group"] == "safety" and c["status"] == "pass" and (c.get("kind") or "record") == "record" else c["status"]}
              for c in d.get("checks") or [] if c.get("requirement") == r["id"] or (c.get("test") == "batch_end" and "batch_end" in names)]
        mine = [m for m in d.get("modules") or [] if r["id"] in (m.get("requirements") or [])]
        derived = []
        for m in mine:
            t, found = cad.get(m["id"]) or ({}, {})
            needs = [q for q in m.get("requires") or [] if isinstance(q, dict) and r["id"] in (q.get("from") or [])]
            ids = {r["id"], *(q["id"] for q in needs)}
            parts = [x for x in t.get("parts") or [] if isinstance(x, dict)]
            open_ = {x.get("requirement"): str(x.get("why"))[:240] for x in t.get("unresolved") or [] if isinstance(x, dict)}
            for q in needs or ([{"id": r["id"], "text": r.get("text")}] if any(r["id"] in (x.get("requirements") or []) for x in parts) else []):
                on = [x.get("id") for x in parts if q["id"] in (x.get("requirements") or [])]
                derived.append({"id": q["id"], "module": m["id"], "text": q.get("text"), "parts": on,
                                "status": "unresolved" if q["id"] in open_ else "linked" if on else "not_linked", "why": open_.get(q["id"]),
                                **({k: q[k] for k in ("accept", "verify", "rev") if q.get(k)})})
            if not t:
                continue
            base = {"stage": "cad", "module": m["id"], "kind": "cad", "version": mods[m["id"]]["cad"].get("version"), "file": f"{work[m['id']]}/trace.json"}
            was = made.get(("cad", m["id"]))
            want = {r["id"]: C.crit_hash(r), **{q["id"]: C.need_hash(q) for q in needs}}
            n = sum(1 for x in parts if ids & set(x.get("requirements") or []))
            if n or len(ids) > 1:
                ev.append({**base, "check": "parts", "status": "pass" if n else "unknown", "kind": "record",
                           "reason": f"{n} parts of the CAD name it or what {m['id']} needs for it ({', '.join(sorted(ids))})"})
            for x in t.get("margins") or []:
                if isinstance(x, dict) and x.get("requirement") in ids:
                    read_ = all(isinstance(x.get(k), (int, float)) for k in ("needs", "has")) and x.get("sense") in ("at_least", "at_most")
                    short = read_ and ((x["has"] < x["needs"]) if x["sense"] == "at_least" else (x["has"] > x["needs"]))
                    both = {r["id"], x["requirement"]}
                    old = None if short else "no acceptance of this CAD stands for the version judged here" if was is None else \
                        "the acceptance of this CAD does not say what counted as met for it" if both - set(was) else \
                        "worked out before what counts as met was written as it stands now" if any(was[i] != want[i] for i in both) else None
                    ev.append({**base, "check": "margin", "name": "margin",
                               "status": "fail" if short else "unknown" if old or not read_ or x.get("basis") == "open" else "pass",
                               "needs": x.get("needs"), "has": x.get("has"), "unit": x.get("unit"), **({"value": x["has"]} if read_ else {}),
                               "reason": f"{x.get('what')}: needs {'at least' if x.get('sense') == 'at_least' else 'at most'} {x.get('needs')} "
                                         f"{x.get('unit') or ''}, the design has {x.get('has')} [{x.get('basis')}]" + (f"; {old}" if old else "")})
            ev += [{**base, "check": "unresolved", "status": "unknown", "reason": why} for i, why in open_.items() if i in ids]
            look = {**base, "file": f"{work[m['id']]}/cad_check.json"}
            if found.get("reads") is None and found.get("problems"):
                ev.append({**look, "check": "check of the CAD", "status": "error", "reason": "; ".join(map(str, found["problems"][:2]))})
            elif found.get("problems"):
                ev.append({**look, "check": "check of the CAD", "status": "unknown",
                           "reason": f"the CAD of {m['id']} has open findings: " + "; ".join(found["problems"][:4])})
            if r["group"] == "safety":
                row = next((x for x in found.get("criteria") or [] if x.get("id") == "safety"), None)
                if row:
                    ev.append({**look, "check": "safety notes", "status": row["status"], "kind": "record",
                               "reason": "the safety notes of the description are answered by parts or cautions of the CAD" if row["status"] == "stated"
                               else "safety notes of the description are not answered, or were not looked at"})
        if v.get("at") == "sim" or "model" in names:
            for m in mine:
                s = (mods.get(m["id"]) or {}).get("sim") or {}
                if s.get("verdict"):
                    ev.append({"stage": "sim", "module": m["id"], "check": "model", "name": "model", "kind": "record", "version": s.get("version"), "file": s.get("report"),
                               "status": "pass" if s["verdict"]["verified"] else "unknown", "reason": "; ".join(s["verdict"]["open"][:3]) or "nothing is open"})
        if r["group"] == "space" or "layout" in names:
            ev += [{"stage": "system", "check": c["id"], "name": "layout", "kind": "geometry", "version": version, "status": c["status"],
                    "reason": str(c["reason"])[:240], "file": "system/scene.json"}
                   for c in checks if c.get("check") in ("inside_space", "under_height_limit", "clear_of_each_other")]
        if "end_state" in names:
            ev += [{"stage": "system", "check": c["id"], "name": "end_state", "kind": "replay", "version": version, "status": c["status"],
                    "reason": str(c["reason"])[:240], "file": "system/scene.json"} for c in checks if c.get("check") == "end_state"]
        if "time" in names:
            per, least = C.TIME_UNITS.get(r.get("unit")), v.get("sense") == "at_least"
            whole = v.get("span") == "batch"
            timed = [s for s in steps if isinstance(s.get("seconds"), (int, float))
                     and (isinstance(s.get("start_s"), (int, float)) if whole else s.get("operation") in (v.get("operations") or []))]
            if timed and per and isinstance(r.get("limit"), (int, float)) and v.get("sense") in C.SENSES:
                want = r["limit"] * per
                got = round(max(s["start_s"] + s["seconds"] for s in timed) - min(s["start_s"] for s in timed)
                            + sum(whole_seconds(s) - s["seconds"] for s in timed), 2) if whole else (min if least else max)(whole_seconds(s) for s in timed)
                longer = [s["n"] for s in timed if cut_turns(s)]
                ev.append({"stage": "system", "check": "time", "name": "time", "kind": "replay", "version": version, "file": "system/workflow.json", "value": got,
                           "status": "pass" if (got >= want - 1e-6 if least else got <= want + 1e-6) else "fail",
                           "reason": (f"the {len(timed)} rows of the batch last {got:g} s from the first to the end of the last; " if whole else
                                      f"{len(timed)} rows of {', '.join(v['operations'])}: the {'shortest' if least else 'longest'} lasts {got:g} s; ")
                           + f"the requirement asks for {'at least' if least else 'at most'} {want:g} s"
                           + (f"; rows {', '.join(map(str, longer[:6]))} have a turn the replay shows in part: the time of the whole turn is counted" if longer else "")})
            elif steps:
                ev.append({"stage": "system", "check": "time", "name": "time", "kind": "replay", "version": version, "file": "system/workflow.json",
                           "status": "unknown", "reason": "the replay has no row of the operations the plan names, or the requirement has no limit in s, min or h"})
        rows, via = rows_of(r["id"])
        named = sorted({str(s.get("step")) for s in rows}) if via else []
        told = f" (rows of {'step' if len(named) == 1 else 'steps'} {', '.join(named)}, which {'names' if len(named) == 1 else 'name'} {via}, of which this derives)" if via else ""
        if rows:
            n = {k: sum(s["state"] == k for s in rows) for k in ("shown", "collides", "missing")}
            bad = [c for c in checks if (c.get("select") or {}).get("row") in {s["n"] for s in rows} and c["status"] != "pass"]
            short = [f"row {s['n']} {c['joint']} ({c['shown']:g} of {c['whole']:g} rad)" for s in rows for c in cut_turns(s) if c["shown"] < 2 * math.pi - 1e-6]
            ev.append({"stage": "system", "check": "replay", "name": "replay", "kind": "replay", "version": version, "file": "system/workflow.json",
                       "status": "fail" if n["collides"] or n["missing"] or any(c["status"] == "fail" for c in bad) else "unknown" if bad or short else "pass",
                       "reason": f"{len(rows)} rows of the batch carry it out{told}: {n['shown']} shown, {n['collides']} run into something, {n['missing']} "
                                 "not carried out by the assets" + (f"; checks not passed: {', '.join(c['id'] for c in bad[:8])}" if bad else "")
                                 + (f"; shown in part only, less than one turn of a longer one: {'; '.join(short[:4])}" if short else "")})
        if (v.get("at") == "isaac" or "run" in names) and (isaac or broke):
            rn, mi = {s["n"] for s in rows}, {m["id"] for m in mine}
            mine_, stop = [[x for x in isaac.get(k) or [] if x.get("row") in rn or (x.get("kind") in ("move", "wave", "mimic", "command", "joint_not_found", "contact",
                                                                                                      "arm_track", "loose_part", "blowup") and x.get("module") in mi)]
                           for k in ("ran", "failed")], \
                [x for x in isaac.get("failed") or [] if x.get("kind") == "entry"]
            part = [x for x in isaac.get("skipped") or [] if x.get("kind") == "partial" and (x.get("row") in rn or (x.get("row") is None and x.get("module") in mi))]
            win = isaac.get("windows") or []
            beyond = [s["n"] for s in rows if win and isinstance(s.get("start_s"), (int, float))
                      and not any(a - 1e-6 <= s["start_s"] and s["start_s"] + (s.get("seconds") or 0.0) <= b + 1e-6 for a, b in win)]
            ev.append({"stage": "isaac", "check": "run", "name": "run", "version": version,
                       "kind": "simulation" if any(x.get("level") == "dynamic" for k in mine_ for x in k) else "motion",
                       "file": "system/isaac/report.json" if isaac else "system/isaac/runner.log",
                       "status": "error" if broke or stop else "fail" if mine_[1] else "unknown" if part or beyond else "pass" if mine_[0] else "unknown",
                       "reason": str(state.get("note")) if broke else f"the run stopped: {stop[0].get('why')}" if stop else
                       f"of what the run reports for its rows and its modules{told}, {len(mine_[0])} passed and {len(mine_[1])} failed"
                       + ("" if mine_[0] or mine_[1] else ": the run says nothing about them")
                       + (f"; run in part only, which does not show the whole: {'; '.join(str(x.get('why')) for x in part[:3])}" if part else "")
                       + (f"; rows {', '.join(map(str, beyond[:8]))} lie outside what the job ran (a job cut out of the plan)" if beyond else ""),
                       **({"partial": True} if part or beyond else {})})
        drawn = [m for m in mine if m.get("needs_cad")]
        has = [x for x in derived if x["status"] == "linked"]
        link = {"status": "no_cad" if not drawn else "linked" if derived and len(has) == len(derived) else "partly_linked" if has else "not_linked",
                "modules": [m["id"] for m in mine], "derived": derived}
        states, tests = [e["status"] for e in ev], [e for e in ev if e.get("name") in names]
        lacking = [x for x in names if not any(e.get("name") == x for e in ev)]
        bound = bool(names) and v.get("for") == C.crit_hash(r)
        who = [x for x in accepted if x["stage"] == v.get("at") and (x["module"] is None or x["module"] in {m["id"] for m in mine})]
        how, level, outside = None, None, False
        if "fail" in states:
            result, why = "fail", "; ".join(f"{e['stage']} {e['check']}" for e in ev if e["status"] == "fail")
        elif "error" in states:
            result, why = "error", "; ".join(f"{e['stage']} {e['check']}: {e['reason']}" for e in ev if e["status"] == "error")[:300]
        elif v.get("by") == "test" or v.get("at") == "device":
            result, why, outside = "not_run", "shown by a test on the real device, which this project does not carry out", True
        elif v.get("by") == "person":
            mark = C.crit_hash(r)
            if who and all(x["by"] == "person" and x["current"] and x["requirements"].get(r["id"]) == mark for x in who):
                result, why, how = "pass", f"accepted by the person at {v.get('at')}, on the versions and the criterion judged here", "person"
            elif not who:
                result, why = "not_run", f"no acceptance of {v.get('at')} is recorded"
            else:
                stand = sorted({str(x["by"]) for x in who if x["by"] != "person"})
                result, why = "inconclusive", ("accepted in the person's place by " + ", ".join(stand) if stand else
                                               "the acceptance was made on another version: it must be looked at again" if not all(x["current"] for x in who) else
                                               "accepted before what counts as met was written as it stands now: it must be looked at again")
        elif not names:
            result, why = ("not_run", "nothing has looked at it yet") if not ev else \
                ("inconclusive", ("no check of the tools covers what counts as met: " + "; ".join(map(str, v["uncovered"])) if v.get("uncovered") else
                                  "its plan names no check that tests what counts as met (verify.checks)")
                 + f"; {len(ev)} records say where it is carried or what it rests on, and decide nothing")
        elif not bound:
            result, why = "inconclusive", "what counts as met was changed after its checks were chosen: they decide nothing until the plan is stated " \
                                          "for it again (concept --edit with `verify`, or a change request)"
        elif not tests:
            result, why = "not_run", f"its plan names {', '.join(names)}: none of them has looked at it yet"
        elif any(s in ("unknown", "stated") for s in states):
            result, why = "inconclusive", "; ".join(f"{e['stage']} {e['check']}: {e['status']}" for e in ev if e["status"] in ("unknown", "stated"))
        elif lacking:
            result, why = "inconclusive", f"{len(tests)} checks passed; not checked yet: {', '.join(lacking)}"
        elif v.get("uncovered"):
            result, why = "inconclusive", f"{len(tests)} checks passed; no check covers: " + "; ".join(map(str, v["uncovered"]))
        else:
            kinds = {LEVEL.get(e["kind"], "records") for e in tests}
            result, why, how = "pass", f"{len(tests)} checks named by its plan passed ({', '.join(names)})", "tool"
            level = "forces" if "forces" in kinds else "positions" if "positions" in kinds else "records"
        judged = {"requirement": C.req_hash(r), "criterion": C.crit_hash(r), "rev": r.get("rev"), "design": C.core_hash(d),
                  "cad": {m["id"]: mods[m["id"]]["cad"].get("version") for m in mine if (mods.get(m["id"]) or {}).get("cad")},
                  "sim": {m["id"]: mods[m["id"]]["sim"].get("version") for m in mine if (mods.get(m["id"]) or {}).get("sim")},
                  "system": version if any(e["stage"] in ("system", "isaac") for e in ev) else None, "isaac": isaac.get("of")}
        ways = []
        took = (d.get("morph") or {}).get("picks") or {}
        for f in d.get("functions") or [] if d.get("morph") else []:
            if r["id"] not in f["requirements"]:
                continue
            c = next((c for g in d["functions"] for c in g["candidates"] if c["id"] == took.get(f["id"])), None)
            by = (d["morph"].get("realized_by") or {}).get(c["id"], []) if c else []
            ways.append({"id": f["id"], "text": f["text"], "candidates": len(f["candidates"]), "modules": by,
                         "chosen": {"id": c["id"], "name": c["name"], "stands": (c.get("screen") or {}).get("status")} if c else None,
                         "parts": sorted({i for m in by for x in (cad.get(m) or ({}, {}))[0].get("ways") or []
                                          if isinstance(x, dict) and x.get("id") == c["id"] for i in x.get("parts") or []}) if c else []})
        out.append({"id": r["id"], "text": r.get("text"), "group": r.get("group"), "level": r.get("level"), "rev": r.get("rev"),
                    "accept": r.get("accept"), "verify": v or None, "binding": r.get("binding"), "link": link, **({"functions": ways} if ways else {}),
                    "checks": [{"name": x, "stage": C.CHECKS[x][0], "tests": C.CHECKS[x][1],
                                "status": "not_run" if x in lacking else "fail" if any(e["status"] == "fail" for e in tests if e["name"] == x) else
                                "pass" if all(e["status"] == "pass" for e in tests if e["name"] == x) else "unknown"} for x in names],
                    "bound": bound if names else None,
                    "result": result, "how": how, **({"checked": level} if level else {}), **({"outside": True} if outside else {}), "why": why,
                    "judged": judged, "evidence": ev})
    whole = [{"check": c["check"], "id": c["id"], "status": c["status"], "reason": str(c["reason"])[:240]}
             for c in checks if c.get("check") in ("end_state", "workflow_shown", "workflow_complete")]
    probs = problems(p, d, checks, steps, links(p, d, doc, steps), isaac, cad, said, C.digest,
                     {i for i, m in mods.items() if m.get("folder") and FLOW.as_given(p, p / m["folder"], doc["model"])})
    for x in out:
        x["problems"] = [q["id"] for q in probs if x["id"] in q["requirements"]]
    stand = sorted({str(x["by"]) for x in accepted if x["by"] != "person"})

    def given(i):
        try:
            return FLOW.given_cad(p / mods[i]["folder"])
        except (OSError, ValueError, KeyError, TypeError):
            return False
    have = {(x["stage"], x["module"]) for x in accepted}
    lack = [f"{s} {i}" if i else s for s, i in ([] if (stages.get("concept") or {}).get("skipped") else [("concept", None)]) + [
        (s, i) for i, m in mods.items() if m.get("folder") and m.get("cad") for s in ("cad", "sim") if m.get(s) and not (s == "cad" and given(i))]
        if (s, i) not in have]
    doc_ = {"schema": "cadtwin.verification.v1", "time": RI.now(), "of": {"system": version, "tools": tools_version(robots=FLOW.ROBOTS), "concept": cv,
                                                                          "cad": {i: m["cad"].get("version") for i, m in mods.items() if m.get("cad")},
                                                                          "sim": {i: m["sim"].get("version") for i, m in mods.items() if m.get("sim")}},
            "note": "Verification: does the design agree with the request as written, requirement by requirement. `link` says where a "
                    "requirement is in the CAD; `result` says, apart from that, whether it is shown to be met. A result is made against the "
                    "versions in `judged`; when the requirement, the design or the CAD or model of its modules changes, it must be judged again. "
                    "Validation: whether the system serves what the person wants is the person's judgement on the final package; `validation` "
                    "lists the decisions that stand for it.",
            "results": RESULTS, "links": LINKS, **({"selection": selection_state(p, d, cv)} if d.get("morph") else {}),
            "counts": {k: sum(x["result"] == k for x in out) for k in RESULTS}, "linked": {k: sum(x["link"]["status"] == k for x in out) for k in LINKS},
            "requirements": out, "batch": whole, "links_file": "links.json", "problems": probs,
            "isaac": {"of": isaac.get("of"), "current": True, "ran": len(isaac.get("ran") or []), "failed": len(isaac.get("failed") or [])} if isaac else
            {"of": came.get("of"), "current": False, "note": "a run of the simulator lies in the project, made from another version of the "
                                                             "system: it does not count for these assets"} if came else None,
            "validation": {"decisions": accepted, "by_person": sum(x["by"] == "person" for x in accepted), "on_behalf": len(accepted) - sum(x["by"] == "person" for x in accepted),
                           "validated": bool(accepted) and not stand and not lack and all(x["current"] for x in accepted), "missing": lack,
                           "note": ("the stages were accepted by " + ", ".join(stand) + " in the person's place: no person has judged this system" if stand else
                                    "no acceptance is recorded" if not accepted else
                                    "no acceptance is recorded for: " + ", ".join(lack) if lack else
                                    "every stage was accepted by the person" + ("" if all(x["current"] for x in accepted) else
                                                                                 ", some on a version that has changed since"))}}
    if write:
        RI.write_json(p / "system" / "verification.json", doc_)
    return doc_


def selection_state(p: Path, d: dict, cv: str | None) -> dict | None:
    M = d.get("morph") or {}
    if not M:
        return None
    mine = [x for x in decisions(p) if x.get("stage") == "concept"]
    pick = next((x for x in reversed(mine) if x.get("action") == "select"), None)
    acc = next((x for x in reversed(mine) if x.get("action") == "accept"), None)
    asked = ((pick or {}).get("of") or {}).get("picks") or {}
    return {"recommended": M.get("recommended"), "picks": M.get("picks"), "states": M.get("states"), "remaining": len(M.get("remaining") or []),
            "chosen_by": pick.get("by") if pick and asked and all((M.get("picks") or {}).get(f) == c for f, c in asked.items()) else "agent",
            "asked": asked or None,
            "accepted": {"by": acc.get("by"), "time": acc.get("time")} if acc and (acc.get("of") or {}).get("concept") == cv else None}


def links(p: Path, d: dict, doc: dict, steps: list | None = None) -> dict:
    model, mods = doc.get("model"), {m["id"]: m for m in doc.get("modules") or []}
    morph = d.get("morph") or {}
    took, real = morph.get("picks") or {}, morph.get("realized_by") or {}
    cands = {c["id"]: c for f in d.get("functions") or [] for c in f.get("candidates") or []}
    loop = {i: x["id"] for x in d.get("repeats") or [] for i in x["operations"]}

    def nm(x):
        return " ".join(str(x or "").lower().split())
    cad, idx = {}, {"rows": {}, "bodies": {}, "joints": {}}
    for i, m in mods.items():
        if not m.get("folder") or not model:
            continue
        md = p / m["folder"] / model
        t = read(md / "work" / "trace.json")
        c = next((read(f) for f in (md / "result" / "contract.json", md / "work" / "contract.json") if f.is_file()), {})
        parts = [x for x in t.get("parts") or [] if isinstance(x, dict)]
        by_name = {x.get("name"): x.get("id") for x in parts}
        body_of = {by_name[s["name"]]: b.get("name") for b in c.get("bodies") or [] for s in b.get("select") or []
                   if isinstance(s, dict) and s.get("name") in by_name}
        if c.get("bodies"):
            for x in parts:
                body_of.setdefault(x.get("id"), c.get("default_body"))
        ex = t.get("explain") if isinstance(t.get("explain"), dict) else {}
        motions = {x.get("name"): x for x in ex.get("motions") or [] if isinstance(x, dict)}
        joints = {}
        for j in c.get("joints") or []:
            refs = {nm(e.get("ref")) for e in j.get("evidence") or [] if isinstance(e, dict) and e.get("kind") == "document"} | {nm(j.get("name"))}
            joints[j.get("name")] = {"motion": next((n for n in motions if nm(n) in refs), None), "body": j.get("child"), "type": j.get("type")}
        cad[i] = {"trace": t, "parts": parts, "body_of": body_of, "motions": motions, "joints": joints,
                  "steps": [s for s in ex.get("steps") or [] if isinstance(s, dict)]}
        idx["bodies"][i], idx["joints"][i] = {}, joints
        for pid, b in body_of.items():
            idx["bodies"][i].setdefault(str(b), []).append(pid)
    step_of = {w.get("n"): w.get("requirement") for w in d.get("workflow") or []}
    for s in steps or []:
        idx["rows"][str(s["n"])] = {"operation": s.get("operation"), "step": s.get("step"), "sample": s.get("sample"),
                                    "requirement": step_of.get(s.get("step")), "module": s.get("module")}
    out = []
    for r in d.get("requirements") or []:
        fun = [{"id": f["id"], "text": f["text"], "modules": real.get(c["id"], []) if c else [],
                "candidate": {"id": c["id"], "name": c["name"], "how": c.get("principle"), "stands": (c.get("screen") or {}).get("status")} if c else None}
               for f in d.get("functions") or [] if r["id"] in f["requirements"] for c in [cands.get(took.get(f["id"]))]]
        way_ids, struct = {f["candidate"]["id"] for f in fun if f["candidate"]}, []
        for m in d.get("modules") or []:
            if r["id"] not in (m.get("requirements") or []):
                continue
            k = cad.get(m["id"]) or {}

            def part(x, k=k):
                return {"id": x.get("id"), "name": x.get("name"), "does": x.get("function"), "body": (k.get("body_of") or {}).get(x.get("id"))}
            struct.append({"module": m["id"], "name": m.get("title") or m["name"], "kind": m["kind"], "how": m.get("principle") or m.get("purpose"),
                           "needs": [{"id": q["id"], "text": q.get("text"), "parts": [part(x) for x in k.get("parts") or [] if q["id"] in (x.get("requirements") or [])]}
                                     for q in m.get("requires") or [] if isinstance(q, dict) and r["id"] in (q.get("from") or [])],
                           "parts": [part(x) for x in k.get("parts") or [] if r["id"] in (x.get("requirements") or [])],
                           "ways": [{"id": w.get("id"), "parts": w.get("parts") or [], "how": w.get("how")}
                                    for w in (k.get("trace") or {}).get("ways") or [] if isinstance(w, dict) and w.get("id") in way_ids]})
        beh = []
        for w in sorted((w for w in d.get("workflow") or [] if w.get("requirement") == r["id"]), key=lambda w: w.get("n") or 0):
            oo = []
            for o in d.get("operations") or []:
                if o.get("step") != w.get("n"):
                    continue
                who = o.get("module") if o["kind"] == "act" else o.get("by")
                k = cad.get(who) or {}
                drawn = [s for s in k.get("steps") or [] if s.get("operation") == o["id"]]
                of_motion = {v["motion"]: (name, v) for name, v in (k.get("joints") or {}).items() if v.get("motion")}
                oo.append({"id": o["id"], "kind": o["kind"], "text": o.get("text"), "by": who, "item": o.get("item"), "from": o.get("from"), "to": o.get("to"),
                           **{x: o[x] for x in ("seconds", "wait_s", "drop_mm") if o.get(x) is not None}, **({"repeat": loop[o["id"]]} if o["id"] in loop else {}),
                           "motions": [{"name": n, "joint": (of_motion.get(n) or (None,))[0], "body": (of_motion.get(n) or (None, {}))[1].get("body"),
                                        "parts": ((k.get("motions") or {}).get(n) or {}).get("parts") or []}
                                       for n in dict.fromkeys([*(o.get("motions") or []), *(s.get("motion") for s in drawn if s.get("motion"))])],
                           "cad_steps": [s.get("n") for s in drawn],
                           "rows": [{"n": s["n"], "sample": s.get("sample"), "state": s.get("state"), "check": s.get("check"), "why": s.get("why")}
                                    for s in steps or [] if s.get("operation") == o["id"]]})
            beh.append({"step": w.get("n"), "text": w.get("text"), "module": w.get("module"), "per": w.get("per"), "operations": oo})
        out.append({"id": r["id"], "text": r.get("text"), "group": r.get("group"), "function": fun, "structure": struct, "behaviour": beh})
    return {"schema": "cadtwin.links.v1",
            "of": {"concept": ((doc.get("stages") or {}).get("concept") or {}).get("version"),
                   "cad": {i: m["cad"].get("version") for i, m in mods.items() if m.get("cad")},
                   "sim": {i: m["sim"].get("version") for i, m in mods.items() if m.get("sim")},
                   "system": ((doc.get("stages") or {}).get("system") or {}).get("version") if steps else None},
            "note": "For every requirement: `function` (what must happen, and the candidate taken for it with its principle), `structure` (the "
                    "modules that carry it, what each needs for it, the parts that provide that with what each part does, and the body of the "
                    "model a part belongs to) and `behaviour` (the workflow steps, their operations, the motions with their joints and the rows "
                    "of the replay). Each link has the ids on both ends and the sentence that says what the element does. A stage that has not "
                    "run yet leaves its part empty.",
            "requirements": out, "index": idx}


def write_links(p: Path, d: dict, doc: dict) -> str:
    try:
        steps = RI.read_json(p / "system" / "workflow.json").get("steps") if (doc.get("stages") or {}).get("system", {}).get("workflow") else None
    except (OSError, ValueError):
        steps = None
    new, f = links(p, d, doc, steps), p / "links.json"
    try:
        same = RI.read_json(f) == new
    except (OSError, ValueError):
        same = False
    if not same:
        RI.write_json(f, new)
    return "links.json"


BACK = {"concept": "stage 1 (concept)", "cad": "stage 2 (CAD)", "sim": "stage 3 (simulation model)", "motion": "the design's motion script"}
SURE = ("concept_check", "margin", "cad_check_error", "seat_room", "joint_not_found", "row_no_step", "row_no_model", "row_concept", "item_size")
TOOL = ("cad_check_error", "joint_not_found", "entry", "run", "unmapped", "blowup", "contact_report", "carrier_filter")


def problems(p: Path, d: dict, checks: list, steps: list, L: dict, isaac: dict, cad: dict, said: list, digest, asis=()) -> list:
    """`asis`: the modules whose CAD was given and is taken as it is. What fails on them goes to the plan, never to stage 2."""
    reqs = {r["id"]: r for r in d.get("requirements") or []}
    dm = {m["id"]: m for m in d.get("modules") or []}
    ops = {o["id"]: o for o in d.get("operations") or []}
    step_req = {w.get("n"): w.get("requirement") for w in d.get("workflow") or []}
    rows = {s["n"]: s for s in steps or []}
    took = (d.get("morph") or {}).get("picks") or {}
    cands = {c["id"]: c for f in d.get("functions") or [] for c in f.get("candidates") or []}
    idx, out = L["index"], {}
    title = {i: m.get("title") or m["name"] for i, m in dm.items()}
    by_motion, by_joint = {}, {}
    for o in (o for r in L.get("requirements") or [] for w in r.get("behaviour") or [] for o in w.get("operations") or []):
        for m in o.get("motions") or []:
            for table, k in ((by_motion, m.get("name")), (by_joint, m.get("joint"))):
                if k and o["id"] not in table.setdefault((o.get("by"), k), []):
                    table[(o.get("by"), k)].append(o["id"])

    def parts_of(mid, body):
        t = (cad.get(mid) or ({}, {}))[0]
        ids = set((idx["bodies"].get(mid) or {}).get(str(body)) or [])
        return [x for x in t.get("parts") or [] if isinstance(x, dict) and x.get("id") in ids]

    def joint_of(mid, name):
        js = idx["joints"].get(mid) or {}
        hit = name if name in js else max((j for j in js if str(name).startswith(str(j))), key=len, default=None)
        return hit, js.get(hit) or {}

    def then(stage, mid):
        return ([f"cad {mid} --proceed", f"sim {mid}", "system"] if stage == "cad" else
                ["concept --proceed", "cad and sim of the modules whose description changed", "system"] if stage == "concept" else
                ["system"] if stage == "sim" else [])

    def add(found_at, kind, severity, reason, back, why, ask, check=None, module=None, body=None, item=None, operation=None, row=None, seat=None,
            joint=None, requirement=None, also=(), no_fix=None, cause=None, operations=None, related=(), sure=None, tool=None, follows=(), at_s=None):
        want = [requirement] if isinstance(requirement, str) else [i for i in requirement or [] if i]
        if back and back[0] not in ("concept", "motion") and back[1] not in dm:
            no_fix = no_fix or f"The finding names {back[1]!r}, which is no module of the design: no change can be sent for it."
            back, ask, tool, sure = None, None, None, False
        if back and back[0] == "cad" and back[1] in asis:
            also = [x for x in also if x[0] != "concept"] + [("sim", back[1], f"`sim {back[1]} --reply \"...\"`", "when the model joins or limits its bodies wrongly")]
            why = f"the CAD of {back[1]} was given and stays as it is; the steps it carries out, their targets and the seats are written in the plan"
            ask = ask and f"{ask} The CAD of {back[1]} was given and stays as it is: what can change is the plan, the steps with their targets and their order, and the seats."
            back, tool, sure = ("concept", None), None, False
        also = [x for x in also if x[0] in ("concept", "motion") or x[1] in dm and dm[x[1]].get("needs_cad", True) and not (x[0] == "cad" and x[1] in asis)]
        also = [x for n, x in enumerate(also) if tuple(x[:2]) not in [tuple(y[:2]) for y in also[:n]]]
        key = digest([found_at, kind, module, None if body or joint else operation, body, str(item).split(".")[0] if item else None, seat, joint, cause,
                      want[0] if want else None])
        q = out.setdefault(key, {"key": key, "severity": severity, "found_at": found_at, "kind": kind, "reason": reason, "checks": [], "rows": [], "_": {
            "back": back, "why": why, "ask": ask, "module": module, "body": body, "item": item, "seat": seat, "joint": joint, "requirements": [],
            "also": also, "no_fix": no_fix, "ops": {}, "sure": (kind in SURE or kind.startswith("review_")) if sure is None else sure, "tool": tool,
            "follows": [], "items": [], "at_s": at_s}})
        q["_"]["follows"] += [x for x in follows if x not in q["_"]["follows"]]
        q["_"]["items"] += [item] if item and item not in q["_"]["items"] else []
        q["_"]["requirements"] += [i for i in [*want, *related] if i not in q["_"]["requirements"]]
        q["checks"] += [check] if check and check not in q["checks"] else []
        q["rows"] += [row] if row is not None and row not in q["rows"] else []
        if operation in ops:
            told = reason.split("): ", 1)[1] if reason.startswith("row ") and "): " in reason else reason
            q["_"]["ops"].setdefault(operation, {"rows": [], "said": told.rstrip(".")})["rows"] += [row] if row is not None else []
        for i, told in (operations or {}).items():
            if i in ops:
                q["_"]["ops"].setdefault(i, {"rows": [], "said": str(told).rstrip(".")})

    def elsewhere(q):
        """A place that was asked, found its part in order and changed nothing is not asked again: the problem goes on with that answer to the
        next place it can come from, and to the person when none is left. A change made for the problem since then opens every place again."""
        a, asked = q["_"], {}
        for x in q["sent"]:
            if x["action"] == "reply" and x["result"] == "applied":
                asked = {}
            elif x["result"] == "no_change":
                asked[(x["stage"], x["module"])] = x.get("answer")
        if not a["back"] or tuple(a["back"][:2]) not in asked:
            return
        told = " ".join(f"The {BACK[s].split('(')[-1].rstrip(')')}{f' of {m}' if m else ''} was asked and changed nothing"
                        + (f", with this answer: \"{w}\"" if w else ".") for (s, m), w in asked.items())
        # the model plays what the CAD of its module says: what is in order there is in order in both
        go = next((x for x in a["also"] if tuple(x[:2]) not in asked and not (x[0] == "sim" and ("cad", x[1]) in asked)), None)
        a["also"] = [x for x in a["also"] if x is not go]
        if go:
            a.update(back=go[:2], why=f"{told} The next place it can come from is this one, {go[3]}", sure=False, tool=None,
                     ask=f"{told} The next place it can come from is this one, {go[3]}. Correct here what is wrong.")
        else:
            a.update(back=None, ask=None, tool=None, no_fix=f"{told} No other place is known that it can come from. Read the answer: say in a change of "
                                                            "your own what has to be different, or take it that the check is wrong here.")

    def finish(q):
        a = q.pop("_")
        module, body, seat, joint, item, mine = a["module"], a["body"], a["seat"], a["joint"], a["item"], a["ops"]
        whole = parts_of(module, body) if module and body else []
        parts = whole if len(whole) <= 8 else []
        named = {i for x in parts for i in x.get("requirements") or []}
        needs = [x for x in (dm.get(module) or {}).get("requires") or [] if isinstance(x, dict) and x.get("id") in named]
        used = [x for x in ops.values() if seat and any(str(k).split(".")[0] == str(seat).split(".")[0]
                                                         for v in (x.get("from"), x.get("to")) for k in (v if isinstance(v, list) else [v]) if k)]
        jn, jd = joint_of(module, joint) if module and joint else (None, {})
        near = {x["id"]: "seat" for x in used if x["id"] not in mine}
        near.update({i: "joint" for i in by_joint.get((module, jn), []) if i in ops and i not in mine and i not in near})
        rr = list(dict.fromkeys([*a["requirements"], *(step_req.get(ops[i].get("step")) for i in [*mine, *near]),
                                 *(i for x in needs for i in x.get("from") or []), *(i for i in named if i in reqs)]))
        rr = [i for i in rr if i in reqs]
        fs = [x for x in d.get("functions") or [] if set(x["requirements"]) & set(rr) and (not module or module in ((d.get("morph") or {}).get("realized_by") or {})
                                                                                         .get(took.get(x["id"]), [module]))]
        chain = [{"kind": "requirement", "id": i, "text": reqs[i].get("text")} for i in rr] \
            + [x for y in fs for x in ({"kind": "function", "id": y["id"], "text": y["text"]},
                                       *([{"kind": "candidate", "id": took[y["id"]], "text": cands[took[y["id"]]]["name"]}] if took.get(y["id"]) in cands else []))] \
            + ([{"kind": "module", "id": module, "text": title.get(module)}] if module else []) \
            + [{"kind": "need", "id": x["id"], "text": x.get("text"), "module": module} for x in needs] \
            + [{"kind": "operation", "id": i, "text": ops[i].get("text")} for i in mine] \
            + [{"kind": "operation", "id": i, "text": ops[i].get("text"), "via": via} for i, via in near.items()] \
            + ([{"kind": "joint", "id": jn or joint, "module": module,
                 "text": f"motion {jd['motion']}" if jd.get("motion") else "no motion of the CAD record answers to it"}] if joint else []) \
            + ([{"kind": "body", "id": body, "module": module,
                 "text": f"{len(whole)} parts of the CAD" if whole else "no part of the CAD record is found for it"}] if body else []) \
            + [{"kind": "part", "id": x.get("id"), "module": module, "text": f"{x.get('name')}: {x.get('function') or 'no function stated'}"}
               for x in parts[:6]] \
            + ([{"kind": "seat", "id": seat, "module": module, "text": None}] if seat else []) + ([{"kind": "item", "id": item, "text": None}] if item else [])
        stage, mid = a["back"] if a["back"] else (None, None)

        def at(i, v):
            r = sorted(v["rows"])
            return (f"at {'rows' if len(r) > 1 else 'row'} {', '.join(map(str, r[:8]))} of the batch ({i}: {ops[i].get('text')})" if r else
                    f"in {i} ({ops[i].get('text')})") + f": {v['said']}. "
        words = None
        if stage and a["ask"] and not a["no_fix"]:
            head = f"A check of the {'simulator run' if q['found_at'] == 'isaac' else q['found_at'] + ' stage'} fails"
            words = ((f"{head} in {len(mine)} operations. " + "".join(at(i, v)[0].upper() + at(i, v)[1:] for i, v in mine.items())) if len(mine) > 1 else
                     f"{head} " + at(*next(iter(mine.items()))) if mine else f"{head}: {q['reason'].rstrip('.')}. ") \
                + (f"It concerns {body} ({', '.join(str(x.get('name')) for x in parts[:6])})" + (f", which serves {', '.join(x['id'] for x in needs)}" if needs else "") + ". "
                   if parts else "") \
                + (f"It stands in the way of {', '.join(rr)}. " if rr else "") \
                + ("" if a["sure"] else "The check shows what fails, not what causes it: find out first whether the cause lies here, and if it lies "
                                        "elsewhere change nothing and say where it lies. ") + (a["ask"].replace("this operation", "these operations") if len(mine) > 1 else a["ask"]) + " Change only what this needs and keep everything else as it is."
        if len(mine) > 1:
            q["reason"] = q["reason"].rstrip(".") + f". The same in {', '.join(list(mine)[1:])}."
        q["rows"].sort()
        q.update({"requirements": rr,
                  "elements": {k: v for k, v in (("module", module), ("body", body), ("joint", jn or joint), ("operation", next(iter(mine), None)),
                                                  ("operations", list(mine) if len(mine) > 1 else None), ("related_operations", list(near)),
                                                  ("item", item), ("items", a["items"] if len(a["items"]) > 1 else None), ("seat", seat),
                                                  ("parts", [x.get("id") for x in whole])) if v},
                  "chain": chain,
                  "back_to": {"stage": stage, "module": mid if stage != "concept" else None, "name": BACK.get(stage), "why": a["why"],
                              "cause": None if not stage else "confirmed" if a["sure"] else "candidate"},
                  "fix": {"stage": stage, "module": mid if stage != "concept" else None, "args": ["--reply"], "text": words, "paid": True,
                          "then": then(stage, mid)} if words else
                  {"stage": stage, "module": mid, "args": a["tool"], "text": None, "paid": False, "then": then(stage, mid)} if stage and a["tool"] else None,
                  "no_fix": a["no_fix"] if not (words or (stage and a["tool"])) else None,
                  "origin": "tool" if q["kind"] in TOOL else "design" if stage else "open", "follows": a["follows"],
                  **({"at_s": a["at_s"]} if a["at_s"] is not None else {}),
                  "also": [{"stage": x, "module": m_, "how": how, "why": w} for x, m_, how, w in a["also"]]})

    def over(mid):
        found = (cad.get(mid) or ({}, {}))[1]
        return bool(found.get("outside_envelope") or found.get("motion_outside_envelope"))
    set_ = "a value of the finished model (a target, a range, a force) is changed without a session by `sim {m} --set FILE`"
    for c in d.get("checks") or []:
        if c.get("status") == "fail" and c.get("id") != "C01":
            add("concept", "concept_check", "fail", str(c.get("reason")), ("concept", None),
                "the check compares statements of the concept with each other: the concept itself must change", "Change the design so that this check "
                "passes, without loosening a requirement of the person.", check=c["id"], module=c.get("module"), requirement=c.get("requirement"))
    for mid, (t, found) in cad.items():
        named = {q.get("id"): q for q in (dm.get(mid) or {}).get("requires") or [] if isinstance(q, dict)}
        for x in t.get("margins") or []:
            if isinstance(x, dict) and all(isinstance(x.get(k), (int, float)) for k in ("needs", "has")) and x.get("sense") in ("at_least", "at_most") and (
                    (x["has"] < x["needs"]) if x["sense"] == "at_least" else (x["has"] > x["needs"])):
                q = named.get(x.get("requirement")) or {}
                add("cad", "margin", "fail", f"{x.get('what')}: needs {'at least' if x['sense'] == 'at_least' else 'at most'} {x['needs']} {x.get('unit') or ''}, "
                    f"the design has {x['has']}.", ("cad", mid), "the number is set by the parts and the geometry of this module's CAD",
                    "Choose the part or change the geometry so that the design reaches the number.", module=mid, cause=str(x.get("what")),
                    requirement=q.get("from") or [x.get("requirement")])
        if found.get("reads") is None and found.get("problems"):
            add("cad", "cad_check_error", "error", "the check of the CAD did not finish: " + "; ".join(map(str, found["problems"][:2])), ("cad", mid),
                "the check could not read the CAD of this module, so nothing after it stands on a checked model", None, module=mid,
                no_fix="Run the check of the CAD again; no change of the design follows from an error of the check.")
        for row in found.get("criteria") or []:
            if isinstance(row, dict) and row.get("status") == "fail":
                told, want = {}, []
                for k in row.get("found") or {}:
                    for y in found.get(k) if isinstance(found.get(k), list) else []:
                        y = y if isinstance(y, dict) else {"operation": y, "requirement": y}
                        what = str(k).replace("_", " ") + "".join(f", {str(i).replace('_', ' ')} {v}" for i, v in y.items()
                                                                  if isinstance(v, (int, float)) and not isinstance(v, bool))
                        for i in [y.get("operation"), *by_motion.get((mid, y.get("motion")), [])]:
                            if i in ops:
                                told.setdefault(i, what)
                        i = y.get("requirement")
                        want += (named[i].get("from") or []) if i in named else [i] if i in reqs else []
                add("cad", f"review_{row['id']}", "fail", f"the review of the CAD fails on {row['id']} ({row.get('asks')}): "
                    + ", ".join(f"{v} {str(k).replace('_', ' ')}" for k, v in (row.get("found") or {}).items()) + ".", ("cad", mid),
                    "these are findings of the check of this module's CAD", "Remove these findings in the CAD and its record "
                    "(`tools/check_cad.py` lists each one).", module=mid, cause=row["id"], operations=told, related=want,
                    also=[("cad", mid, f"`cad {mid} --fix FILE` with the rows of the check to fix", "a short session that changes only the chosen rows")])
    for c in checks or []:
        kind, sel, ms, why = c.get("check"), c.get("select") or {}, c.get("modules") or [], str(c.get("reason"))
        row = rows.get(sel.get("row")) or {}
        if c.get("status") != "fail" and not (kind == "operation" and row.get("state") == "open"):
            continue
        op, n = row.get("operation"), row.get("n")
        if kind in ("inside_space", "under_height_limit", "clear_of_each_other"):
            wide = next((m for m in ms if over(m)), None)
            add("system", kind, "fail", why, ("cad", wide) if wide else ("concept", None),
                f"the CAD of {wide} leaves the room the concept gives it" if wide else
                "the sizes and the places of the modules are laid out in the concept", "Keep every part inside the envelope of the module, in every "
                "position of its motions." if wide else "Change the sizes or the places of the modules so that they fit the space and do not overlap.",
                check=c["id"], module=wide or (ms[0] if ms else None), cause=",".join(ms), sure=bool(wide),
                requirement=[r["id"] for r in reqs.values() if r.get("group") == "space"],
                also=[] if wide else [("cad", m, f"`cad {m} --reply \"...\"`", "when the drawn module is larger than its envelope") for m in ms[:2]])
        elif kind in ("solids_clear", "connection_ends", "connection_kind"):
            who = (c.get("redo") or ms or [None])[0]
            add("system", kind, "fail", why, ("cad", who),
                "each module is drawn on its own; where two of them meet shows only when their CADs stand together" if kind == "solids_clear" else
                "a line between two modules is drawn in both, each up to its own edge, as a route that names the connection",
                "Move, shorten or relieve the parts of this module that reach into the other one." if kind == "solids_clear" else
                "Draw this connection as a route of the record that names it (`connection`), as the kind of line the concept gives it.",
                check=c["id"], module=who, cause=",".join(ms) + (":" + str(c.get("connection")) if c.get("connection") else ""), sure=kind != "solids_clear",
                also=[("cad", m, f"`cad {m} --reply \"...\"`", "when the part to change belongs to this module") for m in ms if m != who][:2]
                + ([("concept", None, "`concept --reply \"...\"`", "when the rooms the concept gives the two modules overlap")] if kind == "solids_clear" else []))
        elif kind == "change_request":
            add("system", kind, "fail", why, **REQ.problem(c))
        elif kind == "item_size":
            if not any(x.get("status") == "fail" and str(sel.get("item")) in str(x.get("reason")) and "its drawing measures" in str(x.get("reason")) for x in d.get("checks") or []):
                add("system", kind, "fail", why, ("cad", ms[0]) if ms else ("concept", None), "the CAD of this module draws the item with its parts" if ms else
                    "the size of an item and the file that shows it are in the concept", "Draw the item in the size the concept gives it, or leave it out." if ms else
                    "Find out from the request which size is right. Correct `size_mm`, or leave `file` out when the file has a wrong unit and say so.",
                    check=c["id"], module=ms[0] if ms else None, item=sel.get("item"))
        elif kind == "moving_clear":
            add("system", kind, "fail", why, ("cad", ms[0]) if ms else None, "the motions and the parts they meet are drawn and explained in the CAD of "
                "this module", "Change the parts or the range of the motion so that the moving parts stay inside the envelope and meet no other part.",
                check=c["id"], module=ms[0] if ms else None)
        elif kind == "tool_on_flange":
            own = c.get("gripper")
            back = ("cad", own) if own and (dm.get(own) or {}).get("needs_cad", True) else None
            add("system", kind, "fail", why, back, "the gripper is a module of its own, drawn from its mounting face on" if back else
                "the description files define the position of the gripper and the shapes of the arm and the gripper",
                "Draw the gripper starting at its mounting face. Include the coupling, so that the gripper touches the flange of the robot arm." if back else None,
                check=c["id"], module=own or sel.get("module"), no_fix=None if back else
                "Changing the design cannot close this gap. Choose a different gripper or arm, or add the missing part to the description files "
                "(`mount.mesh` of the gripper, see robots/add_robot.py).")
        elif kind == "tool_opening":
            own = c.get("gripper")
            add("system", kind, "fail", why, ("concept", None), "the sizes of the items, how the arm holds them and what the person says of the gripper "
                "are in the concept", "Give each item a place where the gripper can hold it (its size there, the way it is held), or say which gripper "
                "holds it. The opening is measured on the model of the gripper: when the real one opens wider, give its opening range.",
                check=c["id"], module=own or sel.get("module"), also=[("cad", own, f"`cad {own} --reply \"...\"`", "when the fingers are drawn wrong")] if own else ())
        elif kind in ("rests_on", "clear_of_solids"):
            who, back = sel.get("module"), "cad" if kind == "rests_on" and c.get("back") == "cad" else "concept"
            add("system", kind, "fail", why, (back, who if back == "cad" else None),
                (f"the bodies of {who} that stand on each other are drawn in its CAD" if back == "cad" else
                 "where a module and its arm stand, how high, and the fixed tables and beams of the room (`space.solids`) are laid out in the concept")
                if kind == "rests_on" else "the places of the modules and the fixed solids of the room (`space.solids`) are laid out in the concept",
                (f"Draw {sel.get('body')} so that it rests on {c.get('rest_on') or 'what it stands on'} ({c.get('gap_mm')} mm away now), or draw what "
                 "carries it." if back == "cad" else
                 f"Set the module or its arm on what carries it: {c.get('rest_on') or 'nothing is near'}"
                 + (f" lies {c.get('gap_mm')} mm away" if c.get("gap_mm") is not None else "")
                 + " (its place and height, `asset.at`), or give the table or beam it stands on or hangs from as a solid of the space.")
                if kind == "rests_on" else "Move the module, or correct the solid of the room, so that no part of the module stands inside it.",
                check=c["id"], module=who, body=sel.get("body"), cause=kind,
                also=[("cad", who, f"`cad {who} --reply \"...\"`", "when the CAD of the module draws it at the wrong height or leaves out what carries it")]
                if back == "concept" and who else [("concept", None, "`concept --reply \"...\"`", "when the module stands at the wrong height")])
        elif kind == "seat_room":
            add("system", kind, "fail", why, ("sim", sel.get("module")), "the collision pieces are made when the model of stage 3 is built: the drawn "
                "shape may be free while the pieces narrow the seat. The build keeps the place of every item free at its seat, so the package is "
                "built again with the tool as it is now (no session)", None, check=c["id"], module=sel.get("module"), body=sel.get("body"),
                seat=sel.get("seat"), item=sel.get("item"), tool=["--rebuild"],
                also=[("cad", sel.get("module"), f"`cad {sel.get('module')} --reply \"...\"`",
                       "when the package built again still narrows the seat: a part is drawn where the item stands, or the seat is drawn too narrow")])
        elif kind == "transfer" and (b := next((b for b in c.get("blocked_by") or [] if b.get("first")), None)):
            add("system", "row_target", "fail", why, ("cad", b["module"]), "The record explains the steps for the first seat in a row. It does not give the "
                "positions of the moving parts at the other seats.",
                "For each seat in the row, specify the positions of the moving parts while the item is there. Enter these positions as `pose` in the record's "
                "`fits` section. Include the drawer, shelf or slide that serves the seat and the part that reaches for it. The tool then replays the steps for "
                "each seat using those values. Change a part only if a seat is out of reach.",
                check=c["id"], module=b["module"], body=b["body"], joint=b["joint"], item=sel.get("item"), operation=op, row=n, cause="target")
        elif kind == "transfer" and any((b.get("module"), b.get("body")) == (sel.get("module"), sel.get("body")) and b.get("how") != "passive"
                                        and not b.get("operations") for b in c.get("blocked_by") or []):
            b = next(b for b in c["blocked_by"] if (b.get("module"), b.get("body")) == (sel.get("module"), sel.get("body")))
            add("system", "transfer_blocked", "fail", why, ("concept", None),
                f"{b['body']} of {b['module']} gives way only by its joint {b['joint']}, and no operation of the process moves that joint"
                + (f" ({b['unbound']} steps of the CAD record of {b['module']} move it and name no operation, so they are never played)" if b.get("unbound") else "")
                + ": the operations and their order are laid out in the concept",
                f"Add to the process the operation of {b['module']} that moves {b['joint']} out of the way before {op}, and the one that brings it back "
                "afterwards, each as an action of that module at its place in the order of work.",
                check=c["id"], module=b["module"], body=b["body"], joint=b["joint"], item=sel.get("item"), operation=op, row=n, sure=True,
                also=[("cad", b["module"], f"`cad {b['module']} --reply \"...\"`", "when the part can be drawn so that it does not stand in the way of the "
                       "handover, or when its steps only need the name of an operation the process already has")])
        elif kind == "transfer" and (near := row.get("touches") or []) and len({x["module"] for x in near}) == 1 and near[0]["module"] \
                and max(x["deep_mm"] for x in near) <= SMALL_M * 1000:
            add("system", kind, "fail", why + f". {touch_words(row)}", ("cad", near[0]["module"]),
                "the arm passes but for a few millimetres of one module's own parts", "Draw those parts so that the arm passes: lower, slimmer, or with the corner cut back "
                "there. Keep what they do, and everything the arm does not come near.", check=c["id"], module=near[0]["module"], body=near[0]["body"], item=sel.get("item"),
                operation=op, row=n, also=[("concept", None, "`concept --reply \"...\"`", "when the parts cannot be drawn smaller: then the layout has to give the arm its way")])
        elif kind == "transfer":
            why += f". {touch_words(row)}" if row.get("touches") else ""
            add("system", kind, "fail", why, ("concept", None), "the way of the arm follows from where the modules and the seats stand and how high "
                "things are, which the concept lays out", "Change the layout, the seat heights or the order of work so that the arm has a free way.",
                check=c["id"], module=sel.get("module"), body=sel.get("body"), item=sel.get("item"), operation=op, row=n,
                also=[("cad", sel["module"], f"`cad {sel['module']} --reply \"...\"`", "when a part of that module stands in the way and can be drawn lower or "
                       "elsewhere")] if sel.get("module") else [])
        elif kind == "operation" and row.get("state") == "open":  # the person's own gripper, of which something is not known yet
            own = ((dm.get(row.get("module")) or {}).get("asset") or {}).get("gripper")
            drawn = (dm.get(own) or {}).get("needs_cad", True)
            add("system", "row_open", "fail", why, ("cad", own) if drawn else None,
                "these values are measured on the gripper model built from its CAD" if drawn else
                "these values are measured on the gripper model, which was given as it is",
                "Describe how each finger joint moves to close the gripper. Draw the gripper extending from its mounting face along +z so its opening "
                "and grasp line can be measured on the model.", check=c["id"], module=own, row=n, cause=own, operations={op: why.split("): ", 1)[-1]},
                no_fix=None if drawn else "Enter the missing gripper values in the input: its opening range, the distance from its mounting face to its grasp "
                "line and the motion that closes it. If the model points the wrong way, provide a corrected model.")
        elif kind == "operation" and row.get("state") == "missing":
            who, cause = row.get("module"), row.get("cause")
            if cause == "drop":
                add("system", "row_drop", "fail", why, ("concept", None), "the operations of the concept specify whether an item is placed on its seat or dropped onto it",
                    "If the item should drop onto its seat, set `drop_mm` of the operation to the drop distance in millimeters. If it should be placed on its seat, "
                    "leave the operation unchanged and say so. The steps of the module must then move the item lower.", check=c["id"], module=who, item=sel.get("item"), operation=op, row=n, cause=cause,
                    also=[("cad", who, f"`cad {who} --reply \"...\"`", "when the item should be placed on its seat")])
            elif cause in ("concept", "arm"):
                add("system", "row_" + cause, "fail", why, ("concept", None),
                    "the operations of the concept do not connect at this row" if cause == "concept" else
                    "the arm finds no way between these seats as the concept lays them out",
                    "Change the operations, the seats or the order of work so that the batch can be followed from its start to its end." if cause == "concept"
                    else "Change the layout, the seat heights or the order of work so that the arm has a free way.",
                    check=c["id"], module=who, item=sel.get("item"), operation=op, row=n, cause=cause)
            elif who in dm and (not dm[who].get("needs_cad", True) or dm[who].get("role") == "tool"):
                add("system", "row_" + str(cause or "missing"), "fail", why, ("concept", None),
                    f"{who} is used as it is: the CAD stage draws no motion that could carry this out, and what it does is written in the operations of "
                    "the concept", "Write this operation with what the module can do. A robot arm and its gripper work only through `transfer` and "
                    "`present` of an item: the way there, taking hold, letting go and the way back belong to them and are no `act` of their own. A mobile "
                    "robot drives to one of its stops. Another device that is not drawn has an `act` without `motions`. A lid or a door moves in an `act` "
                    "of its own module.", check=c["id"], module=who, item=sel.get("item"), operation=op, row=n, cause=cause)
            else:
                add("system", "row_" + str(cause or "missing"), "fail", why, ("cad", who),
                    {"no_step": "the steps that carry an operation out are written in the explanation of this module's CAD, and the model plays them",
                     "no_model": "the model of this module has no joints for the operation because the record of its CAD explains no motion for it",
                     "target": "the targets and the range of the motion come from the explanation of this module's CAD",
                     "apart": "the moves explained in this module's CAD do not bring the item from one seat to the other"}.get(
                         cause, "the moves of this module come from the explanation of its CAD"),
                    {"no_step": "Explain this operation in `explain.steps`, step by step, each with its motion and where the motion stands when the "
                                "step is over.",
                     "no_model": "Explain the motion that carries this operation out (`explain.motions` with its parts, axis and range, and the "
                                 "steps that use it), so that the model gets a joint for it."}.get(
                         cause, "Correct the targets of the steps or the range of the motion so that the item is taken at the one seat and set down "
                                "at the other. When a row has several seats, also specify the positions of the moving parts at each seat (`pose` in the "
                                "record's `fits` section)."),
                    check=c["id"], module=who, item=sel.get("item"), operation=op, row=n, cause=cause,
                    also=[("sim", who, set_.format(m=who), "when only a number of the model is wrong")] if cause in ("target", "apart") else
                    [("motion", None, "`motion --reply \"...\"`", "when the module has the joints for it and the design's motion script left it out")]
                    if cause == "no_step" and MOTION.active(p) else [])
        elif kind == "grip_on_rider":
            what, rider = str(sel.get("item")).split(".")[0], c.get("rider")
            add("system", kind, "fail", why, ("concept", None),
                "what stands on an item, where a gripper holds it and whether the two are fastened to each other are stated in the concept",
                f"State how the gripper holds {what} while {rider} stands on it. When {rider} is fastened to {what} there (a screwed cap, a clamped "
                f"lid), say so with `locked` on seat {c.get('seat')}: the two are then taken as one. When it only lies on it, hold {what} below it "
                "(`grip_below_top_mm`) or from another side.", check=c["id"], item=sel.get("item"), seat=c.get("seat"), row=n, cause=rider, sure=True)
        elif kind in ("operation", "clearance") and row.get("generated"):
            who = sel.get("module") or row.get("module")
            add("system", "collides" if kind == "operation" else "clearance", "fail", why, ("motion", None),
                f"the moves of this row come from the design's motion script (system/motion/{MOTION.SCRIPT}): the module's own sequence has none",
                "Correct the steps the script gives this operation (their targets, their order, a move across the floor) so that no body reaches "
                "into the item or another module; keep the steps of the other operations as they are.",
                check=c["id"], module=who, body=sel.get("body"), item=sel.get("item"), operation=op, row=n,
                also=[("cad", who, f"`cad {who} --reply \"...\"`", "when the shape of the part or the place of a seat is what is wrong"),
                      ("concept", None, "`concept --reply \"...\"`", "when the seats stand too close or the clearance asked for is not the right one")])
        elif kind == "seat_height":
            who = sel.get("module")
            add("system", kind, "fail", why, ("cad", who), "what an item stands on at a seat is drawn in the CAD of this module",
                "Bring the height of the seat and what carries the item there together: in a pocket the item stands on the floor, not level with the rim. "
                "The steps that set it down there and take it from there go with it.", check=c["id"], module=who, body=sel.get("body"), item=sel.get("item"), operation=op, row=n,
                also=[("concept", None, "`concept --reply \"...\"`", "when the seat is given at the wrong height")])
        elif kind in ("operation", "clearance"):
            who = sel.get("module") or row.get("module")
            add("system", "collides" if kind == "operation" else "clearance", "fail", why, ("cad", who),
                "the shape of the moving part and the targets of its steps are drawn and explained in the CAD of this module; the model only plays them",
                "Correct the step targets of this operation or the shape of the part so that it does not reach into the item."
                if kind == "operation" else
                "Raise the travel, change the step targets or shorten the part so that it stays clear of the item it passes by the distance the "
                "concept asks.", check=c["id"], module=who, body=sel.get("body"), item=sel.get("item"), operation=op, row=n,
                also=[("sim", who, set_.format(m=who), "when only a target or a range must change"),
                      ("concept", None, "`concept --reply \"...\"`", "when the seats stand too close, the clearance asked for is not the right one, or the "
                       "item is round about a lying axis and is given as a plain box, whose corners reach further when it turns (`round` in `items`)")])
        elif kind == "arm_rest":
            add("system", kind, "fail", why, ("concept", None), "where each arm stands and how its base is turned is the asset of its module in the concept",
                "Change the place or the turn of the arm (`asset.at`: x, y, z, yaw_deg, roll_deg) so that at rest it is inside the space and clear "
                "of the modules and the other arms.", check=c["id"], module=ms[0] if ms else None, cause=kind,
                requirement=[r["id"] for r in reqs.values() if r.get("group") == "space"])
        elif kind in ("end_state", "workflow_complete", "arm_ways"):
            late = {}
            for e in c.get("late") or []:
                last = max((s for s in steps or [] if s.get("item") == e.get("item") and s.get("operation")), key=lambda s: s["n"], default=None)
                if last:
                    late.setdefault(last["operation"], f"{e.get('item')} ends on {e.get('at')}, not on {e.get('wanted')}")
            add("system", kind, "fail", why, ("concept", None), "where the items end, the repeats and the ways of the arm are written in the concept",
                "Change the operations so that every item ends where the batch says." if kind == "end_state" else
                "Change the repeat or what follows it so that the batch can go on." if kind == "workflow_complete" else
                "Change the layout or the order of work so that the arm has a free way.", check=c["id"], row=sel.get("row"), cause=kind,
                operations={**late, **({op: why} if op else {})})
    seat_of = {s.get("id"): m["id"] for m in d.get("modules") or [] for s in m.get("seats") or [] if isinstance(s, dict)}

    def base(v):
        return str(v).split(".")[0] if v else None

    def row_of(x):
        if x.get("row") in rows:
            return rows[x["row"]]
        t = x.get("t")
        hit = [s for s in steps or [] if t is not None and s.get("item") == x.get("item") and s.get("start_s") is not None
               and s["start_s"] - 1e-6 <= t <= s["start_s"] + (s.get("seconds") or 0) + 1e-6]
        return hit[-1] if hit else {}

    done = [y for y in (isaac or {}).get("ran") or [] if y.get("kind") in ("hold", "attach", "expect") and y.get("item")]
    rides = {(y.get("item"), y.get("with")) for k in ("ran", "failed") for y in (isaac or {}).get(k) or [] if y.get("with")}
    events = []
    for x in sorted((x for x in (isaac or {}).get("failed") or [] if x.get("kind") in ("hold", "attach", "expect") and x.get("item")),
                    key=lambda x: (x.get("t") is None, x.get("t") or 0.0)):
        t = x.get("t")
        e = next((e for e in reversed(events) if e["item"] == x["item"] or (x["item"], e["item"]) in rides), None)
        well = e is not None and None not in (t, e["t"]) and any(y["item"] == x["item"] and y.get("t") is not None and e["t"] < y["t"] < t for y in done)
        if e is None or well:
            events.append({"first": x, "item": x["item"], "t": t, "after": []})
        else:
            e["after"].append(x)
            e["t"] = e["t"] if t is None else t
    event = {id(e["first"]): e for e in events}
    for x in (isaac or {}).get("failed") or []:
        kind, mid, why = x.get("kind"), x.get("module"), f"{x.get('what')}: {x.get('why')}."
        row = rows.get(x.get("row")) or {}
        if kind in ("move", "wave", "mimic", "command", "joint_not_found") and mid not in dm:
            add("isaac", "unmapped", "fail", why + (f" The result ties the articulation {x.get('articulation')!r} of its entry {x.get('entry')!r} to no module "
                                                  "of the design." if not mid else f" The result names {mid!r}, which is no module of the design."), None,
                "the row names an articulation of the simulator, and nothing says which module of the design that is", None, joint=x.get("joint"),
                cause=str(x.get("what")), no_fix="No change is sent for it: the result was made by an earlier tool, or its job is no longer in the "
                "project, so the row cannot be followed to a module. Run the job again with the tools as they are now; the row is then traced.")
        elif kind in ("move", "wave", "mimic"):
            add("isaac", "drive", "fail", why, ("cad", mid), "the force and the speed of a drive come from the actuator chosen in the CAD of this "
                "module (`explain.motions[].drive`); the model takes them over", "Check the actuator of this motion against the mass it moves, and "
                "choose one that reaches the target, or correct the drive values of the record.", module=mid, joint=x.get("joint"),
                operation=row.get("operation"), row=x.get("row") if row else None,
                also=[("sim", mid, set_.format(m=mid), "when only the effort, the speed or the acceleration of the model must change")])
        elif kind in ("hold", "attach", "expect") and x.get("item"):
            if id(x) not in event:
                continue
            row = row_of(x)
            after = [f"{y.get('what')}: {y.get('why')}" for y in event[id(x)]["after"]]
            why += (f" {len(after)} more rows about this item, or about what goes with it, fail after it before a row about it passes again; "
                    "they are read again once this one is settled.") if after else ""
            grip = kind == "hold" and x.get("at") == "grip"
            told = ARM.pads_words((row.get("arm") or {}).get("pads")) if grip else ""
            why += f" The plan of this row says of the grip: {told}." if told else ""
            seat = None if grip else base(x.get("seat") or row.get("from_seat" if kind == "attach" else "to_seat")
                                          or (ops.get(row.get("operation")) or {}).get("from" if kind == "attach" else "to"))
            owner = seat_of.get(seat)
            drawn, found = cad.get(owner) or ({}, {})
            snug = [y for y in found.get("seats_snug") or [] if isinstance(y, dict) and base(y.get("seat")) == seat]
            fit = next((y for y in drawn.get("fits") or [] if isinstance(y, dict) and base(y.get("seat")) == seat), None)
            tight = next((c for c in checks or [] if c.get("check") == "seat_room" and c.get("status") == "fail" and seat and x.get("item")
                          and base((c.get("select") or {}).get("seat")) == seat and base((c.get("select") or {}).get("item")) == base(x.get("item"))), None)
            own = ((tight or {}).get("select") or {}).get("module")
            if snug:
                add("isaac", "set_down", "fail", why + f" The check of the CAD of {owner} finds at this seat: {', '.join(sorted({str(y.get('part')) for y in snug}))} "
                    f"leaves the item less than {snug[0].get('fit_mm')} mm of room beside it.", ("cad", owner),
                    "the place of this seat is drawn in the CAD of this module, and its check measures that it leaves the item less room than the "
                    "placing allowance: nothing puts an item down that exactly, and the run shows it",
                    f"Widen the place of seat {seat} so that the item has the placing allowance on every side from the mouth down, give its mouth a "
                    "lead-in, and where an operation needs the item more exactly let a part that moves centre or clamp it; write the entry of the "
                    "seat in `fits`.", module=owner, item=x.get("item"), operation=row.get("operation"), row=row.get("n"), seat=seat, sure=True,
                    follows=after, at_s=x.get("t"))
                continue
            add("isaac", "grip" if grip else "set_down", "fail",
                why + (f" The system check {tight['id']} finds, at the same seat and for the same kind of item: {tight['reason']}" if tight else
                       f" The record of the CAD of {owner} gives this place {fit.get('room_mm')} mm of room beside the item and a lead-in of "
                       f"{fit.get('lead_in_mm')} mm." if fit else ""),
                ("sim", own) if tight else None,
                "the collision pieces of the model narrow this seat for this item (see the check named); the run does not show that this is what "
                "moves the item" if tight else
                "the report does not say which element makes the item leave its place: compare the row with the replay", None,
                module=own or owner or row.get("module"), item=x.get("item"), operation=row.get("operation"), row=row.get("n"),
                seat=seat if tight or fit else None, body=((tight or {}).get("select") or {}).get("body"), sure=False, follows=after, at_s=x.get("t"),
                no_fix=f"A candidate, not a confirmed cause: when the check named passes after `sim {own} --rebuild`, run the simulator again and see "
                       "whether the item stays." if tight else "Look at the row in the replay and in the video first.")
        elif kind == "command":
            add("isaac", kind, "fail", why, ("cad", mid), "a step asks the joint for more than its drive gives: the time of a step and the drive of "
                "a motion are written in the CAD record of this module", "Give the step the time its travel needs at the speed of its drive, or "
                "choose a drive that reaches it.", module=mid, joint=x.get("joint"), operation=row.get("operation"), row=x.get("row") if row else None,
                sure=False, also=[("sim", mid, set_.format(m=mid), "when only the speed limit or the acceleration of the model must change")])
        elif kind == "joint_not_found":
            add("isaac", kind, "error", why, ("sim", mid), "the simulator did not find a joint of the model under its name", None, module=mid,
                joint=x.get("joint"), no_fix="Nothing of the design follows from this: the runner must find the joint.")
        elif kind in ("contact", "arm_track", "loose_part") and mid in dm:
            add("isaac", kind, "fail", why, ("cad", mid),
                {"contact": "the parts that meet, and the motions that bring them together, are drawn and explained in the CAD of this module",
                 "arm_track": "what held the arm back stands where the layout and the CAD of this module put it",
                 "loose_part": "the part rests on, and is moved by, what the CAD of this module draws around it"}[kind],
                "Change the part, the seat or the targets of the motion so that this does not happen in the run, or explain in the record why "
                "the device needs it.", module=mid, item=x.get("item"), operation=row.get("operation"), row=x.get("row") if row else None, sure=False, at_s=x.get("t"),
                also=[("concept", None, "`concept --reply \"...\"`", "when the layout or the order of work brings the two together")])
        else:
            add("isaac", str(kind or "run"), "error" if kind in (None, "entry", "run", "blowup", "contact_report", "carrier_filter") else "fail", why, None,
                "the report does not tie this to one design element", None, item=x.get("item"), cause=str(x.get("what")),
                no_fix="Look at the report and the video; run the job again when the run itself stopped.")
    sent = {}
    for x in said:
        for key in filter(None, str(x.get("problem") or "").split("+")):
            sent.setdefault(key, []).append({**{k: x.get(k) for k in ("time", "by", "stage", "module", "action")},
                                             "result": x.get("result", "applied"), **{k: x[k] for k in ("from", "of", "answer") if x.get(k)}})
    try:
        built = RI.read_json(p / "system" / "scene.json").get("time")
    except (OSError, ValueError):
        built = None
    rank = {"fail": 0, "error": 1}
    res = sorted(out.values(), key=lambda q: (rank.get(q["severity"], 2), {"isaac": 0, "system": 1, "cad": 2, "concept": 3}.get(q["found_at"], 4)))
    for n, q in enumerate(res, 1):
        q.update(id=f"PB{n:02d}", sent=sent.get(q["key"], []))
        elsewhere(q)
        finish(q)
        q["found_again"] = any(x["result"] == "applied" and (not built or str(x.get("time")) < str(built)) for x in q["sent"])
    return res


def requirement_states(p: Path, d: dict, doc: dict) -> dict:
    import run as FLOW
    C = FLOW.concept_tool()
    f = p / "system" / "verification.json"
    try:
        V = RI.read_json(f)
    except (OSError, ValueError):
        V = None
    live = V is None or (V.get("schema") != "cadtwin.verification.v1") or not all("result" in x for x in V.get("requirements") or [])
    if live:
        V = verification(p, d, doc, [], [], None, write=False)
    mods, now, core = {m["id"]: m for m in doc.get("modules") or []}, {r["id"]: r for r in d.get("requirements") or []}, C.core_hash(d)
    other = not live and not FLOW.is_example(p) and (V.get("of") or {}).get("tools") != tools_version(robots=FLOW.ROBOTS)
    rows = []
    for x in V.get("requirements") or []:
        r, j, why = now.get(x["id"]), x.get("judged") or {}, None
        if r is None:
            continue
        if not live and x.get("evidence"):
            if j.get("requirement") != C.req_hash(r):
                why = f"the requirement or its plan changed since (rev {j.get('rev')} to {r.get('rev')})" if r.get("rev") != j.get("rev") else \
                    "the requirement or its plan changed since"
            else:
                moved = [f"the {'CAD' if k == 'cad' else 'model'} of {i}" for k in ("cad", "sim") for i, v in (j.get(k) or {}).items()
                         if ((mods.get(i) or {}).get(k) or {}).get("version") != v]
                why = (", ".join(moved) + " changed since") if moved else "the design changed since" if j.get("system") and j.get("design") != core else \
                    "the tools that checked it at the system stage changed since: run `system` again" if other and j.get("system") else None
        rows.append({"id": r["id"], "text": r.get("text"), "group": r.get("group"), "level": r.get("level"), "rev": r.get("rev"),
                     "link": x["link"]["status"], "result": x["result"], **({"outside": True} if x.get("outside") else {}),
                     "stale": bool(why), "stale_why": why})
    rows += [{"id": r["id"], "text": r.get("text"), "group": r.get("group"), "level": r.get("level"), "rev": r.get("rev"), "link": "not_linked",
              "result": "not_run", "stale": False, "stale_why": None} for r in d.get("requirements") or [] if r["id"] not in {x["id"] for x in rows}]
    return {"file": None if live else "system/verification.json", "rows": rows,
            "counts": {"result": {k: sum(x["result"] == k and not x["stale"] for x in rows) for k in RESULTS},
                       "link": {k: sum(x["link"] == k for x in rows) for k in LINKS}, "stale": sum(x["stale"] for x in rows)}}


INTEGRATE = Path(__file__).resolve().parents[1] / "2_cad" / "integrate.py"


def together_checks(p: Path, d: dict, doc: dict, rows: list, ups: dict, checks: list) -> None:
    mods = []
    for r in rows:
        m = next((x for x in doc["modules"] if x["id"] == r["id"]), None)
        md = p / m["folder"] / doc["model"] if m and m["folder"] else None
        try:
            step = RI.base_step(md) if md and (md / "logs" / "session.json").exists() else None
        except (OSError, ValueError, KeyError):
            step = None
        if not step or not step.exists():
            continue
        U, P = AF.UP.get(ups.get(r["id"]) or "+Z", AF.UP["+Z"]), r["pose"]
        pose = [[sum(P[i][k] * U[k][j] for k in range(3)) for j in range(3)] + [P[i][3] * 1000.0] for i in range(3)] + [[0.0, 0.0, 0.0, 1.0]]
        mods.append({"id": r["id"], "step": str(step), "pose": pose, "trace": str(md / "work" / "trace.json")})
    if len(mods) < 2:
        return
    spec, res = p / "system" / "integration_spec.json", p / "system" / "integration.json"
    RI.write_json(spec, {"modules": mods, "connections": d.get("connections") or []})
    res.unlink(missing_ok=True)

    def looked():
        subprocess.run([str(RI.PY), "-I", str(INTEGRATE), str(spec), str(res)], env=RI.clean_env(), capture_output=True, timeout=1800,
                       stdin=subprocess.DEVNULL)
        return RI.read_json(res)
    try:
        found = KEEP.kept("together", (INTEGRATE, AF.CADKIT, AF.CHECK_CAD), (
            [[m["id"], m["pose"], KEEP.mark(Path(m["step"]), Path(m["trace"]))] for m in mods], d.get("connections") or []), looked)
        if not res.is_file():
            RI.write_json(res, found)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        found = {"checks": [{"check": "solids_clear", "modules": [m["id"] for m in mods], "status": "unknown",
                             "reason": f"the CADs of the modules could not be set together ({type(e).__name__})"}]}
    for c in found.get("checks") or []:
        who = (c.get("redo") or c["modules"])[0]
        checks.append({"id": f"S{len(checks) + 1:02d}", "check": c["check"], "status": c["status"], "modules": c["modules"], "reason": c["reason"],
                       "scope": "static", "checked": c.get("looked_at", 1), "select": {"module": who} if c["status"] == "fail" else None, "at_m": None,
                       **{k: c[k] for k in ("redo", "connection") if c.get(k)}, **({"overlaps": c["overlaps"][:5]} if c.get("overlaps") else {})})
    REQ.checks(p, d, doc, checks)


def speed_limit(lim: dict) -> float | None:
    from cadtwin.rigid.urdf import NO_LIMIT_VELOCITY
    v = (lim or {}).get("velocity")
    return v if v and v < NO_LIMIT_VELOCITY else None


def move_time(far: float, speed: float | None, top: float | None, endless: bool, accel: float | None = None, least: float = 0.5) -> tuple[float, float]:
    """The share of a move that is replayed and its time. The replay eases each move in and out (half a cosine): its peak speed is pi/2 times
    the mean speed and stays within `top`; with `accel` (a mobile base's floor joints, a fan) its peak acceleration pi²/2 far/T² stays within that.
    A turn without ends that needs longer than LONG_S is shown without some of its full turns, so it stops at the angle where the whole turn stops.
    A short move is shown for at least `least` seconds."""
    need = max(far / speed if speed else 0.0, math.pi / 2 * far / top if top else 0.0, math.pi * math.sqrt(far / (2 * accel)) if accel else 0.0)
    if speed and endless and need > LONG_S:
        share = 1.0 - math.tau * int((1.0 - LONG_S / need) * far / math.tau) / far
        return share, need * share
    return 1.0, (max(least, need) if speed else MOVE_S)


def moving_checks(p: Path, doc: dict, checks: list) -> None:
    for m in doc["modules"]:
        md = p / m["folder"] / doc["model"] if m["folder"] else None
        try:
            motions = (RI.read_json(md / "work" / "trace.json").get("explain") or {}).get("motions") if md else None
            found = RI.read_json(md / "work" / "cad_check.json") if motions else {}
        except (OSError, ValueError, AttributeError):
            continue
        if not motions:
            continue
        out, hit, looked = found.get("motion_outside_envelope"), found.get("motion_overlaps"), found.get("motion_checks")
        hit = hit if hit is None else hit + (found.get("pose_overlaps") or [])
        blank = out is None or hit is None or looked is None
        seen = [r for r in looked or [] if r.get("status") == "checked"]
        blind = [str(r.get("motion")) for r in looked or [] if r.get("status") != "checked"]
        state = "unknown" if blank else "fail" if out or hit else "unknown" if blind or not seen else "pass"
        why = "the CAD check did not look at the motions" if blank else \
            f"{len(seen)} of {len(looked)} motions looked at, each alone at several places of its range{', and the steps in their order' if 'pose_overlaps' in found else ''}: " + ("; ".join(
                [f"{x.get('part')} leaves the module's envelope in {x.get('motion')}" for x in out[:3]]
                + [f"{x.get('a')} meets {x.get('b')} in {x.get('motion')}" for x in hit[:3]])
                + (f"; and {len(out) + len(hit) - len(out[:3]) - len(hit[:3])} more" if len(out) > 3 or len(hit) > 3 else "")
                if out or hit else "the moving parts stay inside the module's envelope and meet no other part of it") \
            + (f"; not looked at: {', '.join(blind)}" if blind else "")
        first = (hit or [{}])[0] if not blank else {}
        checks.append({"id": f"S{len(checks) + 1:02d}", "check": "moving_clear", "status": state, "modules": [m["id"]], "reason": why,
                       "scope": "poses", "checked": len(seen), "select": {"module": m["id"]} if state == "fail" else None,
                       "at_m": first.get("at_m") if state == "fail" else None})


def routes_of(p: Path, doc: dict, rows: list) -> list:
    out = []
    at = {r["id"]: r for r in rows}
    for m, r in ((m, at[m["id"]]) for m in doc["modules"] if m["id"] in at):
        try:
            trace = RI.read_json(p / m["folder"] / doc["model"] / "work" / "trace.json") if m["folder"] else {}
            routes, box = trace.get("routes"), {x.get("name"): x.get("box_m") for x in trace.get("parts") or [] if isinstance(x, dict)}
        except (OSError, ValueError, AttributeError):
            continue
        P, held = r["pose"], AF.line_holds(p / m["folder"] / doc["model"]) if routes and (
                (trace.get("explain") or {}).get("motions") or any(isinstance(x, dict) and x.get("goes_with") for x in trace.get("parts") or [])) else {}
        try:
            body = {str(x).split("/", 1)[-1]: g["name"] for g in RI.read_json(p / r["package"] / "grouping.json")["bodies"] for x in g.get("parts") or []}
        except (OSError, ValueError, KeyError, TypeError):
            body = {}
        for w in routes or []:
            pts = [q for q in w.get("path_m") or [] if isinstance(q, list) and len(q) >= 3] if isinstance(w, dict) else []
            if pts:
                out.append({"module": m["id"], **{k: w.get(k) for k in ("id", "kind", "from", "to", "diameter_mm", "moving", "connection")},
                            "path_m": [[round(sum(P[i][k] * v for k, v in enumerate([*q[:3], 1.0])), 5) for i in range(3)] for q in pts],
                            **({"follow": {"holds": [[x, body.get(n)] for x, n in go["holds"]], "with": [[n, x, box[n]] for n, x in go["with"] if box.get(n)]}}
                               if (go := held.get(str(w.get("id")))) else {})})
    return out


def bundle(p: Path, rows: list, version: str | None) -> Path:
    out = p / "system"
    tmp = out / "assets.zip.tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", f"cadtwin assets of project {p.name}, system version {version}.\n\n"
                   "modules/<id>_<name>/  the rigid-body package of each module: scene.json, URDF files, meshes, report.json\n"
                   "scene.json           where each module stands (metres, up = +Z), the items and the checks\n"
                   "workflow.json        the steps, the joint moves and the transfers\n"
                   "verification.json    every requirement of the request against what was checked for it, and who accepted each stage\n\n"
                   "A value that a package's report marks inferred or pending was not confirmed by a person. The assets are "
                   "tested in Isaac Sim only when system/isaac/report.json of the same version says so. The CAD behind the "
                   "packages is a detailed CAD for review and simulation, not a design released for manufacture.\n")
        for name in ("scene.json", "workflow.json", "verification.json"):
            if (out / name).is_file():
                z.write(out / name, name)
        for r in rows:
            for f in sorted((p / r["package"]).rglob("*")) if r["package"] else []:
                if f.is_file():
                    z.write(f, f"modules/{r['id']}_{r['name']}/{f.relative_to(p / r['package']).as_posix()}")
    os.replace(tmp, out / "assets.zip")
    return out / "assets.zip"


def drive_of(j: dict, basis: dict) -> dict:
    lim = j.get("limits") or {}
    return {"effort": lim.get("effort"), "velocity": lim.get("velocity"), "basis": {k: (basis.get(k) or {}).get("basis") for k in ("effort", "velocity")},
            **({"mimic": j["mimic"]} if j.get("mimic") else {}), **({"passive": True} if j.get("actuated") is False else {}),
            **({"spring": j["spring"]} if j.get("spring") else {})}


def fixed_view(p: Path) -> dict | None:
    try:
        v = RI.read_json(p / "input" / "view.json")
        v = v["view"] if isinstance(v.get("view"), dict) else v
        return {k: v[k] for k in ("eye", "target", "up", "focal_mm", "aperture_mm") if v.get(k) is not None} if v.get("eye") and v.get("target") else None
    except (OSError, ValueError, AttributeError, TypeError):
        return None


def floor_urdf(src: Path, dst: Path, pose: list, floor: dict) -> list:
    import xml.etree.ElementTree as ET

    import numpy as np
    tree = ET.parse(src)
    robot = tree.getroot()
    kids = {j.find("child").get("link") for j in robot.findall("joint")}
    root = next(x.get("name") for x in robot.findall("link") if x.get("name") not in kids)
    P = np.asarray(pose, float)
    R, c = P[:3, :3], (np.linalg.inv(P) @ np.array([*floor["centre"], P[2, 3], 1.0]))[:3]
    links = ["floor_base", "floor_x_link", "floor_y_link", "floor_yaw_link"]
    chain = [("floor_x", "prismatic", 0, np.zeros(3), R.T @ [1, 0, 0]), ("floor_y", "prismatic", 1, np.zeros(3), R.T @ [0, 1, 0]),
             ("floor_yaw", "revolute", 2, c, R.T @ [0, 0, 1]), ("floor_fixed", "fixed", 3, -c, None)]
    new = []
    for name in links:
        L = ET.Element("link", name=name)
        m = ET.SubElement(L, "inertial")
        ET.SubElement(m, "origin", xyz="0 0 0", rpy="0 0 0")
        ET.SubElement(m, "mass", value="0.1")
        ET.SubElement(m, "inertia", ixx="1e-4", ixy="0", ixz="0", iyy="1e-4", iyz="0", izz="1e-4")
        new.append(L)
    for name, kind, k, xyz, axis in chain:
        J = ET.Element("joint", name=name, type=kind)
        ET.SubElement(J, "parent", link=links[k])
        ET.SubElement(J, "child", link=links[k + 1] if k + 1 < len(links) else root)
        ET.SubElement(J, "origin", xyz=" ".join(f"{v:.9g}" for v in xyz), rpy="0 0 0")
        if axis is not None:
            lim = floor["joints"][name]
            ET.SubElement(J, "axis", xyz=" ".join(f"{v:.9g}" for v in axis))
            ET.SubElement(J, "limit", lower=f"{lim['lower']:.9g}", upper=f"{lim['upper']:.9g}", effort="0", velocity=f"{lim['velocity']:.9g}")
        new.append(J)
    for k, x in enumerate(new):
        robot.insert(k, x)
    tree.write(dst, encoding="utf-8", xml_declaration=True)
    return [{"name": name, "type": kind, "home": 0.0, "target": 0.0, "target_basis": "home", "velocity": floor["joints"][name]["velocity"]}
            for name, kind, *_ in chain[:3]]


def mobile_base(robot: dict, folder: Path) -> tuple[list, float]:
    """The links of a mobile robot at the zero pose of its description, [(link, vertices, faces)] in its own frame, lifted so that its lowest
    point is at 0, and how far it was lifted."""
    import numpy as np
    import trimesh
    k = robot.get("kinematics") or {}
    by, T, out = {j["child"]: j for j in k.get("joints") or []}, {}, {}

    def at(link, depth=0):
        if link not in T:
            j = by.get(link)
            T[link] = at(j["parent"], depth + 1) @ ARM._pose(j["xyz"], j["rpy"]) if j and depth < 64 else np.eye(4)
        return T[link]
    for link, m in [(n, x) for n, every in (k.get("meshes") or {}).items() for x in ARM.mesh_rows(every)]:
        if (folder / m["file"]).is_file():
            g = trimesh.load_mesh(folder / m["file"])
            g = g.dump(concatenate=True) if isinstance(g, trimesh.Scene) else g
            out.setdefault(link, []).append((ARM._pose(m.get("xyz") or [0, 0, 0], m.get("rpy") or [0, 0, 0]), np.asarray(g.vertices, float) * (m.get("scale") or 1), g.faces))
    for link, rows in (k.get("shapes") or {}).items():
        for s in rows:
            g = (trimesh.creation.box(extents=s["size"]) if s["type"] == "box" else trimesh.creation.icosphere(radius=s["size"][0]) if s["type"] == "sphere"
                 else trimesh.creation.cylinder(radius=s["size"][0], height=s["size"][1], sections=24))
            out.setdefault(link, []).append((ARM._pose(s["xyz"], s["rpy"]), np.asarray(g.vertices, float), g.faces))
    parts = []
    for link, pieces in out.items():
        V = [(v @ o[:3, :3].T + o[:3, 3]) @ at(link)[:3, :3].T + at(link)[:3, 3] for o, v, _ in pieces]
        F = [np.asarray(f, np.int64) + sum(len(x) for x in V[:n]) for n, (_, _, f) in enumerate(pieces)]
        parts.append((link, np.vstack(V), np.vstack(F)))
    low = min((float(V[:, 2].min()) for _, V, _ in parts), default=0.0)
    return [(link, V - [0, 0, low], F) for link, V, F in parts], low


def rpy_of(R) -> list:
    if abs(R[2][0]) > 1 - 1e-9:  # turned a quarter about y, roll and yaw are one angle
        return [math.atan2(-R[1][2], R[1][1]), -math.copysign(math.pi / 2, R[2][0]), 0.0]
    return [math.atan2(R[2][1], R[2][2]), math.asin(max(-1.0, min(1.0, -R[2][0]))), math.atan2(R[1][0], R[0][0])]


def add_robot():
    import importlib.util
    spec = importlib.util.spec_from_file_location("shape_add_robot", Path(__file__).resolve().parents[1] / "robots" / "add_robot.py")
    AR = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(AR)
    return AR


def own_source(p: Path, c: dict, m: dict, AR) -> tuple:
    """The URDF of a gripper of the person's own, the folder its mesh paths are read in, its joints by name (from the package report) and why
    there is none: the person's URDF (a .zip or a .xacro is unpacked under concept/robots/<id>/), else the package stages 2 and 3 made."""
    t = c.get("tool") or {}
    if t.get("urdf"):
        f, top = p / "concept" / "input" / "robots" / t["urdf"], p / "concept" / "robots" / c["id"]
        if not f.is_file():
            return None, None, {}, f"its URDF {t['urdf']} is not in concept/input/robots"
        shutil.rmtree(top, ignore_errors=True)
        (top / "urdf").mkdir(parents=True)
        if f.suffix.lower() == ".zip":
            with zipfile.ZipFile(f) as z:
                z.extractall(top / "urdf")
        else:
            shutil.copy2(f, top / "urdf" / f.name)
        src = next(iter([*sorted((top / "urdf").rglob("*.urdf")), *sorted((top / "urdf").rglob("*.xacro"))]), None)
        if src is None:
            return None, None, {}, f"{t['urdf']} holds no .urdf or .xacro file"
        return AR.expand(top, {"files": {"urdf": src.relative_to(top).as_posix()}}), top, {}, None
    pkg = p / m["sim"]["package"] if (m.get("sim") or {}).get("package") else None
    if pkg is None:
        return None, None, {}, "its model is not made yet: stages 2 and 3 make it from " + (f"the person's STEP {t['step']}" if t.get("step") else "its description")
    scene = RI.read_json(pkg / "scene.json") if (pkg / "scene.json").exists() else {}
    u = next((a["urdf"] for a in scene.get("articulations") or [] if a.get("urdf") and a.get("fixed_base", True)), None)
    rep = RI.read_json(pkg / "report.json") if (pkg / "report.json").exists() else {}
    return (pkg / u if u else None), pkg, {j["name"]: j for j in rep.get("joints") or [] if isinstance(j, dict)}, None if u else "its package has no URDF"


def turn_back(R, top: Path, AR) -> None:
    """Gives a URDF of a package (R) the frame of its STEP file again: stage 3 turns a model so that its up axis is +z."""
    import xml.etree.ElementTree as ET

    import numpy as np
    back = np.array(((RI.read_json(top / "scene.json") if (top / "scene.json").is_file() else {}).get("up_axis") or {}).get("rotation") or np.eye(4)).T
    if np.allclose(back, np.eye(4)):
        return
    kids = {j.find("child").get("link") for j in R.findall("joint")}
    root = next(x for x in R.findall("link") if x.get("name") not in kids)
    for x in [*(e for tag in ("inertial", "visual", "collision") for e in root.findall(tag)),
              *(j for j in R.findall("joint") if j.find("parent").get("link") == root.get("name"))]:
        o = x.find("origin")
        if o is None:
            o = ET.SubElement(x, "origin")
        T = back @ ARM._pose(AR.nums(o.get("xyz")), AR.nums(o.get("rpy")))
        o.set("xyz", " ".join(f"{v:.12g}" for v in T[:3, 3]))
        o.set("rpy", " ".join(f"{v:.12g}" for v in rpy_of(T)))


def shape_mesh(shapes: list):
    import trimesh
    parts = []
    for s in shapes:
        x = trimesh.creation.box(extents=s["size"]) if s["type"] == "box" else trimesh.creation.cylinder(radius=s["size"][0], height=s["size"][1]) \
            if s["type"] == "cylinder" else trimesh.creation.icosphere(radius=s["size"][0])
        parts.append(x.apply_transform(ARM._pose(s["xyz"], s["rpy"])))
    return trimesh.util.concatenate(parts)


def own_gripper(p: Path, c: dict, m: dict, out: Path, gap: list = ()) -> tuple[dict | None, list]:
    """A gripper of the person's own (a module of role tool) as robots/_tools/<id>.json gives a gripper of the list. Its URDF is written into
    `out` with its meshes, its links and joints named <id>_<name>; the origin of its root link is the middle of its mounting face and +z the
    way it points; the TCP lies on that axis at the grasp line, its y axis along the way the fingers close; the drive is the joint of the
    motion that closes it, open the end of that joint where the fingers stand further apart. What the person did not give is measured on the
    model (`fingers`; `tool.measured` names it). Returns the gripper (None without a model) and what is still open (`gap`)."""
    import xml.etree.ElementTree as ET
    AR, t, mid = add_robot(), c.get("tool") or {}, c["id"]
    src, top, known, why = own_source(p, c, m, AR)
    if why:
        return None, [*gap, why]
    shutil.rmtree(out, ignore_errors=True)
    (out / "meshes").mkdir(parents=True)
    R, pk = ET.parse(src).getroot(), AR.packages(top)
    turn_back(R, top, AR)
    for x in [x for x in R if x.tag not in ("link", "joint", "material")]:
        R.remove(x)
    name = {x.get("name"): f"{mid}_{x.get('name')}" for x in R if x.tag in ("link", "joint")}
    for x in R.findall("link") + R.findall("joint"):
        x.set("name", name[x.get("name")])
        for e in [e for e in (x.find("parent"), x.find("child")) if e is not None]:
            e.set("link", name.get(e.get("link"), e.get("link")))
        if x.find("mimic") is not None:
            x.find("mimic").set("joint", name.get(x.find("mimic").get("joint"), x.find("mimic").get("joint")))
    meshes = {}
    for link in R.findall("link"):
        for i, v in enumerate([v for tag in ("visual", "collision") for v in link.findall(tag)]):
            g = v.find("geometry/mesh")
            rel = AR.mesh_path(g.get("filename"), top, src, pk) if g is not None else None
            if g is not None and not rel:
                link.remove(v)
            elif g is not None:
                shutil.copy2(top / rel, out / "meshes" / f"{link.get('name')}_{i}{Path(rel).suffix.lower()}")
                g.set("filename", f"meshes/{link.get('name')}_{i}{Path(rel).suffix.lower()}")
        row = AR.visual(link, out, out / "x.urdf", {})
        if row is None and AR.shapes(link):
            shape_mesh(AR.shapes(link)).export(out / "meshes" / f"{link.get('name')}_shapes.stl")
            row = {"file": f"meshes/{link.get('name')}_shapes.stl", "xyz": [0.0] * 3, "rpy": [0.0] * 3, "scale": [1.0] * 3}
        if row:
            meshes[link.get("name")] = {**row, "file": (out / row["file"]).as_posix(),
                                        **({"more": [{**x, "file": (out / x["file"]).as_posix()} for x in row["more"]]} if row.get("more") else {})}
    joints = []
    for j in R.findall("joint"):
        mm = j.find("mimic")
        joints.append({**AR.joint_row(j), **({"mimic": {"joint": mm.get("joint"), "multiplier": float(mm.get("multiplier") or 1),
                                                         "offset": float(mm.get("offset") or 0)}} if mm is not None else {})})
    ET.ElementTree(R).write(out / f"{mid}.urdf", encoding="utf-8", xml_declaration=True)
    kids = {j["child"] for j in joints}
    root = next(x.get("name") for x in R.findall("link") if x.get("name") not in kids)
    by = {j["name"]: j for j in joints}
    hit, gap = joint_of(known, t["closes"]) if known and t.get("closes") else None, list(gap)
    drive = f"{mid}_{hit}" if hit else next((n for n in by if t.get("closes") and norm(n) == norm(f"{mid}_{t['closes']}")), None)
    if t.get("closes") and not drive:
        gap.append(f"no joint of its model is the motion {t['closes']} that closes it")
    cup, got = bool(t.get("suction")), None
    if cup:
        got = {"tip": tip_of(joints, meshes, root)}
        got["grasp_mm"] = round(got["tip"] * 1000, 2)
    else:
        got = fingers(joints, meshes, root, [drive] if drive else [] if t.get("closes") else list(by), t.get("grasp_mm"))
    if got is None:
        gap.append(f"which end of its joint {drive} opens it (its fingers do not move apart along it)" if drive else "the motion that closes it")
    drive, o, g_ = (got or {}).get("drive") or drive, t.get("opening_mm"), t.get("grasp_mm")
    measured = {k: got[k] for k, v in (("opening_mm", o), ("grasp_mm", g_)) if got and v is None and got.get(k) is not None}
    if not t.get("closes") and got and not cup:
        measured["closes"] = drive.removeprefix(f"{mid}_")
    far = (known.get(str(drive).removeprefix(f"{mid}_")) or {}).get("values") or {}
    far = next((far[e] for e in ("lower", "upper") if got and drive and by[drive].get(e) == got["open"] and (far.get(e) or {}).get("status") == "assumed"), None)
    if far and "opening_mm" in measured:
        measured["assumed"] = far.get("basis") or "assumed"
    given, o, g_ = o, o or measured.get("opening_mm"), g_ or measured.get("grasp_mm")
    if got and got["tip"] <= 0:
        gap.append(f"the orientation of its model (its {'cup is' if cup else 'fingers are'} behind its mounting face)")
    else:
        gap += [w for w, v in (("its opening range", o), ("the distance from its mounting face to its grasp line", g_)) if v is None and not cup]
    d = (got or {}).get("along")
    closed = got["closed"] if got and given else (got or {}).get("shut", (got or {}).get("closed"))
    kt = {"mount": {"child": root, "xyz": [0.0] * 3, "rpy": [0.0] * 3}, "joints": joints, "meshes": meshes, "drive": drive if got and not cup else None,
          **({"open": got["open"], "closed": closed} if got and not cup else {}),
          **({"suction": {"parent": root, "xyz": [0.0, 0.0, (g_ or 0) / 1000], "rpy": [0.0] * 3}} if cup else {}),
          "tcp": {"parent": root, "xyz": [0.0, 0.0, (g_ or 0) / 1000], "rpy": [0.0, 0.0, round(math.atan2(-d[0], d[1]), 9) if d is not None else 0.0]},
          **({"opening_mm": {"at_open": float(o[1]), "at_closed": float(o[0])}} if o else {})}
    return {"id": mid, "folder": "", "tool": {"name": f"{c.get('title') or c['name']} ({mid})", "urdf": (out / f"{mid}.urdf").as_posix(),
                                              **({"opening_mm": o} if o else {}), **({"measured": measured} if measured else {})}, "kinematics": kt}, gap


def tip_of(joints: list, meshes: dict, root: str) -> float:
    """How far a gripper reaches along +z from its mounting face, its joints at zero (m)."""
    import numpy as np
    T = {root: np.eye(4)}
    for _ in joints:
        T |= {j["child"]: T[j["parent"]] @ ARM._pose(j["xyz"], j["rpy"]) for j in joints if j["parent"] in T}
    return max((float((V @ T[n][:3, :3].T + T[n][:3, 3])[:, 2].max()) for n, m in meshes.items() for V in [ARM.link_mesh(Path(), m)[0]] if n in T and V is not None and len(V)), default=0.0)


def fingers(joints: list, meshes: dict, root: str, drives: list, grasp_mm: float | None = None) -> dict | None:
    """What a gripper's own model says of its fingers: of the joints `drives` the one that moves two of its links apart the most (`drive`), the
    ends of its range where they stand further apart and nearer (`open`, `closed`), the way from one finger to the other in its base frame
    (`along`), how far its fingers reach along +z (`tip`), the line where they hold (`grasp_mm` from the mounting face: the one given, else
    TIP_M behind the finger tips) and the free distance between the faces they turn to each other on that line at both ends (`opening_mm`,
    absent where there is none). Fingers whose model lets them run into each other are closed where they meet (`shut`). None when no joint moves two links apart."""
    import numpy as np
    import trimesh
    child, shape = {j["child"]: j for j in joints}, {}
    for n, m in meshes.items():
        V, F = ARM.link_mesh(Path(), m)
        if V is not None and len(V):
            shape[n] = (np.append((V.min(axis=0) + V.max(axis=0)) / 2, 1.0), V, F)

    def poses(drive, v):
        T = {root: np.eye(4)}

        def pose_(link):
            if link not in T:
                j, mi = child[link], child[link].get("mimic")
                x = (v * mi["multiplier"] + mi["offset"] if mi["joint"] == drive else 0.0) if mi else v if j["name"] == drive else 0.0
                a = np.asarray(j.get("axis") or [0, 0, 1], float)
                T[link] = pose_(j["parent"]) @ ARM._pose(j["xyz"], j["rpy"]) @ ARM._motion(a / np.linalg.norm(a), j["type"], x)
            return T[link]
        return {n: pose_(n) for n in shape}

    best = None
    for j in joints:
        if j["name"] not in drives or j["type"] == "fixed" or j.get("mimic") or None in (j.get("lower"), j.get("upper")):
            continue
        ends = [(v, poses(j["name"], v)) for v in (j["lower"], j["upper"])]
        at = [{n: (T[n] @ shape[n][0])[:2] for n in shape} for _, T in ends]
        moved = [n for n in shape if np.linalg.norm(at[0][n] - at[1][n]) > 1e-6]
        still = [n for n in shape if n not in moved] if len(moved) == 1 else []  # one finger that closes on a fixed one
        far = [max(((float(np.linalg.norm(xy[b] - xy[a])), a, b) for a in moved for b in [*moved, *still] if a != b), default=(0.0, None, None)) for xy in at]
        gain = abs(far[0][0] - far[1][0])
        if gain > 1e-6 and (best is None or gain > best[0]):
            k = int(far[1][0] > far[0][0])
            best = (gain, j["name"], ends[k], ends[1 - k], far[k][1:], at[k])
    if best is None:
        return None
    _, drive, (v_open, T_open), (v_closed, T_closed), (a, b), xy = best
    along = xy[b] - xy[a]
    u = along / np.linalg.norm(along)
    out = {"drive": drive, "open": v_open, "closed": v_closed, "along": along}
    X = {n: np.vstack([shape[n][1], trimesh.sample.sample_surface(trimesh.Trimesh(shape[n][1], shape[n][2], process=False), 40000, seed=0)[0]]) for n in (a, b)}

    def placed(T):
        return [X[n] @ T[n][:3, :3].T + T[n][:3, 3] for n in (a, b)]
    tip = min(float(P[:, 2].max()) for P in placed(T_closed))
    out["tip"] = tip
    line = grasp_mm / 1000 if grasp_mm else tip - TIP_M
    if grasp_mm is None and line > 0:
        out["grasp_mm"] = round(line * 1000, 2)

    def free(T):
        A, B = (P[np.abs(P[:, 2] - line) <= TIP_M / 2][:, :2] @ u for P in placed(T))
        return float(B.min() - A.max()) if len(A) and len(B) else None
    wide, narrow = free(T_open), free(T_closed)
    if wide is not None and narrow is not None and wide > max(narrow, 0.0):
        out["opening_mm"] = [round(max(narrow, 0.0) * 1000, 2), round(wide * 1000, 2)]
        if narrow < 0:
            out["shut"] = v_open + (v_closed - v_open) * wide / (wide - narrow)
    return out


def measured_words(tool: dict) -> str:
    """What was measured on the model of a gripper of the person's own because nobody gave it; empty when all of it was given."""
    m = tool.get("measured") or {}
    return ", ".join(w for w in (f"it opens {m['opening_mm'][0]:g} to {m['opening_mm'][1]:g} mm" + (
                                     f" (no fully open position was specified, the model assumes {m['assumed']})" if m.get("assumed") else "")
                                 if m.get("opening_mm") else None,
                                 f"it holds {m['grasp_mm']:g} mm from its mounting face" if m.get("grasp_mm") else None,
                                 f"the motion {m['closes']} closes it" if m.get("closes") else None) if w)


def job_mesh(m, src: Path, dst: Path) -> str:
    """Copies the mesh a URDF names (element m) to dst, and returns its name there. A Collada file whose parts are shifted in it and which the
    URDF scales is written in metres, scale 1: Isaac's converter scales the points of such a file, not the shifts, and the shapes of a link
    then stand far away from it."""
    import xml.etree.ElementTree as ET
    dst.parent.mkdir(parents=True, exist_ok=True)
    by = {float(x) for x in (m.get("scale") or "1").split()}
    if src.suffix.lower() == ".dae" and len(by) == 1 and by != {1.0}:
        tree, k = ET.parse(src), by.pop()
        ns = tree.getroot().tag[:-len("COLLADA")]
        shifts = [(e, (3, 7, 11) if e.tag == ns + "matrix" else (0, 1, 2)) for n in tree.iter(ns + "node") for e in n if e.tag in (ns + "matrix", ns + "translate")]
        if any(abs(float(e.text.split()[i])) > 1e-9 for e, at in shifts for i in at):
            points = {i.get("source")[1:] for i in tree.iter(ns + "input") if i.get("semantic") == "POSITION"}
            for e, at in [*shifts, *((x.find(ns + "float_array"), None) for x in tree.iter(ns + "source") if x.get("id") in points)]:
                e.text = " ".join(f"{float(x) * k:.9g}" if at is None or i in at else x for i, x in enumerate(e.text.split()))
            ET.register_namespace("", ns.strip("{}"))
            dst = dst.with_name(dst.stem + "_m.dae")
            tree.write(dst, encoding="utf-8", xml_declaration=True)
            m.set("scale", "1 1 1")
            return dst.name
    shutil.copy2(src, dst)
    return dst.name


def job_urdf(folder: Path, r: dict, job: Path, dst: Path, top: Path | None = None, root: str | None = None, names: set | None = None,
             drawn: dict | None = None) -> str:
    """A maker's URDF for the Isaac job at `dst`, for a robot without a local Isaac USD: links, joints and materials only, its meshes copied
    under dst's folder. A link or joint whose name is not in `names` but whose <folder>_<name> is takes that name, as the kinematics of a
    gripper of the list do; with `root` (a name before or after that), only the tree under it is kept. A mesh `drawn` (the
    meshes of the kinematics) gives a link and the URDF does not, a gripper's coupling, is drawn on it. Returns dst relative to the job folder."""
    import xml.etree.ElementTree as ET
    AR = add_robot()
    src = AR.expand(folder, r, top)
    R, pk = ET.parse(src).getroot(), AR.packages(top or folder / "urdf")
    for x in [x for x in R if x.tag not in ("link", "joint", "material")]:
        R.remove(x)
    ren = {x.get("name"): f"{folder.name}_{x.get('name')}" for x in R if x.tag in ("link", "joint") and names
           and x.get("name") not in names and f"{folder.name}_{x.get('name')}" in names}
    for x in R.iter():
        k = "name" if x.tag in ("link", "joint") else "link" if x.tag in ("parent", "child") else "joint" if x.tag == "mimic" else None
        if k and x.get(k) in ren:
            x.set(k, ren[x.get(k)])
    root = ren.get(root, root)
    if root:
        keep, kids = {root}, {}
        for j in R.findall("joint"):
            kids.setdefault(j.find("parent").get("link"), []).append(j.find("child").get("link"))
        todo = [root]
        while todo:
            for c in kids.get(todo.pop(), []):
                keep.add(c)
                todo.append(c)
        for x in [x for x in R if x.tag == "link" and x.get("name") not in keep or x.tag == "joint" and x.find("child").get("link") not in keep
                  or x.tag == "joint" and x.find("parent").get("link") not in keep]:
            R.remove(x)
    for link in R.findall("link"):
        has = set()
        for v in [v for tag in ("visual", "collision") for v in link.findall(tag)]:
            m = v.find("geometry/mesh")
            rel = AR.mesh_path(m.get("filename"), folder, src, pk, top) if m is not None else None
            if m is not None and not rel:
                link.remove(v)
            elif m is not None:
                has.add(rel)
                m.set("filename", rel[:rel.rfind("/") + 1] + job_mesh(m, folder / rel, dst.parent / rel))
        for x in ARM.mesh_rows(drawn[link.get("name")]) if link.get("name") in (drawn or {}) else ():
            if (rel := x["file"]) not in has and (folder / rel).is_file():
                v = ET.SubElement(link, "visual")
                ET.SubElement(v, "origin", **{k: " ".join(f"{n:.9g}" for n in x[k]) for k in ("xyz", "rpy")})
                m = ET.SubElement(ET.SubElement(v, "geometry"), "mesh", scale=" ".join(f"{n:.9g}" for n in x["scale"]))
                m.set("filename", rel[:rel.rfind("/") + 1] + job_mesh(m, folder / rel, dst.parent / rel))
    dst.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(R).write(dst, encoding="utf-8", xml_declaration=True)
    return dst.relative_to(job).as_posix()


SPLIT = {"threshold": 0.05, "preprocess_resolution": 30, "mcts_iterations": 60, "mcts_max_depth": 2, "resolution": 1000, "seed": 0}


def convex_pieces(src: Path) -> list[Path]:
    """The convex pieces of a collision mesh that is not convex itself (a chassis with wheel wells), as files; [] for a convex one. Isaac Sim
    takes the hull of one mesh, which fills its hollows. No piece reaches out of that hull. They are worked out once and kept."""
    import numpy as np
    import trimesh
    if src.suffix.lower() not in (".stl", ".obj"):
        return []
    from cadtwin.rigid.geometry import cache_dir
    out = (cache_dir() or Path(tempfile.gettempdir())) / "meshes" / hashlib.sha256(src.read_bytes() + json.dumps(SPLIT).encode()).hexdigest()[:24]
    if not (out / "done").is_file():
        m = trimesh.load(src, force="mesh")
        pieces = []
        if not m.is_convex:
            import coacd
            coacd.set_log_level("off")
            print(f"  {src.name}: worked into convex pieces (some minutes, once)", flush=True)
            pieces = [x for x in (within(v, m.convex_hull) for v, _ in coacd.run_coacd(coacd.Mesh(m.vertices, m.faces), **SPLIT)) if x is not None]
        out.mkdir(parents=True, exist_ok=True)
        for k, V in enumerate(pieces):
            trimesh.Trimesh(np.asarray(V)).convex_hull.export(out / f"{k:03d}.stl")
        (out / "done").touch()
    return sorted(out.glob("*.stl"))


def within(points, hull):
    """The corners of the part of a convex piece (its points) that lies in a convex mesh, or None when nothing of it does."""
    import numpy as np
    from scipy.optimize import linprog
    from scipy.spatial import ConvexHull, HalfspaceIntersection
    H = np.unique(np.vstack([ConvexHull(points).equations, ConvexHull(hull.vertices).equations]).round(9), axis=0)
    r = linprog([0, 0, 0, -1], A_ub=np.hstack([H[:, :3], np.linalg.norm(H[:, :3], axis=1)[:, None]]), b_ub=-H[:, 3], bounds=[(None, None)] * 3 + [(0, None)])
    return HalfspaceIntersection(H, r.x[:3]).intersections if r.status == 0 and r.x[3] > 1e-5 * hull.scale else None


def mobile_urdf(robot: dict, folder: Path, job: Path, dst: Path, asset: dict, floor: dict, pkg: tuple | None = None) -> tuple[list, str, list]:
    """The maker's URDF of a mobile robot for the Isaac job, at `dst`: every joint of it fixed, a floor chain (floor_x, floor_y, floor_yaw) in
    front of its root, its lowest point on the floor, and the package of its module (pkg: its URDF and world pose) fixed on the link it carries.
    Its meshes are copied under job/robots/<id>/; its links and joints whose names the package uses get its id in front.
    Returns the drive rows of the floor joints, the name of the link that carries, and the links of the robot itself."""
    import importlib.util
    import xml.etree.ElementTree as ET

    import numpy as np
    spec = importlib.util.spec_from_file_location("shape_add_robot", Path(__file__).resolve().parents[1] / "robots" / "add_robot.py")
    AR = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(AR)
    src = AR.expand(folder, robot)
    tree, pk = ET.parse(src), AR.packages(folder / "urdf")
    R = tree.getroot()
    for x in [x for x in R if x.tag not in ("link", "joint", "material")]:
        R.remove(x)
    kids = {j.find("child").get("link"): j for j in R.findall("joint")}
    root = next(x.get("name") for x in R.findall("link") if x.get("name") not in kids)
    T = {}

    def at(link):
        if link not in T:
            j, o = kids.get(link), (kids.get(link).find("origin") if kids.get(link) is not None else None)
            T[link] = np.eye(4) if j is None else at(j.find("parent").get("link")) @ ARM._pose(
                AR.nums(o.get("xyz") if o is not None else None), AR.nums(o.get("rpy") if o is not None else None))
        return T[link]
    for link in R.findall("link"):
        for v in [v for tag in ("visual", "collision") for v in link.findall(tag)]:
            m = v.find("geometry/mesh")
            rel = AR.mesh_path(m.get("filename"), folder, src, pk) if m is not None else None
            if m is not None and not rel:
                link.remove(v)
            elif m is not None:
                to = job / "robots" / folder.name / rel
                m.set("filename", os.path.relpath(to.with_name(job_mesh(m, folder / rel, to)), dst.parent).replace("\\", "/"))
                pieces = convex_pieces(folder / rel) if v.tag == "collision" else []
                for f in pieces:
                    one = copy.deepcopy(v)
                    shutil.copy2(f, to.with_name(f"{to.stem}_{f.name}"))
                    one.find("geometry/mesh").set("filename", os.path.relpath(to.with_name(f"{to.stem}_{f.name}"), dst.parent).replace("\\", "/"))
                    link.append(one)
                if pieces:
                    link.remove(v)
    for j in R.findall("joint"):
        if j.get("type") != "fixed":
            j.set("type", "fixed")
            for x in [x for x in j if x.tag not in ("parent", "child", "origin")]:
                j.remove(x)
    P, mount, links = ET.parse(pkg[0]).getroot() if pkg else None, asset["mount"], ["floor_base", "floor_x_link", "floor_y_link", "floor_yaw_link"]
    theirs = {*links, *MOTION.FLOOR, "floor_fixed", *(x.get("name") for x in (P if P is not None else []) if x.tag in ("link", "joint"))}
    ren = {x.get("name"): f"{folder.name}_{x.get('name')}" for x in R if x.tag in ("link", "joint") and x.get("name") in theirs}
    M = np.asarray(asset["pose"], float) @ np.array([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, -float(asset.get("lowest_m") or 0.0)], [0, 0, 0, 1]]) @ at(mount)
    for x in R.iter():
        if x.tag in ("link", "joint") and x.get("name") in ren or x.tag in ("parent", "child") and x.get("link") in ren:
            x.set("name" if x.tag in ("link", "joint") else "link", ren[x.get("name" if x.tag in ("link", "joint") else "link")])
    mount, new, own_links = ren.get(mount, mount), [], [x.get("name") for x in R.findall("link")]
    for name in links:
        L = ET.Element("link", name=name)
        m = ET.SubElement(L, "inertial")
        ET.SubElement(m, "origin", xyz="0 0 0", rpy="0 0 0")
        ET.SubElement(m, "mass", value="0.1")
        ET.SubElement(m, "inertia", ixx="1e-4", ixy="0", ixz="0", iyy="1e-4", iyz="0", izz="1e-4")
        new.append(L)
    chain = [("floor_x", "prismatic", "1 0 0"), ("floor_y", "prismatic", "0 1 0"), ("floor_yaw", "revolute", "0 0 1")]
    for k, (name, kind, axis) in enumerate([*chain, ("floor_fixed", "fixed", None)]):
        J = ET.Element("joint", name=name, type=kind)
        ET.SubElement(J, "parent", link=links[k])
        ET.SubElement(J, "child", link=links[k + 1] if k + 1 < len(links) else ren.get(root, root))
        ET.SubElement(J, "origin", xyz="0 0 0" if axis else f"0 0 {-float(asset.get('lowest_m') or 0.0) or 0.0:.9g}",
                      rpy="0 0 0" if axis else f"0 0 {math.radians(asset['at'].get('yaw_deg') or 0):.9g}")
        if axis:
            lim = floor["joints"][name]
            ET.SubElement(J, "axis", xyz=axis)
            ET.SubElement(J, "limit", lower=f"{lim['lower']:.9g}", upper=f"{lim['upper']:.9g}", effort="1000", velocity=f"{lim['velocity']:.9g}")
        new.append(J)
    if P is not None:
        own = {j.find("child").get("link") for j in P.findall("joint")}
        top = next(x.get("name") for x in P.findall("link") if x.get("name") not in own)
        O = np.linalg.inv(M) @ np.asarray(pkg[1], float)
        J = ET.Element("joint", name=f"{mount}_carries_{top}", type="fixed")
        ET.SubElement(J, "parent", link=mount)
        ET.SubElement(J, "child", link=top)
        ET.SubElement(J, "origin", xyz=" ".join(f"{v:.9g}" for v in O[:3, 3]), rpy=" ".join(f"{v:.9g}" for v in rpy_of(O)))
        R.extend([*P, J])
    for k, x in enumerate(new):
        R.insert(k, x)
    tree.write(dst, encoding="utf-8", xml_declaration=True)
    return [{"name": name, "type": kind, "home": 0.0, "target": 0.0, "target_basis": "home", "velocity": floor["joints"][name]["velocity"],
             "effort": 1000.0, "basis": {"effort": "estimate", "velocity": "source" if asset.get("max_speed_mps") and name != "floor_yaw" else "estimate"}}
            for name, kind, _ in chain], mount, own_links


def job_lines(r: dict, routes: list, urdfs: list, whose: dict, frame: list) -> list:
    """The lines of a module whose ends move apart, for the picture of the Isaac run: the way of each in the frame of the module, what holds it at which
    length, and the boxes of what is drawn along it. What holds it and is in no body of the model stands with the first body of the module."""
    out, base = [], next(((u, b) for b, u in whose.items()), None)
    for w in routes:
        if w.get("module") != r["id"] or not w.get("follow") or not base:
            continue
        P, holds = r["pose"], [[s, *((whose[b], b) if b in whose else base)] for s, b in w["follow"]["holds"]]
        if len({tuple(h[1:]) for h in holds}) > 1:
            out.append({"id": w.get("id"), "module": r["id"], "urdfs": urdfs, "pose_m": frame, "holds": holds, "with": [[s, box] for _, s, box in w["follow"]["with"]],
                        "path_m": [[round(sum(P[k][i] * (q[k] - P[k][3]) for k in range(3)), 5) for i in range(3)] for q in w["path_m"]]})
    return out


def isaac(p: Path, rows: list, steps: list, carried: dict, left=(), more: dict | None = None, of: dict | None = None) -> str:
    home, mine, more = p / "system" / "isaac", [r for r in rows if r["package"]], more or {}
    videos(p, rows)
    if not mine:
        return "no Isaac job: no module has a package yet"
    import run as FLOW
    slow = [f"{r['id']} carries {g}: {t['replay_only']}" for r in rows if (g := (r.get("asset") or {}).get("gripper"))
            and (t := RI.read_json(FLOW.ROBOTS / "_tools" / f"{g}.json") if (FLOW.ROBOTS / "_tools" / f"{g}.json").is_file() else {}).get("replay_only")]
    if slow:
        shutil.rmtree(home / "job", ignore_errors=True)
        return "no Isaac job: " + "; ".join(slow)
    sys.path[:0] = [x for x in (str(SIM / "eval"), str(SIM / "src")) if x not in sys.path]
    try:
        from cadtwin_eval.isaac_job import bench_job
        from cadtwin_eval.isaac_package import usd_name
        shutil.rmtree(home / "job", ignore_errors=True)
        bench_job([{"model": r["id"], "variant": "module", "package_dir": p / r["package"]} for r in mine], home / "job")
    except (ImportError, OSError, KeyError, ValueError) as e:
        return f"no Isaac job: {type(e).__name__}: {e}"
    import run as FLOW
    job = {**RI.read_json(home / "job" / "job.json"), "of": of}
    urdfs, owner, bodies, whose, mounts = [], {}, {}, {}, {}

    def base(r, dst, pkg=None):
        a = r["asset"]
        holds, mounts[r["id"]], links = mobile_urdf(RI.read_json(FLOW.ROBOTS / a["robot"] / "robot.json"), FLOW.ROBOTS / a["robot"], home / "job", dst, a, r["floor"], pkg)
        owner.update({(r["id"], j): f"{r['id']}_{a['robot']}" for j in MOTION.FLOOR})
        return {"name": f"{r['id']}_{a['robot']}", "urdf": dst.relative_to(home / "job").as_posix(), "fixed_base": True, "pose_m": spot(a["at"]["x"], a["at"]["y"], 0.0),
                "drive_hold_targets": holds, "one_body": links, **({"usd": a["usd"]} if a.get("usd") else {})}
    for r, e in zip(mine, job["entries"], strict=True):
        e["owners"] = {item["name"]: r["id"] for item in e["urdfs"]}
        pkg = p / r["package"]
        if (pkg / "flexible.json").is_file():  # the parts that bend are in no body: an extension reads them next to the bodies
            to = (home / "job" / e["urdfs"][0]["urdf"]).parent
            shutil.copy2(pkg / "flexible.json", to)
            shutil.copytree(pkg / "flexible", to / "flexible") if (pkg / "flexible").is_dir() else None
        rep = RI.read_json(pkg / "report.json") if (pkg / "report.json").exists() else {}
        known, basis = {j["name"]: j for j in rep.get("joints") or [] if isinstance(j, dict)}, (rep.get("dynamics") or {}).get("joints") or {}
        arts = {usd_name(x["name"]): x for x in RI.read_json(pkg / "scene.json").get("articulations") or []}
        for item in e["urdfs"]:
            if r.get("as_items") and set((arts.get(item["name"]) or {}).get("bodies") or ["-"]) <= set(r["as_items"]):
                continue  # the items of the batch stand there
            item["drive_hold_targets"] = [{**h, **drive_of(known.get(h["name"]) or {}, basis.get(h["name"]) or {})} for h in item["drive_hold_targets"]]
            carries = (r.get("asset") or {}).get("body") and r.get("floor") and item.get("fixed_base", True)
            name = f"{r['id']}_{r['asset']['robot']}" if carries else f"{r['id']}_{item['name']}"
            whose[name] = r["id"]
            at = item.get("pose_m") or I4
            urdfs.append({**item, "name": name, "pose_m": [[sum(r["pose"][i][k] * at[k][j] for k in range(4)) for j in range(4)] for i in range(4)]})
            owner.update({(r["id"], h["name"]): name for h in item["drive_hold_targets"]})
            if carries:
                src = home / "job" / item["urdf"]
                u = base(r, src.with_name(f"{src.stem}_on_{r['asset']['robot']}.urdf"), (src, urdfs[-1]["pose_m"]))
                urdfs[-1].update(u, drive_hold_targets=item["drive_hold_targets"] + u["drive_hold_targets"])
            elif r.get("floor") and item.get("fixed_base", True):
                u, src = urdfs[-1], home / "job" / item["urdf"]
                dst = src.with_name(f"{src.stem}_floor.urdf")
                u["drive_hold_targets"] = item["drive_hold_targets"] + floor_urdf(src, dst, u["pose_m"], r["floor"])
                u["urdf"] = dst.relative_to(home / "job").as_posix()
                owner.update({(r["id"], j): name for j in MOTION.FLOOR})
            bodies.update({(r["id"], b): name for b in (arts.get(item["name"]) or {}).get("bodies") or []})
        own = {b: x["name"] for x in e["urdfs"] for b in (arts.get(x["name"]) or {}).get("bodies") or []}
        e["lines"] = job_lines(r, more.get("routes") or [], [x["name"] for x in e["urdfs"]], own, I4)
    for r in rows:
        if (r.get("asset") or {}).get("body") and r.get("floor") and not r["package"]:
            (home / "job" / "robots").mkdir(parents=True, exist_ok=True)
            urdfs.append({**base(r, home / "job" / "robots" / f"{r['id']}_{r['asset']['robot']}.urdf"), "counts": {}, "locked_joints": []})
            whose[urdfs[-1]["name"]] = r["id"]
    ride = {r["id"]: f"{r['id']}_{r['asset']['robot']}" for r in rows if (r.get("asset") or {}).get("body") and r.get("floor")}
    arms_ = [carried["arm"]] if carried.get("arm") else carried.get("arms") or []
    arm_name = {a["module"]: f"{a['module']}_{a['robot']}" for a in arms_}
    for arm in arms_:
        if (arm["files"] / "Isaac").is_dir():
            shutil.copytree(arm["files"], home / "job" / "assets", dirs_exist_ok=True)
        else:  # no local Isaac USD: the arm, and a gripper of the list on it, come from the makers' URDFs (Isaac's asset server is not needed)
            rb, rid = RI.read_json(FLOW.ROBOTS / arm["robot"] / "robot.json"), arm["robot"]
            arm["urdf"] = job_urdf(FLOW.ROBOTS / rid, rb, home / "job", home / "job" / "robots" / rid / f"{rid}.urdf")
            kt, gid = arm["kinematics"].get("tool") or {}, arm.get("gripper")
            tf = FLOW.ROBOTS / "_tools" / f"{gid}.json"
            if arm.get("tool") and not arm.get("tool_folder") and gid and tf.is_file():
                listed = RI.read_json(tf)
                t = listed["tool"]
                names = {kt["mount"]["child"], *(j["name"] for j in kt.get("joints") or []), *(kt.get("meshes") or {})}
                arm["tool"] = {"name": arm["tool"]["name"], "mount": arm["tool"]["mount"],
                               "urdf": job_urdf(FLOW.ROBOTS / "_tools" / gid, {"files": {"urdf": t["urdf"]}, "xacro_args": t.get("xacro_args")}, home / "job",
                                                home / "job" / "tools" / gid / f"{gid}.urdf", FLOW.ROBOTS / "_tools" / gid,
                                                t.get("root") or kt["mount"]["child"], names, listed["kinematics"].get("meshes"))}
        if arm.get("tool_folder"):
            shutil.copytree(arm["tool_folder"], home / "job" / "tools" / arm["tool_folder"].name, dirs_exist_ok=True)
    fixed = [{"item": x["item"], "t0": x["t0"], "t1": x["t1"], **{k: x[k] for k in ("at", "rel") if x.get(k)},
              "to": {"item": x["to"]["item"], **({"locked": True} if x["to"].get("locked") else {})} if x["to"].get("item") else
              {"urdf": bodies[(x["to"]["module"], x["to"]["body"])], "link": x["to"]["body"]}}
             for x in more.get("attach") or [] if x["to"].get("item") or (x["to"].get("module"), x["to"].get("body")) in bodies]
    fixed += [{"item": h["item"], "t0": h["t0"], "t1": h["t1"], "at": h["at0"],
               "to": {"arm": h["body"], **({"of": arm_name[h["arm"]]} if len(arms_) > 1 else {})}, "by": h["by"]}
              for h in (carried.get("holds") or []) if h.get("suction")]

    def arm_doc(arm):
        return {"name": arm_name[arm["module"]], **({"module": arm["module"]} if len(arms_) > 1 else {}),
                **({"urdf": arm["urdf"]} if arm.get("urdf") else {"usd": f"Isaac/Robots/{arm['usd']}"}), "pose_m": arm["pose"],
                "joints": arm["joints"], "frames": arm["frames"], "kinematics": arm["kinematics"],
                **({"tool_boxes": arm["tool_boxes"]} if arm.get("tool_boxes") else {}), **({"tool": arm["tool"]} if arm.get("tool") else {}),
                **({"mount": {"urdf": ride[arm["on"]], "link": mounts[arm["on"]]}} if arm.get("on") in ride else {})}
    job["entries"].append({
        "name": "system", "owners": whose, "urdfs": urdfs,
        "assets": [{"name": f"{r['id']}_{r['asset']['robot']}", "usd": r["asset"]["usd"], "pose_m": r["asset"]["pose"]}
                   for r in rows if r.get("asset") and r["asset"].get("usd") and r["id"] not in arm_name and r["id"] not in ride],
        **({"arm": arm_doc(arms_[0]),
            "holds": [{"item": h["item"], "link": h["body"], "t0": h["t0"], "t1": h["t1"], "pose": h["pose"]} for h in carried["holds"] if not h.get("suction")]}
           if len(arms_) == 1 else
           {"arms": [arm_doc(a) for a in arms_],
            "holds": [{"item": h["item"], "arm": arm_name[h["arm"]], "link": h["body"], "t0": h["t0"], "t1": h["t1"], "pose": h["pose"]}
                      for h in carried["holds"] if not h.get("suction")]} if arms_ else {}),
        "items": [{"id": i["id"], "shape": i["shape"], "size_m": i["size_m"], "mass_kg": i["mass_kg"], **{k: i[k] for k in ("hollow", "round") if i.get(k)},
                   "pose_m": [*i["pose"][:2], [*i["pose"][2][:3], i["pose"][2][3] + 0.0002], i["pose"][3]]} for i in carried.get("items") or []],
        "boxes": [{"name": r["id"], "size_m": r["size_m"],
                   "pose_m": pose(r["place"], [[-s / 2 for s in r["size_m"]], [s / 2 for s in r["size_m"]]]),
                   **({"collides": True} if r.get("seats") else {})}
                  for r in rows if not r["package"] and r["size_m"] and not (r.get("asset") or {}).get("usd") and r["id"] not in ride],
        **({"solids": more["solids"]} if (more or {}).get("solids") else {}),
        "lines": [x for r in mine for x in job_lines(r, more.get("routes") or [], [n for n, m in whose.items() if m == r["id"]],
                                                     {b: n for (m, b), n in bodies.items() if m == r["id"]}, r["pose"])],
        "moves": [{"urdf": owner[(m["module"], m["joint"])], "joint": m["joint"], "from": m["from"], "to": m["to"],
                   "start_s": round(s["start_s"] + m["start_s"], 2), "seconds": m["seconds"], "module": m["module"], "row": s["n"],
                   **({"operation": s["operation"]} if s.get("operation") else {}),
                   **({"turn_of": m["turn_of"]} if m.get("turn_of") is not None else {})}
                  for s in steps for m in s.get("moves") or [] if "to" in m and not pressed(s, m) and (m["module"], m.get("joint")) in owner],
        "joint_expect": [{"urdf": owner[(m["module"], m["joint"])], "joint": m["joint"], "to": m["to"], "t0": round(s["start_s"], 2),
                          "t1": round(s["start_s"] + s["seconds"], 2), "module": m["module"], "row": s["n"], **({"operation": s["operation"]} if s.get("operation") else {})}
                         for s in steps for m in s.get("moves") or [] if pressed(s, m) and (m["module"], m.get("joint")) in owner],
        "waves": [{"urdf": owner[(w["module"], w["joint"])], **w}
                  for w in more.get("waves") or [] if (w["module"], w["joint"]) in owner],
        "attach": fixed, "sets": more.get("sets") or [], "expect": more.get("expect") or [],
        "apart": [{"urdf": bodies[(x["module"], x["body"])], "link": x["body"], "item": x["item"], **({"takes": True} if x.get("takes") else {})}
                  for x in more.get("apart") or [] if (x["module"], x["body"]) in bodies],
        "goes_with": [{"urdf": bodies[(r["id"], b)], "link": b, "item": i} for r in mine for b, i in (r.get("goes_with") or {}).items() if (r["id"], b) in bodies],
        **({"tool_ghosts": [{"urdf": bodies[(x["module"], x["body"])], "link": x["body"]} for x in more["tool_ghosts"] if (x["module"], x["body"]) in bodies]}
           if (more or {}).get("tool_ghosts") else {}),
        "seconds": more.get("seconds"), "left_out": list(left)})
    for r, e in zip(mine, job["entries"], strict=False):
        e["played"] = sorted({m["joint"] for k in ("moves", "waves") for m in job["entries"][-1][k] if m["module"] == r["id"]})
    note = runner_update(p)
    job["of"] = {**(of or {}), "runner": code_version(runner_of(p)), "job": hashlib.sha256(json.dumps(job["entries"], sort_keys=True, default=str).encode("utf-8")).hexdigest()[:12]}
    if fixed_view(p):
        job["view"] = fixed_view(p)
    RI.write_json(home / "job" / "job.json", job)
    shutil.copy2(runner_of(p), home / "job" / "isaac_motion.py")
    return f"Isaac job: {home / 'job'} ({len(job['entries'])} entries)" + (f"; {note}" if note else "")


def scenario(words) -> dict:
    out = {}
    for w in words or []:
        k, _, v = str(w).partition("=")
        if not k.strip() or not (v == "never" or (v.isdigit() and int(v) > 0)):
            raise SystemExit(f"--scenario takes <repeat id>=<rounds until its condition is met>|never, not {w!r}")
        out[k.strip()] = "never" if v == "never" else int(v)
    return out


def review_checks(p: Path, model: str, checks: list, steps: list, missing: list) -> list[str]:
    import review as REV
    gone = {s.get("check") for s in steps if s.get("state") == "missing"}  # that nothing carries a row out is no judgement, nor is what a module asks for
    failed = [{"id": c["id"], "rule": c["check"], "reason": c["reason"]} for c in checks
              if c.get("status") == "fail" and c.get("check") not in ("workflow_shown", "change_request") and c["id"] not in gone]
    if not failed:
        return []
    files = ["system/scene.json", "system/workflow.json", "concept/design.json", "modules/<id>_<name>/<model>/result/package/report.json (the model of each module)"]
    freed = REV.release(checks, REV.review(p, "system", "scene", model, failed, files, print), REV.record_of(p, "system", "scene", model, failed))
    for s in steps:
        if s.get("state") == "collides" and s.get("check") in freed:
            s["state"], s["released"] = "shown", True
    ws = next((c for c in checks if c.get("check") == "workflow_shown"), None)
    if freed and ws and steps:
        shown, hit = sum(s["state"] == "shown" for s in steps), sum(s["state"] == "collides" for s in steps)
        ws["status"] = "pass" if shown == len(steps) else "fail"
        ws["reason"] = (f"{shown} of {len(steps)} rows of the batch are carried out by the joints, the arm and the items of the assets"
                        + (f"; {hit} run into something; {len(missing)} have nothing that carries them out" if shown != len(steps) else ""))
        ws["select"] = {"row": next(s["n"] for s in steps if s["state"] != "shown")} if shown != len(steps) else None
    return freed


def run(p: Path, a=None) -> int:
    import numpy as np
    import reach as REACH
    import run as FLOW
    doc = FLOW.status(p)
    d = FLOW.design(p) or {}
    by_id = {m["id"]: m for m in d.get("modules") or []}
    rows, x = [], 0.0
    plays, reports, traces, ups, known, C, tools = {}, {}, {}, {}, FLOW.robots(), FLOW.concept_tool(), {}
    for m in doc["modules"]:
        c = by_id.get(m["id"], {})
        if c.get("role") == "tool":
            tools[m["id"]] = (c, m)
        if c.get("outside") or c.get("role") == "tool":
            continue
        md = p / m["folder"] / doc["model"] if m["folder"] else None
        pkg = p / m["sim"]["package"] if m["sim"] and m["sim"]["package"] else None
        report = RI.read_json(pkg / "report.json") if pkg and (pkg / "report.json").exists() else {}
        scene = RI.read_json(pkg / "scene.json") if pkg and (pkg / "scene.json").exists() else {}
        up = ((scene.get("up_axis") or {}).get("axis")) or "+Z"
        box = (box_of(md, up) if md else None) or (package_box(pkg, report) if pkg else None)
        size = c.get("size_m") or ([round(box[1][i] - box[0][i], 4) for i in range(3)] if box else None)
        place = c.get("place")
        if not place:
            w = size[0] if size else 0.3
            place = {"x": x + w / 2, "y": (size[1] if size else 0.3) / 2, "yaw_deg": 0}
            x += w + 0.1
        try:
            drawn = RI.read_json(md / "work" / "drawn_at.json").get("place") if md else None
        except (OSError, ValueError, AttributeError):
            drawn = None
        page = (m["sim"] or {}).get("review") or (m["cad"] or {}).get("review")
        rows.append({"id": m["id"], "name": m["name"], "kind": m["kind"], "size_m": size, "place": place, "box_m": box,
                     "pose": moved(place, drawn, box, c.get("size_m")), "package": m["sim"]["package"] if m["sim"] else None,
                     "review_data": FLOW.rel(p, (p / page).with_name("review_data.js")) if page else None,
                     "asset": asset_of(c, known), "seats": [x["id"] for x in c.get("seats") or []],
                     "urdf": [a["urdf"] for a in scene.get("articulations") or [] if a.get("urdf")],
                     "detachable": [b for a in scene.get("articulations") or [] if not a.get("fixed_base", True) for b in a.get("bodies") or []]})
        plays[m["id"]], reports[m["id"]], ups[m["id"]] = [s for s in scene.get("motions") or [] if isinstance(s, dict)], report, up
        try:
            traces[m["id"]] = RI.read_json(md / "work" / "trace.json") if md else {}
        except (OSError, ValueError):
            traces[m["id"]] = {}
    out = p / "system"
    out.mkdir(exist_ok=True)
    kinds, (spots, items), arms = {x["id"]: x for x in d.get("items") or []}, things(d, C), {}
    mods = {r["id"]: solid(p / r["review_data"], r["pose"], reports[r["id"]], bool(r["package"])) for r in rows if r["review_data"]}
    mods, drawn = {k: v for k, v in mods.items() if v}, drawings(p, kinds, FLOW.rel)
    drawn_items(p, rows, mods, items, kinds, drawn, FLOW.rel)
    tied(rows, mods, traces, items)
    checks = [{**c, "scope": "static", "checked": 1, "select": {"module": c["modules"][0]} if c["status"] == "fail" else None, "at_m": None}
              for c in box_checks(d.get("space") or {}, rows, C)]
    for c in item_sizes(p, d, rows, kinds, drawn, C):
        checks.append({"id": f"S{len(checks) + 1:02d}", **c})
    shape_checks(p, rows, mods, reports, checks)
    moving_checks(p, doc, checks)
    together_checks(p, d, doc, rows, ups, checks)
    draft = any(m.get("needs_cad") and not (m.get("sim") or {}).get("package") for m in doc["modules"])
    made = FLOW.system_from((doc.get("stages") or {}).get("concept") or {}, doc["modules"], p)
    version = FLOW.word(*[f"{k}:{v}" for k, v in made.items()])
    for r in rows:
        file = FLOW.ROBOTS / r["asset"]["robot"] / "robot.json" if r["asset"] and r["asset"]["kind"] != "mobile" else None
        robot = ARM.robot_of(FLOW.ROBOTS, r["asset"]) if file and file.is_file() else {}
        gid, gap, mine = (r["asset"] or {}).get("gripper"), [], None
        if robot.get("kinematics") and gid in tools:
            bare = {**robot, "kinematics": {x: v for x, v in robot["kinematics"].items() if x != "tool"}, "tools": []}
            mine, gap = own_gripper(p, *tools[gid], out / "tools" / gid)
            robot, r["asset"]["tool"] = ARM.with_tool(bare, mine) if mine else bare, f"{tools[gid][0].get('title') or tools[gid][0]['name']} ({gid})"
            if mine and measured_words(mine["tool"]):
                r["asset"]["tool_measured"] = mine["tool"]["measured"]
        model = ARM.load(robot) if robot.get("kinematics") else None
        k = robot.get("kinematics") or {}
        if model and not all((file.parent / y["file"]).is_file() for x in (k, k.get("tool") or {}) for m in (x.get("meshes") or {}).values()
                             for y in ARM.mesh_rows(m)):
            print(maker_files(r["asset"]["robot"], None if gid in tools else gid))
        if model:
            place_, drawn_with = FLOW.ROBOTS / r["asset"]["robot"], [x for part in (k, k.get("tool") or {}) for m in (part.get("meshes") or {}).values()
                                                                    for x in ARM.mesh_rows(m)]
            page, boxes = kept_page(robot, model, place_)
            stated = REACH.link_boxes(FLOW.ROBOTS / r["asset"]["robot"], gid)
            if mine:
                stated |= {n: [(np.asarray(lo, float), np.asarray(hi, float)) for lo, hi in v] for n, v in REACH.slabs(Path(), mine["kinematics"]["meshes"]).items()}
            if part := tool_parts(d, r["id"]):  # the tool as the design builds it
                robot = ARM.extend(robot, part)
                model = ARM.load(robot)
                boxes = {**(boxes or stated), **{ln: [*(boxes or stated).get(ln, []), *bs] for ln, bs in ARM.part_boxes(robot).items()}}
            if stated:
                model["still"] = REACH.still_boxes(place_, robot, model, stated)
            gap_ = KEEP.kept("tool_gap", (Path(__file__), Path(ARM.__file__)), (robot, *(place_ / x["file"] for x in drawn_with)),
                             lambda robot=robot, model=model, place_=place_: tool_gap(robot, model, place_), lambda got: got is not None)
            arms[r["id"]] = {"model": model, "pose": r["asset"]["pose"], "robot": robot, "on": r["asset"].get("on"), "tool_gap": gap_,
                             "boxes": {**stated, **{k: v for k, v in boxes.items() if stated.get(k, v)}} if boxes else stated,
                             **({"own": {"id": gid, "folder": out / "tools" / gid if mine else None,
                                         "open": f"the arm carries {tools[gid][0].get('title') or tools[gid][0]['name']} ({gid}), the person's own gripper, and "
                                                 f"its grips are not planned while this is open: {'; '.join(gap)}" if gap else None}} if gid in tools else {})}
            if r["asset"].get("on"):
                arms[r["id"]]["stow"] = stow_of(robot, model)
                model["home"] = list(arms[r["id"]]["stow"]["q"])
            if page:
                (out / "arm").mkdir(exist_ok=True)
                (out / "arm" / f"{r['id']}_review_data.js").write_text(f"window.CADTWIN_REVIEW = {json.dumps(page)};\n", encoding="utf-8")
                r["asset"]["review_data"] = FLOW.rel(p, out / "arm" / f"{r['id']}_review_data.js")
    bases = {}
    for r in rows:
        a = r["asset"] or {}
        robot = RI.read_json(FLOW.ROBOTS / a["robot"] / "robot.json") if a.get("kind") == "mobile" and (FLOW.ROBOTS / a["robot"] / "robot.json").is_file() else {}
        urdf = (robot.get("files") or {}).get("urdf")
        if robot.get("kinematics") and urdf and not (FLOW.ROBOTS / a["robot"] / urdf).is_file():
            print(maker_files(a["robot"]))
        page, pts, low, links = mobile_page(robot, FLOW.ROBOTS / a["robot"]) if robot.get("kinematics") else (None, None, 0.0, {})
        if page is None:
            continue
        (out / "mobile").mkdir(exist_ok=True)
        (out / "mobile" / f"{r['id']}_review_data.js").write_text(f"window.CADTWIN_REVIEW = {json.dumps(page)};\n", encoding="utf-8")
        mod = mods.setdefault(r["id"], {"pose": np.asarray(a["pose"], float), "bodies": {}, "joints": {}, "effort": {}, "home": {}, "zero": {}})
        L, top = np.linalg.inv(mod["pose"]) @ np.asarray(a["pose"], float), robot["kinematics"].get("top") or robot["kinematics"]["base"]
        a.update(review_data=FLOW.rel(p, out / "mobile" / f"{r['id']}_review_data.js"), lowest_m=round(low, 6), mount=top,
                 body=top if top not in mod["bodies"] else f"{a['robot']}_{top}")
        mod["bodies"][a["body"]] = {"points": pts @ L[:3, :3].T + L[:3, 3], "support": None}
        bases[r["id"]] = {"T": L, "links": {k: (np.array([lo for lo, _ in v]), np.array([hi for _, hi in v])) for k, v in links.items() if v}, "name": f"{a['body']} of {r['id']}", "top": robot.get("top")}
    room = room_solids(d.get("space") or {}, C)
    fixed_room = [(f"{s['id']} ({s['name']}), a solid of the room", s["points"]) for s in room]
    for x in solids_clear(mods, room, lambda m: drawn_parts(p, m)):
        checks.append({"id": f"S{len(checks) + 1:02d}", "check": "clear_of_solids", "status": "fail", "modules": [x["module"]], "level": "kinematic",
                       "reason": f"{x['body']} of {x['module']} reaches {x['depth_mm']:g} mm into {x['solid']}, a fixed solid of the room the concept "
                                 "gives (`space.solids`), the joints at home: the module stands where the room already has something",
                       "scope": "static", "checked": len(room), "select": {"module": x["module"], "body": x["body"]}, "at_m": x["at_m"]})
    if room and mods and not any(c["check"] == "clear_of_solids" for c in checks):
        checks.append({"id": f"S{len(checks) + 1:02d}", "check": "clear_of_solids", "status": "pass", "modules": [], "level": "kinematic",
                       "reason": f"no body of the {len(mods)} modules reaches more than {SEAT_M * 1000:g} mm into the {len(room)} solids of the room "
                                 f"({', '.join(x['id'] for x in room)}), the joints at home", "scope": "static", "checked": len(mods) * len(room),
                       "select": None, "at_m": None})
    tol = float((d.get("clearances") or {}).get("passing_mm") or 2.0) / 1000 + GRID
    loose, looked = held_up(mods, room, {mid: a["pose"] for mid, a in arms.items() if mid in mods or not by_id[mid].get("needs_cad")}, tol,
                            {f"the arm of {mid} ({ln})": X for mid, a in arms.items() if a["boxes"]
                             for ln, X in REACH.arm_points(a["model"], a["pose"], a["boxes"]).items()}, {mid: a["on"] for mid, a in arms.items() if a.get("on")})
    for x in loose:
        mid, gap = x["module"], (f"{x['gap_mm']:g} mm {'over' if x['below'] else 'under'} {x['on']}, the nearest thing {'under' if x['below'] else 'over'} it"
                                 if x["on"] else "nothing under or over it")
        gap += next((f". The maker says of the top of this robot: \"{b['top']}\". What its model leaves out of that is drawn with the parts that stand on it"
                     for b in bases.values() if b["name"] == x["on"] and b["top"]), "")
        whole = mid not in mods or sum(1 for y in loose if y["module"] == mid and not y.get("arm")) == len(fixed_bodies(mods[mid]))  # all of it floats
        checks.append({"id": f"S{len(checks) + 1:02d}", "check": "rests_on", "status": "fail", "modules": [mid], "level": "kinematic",
                       "back": "concept" if x.get("arm") or whole else "cad",
                       "reason": (f"the base of the arm of {mid} sits on nothing: the middle of its mounting face is {gap}; it must sit on a drawn part "
                                  f"of {mid} or on a table or beam the concept gives as a solid of the space (`space.solids`), within {tol * 1000:g} mm"
                                  if x.get("arm") else
                                  f"{x['body']} of {mid} rests on nothing: no joint moves it, and it neither stands on the floor, on a solid of the room "
                                  f"(`space.solids`) or on another body, nor hangs from one, within {tol * 1000:g} mm; its "
                                  f"{'bottom' if x['below'] else 'top'} is {gap}")
                                 + ". Isaac Sim fixes every module to the world, so it would not fall there: what it stands on must be drawn",
                       "scope": "static", "checked": 1, "select": {"module": mid, **({} if x.get("arm") else {"body": x["body"]})}, "at_m": None,
                       "rest_on": x["on"], "gap_mm": x["gap_mm"]})
    if looked and not loose:
        checks.append({"id": f"S{len(checks) + 1:02d}", "check": "rests_on", "status": "pass", "modules": [], "level": "kinematic",
                       "reason": f"{looked} bodies that no joint moves and bases of arms: each rests on the floor, on a solid of the room or on another "
                                 f"body (or hangs from one) within {tol * 1000:g} mm", "scope": "static", "checked": looked, "select": None, "at_m": None})
    for mid, a in arms.items():
        if (gap := a["tool_gap"]) is None:
            continue
        name = a["robot"]["kinematics"]["tool"]["name"]
        checks.append({"id": f"S{len(checks) + 1:02d}", "check": "tool_on_flange", "status": "pass" if gap <= TOOL_GAP_M else "fail", "modules": [mid],
                       "level": "kinematic", "reason": f"as drawn, there is no gap between the {name} and the robot arm in {mid}" if gap <= TOOL_GAP_M else
                       f"as drawn, there is a gap of {gap * 1000:.1f} mm between the {name} and the robot arm in {mid}. A part such as the coupling is "
                       "missing, or the gripper is in the wrong position. In Isaac Sim the gripper moves with the arm, so it does not fall",
                       "scope": "static", "checked": 1, "select": {"module": mid}, "at_m": None, "gap_mm": round(gap * 1000, 1),
                       **({"gripper": a["own"]["id"]} if a.get("own") else {})})
    for mid, a in arms.items():
        own = next((t for t in a["robot"].get("tools") or [] if t.get("measured")), None)
        if not own or a["own"]["open"] or not own.get("opening_mm"):
            continue
        lo, hi = own["opening_mm"]
        wide = {i: min(kinds[i]["size_mm"][:-1]) for i in dict.fromkeys(str(o.get("item")) for o in d.get("operations") or []
                                                                        if o.get("by") == mid and (o.get("grip") or "top") in ("top", "side")) if kinds.get(i, {}).get("size_mm")}
        over = sorted(i for i, v in wide.items() if not lo - 0.5 <= v <= hi + 0.5)
        checks.append({"id": f"S{len(checks) + 1:02d}", "check": "tool_opening", "status": "fail" if over else "unknown" if own["measured"].get("assumed") else "pass",
                       "modules": [mid], "level": "kinematic",
                       "reason": f"not specified, so measured on the model of {own['name']}: {measured_words(own)}. It holds "
                                 + (", ".join(f"{i} at {v:g} mm" for i, v in sorted(wide.items())) or "no item")
                                 + (f"; does not fit: {', '.join(over)}" if over else "; give the opening range of the gripper to settle whether it opens that far"
                                    if own["measured"].get("assumed") else ""), "scope": "static", "checked": len(wide),
                       "select": {"module": mid}, "at_m": None, "gripper": a["own"]["id"], "measured": own["measured"]})
    on = seat_bodies(mods, spots, kinds, reports)
    for i, r in rolls(mods, spots, kinds, on).items():
        kinds[i]["round"] = r["axis"]
        checks.append({"id": f"S{len(checks) + 1:02d}", "check": "round_items", "status": "unknown", "modules": [r["module"]], "level": "kinematic",
                       "reason": f"{i} {kinds[i].get('name') or ''} rotates with {r['body']} of {r['module']} about its own central axis. The concept "
                                 f"describes it as a box, but the check assumes it is a cylinder {kinds[i]['size_mm'][2]:g} mm in diameter. To clarify the shape, set "
                                 f"`round` in `items` to \"{r['axis']}\", or to false for a square cross section", "scope": "static", "checked": 1,
                       "select": {"module": r["module"], "body": r["body"], "item": i}, "at_m": None})
    tight, looked = seat_room(p, rows, mods, reports, spots, kinds, on)
    for x in tight:
        checks.append({"id": f"S{len(checks) + 1:02d}", "check": "seat_room", "status": "fail", "modules": [x["module"]], "level": "dynamic",
                       "reason": f"the package of {x['module']} does not say what its build did at the seats {', '.join(x['unkept'])}: it was built by a "
                                 "tool that did not keep the places of the items free, so its collision pieces may narrow them by less than this "
                                 "check can see. Build it again with the tool as it is now" if x.get("unkept") else
                                 f"seat {x['seat']}: a collision piece of {x['body']} of {x['module']} reaches {x['depth_mm']:g} mm into the place of the "
                                 f"{x['item']} that stands there ({x['from_mm']:g} to {x['to_mm']:g} mm above the seat), the joints as drawn. A simulator "
                                 "stands the item on the collision pieces, not on the drawn shape: it will not go down to where the replay puts it. "
                                 "The collision pieces of the package narrow the seat; the drawn shape may be free",
                       "scope": "static", "checked": 1, "select": {"module": x["module"], "body": x["body"], "seat": x["seat"], "item": x["item"]},
                       "at_m": x["at_m"]})
    if looked and not tight:
        checks.append({"id": f"S{len(checks) + 1:02d}", "check": "seat_room", "status": "pass", "modules": [], "level": "dynamic",
                       "reason": f"{looked} seats of the modules: no collision piece of their packages reaches more than {SEAT_M * 1000:g} mm into the place "
                                 "of the item that stands there, the joints as drawn", "scope": "static", "checked": looked, "select": None, "at_m": None})
    need = float((d.get("clearances") or {}).get("passing_mm") or 2.0)
    scene_doc = {"schema": "cadtwin.scene.v3", "time": RI.now(), "units": "metres, up = +Z",
                 "draft": draft, "version": version, "from": made, "clearance_mm": need,
                 "space": {**(d.get("space") or {}), **({"solids": [{k: x[k] for k in ("id", "name", "outline_m", "z_m")} for x in room]} if room else {})},
                 "modules": rows, "routes": routes_of(p, doc, rows),
                 "item_types": [{**{key: x.get(key) for key in ("id", "name", "title", "shape", "size_mm", "mass_g", *(k for k in ("round", "neck") if x.get(k)))},
                                 **({"review_data": drawn[x["id"]]} if x["id"] in drawn else {})} for x in kinds.values()],
                 "items": items, "seats": on, "checks": checks}
    if draft:
        planned = sum(1 for r in (d.get("process") or {}).get("rows") or [] if r.get("motion"))
        for c in d.get("checks") or []:
            if c.get("kind") == "motion":
                checks.append({"id": f"S{len(checks) + 1:02d}", "check": "arm_ways", "status": c["status"], "modules": [x for x in [c.get("module")] if x],
                               "reason": f"stage 1, through the placed components as boxes: {c['reason']}", "scope": "path",
                               "checked": planned, "select": None, "at_m": None})
        for c in checks:
            c.setdefault("level", "kinematic")
        RI.write_json(out / "scene.json", scene_doc)
        waits = [m["id"] for m in doc["modules"] if m.get("needs_cad") and not (m.get("sim") or {}).get("package")]
        print(f"Scene written as a draft: {len(rows)} modules, {len(items)} items; {', '.join(waits)} have no package yet.\n  {out / 'scene.json'}")
        return 0

    outcomes = scenario(getattr(a, "scenario", None))
    W = C.walk(d, outcomes or None) if d.get("operations") else {"rows": [], "geo": [], "samples": 0}
    geo = {g["n"]: g for g in W["geo"]}
    at, held = {i["id"]: i["seat"] for i in items}, {}
    soon, made = {i["id"] for i in items if kinds[i["type"]].get("made_by")}, {}  # items an operation of the batch has yet to make; when each was made
    q = {mid: dict(mod["home"]) for mid, mod in mods.items()}
    turns = {}  # (module, joint without ends) -> its angle in the replay minus its angle in the plan, always full turns
    joints = {mid: {j["name"]: j for j in reports[mid].get("joints") or [] if isinstance(j, dict)} for mid in reports}
    mobiles = {r["id"]: r["asset"] for r in rows if (r["asset"] or {}).get("body") and r["id"] in mods}
    for mid, a in mobiles.items():
        lim = floor_joints(d.get("space") or {}, a["at"])
        for name in MOTION.FLOOR[:2]:
            lim[name]["limits"]["velocity"] = a.get("max_speed_mps") or lim[name]["limits"]["velocity"]
            lim[name]["limits"]["acceleration"] = a.get("max_accel_mps2") or lim[name]["limits"]["acceleration"]
        joints.setdefault(mid, {}).update(lim)
        mods[mid]["floor"] = {"centre": [float(a["at"]["x"]), float(a["at"]["y"])]}
        for name in lim:
            mods[mid]["home"][name] = q.setdefault(mid, {})[name] = 0.0
        next(r for r in rows if r["id"] == mid)["floor"] = {**mods[mid]["floor"], "joints": {k: v["limits"] for k, v in lim.items()}}
    ways_of = {o["id"]: o for o in d.get("operations") or []}
    begins = {}  # (module, joint without ends, operation) -> where the joint stands in the sequence when the operation begins: it counts from there every time it runs
    for mid, seq_ in plays.items():
        stood = {}
        for s in seq_:
            if (joints[mid].get(s.get("joint")) or {}).get("type") == "continuous":
                begins.setdefault((mid, s["joint"], s.get("operation")), stood.get(s["joint"], mods.get(mid, {}).get("home", {}).get(s["joint"], 0.0)))
                stood[s["joint"]] = s["to"]
    rest = {mid: frames(mod, mod["zero"]) for mid, mod in mods.items()}
    boxed = REACH.concept_obstacles({"modules": [m for m in d.get("modules") or [] if m["id"] not in mods]})[0]
    ghosts, clear = {r["id"]: tool_ghosts(p, r, reports[r["id"]], d) for r in rows if r["id"] in mods and r["id"] in arms}, {}

    def clean(mid, name):  # the drawn points of a body, without the parts of the arm's tool that its module draws
        if (mid, name) not in clear:
            o, hs = (ghosts.get(mid) or {}).get(name) or (None, [])
            P = mods[mid]["bodies"][name]["points"]
            clear[mid, name] = REACH.without_pieces(P - o, hs) + o if hs else P
        return clear[mid, name]
    sample = (kinds.get((d.get("batch") or {}).get("item")) or {}).get("name") or "sample"
    steps, missing, tracks, frames_, holds, t = [], [], {i["id"]: [] for i in items}, {}, [], 0.0
    carries, open_ = [], {}

    def size(inst):
        return [v / 1000 for v in kinds[inst.split(".")[0]]["size_mm"]]

    def round_(inst):
        return kinds[inst.split(".")[0]].get("round")

    def height(inst):
        return max([size(inst)[-1]] + [spots[k]["at_mm"][2] / 1000 + height(i) for i, k in at.items() if spots[k]["on"] == inst])

    placed = {}

    def frames_of(mid, state):  # kept: every item on the module and every look at a move asks for the same ones again
        values = state.get(mid) or {}
        key = (mid, *values.items())
        if key not in placed:
            if len(placed) > 5000:
                placed.clear()
            placed[key] = frames(mods[mid], values)
        return placed[key]

    local, sat = {}, {}  # where each seat is in the frame of the body it is on, and where it was at the last look

    def seat_pose(key, state=None, F=None):
        s, state = spots[key], q if state is None else state
        if s["on"] is not None:
            P = item_pose(s["on"], state, F).copy()
            P[:3, 3] += P[:3, :3] @ (np.asarray(s["at_mm"], float) / 1000)
            return P
        c = on.get(key)
        if c and c.get("body") and c["module"] == s["module"] and key not in stops:
            mid = s["module"]
            if key not in local:
                local[key] = np.linalg.inv(rest[mid][c["body"]]) @ np.asarray(spot(s["x"], s["y"], s["z"]), float)
            G = (F[1] if F and F[0] == mid else frames_of(mid, state))[c["body"]]
            if key not in sat or sat[key][0] is not G:
                sat[key] = G, G @ local[key]
            return sat[key][1]
        P = np.asarray(spot(s["x"], s["y"], s["z"]), float)
        if (mods.get(s["module"]) or {}).get("floor"):
            return floor_of(mods[s["module"]], state.get(s["module"]) or {}) @ P
        return P

    def above(key, state, mm):
        P = seat_pose(key, state).copy()
        P[2, 3] += mm / 1000
        return P

    def item_pose(inst, state=None, F=None):
        if inst in held:
            mid, body, rel = held[inst]
            return (F[1] if F and F[0] == mid else frames_of(mid, q if state is None else state))[body] @ rel
        return seat_pose(at[inst], state, F)

    def settle(inst, state=None):  # what is set down at a station rides on the body that is there now
        if at[inst] in stops:
            mid, body = stops[at[inst]]
            held[inst] = (mid, body, np.linalg.inv(frames(mods[mid], (q if state is None else state).get(mid) or {})[body]) @ seat_pose(at[inst], state))

    def stack_top(key):
        P, inst = seat_pose(key), next((i for i, k in at.items() if k == key), None)
        return (P[:3, 3] + P[:3, 2] * (height(inst) if inst else 0.0)).tolist()

    def home_module(key):
        s = spots[key]
        return s["module"] if s["on"] is None else home_module(at[s["on"]])

    on_rider = {}

    def first_place(key, places):  # the CAD explains the way to the first of several places
        names = [str(x).split(".")[0] for x in places] if isinstance(places, list) else []
        name = names[0] if key.split(".")[0] in names else key.split(".")[0]
        return next((x for x in (f"{name}.1", name) if x in spots), key)
    stands, visits = {mid: seat_poses(joints[mid], tr) for mid, tr in traces.items() if mid in mods and tr}, {}
    for r in W["rows"]:
        for key, places in ((r[k], (ways_of.get(r["operation"]) or {}).get(k)) for k in ("from", "to") if r.get(k) in spots):
            mid, first = home_module(key), first_place(key, places)
            if {key, first} <= set(stands.get(mid) or ()):
                visits.setdefault(mid, {}).setdefault(r["n"], (key, first))

    def place_now(who, n):
        """The place of a row that a module serves in row n, and the first place of that row: the last one while a motion that stands otherwise at the
        next one still stands there, else the next one."""
        mine = visits.get(who) or {}
        last, coming = max((k for k in mine if k <= n), default=None), min((k for k in mine if k >= n), default=None)
        if last is None or coming is None or last == n:
            return mine.get(coming if last is None else last)
        a, b = (stands[who][mine[k][0]] for k in (last, coming))
        return mine[last if any(x and abs(x - b.get(j, 0.0)) > 1e-4 and abs(q[who].get(j, 0.0) - x) < 5e-4 for j, x in a.items()) else coming]

    def riders(inst, locked=False):
        mine = [i for i, k in at.items() if spots[k]["on"] == inst and (spots[k].get("locked") or not locked)]
        return mine + [r for i in mine for r in riders(i, locked)]

    def pads_at(inst, move, model, turn):
        if ARM.pad_span(model, move) is None:
            return None
        c, P = np.array([math.sin(math.radians(turn)), -math.cos(math.radians(turn)), 0.0]), item_pose(inst)

        def wide(i):
            s, R = size(i), item_pose(i)[:3, :3]
            return s[0] if len(s) == 2 else float(sum(abs(R[:, k] @ c) * s[k] for k in range(3)))
        fast = riders(inst, locked=True)
        return ARM.pads_on(model, move, [wide(inst), size(inst)[-1]],
                           [[i, wide(i), float((item_pose(i)[:3, 3] - P[:3, 3]) @ P[:3, 2]), size(i)[-1], i in fast] for i in riders(inst)])

    def carrier(key):
        c = on.get(key) or {}
        if c.get("item"):
            return {"item": c["item"], **({"locked": True} if spots[key].get("locked") else {})}
        return {"module": c["module"], "body": c["body"], **({"holds": True} if c.get("holds") else {})} if c.get("body") and c["module"] == spots[key]["module"] else {"world": True}

    def mark(inst, when, where, P, state=None, held=False):
        state, ref, held = q if state is None else state, np.eye(4), held or bool(where.pop("holds", False))
        if where.get("module"):
            mid = where["module"]
            ref = frames(mods[mid], state.get(mid) or {})[where["body"]] @ np.linalg.inv(rest[mid][where["body"]])
        elif where.get("item"):
            ref = item_pose(where["item"], state)
        elif where.get("arm"):
            ref = where.pop("frame")
        tracks[inst].append({"t": round(when, 4), "on": where, **({"held": True} if held else {}), "pose": np.round(P, 6).tolist(),
                             "rel": np.round(np.linalg.inv(ref) @ P, 6).tolist()})

    def let_go(inst, when, P=None):
        c = open_.pop(inst, None)
        if c:
            c.update(t1=round(when, 4), pose=None if P is None else np.round(P, 6).tolist())

    def carry(row, inst, by, t0, t1, P=None, P0=None):
        let_go(inst, t0, P0)
        c = {"row": row["n"], "operation": row["operation"], "item": inst, "by": by, "t0": round(t0, 4), "t1": None if t1 is None else round(t1, 4),
             "from_seat": row["from_seat"], "to_seat": row["to_seat"], "pose": None if P is None else np.round(P, 6).tolist()}
        carries.append(c)
        if t1 is None:
            open_[inst] = c

    stops = stations(W["rows"], on, mods, joints, plays)
    roam = {r["by"] for r in W["rows"] if r["kind"] != "act" and r["by"] in mods and r["by"] not in arms and {r["from_module"], r["to_module"]} - {None} != {r["by"]}}
    for i in items:
        settle(i["id"])
        mark(i["id"], 0.0, carrier(i["seat"]), item_pose(i["id"]))

    def closes_with(mid, body):  # the fingers that one drive closes together
        js = [j for j in mods[mid]["joints"].values() if isinstance(j, dict)]
        lead = {j["child"]: (j.get("mimic") or {}).get("joint") or j["name"] for j in js}
        return {b for b, n in lead.items() if n == lead.get(body)}

    def trees(mid):
        from scipy.spatial import cKDTree
        mod = mods[mid]
        if "trees" not in mod:
            mod["trees"] = {name: cKDTree(b["points"]) for name, b in mod["bodies"].items()}
            mod["boxes"] = np.array([[b["points"].min(0), b["points"].max(0)] if len(b["points"]) else np.full((2, 3), np.inf) for b in mod["bodies"].values()])
        return mod["trees"]

    def press_force(mid, name):
        f, unit = (mods[mid].get("effort") or {}).get(name) or (None, "")
        return f"{float(f):g} {unit}" if isinstance(f, (int, float)) and f > 0 else None

    sinks = {}
    forms = {k: outline(p / f, size(k)) for k, f in drawn.items() if len(kinds[k]["size_mm"]) == 2 and not kinds[k].get("round")}

    for k, it in kinds.items():
        if it.get("neck") and k not in forms:
            z = round(it["neck"]["from_mm"])
            forms[k] = [it["size_mm"][0] / 2000] * z + [it["neck"]["d_mm"] / 2000] * (math.ceil(it["size_mm"][1]) - z)
    told = set(forms)
    for k, it in kinds.items():
        for s_ in it.get("seats") or []:
            if k not in forms and over_neck(it, kinds.get(s_.get("item")), s_["at_mm"]):  # above that place it is a neck, no wider than what goes over it
                (wide_, high), z = it["size_mm"], int(s_["at_mm"][2])
                forms[k] = [wide_ / 2000] * z + [min(wide_, kinds[s_["item"]]["size_mm"][0] - 2) / 2000] * (math.ceil(high) - z)
    looks, veiled = {}, set()

    def look(mid, name, inst, T, capped):  # how far a body is from an item that stands at T in its frame: None when it is not near, below 0 when it is in it
        key, at_ = (mid, name, inst), (capped, (np.round(T, 9) + 0.0).tobytes())
        if looks.get(key, (None,))[0] != at_:
            kind, s, gap = inst.split(".")[0], size(inst), 1.0
            P = mods[mid]["bodies"][name]["points"][trees(mid)[name].query_ball_point(T[:3, 3] + T[:3, 2] * s[-1] / 2, np.linalg.norm(s) / 2 + 0.010)]
            near, cup, form = len(P), kinds[kind].get("hollow"), forms.get(kind)
            if capped is not None:  # what is under the cap is met through the cap, which is looked at itself
                if inside_item(P[(P - T[:3, 3]) @ T[:3, 2] > capped / 1000], T, s, slim=0.0).any():
                    veiled.add((mid, name, inst))
                form = [*(form or [s[0] / 2] * math.ceil(s[1] * 1000))[:int(capped)], *[-1.0] * (math.ceil(s[1] * 1000) - int(capped))]
            if near and (cup or form):  # what reaches into its bore, or stands beside its neck, is not in the item itself
                into = np.maximum(bore(P, T, s, cup) if cup else -1.0, off_outline(P, T, s, form) if form else -1.0)
                if (into > 0).any():
                    gap, P = float(into[into > 0].min()), P[into <= 0]
            looks[key] = at_, None if not near else -1.0 if inside_item(P, T, s, axis=round_(inst)).any() else min(gap, apart(P, T, s, round_(inst))) if len(P) else gap
        return looks[key][1]

    def bumps(mid, state, skip: dict):
        F, close, pressed = frames_of(mid, state), {}, {}
        there = [(i, item_pose(i, state, (mid, F)), size(i)) for i, key in at.items() if i not in soon and (home_module(key) == mid or mods[mid].get("floor") or mid in roam)]
        if not there:
            return None, close, pressed
        names = list(trees(mid))
        capped = {on_: spots[key]["at_mm"][2] for i, key in at.items() for on_ in [spots[key]["on"]] if on_ and i not in held
                  and over_neck(kinds[on_.split(".")[0]], kinds[i.split(".")[0]], spots[key]["at_mm"])}
        B, T = np.array([F[name] for name in names]), np.array([T for _, T, _ in there])
        c = T[:, :3, 3] + T[:, :3, 2] * np.array([[s[-1] / 2] for _, _, s in there])
        c = (c[None] - B[:, None, :3, 3]) @ B[:, :3, :3]  # the middle of every item as each body sees it
        lo, hi = mods[mid]["boxes"][:, :1], mods[mid]["boxes"][:, 1:]
        near = np.linalg.norm(np.maximum(np.maximum(lo - c, c - hi), 0), axis=2) <= [np.linalg.norm(s) / 2 + 0.010 for _, _, s in there]
        for k, (inst, _, _) in enumerate(there):
            for b in np.flatnonzero(near[:, k]):
                name = names[b]
                gap = None if name in skip.get(inst, ()) else look(mid, name, inst, np.linalg.inv(B[b]) @ T[k], capped.get(inst))
                if gap is not None and gap < 0:
                    f = press_force(mid, name)
                    if f is None:
                        return (inst, name), close, pressed
                    pressed[(inst, name)] = f
                elif gap is not None and gap < 0.010:
                    close[(inst, name)] = gap
        return None, close, pressed

    def body_box(mid, name, M):
        b = mods[mid]["bodies"][name]
        if "lo" not in b:
            b["lo"], b["hi"] = b["points"].min(0), b["points"].max(0)
        C = np.array([[x, y, z] for x in (b["lo"][0], b["hi"][0]) for y in (b["lo"][1], b["hi"][1]) for z in (b["lo"][2], b["hi"][2])]) @ M[:3, :3].T + M[:3, 3]
        return C.min(0), C.max(0)

    looked = {}  # what two bodies met with where they stood last: while neither moves, the answer stays

    def crash(mid, state, skip=(), every=False):
        F, met = frames_of(mid, state), set()
        mine = {name: (body_box(mid, name, M), M) for name, M in F.items()}
        for other in mods:
            if other == mid:
                continue
            for oname, G in frames_of(other, state).items():
                glo, ghi = body_box(other, oname, G)
                for name, ((lo, hi), M) in mine.items():
                    if (name, other, oname) in skip or (lo > ghi + GRID).any() or (glo > hi + GRID).any():
                        continue
                    was = looked.get((mid, name, other, oname))
                    if not was or was[0] is not M or was[1] is not G:
                        P, spot = mods[mid]["bodies"][name]["points"] @ M[:3, :3].T + M[:3, 3], None
                        P, Gi = P[((P >= glo - GRID) & (P <= ghi + GRID)).all(1)], np.linalg.inv(G)
                        if len(P):
                            d, _ = trees(other)[oname].query(P @ Gi[:3, :3].T + Gi[:3, 3], distance_upper_bound=GRID)
                            k = np.flatnonzero(np.isfinite(d))
                            spot = P[k[0]] if k.size else None
                        was = looked[mid, name, other, oname] = M, G, spot
                    if was[2] is not None and every:
                        met.add((name, other, oname))
                    elif was[2] is not None:
                        return name, other, oname, was[2]
        return met if every else None

    def meeting(who, mine, other, body, shots) -> str:
        """The parts two bodies meet with, and where those of the moving one stand in the space while they do."""
        sides, room, theirs = [], {}, set()
        for mid, name in ((who, mine), (other, body)):
            if mid not in cad_parts:
                cad_parts[mid] = drawn_parts(p, mid)
            D = np.linalg.inv(np.asarray(mods[mid]["pose"], float)) @ frames(mods[mid], mods[mid]["zero"])[name]
            sides.append(([x[0] for x in cad_parts[mid]], drawn_at(cad_parts[mid], mods[mid]["bodies"][name]["points"] @ D[:3, :3].T + D[:3, 3])))
        (names, a), (others, b) = sides
        for _, shot in shots:
            F, G = frames_of(who, shot)[mine], frames_of(other, shot)[body]
            (lo, hi), (glo, ghi) = body_box(who, mine, F), body_box(other, body, G)
            if (lo > ghi + GRID).any() or (glo > hi + GRID).any():
                continue
            P = mods[who]["bodies"][mine]["points"] @ F[:3, :3].T + F[:3, 3]
            near = np.flatnonzero(((P >= glo - GRID) & (P <= ghi + GRID)).all(1))
            d, i = trees(other)[body].query((P[near] - G[:3, 3]) @ G[:3, :3], distance_upper_bound=GRID)
            touch = np.isfinite(d)
            theirs |= {others[k] for k in b[i[touch]] if k >= 0}
            for k in set(a[near[touch]].tolist()) - {-1}:
                room.setdefault(names[k], []).extend((P[a == k].min(0), P[a == k].max(0)))
        if not room:
            return ""
        return "; there " + ", ".join(f"{k} (from x {lo[0]:g}, y {lo[1]:g}, z {lo[2]:g} to x {hi[0]:g}, y {hi[1]:g}, z {hi[2]:g} mm in the space while they meet)" for k, v in sorted(room.items())
                                      for lo, hi in [(np.round(np.min(v, 0) * 1000) + 0.0, np.round(np.max(v, 0) * 1000) + 0.0)]) + f" of {who} meets {', '.join(sorted(theirs)) or body} of {other}"

    def add_check(kind, status, reason, row, scope, checked, module=None, body=None, item=None, where=None, when=None, works_on=None):
        cid = f"S{len(checks) + 1:02d}"
        checks.append({"id": cid, "check": kind, "status": "unknown" if status == "pass" and not checked else status,
                       **({"works_on": works_on} if works_on else {}),
                       "modules": [m for m in dict.fromkeys([module, row.get("module")]) if m in by_id], "reason": reason, "scope": scope, "checked": checked,
                       "select": {"row": row["n"], "t": round(row["start_s"] if when is None else when, 2), "module": module, "body": body, "item": item},
                       "at_m": [round(float(v), 4) for v in where] if where is not None else None})
        return cid

    def split(name):
        mid, _, body = str(name).partition(" ")
        return (mid, body) if mid in mods and body in mods[mid]["bodies"] else (None, None)

    arm_q = {aid: (list(a["model"]["home"]), a["model"]["open"]) for aid, a in arms.items()}

    def arm_base(arm, state):
        return floor_of(mods[arm["on"]], state.get(arm["on"]) or {}) @ np.asarray(arm["pose"], float) if arm.get("on") in mods else np.asarray(arm["pose"], float)

    def arms_now(who):
        """The other arms where they stand while `who` moves: each in the pose its last row left it, its base where its mobile robot is."""
        return [(f"the arm of {o} ({ln})", X) for o, a in arms.items() if o != who and a["boxes"]
                for ln, X in REACH.arm_points(a["model"], arm_base(a, q), a["boxes"], *arm_q[o]).items()]

    def standing():
        """Every body of the modules, every item and every solid of the room where they are."""
        return [*((f"{m} {name}", clean(m, name) @ M[:3, :3].T + M[:3, 3]) for m in mods for name, M in frames(mods[m], q[m]).items()),
                *((f"{i} on seat {at[i]}", REACH.item_points(kinds[i.split(".")[0]]["shape"], size(i), T[:3, 3], T[:3, :3])) for i in at if i not in soon for T in [item_pose(i)]),
                *fixed_room]
    top = (d.get("space") or {}).get("height_m")
    for aid, a in arms.items():  # an arm whose own zero pose does not fit where it stands waits folded, its tool down
        if a["boxes"] and not a.get("stow"):
            rq, why = REACH.rest(a["model"], arm_base(a, q), a["boxes"], [*standing(), *arms_now(aid)], top)
            if rq:
                a["model"]["home"], a["rest"] = rq, {"q": rq, "why": f"its own zero pose does not fit here: {why}"}
                arm_q[aid] = (list(rq), a["model"]["open"])

    def sweep_fixed_of(mid, state):
        """What a mobile robot and the arms on it may run into: every other module (its package bodies, the links of its arm, or else its box)
        and the solids of the room."""
        boxes, pts = [], [(f"{s['id']} ({s['name']}), a solid of the room", None, s["points"]) for s in room]
        for r in rows:
            o = r["id"]
            if o == mid or (r.get("asset") or {}).get("on") == mid:
                continue
            if o in mods:
                pts += [(f"{name} of {o}", o, mods[o]["bodies"][name]["points"] @ M[:3, :3].T + M[:3, 3]) for name, M in frames(mods[o], state.get(o) or {}).items()]
            if o in arms:
                P, B = ARM.fk(arms[o]["model"], *arm_q[o]), arm_base(arms[o], state)
                boxes += [(f"{link} of the arm of {o}", o, B @ np.asarray(P[link], float), lo, hi) for link, sl in arms[o]["boxes"].items() if link in P for lo, hi in sl]
            elif o not in mods and r["size_m"]:
                h = np.asarray(r["size_m"], float) / 2
                boxes.append((f"{o} ({r['name']})", o, np.asarray(pose(r["place"], [(-h).tolist(), h.tolist()]), float), -h, h))
        return sweep_fixed(boxes, pts)

    def sweep(mid, shots):
        """The first place along a row's moves (shots) where a mobile robot (the boxes of its links and of the bodies of its package) or an arm
        riding on it (its links and tool, as it stands) comes within the clearance of something else: (seconds into the row, part, the thing,
        its module, a point there, places looked at), or (None, places looked at)."""
        mod, a, base = mods[mid], mobiles[mid], bases.get(mid) or {}
        if "slabs" not in mod:
            mod["slabs"] = {name: tuple(np.array(v) for v in zip(*bx, strict=True)) for name, b in mod["bodies"].items()
                            if (name != a["body"] or not base.get("links")) and (bx := slab_boxes(b["points"]))}
        riders = {aid: (arm, {link: tuple(np.array(v) for v in zip(*sl, strict=True)) for link, sl in arm["boxes"].items() if sl},
                        ARM.fk(arm["model"], *arm_q[aid])) for aid, arm in arms.items() if arm.get("on") == mid}

        def parts(state):
            F, out = frames(mod, state.get(mid) or {}), []
            for name, M in F.items():
                if name == a["body"] and base.get("links"):
                    out += [(f"{link} of {mid}", M @ base["T"], *b) for link, b in base["links"].items()]
                elif name in mod["slabs"]:
                    out.append((f"{name} of {mid}", M, *mod["slabs"][name]))
            for aid, (arm, sl, P) in riders.items():
                B = arm_base(arm, state)
                out += [(f"{link} of the arm of {aid}", B @ np.asarray(P[link], float), *b) for link, b in sl.items() if link in P]
            return out
        fixed, clear = sweep_fixed_of(mid, shots[0][1]), need / 1000
        v0 = shots[0][1].get(mid) or {}
        c0 = np.array(mod["floor"]["centre"]) + [float(v0.get("floor_x") or 0.0), float(v0.get("floor_y") or 0.0)]
        reach_ = max((float(np.linalg.norm(T[:2, :3] @ ((lo + hi) / 2) + T[:2, 3] - c0)) + float(np.linalg.norm(hi - lo)) / 2
                      for _, T, LO, HI in parts(shots[0][1]) for lo, hi in zip(LO, HI, strict=True)), default=0.0)
        n, last = 0, None
        for when, state in shots:
            vb = state.get(mid) or {}
            va = (last[1].get(mid) or {}) if last else vb
            far = sum(abs(vb.get(j, 0.0) - va.get(j, 0.0)) * (1.0 if (joints[mid].get(j) or {}).get("type") == "prismatic" else reach_) for j in {*va, *vb})
            k = max(1, math.ceil(far / STEP_M)) if last else 1
            for i in range(1, k + 1):
                u = i / k
                at_ = {**state, mid: {j: va.get(j, 0.0) + (vb.get(j, 0.0) - va.get(j, 0.0)) * u for j in {*va, *vb}}}
                tt = last[0] + (when - last[0]) * u if last else when
                n += 1
                hit = sweep_hit(parts(at_), fixed, clear)
                if hit:
                    return (tt, *hit, n)
            last = (when, state)
        return None, n

    gen = design_motion(p, d, doc["model"], W, rows, mods, joints, plays, traces, arms, spots, on, items, kinds, seat_pose, q)
    if gen:
        made = FLOW.system_from((doc.get("stages") or {}).get("concept") or {}, doc["modules"], p)
        version = FLOW.word(*[f"{k}:{v}" for k, v in made.items()])
        scene_doc.update({"version": version, "from": made, "motion": {"script": gen["of"]["script"], "floor": gen["floor"],
                                                                          "steps": len(gen["steps"]), "uncovered": gen["uncovered"], "error": gen.get("error")}})
    for mid, arm in arms.items() if len(arms) > 1 else ():  # several arms: each at rest clear of the modules and the other arms, under the ceiling
        if not arm["boxes"]:
            continue
        P = {k: arm_base(arm, q) @ np.asarray(v, float) for k, v in ARM.fk(arm["model"], *arm_q[mid]).items()}
        parts = [(f"{m} {name}", clean(m, name) @ M[:3, :3].T + M[:3, 3]) for m in mods if m != arm.get("on")
                 for name, M in frames(mods[m], q[m]).items()]
        others = arms_now(mid)
        met = REACH.tester([*parts, *others], arm["boxes"], floor=0.0, depth=arm["model"]["depth"])(P, None, {})
        z = max(float(X[:, 2].max()) for X in REACH.arm_points(arm["model"], arm_base(arm, q), arm["boxes"], *arm_q[mid]).values())
        high = top is not None and z > float(top) + 0.001
        n_others = len({n for n, _ in others})
        checks.append({"id": f"S{len(checks) + 1:02d}", "check": "arm_rest", "status": "fail" if met or high else "pass", "modules": [mid], "level": "kinematic",
                       "reason": f"the arm of {mid} at rest, its links from the second on and its tool as boxes: "
                                 + (f"it meets {met}" if met else "") + ("; " if met and high else "")
                                 + (f"it reaches {z * 1000:.0f} mm high, above the space ({float(top) * 1000:.0f} mm): the place and the turn of its "
                                    "base (`asset.at`: x, y, z, yaw_deg and roll_deg, 180 for an arm that hangs from above) must put it inside" if high else "")
                                 + ("" if met or high else f"it clears {len(parts)} bodies of the modules and {len(arms) - 1} other arms at rest"
                                    + ("" if top is None else ", and stays under the height of the space"))
                                 + (f"; it waits folded, its tool down ({arm['rest']['why']})" if arm.get("rest") else ""),
                       "scope": "poses", "checked": len(parts) + n_others, "select": {"module": mid}, "at_m": None})
    touches, cad_parts = {}, {}
    planner = REACH.Ahead({**{f"{mid} {name}": clean(mid, name) for mid, mod in mods.items() for name in mod["bodies"]}, **{n: X for n, X in fixed_room}})
    played = [steps, missing, tracks, frames_, holds, carries, open_, on_rider, checks, at, held, q, arm_q, turns, soon, made]
    many = sum(1 for r in W["rows"] if r["kind"] != "act" and r["by"] in arms and r["n"] in geo) >= 6
    for planner.collect in ((True, False) if many else (False,)):  # once to see what the arms have to do, once with their motions
        unplayed = copy.deepcopy(played) if planner.collect else None
        for r in W["rows"]:
            op, kind, inst, src, dst, k = r["operation"], r["kind"], r["item"], r["from"], r["to"], r["sample"]
            who = r["by"] if kind != "act" else r["module"]
            row = {"n": r["n"], "label": " · ".join(x for x in (f"{sample} {k}" if k else None, f"step {r['step']}", op) if x), "step": r["step"], "sample": k,
                   "operation": op, "kind": kind, "text": r["text"], "module": r["module"], "by": r["by"], "item": inst, "from_seat": src, "to_seat": dst,
                   "start_s": round(t, 2), "seconds": 0.0, "state": "shown", "why": None, "check": None, "moves": []}
            lead, stated, fall = float(r.get("wait_s") or 0.0), r.get("seconds"), float(r.get("drop_mm") or 0.0)
            row.update({key: r[key] for key in ("loop", "round", "decides") if r.get(key) is not None}, **({"wait_s": lead} if lead else {}))
            steps.append(row)

            def span(base, lead=lead, stated=stated):
                return round(lead + (base if stated is None else stated), 2)

            def lost(why, cause, row=row, op=op, inst=inst):
                row.update(state="missing", why=why, cause=cause)
                missing.append({"row": row["n"], "step": row["step"], "operation": op, "why": why, "cause": cause})
                row["check"] = add_check("operation", "fail", f"row {row['n']} ({op}): {why}", row, "record", 1, module=row["module"], item=inst)

            def jump(row=row, inst=inst, src=src, dst=dst, t=t):
                if inst and dst and dst != src:
                    at[inst] = dst
                    held.pop(inst, None)
                    settle(inst)
                    mark(inst, t + row["seconds"], carrier(dst), item_pose(inst))
                    carry(row, inst, {"set": True}, t + row["seconds"], t + row["seconds"], item_pose(inst), item_pose(inst))

            if r["status"] != "pass":
                row["seconds"] = MOVE_S
                lost(f"the concept does not hold together here: {r['reason']}", "concept")
            elif kind != "act" and who == "operator":
                row.update(seconds=span(CARRY_S), why="moved by the operator: no asset carries it, the item is shown going from seat to seat")
                jump()
            elif kind != "act" and who in arms and (arms[who].get("own") or {}).get("open"):
                row.update(seconds=span(CARRY_S), state="open", why=arms[who]["own"]["open"], cause="open")
                row["check"] = add_check("operation", "unknown", f"row {row['n']} ({op}): {row['why']}", row, "record", 1, module=row["module"], item=inst)
                jump()
            elif kind != "act" and who in arms and r["n"] in geo:
                g, arm, ta = geo[r["n"]], arms[who], t + lead
                B = floor_of(mods[arm["on"]], q[arm["on"]]) @ np.asarray(arm["pose"], float) if arm.get("on") in mods else np.asarray(arm["pose"], float)
                a_, b_ = item_pose(inst), seat_pose(dst)
                move = {"item": inst, "shape": g["shape"], "size_m": g["size_m"], "grip": g["grip"], "grip_below_top": g["grip_below_top"],
                        "from": a_[:3, 3].tolist(), "to": b_[:3, 3].tolist(),
                        **({"at": {**g["at"], "over": stack_top(r["at"]["seat"])}} if g.get("at") else {})}
                parts = [(f"{mid} {name}", f"{mid} {name}", M) for mid in mods for name, M in frames(mods[mid], q[mid]).items()]
                more, away = REACH.in_the_way(boxed, {**move, "others": [
                    [f"{i} on seat {at[i]}", kinds[i.split(".")[0]]["shape"], size(i), item_pose(i)[:3, 3], item_pose(i)[:3, :3]]
                    for i in at if i != inst and i not in soon and i not in riders(inst)]})
                got = planner.plan(arm["model"], B.tolist(), move, arm["boxes"], parts, more, [(n, n, None) for n, _ in fixed_room], arms_now(who))
                parts = [*parts, *more, *fixed_room, *arms_now(who)]
                if got["problems"]:
                    row["seconds"] = span(CARRY_S)
                    lost(f"the arm finds no motion: {got['problems'][0].split(': ', 1)[-1]}{tool_words(d, who)}", "arm")
                    jump()
                else:
                    mv, hold = got["moves"][0], got["holds"][0]
                    arm_q[who] = (got["frames"][-1][1:-1], got["frames"][-1][-1])
                    pads = pads_at(inst, {**move, "raised_m": mv.get("raised_m")}, arm["model"], mv["turn_deg"])
                    for x, fast in [(x, k == "passes") for k in ("closes_on", "passes") for x in (pads or {}).get(k) or []]:
                        on_rider.setdefault((inst.split(".")[0], x["item"].split(".")[0], spots[at[x["item"]]]["seat"], fast),
                                            {"rows": [], "row": row, "t": ta + hold["t0"], "inst": inst, "x": x, "note": pads})["rows"].append(row["n"])
                    fr = frames_.setdefault(who, [])
                    fr += [[0.0, *got["frames"][0][1:]]] if not fr and ta > 0 else []
                    fr += [[round(ta + f[0], 4), *f[1:]] for f in got["frames"] if not fr or ta + f[0] > fr[-1][0] + 1e-6]
                    f0 = next(f for f in got["frames"] if f[0] >= hold["t0"] - 1e-6)
                    link0 = B @ np.asarray(ARM.fk(arm["model"], f0[1:-1], f0[-1])[hold["link"]], float)
                    zero = B @ np.asarray(ARM.fk(arm["model"], [0.0] * len(arm["model"]["names"]), 0.0)[hold["link"]], float)
                    mark(inst, ta + hold["t0"], {"arm": who, "body": hold["link"], "frame": link0 @ np.linalg.inv(zero)}, a_, held=True)
                    at[inst] = dst
                    held.pop(inst, None)
                    settle(inst)
                    mark(inst, ta + hold["t1"], carrier(dst), item_pose(inst))
                    cup = bool(hold.get("by"))
                    holds.append({"item": inst, "arm": who, "body": hold["link"], "t0": round(ta + hold["t0"], 4), "t1": round(ta + hold["t1"], 4),
                                  "pose": item_pose(inst).round(6).tolist(), **({"suction": True, "by": hold["by"], "at0": a_.round(6).tolist()} if cup else {})})
                    carry(row, inst, {"arm": who, "body": hold["link"], **({"suction": True} if cup else {})}, ta + hold["t0"], ta + hold["t1"], item_pose(inst), a_)
                    row["seconds"] = round(lead + got["seconds"], 2)
                    row["arm"] = {"grip": mv.get("grip") or "top", "turn_deg": mv["turn_deg"], "path": mv["path"],
                                  **({"approach": mv["approach"]} if mv.get("approach") else {}),
                                  **({"t_at": [round(ta + v, 2) for v in mv["t_at"]]} if mv.get("t_at") else {}), **({"pads": pads} if pads else {})}
                    way = (f"{mv['path']}, the tool {mv['clear_z'] * 1000:.0f} mm high on the way, the item held from the {row['arm']['grip']}"
                           + (f", the arm coming to the item {mv['approach']}" if mv.get("approach") else "")
                           + (f", {'moved along its path' if r['at'].get('path_mm') else 'shown'} over seat {r['at']['seat']} for {mv['t_at'][1] - mv['t_at'][0]:.1f} s"
                              if mv.get("t_at") else "")
                           + (f"; taken to have moved away: {', '.join(away)}" if away else "")
                           + (f"; not checked: {ARM.NO_PADS}" if ARM.NO_PADS in got["not_checked"] else "")
                           + (f"; {ARM.pads_words(pads)}" if pads else ""))
                    if mv.get("meets"):
                        mid, body = split(mv["meets"])
                        blocked = []
                        for w in dict.fromkeys(x[0] for x in mv.get("meets_all") or [[mv["meets"]]]):
                            m_, b_name = split(w)
                            g = gives_way(mods[m_], joints.get(m_) or {}, plays.get(m_) or [], b_name) if m_ else None
                            if g:
                                places = ((key, first_place(key, (ways_of.get(op) or {}).get(k))) for key, k in ((dst, "to"), (src, "from")) if home_module(key) == m_)
                                other = next(({"seat": key, "first": f} for key, f in places if key != f and key not in (stands.get(m_) or {})
                                              and any(x["operation"] == op and x["state"] == "shown" and f in (x["from_seat"], x["to_seat"]) for x in steps)), {})
                                blocked.append({"module": m_, "body": b_name, **g, **(other if g["operations"] else {}), "at": round(q[m_].get(g.get("follows") or g["joint"], 0.0), 6)})
                        row.update(state="collides", meets=mv["meets"], why=ARM.met_words(mv), **({"blocked_by": blocked} if blocked else {}))
                        if not planner.collect:
                            same = (op, inst.split(".")[0], mv["meets"])
                            if same not in touches:  # the other samples run the same way
                                every_ = [x if len(x) == 2 else (x[0], clean(*x[0].split(" ", 1)) @ x[2][:3, :3].T + x[2][:3, 3])
                                          for x in parts]
                                meets = REACH.touching(every_, arm["boxes"])
                                near = REACH.nearest(arm["model"], B, move, meets)
                                touches[same] = {"touches": what_it_touches(p, mods, near[2] if near else meets(arm["model"], B, got["frames"][::4]), cad_parts),
                                                 **({"nearest": {"turn_deg": near[0], "path": near[1]}} if near else {})}
                            row.update(touches[same])
                        row["check"] = add_check("transfer", "fail", f"row {row['n']} ({op}, {inst} from seat {src} to seat {dst}): {row['why']}; the motion "
                                                 f"shown is the first of them ({way})" + "".join(f". {blocked_words(x, op)}" for x in blocked),
                                                 row, "path", len(parts), module=mid, body=body, item=inst, where=b_[:3, 3])
                        if blocked:
                            checks[-1]["blocked_by"] = blocked
                    else:
                        row["check"] = add_check("transfer", "pass", f"row {row['n']} ({op}, {inst} from seat {src} to seat {dst}): a motion was found: {way}; "
                                                 f"the arm from its second link on, its tool and the item clear {len(parts)} bodies and items on the ways "
                                                 "to the item, with it and back to rest; the arm against itself is not checked", row, "path", len(parts), item=inst)
            elif who not in mods:
                row["seconds"] = span(MOVE_S)
                if kind == "act" and not r["motions"]:
                    row["why"] = f"{who} has no model here and nothing of it moves in this operation"
                else:
                    lost(f"{who} has no model with joints: nothing in the assets carries this out", "no_model")
                    jump()
            else:
                mine, here = plays.get(who) or [], place_now(who, r["n"])
                turning = geared(mine, joints.get(who) or {}, traces.get(who) or {})
                if here:
                    mine, words = for_place(op, mine, stands[who][here[1]], stands[who][here[0]], {
                        j["name"]: (j.get("type"), np.asarray(j["axis"], float) / np.linalg.norm(j["axis"])) for j in mods[who]["joints"].values() if j.get("axis")})
                    row.update({"for_seat": f"{words} at seat {here[0]}"} if words else {})
                seq = sequence(op, mine, joints.get(who) or {}, traces.get(who) or {}, stated, turning)
                stop = next((x for x in (mobiles.get(who) or {}).get("stops") or [] if x["name"] == r.get("stop")), None)
                ways = drive_ways(mobiles[who]["at"], stop, q[who], joints[who], mobiles[who]["stops"]) if stop and not seq else []
                seq = seq or (ways[-1][1] if ways else [])
                came = kind != "act" and float(np.linalg.norm(item_pose(inst)[:3, 3] - seat_pose(dst)[:3, 3])) <= MEET_M  # with what an earlier row moved
                quiver = shakes(op, traces.get(who) or {}) if kind == "act" and not seq else None
                if quiver:
                    row["seconds"] = span(quiver["seconds"] or MOVE_S)
                    row["why"] = f"During {', '.join(quiver['motions'])} of {who}, a part vibrates in place, but the model holds it still"
                elif not seq and (r["motions"] or kind != "act") and not came:
                    row["seconds"] = span(MOVE_S)
                    lost(f"the motion sequence of {who} has no step for {op}" + (f" (the concept names: {', '.join(r['motions'])})" if r["motions"] else "")
                         + ": nothing in the asset carries this out", "no_step")
                    jump()
                else:
                    seated = {key: c.get("body") for key, c in on.items() if c.get("module") == who}
                    skip = {i: {seated.get(key)} for i, key in at.items() if home_module(key) == who}
                    for i, (mid, body, _) in held.items():
                        if mid == who:
                            skip.setdefault(i, set()).add(body)
                    if inst and dst:
                        skip.setdefault(inst, set()).add(seated.get(dst))

                    def swing(shots, state, tt, sec, ways, who=who):
                        """The places of a motion that goes to and fro (joint -> how far from where it stands), and the way back to where it began."""
                        for k, way in enumerate([*ways, {}], 1):
                            shots.append((tt + sec * k / (len(ways) + 1), {m: {j: x + (way.get(j, 0.0) if m == who else 0.0) for j, x in v.items()} for m, v in state.items()}))

                    def play(seq, who=who, op=op, lead=lead, stated=stated):
                        least = 0.5 if stated is None or 0.5 * len(seq) <= stated else 0.01  # many quick strokes are not drawn out past the time of the row
                        state, tt, gone, notes, moves, ends, left = {m: dict(v) for m, v in q.items()}, lead, [], [], [], [], dict(turns)
                        for j in {x["joint"] for mv in seq for x in (mv, *mv.get("beside", [])) if (who, x.get("joint"), op) in begins}:
                            left[who, j] = math.tau * round((state[who].get(j, 0.0) - begins[who, j, op]) / math.tau)
                        shots = [(0.0, {m: dict(v) for m, v in q.items()})]
                        for mv in seq:
                            if "orbit" in mv:
                                if mv.get("again"):
                                    notes.append(f"the CAD's explanation states the orbit {mv['motion']} {mv['again'] + 1} times for {op}: it is played once, "
                                                 "how often it runs is the concept's repeat")
                                o, body = orbit_joints(reports[who], mv["motion"]), orbit_body(reports[who], mv["motion"])
                                host = next((m for m in reversed(moves) if mv.get("with") and m.get("joint") == mv["with"]), None)
                                t0, sec = (host["start_s"], host["seconds"]) if host else (round(tt, 3), round(mv["seconds"], 3))
                                if o:
                                    ramp = round(min(0.5, sec / 4), 3)
                                    moves += [{"module": who, "joint": name, "wave": {"amplitude": o["radius_m"], "frequency_hz": o["frequency_hz"],
                                                                                      "phase_deg": phase, "ramp_s": ramp},
                                               "start_s": t0, "seconds": sec} for name, phase in zip(o["joints"], (90, 0), strict=True)]
                                    swing(shots, state, t0, sec, [dict(zip(o["joints"], o["radius_m"] * np.array([math.cos(a), math.sin(a)]), strict=True))
                                                                            for a in np.linspace(0, math.tau, 9)])
                                elif body is None:
                                    gone.append(f"the orbit {mv['motion']} has no body in the model of {who} (no fixed joint carries its name)")
                                else:
                                    n = mods[who]["pose"][:3, :3] @ np.asarray(AF.UP.get(ups[who], AF.UP["+Z"]), float) @ np.asarray(mv["orbit"]["normal"], float)
                                    moves.append({"module": who, "body": body, "orbit": {**mv["orbit"], "normal": n.round(6).tolist()},
                                                  "start_s": t0, "seconds": sec})
                                    notes.append(f"the orbit of {body} is drawn by the viewer: the model has no joint for it")
                                tt += 0.0 if host else mv["seconds"]
                                ends.append(tt)
                                continue
                            j, lim = mv["joint"], joints[who][mv["joint"]].get("limits") or {}
                            both = {name: x + left.get((who, name), 0.0) for name, x in (mv.get("with") or {}).items()}
                            x1 = mv["to"] + left.get((who, j), 0.0)
                            goes = [(name, state[who].get(name, 0.0)) for name in [j, *(mv.get("along") or []), *both]]
                            goes = [(name, x0) for name, x0 in goes if abs(both.get(name, x1) - x0) > 1e-9]
                            top = speed_limit(lim)
                            speed = mv.get("speed") or top
                            far = max((abs(both.get(name, x1) - x0) for name, x0 in goes), default=0.0)
                            path = math.hypot(*(both.get(name, x1) - x0 for name, x0 in goes if name in MOTION.FLOOR[:2])) or far
                            share, sec = move_time(far, speed, top, len(goes) == 1 and (joints[who][j].get("type") or "") == "continuous",
                                                   lim["acceleration"] * far / path if joints[who][j].get("floor") and lim.get("acceleration") else
                                                   0.9 * lim["acceleration"] if joints[who][j].get("type") == "continuous" and lim.get("acceleration") else None, least)
                            whole = None
                            if share < 1.0:
                                whole, x0, turn_s = x1, goes[0][1], far / min(speed, top or speed)
                                x1 = x0 + (x1 - x0) * share
                                left[who, j] = left.get((who, j), 0.0) + x1 - whole
                                notes.append(f"{who} {j}: a turn of {far:.4g} rad at its speed takes {turn_s:.0f} s; "
                                             f"{sec:.0f} s of it are replayed ({far * share:.4g} rad)")
                                far *= share
                            sec, group = sec if goes else 0.0, []
                            for b in mv.get("beside") or []:
                                name, blim = b["joint"], joints[who][b["joint"]].get("limits") or {}
                                x0, to = state[who].get(name, 0.0), b["to"] + left.get((who, name), 0.0)
                                if b.get("gear") and mv.get("for_seat"):
                                    lo, hi = (blim.get(x) if isinstance(blim.get(x), (int, float)) else math.inf * w for x, w in (("lower", -1), ("upper", 1)))
                                    to = min(max(b["gear"][0] * x1 + b["gear"][1], lo), hi)
                                if abs(to - x0) <= 1e-9:
                                    continue
                                top_b, end = speed_limit(blim), to
                                part, sec_b = move_time(abs(to - x0), b.get("speed") or top_b, top_b, (joints[who][name].get("type") or "") == "continuous", None, least)
                                if part < 1.0:
                                    end = x0 + (to - x0) * part
                                    left[who, name] = left.get((who, name), 0.0) + end - to
                                group.append((name, x0, end, sec if b.get("gear") and sec else sec_b, {**({"turn_of": round(to, 6), "turn_s": round(sec_b / part, 3)} if part < 1.0 else {}),
                                                                                                       **({"passive": True} if b.get("passive") else {})}))
                            tt += mv["wait_s"]
                            if goes or group:
                                moves += [{"module": who, "joint": name, "from": round(x0, 6), "to": round(both.get(name, x1), 6), "start_s": round(tt, 3), "seconds": round(sec, 3),
                                           **({"turn_of": round(whole, 6), "turn_s": round(turn_s, 3)} if whole is not None else {}),
                                           **({"passive": True} if mv.get("passive") and name == j else {}),
                                           **({"for_seat": mv["for_seat"]} if mv.get("for_seat") else {})} for name, x0 in goes]
                                moves += [{"module": who, "joint": name, "from": round(x0, 6), "to": round(x, 6), "start_s": round(tt, 3), "seconds": round(sec_b, 3), **more}
                                          for name, x0, x, sec_b, more in group]
                                whole_s = max([sec, *(g[3] for g in group)])
                                n_ = max(math.ceil(d / (STEP_M if (joints[who][name].get("type") or "") == "prismatic" else STEP_RAD))
                                         for name, d in [(j, far), *((g[0], abs(g[2] - g[1])) for g in group)])
                                for u in [(k + 1) / n_ for n_ in [min(200, max(5, n_))] for k in range(n_)]:
                                    for name, x0 in goes:
                                        state[who][name] = x0 + (both.get(name, x1) - x0) * min(1.0, u * whole_s / sec)
                                    for name, x0, x, sec_b, _ in group:
                                        state[who][name] = x0 + (x - x0) * min(1.0, u * whole_s / sec_b)
                                    shots.append((tt + whole_s * u, {m: dict(v) for m, v in state.items()}))
                                tt += whole_s
                            if mv.get("wave"):
                                moves.append({"module": who, "joint": j, "wave": {x: mv["wave"][x] for x in ("amplitude", "frequency_hz")},
                                              "start_s": round(tt, 3), "seconds": mv["wave"]["seconds"]})
                                swing(shots, state, tt, mv["wave"]["seconds"], [{j: mv["wave"]["amplitude"]}, {j: -mv["wave"]["amplitude"]}])
                                tt += mv["wave"]["seconds"]
                            ends.append(tt)
                        return state, tt, gone, notes, moves, shots, ends, left

                    def taken(shots, A, D, who=who, inst=inst, skip=skip):
                        gaps = [float(np.linalg.norm(x[:3, 3] - y[:3, 3])) for x, y in zip(A, D, strict=True)]
                        near, F = min(gaps), None
                        if near <= MEET_M:
                            n = [n for n, g in enumerate(gaps) if g <= near + 0.0005][-1]
                            return near, n, n, None, None, F
                        F = [frames_of(who, s[1]) for s in shots]
                        got = bearer(F, A, D, {name: b["points"] for name, b in mods[who]["bodies"].items()}, size(inst), [s[0] for s in shots],
                                      skip.get(inst, ()), round_(inst))
                        return (near, got[1], got[2], got[0], got, F) if got and got[3] <= MEET_M else (near, None, None, None, got, F)

                    def other_seat(seq, shots, ends, who=who, src=src, dst=dst, fall=fall):
                        first = {key: first_place(key, ways_of.get(op, {}).get(k)) for key, k in ((src, "from"), (dst, "to"))}
                        if first[src] == src and first[dst] == dst:
                            return None, None
                        over = [above(first[dst], s[1], fall) for s in shots]
                        ref = taken(shots, [seat_pose(first[src], s[1]) for s in shots], over)
                        take, give, body = ref[1:4]
                        if body is None and held.get(inst, (None,))[0] == who:  # what carries it has it already
                            take, give, body = 0, taken(shots, [item_pose(inst, s[1]) for s in shots], over)[2], held[inst][1]
                        if body is None or give is None:
                            return None, f"the moves do not carry an item from seat {first[src]} to seat {first[dst]} either"
                        F0, slides = frames(mods[who], q.get(who) or {}), {}
                        while jd := next((x for x in mods[who]["joints"].values() if x.get("child") == body), None):  # the slides under what carries the item
                            if jd.get("type") == "prismatic" and jd.get("name") in q[who]:
                                R = F0[jd["parent"]][:3, :3] if jd.get("parent") in F0 else mods[who]["pose"][:3, :3]
                                ax = np.asarray(jd.get("axis") or [0, 0, 1], float)
                                slides = {jd["name"]: R @ (ax / np.linalg.norm(ax)), **slides}
                            body = jd.get("parent")
                        goal, said = {}, []
                        for key, n in ((src, take), (dst, give))[ref[3] is None:]:
                            d, why = seat_pose(key)[:3, 3] - seat_pose(first[key])[:3, 3], None
                            for name, ax in sorted(slides.items(), key=lambda x: -round(abs(float(x[1] @ d)), 5)):
                                dx, lim = float(ax @ d), joints[who][name].get("limits") or {}
                                to = shots[n][1][who].get(name, 0.0) + dx
                                if abs(dx) < 1e-5:
                                    continue
                                if any(isinstance(lim.get(e), (int, float)) and (to - lim[e]) * s_ > 1e-6 for e, s_ in (("lower", -1), ("upper", 1))):
                                    why = f"{name} would have to stand at {to:g} m for seat {key}, outside its range {lim.get('lower')} to {lim.get('upper')}"
                                    continue
                                goal[n, name], d = round(to, 6), d - dx * ax
                                said.append(f"{name} {dx * 1000:+.1f} mm at seat {key}")
                            if np.linalg.norm(d) > 0.001:
                                return None, why or f"no slide of {who} that carries the item ({', '.join(slides) or 'none'}) runs along the row to seat {key}"
                        out, front, back = [{**m, **({"beside": [dict(b) for b in m["beside"]]} if m.get("beside") else {})} for m in seq], [], []

                        def last(names, lo, hi):
                            return max((i for i, m in enumerate(seq) if {m.get("joint"), *(b["joint"] for b in m.get("beside", []))} & set(names) and lo + 1e-6 < ends[i] <= hi + 1e-6),
                                       default=None)

                        def aim(m, name, to):
                            next(b for b in (m, *m.get("beside", [])) if b.get("joint") == name)["to"] = to
                            m["for_seat"] = True
                        for name in dict.fromkeys(name for _, name in goal):
                            here, there = (goal.get((n, name), shots[n][1][who].get(name, 0.0)) for n in (take, give))
                            k, k2 = last([name], -1.0, shots[take][0]), last([name], shots[take][0], shots[give][0])
                            if (take, name) in goal and k is None:
                                front.append({"joint": name, "to": here, "speed": None, "wait_s": 0.0, "for_seat": True})
                            elif (take, name) in goal:
                                aim(out[k], name, here)
                            if k2 is not None:
                                aim(out[k2], name, there)
                            elif abs(there - here) > 1e-6:  # it goes along while another slide crosses to the seat
                                k2 = last([x for x, ax in slides.items() if x != name and abs(ax[2]) < 0.5], shots[take][0], shots[give][0])
                                if k2 is None:
                                    return None, f"{name} does not move between seat {src} and seat {dst}, which lie apart along it"
                                out[k2] |= {"with": {**(out[k2].get("with") or {}), name: there}, "for_seat": True}
                            if last([name], -1.0, math.inf) is None:  # no step of the design brings it back
                                back.append({"joint": name, "to": round(shots[-1][1][who].get(name, 0.0), 6), "speed": None, "wait_s": 0.0, "for_seat": True})
                        return front + out + back, "; ".join(said)

                    swept = None
                    for (back, ahead), way in ways:
                        swept = sweep(who, play(way)[5])
                        if swept[0] is None or way is ways[-1][1]:
                            seq = way
                            row["route"] = {"stop": stop["name"], **({"backs_out_m": back} if back else {}),
                                            **({"comes_in_m": ahead} if ahead else {"straight": True}), "clear": swept[0] is None}
                            break
                    state, tt, gone, notes, row["moves"], shots, ends, left = play(seq)
                    if who in mobiles and swept is None:
                        swept = sweep(who, shots)
                    if any(m.get("generated") for m in seq):
                        row["generated"] = gen["of"]["script"]
                        notes.append(f"the moves are the design's own motion script's (system/motion/{MOTION.SCRIPT}, {gen['of']['script']}): "
                                     f"the motion sequence of {who} has no step for {op}")
                    near, take, give, by, beside, F = None, None, None, None, None, None
                    if kind != "act":
                        A = [item_pose(inst, s[1]) for s in shots]
                        near, take, give, by, beside, F = taken(shots, A, [above(dst, s[1], fall) for s in shots])
                        if give is None and not gone:
                            seq2, said = other_seat(seq, shots, ends)
                            if seq2:
                                again = play(seq2)
                                A2 = [item_pose(inst, s[1]) for s in again[5]]
                                got = taken(again[5], A2, [above(dst, s[1], fall) for s in again[5]])
                                if got[2] is not None:
                                    state, tt, gone, _, row["moves"], shots, ends, left = again
                                    near, take, give, by, beside, F = got
                                    A, seq = A2, seq2
                                    notes.append(f"the CAD explains these moves for the first seat of the row; for seat {src} to seat {dst} the targets of the "
                                                 f"slides along the row are worked out from the places of the seats ({said})")
                                    row["for_seat"] = said
                            elif said:
                                notes.append(said)
                    row["seconds"] = round(max(tt, lead + (stated or 0.0), 0.5 if seq else 0.0 if lead or stated is not None else MOVE_S), 2)
                    hit, close, nearby, presses, crashed = None, None, {}, {}, None
                    touching = crash(who, shots[0][1], every=True) if mods[who].get("floor") or who in roam else set()
                    for n, (when, shot) in enumerate(shots):
                        if by and n == take:
                            held[inst] = (who, by, np.linalg.inv(F[n][by]) @ A[n])
                            skip.setdefault(inst, set()).update({by} | closes_with(who, by))
                            mark(inst, t + when, {"module": who, "body": by}, A[n], shot, held=True)
                            carry(row, inst, {"module": who, "body": by}, t + when, None, None, A[n])
                        if give is not None and n == give:
                            if fall:
                                notes.append(f"{inst} is released {fall:g} mm above seat {dst} and drops onto it")
                                let_go(inst, t + when)
                                when += math.sqrt(2 * fall / 1000 / 9.81)
                            at[inst] = dst
                            c, P = carrier(dst), seat_pose(dst, shot)
                            other = on.get(dst) if c == {"world": True} else None
                            if other:
                                notes.append(f"{other['body']} of {other['module']} stands under seat {dst}: {inst} is let go there")
                            stay = None
                            if c == {"world": True} and not other:  # what touches it there, and still does when the hand that set it down is gone
                                Fn, Fe = (frames(mods[who], x.get(who) or {}) for x in (shot, shots[-1][1]))
                                gaps, after = ({name: apart(b["points"] @ G[name][:3, :3].T + G[name][:3, 3], P, size(inst), round_(inst)) for name, b in mods[who]["bodies"].items()}
                                               for G in (Fn, Fe))
                                stay = min((x for x, gap in gaps.items() if gap <= MEET_M), default=None, key=lambda x: (
                                    after[x] > MEET_M, bool(round_(inst)) or not stands_on(mods[who]["bodies"][x]["points"] @ Fn[x][:3, :3].T + Fn[x][:3, 3], P, size(inst)),
                                    round(gaps[x] * 1000)))
                                if by and stay and (after[by] <= MEET_M or after[stay] > MEET_M):
                                    stay = None
                                if stay and not round_(inst) and min(g for x, g in after.items() if x != by) > 0.0001 and dst not in sinks:  # nothing grips it either
                                    low = drop([mods[who]["bodies"][x]["points"] @ M[:3, :3].T + M[:3, 3] for x, M in Fn.items() if x != by], P, size(inst))
                                    if low:
                                        sinks[dst] = add_check("seat_height", "fail", f"row {row['n']} ({op}): {inst} is set down at seat {dst}, where {stay} of {who} is only round "
                                                               f"it: what it stands on lies {low * 1000:.0f} mm lower", row, "poses", 1, module=who, body=stay, item=inst, where=P[:3, 3], when=t + when)
                            if not by or c != {"world": True} or other or stay:
                                held.pop(inst, None)
                                if c == {"world": True} and not other:
                                    if stay:
                                        c, held[inst] = {"module": who, "body": stay, "holds": True}, (who, stay, np.linalg.inv(Fn[stay]) @ P)
                                    else:
                                        notes.append(f"nothing of {who} is under or around {inst} at seat {dst}: it is left where it is")
                                if c.get("holds"):
                                    carry(row, inst, {"module": c["module"], "body": c["body"]}, t + when, None, None, P)
                                else:
                                    let_go(inst, t + when, P)
                                mark(inst, t + when, c, P, shot)
                                settle(inst, shot)
                        if crashed is None and n and (mods[who].get("floor") or who in roam):
                            ran_into = crash(who, shot, touching)
                            crashed = (when, *ran_into) if ran_into else None
                        if hit is None:
                            met, found, pressed = bumps(who, shot, skip)
                            hit = (when, *met, item_pose(met[0], shot)[:3, 3]) if met and n else None
                            for pair, gap in found.items():
                                nearby.setdefault(pair, {})[n] = (gap, when)
                            for pair, f in pressed.items():
                                if n:
                                    presses.setdefault(pair, (when, f))
                    grips = {pair for pair, v in nearby.items()
                             if pair[0] == inst and any(v.get(n, (1.0,))[0] < 0.001 for n in (take, give) if n is not None)}
                    passing = [(*min(v.values()), *pair) for pair, v in nearby.items()
                               if pair not in grips and pair != (inst, by) and all(min(v.values())[0] < v.get(n, (1.0,))[0] - 0.001 for n in (0, len(shots) - 1))]
                    close = min(passing) if passing and not hit else None
                    if came and not row["moves"]:
                        notes.append("moved here with another item by the motion in an earlier row")
                    q.update(state)
                    turns.update(left)
                    names = ", ".join(dict.fromkeys(str(m.get("joint") or m.get("body")) for m in row["moves"]))
                    if gone:
                        lost("; ".join(gone), "no_model")
                        if kind != "act" and give is None:
                            jump()
                    elif kind != "act" and give is None:
                        over = [a[:3, 3] - seat_pose(dst, s[1])[:3, 3] for a, s in zip(A, shots, strict=True)] if inst in held else []
                        high = min((z for x, y, z in over if math.hypot(x, y) <= MEET_M < z), default=None)
                        lost(f"the seats {src} and {dst} never come together (they stay {near * 1000:.0f} mm apart) while {who} moves "
                             f"({names or 'nothing moves'}), and no body of {who} carries the item from one to the other"
                             + (f": {beside[0]} goes that way but stays {beside[3] * 1000:.0f} mm from the item" if beside else "")
                             + (f"; {who} moves it to a point {high * 1000:.0f} mm directly above seat {dst}. If it drops from there, give the operation `drop_mm`"
                                + (f", now {fall:g}" if fall else "") if high else "")
                             + ("; " + "; ".join(notes) if notes else "") + "; the item is set over", "drop" if high else "target" if notes else "apart")
                        jump()
                    elif crashed:
                        when, mine, other, body, at_ = crashed
                        row.update(state="collides", meets=f"{other} {body}", why=f"{mine} of {who} runs into {body} of {other} {when:.1f} s into the operation")
                        row["check"] = add_check("operation", "fail", f"row {row['n']} ({op}): {row['why']} ({names}); {who} moves across the space"
                                                 + meeting(who, mine, other, body, shots), row, "poses", len(shots) - 1, module=other, body=body, where=at_, when=t + when)
                    elif swept and swept[0] is not None:
                        when, mine, thing, other, at_, looked = swept
                        row.update(state="collides", meets=thing, why=f"{mine} comes within {need:g} mm of {thing} {when:.1f} s into the operation")
                        row["check"] = add_check("operation", "fail", f"row {row['n']} ({op}): {row['why']} ({names}); {who} moves across the space, "
                                                 f"{route_words(row.get('route'))}; the boxes of its links and of the arms on it are tested against the "
                                                 "other modules and the solids of the room", row, "poses", looked, module=other, where=at_, when=t + when)
                    elif hit:
                        row.update(state="collides", meets=f"{who} {hit[2]}", why=f"{hit[1]} would be met by {hit[2]} of {who} {hit[0]:.1f} s into the operation")
                        row["check"] = add_check("operation", "fail", f"row {row['n']} ({op}): {row['why']} ({names})", row, "poses", len(shots) - 1,
                                                 module=who, body=hit[2], item=hit[1], where=hit[3], when=t + hit[0])
                    else:
                        row["why"] = "; ".join(notes) or ("nothing moves because the joints are already in their final positions" if seq and not row["moves"] else None)
                        if close:
                            row["nearest"] = {"mm": round(close[0] * 1000, 1), "item": close[2], "module": who, "body": close[3], "t": round(t + close[1], 2)}
                        under, whole = {spots[key]["on"] for key in (src, dst) if key and spots[key]["on"]}, {inst, *(riders(inst, locked=True) if inst else [])}
                        for gap, when, it, body in sorted(passing):
                            if gap * 1000 >= need - 1e-6:
                                break
                            own = it in under
                            if it in whole or own and it.split(".")[0] in told:  # its shape is known, so touching it is found as a collision
                                continue
                            row["tight"] = row.get("tight") or not own
                            add_check("clearance", "unknown" if own else "fail", f"row {row['n']} ({op}): {body} of {who} " + (
                                f"works on {inst}, which stands on {it}, and comes within {gap * 1000:.1f} mm of {it} modeled as a simple {kinds[it.split('.')[0]]['shape']}; "
                                "to check the actual clearance, draw the true shape of the item or give its `neck`" if own else
                                f"passes {it} at {gap * 1000:.1f} mm, {when:.1f} s into the operation; the design asks {need:g} mm between a part and an "
                                "item it passes and does not hold"), row, "poses", len(shots) - 1, module=who, body=body, item=it,
                                where=item_pose(it)[:3, 3], when=t + when, works_on=inst if own else None)
                        if not row.get("tight"):
                            row.pop("tight", None)
                        over = "" if near is None else \
                            (f"; {by} of {who} takes {inst} {shots[take][0]:.1f} s into the operation ({beside[3] * 1000:.1f} mm from its surface) and "
                             + (f"sets it on seat {dst} at {shots[give][0]:.1f} s" if inst not in held or dst in stops else f"holds it at seat {dst} from {shots[give][0]:.1f} s on")) if by else \
                            f"; {inst} comes within {near * 1000:.1f} mm of seat {dst} and goes over"
                        if presses:
                            row["presses"] = [{"item": it, "module": who, "body": body, "limit": f, "t": round(t + when, 2)}
                                              for (it, body), (when, f) in sorted(presses.items(), key=lambda kv: kv[1][0])]
                        pressing = "; ".join(f"{body} presses {it} from {when:.1f} s in (the model limits its joint to {f}: {STOPS})"
                                             for (it, body), (when, f) in sorted(presses.items(), key=lambda kv: kv[1][0]))
                        if row["moves"]:  # a row that waits or reads has nothing to look at
                            row["check"] = add_check("operation", "pass", f"row {row['n']} ({op}): {len(row['moves'])} moves of {who} ({names or 'nothing moves'})"
                                                     + over + (f"; {pressing}" if pressing else "")
                                                     + f"; none of its bodies reaches into an item standing {'in the way' if who in roam else f'in {who}'}"
                                                     + (" otherwise" if pressing else "") + f", at {len(shots) - 1} places of the moves"
                                                     + (f" (the nearest: {close[3]} comes within {close[0] * 1000:.1f} mm of {close[2]}, {close[1]:.1f} s in)" if close else "")
                                                     + (f"; {route_words(row.get('route'))}, and the boxes of its links and of the arms on it keep {need:g} mm from "
                                                        f"the other modules and the solids of the room at {swept[1]} places along the way" if swept else "")
                                                     + ("; " + "; ".join(notes) if notes else ""), row, "poses", len(shots) - 1, module=who, item=inst)
            row["timed"] = "stated" if lead or stated is not None else "moves" if row["moves"] or row.get("arm") else "default"
            t += row["seconds"]
            due = [i for i in at if i in soon and kinds[i.split(".")[0]]["made_by"] == op]
            for i in [inst] if inst in due else due[:1] if k else due:  # an operation of each sample makes one, one of the whole batch makes them all
                soon.discard(i)
                made[i] = round(t, 2)
        if planner.collect:
            planner.run()
            t = 0.0
            for now_, then in zip(played, unplayed, strict=True):
                now_.clear()
                now_.extend(then) if isinstance(now_, list) else now_.update(then)
    for (kind_, rider, seat_, fast), x in on_rider.items():
        note, r, rows_ = x["note"], x["x"], x["rows"]
        told = (f"row{'s' if len(rows_) > 1 else ''} {', '.join(map(str, rows_[:8]))}{' ..' if len(rows_) > 8 else ''}: the gripper takes {kind_} "
                f"({note['item_wide_mm']:g} mm wide where it closes) with {rider} on it on seat {seat_}; {r['over_mm']:g} of the {note['of_mm']:g} mm of "
                f"its pad faces lie at the height of {rider}, which is wider ({r['wide_mm']:g} mm)")
        add_check("grip_on_rider", "pass" if fast else "fail", told + (
            f": the design says {rider} is locked on {kind_} there, so the two are taken as one and the pad faces close on {kind_} "
            f"({note['on_item_mm']:g} of their {note['of_mm']:g} mm are on it)" if fast else
            f": the pad faces close on {rider}, not on {kind_}. The design does not say that {rider} is locked on {kind_} there (`locked` of the seat)"),
            x["row"], "poses", len(rows_), item=x["inst"], when=x["t"])
        checks[-1].update(rider=rider, seat=seat_)
    end = C.ends(d.get("batch") or {}, at, spots)
    loops, stopped = W.get("loops") or [], W.get("stopped")
    if steps:
        late, shown, hit = [e for e in end if not e["ok"]], sum(s["state"] == "shown" for s in steps), sum(s["state"] == "collides" for s in steps)
        checks.append({"id": f"S{len(checks) + 1:02d}", "check": "end_state", "status": "unknown" if not end else "fail" if late else "pass", "modules": [],
                       "reason": "the batch does not say where the items must stand at the end" if not end else
                       "; ".join(f"{e['item']} ends on {e['at']}, not on {e['wanted']}" for e in late[:6]) if late else
                       f"{len(end)} items stand where the batch says when it ends", "scope": "record", "checked": len(end), "select": None, "at_m": None,
                       **({"late": [{k: e.get(k) for k in ("item", "at", "wanted")} for e in late]} if late else {})})
        checks.append({"id": f"S{len(checks) + 1:02d}", "check": "workflow_shown", "status": "pass" if shown == len(steps) else "fail", "modules": [],
                       "reason": f"{shown} of {len(steps)} rows of the batch are carried out by the joints, the arm and the items of the assets"
                       + (f"; {hit} run into something; {len(missing)} have nothing that carries them out" if shown != len(steps) else ""),
                       "scope": "record", "checked": len(steps), "select": {"row": next(s["n"] for s in steps if s["state"] != "shown")} if shown != len(steps) else None,
                       "at_m": None})
        if loops or stopped:
            said = "; ".join(f"{x['id']} ({x.get('until')}): " + ("not reached" if x.get("met") is None else
                             f"taken as {'met' if x['met'] else 'not met'} after {x.get('played')} of at most {x.get('max')} rounds") for x in loops)
            checks.append({"id": f"S{len(checks) + 1:02d}", "check": "workflow_complete", "status": "fail" if stopped else "pass", "modules": [],
                           "reason": (f"the batch stops at row {stopped.get('row')}: {stopped.get('why')}; no later row is carried out. " if stopped else
                                      "every repeat is played round by round, and the batch goes on only after a round whose result is taken as met. ")
                           + said + ". Whether a condition is met is an assumption of this replay: nothing in the assets decides it",
                           "scope": "record", "checked": len(loops), "select": {"row": stopped.get("row")} if stopped else None, "at_m": None})
    for c in checks:
        c.setdefault("level", "kinematic")
    for fr in frames_.values():
        fr += [[round(t, 4), *fr[-1][1:]]] if t > fr[-1][0] + 1e-6 else []

    def arm_track(mid):
        a = arms[mid]
        return {"module": mid, "joints": [*a["model"]["names"], a["model"]["drive"]], "frames": frames_[mid],
                **({"stow": {**a["stow"], "q": [round(v, 6) for v in a["stow"]["q"]]}} if a.get("stow") else {}),
                **({"rest": a["rest"]} if a.get("rest") else {})}
    used = [mid for mid in arms if frames_.get(mid)]
    if len(used) == 1:  # one arm moves: the record names it once, the holds do not repeat it
        holds = [{k: v for k, v in h.items() if k != "arm"} for h in holds]
    carried = {**({"arm": arm_track(used[0])} if len(used) == 1 else {"arms": [arm_track(m) for m in used]}), "holds": holds} if used else {}
    attach = []
    for inst, marks in tracks.items():
        for k, m in enumerate(marks):
            to = {"item": m["on"]["item"], **({"locked": True} if m["on"].get("locked") else {})} if m["on"].get("item") else \
                {"module": m["on"]["module"], "body": m["on"]["body"]} if m.get("held") and m["on"].get("module") else None
            if to:
                t1 = marks[k + 1]["t"] if k + 1 < len(marks) else None
                if attach and attach[-1]["item"] == inst and attach[-1]["to"] == to and attach[-1]["t1"] == m["t"]:
                    attach[-1]["t1"] = t1
                else:
                    attach.append({"item": inst, "to": to, "t0": m["t"], "t1": t1, "at": m["pose"], **({"rel": m["rel"]} if to.get("item") else {})})
    reached = reaching_in(steps, carries, checks)
    flow_doc = {
        "schema": "cadtwin.workflow.v3", "time": RI.now(), "seconds": round(t, 2), "samples": W["samples"],
        "note": "one batch, row by row. Joint values in metres or radians as in the packages; a move starts at its row's start_s plus its own "
                "start_s. A row waits `wait_s` before it acts (inside its seconds); `timed` says where its time comes from (stated by the concept, "
                "its moves, or a default). A wave is value + amplitude * env * sin(2 pi f tau + phase_deg), env rising and falling over ramp_s. "
                "state: shown = the joints, the arm and the items of the assets carry the row out; collides = they do, and run into "
                "something; missing = nothing in the assets carries it out (the item is set on its next seat so that the rest can be followed). "
                "tracks: per item, from each t it keeps the pose `rel` on what `on` names (a body of a module or of the arm, another item, "
                "the space; `held`: that body carries it); `pose` is where it is in the space at that t. carries: every time something takes an "
                "item, and when and where it sets it down. The times of arm, holds, carries and tracks are those of the whole batch. "
                "made: when an item that an operation makes is there.",
        "verification": {"level": "kinematic",
                         "note": "positions only: every row is replayed with the joints, the arm and the items of the assets. No force, mass, friction "
                                 "or limit of a drive is looked at here; that is level dynamic and comes only from a run in Isaac Sim "
                                 "(system/isaac/report.json).",
                         "values": {mid: rep["dynamics"]["counts"] for mid, rep in reports.items() if (rep.get("dynamics") or {}).get("counts")}},
        "scenario": outcomes or None, "loops": loops, "stopped": stopped,
        "unplayed": [{"module": mid, "joint": name, "steps": n} for mid, seq_ in plays.items()
                     for name, n in sorted({s.get("joint"): sum(1 for x in seq_ if x.get("joint") == s.get("joint") and not x.get("operation"))
                                            for s in seq_ if s.get("joint") and not s.get("operation")}.items())],
        "steps": steps, "missing": missing, "end_state": end, "carries": carries, "tracks": tracks, **({"made": made} if made else {}), **carried}
    done = sum(s["state"] == "shown" for s in steps)
    if outcomes:
        tag = "".join(ch if ch.isalnum() or ch in "=,-_" else "_" for ch in ",".join(f"{k}={v}" for k, v in sorted(outcomes.items())))
        (out / "scenarios").mkdir(exist_ok=True)
        RI.write_json(out / "scenarios" / f"{tag}.json", {**flow_doc, "checks": checks})
        print(f"Scenario {tag}: {len(steps)} rows ({done} shown), {t:.0f} s" + (f"; the batch stops at row {stopped.get('row')}: {stopped.get('why')}" if stopped else "")
              + f"\n  {out / 'scenarios' / (tag + '.json')}")
        return 0
    for f in (out / "scenarios").glob("*.json"):
        f.unlink()
    RI.write_json(out / "scene.json", scene_doc)
    RI.write_json(out / "workflow.json", flow_doc)
    if review_checks(p, doc["model"], checks, steps, missing):
        RI.write_json(out / "scene.json", scene_doc)
        RI.write_json(out / "workflow.json", flow_doc)
        done = sum(s["state"] == "shown" for s in steps)
    left = [f"row {s['n']} ({s['operation']}): the orbit of {m.get('body')} (the model has no joint for it)" for s in steps for m in s["moves"] if m.get("orbit")] \
        + [f"row {s['n']} ({s['operation']}): nothing in the assets carries it out" for s in steps if s["state"] == "missing"]
    whole = [{"module": r["id"], "body": b} for r in rows if r["id"] in mods and r["id"] in arms and r.get("package")
             for b, f in drawn_tool_parts(p / r["package"], d, r["id"]).items() if all(f)]  # drawn on their module, carried by the tool
    more = {"waves": [{"module": m["module"], "joint": m["joint"], **m["wave"], "start_s": round(s["start_s"] + m["start_s"], 3), "seconds": m["seconds"],
                       "row": s["n"], **({"operation": s["operation"]} if s.get("operation") else {})}
                      for s in steps for m in s["moves"] if m.get("wave") and m.get("joint")],
            "attach": attach, "sets": [{"item": c["item"], "t": c["t0"], "pose": c["pose"]} for c in carries if c["by"].get("set")],
            "expect": set_downs(carries, steps), "apart": no_contact(checks) + reached + [{"module": m, "body": b, "item": i} for m, b, i in sorted(veiled)], "seconds": round(t, 2), **({"tool_ghosts": whole} if whole else {}),
            **({"solids": [{"name": x["id"], "title": x["name"], **x["mesh"]} for x in room]} if room else {})}
    job_items = [{**i, "shape": kinds[i["type"]]["shape"], "size_m": [v / 1000 for v in kinds[i["type"]]["size_mm"]],
                  "mass_kg": (kinds[i["type"]].get("mass_g") or 0) / 1000,
                  **{k: kinds[i["type"]][k] for k in ("hollow", "round") if kinds[i["type"]].get(k)}} for i in items]
    recs = []
    for rec in [carried["arm"]] if carried.get("arm") else carried.get("arms") or []:
        arm_ = arms[rec["module"]]
        files = arm_["robot"].get("files") or {}
        kin = {k: v for k, v in arm_["robot"]["kinematics"].items() if k != "initial"}  # the job's arm follows its frames
        if arm_["model"].get("pads"):
            kin = {**kin, "tool": {**(kin.get("tool") or {}), "pads_mm": arm_["model"]["pads"]}}
        extra = tool_boxes(arm_["robot"], arm_["boxes"])
        own = (kin.get("usd") or {}).get("links") or {}
        tusd = next((t.get("usd") for t in arm_["robot"].get("tools") or [] if t.get("name") == (kin.get("tool") or {}).get("name")), None)
        mine = (arm_.get("own") or {}).get("folder")
        if mine and kin.get("tool"):
            kin = {**kin, "tool": {**kin["tool"], "meshes": {n: {**x, "file": f"tools/{mine.name}/" + Path(x["file"]).relative_to(mine).as_posix()}
                                                             for n, x in kin["tool"]["meshes"].items()}}}
            for x in kin["tool"]["meshes"].values():
                if x.get("more"):
                    x["more"] = [{**y, "file": f"tools/{mine.name}/" + Path(y["file"]).relative_to(mine).as_posix()} for y in x["more"]]
        recs.append({**rec, "robot": arm_["robot"]["id"], "gripper": arm_["robot"].get("gripper"), "pose": arm_["pose"],
                    "usd": files.get("usd"), "on": arm_.get("on"),
                    **({"tool": {"name": kin["tool"]["name"], "urdf": f"tools/{mine.name}/{mine.name}.urdf", "mount": kin["tool"]["mount"]},
                        "tool_folder": mine} if mine and kin.get("tool") else
                       {"tool": {"name": kin["tool"]["name"], "usd": f"Isaac/Robots/{tusd}" if tusd else None, "mount": kin["tool"]["mount"]}}
                       if kin.get("tool") and not any(own.get(m) for m in kin["tool"].get("meshes") or {}) else {}),
                    "files": FLOW.ROBOTS / arm_["robot"]["id"] / (files.get("usd_local") or "usd"), "kinematics": kin,
                     **({"tool_boxes": extra} if extra else {})})
    if recs:
        carried = {**({"arm": recs[0]} if carried.get("arm") else {"arms": recs}), "holds": carried["holds"]}
    carried["items"] = job_items
    bad = [c for c in checks if c["status"] != "pass"]
    job = isaac(p, rows, steps, carried, left, {**more, "routes": scene_doc["routes"]}, {'system': version, **made})
    read_run(p, version)
    met = verification(p, d, doc, checks, steps, version)["counts"] if d.get("requirements") else {}
    print(f"System written: {len(rows)} modules and {len(items)} items in the scene, {len(steps)} rows of one batch "
          f"({done} shown, {sum(s['state'] == 'collides' for s in steps)} run into something, {len(missing)} missing; "
          f"{len(holds)} carries by the arm, {len(carries) - len(holds)} by modules or set over), {t:.0f} s; {len(checks) - len(bad)} of {len(checks)} checks passed.\n"
          + (f"Requirements: {', '.join(f'{v} {k}' for k, v in met.items() if v)}.\n  {out / 'verification.json'}\n" if met else "")
          + f"  {out / 'scene.json'}\n  {out / 'workflow.json'}\n  {job}\n  {bundle(p, rows, version)}")
    return 0
