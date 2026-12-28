"""The CAD files a person put into a project, as simple shapes for the .shape file: each part keeps its outside, its holes, pockets and inside are
filled in (flow/plain_shape.py), and the pages that show the module are drawn with those shapes.

    python ui/given.py job <job.json>     (used by this module: one STEP file and its pages, in a process of its own)
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

UI = Path(__file__).resolve().parent
sys.path[:0] = [x for x in (str(UI), str(UI.parent / "flow")) if x not in sys.path]
import bundle as B  # noqa: E402

STEP, WHERE = (".step", ".stp"), ("input/files", "input/robots")
CAD = B.SHAPES - {".zip", ".gz", ".7z", ".rar", ".tar", ".xz", ".bin", ".npz", ".npy", ".mtl"}
NEAR = 0.005  # m: a part that is farther from every body of a page is not drawn there


def listing(root: Path) -> list[dict]:
    """The CAD files the person gave, each once: {"id", "name", "module": id and name of the modules made from it, "simple": it can be made simple,
    "files": where it is}."""
    of = {str(m.get("folder")): f"{m.get('id')} {m.get('name')}" for m in B.read_index(root, "project.json").get("modules") or [] if isinstance(m, dict)}
    out = {}
    for d in [*(root / w for w in WHERE), *sorted(root.glob("modules/*/cad"))]:
        for f in sorted(d.iterdir()) if d.is_dir() else []:
            if f.is_file() and f.suffix.lower() in CAD:
                sha = B.file_sha(f)
                row = out.setdefault(sha, {"id": sha, "name": f.name, "module": "", "simple": f.suffix.lower() in STEP, "files": []})
                row["files"].append(f.relative_to(root).as_posix())
                name = of.get(d.parent.relative_to(root).as_posix(), "") if d.name == "cad" else ""
                row["module"] = ", ".join(x for x in (row["module"], name) if x)
    return list(out.values())


def simple(root: Path, keep, work: Path, python: str = sys.executable) -> dict:
    """For BUNDLE.pack: the simple shapes of the given CAD files, written into work, but for those whose id is in keep. {"files": {path in the project:
    the file that takes its place, None: left out}, "modules": the folders and ids of the modules they are of, "shown": [{"name", "module", "as", "files", "open": its parts in which a hole stays}]}."""
    index, scene, rows = B.read_index(root, "project.json"), B.read_index(root, "system/scene.json"), listing(root)
    files, modules, shown = {}, set(), []
    if not rows:
        return {"files": files, "modules": modules, "shown": shown}
    inside, copies = [rel for rel, why in B.walk(root, False) if not why], {}
    sizes = {(root / f).stat().st_size for r in rows for f in r["files"]}
    of = {str(m.get("folder")): m for m in index.get("modules") or [] if isinstance(m, dict)}
    for r in rows:
        for f in r["files"]:
            m = of.get(f.rpartition("/cad/")[0]) or {}
            if r["id"] not in keep and (own := str((m.get("cad") or {}).get("step") or "")) and (root / own).is_file():
                sizes.add((root / own).stat().st_size)
    for rel in inside:
        if Path(rel).suffix.lower() in CAD and (root / rel).stat().st_size in sizes:
            copies.setdefault(B.file_sha(root / rel), []).append(rel)
    pages = [rel for rel in inside if rel.startswith("system/") and rel.endswith("_review_data.js")]
    used = B.pages_in_use(index, scene)
    for r in rows:
        if r["id"] in keep:
            files.update({rel: root / rel for rel in copies.get(r["id"], [])})
            shown.append({"name": r["name"], "module": r["module"], "as": "given", "files": copies.get(r["id"], [])})
            continue
        todo = {r["id"]: (root / r["files"][0], {})}  # the CAD a module has now, when it was changed since, is made simple too
        for folder in {f.rpartition("/cad/")[0] for f in r["files"] if "/cad/" in f}:
            m = of.get(folder) or {}
            now = root / str((m.get("cad") or {}).get("step") or "-")
            now = now if now.is_file() else root / r["files"][0]
            todo.setdefault(B.file_sha(now), (now, {}))[1][str(m.get("id") or "")] = [p for p in sorted(used) if p.startswith(folder + "/") and p in inside]
            modules |= {folder.rpartition("/")[2], str(m.get("id") or folder.rpartition("/")[2])}
        good, still = r["simple"], []
        for sha, (src, mods) in todo.items() if good else ():
            out = work / f"{len(list(work.iterdir()))}"
            out.mkdir()
            job = {"step": str(src), "out": str(out / "simple.step"), "drawing": str(out / "drawing.js"), "name": Path(r["name"]).stem, "up": "+Z", "known": None, "box": [],
                   "keep": [], "pages": []}
            for mid, own in mods.items():
                items = [n for x in scene.get("modules") or [] if isinstance(x, dict) and x.get("id") == mid for n in x.get("as_items") or {}]
                job["pages"].append({"module": mid, "items": items, "own": [[p, str(files.get(p) or root / p), str(out / f"own{k}_{mid}.js")] for k, p in enumerate(own)],
                                     "others": [[p, str(files.get(p) or root / p), str(out / f"other{k}_{mid}.js")] for k, p in enumerate(pages) if files.get(p, 0) is not None]})
            (out / "job.json").write_text(json.dumps(job), encoding="utf-8")
            try:
                done = subprocess.run([python, str(Path(__file__).resolve()), "job", str(out / "job.json")], capture_output=True, stdin=subprocess.DEVNULL, timeout=1800,
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                got = json.loads(done.stdout.decode("utf-8", "replace").strip().splitlines()[-1])
                files.update({p: Path(to) if to else None for p, to in got["pages"].items()})
                files.update(dict.fromkeys(copies.get(sha, []), out / "simple.step"))
                still += [n for n in got["open"] if n not in still]
            except (subprocess.TimeoutExpired, OSError, IndexError, ValueError, KeyError, TypeError):
                good = False
        if not good:  # it cannot be made simple: it stays here, with every page that may show it
            files.update(dict.fromkeys(copies.get(r["id"], [])))
            if "/cad/" in " ".join(r["files"]):
                files.update(dict.fromkeys(pages))
        shown.append({"name": r["name"], "module": r["module"], "as": "simple" if good else "left out", "files": copies.get(r["id"], []) if good else [],
                      "open": still if good else []})
    return {"files": files, "modules": modules, "shown": shown}


def joined(meshes: list) -> tuple | None:
    """Several meshes (points, triangles) as one."""
    import numpy as np
    if not meshes:
        return None
    start = np.cumsum([0] + [len(p) for p, _ in meshes[:-1]])
    return np.vstack([p for p, _ in meshes]), np.vstack([t + n for (_, t), n in zip(meshes, start)])


def far(points, t, low, high):
    """How far each point is from the triangles t with these boxes, at most NEAR."""
    import numpy as np
    from trimesh.triangles import closest_point
    near = ((low <= points.max(0) + NEAR) & (high >= points.min(0) - NEAR)).all(1)
    t, low, high = t[near], low[near], high[near]
    k, j = np.nonzero(((low[:, None] <= points + NEAR) & (high[:, None] >= points - NEAR)).all(2))
    out = np.full(len(points), NEAR)
    if len(k):
        np.fmin.at(out, j, np.linalg.norm(closest_point(t[k], points[j]) - points[j], axis=1))
    return out


def draw(value: dict, was: dict, now: dict) -> dict:
    """A page of a module with its parts as they are now; both are in metres in the frame of the STEP file. Returns {body: (as it was, as it is now)}."""
    import numpy as np
    import placeholder as P
    from aflow import UP
    from trimesh import Trimesh
    from trimesh.sample import sample_surface
    rows = value.get("bodies") if "bodies" in value else value.get("parts")
    seen = {b["name"]: P.unpack(b["visual"]) for b in rows if b.get("visual")}
    box = lambda q: np.array([q.min(0), q.max(0)])  # noqa: E731
    every, page = np.vstack([p for p, _ in was.values()]), box(np.vstack([p for p, _ in seen.values()]))
    R = min((np.array(r, float) for r in UP.values()), key=lambda r: np.abs(box(every @ r.T) - page).max())  # which way is up
    turned = {n: (p @ R.T, t) for n, (p, t) in now.items()}
    if "bodies" not in value:
        value["parts"] = [{"name": n, "visual": P.packed(*m)} for n, m in turned.items()]
        return {}
    of, faces = {}, {b: (p[t], p[t].min(1), p[t].max(1)) for b, (p, t) in seen.items()}
    for n, (p, t) in was.items():
        spots, best = sample_surface(Trimesh(p @ R.T, t, process=False), 20, seed=1)[0], (NEAR / 2, None)
        for b, m in faces.items():
            gap = far(spots, *m)
            best = min(best, (gap.mean(), b), key=lambda x: x[0])
            if gap.max() < 1e-4:
                break  # all of it lies in this surface
        if best[1]:
            of.setdefault(best[1], []).append(n)
    if not of:
        raise ValueError("the page shows another model")
    if value.get("spaces"):
        value["spaces"] = []  # the points in its holes and pockets
    out = {}
    for b in rows:
        own = [turned[n] for n in of.get(b["name"], []) if n in turned]
        new = joined(own)
        if b["name"] in seen:
            out[b["name"]] = (seen[b["name"]], new)
        b["visual"] = P.packed(*new) if new else None
        b["collision"] = P.packed(*joined([hull(*m) for m in own])) if new and b.get("collision") else None
    return out


def hull(p, t) -> tuple:
    import numpy as np
    from trimesh import Trimesh
    try:
        h = Trimesh(p, t, process=False).convex_hull
        return np.asarray(h.vertices), np.asarray(h.faces)
    except Exception:  # noqa: BLE001 - a flat part has no hull
        return p, t


def draw_again(value: dict, module: str, items: list, bodies: dict) -> bool:
    """A page elsewhere, of the arm that carries the module (<module>_<body>) or of an item it hands over, with its bodies as they are now."""
    import numpy as np
    import placeholder as P
    hit = False
    for b in value.get("bodies") or []:
        name = str(b.get("name"))
        if not b.get("visual") or not (name.startswith(f"{module}_") or name in items):
            continue
        p, t = P.unpack(b["visual"])
        was, now = bodies.get(name.removeprefix(f"{module}_")) or (None, None)
        M = P.align(*was, p, t, [p.min(0), p.max(0)]) if now else None
        M = None if M is None else np.array(M)
        b["visual"] = P.packed(*(hull(p, t) if M is None else (now[0] @ M[:3, :3].T + M[:3, 3], now[1])))
        b["collision"], hit = None, True
    return hit


def work(job: dict) -> dict:
    import placeholder as P
    import plain_shape as S
    was: dict = {}
    got, pages = S.make(job, was), {}
    was = {n: (p / 1000, t) for n, (p, t) in was.items()}
    now = {x["name"]: P.unpack(x["visual"]) for x in B.drawn(Path(job["drawing"]).read_bytes())[1]["parts"]}
    for m in job["pages"]:
        bodies = {}
        for rel, src, to in m["own"]:
            data, pages[rel] = Path(src).read_bytes(), None
            try:
                value = B.drawn(data)[1]
                bodies |= draw(value, was, now)
                Path(to).write_bytes(B.redrawn(data, value))
                pages[rel] = to
            except (ValueError, KeyError, TypeError, IndexError):
                pass
        for rel, src, to in m["others"]:
            data = Path(src).read_bytes()
            value = (B.drawn(data) or ("", {}))[1]
            if draw_again(value, m["module"], m["items"], bodies):
                Path(to).write_bytes(B.redrawn(data, value))
                pages[rel] = to
    return {"pages": pages, **got}


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "job":
        sys.exit(__doc__)
    print(json.dumps(work(json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")))))
