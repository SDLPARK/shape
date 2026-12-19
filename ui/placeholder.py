"""Placeholders for the parts that stay on this computer when a project is saved as a .shape file, and the maker's files that replace them in a
project opened from one.

At save, a new agent session draws each part anew from the words and sizes of its record (never from its shape) as a few boxes and cylinders
inside the part's box; where the file the part came from is on this computer, its hash and how it sits in the part are kept, numbers only. In
a received project the person puts the maker's file on a part: the same file is placed exactly, another one by its size.

    python ui/placeholder.py mesh <file.step> <folder>     (used by this module: the triangles of a STEP file, in a process of its own)
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

UI = Path(__file__).resolve().parent
sys.path[:0] = [x for x in (str(UI),) if x not in sys.path]
import bundle as B  # noqa: E402

ASK = None  # an agent to use instead of a SHAPE session: (folder, model, prompt, record, cap_usd, turns) -> (text, cost_usd, error)
MOST, SIDES, CAP_USD, TURNS = 12, 24, 3.0, 4
SIDECAR, DONE, PUT_BY = B.PLACEHOLDERS, "placeholders_done.json", "put in by the person who opened the file"
STEP, FIT, NEAR_M, NEAR_PART = (".step", ".stp"), 0.25, 0.001, 0.01
PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}")
AXES = {"x": 0, "y": 1, "z": 2}
LOCK, _ONE = threading.Lock(), threading.Lock()
PROMPT = """You draw simple placeholder shapes for parts of a laboratory machine whose CAD files may not be passed on. Someone who opens the
project sees your shapes in place of the real parts, so each should look like its part and show how it works. The list below gives
for each part its key, name, what it does, maker, product and part number, the sizes that are
confirmed or estimated, the size of its box in mm (x, y, z) and the body of the machine it moves with.

Draw each part from these words and sizes only, as 1 to 12 primitives that give its recognisable features: for a linear axis the
profile, the carriage and the motor; for a rail the long bar; for a carriage or block its body; for a motor its body, flange and shaft;
for a connector its flange and body; for a device its housing and main features. Coordinates are in mm from the low corner of the part's
box, (0, 0, 0), to its size; every primitive lies inside the box, and together they span the box so that the size reads right.

Primitives:
{"shape": "box", "min": [x, y, z], "max": [x, y, z]}
{"shape": "cylinder", "axis": "x" or "y" or "z", "base": [x, y, z], "radius": r, "length": l}   (base is the centre of one end; it runs from there along +axis)

Answer with one JSON object and nothing else, one entry for every key: {"<key>": [primitives], ...}

Parts:
{parts}
"""


def words(v, most: int = 300) -> str:
    return re.sub(r"[\x00-\x1f\x7f]+", " ", str(v or ""))[:most].strip()


def word_list(v) -> list:
    return [words(x, 160) for x in v[:12] if words(x, 160)] if isinstance(v, list) else ([words(v)] if words(v) else [])


def size_mm(box) -> list:
    return [round((hi - lo) * 1000, 3) for lo, hi in zip(*box)]


def body_names(md: Path) -> dict:
    """The name of each leaf -> the body of the motion review it is in (names only)."""
    out = {}
    for page in (md / "result" / "package" / "review" / "review_data.js", md / "round0" / "review" / "review_data.js"):
        try:
            got = B.drawn(page.read_bytes())
        except OSError:
            continue
        for b in (got[1].get("bodies") or []) if got and isinstance(got[1], dict) else []:
            for leaf in b.get("leaf_names") or [] if isinstance(b, dict) else []:
                out.setdefault(str(leaf), words(b.get("name"), 80))
        if out:
            break
    return out


def parts_list(root: Path, chosen: list) -> list[dict]:
    """What the drawing agent reads of each part that stays here and has a box: words and sizes of its record, never a path or a shape.
    `box_m` is kept for drawing and not shown to the agent."""
    records, bodies, out = B.records_of(root), {}, []
    for p in chosen:
        trace = records.get((p["module"], p["model"]), ({}, ""))[0]
        rec = next((x for x in trace.get("parts") or [] if isinstance(x, dict) and x.get("id") == p["part"]), {}) if isinstance(trace, dict) else {}
        box = B.box_of(rec)
        if box is None:
            continue
        if (p["module"], p["model"]) not in bodies:
            bodies[(p["module"], p["model"])] = body_names(root / "modules" / p["module"] / p["model"])
        out.append({"key": f"{p['module']}/{p['model']}/{p['part']}", "name": words(rec.get("name") or p["part"], 160), "function": words(rec.get("function")),
                    "maker": words(rec.get("maker"), 120), "product": words(rec.get("product"), 160), "part_number": words(rec.get("part_number"), 120),
                    "confirmed": word_list(rec.get("confirmed")), "estimated": word_list(rec.get("estimated")), "size_mm": size_mm(box),
                    "body": bodies[(p["module"], p["model"])].get(str(rec.get("name") or p["part"])), "box_m": [list(box[0]), list(box[1])]})
    return out


def numbers(v, n: int = 3) -> list | None:
    try:
        out = [float(x) for x in v]
    except (TypeError, ValueError):
        return None
    return out if len(out) == n and all(math.isfinite(x) for x in out) else None


def valid(items, size: list) -> list:
    """The primitives of an answer that are whole, clamped into the box (mm from its low corner); at most MOST."""
    out = []
    for x in items if isinstance(items, list) else []:
        if not isinstance(x, dict) or len(out) >= MOST:
            continue
        if x.get("shape") == "box" and (a := numbers(x.get("min"))) and (b := numbers(x.get("max"))):
            lo = [min(max(min(a[j], b[j]), 0.0), size[j]) for j in range(3)]
            hi = [min(max(max(a[j], b[j]), 0.0), size[j]) for j in range(3)]
            if all(h - l > 0.01 for l, h in zip(lo, hi)):
                out.append({"shape": "box", "min": lo, "max": hi})
        elif x.get("shape") == "cylinder" and x.get("axis") in AXES and (c := numbers(x.get("base"))):
            try:
                r, n = float(x.get("radius")), float(x.get("length"))
            except (TypeError, ValueError):
                continue
            if not (math.isfinite(r) and math.isfinite(n)) or r <= 0 or n == 0:
                continue
            a = AXES[x["axis"]]
            u, v = [j for j in range(3) if j != a]
            start, end = sorted((c[a], c[a] + n))
            start, end = max(start, 0.0), min(end, size[a])
            r = min(r, size[u] / 2, size[v] / 2)
            if end - start <= 0.01 or r <= 0.005:
                continue
            base = [0.0, 0.0, 0.0]
            base[a], base[u], base[v] = start, min(max(c[u], r), size[u] - r), min(max(c[v], r), size[v] - r)
            out.append({"shape": "cylinder", "axis": x["axis"], "base": base, "radius": r, "length": end - start})
    return out


def mesh(primitives: list, box_m) -> dict | None:
    """The primitives (mm from the box's low corner) as one packed mesh in the part's frame (metres): a box is 8 points and 12 triangles that face
    out, a cylinder 24 sides and its two caps."""
    lo, p, f = [float(v) for v in box_m[0]], [], []
    for x in primitives:
        n = len(p) // 3
        if x["shape"] == "box":
            (x0, y0, z0), (x1, y1, z1) = x["min"], x["max"]
            p += [x0, y0, z0, x1, y0, z0, x1, y1, z0, x0, y1, z0, x0, y0, z1, x1, y0, z1, x1, y1, z1, x0, y1, z1]
            f += [n + k for k in (0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4, 1, 2, 6, 1, 6, 5, 2, 3, 7, 2, 7, 6, 3, 0, 4, 3, 4, 7)]
            continue
        a = AXES[x["axis"]]
        u, v = (a + 1) % 3, (a + 2) % 3  # a turn of x, y, z: the triangles still face out
        for end in (0.0, x["length"]):
            for k in range(SIDES):
                q = list(x["base"])
                q[a] += end
                q[u] += x["radius"] * math.cos(2 * math.pi * k / SIDES)
                q[v] += x["radius"] * math.sin(2 * math.pi * k / SIDES)
                p += q
        for end in (0.0, x["length"]):
            q = list(x["base"])
            q[a] += end
            p += q
        b, t, cb, ct = n, n + SIDES, n + 2 * SIDES, n + 2 * SIDES + 1
        for k in range(SIDES):
            k1 = (k + 1) % SIDES
            f += [b + k, b + k1, t + k1, b + k, t + k1, t + k, cb, b + k1, b + k, ct, t + k, t + k1]
    if not f:
        return None
    return B.pack_mesh([lo[j % 3] + p[j] / 1000 for j in range(len(p))], f)


def parse(text) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        doc = json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}
    return doc if isinstance(doc, dict) else {}


def agent():
    flow = str(UI.parent / "flow")
    if flow not in sys.path:
        sys.path.append(flow)
    import review as RV

    def ask(folder, model, prompt, rec, cap, turns):
        """A Claude session with no tool at all: the parts list is in the prompt, so it cannot open the maker's files."""
        with _ONE:
            kept, RV.TOOLS = RV.TOOLS, []
            try:
                return RV._ask(folder, model if RV.RI.HARNESS.get(model) == "claude" else "opus", prompt, rec, cap, turns)
            finally:
                RV.TOOLS = kept
    return ask


def draw(held: list, model: str, ask=None) -> dict:
    """Ask a new agent session, in a new empty folder that holds only the parts list, for primitives that look like each part. Returns
    {"meshes": {key: packed mesh, or None when no valid primitive came and the box stands in}, "error", "cost_usd"}."""
    out = {"meshes": {p["key"]: None for p in held}, "error": None, "cost_usd": None}
    if not held:
        return out
    shown = json.dumps([{k: v for k, v in p.items() if k != "box_m"} for p in held], ensure_ascii=False, indent=1)
    folder = Path(tempfile.mkdtemp(prefix="shape_placeholder_"))
    try:
        (folder / "parts.json").write_text(shown, encoding="utf-8")
        try:
            text, out["cost_usd"], out["error"] = (ask or ASK or agent())(folder, model, PROMPT.replace("{parts}", shown), folder / "answer.json", CAP_USD, TURNS)
        except (Exception, SystemExit) as e:  # no agent here, no internet, no usage left: the boxes stand in
            text, out["error"] = None, f"{type(e).__name__}: {e}"
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    answer = parse(text)
    for p in held:
        out["meshes"][p["key"]] = mesh(valid(answer.get(p["key"]), size_mm(p["box_m"])), p["box_m"])
    if not out["error"] and not any(out["meshes"].values()):
        out["error"] = "the agent gave no shape that could be used"
    return out


def tessellate(path: Path, timeout: int = 600):
    """The points (metres) and triangles of a STEP file, read in a process of its own so that a bad file cannot stop this one."""
    import numpy as np
    out = Path(tempfile.mkdtemp(prefix="shape_mesh_"))
    try:
        r = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "mesh", str(Path(path).resolve()), str(out)], capture_output=True, text=True,
                           errors="replace", timeout=timeout, cwd=str(out), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode:
            raise ValueError((r.stderr.strip().splitlines() or ["it could not be read"])[-1][:300])
        return np.load(out / "p.npy", allow_pickle=False), np.load(out / "t.npy", allow_pickle=False)
    except subprocess.TimeoutExpired:
        raise ValueError("reading it took too long") from None
    finally:
        shutil.rmtree(out, ignore_errors=True)


def mesh_main(src: str, dest: str) -> None:
    import numpy as np
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS

    reader = STEPControl_Reader()
    if reader.ReadFile(src) != IFSelect_RetDone or not reader.TransferRoots():
        sys.exit("it is not a STEP file that can be read")
    shape, box = reader.OneShape(), Bnd_Box()
    BRepBndLib.Add_s(shape, box)
    if box.IsVoid():
        sys.exit("it holds no shape")
    x0, y0, z0, x1, y1, z1 = box.Get()
    BRepMesh_IncrementalMesh(shape, max(0.002 * math.dist((x0, y0, z0), (x1, y1, z1)), 0.01), False, 0.5, True).Perform()
    points, tris, ex = [], [], TopExp_Explorer(shape, TopAbs_FACE)
    while ex.More():
        face, where = TopoDS.Face_s(ex.Current()), TopLoc_Location()
        t = BRep_Tool.Triangulation_s(face, where)
        if t is not None:
            n, turn = len(points), where.Transformation()
            points += [(q.X(), q.Y(), q.Z()) for q in (t.Node(k).Transformed(turn) for k in range(1, t.NbNodes() + 1))]
            for k in range(1, t.NbTriangles() + 1):
                ids = list(t.Triangle(k).Get())
                tris.append([n + i - 1 for i in (ids[::-1] if face.Orientation() == TopAbs_REVERSED else ids)])
        ex.Next()
    if not tris:
        sys.exit("it holds no surface")
    np.save(Path(dest) / "p.npy", np.asarray(points, float) * 0.001)  # the reader gives millimetres
    np.save(Path(dest) / "t.npy", np.asarray(tris, np.int64))


def surface(P, T):
    """The area of each triangle, the centre and the spread (second moments about the centre) of the surface."""
    import numpy as np
    a, b, c = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    total = area.sum()
    if not total > 0:
        return None
    centre = (area[:, None] * (a + b + c)).sum(0) / (3 * total)
    s = a + b + c
    second = sum(np.einsum("n,ni,nj->ij", area, x, x) for x in (a, b, c, s)) / (12 * total)
    return area, centre, second - np.outer(centre, centre)


def sample(P, T, area, n: int, rng):
    import numpy as np
    k = rng.choice(len(T), n, p=area / area.sum())
    r1, r2 = np.sqrt(rng.random(n))[:, None], rng.random(n)[:, None]
    return (1 - r1) * P[T[k, 0]] + r1 * (1 - r2) * P[T[k, 1]] + r1 * r2 * P[T[k, 2]]


def turns():
    """The 24 turns that take the axes onto the axes."""
    import itertools
    import numpy as np
    out = []
    for order in itertools.permutations(range(3)):
        for signs in itertools.product((1, -1), repeat=3):
            m = np.zeros((3, 3))
            for i, j in enumerate(order):
                m[i, j] = signs[i]
            if np.linalg.det(m) > 0:
                out.append(m)
    return out


def frame(spread):
    import numpy as np
    _, axes = np.linalg.eigh(spread)
    if np.linalg.det(axes) < 0:
        axes[:, 2] *= -1
    return axes


def align(P1, T1, P2, T2, box) -> list | None:
    """The turn and shift (4x4, metres) that puts the surface P1, T1 onto P2, T2: the principal axes of the two, the 24 ways to match them, then
    a few steps of nearest points from the best three. None unless the root mean square distance both ways is under max(1 mm, 1 % of the box's
    diagonal)."""
    import numpy as np
    from scipy.spatial import cKDTree
    one, two = surface(P1, T1), surface(P2, T2)
    if one is None or two is None:
        return None
    rng = np.random.default_rng(7)
    X1, X2 = sample(P1, T1, one[0], 3000, rng), sample(P2, T2, two[0], 20000, rng)
    tree2 = cKDTree(X2)

    def score(R, t):
        Y = X1 @ R.T + t
        return (tree2.query(Y)[0].mean() + cKDTree(Y).query(X2[:3000])[0].mean()) / 2

    E1, E2, tries = frame(one[2]), frame(two[2]), []
    for S in turns():
        R = E2 @ S @ E1.T
        tries.append((score(R, two[1] - R @ one[1]), R, two[1] - R @ one[1]))
    best = None
    for _, R, t in sorted(tries, key=lambda x: x[0])[:3]:
        for _ in range(20):
            d, j = tree2.query(X1 @ R.T + t)
            keep = d <= np.quantile(d, 0.9) + 1e-12
            A, C = X1[keep], X2[j[keep]]
            ca, cc = A.mean(0), C.mean(0)
            U, _, Vt = np.linalg.svd((A - ca).T @ (C - cc))
            D = np.diag([1.0, 1.0, np.sign(np.linalg.det(Vt.T @ U.T)) or 1.0])
            R = Vt.T @ D @ U.T
            t = cc - R @ ca
        s = score(R, t)
        if best is None or s < best[0]:
            best = (s, R, t)
    _, R, t = best
    Q = P1 @ R.T + t
    try:
        import trimesh
        far = np.concatenate([trimesh.Trimesh(P2, T2, process=False).nearest.on_surface(X1 @ R.T + t)[1],
                              trimesh.Trimesh(Q, T1, process=False).nearest.on_surface(X2[:3000])[1]])
    except (ImportError, ValueError, IndexError):
        far = np.concatenate([tree2.query(X1 @ R.T + t)[0], cKDTree(X1 @ R.T + t).query(X2[:3000])[0]])
    if not math.sqrt(float((far ** 2).mean())) < max(NEAR_M, NEAR_PART * math.dist(box[0], box[1])):
        return None
    out = np.eye(4)
    out[:3, :3], out[:3, 3] = R, t
    return [[float(v) for v in row] for row in out]


def original(root: Path, part: dict, rec: dict) -> Path | None:
    """The file a part's shape came from, where it is on this computer: a library model in the library of SHAPE, a maker's or a given one in
    its module's folder or the project's input/vendor."""
    ref = str(rec.get("reference") or "").split(" (")[0].strip().replace("\\", "/")
    if not ref:
        return None
    if rec.get("model") == "library":
        base = (B.SHAPE_HOME / "2_cad" / "library").resolve()
        tries = [base / B.library_rel(ref)]
    else:
        base, md = root.resolve(), root / "modules" / part["module"] / part["model"]
        tries = [md / ref, root / ref, root / "input" / "vendor" / Path(ref).name, md / "work" / "vendor" / Path(ref).name]
    for t in tries:
        try:
            t = t.resolve()
        except OSError:
            continue
        if t.is_relative_to(base) and t.is_file():
            return t
    return None


def placed_mesh(root: Path, part: dict, name: str):
    """The points and triangles of a part as its module's CAD page draws it, in the frame of its box."""
    import numpy as np
    got = B.drawn((root / "modules" / part["module"] / part["model"] / "work" / "parts_data.js").read_bytes())
    for x in (got[1].get("parts") or []) if got and isinstance(got[1], dict) else []:
        if isinstance(x, dict) and x.get("name") == name and isinstance(x.get("visual"), dict):
            p, i = B.unpack_mesh(x["visual"])
            return np.asarray(p, float).reshape(-1, 3), np.asarray(i, np.int64).reshape(-1, 3)
    return None


def placement(root: Path, part: dict, cache: dict | None = None) -> dict | None:
    """Where the file a held part came from is, and how it sits in the part: {"file": its name, "sha256", "transform": 4x4 from the file
    (metres) to the part's frame, or None}. Numbers only, never its shape. None when the file is not on this computer. `cache` keeps what
    was read for the next part."""
    cache = {} if cache is None else cache
    if "records" not in cache:
        cache["records"] = B.records_of(root)
    trace = cache["records"].get((part["module"], part["model"]), ({}, ""))[0]
    rec = next((x for x in trace.get("parts") or [] if isinstance(x, dict) and x.get("id") == part["part"]), {}) if isinstance(trace, dict) else {}
    f = original(root, part, rec)
    if f is None:
        return None
    out = {"file": f.name, "sha256": B.file_sha(f), "transform": None}
    box = B.box_of(rec)
    if box is None or f.suffix.lower() not in STEP:
        return out
    try:
        placed = placed_mesh(root, part, str(rec.get("name") or part["part"]))
        if placed is None or not len(placed[1]):
            return out
        if str(f) not in cache:
            cache[str(f)] = tessellate(f)
        out["transform"] = align(*cache[str(f)], *placed, box)
    except (OSError, ValueError, MemoryError):
        pass
    return out


def unpack(m: dict):
    import numpy as np
    small = m.get("it") == "u16"
    return (np.frombuffer(base64.b64decode(m["p"]), "<f4").reshape(-1, 3).astype(float),
            np.frombuffer(base64.b64decode(m["i"]), "<u2" if small else "<u4").reshape(-1, 3).astype(np.int64))


def packed(P, T) -> dict:
    import numpy as np
    small = len(P) < 65536
    return {"p": base64.b64encode(np.ascontiguousarray(P, "<f4").tobytes()).decode("ascii"),
            "i": base64.b64encode(np.ascontiguousarray(T, "<u2" if small else "<u4").tobytes()).decode("ascii"), "it": "u16" if small else "u32", "n": int(len(T))}


def fitted(P, box):
    """The turn (made smaller where the file is larger than the box, so that all of it stays inside) and shift that put a file's points, by
    the size of their box, into the middle of the part's box; None when a size is off by more than 25 %."""
    import numpy as np
    lo, hi = P.min(0), P.max(0)
    have, want = hi - lo, np.array(box[1]) - np.array(box[0])
    a, b = np.argsort(have), np.argsort(want)
    if not all(want[b[k]] > 0 and have[a[k]] > 0 and abs(have[a[k]] / want[b[k]] - 1) <= FIT for k in range(3)):
        return None
    R = np.zeros((3, 3))
    for k in range(3):
        R[b[k], a[k]] = 1.0
    if np.linalg.det(R) < 0:
        R[b[0], a[0]] = -1.0  # a turn, not a mirror
    R *= min(1.0, *(want[b[k]] / have[a[k]] for k in range(3)))
    return R, (np.array(box[0]) + np.array(box[1])) / 2 - R @ ((lo + hi) / 2)


def read_side(root: Path) -> list:
    f = root / SIDECAR
    try:
        if f.stat().st_size > B.MAX_JSON:
            return []
        side = json.loads(f.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return []
    return [e for e in side if isinstance(e, dict) and all(isinstance(e.get(k), str) and PART.fullmatch(e[k]) for k in ("module", "model", "part"))] \
        if isinstance(side, list) else []


def read_done(root: Path) -> dict:
    try:
        done = json.loads((root / DONE).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return done if isinstance(done, dict) else {}


def key_of(e: dict) -> str:
    return f"{e['module']}/{e['model']}/{e['part']}"


def listing(root: Path) -> dict:
    """The parts of a received project that are placeholders or boxes, without their meshes, and what was put in for each."""
    done, out = read_done(root), []
    for e in read_side(root):
        d = done.get(key_of(e)) if isinstance(done.get(key_of(e)), dict) else {}
        out.append({"key": key_of(e), "name": words(e.get("name") or e["part"], 160), "maker": words(e.get("maker"), 120), "product": words(e.get("product"), 160),
                    "part_number": words(e.get("part_number"), 120), "url": B.web(e.get("url")),
                    "as": e.get("as") if e.get("as") in ("placeholder", "box", "left out") else "box", "file": words(e.get("file"), 120) or None,
                    "state": d.get("how") if d.get("how") in ("placed", "fitted") else "open", "put": words(d.get("file"), 120) or None,
                    "notice": words(d.get("notice"), 400) or None})
    return {"parts": out}


def page_of(root: Path, rel, inside) -> Path:
    if not isinstance(rel, str) or not rel.startswith("modules/") or not rel.endswith(".js") or not B.good_path(rel):
        raise ValueError("The placeholder list refers to an item that isn't a page.")
    return inside(root, rel)


def put(root: Path, key: str, name: str, data: bytes, write, inside) -> dict:
    """Put the maker's file `name` (its bytes `data`) on the part `key` (<module>/<model>/<part>) of a received project: it is written into
    input/vendor/ (write(path, bytes), inside(root, rel) -> path), and its triangles take the place of the part's placeholder in every page.
    The same file the sender used sits exactly where the sender's did; another one is put into the part's box by its size, with a notice."""
    import numpy as np
    with LOCK:
        side = read_side(root)
        entry = next((e for e in side if key_of(e) == key), None)
        if entry is None:
            raise ValueError("This part isn't on the placeholder list.")
        box = B.box_of({"box_m": entry.get("box")})
        if entry.get("as") == "left out" or box is None or not isinstance(entry.get("drawn"), list) or not entry["drawn"]:
            raise ValueError("This part was omitted from the file, so there's nowhere to place it.")
        stored, end = f"{entry['module']}_{entry['model']}_{entry['part']}_{name}", Path(name).suffix
        stored = stored if len(stored) <= 120 else stored[:120 - len(end)] + end
        dest, new = inside(root, f"input/vendor/{stored}"), inside(root, f"input/vendor/.{uuid.uuid4().hex}{Path(name).suffix.lower()}")
        write(new, data)
        try:
            try:
                P, T = tessellate(new)
            except ValueError as e:
                raise ValueError(f"Unable to read this as a STEP file ({e}).") from None
            turn, same = entry.get("transform"), hashlib.sha256(data).hexdigest() == entry.get("sha256")
            if same and numbers(sum(turn, []) if isinstance(turn, list) and all(isinstance(r, list) for r in turn) else None, 16):
                M = np.array(turn, float)
                Q, how, notice = P @ M[:3, :3].T + M[:3, 3], "placed", None
            elif got := fitted(P, box):
                Q, how = P @ got[0].T + got[1], "fitted"
                notice = ("This is the sender's file, but the original position wasn't saved. SHAPE" if same else "Your file differs from the sender's, so SHAPE") + \
                    " positioned the part based on its size" + (" and scaled it down slightly to fit" if abs(np.linalg.det(got[0])) < 1 - 1e-9 else "") + \
                    ". Check the placement."
            else:
                have, want = (P.max(0) - P.min(0)) * 1000, (np.array(box[1]) - np.array(box[0])) * 1000
                raise ValueError("The dimensions don't match. The model in the file measures " + " x ".join(f"{v:.0f}" for v in have) + " mm. The part measures "
                                 + " x ".join(f"{v:.0f}" for v in want) + " mm.")
            pages = {}
            for d in entry["drawn"]:
                if not isinstance(d, dict):
                    raise ValueError("The placeholder list doesn't match the pages in this project.")
                path = page_of(root, d.get("page"), inside)
                if path not in pages:
                    got = B.drawn(path.read_bytes())
                    if got is None:
                        raise ValueError("The placeholder list doesn't match the pages in this project.")
                    pages[path] = (path.read_bytes(), got[1])
                place(pages[path][1], d, entry, side, Q, T)
            os.replace(new, dest)
            for path, (was, value) in pages.items():
                write(path, B.DRAWN.match(was).group().rstrip() + b" " + json.dumps(value, ensure_ascii=False).encode("utf-8") + b";\n")
        finally:
            new.unlink(missing_ok=True)
        write(root / SIDECAR, json.dumps(side, ensure_ascii=False, indent=1).encode("utf-8"))
        trace = inside(root, f"modules/{entry['module']}/{entry['model']}/work/trace.json")
        try:
            t = json.loads(trace.read_text(encoding="utf-8-sig"))
            for p in t.get("parts") or [] if isinstance(t, dict) else []:
                if isinstance(p, dict) and p.get("id") == entry["part"]:
                    p.pop("shared_as", None)
                    p["share"], p["terms"] = False, PUT_BY  # saved again, it stays here
            write(trace, json.dumps(t, ensure_ascii=False, indent=1).encode("utf-8"))
        except (OSError, ValueError):
            pass
        done = read_done(root)
        done[key] = {"file": stored, "how": how, "notice": notice, "time": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        write(root / DONE, json.dumps(done, ensure_ascii=False, indent=1).encode("utf-8"))
    return {**listing(root), "how": how, "notice": notice}


def place(value: dict, d: dict, entry: dict, side: list, Q, T) -> None:
    """Put the new triangles where the part's are in one page: its entry of the parts, or its range of a body, whose later ranges move down."""
    import numpy as np
    bad = ValueError("The placeholder list doesn't match the pages in this project.")
    if d.get("body") is None:
        hit = [x for x in value.get("parts") or [] if isinstance(x, dict) and x.get("name") == entry.get("name")]
        if not hit:
            raise bad
        hit[0]["visual"] = packed(Q, T)
        d["vertex"], d["face"] = [0, len(Q)], [0, len(T)]
        return
    body = next((b for b in value.get("bodies") or [] if isinstance(b, dict) and b.get("name") == d["body"]), None)
    v, f = numbers(d.get("vertex"), 2), numbers(d.get("face"), 2)
    if body is None or not isinstance(body.get("visual"), dict) or not v or not f:
        raise bad
    P, I = unpack(body["visual"])
    (v0, vn), (f0, fn) = (int(x) for x in v), (int(x) for x in f)
    if v0 < 0 or f0 < 0 or v0 + vn > len(P) or f0 + fn > len(I):
        raise bad
    I = np.delete(I, range(f0, f0 + fn), axis=0)
    if ((I >= v0) & (I < v0 + vn)).any():
        raise bad
    I[I >= v0 + vn] -= vn
    P = np.delete(P, range(v0, v0 + vn), axis=0)
    for e in side:
        for x in e.get("drawn") or [] if e is not entry else []:
            if isinstance(x, dict) and x.get("page") == d["page"] and x.get("body") == d["body"] and numbers(x.get("vertex"), 2) and numbers(x.get("face"), 2):
                x["vertex"][0] -= vn if x["vertex"][0] >= v0 + vn else 0
                x["face"][0] -= fn if x["face"][0] >= f0 + fn else 0
    d["vertex"], d["face"] = [len(P), len(Q)], [len(I), len(T)]
    body["visual"] = packed(np.vstack([P, Q]), np.vstack([I, T + len(P)]))


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "mesh":
        mesh_main(sys.argv[2], sys.argv[3])
    else:
        sys.exit(__doc__)
